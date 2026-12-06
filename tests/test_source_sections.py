"""Reopen the 54 printed sections, their embedded data and their independent tables."""
from contextlib import closing
import hashlib
import json
import re
import sqlite3
import unittest

from dm import handbook_service as handbook
from books import handbook_titles
from books import library
from books import source_sections as sections


def tight(text):
    return "".join(text.split())


class PrintedSectionTests(unittest.TestCase):
    def test_all_sections_match_independently_selected_printed_lines(self):
        # This digest is derived from the original PDFs' selected physical
        # glyph lines, including separate runs on the same page where needed.
        # See .aidm/rule-section-sources/boundaries.py and the audit report.
        expected = "2b87ff10fd9c5c7d76e6e8c6562dfd4be47aa61cddcc2bdd9953b1adbf7395e7"
        self.assertEqual((len(sections.CUTS),len(sections.TABLES)),(54,6))
        corpus = []
        with closing(sqlite3.connect(library.DB)) as db:
            pages = {(k,n):tight(t) for k,n,t in db.execute("SELECT kind,number,text FROM pages")}
        for sid in sorted(sections.RANGES):
            with self.subTest(sid=sid):
                got=library.read(sid)
                self.assertEqual(got["id"],sid)
                raw = re.split(r"〔PDF p(\d+)〕\n",got["text"])
                self.assertEqual(raw[0],"")
                blocks=[(int(n),tight(t)) for n,t in zip(raw[1::2],raw[2::2])]
                for n,text in blocks:self.assertIn(text,pages[sid[:3],n])
                self.assertEqual((got["start"],got["end"]),(blocks[0][0],blocks[-1][0]))
                corpus.append((sid,blocks))
        digest=hashlib.sha256(json.dumps(corpus,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
        self.assertEqual(digest,expected)

    def test_every_historical_child_id_still_opens_its_exact_source(self):
        with closing(sqlite3.connect(library.DB)) as db:
            for children in sections.CUTS.values():
                for sid in children:
                    with self.subTest(sid=sid):
                        previous=db.execute("SELECT text,start,end FROM records WHERE id=?",(sid,)).fetchone()
                        hit=library.lookup(sid,limit=1)[0]
                        self.assertEqual((hit["text"],hit["start"],hit["end"]),previous)

    def test_separate_table_titles_are_addressable_from_normal_search(self):
        for sid,(owner,_,names) in sections.TABLES.items():
            with self.subTest(sid=sid):
                hit=library.read(sid)
                self.assertEqual(library.read(owner)["table_source"],sid)
                self.assertEqual(hit["parent"],owner)
                self.assertEqual(library.lookup(names[0],sid[:3],1)[0]["id"],sid)
                msg,refs=handbook.original_passages(f"只看{library.LABELS[sid[:3]]}“{names[0]}”的原文。")
                self.assertEqual([r["id"] for r in refs],[sid],msg)
                self.assertIn(refs[0]["quote"],hit["text"])

    def test_prose_and_true_table_are_distinct_from_words_quoted_in_prose(self):
        groups=lambda q:handbook_titles.groups(q,("dmg",))
        room=groups("打开城主指南第218页“房间”的原文。")["房间"]
        self.assertEqual({r.id for r in room},{"dmg:r218-369","dmg:r218-495"})
        room_table=groups("打开城主指南第218页“房间”的表格。")["房间表"]
        question="查规则：城主指南第218页名为“房间”的条目具体怎么说？"
        self.assertTrue(handbook_titles.heading_only(question))
        reply,refs=handbook.answer(question,{},[])
        self.assertIn("你想读哪一处",reply)
        self.assertEqual([r['id'] for r in refs],["dmg:r218-369","dmg:r218-495"])
        self.assertEqual([r.id for r in room_table],["dmg:r218-495"])
        for q,sid in [("“以太位面”","dmg:r39-1013"),("“起始区域表”","dmg:r217-612")]:
            rows=groups(f"打开城主指南{q}的原文。")
            self.assertEqual([r.id for rr in rows.values() for r in rr],[sid])
        self.assertEqual([r.id for r in groups('打开城主指南“起始区域”的原文。')['起始区域']],['dmg:r217-386','dmg:r217-612'])
        # An independently addressable old table cell still works as a lookup.
        self.assertIn("dmg:r19-1933",{r.id for rr in groups("打开第19页“铁手教团”的原文。").values() for r in rr})

    def test_npc_stats_stay_inside_their_printed_box(self):
        for sid,inside,outside in [
            ("dmg:r49-2052","啃咬Bite","塔纳托斯Thanatos"),
            ("dmg:r127-624","收割之镰ReapingScythe","头骨Skull"),
            ("dmg:r130-2122","飞行60尺","焰舌FlameTongue"),
        ]:
            with self.subTest(sid=sid):
                body=tight(library.read(sid)["text"])
                self.assertIn(inside,body)
                self.assertNotIn(outside,body)
        self.assertNotIn("挑战等级",library.read("dmg:r130-2122")["text"])

    def test_independent_table_is_not_cited_as_adjacent_body(self):
        for sid,needle in [("dmg:r210-0","阿兰蔻拉鹰人"),("phb:r159-230","2gp每日"),("dmg:r99-0","40日80gp")]:
            with self.subTest(sid=sid):
                prose=library.read(sid)
                self.assertNotIn(needle,tight(prose["text"]))
                self.assertIn(needle,tight(library.read(prose["table_source"])["text"]))
        self.assertIn("NPC的熟练加值由其等级决定",tight(library.read("dmg:r210-0")["text"]))

    def test_continuation_page_and_real_heading_reopen_together(self):
        sid="dmg:r50-890"
        hit=library.read(sid)
        self.assertEqual((hit["start"],hit["end"]),(50,51))
        self.assertIn("第 50–51 页",hit["title"])
        self.assertIn("奈瑟斯Nessus",tight(hit["text"]))
        sel=handbook_titles.groups("打开城主指南第51页“九个层级”的原文。",("dmg",))
        self.assertEqual([r.id for rows in sel.values() for r in rows],[sid])

    def test_foreign_pdf_does_not_reuse_offsets(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE pages(kind,number,text)")
            db.execute("INSERT INTO pages VALUES('phb',159,'来自其他版本的内容')")
            self.assertEqual(sections.valid_catalog(db),set())
            self.assertIsNone(sections.read(db,"phb:r159-230",{"id":"phb:r159-230"},library.LABELS))
            self.assertIsNone(sections.read(db,"phb:r159-638",None,library.LABELS))
            self.assertFalse(sections.matches_index_page(db,"phb:r159-638"))

if __name__=="__main__":
    unittest.main()
