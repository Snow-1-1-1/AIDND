import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import handbook_service as handbook
from books import library
from dm import page_overview


class PhysicalPageTests(unittest.TestCase):
    def test_original_questions_distinguish_books_and_open_exact_quotes(self):
        for q,page,heading in (("第44页上印了什么？",44,"火之位面"),("第 184 页上印着什么？",184,"伤害危害度与等级")):
            with self.subTest(q=q):
                answer,refs=handbook.answer(q,{"party":{}},[])
                self.assertTrue(handbook.consultation(q))
                self.assertEqual({r["id"] for r in refs},{f"phb:p{page}",f"dmg:p{page}"})
                self.assertIn(f"左下角印着页码 {page}",answer)
                self.assertIn("页脚装饰线",answer);self.assertIn(heading,answer)
                self.assertNotIn("位面深处阳光无法抵达之地被称为",answer)
                for ref in refs:self.assertIn(ref["quote"],library.read(ref["id"])["text"])

    def test_unlisted_footer_figure_and_context(self):
        answer,refs=page_overview.answer("PHB第247页是不是空白页？")
        self.assertEqual([h["id"] for h in refs],["phb:p247"]);self.assertIn("右下角印着页码 247",answer)
        answer,refs=page_overview.answer("第303页上印的是什么？",[{"role":"user","text":"我在看《玩家手册》"}])
        self.assertEqual([h["id"] for h in refs],["phb:i303"]);self.assertIn("存在位面大轮图",answer)
        p=library._files()["phb"];s=p.stat()
        self.assertIsNone(page_overview.footer(str(p),s.st_mtime_ns,s.st_size,303))
        for q in ("第184页的伤害危害度怎么计算？","第44页和第184页上有哪些不同？","我翻开第44页，给守卫施放幻术。"):
            self.assertIsNone(page_overview.request(q))

    def test_fresh_campaign_uses_page_sources_and_keeps_world_unchanged(self):
        with TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"world.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError("此处应读本地页图及原文")):
            campaign.init()
            with campaign.connection() as db:state=campaign.game(db)
            tid=str(uuid4());turn=campaign.run(tid,"第 184 页上印着什么？")
            msg=turn["messages"][-1]
            self.assertIn("伤害危害度与等级",msg["text"]);self.assertEqual(msg["stats"]["calls"],0)
            self.assertEqual(campaign.run(tid,"第 184 页上印着什么？"),turn)
            with campaign.connection() as db:self.assertEqual(campaign.game(db),state)

    def test_named_markdown_book_pages_do_not_return_a_different_book(self):
        from app import find_references,get_reference
        from fastapi import HTTPException
        for q,kind in (("凡戴尔的失落矿坑 第8页","campaign"),("打开《当前战役书》第8页原文","campaign"),
                       ("怪物手册（2014）第八章 第8页","monster"),("只看 Monster Manual p.8 原文","monster")):
            with self.subTest(q=q):
                self.assertEqual(page_overview.markdown_page(q,standalone=False),(8,kind))
                self.assertEqual(find_references(q),[])
        for ref in ("campaign:L214","campaign:L214:1","campaign:L3152","campaign:p8"):
            with self.assertRaises(HTTPException) as denied:get_reference(ref)
            self.assertEqual(denied.exception.status_code,404)
        self.assertEqual(get_reference("monster:L11413")["kind"],"monster")
        for book in ("phb","dmg"):
            self.assertIn(book+":p8",[row["id"] for row in find_references(book+" 第8页")])
        self.assertTrue(any(row["id"].startswith("monster:") for row in find_references("怪物手册 地精")))

    def test_named_markdown_page_chat_preserves_witnesses_and_can_continue_reading(self):
        with TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"gap.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError):
            campaign.init()
            with campaign.connection() as db:
                state,world=campaign.game(db)
                world["memories"].append({"kind":"event","topic":"营地的马铃","text":"我听见马铃响了两声。","epoch":0,
                                          "source":"本次亲历 · 营地","time":0,"visible":True})
                db.execute("UPDATE game SET world=?",(campaign.dump(world),))
            for q,detail in (("凡戴尔的失落矿坑 第8页","冒险记录"),("打开怪物手册第8页原文","输入怪物名称")):
                msg=campaign.run(str(uuid4()),q)["messages"][-1]
                self.assertIn("PDF 第 8 页",msg["text"]);self.assertIn(detail,msg["text"])
                self.assertFalse(msg.get("evidence"));self.assertEqual(msg["stats"]["calls"],0)
            self.assertTrue(any("马铃响了两声" in e for e in campaign.snapshot()["journal"]))
            with campaign.connection() as db:self.assertEqual(campaign.game(db),(state,world))
        for topic in ("玩家在这场战役遇见过哪些人？","我在旧书第8页看见过什么？","我打开战役书第8页，接着去找铁匠。"):
            self.assertIsNone(page_overview.markdown_notice(topic))
        followup=page_overview.answer("第8页上写了什么？",[{"role":"user","text":"我正在看《怪物手册》"}])
        self.assertIn("按标题、行号",followup[0]);self.assertEqual(followup[1],[])


if __name__=="__main__":unittest.main()
