import copy
import re
import unittest

from dm import handbook_service as handbook
from dm import heritage_facts as heritage
from books import library
from engine import rules
from books.catalog import PHB_RACES as RACE


class HeritageFactsTests(unittest.TestCase):
    def reply(self,text,state=None):
        result=handbook.local_facts(text,state)
        self.assertIsNotNone(result,text)
        reply,refs=result
        for ref in refs:
            self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        return reply,refs

    def test_all_nine_peoples_and_fifteen_playable_options_have_real_sources(self):
        self.assertEqual(len(heritage.NAMES),9);self.assertEqual(len(RACE),15)
        for name in dict.fromkeys([*heritage.NAMES,*RACE]):
            with self.subTest(race=name):
                text,refs=self.reply(f"建卡时想了解{name}，他们的姓名、语言和文化习俗是什么？")
                self.assertIn("通用语",text);self.assertIn("你可以另选",text);self.assertGreaterEqual(len(refs),5)
                for e in refs:self.assertRegex(e["id"],r"^phb:[pr][0-9]")

    def test_name_tables_and_continued_lines(self):
        cases=[("高精灵女性的家族姓氏有哪些？","阿玛吉尔","phb:p23"),("龙裔乳名和氏族名各举两个。","克勒斯汀蒂而罗","phb:p34"),
               ("给岩石侏儒举三个绰号。","灰炉","phb:p36"),("提夫林有哪些美德化名？","卡里翁","phb:p43"),
               ("半兽人的女性名字有什么例子？","巴姬","phb:p41"),("毛腿半身人有哪些家族姓氏？","集刷","phb:p27")]
        for q,n,sid in cases:
            text,refs=self.reply(q)
            self.assertIn(n,text)
            ref=next((e for e in refs if e["id"]==sid and n in re.sub(r"\s+","",e["quote"])),None)
            self.assertIsNotNone(ref,(q,refs))

    def test_nine_human_regions_are_aligned_with_their_actual_row_not_same_page_neighbor(self):
        for region in heritage.ETHNIC:
            with self.subTest(region=region):
                g=heritage.choices("人类",region)
                self.assertEqual(set(g),{"男名","女名","姓氏"})
                for key,(names,ref) in g.items():
                    self.assertIn(re.sub(r"\s+","",names[0]),re.sub(r"\s+","",ref["quote"]))
                    self.assertTrue(all("surnames" not in n and "female" not in n for n in names))
        t,r=self.reply("泰瑟尔人有什么姓氏？");self.assertIn("琼达斯",t);self.assertIn("安波克劳宁",t)
        t,r=self.reply("费伦受国人姓名先放姓还是名，举两个全名？");self.assertIn("犬·安",t);self.assertIn("黄·白",t)

    def test_language_grants_writing_and_exception(self):
        elf,_=self.reply("高等精灵建卡本来会说哪些语言？");self.assertIn("另选一门",elf)
        elf,_=self.reply("木精灵建卡本来会说哪些语言？");self.assertNotIn("另选一门",elf)
        drow,_=self.reply("黑暗精灵天生会地底通用语吗？");self.assertIn("没有额外授予",drow);self.assertIn("DM 准许",drow)
        g,_=self.reply("侏儒语使用哪套文字？");self.assertIn("侏儒语采用矮人语文字",g)
        half,_=self.reply("半精灵都能读写哪几门语言？");self.assertIn("任意一门自选语言",half)

    def test_character_choice_and_other_peoples_do_not_merge(self):
        s=rules.initial();rules.apply(s,[{"op":"create","actor":"hero","class":"战士","background":"士兵","race":"山地矮人","name":"红枝"}]);before=copy.deepcopy(s)
        text,refs=self.reply("推荐两个龙裔的女性全名，让我自己挑。",s)
        self.assertIn("克勒斯汀蒂而罗·阿卡拉",text);self.assertIn("由你决定",text)
        text,refs=self.reply("我的角色现在叫什么？",s);self.assertEqual(refs,[]);self.assertIn("红枝",text)
        text,_=self.reply("合不合规则：卓尔一定邪恶吗？",s);self.assertIn("通常",text);self.assertIn("另选",text)
        self.assertEqual(s,before)
        for action in ("我对眼前的矮人说通用语，问他的名字。","我问路边的精灵叫什么名字。","把我的矮人名字改成石榴。",
                       "我决定创建一个名叫石榴的矮人。","我使用德鲁伊语施展法术。","看灰矮人的隐形术。"):
            self.assertIsNone(heritage.answer(action,s),action)

    def test_half_elf_chooses_traditions_and_table_freedom(self):
        text,refs=self.reply("半精灵的命名习惯是什么，姓氏有哪些样例？")
        self.assertIn("人类传统",text);self.assertIn("精灵传统",text)
        self.assertTrue({"phb:p23","phb:p30"}<={x["id"] for x in refs})
        text,_=self.reply("敦实半身人通常在哪生活，信奉什么样的传统？")
        self.assertIn("强心半身人",text);self.assertIn("另选",text)

    def test_look_up_a_particular_original_name_or_an_unprinted_option(self):
        text,refs=self.reply("按精灵的姓名表，‘费安’是幼名还是男名？")
        self.assertIn("费安 Phann",text);self.assertIn("列在幼名",text)
        text,_=self.reply("矮人姓名表里有没有「自创星花」这个名字？")
        self.assertIn("未找到这个写法",text)
        self.assertIsNone(heritage.answer("那位半身人到底叫什么名字？"))
