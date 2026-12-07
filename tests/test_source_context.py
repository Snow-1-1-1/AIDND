from books import catalog as printed_catalog
import unittest

from books import library
from books import source_context as context
from books.catalog import SPELL_NAMES, tables


class ContextTests(unittest.TestCase):
    def excerpts(self, question):
        items=context.supplement(question,[])
        for h in items:
            self.assertIn(h["text"],library.read(h["id"])["text"],h["id"])
        return items

    def test_class_and_background_fields(self):
        h=self.excerpts("新建一名武僧，生命值怎么定，熟练哪些豁免和武器？")
        self.assertEqual(["武僧职业的生命值","武僧职业的熟练项"],[v["scope"] for v in h])
        self.assertIn("豁免：力量、敏捷",h[1]["text"])
        self.assertIn("武器：简易武器、短剑",h[1]["text"])
        self.assertIn("宗教",self.excerpts("侍僧背景能给我哪些技能熟练？")[0]["text"])
        self.assertIn("赌具",self.excerpts("我有贵族背景，工具熟练是哪项？")[0]["text"])
        self.assertFalse(any(v.get("scope","").endswith("职业的熟练项") for v in
                             self.excerpts("兼职武僧会给我哪些熟练项？")))

    def test_named_features_and_conversion_direction(self):
        h=self.excerpts("获得古贤之誓的圣武士3级的圣誓法术有哪些？")
        self.assertTrue(h)
        self.assertTrue(all("古贤之誓" in v["trail"] for v in h))
        self.assertIn("诱捕打击", h[0]["text"])
        h=self.excerpts("我想用术法点换一个3环法术位，要花几点，何时消失？")
        self.assertTrue(any("生成法术位" in v["title"] and "3 环 5" in v["text"] for v in h))
        self.assertTrue(any("长休" in v["text"] for v in h))

    def test_race_perspective_and_monster_action(self):
        h=self.excerpts("半身人怎么看人类？")
        self.assertEqual("半身人谈人类",h[0]["scope"])
        self.assertIn("男爵",h[0]["text"])
        self.assertNotIn("矮人 Dwarves",h[0]["text"])
        self.assertEqual(h[0], self.excerpts("人类在半身人眼中如何评价？")[0])
        action=self.excerpts("小妖精的短弓如何结算豁免？")[0]
        self.assertEqual("小妖精的短弓",action["scope"])
        self.assertIn("及以下",action["text"])
        self.assertIn("唤醒",action["text"])
        self.assertNotIn("心之视界",action["text"])

    def test_spell_lists_match_independent_pdf_geometry(self):
        cat=context._catalogue()
        source=cat["lists"]
        expected={j:v for j,v in tables()[0].items() if j in printed_catalog.PHB_CLASSES}
        self.assertEqual(set(source),{(job,rank) for job,spells in expected.items() for rank in spells.values()})
        for (job,rank),h in source.items():
            with self.subTest(job=job,rank=rank):
                names={m[1].replace("／","/") for m in context.LIST_ITEM.finditer(h["text"])}
                names={SPELL_NAMES.get(name,name) for name in names}
                if job in {"法师","术士","邪术师"} and rank==0:names.update(printed_catalog.supplements.CANTRIPS)
                self.assertEqual(names,{s for s,r in expected[job].items() if r==rank})
                self.assertIn(h["text"],library.read(h["id"])["text"])

    def test_list_membership_and_intersection(self):
        question="邪术师和法师的戏法列表共同有哪些？"
        h=self.excerpts(question)
        self.assertEqual(len(h),2)
        guide=context.question_advice(question,h)
        self.assertIn("克敌机先",guide)
        self.assertNotIn("魔能爆",guide)
        self.assertNotIn("交集为",context.question_advice(question,h[:1]))
        h=self.excerpts("德鲁伊三环的法术里面有没有水下呼吸？")
        self.assertIn("水下呼吸",h[0]["text"])
        self.assertNotIn("4 环",h[0]["text"])

    def test_cross_page_effect_and_ambiguous_title(self):
        h=self.excerpts("我的变形术选择天生武器，怎么计算徒手伤害？")
        self.assertIn("Polymorph",h[0]["title"])
        self.assertTrue(any("Alter Self" in v["title"] and "天生武器" in v["text"] and v["start"]<v["end"] for v in h))
        h=self.excerpts("恐慌法术对我造成的效应何时会终止？")
        self.assertTrue(any("Eyebite" in v["title"] for v in h))
        self.assertTrue(any("Fear " in v["title"] for v in h))
        h=self.excerpts("一个人能听懂我的指令，却违抗了命令。一天能受几次伤害？")
        self.assertIn("Geas",h[0]["title"])
        self.assertIn("一日至多生效一次",h[0]["text"])
        self.assertFalse(self.excerpts("城主指南里施放变形术怎么办？"))
        self.assertFalse(self.excerpts("第 44 页上印着什么？"))


if __name__=="__main__":
    unittest.main()
