"""Regression checks on the local books, with new faces, ranks and CR boundaries."""
import unittest
from unittest.mock import patch

from books import book_tables as bt
from books import library
from books.catalog import tables as class_tables


class PrintedTableTests(unittest.TestCase):
    def hit(self,question,stem):
        hits=bt.table_evidence(question)
        return next(h for h in hits if h["id"].startswith(stem))

    def test_spell_points_and_reverse_conversion(self):
        q="术士生成一枚四环法术位要花多少术法点？反过来呢？"
        hits=bt.table_evidence(q)
        self.assertIn("4 环 ｜ 6",hits[0]["text"])
        self.assertNotIn("3 环",hits[0]["text"])
        self.assertIn("获得等于该法术位环阶", "".join(h["text"].replace("\n","") for h in hits))
        self.assertIn("长休",hits[-1]["text"])
        self.assertEqual(library.read(hits[0]["id"])["text"].splitlines()[4],"3 环 ｜ 5")

    def test_spell_list_intersection_matches_all_class_tables(self):
        other=class_tables()[0]
        for c,entries in bt.spell_entries().items():
            from books.supplements import CANTRIPS
            extra=dict.fromkeys(CANTRIPS,0) if c in {"法师","术士","邪术师"} else {}
            self.assertEqual({n:r[0] for n,r in entries.items()} | extra,other[c])
        q="吟游诗人和德鲁伊共同二环法术有哪些？"
        h=self.hit(q,"phb:t-spells-")
        rows=h["text"].splitlines()[2:-1]
        self.assertEqual({r.split(" ｜ ")[0] for r in rows},
                         {n for n,r in other["吟游诗人"].items() if r==2 and other["德鲁伊"].get(n)==2})
        self.assertTrue(all("第" in row and row.count("栏")==2 for row in rows))
        self.assertEqual(h["text"],library.read(h["id"])["text"])
        named=self.hit("德鲁伊三环法术里有没有水下呼吸？","phb:t-spells-")
        self.assertIn("水下呼吸",named["text"])
        self.assertNotIn("水上行走",named["text"])

    def test_individual_coin_columns_preserve_missing_printed_dash(self):
        q="我搜身，CR 1/2 的怪物，个体宝藏 d100=38 有什么钱币？"
        h=self.hit(q,"dmg:t-individual-0")
        self.assertIn("d100 ｜ CP ｜ SP ｜ EP ｜ GP ｜ PP",h["text"])
        self.assertIn("31~60 ｜ — ｜ 4d6（14） ｜ （空白） ｜ — ｜ —",h["text"])
        self.assertIn("dmg:p101:layout",h["sources"])

    def test_treasure_breakpoints_and_same_die_gems_magic(self):
        for cr,band in ((4,0),(5,5),(10,5),(11,11),(16,11),(17,17),(28,17)):
            h=self.hit(f"CR {cr} 的宝库中金币和银币的数量如何掷？",f"dmg:t-hoard-{band}-coins")
            self.assertEqual(len(h["text"].splitlines()[2:7]),5)
        h=self.hit("挑战等级十四的库藏，d100=18，对应宝石或艺术品和魔法物品？","dmg:t-hoard-11")
        self.assertIn("16~19 ｜ 2d4（5）件价值 250 gp 的艺术品 ｜ 骰 1d4",h["text"])
        contradictory=self.hit("CR 8的库藏宝藏，钱币怎么掷？","dmg:t-hoard-5-coins")
        self.assertIn("骰式与括号平均数有出入",contradictory["text"])

    def test_materials_attitudes(self):
        h=self.hit("玻璃窗和铁制门的物件AC分别是多少？","dmg:t-object-ac")
        self.assertIn("水晶、玻璃、冰 ｜ 13",h["text"])
        self.assertIn("铁、钢 ｜ 19",h["text"])
        h=self.hit("说服冷淡的商人，DC20时的反应是什么？","dmg:t-reaction")
        self.assertIn("冷漠 ｜ 20",h["text"])
        self.assertIn("较小的风险",h["text"])
        self.assertNotIn("重大的风险",h["text"])

    def test_rolls_across_columns_and_pages(self):
        for q,p,expected in (("这座地下城是谁建造的？掷 d20=19。",77,"19 ｜ 蛇人"),
                             ("我的饰品表掷到66",160,"66 ｜ 单独一枚骨质蒺藜"),
                             ("我掷 d100 得到 97，会得到什么书？",227,"97~99 ｜ 异域游记"),
                             ("我想拿到宗教饰物中的祈愿灯，哪个骰面？",226,"98~99 ｜ 祈愿灯"),
                             ("惊异魔杖骰出72",156,"70~79 ｜ 你施展火球术"),
                             ("掷d10=2查750gp艺术品。",106,"2 ｜ 剑柄上镶嵌着黑玉")):
            h=bt.table_evidence(q)[0]
            self.assertEqual(h["start"],p,q)
            self.assertIn(expected,h["text"],q)
            self.assertIn(expected,library.read(h["id"])["text"])
        self.assertEqual(bt.table_evidence("掷d20=17"),[])

    def test_typed_subclass_grant_and_downtime_modifier(self):
        hits=bt.table_evidence("邪术师旧日支配者的三环扩展法术是什么？会自动学会吗？")
        self.assertIn("3 ｜ 鹰眼术",hits[0]["text"])
        self.assertIn("选择的权力",hits[1]["text"])
        h=bt.table_evidence("经营生意8天，百分骰=39，结果？")[0]
        self.assertIn("41~60 ｜ 生意的收入抵消",h["text"])
        h=bt.table_evidence("经营生意11天，百分骰=20，结果？")[0]
        self.assertIn("21~31 ｜",h["text"])
        self.assertIn("31~40 ｜",h["text"])

    def test_catalog_resolves_and_ranges_cover_whole_die(self):
        catalog=bt.local_tables()
        for id,t in catalog.items():
            if not t.die:continue
            first=int(t.columns[0].split("d")[0] or 1)
            intervals=[bt.bounds(r[0],t.die) for r in t.rows]
            self.assertTrue(bt.partition(intervals,first,t.die),id)
            self.assertTrue(all(library.read(ref) for ref in t.sources),id)

    def test_action_roll_uses_full_table_after_focused_consultation(self):
        from engine import item_actions as book_actions
        source=bt.table_evidence("饰品表骰到66是什么？")[0]
        state={"rolls":[]}
        out=[]
        with patch("engine.checks.dice",return_value=100):
            book_actions.apply(state,{"op":"book_table","source":source["id"],"table":"饰品"},out,[source])
        self.assertEqual(state["rolls"][0]["faces"],[100])
        self.assertIn("英雄骨灰",state["rolls"][0]["result"])
        self.assertEqual(bt.table_evidence("魔法物品表G掷d100得25")[0]["id"],library.lookup("魔法物品表 G",["dmg"],1)[0]["id"])


if __name__=="__main__":
    unittest.main()
