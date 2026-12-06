import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import handbook_service as handbook
from books import handbook_titles
from books import library


class NamedHeadings(unittest.TestCase):
    def test_exact_source_is_first_for_quoted_unquoted_and_english_names(self):
        for q in ("打开原文，我想看看城主指南里叫“充能”的那一条。","给我看看城主指南里充能的原文。",
                  "查规则。请查看原文，《城主指南》的「Charges」。"):
            with self.subTest(q=q):
                self.assertEqual(handbook.query_hits(q)[0]["id"],"dmg:r110-174")
                msg,evidence=handbook.original_passages(q)
                self.assertEqual([p["id"] for p in evidence],["dmg:r110-174"])
                self.assertIn("充能",msg)
                self.assertTrue(all(p["quote"] in library.read(p["id"])["text"] for p in evidence))
                self.assertIn("魔法物品",evidence[0]["quote"])

    def test_book_and_parent_select_the_correct_homonym(self):
        for q,want in (("打开原文，想看游侠职业特性中“生命值”那一项。","phb:r90-1103"),
                       ("打开原文，城主指南里艾恩石的“力量”怎么写？","dmg:r134-1516")):
            msg,proof=handbook.original_passages(q)
            self.assertEqual([p["id"] for p in proof],[want])
            self.assertIn(library.read(want)["title"],msg)
        self.assertFalse(handbook_titles.groups("打开《城主指南》里的“充能”。",("monster",)))
        self.assertFalse(handbook_titles.groups("城主指南第2页的“充能”。",("dmg",)))

    def test_ambiguity_survives_reload_and_a_short_reply_selects_the_printed_class_section(self):
        with TemporaryDirectory() as directory,patch.dict(os.environ,{"AIDM_SAVE":str(Path(directory)/"table.sqlite3")}),patch("dm.deepseek.ask",side_effect=AssertionError("明确标题在本地核对")):
            campaign.init()
            with campaign.connection() as db:before=campaign.game(db)
            q="查规则，在玩家手册里，“生命值”这个条目具体怎么说？"
            first=campaign.run(str(uuid4()),q)["messages"][-1]
            self.assertIn("有多处同名",first["text"]);self.assertIn("游侠",first["text"])
            campaign.init()
            second=campaign.run(str(uuid4()),"游侠那一个。")["messages"][-1]
            self.assertEqual([x["id"] for x in second["evidence"]],["phb:r90-1103"])
            self.assertIn("1d10",second["text"]);self.assertIn("1d10",second["evidence"][0]["quote"]);self.assertEqual(second["rolls"],[])
            with campaign.connection() as db:self.assertEqual(before,campaign.game(db))

    def test_two_named_rules_get_separate_matches_and_incidental_quotes_stay_with_their_question(self):
        s=handbook_titles.groups("城主指南里“充能”和玩家手册里“对抗”分别是什么规则？",("phb","dmg"))
        matches={h["id"] for h in handbook_titles.readings(s)}
        self.assertTrue({"dmg:r110-174","phb:r174-701"}<=matches)
        self.assertFalse(handbook_titles.groups("他喊了声“彩带归我”就走了。",("phb","dmg")))
        self.assertFalse(handbook_titles.raw_request("如果我要维持专注，为什么要看原文？"))
