import json
import unittest
from unittest.mock import patch

from adventures.lost_mine import adventure_bridge as b
from adventures.lost_mine import adventure_ledge as ledge
from dm import director
from engine import rules
from tests.test_rules import make


class LedgeTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial();make(self.s,"游侠",race="木精灵",name="苔枝")
        make(self.s,"战士","companion",race="人类",name="温岚")
        self.w=director.fresh_world();self.w["location"]=self.s["scene_location"]=ledge.RIM
        for c in self.s["party"].values():
            c.update(travel_location=ledge.RIM,physique={"weight_lb":50},inventory={},
                     hands={"main":"","off":""},armor="",shield=False)
        b.prepare(self.s,ledge.RIM)
        self.initial_rolls=len(self.s["rolls"])

    def play(self,text):
        op=b.local_intent(text,self.s,self.w);self.assertIsNotNone(op,text)
        draft,out=b.execute(op,self.s,self.w);self.w["location"]=draft["location"]
        return draft["observations"],out

    def test_precise_source(self):
        row=next(x for x in b.references(ledge.RIM) if x["id"]==ledge.SOURCE)
        for fact in ("困难地形","超过100磅","向东坍塌","DC 10","2d6","一半","倒地"):self.assertIn(fact,row["text"])

    def test_exactly_100_no_dice_and_two_simultaneous_with_fraction_over(self):
        self.play("我们一起踏上岩架。")
        self.assertEqual(self.w["location"],ledge.SHELF);self.assertFalse(ledge._state(self.s));self.assertEqual(len(self.s["rolls"]),self.initial_rolls)
        self.s["party"]["hero"]["inventory"]["金币"]=1
        out=[];draft={"observations":"你拿起金币。"}
        with patch("engine.checks.dice",side_effect=[3,4,20,1]):b.reconcile(self.s,draft,out)
        event=ledge._state(self.s);self.assertEqual((event["confirmed_lb"],event["rolled_damage"]),(100.02,7))
        self.assertEqual([x["incoming_damage"] for x in event["affected"]],[3,7])
        self.assertEqual(self.s["scene_location"],ledge.FOOT)
        self.assertNotIn("倒地",rules.conditions.all_names(self.s["party"]["hero"]))
        self.assertIn("倒地",rules.conditions.all_names(self.s["party"]["companion"]))
        ticks=len(self.s["rolls"]);b.reconcile(self.s,draft,out);self.assertEqual(len(self.s["rolls"]),ticks)

    def test_unknown_100_asks_no_dice_no_time_and_can_retry_after_registration(self):
        c=self.s["party"]["hero"];c.pop("physique");c["inventory"]={"火把":100}
        before=json.dumps(self.s,ensure_ascii=False,sort_keys=True)
        text,_=self.play("我踏上岩架。");self.assertIn("当前体重",text)
        self.assertEqual(before,json.dumps(self.s,ensure_ascii=False,sort_keys=True))
        c["physique"]={"weight_lb":1}
        with patch("engine.checks.dice",return_value=3):self.play("我踏上岩架。")
        self.assertEqual(ledge._state(self.s)["confirmed_lb"],101)

    def test_snapshot_lower_bound_enough_and_bystander_unharmed_even_if_body_unknown(self):
        c=self.s["party"]["hero"];c.pop("physique");c["inventory"]={"火把":101,"纪念物":1}
        with patch("engine.checks.dice",side_effect=[2,3,20]):self.play("我独自轻轻踩上岩架。")
        event=ledge._state(self.s);self.assertEqual(len(event["affected"]),1)
        self.assertEqual(event["affected"][0]["incoming_damage"],2);self.assertTrue(event["unknown"])
        self.assertEqual(self.s["party"]["companion"]["travel_location"],ledge.RIM)
        self.assertEqual(self.s["party"]["companion"]["hp"],self.s["party"]["companion"]["max_hp"])

    def test_can_cross_separately_where_joint_load_fails(self):
        for c in self.s["party"].values():c["physique"]={"weight_lb":80}
        self.play("我们一个一个走过岩架，我先过。")
        self.assertEqual([c["travel_location"] for c in self.s["party"].values()],[ledge.FAR,ledge.FAR])
        self.assertEqual(len(self.s["rolls"]),self.initial_rolls);self.assertFalse(ledge._state(self.s))
        with patch("engine.checks.dice",side_effect=[1,1,20,20]):self.play("我们一起走过岩架。")
        self.assertEqual(len(ledge._state(self.s)["affected"]),2)

    def test_subsequent_crosser_does_not_hit_the_first_on_far_side(self):
        self.s["party"]["companion"]["physique"]={"weight_lb":120}
        with patch("engine.checks.dice",side_effect=[1,1,20]):self.play("我们依次走过岩架，我先走。")
        self.assertEqual(self.s["party"]["hero"]["travel_location"],ledge.FAR)
        self.assertEqual(self.s["scene_location"],ledge.FAR);self.assertEqual(self.s["party"]["companion"]["travel_location"],ledge.FOOT)
        self.assertEqual([a["id"] for a in ledge._state(self.s)["affected"]],[self.s["party"]["companion"]["id"]])

    def test_unknown_special_item_cannot_be_converted_into_certain_weight(self):
        c=self.s["party"]["hero"];c["inventory"]={"纪念物":1,"火把":2};c["hands"]["main"]="火把"
        self.assertIn("尚未确定",self.play("我把一件纪念物放在岩架上。")[0])
        self.assertIn("没有这么多",self.play("我把两根火把放在岩架上。")[0])
        self.assertEqual(c["inventory"],{"纪念物":1,"火把":2})
        self.play("我把一根火把搁在岩架上。");self.assertEqual(c["inventory"]["火把"],1)
        self.play("我从岩架近沿取回我的火把。");self.assertEqual(c["inventory"]["火把"],2);self.assertFalse(self.s["ground_items"])

    def test_objects_collapse_without_creature_damage_and_are_recoverable(self):
        c=self.s["party"]["hero"];c["inventory"]={"火把":101}
        self.play("我把100根火把放在岩架上。");self.assertFalse(ledge._state(self.s))
        self.play("我把一根火把搁在岩架上。");e=ledge._state(self.s)
        self.assertEqual((e["rolled_damage"],e["affected"]),(0,[]));self.assertEqual(c["travel_location"],ledge.RIM)
        self.s=json.loads(json.dumps(self.s));self.play("我退回碎石坡脚。")
        rules.apply(self.s,[{"op":"pickup","item":"火把"}])
        self.assertEqual(self.s["party"]["hero"]["inventory"]["火把"],1)
        self.assertEqual(sum(x["quantity"] for x in self.s["ground_items"]),100)
        self.play("我折回溪边岔口。");self.assertIn("缺口",self.play("我沿西侧岔道走到坡脚。")[0])
        self.assertEqual(self.s["party"]["hero"]["hp"],c["hp"])

    def test_avoided_branch_is_not_the_destination(self):
        b._move(self.s,ledge.RIM,b.FORK,["hero"]);self.w["location"]=b.FORK
        a=b.local_intent("我独自悄悄沿溪走到木桥下，绕开已经塌掉的西岔。",self.s,self.w)
        self.assertEqual(a["mode"],"approach");self.assertTrue(a["quiet"])
        self.assertEqual(b.local_intent("我不去桥下，改走西岔。",self.s,self.w)["mode"],"west")

    def test_creative_and_unconfirmed_do_not_bypass_weight_or_create_flight(self):
        for text in ["我如果踏上岩架会怎样？","我不踏上岩架，只探一探。","我把麻绳系好，借助它越过岩架。","我带着整套行李，反正只有40磅，走过岩架。"]:
            self.assertIsNone(b.local_intent(text,self.s,self.w),text)
        self.assertIn("飞行能力",self.play("我飞过岩架。")[0]);self.assertEqual(self.s["scene_location"],ledge.RIM)
        for scene in ["你已经踏上了岩架。","这些声音说明岩架底下并非实心。","你确认岩架能承受一百磅。",
                      "仅凭声音还不清楚它会不会向东塌下去。","石面轻轻颤了一下。\n\nP1"]:
            with self.assertRaises(ValueError):b.validate({"当前地点":ledge.RIM,"输入":"敲两下。"},{"location":ledge.RIM,"observations":scene},self.s)
        b.validate({"当前地点":ledge.RIM,"输入":"敲两下。"},{"location":ledge.RIM,"observations":"石面轻颤，声音发闷。"},self.s)
        with self.assertRaises(ValueError):b.guard_plan(self.s,[{"op":"ruling","kind":"damage","source":ledge.SOURCE}],{"当前地点":ledge.RIM})

    def test_real_flying_form_can_cross_even_after_collapse_without_landing_on_it(self):
        b.site(self.s)["western_ledge"]={"collapsed":True}
        owl=rules.forms.profile("猫头鹰")
        self.s["party"]["hero"]["form_state"]={"layers":[{"profile":owl}]}
        self.play("我飞过岩架。");self.assertEqual(self.w["location"],ledge.FAR)
        self.assertTrue(ledge._state(self.s)["collapsed"]);self.assertEqual(len(self.s["rolls"]),self.initial_rolls)

    def test_step_then_cross_preserves_direction_across_save(self):
        self.play("我走过岩架。");self.assertEqual(self.w["location"],ledge.FAR)
        self.play("我踏上岩架。");self.s=json.loads(json.dumps(self.s))
        self.play("我走过岩架。");self.assertEqual(self.w["location"],ledge.RIM)

    def test_flight_spell_needs_real_target_source_concentration_and_remaining_time(self):
        from dm import handbook_service as handbook
        hit=handbook.spell_references("飞行术")[0]
        c=self.s["party"]["companion"];c["concentration"]="飞行术"
        row={"subject":"companion","name":"飞行术","caster":"companion","concentration_spell":"飞行术","source":hit["id"],"until":self.s["minutes"]+5}
        self.s["book_bindings"]={"flight":row}
        self.assertIn("要有",self.play("我飞过岩架。")[0])
        row["subject"]="hero";c["concentration"]=None
        self.assertIn("要有",self.play("我飞过岩架。")[0]);c["concentration"]="飞行术"
        row["until"]=self.s["minutes"]+.1;self.assertIn("要有",self.play("我飞过岩架。")[0])
        row["until"]=self.s["minutes"]+5;self.play("我飞过岩架。");self.assertEqual(self.w["location"],ledge.FAR)

    def test_actual_unconscious_occupant_fails_save_bystanders_excluded(self):
        c=self.s["party"]["companion"];c.update(travel_location=ledge.SHELF,physique={"weight_lb":70})
        c["conditions"].append("昏迷")
        with patch("engine.checks.dice",side_effect=[2,2,20]):self.play("我独自踏上岩架。")
        self.assertEqual([x["saved"] for x in ledge._state(self.s)["affected"]],[True,False])
