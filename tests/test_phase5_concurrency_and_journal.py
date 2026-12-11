"""Phase 5 tests: structured people/journal extraction and per-save write concurrency."""
from concurrent.futures import Future
import threading
import time
import unittest
from unittest.mock import patch

from dm import narration_review, table_service
from view import player_journal


class Phase5JournalAndConcurrencyTests(unittest.TestCase):
    def test_sync_structured_people_populates_entourage_and_custody_only_when_onscreen(self):
        world = {"location": "凡达林南道", "elapsed": 120, "epoch": 0, "memories": [], "people": {}}
        state = {
            "minutes": 120,
            "party": {"hero": {"id": "h1", "name": "莉拉"}},
            "entourage": [
                {"name": "阿尔文", "role": "车夫", "location": "凡达林南道", "status": "following"},
                {"name": "幕后黑手", "role": "隐藏人物", "location": "凡达林南道", "status": "waiting"},
            ],
            "pending_transfers": [
                {
                    "id": "tx1", "actor": "hero", "direction": "receive",
                    "counterparty": "艾尔玛·巴森", "item": "金币", "quantity": 50,
                    "location": "凡达林南道", "reason": "借款赎人", "expires": 999,
                }
            ],
            "escrow": [],
            "social_contacts": {},
        }
        draft = {
            "observations": "阿尔文勒住牛缰，艾尔玛·巴森把钱袋摆上车辕，约定明早结清。",
            "location": "凡达林南道",
            "minutes": 5,
            "canonical_scene": True,
            "memories": [
                {"kind": "event", "topic": "清点钱袋", "text": "钱袋里是十五枚金币。", "witness": "钱袋里是十五枚金币。", "source": "现场", "audience": "hero"},
                {"kind": "event", "topic": "借款约定", "text": "艾尔玛·巴森把钱袋摆上车辕，约定明早结清。", "witness": "艾尔玛·巴森把钱袋摆上车辕，约定明早结清。", "source": "现场", "audience": "hero"},
            ],
        }
        # Notice the first memory is a low-signal purse echo and should be dropped,
        # while the second memory and on-screen entourage/counterparty are recorded.
        draft["observations"] += "\n\n钱袋里是十五枚金币。"
        narration_review.remember(world, draft, 5, "turn-1", state=state)

        self.assertIn("阿尔文", world["people"])
        self.assertIn("艾尔玛·巴森", world["people"])
        self.assertNotIn("幕后黑手", world["people"])
        self.assertNotIn("莉拉", world["people"])

        visible_texts = [m["text"] for m in world["memories"] if m.get("visible")]
        self.assertNotIn("钱袋里是十五枚金币。", visible_texts)
        self.assertIn("艾尔玛·巴森把钱袋摆上车辕，约定明早结清。", visible_texts)

        chat = [{"role": "assistant", "action_id": "turn-1", "scene_place": "凡达林南道", "text": draft["observations"]}]
        notes = player_journal.notebook(world, chat)
        mentioned = {p for n in notes for p in n["people"]}
        self.assertIn("阿尔文", mentioned)
        self.assertIn("艾尔玛·巴森", mentioned)
        self.assertNotIn("幕后黑手", mentioned)

    def test_different_saves_write_concurrently_while_same_save_serializes_and_reads_never_block(self):
        barrier = threading.Barrier(2, timeout=3.0)
        same_active = 0
        same_max = 0
        same_lock = threading.Lock()
        write_entered = threading.Event()
        release_write = threading.Event()

        class FakePool:
            def __init__(self, max_workers, initializer=None, initargs=()):
                self.max_workers = max_workers

            def submit(self, fn, table, op, args):
                fut = Future()
                mode = args[0] if args else ""
                if mode == "concurrent_two_tables":
                    barrier.wait()
                    fut.set_result({"table": table["id"], "ok": True})
                elif mode == "serialize_same_table":
                    nonlocal same_active, same_max
                    with same_lock:
                        same_active += 1
                        same_max = max(same_max, same_active)
                    time.sleep(0.05)
                    with same_lock:
                        same_active -= 1
                    fut.set_result({"table": table["id"], "ok": True})
                elif mode == "hold_write":
                    write_entered.set()
                    release_write.wait(timeout=3.0)
                    fut.set_result({"table": table["id"], "op": op})
                else:
                    fut.set_result({"table": table["id"], "op": op})
                return fut

            def shutdown(self):
                pass

        table_service.shutdown()
        lookup_map = {
            "t1": {"id": "t1", "campaign_id": "lost_mine"},
            "t2": {"id": "t2", "campaign_id": "lost_mine"},
        }
        with patch.object(table_service, "lookup", side_effect=lambda sid: lookup_map[sid]), \
                patch.object(table_service, "ProcessPoolExecutor", side_effect=FakePool):
            # 1) Two different tables of the same campaign execute writes concurrently (barrier succeeds!)
            results = []
            threads = [
                threading.Thread(target=lambda sid=sid: results.append(table_service.call(sid, "turn", "concurrent_two_tables")))
                for sid in ("t1", "t2")
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=4.0)
            self.assertEqual(len(results), 2)

            # 2) Two writes to the SAME table serialize strictly (max active == 1)
            threads2 = [
                threading.Thread(target=lambda: table_service.call("t1", "turn", "serialize_same_table"))
                for _ in range(2)
            ]
            for t in threads2:
                t.start()
            for t in threads2:
                t.join(timeout=4.0)
            self.assertEqual(same_max, 1)

            # 3) A read op (snapshot) for t1 completes immediately while t1 holds its write lock
            writer = threading.Thread(target=lambda: table_service.call("t1", "turn", "hold_write"))
            writer.start()
            self.assertTrue(write_entered.wait(timeout=2.0))
            read_res = table_service.call("t1", "snapshot")
            self.assertEqual(read_res, {"table": "t1", "op": "snapshot"})
            release_write.set()
            writer.join(timeout=2.0)

            table_service.shutdown()

    def test_nested_when_dict_raises_clear_value_error_not_unhashable_type_error(self):
        from engine import checks, transactions
        state = checks.initial()
        transactions.apply(state, [{"op": "create", "name": "艾德", "race": "人类", "class": "战士", "background": "士兵"}])
        bad_op = {"op": "check", "actor": "hero", "ability": "str", "dc": 12, "when": {"success": [], "failure": []}}
        with self.assertRaises(ValueError) as ctx:
            transactions.apply(state, [bad_op])
        self.assertIn("when 只能填字符串", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
