from books import catalog as printed_catalog
import copy
import unittest
import uuid
from unittest.mock import patch

from dm import campaign
from dm import director
from dm import identity_facts as identity
from books import library
from engine import rules
from engine import rules_paths
from tests import test_quick_build as base


class IdentityTests(unittest.TestCase):
    setUp=base.QuickBuildTests.setUp

    def assert_refs(self,refs):
        self.assertTrue(refs)
        for r in refs:
            self.assertTrue(r["quote"].strip())
            self.assertIn(r["quote"],library.read(r["id"])["text"])

    def test_every_phb_background_and_custom_feature_origin(self):
        for bg in [*rules.BACKGROUND,*rules.BG_VARIANTS]:
            card={"name":"桐","background":bg}
            answer,refs=identity.background(card)
            self.assertEqual(len(refs),1,bg)
            self.assert_refs(refs)
            self.assertIn(bg,answer)
        text,refs=identity.background({"name":"桐","background":"巡港学者","custom_background":{"feature_from":"水手"},
                                      "background_feature":"船家路子"})
        self.assertIn("取自水手",text);self.assertIn("船家路子",refs[0]["title"])

    def test_races_include_only_their_own_traits_and_character_choices(self):
        for race in printed_catalog.PHB_RACES:
            with self.subTest(race=race):
                state=rules.initial()
                rules.create(state,{"name":"周","race":race,"class":"战士","background":"士兵"},[])
                text,refs=identity.sheet_answer("我的种族特质有哪些？",state)
                self.assertNotIn("角色卡记录",text)
                self.assert_refs(refs)
                bonus,sources=identity.sheet_answer(f"{race}的种族属性加成是多少？",rules.initial())
                self.assert_refs(sources)
                self.assertNotIn("年龄",bonus)
                if race=="半精灵":self.assertIn("再选择其他两项",bonus)
        state=rules.initial()
        rules.create(state,{"actor":"companion","name":"月","race":"高等精灵","class":"战士","background":"士兵","racial_spell":"电爪"},[])
        answer,refs=identity.sheet_answer("请问我的同伴现在有哪些种族特质？",state)
        self.assertIn("电爪",answer)
        self.assertNotIn("野性面具",answer);self.assertNotIn("日照敏感",answer)
        self.assertTrue(any("你的智力加 1" in r["quote"] for r in refs))
        self.assertIn("还没有主角",identity.sheet_answer("我的背景特性是什么？",state)[0])

    def test_all_subclass_progressions_have_verbatim_feature_evidence(self):
        for job,(_,branches) in printed_catalog.PHB_SUBCLASSES.items():
            for branch in branches.split():
                with self.subTest(branch=branch):
                    card={"name":"扶风","class":job,"level":20,"subclass":branch}
                    text,refs=identity.subclasses(card)
                    self.assertNotIn("角色卡记录",text)
                    self.assertEqual(len(refs),len(rules_paths.PATHS[branch].replace("|"," ").split()))
                    self.assert_refs(refs)

    def test_branch_preview_before_creation_cites_the_feature_itself(self):
        for branch,level,expected in (("勇士",3,"精通重击"),("散打宗",3,"散打技巧"),("死亡领域",2,"死亡之触")):
            chat=campaign.run(str(uuid.uuid4()),f"{branch}在{level}级获得哪些特性？")
            reply=chat["messages"][-1]
            self.assertIn(expected,reply["text"])
            self.assert_refs(reply["evidence"])
            self.assertEqual(reply["stats"]["calls"],0)
            self.assertFalse(chat["party"])

    def test_racial_languages_before_creation_match_actual_creation_choices(self):
        for race in (*printed_catalog.PHB_RACES,*identity.dmg.RACES):
            with self.subTest(race=race):
                s=rules.initial()
                answer,refs=identity.sheet_answer(f"{race}天生会哪些语言？",s)
                self.assert_refs(refs)
                request=f"我明确选择{race}，请建卡。"
                op={"op":"create","name":"溪","race":race,"class":"战士","background":"士兵","dm_approved":True}
                if race=="龙裔":
                    op["ancestry"]="金龙"
                    request="我选择龙裔，龙族先祖是金龙，请建卡。"
                rules.apply(s,[op],identity.dmg.references(request),user_request=request)
                card=s["party"]["hero"]
                speed,speed_refs=identity.sheet_answer(f"{race}的基础步行速度是多少？",rules.initial())
                self.assert_refs(speed_refs)
                self.assertIn(str(card["speed"])+" 尺",speed)
                size,size_refs=identity.sheet_answer(f"{race}属于什么体型？",rules.initial())
                self.assert_refs(size_refs)
                self.assertIn(card["size"],size)
                vision,vision_refs=identity.sheet_answer(f"{race}有黑暗视觉吗？",rules.initial())
                self.assert_refs(vision_refs)
                if card["darkvision"]:
                    self.assertIn(str(card["darkvision"])+" 尺",vision)
                    self.assertIn("无法分辨颜色",vision)
                else:self.assertIn("没有赋予黑暗视觉",vision)
                for lang in identity.racial_profile(card)["native_languages"]:self.assertIn(lang,answer)
                count=card.get("creation_languages",{}).get("racial_count",0)
                self.assertEqual("一门" in answer,bool(count))
        chat=campaign.run(str(uuid.uuid4()),"高等精灵能自选几门语言？")
        msg=chat["messages"][-1]
        self.assertEqual(msg["stats"]["calls"],0)
        self.assertEqual([r["id"] for r in msg["evidence"]],["phb:p23","phb:p24"])
        self.assertIn("一门额外的自选语言",msg["text"])
        self.assertFalse(chat["party"])

    def test_dwarf_armor_question_before_creation(self):
        chat=campaign.run(str(uuid.uuid4()),"矮人穿重甲会变慢吗？")
        msg=chat["messages"][-1]
        self.assertEqual(msg["stats"]["calls"],0)
        self.assertIn("25 尺",msg["text"])
        self.assertIn("重甲",msg["text"])
        self.assert_refs(msg["evidence"])

    def test_parent_race_size_queries_before_creation(self):
        for race,expected in (("矮人","中型"),("侏儒","小型"),("半身人","小型"),("精灵","中型")):
            chat=campaign.run(str(uuid.uuid4()),race+"是大型生物吗？")
            msg=chat["messages"][-1]
            self.assertEqual(msg["stats"]["calls"],0)
            self.assertIn(expected,msg["text"])
            self.assert_refs(msg["evidence"])
            self.assertFalse(chat["party"])

    def test_drow_darkvision_inherits_color_limits_with_extended_range(self):
        chat=campaign.run(str(uuid.uuid4()),"卓尔在黑暗里能看见颜色吗？")
        reply=chat["messages"][-1]
        self.assertEqual(reply["stats"]["calls"],0)
        self.assertIn("120 尺",reply["text"])
        self.assertIn("无法分辨颜色",reply["text"])
        self.assertEqual([r["id"] for r in reply["evidence"]],["phb:p23","phb:p24"])

    def test_optional_races_cite_each_ability_bonus_and_inherited_languages(self):
        for race,expected in (("雅灵",("你的敏捷加 2","你的智力+1")),("阿斯莫",("你的感知+1","魅力+2"))):
            card={"name":"遥","race":race,"languages":["通用语","精灵语" if race=="雅灵" else "天界语"]}
            answer,refs=identity.racial(card)
            self.assert_refs(refs)
            self.assertIn("种族属性加值为",answer)
            quotes="".join(r["quote"].replace("\n","") for r in refs if r["quote"].startswith("属性值加成"))
            for phrase in expected:self.assertIn(phrase,quotes)
            chat=campaign.run(str(uuid.uuid4()),f"建卡时{race}的属性加成是什么？")
            reply=chat["messages"][-1]
            self.assert_refs(reply["evidence"])
            self.assertEqual(reply["stats"]["calls"],0)
            for phrase in expected:self.assertIn(phrase,reply["text"])
            self.assertFalse(chat["party"])
            profile=identity.racial_profile(card)
            self.assertIn(card["languages"][1],profile["language_source"]["quote"].replace("\n",""))
            if race=="雅灵":
                weapon=next(t for t in profile["traits"] if t["name"]=="精灵武器训练")
                self.assertEqual(weapon["source"]["id"],"dmg:r213-186")

    def test_multiclass_class_levels_and_duplicate_titles_are_scoped(self):
        c={"name":"溪","level":10,"class":"牧师","class_levels":{"法师":2,"牧师":8},"subclasses":{"法师":"预言学派","牧师":"风暴领域"}}
        answer,refs=identity.subclasses(c)
        self.assertIn("2 级 预兆",answer);self.assertNotIn("预言专家",answer)
        self.assertIn("8 级 神圣打击",answer);self.assertNotIn("风暴降生",answer)
        self.assertTrue(any("雷鸣伤害" in r["quote"] for r in refs))
        self.assertFalse(any("毒素伤害" in r["quote"] for r in refs))
        c["subclasses"]["牧师"]="战争领域"
        _,refs=identity.subclasses(c)
        self.assertTrue(any("与该武器伤害类型相同" in r["quote"] for r in refs))
        c={"class":"战士","level":2,"name":"青舟"}
        text,refs=identity.subclasses(c)
        self.assertIn("3 级选择",text);self.assert_refs(refs)

    def test_actions_hypotheticals_and_specific_ability_remain_in_their_original_path(self):
        s=rules.initial()
        for text in ("我用背景特性说服卫兵","我的种族特质有哪些？然后出发。","如果升到十级，我的子职会有哪些特性？",
                     "换个子职业，我现在有哪些特性？","我的预兆怎么用？","我想要半精灵的种族特质","我发动命令术"):
            with self.subTest(text=text):self.assertIsNone(identity.sheet_answer(text,s))

    def test_reloaded_chat_uses_no_model_calls_and_keeps_clock_and_state(self):
        with campaign.connection() as db:
            s,w=campaign.game(db)
            rules.create(s,{"name":"秋","race":"木精灵","class":"牧师","subclass":"生命领域","background":"海盗"},[])
            rules.create(s,{"name":"雪","actor":"companion","race":"人类","class":"战士","background":"贵族"},[])
            db.execute("update game set state=?,world=?",(campaign.dump(s),campaign.dump(w)))
        before=copy.deepcopy((s,w))
        with patch("dm.retrieval.look_up",side_effect=AssertionError("unexpected model route")):
            for q,expected in [("我的背景特性是什么？","恶名"),("我的种族特质有哪些？","野性面具"),
                               ("我的子职业现在有哪些特性？","生命门徒"),("同伴的背景特性是什么？","特权地位")]:
                key=str(uuid.uuid4())
                g=campaign.run(key,q);m=g["messages"][-1]
                self.assertIn(expected,m["text"]);self.assert_refs(m["evidence"])
                self.assertEqual(m["stats"]["calls"],0);self.assertEqual(campaign.run(key,q),g)
        with campaign.connection() as db:self.assertEqual(campaign.game(db),before)
        self.assertEqual(campaign.snapshot()["messages"],g["messages"])
