from books import catalog as printed_catalog
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from books import library
from engine import rules
from engine import rules_physique as physique


def build(role="主角",race="人类"):
    return f"请为{role}「石燕」建卡：种族为{race}，职业为战士，背景为士兵。其余按手册快速建卡。"


class PhysiqueTests(unittest.TestCase):
    def test_table_covers_printed_rows_and_all_phb_subraces(self):
        library.prepare()
        self.assertEqual(len(physique.racial_table(library._ready)),12)
        for race in printed_catalog.PHB_RACES:
            with self.subTest(race=race):self.assertIsNotNone(physique.race_row({"race":race}))
        self.assertIsNone(physique.race_row({"race":"雅灵"}))

    def test_phb_example_has_independent_multiplier_roll(self):
        s=rules.initial();s["party"]["hero"]={"race":"人类","name":"提卡"}
        with patch("engine.checks.dice",side_effect=[7,5,2,1]) as dice:
            physique.register(s,"hero",{"mode":"roll"},[])
        self.assertEqual([c.args[0] for c in dice.call_args_list],[10,10,4,4])
        card=s["party"]["hero"];self.assertEqual((card["physique"]["height_in"],physique.body_weight(card)),(68,146))
        self.assertEqual(s["rolls"][0]["weight_faces"],[2,1])
        self.assertEqual(physique.body_weight({**card,"form_state":{"layers":[{}]}}),None)

    def test_halfling_flat_multiplier_does_not_roll_nonexistent_die(self):
        s=rules.initial();s["party"]["hero"]={"race":"轻足半身人","name":"茶叶"}
        with patch("engine.checks.dice",side_effect=[2,4]) as die:
            physique.register(s,"hero",{"mode":"roll"},[])
        self.assertEqual(die.call_count,2);self.assertEqual(physique.body_weight(s["party"]["hero"]),41)
        self.assertEqual(s["rolls"][0]["weight_faces"],[])

    def test_load_counts_equipped_item_once_counts_each_coin_and_per_arrow(self):
        c={"size":"小型","abilities":{"str":10},"hands":{"main":"长剑","off":"盾牌"},
           "inventory":{"长剑":1,"盾牌":1,"金币":24,"铂金币":1,"银币":25,"箭":3}}
        load=physique.carried(c)
        self.assertEqual(load["known_lb"],10.15)
        self.assertEqual(load["known_upper_lb"],load["known_lb"])
        self.assertEqual((load["capacity_lb"],load["push_lb"]),(150,300))
        self.assertEqual(physique.quantity_weight(c,"箭",2),0.1)
        self.assertIsNone(physique.quantity_weight(c,"箭",4))
        for size,m in (("微型",.5),("大型",2),("巨型",4),("超巨型",8)):
            self.assertEqual(physique.carried({**c,"size":size})["capacity_lb"],150*m)

    def test_water_partially_filled_unknown_items_and_untracked_old_inventory(self):
        c={"inventory":{"水袋":1,"无铭礼物":1,"链甲":2},"water_containers":{"水袋":32}}
        load=physique.carried(c)
        self.assertEqual(load["known_lb"],110);self.assertEqual(set(load["unknown"]),{"水袋","无铭礼物"})
        self.assertIsNone(load["known_upper_lb"]);self.assertIsNone(physique.quantity_weight(c,"水袋",1))
        c["water_containers"]["水袋"]=64
        self.assertEqual(physique.quantity_weight(c,"水袋",1),5)
        self.assertFalse(physique.carried({})["exact"])
        self.assertIsNone(physique.body_weight({"race":"人类"}))

    def test_printed_outlander_clothes_match_legacy_card_without_guessing_staff(self):
        item=library.item("旅行者服装")
        self.assertIn("一套旅行者服装","".join(library.page("phb",136).split()))
        card={"inventory":{"旅行服":1,"手杖":1}}
        self.assertEqual(physique.quantity_weight(card,"旅行服",1),item["weight_lb"])
        self.assertEqual(physique.carried(card)["known_lb"],4)
        self.assertEqual(physique.carried(card)["unknown"],["手杖"])

    def test_choice_from_actual_racial_description_and_unsupported_measurements(self):
        state=rules.initial();card={"race":"半兽人","name":"灰岭"};state["party"]["hero"]=card
        spec=physique.instruction("身高7尺，体重240磅。")
        physique.register(state,"hero",spec,[])
        self.assertEqual(card["physique"]["source"],"phb:p40")
        del card["physique"]
        with self.assertRaises(physique.PhysiqueError):
            physique.register(state,"hero",physique.instruction("身高7尺，体重0.5磅。"),[])
        self.assertNotIn("physique",card)
        self.assertIsNone(physique.checkpoint("我身高7尺，体重240磅，然后爬上岩架。",state,{}))

    def test_real_chat_idempotent_creation_legacy_and_readback(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"game.sqlite3")),patch.object(deepseek,"ask",side_effect=AssertionError("unexpected network")):
            campaign.init()
            def say(text):return campaign.run(str(uuid.uuid4()),text)
            key=str(uuid.uuid4());prompt=build()+"身高与体重按手册掷骰。"
            with patch("engine.checks.dice",side_effect=[7,5,2,1]) as dice:
                first=campaign.run(key,prompt);again=campaign.run(key,prompt)
            self.assertEqual(first,again);self.assertEqual(dice.call_count,4)
            self.assertEqual(first["party"]["hero"]["physical_profile"]["weight_lb"],146)
            self.assertIn(physique.TABLE,[i["id"] for i in first["messages"][-1]["evidence"]])
            self.assertIn("146 磅",say("我的身高和体重是多少？")["messages"][-1]["text"])
            second=say(build("同伴"));self.assertIsNone(second["party"]["companion"]["physical_profile"]["weight_lb"])
            manual=say("为同伴登记身高172厘米，体重65公斤。")
            self.assertAlmostEqual(manual["party"]["companion"]["physical_profile"]["weight_lb"],65/.45359237)
            repeated=say("为同伴按手册掷身高和体重。");self.assertIn("已登记",repeated["messages"][-1]["text"])
            self.assertIn("至少",say("我的行囊有多重？")["messages"][-1]["text"])
            self.assertIn("276.2 磅",say("我自身加上行囊总共多重？")["messages"][-1]["text"])
            with campaign.connection() as con:
                state,world=campaign.game(con)
                self.assertEqual(state["minutes"],0);self.assertEqual(len(state["rolls"]),1)
                self.assertEqual(world["location"],"冒险启程前");self.assertEqual(con.execute("SELECT count(*) FROM api_calls").fetchone()[0],0)

    def test_invalid_creation_is_atomic_and_never_overwrites_living_actor(self):
        from dm import quick_build
        state=rules.initial();world={"location":"冒险启程前","epoch":0}
        ck=quick_build.checkpoint(build()+"身高1寸，体重1磅。",state,world)
        self.assertIn("暂未保存",ck["fixed_reply"]);self.assertFalse(state["party"])
        quick_build.checkpoint(build(),state,world)
        self.assertIsNone(physique.body_weight(state["party"]["hero"]))
        before=json.dumps(state)
        quick_build.checkpoint(build()+"身高与体重按手册掷骰。",state,world)
        self.assertEqual(json.dumps(state),before)


if __name__=="__main__":
    unittest.main()
