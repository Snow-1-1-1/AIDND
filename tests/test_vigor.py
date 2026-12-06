import unittest
from copy import deepcopy
from unittest.mock import patch

from books import library
from engine import rules as r
from engine import rules_vigor as v
from dm import spell_case
from benches.bench_vigor import party


def cast(s,spell,**kwargs):
    return r.apply(s,[{"op":"cast","spell":spell,**kwargs}])


def arm(s,**kwargs):
    return cast(s,v.ARMOR,actor="companion",**kwargs)


def advance(s,key):
    for _ in range(len(s["combat"]["order"])):
        r.apply(s,[{"op":"turn"}])
        if s["combat"]["order"][s["combat"]["index"]]==key:return
    raise AssertionError(key)


class VigorTests(unittest.TestCase):
    def test_source_and_self_armor_pact_materials_and_choice(self):
        s=party();c=s["party"]["companion"]
        for name,sid in v.REF.items():
            self.assertTrue(spell_case.has_resolver(name));self.assertIn(name,library.read(sid)["text"])
        for opts in ({"target":"hero"},{"temp_hp_choice":"stack"},{"amount":100}):
            before=deepcopy(s)
            with self.assertRaises(ValueError):arm(s,**opts)
            self.assertEqual(before,s)
        c["inventory"]={};before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"材料"):arm(s)
        self.assertEqual(before,s)
        c["inventory"]["一杯水"]=1
        arm(s,item="一杯水")
        c=s["party"]["companion"]
        self.assertEqual((c["inventory"]["一杯水"],v.frost(c),c["temp_hp"]),(1,10,10))
        r.effects.grant_temp_hp(s,"companion",13,"领袖之证")
        self.assertEqual(v.frost(c),0)
        arm(s,item="一杯水",temp_hp_choice="keep")
        self.assertEqual(c["temp_hp_source"],"领袖之证")
        r.clock(s,60);self.assertEqual(s["party"]["companion"]["temp_hp"],13)

    def test_heroism_two_targets_timing_fear_and_concentration_cleanup(self):
        s=party();r.apply(s,[{"op":"spawn","id":"foe","monster":"地精"}])
        r.conditions.apply_condition(s,"companion","恐慌",{"source":"目睹异状","origin":"foe"},[])
        self.assertIn("恐慌",r.conditions.all_names(s["party"]["companion"]))
        op={"target":"hero"};cast(s,v.HERO,**op)
        self.assertFalse(s["party"]["hero"].get("temp_hp"))
        cast(s,v.HERO,targets=["hero","companion"],rank=2,willing_targets=["companion"])
        self.assertNotIn("恐慌",r.conditions.all_names(s["party"]["companion"]))
        self.assertEqual(list(r.conditions.fears(s,"companion",[])),[])
        r.conditions.apply_condition(s,"companion","恐慌",{"source":"新咆哮","origin":"hero"},[])
        self.assertEqual(len(s["party"]["companion"]["condition_sources"]),1)
        with patch("engine.checks.dice",return_value=11):r.apply(s,[{"op":"start_combat","actors":["hero","companion","foe"],"positions":{"hero":0,"companion":5,"foe":10}}])
        first=s["combat"]["order"][0]
        self.assertEqual(bool(s["party"]["companion"].get("temp_hp")),first=="companion")
        advance(s,"companion")
        amount=r.mod(s["party"]["hero"],"cha");c=s["party"]["companion"]
        self.assertEqual(c["temp_hp"],amount)
        r.harm(s,"companion",1,[]);self.assertEqual(c["temp_hp"],amount-1)
        advance(s,"companion");self.assertEqual(s["party"]["companion"]["temp_hp"],amount)
        r.effects.grant_temp_hp(s,"hero",12,"领袖之证");r.apply(s,[{"op":"end_concentration"}])
        self.assertEqual(s["party"]["hero"]["temp_hp"],12)
        self.assertFalse(s["party"]["companion"].get("temp_hp"));self.assertIn("恐慌",r.conditions.all_names(s["party"]["companion"]))

    def test_willing_touch_range_consent_cost_and_witness(self):
        s=party();r.apply(s,[{"op":"spawn","id":"guide","monster":"平民","name":"引路人"}])
        for args in ({"target":"companion"},{"targets":["hero","hero"]},{"targets":["hero","companion"],"willing_targets":["companion"]},
                     {"target":"hero","willing":False},{"target":"guide","willing_targets":["guide"]}):
            before=deepcopy(s)
            with self.assertRaises(ValueError):cast(s,v.HERO,**args)
            self.assertEqual(before,s)
        s["scene_positions"]["庭院"]["companion"]=20
        with self.assertRaisesRegex(ValueError,"距离"):cast(s,v.HERO,target="companion",willing_targets=["companion"])
        s["scene_positions"]["庭院"]["guide"]=[0,3,4]
        op={"op":"cast","spell":v.HERO,"target":"guide","willing_targets":["guide"]}
        with self.assertRaisesRegex(ValueError,"现场回应"):r.apply(s,[op],user_request="我宣布引路人自愿。")
        witness={"last_scene":"引路人同意接受英雄气概，把手递给你。"}
        with self.assertRaisesRegex(ValueError,"拒绝"):r.apply(s,[op],user_request="引路人拒绝，我仍要施法。",travel_context=witness)
        r.apply(s,[op],user_request="我现在对他施法。",travel_context=witness)
        r.clock(s,0.09);self.assertFalse(s["enemies"]["guide"].get("temp_hp"))
        r.clock(s,0.01);self.assertGreater(s["enemies"]["guide"]["temp_hp"],0)
        r.clock(s,0.9);self.assertFalse(s["enemies"]["guide"].get("temp_hp"))
        self.assertFalse(r.spell_hits.immunity(s["enemies"]["guide"],"恐慌"))

    def test_confirmed_melee_only_including_last_point_and_resistance(self):
        s=party();arm(s)
        r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}]);g=s["enemies"]["g"]
        g.update(hp=50,max_hp=50,resistances=["冷冻"])
        s["scene_positions"]["庭院"]["g"]=5
        def blow(weapon,face):
            with patch("engine.checks.dice",side_effect=lambda sides: face if sides==20 else 2):
                return r.apply(s,[{"op":"attack","actor":"g","target":"companion","weapon":weapon}])
        self.assertIn("短弓",[a["name"] for a in g["attacks"]])
        blade="弯刀"
        blow(blade,1);self.assertEqual(s["enemies"]["g"]["hp"],50)
        blow("短弓",20);self.assertEqual(s["enemies"]["g"]["hp"],50)
        c=s["party"]["companion"];r.harm(s,"companion",max(0,c["temp_hp"]-1),[])
        self.assertEqual(c["temp_hp"],1)
        out=blow(blade,20)
        self.assertTrue(any("减半" in line for line in out));self.assertEqual(s["enemies"]["g"]["hp"],45)
        self.assertFalse(v.frost(s["party"]["companion"]))
        blow(blade,20);self.assertEqual(s["enemies"]["g"]["hp"],45)

    def test_cold_immune_monster_and_same_range_spell_attack_types(self):
        s=party();arm(s)
        r.apply(s,[{"op":"spawn","id":"f","monster":"霜巨人"}]);f=s["enemies"]["f"]
        initial=f["hp"]
        with patch("engine.checks.dice",return_value=10):
            out=r.apply(s,[{"op":"attack","actor":"f","target":"companion","weapon":"巨斧"}])
        self.assertTrue(any(v.ARMOR in line for line in out))
        self.assertEqual(s["enemies"]["f"]["hp"],initial)
        for spell,job,distance,cold in (("电爪","法师",5,5),("火焰箭","法师",5,0),("荆棘之鞭","德鲁伊",25,5)):
            trial=r.initial();trial["scene_location"]="庭院"
            for key,j,magic in (("hero",job,[spell]),("companion","邪术师",[v.ARMOR])):
                r.apply(trial,[{"op":"create","actor":key,"name":key,"class":j,"race":"人类","background":"智者","spells":magic},
                               {"op":"equip","actor":key,"main":"","off":"","shield":False}])
                trial["party"][key]["inventory"]["材料包"]=1
            trial["scene_positions"]={"庭院":{"hero":0,"companion":distance}}
            arm(trial);before=trial["party"]["hero"]["hp"]
            with patch("engine.checks.dice",side_effect=lambda n:20 if n==20 else 2):
                out=cast(trial,spell,target="companion",**({"pull_feet":10} if spell=="荆棘之鞭" else {}))
            if spell=="荆棘之鞭":self.assertEqual(trial["scene_positions"]["庭院"]["companion"],15)
            self.assertEqual(before-trial["party"]["hero"]["hp"],cold)
            self.assertEqual(any("近战命中时反击" in line for line in out),bool(cold))

    def test_thorn_pull_uses_spoken_distance_and_attack_result(self):
        s=r.initial()
        for key in ("hero","companion"):
            r.apply(s,[{"op":"create","actor":key,"name":key,"class":"德鲁伊","race":"人类",
                        "background":"智者","spells":["荆棘之鞭"]}])
        s["party"]["hero"]["inventory"]["材料包"]=1
        s["scene_location"]="庭院"
        s["scene_positions"]={"庭院":{"hero":0,"companion":-8}}
        r.apply(s,[{"op":"equip","actor":"hero","main":"","off":"","shield":False}])
        op={"op":"cast","spell":"荆棘之鞭","target":"companion","pull_feet":10}
        for text,face,end in (("命中就拉近五尺",20,-3),("只攻击",20,-8),("拉近5英尺",1,-8),
                              ("不要拉十尺，只拉两尺",20,-6),("拉回十尺",20,0)):
            with self.subTest(text=text):
                trial=deepcopy(s)
                with patch("engine.checks.dice",side_effect=lambda n:face if n==20 else 1):
                    r.apply(trial,[op],user_request=text)
                self.assertEqual(trial["scene_positions"]["庭院"]["companion"],end)
        for origin,start,end in (([2,3,4],[2,15,20],[2,9,12]),(0,[0,3,4],0),
                                 ([2,3,4],[2,3,4],[2,3,4])):
            trial=deepcopy(s)
            trial["scene_positions"]["庭院"]={"hero":origin,"companion":start}
            with self.subTest(start=start),patch("engine.checks.dice",side_effect=lambda n:20 if n==20 else 1):
                r.apply(trial,[op])
                self.assertEqual(trial["scene_positions"]["庭院"]["companion"],end)

    def test_armor_full_hour_and_physical_fear_restores_only_while_active(self):
        s=party();arm(s);c=s["party"]["companion"];deadline=c["effects"][-1]["until"]
        r.clock(s,59.99);self.assertEqual(v.frost(c),10)
        r.clock(s,0.01);self.assertEqual(s["minutes"],deadline);self.assertFalse(v.frost(c));self.assertFalse(c.get("temp_hp"))
        cast(s,v.HERO,target="hero")
        r.clock(s,0.1);hero=s["party"]["hero"]
        amount=hero["temp_hp"]
        with patch("engine.checks.dice",return_value=1):r.harm(s,"hero",1,[])
        self.assertGreater(amount,1)
        self.assertFalse(r.spell_hits.immunity(hero,"恐慌"));self.assertFalse(hero.get("temp_hp"));self.assertFalse(hero["concentration"])


if __name__=="__main__":unittest.main()
