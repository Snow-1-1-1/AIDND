"""Unit tests for Round 7 architecture upgrades:
1. Fail-Forward consecutive obstacle failure state machine
2. Narrative closing-sentence / prose repetition guard
3. Semantic forced march (travel_push_on + pending_march_limit)
4. First-class accompanying vehicles & non-party entourage state machine
5. Read/write pool separation in dm.table_service
6. Provider-agnostic thinking toggle & 429 Retry-After / exponential backoff in llm.deepseek
7. Final-attempt (attempt==2) softening of secondary prose validators in dm.narration
8. Polymorphic CampaignHooks for non-Lost-Mine campaigns
"""
import io
import json
import os
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from books import library
from dm import check_request, narration, retrieval, table_service
from engine import checks, entourage, protocols, rules_travel, transactions
from adventures import hooks as adventure_hooks
from llm import deepseek
from tests.test_rules import make


def _ok_json_response(obj=None):
    return io.BytesIO(json.dumps({
        "choices": [{"message": {"content": json.dumps(obj if obj is not None else {}, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }).encode())


class Round7ArchitectureTests(unittest.TestCase):
    def _hero_state(self, location="废墟地窖 · 斜缝前"):
        state = checks.initial()
        make(state)
        state["scene_location"] = location
        state["minutes"] = 600
        return state

    # ------------------------------------------------------------------
    # 1. Fail-Forward Consecutive Obstacle Failures
    # ------------------------------------------------------------------
    def test_fail_forward_tracks_consecutive_failures_and_clears_on_success(self):
        state = self._hero_state()
        out = []
        # First failure: Strength (Athletics) DC 15 against old timber beam.
        with patch.object(checks, "dice", return_value=2):
            ok1 = checks.resolve_check(
                state, {"actor": "hero", "ability": "str", "skill": "运动", "dc": 15, "reason": "撬开卡住斜缝的旧梁"}, out
            )
        self.assertFalse(ok1)
        ff1 = check_request.fail_forward_context(state, "废墟地窖 · 斜缝前")
        self.assertIn("当前地点受阻与连续失败记录", ff1)
        self.assertEqual(ff1["当前地点受阻与连续失败记录"][0]["连续失败次数"], 1)
        self.assertNotIn("连续失败破局要求（Fail-Forward）", ff1)

        # Second failure: different skill/tool (Sleight of Hand) DC 15 on the same beam.
        state["minutes"] += 5
        with patch.object(checks, "dice", return_value=3):
            ok2 = checks.resolve_check(
                state, {"actor": "hero", "ability": "dex", "skill": "巧手", "dc": 15, "reason": "用撬棍垫木楔再挪旧梁"}, out
            )
        self.assertFalse(ok2)
        ff2 = check_request.fail_forward_context(state, "废墟地窖 · 斜缝前")
        self.assertEqual(ff2["当前地点受阻与连续失败记录"][0]["连续失败次数"], 2)
        self.assertIn("连续失败破局要求（Fail-Forward）", ff2)

        # Verify retrieval.context projects Fail-Forward while stripping raw obstacle_attempts.
        world = {"campaign_id": "lost_mine", "location": "废墟地窖 · 斜缝前", "elapsed": 605, "epoch": 0, "memories": [], "story": []}
        ctx = retrieval.context("我换铁锤再砸旧梁", [], state, world, [], "")
        self.assertIn("连续失败破局要求（Fail-Forward）", ctx)
        self.assertNotIn("obstacle_attempts", ctx["权威角色与战局"])

        # Third attempt succeeds -> clears obstacle attempt!
        with patch.object(checks, "dice", return_value=20):
            ok3 = checks.resolve_check(
                state, {"actor": "hero", "ability": "str", "skill": "运动", "dc": 15, "reason": "发力推开旧梁"}, out
            )
        self.assertTrue(ok3)
        self.assertEqual(check_request.fail_forward_context(state, "废墟地窖 · 斜缝前"), {})

    # ------------------------------------------------------------------
    # 2. Tail-Sentence / Prose Repetition Guard
    # ------------------------------------------------------------------
    def test_repetition_guard_prompts_rewrite_then_softens_on_attempt_2(self):
        prev_text = "你用撬棍抵着木缝用力一压，木屑簌簌落下。斜缝还是那么窄，旧梁横在里头，连半寸都没松。"
        repeated_draft = {
            "observations": "你换了个角度使劲抬了抬木头，手臂微微发酸。斜缝还是那么窄，旧梁横在里头，连半寸都没松。",
            "location": "废墟地窖 · 斜缝前",
            "minutes": 2,
            "memories": [],
        }
        fresh_draft = {
            "observations": "木楔咔嚓一声崩裂，碎木掉进石缝深处。硬撬这条缝确实纹丝不动，但震落灰尘后，你注意到左侧墙角露出一截松动的砖格，像是通往隔壁储藏室的通风口。",
            "location": "废墟地窖 · 斜缝前",
            "minutes": 2,
            "memories": [],
        }
        state = self._hero_state()
        ctx = {
            "campaign_id": "shattered_obelisk",
            "输入": "我换个角度继续撬",
            "当前地点": "废墟地窖 · 斜缝前",
            "累计游戏分钟": 600,
            "世界档案": [],
            "资料摘录": [],
            "主线与人物": {"当前路线": "主线"},
            "近期对话": [{"role": "assistant", "text": prev_text}],
            "权威角色与战局": state,
        }
        # Attempt 0 repeats closing line -> Narrator gets correction prompt and rewrites on Attempt 1.
        with patch.object(narration.deepseek, "ask", side_effect=[dict(repeated_draft), dict(fresh_draft)]) as mock_ask:
            res = narration.resolve(ctx, {"ops": []}, [], [], state, people={})
        self.assertEqual(mock_ask.call_count, 2)
        self.assertIn("通风口", res["observations"])
        self.assertIn("高度重复", mock_ask.call_args_list[1].args[1]["修正要求"])

        # Even if model repeats all 3 times, attempt 2 softens cleanly (zero 502).
        with patch.object(narration.deepseek, "ask", side_effect=[dict(repeated_draft), dict(repeated_draft), dict(repeated_draft)]) as mock_ask:
            res2 = narration.resolve(ctx, {"ops": []}, [], [], state, people={})
        self.assertEqual(mock_ask.call_count, 3)
        self.assertTrue(res2["canonical_scene"])

    # ------------------------------------------------------------------
    # 3. Semantic Forced March (No Regex Keyword Needed)
    # ------------------------------------------------------------------
    def test_semantic_forced_march_accepts_natural_phrase_and_respects_stop(self):
        state = self._hero_state("无冬城")
        refs = [library.read(rules_travel.PACE), library.read(rules_travel.MARCH)]
        # Walk 8 hours to hit the daily march limit.
        transactions.apply(
            state,
            [{"op": "travel", "pace": "正常", "hours": 8, "road": True, "destination": "凡达林"}],
            refs,
            travel_context={"origin": "无冬城", "request": "沿着大路往凡达林走八小时"},
        )
        pending = rules_travel.march_limit_pending(state)
        self.assertIsNotNone(pending)
        self.assertEqual(pending["destination"], "凡达林")

        # Player says "我赶车进凡达林" (no "强行军" keyword), semantic travel_push_on="stop" blocks it.
        before_miles = state["travel"]["hero_last"]["route_miles"]
        transactions.apply(
            state,
            [{"op": "travel", "pace": "正常", "hours": 1, "road": True, "destination": "凡达林", "push_on": True}],
            refs,
            travel_context={"origin": state["travel"]["hero_last"]["location"], "request": "我赶车进凡达林", "travel_push_on": "stop"},
        )
        self.assertEqual(state["travel"]["hero_last"]["route_miles"], before_miles)
        self.assertIsNotNone(rules_travel.march_limit_pending(state))

        # Verify retrieval.look_up preserves travel_push_on end-to-end.
        world = {"campaign_id": "lost_mine", "location": state["travel"]["hero_last"]["location"], "elapsed": state["minutes"], "epoch": 0, "memories": [], "story": []}
        with patch.object(retrieval, "lookup_hints", return_value={"mode": "行动", "travel_push_on": "push", "searches": [], "claims": []}):
            _, meta, _, _ = retrieval.look_up("我赶车进凡达林", [], state, world)
        self.assertEqual(meta["travel_push_on"], "push")

        # Now semantic travel_push_on="push" allows advancing EVEN without "强行军" in text and even if op omits push_on!
        with patch.object(checks, "dice", return_value=18):
            transactions.apply(
                state,
                [{"op": "travel", "pace": "正常", "hours": 1, "road": True, "destination": "凡达林"}],
                refs,
                travel_context={"origin": state["travel"]["hero_last"]["location"], "request": "我赶车进凡达林", "travel_push_on": "push"},
            )
        self.assertGreater(state["travel"]["hero_last"]["route_miles"], before_miles)
        # Still past 8 hours without resting -> remains pending until a long rest resets the march window.
        self.assertIsNotNone(rules_travel.march_limit_pending(state))
        transactions.apply(state, [{"op": "rest", "kind": "long"}], refs)
        self.assertIsNone(rules_travel.march_limit_pending(state))

    # ------------------------------------------------------------------
    # 4. First-Class Vehicles & Non-Party Entourage State Machine
    # ------------------------------------------------------------------
    def test_entourage_and_vehicles_persist_across_travel_and_reject_teleport(self):
        state = self._hero_state("无冬城 · 东门外")
        refs = [library.read(rules_travel.PACE), library.read(rules_travel.MARCH)]
        out = transactions.apply(
            state,
            [
                {"op": "entourage", "mode": "register_vehicle", "name": "货车", "kind": "货车", "driver": "矮人车夫", "cargo": "采矿补给", "owner": "刚铎"},
                {"op": "entourage", "mode": "join", "name": "矮人车夫", "role": "车夫", "vehicle": "货车", "notes": "赶车前往凡达林"},
            ],
            refs,
        )
        self.assertEqual(len(out), 2)
        self.assertTrue(entourage.has_following_vehicle(state, "货车", "无冬城 · 东门外"))

        # Leg 1 with explicit transport="货车".
        transactions.apply(
            state,
            [{"op": "travel", "pace": "正常", "hours": 2, "road": True, "transport": "货车", "destination": "凡达林"}],
            refs,
            travel_context={"origin": "无冬城 · 东门外", "request": "和矮人车夫一起赶车上路"},
        )
        loc1 = state["travel"]["hero_last"]["location"]
        self.assertEqual(state["vehicles"][0]["location"], loc1)
        self.assertEqual(state["entourage"][0]["location"], loc1)

        # Leg 2 OMITS transport — following vehicle & dwarf carter MUST NOT vanish!
        transactions.apply(
            state,
            [{"op": "travel", "pace": "正常", "hours": 2, "road": True, "destination": "凡达林"}],
            refs,
            travel_context={"origin": loc1, "request": "继续往前走两小时"},
        )
        loc2 = state["travel"]["hero_last"]["location"]
        self.assertNotEqual(loc1, loc2)
        self.assertEqual(state["vehicles"][0]["location"], loc2)
        self.assertEqual(state["entourage"][0]["location"], loc2)
        self.assertEqual(state["travel"]["hero_last"]["vehicles"], ["货车"])
        self.assertEqual(state["travel"]["hero_last"]["entourage"], ["矮人车夫"])

        # Park vehicle & leave carter waiting at loc2, then walk onward on foot.
        state["scene_location"] = loc2
        transactions.apply(
            state,
            [
                {"op": "entourage", "mode": "park_vehicle", "vehicle": "货车"},
                {"op": "entourage", "mode": "leave", "name": "矮人车夫", "status": "waiting"},
            ],
            refs,
        )
        transactions.apply(
            state,
            [{"op": "travel", "pace": "正常", "hours": 1, "road": True, "destination": "凡达林"}],
            refs,
            travel_context={"origin": loc2, "request": "我独自往前探路一小时"},
        )
        loc3 = state["travel"]["hero_last"]["location"]
        self.assertEqual(state["vehicles"][0]["location"], loc2)
        self.assertEqual(state["entourage"][0]["location"], loc2)

        # Trying to board the parked wagon from loc3 MUST fail (prevents teleportation!).
        state["scene_location"] = loc3
        with self.assertRaisesRegex(ValueError, "不在当前地点"):
            transactions.apply(state, [{"op": "entourage", "mode": "board_vehicle", "vehicle": "货车"}], refs)

    # ------------------------------------------------------------------
    # 5. Read / Write Pool Separation in dm.table_service
    # ------------------------------------------------------------------
    def test_table_service_separates_read_and_write_pools(self):
        created = []

        class FakePool:
            def __init__(self, max_workers, initializer=None, initargs=()):
                self.max_workers = max_workers
                self.calls = []
                self.shut_down = False
                created.append(self)

            def submit(self, fn, table, op, args):
                self.calls.append(op)
                fut = MagicMock()
                fut.result.return_value = {"op": op, "pool_workers": self.max_workers}
                return fut

            def shutdown(self):
                self.shut_down = True

        table_service.shutdown()
        with patch.object(table_service, "lookup", return_value={"id": "t1", "campaign_id": "lost_mine"}), \
                patch.object(table_service, "ProcessPoolExecutor", side_effect=FakePool):
            r_snap = table_service.call("t1", "snapshot")
            r_ref = table_service.call("t1", "reference", "phb:r1")
            r_turn = table_service.call("t1", "turn", "a1", "hello")
            self.assertEqual(r_snap["pool_workers"], table_service.READ_WORKERS)
            self.assertEqual(r_ref["pool_workers"], table_service.READ_WORKERS)
            self.assertEqual(r_turn["pool_workers"], table_service.WRITE_WORKERS)
            self.assertEqual(len(created), 2)
            self.assertEqual(created[0].calls, ["snapshot", "reference"])
            self.assertEqual(created[1].calls, ["turn"])
            table_service.shutdown()
            self.assertTrue(all(p.shut_down for p in created))

    # ------------------------------------------------------------------
    # 6. Provider-Agnostic Thinking Toggle & 429 Backoff in llm.deepseek
    # ------------------------------------------------------------------
    def test_deepseek_client_thinking_toggle_and_429_backoff(self):
        captured = []

        def fake_open(req, *, timeout):
            captured.append(json.loads(req.data.decode()))
            return _ok_json_response({"ok": True})

        # OpenAI-compatible URL omits DeepSeek-only thinking field.
        with patch.dict(os.environ, {
            "MODEX_REVIEWER_API_KEY": "k",
            "MODEX_REVIEWER_BASE_URL": "https://api.openai.com/v1",
            "MODEX_REVIEWER_MODEL_ID": "gpt-4o-mini",
        }, clear=False), patch.object(deepseek, "open_response", side_effect=fake_open):
            os.environ.pop("MODEX_REVIEWER_DISABLE_THINKING", None)
            self.assertEqual(deepseek.ask("test json", {}), {"ok": True})
        self.assertNotIn("thinking", captured[-1])

        # DeepSeek URL includes thinking=disabled by default.
        with patch.dict(os.environ, {
            "MODEX_REVIEWER_API_KEY": "k",
            "MODEX_REVIEWER_BASE_URL": "https://api.deepseek.com",
            "MODEX_REVIEWER_MODEL_ID": "deepseek-chat",
        }, clear=False), patch.object(deepseek, "open_response", side_effect=fake_open):
            os.environ.pop("MODEX_REVIEWER_DISABLE_THINKING", None)
            self.assertEqual(deepseek.ask("test json", {}), {"ok": True})
        self.assertEqual(captured[-1].get("thinking"), {"type": "disabled"})

        # Explicit env override MODEX_REVIEWER_DISABLE_THINKING=0 suppresses it even on DeepSeek.
        with patch.dict(os.environ, {
            "MODEX_REVIEWER_API_KEY": "k",
            "MODEX_REVIEWER_BASE_URL": "https://api.deepseek.com",
            "MODEX_REVIEWER_MODEL_ID": "deepseek-chat",
            "MODEX_REVIEWER_DISABLE_THINKING": "0",
        }, clear=False), patch.object(deepseek, "open_response", side_effect=fake_open):
            self.assertEqual(deepseek.ask("test json", {}), {"ok": True})
        self.assertNotIn("thinking", captured[-1])

        # HTTP 429 honors Retry-After header and exponential backoff up to 3 retries.
        e1 = HTTPError("https://api.openai.com/v1/chat/completions", 429, "Too Many Requests", {"Retry-After": "2.5"}, None)
        e2 = HTTPError("https://api.openai.com/v1/chat/completions", 429, "Too Many Requests", {}, None)
        e3 = HTTPError("https://api.openai.com/v1/chat/completions", 429, "Too Many Requests", {"Retry-After": "999"}, None)
        with patch.dict(os.environ, {"MODEX_REVIEWER_API_KEY": "k"}, clear=False), \
                patch.object(deepseek, "open_response", side_effect=[e1, e2, e3, _ok_json_response({"done": True})]), \
                patch.object(deepseek.time, "sleep") as sleeper:
            self.assertEqual(deepseek.ask("test json", {}), {"done": True})
        delays = [c.args[0] for c in sleeper.call_args_list]
        self.assertEqual(delays, [2.5, 1.6, 15.0])

    # ------------------------------------------------------------------
    # 7. Final-Attempt Softening of Secondary Prose Validators
    # ------------------------------------------------------------------
    def test_narration_attempt_2_softens_secondary_prose_validator(self):
        state = self._hero_state("营地")
        ctx = {
            "campaign_id": "shattered_obelisk",
            "输入": "我查看情况",
            "当前地点": "营地",
            "累计游戏分钟": 600,
            "世界档案": [],
            "资料摘录": [],
            "主线与人物": {"当前路线": "主线"},
            "近期对话": [],
            "权威角色与战局": state,
        }
        bad_draft = {
            "observations": "火堆微微噼啪作响，你四下张望了一圈。",
            "location": "营地",
            "minutes": 0,
            "memories": [],
        }
        with patch.object(narration.deepseek, "ask", side_effect=[dict(bad_draft), dict(bad_draft), dict(bad_draft)]) as mock_ask, \
                patch.object(narration.rules_images, "check_scene", side_effect=ValueError("次级幻象措辞细节需调整")):
            result = narration.resolve(ctx, {"ops": []}, [], [], state, people={})
        # Attempts 0 and 1 retried with feedback; attempt 2 softened cleanly instead of 502!
        self.assertEqual(mock_ask.call_count, 3)
        self.assertTrue(result["canonical_scene"])
        self.assertIn("火堆", result["observations"])

    # ------------------------------------------------------------------
    # 8. Polymorphic CampaignHooks for Non-Lost-Mine Campaigns
    # ------------------------------------------------------------------
    def test_non_lost_mine_campaigns_run_cleanly_via_default_hooks(self):
        for cid in ("shattered_obelisk", "custom_homebrew"):
            hooks = adventure_hooks.for_campaign({"campaign_id": cid})
            self.assertIs(hooks, adventure_hooks.DEFAULT)
            state = self._hero_state("城镇广场")
            state["campaign_id"] = cid
            world = {"campaign_id": cid, "location": "城镇广场", "elapsed": 600, "epoch": 0, "memories": [], "story": []}
            self.assertFalse(hooks.preparing_commission(state, world, "出发"))
            self.assertIsNone(hooks.guard_plan(state, [], {}))
            self.assertIsNone(hooks.npc_tactics({}, state, "foe", ""))
            self.assertEqual(hooks.scene_references(state, world, "四处看看"), [])
            self.assertEqual(hooks.enrich_context({}, state, world, "看看货车"), (None, {}))
            ctx = retrieval.context("我在广场打听消息", [], state, world, [], "")
            self.assertEqual(ctx["campaign_id"], cid)
            self.assertNotIn("此处原模组与实际变化", ctx)


if __name__ == "__main__":
    unittest.main()
