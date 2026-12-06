import unittest
from unittest.mock import patch

from dm import dmg_facts
from dm import handbook_service as handbook
from books import library


class DungeonMasterFactsTests(unittest.TestCase):
    def grounded(self,q,*facts):
        with patch("dm.deepseek.ask",side_effect=AssertionError("本地查实的事实仍调用了模型")):
            answer,refs=handbook.answer(q,{"party":{}},[],offline_excerpt=False)
        self.assertTrue(refs)
        for fact in facts:
            self.assertIn(fact,answer)
        for ref in refs:
            self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        return answer,refs

    def test_cr_experience_by_rating_and_exact_creature(self):
        self.grounded("挑战等级5的生物对应多少XP？","1800 XP")
        self.grounded("挑战等级1/4的生物对应多少XP？","50 XP")
        self.grounded("成年红龙的挑战等级是多少，对应多少经验值？","17","18000 XP")
        self.grounded("青年红龙的挑战等级是多少，对应多少经验值？","10","5900 XP")
        self.assertIsNone(dmg_facts.answer("两头成年红龙的挑战等级是多少，对应多少经验值？"))
        self.assertIsNone(dmg_facts.answer("挑战等级5的怪物对应多少XP，四人队伍如何平分？"))

    def test_temperate_limits_and_other_numbered_rows(self):
        for input in ("华氏-20度","120°F","摄氏0度"):
            with self.subTest(input=input):
                self.grounded("持有小得益温度的物品在"+input+"的环境里会受热伤害吗？","不会受到")
        self.grounded("小得益温度在摄氏50度的环境下会受热伤害吗？","超出")
        self.grounded("小得益掷出2点是什么？","一个动作","北方")
        self.grounded("小得益第20项是什么？","骰两次")
        self.grounded("小得益水性的效果是什么？","游泳","优势")

    def test_cr_uses_nearest_listed_level_and_printed_tie_example(self):
        for defense,offense,result in (("2","3","3"),("7","3","5"),("1/4","1/2","1/2"),("0","1/4","1/8")):
            with self.subTest(defense=defense,offense=offense):
                self.grounded(f"进攻CR{offense}，防御CR{defense}，最终CR是多少？","最终挑战等级为 "+result+"。")
        for q in ("防御CR2进攻CR31最终CR是多少？","防御CR1/0进攻CR3最终CR是多少？",
                  "防御CR3进攻CR2或CR4最终CR是多少？"):
            self.assertIsNone(dmg_facts.answer(q))

    def test_size_material_tool_and_varying_durability(self):
        self.grounded("我用一把剑去砍石墙，能砍穿吗？石墙的AC和HP大概是多少？","剑砍不穿","17","分段","27(5d10)")
        self.grounded("中型木门的护甲等级和生命值是多少？","15","4(1d8)","18(4d8)")
        self.grounded("脆弱小型玻璃物件的HP是多少？","3(1d6)")
        self.assertIsNone(dmg_facts.answer("木门的HP是多少？"))

    def test_complete_racial_traits_and_translation_aliases(self):
        self.grounded("伊拉德林亚种的种族特质有哪些？","智力+1","长剑、短剑、短弓和长弓","迷踪步","短休或长休")
        self.grounded("DMG Aasimar种族特质有哪些？","感知+1","黯蚀和光耀","天界遗赠","通用语和天界语")

    def test_habitats_join_wrapped_names_and_flags_printed_xp_discrepancies(self):
        a,_=self.grounded("森林里挑战等级½的怪物有哪些？","12 种","100 XP","巨黄蜂","半羊人","座狼")
        self.assertNotIn("幼年绿龙",a)
        self.grounded("冻土环境里挑战等级1/8的生物有哪些？","狗头人","部族武者")
        self.grounded("丘陵里CR0的怪物有哪些？","goat","秃鹫")
        self.grounded("森林里CR8的怪物有哪些？","幼年绿龙","2900 XP","3900 XP")
        self.grounded("草原环境中CR1的怪物有哪些？","稻草人","200 XP")

    def test_unsupported_questions_and_actions_fall_through(self):
        for q in ("我砍石墙。","帮我用剑去砍石墙，再去找医生。石墙AC多少？","把森林CR1/2的怪物都召唤到战场",
                  "雅灵亚种有哪些种族特质，并帮我创建角色？","我用雅灵的妖精步伐跨过河流。",
                  "小得益温度能保护我免遭火球术的火焰伤害吗？","小得益温度在华氏80度和华氏130度会受到热伤害吗？",
                  "森林里CR1/2和CR2的怪物有哪些？","森林和草原里CR1/2的怪物有哪些？",
                  "木门的AC与穿盾牌的我的AC是多少？","玩家手册2024版雅灵亚种有哪些种族特质？"):
            with self.subTest(q=q):
                self.assertIsNone(dmg_facts.answer(q))


if __name__=="__main__":
    unittest.main()
