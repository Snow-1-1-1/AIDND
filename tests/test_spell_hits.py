import unittest
from unittest.mock import patch

from books import library
from dm import player_catalog
from engine import rules as r


class SpellAttackRiders(unittest.TestCase):
    def test_disintegrate_zero_hp_and_revival(self):
        from copy import deepcopy
        caster=self.card("hero")
        caster["class_levels"]["法师"]=caster["level"]=13
        caster["slots"]=[4,3,3,3,2,1,1]
        caster["inventory"]["材料包"]=1
        for book in (caster,caster["spellbooks"]["法师"]):
            book["spells"].append("解离术")
            book["prepared"].append("解离术")
        for rank,save,hp,left in ((6,20,50,50),(6,1,51,1),(6,1,50,0),(7,1,53,0)):
            trial=deepcopy(self.s)
            r.actor(trial,"companion").update(hp=hp,max_hp=100)
            victim=r.actor(trial,"companion")
            victim["inventory"].update({"长剑":1,"长剑+1":1,"旧盾":2})
            alias=r.divination.item_key(victim["id"],"旧盾")
            fact={"source":"dmg:r148-409","evidence":"M1","quote":"这面旧盾是引弹盾。"}
            trial["arcane_items"]={alias:fact}
            victim["hands"]["main"]="长剑"
            victim["inventory"]["防护法杖"]=1
            charge={"remaining":2,"max":10,"day":0}
            victim["item_charges"]={"防护法杖":charge.copy()}
            victim["inventory"]["防护戒指"]=1
            victim["attuned"]=["防护戒指"]
            victim["worn_magic"]={"防护戒指":{"requires_attunement":True,"AC":1,"save":1}}
            r.recalc_ac(victim)
            self.assertIn(("已穿戴魔法物品",1),r.ac_components(victim))
            trial["ground_items"]=[{"item":"长剑","quantity":1,"location":"庭院","position":12}]
            with self.subTest(rank=rank,save=save,hp=hp),patch("engine.checks.dice",side_effect=lambda n:save if n==20 else 1):
                r.apply(trial,[{"op":"cast","spell":"解离术","target":"companion","rank":rank}])
                unit=r.actor(trial,"companion")
                self.assertEqual(unit["hp"],left)
                self.assertEqual(bool(unit.get("disintegrated")),left==0)
                self.assertEqual(unit["attuned"],["防护戒指"] if left else [])
                self.assertEqual(bool(unit["worn_magic"]),bool(left))
                self.assertEqual(("已穿戴魔法物品",1) in r.ac_components(unit),bool(left))
                self.assertEqual(unit["ac"],sum(value for _,value in r.ac_components(unit)))
                if not left:
                    self.assertTrue(any(row["item"]=="防护戒指" for row in trial["ground_items"]))
                    self.assertEqual([row["item"] for row in trial["ground_items"]].count("长剑"),1)
                    self.assertTrue(any(row["item"]=="长剑+1" and row["magical"] for row in trial["ground_items"]))
                    saved=[row for row in trial["ground_items"] if row["item"]=="旧盾"]
                    self.assertEqual([row["quantity"] for row in saved],[1])
                    self.assertNotIn(alias,trial["arcane_items"])
                    ground_key=r.divination.item_key(saved[0]["location"],"旧盾")
                    self.assertEqual(trial["arcane_items"][ground_key],fact)
                    recovered=deepcopy(trial)
                    self.assertNotIn("防护法杖",unit["item_charges"])
                    staff=next(row for row in recovered["ground_items"] if row["item"]=="防护法杖")
                    self.assertEqual(staff["item_charge"],charge)
                    staff_recovery=deepcopy(recovered)
                    r.apply(staff_recovery,[{"op":"pickup","actor":"hero","item":"防护法杖"}])
                    self.assertEqual(r.actor(staff_recovery,"hero")["item_charges"]["防护法杖"],charge)
                    r.apply(recovered,[{"op":"pickup","actor":"hero","item":"旧盾"}])
                    self.assertEqual(recovered["arcane_items"][r.divination.item_key(r.actor(recovered,"hero")["id"],"旧盾")],fact)
                    self.assertFalse(unit["hands"]["main"])
                    self.assertNotIn("长剑",unit["inventory"])
                    self.assertEqual(unit["status"],"dead")
                    for fields,reason in (({"spoken_name":"旁人"},"姓名"),
                                          ({"spoken_name":unit["name"],"point":0,"space":11},"10尺"),
                                          ({"spoken_name":unit["name"],"point":0,"space":0},"占据")):
                        before=deepcopy(trial)
                        with self.assertRaisesRegex(ValueError,reason):
                            r.apply(trial,[{"op":"revive","spell":"完全复生术","target":"companion",**fields}])
                        self.assertEqual(trial,before)
                    for spell in ("回生术","死者复活","复生术"):
                        with self.assertRaisesRegex(ValueError,"解离后"):
                            r.apply(trial,[{"op":"revive","spell":spell,"target":"companion"}])

    def test_thunderwave_moves_only_failed_saves(self):
        from copy import deepcopy
        caster=self.card("hero")
        for book in (caster,caster["spellbooks"]["法师"]):
            book["spells"].append("雷鸣波")
            book["prepared"].append("雷鸣波")
        unlocated=deepcopy(self.s)
        del unlocated["combat"]["positions"]["companion"]
        before=deepcopy(unlocated)
        op={"op":"cast","spell":"雷鸣波","cube_min":[0,-7.5,-7.5]}
        with self.assertRaisesRegex(ValueError,"同场生物的位置"):
            r.apply(unlocated,[op])
        self.assertEqual(unlocated,before)
        unlocated["party"]["companion"].update(travel_separated=True,travel_location="城外")
        r.apply(unlocated,[op])
        self.assertNotIn("thunder_witness",unlocated["party"]["companion"])
        trial=deepcopy(self.s)
        trial["combat"]["positions"].update(hero=0,companion=15,g=5,s=16)
        place=trial.get("scene_location","")
        box={"item":"木盒","extent":2,"position":14,"location":place,"quantity":1}
        trial["ground_items"]=[{**box,"light_object":"lit"},{**box,"position":15},{**box,"fixed":True}]
        trial["light_objects"]={"lit":{"id":"lit","point":14,"place":place,"name":"木盒"}}
        with patch("engine.checks.dice",side_effect=lambda n:1 if n==20 else 3):
            r.apply(trial,[{"op":"cast","spell":"雷鸣波","target":"g","cube_min":[0,-7.5,-7.5]}])
        self.assertEqual(trial["combat"]["positions"],{"hero":0,"companion":25,"g":15,"s":16})
        self.assertEqual([o["position"] for o in trial["ground_items"]],[24,15,14])
        self.assertEqual(trial["light_objects"]["lit"]["point"],24)
        for distance,condition,silenced,heard in ((300,None,False,True),(301,None,False,False),
                                                  (100,"耳聋",False,False),(100,None,True,False)):
            trial=deepcopy(self.s)
            trial["scene_location"]="庭院"
            trial["combat"]["positions"].update(hero=0,g=5,s=distance)
            observer=r.actor(trial,"s")
            observer["location"]="庭院"
            if condition:observer["conditions"]=[condition]
            if silenced:
                owner=r.actor(trial,"companion")
                owner["concentration"]="沉默术"
                trial["silence_areas"]=[{"owner":"companion","owner_id":owner["id"],"point":[distance,0,0],
                                         "place":"庭院","until":trial["minutes"]+10}]
            with self.subTest(distance=distance,condition=condition,silenced=silenced):
                out=r.apply(trial,[{"op":"cast","spell":"雷鸣波","cube_min":[0,-7.5,-7.5]}])
                self.assertEqual("last_heard_thunder" in r.actor(trial,"s"),heard)
                self.assertIs(r.actor(trial,"s")["thunder_witness"]["听见巨响"],heard)
                self.assertIn("你听见一声雷霆巨响。",out)
                if heard:
                    from dm import director
                    world={**director.fresh_world(),"location":"庭院"}
                    ctx=director.context("我观察骷髅的反应。",[],trial,world,[],"")
                    memory=ctx["权威角色与战局"]["enemies"]["s"]["last_heard_thunder"]
                    self.assertEqual((memory["place"],memory["sound"]),("庭院","雷霆巨响"))
        for active,start,save,end in ((True,-10,1,-20),(True,10,20,10),(False,[0,6,8],1,[0,12,16])):
            trial=deepcopy(self.s)
            trial["combat"]["active"]=active
            trial["scene_location"]="庭院"
            pos=trial["combat"]["positions"] if active else trial.setdefault("scene_positions",{}).setdefault("庭院",{})
            pos.update(hero=0,g=start,companion=-35,s=35)
            with self.subTest(active=active,save=save),patch("engine.checks.dice",side_effect=lambda n:save if n==20 else 3):
                r.apply(trial,[{"op":"cast","spell":"雷鸣波","target":"g"}])
                pos=trial["combat"]["positions"] if active else trial["scene_positions"]["庭院"]
                self.assertEqual(pos["g"],end)
                self.assertEqual(r.actor(trial,"g")["hp"],75-(3 if save==20 else 6))

    def test_whispers_reaction_uses_speed_not_own_turn_movement(self):
        from copy import deepcopy
        from tests.test_rules import make
        state=r.initial()
        make(state,"吟游诗人",spells=["不谐低语"])
        make(state,role="companion")
        r.apply(state,[{"op":"spawn","id":"g","monster":"地精"},
                       {"op":"start_combat","actors":["hero","companion","g"],"positions":{"hero":0,"companion":-10,"g":50}}])
        state["combat"].update(order=["hero","companion","g"],index=0)
        for available,prone,limit,travel in ((1,False,30,30),(0,False,30,0),(1,True,30,15),(1,False,7,7)):
            trial=deepcopy(state)
            trial["party"]["companion"].update(hp=40,max_hp=40,conditions=["倒地"] if prone else [])
            r.turn_budget(trial,"companion").update(feet=2,reaction=available)
            with self.subTest(available=available,prone=prone,limit=limit),patch("engine.checks.dice",return_value=1):
                r.apply(trial,[{"op":"cast","spell":"不谐低语","target":"companion","safe_feet":limit}])
                self.assertEqual(trial["combat"]["positions"]["companion"],-10-travel)
                budget=r.turn_budget(trial,"companion")
                self.assertEqual((budget["feet"],budget["reaction"]),(2,0))

    def test_deafened_target_auto_saves_against_whispers(self):
        from tests.test_rules import make
        from copy import deepcopy
        state=r.initial()
        make(state,"吟游诗人",spells=["不谐低语"])
        make(state,role="companion")
        state["scene_location"]="庭院"
        state["scene_positions"]={"庭院":{"hero":0,"companion":60}}
        state["party"]["hero"]["slots"]=[4,2]
        for rank in (1,2):
            trial=deepcopy(state)
            target=trial["party"]["companion"]
            target.update(conditions=["耳聋"],hp=40,max_hp=40)
            with patch("engine.checks.dice",return_value=3) as dice:
                out=r.apply(trial,[{"op":"cast","spell":"不谐低语","target":"companion","rank":rank}])
            self.assertEqual([call.args for call in dice.call_args_list],[(6,)]*(rank+2))
            self.assertEqual(trial["party"]["companion"]["hp"],40-3*(rank+2)//2)
            self.assertTrue(any("自动成功" in line for line in out))
            self.assertEqual(trial["scene_positions"],state["scene_positions"])

    def setUp(self):
        self.s=r.initial()
        self.ops({"op":"create","name":"术者","race":"人类","class":"法师","background":"智者"},
                 {"op":"create","actor":"companion","name":"牧师","race":"人类","class":"牧师","background":"侍僧"},
                 {"op":"spawn","id":"s","monster":"骷髅"},{"op":"spawn","id":"g","monster":"地精"})
        for key,spells in [("hero",["冷冻射线","电爪","冻寒之触","致病射线"]),("companion",["曳光弹","疗伤术"])]:
            c=self.card(key)
            for book in [c,c["spellbooks"][c["class"]]]:
                book["spells"]=spells[:];book["prepared"]=spells[:]
            c["hands"]={"main":"","off":""};c["shield"]=False;c["slots"]=[4,2]
        self.ops({"op":"start_combat","actors":["hero","companion","g","s"],"positions":{"hero":0,"companion":0,"g":25,"s":30}})
        self.s["combat"].update(order=["hero","g","s","companion"],index=0)
        for t in ("s","g","companion"):self.card(t).update(hp=75,max_hp=75)

    def card(self,k):
        return r.actor(self.s,k)

    def test_printed_grapple_immunity_matches_condition_name(self):
        self.ops({"op":"spawn","id":"banshee","monster":"报丧妖"})
        self.s["combat"]["positions"].update(banshee=5,g=5)
        out=[]
        for key in ("banshee","g"):
            r.conditions.apply_condition(self.s,key,"擒抱",{"origin":"hero"},out)
        self.assertIn("免疫擒抱"," ".join(out))
        self.assertNotIn("擒抱",r.conditions.all_names(self.card("banshee")))
        self.assertIn("擒抱",r.conditions.all_names(self.card("g")))

    def test_blight_on_registered_shrub(self):
        from copy import deepcopy
        caster=self.card("hero")
        caster["class_levels"]["法师"]=caster["level"]=7
        caster["slots"]=[4,3,3,1]
        for book in (caster,caster["spellbooks"]["法师"]):
            book["spells"].append("枯萎术")
            book["prepared"].append("枯萎术")
        self.s["scene_location"]="庭院"
        shrub={"item":"灌木","magical":False,"position":30,"location":"庭院","quantity":1}
        self.s["ground_items"]=[shrub]
        op={"op":"cast","spell":"枯萎术","plant":"灌木"}
        for faces,rank,hp,remaining in (([20,1],4,70,6),([20,20],5,70,34),([20,1],5,70,0)):
            trial=deepcopy(self.s)
            hero=r.actor(trial,"hero")
            hero["class_levels"]["法师"]=hero["level"]=9
            hero["slots"]=[4,3,3,3,1]
            trial["ground_items"][0].update(magical=True,hp=hp,save_bonus={"con":1})
            with self.subTest(faces=faces,rank=rank),patch("engine.checks.dice",side_effect=faces) as dice:
                r.apply(trial,[{**op,"rank":rank}])
                self.assertEqual([call.args for call in dice.call_args_list],[(20,),(20,)])
                row=trial["ground_items"][0]
                self.assertEqual(row["hp"],remaining)
                self.assertEqual(bool(row.get("withered")),remaining==0)
        for change in ({"position":31},{"magical":True},{"covered":True},{"withered":True},{"location":"林地"}):
            trial=deepcopy(self.s)
            trial["ground_items"][0].update(change)
            before=deepcopy(trial)
            with self.subTest(change=change),self.assertRaises(ValueError):r.apply(trial,[op])
            self.assertEqual(before,trial)
        with patch("engine.checks.dice",side_effect=AssertionError("普通植物无需投骰")):
            result=self.ops(op)
        self.assertTrue(self.s["ground_items"][0]["withered"])
        self.assertIn("灌木枯萎死去，无需豁免。",result)
        self.assertEqual(self.card("hero")["slots"][3],0)

    def test_blight_uses_current_creature_type_before_rolling_damage(self):
        from copy import deepcopy
        caster=self.card("hero")
        caster["class_levels"]["法师"]=caster["level"]=9
        caster["slots"]=[4,3,3,3,1]
        for book in (caster,caster["spellbooks"]["法师"]):
            book["spells"].append("枯萎术")
            book["prepared"].append("枯萎术")
        for key,monster in (("plant","毒气孢子"),("construct","石魔像")):
            self.ops({"op":"spawn","id":key,"monster":monster})
            self.s["combat"]["positions"][key]=15
        for active in (False,True):
            for feet,extra,error in ((30,{},None),(31,{},"距离"),(None,{},"位置"),(30,{"cover":"total"},"掩护")):
                trial=deepcopy(self.s)
                trial["scene_location"]="庭院"
                trial["enemies"]["plant"]["location"]="庭院"
                trial["combat"]["active"]=active
                positions=trial["combat"]["positions"] if active else trial.setdefault("scene_positions",{}).setdefault("庭院",{})
                positions["hero"]=0
                if feet is None:positions.pop("plant",None)
                else:positions["plant"]=feet
                op={"op":"cast","spell":"枯萎术","targets":["plant"],**extra}
                with self.subTest(active=active,feet=feet,extra=extra):
                    if error:
                        before=deepcopy(trial)
                        with self.assertRaisesRegex(ValueError,error):r.apply(trial,[op])
                        self.assertEqual(trial,before)
                    else:r.apply(trial,[op])
        for target,rank,save,expected in (("plant",4,1,64),("plant",5,20,36),("s",4,1,0),("construct",4,1,0)):
            trial=deepcopy(self.s)
            r.actor(trial,target).update(hp=100,max_hp=100)
            with self.subTest(target=target,rank=rank),patch("engine.checks.dice",return_value=save) as dice:
                r.apply(trial,[{"op":"cast","spell":"枯萎术","target":target,"rank":rank}])
                self.assertEqual(r.actor(trial,target)["hp"],100-expected)
                self.assertEqual([c.args for c in dice.call_args_list],[(20,),(20,)] if expected else [])

    def test_healing_word_needs_sight_but_target_need_not_hear(self):
        healer=self.card("companion")
        for book in (healer,healer["spellbooks"]["牧师"]):
            book["spells"].append("治愈真言")
            book["prepared"].append("治愈真言")
        self.advance_to("companion")
        self.card("hero").update(hp=0,status="dying",conditions=["耳聋"])
        slots=self.card("companion")["slots"][:]
        from copy import deepcopy
        op={"op":"cast","spell":"治愈真言","actor":"companion","target":"hero"}
        for feet,extra,reason in ((61,{},"距离"),(60,{"cover":"total"},"掩护"),
                                  (60,{"targets":["companion"]},"目标")):
            self.s["combat"]["positions"]["hero"]=feet
            before=deepcopy(self.s)
            with self.subTest(feet=feet,extra=extra),self.assertRaisesRegex(ValueError,reason):
                self.ops({**op,**extra})
            self.assertEqual(self.s,before)
        with patch.object(r.exploration_magic,"dark_line",return_value=True),self.assertRaisesRegex(ValueError,"看见"):
            self.cast("治愈真言","hero","companion")
        self.assertEqual(self.card("companion")["slots"],slots)
        self.cast("治愈真言","hero","companion")
        self.assertEqual(self.card("hero")["status"],"alive")
        self.assertGreater(self.card("hero")["hp"],0)

    def test_cure_wounds_cannot_restore_skeleton(self):
        self.advance_to("companion")
        self.s["combat"]["positions"]["s"]=5
        self.card("s")["hp"]=1
        out=self.cast("疗伤术","s","companion")
        self.assertEqual(self.card("s")["hp"],1)
        self.assertIn("未受到治疗效果"," ".join(out))

    def test_touch_healing_checks_location_and_path_without_requiring_sight(self):
        from copy import deepcopy
        self.advance_to("companion")
        op={"op":"cast","actor":"companion","spell":"疗伤术","targets":["hero"]}
        self.card("hero")["hp"]=1
        for extra in ({"cover":"total"},{"path":{"hero":{"barriers":[{"material":"木","inches":2}]}}}):
            before=deepcopy(self.s)
            with self.assertRaises(ValueError):self.ops({**op,**extra})
            self.assertEqual(self.s,before)
        self.card("hero").update(travel_separated=True,travel_location="城外")
        with self.assertRaisesRegex(ValueError,"场景"):self.ops(op)
        self.card("hero")["travel_separated"]=False
        self.card("companion")["conditions"].append("目盲")
        self.ops(op)
        self.assertGreater(self.card("hero")["hp"],1)

    def test_prayer_rechecks_recipient_after_reload_and_combat_end(self):
        import json
        self.advance_to("companion")
        caster=self.card("companion")
        for book in (caster,caster["spellbooks"]["牧师"]):
            book["spells"].append("治疗祷言")
            book["prepared"].append("治疗祷言")
        slots=caster["slots"][:]
        self.card("hero")["hp"]=1
        self.ops({"op":"cast","actor":"companion","spell":"治疗祷言","target":"hero"})
        self.ops({"op":"end_combat"})
        self.card("hero").update(travel_separated=True,travel_location="另一间旅店")
        self.s=json.loads(json.dumps(self.s))
        with patch("engine.checks.dice",side_effect=AssertionError("离场的目标不能产生治疗骰")):
            out=self.ops({"op":"continue_cast","actor":"companion"})
        self.assertIn("所在的场景"," ".join(out))
        self.assertEqual(self.card("hero")["hp"],1)
        self.assertEqual(self.card("companion")["slots"],slots)
        self.assertFalse(self.card("companion").get("long_cast"))

    def test_mass_healing_word_mixed_targets_share_one_healing_roll(self):
        self.advance_to("companion")
        caster=self.card("companion")
        caster["class_levels"]["牧师"]=caster["level"]=5
        caster["slots"]=[4,3,2]
        for book in (caster,caster["spellbooks"]["牧师"]):
            book["spells"].append("群体治愈真言")
            book["prepared"].append("群体治愈真言")
        self.card("hero")["creature_type"]="构装体"
        for key in ("g","s","companion","hero"):self.card(key)["hp"]=1
        count=len(self.s["rolls"])
        from copy import deepcopy
        before=deepcopy(self.s)
        with patch("engine.checks.dice",side_effect=AssertionError("校验目标前不能掷治疗骰")):
            with self.assertRaisesRegex(ValueError,"掩护"):
                self.ops({"op":"cast","actor":"companion","spell":"群体治愈真言",
                          "targets":["g","s","companion"],"cover":{"s":"total"}})
        self.assertEqual(self.s,before)
        self.ops({"op":"cast","actor":"companion","spell":"群体治愈真言","targets":["g","s","companion","hero"]})
        self.assertEqual(len(self.s["rolls"])-count,1)
        self.assertEqual(self.card("g")["hp"],self.card("companion")["hp"])
        self.assertGreater(self.card("g")["hp"],1)
        self.assertEqual(self.card("s")["hp"],1)
        self.assertEqual(self.card("hero")["hp"],1)

    def test_healing_eligibility_tracks_polymorph_and_reversion(self):
        from engine import rules_spells
        from tests.test_forms import wizard,morph
        state=wizard()
        def try_healing(expected):
            unit=r.actor(state,"hero")
            unit["hp"]=1
            rules_spells.heal_living(unit,1,[])
            self.assertEqual(unit["hp"],expected)
        r.actor(state,"hero")["creature_type"]="不死生物"
        try_healing(1)
        morph(state)
        try_healing(2)
        r.apply(state,[{"op":"end_concentration"}])
        try_healing(1)

    def test_life_domain_uses_actual_slot_and_cleric_level(self):
        from engine import rules_spells
        caster={"class":"战士","level":18,"class_levels":{"战士":2,"牧师":16},"subclasses":{"牧师":"生命领域"}}
        out=[]
        with patch("engine.checks.dice",return_value=1) as roll:
            amount=rules_spells.healing_amount(self.s,caster,"群体治愈真言",4,2,4,3,out)
        self.assertEqual((amount,roll.call_count),(11,2))
        self.assertIn("生命门徒 +6",out[-1])
        caster["class_levels"]["牧师"]=17
        with patch("engine.checks.dice",side_effect=AssertionError("极效治疗直接取最大值")):
            amount=rules_spells.healing_amount(self.s,caster,"疗伤术",2,2,8,3,out)
        self.assertEqual(amount,23)
        self.assertIn("极效治疗",out[-1])

    def test_blessed_healer_once_per_cast_and_can_decline(self):
        import copy
        self.advance_to("companion")
        caster=self.card("companion")
        caster["subclasses"]["牧师"]="生命领域"
        caster["class_levels"]["牧师"]=caster["level"]=7
        caster["hp"]=1
        caster["slots"]=[4,3,3,1]
        spell="群体治愈真言"
        for book in (caster,caster["spellbooks"]["牧师"]):
            book["spells"].append(spell)
            book["prepared"].append(spell)
        for key in ("hero","g","s"):self.card(key)["hp"]=1
        for targets,use,bonus in ((["hero","g","s"],True,6),(["hero","g"],False,0),(["s"],True,0),(["companion"],True,0)):
            branch=copy.deepcopy(self.s)
            with self.subTest(targets=targets,use=use),patch("engine.checks.dice",return_value=1):
                out=r.apply(branch,[{"op":"cast","actor":"companion","spell":spell,"rank":4,"targets":targets,"blessed_healer":use}])
            self.assertEqual(sum("神佑医者" in line for line in out),int(bool(bonus)))
            if "companion" not in targets:self.assertEqual(branch["party"]["companion"]["hp"],1+bonus)

    def test_spoken_decline_overrides_planned_self_healing_for_main_caster(self):
        from engine.rules_spells import bind_self_healing
        op={"op":"cast","spell":"疗伤术","blessed_healer":True}
        for text in ("只治岚，这次别给我自己回血。","我放弃神佑医者。","不要自疗。"):
            self.assertFalse(bind_self_healing(op,text)["blessed_healer"])
        self.assertTrue(bind_self_healing(op,"别忘了给我自己回血。")["blessed_healer"])
        self.assertTrue(bind_self_healing({**op,"actor":"companion"},"别给我自己回血。")["blessed_healer"])

    def test_mass_cure_checks_center_then_heals_only_living_recipients(self):
        import copy
        name="群体疗伤术"
        self.advance_to("companion")
        healer=self.card("companion")
        healer["class_levels"]["牧师"]=healer["level"]=9
        healer["slots"]=[4,3,3,3,1]
        for book in (healer,healer["spellbooks"]["牧师"]):
            book["spells"].append(name)
            book["prepared"].append(name)
        positions=self.s["combat"]["positions"]
        positions.update(companion=0,hero=90,s=60)
        self.card("hero")["hp"]=self.card("s")["hp"]=1
        op={"op":"cast","actor":"companion","spell":name,"point":60,"targets":["hero","s"]}
        for center,error in ((61,"60尺"),(59,"30尺")):
            before=copy.deepcopy(self.s)
            with self.assertRaisesRegex(ValueError,error):self.ops({**op,"point":center})
            self.assertEqual(self.s,before)
        self.ops(op)
        self.assertGreater(self.card("hero")["hp"],1)
        self.assertEqual(self.card("s")["hp"],1)
        self.assertEqual(self.card("companion")["slots"][4],0)

    def ops(self,*ops):
        return r.apply(self.s,list(ops))

    def cast(self,spell,t,who="hero",hit=16,damage=2,save=15):
        index=0
        def roll(n):
            nonlocal index
            if n!=20:return damage
            index+=1;return hit if index==1 else save
        with patch("engine.checks.dice",side_effect=roll):
            return self.ops({"op":"cast","spell":spell,"actor":who,"target":t})

    def advance_to(self,key):
        for i in range(4):
            self.ops({"op":"turn"})
            c=self.s["combat"]
            if c["order"][c["index"]]==key:return
        self.fail("跳过了目标的先攻顺位")

    def test_source_pages_and_miss(self):
        for name,page in [("冻寒之触",221),("曳光弹",248),("致病射线",271),("冷冻射线",271),("电爪",275)]:
            self.assertIn(name,library.page("phb",page))
        self.cast("冷冻射线","g",hit=1)
        self.assertEqual(r.effects.speed(self.card("g")),30)

    def test_frost_speed_ends_at_caster_start(self):
        self.cast("冷冻射线","g")
        self.advance_to("g")
        self.assertEqual(self.s["combat"]["budgets"]["g"]["feet"],20)
        self.advance_to("hero")
        self.assertEqual(r.effects.speed(self.card("g")),30)

    def test_shocking_grasp_metal_advantage_then_reaction_returns_at_recipient_start(self):
        c=self.card("companion");c["armor"]="链甲";r.recalc_ac(c)
        self.cast("电爪","companion",hit=18)
        self.assertEqual(next(v["advantage"] for v in self.s["rolls"] if "电爪：d20" in v["text"]),1)
        with self.assertRaisesRegex(ValueError,"电爪"):r.spend(self.s,"companion","reaction")
        self.assertEqual(player_catalog.view(self.card("companion"))["active_effects"][0]["turn_limit"],"至受击者下一回合开始")
        self.advance_to("companion");r.spend(self.s,"companion","reaction")

    def test_chill_touch_blocks_heal_and_undead_attack_penalty_has_its_own_end(self):
        self.cast("冻寒之触","s")
        c=self.card("s");hp=c["hp"]
        r.heal(c,8,[]);self.assertEqual(c["hp"],hp)
        self.advance_to("s")
        r.d20(self.s,[],"反击",0,100,attack=True,actor_key="s",target_key="hero")
        self.assertEqual(self.s["rolls"][-1]["advantage"],-1)
        self.advance_to("hero")
        c=self.card("s");r.heal(c,1,[]);self.assertEqual(c["hp"],hp+1)
        self.assertIn("冻寒之触（亡灵）",r.effects.effect_names(c))
        self.advance_to("g");self.assertNotIn("冻寒之触（亡灵）",r.effects.effect_names(self.card("s")))

    def test_guiding_mark_consumed_on_next_attack_even_if_miss(self):
        self.advance_to("companion");self.cast("曳光弹","g","companion")
        self.advance_to("hero")
        self.cast("冷冻射线","g",hit=1,save=1)
        roll=next(v for v in reversed(self.s["rolls"]) if "冷冻射线：d20" in v["text"])
        self.assertEqual(roll["advantage"],1);self.assertFalse(roll["success"])
        self.assertNotIn("曳光弹",r.effects.effect_names(self.card("g")))

    def test_sickness_requires_failed_save_and_respects_skeleton_immunity(self):
        self.cast("致病射线","g",save=1)
        self.assertIn("中毒",r.effects.effect_names(self.card("g")))
        self.advance_to("hero")
        self.assertIn("中毒",r.effects.effect_names(self.card("g")))
        hp=self.card("s")["hp"]
        self.cast("致病射线","s",save=1)
        self.assertEqual(self.card("s")["hp"],hp);self.assertNotIn("中毒",r.effects.effect_names(self.card("s")))
        self.advance_to("g");self.assertNotIn("中毒",r.effects.effect_names(self.card("g")))

    def test_nearby_hostile_imposes_ranged_disadvantage_and_paralyzed_target_critical(self):
        self.s["combat"]["positions"]["g"]=5
        self.cast("冷冻射线","s",hit=17)
        roll=next(v for v in self.s["rolls"] if "冷冻射线：d20" in v["text"])
        self.assertEqual(roll["advantage"],-1)
        self.advance_to("hero")
        self.card("g")["conditions"].append("麻痹")
        result=self.cast("冷冻射线","g",hit=16,save=16,damage=3)
        self.assertTrue(any("重击加倍骰数" in row for row in result))

    def test_nearby_enemy_must_perceive_the_invisible_caster(self):
        self.s["combat"]["positions"]["g"]=5
        self.card("hero")["conditions"].append("隐形")
        guard=self.card("g")
        guard["truesight"]=4
        self.assertFalse(r.spell_hits.near_enemy(self.s,"hero"))
        guard["truesight"]=5
        self.assertTrue(r.spell_hits.near_enemy(self.s,"hero"))
        guard["conditions"].append("震慑")
        self.assertFalse(r.spell_hits.near_enemy(self.s,"hero"))

    def test_elevated_caster_uses_actual_distance_for_ranged_disadvantage(self):
        for height,expected in ((4,-1),(5,0)):
            with self.subTest(height=height):
                self.s["combat"]["positions"].update(hero=[0,0,height],g=3)
                self.cast("冷冻射线","s")
                attack=next(row for row in reversed(self.s["rolls"]) if "冷冻射线：d20" in row["text"])
                self.assertEqual(attack["advantage"],expected)
                self.advance_to("hero")

    def test_spawned_bat_uses_printed_echolocation(self):
        self.ops({"op":"spawn","monster":"蝙蝠","id":"bat"})
        self.card("hero")["conditions"].append("隐形")
        can_see=lambda feet:r.conditions.sees_unit(self.s,"bat","hero",feet)
        self.assertTrue(can_see(60))
        self.assertFalse(can_see(61))
        self.card("bat")["conditions"].append("耳聋")
        self.assertFalse(can_see(5))

    def test_dodge_against_invisible_attacker_requires_sight_at_attack_distance(self):
        guard=self.card("g")
        guard.update(dodging=True,feats=["警觉"])
        self.card("hero")["conditions"].append("隐形")
        for reach,expected in [(24,0),(25,-1)]:
            guard["truesight"]=reach
            r.d20(self.s,[],"远程攻击",3,15,attack=True,actor_key="hero",target_key="g",
                  context={"ranged_attack":True})
            self.assertEqual(self.s["rolls"][-1]["advantage"],expected)
