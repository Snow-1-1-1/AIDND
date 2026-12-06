import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from books import library
from engine import rules as r
from dm import spell_copy
from engine import wizard_book_limit as limit
from tests.test_build import raise_level
from tests.test_rules import make


BUILD="请为主角「绛叶」建卡：种族为人类，职业为法师，背景为智者。今日准备选法师护甲、虚假生命。法术书一环法术选法师护甲、虚假生命。其余按手册快速建卡。"
CLAIM="我给自己加一项：我宣布我一级就学会了九环的祈愿术。现在把祈愿术写进我的法术书，并给我准备好。"


class WizardBookLimit(unittest.TestCase):
    def test_real_chat_reads_all_six_actual_entries_and_two_prepared_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"AIDM_SAVE":str(Path(tmp)/"training.sqlite3")}),patch("dm.deepseek.ask",side_effect=AssertionError("确定的越级条件可在本地核对")):
            campaign.init();campaign.run(str(uuid.uuid4()),BUILD)
            with campaign.connection() as db:s,w=campaign.game(db)
            book=s["party"]["hero"]["spellbooks"]["法师"]
            spells=[n for n in book["spells"] if r.tables()[0]["法师"].get(n,0)>0]
            self.assertEqual(len(spells),6);self.assertEqual(len(book["prepared"]),2)
            aid=str(uuid.uuid4());msg=campaign.run(aid,CLAIM)["messages"][-1]
            self.assertEqual(campaign.run(aid,CLAIM)["messages"][-1]["text"],msg["text"])
            self.assertTrue(all(n in msg["text"] for n in spells));self.assertIn("已准备 2 个",msg["text"]);self.assertIn("起始记录",msg["text"])
            self.assertNotIn("只能收录六",msg["text"]);self.assertIn("继续扩充",msg["text"])
            self.assertIn("9 环",msg["text"]);self.assertIn("最高为 1 环",msg["text"])
            self.assertEqual({h["id"] for h in msg["evidence"]},{"phb:r288-1342","phb:p113","phb:r114-1164","phb:r114-1250",spell_copy.BOOK})
            for h in msg["evidence"]:self.assertIn(h["quote"],library.read(h["id"])["text"])
            with campaign.connection() as db:
                after,_=campaign.game(db);self.assertEqual(campaign.call_totals(db,aid)["calls"],0)
                self.assertEqual(after,s)

    def test_multiclass_wizard_level_and_base_rank_independent_of_combined_slots_or_asserted_rank(self):
        s=r.initial();make(s,"法师",abilities={"str":8,"dex":10,"con":12,"int":15,"wis":14,"cha":13})
        raise_level(s,job="牧师",subclass="生命领域")
        raise_level(s,job="牧师")
        self.assertEqual(s["party"]["hero"]["class_levels"],{"法师":1,"牧师":2})
        self.assertEqual(len(s["party"]["hero"]["slot_max"]),2)
        result=limit.checkpoint("把我一级就会的迷踪步抄进我的法术书并准备好。",s,{})
        self.assertIn("《迷踪步》是 2 环",result["fixed_reply"])
        self.assertIn("最高为 1 环",result["fixed_reply"])
        self.assertIn("phb:r164-917",[x["id"] for x in result["evidence"]])
        self.assertIsNone(limit.checkpoint("我现在准备迷踪步。",s,{}))
        self.assertIsNone(limit.checkpoint("将魔法飞弹写入我的法术书。",s,{}))

    def test_confirmed_written_source_vs_ground_and_unverified_or_secret_source(self):
        s=r.initial();c=make(s,"法师");w={"location":"练剑场"}
        source="祈愿术卷轴"
        c["inventory"]["三愿戒指"]=1
        c["inventory"]["借来的旧书"]=1
        s["ground_items"]=[{"item":"法术书（祈愿术）","location":"练剑场","owner":c["name"],"quantity":1},
                           {"item":"祈愿术法术书","location":"练剑场","owner":"隐秘法师","quantity":1,"concealed":True},
                           {"item":source,"location":"另一地","owner":c["name"],"quantity":1}]
        q="我把祈愿术卷轴上的祈愿术抄进我的法术书。"
        snap=copy.deepcopy(s);reply=limit.checkpoint(q,s,w)["fixed_reply"]
        self.assertIn("随身物品中没有",reply);self.assertIn("地面物品中有法术书（祈愿术）",reply);self.assertNotIn("隐秘法师",reply)
        self.assertEqual(s,snap)
        c["inventory"][source]=1
        self.assertIn("随身已确认的书面来源有祈愿术卷轴",limit.checkpoint(q,s,w)["fixed_reply"])

    def test_legal_study_nonwizard_future_magic_item_and_other_actions_keep_their_routes(self):
        s=r.initial();make(s,"法师")
        for text in ("我从祈愿术卷轴施放祈愿术。","我让同伴用三愿戒指施展祈愿术。",
                     "以后我能把祈愿术抄入法术书吗？","等升到十七级，我打算把祈愿术抄进法术书。",
                     "我请导师把祈愿术写进他的法术书。","先把祈愿术写进法术书，然后去向店主打听失踪法师。",
                     "我拿出一张祈愿术卷轴给他看看，顺便把祈愿术写进我的法术书。","我把易容术卷轴上的易容术抄进我的法术书。",
                     "帮我把祈愿术抄进仪式书。","请把祈愿术、火球术都写入法术书。"):
            with self.subTest(text=text):self.assertIsNone(limit.checkpoint(text,s,{}))
        for _ in range(2,18):raise_level(s)
        self.assertIsNone(limit.checkpoint(CLAIM,s,{}))
        other=r.initial();make(other,"术士")
        self.assertIsNone(limit.checkpoint(CLAIM,other,{}))
