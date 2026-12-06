import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from dm import director
from books import library
from engine import rules
from engine import rules_downtime as work


class ParallelTrainingTests(unittest.TestCase):
    request = "今天我和同伴同时跟兹拉学八小时地精语，各自缴费。"

    def setUp(self):
        self.state = rules.initial()
        for role, name in [("hero", "阿穗"), ("companion", "朱松")]:
            rules.apply(self.state, [{"op": "create", "actor": role, "name": name,
                        "class": "战士", "race": "人类", "background": "士兵"}])
        self.place = "河湾镇"
        self.ctx = {"origin": self.place, "downtime_epoch": 0}
        self.refs = [library.read(i) for i in (work.DAY, work.TRAIN, work.LANG)]
        self.ops = [{"op": "downtime", "mode": "train", "subject": "地精语", "teacher": "兹拉", "actor": k}
                    for k in ("hero", "companion")]

    def offer(self, plural=True):
        witness = "兹拉说：“我愿意教你们地精语，每人每天一金币。”" if plural else "兹拉说：“我愿意教你地精语，每天一金币。”"
        work.record_offers(self.state, {"observations": witness, "location": self.place, "work_offers": [
            {"kind": "teacher", "subject": "地精语", "name": "兹拉", "witness": witness}]}, {"当前主角视角编号": 0})

    def apply(self, ops=None, request=None):
        text = request or self.request
        plan = {"ops": self.ops if ops is None else ops}
        campaign.reconcile_action_time(plan, text)
        return rules.apply(self.state, plan["ops"], self.refs, user_request=text, travel_context=self.ctx)

    def test_parallel_charges_separate_purses_and_advances_world_effects_once(self):
        self.offer()
        before = {k: c["inventory"]["金币"] for k, c in self.state["party"].items()}
        with patch("engine.initiative.clock", wraps=rules.clock) as tick:
            out = self.apply()
        self.assertEqual([call.args[1] for call in tick.call_args_list], [480])
        self.assertEqual((self.state["minutes"], len(out)), (480, 2))
        for k, c in self.state["party"].items():
            self.assertEqual(c["inventory"]["金币"], before[k]-1)
            self.assertEqual((c["downtime"]["training"]["地精语"]["days"],
                             c["downtime"]["training"]["地精语"]["fees_cp"]), (1, 100))

    def test_schedule_mismatch_including_existing_calendar_is_atomic(self):
        self.offer()
        original = copy.deepcopy(self.state)
        for ops, req in [(self.ops[:1], self.request), ([self.ops[0], {**self.ops[1], "hours": 4}],
                                                        "我和同伴同时开始，我学八小时，同伴学四小时。"),
                         (self.ops, "我想安排两个人上课。")]:
            with self.subTest(request=req), self.assertRaises(ValueError):
                self.apply(ops, req)
            self.assertEqual(self.state, original)
        self.apply([self.ops[0]], "今天我自己跟兹拉学地精语八小时。")
        partial = copy.deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.apply(request="我和同伴一起跟兹拉学习地精语八小时。")
        self.assertEqual(self.state, partial)

    def test_single_student_permission_and_funding_cannot_be_borrowed(self):
        self.offer(plural=False)
        first = copy.deepcopy(self.state)
        with self.assertRaisesRegex(ValueError, "导师"):
            self.apply()
        self.assertEqual(self.state, first)
        self.offer()
        self.state["party"]["companion"]["inventory"] = {}
        poor = copy.deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.state, poor)

    def test_sqlite_retry_keeps_one_session_and_both_progress_records(self):
        self.offer()
        world = {**director.fresh_world(), "location": self.place}
        evidence = {"id": work.TRAIN, "quote": "首先，你必须找到愿意教你的导师。"}
        plan = {"ops": self.ops, "evidence": [evidence]}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, AIDM_SAVE=str(Path(tmp)/"study.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("update game set state=?,world=? where id=1",
                           (campaign.dump(self.state), campaign.dump(world)))
            with patch("dm.retrieval.look_up", return_value=(self.refs, {"mode": "行动"}, [], False)), patch("dm.planning.plan_ops", return_value=plan), patch("dm.deepseek.ask", side_effect=AssertionError):
                key = str(uuid.uuid4())
                result = campaign.run(key, self.request)
                self.assertEqual(campaign.run(key, self.request), result)
                self.assertEqual(campaign.snapshot(), result)
            self.assertEqual(result["minutes"], 480)
            for card in result["party"].values():
                self.assertIn("1/250", card["downtime_projects"][0]["detail"])

    def start_ration_day(self):
        rules.apply(self.state, [{"op": "provisions", "mode": "begin", "actor": "companion", "hot": False}],
                    self.refs, travel_context=self.ctx)
        rules.conditions.change_fatigue(self.state, "companion", 4, [])
        self.offer()

    def test_dehydration_during_shared_lesson_only_counts_real_work(self):
        self.start_ration_day()
        rules.clock(self.state, 1380)
        with patch("engine.initiative.clock", wraps=rules.clock) as tick:
            result = self.apply()
        self.assertEqual([event.args[1] for event in tick.call_args_list], [60])
        self.assertEqual(self.state["minutes"], 1440)
        for card in self.state["party"].values():
            self.assertEqual(card["downtime"]["calendar"]["minutes"]["学：地精语"], 60)
            lesson = card["downtime"]["training"]["地精语"]
            self.assertEqual((lesson["days"], lesson["fees_cp"]), (0, 100))
        self.assertEqual(result.count(work.NUTRITION_PAUSE), 1)
        self.assertTrue(any("朱松" in line and "死亡" in line for line in result))
        self.assertEqual(sum("饮食已结算" in line for line in result), 1)
        self.assertEqual(self.state["party"]["companion"]["died_at"], 1440)
        stopped = copy.deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.state, stopped)
        self.apply([{**self.ops[0], "hours": 7}], "我独自继续跟兹拉学习地精语七小时。")
        hero_lesson = self.state["party"]["hero"]["downtime"]["training"]["地精语"]
        self.assertEqual((hero_lesson["days"], hero_lesson["fees_cp"]), (1, 100))
        self.assertEqual(self.state["party"]["companion"], stopped["party"]["companion"])

    def test_dehydration_in_shared_overnight_gap_cancels_tomorrows_fees(self):
        self.start_ration_day()
        two_days = [{**op, "days": 2} for op in self.ops]
        with patch("engine.initiative.clock", wraps=rules.clock) as tick:
            result = self.apply(two_days, "我和同伴同时跟兹拉上课两天，各自支付学费。")
        self.assertEqual([event.args[1] for event in tick.call_args_list], [480, 960])
        self.assertEqual(self.state["minutes"], 1440)
        self.assertEqual(self.state["party"]["companion"]["nutrition"]["next"], 1)
        self.assertEqual(self.state["party"]["companion"]["status"], "dead")
        for card in self.state["party"].values():
            lesson = card["downtime"]["training"]["地精语"]
            self.assertEqual((lesson["days"], lesson["fees_cp"]), (1, 100))
        self.assertEqual(sum("饮食已结算" in line for line in result), 1)
