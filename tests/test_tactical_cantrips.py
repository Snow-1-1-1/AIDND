from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from books import library
from engine import rules as r
from engine import rules_tactical_cantrips as tc
from dm import spell_case


def table(companion_job="法师"):
    s=r.initial();s["scene_location"]="北侧空场"
    for key,name in (("hero","蓝藤"),("companion","夕照")):
        job=companion_job if key=="companion" else "法师"
        r.apply(s,[{"op":"create","actor":key,"name":name,"race":"人类","class":job,"background":"智者",
                     "spells":[tc.WARD,tc.STRIKE,"火焰箭"] if job=="法师" else ["荆棘之鞭","神导术"]}])
    r.apply(s,[{"op":"spawn","id":"g","monster":"地精","name":"斥候"},{"op":"spawn","id":"o","monster":"食人魔","name":"路霸"}])
    s["scene_positions"]={s["scene_location"]:{"hero":0,"companion":5,"g":5,"o":30}}
    return s


def combat(s,first="hero"):
    actors=[first,*[k for k in ("hero","companion","g","o") if k!=first]]
    with patch("engine.checks.dice",side_effect=[20,13,8,1]):
        r.apply(s,[{"op":"start_combat","actors":actors,"positions":s["scene_positions"][s["scene_location"]]}])
    assert s["combat"]["order"][0]==first


def turn(s,key):
    for _ in s["combat"]["order"]:
        r.apply(s,[{"op":"turn"}]);c=s["combat"]
        if c["order"][c["index"]]==key:return
    raise AssertionError(key)


def cast(s,spell,**op):
    return r.apply(s,[{"op":"cast","spell":spell,**op}])


def d20s(s):
    return [row for row in s["rolls"] if row.get("success") in (True,False) and "advantage" in row]


class TacticalCantrips(unittest.TestCase):
    def test_book_headers_and_ordinary_spell_selection(self):
        s=table()
        for name,source in tc.REF.items():
            self.assertTrue(spell_case.has_resolver(name));self.assertIn(name,s["party"]["hero"]["spellbooks"]["法师"]["spells"])
            hit,proof=r.spell_d4.evidence(name)
            self.assertEqual(proof["id"],source);self.assertIn(proof["quote"],hit["text"])
            self.assertTrue(proof["quote"].startswith("你伸"));self.assertIn("下一回合",proof["quote"].replace("\n",""))

    def test_ward_on_monster_weapon_and_next_turn_end_without_concentration_or_slots(self):
        s=table();combat(s);c=r.actor(s,"hero");original=c["hp"];slots=list(c["slots"])
        cast(s,tc.WARD)
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        self.assertFalse(r.actor(s,"hero")["concentration"]);self.assertEqual(r.actor(s,"hero")["slots"],slots)
        s=json.loads(json.dumps(s));turn(s,"g")
        with patch("engine.checks.dice",side_effect=lambda n:16 if n==20 else 3):
            lines=r.apply(s,[{"op":"attack","actor":"g","target":"hero","weapon":"弯刀"}])
        self.assertIn("剑刃防护","".join(lines));self.assertEqual(r.actor(s,"hero")["hp"],original-2)
        turn(s,"hero");self.assertIn(tc.WARD,r.effects.effect_names(r.actor(s,"hero")))
        r.apply(s,[{"op":"turn"}]);self.assertNotIn(tc.WARD,r.effects.effect_names(r.actor(s,"hero")))

    def test_ward_physical_weapon_only_and_one_rounding_even_if_already_resistant(self):
        s=table();cast(s,tc.WARD)
        for dtype,weapon,spell,trap,resist,expected in (("钝击",True,False,False,False,2),("穿刺",True,False,False,True,2),
                ("挥砍",True,False,False,False,2),("火焰",True,False,False,False,5),("钝击",False,False,True,False,5),
                ("穿刺",False,True,False,False,5),("钝击",False,False,False,False,5)):
            t=deepcopy(s);card=r.actor(t,"hero");start=card["hp"]
            if resist:card["resistances"].append(dtype)
            r.harm(t,"hero",5,[],damage_type=dtype,spell=spell,trap=trap,weapon_attack=weapon)
            self.assertEqual(start-card["hp"],expected)
        r.clock(s,0.1);self.assertNotIn(tc.WARD,r.effects.effect_names(r.actor(s,"hero")))

    def test_ward_actual_magic_weapon_and_same_type_spell_attack(self):
        s=table();c=r.actor(s,"companion");weapon="+1 长棍";c["inventory"][weapon]=1
        r.apply(s,[{"op":"equip","actor":"companion","main":weapon}]);cast(s,tc.WARD)
        hp=r.actor(s,"hero")["hp"]
        with patch("engine.checks.dice",side_effect=lambda n:17 if n==20 else 3):
            result=r.apply(s,[{"op":"attack","actor":"companion","target":"hero","weapon":weapon}])
        self.assertIn("剑刃防护","".join(result));self.assertLess(r.actor(s,"hero")["hp"],hp)
        t=table("德鲁伊");r.apply(t,[{"op":"equip","actor":"companion","main":"","off":""}])
        combat(t);cast(t,tc.WARD);turn(t,"companion");hp=r.actor(t,"hero")["hp"]
        with patch("engine.checks.dice",side_effect=lambda n:17 if n==20 else 3):
            result=cast(t,"荆棘之鞭",actor="companion",target="hero")
        self.assertIn(tc.WARD,r.effects.effect_names(r.actor(t,"hero")))
        self.assertNotIn("减半","".join(result));self.assertEqual(hp-r.actor(t,"hero")["hp"],3)

    def test_exact_target_owner_window_first_roll_even_if_missed_and_disadvantage(self):
        s=table();combat(s);cast(s,tc.STRIKE,target="g")
        def sample(owner,target,dis=False):
            with patch("engine.checks.dice",return_value=1):r.d20(s,[],"练习攻击",0,30,attack=True,actor_key=owner,target_key=target,disadvantage=dis)
            return d20s(s)[-1]
        self.assertEqual(sample("hero","g")["advantage"],0)
        turn(s,"companion");self.assertEqual(sample("hero","g")["advantage"],0)
        self.assertEqual(sample("companion","g")["advantage"],0)
        s=json.loads(json.dumps(s));turn(s,"hero")
        self.assertEqual(sample("hero","o")["advantage"],0)
        hit=sample("hero","g",True)
        self.assertFalse(hit["success"]);self.assertIn([tc.STRIKE,0],list(map(list,hit["extra"])));self.assertEqual(hit["advantage"],0)
        self.assertEqual(sample("hero","g")["extra"],[])
        r.apply(s,[{"op":"turn"}]);self.assertFalse(r.actor(s,"hero")["concentration"])

    def test_prebattle_mark_and_next_actual_weapon_or_spell_attack(self):
        for first,op in (("hero",{"op":"attack","target":"g","weapon":"长棍"}),
                         ("g",{"op":"cast","spell":"火焰箭","target":"o"})):
            s=table()
            if first=="g":s["scene_positions"][s["scene_location"]]["g"]=20
            cast(s,tc.STRIKE,target=op["target"]);combat(s,first)
            if first!="hero":turn(s,"hero")
            with patch("engine.checks.dice",return_value=1):r.apply(s,[op])
            row=d20s(s)[-1]
            self.assertIn([tc.STRIKE,0],list(map(list,row["extra"])));self.assertEqual(len(row["faces"]),2)

    def test_earlier_mark_ends_on_failed_concentration_and_new_concentration(self):
        for loss in ("damage","new","drop"):
            s=table();cast(s,tc.STRIKE,target="g")
            if loss=="damage":
                with patch("engine.checks.dice",return_value=1):r.harm(s,"hero",1,[],damage_type="火焰")
            elif loss=="new":cast(s,tc.STRIKE,target="o")
            else:r.apply(s,[{"op":"end_concentration","expected_spell":tc.STRIKE}])
            current=tc.marked(r.actor(s,"hero"))
            self.assertTrue(current is None or current["target"]=="o")
            if current:self.assertFalse(current.get("quiet_turn"));self.assertFalse(current["ready"])

    def test_pointing_target_proven_range_path_but_no_extra_sight_requirement(self):
        for issue in ("distance","separated","missing","wall","concealed","duplicate","ward-other","fiction"):
            with self.subTest(issue=issue):
                s=table();op={"op":"cast","spell":tc.STRIKE,"target":"o"}
                if issue=="distance":s["scene_positions"][s["scene_location"]]["o"]=[0,19,24]
                if issue=="separated":r.actor(s,"o")["location"]="远方"
                if issue=="missing":del s["scene_positions"][s["scene_location"]]["o"]
                if issue=="wall":op["cover"]="total"
                if issue=="concealed":r.actor(s,"o")["concealed"]=True
                if issue=="duplicate":op["targets"]=["g","o"];op.pop("target")
                if issue=="ward-other":op["spell"]=tc.WARD
                if issue=="fiction":op={"op":"effect","target":"hero","name":tc.WARD,"minutes":10}
                before=deepcopy(s)
                with self.assertRaises(ValueError):r.apply(s,[op])
                self.assertEqual(s,before)
        s=table();r.actor(s,"hero")["conditions"].append("目盲");r.actor(s,"o")["conditions"].append("隐形")
        s["scene_positions"][s["scene_location"]]["o"]=[0,18,24]
        cast(s,tc.STRIKE,target="o");self.assertEqual(tc.marked(r.actor(s,"hero"))["target"],"o")

    def test_quiet_next_primary_action_expiry_no_slot_and_no_same_action_grant(self):
        for op in ({"op":"cast","spell":"火焰箭","target":"o"},{"op":"attack","target":"g","weapon":"长棍"}):
            s=table();slots=list(r.actor(s,"hero")["slots"]);cast(s,tc.STRIKE,target=op["target"])
            with patch("engine.checks.dice",return_value=1):r.apply(s,[op])
            self.assertIn([tc.STRIKE,0],list(map(list,d20s(s)[-1]["extra"])))
            self.assertFalse(r.actor(s,"hero")["concentration"]);self.assertEqual(r.actor(s,"hero")["slots"],slots)
        s=table();cast(s,tc.STRIKE,target="g");r.clock(s,0.1)
        self.assertIsNone(tc.marked(r.actor(s,"hero")));self.assertFalse(r.actor(s,"hero")["concentration"])
        s=table()
        with patch("engine.checks.dice",return_value=1):
            r.apply(s,[{"op":"cast","spell":tc.STRIKE,"target":"g"},{"op":"attack","weapon":"长棍","target":"g"}])
        self.assertEqual(d20s(s)[-1]["extra"],[])

    def test_three_ray_spell_only_first_against_selected_creature_and_no_other_caster_spend(self):
        s=table();r.actor(s,"hero")["xp"]=900
        r.apply(s,[{"op":"level","subclass":"塑能学派"},{"op":"level","spells":["灼热射线","迷踪步"]},
                   {"op":"rest","kind":"long"},{"op":"prepare","prepared":["灼热射线"]}])
        s["scene_positions"][s["scene_location"]]["g"]=25
        combat(s);cast(s,tc.STRIKE,target="o")
        turn(s,"companion");cast(s,tc.STRIKE,target="o",actor="companion");turn(s,"hero")
        before=deepcopy(s)
        with patch("engine.checks.dice",side_effect=AssertionError("第二个目标被墙挡住时不得先掷第一束")),self.assertRaisesRegex(ValueError,"掩护"):
            cast(s,"灼热射线",targets=["g","o","o"],cover={"o":"total"})
        self.assertEqual(s,before)
        with patch("engine.checks.dice",return_value=1):cast(s,"灼热射线",targets=["g","o","o"])
        rays=[row for row in d20s(s) if row["text"].startswith("灼热射线：d20")]
        self.assertEqual([x["advantage"] for x in rays],[0,1,0]);self.assertEqual([x["success"] for x in rays],[False]*3)
        self.assertFalse(tc.marked(r.actor(s,"companion"))["used"])
        r.apply(s,[{"op":"end_combat"}]);self.assertFalse(r.actor(s,"hero")["concentration"])

    def test_no_borrowed_self_protection_draining_hit_or_forged_rank(self):
        s=table();original=deepcopy(s)
        for options in ({"rank":1},{"target":"companion"},{"duration":2},{"resistances":["穿刺"]}):
            with self.assertRaises(ValueError):cast(s,tc.WARD,**options)
            self.assertEqual(s,original)
        combat(s);cast(s,tc.STRIKE,target="g")
        with patch("engine.checks.dice",return_value=1):r.harm(s,"hero",1,[],damage_type="穿刺",weapon_attack=True)
        self.assertFalse(r.actor(s,"hero")["concentration"]);turn(s,"hero")
        with patch("engine.checks.dice",return_value=1):r.apply(s,[{"op":"attack","weapon":"长棍","target":"g"}])
        self.assertEqual(d20s(s)[-1]["advantage"],0)
