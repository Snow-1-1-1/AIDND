"""PHB appendix A via the same transactional operations used by the DM."""
import copy
import unittest
from unittest.mock import patch

from books import library
from dm import player_catalog
from engine import rules as r


class AppendixA(unittest.TestCase):
    def setUp(self):
        self.s=r.initial()
        self.s["scene_location"]="营地"
        self.sources=[{"id":f"phb-{p}","kind":"phb","title":f"PHB {p}"} for p in (290,291,292)]
        self.ops({"op":"create","name":"测试旅行者","race":"人类","class":"法师","background":"智者"},
                 {"op":"spawn","id":"g","monster":"地精"})

    def ops(self,*ops):
        return r.apply(self.s,list(ops),self.sources)

    def card(self,key="hero"):
        return r.actor(self.s,key)

    def test_winning_grapple_contest_respects_printed_monster_immunity(self):
        self.ops({"op":"spawn","id":"b","monster":"报丧妖"})
        for target in ("b","g"):
            state=copy.deepcopy(self.s)
            with self.subTest(target=target),patch("engine.checks.dice",side_effect=[20,1,20,1]):
                r.apply(state,[{"op":"start_combat","actors":["hero",target],
                                "positions":{"hero":0,target:5}}])
                output=r.apply(state,[
                    {"op":"contest","ability":"str","skill":"运动","reason":"擒抱对手",
                     "opponent":{"actor":target,"ability":"dex","skill":"体操"}},
                    {"op":"ruling","when":"success","kind":"condition","name":"擒抱",
                     "target":target,"origin":"hero","source":"phb-290","reason":"擒抱对抗胜出"}
                ],self.sources)
                self.assertEqual(state["rolls"][-1]["contest_winner"],"hero")
                self.assertEqual("擒抱" in r.conditions.all_names(r.actor(state,target)),target=="g")
                self.assertEqual(any("免疫擒抱" in line for line in output),target=="b")

    def test_pickup_count_across_reachable_stacks_is_atomic(self):
        self.s["ground_items"]=[{"item":"银币","location":"营地","position":point,"quantity":qty}
                                for point,qty in ((0,2),([3,4,0],4),(6,10))]
        before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"伸手可及"):
            self.ops({"op":"pickup","item":"银币","quantity":7})
        self.assertEqual(self.s,before)
        start=self.card()["inventory"].get("银币",0)
        self.ops({"op":"pickup","item":"银币","quantity":5})
        self.assertEqual(self.card()["inventory"]["银币"],start+5)
        self.assertEqual([d["quantity"] for d in self.s["ground_items"]],[1,10])
        self.assertEqual(self.card()["inventory_history"][-1]["quantity"],5)

    def test_level_receipt_uses_exhausted_max_and_recovery_uses_new_full_max(self):
        c=self.card()
        full=c["max_hp"]
        c["xp"]=300
        self.status("力竭",levels=4)
        with patch("engine.checks.dice",return_value=3):
            out=self.ops({"op":"level","subclass":"塑能学派","hp_method":"rolled"})
        c=self.card()
        updated=full+max(1,3+r.mod(c,"con"))
        self.assertEqual(c["max_hp"],updated//2)
        self.assertEqual(c["unexhausted_max_hp"],updated)
        self.assertIn(f"生命上限{updated//2}。","".join(out))
        self.assertIn(f"上限为 {updated}。","".join(out))
        from dm import handbook_service as handbook
        question="我的生命值上限是多少？"
        self.assertIn(f"上限为 {updated}",handbook.sheet_answer(question,self.s))
        self.assertEqual(player_catalog.view(c)["unexhausted_max_hp"],updated)
        self.status("力竭",clear=True,levels=1)
        self.assertEqual(self.card()["max_hp"],updated)
        self.assertNotIn("上限减半",handbook.sheet_answer(question,self.s))
        self.assertNotIn("unexhausted_max_hp",player_catalog.view(self.card()))

    def status(self,name,target="hero",clear=False,**opts):
        src=f"phb-{r.conditions.PAGES[name]}"
        self.ops({"op":"ruling","kind":"clear" if clear else "condition","name":name,"target":target,"source":src,"reason":"场景中已经触发条文",**opts})

    def combat(self):
        self.ops({"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":5}})
        self.s["combat"]["index"]=self.s["combat"]["order"].index("hero")

    def roll(self,**opts):
        with patch("engine.checks.dice",return_value=10):
            r.d20(self.s,[],"测试",0,12,actor_key=opts.pop("actor_key","hero"),**opts)
        return self.s["rolls"][-1]

    def test_squeeze_only_charges_inside_passage_and_modifies_rolls_until_exit(self):
        self.combat()
        step={"op":"move","actor":"hero","feet":10}
        self.ops({**step,"passage":{"start":5,"end":15,"size":"小型"}})
        self.assertEqual(r.turn_budget(self.s,"hero")["feet"],15)
        self.assertEqual(self.roll(attack=True,target_key="g")["advantage"],-1)
        self.assertEqual(self.roll(actor_key="g",attack=True,target_key="hero")["advantage"],1)
        self.assertEqual(self.roll(save_ability="dex")["advantage"],-1)
        self.assertEqual(self.roll(save_ability="str")["advantage"],0)
        self.ops(step)
        self.assertEqual(r.turn_budget(self.s,"hero")["feet"],0)
        self.assertEqual(self.roll(save_ability="dex")["advantage"],0)

    def test_local_pages_cover_every_condition(self):
        self.assertEqual(len(r.conditions.PAGES),15)
        for name,p in r.conditions.PAGES.items():
            with self.subTest(name=name):self.assertIn(name,library.page("phb",p))

    def test_senses_check_fail_without_rolling_and_advantage_cancels_once(self):
        for name,sense in [("目盲","sight"),("耳聋","hearing")]:
            self.status(name)
            with patch("engine.checks.dice",side_effect=AssertionError("auto failure rolled")):
                self.ops({"op":"check","ability":"wis","reason":"搜寻线索","dc":5,"sense":sense})
            self.assertEqual(self.s["rolls"][-1]["faces"],[])
        self.assertEqual(self.roll(attack=True,target_key="g")["advantage"],-1)
        self.assertEqual(self.roll(attack=True,actor_key="g",target_key="hero")["advantage"],1)
        self.status("中毒","g")
        self.assertEqual(self.roll(attack=True,actor_key="g",target_key="hero")["advantage"],0)

    def test_charm_source_and_fear_line_of_sight(self):
        self.status("魅惑","hero",origin="g")
        with self.assertRaisesRegex(ValueError,"魅惑者"):self.ops({"op":"attack","target":"g"})
        self.assertEqual(self.roll(actor_key="g",target_key="hero",ability="cha",context={"social":True})["advantage"],1)
        self.assertEqual(self.roll(actor_key="g",target_key="hero",ability="cha")["advantage"],0)
        self.status("恐慌","hero",origin="g")
        self.assertEqual(self.roll(ability="dex")["advantage"],-1)
        self.assertEqual(self.roll(ability="dex",context={"unseen_origins":["g"]})["advantage"],0)
        self.combat()
        # A route that crosses the source is also an approach.
        with self.assertRaisesRegex(ValueError,"靠近"):self.ops({"op":"move","feet":15})
        self.ops({"op":"move","feet":-5})

    def test_grapple_release_on_forced_separation_or_incapacitated_grappler(self):
        self.combat()
        self.status("擒抱",origin="g")
        self.assertEqual(r.effects.speed(self.card()),0)
        self.ops({"op":"ruling","kind":"displacement","target":"hero","feet":-10,"source":"phb-290","reason":"被冲击推出触及范围"})
        self.assertNotIn("擒抱",r.effects.effect_names(self.card()))
        self.s["combat"]["positions"]["hero"]=0
        self.status("擒抱",origin="g")
        self.status("失能","g")
        self.assertNotIn("擒抱",r.effects.effect_names(self.card()))
        self.assertGreater(r.effects.speed(self.card("g")),0)
        with self.assertRaisesRegex(ValueError,"不能"):r.spend(self.s,"g","reaction")

    def test_prone_crawling_standing_and_five_foot_attack_boundary(self):
        self.combat();self.status("倒地")
        self.assertEqual(self.roll(attack=True,target_key="g")["advantage"],-1)
        self.assertEqual(self.roll(attack=True,actor_key="g",target_key="hero")["advantage"],1)
        self.s["combat"]["positions"]["g"]=10
        self.assertEqual(self.roll(attack=True,actor_key="g",target_key="hero")["advantage"],-1)
        self.ops({"op":"move","feet":5},{"op":"stand"})
        self.assertNotIn("倒地",r.effects.effect_names(self.card()))
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["feet"],5)

    def test_grapple_releases_beyond_reach_on_an_elevated_surface(self):
        self.combat()
        self.status("擒抱",origin="g")
        for height,held in ((4,True),(5,False)):
            self.s["combat"]["positions"]["hero"]=[2,0,height]
            r.conditions.release_grapples(self.s)
            self.assertEqual("擒抱" in r.effects.effect_names(self.card()),held)

    def test_statue_pauses_ailments_and_resists_damage_once(self):
        self.ops({"op":"effect","target":"hero","name":"中毒","minutes":10,"reason":"毒雾暴露","source":"phb-292"})
        self.assertEqual(self.roll(ability="int")["advantage"],-1)
        self.ops({"op":"advance","minutes":2})
        self.status("石化",minutes=5)
        hp=self.card()["hp"]
        self.card()["resistances"]=["火焰"]
        r.harm(self.s,"hero",5,[],damage_type="火焰");r.harm(self.s,"hero",5,[],damage_type="毒素")
        self.assertEqual(self.card()["hp"],hp-2)
        self.status("中毒")
        self.assertNotIn("中毒",r.effects.effect_names(self.card()))
        self.ops({"op":"advance","minutes":7})
        self.assertIn("中毒",r.effects.effect_names(self.card()))
        self.assertEqual(self.card()["effects"][0]["until"],15)
        self.ops({"op":"advance","minutes":6})
        self.assertNotIn("中毒",r.effects.effect_names(self.card()))

    def test_unconscious_drops_items_and_recovery_allows_local_pickup(self):
        held=self.card()["hands"]["main"];self.assertTrue(held)
        before=self.card()["inventory"][held]
        self.s["scene_positions"]={"营地":{"hero":12}}
        self.status("昏迷")
        self.assertEqual(self.card()["inventory"].get(held,0),before-1)
        self.assertIn("倒地",r.effects.effect_names(self.card()))
        self.assertEqual(self.card()["hands"]["main"],"")
        self.status("昏迷",clear=True)
        self.assertEqual(self.s["ground_items"][0]["position"],12)
        self.assertEqual(self.card()["inventory_history"][-1]["quantity"],-1)
        self.s["scene_positions"]["营地"]["hero"]=18
        with self.assertRaisesRegex(ValueError,"伸手可及"):self.ops({"op":"pickup","item":held})
        self.s["scene_positions"]["营地"]["hero"]=17
        self.s["scene_location"]="别处"
        with self.assertRaisesRegex(ValueError,"当前地点"):self.ops({"op":"pickup","item":held})
        self.s["scene_location"]="营地";self.ops({"op":"stand"},{"op":"pickup","item":held})
        self.assertEqual(self.card()["inventory"][held],before)
        self.assertEqual(self.s["ground_items"],[])
        self.assertEqual(self.card()["inventory_history"][-1]["quantity"],1)

    def test_separated_member_drops_at_own_location_and_cannot_pick_up_camp_items(self):
        self.ops({"op":"create","actor":"companion","name":"守桥人","race":"人类","class":"战士","background":"士兵"})
        member=self.card("companion")
        member.update(travel_location="桥头",travel_separated=True)
        held=member["hands"]["main"]
        self.s["scene_positions"]={"桥头":{"companion":12}}
        r.conditions.drop_held(self.s,"companion",[])
        drop=next(d for d in self.s["ground_items"] if d["item"]==held)
        self.assertEqual((drop["location"],drop["position"]),("桥头",12))
        camp_item={"item":"粉笔","quantity":1,"location":"营地","position":None}
        self.s["ground_items"].append(camp_item)
        with self.assertRaisesRegex(ValueError,"当前地点"):
            self.ops({"op":"pickup","actor":"companion","item":"粉笔"})
        self.assertIn(camp_item,self.s["ground_items"])
        self.s["scene_location"]="桥头"
        self.ops({"op":"pickup","actor":"companion","item":held})
        self.assertEqual(self.card("companion")["inventory_history"][-1]["source"],"从地面拾回 · 桥头")

    def test_auto_saves_critical_range_and_invisibility(self):
        self.combat()
        for name in ("昏迷","麻痹","石化","震慑"):
            with self.subTest(name=name):
                self.status(name,"g")
                for ab in ("str","dex"):self.assertTrue(self.roll(actor_key="g",save_ability=ab)["automatic"])
                self.assertEqual(r.conditions.critical_near(self.s,"hero","g"),name in {"昏迷","麻痹"})
                self.assertEqual(self.roll(attack=True,target_key="g")["advantage"],1)
                self.status(name,"g",clear=True)
        self.status("倒地","g",clear=True);self.status("隐形","g")
        self.assertEqual(self.roll(attack=True,target_key="g")["advantage"],-1)
        self.status("隐形","g",clear=True);self.status("麻痹","g")
        self.s["combat"]["positions"]["g"]=6
        self.assertFalse(r.conditions.critical_near(self.s,"hero","g"))

    def test_restrained_and_duplicate_conditions(self):
        self.status("束缚",minutes=2);self.status("束缚",minutes=5)
        self.assertEqual(self.roll(save_ability="dex")["advantage"],-1)
        self.assertEqual(r.effects.speed(self.card()),0)
        self.ops({"op":"advance","minutes":2})
        self.assertEqual(self.roll(attack=True,target_key="g")["advantage"],-1)
        self.ops({"op":"advance","minutes":3})
        self.assertGreater(r.effects.speed(self.card()),0)

    def test_six_levels_accumulate_and_maximum_life_restores(self):
        hp=self.card()["max_hp"]
        for n in range(1,7):
            self.status("力竭")
            c=self.card();v=player_catalog.view(c)
            self.assertEqual(v["exhaustion"],n)
            self.assertEqual(len(v["exhaustion_effects"]),n)
            self.assertEqual(v["effective_speed"],30 if n==1 else 15 if n<5 else 0)
            self.assertEqual(c["max_hp"],hp if n<4 else hp//2)
            self.assertEqual(self.roll(ability="int")["advantage"],-1)
            self.assertEqual(self.roll(save_ability="wis")["advantage"],-1 if n>=3 else 0)
            self.assertEqual(self.roll(attack=True,target_key="g")["advantage"],-1 if n>=3 else 0)
        self.assertEqual(self.card()["status"],"dead")

    def test_fed_long_rest_recovers_exactly_one_and_skips_unfed(self):
        hp=self.card()["max_hp"]
        self.status("力竭",levels=4)
        self.ops({"op":"rest","kind":"long"})
        self.assertEqual(self.card()["max_hp"],hp//2)
        self.ops({"op":"advance","minutes":1440})
        self.card()["inventory"]["口粮"]=1
        self.card()["inventory"]["壶"]=1
        self.card()["water_containers"]={"壶":128}
        self.ops({"op":"rest","kind":"long","meals":{"hero":{"food":"口粮","water":"壶","hot":False}}})
        self.assertEqual(self.card()["exhaustion"],3)
        self.assertEqual(self.card()["max_hp"],hp)
        self.assertEqual(self.card()["inventory"]["口粮"],0)

    def test_initiative_is_an_ability_check_and_spellbook_respects_timed_incapacitation(self):
        self.status("中毒")
        self.combat()
        initiative=next(v for v in self.s["rolls"] if self.card()["name"]+" 先攻" in v["text"])
        self.assertEqual(initiative["advantage"],-1);self.assertEqual(len(initiative["faces"]),2)
        self.status("麻痹",minutes=1)
        sheet=player_catalog.view(self.card())
        self.assertIn("失能",[v["name"] for v in sheet["effective_conditions"]])
        self.assertTrue(sheet["spellbook"])
        self.assertTrue(all(not v["available"] and not v["ritual"] for v in sheet["spellbook"]))

    def test_exhausted_initiative_explains_disadvantage_and_cancellation(self):
        self.status("力竭")
        for feral in (False,True):
            state=copy.deepcopy(self.s)
            if feral:state["party"]["hero"]["class_levels"]["野蛮人"]=7
            r.apply(state,[{"op":"start_combat","actors":["hero","g"]}])
            roll=next(v for v in state["rolls"] if self.card()["name"]+" 先攻" in v["text"])
            self.assertIn("力竭",roll["text"])
            self.assertEqual("与优势抵消" in roll["text"],feral)
            self.assertEqual((roll["advantage"],len(roll["faces"])),(0,1) if feral else (-1,2))

    def test_revivify_after_fatal_exhaustion_uses_slot_gem_and_removes_one_level(self):
        self.ops({"op":"create","actor":"companion","name":"牧师","race":"人类","class":"牧师","background":"侍僧"})
        cleric=self.card("companion")
        cleric["level"]=cleric["class_levels"]["牧师"]=5
        cleric["slots"]=[4,3,2];cleric["inventory"]["钻石（300 gp）"]=1
        for book in (cleric,cleric["spellbooks"]["牧师"]):
            book["spells"].append("回生术");book["prepared"].append("回生术")
        self.status("力竭",levels=6)
        with self.assertRaisesRegex(ValueError,"空位"):
            self.ops({"op":"revive","actor":"companion","target":"hero","spell":"回生术","item":"钻石（300 gp）"})
        self.ops({"op":"equip","actor":"companion","main":""})
        self.ops({"op":"revive","actor":"companion","target":"hero","spell":"回生术","item":"钻石（300 gp）"})
        self.assertEqual((self.card()["status"],self.card()["hp"],self.card()["exhaustion"]),("alive",1,5))
        self.assertEqual(self.card("companion")["inventory"]["钻石（300 gp）"],0)
        self.assertEqual(self.card("companion")["slots"],[4,3,1])
