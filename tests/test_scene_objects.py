"""Unit tests for modular battlefield scene objects, cover, hazards, destruction and hiding."""
import copy
import re
import unittest
from unittest.mock import patch

from engine import protocols, rules, rules_scene_objects
from tests.test_rules import make
from view import projection


class SceneObjectTests(unittest.TestCase):
    def battle(self, hero=(0, 0, 0), enemy=(20, 0, 0), landmarks=None, **hero_opts):
        state = rules.initial()
        state["scene_location"] = "林间商路"
        make(state, **hero_opts)
        ops = [
            {"op": "spawn", "id": "g", "monster": "地精"},
            {
                "op": "start_combat",
                "actors": ["hero", "g"],
                "positions": {"hero": list(hero), "g": list(enemy)},
                **({"landmarks": landmarks} if landmarks is not None else {}),
            },
        ]
        rules.apply(state, ops)
        battle = state["combat"]
        battle["index"] = battle["order"].index("hero")
        return state

    def test_protocol_exposes_cover_and_scene_object_only_in_combat(self):
        state = {"party": {"hero": {"class": "战士", "feats": []}}}
        calm = protocols.assemble(state, {})
        self.assertNotIn("scene_object", re.findall(r"[A-Za-z_][A-Za-z_0-9]*", calm))
        opening = protocols.assemble(state, {"protocol_intents": ["combat"]})
        self.assertIn("cover:none/half/three_quarters/total", opening)
        self.assertNotIn("scene_object", re.findall(r"[A-Za-z_][A-Za-z_0-9]*", opening))
        active = protocols.assemble({**state, "combat": {"active": True}}, {})
        self.assertIn("scene_object", active)
        self.assertIn("cover:none/half/three_quarters/total", active)

    def test_register_interact_action_economy_and_door_total_cover(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(15, 0, 0),
            landmarks=[{"id": "door-1", "name": "重木门", "coords": [5, 0, 0], "kind": "door", "cover": "total", "state": "关闭"}],
        )
        # Closed solid door strictly between hero and goblin grants total cover -> blocks direct attack & direct spell
        hero = state["party"]["hero"]
        hero["hands"]["main"] = "短弓"
        hero["inventory"].update({"短弓": 1, "箭": 10})
        self.assertEqual(rules_scene_objects.cover_between(state, "hero", "g"), "total")
        self.assertEqual(rules_scene_objects.cover_between(state, "g", "hero"), "total")
        with self.assertRaisesRegex(ValueError, "全身掩护"):
            rules.apply(state, [{"op": "attack", "actor": "hero", "target": "g", "weapon": "短弓"}])
        with self.assertRaisesRegex(ValueError, "全身掩护"):
            rules.apply(state, [{"op": "cast", "actor": "hero", "spell": "火焰箭", "target": "g"}])

        # Register a second object mid-combat (no action cost)
        rules.apply(state, [{
            "op": "scene_object", "mode": "register",
            "id": "crate-1", "name": "木箱", "coords": [0, 5, 0], "kind": "container", "cover": "half", "state": "完好",
        }])
        self.assertEqual(state["combat"]["budgets"]["hero"]["action"], 1)
        self.assertFalse(state["combat"]["budgets"]["hero"].get("drawn"))

        # First interact uses free object interaction (PHB p.190), opening the door drops total cover
        rules.apply(state, [{
            "op": "scene_object", "mode": "interact", "actor": "hero", "object": "door-1",
            "intent": "推开重木门", "state": "开启", "cover": "none",
        }])
        self.assertTrue(state["combat"]["budgets"]["hero"]["drawn"])
        self.assertEqual(state["combat"]["budgets"]["hero"]["action"], 1)
        self.assertEqual(rules_scene_objects.cover_between(state, "hero", "g"), "none")

        # Second interact on same turn consumes standard action
        rules.apply(state, [{
            "op": "scene_object", "mode": "interact", "actor": "hero", "object": "木箱",
            "intent": "翻倒木箱作为掩体", "state": "翻倒", "cover": "half", "difficult": True, "take_cover": True,
        }])
        self.assertEqual(state["combat"]["budgets"]["hero"]["action"], 0)
        self.assertEqual(state["combat"]["cover_by"]["hero"], "crate-1")

    def test_thief_fast_hands_bonus_interaction_and_reach_limit(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(25, 0, 0),
            landmarks=[{"id": "lever", "name": "铁闸拉杆", "coords": [15, 0, 0], "kind": "mechanism", "state": "落下"}],
        )
        hero = state["party"]["hero"]
        hero["class"] = "游荡者"
        hero["class_levels"] = {"游荡者": 3}
        hero["subclasses"] = {"游荡者": "盗贼"}

        with self.assertRaisesRegex(ValueError, "靠近到 5 尺内"):
            rules.apply(state, [{"op": "scene_object", "mode": "interact", "object": "lever", "intent": "拉动拉杆", "action": "bonus"}])

        rules.apply(state, [
            {"op": "move", "to": [10, 0, 0]},
            {"op": "scene_object", "mode": "interact", "object": "lever", "intent": "拉动铁闸拉杆", "action": "bonus", "state": "抬起"},
        ])
        self.assertEqual(state["combat"]["budgets"]["hero"]["bonus"], 0)
        self.assertEqual(state["combat"]["budgets"]["hero"]["action"], 1)
        self.assertEqual(state["combat"]["landmarks"][0]["state"], "抬起")

    def test_geometric_cover_corner_peeking_flanking_and_stale_clear(self):
        state = self.battle(
            hero=(-5, 0, 0),
            enemy=(20, 0, 0),
            landmarks=[{"id": "wagon", "name": "货车", "coords": [0, 0, 0], "kind": "cover", "cover": "three_quarters", "state": "完好"}],
        )
        # Goblin shooting Hero through Wagon -> Hero gets 3/4 cover (+5 AC & DEX save)
        self.assertEqual(rules_scene_objects.cover_between(state, "g", "hero"), "three_quarters")
        # Hero hugging Wagon peeking out at distant Goblin -> Goblin gets NO cover!
        self.assertEqual(rules_scene_objects.cover_between(state, "hero", "g"), "none")

        # Verify checks.d20 actually adds +5 AC to Hero against Goblin's shot
        state["party"]["hero"]["ac"] = 12
        state["combat"]["index"] = state["combat"]["order"].index("g")
        # Goblin shortbow +4 vs AC 12+5=17: roll 12 -> total 16 misses!
        with patch("engine.checks.dice", return_value=12):
            rules.apply(state, [{"op": "attack", "actor": "g", "target": "hero", "weapon": "短弓"}])
        self.assertEqual(state["party"]["hero"]["hp"], state["party"]["hero"]["max_hp"])

        # Goblin flanks behind hero at [-10, 0, 0] -> cover bypassed!
        state["combat"]["positions"]["g"] = [-10, 0, 0]
        self.assertEqual(rules_scene_objects.cover_between(state, "g", "hero"), "none")

        # Taking cover and then moving >5 ft clears cover_by automatically
        state["combat"]["index"] = state["combat"]["order"].index("hero")
        rules.apply(state, [{"op": "scene_object", "mode": "interact", "object": "wagon", "intent": "蹲到车后", "take_cover": True}])
        self.assertEqual(state["combat"]["cover_by"]["hero"], "wagon")
        rules.apply(state, [{"op": "move", "to": [-15, 0, 0]}])
        self.assertNotIn("hero", state["combat"].get("cover_by", {}))

    def test_kick_brazier_hazard_and_movement_into_fire_and_difficult_terrain(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(5, 5, 0),
            landmarks=[{"id": "brazier", "name": "火盆", "coords": [5, 0, 0], "kind": "light", "state": "燃烧"}],
        )
        # Kick brazier -> activates fire hazard & forces DEX save on goblin 5 ft away
        with patch("engine.checks.dice", side_effect=[1, 6]):  # goblin fails save (1), takes 6 fire dmg
            rules.apply(state, [{
                "op": "scene_object", "mode": "interact", "object": "brazier", "intent": "踢翻火盆",
                "action": "action", "state": "翻倒燃烧", "difficult": True,
                "hazard": {"dice": "1d6", "damage_type": "火焰", "dc": 13, "save": "dex", "radius": 5, "active": True},
                "targets": ["g"],
            }])
        self.assertEqual(state["enemies"]["g"]["hp"], state["enemies"]["g"]["max_hp"] - 6)

        # Walking across the difficult fire tile costs extra movement AND triggers hazard once
        hero_hp_before = state["party"]["hero"]["hp"]
        with patch("engine.checks.dice", side_effect=[20, 4]):  # hero passes DEX save -> half of 4 = 2 fire dmg
            rules.apply(state, [{"op": "move", "to": [10, 0, 0]}])
        self.assertEqual(state["party"]["hero"]["hp"], hero_hp_before - 2)
        self.assertLess(state["combat"]["budgets"]["hero"]["feet"], 20)

    def test_attack_object_destruction_and_on_destroy_hazard(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(10, 0, 0),
            landmarks=[{
                "id": "oil-cask", "name": "火油桶", "coords": [5, 0, 0],
                "kind": "container", "cover": "half", "state": "完好", "ac": 12, "hp": 5,
            }],
        )
        hero = state["party"]["hero"]
        hero["hands"]["main"] = "长剑"
        hero["inventory"]["长剑"] = 1
        goblin_hp = state["enemies"]["g"]["hp"]
        # Attack roll 15 hits AC 12, damage roll 6 breaks 5-HP oil cask, triggers fire burst on goblin (save roll 1 -> 5 dmg)
        with patch("engine.checks.dice", side_effect=[15, 6, 1, 5]):
            rules.apply(state, [{
                "op": "scene_object", "mode": "attack", "object": "oil-cask", "weapon": "长剑",
                "on_destroy": {
                    "state": "爆裂燃烧", "cover": "none", "difficult": True,
                    "hazard": {"dice": "1d6", "damage_type": "火焰", "dc": 12, "save": "dex", "radius": 5, "active": True},
                    "targets": ["g"],
                },
            }])
        obj = state["combat"]["landmarks"][0]
        self.assertEqual(obj["hp"], 0)
        self.assertEqual(obj["state"], "爆裂燃烧")
        self.assertEqual(obj["cover"], "none")
        self.assertEqual(state["enemies"]["g"]["hp"], goblin_hp - 5)

    def test_hiding_behind_scene_object_and_projection_immutability(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(20, 0, 0),
            landmarks=[{"id": "pillar", "name": "石柱", "coords": [5, 0, 0], "kind": "cover", "cover": "three_quarters", "state": "完好"}],
        )
        with patch("engine.checks.dice", return_value=18):
            rules.apply(state, [
                {"op": "scene_object", "mode": "interact", "object": "pillar", "intent": "紧贴石柱", "take_cover": True},
                {"op": "hiding", "mode": "hide", "cover": "object", "object": "pillar"},
            ])
        self.assertIn("hero", state["hiding"])
        self.assertEqual(state["hiding"]["hero"]["ground"]["kind"], "object")

        # Read-only tactical_view projection must never mutate state and exposes rich object fields
        before = copy.deepcopy(state)
        view = projection.tactical_view(state)
        self.assertEqual(before, state)
        self.assertEqual(view["landmarks"][0]["id"], "pillar")
        self.assertEqual(view["landmarks"][0]["cover"], "three_quarters")
        self.assertEqual(view["landmarks"][0]["distance"], 5.0)
        hero_row = next(u for u in view["units"] if u["role"] == "hero")
        self.assertEqual(hero_row["cover"], "three_quarters")
        self.assertEqual(hero_row["cover_source"], "石柱")
        self.assertFalse(view["budget"]["free_interact"])

        # If goblin flanks behind hero to [-5, 0, 0], pillar no longer hides hero from goblin
        state["combat"]["positions"]["g"] = [-5, 0, 0]
        self.assertFalse(rules_scene_objects.hiding_object_valid(state, "hero", "g", state["hiding"]["hero"]["ground"]))

    def test_location_persistence_across_combats_and_footprint_reach(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(20, 0, 0),
            landmarks=[{"id": "cart", "name": "货车", "coords": [-6, 0, 0], "kind": "cover", "size": [10, 5], "cover": "three_quarters", "state": "完好"}],
        )
        # Center is 6 ft away, but 10x5 footprint edge is within 5 ft reach!
        rules.apply(state, [{"op": "scene_object", "mode": "interact", "object": "cart", "intent": "翻倒货车阻路", "state": "翻倒", "difficult": True}])
        rules.apply(state, [{"op": "end_combat"}])
        self.assertEqual(state["scene_objects"]["林间商路"][0]["state"], "翻倒")

        # Starting a second combat at the same location inherits the overturned cart automatically!
        rules.apply(state, [
            {"op": "spawn", "id": "g2", "monster": "地精"},
            {"op": "start_combat", "actors": ["hero", "g2"], "positions": {"hero": [0, 0, 0], "g2": [15, 0, 0]}},
        ])
        view = projection.tactical_view(state)
        cart = next(m for m in view["landmarks"] if m["name"] == "货车")
        self.assertEqual(cart["state"], "翻倒")
        self.assertEqual(cart["size"], [10.0, 5.0])
        self.assertTrue(cart["difficult"])

    def test_auto_entities_wagon_ground_loot_and_legacy_named_cover(self):
        state = rules.initial()
        state["scene_location"] = "三猪小径 · 货车旁"
        make(state)
        state["road_journey"] = {"wagon": True, "miles": 24.0}
        state["adventure_sites"] = {
            "barthen-consignment": {
                "owner": "刚铎·寻岩者", "custody": "escorting", "cargo": "intact",
                "location": "无冬城 · 货车旁 · 往凡达林 24里处", "vehicle": "两头牛拉的四轮货车", "consignment": "采矿补给和食物",
            }
        }
        state["ground_items"] = [{"item": "火把", "quantity": 1, "location": "三猪小径 · 货车旁", "position": [5, -5, 0]}]
        # Simulate a legacy active combat saved with zero explicit landmarks
        rules.apply(state, [
            {"op": "spawn", "id": "g1", "monster": "地精", "name": "灌木后的地精"},
            {"op": "spawn", "id": "g2", "monster": "地精", "name": "树后的地精"},
            {"op": "start_combat", "actors": ["hero", "g1", "g2"], "positions": {"hero": 0, "g1": 20, "g2": 25}},
        ])
        state["combat"].pop("landmarks", None)
        state["combat"]["index"] = state["combat"]["order"].index("hero")

        before = copy.deepcopy(state)
        view = projection.tactical_view(state)
        self.assertEqual(before, state)  # strict read-only immutability!
        names = {m["name"]: m for m in view["landmarks"]}
        self.assertIn("刚铎的货车", names)
        self.assertEqual(names["刚铎的货车"]["size"], [10.0, 5.0])
        self.assertEqual(names["刚铎的货车"]["cover"], "three_quarters")
        self.assertIn("路边灌木丛", names)
        self.assertIn("路边大树", names)
        self.assertIn("火把", names)
        self.assertTrue(names["火把"]["loot"])

        # Standing in front of the wagon leaves hero exposed; stepping behind the wagon grants real 3/4 cover (+5 AC)!
        self.assertEqual(rules_scene_objects.cover_between(state, "g1", "hero"), "none")
        rules.apply(state, [
            {"op": "move", "to": [-10, 0, 0]},
            {"op": "scene_object", "mode": "interact", "object": "刚铎的货车", "intent": "绕到货车后方躲箭", "take_cover": True},
        ])
        self.assertTrue(any(m["name"] == "刚铎的货车" for m in state["combat"]["landmarks"]))
        self.assertEqual(rules_scene_objects.cover_between(state, "g1", "hero"), "three_quarters")

    def test_indoor_coastal_and_custom_entity_footprints(self):
        self.assertEqual(rules_scene_objects.default_size("破旧渔船", "cover"), [12, 6])
        self.assertEqual(rules_scene_objects.default_size("木制栈桥", "terrain"), [15, 6])
        self.assertEqual(rules_scene_objects.default_size("海岸礁石", "cover"), [8, 8])
        self.assertEqual(rules_scene_objects.default_size("酒馆吧台", "cover"), [10, 4])
        self.assertEqual(rules_scene_objects.default_size("旅馆木床", "prop"), [7, 5])
        self.assertEqual(rules_scene_objects.default_size("古老书柜", "cover"), [6, 3])
        self.assertEqual(rules_scene_objects.default_size("水晶祭坛", "cover"), [5, 5])

        # Arbitrary indoor/coastal combat works generically with real footprints and persistence
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(20, 0, 0),
            landmarks=[
                {"id": "bar", "name": "橡木吧台", "coords": [8, 0, 0], "kind": "cover", "cover": "half", "state": "完好"},
                {"id": "altar", "name": "水晶祭坛", "coords": [-10, 5, 0], "kind": "prop", "size": [8, 6], "cover": "three_quarters", "state": "发光"},
            ],
        )
        state["scene_location"] = "石山旅馆 · 一楼大厅"
        view = projection.tactical_view(state)
        by_id = {m["id"]: m for m in view["landmarks"]}
        self.assertEqual(by_id["bar"]["size"], [10.0, 4.0])
        self.assertEqual(by_id["altar"]["size"], [8.0, 6.0])
        self.assertEqual(rules_scene_objects.cover_between(state, "g", "hero"), "half")

    def test_start_combat_accepts_natural_llm_landmark_coords_kind_and_size(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(25, -5, 0),
            landmarks=[
                {"name": "横木", "kind": "横木", "cover": "half", "state": "横在路肩", "size": "长约15尺", "x": 20, "y": -2, "z": 0},
                {"kind": "弃车", "cover": "three_quarters", "size": "中型载货车", "position": [-5, 8, 0]},
                {"name": "林边树木", "kind": "树木", "size": "6x6", "coords": {"x": 28, "y": -8}},
                {"name": "旧火盆", "kind": "火盆", "pos": [10, 5]},
            ],
        )
        by_name = {m["name"]: m for m in state["combat"]["landmarks"]}
        self.assertEqual(by_name["横木"]["coords"], [20, -2, 0])
        self.assertEqual(by_name["横木"]["kind"], "cover")
        self.assertEqual(by_name["横木"]["size"], [15.0, 5.0])
        self.assertEqual(by_name["弃车"]["coords"], [-5, 8, 0])
        self.assertEqual(by_name["弃车"]["kind"], "cover")
        self.assertEqual(by_name["弃车"]["size"], [5.0, 5.0])
        self.assertEqual(by_name["林边树木"]["coords"], [28, -8, 0])
        self.assertEqual(by_name["林边树木"]["size"], [6.0, 6.0])
        self.assertEqual(by_name["旧火盆"]["kind"], "light")
        self.assertEqual(by_name["旧火盆"]["coords"], [10, 5, 0])

        # Missing coords gives a clear self-correcting message naming the field, never bare -10000 bounds
        with self.assertRaisesRegex(ValueError, "缺少 coords 坐标"):
            rules_scene_objects.normalize_landmark({"name": "横木", "kind": "横木", "cover": "half"})


if __name__ == "__main__":
    unittest.main()
