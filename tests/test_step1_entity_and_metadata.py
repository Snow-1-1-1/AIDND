import unittest
from unittest.mock import patch

from dm import narration
from engine import checks, rules
from tests.test_rules import make


class Step1EntityResolverAndCombatTests(unittest.TestCase):
    def _base_state(self, location="石山旅店"):
        state = rules.initial()
        state["scene_location"] = location
        make(state)
        return state

    def test_entity_resolver_handles_name_alias_substring_and_relative_move(self):
        state = self._base_state()
        with patch("engine.checks.dice", return_value=12):
            rules.apply(
                state,
                [
                    {
                        "op": "spawn",
                        "id": "scar",
                        "monster": "地精",
                        "name": "疤脸汉子",
                        "aliases": ["刀疤男", "疤脸"],
                    },
                    {
                        "op": "start_combat",
                        "actors": ["hero", "疤脸汉子"],
                        "positions": {"hero": [0, 0, 0], "疤脸汉子": [20, 0, 0]},
                        "surprised": ["刀疤男"],
                    },
                ],
            )
        self.assertIn("scar", state["combat"]["actors"])
        self.assertIn("scar", state["combat"]["surprised"])
        state["combat"]["index"] = state["combat"]["order"].index("hero")

        rules.apply(state, [{"op": "move", "toward": "疤脸汉子", "feet": 5}])
        self.assertEqual(state["combat"]["positions"]["hero"], [5, 0, 0])

        rules.apply(state, [{"op": "move", "toward": "刀疤男", "feet": 5}])
        self.assertEqual(state["combat"]["positions"]["hero"], [10, 0, 0])

        rules.apply(state, [{"op": "move", "away_from": "疤脸汉", "feet": 5}])
        self.assertEqual(state["combat"]["positions"]["hero"], [5, 0, 0])

    def test_intra_batch_spawn_and_attack_by_chinese_name(self):
        state = self._base_state()
        weapon = (state["party"]["hero"].get("hands") or {}).get("main") or "徒手打击"
        with patch("engine.checks.dice", return_value=15):
            rules.apply(
                state,
                [
                    {"op": "spawn", "id": "bandit_lead", "monster": "地精", "name": "红标头目"},
                    {
                        "op": "start_combat",
                        "actors": ["hero", "红标头目"],
                        "positions": {"hero": 0, "红标头目": 10},
                    },
                ],
            )
        state["combat"]["index"] = state["combat"]["order"].index("hero")
        with patch("engine.checks.dice", return_value=18):
            public = rules.apply(
                state,
                [
                    {"op": "move", "toward": "红标头目", "feet": 5},
                    {"op": "attack", "actor": "hero", "target": "红标头目", "weapon": weapon},
                ],
            )
        self.assertEqual(state["combat"]["positions"]["hero"], 5)
        self.assertTrue(any("红标头目" in line for line in public))
        self.assertLess(state["enemies"]["bandit_lead"]["hp"], state["enemies"]["bandit_lead"]["max_hp"])

    def test_ambiguous_partial_name_does_not_silently_guess(self):
        state = self._base_state()
        rules.apply(
            state,
            [
                {"op": "spawn", "id": "b1", "monster": "地精", "name": "红标匪徒甲"},
                {"op": "spawn", "id": "b2", "monster": "地精", "name": "红标匪徒乙"},
            ],
        )
        self.assertEqual(checks.slot_key(state, "红标匪徒"), "红标匪徒")
        self.assertEqual(checks.slot_key(state, "红标匪徒甲"), "b1")
        self.assertEqual(checks.slot_key(state, "红标匪徒乙"), "b2")

    def test_spawn_is_idempotent_for_alive_enemy_at_same_location(self):
        state = self._base_state()
        rules.apply(
            state,
            [{"op": "spawn", "id": "b1", "monster": "地精", "name": "疤脸匪徒", "aliases": ["疤脸"]}],
        )
        state["enemies"]["b1"]["hp"] = 3
        rules.apply(
            state,
            [{"op": "spawn", "id": "b1", "monster": "地精", "name": "疤脸匪徒", "aliases": ["刀疤男"]}],
        )
        self.assertEqual(state["enemies"]["b1"]["hp"], 3)
        self.assertEqual(state["enemies"]["b1"]["aliases"], ["疤脸", "刀疤男"])

        with self.assertRaises(ValueError):
            rules.apply(state, [{"op": "spawn", "id": "hero", "monster": "地精"}])

        state["scene_location"] = "村口"
        with self.assertRaises(ValueError):
            rules.apply(state, [{"op": "spawn", "id": "b1", "monster": "地精"}])

    def test_start_combat_auto_enrolls_hostile_and_batch_spawned_without_pulling_spectators(self):
        state = self._base_state("石山旅店")
        rules.apply(
            state,
            [
                {"op": "spawn", "id": "b1", "monster": "地精", "name": "匪徒甲", "hostile": True},
                {"op": "spawn", "id": "b2", "monster": "地精", "name": "匪徒乙", "hostile": True},
                {"op": "spawn", "id": "b3", "monster": "地精", "name": "匪徒丙", "hostile": True},
                {"op": "spawn", "id": "b_spectator", "monster": "地精", "name": "旁观看客"},
                {"op": "spawn", "id": "b_neutral", "monster": "地精", "name": "中立旅客", "hostile": False},
            ],
        )
        state["scene_location"] = "村口"
        rules.apply(state, [{"op": "spawn", "id": "b_far", "monster": "地精", "name": "远处哨兵", "hostile": True}])
        state["scene_location"] = "石山旅店"

        with patch("engine.checks.dice", return_value=10):
            rules.apply(
                state,
                [
                    {"op": "spawn", "id": "b_new", "monster": "地精", "name": "同批增援"},
                    {
                        "op": "start_combat",
                        "actors": ["hero", "b1"],
                        "exclude_actors": ["b3"],
                    },
                ],
            )
        actors = set(state["combat"]["actors"])
        self.assertEqual(actors, {"hero", "b1", "b2", "b_new"})
        self.assertNotIn("b3", actors)
        self.assertNotIn("b_spectator", actors)
        self.assertNotIn("b_neutral", actors)
        self.assertNotIn("b_far", actors)

        # Killing b1 must NOT end combat while b2 and b_new are still alive and present.
        state["enemies"]["b1"]["hp"] = 0
        state["enemies"]["b1"]["status"] = "dead"
        rules.apply(state, [{"op": "turn"}])
        self.assertTrue(state["combat"]["active"])


class Step1NonBlockingMetadataTests(unittest.TestCase):
    def test_background_metadata_errors_degrade_on_final_attempt_instead_of_502(self):
        state = rules.initial()
        state["scene_location"] = "石山旅店"
        make(state)
        ctx = {
            "输入": "我打量四周。",
            "当前地点": "石山旅店",
            "资料摘录": [],
            "世界档案": [],
            "最近记录": [],
            "主线与人物": {"当前路线": "主线"},
            "权威角色与战局": {"minutes": 0},
            "累计游戏分钟": 0,
        }
        bad_draft = {
            "observations": "旅店大堂灯火摇曳，木桌旁几名旅人低声交谈。",
            "location": "石山旅店",
            "minutes": 1,
            "memories": [
                {
                    "kind": "event",
                    "topic": "大堂",
                    "text": "灯火摇曳",
                    "source": "现场",
                    "audience": "hero",
                    "witness": "旅店大堂灯火摇曳",
                }
            ],
            "door_notes": [{"name": "坏门数据"}],
            "npc_updates": [{"name": "坏人物"}],
            "storyline": {"route": "无效路线"},
        }
        with (
            patch("dm.narration.deepseek.ask", side_effect=lambda *a, **kw: dict(bad_draft)),
            patch("dm.scene_doors.validate", side_effect=ValueError("door error")),
            patch("dm.memory_topics.validate_scene", side_effect=ValueError("topic error")),
            patch("dm.worldbook.validate", side_effect=ValueError("worldbook error")),
            patch("dm.worldbook.apply_route", side_effect=ValueError("route error")),
            patch("dm.narration._needs_review", return_value=False),
        ):
            result = narration.resolve(ctx, {"ops": [], "guidance": ""}, [], [], state)

        self.assertTrue(result["canonical_scene"])
        self.assertEqual(result["observations"], bad_draft["observations"])
        self.assertNotIn("door_notes", result)
        self.assertEqual(result["memories"], [])
        self.assertEqual(result["npc_updates"], [])
        self.assertEqual(result["storyline"], {"route": "主线"})


if __name__ == "__main__":
    unittest.main()
