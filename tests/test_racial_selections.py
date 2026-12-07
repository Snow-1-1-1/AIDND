import unittest
import uuid

from dm import campaign
from dm import director
from books import library
from dm import quick_build as qb
from engine import rules
from tests import test_quick_build as base
from tests.test_quick_build import request
from tests.test_quick_selections import choice


class RacialSelectionTests(unittest.TestCase):
    setUp=base.QuickBuildTests.setUp

    def build(self,race,fields,job="战士",bg="士兵"):
        state=rules.initial()
        ck=qb.checkpoint(choice(request(race=race,job=job,bg=bg),*fields),state,director.fresh_world())
        self.assertIsNotNone(ck,(race,fields))
        for ref in ck["evidence"]:
            self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        return state["party"]["hero"],ck["evidence"]

    def test_half_elf_and_variant_reserve_racial_skills_before_delegated_class_skills(self):
        for race,skills,feat in (("半精灵",["奥秘","历史"],[]),("变体人类",["奥秘"],["首级专长选警觉"])):
            card,refs=self.build(race,["种族加值选力量、体质","种族技能选"+"、".join(skills),*feat],job="法师")
            self.assertEqual(card["choices"]["种族技能"],skills)
            self.assertEqual(card["choices"]["种族属性加值"],["str","con"])
            self.assertEqual(card["abilities"]["str"],9)
            self.assertEqual(card["abilities"]["con"],15)
            self.assertEqual(len(card["skills"]),len(set(card["skills"])))
            self.assertEqual(len(card["skills"]),4+len(skills))
            self.assertEqual(card["abilities"]["cha"],12 if race=="半精灵" else 10)
            self.assertTrue(any("技能" in h["quote"] for h in refs))

    def test_skill_translations_share_one_creation_choice(self):
        for race,picks,expected in (("半精灵","特技、潜行",["体操","隐匿"]),("变体人类","杂技",["体操"])):
            fields=["种族技能选"+picks]
            if race=="变体人类":fields.append("首级专长选警觉")
            card,_=self.build(race,fields,job="法师")
            self.assertEqual(card["choices"]["种族技能"],expected)
        op=dict(op="create",name="星",race="半精灵",background="智者",race_skills=["体操","特技"])
        state=rules.initial()
        with self.assertRaisesRegex(ValueError,"重复"):
            rules.apply(state,[{**op,"class":"游荡者"}])
        self.assertFalse(state["party"])

    def test_high_elf_cantrip_dwarven_tool_and_all_ten_dragon_ancestries(self):
        card,refs=self.build("高等精灵",["种族戏法选冷冻射线"])
        self.assertEqual(card["racial_spells"],{"冷冻射线":0})
        self.assertEqual(card["gift_spells"]["冷冻射线"]["ability"],"int")
        self.assertTrue(any("其施法关键属性为智力" in r["quote"] for r in refs))
        for name,dmg in rules.build.DRAGONS.items():
            card,refs=self.build("龙裔",["龙族先祖选"+name])
            self.assertEqual(card["choices"]["龙族先祖"],name)
            self.assertIn(dmg,card["resistances"])
            self.assertTrue(any(name[:-1]+" "+dmg in r["quote"] for r in refs))
        for tool in qb.DWARF_TOOLS:
            card,_=self.build("山地矮人",["矮人工艺选"+tool],bg="公会工匠")
            self.assertEqual(card["choices"]["矮人工艺"],[tool])
            self.assertEqual(card["tools"].count(tool),1)
        c,_=self.build("丘陵矮人",["矮人工艺选石匠工具"])
        self.assertIn("泥瓦匠工具",c["tools"])

    def test_all_42_feats_use_their_own_source_and_real_prerequisites(self):
        attributes="27点购点属性选力量13、敏捷13、体质12、智力12、感知12、魅力13"
        for feat in rules.build.PHB_FEATS:
            job="法师" if feat in {"元素导师","战地施法者","法术射手"} else "战士"
            with self.subTest(feat=feat):
                c,refs=self.build("变体人类",[attributes,"种族加值选智力、感知","首级专长选"+feat],job)
                self.assertEqual(c["feats"],[feat])
                self.assertTrue(any(feat in r["title"] and r["id"].startswith("phb:") for r in refs))

    def test_selected_feat_effects_and_caster_count_after_feat_and_racial_choices(self):
        c,_=self.build("变体人类",["首级专长选魔法学徒","专长施法职业选吟游诗人","专长戏法选舞光术、恶言相加","专长一环法术选治愈真言"])
        self.assertEqual(c["choices"]["专长·魔法学徒"]["spells"],["舞光术","恶言相加","治愈真言"])
        self.assertEqual(c["gift_spells"]["治愈真言"]["ability"],"cha")
        c,_=self.build("变体人类",["种族加值选力量、体质","首级专长选观察力","专长属性选智力",
                              "今日准备选睡眠术、魔法飞弹、羽落术、法师护甲"],job="法师")
        self.assertEqual(c["abilities"]["int"],16)
        self.assertEqual(c["spellbooks"]["法师"]["prepared"],["睡眠术","魔法飞弹","羽落术","法师护甲"])
        priest,_=self.build("半精灵",["种族加值选力量、敏捷"],job="牧师")
        self.assertEqual(priest["abilities"]["wis"],15)
        self.assertEqual(len(priest["prepared"]),3)

    def test_feat_languages_and_training_are_reserved_before_delegated_choices(self):
        c,_=self.build("变体人类",["首级专长选语言学家","专长语言选矮人语、巨人语、地精语"])
        self.assertEqual(c["choices"]["专长·语言学家"]["languages"],["矮人语","巨人语","地精语"])
        self.assertEqual(len(set(c["languages"])),5)
        c,_=self.build("变体人类",["首级专长选熟习","专长熟练项选体操、驯兽、察觉"])
        self.assertEqual(c["choices"]["专长·熟习"]["proficiencies"],["体操","驯兽","察觉"])
        self.assertEqual(len(c["skills"]),len(set(c["skills"])))
        self.assertEqual(len(c["skills"]),8)
        for feat,picks,key,expected in [
            ("武器大师",["专长武器选战镐、长剑、手斧、战锤","专长属性选敏捷"],"weapons",["战镐","长剑","手斧","战锤"]),
            ("仪式施法者",["专长施法职业选法师","专长仪式选侦测魔法、获得魔宠"],"spells",["侦测魔法","获得魔宠"]),
            ("法术射手",["专长施法职业选邪术师","专长戏法选魔能爆"],"spells",["魔能爆"]),
            ("元素导师",["专长元素选强酸"],"element","强酸"),
        ]:
            card,_=self.build("变体人类",["首级专长选"+feat,*picks],job="法师")
            self.assertEqual(card["choices"]["专长·"+feat][key],expected)

    def test_incomplete_or_conflicting_choices_consult_without_writing(self):
        cases=[
            ("人类",["首级专长选警觉"]),("半精灵",["种族加值选力量、魅力"]),("变体人类",["种族加值选智力、智力"]),
            ("变体人类",["种族技能选奥秘、历史"]),("半精灵",["种族技能选运动、奥秘"]),("半精灵",["种族技能选奥秘"]),
            ("木精灵",["种族戏法选光亮术"]),("高等精灵",["种族戏法选魔能爆"]),("龙裔",["龙族先祖选暗影龙"]),
            ("人类",["矮人工艺选铁匠工具"]),("变体人类",["专长属性选感知"]),("变体人类",["首级专长选元素导师"]),
            ("变体人类",["首级专长选警觉","专长戏法选光亮术"]),("变体人类",["首级专长选魔法学徒","专长戏法选光亮术"]),
        ]
        for race,fields in cases:
            with self.subTest(race=race,fields=fields):
                state=rules.initial()
                result=qb.checkpoint(choice(request(race=race,job="战士",bg="士兵"),*fields),state,director.fresh_world())
                if race=="龙裔":
                    self.assertIn("龙裔可选血统",result["fixed_reply"])
                else:
                    self.assertIsNone(result)
                self.assertFalse(state["party"])

    def test_committed_magic_initiate_uses_revised_warlock_choices(self):
        text=choice(request(race="变体人类",job="战士",bg="士兵"),
                    "首级专长选魔法学徒","专长施法职业选邪术师",
                    "专长戏法选法师之手、魔能爆","专长一环法术选魅惑人类")
        result=campaign.run(str(uuid.uuid4()),text)
        self.assertEqual(result["messages"][-1]["stats"]["calls"],0)
        hero=campaign.snapshot()["party"]["hero"]
        self.assertEqual(hero["choices"]["专长·魔法学徒"],
                         {"spell_class":"邪术师","spells":["法师之手","魔能爆","魅惑人类"]})
        book={row["name"]:row for row in hero["spellbook"]}
        self.assertEqual(set(book),{"法师之手","魔能爆","魅惑人类"})
        for row in book.values():
            self.assertEqual(row["casting"][0]["ability"],"魅力")
        self.assertEqual(hero["resources"]["魔法学徒·魅惑人类"],{"max":1,"remaining":1,"rest":"long"})

    def test_committed_role_does_not_overwrite_other_slot_or_story(self):
        first=campaign.run(str(uuid.uuid4()),choice(request(race="龙裔"),"龙族先祖选蓝龙"))
        key=str(uuid.uuid4())
        text=choice(request(role="同伴",race="变体人类",job="战士",bg="士兵"),"种族加值选敏捷、感知","种族技能选巧手","首级专长选幸运")
        second=campaign.run(key,text)
        self.assertEqual(second["party"]["hero"],first["party"]["hero"])
        self.assertEqual(second["party"]["companion"]["resources"]["幸运点"]["remaining"],3)
        self.assertEqual((second["journal"],second["location"],second["minutes"]),([],"冒险启程前",0))
        self.assertEqual(second["messages"][-1]["stats"]["calls"],0)
        self.assertEqual(campaign.run(key,text),second)
