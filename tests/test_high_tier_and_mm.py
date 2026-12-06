"""Read every printed occurrence, including repeated reference stat blocks."""
import re
import unittest

from books import library, monster_text
from engine import high_magic, rules
from tests.test_rules import make


class ManualCoverage(unittest.TestCase):
    def test_all_printed_blocks(self):
        text = library._files()["monster"].read_text(encoding="utf8")
        blocks = re.findall(r"^>## [^\n]+\n(?:^>(?!## )[^\n]*\n?)*", text, re.M)
        records = [library._parse_monster(block.splitlines(), "MM") for block in blocks]
        records = [record for record in records if record]
        self.assertEqual(len(records), 569)
        self.assertEqual(sum(len(r.get("legendary_actions", {})) for r in records), 134)
        for record in records:
            if "多重攻击" in record["stat_traits"]:
                self.assertTrue(monster_text.combo(record,1),record["name"])
        by_name = {r["name"]: r for r in records}
        self.assertEqual([r["index"] for r in by_name["眼魔"]["random_actions"]["眼波射线"]],list(range(1,11)))
        for name in ("远古红龙", "吸血鬼", "青足龙蛇", "美杜莎"):
            with self.subTest(name=name):
                record = by_name[name]
                sequence = monster_text.combo(record, 1)
                self.assertTrue(sequence)
                self.assertLessEqual(set(sequence), {a["name"] for a in record["attacks"]})
        self.assertEqual(by_name["远古红龙"]["legendary_actions"]["振翅攻击"]["cost"], 2)
        self.assertIn("光耀", by_name["吸血鬼"]["regeneration"]["suppressed_by"])

    def test_healing_and_word_threshold(self):
        state = rules.initial()
        make(state)
        hero = state["party"]["hero"]
        hero.update(hp=1, max_hp=180)
        op = {"target": "hero"}
        high_magic.resolve(state, op, [], "hero", "医疗术", 8, 18)
        self.assertEqual(hero["hp"], 91)
        high_magic.resolve(state, {"allocations": {"hero": 20}}, [], "hero", "群体医疗术", 9, 18)
        self.assertEqual(hero["hp"], 111)
        high_magic.resolve(state, op, [], "hero", "律令死亡", 9, 18)
        self.assertEqual(hero["hp"], 111)
        hero["hp"] = 100
        high_magic.resolve(state, op, [], "hero", "律令死亡", 9, 18)
        self.assertEqual(hero["status"], "dead")

    def test_wish_duplicates_heal_without_learning_it(self):
        state = rules.initial()
        make(state)
        hero = state["party"]["hero"]
        hero.update(max_hp=120, hp=1)
        hero["gift_spells"]["祈愿术"] = {
            "rank": 9, "cast_rank": 9, "ability": "int", "source": "赐福", "resource": "许愿",
        }
        hero["resources"]["许愿"] = {"max": 1, "remaining": 1, "rest": "long"}
        rules.apply(state, [{"op": "cast", "spell": "祈愿术", "duplicate_spell": "医疗术", "target": "hero"}])
        hero = state["party"]["hero"]
        self.assertEqual(hero["hp"], 71)
        self.assertEqual(hero["resources"]["许愿"]["remaining"], 0)

    def test_time_stop_adds_turns_before_opponent(self):
        from unittest.mock import patch
        state = rules.initial()
        make(state)
        rules.apply(state, [{"op": "spawn", "id": "foe", "monster": "地精"},
                            {"op": "start_combat", "actors": ["hero", "foe"]}])
        state["combat"].update(order=["hero", "foe"], index=0)
        with patch("engine.checks.dice", return_value=1):
            high_magic.resolve(state, {}, [], "hero", "时间停止", 9, 18)
        for index in (0, 0, 1):
            rules.apply(state, [{"op": "turn"}])
            self.assertEqual(state["combat"]["index"], index)

    def arena(self, monster):
        from unittest.mock import patch
        state = rules.initial()
        make(state)
        state["campaign_id"] = "shattered_obelisk_part2"
        state["party"]["hero"].update(hp=2000, max_hp=2000)
        with patch("engine.checks.dice", return_value=10):
            rules.apply(state, [{"op": "spawn", "id": "m", "monster": monster},
                                {"op": "start_combat", "actors": ["hero", "m"],
                                 "positions": {"hero": 5, "m": 0}}])
        state["combat"]["index"] = state["combat"]["order"].index("m")
        return state

    def test_printed_combat_actions(self):
        from unittest.mock import patch
        for monster, action in (("远古红龙", "多重攻击"), ("眼魔", "眼波射线"), ("紫虫", "啃咬")):
            with self.subTest(monster=monster):
                state = self.arena(monster)
                with patch("engine.checks.dice", side_effect=lambda sides: 17 if sides == 20 else 1):
                    log = rules.apply(state, [{"op": "attack" if monster == "紫虫" else "monster_action",
                                               "actor": "m", "target": "hero", "name": action, "weapon": action}])
                if monster == "眼魔":
                    rays = [line for line in log if "随机选中" in line]
                    self.assertEqual(len(set(rays)), 3)
                elif monster == "紫虫":
                    self.assertLess(state["party"]["hero"]["hp"], 2000)
                else:
                    self.assertTrue(any("骇人威仪" in line for line in log))

    def test_regeneration_skips_one_turn_after_suppression(self):
        from engine import damage, rules_statblocks
        for monster, kind, healing in (("巨魔", "火焰", 10), ("吸血鬼", "光耀", 20)):
            with self.subTest(monster=monster):
                state = self.arena(monster)
                card = state["enemies"]["m"]
                card["hp"] = 30
                damage.harm(state, "m", 5, [], "hero", damage_type=kind)
                hp = card["hp"]
                rules_statblocks.boundary(state, "m", "start", [])
                self.assertEqual(card["hp"], hp)
                rules_statblocks.boundary(state, "m", "start", [])
                self.assertEqual(card["hp"], hp + healing)

    def test_empty_body_and_maze_escape(self):
        from engine import damage, rules_planar
        from unittest.mock import patch
        state = self.arena("地精")
        state["combat"]["index"] = state["combat"]["order"].index("hero")
        hero = state["party"]["hero"]
        hero.update(class_levels={"武僧": 18}, level=18)
        hero["resources"]["气"] = {"max": 18, "remaining": 18, "rest": "short"}
        rules.apply(state, [{"op": "feature", "name": "空灵体"}])
        self.assertEqual(state["party"]["hero"]["resources"]["气"]["remaining"], 14)
        self.assertEqual(damage.harm(state, "hero", 10, [], damage_type="穿刺"), 5)
        self.assertEqual(damage.harm(state, "hero", 10, [], damage_type="力场"), 10)
        state["party"]["hero"]["concentration"] = "迷宫术"
        rules_planar.cast(state, "hero", "迷宫术", {"target": "m"}, 8, 20, [])
        self.assertNotIn("m", state["combat"]["positions"])
        state["combat"]["index"] = state["combat"]["order"].index("m")
        state["enemies"]["m"]["abilities"]["int"] = 18
        with patch("engine.checks.dice", return_value=18):
            rules.apply(state, [{"op": "escape_maze", "actor": "m"}])
        self.assertEqual(state["combat"]["positions"]["m"], 0)

    def test_wing_and_tail_costs_movement_and_prone(self):
        from engine import rules_statblocks
        from unittest.mock import patch
        state=self.arena("远古红龙")
        c=state["enemies"]["m"]
        with patch("engine.checks.dice",return_value=1):
            rules_statblocks.legendary_end(state,"hero",[],{"m":{"name":"振翅攻击","target":"hero","feet":-5}})
        self.assertEqual(state["combat"]["positions"]["m"],-5)
        self.assertIn("倒地",rules.conditions.all_names(state["party"]["hero"]))
        self.assertEqual(c["legendary_remaining"],1)
        with patch("engine.checks.dice",return_value=10):
            rules_statblocks.legendary_end(state,"hero",[],{"m":{"name":"尾击攻击","target":"hero"}})
        self.assertEqual(c["legendary_remaining"],0)

    def test_medusa_gaze_and_purple_worm_stomach(self):
        from engine import rules_statblocks, damage
        from unittest.mock import patch
        state=self.arena("美杜莎")
        hero=state["party"]["hero"]
        hero.update(effects=[],conditions=[],condition_sources=[])
        with patch("engine.checks.dice",return_value=1):
            rules_statblocks.boundary(state,"hero","start",[])
        self.assertIn("石化",rules.conditions.all_names(hero))
        state=self.arena("紫虫")
        body=state["enemies"]["m"]["stat_traits"]["啃咬"]
        with patch("engine.checks.dice",return_value=1):
            rules_statblocks.swallow(state,"m","hero",body,[])
            hero=state["party"]["hero"]
            self.assertEqual(hero["stomach"]["owner"],"m")
            hp=hero["hp"]
            rules_statblocks.boundary(state,"m","start",[])
            self.assertEqual(hero["hp"],hp-6)
            damage.harm(state,"m",35,[],"hero",damage_type="力场")
            rules_statblocks.boundary(state,"hero","end",[])
        self.assertNotIn("stomach",hero)

    def test_control_and_area_effects_across_turns(self):
        from unittest.mock import patch
        from engine import casting, rules_effects, spell_areas
        state=self.arena("地精")
        caster=state["party"]["hero"]
        caster.update(concentration="延迟爆裂火球",concentration_until=state["minutes"]+1)
        target=state["enemies"]["m"]
        target.update(hp=300,max_hp=300)
        with patch("engine.checks.dice",return_value=1):
            high_magic.resolve(state,{"point":0},[],"hero","延迟爆裂火球",7,20)
            self.assertEqual(target["hp"],300)
            spell_areas.boundary(state,"hero","end",[])
            rules_effects.stop_concentration(state,"hero",[])
            self.assertEqual(target["hp"],287)
            high_magic.resolve(state,{"target":"m"},[],"hero","弱智术",8,20)
            self.assertEqual(target["abilities"]["int"],1)
            self.assertTrue(casting.casting_restriction(target))
            high_magic.resolve(state,{"target":"m"},[],"hero","医疗术",6,20)
            self.assertEqual(target["abilities"]["int"],10)

    def test_drain_recovers_only_dealt_damage(self):
        from engine import attacks
        from unittest.mock import patch
        state=self.arena("吸血鬼")
        vampire=state["enemies"]["m"]
        vampire["hp"]=20
        with patch("engine.checks.dice", return_value=2):
            attacks.monster_rider(state,"m","hero",vampire["stat_traits"]["啃咬"],False,[])
        self.assertEqual(vampire["hp"],26)
        self.assertEqual(state["party"]["hero"]["max_hp"],1994)

    def test_registered_narrative_spells_keep_original_path(self):
        from dm import spell_case
        for spell in ("克隆术","摩登肯豪宅术","异界盟誓","祈愿术"):
            self.assertFalse(spell_case.has_resolver(spell))

    def test_thief_extra_initiative_expires_after_round_one(self):
        from unittest.mock import patch
        state=rules.initial()
        make(state)
        card=state["party"]["hero"]
        card.update(class_levels={"游荡者":17},subclass="盗贼",subclasses={"游荡者":"盗贼"})
        with patch("engine.checks.dice",return_value=10):
            rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},
                               {"op":"start_combat","actors":["hero","g"]}])
        self.assertEqual(state["combat"]["order"].count("hero"),2)
        for _ in range(3):rules.apply(state,[{"op":"turn"}])
        self.assertEqual(state["combat"]["round"],2)
        self.assertEqual(state["combat"]["order"].count("hero"),1)

    def test_overchannel_maximum_and_second_use_cost(self):
        from tests.test_progressions import career
        from unittest.mock import patch
        state=career("法师","塑能学派",14)
        state["campaign_id"]="shattered_obelisk_part2"
        caster=state["party"]["hero"]
        book=caster["spellbooks"]["法师"]
        for field in ("prepared","spells"):
            if "雷鸣波" not in book[field]:book[field].append("雷鸣波")
        caster["hands"]={"main":"","off":""}
        caster["hp"]=caster["max_hp"]=200
        rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},
                           {"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":5}}])
        state["enemies"]["g"].update(hp=200,max_hp=200)
        for use in (1,2):
            state["combat"]["index"]=state["combat"]["order"].index("hero")
            state["combat"]["budgets"]["hero"]["action"]=1
            state["combat"]["positions"]["g"]=5
            with patch("engine.checks.dice",return_value=1):
                log=rules.apply(state,[{"op":"cast","spell":"雷鸣波","rank":1,"overchannel":True,"cube_min":0}])
            self.assertTrue(any("超限导能" in line and "2d8" in line for line in log))
            self.assertEqual(state["party"]["hero"]["overchannel_uses"],use)
        self.assertEqual(state["party"]["hero"]["hp"],198)

    def test_cleansing_touch_and_open_hand_vibration(self):
        from unittest.mock import patch
        state=self.arena("地精")
        state["combat"]["index"]=state["combat"]["order"].index("hero")
        card=state["party"]["hero"]
        card["class_levels"]={"圣武士":14}
        card["effects"].append({"source":"灾祸术","name":"灾祸术","until":state["minutes"]+1})
        rules.apply(state,[{"op":"feature","name":"净化之触","spell":"灾祸术","target":"hero"}])
        self.assertNotIn("灾祸术",rules.conditions.all_names(state["party"]["hero"]))
        card=state["party"]["hero"]
        card.update(class_levels={"武僧":17},subclass="散打宗",subclasses={"武僧":"散打宗"})
        card["resources"]["气"]={"max":17,"remaining":17,"rest":"short"}
        state["enemies"]["m"].update(hp=100,max_hp=100)
        state["combat"]["budgets"]["hero"]["action"]=1
        with patch("engine.checks.dice",return_value=18):
            rules.apply(state,[{"op":"attack","actor":"hero","target":"m","weapon":"徒手"},
                               {"op":"feature","name":"颤栗掌","target":"m"}])
        self.assertEqual(state["party"]["hero"]["resources"]["气"]["remaining"],14)
        state["combat"]["budgets"]["hero"]["action"]=1
        with patch("engine.checks.dice",return_value=1):
            rules.apply(state,[{"op":"feature","name":"颤栗掌","target":"m","mode":"release"}])
        self.assertEqual(state["enemies"]["m"]["hp"],0)

    def test_spell_area_storm_schedule(self):
        from engine import spell_areas
        from unittest.mock import patch
        state=self.arena("地精")
        state["enemies"]["m"].update(hp=100,max_hp=100)
        state["combat"]["positions"]["hero"]=400
        with patch("engine.checks.dice",return_value=1):
            high_magic.resolve(state,{"point":0,"lightning_targets":["m"]},[],"hero","复仇风暴",9,20)
            self.assertEqual(state["enemies"]["m"]["hp"],98)
            for expected in (97,87,85,84):
                spell_areas.boundary(state,"hero","start",[])
                self.assertEqual(state["enemies"]["m"]["hp"],expected)

    def test_stroke_of_luck_resumes_failed_check_once(self):
        from unittest.mock import patch
        state=rules.initial()
        make(state)
        card=state["party"]["hero"]
        card["class_levels"]={"游荡者":20}
        with patch("engine.checks.dice",return_value=1):
            rules.apply(state,[{"op":"check","actor":"hero","ability":"dex","dc":15,"reason":"越过裂缝"}])
            self.assertEqual(state["optional_pending"]["question"]["feature"],"幸运一击")
            rules.apply(state,[{"op":"optional_decision","actor":"hero","use":True}])
        self.assertTrue(state["rolls"][-1]["success"])
        self.assertEqual(state["party"]["hero"]["resources"]["幸运一击"]["remaining"],0)

    def test_recovered_ray_entries_apply_movement_and_disintegration(self):
        from engine import rules_statblocks
        from unittest.mock import patch
        state=self.arena("眼魔")
        rays=state["enemies"]["m"]["random_actions"]["眼波射线"]
        with patch("engine.checks.dice",return_value=1):
            rules_statblocks.resolve_save_action(state,"m",rays[5]["name"],rays[5]["text"],
                                                {"target":"hero","feet":10},[],reach=120)
            self.assertEqual(state["combat"]["positions"]["hero"],15)
            self.assertIn("束缚",rules.conditions.all_names(state["party"]["hero"]))
            state["party"]["hero"]["hp"]=1
            rules_statblocks.resolve_save_action(state,"m",rays[8]["name"],rays[8]["text"],
                                                {"target":"hero"},[],reach=120)
            self.assertTrue(state["party"]["hero"]["disintegrated"])

    def test_ray_moves_unattended_300_pound_object(self):
        from engine import rules_statblocks
        from unittest.mock import patch
        state=self.arena("眼魔")
        state["ground_items"]=[{"item":"铁箱","quantity":1,"weight_lb":300,"position":5,"location":state.get("scene_location","")}]
        with patch("engine.checks.dice",return_value=6):
            rules_statblocks.resolve_random(state,"m","眼波射线",{"object":"铁箱","feet":30},[],count=1)
        self.assertEqual(state["ground_items"][0]["position"],35)
        state["ground_items"][0]["weight_lb"]=301
        with patch("engine.checks.dice",return_value=6), self.assertRaisesRegex(ValueError,"重量"):
            rules_statblocks.resolve_random(state,"m","眼波射线",{"object":"铁箱","feet":1},[],count=1)
        self.assertEqual(state["ground_items"][0]["position"],35)

    def test_high_spells_through_cast_and_resource_ledger(self):
        from copy import deepcopy
        from unittest.mock import patch
        from books.catalog import tables
        from engine import spell_areas
        base=self.arena("地精")
        cases=[
            ("流星爆",{"points":[0,5]},"damage",None),
            ("欧提路克冰封法球",{"point":5},"damage",None),
            ("阳炎爆",{"point":5},"condition","目盲"),
            ("阳炎射线",{"target":"m"},"condition","目盲"),
            ("奥图迷舞",{"target":"m"},"condition","奥图迷舞"),
            ("怪影杀手",{"point":0},"condition","恐慌"),
            ("摄心目光",{"target":"m","mode":"panic"},"condition","恐慌"),
            ("支配怪物",{"target":"m"},"condition","魅惑"),
            ("群体暗示术",{"targets":["m"],"suggestion":"回营休息"},"condition","暗示"),
            ("石化术",{"target":"m"},"condition","束缚"),
            ("律令震慑",{"target":"m"},"condition","震慑"),
            ("弱智术",{"target":"m"},"condition","弱智术"),
            ("重伤术",{"target":"m"},"damage",None),
            ("预警术",{"target":"hero"},"friendly","预警术"),
            ("心灵屏障",{"target":"hero"},"friendly","心灵屏障"),
            ("圣洁灵光",{"targets":["hero"],"item":"圣物箱（价值1000gp，内含圣遗物）"},"friendly","圣洁灵光"),
            ("法术无效结界",{},"friendly","法术无效结界"),
            ("反魔法力场",{},"friendly","反魔法力场"),
            ("形体变化",{"form":"地精","item":"玉环（价值1500gp）"},"form","hero"),
            ("完全变形术",{"target":"m","form":"地精","willing":True},"form","m"),
        ]
        cases.extend((name,{"point":5},"area",None) for name in spell_areas.AREAS if name!="海啸术")
        for name,params,kind,expected in cases:
            with self.subTest(spell=name):
                state=deepcopy(base)
                state["combat"]["index"]=state["combat"]["order"].index("hero")
                hero=state["party"]["hero"]
                mon=state["enemies"]["m"]
                mon.update(hp=150,max_hp=150)
                level=next(pool[name] for pool in tables()[0].values() if name in pool)
                hero["gift_spells"][name]={"rank":level,"cast_rank":level,"ability":"wis","source":"赐福","resource":"本次赐福"}
                hero["resources"]["本次赐福"]={"max":1,"remaining":1,"rest":"long"}
                if params.get("item"):hero["inventory"][params["item"]]=1
                if kind=="area":state["combat"]["positions"]["hero"]=-400 if name=="复仇风暴" else -100
                if name=="预警术":state["combat"]["active"]=False
                with patch("engine.checks.dice",return_value=1):
                    rules.apply(state,[{"op":"cast","spell":name,"innate":True,**params}])
                unit=state["enemies"]["m"]
                hero=state["party"]["hero"]
                if kind=="form":
                    who=hero if expected=="hero" else unit
                    self.assertEqual(who["form_state"]["layers"][-1]["kind"],name)
                elif kind=="area":self.assertEqual(state["spell_areas"]["hero"]["spell"],name)
                elif kind=="condition":self.assertIn(expected,rules.conditions.all_names(unit))
                elif kind=="friendly":self.assertIn(expected,rules.conditions.all_names(hero))
                else:self.assertLess(unit["hp"],150)
                self.assertEqual(hero["resources"]["本次赐福"]["remaining"],0)

    def test_default_multiattack_executes_for_every_printed_species(self):
        from unittest.mock import patch
        text=library._files()["monster"].read_text(encoding="utf8")
        names=set(re.findall(r"^>## ([^\n]+)",text,re.M))
        tested=0
        for name in sorted(names):
            record=library.monster(name)
            if not record or "多重攻击" not in record.get("stat_traits",{}):continue
            with self.subTest(monster=name):
                state=self.arena(name)
                with patch("engine.checks.dice",return_value=3):
                    rules.apply(state,[{"op":"monster_action","actor":"m","target":"hero","name":"多重攻击"}])
                self.assertEqual(state["combat"]["budgets"]["m"]["action"],0)
                tested+=1
        self.assertEqual(tested,216)
