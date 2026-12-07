"""Cross-check the clause index against the physical local rulebook. No model calls."""
import unittest
from collections import Counter
from copy import deepcopy
from unittest.mock import patch

from books import library
from books import spell_clauses as sc
from books.catalog import tables


def quote(row):
    return sc.flat("".join(p["quote"] for p in row["parts"]))


class SpellClausesTests(unittest.TestCase):
    def test_all_sources_exact_and_an_independent_pdf_page_coverage_check(self):
        names=set.union(*(set(v) for v in tables()[0].values()))
        pages=sc.fresh_pages();unique=set();claims={page:bytearray(len(t)) for page,t in pages.items()}
        for name in names:
            rows=sc.clauses_for(name)
            self.assertEqual([r["kind"] for r in rows[:5]],["环阶与学派","施法时间","施法距离","法术成分","持续时间"])
            self.assertEqual(name,rows[0]["spell"]);self.assertGreater(len(rows),5)
            source=rows[0]["source"];self.assertNotIn(source,unique);unique.add(source)
            ref=library.read(source)
            if ":L" in source:
                for row in rows:
                    self.assertEqual(row,sc.read(row["id"]))
                    self.assertTrue(all(p["quote"] in ref["text"] for p in row["parts"]))
                continue
            pieces=sc.verify(ref,rows,pages)
            for p in pieces:
                start=p.page_start;end=start+p.hi-p.lo
                self.assertFalse(any(claims[p.page][start:end]),source);claims[p.page][start:end]=b"\1"*(end-start)
        self.assertEqual(len(unique),len(names))
        for page,source in pages.items():
            start=source.index("酸液飞溅 Acid Splash") if page==211 else 0
            unmatched="".join(ch for i,ch in enumerate(source[start:],start) if not claims[page][i] and not ch.isspace())
            self.assertIn(unmatched,{"",str(page)},page)

    def test_cross_page_sentence_retains_two_real_fragments(self):
        r=next(c for c in sc.clauses_for("庇护术") if len(c["parts"])>1)
        self.assertEqual([p["page"] for p in r["parts"]],[272,273])
        self.assertIn("选定一个新目标",quote(r));self.assertIn("跨页或分段续句",r["review"])
        self.assertEqual(sc.read(r["id"]),r)
        for p in r["parts"]:
            self.assertNotIn("〔PDF",p["quote"])
        changed=deepcopy(r);changed["parts"][1]["quote"]="不能采取任何动作。"
        with self.assertRaises(ValueError):sc.verify(library.read(r["source"]),[changed],sc.fresh_pages())

    def test_table_context_rows_and_wrapped_continuations(self):
        rows=sc.clauses_for("困惑术")
        table=[r for r in rows if r["kind"]=="表行"]
        self.assertEqual(len(table),4)
        middle=next(r for r in table if quote(r).startswith("7-8"))
        self.assertIn("什么都不做",quote(middle))
        self.assertEqual(middle["context"],"d10 行为")
        self.assertTrue(any("回合结束" in quote(r) and r["kind"]=="正文" for r in rows))
        weather=[r for r in sc.clauses_for("操控天气") if r["kind"]=="表行"]
        self.assertEqual(Counter(r["context"].split()[0] for r in weather),{"气温":6,"风势":5,"降水":5})
        self.assertEqual(len([r for r in sc.clauses_for("活化物件") if r["kind"]=="表行"]),5)

    def test_questions_retrieve_applicable_contiguous_clauses(self):
        examples=[("火球术","用更高环的法术位施展，伤害增加多少","1d6"),
                  ("传讯术","一片薄铅片会挡住传讯吗","薄铅片"),
                  ("造物术","精金制品持续多久","1分钟"),
                  ("探知","只有对方的头发，豁免调整值是多少","-10"),
                  ("传送术","非常熟悉目的地的目标错误对应哪些骰面","14~24"),
                  ("困惑术","掷到8点时行动是什么","7-8")]
        for name,q,want in examples:
            with self.subTest(name=name):
                found=sc.focus(name,q,3)
                self.assertTrue(any(want in quote(r) for r in found),found)
                self.assertTrue(all(r["source"].startswith("phb:") for r in found))

    def test_filters_dont_mutate_cache_and_uncertain_clauses_remain(self):
        rows=sc.clauses_for("禁锢术",categories=["耗材与价值"])
        self.assertTrue(any("500gp" in quote(r) for r in rows))
        self.assertTrue(all("耗材与价值" in r["categories"] for r in rows))
        rows[0]["parts"][0]["quote"]=""
        self.assertTrue(sc.clauses_for("禁锢术",categories="耗材与价值")[0]["parts"][0]["quote"])
        self.assertEqual(sc.clauses_for("Teleport"),sc.clauses_for("传送术"))
        self.assertEqual(sc.clauses_for("目盲／耳聋术"),sc.clauses_for("目盲/耳聋术"))
        self.assertTrue(any("DM明示裁量" in r["review"] for r in sc.clauses_for("祈愿术")))
        self.assertTrue(any("持续时间须连读正文" in r["review"] for r in sc.clauses_for("造物术")))
        self.assertIsNone(sc.read("phb:p212#c009"))
        self.assertEqual(sc.clauses_for("杜撰法术"),[])


if __name__=="__main__":unittest.main()
