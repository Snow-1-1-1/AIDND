"""Unit tests for atomic turn rollback (storage.snapshots) and combat tactics (engine.rules_tactics)."""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import protocols, rules, rules_tactics
from storage import persistence, snapshots
from tests.test_rules import make
from view import projection


class TurnRewindTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_save = os.environ.get("AIDM_SAVE")
        os.environ["AIDM_SAVE"] = str(Path(self._tmp.name) / "rewind_test.sqlite3")
        persistence.init()

    def tearDown(self):
        if self._old_save is None:
            os.environ.pop("AIDM_SAVE", None)
        else:
            os.environ["AIDM_SAVE"] = self._old_save
        self._tmp.cleanup()

    def _commit_fake_turn(self, turn_id, user_text, new_location, new_minutes):
        with persistence.connection() as db:
            state, world = persistence.game(db)
            db.execute(
                "INSERT INTO turns(id, input, stage, checkpoint, epoch) VALUES(?,?,?,?,?)",
                (turn_id, user_text, "resolved", "{}", world["epoch"]),
            )
            snapshots.capture(db, turn_id, world["epoch"])
            state["minutes"] = new_minutes
            world["location"] = new_location
            world["elapsed"] = new_minutes
            msg = {"role": "assistant", "text": f"抵达{new_location}", "action_id": turn_id}
            db.execute(
                "UPDATE turns SET stage='done', message=? WHERE id=?",
                (persistence.dump(msg), turn_id),
            )
            db.execute(
                "UPDATE game SET state=?, world=? WHERE id=1",
                (persistence.dump(state), persistence.dump(world)),
            )

    def test_can_rewind_capture_multi_step_rewind_and_conflict(self):
        with persistence.connection() as db:
            self.assertFalse(snapshots.can_rewind(db, 0))

        self._commit_fake_turn("t-1", "向北前行", "三猪小径", 30)
        self._commit_fake_turn("t-2", "进入山洞", "克拉摩洞口", 45)

        with persistence.connection() as db:
            self.assertTrue(snapshots.can_rewind(db, 0))
            state, world = persistence.game(db)
            self.assertEqual((world["location"], state["minutes"]), ("克拉摩洞口", 45))

        # Rewind turn 2 -> back to turn 1
        res2 = snapshots.rewind()
        self.assertEqual(res2, {"turn_id": "t-2", "restored_input": "进入山洞"})
        with persistence.connection() as db:
            state, world = persistence.game(db)
            self.assertEqual((world["location"], state["minutes"]), ("三猪小径", 30))
            self.assertTrue(snapshots.can_rewind(db, 0))

        # Pending turn blocks rewind cleanly
        with persistence.connection() as db:
            db.execute("INSERT INTO turns(id, input, stage, epoch) VALUES('t-3', '试探', 'new', 0)")
            self.assertFalse(snapshots.can_rewind(db, 0))
        with self.assertRaises(persistence.Conflict):
            snapshots.rewind()
        persistence.cancel("t-3")

        # Rewind turn 1 -> back to initial state
        res1 = snapshots.rewind()
        self.assertEqual(res1, {"turn_id": "t-1", "restored_input": "向北前行"})
        with persistence.connection() as db:
            self.assertFalse(snapshots.can_rewind(db, 0))
            state, world = persistence.game(db)
            self.assertEqual(state["minutes"], 0)


class CombatTacticsTests(unittest.TestCase):
    def battle(self, hero=(0, 0, 0), enemy=(5, 0, 0), landmarks=None):
        state = rules.initial()
        state["scene_location"] = "林间空地"
        make(state, "战士")
        state["party"]["hero"]["hands"]["main"] = "长剑"
        state["party"]["hero"]["hands"]["off"] = ""
        state["party"]["hero"]["inventory"]["长剑"] = 1
        ops = [
            {"op": "spawn", "id": "g", "monster": "地精"},
            {
                "op": "start_combat",
                "actors": ["hero", "g"],
                "positions": {"hero": list(hero), "g": list(enemy)},
                **({"landmarks": landmarks} if landmarks else {}),
            },
        ]
        rules.apply(state, ops)
        battle = state["combat"]
        battle["index"] = battle["order"].index("hero")
        return state

    def test_protocol_exposes_tactic_only_during_active_combat(self):
        state = {"party": {"hero": {"class": "战士", "feats": []}}}
        for ctx in ({}, {"protocol_intents": ["combat"]}):
            tokens = set(re.findall(r"[A-Za-z_][A-Za-z_0-9]*", protocols.assemble(state, ctx)))
            self.assertNotIn("tactic", tokens)
        active = protocols.assemble({**state, "combat": {"active": True}}, {})
        self.assertIn("tactic", active)

    def test_grapple_requires_free_hand_extra_attack_and_release_escape(self):
        state = self.battle()
        hero = state["party"]["hero"]
        hero["hands"]["off"] = "盾牌"
        with self.assertRaisesRegex(ValueError, "空手"):
            rules.apply(state, [{"op": "tactic", "mode": "grapple", "target": "g"}])

        hero["hands"]["off"] = ""
        # Hero rolls 18 (wins), Goblin rolls 5 (loses) -> Goblin grappled!
        with patch("engine.checks.dice", side_effect=[18, 5]):
            rules.apply(state, [{"op": "tactic", "mode": "grapple", "target": "g"}])
        self.assertIn("擒抱", [e["name"] for e in state["enemies"]["g"].get("condition_sources", [])])

        # Hero freely releases grapple (no extra action required)
        rules.apply(state, [{"op": "tactic", "mode": "release", "target": "g"}])
        self.assertNotIn("擒抱", [e["name"] for e in state["enemies"]["g"].get("condition_sources", [])])

        # Re-grapple on goblin's resistance check, then goblin spends action to escape
        state["combat"]["budgets"]["hero"]["action"] = 1
        with patch("engine.checks.dice", side_effect=[19, 3]):
            rules.apply(state, [{"op": "tactic", "mode": "grapple", "target": "g"}])
        state["combat"]["index"] = state["combat"]["order"].index("g")
        with patch("engine.checks.dice", side_effect=[20, 2]):
            rules.apply(state, [{"op": "tactic", "mode": "release", "actor": "g"}])
        self.assertEqual(state["combat"]["budgets"]["g"]["action"], 0)
        self.assertNotIn("擒抱", [e["name"] for e in state["enemies"]["g"].get("condition_sources", [])])

    def test_shove_prone_and_shove_push_into_fire_hazard_synergy(self):
        state = self.battle(
            hero=(0, 0, 0),
            enemy=(5, 0, 0),
            landmarks=[{
                "id": "brazier", "name": "火盆", "coords": [10, 0, 0], "kind": "light", "state": "燃烧",
                "hazard": {"dice": "1d6", "damage_type": "火焰", "dc": 13, "save": "dex", "radius": 5, "active": True},
            }],
        )
        # Level 5 fighter gets Extra Attack -> Shove into fire AND still have 1 attack left!
        state["party"]["hero"]["level"] = 5
        state["party"]["hero"]["class_levels"] = {"战士": 5}
        goblin_hp = state["enemies"]["g"]["hp"]
        # Hero shove roll 18 vs goblin 4 -> pushes goblin [5,0,0] -> [10,0,0] into fire brazier!
        # Fire hazard triggers DEX save (roll 1 fails) -> 5 fire damage!
        with patch("engine.checks.dice", side_effect=[18, 4, 1, 5]):
            rules.apply(state, [{"op": "tactic", "mode": "shove", "target": "g", "effect": "push"}])
        self.assertEqual(state["combat"]["positions"]["g"], [10, 0, 0])
        self.assertEqual(state["enemies"]["g"]["hp"], goblin_hp - 5)
        self.assertEqual(state["combat"]["budgets"]["hero"]["attacks"], 1)

        # Shove prone test
        state["combat"]["positions"]["g"] = [5, 0, 0]
        with patch("engine.checks.dice", side_effect=[19, 3]):
            rules.apply(state, [{"op": "tactic", "mode": "shove", "target": "g", "effect": "prone"}])
        self.assertIn("倒地", state["enemies"]["g"]["conditions"])

    def test_ready_action_projection_trigger_reaction_attack_and_expiry(self):
        state = self.battle(hero=(0, 0, 0), enemy=(5, 0, 0))
        rules.apply(state, [{
            "op": "tactic", "mode": "ready", "actor": "hero",
            "trigger": "地精举弓瞄准", "response": "挥剑斩击",
        }])
        self.assertEqual(state["combat"]["budgets"]["hero"]["action"], 0)
        view = projection.tactical_view(state)
        hero_row = next(u for u in view["units"] if u["role"] == "hero")
        self.assertEqual(hero_row["readied"]["trigger"], "地精举弓瞄准")

        # Advance to goblin turn, trigger hero's readied action + reaction weapon strike!
        state["combat"]["index"] = state["combat"]["order"].index("g")
        with patch("engine.checks.dice", side_effect=[18, 5]):
            rules.apply(state, [
                {"op": "tactic", "mode": "trigger_ready", "actor": "hero"},
                {"op": "attack", "actor": "hero", "target": "g", "weapon": "长剑", "action": "reaction"},
            ])
        self.assertEqual(state["combat"]["budgets"]["hero"]["reaction"], 0)
        self.assertNotIn("hero", state["combat"].get("readied", {}))
        self.assertLess(state["enemies"]["g"]["hp"], state["enemies"]["g"]["max_hp"])

        # Ready action expires cleanly when hero's next turn begins
        state["combat"]["index"] = state["combat"]["order"].index("hero")
        state["combat"]["budgets"]["hero"]["action"] = 1
        rules.apply(state, [{"op": "tactic", "mode": "ready", "trigger": "门被推开", "response": "攻击"}])
        rules_tactics.begin_turn(state, "hero")
        self.assertNotIn("hero", state["combat"].get("readied", {}))


if __name__ == "__main__":
    unittest.main()
