"""Regression tests for single-source world clock, general NPC/tool recovery, and spawn resolution."""
from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from books import library
from dm import action_plans, narration, retrieval
from engine import protocols, rules, world_clock
from llm import deepseek
from tests.test_rules import make
from view import projection


class WorldClockTests(unittest.TestCase):
    def test_clock_periods_midnight_rollover_and_daylight_phases(self):
        c0 = world_clock.describe(0)
        self.assertEqual((c0["day"], c0["hhmm"], c0["period"], c0["phase"]), (1, "06:00", "清晨", "dawn"))
        self.assertEqual(c0["summary"], "第 1 天 06:00（清晨，晨光初起）")

        # Day 1 23:59 -> Day 2 00:00 midnight rollover (no backward day inversion)
        c_pre = world_clock.describe(1079)
        c_mid = world_clock.describe(1080)
        self.assertEqual((c_pre["day"], c_pre["hhmm"], c_pre["period"], c_pre["phase"]), (1, "23:59", "夜间", "night"))
        self.assertEqual((c_mid["day"], c_mid["hhmm"], c_mid["period"], c_mid["phase"]), (2, "00:00", "深夜", "night"))

        # Day 2 06:35 morning (elapsed 1475m = 1 day 35 min)
        c_morn = world_clock.describe(1475)
        self.assertEqual((c_morn["day"], c_morn["hhmm"], c_morn["period"], c_morn["phase"]), (2, "06:35", "清晨", "dawn"))
        self.assertIn("晨光初起", c_morn["summary"])

    def test_single_source_clock_flows_into_retrieval_projection_and_narration(self):
        state = rules.initial()
        make(state, "战士", name="林砚")
        state["minutes"] = 1475
        world = {
            "campaign_id": "lost_mine",
            "location": "南道 · 缓坡下道边",
            "elapsed": 1475,
            "epoch": 0,
            "memories": [],
            "people": {},
            "story": [],
        }
        ctx = retrieval.context("继续赶路", [], state, world, [], "")
        self.assertEqual(ctx["当前世界时间"], world_clock.summary(1475))
        self.assertIn("第 2 天 06:35", ctx["当前世界时间"])

        captured = {}

        def fake_ask(system, payload, **kwargs):
            if kwargs.get("stage") == "场景与记忆":
                captured["system"] = system
                captured["payload"] = payload
                return {"observations": "晨光洒在松林土道上。", "location": world["location"], "minutes": 10, "memories": [], "npc_updates": [], "storyline": {"route": "主线", "id": "", "cause": ""}}
            return {"ok": True, "issues": ""}

        with patch.object(deepseek, "ask", side_effect=fake_ask):
            narration.resolve(ctx, {"ops": []}, [], [], state, people={})
        self.assertIn("当前世界时间", captured["payload"])
        self.assertEqual(captured["payload"]["当前世界时间"], world_clock.summary(1475))
        self.assertIn("当前世界时间", captured["system"])

        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"AIDM_SAVE": str(Path(tmp) / "clock.sqlite3")}):
            from dm import campaign
            campaign.init()
            snap = projection.snapshot()
            self.assertIn("clock", snap)
            self.assertEqual(snap["clock"]["summary"], world_clock.summary(snap["minutes"]))


class GeneralInteractionRecoveryTests(unittest.TestCase):
    def test_solo_casual_help_does_not_inject_formal_help_schema(self):
        solo = rules.initial()
        make(solo, "战士", name="独行客")
        guide_casual = protocols.assemble(solo, {"输入": "帮他修车"})
        self.assertNotIn("help: actor", guide_casual)

        # Explicit mechanical Help phrasing still exposes schema
        guide_explicit = protocols.assemble(solo, {"输入": "我从旁协助"})
        self.assertIn("help: actor", guide_explicit)

        # Multi-unit party still exposes schema for everyday "帮她/帮忙"
        duo = rules.initial()
        make(duo, "战士", name="独行客")
        make(duo, "法师", "companion", name="同伴")
        guide_duo = protocols.assemble(duo, {"输入": "我帮她搬开木箱"})
        self.assertIn("help: actor", guide_duo)

    def test_help_on_unregistered_npc_gives_self_correcting_guidance(self):
        state = rules.initial()
        make(state, "战士", name="旅人")
        state["scene_location"] = "大道旁"
        with self.assertRaises(ValueError) as ctx:
            rules.apply(state, [{"op": "help", "actor": "hero", "ally": "路边货郎", "task": "修补轮轴", "method": "稳住车辕", "ability": "dex"}])
        msg = str(ctx.exception)
        self.assertIn("未登记", msg)
        self.assertIn("check", msg)

    def test_missing_tool_check_gives_self_correcting_guidance_and_preserves_guard(self):
        state = rules.initial()
        make(state, "战士", name="旅人")
        with self.assertRaises(ValueError) as ctx:
            rules.apply(state, [{"op": "check", "actor": "hero", "ability": "dex", "tool": "木匠工具", "dc": 12, "reason": "临时固定轮轴"}])
        msg = str(ctx.exception)
        self.assertIn("实际可用", msg)
        self.assertIn("去掉 tool", msg)

        # Dropping tool succeeds cleanly as an ordinary non-proficient ability check
        out = rules.apply(state, [{"op": "check", "actor": "hero", "ability": "dex", "dc": 12, "reason": "临时固定轮轴"}])
        self.assertTrue(out)

    def test_spawn_resolves_appendix_b_npc_archetypes_and_suggests_on_unknown(self):
        state = rules.initial()
        make(state, "战士", name="旅人")
        # Strict library.monster stays strict; spawn resolves standard NPC archetypes cleanly
        self.assertIsNone(library.monster("强盗"))
        rules.apply(state, [
            {"op": "spawn", "id": "npc1", "monster": "货郎", "name": "赶路货郎"},
            {"op": "spawn", "id": "npc2", "monster": "守卫", "name": "镇口守卫"},
            {"op": "spawn", "id": "npc3", "monster": "强盗", "name": "拦路强盗"},
        ])
        self.assertEqual(state["enemies"]["npc1"]["species"], "平民")
        self.assertEqual(state["enemies"]["npc2"]["species"], "警卫")
        self.assertEqual(state["enemies"]["npc3"]["species"], "匪徒")
        self.assertEqual(state["enemies"]["npc1"]["hp"], 4)

        # Unknown name returns actionable Monster Manual hints
        with self.assertRaises(ValueError) as ctx:
            rules.apply(state, [{"op": "spawn", "id": "npc4", "monster": "太空机甲"}])
        self.assertIn("无法匹配怪物手册数据块", str(ctx.exception))
        self.assertIn("平民", str(ctx.exception))

    def test_apply_plan_surfaces_final_recovery_hint_and_readable_diagnostic(self):
        state = rules.initial()
        make(state, "战士", name="旅人")
        ctx = {
            "输入": "帮路人修车",
            "当前地点": "南道",
            "累计游戏分钟": 1475,
            "当前世界时间": world_clock.summary(1475),
            "权威角色与战局": state,
            "资料摘录": [],
            "世界档案": [],
            "近期对话": [],
        }
        feedbacks = []

        def stubborn_planner(_ctx, fb=""):
            feedbacks.append(fb)
            return {"ops": [{"op": "check", "actor": "hero", "ability": "dex", "tool": "木匠工具", "dc": 12, "reason": "修车"}]}

        with patch("dm.planning.plan_ops", side_effect=stubborn_planner):
            with self.assertRaises(deepseek.ModelError) as err:
                action_plans.apply_plan(ctx, state, [])
        self.assertGreaterEqual(len(feedbacks), 4)
        self.assertIn("最终修正提示", feedbacks[-1])
        self.assertIn("本轮动作未通过规则校验", str(err.exception))
        self.assertIn("木匠工具", str(err.exception))

    def test_solo_contest_and_group_check_do_not_deadlock_with_unregistered_npc(self):
        from engine import rules_contests, rules_group_checks
        solo = rules.initial()
        make(solo, "战士", name="独行客")
        solo["scene_location"] = "酒馆"
        # Solo player competing/cooperating with an unregistered narrative NPC can legally use plain check
        rules_contests.require_plan("我和他比一比掰手腕谁力气大", [{"op": "check", "ability": "str", "dc": 12, "reason": "掰手腕"}], solo)
        rules_group_checks.require_plan("我们俩一起共同承担潜行过去，至少半数通过", [{"op": "check", "ability": "dex", "skill": "隐匿", "dc": 12, "reason": "潜行"}], solo)
        # Direct contest / group_check with unregistered NPC gives self-correcting guidance
        with self.assertRaises(ValueError) as c_err:
            rules.apply(solo, [{"op": "contest", "actor": "hero", "ability": "str", "opponent": {"actor": "路人", "ability": "str"}, "reason": "掰手腕"}])
        self.assertIn("未登记", str(c_err.exception))
        self.assertIn("check", str(c_err.exception))
        with self.assertRaises(ValueError) as g_err:
            rules.apply(solo, [{"op": "group_check", "members": ["hero", "路人"], "ability": "dex", "dc": 12, "reason": "潜行"}])
        self.assertIn("未登记", str(g_err.exception))
        self.assertIn("check", str(g_err.exception))

        # Multi-unit party STILL enforces contest / group_check strictly
        duo = rules.initial()
        make(duo, "战士", name="独行客")
        make(duo, "法师", "companion", name="同伴")
        with self.assertRaises(ValueError):
            rules_contests.require_plan("我和他比一比掰手腕谁力气大", [{"op": "check", "ability": "str", "dc": 12, "reason": "掰手腕"}], duo)
        with self.assertRaises(ValueError):
            rules_group_checks.require_plan("我们俩一起共同承担潜行过去，至少半数通过", [{"op": "check", "ability": "dex", "skill": "隐匿", "dc": 12, "reason": "潜行"}], duo)

    def test_colloquial_attack_unlocks_battle_protocol_while_hypotheticals_do_not(self):
        solo = rules.initial()
        make(solo, "战士", name="旅人")
        for phrase in ("拔剑砍他", "我一箭射他", "揍他", "偷袭那个守卫", "打晕他"):
            with self.subTest(phrase=phrase):
                self.assertIn("spawn(", protocols.assemble(solo, {"输入": phrase}))
        for calm in ("如果我拔剑砍他会怎样？", "能不能偷袭他？", "我想打听路况"):
            with self.subTest(calm=calm):
                self.assertNotIn("spawn(", protocols.assemble(solo, {"输入": calm}))

    def test_narrator_receives_live_conditions_concentration_and_recovers_original_clue(self):
        from dm import worldbook
        state = rules.initial()
        make(state, "法师", name="术士甲")
        hero = state["party"]["hero"]
        hero["conditions"] = ["倒地", "中毒"]
        hero["temp_hp"] = 5
        hero["concentration"] = "护盾术"
        hero["effects"] = [{"name": "法师护甲"}]
        world = {"campaign_id": "lost_mine", "location": "林间路", "elapsed": 480, "epoch": 0, "memories": [], "people": {}, "story": []}
        ctx = retrieval.context("环顾四周", [], state, world, [], "")
        captured = {}

        def fake_ask(_sys, payload, **kwargs):
            if kwargs.get("stage") == "场景与记忆":
                captured["payload"] = payload
                return {"observations": "你伏在草丛边喘息，毒意仍在蔓延。", "location": "林间路", "minutes": 1, "memories": [], "npc_updates": [], "storyline": {"route": "主线", "id": "", "cause": ""}}
            return {"ok": True, "issues": ""}

        with patch.object(deepseek, "ask", side_effect=fake_ask):
            narration.resolve(ctx, {"ops": []}, [], [], state, people={})
        card = captured["payload"]["结算后队伍"]["hero"]
        self.assertEqual(card["conditions"], ["倒地", "中毒"])
        self.assertEqual(card["temp_hp"], 5)
        self.assertEqual(card["concentration"], "护盾术")
        self.assertIn("法师护甲", card["active_effects"])
        self.assertIn("inventory", card)

        # Final-attempt paraphrased event witness recovers safely without crashing valid scenes
        paraphrased = {
            "observations": "你摘下车辕旁的水囊喝了两口，凉水滑过喉咙。\n\n帮工指了指前头石桥，说桥那头就是通往凡达林的林间路。",
            "memories": [{"kind": "event", "audience": "hero", "topic": "打听石桥", "text": "帮工说石桥过去通向凡达林", "source": "现场", "witness": "帮工指出前头石桥通往凡达林的林路"}],
        }
        narration.align_witnesses(paraphrased, allow_fallback=True)
        narration._validate_scene(paraphrased, {**ctx, "世界档案": [], "资料摘录": []}, state)
        self.assertIn(paraphrased["memories"][0]["witness"], paraphrased["observations"])

        # Original improvised scene with zero secrets/campaign sources downgrades unanchored clue on final attempt
        draft = {
            "observations": "路边留着一道奇怪的焦痕。",
            "memories": [{"kind": "clue", "audience": "hero", "anchor": "未知来源", "topic": "焦痕", "text": "路边有焦痕", "source": "现场", "witness": "路边留着一道奇怪的焦痕。"}],
            "npc_updates": [{"name": "路人", "field": "关系", "fact": "路人对你心存感激", "cause": "出手相助", "source": "本轮现场"}],
            "storyline": {"route": "支线", "id": "", "cause": ""},
        }
        empty_ctx = {**ctx, "世界档案": [], "资料摘录": []}
        narration.attach_clues(draft, empty_ctx, allow_observation=True)
        narration._validate_scene(draft, empty_ctx, state)
        worldbook.validate(draft, empty_ctx, last_attempt=True)
        self.assertEqual(draft["memories"][0]["kind"], "event")
        self.assertEqual(draft["npc_updates"][0]["source"], "现场")


if __name__ == "__main__":
    unittest.main()
