import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import handbook_service as handbook
from books import library
from dm import spell_options


ORIGINAL="我施放变形术时选择天生武器，徒手打击造成多少伤害、攻击检定和伤害掷骰有什么加值？"


class SpellOptionsTests(unittest.TestCase):
    def test_alter_self_targets_only_caster_without_spending_on_rejection(self):
        from copy import deepcopy
        from tools.audit_spell_capabilities import fresh, level, build
        from engine import rules
        state = fresh("法师")
        level(state)
        state = build({("法师",3): state},"法师",2,"变身术")
        before = deepcopy(state)
        for selection in ({"target":"companion"},{"targets":["hero","companion"]}):
            with self.assertRaisesRegex(ValueError,"自身"):
                rules.apply(state,[{"op":"cast","spell":"变身术",**selection}])
            self.assertEqual(state,before)
        rules.apply(state,[{"op":"cast","spell":"变身术","target":"hero"}])
        self.assertEqual(state["party"]["hero"]["concentration"],"变身术")

    def test_alter_self_concentration_lifetime(self):
        from copy import deepcopy
        from tools.audit_spell_capabilities import fresh, level, build
        from engine import rules

        caster = fresh("法师")
        level(caster)
        state = build({("法师",3): caster},"法师",2,"变身术")
        rules.clock(state,1440)
        rules.apply(state,[{"op":"rest","kind":"long"},
                           {"op":"prepare","class":"法师","prepared":["变身术","侦测魔法"]},
                           {"op":"cast","spell":"变身术"}])
        self.assertAlmostEqual(state["party"]["hero"]["concentration_until"]-state["minutes"],60)
        for ending in ("到期","主动解除","替换"):
            with self.subTest(ending=ending):
                branch = deepcopy(state)
                if ending=="到期":
                    rules.clock(branch,59.9)
                    self.assertEqual(branch["party"]["hero"]["concentration"],"变身术")
                    rules.clock(branch,0.1)
                elif ending=="主动解除":
                    rules.apply(branch,[{"op":"end_concentration"}])
                else:
                    rules.apply(branch,[{"op":"cast","spell":"侦测魔法"}])
                hero = branch["party"]["hero"]
                if ending=="替换":
                    self.assertEqual(hero["concentration"],"侦测魔法")
                    self.assertAlmostEqual(hero["concentration_until"]-branch["minutes"],10)
                else:
                    self.assertFalse(hero.get("concentration"))
                    self.assertNotIn("concentration_until",hero)

    def test_aquatic_adaptation_swimming_cost_ends_with_concentration(self):
        from tools.audit_spell_capabilities import fresh, level, build
        from engine import rules
        caster = fresh("法师")
        level(caster)
        state = build({("法师",3):caster},"法师",2,"变身术")
        from tests.test_mobility import combat
        rules.apply(state,[{"op":"cast","spell":"变身术","option":"水生适应"}])
        from dm import mobility_chat
        def underwater_answer():
            return mobility_chat.checkpoint("我现在在水下能憋气多久？",state,{},[])
        answer=underwater_answer()
        self.assertIn("在水下正常呼吸",answer["fixed_reply"])
        self.assertEqual({item["id"] for item in answer["evidence"]},{"phb:r183-817","phb:r211-2515"})
        combat(state)
        def remaining():
            return state["combat"]["budgets"]["hero"]["feet"]
        start = remaining()
        swim = {"op":"move","mode":"swim","feet":5}
        rules.apply(state,[swim])
        self.assertEqual(remaining(),start-5)
        rules.apply(state,[{"op":"end_concentration"},swim])
        self.assertEqual(remaining(),start-15)
        self.assertNotIn("水生适应",rules.conditions.all_names(state["party"]["hero"]))
        self.assertNotIn("在水下正常呼吸",underwater_answer()["fixed_reply"])

    def test_aquatic_chat_question_and_cast(self):
        from dm import simple_cast
        from tools.audit_spell_capabilities import fresh, level, build
        cast = "我对自己施放变身术，选择水生适应。"
        self.assertIsNone(simple_cast.parse("我对自己施放变身术，选择水生适应可以吗？"))
        caster = fresh("法师")
        level(caster)
        state = build({("法师",3):caster},"法师",2,"变身术")
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"game.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError("应在本地结算")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=? WHERE id=1",(campaign.dump(state),))
            start = state["party"]["hero"]["slots"][1]
            question = campaign.run(str(uuid4()),"变身术的水生适应有什么效果？")
            self.assertEqual(question["party"]["hero"]["slots"][1],start)
            key = str(uuid4())
            result = campaign.run(key,cast)
            self.assertEqual(campaign.run(key,cast),result)
            self.assertEqual(result["party"]["hero"]["slots"][1],start-1)
            msg = result["messages"][-1]
            self.assertEqual(msg["stats"]["calls"],0)
            self.assertTrue(any("水下呼吸" in ref["quote"].replace("\n","") for ref in msg["evidence"]))
            breath=campaign.run(str(uuid4()),"我最多能在水下憋气多久？")
            reply=breath["messages"][-1]
            self.assertIn("在水下正常呼吸",reply["text"])
            self.assertEqual({ref["id"] for ref in reply["evidence"]},{"phb:r183-817","phb:r211-2515"})
            self.assertEqual(reply["stats"]["calls"],0)
            self.assertEqual(breath["minutes"],result["minutes"])
            self.assertEqual(breath["party"]["hero"],result["party"]["hero"])

    def test_confirm_appearance_from_previous_question_once(self):
        from tools.audit_spell_capabilities import fresh,level,build
        caster=fresh("法师")
        level(caster)
        state=build({("法师",3):caster},"法师",2,"变身术")
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"game.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError("应本地处理")):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            ask=campaign.run(str(uuid4()),"我施放变身术，把发色改成银白色可以吗")
            declined=campaign.run(str(uuid4()),"先不施放。")
            self.assertIn("保留原来的外貌",declined["messages"][-1]["text"])
            self.assertEqual(declined["party"],ask["party"])
            self.assertEqual(declined["minutes"],ask["minutes"])
            self.assertEqual(declined["messages"][-1]["stats"]["calls"],0)
            ask=campaign.run(str(uuid4()),"我施放变身术，把发色改成银白色可以吗")
            before=state["party"]["hero"]["slots"][1]
            self.assertEqual(ask["party"]["hero"]["slots"][1],before)
            key=str(uuid4())
            result=campaign.run(key,"就这么施放")
            self.assertEqual(campaign.run(key,"就这么施放"),result)
            self.assertEqual(result["party"]["hero"]["slots"][1],before-1)
            self.assertTrue(any("银白色" in e["summary"] for e in result["party"]["hero"]["active_effects"]))

    def test_appearance_chat_preserves_statistics_until_dismissed(self):
        from dm import director
        from engine import rules
        from dm import simple_cast
        from tools.audit_spell_capabilities import fresh, level, build
        single = simple_cast.parse("我施放变身术，选择改变外貌，把发色改成银白色。")
        self.assertEqual(single["appearance"],{"发色":"银白色"})
        for tail in ("再将发色改为黑色","然后进酒馆"):
            self.assertIsNone(simple_cast.parse("我施放变身术，选择改变外貌，把发色改成银白色，"+tail+"。"))
        caster = fresh("法师")
        level(caster)
        state = build({("法师",3):caster},"法师",2,"变身术")
        original = state["party"]["hero"]
        stats = {k:original[k] for k in ("race","abilities","ac","speed")}
        direct="我施放变身术，把发色改成银白色。"
        from copy import deepcopy
        before=deepcopy(state)
        for ending in ("吗","可以吗？","行不行"):
            query=direct[:-1]+ending
            self.assertIsNone(simple_cast.parse(query))
            reply=simple_cast.checkpoint(query,state,director.fresh_world(),[])
            self.assertEqual(reply["plan"]["ops"],[])
            self.assertTrue(reply["evidence"])
            self.assertEqual(state,before)
        self.assertEqual(simple_cast.parse(direct),simple_cast.parse("我施放变身术，选择改变外貌，把发色改成银白色。"))
        self.assertIsNone(simple_cast.parse("我施放变身术，把发色改成银白色，然后检查地上的脚印。"))
        result = simple_cast.checkpoint("我施放变身术，把发色改成银白色，再把我的声线改为沙哑，将头发长度改为及肩，把面部细节改为鼻梁有雀斑，把外观种族改为精灵，把独特外貌特征改为左耳有银纹。",state,director.fresh_world(),[])
        hero = state["party"]["hero"]
        fx = next(e for e in hero["effects"] if e["name"]=="改变外貌")
        self.assertEqual(fx["appearance"],{"发色":"银白色","声线":"沙哑","头发长短":"及肩","面部细节":"鼻梁有雀斑","外观种族":"精灵","独特外貌特征":"左耳有银纹"})
        visible = campaign.public_party(state)["hero"]["active_effects"]
        self.assertEqual(next(e["summary"] for e in visible if e["name"]=="改变外貌"),"发色为银白色、声线为沙哑、头发长短为及肩、面部细节为鼻梁有雀斑、外观种族为精灵、独特外貌特征为左耳有银纹")
        self.assertTrue(any("改变外貌" in e["quote"] for e in result["plan"]["verified"]))
        self.assertEqual({k:hero[k] for k in stats},stats)
        deadline = hero["concentration_until"]
        slots = hero["slots"][:]
        for prompt,expected in (("我用一个动作将变身术切换到水生适应。","水生适应"),
                                ("我把变身术改为改变外貌，把肤色改成古铜色。","改变外貌")):
            op = simple_cast.parse(prompt)
            rules.apply(state,[op])
            hero = state["party"]["hero"]
            active = [e for e in hero["effects"] if e.get("source")=="变身术"]
            self.assertEqual([e["name"] for e in active],[expected])
            self.assertEqual(hero["concentration_until"],deadline)
            self.assertEqual(hero["slots"],slots)
        fx = active[0]
        from tests.test_mobility import combat
        combat(state)
        before_slots = state["party"]["hero"]["slots"][:]
        deadline = state["party"]["hero"]["concentration_until"]
        self.assertIsNone(simple_cast.parse("我调整变身术的外貌，把发色改为红色，把发色改为银色。"))
        self.assertIsNone(simple_cast.parse("我调整变身术的外貌，把发色改为红色，然后走向守卫。"))
        adjust = simple_cast.parse("我用一个动作调整变身术的外貌，把发色改成深红色，再把声线改为低沉。")
        rules.apply(state,[adjust])
        hero = state["party"]["hero"]
        self.assertEqual(hero["slots"],before_slots)
        self.assertEqual(hero["concentration_until"],deadline)
        self.assertEqual(next(e["appearance"] for e in hero["effects"] if e["name"]=="改变外貌"),{**fx["appearance"],"发色":"深红色","声线":"低沉"})
        with self.assertRaisesRegex(ValueError,"行动已用"):
            rules.apply(state,[adjust])
        rules.apply(state,[{"op":"end_concentration"}])
        self.assertNotIn("改变外貌",rules.conditions.all_names(state["party"]["hero"]))
        self.assertFalse(any(e["name"]=="改变外貌" for e in campaign.public_party(state)["hero"]["active_effects"]))

    def test_alter_self_natural_weapon_attack(self):
        from engine import rules
        from dm import simple_cast
        from tools.audit_spell_capabilities import fresh,level,build
        from tests.test_mobility import combat
        s=fresh("法师")
        level(s)
        s=build({("法师",3):s},"法师",2,"变身术")
        op=simple_cast.parse("我施放变身术，选择天生武器，造成挥砍伤害。")
        rules.apply(s,[op])
        combat(s)
        hero=s["party"]["hero"]
        s["combat"]["positions"]["goblin"]=s["combat"]["positions"]["hero"]+5
        s["enemies"]["goblin"]["ac"]=5
        from copy import deepcopy
        attack={"op":"attack","weapon":"天生武器","target":"goblin"}
        raw_damage=5+rules.mod(hero,"str")+1
        for nonmagic_only in (True,False):
            branch=deepcopy(s)
            hp=branch["enemies"]["goblin"]["hp"]
            traits=[("resist",["挥砍"],nonmagic_only,"")]
            with patch.object(rules.forms,"damage_traits",return_value=traits), patch("engine.checks.dice",side_effect=[15,5]):
                shown=rules.apply(branch,[attack])
            roll=next(r for r in reversed(branch["rolls"]) if r.get("faces")==[15])
            self.assertEqual(roll["modifier"],rules.mod(hero,"str")+rules.proficiency(hero)+1)
            self.assertIn("1d6",str(shown))
            self.assertIn("挥砍",str(shown))
            self.assertEqual(hp-branch["enemies"]["goblin"]["hp"],raw_damage if nonmagic_only else raw_damage//2)
        rules.apply(s,[{"op":"end_concentration"}])
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"当前没有"):
            rules.apply(s,[attack])
        self.assertEqual(s,before)

    def test_sheet_appearance_waits_for_details_before_spending(self):
        from tools.audit_spell_capabilities import fresh,level,build
        state=fresh("法师")
        level(state)
        state=build({("法师",3):state},"法师",2,"变身术")
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"game.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError("应本地处理")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            slots=state["party"]["hero"]["slots"][1]
            initial=campaign.run(str(uuid4()),"让主角「审计施法者」施放「变身术」，")
            self.assertIn("哪种形态",initial["messages"][-1]["text"])
            self.assertEqual(initial["party"]["hero"]["slots"][1],slots)
            first=campaign.run(str(uuid4()),"我选改变外貌。")
            self.assertIn("怎样改变外貌",first["messages"][-1]["text"])
            self.assertEqual(first["party"]["hero"]["slots"][1],slots)
            second=campaign.run(str(uuid4()),"把发色改成银色。")
            self.assertEqual(second["party"]["hero"]["slots"][1],slots-1)
            self.assertTrue(any(e["summary"]=="发色为银色" for e in second["party"]["hero"]["active_effects"]))

            campaign.run(str(uuid4()),"我施放变身术。")
            prompt=campaign.run(str(uuid4()),"我选天生武器。")
            self.assertIn("钝击、挥砍或穿刺",prompt["messages"][-1]["text"])
            self.assertEqual(prompt["party"]["hero"]["slots"][1],slots-1)
            key=str(uuid4())
            final=campaign.run(key,"我选穿刺。")
            self.assertEqual(campaign.run(key,"我选穿刺。"),final)
            self.assertEqual(final["party"]["hero"]["slots"][1],slots-2)
            self.assertTrue(any(e["name"]=="天生武器" and "穿刺" in e["summary"] for e in final["party"]["hero"]["active_effects"]))

    def test_sheet_alter_self_choices_retain_caster(self):
        from dm.simple_cast import parse
        party={"hero":{"name":"星铃"},"companion":{"name":"云影"}}
        for role,label,name in (("hero","主角","星铃"),("companion","同伴","云影")):
            for choice in ("水生适应","改变外貌，把发色改为银色","天生武器，造成钝击伤害","天生武器，造成穿刺伤害","天生武器，造成挥砍伤害"):
                op=parse(f"让{label}「{name}」施放「变身术」，选择{choice}",party)
                self.assertEqual((op["actor"],op["target"],op["option"]),(role,role,choice.split("，")[0]))
        self.assertIsNone(parse("让主角「云影」施放「变身术」，选择水生适应",party))

    def test_barkskin_sets_final_ac_floor_and_expires(self):
        from tools.audit_spell_capabilities import fresh,level,build
        from engine import rules
        s=fresh("德鲁伊")
        level(s)
        s=build({("德鲁伊",3):s},"德鲁伊",2,"树肤术")
        original=s["party"]["hero"]["ac"]
        self.assertLess(original,16)
        rules.apply(s,[dict(op="cast",spell="树肤术",target="hero")])
        self.assertEqual(s["party"]["hero"]["ac"],16)
        from dm import player_catalog
        def ask(state):return player_catalog.equipment_query("我的 AC 是多少？",state,{})
        low=ask(s)
        self.assertIn(f"原本的 AC {original} 提高到 16",low["fixed_reply"])
        self.assertIn("phb:r217-409",[row["id"] for row in low["evidence"]])
        from copy import deepcopy
        armored=deepcopy(s)
        hero=armored["party"]["hero"]
        hero["armor"]="板甲"
        rules.recalc_ac(hero)
        high=ask(armored)
        self.assertIn(f"AC {hero['ac']}（",high["fixed_reply"])
        self.assertIn("已达到树肤术的下限",high["fixed_reply"])
        rules.clock(s,60)
        self.assertEqual(s["party"]["hero"]["ac"],original)
        self.assertNotIn("树肤术",ask(s)["fixed_reply"])

    def test_barkskin_companion_requires_witness_and_reach(self):
        from copy import deepcopy
        from tools.audit_spell_capabilities import fresh,level,build
        from engine import rules
        s=fresh("德鲁伊")
        level(s)
        s=build({("德鲁伊",3):s},"德鲁伊",2,"树肤术")
        rules.apply(s,[{"op":"create","actor":"companion","name":"松岚","class":"法师","race":"人类","background":"智者"}])
        s["scene_location"]="营地"
        s["scene_positions"]={"营地":{"hero":0,"companion":5}}
        op=dict(op="cast",spell="树肤术",target="companion",willing_targets=["companion"])
        scene={"last_scene":"松岚说我愿意接受树肤术。"}
        for feet,witness in ((5,{}),(5,{"last_scene":"松岚拒绝接受树肤术。"}),([0,4,4],scene)):
            s["scene_positions"]["营地"]["companion"]=feet
            before=deepcopy(s)
            with self.assertRaises(ValueError):
                rules.apply(s,[op],user_request="我给松岚施放树肤术。",travel_context=witness)
            self.assertEqual(s,before)
        s["scene_positions"]["营地"]["companion"]=[0,3,4]
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"掩护"):
            rules.apply(s,[{**op,"cover":"total"}],user_request="我给松岚施放树肤术。",travel_context=scene)
        self.assertEqual(s,before)
        from dm import simple_cast
        from dm import director
        command="让主角「审计施法者」施放「树肤术」，目标是同伴「松岚」。"
        recent=[{"role":"assistant","text":scene["last_scene"],"scene_place":"营地","scene_offset":0}]
        result=simple_cast.checkpoint(command,s,{**director.fresh_world(),"location":"营地"},recent)
        self.assertEqual(result["plan"]["ops"][0]["willing_targets"],["companion"])
        self.assertTrue(any("16" in ref["quote"] for ref in result["plan"]["verified"]))
        self.assertEqual(s["party"]["companion"]["ac"],16)
        self.assertEqual(s["party"]["hero"]["concentration"],"树肤术")

    def test_cross_page_and_independent_named_options(self):
        for q,owner,other,terms in [
            (ORIGINAL,"phb:r211-2515","phb:r266-1006",("第 212 页","第 266 页","1d6","钝击、挥砍或穿刺","熟练","魔法武器","+1","野兽")),
            ("Polymorph 里的 Natural Weapons 选项，攻击和伤害的加值是多少？","phb:r211-2515","phb:r266-1006",("Alter Self","Polymorph","1d6","+1")),
            ("变形术的天生武器伤害是多少？","phb:r211-2515","phb:r266-1006",("1d6","+1","野兽")),
            ("When I cast Polymorph and choose Natural Weapons, what is the damage bonus?","phb:r211-2515","phb:r266-1006",("Alter Self","Polymorph","1d6","+1")),
            ("变身术选用猫之优雅有什么效果？","phb:r237-491","phb:r211-2515",("强化属性","敏捷","20 尺","非失能")),
            ("变形术选择水生适应，能否在水中呼吸？","phb:r211-2515","phb:r266-1006",("水下呼吸","游泳速度"))]:
            with self.subTest(question=q):
                reply,proof=handbook.local_facts(q)
                self.assertEqual([r["id"] for r in handbook.query_hits(q)[:2]],[owner,other])
                self.assertEqual({r["id"] for r in proof},{owner,other})
                self.assertIn("不能选择",reply.splitlines()[0])
                for term in terms:self.assertIn(term,reply)
                for ref in proof:self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        answer,_=handbook.local_facts("如果我施放变形术并选择天生武器，命中加值和伤害是多少？")
        self.assertIn("所选野兽的数据块",answer)

    def test_actions_ordinary_comparisons_and_nonoption_results(self):
        for q in ("我施放变形术，选择天生武器，然后攻击守卫。",
                  "我选择变形术的天生武器，随后我攻击地精，能造成多少伤害？",
                  "我对地精施放变形术，选择天生武器，看看行不行？",
                  "如果我用变形术变成狼，狼的天生武器伤害多少？",
                  "变身术的天生武器选项有什么效果？",
                  "传送术和变形术有什么区别？",
                  "变形术里选择正中目标选项有什么作用？",
                  "变形术里选择天生武器，我的法术位够吗？"):
            with self.subTest(question=q):self.assertIsNone(spell_options.answer(q))

    def test_normal_chat_is_read_only_and_can_open_both_passages(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"game.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError("此规则咨询能从本地原文直接回答")):
            campaign.init()
            with campaign.connection() as db:before=campaign.game(db)
            tid=str(uuid4());msg=campaign.run(tid,ORIGINAL)["messages"][-1]
            self.assertEqual(set(ref["id"] for ref in msg["evidence"]),{"phb:r266-1006","phb:r211-2515"})
            self.assertEqual(msg["stats"]["calls"],0)
            self.assertEqual(campaign.run(tid,ORIGINAL)["messages"][-1],msg)
            with campaign.connection() as db:self.assertEqual(campaign.game(db),before)


if __name__=="__main__":unittest.main()

