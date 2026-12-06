import copy
import os
import re
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from dm import campaign
from dm import director
from books import library
from dm import player_catalog
from engine import rules as r
from engine import rules_armor as armor


class ArmorEquipment(unittest.TestCase):
    def setUp(self):
        self.s=r.initial()
        r.apply(self.s,[{"op":"create","class":"战士","name":"灰岩","race":"人类","background":"士兵"}])
        self.world=director.fresh_world()
        self.card["inventory"].update({"皮甲":1,"鳞甲":1,"板甲":1})

    @property
    def card(self):return self.s["party"]["hero"]

    def equip(self,**opts):return r.apply(self.s,[{"op":"equip",**opts}])

    def field(self):
        self.s["combat"]={"active":True,"round":1,"actors":["hero"],"order":["hero"],"index":0,
                          "budgets":{"hero":r.budget_for(self.card)},"positions":{"hero":0}}

    def test_all_armor_categories_swap_order_same_armor_idempotent(self):
        for name,expected in [("皮甲",6),("皮甲",6),("鳞甲",12),("板甲",23),("",28)]:
            self.equip(armor=name)
            self.assertEqual(self.card["armor"],name)
            self.assertEqual(self.s["minutes"],expected)
            self.assertEqual(self.card["ac"],sum(x["value"] for x in player_catalog.view(self.card)["ac_explanation"]))

    def test_worn_armor_ac_matches_every_printed_row(self):
        table=library.read("phb:r145-624")["text"]
        rows=re.findall(r"^(\S+) [a-z ]+ [\d,]+ gp (\d+)(＋敏捷调整值(?:\(最大 2\))?)?",table,re.M)
        self.assertEqual({name for name,_,_ in rows},set(r.ARMOR))
        self.assertRegex(table,r"盾牌 shield 10 gp \+2")
        for dex in (8,18):
            self.card["abilities"]["dex"]=dex
            for name,base,adjustment in rows:
                self.card["inventory"][name]=1
                for shield in (False,True):
                    self.equip(armor=name,off="盾牌" if shield else "",shield=shield)
                    modifier=(dex-10)//2 if adjustment else 0
                    if "最大 2" in adjustment:modifier=min(modifier,2)
                    expected=int(base)+modifier+2*shield+int("防御" in r.build.fighting_styles(self.card))
                    self.assertEqual(self.card["ac"],expected,(dex,name,shield))

    def test_armor_requires_real_stock_and_normal_chat_preserves_creative_actions(self):
        initial=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"没有"):self.equip(armor="+1 板甲")
        self.assertEqual(initial,self.s)
        for text in ["如果我穿上板甲呢？","我穿上板甲，然后假扮巡逻队长。","同伴帮我穿上皮甲。","我穿上不存在的传奇战衣。"]:
            self.assertIsNone(armor.checkpoint(text,self.s,self.world))
        refused=armor.checkpoint("我穿上+1 板甲。",self.s,self.world)
        self.assertIn("没有",refused["fixed_reply"])
        self.assertEqual(initial,self.s)

    def test_assisted_doff_only_present_available_requested_party_member(self):
        r.apply(self.s,[{"op":"create","actor":"companion","class":"战士","name":"桑石","race":"人类","background":"士兵"}])
        op={"op":"equip","armor":"","helped_by":"companion"}
        with self.assertRaisesRegex(ValueError,"明确"):r.apply(self.s,[op],user_request="我脱下链甲")
        for text in ("我不让同伴帮我脱下链甲。","同伴帮我拿着长剑，我独自卸甲。"):
            with self.assertRaisesRegex(ValueError,"明确"):r.apply(self.s,[op],user_request=text)
        self.s["party"]["companion"]["travel_location"]="山的另一侧"
        with self.assertRaisesRegex(ValueError,"同一地点"):r.apply(self.s,[op],user_request="同伴帮我脱下链甲")
        self.s["party"]["companion"].pop("travel_location")
        actual=armor.checkpoint("同伴帮我脱下链甲。",self.s,self.world)
        self.assertEqual(self.s["minutes"],2.5);self.assertFalse(self.card["armor"])
        self.assertIn("2.5"," ".join(actual["outcomes"]))
        self.assertIn("时间可以减半","".join("".join(actual["plan"]["verified"][0]["quote"].split())))

    def test_shield_uses_action_only_and_cannot_create_second_hand(self):
        self.field();self.equip(off="")
        action=self.s["combat"]["budgets"]["hero"]
        self.assertEqual(action["action"],0);self.assertFalse(action.get("drawn"))
        self.assertFalse(self.card["shield"]);self.assertEqual(self.s["minutes"],0)
        self.equip(main="")
        with self.assertRaises(ValueError):self.equip(off="盾牌")
        with self.assertRaises(ValueError):self.equip(off="盾牌",shield=False)
        with self.assertRaises(ValueError):self.equip(main="盾牌")

    def test_paired_draw_and_stow_cost_for_identical_and_distinct_weapons(self):
        for feat in (False,True):
            for other in ("长剑","匕首","巨斧"):
                with self.subTest(feat=feat,other=other):
                    self.setUp()
                    self.card["inventory"].update({"长剑":2,"匕首":1,"巨斧":1})
                    if feat:self.card["feats"].append("双持客")
                    self.equip(main="",off="")
                    for main,off in (("长剑",other),("","")):
                        self.field()
                        self.equip(main=main,off=off)
                        budget=self.s["combat"]["budgets"]["hero"]
                        self.assertTrue(budget["drawn"])
                        self.assertEqual(budget["action"],int(feat and other!="巨斧"))

    def test_chat_draw_and_stow_with_source_and_action_receipt(self):
        self.card["feats"].append("双持客")
        self.equip(main="",off="")
        self.field()
        self.card["inventory"]["长剑"]=1
        refused=armor.checkpoint("我拔出两把长剑",self.s,self.world)
        self.assertIn("足够",refused["fixed_reply"])
        self.assertFalse(self.s["combat"]["budgets"]["hero"].get("drawn"))
        self.card["inventory"]["长剑"]=2
        self.assertIsNone(armor.checkpoint("我拔出两把长剑，然后向同伴致意",self.s,self.world))
        draw=armor.checkpoint("我同时拔出两把长剑",self.s,self.world)
        self.assertIn("phb:r165-1681",draw["plan"]["citations"])
        self.assertIn("1 次免费物品互动、0 个动作","".join(draw["outcomes"]))
        stow=armor.checkpoint("我一起收起两把长剑",self.s,self.world)
        self.assertIn("0 次免费物品互动、1 个动作","".join(stow["outcomes"]))
        self.assertEqual(self.card["hands"],{"main":"","off":""})

    def test_transfer_one_of_two_equipped_copies_updates_ac_and_pack(self):
        self.card["inventory"]["长剑"]=3
        self.card["feats"].append("双持客")
        self.equip(main="长剑",off="长剑")
        paired_ac=self.card["ac"]
        give={"op":"item","item":"长剑","quantity":-1,"reason":"将一把长剑交给守卫"}
        r.apply(self.s,[give])
        self.assertEqual(self.card["ac"],paired_ac)
        r.apply(self.s,[give])
        self.assertEqual(self.card["hands"],{"main":"长剑","off":""})
        view=player_catalog.view(self.card)
        self.assertEqual(view["ac"],paired_ac-1)
        sword=next(item for item in view["equipment_view"]["items"] if item["name"]=="长剑")
        self.assertEqual((sword["quantity"],sword["equipped"]),(1,["主手"]))

    def test_pair_chat_replay_and_saved_hands(self):
        self.card["inventory"]["长剑"]=2
        self.card["feats"].append("双持客")
        self.equip(main="",off="")
        self.field()
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"game.db")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(self.world)))
            turn=str(uuid.uuid4())
            with patch("dm.deepseek.ask",side_effect=AssertionError("explicit equipment request")):
                first=campaign.run(turn,"我同时拔出两把长剑。")
                retry=campaign.run(turn,"我同时拔出两把长剑。")
            self.assertEqual(first["messages"],retry["messages"])
            message=first["messages"][-1]
            self.assertEqual(message["stats"]["calls"],0)
            self.assertIn("phb:r165-1681",[source["id"] for source in message["evidence"]])
            self.assertIn("1 次免费物品互动、0 个动作",message["text"])
            with campaign.connection() as db:
                saved,_=campaign.game(db)
            self.assertEqual(saved["party"]["hero"]["hands"],{"main":"长剑","off":"长剑"})
            self.assertEqual(saved["combat"]["budgets"]["hero"]["action"],1)

    def test_combat_partial_work_rounds_and_full_don_required_for_ac(self):
        self.equip(armor="");start_ac=self.card["ac"];self.field()
        for i in range(1,11):
            self.s["combat"]["round"]=i
            self.s["combat"]["budgets"]["hero"]=r.budget_for(self.card)
            self.equip(armor="皮甲")
            if i<10:
                self.assertEqual(self.card["ac"],start_ac)
                self.assertEqual(self.card["armor_progress"]["rounds"],i)
                self.assertEqual(player_catalog.view(self.card)["equipment_view"]["dressing"]["required"],10)
        self.assertEqual(self.card["armor"],"皮甲");self.assertNotIn("armor_progress",self.card)
        self.assertGreater(self.card["ac"],start_ac)

    def test_interrupted_dressing_never_grants_unearned_ac(self):
        self.equip(armor="");self.field()
        self.equip(armor="板甲")
        self.s["combat"]["round"]+=2;self.s["combat"]["budgets"]["hero"]=r.budget_for(self.card)
        self.equip(armor="板甲");self.assertEqual(self.card["armor_progress"]["rounds"],1)
        stopped=armor.checkpoint("我停止穿脱甲。",self.s,self.world)
        self.assertTrue(stopped);self.assertFalse(self.card.get("armor_progress"));self.assertFalse(self.card["armor"])

    def test_body_bonuses_and_clock_expiry_apply_at_end(self):
        self.equip(armor="")
        self.card["effects"]=[{"name":"法师护甲","source":"法师护甲","until":480}]
        seen=[];clock=r.clock
        def observe(state,elapsed):
            seen.append((state["party"]["hero"]["armor"],elapsed))
            clock(state,elapsed)
        with patch("engine.initiative.clock",side_effect=observe):self.equip(armor="板甲")
        self.assertEqual(seen,[("",10)])
        self.assertNotIn("法师护甲",r.effects.effect_names(self.card))

    def test_sheet_matches_dice_speed_stealth_and_training_actual_armor(self):
        self.card["abilities"]["str"]=8
        self.assertEqual(r.effects.speed(self.card),20)
        prop=armor.profile(self.card,"链甲")["properties"]
        self.assertIn("降低 10 尺",prop);self.assertIn("隐匿",prop)
        self.card["inventory"]["+1 鳞甲"]=1;self.equip(armor="+1 鳞甲")
        self.assertTrue(r.feat_rules.check_flags(self.card,{"skill":"隐匿"},"dex",False)[1])
        self.card["feats"].append("中甲大师")
        self.assertFalse(r.feat_rules.check_flags(self.card,{"skill":"隐匿"},"dex",False)[1])
        self.assertIn("中甲大师免除",armor.profile(self.card,"+1 鳞甲")["properties"])
        from dm import player_catalog
        self.card["abilities"]["dex"]=16
        result=player_catalog.equipment_query("我的 AC 是多少？",self.s,{})
        self.assertIn("敏捷（最高 +3） +3",result["fixed_reply"])
        self.assertIn("phb:r168-609",[p["id"] for p in result["evidence"]])
        self.card["armor_training"]=[]
        self.assertIn("不能施法",armor.profile(self.card,"+1 鳞甲")["properties"])
        with self.assertRaisesRegex(ValueError,"无熟练"):r.check_spell_components(self.card,"法师",{},None)
        r.apply(self.s,[{"op":"create","actor":"companion","class":"战士","race":"丘陵矮人","name":"山灰","background":"士兵"}])
        dwarf=self.s["party"]["companion"];dwarf["abilities"]["str"]=8;dwarf["inventory"]["板甲"]=1
        self.equip(actor="companion",armor="板甲");dwarf=self.s["party"]["companion"]
        self.assertIn("矮人速度不受重甲影响",armor.profile(dwarf,"板甲")["properties"])
        self.assertEqual(r.effects.speed(dwarf),25)

    def test_chat_specific_weapon_assignment_legacy_hands_and_additional_time(self):
        self.card.pop("hands");self.equip(armor="链甲")
        self.assertEqual(self.card["hands"],{"main":"","off":"盾牌"})
        ck=armor.checkpoint("让主角「灰岩」将长剑换至主手。",self.s,self.world)
        self.assertTrue(ck);self.assertEqual(self.card["hands"]["main"],"长剑")
        plan={"ops":[{"op":"equip","armor":"皮甲"},{"op":"advance","minutes":6}]}
        with self.assertRaisesRegex(ValueError,"直接计时"):campaign.reconcile_action_time(plan,"我穿上皮甲")
        plan["ops"][1]["additional_for"]="另外等待六分钟"
        campaign.reconcile_action_time(plan,"我穿上皮甲，另外等待六分钟")

    def test_explicit_slot_changes_and_duplicate_weapons_have_separate_hands(self):
        self.card["inventory"]["长剑"]=2
        ck=armor.checkpoint("我将长剑换至副手。",self.s,self.world)
        self.assertTrue(ck);self.assertEqual(self.card["hands"],{"main":"长剑","off":"长剑"})
        stopped=armor.checkpoint("我收起主手的长剑。",self.s,self.world)
        self.assertTrue(stopped);self.assertEqual(self.card["hands"],{"main":"","off":"长剑"})
        worn=armor.checkpoint("我将盾牌换至副手。",self.s,self.world)
        self.assertTrue(worn);self.assertEqual(self.card["hands"],{"main":"","off":"盾牌"})

