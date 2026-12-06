import json
import unittest
from unittest.mock import patch

from engine import rules
from tests.test_progressions import career


class RelentlessRage(unittest.TestCase):
    def injured(self, level=11, raging=True):
        state = career("野蛮人", "狂战士道途", level)
        if raging:
            rules.apply(state, [{"op": "feature", "name": "狂暴"}])
        state["party"]["hero"]["hp"] = 1
        return state

    def hit(self, state, dice="1d4"):
        source = {"id": "encounter", "kind": "campaign", "title": "落石"}
        op = {"op": "ruling", "source": source["id"], "kind": "damage",
              "reason": "落石", "dice": dice, "damage_type": "力场"}
        with patch("secrets.randbelow", return_value=0):
            rules.apply(state, [op], [source])

    def test_consecutive_attempts_across_reopen(self):
        state = self.injured()
        for dc, die, hp in [(10, 19, 1), (15, 0, 0)]:
            self.hit(state)
            self.assertEqual(state["relentless_pending"]["question"]["dc"], dc)
            state = json.loads(json.dumps(state))
            with patch("secrets.randbelow", return_value=die) as roller:
                rules.primal.checkpoint("使用坚韧狂暴", state, {})
            self.assertEqual(roller.call_count, 1)
            card = state["party"]["hero"]
            self.assertEqual((card["hp"], card["relentless_dc"]), (hp, dc + 5))
        self.assertEqual(card["status"], "dying")

    def test_decline(self):
        state = self.injured()
        self.hit(state)
        rules.primal.checkpoint("放弃坚韧狂暴", state, {})
        card = state["party"]["hero"]
        self.assertEqual((card["hp"], card["status"], card.get("relentless_dc", 10)), (0, "dying", 10))

    def test_eligibility_and_massive_damage(self):
        for level, raging, massive in [(10, True, False), (11, False, False), (11, True, True)]:
            with self.subTest(level=level, raging=raging, massive=massive):
                state = self.injured(level, raging)
                card = state["party"]["hero"]
                if massive:
                    rules.harm(state, "hero", card["hp"] + card["max_hp"], [], damage_type="力场")
                else:
                    self.hit(state)
                self.assertNotIn("relentless_pending", state)
                self.assertEqual(state["party"]["hero"]["status"], "dead" if massive else "dying")

    def test_completed_rest_resets_dc(self):
        for kind in ("short", "long"):
            state = self.injured()
            state["party"]["hero"]["relentless_dc"] = 20
            rules.apply(state, [{"op": "rest", "kind": kind}])
            self.assertEqual(state["party"]["hero"].get("relentless_dc", 10), 10)

    def test_rule_lookup_uses_book_and_current_dc(self):
        from books import library
        state = self.injured()
        state["party"]["hero"]["relentless_dc"] = 15
        reply = rules.primal.checkpoint("我的坚韧狂暴怎么用？", state, {})
        ref = reply["evidence"][0]
        self.assertIn(ref["quote"], library.read("phb:r49-420")["text"])
        self.assertIn("正在狂暴，下次体质豁免 DC 15", reply["fixed_reply"])

    def test_chat_resumes_saved_choice_exactly_once(self):
        import os
        import tempfile
        from pathlib import Path
        from uuid import uuid4
        from dm import campaign
        from benches.bench_alarm import host

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"AIDM_SAVE": str(Path(folder) / "game.sqlite3")}):
            campaign.init()
            state = self.injured()
            self.hit(state)
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=? WHERE id=1", (campaign.dump(state),))
            with host() as client:
                def send(text, action):
                    return client.post("/api/turn", json={"id": action, "text": text}).raise_for_status().json()["messages"][-1]
                question = send("这是问我吗？", str(uuid4()))
                self.assertIn("DC 10", question["text"])
                self.assertIn("phb:r49-420", [row["id"] for row in question["evidence"]])
                action = str(uuid4())
                with patch("secrets.randbelow", return_value=19):
                    first = send("好", action)
                    retry = send("好", action)
                self.assertEqual(first["text"], retry["text"])
                self.assertEqual(first["stats"]["calls"], 0)
                with campaign.connection() as db:
                    saved, _ = campaign.game(db)
                self.assertNotIn("relentless_pending", saved)
                self.assertEqual(saved["party"]["hero"]["relentless_dc"], 15)
                self.assertEqual(len(saved["rolls"]), len(state["rolls"]) + 2)
