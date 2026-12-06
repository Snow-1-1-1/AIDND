from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from dm import familiar_chat
from books import library
from dm import player_catalog
from engine import rules as r
from engine import rules_familiar as f
from tools.audit_spell_capabilities import fresh,level

LOT="10gp木炭、焚香与香草"


def seed():
    s=fresh("法师",[f.NAME,"电爪","法师护甲"]);s["scene_location"]="瞭望台"
    s["party"]["hero"]["inventory"].update({LOT:4,"黄铜盆":1})
    return s


def warlock(with_voice=False):
    s=fresh("邪术师");level(s);level(s,{"choices":{"魔契恩泽":["链之魔契"]}})
    if with_voice:
        level(s);level(s,{"choices":{"魔能祈唤":["缚主之音"]}})
    s["party"]["hero"]["inventory"].update({LOT:6,"黄铜盆":1})
    s["scene_location"]="瞭望台"
    return s


class FamiliarTests(unittest.TestCase):
    def setUp(self):
        self.s=seed();self.create={"op":"cast","spell":f.NAME,"form":"猫头鹰","spirit":"精类","ritual":True}

    def act(self,*ops):return r.apply(self.s,list(ops),[library.read(f.REF)])

    def familiar(self,mode,**kwargs):return self.act({"op":"familiar","mode":mode,**kwargs})

    def test_fractional_and_mixed_currency_reagents(self):
        inventory = {"法术书":1, "黄铜盆":1, "0.4pp木炭":1, "60sp焚香":1, "香草":1}
        card = self.s["party"]["hero"]
        card["inventory"] = {**inventory, "0.39999pp木炭":1}
        selected = [item for item in inventory if item != "0.4pp木炭"]
        before = deepcopy(self.s)
        with self.assertRaises(ValueError):
            self.act({**self.create,"materials":[*selected,"0.39999pp木炭"]})
        self.assertEqual(self.s,before)
        self.act({**self.create,"materials":list(inventory)})
        self.assertEqual(self.s["party"]["hero"]["inventory"],{
            **inventory,"0.4pp木炭":0,"60sp焚香":0,"香草":0,"0.39999pp木炭":1})

    def test_materials_and_ritual_or_slot(self):
        for lots,should in (({LOT:1,"黄铜盆":1},True),({"4gp木炭":1,"3gp焚香":1,"3gp香草":1,"黄铜盆":1},True),
                             ({"10gp木炭和焚香":1,"黄铜盆":1},False),({LOT:1},False),({"9gp木炭焚香与香草":1,"黄铜盆":1},False)):
            self.s=seed();c=self.s["party"]["hero"];c["inventory"]={"法术书":1,**lots}
            if should:
                self.act(self.create);c=self.s["party"]["hero"]
                self.assertEqual(sum(c["inventory"].values()),2);self.assertEqual(c["inventory"]["黄铜盆"],1)
                self.assertEqual((self.s["minutes"],c["slots"][0]),(70,2))
            else:
                before=deepcopy(self.s)
                with self.assertRaises(ValueError):self.act(self.create)
                self.assertEqual(self.s,before)
        self.s=seed();self.act({**self.create,"ritual":False})
        self.assertEqual((self.s["minutes"],self.s["party"]["hero"]["slots"][0]),(60,1))

    def test_forms_kinds_occupied_appearance_and_same_bond(self):
        for form,english in f.SHAPES.items():
            self.s=seed();self.act({**self.create,"form":form,"spirit":"邪魔","point":10})
            p=self.s["party"]["hero"]["familiar"];book=r.forms.profile(english.replace("_"," "))
            self.assertEqual((p["max_hp"],p["ac"],p["abilities"],p["creature_type"]),(book["hp"],book["ac"],book["abilities"],"邪魔"))
        first=p["bond_id"];self.act({**self.create,"form":"青蛙","spirit":"邪魔"})
        self.assertEqual(first,self.s["party"]["hero"]["familiar"]["bond_id"])
        for change in ({"form":"狼"},{"spirit":"新神"},{"point":11},{"point":0}):
            with self.assertRaises(ValueError):self.act({**self.create,"spirit":"邪魔",**change})
        self.assertEqual(len(f.units(self.s)),1)

    def test_elevated_owner_appears_and_recalls_into_unoccupied_space(self):
        self.s["scene_positions"]={"瞭望台":{"hero":[0,0,40]}}
        self.act(self.create)
        self.assertEqual(f.point(self.s,"hero_familiar"),[5,0,40])
        self.familiar("pocket")
        before=deepcopy(self.s)
        for spot in ([0,0,40],[0,0,71]):
            with self.assertRaises(ValueError):self.familiar("return",point=spot)
            self.assertEqual(self.s,before)
        self.familiar("return",point=[0,18,64])
        self.assertEqual(f.point(self.s,"hero_familiar"),[0,18,64])

    def test_flight_to_measured_point_preserves_height_after_reload(self):
        import json
        self.s["scene_positions"]={"瞭望台":{"hero":[0,0,40]}}
        self.act(self.create)
        start=self.s["minutes"]
        move={"action":"move","mode":"fly"}
        self.familiar("order",order={**move,"point":[5,36,88]})
        self.s=json.loads(json.dumps(self.s))
        self.assertEqual(f.point(self.s,"hero_familiar"),[5,36,88])
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):self.familiar("order",order={**move,"point":[5,36,149]})
        self.assertEqual(self.s,before)
        self.familiar("order",order={**move,"feet":-5})
        self.assertEqual(f.point(self.s,"hero_familiar"),[0,36,88])
        self.assertAlmostEqual(self.s["minutes"]-start,.2)

    def test_aerial_help_requires_a_measured_target(self):
        self.act(self.create,{"op":"spawn","monster":"地精","id":"guard"})
        pos=self.s["scene_positions"]["瞭望台"]
        pos.update(hero=[0,0,40],hero_familiar=[3,0,44])
        self.familiar("order",order={"action":"help","ally":"hero","skill":"察觉"})
        for spot in (None,[3,0,50],[6,0,48]):
            pos=self.s["scene_positions"]["瞭望台"]
            if spot is None:pos.pop("guard",None)
            else:pos["guard"]=spot
            order={"action":"help","ally":"hero","target":"guard"}
            if spot==[6,0,48]:
                self.familiar("order",order=order)
                self.assertEqual(self.s["party"]["hero"]["familiar"]["beast_help"]["target"],"guard")
            else:
                before=deepcopy(self.s)
                with self.assertRaisesRegex(ValueError,"五尺"):self.familiar("order",order=order)
                self.assertEqual(self.s,before)

    def test_help_consumed_only_by_the_promised_skill_check(self):
        self.act(self.create)
        order={"action":"help","skill":"察觉","ally":"hero"}
        for invalid in ({**order,"target":"hero"},{**order,"ally":"hero_familiar"}):
            before=deepcopy(self.s)
            with self.assertRaises(ValueError):self.familiar("order",order=invalid)
            self.assertEqual(self.s,before)
        self.familiar("order",order=order)
        self.assertIn("察觉检定具有优势",campaign.public_party(self.s)["hero"]["familiar"]["active_help"])
        for kwargs,advantage in (({"attack":True},0),({"save_ability":"wis"},0),
                                 ({"context":{"skill":"调查"}},0),({"context":{"skill":"察觉"}},1),
                                 ({"context":{"skill":"察觉"}},0)):
            r.d20(self.s,[],"协助判定",0,10,actor_key="hero",**kwargs)
            self.assertEqual(self.s["rolls"][-1]["advantage"],advantage)
        self.assertIsNone(campaign.public_party(self.s)["hero"]["familiar"]["active_help"])

    def test_exploration_help_expires_after_reload_and_pocket(self):
        import json
        self.act(self.create)
        order={"action":"help","skill":"察觉","ally":"hero"}
        self.familiar("order",order=order)
        self.s=json.loads(json.dumps(self.s))
        pet=self.s["party"]["hero"]["familiar"]
        r.clock(self.s,.09)
        self.assertIn("beast_help",pet)
        r.clock(self.s,.01)
        self.assertNotIn("beast_help",pet)
        self.familiar("order",order=order)
        self.familiar("pocket")
        self.familiar("return",point=5)
        self.assertNotIn("beast_help",self.s["party"]["hero"]["familiar"])

    def test_pocket_recall_vanish_and_release(self):
        self.act(self.create);bond=self.s["party"]["hero"]["familiar"]["bond_id"]
        self.familiar("pocket")
        self.assertEqual(f.sheet(self.s,"hero")["presence"],"pocket")
        with self.assertRaises(ValueError):self.familiar("return",point=31)
        with self.assertRaises(ValueError):self.familiar("return",point=0)
        self.familiar("return",point=-30)
        self.assertEqual(f.point(self.s,"hero_familiar"),-30)
        r.harm(self.s,"hero_familiar",1,[],nonlethal=True)
        self.assertEqual(f.sheet(self.s,"hero")["presence"],"vanished");self.assertFalse(self.s.get("ground_items"))
        with self.assertRaises(ValueError):self.familiar("return",point=5)
        self.act(self.create)
        self.assertEqual(self.s["party"]["hero"]["familiar"]["bond_id"],bond)
        self.familiar("release",permanent=True)
        with self.assertRaises(ValueError):self.familiar("return")
        self.act(self.create)
        self.assertNotEqual(self.s["party"]["hero"]["familiar"]["bond_id"],bond)

    def test_link_senses_reach_and_turn_boundary(self):
        self.act(self.create);self.familiar("senses");self.assertIn("目盲",r.conditions.all_names(self.s["party"]["hero"]))
        self.assertIn("120",f.sheet(self.s,"hero")["senses"])
        self.familiar("order",order={"action":"move","mode":"fly","feet":60})
        self.assertFalse(f.sheet(self.s,"hero")["linked_senses"])
        self.familiar("order",order={"action":"move","mode":"fly","feet":35});self.familiar("telepathy")
        self.familiar("order",order={"action":"move","mode":"fly","feet":1})
        with self.assertRaises(ValueError):self.familiar("telepathy")
        with self.assertRaises(ValueError):self.familiar("senses")

    def test_borrowed_perception_body_and_creature_eyes(self):
        self.act(self.create);self.familiar("senses")
        check={"op":"check","skill":"察觉","sense":"视觉","dc":8,"reason":"观察已可见的标记"}
        self.act(check)
        self.assertTrue(self.s["rolls"][-1].get("automatic"))
        with patch("engine.checks.dice",side_effect=[1,18]):
            self.act({**check,"via_familiar":True})
        self.assertEqual(self.s["rolls"][-1]["advantage"],1)
        self.familiar("pocket")
        with self.assertRaises(ValueError):self.act({**check,"via_familiar":True})

    def test_only_actual_warlock_boon_qualifies_for_special_forms(self):
        with self.assertRaises(ValueError):self.act({**self.create,"form":"伪龙"})
        self.s=warlock();old=None
        for form in f.SPECIAL:
            self.act({**self.create,"form":form});p=self.s["party"]["hero"]["familiar"]
            if old:self.assertEqual(old,p["bond_id"])
            old=p["bond_id"];self.assertTrue(p["attacks"])
        book=self.s["party"]["hero"];before=sum(book["slots"])
        self.act({**self.create,"form":"小魔鬼","ritual":False})
        self.assertEqual(sum(self.s["party"]["hero"]["slots"]),before-1)

    def test_missing_wizard_book_distinguishes_ritual_slot_and_pact(self):
        self.s=fresh("法师",["侦测魔法"]);c=self.s["party"]["hero"]
        c["inventory"].pop("法术书",None)
        row=next(sp for sp in player_catalog.spellbook(c) if sp["name"]=="侦测魔法")
        self.assertTrue(row["available"]);self.assertFalse(row["ritual"])
        self.assertIn("法师仪式须持法术书",row["labels"])
        with self.assertRaisesRegex(ValueError,"法术书"):self.act({"op":"cast","spell":"侦测魔法","ritual":True})
        self.act({"op":"cast","spell":"侦测魔法"})
        self.assertEqual(self.s["party"]["hero"]["slots"][0],1)
        self.s=warlock();c=self.s["party"]["hero"];c["inventory"].pop("法术书",None)
        row=next(sp for sp in player_catalog.spellbook(c) if sp["name"]==f.NAME)
        self.assertTrue(row["ritual"]);self.act(self.create)

    def test_voice_across_verified_planes_and_touch_keeps_100_feet(self):
        self.s=warlock(True);self.act({**self.create,"form":"猫头鹰"})
        self.s["scene_positions"]["瞭望台"]["hero_familiar"]=105
        self.familiar("telepathy")
        self.assertFalse(f.sheet(self.s,"hero")["within_100"]);self.assertTrue(f.sheet(self.s,"hero")["within_link"])
        with self.assertRaises(ValueError):self.familiar("voice",message="我在这里")
        self.familiar("senses");self.assertIn("我在这里","".join(self.familiar("voice",message="我在这里")))
        with self.assertRaises(ValueError):f.delivery(self.s,"hero",{"via_familiar":True,"target":"hero"},{"distance":"触及"},[])
        self.s["scene_location"]="旧城";self.s["scene_positions"]["旧城"]={"hero":0}
        with self.assertRaises(ValueError):self.familiar("telepathy")
        r.apply(self.s,[{"op":"familiar","mode":"telepathy"}],travel_context={"last_scene":"旧城位于物质位面。瞭望台同处于物质位面。"})
        self.s["location_planes"]["旧城"]="阴影位面"
        with self.assertRaises(ValueError):self.familiar("telepathy")
        self.s=warlock(False);self.act({**self.create,"form":"伪龙"});self.familiar("senses")
        with self.assertRaises(ValueError):self.familiar("voice",message="我在这里")

    def test_chain_attack_costs_owner_attack_and_familiar_reaction(self):
        self.s=warlock();self.act({**self.create,"form":"夸赛魔"})
        self.act({"op":"spawn","id":"ogre","monster":"食人魔"})
        with patch("engine.checks.dice",side_effect=[20,1,5]):
            self.act({"op":"start_combat","actors":["hero","ogre"],"positions":{"hero":0,"hero_familiar":30,"ogre":35}})
        card=self.s["enemies"]["ogre"];hp=card["hp"]
        with patch("engine.checks.dice",side_effect=[18,3,1,2,2]):
            self.familiar("chain_attack",target="ogre",weapon="爪击(野兽形态时为啃咬)")
        card=self.s["enemies"]["ogre"];b=self.s["combat"]["budgets"]
        self.assertEqual((b["hero"]["action"],b["hero_familiar"]["reaction"],b["hero_familiar"]["action"]),(0,0,1))
        self.assertEqual(card["hp"],hp-10);self.assertIn("中毒",r.conditions.all_names(card))
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):self.familiar("chain_attack",target="ogre")
        self.assertEqual(before,self.s)
        with self.assertRaises(ValueError):self.act({"op":"attack","actor":"hero_familiar","action":"reaction","target":"ogre"})

    def battle(self):
        self.act(self.create,{"op":"spawn","id":"guard","monster":"地精"})
        with patch("engine.checks.dice",side_effect=[19,5,11]):
            self.act({"op":"start_combat","actors":["hero","guard"],"positions":{"hero":0,"guard":35,"hero_familiar":30}})
        self.assertEqual(self.s["combat"]["order"],["hero","hero_familiar","guard"])

    def test_independent_initiative_commands_and_attacks(self):
        self.battle();self.familiar("order",order={"action":"move","feet":5,"mode":"fly"})
        self.familiar("senses")
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["action"],0)
        self.act({"op":"turn"})
        p=f.npc_turn(self.s,"hero_familiar")
        self.act(*p)
        self.assertEqual(f.point(self.s,"hero_familiar"),35)
        self.assertEqual(self.s["combat"]["budgets"]["hero_familiar"]["action"],1)
        with self.assertRaises(ValueError):self.act({"op":"attack","actor":"hero_familiar","target":"guard"})
        self.familiar("act",actor="hero_familiar",order={"action":"help","ally":"hero","target":"guard"})
        self.act({"op":"turn"},{"op":"turn"})
        self.assertFalse(f.sheet(self.s,"hero")["linked_senses"])

    def test_familiar_dodge_grants_dexterity_save_advantage(self):
        self.battle()
        self.act({"op":"turn"},{"op":"use","actor":"hero_familiar","name":"回避"})
        self.act({"op":"check","actor":"hero_familiar","save":True,"ability":"dex","dc":12})
        self.assertEqual(self.s["rolls"][-1]["advantage"],1)

    def test_delivered_touch_attack_position_modifier_and_reaction(self):
        self.battle();cast={"op":"cast","spell":"电爪","target":"guard","via_familiar":True}
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):self.act({**cast,"spell":"法师之手"})
        with self.assertRaises(ValueError):self.act({**cast,"via_familiar":False})
        with self.assertRaisesRegex(ValueError,"本人"):self.act({**cast,"death_touch":True})
        self.assertEqual(before,self.s)
        with patch("engine.checks.dice",return_value=12):self.act(cast)
        roll=next(v for v in reversed(self.s["rolls"]) if v.get("reason")=="电爪" or "电爪" in v.get("text","") and "d20" in v.get("text",""))
        self.assertEqual(roll["total"],12+r.mod(self.s["party"]["hero"],"int")+2)
        self.assertEqual(self.s["combat"]["budgets"]["hero_familiar"]["reaction"],0)
        self.s["combat"]["budgets"]["hero"]["action"]=1
        with self.assertRaises(ValueError):self.act(cast)

    def test_familiar_delivers_cleric_healing_from_wizard_bond(self):
        level(self.s,{"class":"牧师","subclass":"生命领域"})
        self.battle()
        self.s["enemies"]["guard"]["hp"]=1
        op={"op":"cast","spell":"疗伤术","spell_class":"牧师","target":"guard"}
        for extra in ({},{"via_familiar":True,"cover":"total"}):
            before=deepcopy(self.s)
            with self.assertRaises(ValueError):self.act({**op,**extra})
            self.assertEqual(self.s,before)
        slots=self.s["party"]["hero"]["slots"][0]
        out=self.act({**op,"via_familiar":True})
        self.assertTrue(any("魔宠使用反应传递疗伤术" in line for line in out))
        self.assertGreater(self.s["enemies"]["guard"]["hp"],1)
        self.assertEqual(self.s["party"]["hero"]["slots"][0],slots-1)
        self.assertEqual(self.s["combat"]["budgets"]["hero_familiar"]["reaction"],0)
        self.assertEqual(self.s["combat"]["budgets"]["hero_familiar"]["action"],1)

    def test_remote_object_touch_and_attack_with_remaining_extra_attack(self):
        self.s=fresh("法师",[f.NAME,"光亮术"]);self.s["scene_location"]="洞外"
        self.s["party"]["hero"]["inventory"].update({LOT:1,"黄铜盆":1})
        self.act(self.create);self.familiar("order",order={"action":"move","mode":"fly","feet":40})
        self.s["ground_items"]=[{"item":"石子","location":"洞外","position":47,"quantity":1}]
        op={"op":"cast","spell":"光亮术","via_familiar":True,"object":{"name":"石子","extent":1}}
        original=deepcopy(self.s)
        with self.assertRaises(ValueError):self.act({**op,"path":{"石子":{"barriers":[{"material":"木","inches":2}]}}})
        self.assertEqual(original,self.s);self.act(op)
        self.assertEqual(next(x for x in self.s["light_objects"].values() if x["name"]=="石子")["point"],47)
        self.s=warlock();self.act({**self.create,"form":"伪龙"},{"op":"spawn","id":"guard","monster":"食人魔"})
        with patch("engine.checks.dice",side_effect=[20,1,5]):
            self.act({"op":"start_combat","actors":["hero","guard"],"positions":{"hero":0,"hero_familiar":30,"guard":35}})
        self.s["combat"]["budgets"]["hero"].update(action=0,attacks=1)
        with patch("engine.checks.dice",side_effect=[1]):self.familiar("chain_attack",target="guard",weapon="啃咬")
        b=self.s["combat"]["budgets"]
        self.assertEqual((b["hero"]["attacks"],b["hero_familiar"]["reaction"]),(0,0))

    def test_pact_reaction_through_sqlite_chat(self):
        self.s=warlock();self.act({**self.create,"form":"伪龙"},{"op":"spawn","id":"ogre","monster":"食人魔"})
        with patch("engine.checks.dice",side_effect=[20,1,5]):self.act({"op":"start_combat","actors":["hero","ogre"],"positions":{"hero":0,"hero_familiar":30,"ogre":35}})
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,AIDM_SAVE=str(Path(d)/"chain.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w.update(location="瞭望台",elapsed=self.s["minutes"]);db.execute("update game set state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            with patch("dm.deepseek.ask",side_effect=AssertionError("真先攻回合内的明确代攻应本地结算")),patch("engine.checks.dice",side_effect=[18,3]):
                answer=campaign.run(str(uuid4()),"我在攻击动作中放弃一次攻击，让魔宠用反应对食人魔发动啃咬。")
            saved=answer["messages"][-1]
            self.assertEqual(saved["stats"]["calls"],0);self.assertIn("啃咬",saved["text"])
            self.assertIn(f.CHAIN_REF,{e["id"] for e in saved["evidence"]})
            with campaign.connection() as db:
                state,_=campaign.game(db);budgets=state["combat"]["budgets"]
                self.assertEqual((budgets["hero"]["action"],budgets["hero_familiar"]["reaction"],budgets["hero_familiar"]["action"]),(0,0,1))
                self.assertEqual(state["enemies"]["ogre"]["hp"],self.s["enemies"]["ogre"]["hp"]-5)

    def test_dodge_order_through_sqlite_chat(self):
        self.battle()
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,AIDM_SAVE=str(Path(d)/"game.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,world=campaign.game(db)
                world.update(location="瞭望台",elapsed=self.s["minutes"])
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(world)))
            result=campaign.run(str(uuid4()),"我让我的魔宠在自己的回合采取回避动作。")
            reply=result["messages"][-1]
            self.assertEqual(reply["stats"]["calls"],0)
            self.assertIn("自己的先攻回合",reply["text"])
            with campaign.connection() as db:state,_=campaign.game(db)
            self.assertEqual(f.units(state)["hero_familiar"]["orders"],[{"action":"dodge"}])
            self.assertEqual(campaign.public_party(state)["hero"]["familiar"]["pending_orders"],["回避"])
            ended=deepcopy(state)
            r.apply(ended,[{"op":"end_combat"}])
            self.assertNotIn("orders",f.units(ended)["hero_familiar"])
            self.assertEqual(state["rolls"],self.s["rolls"])
            r.apply(state,[{"op":"turn"}])
            r.apply(state,f.npc_turn(state,"hero_familiar"))
            self.assertEqual(campaign.public_party(state)["hero"]["familiar"]["pending_orders"],[])
            r.apply(state,[{"op":"check","actor":"hero_familiar","save":True,"ability":"dex","dc":12}])
            self.assertEqual(state["rolls"][-1]["advantage"],1)

    def test_remote_view_cannot_borrow_master_scene_or_private_npc_facts(self):
        self.s=warlock(True);self.act(self.create)
        self.s["scene_location"]="旧城"
        ctx={"当前地点":"旧城","此处原模组与实际变化":{"密门":"主人的房间"},"_prior_secrets":{"暗号":"不应出现"},
             "主线与人物":{"幕后动机":"不应出现"},"世界档案":[{"location":"瞭望台","visible":True,"text":"台上有旗"},
             {"location":"瞭望台","visible":False,"text":"旗杆有暗格"}],"资料摘录":[{"kind":"campaign","text":"房间幕后"},
             {"kind":"phb","text":"感官条款"}]}
        scoped=familiar_chat.vantage(ctx,{"ops":[{"op":"check","via_familiar":True}]},self.s)
        self.assertEqual(scoped["魔宠借感官"]["观察位置"],"瞭望台")
        self.assertEqual(scoped["世界档案"],[{"location":"瞭望台","visible":True,"text":"台上有旗"}])
        self.assertNotIn("此处原模组与实际变化",scoped);self.assertNotIn("旗杆有暗格",str(scoped))

    def test_sqlite_real_chat_and_reload(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,AIDM_SAVE=str(Path(d)/"game.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w["location"]="瞭望台";db.execute("update game set state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            def send(text):return campaign.run(str(uuid4()),text)
            with patch("dm.deepseek.ask",side_effect=AssertionError("本地魔宠动作应零调用")):
                key=str(uuid4());text="我以仪式施放获得魔宠，选择猫头鹰，精类，出现在前方五尺空地。"
                first=campaign.run(key,text);self.assertEqual(first,campaign.run(key,text));self.assertEqual(first,campaign.snapshot())
                hero=first["party"]["hero"];self.assertEqual((hero["familiar"]["form"],hero["slots"][0],first["minutes"]),("猫头鹰",2,70))
                self.assertEqual(hero["inventory"][LOT],3);self.assertEqual(hero["inventory"]["黄铜盆"],1)
                second=send("我借用魔宠的感官。");self.assertTrue(second["party"]["hero"]["familiar"]["linked_senses"])
                self.assertEqual(send("我暂时解散魔宠。")["party"]["hero"]["familiar"]["presence"],"pocket")
                self.assertEqual(send("我召回魔宠，出现在前方三十尺空地。")["party"]["hero"]["familiar"]["presence"],"present")
                self.assertNotIn("familiar",send("我永久解散魔宠。")["party"]["hero"])
