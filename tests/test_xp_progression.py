"""Unit tests for modular D&D 5e XP distribution, nonlethal settlement, milestones & threshold notices."""
import copy
import unittest
from unittest.mock import patch

from engine import protocols, rules
from tests.test_rules import make


class XpProgressionTests(unittest.TestCase):
    def test_kill_xp_emits_level_threshold_notice_only_on_crossing(self):
        s = rules.initial()
        make(s)
        s["party"]["hero"]["xp"] = 260
        rules.apply(s, [{"op": "spawn", "id": "g1", "monster": "地精"}, {"op": "spawn", "id": "g2", "monster": "地精"}])
        with patch("engine.checks.dice", side_effect=[20, 1, 1]):
            rules.apply(s, [{"op": "start_combat", "actors": ["hero", "g1", "g2"]}])
        out = []
        rules.harm(s, "g1", 20, out, killer="hero")
        self.assertEqual(s["party"]["hero"]["xp"], 310)
        self.assertTrue(any("已满足升至 2 级门槛" in line for line in out))

        # Subsequent kill after already crossing 300 should NOT repeat the 2-level notice.
        out2 = []
        rules.harm(s, "g2", 20, out2, killer="hero")
        self.assertEqual(s["party"]["hero"]["xp"], 360)
        self.assertFalse(any("已满足升至 2 级门槛" in line for line in out2))

    def test_nonlethal_knockout_awards_xp_on_end_combat_without_double_award(self):
        s = rules.initial()
        make(s, "战士")
        make(s, "法师", role="companion")
        rules.apply(s, [{"op": "spawn", "id": "g1", "monster": "地精"}, {"op": "spawn", "id": "g2", "monster": "地精"}])
        with patch("engine.checks.dice", side_effect=[20, 15, 1, 1]):
            rules.apply(s, [{"op": "start_combat", "actors": ["hero", "companion", "g1", "g2"]}])

        # Knock out g1 nonlethally -> mid-combat awarded stays False (creature is alive/stable).
        rules.harm(s, "g1", 20, [], killer="hero", nonlethal=True)
        self.assertEqual(s["enemies"]["g1"]["status"], "stable")
        self.assertFalse(s["enemies"]["g1"]["awarded"])
        self.assertEqual(s["party"]["hero"]["xp"], 0)

        # g2 escapes -> 0 XP; ending combat settles incapacitated g1 (50 / 2 = 25 each).
        out = rules.apply(s, [{"op": "escape", "actor": "g2"}, {"op": "end_combat"}])
        self.assertTrue(s["enemies"]["g1"]["awarded"])
        self.assertEqual([c["xp"] for c in s["party"].values()], [25, 25])
        self.assertTrue(any("制服地精" in line and "25 EXP" in line for line in out))

        # Killing already-awarded incapacitated g1 later never awards XP twice.
        rules.harm(s, "g1", 20, [], killer="hero")
        rules.harm(s, "g1", 20, [], killer="hero")
        rules.harm(s, "g1", 20, [], killer="hero")
        self.assertEqual([c["xp"] for c in s["party"].values()], [25, 25])

    def test_award_xp_peacefully_overcomes_registered_enemies_once(self):
        s = rules.initial()
        make(s)
        make(s, "战士", role="companion")
        rules.apply(s, [{"op": "spawn", "id": "g1", "monster": "地精"}, {"op": "spawn", "id": "g2", "monster": "地精"}])
        out = rules.apply(s, [{"op": "award_xp", "targets": ["g1", "g2"], "reason": "成功劝降地精哨兵"}])
        self.assertEqual([c["xp"] for c in s["party"].values()], [50, 50])
        self.assertEqual({s["enemies"][k]["status"] for k in ("g1", "g2")}, {"overcome"})
        self.assertTrue(any("成功劝降地精哨兵" in line for line in out))

        # Cannot claim XP for already-overcome enemies a second time.
        before = copy.deepcopy(s)
        with self.assertRaises(ValueError):
            rules.apply(s, [{"op": "award_xp", "targets": ["g1"], "reason": "重复领取"}])
        self.assertEqual(before, s)

    def test_award_xp_book_milestone_validates_quote_dedup_and_per_member(self):
        s = rules.initial()
        make(s)
        make(s, "战士", role="companion")
        src_each = {
            "id": "campaign:L489:1",
            "kind": "campaign",
            "title": "克拉摩窝点 · 奖励经验值",
            "text": "探索克拉摩窝点并击败克拉格及其盟友完成了一个故事里程碑。奖励每个角色275点经验值。"
        }
        src_split = {
            "id": "campaign:L895:1",
            "kind": "campaign",
            "title": "凡达林 · 营房 · 奖励经验值",
            "text": "如果队伍击败了这些暴徒，将300点经验值平均分配给所有角色。"
        }

        # Valid per-member milestone from campaign text
        out = rules.apply(s, [{
            "op": "award_xp",
            "amount": 275,
            "milestone_id": "cragmaw-hideout",
            "source": "campaign:L489:1",
            "quote": "奖励每个角色275点经验值。",
            "reason": "探索克拉摩窝点",
            "per_member": True,
        }], sources=[src_each])
        self.assertEqual([c["xp"] for c in s["party"].values()], [275, 275])
        self.assertTrue(any("探索克拉摩窝点" in line and "275 EXP" in line for line in out))

        # Duplicate milestone is rejected
        with self.assertRaises(ValueError):
            rules.apply(s, [{
                "op": "award_xp",
                "amount": 275,
                "milestone_id": "cragmaw-hideout",
                "source": "campaign:L489:1",
                "quote": "奖励每个角色275点经验值。",
                "reason": "探索克拉摩窝点",
                "per_member": True,
            }], sources=[src_each])

        # Split milestone crosses 300 threshold and emits level-up notice
        out2 = rules.apply(s, [{
            "op": "award_xp",
            "amount": 300,
            "milestone_id": "redbrand-barracks",
            "source": "campaign:L895:1",
            "quote": "将300点经验值平均分配给所有角色。",
            "reason": "击败红标帮营房暴徒",
        }], sources=[src_split])
        self.assertEqual([c["xp"] for c in s["party"].values()], [425, 425])
        self.assertTrue(any("已满足升至 2 级门槛" in line for line in out2))

        # Rejects fabricated amount not present in quote
        with self.assertRaises(ValueError):
            rules.apply(s, [{
                "op": "award_xp",
                "amount": 9999,
                "milestone_id": "fake-xp",
                "source": "campaign:L489:1",
                "quote": "奖励每个角色275点经验值。",
                "reason": "虚造经验",
            }], sources=[src_each])

        # Rejects per_member=True when quote says split ("平均分配")
        with self.assertRaises(ValueError):
            rules.apply(s, [{
                "op": "award_xp",
                "amount": 300,
                "milestone_id": "redbrand-per-member-abuse",
                "source": "campaign:L895:1",
                "quote": "将300点经验值平均分配给所有角色。",
                "reason": "违规改为每人发放",
                "per_member": True,
            }], sources=[src_split])

        # Rejects milestone without a retrieved campaign/dmg source
        with self.assertRaises(ValueError):
            rules.apply(s, [{
                "op": "award_xp",
                "amount": 275,
                "milestone_id": "no-source",
                "source": "campaign:L489:1",
                "quote": "奖励每个角色275点经验值。",
                "reason": "无来源",
            }], sources=[])

    def test_protocol_exposes_award_xp_only_when_triggered(self):
        s = rules.initial()
        make(s)
        calm = protocols.assemble(s)
        self.assertNotIn("award_xp", calm)
        by_intent = protocols.assemble(s, {"protocol_intents": ["award_xp"]})
        self.assertIn("award_xp", by_intent)
        by_source = protocols.assemble(s, {}, [{"id": "campaign:L489:1", "kind": "campaign", "title": "奖励经验值", "text": "奖励每个角色275点经验值。"}])
        self.assertIn("award_xp", by_source)


if __name__ == "__main__":
    unittest.main()
