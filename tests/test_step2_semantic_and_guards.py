import unittest
from unittest import mock

from dm import narration, scene_position
from engine import rules_scene_objects


class Step2SemanticAndGuardsTests(unittest.TestCase):
    def test_auto_adventure_terrain_handles_boolean_lookout(self):
        state = {
            "scene_location": "克拉摩洞口",
            "combat": {"active": True, "lookout": True},
        }
        rows = rules_scene_objects._auto_adventure_terrain(state, set(), set())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "auto-lookout-brush")
        self.assertEqual(rows[0]["coords"], [20.0, 0.0, 0.0])

    def test_scene_position_prefers_semantic_position_limit(self):
        self.assertEqual(scene_position.constraint("我留在原地不动", position_limit="none"), "")
        self.assertEqual(scene_position.constraint("我先看看情况", position_limit="hold"), "hold")
        self.assertEqual(scene_position.constraint("我先看看情况", position_limit="avoid"), "avoid")
        # Legacy fallback still works when position_limit is None
        self.assertEqual(scene_position.constraint("我留在原地不动"), "hold")

    def test_scene_position_validate_pins_location_without_502_on_last_attempt(self):
        ctx = {
            "输入": "我先看看情况",
            "position_limit": "hold",
            "当前地点": "桥头",
            "权威角色与战局": {"party": {"hero": {"name": "艾琳"}}},
        }
        draft_strict = {"observations": "你走上前两步查看桥面。", "location": "对岸"}
        with self.assertRaises(ValueError):
            scene_position.validate(draft_strict, ctx, None, last_attempt=False)

        draft_final = {"observations": "你走上前两步查看桥面。", "location": "对岸"}
        scene_position.validate(draft_final, ctx, None, last_attempt=True)
        self.assertEqual(draft_final["location"], "桥头")

    def test_validate_scene_non_blocking_minutes_and_renown_on_last_attempt(self):
        ctx = {
            "campaign_id": "custom_test",
            "输入": "我向管事点点头",
            "当前地点": "铁匠铺",
            "世界档案": [],
            "资料摘录": [],
            "权威角色与战局": {"party": {"hero": {"name": "艾琳"}}},
        }
        draft = {
            "observations": "管事满意地点头，说你这次声望提升了 1 点。",
            "minutes": "5",
            "memories": [],
        }
        with self.assertRaises(ValueError):
            narration._validate_scene(dict(draft), ctx, None, last_attempt=False)

        narration._validate_scene(draft, ctx, None, last_attempt=True)
        self.assertEqual(draft["minutes"], 5.0)

        bad_minutes = {
            "observations": "管事笑着收起账本。",
            "minutes": "不久",
            "memories": [],
        }
        narration._validate_scene(bad_minutes, ctx, None, last_attempt=True)
        self.assertEqual(bad_minutes["minutes"], 0)

    def test_needs_review_uses_semantic_protocol_intents_and_time_skip(self):
        self.assertTrue(
            narration._needs_review(
                {"输入": "好，就这么办", "protocol_intents": ["downtime"]},
                {"ops": []},
                [],
            )
        )
        self.assertTrue(
            narration._needs_review(
                {"输入": "好，就这么办", "time_skip": "next_day_return"},
                {"ops": []},
                [],
            )
        )

    def test_resolve_strips_invalid_inspiration_awards_on_final_attempt(self):
        state = {
            "minutes": 100,
            "scene_location": "酒馆",
            "party": {
                "hero": {
                    "name": "艾琳",
                    "hp": 10,
                    "max_hp": 10,
                    "status": "alive",
                    "inventory": {},
                }
            },
            "enemies": {},
            "combat": {"active": False},
        }
        ctx = {
            "campaign_id": "custom_test",
            "输入": "我坐下来喝杯麦酒",
            "当前地点": "酒馆",
            "累计游戏分钟": 100,
            "世界档案": [],
            "资料摘录": [],
            "主线与人物": {"当前路线": "主线", "相关人物档案": {}},
            "权威角色与战局": state,
        }
        bad_draft = {
            "observations": "你在酒馆角落坐下，端起麦酒轻抿一口。",
            "location": "酒馆",
            "minutes": 5,
            "memories": [],
            "inspiration_awards": [{"actor": "hero", "reason": "无依据", "witness": "不存在的原句"}],
        }
        with mock.patch("dm.narration.deepseek.ask", side_effect=lambda *a, **k: dict(bad_draft)):
            result = narration.resolve(ctx, {"ops": []}, [], [], state)
        self.assertEqual(result["inspiration_awards"], [])
        self.assertTrue(result["canonical_scene"])


if __name__ == "__main__":
    unittest.main()
