import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import uuid

from books import handbook, library
from dm import action_plans, campaign, director, local_actions, narration, retrieval, spell_case
from engine import plan_contracts, rules, rules_travel
from tests.test_rules import make
from view import plain_receipts


class CombatAndDyingFlowTests(unittest.TestCase):
    def test_plan_contracts_resolves_english_spell_and_never_leaks_python_dict(self):
        constraints = [{"match": {"op": "cast", "spell": "Sleep", "actor": "hero"}, "count": 1}]
        # English "Sleep" in operation_choices cleanly matches Chinese "睡眠术"
        plan_contracts.validate([{"op": "cast", "spell": "睡眠术", "actor": "hero"}], constraints)
        # Missing op raises human-readable error without dumping raw Python dict
        with self.assertRaises(ValueError) as err:
            plan_contracts.validate([], constraints)
        msg = str(err.exception)
        self.assertIn("睡眠术", msg)
        self.assertNotIn("{'op':", msg)

    def test_light_spell_normalization_and_out_of_combat_move_self_correction(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·洛斯", spells=["光亮术"])
        s["scene_location"] = "林间空地"
        s["party"]["hero"]["inventory"]["长棍"] = 1
        light_ref = [library.read("phb:r255-0") or library.lookup("光亮术", ["phb"], 1)[0]]

        # 1) target="长棍", targets=["长棍"], and object.holder="长棍" all work without "角色编号不存在"
        for op in (
            {"op": "cast", "spell": "光亮术", "target": "长棍"},
            {"op": "cast", "spell": "光亮术", "targets": ["长棍"]},
            {"op": "cast", "spell": "光亮术", "object": {"name": "长棍", "holder": "长棍"}},
        ):
            s_copy = rules.initial()
            make(s_copy, "法师", name="艾德温·洛斯", spells=["光亮术"])
            s_copy["scene_location"] = "林间空地"
            s_copy["party"]["hero"]["inventory"]["长棍"] = 1
            out = rules.apply(s_copy, [op], sources=light_ref)
            self.assertTrue(out)

        # 2) Casting on non-inventory object with holder="hero" gives self-correcting guidance
        with self.assertRaisesRegex(ValueError, "省略 holder"):
            rules.apply(s, [{"op": "cast", "spell": "光亮术", "object": {"name": "灌木", "holder": "hero"}}], sources=light_ref)

        # 3) move outside combat gives self-correcting guidance to use empty ops
        with self.assertRaisesRegex(ValueError, "不在战棋战斗中"):
            rules.apply(s, [{"op": "move", "actor": "hero", "feet": 10}])

    def test_plain_prose_fallback_strips_raw_combat_machine_logs(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·洛斯")
        s["combat"] = {"active": True, "order": ["bandit1", "hero"], "index": 1}
        raw_public = [
            "粗哑声音的拦路者加入场景。",
            "尖声的拦路者加入场景。",
            "艾德温·洛斯 先攻：[8] +2 = 10",
            "粗哑声音的拦路者 先攻：[13] +1 = 14",
            "轮到粗哑声音的拦路者。",
            "粗哑声音的拦路者移动15.0尺。",
            "粗哑声音的拦路者以轻弩攻击艾德温·洛斯：d20 [15] +3 = 18，目标 12，成功",
            "轻弩：1d8+1 [4] = 5",
            "艾德温·洛斯 受到 5 点伤害，剩余 HP 3。",
            "第 1 轮，轮到艾德温·洛斯。",
        ]
        prose = narration._plain_prose_fallback(raw_public, s, "林间空地")
        self.assertIn("粗哑声音的拦路者", prose)
        self.assertIn("正中目标", prose)
        self.assertIn("轮到你出手", prose)
        for machine_token in ("加入场景", "先攻：[", "d20 [", "1d8+1", "目标 12", "剩余 HP"):
            self.assertNotIn(machine_token, prose)

    def test_natural_end_turn_and_whose_turn_in_combat(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·洛斯")
        s["scene_location"] = "林间空地"
        rules.apply(s, [
            {"op": "spawn", "id": "b1", "monster": "匪徒", "name": "拦路者"},
            {"op": "start_combat", "actors": ["hero", "b1"], "positions": {"hero": [0, 0, 0], "b1": [20, 0, 0]}},
        ])
        s["combat"]["index"] = s["combat"]["order"].index("hero")
        w = director.fresh_world()

        # With action still available, asking whose turn reminds gently without ending turn
        ask = local_actions.natural_end_turn("接下来该谁了？", s, w)
        self.assertIsNotNone(ask)
        self.assertIn("正轮到你行动", ask["fixed_reply"])
        self.assertEqual(s["combat"]["order"][s["combat"]["index"]], "hero")

        # After spending action, natural Chinese phrases end the turn cleanly
        s["combat"]["budgets"]["hero"]["action"] = 0
        for phrase in ("我这一下打完了，接下来该谁了", "过", "就这样吧", "我先这样", "接下来该谁了", "结束回合"):
            s_try = rules.initial()
            make(s_try, "法师", name="艾德温·洛斯")
            s_try["scene_location"] = "林间空地"
            rules.apply(s_try, [
                {"op": "spawn", "id": "b1", "monster": "匪徒", "name": "拦路者"},
                {"op": "start_combat", "actors": ["hero", "b1"], "positions": {"hero": [0, 0, 0], "b1": [20, 0, 0]}},
            ])
            s_try["combat"]["index"] = s_try["combat"]["order"].index("hero")
            s_try["combat"]["budgets"]["hero"]["action"] = 0
            res = local_actions.natural_end_turn(phrase, s_try, w)
            self.assertIsNotNone(res, phrase)
            self.assertEqual(res["plan"]["ops"], [{"op": "turn"}], phrase)
            self.assertEqual(res["state"]["combat"]["order"][res["state"]["combat"]["index"]], "b1", phrase)

    def test_dying_clock_surfaces_nat20_recovery_and_auto_ticks_zero_minute_turns(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"AIDM_SAVE": str(Path(folder) / "dying.sqlite3")}):
            campaign.init()
            with campaign.connection() as db:
                st, w = campaign.game(db)
                make(st, "法师", name="艾德温·洛斯")
                st["scene_location"] = w["location"] = "林间空地 · 货车后"
                w["story"] = [{"route": "主线", "location": w["location"], "id": "t", "cause": "遇袭"}]
                rules.harm(st, "hero", st["party"]["hero"]["hp"], [])
                self.assertEqual(st["party"]["hero"]["status"], "dying")
                db.execute("UPDATE game SET state=?,world=?", (campaign.dump(st), campaign.dump(w)))

            # Case 1: 0-minute turn while dying auto-ticks 0.1 min -> fail death save (roll 5) is visible!
            dying_draft = {"observations": "老汉在车轮后紧张张望。", "location": "林间空地 · 货车后", "minutes": 0, "memories": []}
            with (
                patch("dm.retrieval.look_up", return_value=([], "", [], False)),
                patch("dm.action_plans.apply_plan", side_effect=lambda ctx, state, sources, **k: ({"ops": [], "citations": []}, state, [], [])),
                patch("dm.narration.resolve", return_value=dict(dying_draft)),
                patch("engine.checks.dice", return_value=5),
            ):
                snap1 = campaign.run(str(uuid.uuid4()), "我现在该怎么办才不死")
            msg1 = snap1["messages"][-1]
            self.assertTrue(any("生死判定" in r for r in msg1["rolls"]), msg1["rolls"])
            self.assertTrue(any("死亡豁免" in r for r in msg1.get("rolls_raw", [])), msg1)
            self.assertIn("恶化 1/3", msg1["text"])
            self.assertEqual(snap1["party"]["hero"]["status"], "dying")

            # Case 2: Next turn rolls Natural 20 -> wakes up to 1 HP, BOTH roll receipt and prose announce wake-up!
            with (
                patch("dm.retrieval.look_up", return_value=([], "", [], False)),
                patch("dm.action_plans.apply_plan", side_effect=lambda ctx, state, sources, **k: ({"ops": [], "citations": []}, state, [], [])),
                patch("dm.narration.resolve", return_value={**dying_draft, "minutes": 1}),
                patch("engine.checks.dice", return_value=20),
            ):
                snap2 = campaign.run(str(uuid.uuid4()), "让他继续帮我按住伤口")
            msg2 = snap2["messages"][-1]
            self.assertTrue(any("奇迹 20" in r and "恢复 1 点" in r for r in msg2["rolls"]), msg2["rolls"])
            self.assertTrue(any("自然 20" in r for r in msg2.get("rolls_raw", [])), msg2)
            self.assertIn("意识骤然清醒", msg2["text"])
            self.assertEqual((snap2["party"]["hero"]["status"], snap2["party"]["hero"]["hp"]), ("alive", 1))

    def test_crisis_questions_stay_in_world_and_operation_choices_normalize_english_spells(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·洛斯")
        rules.harm(s, "hero", s["party"]["hero"]["hp"], [])
        w = director.fresh_world()
        w["location"] = "林间空地"
        fake_hints = {
            "mode": "查规则",
            "searches": [],
            "recall": "",
            "claims": [],
            "requires_items": False,
            "operation_choices": [{"match": {"op": "cast", "spell": "Sleep", "actor": "hero"}, "count": 1}],
        }
        with patch("dm.retrieval.lookup_hints", return_value=dict(fake_hints)):
            _, meta, _, _ = retrieval.look_up("我是不是死了？还能救回来吗", [], s, w)
        self.assertEqual(meta["mode"], "交谈")
        self.assertEqual(meta["operation_choices"][0]["match"]["spell"], "睡眠术")

        # Explicit "查规则：..." still routes to 查规则
        with patch("dm.retrieval.lookup_hints", return_value=dict(fake_hints)):
            _, meta_explicit, _, _ = retrieval.look_up("查规则：死亡豁免怎么算？", [], s, w)
        self.assertEqual(meta_explicit["mode"], "查规则")

        # Sanitizer strips raw dict / internal API details if all retries ever fail
        ctx = {"输入": "放睡眠术", "当前地点": "林间空地", "权威角色与战局": s, "资料摘录": [], "世界档案": [], "近期对话": [],
               "operation_choices": [{"match": {"op": "cast", "spell": "Sleep", "actor": "hero"}, "count": 1}]}
        from llm import deepseek
        with (
            patch("dm.planning.plan_ops", return_value={"ops": []}),
            patch("dm.spell_case.empty_cast", return_value=None),
        ):
            with self.assertRaises(deepseek.ModelError) as err:
                action_plans.apply_plan(ctx, s, [])
        self.assertNotIn("{'op':", str(err.exception))
        self.assertNotIn("cast.targets", str(err.exception))

    def test_move_toward_reach_and_clean_range_feedback(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·斯托姆")
        s["scene_location"] = "南道丘陵 · 林线内"
        s["party"]["hero"]["inventory"]["长棍"] = 1
        s["party"]["hero"]["hands"]["main"] = "长棍"
        rules.apply(s, [
            {"op": "spawn", "id": "g1", "monster": "地精", "name": "报信地精"},
            {"op": "start_combat", "actors": ["hero", "g1"], "positions": {"hero": [0, 0, 0], "g1": [5, 2, 0]}},
        ])
        s["combat"]["index"] = s["combat"]["order"].index("hero")

        # 1) Out-of-range diagonal distance (sqrt(29) = 5.3851648...) formats cleanly & tells Planner how to close in
        with self.assertRaises(ValueError) as err:
            rules.apply(s, [{"op": "attack", "actor": "hero", "target": "g1", "weapon": "长棍"}])
        msg = str(err.exception)
        self.assertIn("5.4尺外", msg)
        self.assertNotIn("5.3851648", msg)
        self.assertIn("toward='g1'", msg)

        # 2) move(toward='g1', reach=5) followed by attack lands within exact 5 ft reach with clean movement receipt
        s["combat"]["positions"]["g1"] = [20, 6, 0]
        out = rules.apply(s, [
            {"op": "move", "actor": "hero", "toward": "g1", "reach": 5},
            {"op": "attack", "actor": "hero", "target": "g1", "weapon": "长棍"},
        ])
        self.assertTrue(any("攻击报信地精" in line for line in out), out)
        self.assertFalse(any(".0尺" in line for line in out), out)

    def test_semantic_end_turn_and_spent_action_fallback(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·斯托姆")
        s["scene_location"] = "林线内"
        rules.apply(s, [
            {"op": "spawn", "id": "g1", "monster": "地精", "name": "来袭地精甲"},
            {"op": "start_combat", "actors": ["hero", "g1"], "positions": {"hero": [0, 0, 0], "g1": [20, 0, 0]}},
        ])
        s["combat"]["index"] = s["combat"]["order"].index("hero")
        s["combat"]["budgets"]["hero"]["action"] = 0
        w = director.fresh_world()

        # 1) Fast path accepts Round 4 phrases ("就这样，该他们了", "我这边完事了，轮到他们")
        for phrase in ("就这样，该他们了", "我这边完事了，轮到他们"):
            res = local_actions.natural_end_turn(phrase, s, w)
            self.assertIsNotNone(res, phrase)
            self.assertEqual(res["plan"]["ops"], [{"op": "turn"}])

        # 2) Semantic retrieval mode="结束回合" works for arbitrary unseen phrasings
        with patch("dm.retrieval.lookup_hints", return_value={"mode": "结束回合", "searches": [], "recall": "", "claims": []}):
            _, meta, _, _ = retrieval.look_up("我先歇着不管别的，看对面怎么动", [], s, w)
        self.assertEqual(meta["mode"], "结束回合")

        # 3) Pure turn op skips citation requirement; exhausted retries on spent-action turn return friendly confirmation instead of 502
        ctx = {"输入": "我先歇着不管别的", "当前地点": "林线内", "权威角色与战局": s, "资料摘录": [], "世界档案": [], "近期对话": [], "先查书": True}
        with patch("dm.planning.plan_ops", return_value={"ops": [{"op": "turn"}]}):
            plan, after, _, _ = action_plans.apply_plan(ctx, s, [])
        self.assertEqual(plan["ops"], [{"op": "turn"}])
        self.assertEqual(after["combat"]["order"][after["combat"]["index"]], "g1")

        with patch("dm.planning.plan_ops", return_value={"ops": [{"op": "monster_action", "actor": "hero", "name": "不存在"}]}):
            fallback_plan, _, _, _ = action_plans.apply_plan(ctx, s, [])
        self.assertIn("结束自己的回合", fallback_plan.get("unrolled", ""))
        self.assertEqual(fallback_plan.get("reply_options"), ["结束回合", "先看看局势"])

    def test_unprepared_spell_precheck_before_targeting_or_502(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·斯托姆",
             spells=["光亮术", "冷冻射线", "燃烧之手", "魅惑人类", "羽落术", "法师护甲", "魔法飞弹", "睡眠术"],
             prepared=["燃烧之手", "魅惑人类", "羽落术", "法师护甲"])
        s["scene_location"] = "林线内"

        # 1) empty_cast immediately catches unprepared spell without calling LLM targeting prompt
        ctx = {"输入": "我放睡眠术让他们睡着", "当前地点": "林线内", "权威角色与战局": s, "世界档案": []}
        with patch("llm.deepseek.ask", side_effect=AssertionError("should not ask targeting for unprepared spell")):
            refusal = spell_case.empty_cast(ctx, s)
        self.assertIsNotNone(refusal)
        self.assertIn("今天还没准备", refusal["unrolled"])
        self.assertIn("燃烧之手", refusal["unrolled"])
        self.assertIn("冷冻射线", refusal["unrolled"])

        # 2) Direct cast attempt in apply_plan returns friendly unrolled reply instead of 502
        rules.apply(s, [
            {"op": "spawn", "id": "g1", "monster": "地精", "name": "来袭地精甲"},
            {"op": "start_combat", "actors": ["hero", "g1"], "positions": {"hero": [0, 0, 0], "g1": [20, 0, 0]}},
        ])
        s["combat"]["index"] = s["combat"]["order"].index("hero")
        sleep_ref = library.read("phb:r276-1177")
        cast_ctx = {"输入": "罩住断枝灌木旁那一只", "当前地点": "林线内", "权威角色与战局": s,
                    "资料摘录": [sleep_ref], "世界档案": [], "近期对话": [], "先查书": False}
        with patch("dm.planning.plan_ops", return_value={"ops": [{"op": "cast", "actor": "hero", "spell": "睡眠术", "center": "g1"}]}):
            plan, _, _, _ = action_plans.apply_plan(cast_ctx, s, [sleep_ref])
        self.assertIn("今天还没准备", plan.get("unrolled", ""))

    def test_stable_unconscious_recovery_time_skip_and_reply_options(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"AIDM_SAVE": str(Path(folder) / "stable.sqlite3")}):
            campaign.init()
            with campaign.connection() as db:
                st, w = campaign.game(db)
                make(st, "法师", name="艾德温·斯托姆")
                st["scene_location"] = w["location"] = "南道丘陵 · 林线内 · 粗橡树后"
                st["minutes"] = w["elapsed"] = 517.61
                w["story"] = [{"route": "主线", "location": w["location"], "id": "t", "cause": "遇袭"}]
                hero = st["party"]["hero"]
                hero.update(hp=0, status="stable", wakes_at=565.6, conditions=["倒地"])
                db.execute("UPDATE game SET state=?,world=?", (campaign.dump(st), campaign.dump(w)))

            # 1) Listening while stable keeps unconsciousness and surfaces one-click wake option
            listen_draft = {"observations": "风穿过树冠，林子深处已听不见脚步声。", "location": "南道丘陵 · 林线内 · 粗橡树后", "minutes": 2, "memories": []}
            with (
                patch("dm.retrieval.look_up", return_value=([], {"mode": "交谈", "topic": "", "route_hint": "沿用", "protocol_intents": [], "operation_choices": []}, [], False)),
                patch("dm.narration.resolve", return_value=dict(listen_draft)),
            ):
                snap_listen = campaign.run(str(uuid.uuid4()), "留意周围动静")
            self.assertEqual(snap_listen["messages"][-1].get("reply_options"), ["静躺等待苏醒", "留意周围动静"])
            self.assertEqual(snap_listen["party"]["hero"]["status"], "stable")

            # 2) Choosing "静躺等待苏醒" (or "我不动了，就这么熬着等") advances clock to wakes_at -> 1 HP alive!
            wake_draft = {"observations": "不知过了多久，你在阵阵钝痛中睁开眼睛，林间日影已偏西。", "location": "南道丘陵 · 林线内 · 粗橡树后", "minutes": 46, "memories": []}
            with patch("dm.narration.resolve", return_value=dict(wake_draft)):
                snap_wake = campaign.run(str(uuid.uuid4()), "静躺等待苏醒")
            self.assertEqual((snap_wake["party"]["hero"]["status"], snap_wake["party"]["hero"]["hp"]), ("alive", 1))
            self.assertGreaterEqual(snap_wake["minutes"], 565.6)
            self.assertIsNone(snap_wake["messages"][-1].get("reply_options"))

    def test_plain_receipts_format_and_preserve_rolls_raw(self):
        raw = [
            "报信地精加入场景。",
            "艾德温·斯托姆 先攻：[19] +2 = 21",
            "艾德温·斯托姆施放冷冻射线（戏法）。 PHB 第271页。",
            "冷冻射线：d20 [19] +5 = 24，命中目标",
            "冷冻射线：1d8 [5] = 5",
            "来袭地精乙移动20.0尺。",
            "来袭地精乙以短弓攻击艾德温·斯托姆：d20 [18] +4 = 22，目标 12，成功",
            "短弓：1d6+2 [5] = 7",
            "艾德温·斯托姆 受到 7 点伤害，剩余 HP 1。",
            "艾德温·斯托姆 死亡豁免：d20 [17] +0 = 17，目标 10，成功。累计成功 1 次，失败 0 次。",
        ]
        msg = plain_receipts.format_message({"role": "assistant", "text": "ok", "rolls": raw})
        formatted = msg["rolls"]
        self.assertEqual(msg["rolls_raw"], raw)
        self.assertEqual(len(formatted), len(raw))
        self.assertEqual(formatted[1], "艾德温·斯托姆（出手顺序判定）：21")
        self.assertIn("冷冻射线（命中判定）：投出 24，命中目标", formatted[3])
        self.assertIn("冷冻射线（伤害判定）：造成 5 点伤害", formatted[4])
        self.assertEqual(formatted[5], "来袭地精乙移动 20 尺。")
        self.assertIn("短弓（命中判定）：投出 22，命中艾德温·斯托姆", formatted[6])
        self.assertNotIn("需 12", formatted[6])
        self.assertIn("短弓（伤害判定）：造成 7 点伤害", formatted[7])
        self.assertEqual(formatted[8], "艾德温·斯托姆 受到 7 点伤害，剩余生命 1。")
        self.assertIn("艾德温·斯托姆（生死判定）：投出 17（需 10），撑住（成功 1/3，恶化 0/3）", formatted[9])
        for line in formatted:
            for jargon in ("d20 [", "1d6+2", "1d8", "目标 12", "需 12", "目标 10", "剩余 HP", "20.0尺", "PHB 第271页"):
                self.assertNotIn(jargon, line, formatted)

        # Live attack rolls from checks.d20 never expose target AC in text (any attacker vs any target)
        s = rules.initial()
        make(s, "法师", name="艾德温·斯托姆")
        rules.apply(s, [
            {"op": "spawn", "id": "g1", "monster": "地精", "name": "报信地精"},
            {"op": "start_combat", "actors": ["hero", "g1"], "positions": {"hero": [0, 0, 0], "g1": [20, 0, 0]}},
        ])
        s["combat"]["index"] = s["combat"]["order"].index("g1")
        atk_out = rules.apply(s, [{"op": "attack", "actor": "g1", "target": "hero", "weapon": "短弓"}])
        self.assertFalse(any("目标 " in line for line in atk_out), atk_out)
        self.assertTrue(any("命中目标" in line or "未命中目标" in line for line in atk_out), atk_out)

    def test_travel_milestone_conciseness_zero_mile_and_obvious_tracking(self):
        s = rules.initial()
        make(s, "法师", name="艾德温·斯托姆")
        sources = [library.read(sid) for sid in (rules_travel.PACE, rules_travel.MARCH, rules_travel.TRACK)]
        # 1) Multi-segment origin collapses to primary settlement when en-route (2 layers, never 4)
        out1 = []
        rules_travel.apply(s, {"op": "travel", "pace": "快速", "hours": 8, "destination": "凡达林"}, out1, sources,
                           ctx={"origin": "无冬城 · 东门外大道 · 货车旁", "request": "快速赶路8小时"})
        self.assertEqual(s["travel"]["hero_last"]["location"], "无冬城 · 往凡达林 32里处")
        self.assertEqual(s["travel"]["hero_last"]["location"].count("·"), 1)

        # 2) Subsequent walk after 8h without forced march omits "行走0里，经过0分钟" AND soft-ground 2-clue tracking avoids "目标 0"
        out2 = []
        rules_travel.apply(s, {"op": "travel", "pace": "慢速", "minutes": 10, "destination": "林线内",
                               "tracking": {"actor": "hero", "surface": "软基地面", "days_old": 0, "clues": ["车辙", "碎木片"]}},
                           out2, sources, ctx={"origin": "南道丘陵 · 路边", "request": "顺着草丛往林子里走"})
        self.assertFalse(any("行走0里" in line or "目标 0" in line for line in out2), out2)
        self.assertTrue(any("痕迹清晰" in line for line in out2), out2)
        self.assertTrue(any("今日正常行军已满八小时" in line for line in out2), out2)
