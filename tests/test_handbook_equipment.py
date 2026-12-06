import unittest
from unittest.mock import patch

from dm import handbook_service as handbook
from books import handbook_equipment as equipment
from books import library


class EquipmentQuestions(unittest.TestCase):
    def test_printed_weapon_ranges_have_distinct_limits(self):
        cases=(("长弓的常规射程和最大射程分别是多少尺？",150,600),
               ("匕首的最大射程是多少英尺？",20,60),
               ("捕网的射程是什么？",5,15))
        for question,normal,maximum in cases:
            text,refs=equipment.answer(question)
            self.assertIn(f"常规射程 {normal} 尺",text)
            self.assertIn(f"最大射程 {maximum} 尺",text)
            self.assertEqual([r["id"] for r in refs],["phb:p149:layout","phb:r195-217"])
            self.assertIn(refs[-1]["quote"],library.read(refs[-1]["id"])["text"])
        self.assertIsNone(equipment.answer("我用长弓攻击射程内的地精。"))

    def test_equipped_weapon_fields_match_all_printed_rows(self):
        from engine import rules
        import re
        source=library.read("phb:r149-0")["text"]
        source=re.sub(r"\n(?=[，,])","",source)
        rows=re.findall(r"^(\S+) [a-z ]+ [\d,]+ [gsc]p (.+)$",source,re.M)
        self.assertEqual({name for name,_ in rows},set(rules.tables()[1]))
        self.assertEqual(len(rows),37)
        for name,printed in rows:
            weapon=rules.weapon_data(name)
            actual=weapon["dice"]+weapon["type"]+weapon["traits"]
            self.assertEqual("".join(actual.split()),"".join(printed.split()),name)

    def test_gear_and_tools_have_exact_rows_and_preserve_lot_context(self):
        from collections import Counter
        library.prepare()
        rows=equipment.supplies(library._ready)
        self.assertEqual(Counter(row[0] for row in set(rows.values())),{150:99,154:37})
        for name,row in rows.items():
            with self.subTest(item=name):
                answer,refs=handbook.local_facts(name+"的价格和重量分别是多少？")
                self.assertIn(row[4],answer)
                self.assertIn(row[5],answer)
                self.assertEqual(refs[0]["id"],row[1])
                self.assertEqual(refs[0]["quote"],row[3])
                self.assertIn(row[3],library.read(row[1])["text"])
        self.assertEqual(rows["罐"],rows["壶"])
        self.assertEqual(rows["大杯"],rows["扁瓶"])

    def test_individual_ammunition_fill_state_and_compound_queries(self):
        for question,expected in (("一支弩矢的重量是多少？","3/40 磅"),("单粒滚珠多重？","1/500 磅"),
                                  ("一枚投石索弹丸的价格是多少？","1/5 cp"),("水袋的重量？","承满"),
                                  ("墨水笔有多重？","未给出磅数"),("麻绳和丝绳的价格分别是多少？","50 尺")):
            self.assertIn(expected,handbook.local_facts(question)[0],question)
        text,refs=handbook.local_facts("比较长矛和麻绳的重量。")
        self.assertEqual([ref["id"] for ref in refs],["phb:p149:layout","phb:p150"])
        for question in ("我把箭卖给商人，能卖多少钱？","我装了一半水的水袋有多重？","空水袋多重？",
                         "我用一支弩矢射他能造成多少伤害？","盗贼工具的特性和价格是什么？","把蜡烛放进背包。"):
            self.assertIsNone(equipment.answer(question),question)

    def test_all_equipment_weights_and_prices_quote_the_actual_printed_row(self):
        library.prepare()
        rows=equipment.tables(library._ready)
        self.assertEqual(sum(row[0]==145 for row in rows.values()),13)
        self.assertEqual(sum(row[0]==149 for row in rows.values()),37)
        with patch("dm.deepseek.ask",side_effect=AssertionError("普通装备字段应在本机回答")):
            for item,(page,sid,_,line,price,_) in rows.items():
                with self.subTest(item=item):
                    reply,evidence=handbook.local_facts(item+"的价格、重量分别是多少？")
                    self.assertIn(price,reply)
                    self.assertEqual((evidence[0]["id"],evidence[0]["quote"]),(sid,line))
                    self.assertIn(line,library.read(f"phb:p{page}:layout")["text"])

    def test_comparisons_independent_rows_and_exceptional_dice(self):
        text,refs=equipment.answer("比较半身板甲和板甲的护甲等级。")
        self.assertEqual(len(refs),2)
        self.assertIn("15＋敏捷调整值",text)
        self.assertIn("护甲等级 18",text)
        for name,field,value in (("吹箭筒","伤害骰","1 穿刺"),("捕网","伤害骰","—"),("投石索","重量","—"),("飞镖","重量","1/4 磅")):
            self.assertIn(value,equipment.answer(name+"的"+field+"是什么？")[0])
        self.assertEqual(len(equipment.answer("长矛与矛的重量是多少？")[1]),2)
        self.assertIn("1d4 穿刺",equipment.answer("我想用一把匕首攻击，它的伤害骰、重量和属性分别是什么？")[0])

    def test_compound_actions_individuals_and_magical_items_retain_their_context(self):
        for question in ("我用匕首攻击地精，伤害是多少？","我的长剑+1的价格？","我把匕首卖给铜匠，价格他怎么说？",
                         "匕首和那把神秘刀的重量呢？","长剑的射程是多少？","巨剑有哪种属性更适合我？","法师护甲的护甲等级是多少？"):
            self.assertIsNone(equipment.answer(question),question)

    def test_dressing_and_weapon_questions_get_the_printed_tables_early(self):
        for question,source in (("我穿中甲要花多久，脱下来又要多久？","phb:p146:layout"),
                                ("匕首的伤害骰、重量和属性是什么？","phb:p149:layout"),
                                ("板甲的力量要求是多少？","phb:p145:layout")):
            self.assertIn(source,[h["id"] for h in handbook.query_hits(question)][:5])
