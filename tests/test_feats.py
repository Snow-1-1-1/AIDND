import copy
import csv
import re
from pathlib import Path
import unittest
from unittest.mock import patch

from books import library
from engine import rules
from engine.rules_build import PHB_FEATS as FEATS
from tests.test_rules import make


def arena(feat,job="战士",weapon="",distance=5,**options):
    state=rules.initial()
    make(state,job,race="变体人类",feat=feat,**options)
    hero=state["party"]["hero"]
    if weapon:
        hero["inventory"][weapon]=1
        rules.apply(state,[{"op":"equip","main":weapon,"off":""}])
    rules.apply(state,[{"op":"spawn","monster":"地精","id":"g"}])
    state["enemies"]["g"].update(hp=100,max_hp=100,ac=13)
    with patch("engine.checks.dice",side_effect=[20,1]):
        rules.apply(state,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":distance}}])
    return state


def attack(s,**options):
    return rules.apply(s,[{"op":"attack","target":"g",**options}])


class FeatPlay(unittest.TestCase):
    def test_recover_spent_arrows_once_on_the_same_battlefield(self):
        from dm import mobility_chat
        s=arena("警觉",weapon="长弓",distance=100)
        s["scene_location"]="渡口"
        s["party"]["hero"]["inventory"]["箭"]=6
        with patch("engine.checks.dice",return_value=1):
            for shot in range(3):
                attack(s)
                if shot<2:rules.apply(s,[{"op":"turn"},{"op":"turn"}])
        with self.assertRaisesRegex(ValueError,"战斗结束"):rules.apply(s,[{"op":"recover_ammo"}])
        rules.apply(s,[{"op":"end_combat"}])
        s["scene_location"]="集市"
        with self.assertRaisesRegex(ValueError,"弹药记录"):rules.apply(s,[{"op":"recover_ammo"}])
        s["scene_location"]="渡口"
        minutes=s["minutes"]
        before=copy.deepcopy(s)
        answer=mobility_chat.checkpoint("我能回收多少箭？",s,{"location":"渡口"},[])
        self.assertIn("箭 × 1",answer["fixed_reply"])
        self.assertIn("回收一半",answer["evidence"][0]["quote"])
        self.assertEqual(s,before)
        result=mobility_chat.checkpoint("我搜寻战场，回收箭矢。",s,{"location":"渡口"},[])
        self.assertIn("箭 × 1",result["outcomes"][0])
        self.assertEqual(s["minutes"],minutes+1)
        self.assertEqual(s["party"]["hero"]["inventory"]["箭"],4)
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"弹药记录"):rules.apply(s,[{"op":"recover_ammo"}])
        self.assertEqual(s,before)

    def test_recover_named_ammo_leaves_other_types_at_site(self):
        from dm import mobility_chat
        s=arena("警觉")
        rules.apply(s,[{"op":"end_combat"}])
        s["scene_location"]="渡口"
        hero=s["party"]["hero"]
        counts={"箭":1,"弩矢":2,"吹矢":3,"投石索弹丸":4}
        s["battlefield_ammo"]={"渡口":{hero["id"]:counts.copy()}}
        before=hero["inventory"].copy()
        start=s["minutes"]
        def recover(text):
            return mobility_chat.checkpoint(text,s,{"location":"渡口"},[])
        self.assertIn("弩矢 × 2",recover("我能找回多少支弩箭？")["fixed_reply"])
        recover("我回收箭矢和弩箭。")
        self.assertEqual(s["battlefield_ammo"]["渡口"][hero["id"]],{"吹矢":3,"投石索弹丸":4})
        self.assertIn("没有",recover("我找回箭支。")["fixed_reply"])
        self.assertEqual(s["minutes"],start+1)
        recover("捡回投石索弹丸")
        recover("回收吹矢")
        self.assertEqual(s["minutes"],start+3)
        for name,n in counts.items():
            self.assertEqual(s["party"]["hero"]["inventory"][name],before.get(name,0)+n)

    def test_printed_ranges_and_ammunition_at_each_boundary(self):
        page=library.read("phb:r149-0")["text"]
        rows=re.findall(r"^(\S+) [^\n]*?射程 (\d+)/(\d+)",page,re.M)
        self.assertEqual(len(rows),15)
        for weapon,normal,maximum in rows:
            data=rules.weapon_data(weapon)
            thrown="投掷" in data["traits"]
            ammo=weapon if thrown else ({"吹箭筒":"吹矢","投石索":"投石索弹丸"}.get(weapon) or ("弩矢" if "弩" in weapon else "箭"))
            for distance in (int(normal),int(normal)+1,int(maximum),int(maximum)+1):
                with self.subTest(weapon=weapon,distance=distance):
                    s=arena("警觉",weapon=weapon,distance=distance)
                    s["party"]["hero"]["inventory"][ammo]=3
                    before=copy.deepcopy(s)
                    if distance>int(maximum):
                        with self.assertRaisesRegex(ValueError,"超过"):attack(s,thrown=thrown)
                        self.assertEqual(s,before)
                        continue
                    with patch("engine.checks.dice",return_value=1):attack(s,thrown=thrown)
                    self.assertEqual(s["party"]["hero"]["inventory"][ammo],2)
                    disadvantage=distance>int(normal) or distance<=5
                    self.assertEqual(s["rolls"][-1]["faces"],[1,1] if disadvantage else [1])

    def test_sheet_named_recipient_is_bound_before_spending_slot(self):
        from copy import deepcopy
        state=rules.initial()
        hero=make(state,"法师",spells=["法师护甲"],prepared=["法师护甲"])
        make(state,"法师",role="companion",name="松岚")
        state.setdefault("scene_positions",{})[rules.divination.scene(state)]={"hero":0,"companion":5}
        base=f"让主角「{hero['name']}」施放「法师护甲」，目标是同伴"
        before=deepcopy(state)
        for name,target in (("旧名字","companion"),("松岚","hero")):
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"施法目标"):
                rules.apply(state,[{"op":"cast","spell":"法师护甲","target":target}],user_request=base+f"「{name}」。")
            self.assertEqual(before,state)
        with self.assertRaisesRegex(ValueError,"愿意"):
            rules.apply(state,[{"op":"cast","spell":"法师护甲"}],user_request=base+"「松岚」。")
        self.assertEqual(before,state)
        rules.apply(state,[{"op":"cast","spell":"法师护甲","willing_targets":["companion"]}],
                    user_request=base+"「松岚」。",travel_context={"last_scene":"松岚点头同意接受法师护甲。"})
        self.assertIn("法师护甲",rules.effects.effect_names(state["party"]["companion"]))
        self.assertNotIn("法师护甲",rules.effects.effect_names(state["party"]["hero"]))

    def test_sheet_self_cast_rejects_redirected_target(self):
        from copy import deepcopy
        state=rules.initial()
        card=make(state,"法师",spells=["法师护甲"],prepared=["法师护甲"])
        make(state,"法师",role="companion")
        request=f"让主角「{card['name']}」施放「法师护甲」，目标是自己。"
        before=deepcopy(state)
        for targets in ({"target":"companion"},{"target":"hero","targets":["hero","companion"]}):
            with self.subTest(targets=targets),self.assertRaisesRegex(ValueError,"施法目标"):
                rules.apply(state,[{"op":"cast","spell":"法师护甲",**targets}],user_request=request)
            self.assertEqual(before,state)
        rules.apply(state,[{"op":"cast","spell":"法师护甲"}],user_request=request)
        self.assertIn("法师护甲",rules.effects.effect_names(state["party"]["hero"]))
        self.assertNotIn("法师护甲",rules.effects.effect_names(state["party"]["companion"]))

    def test_sheet_spell_mismatch_preserves_state(self):
        from copy import deepcopy
        state=rules.initial()
        card=make(state,"法师",spells=["法师护甲","护盾术"],prepared=["法师护甲","护盾术"])
        before=deepcopy(state)
        for sequence in (["法师护甲"],["法师护甲","护盾术"]):
            with self.subTest(sequence=sequence),self.assertRaisesRegex(ValueError,"与角色页的选择不一致"):
                rules.apply(state,[{"op":"cast","spell":s} for s in sequence],
                            user_request=f"让主角「{card['name']}」施放「护盾术」，目标是自己。")
            self.assertEqual(before,state)

    def test_sheet_selection_controls_attack_bonus_for_shared_cantrip(self):
        from dm import player_catalog
        for source in ("邪术师","法术射手"):
            with self.subTest(source=source):
                state=rules.initial()
                spell="冻寒之触"
                card=make(state,"邪术师",race="变体人类",feat="法术射手",
                          feat_choices={"spell_class":"法师","cantrips":[spell]},
                          spells=[spell,"魔能爆","魅惑人类","巫术箭"])
                row=next(s for s in player_catalog.spellbook(card) if s["name"]==spell)
                bonuses={c["origin"]:c["attack"] for c in row["casting"]}
                self.assertNotEqual(bonuses["邪术师"],bonuses["法术射手"])
                self.assertEqual(set(row["methods"]),set(bonuses))
                rules.apply(state,[{"op":"spawn","monster":"地精","id":"g"}])
                with patch("engine.checks.dice",side_effect=[20,1]):
                    rules.apply(state,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":30}}])
                request=f"让主角「{card['name']}」使用{source}来源施放「{spell}」，目标是地精。"
                with patch("engine.checks.dice",return_value=3):
                    rules.apply(state,[{"op":"cast","spell":spell,"target":"g","innate":source=="邪术师"}],user_request=request)
                self.assertEqual(state["rolls"][-1]["modifier"],bonuses[source])

    def test_sheet_source_controls_first_level_spell_cost(self):
        from dm.player_catalog import spellbook
        state=rules.initial()
        spell="法师护甲"
        card=make(state,"法师",race="变体人类",feat="魔法学徒",feat_choices={"spell":spell},
                  spells=[spell],prepared=[spell])
        prefix=f"让主角「{card['name']}」使用"
        def methods():
            return next(row["methods"] for row in spellbook(state["party"]["hero"]) if row["name"]==spell)
        self.assertCountEqual(methods(),["法师","魔法学徒"])
        for source,slots,uses in (("魔法学徒",2,0),("法师",1,0)):
            if source=="法师":
                rules.apply(state,[{"op":"dismiss_mage_armor"}])
            rules.apply(state,[{"op":"cast","spell":spell,"innate":source=="法师"}],
                        user_request=prefix+source+"来源施放「法师护甲」，目标是自己。")
            card=state["party"]["hero"]
            self.assertEqual((card["slots"][0],card["resources"]["魔法学徒·法师护甲"]["remaining"]),(slots,uses))
            self.assertEqual(methods(),["法师"])

    def test_sheet_ritual_choice_overrides_normal_cast(self):
        state=rules.initial()
        card=make(state,"法师",race="变体人类",feat="仪式施法者",
                  feat_choices={"spell_class":"法师","rituals":["侦测魔法","获得魔宠"]},
                  spells=["侦测魔法"],prepared=["侦测魔法"])
        card["inventory"].pop("法术书")
        card["hands"]={"main":"仪式书","off":""}
        slots=card["slots"][:]
        request=f"让主角「{card['name']}」使用仪式施法者来源以仪式施放「侦测魔法」。"
        rules.apply(state,[{"op":"cast","spell":"侦测魔法","spell_class":"法师"}],user_request=request)
        self.assertEqual(state["party"]["hero"]["slots"],slots)
        self.assertGreaterEqual(state["minutes"],10)

    def test_sorcerer_with_ritual_feat_and_unrelated_spellbook(self):
        state=rules.initial()
        card=make(state,"术士",race="变体人类",feat="仪式施法者",
                  abilities=dict(str=8,dex=12,con=14,int=13,wis=10,cha=15),
                  spells=["火焰箭","冷冻射线","法师之手","魔法伎俩","侦测魔法","护盾术"],
                  feat_choices={"spell_class":"法师","rituals":["侦测魔法","获得魔宠"]})
        card["inventory"]["法术书"]=1
        slots=card["slots"].copy()
        cast={"op":"cast","spell":"侦测魔法","ritual":True}
        with self.assertRaisesRegex(ValueError,"无法仪式施法"):
            rules.apply(state,[{**cast,"spell_class":"术士"}])
        rules.apply(state,[{"op":"equip","main":"","off":""}])
        rules.apply(state,[cast])
        self.assertEqual(state["party"]["hero"]["slots"],slots)
        rules.apply(state,[{**cast,"ritual":False,"spell_class":"术士"}])
        self.assertEqual(state["party"]["hero"]["slots"][0],slots[0]-1)

    def test_ritual_book_availability_matches_casting_requirements(self):
        from dm.player_catalog import spellbook
        state=rules.initial()
        card=make(state,"战士",race="变体人类",feat="仪式施法者",
                  abilities=dict(str=15,dex=12,con=14,int=13,wis=10,cha=8),
                  feat_choices={"spell_class":"法师","rituals":["侦测魔法","获得魔宠"]})
        def readiness():
            return next(row["readiness"] for row in spellbook(state["party"]["hero"]) if row["name"]=="侦测魔法")
        self.assertIn("空位",readiness())
        rules.apply(state,[{"op":"equip","main":""}])
        self.assertIn("姿势",readiness())
        with self.assertRaisesRegex(ValueError,"姿势"):
            rules.apply(state,[{"op":"cast","spell":"侦测魔法","ritual":True}])
        rules.apply(state,[{"op":"equip","main":"仪式书","off":""}])
        self.assertEqual(readiness(),"可用仪式")
        state["party"]["hero"]["inventory"].pop("仪式书")
        self.assertEqual(readiness(),"仪式施法须持仪式书")
        cast={"op":"cast","spell":"侦测魔法","ritual":True}
        with self.assertRaisesRegex(ValueError,"须持书"):
            rules.apply(state,[cast])
        state["party"]["hero"]["inventory"]["仪式书"]=1
        rules.apply(state,[cast])

    def test_magic_initiate_first_level_cast_and_rest_on_player_sheet(self):
        from dm.player_catalog import spellbook
        state=rules.initial()
        make(state,"战士",race="变体人类",feat="魔法学徒",
             feat_choices={"spell_class":"法师","cantrips":["光亮术","火焰箭"],"spell":"易容术"})
        rules.apply(state,[{"op":"equip","main":""}])
        cast={"op":"cast","spell":"易容术"}
        def sheet():
            return {row["name"]:row for row in spellbook(state["party"]["hero"])}
        self.assertTrue(sheet()["易容术"]["available"])
        rules.apply(state,[cast])
        self.assertIn("特性次数已用完",sheet()["易容术"]["blocked"])
        self.assertTrue(sheet()["火焰箭"]["available"])
        with self.assertRaisesRegex(ValueError,"次数或所需资源不足"):
            rules.apply(state,[cast])
        rules.apply(state,[{"op":"rest","kind":"short"}])
        self.assertFalse(sheet()["易容术"]["available"])
        self.assertEqual(sheet()["易容术"]["feature_uses"][0],{"origin":"魔法学徒","resource":"魔法学徒·易容术",
                         "remaining":0,"max":1,"rest":"long"})
        rules.apply(state,[{"op":"rest","kind":"long"}])
        self.assertTrue(sheet()["易容术"]["available"])
        self.assertEqual(sheet()["易容术"]["feature_uses"][0]["remaining"],1)
        rules.apply(state,[cast])
        self.assertFalse(sheet()["易容术"]["available"])

    def test_bonus_after_melee_critical_or_kill(self):
        for crit in [True,False]:
            s=arena("巨武器大师",weapon="巨剑")
            with self.assertRaises(ValueError):attack(s,action="bonus")
            if not crit:s["enemies"]["g"]["hp"]=1
            with patch("engine.checks.dice",side_effect=lambda k:20 if k==20 and crit else min(15,k)):
                attack(s,power_attack=True)
            self.assertTrue(s["combat"]["budgets"]["hero"]["great_weapon"])
            self.assertEqual(s["rolls"][-2]["modifier"],0)
            if not crit:
                rules.apply(s,[{"op":"spawn","monster":"地精","id":"h"}])
                s["combat"]["positions"]["h"]=5
                s["combat"]["order"].append("h")
                s["combat"]["budgets"]["h"]=rules.budget_for(s["enemies"]["h"])
            with patch("engine.checks.dice",return_value=1):
                attack(s,action="bonus",bonus_source="巨武器大师",target="g" if crit else "h")
            self.assertEqual(s["combat"]["budgets"]["hero"]["bonus"],0)

    def test_sharpshooter_cover_range_and_full_cover(self):
        for feat,diff,cover in [("神射手",0,0),("警觉",-1,5)]:
            s=arena(feat,weapon="长弓",distance=185)
            s["party"]["hero"]["inventory"]["箭"]=3
            unchanged=copy.deepcopy(s)
            with self.assertRaises(ValueError):attack(s,cover="total")
            self.assertEqual(s,unchanged)
            with patch("engine.checks.dice",return_value=2):
                attack(s,cover="three_quarters",power_attack=feat=="神射手")
            self.assertEqual(s["rolls"][-1]["advantage"],diff)
            self.assertEqual(s["rolls"][-1]["dc"],13+cover)
            self.assertEqual(s["party"]["hero"]["inventory"]["箭"],2)

    def test_war_caster_reaction_before_leaving(self):
        s=arena("战地施法者","法师")
        rules.apply(s,[{"op":"opportunity","spell":"火焰箭","target":"g"},{"op":"turn"}])
        before=s["enemies"]["g"]["hp"]
        with patch("engine.checks.dice",side_effect=lambda k:min(16,k)):
            rules.apply(s,[{"op":"move","actor":"g","feet":10}])
        self.assertLess(s["enemies"]["g"]["hp"],before)
        self.assertEqual(s["combat"]["positions"]["g"],15)
        self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],0)
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],1)
        self.assertIn("火焰箭",s["rolls"][-1]["text"])
        blocked=arena("战地施法者","法师")
        with self.assertRaises(ValueError):rules.apply(blocked,[{"op":"opportunity","spell":"护盾术"}])
        rules.apply(blocked,[{"op":"opportunity","spell":"火焰箭"},{"op":"turn"},{"op":"use","name":"撤离","actor":"g"},{"op":"move","actor":"g","feet":10}])
        self.assertEqual(blocked["combat"]["budgets"]["hero"]["reaction"],1)
        self.assertEqual(blocked["enemies"]["g"]["hp"],100)

    def test_sentinel_disengage_and_forced_movement(self):
        s=arena("哨兵",weapon="长剑")
        rules.apply(s,[{"op":"opportunity","weapon":"长剑"},{"op":"turn"},{"op":"use","actor":"g","name":"撤离"}])
        copy_state=copy.deepcopy(s)
        rules.conditions.move(copy_state,"g",{"feet":10},[],forced=True)
        self.assertEqual(copy_state["combat"]["budgets"]["hero"]["reaction"],1)
        with patch("engine.checks.dice",side_effect=lambda k:min(16,k)):
            rules.apply(s,[{"op":"move","actor":"g","feet":10}])
        self.assertTrue(s["combat"]["budgets"]["g"]["sentinel_stop"])
        self.assertEqual(s["combat"]["positions"]["g"],5)
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"move","actor":"g","feet":1}])

    def test_war_caster_concentration_and_somatic(self):
        s=arena("战地施法者","法师")
        hero=s["party"]["hero"];hero["concentration"]="侦测魔法";hero["hands"]={"main":"匕首","off":"长棍"}
        rules.check_spell_components(hero,"法师",{"components":"V，S"},None)
        with patch("engine.checks.dice",side_effect=[1,20]):
            rules.harm(s,"hero",1,[],damage_type="火焰")
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        self.assertEqual(hero["concentration"],"侦测魔法")

    def test_crossbow_expert_and_polearm(self):
        s=arena("强弩专家",weapon="手弩");s["party"]["hero"]["inventory"]["弩矢"]=5
        with patch("engine.checks.dice",return_value=1):
            attack(s)
            attack(s,action="bonus",bonus_source="强弩专家")
        self.assertEqual(s["rolls"][-1]["advantage"],0)
        self.assertEqual(s["party"]["hero"]["inventory"]["弩矢"],3)
        from dm import player_catalog
        history=player_catalog.view(s["party"]["hero"])["equipment_view"]["history"]
        self.assertEqual(history[:2],[{"item":"弩矢","quantity":-1,"source":"手弩射击消耗"}]*2)
        s=arena("长柄武器大师",weapon="长柄刀",distance=10)
        with patch("engine.checks.dice",side_effect=lambda k:min(k,17)):
            attack(s);out=attack(s,action="bonus",bonus_source="长柄武器大师")
        self.assertTrue(any("1d4" in l for l in out))
        s=arena("长柄武器大师",weapon="长柄刀",distance=15)
        with patch("engine.checks.dice",side_effect=lambda k:min(15,k)):
            rules.apply(s,[{"op":"opportunity","weapon":"长柄刀"},{"op":"turn"},{"op":"move","actor":"g","feet":-10}])
        self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],0)

    def test_damage_mitigation_and_elemental_adept(self):
        s=arena("重甲大师",weapon="长剑")
        hero=s["party"]["hero"];before=hero["hp"]
        rules.harm(s,"hero",5,[],damage_type="穿刺",nonmagical_weapon=True)
        self.assertEqual(hero["hp"],before-2)
        rules.harm(s,"hero",3,[],damage_type="穿刺")
        self.assertEqual(hero["hp"],before-5)
        hero["resistances"]=["穿刺"]
        hero["vulnerabilities"]=["穿刺"]
        receipt=[]
        rules.harm(s,"hero",8,receipt,damage_type="穿刺",nonmagical_weapon=True)
        self.assertEqual(hero["hp"],before-9)
        self.assertIn("8 点穿刺减至 5 点",receipt[0])
        self.assertIn("5 点降至 2 点",receipt[1])
        self.assertIn("2 点增至 4 点",receipt[2])
        for kind,ordinary,damage,expected in (("钝击",True,2,0),("挥砍",True,4,1),("挥砍",False,4,4),("火焰",True,4,4)):
            receipt=[]
            self.assertEqual(rules.mitigated_damage(s,hero,damage,receipt,None,kind,ordinary),expected)
            if expected<damage:self.assertIn(f"抵减 {damage-expected} 点",receipt[0])
            else:self.assertFalse(any("重甲大师" in line for line in receipt))
        s=arena("元素导师","法师")
        g=s["enemies"]["g"];g["resistances"]=["火焰"];before=g["hp"]
        with patch("engine.checks.dice",side_effect=lambda k:16 if k==20 else 1):
            rules.apply(s,[{"op":"cast","actor":"hero","spell":"火焰箭","target":"g"}])
        self.assertEqual(s["enemies"]["g"]["hp"],before-2)

    def test_two_adept_elements_on_critical_spell_hits(self):
        base=arena("元素导师","术士",distance=30)
        rules.build.take_feat(base["party"]["hero"],"元素导师",{"element":"冷冻"})
        for spell,defense,element,expected in [
            ("火焰箭","resistances","火焰",4),
            ("冷冻射线","resistances","寒冷",4),
            ("冷冻射线","immunities","寒冷",0),
        ]:
            with self.subTest(spell=spell,defense=defense):
                state=copy.deepcopy(base)
                state["enemies"]["g"][defense]=[element]
                with patch("engine.checks.dice",side_effect=lambda sides:20 if sides==20 else 1):
                    rules.apply(state,[{"op":"cast","actor":"hero","spell":spell,"target":"g"}])
                self.assertEqual(state["enemies"]["g"]["hp"],100-expected)

    def test_spell_sniper_and_defensive_duelist(self):
        s=arena("法术射手","法师",distance=180)
        with patch("engine.checks.dice",return_value=1):rules.apply(s,[{"op":"cast","spell":"火焰箭","target":"g","cover":"half"}])
        self.assertEqual(s["rolls"][-1]["dc"],13)
        s=arena("防御式决斗",weapon="刺剑",abilities=dict(str=13,dex=15,con=13,int=10,wis=10,cha=10))
        ac=s["party"]["hero"]["ac"]
        rules.apply(s,[{"op":"feature","name":"防御式决斗"},{"op":"turn"}])
        with patch("engine.checks.dice",return_value=ac-4):
            rules.apply(s,[{"op":"attack","actor":"g","weapon":"弯刀","target":"hero"}])
        self.assertFalse(s["rolls"][-1]["success"])
        self.assertEqual(s["rolls"][-1]["dc"],ac+2)
        self.assertEqual(s["party"]["hero"]["ac"],ac)

    def test_conditional_checks_and_passives(self):
        for feat,skill,ability,flags,expected in [
            ("演员","欺瞒","cha",{"impersonating":True},1),
            ("地城探索者","调查","int",{"secret_door":True},1),
            ("地城探索者",None,"dex",{"trap":True,"save":True},1),
            ("观察力","察觉","wis",{"passive":True},0),
            ("隐伏者","察觉","wis",{"dim_light":True,"sense":"sight"},0),
            ("中甲大师","隐匿","dex",{},0)]:
            with self.subTest(feat=feat):
                s=arena(feat,abilities=dict(str=13,dex=15,con=13,int=10,wis=10,cha=10))
                if feat=="中甲大师":s["party"]["hero"]["armor"]="鳞甲"
                op={"op":"check","actor":"hero","ability":ability,"skill":skill,"dc":12,**flags}
                rules.apply(s,[op]);row=s["rolls"][-1]
                self.assertEqual(row["advantage"],expected)
                if flags.get("passive"):
                    self.assertEqual(row["faces"],[])
                    self.assertIn(("观察力",5),row["extra"])

    def test_charger_bonus_shove(self):
        for movement,push in ((0,5),(-10,10),(10,7)):
            direction=-1 if movement<0 else 1
            start=movement+direction*5
            state=arena("冲锋手",distance=start)
            op={"op":"feature","name":"冲锋手","target":"g","result":"push","feet":push}
            with self.assertRaisesRegex(ValueError,"疾走"):
                rules.apply(state,[op])
            rules.apply(state,[{"op":"use","name":"疾走"}])
            if movement:
                rules.apply(state,[{"op":"move","feet":movement//2} for _ in range(2)])
            with self.assertRaisesRegex(ValueError,"推开距离"):
                rules.apply(state,[{**op,"feet":11 if movement else 10}])
            with patch("engine.checks.dice",side_effect=[2,18]):
                rules.apply(state,[op])
            self.assertEqual(state["combat"]["positions"]["g"],start+direction*push)
            with self.assertRaises(ValueError):
                rules.apply(state,[op])

    def test_charger_tied_contest_and_incapacitated_target(self):
        shove={"op":"feature","name":"冲锋手","target":"g","result":"prone"}
        for incapacitated in (False,True):
            state=arena("冲锋手")
            rules.apply(state,[{"op":"use","name":"疾走"}])
            if incapacitated:
                rules.conditions.apply_condition(state,"g","震慑",{},[])
            with self.assertRaisesRegex(ValueError,"推开距离"):
                rules.apply(state,[{**shove,"result":"push","feet":3}])
            before=len(state["rolls"])
            with patch("engine.checks.dice",side_effect=[] if incapacitated else [10,7]):
                rules.apply(state,[shove])
            rolls=state["rolls"][before:]
            self.assertEqual([r["total"] for r in rolls],[] if incapacitated else [12,12])
            self.assertEqual("倒地" in rules.conditions.all_names(state["enemies"]["g"]),incapacitated)
            self.assertEqual(state["combat"]["positions"]["g"],5)
            self.assertEqual(state["combat"]["budgets"]["hero"]["bonus"],0)

    def test_charger_savage_mobile_and_grappler(self):
        s=arena("冲锋手",weapon="长剑",distance=15)
        rules.apply(s,[{"op":"use","name":"疾走"},{"op":"move","feet":10}])
        with patch("engine.checks.dice",side_effect=lambda k:min(k,15)):
            out=attack(s,action="bonus",bonus_source="冲锋手")
        self.assertTrue(any("1d8+8" in line for line in out))
        s=arena("凶蛮打手",weapon="长剑")
        with patch("engine.checks.dice",side_effect=[18,2,7]):attack(s,savage=True)
        self.assertEqual(s["enemies"]["g"]["hp"],90)
        s=arena("灵活移动",weapon="长剑");before=s["combat"]["budgets"]["hero"]["feet"]
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"opportunity","actor":"g","target":"hero","weapon":"弯刀"}])
            attack(s)
            rules.apply(s,[{"op":"move","feet":-10}])
        self.assertEqual(s["combat"]["budgets"]["g"]["reaction"],1)
        self.assertEqual(s["combat"]["budgets"]["hero"]["feet"],before-10)
        s=arena("擒抱者",weapon="长剑")
        rules.conditions.apply_condition(s,"g","擒抱",{"actor":"hero"},[])
        with patch("engine.checks.dice",return_value=1):attack(s)
        self.assertEqual(s["rolls"][-1]["advantage"],1)

    def test_audit_rows_have_exact_sources(self):
        with (Path(__file__).parents[1]/"审计"/"专长行为核查.csv").open(encoding="utf-8-sig",newline="") as stream:
            rows=list(csv.DictReader(stream))
        self.assertEqual(set(r["专长"] for r in rows),set(FEATS))
        self.assertEqual(len(rows),42)
        for row in rows:
            self.assertIn(row["专长"],library.read(row["条文ID"])["title"])
            self.assertTrue(all(row.values()))

    def test_alert_surprise_unseen_and_mage_slayer(self):
        s=rules.initial();make(s,"战士",race="变体人类",feat="警觉")
        rules.apply(s,[{"op":"spawn","monster":"地精","id":"g"}])
        with patch("engine.checks.dice",side_effect=[20,1]):
            rules.apply(s,[{"op":"start_combat","actors":["hero","g"],"surprised":["hero","g"]}])
        self.assertEqual(s["combat"]["surprised"],["g"])
        self.assertTrue(any("警觉 +5" in row["text"] for row in s["rolls"]))
        self.assertEqual(s["combat"]["budgets"]["g"]["reaction"],0)
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],1)
        rules.apply(s,[{"op":"turn"}])
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"attack","actor":"g","target":"hero"}])
        rules.apply(s,[{"op":"turn"}])
        self.assertEqual(s["combat"]["budgets"]["g"]["reaction"],1)
        s["enemies"]["g"]["conditions"].append("隐形")
        rules.apply(s,[{"op":"turn"}])
        with patch("engine.checks.dice",return_value=1):rules.apply(s,[{"op":"attack","actor":"g","target":"hero"}])
        self.assertEqual(s["rolls"][-1]["advantage"],0)
        self.assertIn("警觉：未见攻击者不提供优势",s["rolls"][-1]["text"])
        hero=s["party"]["hero"]
        hero["conditions"].append("束缚")
        rules.d20(s,[],"伏击",2,14,attack=True,actor_key="g",target_key="hero")
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        hero["conditions"].remove("束缚")
        hero["feats"].remove("警觉")
        hero["conditions"].append("识破隐形")
        rules.d20(s,[],"伏击",2,14,attack=True,actor_key="g",target_key="hero")
        self.assertEqual(s["rolls"][-1]["advantage"],0)
        s=arena("巫师杀手");s["enemies"]["g"]["concentration"]="祝福术"
        with patch("engine.checks.dice",side_effect=[1,18]):
            rules.harm(s,"g",3,[],"hero")
        self.assertEqual(s["rolls"][-1]["advantage"],-1)

    def test_alert_initiative_and_surprise_when_conscious_or_unconscious(self):
        for condition,surprised in (("昏迷",True),("震慑",False)):
            with self.subTest(condition=condition):
                state=rules.initial()
                card=make(state,"战士",race="变体人类",feat="警觉")
                card["conditions"].append(condition)
                expected=10+rules.mod(card,"dex")+5
                rules.apply(state,[{"op":"spawn","monster":"地精","id":"g"}])
                with patch("engine.checks.dice",return_value=10):
                    rules.apply(state,[{"op":"start_combat","actors":["hero","g"],"surprised":["hero"]}])
                self.assertEqual("hero" in state["combat"].get("surprised",[]),surprised)
                self.assertEqual(state["combat"]["initiative_totals"]["hero"],expected)

    def test_training_and_first_level_choices(self):
        for feat in FEATS:
            with self.subTest(feat=feat):
                s=rules.initial()
                job="法师" if feat in {"战地施法者","法术射手","元素导师","轻甲运用","武器大师"} else "战士"
                hero=make(s,job,race="变体人类",feat=feat,abilities=dict(str=13,dex=13,con=12,int=13,wis=10,cha=13))
                choices=hero["choices"]["专长·"+feat]
                self.assertIn(feat,hero["feats"])
                if feat=="战技专家":
                    self.assertEqual(len(set(choices["maneuvers"])),2)
                    self.assertEqual(hero["resources"]["专长卓越骰d6"]["remaining"],1)
                if feat=="语言学家":self.assertEqual(len(set(choices["languages"])),3)
                if feat=="强健身心":self.assertIn(choices["ability"],hero["saves"])
                if feat=="熟习":self.assertEqual(len(set(choices["proficiencies"])),3)
                if feat=="仪式施法者":self.assertTrue(hero["inventory"]["仪式书"] and len(choices["spells"])==2)
                if feat=="魔法学徒":self.assertEqual(len(set(choices["spells"])),3)
                if feat=="幸运":self.assertEqual(hero["resources"]["幸运点"]["remaining"],3)
                if feat=="武器大师":
                    self.assertEqual(len(set(choices["weapons"])),4)
                    self.assertTrue(all(rules.weapon_proficient(hero,w,rules.weapon_data(w)["category"]) for w in choices["weapons"]))

    def test_sentinel_and_mage_slayer_immediate_counter(self):
        for feat in ("哨兵","巫师杀手"):
            with self.subTest(feat=feat):
                s=rules.initial();make(s,"战士",race="变体人类",feat=feat)
                make(s,"牧师",role="companion")
                rules.apply(s,[{"op":"equip","actor":"companion","main":""}])
                rules.apply(s,[{"op":"spawn","monster":"地精","id":"g"}])
                with patch("engine.checks.dice",side_effect=[1,18 if feat=="巫师杀手" else 10,10 if feat=="巫师杀手" else 20]):
                    rules.apply(s,[{"op":"start_combat","actors":["hero","companion","g"],"positions":{"hero":0,"companion":5,"g":5}}])
                target="companion" if feat=="巫师杀手" else "g"
                counter={"op":"attack","actor":"hero","target":target,"action":"reaction","reaction_source":feat}
                with self.assertRaises(ValueError):rules.apply(s,[counter])
                if feat=="巫师杀手":
                    with patch("engine.checks.dice",return_value=18):
                        rules.apply(s,[{"op":"cast","actor":"companion","spell":"圣火术","target":"hero"}])
                    self.assertEqual(s["rolls"][-1]["advantage"],1)
                else:
                    with patch("engine.checks.dice",return_value=1):rules.apply(s,[{"op":"attack","actor":"g","target":"companion","weapon":"弯刀"}])
                with patch("engine.checks.dice",return_value=1):rules.apply(s,[counter])
                self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],0)

if __name__=="__main__":
    unittest.main()
