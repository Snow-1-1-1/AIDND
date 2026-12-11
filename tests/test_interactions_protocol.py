"""Tests for the unified declarative interaction protocol (Phase 3)."""
import ast
from pathlib import Path
import unittest

from dm import interaction_protocol as proto
from dm import interactions


ROOT = Path(__file__).resolve().parents[1]


class InteractionsProtocolTests(unittest.TestCase):
    def test_all_15_interactions_are_registered_uniquely(self):
        self.assertEqual(len(interactions.SPECS), 15)
        names = [spec.name for spec in interactions.SPECS]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), set(interactions.SPEC_BY_NAME))
        valid_categories = {"spell", "cantrip", "feature", "tactic", "heritage"}
        for spec in interactions.SPECS:
            self.assertIn(spec.category, valid_categories)
            self.assertTrue(callable(spec.checkpoint), spec.name)

    def test_orchestrators_have_zero_direct_chat_imports(self):
        for rel in ("dm/local_handlers.py", "dm/turns.py", "dm/narration.py"):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8-sig"))
            imported = []
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        if alias.name.endswith("_chat"):
                            imported.append(alias.name)
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.endswith("_chat"):
                            imported.append(alias.name)
            self.assertEqual(imported, [], f"{rel} still imports {imported} directly")

    def test_make_road_scene_and_checkpoint_base_helpers(self):
        scene = proto.make_road_scene("你施放了光亮。", "旅店大厅", topic="光亮术", witnesses={"hero": "h1"})
        self.assertTrue(scene["canonical_scene"])
        self.assertEqual(scene["location"], "旅店大厅")
        self.assertEqual(scene["trail_witnesses"], {"hero": "h1"})
        self.assertEqual(len(scene["memories"]), 1)
        self.assertEqual(scene["memories"][0]["topic"], "光亮术")

        empty = proto.make_road_scene("低语散去。", "巷口", memories=[])
        self.assertEqual(empty["memories"], [])
        self.assertNotIn("trail_witnesses", empty)

        base = proto.checkpoint_base({"party": {}}, {"location": "巷口"}, extra={"private_message_query": True})
        self.assertTrue(base["private_message_query"])
        self.assertEqual(base["outcomes"], [])

    def test_list_specs_filters_by_category(self):
        cantrips = interactions.list_specs("cantrip")
        self.assertGreaterEqual(len(cantrips), 5)
        self.assertTrue(all(s.category == "cantrip" for s in cantrips))


if __name__ == "__main__":
    unittest.main()
