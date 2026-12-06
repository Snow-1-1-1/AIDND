from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import gnome_chat
from books import library
from engine import trade as library_trade
from engine import rules as r
from engine import rules_gnomes as g

def game(race="岩侏儒",materials=4):
    s=r.initial();s["scene_location"]="工坊"
    r.apply(s,[{"op":"create","name":"榫眼","race":race,"class":"战士","background":"公会工匠","background_gear":"修理工具"}])
    if materials:s["party"]["hero"]["inventory"][g.MATERIAL]=materials
    return s

def act(s,mode,kind="音乐盒",**opts):
    op={"op":"tinker","mode":mode,"kind":kind} if mode=="build" else {"op":"tinker","mode":mode,"device":kind}
    return r.apply(s,[{**op,**opts}])

class Gnomes(unittest.TestCase):
    def test_prerequisites_are_materials_tools_time_and_race_not_spare_coins(self):
        s=game(materials=0)
        with self.assertRaises(ValueError):
            r.apply(s,[{"op":"item","item":g.MATERIAL,"quantity":1,"reason":"自称带有一份材料"}],user_request="我原本就有发条材料，补记一下。")
        for missing in (g.MATERIAL,"修理工具","race","先攻"):
            if missing==g.MATERIAL:pass
            elif missing=="修理工具":
                s["party"]["hero"]["inventory"][g.MATERIAL]=1;s["party"]["hero"]["inventory"].pop("修理工具")
            elif missing=="race":
                s["party"]["hero"]["inventory"]["修理工具"]=1;s["party"]["hero"]["race"]="森林侏儒"
            else:s["party"]["hero"]["race"]="岩侏儒";s["combat"]["active"]=True
            prior=deepcopy(s)
            with self.assertRaises(ValueError):act(s,"build")
            self.assertEqual(s,prior)

    def test_three_maintenance_expiry_rebuild_and_no_duplicate_recovery(self):
        s=game()
        for k in g.KINDS:act(s,"build",k)
        self.assertEqual(s["minutes"],180)
        with self.assertRaisesRegex(ValueError,"三个"):act(s,"build")
        act(s,"maintain","音乐盒")
        r.clock(s,1500-s["minutes"])
        self.assertFalse(g.devices(s)[0]["active"]);self.assertTrue(g.devices(s)[2]["active"])
        self.assertEqual(s["party"]["hero"]["inventory"][g.MATERIAL],2)
        g.service(s);self.assertEqual(s["party"]["hero"]["inventory"][g.MATERIAL],2)
        act(s,"build","发条玩具");reloaded=json.loads(json.dumps(s))
        self.assertEqual(g.visible(reloaded,"hero"),g.visible(s,"hero"))
        r.clock(reloaded,1680-reloaded["minutes"]);self.assertFalse(g.devices(reloaded)[2]["active"])

    def test_toy_direction_real_combat_round_and_ground_expiry(self):
        s=game();act(s,"build","发条玩具",design="青蛙")
        r.apply(s,[{"op":"spawn","monster":"地精","id":"g"},{"op":"start_combat","actors":["hero","g"]}])
        while s["combat"]["order"][s["combat"]["index"]]!="hero":r.apply(s,[{"op":"turn"}])
        with patch("engine.checks.dice",return_value=2):
            act(s,"place","发条玩具")
            pos=s["ground_items"][0]["position"]
            for _ in range(len(s["combat"]["order"])):r.apply(s,[{"op":"turn"}])
        self.assertEqual(s["ground_items"][0]["position"],pos+5)
        self.assertEqual(g.devices(s)[0]["steps"],1)
        s["scene_location"]="另一处";s["combat"]["active"]=False;r.clock(s,1440)
        self.assertEqual(s["ground_items"][0]["item"],g.MATERIAL);self.assertEqual(s["ground_items"][0]["location"],"工坊")
        self.assertEqual(s["party"]["hero"]["inventory"][g.MATERIAL],3)
        with self.assertRaises(ValueError):r.apply(s,[{"op":"tinker","mode":"collect"}])
        s["scene_location"]="工坊";r.apply(s,[{"op":"tinker","mode":"collect"}])
        self.assertEqual(s["party"]["hero"]["inventory"][g.MATERIAL],4)
        with self.assertRaises(ValueError):r.apply(s,[{"op":"tinker","mode":"collect"}])

    def test_fixed_tune_close_reopen_and_actual_song_end(self):
        s=game();act(s,"build",design="溪水",song_minutes=2)
        act(s,"open");r.clock(s,1);self.assertTrue(g.visible(s,"hero")[0]["playing"])
        act(s,"close");self.assertTrue(g.devices(s)[0]["active"])
        act(s,"open");r.clock(s,2);self.assertFalse(g.visible(s,"hero")[0]["playing"])
        act(s,"dismantle");self.assertFalse(g.visible(s,"hero"));self.assertEqual(s["party"]["hero"]["inventory"][g.MATERIAL],4)
        with self.assertRaisesRegex(ValueError,"重做同款"):act(s,"restart")
        act(s,"rebuild");fresh=g.devices(s)[-1]
        self.assertEqual((fresh["design"],fresh["song_minutes"]),("溪水",2));self.assertNotEqual(fresh["id"],g.devices(s)[0]["id"])

    def test_fire_starter_real_target_time_budget_and_rollback(self):
        s=game();act(s,"build","打火机")
        old=deepcopy(s)
        with self.assertRaises(ValueError):act(s,"ignite","打火机",subject="虚构的敌营")
        self.assertEqual(s,old)
        r.apply(s,[{"op":"equip","main":"","off":"","shield":False}])
        out=act(s,"ignite","打火机",subject="火把")
        self.assertTrue(any("点" in line for line in out));self.assertEqual(s["party"]["hero"]["inventory"]["点燃的火把"],1)
        self.assertTrue(any(obj["minor_facts"].get("lit") for obj in s["light_objects"].values()))
        with self.assertRaisesRegex(ValueError,"同一个"):
            r.apply(s,[{"op":"tinker","mode":"dismantle","device":"打火机"},{"op":"item","item":g.MATERIAL,"quantity":1}])

    def test_small_object_ac_hp_and_dismantling_returns_single_material(self):
        s=game();act(s,"build","打火机");act(s,"place","打火机")
        with patch("engine.checks.dice",return_value=19):act(s,"strike","打火机")
        d=g.devices(s)[0]
        self.assertEqual((d["ac"],d["hp"],d["active"]),(5,0,False));self.assertEqual(s["ground_items"][0]["item"],g.MATERIAL)
        with self.assertRaises(ValueError):act(s,"dismantle","打火机")

    def test_trade_requires_local_witness_and_actually_pays(self):
        s=game(materials=0);merchant="织扣";witness=f"我卖你一份{g.MATERIAL}，10金币。"
        op={"op":"trade","side":"buy","item":g.MATERIAL,"merchant":merchant}
        with self.assertRaisesRegex(ValueError,"实际报价"):r.apply(s,[op])
        mismatch=witness.replace("，10金币","，14金币")
        with self.assertRaisesRegex(ValueError,"标称价值"):
            library_trade.record_offers(s,{"observations":f"{merchant}说：“{mismatch}”","location":"工坊","offers":[{"actor":"hero","item":g.MATERIAL,"lots":1,"amount_cp":1000,"side":"buy","merchant":merchant,"witness":mismatch}]},{"输入":"打听发条材料的价格。"})
        library_trade.record_offers(s,{"observations":f"{merchant}说：“{witness}”","location":"工坊","offers":[{"actor":"hero","item":g.MATERIAL,"lots":1,"amount_cp":1000,"side":"buy","merchant":merchant,"witness":witness}]},{"输入":"我询问发条材料的价格。"})
        parsed=gnome_chat.parse("我按刚才的报价买下一份发条材料。",s)
        self.assertEqual(parsed["quote_id"],s["market_offers"][0]["id"])
        r.apply(s,[parsed]);self.assertEqual(library_trade.balance(s["party"]["hero"]["inventory"]),500)
        act(s,"build")

    def test_small_beast_needs_real_target_and_grants_no_control_or_secret(self):
        s=game("森林侏儒");r.apply(s,[{"op":"spawn","id":"rat","monster":"老鼠"},{"op":"spawn","id":"wolf","monster":"狼"},{"op":"spawn","id":"g","monster":"地精"}])
        for target in ("wolf","g","虚构猫"):
            with self.assertRaises(ValueError):r.apply(s,[{"op":"gnome_speech","target":target,"message":"危险"}])
        base={"op":"gnome_speech","target":"rat","message":"你有看到什么？"}
        before=deepcopy(s["enemies"]);s["social_contacts"]={"rat":{"baseline":"友善"}}
        lines=r.apply(s,[base],travel_context={"origin":"工坊","web_terrain":["老鼠看见一只黑猫溜过。铁匠听到了暗门的口令。"]})
        self.assertIn("黑猫",lines[0]);self.assertNotIn("暗门",lines[0])
        self.assertEqual(s["enemies"],before)
        with self.assertRaisesRegex(ValueError,"简单"):r.apply(s,[{**base,"message":"告诉我所有秘密和密码。"}])
        r.apply(s,[{**base,"message":"跟我走。"}]);self.assertEqual(s["enemies"],before)
        s["enemies"]["rat"]["location"]="山谷"
        with self.assertRaises(ValueError):r.apply(s,[base])

    def test_scene_squirrel_needs_local_hands_and_own_witness(self):
        s=game("森林侏儒");op={"op":"gnome_speech","target":"松鼠","message":"你刚才听见了什么？"}
        ctx={"origin":"工坊","web_terrain":["脚边有一只松鼠。松鼠愿意回应。松鼠听见木门响了一声。"]}
        lines=r.apply(s,[op],travel_context=ctx);self.assertIn("木门响",lines[0])
        with self.assertRaises(ValueError):r.apply(s,[op],travel_context={**ctx,"web_terrain":ctx["web_terrain"]+["松鼠跑远了。"]})
        with self.assertRaises(ValueError):r.apply(s,[op],travel_context={**ctx,"origin":"他处"})
        self.assertFalse(s["enemies"])

    def test_lore_doubles_only_relevant_int_history_and_preserves_expertise(self):
        s=game();base={"op":"check","ability":"int","skill":"历史","reason":"魔法物品的历史","dc":15}
        for op,n in ((base,2),({**base,"reason":"镇里的历史"},0),({**base,"ability":"wis"},0)):
            r.apply(s,[op]);card=s["party"]["hero"]
            self.assertEqual("工匠学识" in s["rolls"][-1]["text"],bool(n))
            if n:self.assertEqual(s["rolls"][-1]["modifier"],r.mod(card,"int")+2*r.proficiency(card))

    def test_citations_and_non_action_qualification(self):
        s=game()
        for q in ("如果我做一个会攻击人的发条玩具呢？","查规则：音乐盒怎么做？","打开音乐盒，然后逃跑。"):
            self.assertIsNone(gnome_chat.parse(q,s))
        for ref in (g.ROCK,g.FOREST):self.assertEqual(library.read(ref)["start"],37)

    def test_gnome_cunning_real_spell_mental_save_not_physical_or_mundane(self):
        for race in ("岩侏儒","森林侏儒"):
            s=game(race);r.apply(s,[{"op":"spawn","monster":"地精","id":"g"}])
            for ability,context,expected in (("wis",{"spell_caster":"g"},1),("cha",{"spell_caster":"g"},1),
                                           ("int",{"spell_caster":"g"},1),("con",{"spell_caster":"g"},0),
                                           ("wis",{},0),("wis",{"spell_caster":"g","op":"check"},0)):
                r.d20(s,[],"豁免",0,13,actor_key="hero",save_ability=ability,context=context)
                self.assertEqual(s["rolls"][-1]["advantage"],expected)

    def test_chat_reloads_costs_and_same_id_just_once(self):
        from dm import campaign
        with TemporaryDirectory() as folder,patch.dict(os.environ,{"AIDM_SAVE":str(Path(folder)/"test.sqlite3"),"MODEX_REVIEWER_API_KEY":""}):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);s=game(materials=1);w["location"]=s["scene_location"]
                db.execute("update game set state=?,world=?",(campaign.dump(s),campaign.dump(w)))
            ident=str(uuid4());q="我花一个小时用修理工具制作一只青蛙形的发条玩具。"
            card=campaign.run(ident,q);again=campaign.run(ident,q)
            self.assertEqual(card,again);self.assertEqual(card["minutes"],60)
            self.assertEqual(card["party"]["hero"]["tinker_devices"][0]["design"],"青蛙")
            self.assertIn("修补匠",card["messages"][-1]["evidence"][0]["quote"])
            with campaign.connection() as db:
                s,w=campaign.game(db);self.assertEqual(len(g.devices(s)),1)
                self.assertEqual(s["minutes"],w["elapsed"]);self.assertNotIn(g.MATERIAL,s["party"]["hero"]["inventory"])
                self.assertEqual(db.execute("select count(*) from api_calls").fetchone()[0],0)

