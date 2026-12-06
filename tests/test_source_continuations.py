"""Keep the verified printed section readable from its existing source ID."""
from contextlib import closing
import re
import sqlite3
import unittest

from dm import handbook_service as handbook
from books import library


# Child, visible heading, printed body, and the next independent printed heading.
CASES = {
    "phb:r137-919": ("phb:r137-932", "专业", "书记员 scribe", "特性：研究员"),
    "phb:r195-950": ("phb:r195-976", "战斗中的对抗", "并创作其他的类似状况。", "双持武器战斗"),
    "dmg:r47-594": ("dmg:r47-613", "万兽园", "所有的动物。", "猎手天堂"),
    "dmg:r69-562": ("dmg:r69-592", "与人互动", "但对她的员工却很粗鲁。", "NPC Interaction Traits"),
    "dmg:r105-1801": ("dmg:r105-1817", "艺术品", "金丝象牙角杯 drinking horn", "魔法物品"),
    "dmg:r186-734": ("dmg:r186-770", "判定反应时机", "（比如预备动作）", "游戏效应混合"),
    "dmg:r186-1642": ("dmg:r186-1665", "进行追逐", "而猎物这么做时也可能会因此被抓。", "疾奔中"),
}


class SourceContinuations(unittest.TestCase):
    def test_exact_ids_keep_heading_and_recover_only_proven_body(self):
        library.prepare()
        with closing(sqlite3.connect(library.DB)) as db:
            for parent, (_, title, line, outside) in CASES.items():
                with self.subTest(parent=parent):
                    kind, source_title, header, trail, start, depth = db.execute(
                        "SELECT kind,title,text,trail,start,depth FROM records WHERE id=?", (parent,)
                    ).fetchone()
                    hit = library.read(parent)
                    self.assertEqual((hit["id"],hit["kind"],hit["title"],hit["trail"],hit["start"],hit["depth"]),
                                     (parent,kind,source_title,trail,start,depth))
                    self.assertIn(title, header)
                    self.assertTrue(hit["text"].startswith(header + "\n"))
                    self.assertIn(line, hit["text"])
                    self.assertNotIn(outside, hit["text"])

    def test_fragments_are_still_addressable_with_exact_original_text(self):
        library.prepare()
        with closing(sqlite3.connect(library.DB)) as db:
            for child, *_ in CASES.values():
                with self.subTest(child=child):
                    raw, start, end = db.execute("SELECT text,start,end FROM records WHERE id=?", (child,)).fetchone()
                    hit = library.read(child)
                    self.assertEqual((hit["id"],hit["text"],hit["start"],hit["end"]), (child,raw,start,end))

    def test_facing_column_does_not_turn_opportunity_attacks_into_contests(self):
        body = library.read("phb:r195-950")["text"]
        self.assertIn("擒抱和推撞", body)
        self.assertNotIn("借机攻击", body)
        self.assertTrue(body.endswith("并创作其他的类似状况。"))
        self.assertIn("借机攻击", library.read("phb:r195-976")["text"])
        self.assertFalse(library.read("phb:r137-919")["text"].endswith("\n137"))

    def test_both_art_object_table_pages_have_their_own_physical_marker(self):
        art = library.read("dmg:r105-1801")
        self.assertEqual((art["start"],art["end"]), (105,106))
        self.assertEqual(re.findall(r"〔PDF p(\d+)〕",art["text"]), ["105","106"])
        second = art["text"].split("〔PDF p106〕",1)[1]
        self.assertIn("价值 7500gp 的艺术品", second)
        self.assertIn("8 镶有宝石的金丝象牙角杯 drinking horn", second)

    def test_search_and_named_readings_resolve_to_the_same_parent(self):
        for parent, (_, title, line, _) in CASES.items():
            with self.subTest(parent=parent):
                book = parent.split(":")[0]
                question = f"打开原文，我想看看{library.LABELS[book]}里叫“{title}”的那一条。"
                result = library.lookup(title, book, 1)[0]
                self.assertEqual((result["id"],result["text"]), (parent,library.read(parent)["text"]))
                self.assertIn(line, result["text"])
                first = handbook.query_hits(question)[0]
                self.assertEqual((first["id"],first["text"]),(parent,result["text"]))
                _, evidence = handbook.original_passages(question)
                self.assertEqual([e["id"] for e in evidence], [parent])
                self.assertTrue(evidence[0]["quote"] in result["text"])

    def test_distinct_homonyms_remain_selectable(self):
        question = "打开原文，我想看看玩家手册里叫“生命值”的那一条。"
        msg,evidence = handbook.original_passages(question)
        self.assertIn("多处同名", msg)
        self.assertGreater(len({e["id"] for e in evidence}), 1)


if __name__ == "__main__":
    unittest.main()
