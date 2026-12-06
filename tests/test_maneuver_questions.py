import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from dm import handbook_service as handbook
from books import library
from dm import maneuver_questions
from engine import rules as r
from engine.rules_paths import MANEUVERS
from tests.test_maneuvers import battle
from tests.test_rules import make


class ManeuverQuestions(unittest.TestCase):
    def test_all_choices_and_each_named_paragraph_map_to_physical_page(self):
        for n in MANEUVERS:
            with self.subTest(name=n):
                reply,refs=handbook.local_facts(f"有哪些战技可以选，{n}是什么意思？",r.initial())
                self.assertTrue(all(m in reply for m in MANEUVERS))
                printed=next(c for c in refs if c["id"]=="phb:p74")["quote"]
                self.assertTrue(printed.startswith(n+" "))
                self.assertIn(printed,library.read("phb:p74")["text"])
                self.assertIn("".join(printed.splitlines()),reply)
                self.assertEqual({c["id"] for c in refs},{"phb:p74",r.precision.CLASS_SOURCE,r.precision.FEAT_SOURCE})
        txt,_=handbook.local_facts("格挡是什么意思？",r.initial())
        self.assertIn("敏捷调整值",txt);self.assertNotIn("需使用反应",txt)
        all_rules,_=handbook.local_facts("请解释全部战技各自的效果。",r.initial())
        self.assertEqual(all_rules.count("《玩家手册》第 74 页　"),16)

    def test_character_ownership_counts_unlearned_and_distinct_dice_pools(self):
        s=battle("精准攻击",dual=True,second="灵巧步法")
        make(s,"战士","companion",name="晚杉",race="变体人类",feat="战技专家",feat_choices={"maneuvers":["格挡","横扫攻击"]})
        s["party"]["hero"]["resources"][r.precision.CLASS_POOL]["remaining"]=3
        s["party"]["hero"]["resources"][r.precision.FEAT_POOL]["remaining"]=0
        msg,_=handbook.local_facts("告诉我同伴学了哪些战技，卓越骰还剩多少？",s)
        self.assertIn("晚杉已学 2 项",msg);self.assertIn("格挡、横扫攻击",msg);self.assertNotIn("职业卓越骰",msg)
        msg,_=handbook.local_facts("我和同伴学了哪些战技，卓越骰各还剩多少？",s)
        self.assertIn("hero已学 5 项",msg);self.assertIn("晚杉已学 2 项",msg)
        self.assertIn("职业卓越骰剩余 3 / 4 枚",msg);self.assertIn("专长卓越骰剩余 0 / 1 枚",msg)
        msg,_=handbook.local_facts("有哪些战技可以选，格挡是什么意思？",s)
        self.assertIn("还有 11 项未登记为hero已学",msg)
        msg,_=handbook.local_facts("我有哪些战技？",s)
        self.assertNotIn("共有 16 种",msg)

    def test_in_world_recruitment_commitments_and_non_maneuver_common_words_follow_dm(self):
        s=r.initial()
        for request in ("我向酒保打听，附近能招募到会格挡的战士吗？",
                        "招募的那位战士正鼓舞村民，这是什么意思？",
                        "先解释推撞攻击的规则，然后我用长剑攻击门口的地精。",
                        "我想招募同伴，同伴有哪些战技可以选？",
                        "我选择战技专家，帮我选精准攻击和恐吓攻击。",
                        "下一次近战命中时先告诉我伤害，再决定是否格挡。"):
            with self.subTest(request=request):self.assertIsNone(maneuver_questions.answer(request,s))

    def test_public_chat_answers_before_character_and_in_initiative_without_changing_either(self):
        q="有哪些战技可以选，格挡是什么意思？"
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"AIDM_SAVE":str(Path(tmp)/"training.sqlite3")}),patch("dm.deepseek.ask",side_effect=AssertionError("明确规则咨询应查本地书")):
            campaign.init()
            def ask(msg):
                aid=str(uuid.uuid4());out=campaign.run(aid,msg)
                with campaign.connection() as db:
                    self.assertEqual(campaign.call_totals(db,aid)["calls"],0)
                    game,_=campaign.game(db)
                return out["messages"][-1],game
            answer,empty=ask(q)
            self.assertFalse(empty["party"]);self.assertTrue(all(m in answer["text"] for m in MANEUVERS))
            s=battle("格挡",dual=True)
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(s),))
            original=copy.deepcopy(s)
            answer,after=ask(q)
            self.assertIn("职业卓越骰剩余 4 / 4",answer["text"])
            self.assertTrue(any(m["id"]=="phb:p74" for m in answer["evidence"]))
            self.assertEqual(after["party"],original["party"]);self.assertEqual(after["combat"],original["combat"])
            card,after=ask("我已经学了哪些战技，卓越骰还剩多少？")
            self.assertIn("专长卓越骰剩余 1 / 1",card["text"]);self.assertEqual(after["rolls"],original["rolls"])
