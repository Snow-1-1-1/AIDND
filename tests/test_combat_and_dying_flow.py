import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import uuid

from books import handbook, library
from dm import action_plans, campaign, director, local_actions, narration, retrieval
from engine import plan_contracts, rules
from tests.test_rules import make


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
            self.assertTrue(any("死亡豁免" in r for r in msg1["rolls"]), msg1["rolls"])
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
            self.assertTrue(any("自然 20" in r and "恢复 1 点" in r for r in msg2["rolls"]), msg2["rolls"])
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
