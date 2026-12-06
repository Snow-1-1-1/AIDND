import copy
import unittest
from unittest.mock import patch

from dm import director
from books import library
from engine import rules as r
from engine import rules_sleep as sleep
from benches.bench_sleep import PLACE,setup


class Sleep(unittest.TestCase):
    def setUp(self):
        self.s=setup()

    def card(self,key):
        return r.actor(self.s,key)

    def cast(self,**op):
        return r.apply(self.s,[{"op":"cast","spell":sleep.NAME,**op}])

    def asleep(self):
        return {key for key,c in r.effects.all_units(self.s).items() if sleep.sleeping(c)}

    def combat(self):
        keys=["hero","companion","guest","witness"]
        r.apply(self.s,[{"op":"start_combat","actors":keys,"positions":self.s["scene_positions"][PLACE]}])
        self.s["combat"].update(order=keys,index=0)

    def test_actual_book_and_pool_sorted_including_friend_boundary(self):
        self.assertIn("5d8",library.read(sleep.REF)["text"])
        self.assertIn("2d8",library.read(sleep.REF)["text"])
        self.assertIn("妖精血统",library.entry("monster:L9163:1")["text"])
        self.assertTrue(all("不会因魔法效应而陷入睡眠" in library.page("phb",p) for p in (23,39)))
        self.card("companion")["temp_hp"]=40
        self.card("companion").update(concentration="祝福术",concentration_until=5)
        with patch("engine.checks.dice",return_value=1):self.cast(center="hero")
        self.assertEqual(self.asleep(),{"companion","guest"})
        self.assertFalse(self.card("companion")["concentration"])
        self.assertIn("倒地",self.card("companion")["conditions"])
        self.assertEqual((self.card("companion")["temp_hp"],self.card("companion")["hp"]),(40,3))
        self.assertEqual(self.s["rolls"][-1]["faces"],[1]*5)
        self.assertTrue(any(sleep.is_sleep(fx) and fx["until"]==1.1 for fx in self.card("guest")["effects"]))

    def test_upcast_lower_hp_first_exact_and_one_over_skipped(self):
        self.card("hero")["slots"]=[2,1]
        self.s["scene_positions"][PLACE]["witness"]=0
        self.card("companion")["hp"]=7;self.card("guest")["hp"]=3;self.card("witness")["hp"]=4
        with patch("engine.checks.dice",return_value=1):self.cast(point=0,rank=2)
        self.assertEqual(self.asleep(),{"guest","witness"})
        self.assertEqual(self.card("hero")["slots"],[2,0])
        self.assertEqual(self.s["rolls"][-1]["faces"],[1]*7)

    def test_missing_focus_rollback_and_nonconsumed_real_material(self):
        inventory=self.card("hero")["inventory"]
        for item in r.CLASS_FOCI["吟游诗人"] | {"乐器", "材料包"}:
            inventory.pop(item, None)
        before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"材料"):self.cast(center="hero",item="玫瑰花瓣")
        self.assertEqual(self.s,before)
        inventory["玫瑰花瓣"]=1
        self.cast(center="hero",item="玫瑰花瓣")
        self.assertEqual(self.card("hero")["inventory"]["玫瑰花瓣"],1)

    def test_pool_only_smallest_equal_hp_tie_does_not_favor_party(self):
        self.s["scene_positions"][PLACE]["witness"]=0
        for key in ("guest","witness","companion"):self.card(key)["hp"]=4
        with patch("engine.checks.dice",side_effect=[1,1,1,1,1,2]):self.cast(point=0)
        self.assertEqual(self.asleep(),{"guest"})

    def test_radius_origin_limits_casting_creature_and_rollback(self):
        self.card("hero")["traits"].remove("精类血统")
        self.card("hero")["hp"]=1
        self.s["scene_positions"][PLACE].update(companion=90,guest=110,witness=111)
        before=copy.deepcopy(self.s)
        for op in ({"point":91},{"point":0,"targets":["guest"]},{"point":0,"exclude":["companion"]},{"target":"guest"},{"center":"unknown"},{"center":"hero","point":0}):
            with self.subTest(op=op),self.assertRaises(ValueError):self.cast(**op)
            self.assertEqual(before,self.s)
        with patch("engine.checks.dice",return_value=1):self.cast(point=90)
        self.assertEqual(self.asleep(),{"guest","companion"})
        self.cast(center="hero")
        self.assertEqual(self.asleep(),{"hero","guest","companion"})

    def test_source_verified_immune_sleeping_concealed_and_remote(self):
        self.s["scene_positions"][PLACE]["witness"]=0
        self.assertEqual(library.statblock_id(library.monster("黑蜘蛛")["source"]),"campaign:L3394")
        self.assertTrue(library.statblock_id(library.monster("克拉格")["source"]).startswith("monster:"))
        for key,species in (("skel","骷髅"),("drow","卓尔"),("boss","黑蜘蛛"),("golem","铁魔像"),("unseen","地精")):
            r.apply(self.s,[{"op":"spawn","id":key,"monster":species,"hidden":key=="unseen"}])
            self.s["scene_positions"][PLACE][key]=3;self.card(key)["hp"]=1
        self.card("guest")["conditions"].append("昏迷")
        self.card("companion")["immunities"]=["魅惑"]
        self.card("witness")["location"]="另一地点"
        self.card("unseen")["name"]="秘密名字"
        with patch("engine.checks.dice",return_value=1):lines=self.cast(point=0)
        self.assertEqual(self.asleep(),{"unseen"})
        self.assertNotIn("秘密名字","".join(lines))
        self.assertEqual(self.card("guest")["conditions"],["昏迷"])

    def test_current_undead_type_skips_low_hp_ally_without_consuming_pool(self):
        self.card("companion").update(creature_type="不死生物",hp=1)
        self.card("guest")["hp"]=5
        with patch("engine.checks.dice",return_value=1):self.cast(center="hero")
        self.assertEqual(self.asleep(),{"guest"})

    def test_beast_form_overrides_undead_type_until_concentration_ends(self):
        from tests.test_forms import wizard,morph
        state=wizard()
        r.actor(state,"hero")["creature_type"]="不死生物"
        self.assertTrue(sleep.exempt(r.actor(state,"hero")))
        morph(state)
        self.assertFalse(sleep.exempt(r.actor(state,"hero")))
        r.apply(state,[{"op":"end_concentration"}])
        self.assertTrue(sleep.exempt(r.actor(state,"hero")))

    def test_three_dimensional_center_radius_and_waking_reach(self):
        points=self.s["scene_positions"][PLACE]
        points.update(companion=[0,54,72],guest=[0,66,88],witness=[0,67,88])
        before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"90尺"):self.cast(point=[0,55,72])
        self.assertEqual(self.s,before)
        with patch("engine.checks.dice",return_value=1):self.cast(point=[0,54,72])
        self.assertEqual(self.asleep(),{"companion","guest"})
        self.s["scene_positions"][PLACE]["hero"]=[0,57,76]
        r.apply(self.s,[{"op":"wake_sleep","target":"companion"}])
        self.assertEqual(self.asleep(),{"guest"})

    def test_undetermined_bystander_and_express_safety_condition(self):
        before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"保证"):
            r.apply(self.s,[{"op":"cast","spell":sleep.NAME,"center":"hero"}],user_request="我在脚下施法，但不能波及长风。")
        self.assertEqual(self.s,before)
        self.s["scene_positions"][PLACE].pop("guest")
        before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"位置"):self.cast(point=0)
        self.assertEqual(self.s,before)

    def test_immunity_from_subclass_and_conscious_aura_range(self):
        self.card("companion")["subclass_features"]={"邪术师":["斗转星移"]}
        self.assertTrue(sleep.exempt(self.card("companion")))
        self.card("companion")["subclass_features"]={"野蛮人":["无我狂暴"]}
        self.assertFalse(sleep.exempt(self.card("companion")))
        self.card("companion")["effects"].append({"name":"狂暴"})
        self.assertTrue(sleep.exempt(self.card("companion")))
        c=self.card("hero");c["subclass_features"]={"圣武士":["奉献灵光"]};c["class_levels"]={"圣武士":7}
        self.assertTrue(sleep.devotion(self.s,"companion"))
        self.assertFalse(sleep.devotion(self.s,"guest"))
        self.s["scene_positions"][PLACE]["companion"]=11
        self.assertFalse(sleep.devotion(self.s,"companion"))
        c["class_levels"]["圣武士"]=18
        self.assertTrue(sleep.devotion(self.s,"companion"))
        c["conditions"].append("昏迷")
        self.assertFalse(sleep.devotion(self.s,"companion"))

    def test_damage_zero_absorbed_cleanup_per_source_and_expiry(self):
        self.cast(center="hero")
        c=self.card("companion")
        c["immunities"]=["火焰"];c["temp_hp"]=4;c["conditions"].append("昏迷")
        r.harm(self.s,"companion",4,[],damage_type="火焰")
        self.assertTrue(sleep.sleeping(c))
        r.harm(self.s,"companion",1,[],damage_type="钝击")
        self.assertFalse(sleep.sleeping(c))
        self.assertEqual((c["hp"],c["temp_hp"]),(3,3))
        self.assertIn("昏迷",r.conditions.all_names(c))
        r.clock(self.s,.99)
        self.assertEqual(self.asleep(),{"guest"})
        r.clock(self.s,.01)
        self.assertEqual(self.asleep(),set())
        self.assertEqual(self.card("guest")["hp"],2)

    def test_touch_spends_one_action_sleeping_turns_and_woken_next_turn(self):
        self.combat()
        self.cast(point=0)
        with self.assertRaisesRegex(ValueError,"已用"):r.apply(self.s,[{"op":"wake_sleep","target":"companion"}])
        r.apply(self.s,[{"op":"turn"}])
        self.assertEqual(self.s["combat"]["order"][self.s["combat"]["index"]],"companion")
        self.assertEqual(director.npc_actions({},self.s,"companion",""),[])
        with self.assertRaisesRegex(ValueError,"失能"):r.spend(self.s,"companion","action")
        for _ in range(3):r.apply(self.s,[{"op":"turn"}])
        self.assertEqual(self.s["combat"]["index"],0)
        with self.assertRaisesRegex(ValueError,"伸手"):r.apply(self.s,[{"op":"wake_sleep","target":"guest"}])
        r.apply(self.s,[{"op":"wake_sleep","target":"companion"}])
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["action"],0)
        self.assertEqual(self.asleep(),{"guest"})
        r.apply(self.s,[{"op":"turn"}]);r.spend(self.s,"companion","action")
        self.assertIn("倒地",self.card("companion")["conditions"])

    def test_cannot_erase_sleep_with_an_unpaid_wake_or_wake_self(self):
        self.cast(point=0)
        before=copy.deepcopy(self.s)
        for op in ({"op":"wake_sleep","actor":"companion","target":"companion"},
                   {"op":"effect","actor":"hero","target":"companion","source":sleep.REF},
                   {"op":"ruling","kind":"clear","target":"companion","name":"昏迷","source":"phb:p292"}):
            with self.assertRaises(ValueError):r.apply(self.s,[op])
            self.assertEqual(self.s,before)

    def test_simple_vigil_retains_prone_and_leaves_compound_exploration_to_dm(self):
        self.cast(point=0);r.apply(self.s,[{"op":"wake_sleep","target":"companion"}])
        ctx={"输入":"我在原地安静等整整一分钟，等阿鼓自己醒来。","权威角色与战局":self.s,"当前地点":PLACE}
        scene=sleep.wait_scene(ctx,{"ops":[]},self.s)
        self.assertEqual(scene["minutes"],1)
        self.assertIn("阿鼓睁开眼睛，仍倒在原地。",scene["observations"])
        ctx["输入"]+="再去调查树后的人。"
        self.assertIsNone(sleep.wait_scene(ctx,{"ops":[]},self.s))


if __name__=="__main__":unittest.main()
