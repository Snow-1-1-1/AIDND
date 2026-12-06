import copy
import json
import unittest
from unittest.mock import patch

from engine import rules as r
from engine import rules_maneuvers as m
from tests.test_rules import make
from tests.test_build import raise_level


def rolls(*faces,other=1):
    d20=iter(faces)
    return patch("engine.checks.dice",side_effect=lambda sides:next(d20) if sides==20 else min(sides,other))


def battle(name,*,monster="食人魔",second="精准攻击",first="hero",ally=False,extra=False,dual=False,job="战士",position=5):
    s=r.initial()
    make(s,job,race="变体人类",feat="战技专家",feat_choices={"maneuvers":[name,second]})
    if dual:
        raise_level(s);raise_level(s,subclass="战斗大师",choices={"战技":["格挡","鼓舞","扰乱打击"]})
    units={"hero":0,"foe":position}
    r.apply(s,[{"op":"spawn","id":"foe","name":"敌手","monster":monster}])
    if ally:
        make(s,"战士","companion",name="白桦");units["companion"]=0
    if extra:
        r.apply(s,[{"op":"spawn","id":"other","name":"旁敌","monster":"食人魔"}]);units["other"]=4
    with rolls(*(20 if k==first else (10 if k=="foe" else 3) for k in units)):
        r.apply(s,[{"op":"start_combat","actors":list(units),"positions":units}])
    return s


def attack(s,name=None,**kw):
    op={"op":"attack","target":"foe",**kw}
    if name:op["maneuver"]=name
    return r.apply(s,[op])


def go(s,key):
    for _ in range(len(s["combat"]["order"])):
        r.apply(s,[{"op":"turn"}])
        if s["combat"]["order"][s["combat"]["index"]]==key:return
    raise AssertionError("未能推进到该回合")


def stock(s):return s["party"]["hero"]["resources"][r.precision.FEAT_POOL]["remaining"]


class ManeuverTests(unittest.TestCase):
    def test_trip_chooses_dc_saves_injury_and_stands(self):
        s=battle(m.TRIP)
        with rolls(15,1):attack(s,m.TRIP,dc_ability="dex")
        c=s["party"]["hero"];t=s["enemies"]["foe"]
        self.assertEqual(s["rolls"][-1]["dc"],8+r.proficiency(c)+r.mod(c,"dex"))
        self.assertIn("倒地",r.effects.effect_names(t));self.assertEqual(stock(s),0)
        s=json.loads(json.dumps(s));go(s,"foe")
        r.apply(s,[{"op":"stand","actor":"foe"}])
        self.assertNotIn("倒地",r.effects.effect_names(s["enemies"]["foe"]))

    def test_attack_misses_and_saves_or_size_prevent_effect(self):
        for name in (m.TRIP,m.PUSH,m.MENACE,m.GOAD,m.DISTRACT):
            with self.subTest(name=name):
                s=battle(name)
                with rolls(1):attack(s,name)
                self.assertEqual(stock(s),1);self.assertEqual(len(s["rolls"][-1]["faces"]),1)
        for name in (m.TRIP,m.PUSH,m.MENACE,m.GOAD):
            s=battle(name)
            with rolls(14,20):attack(s,name)
            self.assertEqual(stock(s),0);self.assertFalse(r.effects.effect_names(s["enemies"]["foe"])&{"倒地","恐慌",m.GOAD})
            self.assertEqual(s["combat"]["positions"]["foe"],5)
        for name in (m.TRIP,m.PUSH):
            s=battle(name,monster="霜巨人")
            with rolls(20):out=attack(s,name)
            self.assertTrue(any("超过大型" in t for t in out))
            self.assertEqual(s["combat"]["positions"]["foe"],5)

    def test_push_critical_die_doubled_once_forced_displacement_and_immunity(self):
        s=battle(m.PUSH,position=-5)
        with rolls(20,1):attack(s,m.PUSH,push_feet=10)
        self.assertEqual(s["combat"]["positions"]["foe"],-15)
        self.assertEqual(next(x["faces"] for x in s["rolls"] if m.PUSH+"卓越骰" in x["text"]),[1,1])
        self.assertEqual(stock(s),0)
        s=battle(m.MENACE);s["enemies"]["foe"]["immunities"]=["恐慌"]
        with rolls(15,1):attack(s,m.MENACE)
        self.assertNotIn("恐慌",r.effects.effect_names(s["enemies"]["foe"]))

    def test_fear_blocks_approach_and_expires_at_end_of_next_attacker_turn(self):
        s=battle(m.MENACE)
        with rolls(15,1):attack(s,m.MENACE)
        go(s,"foe")
        with self.assertRaisesRegex(ValueError,"恐慌"):r.apply(s,[{"op":"move","actor":"foe","feet":-1}])
        go(s,"hero");self.assertIn("恐慌",r.effects.effect_names(s["enemies"]["foe"]))
        go(s,"foe");self.assertNotIn("恐慌",r.effects.effect_names(s["enemies"]["foe"]))

    def test_distract_consumed_only_by_other_attacker_and_goad_disadvantages_other_target(self):
        s=battle(m.DISTRACT,ally=True)
        with rolls(15):attack(s,m.DISTRACT)
        self.assertIn(m.DISTRACT,r.effects.effect_names(s["enemies"]["foe"]))
        go(s,"companion")
        with rolls(13,16):attack(s,actor="companion")
        roll=next(x for x in reversed(s["rolls"]) if "advantage" in x)
        self.assertEqual(roll["advantage"],1);self.assertNotIn(m.DISTRACT,r.effects.effect_names(s["enemies"]["foe"]))
        for target,mod in [("hero",0),("companion",-1)]:
            s=battle(m.GOAD,ally=True)
            with rolls(13,1):attack(s,m.GOAD)
            go(s,"foe")
            with rolls(3,5):attack(s,actor="foe",target=target)
            self.assertEqual(s["rolls"][-1]["advantage"],mod)

    def test_dual_pools_rollback_mandatory_choice_and_unauthorized_dice(self):
        s=battle(m.MENACE,dual=True);snap=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"两种骰型"):attack(s,m.MENACE)
        for op in ({"maneuver":m.MENACE,"precision":"now"},{"maneuver":m.TRIP},{"maneuvers":[m.MENACE,m.TRIP]}):
            with self.assertRaises(ValueError):r.apply(s,[{"op":"attack","target":"foe",**op}])
        with self.assertRaises(ValueError):r.apply(s,[{"op":"attack","target":"foe","maneuver":m.MENACE,"maneuver_pool":"class"}],user_request="我攻击敌手")
        self.assertEqual(s,snap)
        with rolls(14,20):attack(s,m.MENACE,maneuver_pool="class")
        self.assertEqual(stock(s),1);self.assertEqual(s["party"]["hero"]["resources"]["卓越骰"]["remaining"],3)
        self.assertIn("1d8",next(x["text"] for x in s["rolls"] if m.MENACE+"卓越骰" in x["text"]))

    def test_lunge_paid_on_miss_single_melee_reach(self):
        s=battle(m.LUNGE,position=10)
        with self.assertRaisesRegex(ValueError,"范围"):attack(s)
        with rolls(1):attack(s,m.LUNGE)
        self.assertEqual(stock(s),0);self.assertEqual(s["rolls"][-1]["advantage"],0)
        go(s,"hero")
        with self.assertRaisesRegex(ValueError,"范围"):attack(s)
        s=battle(m.LUNGE,position=10)
        with rolls(15):attack(s,m.LUNGE)
        self.assertTrue(any(m.LUNGE+"卓越骰" in x["text"] for x in s["rolls"]))

    def test_sweep_no_second_attack_no_first_damage_bonus_requires_both_distances_and_ac(self):
        for ac,loss in [(5,2),(40,0)]:
            s=battle(m.SWEEP,extra=True);t=s["enemies"]["other"];t["ac"]=ac
            s["combat"]["positions"]["other"]=[3,0,4]
            before=t["hp"]
            with rolls(15,other=2):attack(s,m.SWEEP,secondary="other")
            self.assertEqual(before-s["enemies"]["other"]["hp"],loss)
            self.assertEqual(sum("目标" in row["text"] and "攻击" in row["text"] for row in s["rolls"]),1)
            self.assertEqual(stock(s),0)
        s=battle(m.SWEEP,extra=True);s["combat"]["positions"]["other"]=-5;before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"横扫"):attack(s,m.SWEEP,secondary="other")
        self.assertEqual(s,before)

    def test_disarm_one_proven_held_item_and_pickup(self):
        s=battle(m.DISARM,ally=True)
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"实际持握"):attack(s,m.DISARM,item="大剑")
        self.assertEqual(s,before)
        with rolls(14,1):attack(s,m.DISARM,target="companion",item="长剑")
        unit=s["party"]["companion"]
        self.assertNotIn("长剑",unit["hands"].values());self.assertEqual(unit["shield"],True)
        self.assertEqual(s["ground_items"][-1]["position"],0)
        go(s,"companion");r.apply(s,[{"op":"pickup","actor":"companion","item":"长剑"}])
        self.assertEqual(s["party"]["companion"]["inventory"]["长剑"],1)

    def test_invisible_combatant_distance_and_heard_position(self):
        from dm.director import combat_observations
        s=battle(m.DISARM,position=5)
        s["enemies"]["foe"]["conditions"]=["隐形"]
        hero=s["party"]["hero"]
        for level,deaf,heard in ((13,False,[]),(14,False,[5]),(14,True,[])):
            hero["class_levels"]["游荡者"]=level
            hero["conditions"]=["耳聋"] if deaf else []
            observation=combat_observations(s)
            self.assertEqual(observation["听声辨位所得战线位置（尺）"],heard)
            for mapping in (observation["可见敌人的武器记录"],observation["结算后与主角相距（尺）"],
                            observation["结算后战局"]["positions"]):
                self.assertNotIn("foe",mapping)
            self.assertEqual(s["combat"]["positions"]["foe"],5)

    def test_disarm_monster_requires_witness_of_manufactured_weapon_and_denies_reuse(self):
        from dm.director import combat_observations
        s=battle(m.DISARM,first="foe")
        self.assertEqual(combat_observations(s)["可见敌人的武器记录"],{"foe":"手持物未确认"})
        with rolls(1):attack(s,actor="foe",target="hero",weapon="巨棒")
        self.assertEqual(combat_observations(s)["可见敌人的武器记录"],{"foe":"巨棒"})
        s["enemies"]["foe"]["concealed"]=True
        self.assertEqual(combat_observations(s)["可见敌人的武器记录"],{})
        del s["enemies"]["foe"]["concealed"]
        go(s,"hero")
        with rolls(15,1):attack(s,m.DISARM,item="巨棒")
        self.assertEqual(s["ground_items"][-1]["item"],"巨棒")
        self.assertEqual(combat_observations(s)["可见敌人的武器记录"],{"foe":"手持物未确认"})
        go(s,"foe")
        with self.assertRaisesRegex(ValueError,"怪物动作"):attack(s,actor="foe",target="hero",weapon="巨棒")
        r.apply(s,[{"op":"pickup","actor":"foe","item":"巨棒"}])
        with rolls(1):attack(s,actor="foe",target="hero",weapon="巨棒")

    def test_riposte_only_against_actual_melee_miss_and_uses_reaction_on_own_miss(self):
        s=battle(m.RIPOSTE,first="foe")
        with self.assertRaises(ValueError):attack(s,m.RIPOSTE,action="reaction")
        with rolls(1):attack(s,actor="foe",target="hero")
        s=json.loads(json.dumps(s))
        with rolls(1):attack(s,m.RIPOSTE,action="reaction")
        self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],0);self.assertEqual(stock(s),0)

    def test_preregistered_riposte_runs_inside_the_enemy_attack_before_turn_ends(self):
        s=battle(m.RIPOSTE,first="foe")
        m.checkpoint("我预定用长剑反击敌手下一次近战失手。",s,{"location":"练剑场"})
        self.assertIn("hero",s["combat"]["riposte_reserves"]);s=json.loads(json.dumps(s))
        with rolls(1,16):r.apply(s,[{"op":"attack","actor":"foe","target":"hero"},{"op":"turn"}])
        self.assertEqual(stock(s),0);self.assertLess(s["enemies"]["foe"]["hp"],59)
        self.assertTrue(any(m.RIPOSTE+"卓越骰" in x["text"] for x in s["rolls"]))

    def test_cannot_force_prone_after_target_successful_or_unrolled_trip_save(self):
        s=battle(m.TRIP);before=copy.deepcopy(s)
        batch=[{"op":"attack","target":"foe","maneuver":m.TRIP},{"op":"ruling","kind":"condition","name":"倒地","target":"foe"}]
        with self.assertRaisesRegex(ValueError,"同一次实际攻击"):r.apply(s,batch)
        self.assertEqual(s,before)

    def test_rally_both_senses_and_existing_temp_hp(self):
        s=battle(m.RALLY,ally=True);op={"op":"maneuver","name":m.RALLY,"target":"companion"}
        s["party"]["companion"]["conditions"]=["耳聋","目盲"]
        with self.assertRaisesRegex(ValueError,"看见"):r.apply(s,[op])
        s["party"]["companion"]["conditions"]=["耳聋"];s["party"]["companion"]["temp_hp"]=13
        with rolls(other=3):r.apply(s,[op])
        self.assertEqual(s["party"]["companion"]["temp_hp"],13);self.assertEqual(stock(s),0)
        self.assertEqual(s["combat"]["budgets"]["hero"]["bonus"],0)

    def test_footwork_only_during_move_uses_actual_opportunity_attack_and_expires(self):
        s=battle(m.FOOTWORK)
        r.apply(s,[{"op":"opportunity","actor":"foe","target":"hero","weapon":"巨棒"}])
        before=s["party"]["hero"]["ac"]
        with rolls(12,other=4):
            r.apply(s,[{"op":"move","maneuver":m.FOOTWORK,"feet":-10}])
        oa=next(x for x in s["rolls"] if x.get("dc")==before+4)
        self.assertFalse(oa["success"]);self.assertEqual(s["party"]["hero"]["ac"],before)
        self.assertNotIn("footwork",s["combat"])

    def test_commander_willing_ally_extra_damage_reaction_or_decline_after_reload(self):
        for accepts in (True,False):
            s=battle(m.COMMAND,ally=True)
            r.apply(s,[{"op":"maneuver","name":m.COMMAND,"target":"companion"}])
            self.assertEqual(stock(s),0);b=s["combat"]["budgets"]["hero"];self.assertEqual((b["bonus"],b["action"]),(0,0))
            s=json.loads(json.dumps(s));self.assertEqual(s["combat"]["maneuver_offer"]["actor"],"companion")
            with rolls(15):r.apply(s,[{"op":"maneuver_response","actor":"companion","use":accepts,"target":"foe","weapon":"长剑"}])
            self.assertEqual(s["combat"]["budgets"]["companion"]["reaction"],int(not accepts))
            self.assertEqual(any(m.COMMAND+"卓越骰" in x["text"] for x in s["rolls"]),accepts)
            with self.assertRaises(ValueError):r.apply(s,[{"op":"maneuver_response","actor":"companion","use":True,"target":"foe"}])

    def test_maneuvering_half_speed_not_forced_and_only_one_enemy_excluded_from_opportunity(self):
        s=battle(m.MANEUVERING,ally=True,extra=True)
        for k in ("foe","other"):r.apply(s,[{"op":"opportunity","actor":k,"target":"companion","weapon":"巨棒"}])
        with rolls(14):attack(s,m.MANEUVERING,ally="companion")
        attempted={"op":"maneuver_response","actor":"companion","use":True,"feet":-16}
        with self.assertRaisesRegex(ValueError,"移动距离"):r.apply(s,[attempted])
        before=s["combat"]["budgets"]["companion"]["feet"]
        with rolls(1):r.apply(s,[{**attempted,"feet":-10}])
        self.assertEqual(s["combat"]["positions"]["companion"],-10)
        self.assertEqual(s["combat"]["budgets"]["companion"]["feet"],before)
        self.assertEqual((s["combat"]["budgets"]["foe"]["reaction"],s["combat"]["budgets"]["other"]["reaction"]),(1,0))

    def test_feint_next_attack_only_target_within_five_expires_this_turn(self):
        s=battle(m.FEINT,dual=True);op={"op":"maneuver","name":m.FEINT,"target":"foe","maneuver_pool":"feat"}
        s["combat"]["positions"]["foe"]=10
        with self.assertRaisesRegex(ValueError,"5尺"):r.apply(s,[op])
        s["combat"]["positions"]["foe"]=5;r.apply(s,[op]);s=json.loads(json.dumps(s))
        with self.assertRaisesRegex(ValueError,"一种战技"):attack(s,precision="now",precision_pool="class")
        with rolls(3,17):attack(s)
        roll=next(x for x in reversed(s["rolls"]) if "advantage" in x)
        self.assertEqual(roll["faces"],[3,17]);self.assertTrue(any(m.FEINT+"卓越骰" in x["text"] for x in s["rolls"]))
        s=battle(m.FEINT);r.apply(s,[op]);go(s,"foe")
        self.assertNotIn(m.FEINT,r.effects.effect_names(s["party"]["hero"]))

    def test_feint_on_spell_attack_survives_reload_and_cancels_point_blank_disadvantage(self):
        s=battle(m.FEINT,job="法师")
        r.apply(s,[{"op":"maneuver","name":m.FEINT,"target":"foe"}])
        s=json.loads(json.dumps(s))
        with rolls(16,other=3):r.apply(s,[{"op":"cast","spell":"火焰箭","target":"foe"}])
        self.assertEqual(next(x for x in reversed(s["rolls"]) if "advantage" in x)["advantage"],0)
        self.assertTrue(any(m.FEINT+"卓越骰" in x["text"] for x in s["rolls"]))
        self.assertEqual(s["enemies"]["foe"]["hp"],53)

    def test_party_reaction_requires_the_named_ally_and_normal_chat_writes_it_once(self):
        s=battle(m.COMMAND,ally=True);w={"location":"练剑场"}
        cmd=m.checkpoint("我用指挥官奇袭指挥白桦。",s,w)
        self.assertIn("phb:p74",cmd["plan"]["citations"])
        self.assertIsNone(m.checkpoint("使用反应攻击敌手。",s,w))
        s=json.loads(json.dumps(s))
        with rolls(16):
            used=m.checkpoint("白桦接受指挥，使用反应以长剑攻击敌手。",s,w)
        self.assertEqual(used["plan"]["ops"][0]["actor"],"companion")
        self.assertEqual(s["combat"]["budgets"]["companion"]["reaction"],0)
        self.assertIsNone(m.checkpoint("白桦接受指挥，使用反应以长剑攻击敌手。",s,w))
