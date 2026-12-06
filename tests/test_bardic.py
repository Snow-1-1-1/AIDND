import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from books import library
from engine import rules
from engine import rules_bardic as bardic
from tests.test_build import raise_level
from tests.test_rules import make


class BardicDieTests(unittest.TestCase):
    def test_superior_inspiration_only_when_rolling_initiative_with_empty_pool(self):
        from tests.test_progressions import career
        from engine import rules
        for level,before,expected in ((19,0,0),(20,0,1),(20,1,1)):
            with self.subTest(level=level,before=before):
                state=career("吟游诗人","逸闻学院",level)
                state["party"]["hero"]["resources"]["诗人激励"]["remaining"]=before
                lines=rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}])
                self.assertEqual(state["party"]["hero"]["resources"]["诗人激励"]["remaining"],expected)
                triggers=[row for row in state["rolls"] if row.get("superior_inspiration_source")=="phb:r54-1060"]
                self.assertEqual(len(triggers),expected-before)
                self.assertEqual(sum("先发激励" in line for line in lines),expected-before)
    def setUp(self):
        self.s=rules.initial();make(self.s,"吟游诗人");make(self.s,"战士","companion")
        self.ref=library.read(bardic.SOURCE)
        self.start={"op":"feature","actor":"hero","name":bardic.NAME,"page":53,"source":bardic.SOURCE,"target":"companion","action":"bonus"}
        self.fx={"op":"effect","actor":"hero","target":"companion","minutes":10,"source":bardic.SOURCE,"name":bardic.NAME,"reason":"授予激励骰"}
        self.check={"op":"check","actor":"companion","ability":"wis","dc":14,"reason":"辨认印记"}

    def grant(self):
        return rules.apply(self.s,[self.start,self.fx],[self.ref])

    def reserve(self,kind,**opts):
        return {"op":"bardic","actor":"companion","mode":"reserve","roll":kind,**opts}

    def test_level_dice_cooldown_and_remaining_pool(self):
        for level in range(1,16):
            if level>1:raise_level(self.s)
            if level not in (1,5,10,15):continue
            die=6+2*sum(level>=n for n in (5,10,15))
            self.grant()
            _,r= bardic.receipt(self.s,"companion")
            self.assertEqual(bardic.die_size(r),die)
            pool=self.s["party"]["hero"]["resources"][bardic.NAME]
            self.assertEqual(pool["rest"],"long" if level<5 else "short")
            rules.apply(self.s,[{"op":"rest","kind":"short"}])
            self.assertFalse(list(bardic.receipts(self.s,"companion")))
            pool=self.s["party"]["hero"]["resources"][bardic.NAME]
            self.assertEqual(pool["remaining"],pool["max"]-int(level<5))

    def test_legacy_recipient_controls_attack_check_save_and_no_other_roll(self):
        for kind in ("attack","save","check"):
            with self.subTest(kind=kind):
                s=copy.deepcopy(self.s)
                s["party"]["companion"]["effects"]=[{"name":"诗人激励(d6)","source":bardic.SOURCE,"until":10}]
                rules.apply(s,[self.reserve(kind)])
                with patch("engine.rules.secrets.randbelow",return_value=3):
                    rules.apply(s,[{**self.check,"actor":"hero"}])
                    if kind=="attack":
                        rules.apply(s,[{"op":"spawn","id":"o","monster":"食人魔"},{"op":"attack","actor":"companion","target":"o","weapon":"徒手"}])
                    else:rules.apply(s,[{**self.check,"save":kind=="save"}])
                    row=next(v for v in reversed(s["rolls"]) if "extra" in v)
                    self.assertIn(("诗人激励 d6",4),row["extra"])
                    self.assertEqual(row["total"],row["faces"][0]+row["modifier"]+4)
                    rules.apply(s,[self.check])
                    self.assertNotIn("诗人激励",str(s["rolls"][-1]["extra"]))
                self.assertFalse(list(bardic.receipts(s,"companion")))

    def test_legacy_binding_spends_archives_and_old_reservation_expires(self):
        self.s["book_bindings"]={"companion/诗人激励":{"subject":"companion","name":bardic.NAME,"consequence":"获得d6",
                                  "source":bardic.SOURCE,"until":10,"start":0}}
        rules.apply(self.s,[self.reserve("save",ability="wis"),self.check])
        self.assertIn("companion/诗人激励",self.s["book_bindings"])
        rules.apply(self.s,[{**self.check,"save":True}])
        self.assertFalse(self.s["book_bindings"])
        self.assertIn("使用",self.s["book_history"][-1]["ended_by"])
        self.grant();rules.apply(self.s,[self.reserve("check"),{"op":"advance","minutes":10}])
        self.grant();rules.apply(self.s,[self.check])
        self.assertTrue(list(bardic.receipts(self.s,"companion")))

    def test_receipt_authenticity_duration_and_nonstacking(self):
        variants=([self.fx],[self.start],[self.start,{**self.fx,"name":"诗人激励 d12"}],
                  [self.start,{**self.fx,"target":"hero"}],[self.start,{**self.fx,"minutes":9}],
                  [{**self.start,"target":"hero"},{**self.fx,"target":"hero"}])
        for ops in variants:
            with self.subTest(ops=ops),self.assertRaises(ValueError):rules.apply(self.s,ops,[self.ref])
        self.grant();before=copy.deepcopy(self.s)
        with self.assertRaises(ValueError):self.grant()
        self.assertEqual(self.s,before)
        with self.assertRaises(ValueError):rules.apply(self.s,[self.reserve("attack")],user_request="我挥剑，不用激励骰。")
        with patch("engine.rules.secrets.randbelow",return_value=14):
            rules.apply(self.s,[self.reserve("check",max_face=10),self.check],user_request="我在这次检定骰面不高于10才用诗人激励骰。")
        self.assertTrue(list(bardic.receipts(self.s,"companion")))

    def test_preview_and_decision_survive_reload_preserve_advantage_and_no_reroll(self):
        self.grant()
        preview={"op":"bardic","mode":"preview","actor":"companion","action_op":{**self.check,"advantage":1}}
        with patch("engine.rules.secrets.randbelow",side_effect=[3,7]):
            message=rules.apply(self.s,[preview],user_request="我想先看骰面再决定是否使用激励骰。")
        self.assertIn("[4, 8]",str(message));self.assertNotIn("成功",str(message));self.assertNotIn("失败",str(message));self.assertNotIn("14",str(message))
        s=json.loads(json.dumps(self.s,ensure_ascii=False))
        with self.assertRaises(ValueError):rules.apply(s,[self.check])
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"bardic","mode":"decide","actor":"hero","use":True}])
        with patch("engine.rules.secrets.randbelow",side_effect=[5]):
            rules.apply(s,[{"op":"bardic","mode":"decide","actor":"companion","use":True}],user_request="使用激励骰")
        self.assertEqual(s["rolls"][-1]["faces"],[4,8])
        self.assertIn(("诗人激励 d6",6),s["rolls"][-1]["extra"])
        self.assertFalse(list(bardic.receipts(s,"companion")));self.assertNotIn("bardic_pending",s)
        with patch("engine.rules.secrets.randbelow",side_effect=AssertionError("不能重投")):
            rules.apply(self.s,[{"op":"bardic","mode":"decide","actor":"companion","use":False}],user_request="保留")
        self.assertTrue(list(bardic.receipts(self.s,"companion")))

    def test_normal_chat_resumes_preview_with_plain_answer_in_temporary_save(self):
        self.grant()
        with patch("engine.rules.secrets.randbelow",return_value=5):
            rules.apply(self.s,[{"op":"bardic","mode":"preview","actor":"companion","action_op":self.check}])
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"trial.sqlite3")):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(self.s),))
            with patch("dm.deepseek.ask",side_effect=AssertionError("掷骰选择不需要模型")),patch("engine.rules.secrets.randbelow",return_value=2):
                prompt=campaign.run(str(uuid4()),"请再告诉我有哪些选择。")["messages"][-1]
                self.assertEqual(prompt["reply_options"],["使用诗人激励骰","保留诗人激励骰"])
                result=campaign.run(str(uuid4()),prompt["reply_options"][0])
            self.assertIn("诗人激励 d6",result["messages"][-1]["text"])
            with campaign.connection() as db:s,_=campaign.game(db)
            self.assertNotIn("bardic_pending",s)
            self.assertEqual(s["rolls"][-1]["faces"],[6])
            self.assertFalse(list(bardic.receipts(s,"companion")))

    def test_player_can_see_own_die_while_secret_threshold_and_outcome_stay_with_dm(self):
        self.grant()
        with patch("engine.rules.secrets.randbelow",return_value=4):
            prompt=rules.apply(self.s,[{"op":"bardic","mode":"preview","actor":"companion","action_op":{**self.check,"hidden":True}}])
            self.assertIn("[5]",str(prompt));self.assertNotIn("14",str(prompt))
            out=rules.apply(self.s,[{"op":"bardic","mode":"decide","actor":"companion","use":True}],user_request="使用激励骰")
        self.assertEqual(out,[])
        self.assertTrue(self.s["rolls"][-1]["hidden"])
        self.assertIn(("诗人激励 d6",5),self.s["rolls"][-1]["extra"])


if __name__=="__main__":
    unittest.main()
