import unittest
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from books import library
from engine import rules
from tests.test_progressions import career
from tests.test_rules import make


class PrimalScores(unittest.TestCase):
    def test_choose_after_total_across_save_without_reroll(self):
        import json
        state=career("野蛮人","狂战士道途",18)
        before=len(state["rolls"])
        strength=state["party"]["hero"]["abilities"]["str"]
        with patch("secrets.randbelow",return_value=0):
            rules.apply(state,[{"op":"check","ability":"str","dc":strength,"reason":"举起闸门"}],
                        user_request="我举起闸门，先看总值再决定是否使用不屈勇武。")
        self.assertEqual(len(state["rolls"]),before)
        raw=state["primal_pending"]["question"]["raw"]
        for answer,total in (("使用不屈勇武",strength),("保留原总值",raw)):
            resumed=json.loads(json.dumps(state))
            with patch("secrets.randbelow",side_effect=AssertionError("不应重掷")):
                rules.primal.checkpoint(answer,resumed,{})
            self.assertNotIn("primal_pending",resumed)
            row=resumed["rolls"][-1]
            self.assertEqual((len(resumed["rolls"]),row["faces"],row["total"],row["success"]),(before+1,[1],total,total>=strength))

    def test_chat_quotes_current_characters_rule_without_advancing(self):
        from uuid import uuid4
        from benches.bench_alarm import host
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"AIDM_SAVE":str(Path(directory)/"chat.sqlite3"),"MODEX_REVIEWER_API_KEY":""}):
            campaign.init()
            state=career("野蛮人","狂战士道途",20)
            make(state,"战士","companion")
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=? WHERE id=1",(campaign.dump(state),))
                before=campaign.game(db)
            with host() as client:
                for q,source,expected in (("我现在能用不屈勇武吗？",rules.primal.MIGHT,"已取得"),
                        ("我的原初斗士有什么作用？",rules.primal.CHAMPION,"已取得"),
                        ("同伴的原初斗士解锁了吗？",rules.primal.CHAMPION,"达到野蛮人 20 级时取得")):
                    reply=client.post("/api/turn",json={"id":str(uuid4()),"text":q}).raise_for_status().json()["messages"][-1]
                    ref=next(e for e in reply["evidence"] if e["id"]==source)
                    self.assertIn(ref["quote"],library.read(source)["text"])
                    self.assertIn(expected,reply["text"])
                    self.assertEqual(reply["stats"]["calls"],0)
                    with campaign.connection() as db:self.assertEqual(campaign.game(db),before)

    def test_twentieth_level_updates_hp_ac_and_survives_reopen(self):
        state=career("野蛮人","狂战士道途",19)
        before=state["party"]["hero"]
        before["hp"]-=5
        before["xp"]=library.xp_thresholds()[19]
        old_stats=dict(before["abilities"])
        maximum=before["max_hp"]
        armor=before["ac"]
        rules.apply(state,[{"op":"level"}])
        card=state["party"]["hero"]
        for k in ("str","con"):
            self.assertEqual(card["abilities"][k],min(24,old_stats[k]+4))
        con=(card["abilities"]["con"]-10)//2
        delta=con-(old_stats["con"]-10)//2
        self.assertEqual(card["max_hp"],maximum+19*delta+7+con)
        self.assertEqual(card["hp"],card["max_hp"]-5)
        self.assertEqual(card["ac"],armor+delta)
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"AIDM_SAVE":str(Path(directory)/"career.sqlite3")}):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=? WHERE id=1",(campaign.dump(state),))
            campaign.init()
            restored=campaign.snapshot()["party"]["hero"]
            self.assertEqual(restored["primal"]["caps"],{"str":24,"con":24})
            self.assertEqual(restored["primal"]["grant"],card["primal_champion"])
            for k in ("abilities","max_hp","hp","ac"):self.assertEqual(restored[k],card[k])

    def test_might_uses_class_level_and_preserves_die(self):
        state=rules.initial()
        c=make(state,"野蛮人")
        c["level"]=18
        for level,allowed in ((17,False),(18,True)):
            c["class_levels"]["野蛮人"]=level
            with patch("engine.checks.dice",return_value=1):
                rules.d20(state,[],"搬石",3,12,actor_key="hero",ability="str")
            row=state["rolls"][-1]
            self.assertEqual(row["faces"],[1])
            self.assertEqual(row["total"],c["abilities"]["str"] if allowed else 4)

    def test_choice_and_save(self):
        state=rules.initial()
        c=make(state,"野蛮人")
        c["class_levels"]["野蛮人"]=18
        rules.primal.checkpoint("以后不用不屈勇武",state,{})
        for save in (None,"str"):
            with patch("engine.checks.dice",return_value=1):
                rules.d20(state,[],"承重",3,12,actor_key="hero",ability="str",save_ability=save)
            self.assertEqual(state["rolls"][-1]["total"],4)
        self.assertEqual(rules.primal.sheet(state,"hero")["primal"]["choice"],"rolled")

    def test_champion_grants_four_up_to_twenty_four(self):
        state=rules.initial()
        c=make(state,"野蛮人")
        c["abilities"].update(str=20,con=16)
        rules.primal.grant_champion(c,[])
        self.assertEqual(c["primal_champion"]["after"],{"str":24,"con":20})
