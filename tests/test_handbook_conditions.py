import unittest
from unittest.mock import patch

from dm import dmg_facts
from books import book_tables
from dm import handbook_service as handbook
from books import handbook_heading_evidence as headings
from books import library


class HandbookConditionsTests(unittest.TestCase):
    def test_dice_faces_and_printed_row_numbers_are_independent(self):
        src="dmg:r218-495"
        row,=book_tables.row_coordinates("房间骰掷出5",[library.read(src)])
        self.assertEqual((row["印刷区间"],row["栏"],row["栏内数据行"]),("5~6","单栏",3))
        refs=[{"id":src}]
        for text in ("其d20列第5行对应“5~6 正方形，40 x 40 尺”[1]。",
                     "骰面5落在表的第五行[1]。"):
            with self.assertRaises(ValueError):
                book_tables.check_row_ordinals(text,refs,[row])
        for text in ("骰面5对应第三行，即5～6[1]。","不是第5行，按5～6区间查[1]。","掷出10才用第五行[1]。"):
            book_tables.check_row_ordinals(text,refs,[row])
        self.assertFalse(book_tables.row_coordinates("这张表的第5行是什么？",[library.read(src)]))

    def test_side_by_side_dice_columns_keep_their_printed_positions(self):
        table=library.read("phb:t-dice-129-203-6")
        for face,column,index in ((1,"左栏",1),(4,"左栏",4),(5,"右栏",1),(8,"右栏",4)):
            row,=book_tables.row_coordinates(f"作案手法表掷出{face}",[table])
            self.assertEqual((row["栏"],row["栏内数据行"]),(column,index))

    def test_printed_count_in_a_question_also_requesting_a_table_row(self):
        q="城主指南中“房间”有几个同名标题？如果再掷房间骰，掷到5呢？"
        [group]=headings.evidence(q,("dmg",))
        self.assertEqual(group["可确认的独立行数"],2)
        rows=group["检索条目"]
        self.assertEqual([r["条目ID"] for r in rows if r["版式判定"]=="独立印刷行"],
                         ["dmg:r218-369","dmg:r218-495"])
        embedded=next(r for r in rows if r["版式判定"]=="正文提及")
        self.assertIn('对照表格“房间”来确定',embedded["连续原行"])
        for row in rows:
            self.assertIn(row["连续原行"],library.read(row["版式来源"])["text"])
        with self.assertRaises(ValueError):
            headings.check("标题至少出现三种写法，表的结果是正方形。",[group])
        headings.check("有两个同名标题，骰表结果有三种尺寸可选。",[group])

    def test_independent_same_class_and_body_examples(self):
        [group]=headings.evidence("“无甲防御”有几处同名标题？",("phb",))
        self.assertEqual([r["物理页"] for r in group["检索条目"]],[48,78,164])
        self.assertEqual(group["可确认的独立行数"],3)
        [body]=headings.evidence("“一名 NPC”有几个同名标题？",("dmg",))
        self.assertEqual(body["可确认的独立行数"],0)
        self.assertFalse(headings.evidence("请对比两种无甲防御的计算",("phb",)))

    def test_both_alternatives_and_an_unsettled_material_fact(self):
        cases=(
            ("我没有接受组织委托，但我的行动直接使组织获益。声望会涨几点？","适用提升 2"),
            ("教团特别交办了此事，即使没有直接让教团获益，声望可以增加多少？","适用提升 2"),
            ("只是做了符合组织宗旨的事，没有受委派也没有直接使组织受益，声望增加多少？","仅有符合组织利益"),
            ("自发帮了组织，是否直接让组织获益还不确定。能获得多少声望？","还要核实"),
            ("自发帮了组织，和应组织特别委派相比，声望提升有什么差别？","还要核实"))
        for q,verdict in cases:
            with self.subTest(question=q),patch("dm.deepseek.ask",side_effect=AssertionError):
                answer,refs=handbook.answer("查规则："+q,{"party":{}},[],offline_excerpt=False)
                self.assertIn(verdict,answer)
                self.assertIn("直接使组织获益",answer)
                self.assertIn("决定是否给",answer)
                self.assertEqual({r["id"] for r in refs},{"dmg:r19-224"})
                for r in refs:
                    self.assertIn(r["quote"],library.read(r["id"])["text"])

    def test_other_renown_rules_are_not_answered_as_an_award(self):
        for q in ("组织降低我的声望时会减几点？","组织的声望等级和头衔怎么对应？",
                  "请把组织声望增加2并写入存档。","PHB规定的组织声望如何提升？"):
            self.assertIsNone(dmg_facts.answer(q))
