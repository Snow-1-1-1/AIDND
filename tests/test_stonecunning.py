import copy
import unittest
from unittest.mock import patch

from dm import feature_rules
from dm import check_request
from dm import identity_facts
from books import library
from engine import rules
from engine import rules_stonecunning as stone


class StoneworkAndHeritage(unittest.TestCase):
    def test_explicit_history_skill_is_not_a_request_for_past_rolls(self):
        self.assertEqual(check_request.intent("我观察石碑。请做一次公开的智力（历史）检定，告诉我认出了什么。"),"current")
        for text in ("上次请做一次智力（历史）检定，结果是多少？","我只想知道历史检定是怎么掷骰的。",
                     "请不要做一次公开的智力（历史）检定。","下次再请做一次历史检定。"):
            self.assertNotEqual(check_request.intent(text),"current",text)

    def character(self, race="丘陵矮人", **choices):
        state=rules.initial()
        rules.create(state, {"race":race,"class":"战士","background":"士兵","name":"苔石",**choices}, [])
        return state,state["party"]["hero"]

    def check(self, state, reason, **fields):
        op={"op":"check","ability":"int","skill":"历史","reason":reason,"dc":12,**fields}
        with patch("engine.checks.dice",return_value=10):
            rules.apply(state,[op])
        return state["rolls"][-1]

    def test_origin_of_stonework_doubles_proficiency_once(self):
        state,c=self.character()
        for skills,expertise in [([],[]),(["历史"],[]),(["历史"],["历史"])]:
            c=state["party"]["hero"]
            c["skills"],c["expertise"]=skills,expertise
            row=self.check(state,"判断眼前石碑的雕刻年代")
            self.assertEqual(row["modifier"],rules.mod(c,"int")+2*rules.proficiency(c))
            self.assertIn(stone.NAME,row["text"])
        c=state["party"]["hero"];c["level"]=5
        self.assertEqual(self.check(state,"辨认石像出自哪个工坊")["modifier"],rules.mod(c,"int")+6)

    def test_no_bonus_to_other_history_raw_stone_other_people_or_saves(self):
        state,c=self.character()
        c["skills"]=[];c["expertise"]=[]
        for reason,op in [("回忆王朝的起源",{}),("观察这块石碑有没有暗门",{}),("判断岩层的地质年代",{}),
                          ("我不研究石桥的建造者，只读上面的诗",{}),("确定石刻的起源",{"skill":"调查"}),
                          ("辨认石器的来历",{"ability":"wis"}),("石器的来历",{"save":True})]:
            with self.subTest(reason=reason,op=op):
                self.assertNotIn(stone.NAME,self.check(state,reason,**op)["text"])
        state,c=self.character("人类")
        self.assertFalse(stone.applies(c,{"ability":"int","skill":"历史","reason":"判断石刻的起源"}))

    def test_personal_rule_answer_and_pdf_anchor(self):
        state,c=self.character()
        answer,refs=feature_rules.sheet_answer("我的石工知识怎么用？",state)
        self.assertIn("+4",answer);self.assertEqual([r["id"] for r in refs],[stone.REF])
        self.assertIn(refs[0]["quote"],library.read(stone.REF)["text"])
        self.assertIn("双倍",refs[0]["quote"])
        hit=feature_rules.wanted(state,{"op":"check","ability":"int","skill":"历史","reason":"追溯石制品的起源"})
        self.assertEqual([r["id"] for r in hit],[stone.REF])
        self.assertIsNone(feature_rules.sheet_answer("我用石工知识辨认墙上的标记，然后推门。",state))
        self.assertIn("没有",feature_rules.sheet_answer("同伴的石工知识怎么用？",state)[0])

    def test_public_roll_evidence_does_not_reveal_hidden_checks(self):
        state,c=self.character(); ctx={"输入":"辨认石碑的起源","资料摘录":[]};sources=[];plan={}
        stone.guide(ctx,state,sources)
        self.assertIn("石中精妙检定",ctx)
        self.assertIn("双倍",ctx["资料摘录"][-1]["text"])
        roll=self.check(state,"考证石碑的起源",hidden=True)
        stone.cite_public([roll],plan,sources);self.assertEqual(plan,{})
        roll=self.check(state,"考证石碑的起源");stone.cite_public([roll],plan,sources)
        stone.cite_public([roll],plan,sources)
        self.assertEqual(len(plan["verified"]),1);self.assertEqual(plan["citations"],[stone.REF])

    def test_only_granted_lineage_and_attested_selected_facts(self):
        _,c=self.character(tools={"矮人工艺":["酿酒工具"]})
        profile=identity_facts.racial_profile(c);rows={r["name"]:r for r in profile["traits"]}
        self.assertEqual(rows["石中精妙"]["origin"],"矮人")
        self.assertEqual(rows["矮人刚毅"]["origin"],"丘陵矮人")
        self.assertNotIn("矮人护甲训练",rows)
        self.assertEqual(rows["矮人工艺"]["selection"],"酿酒工具")
        self.assertEqual(profile["native_languages"],["通用语","矮人语"])
        _,elf=self.character("高等精灵",background="智者",languages=["巨人语","龙语","地精语"],racial_spell="光亮术")
        other=identity_facts.racial_profile(elf)
        self.assertEqual(other["language_selection"],{"selected":["巨人语","龙语","地精语"],"racial_count":1,"background_count":2,"background":"智者"})
        self.assertEqual(next(r["selection"] for r in other["traits"] if r["name"]=="戏法"),"光亮术")
        for r in [*profile["traits"],*other["traits"]]:
            self.assertIn(r["source"]["quote"],library.read(r["source"]["id"])["text"])
        older=copy.deepcopy(elf);older.pop("creation_languages");older.pop("traits")
        legacy=identity_facts.racial_profile(older)
        self.assertEqual(legacy["languages"],other["languages"]);self.assertNotIn("language_selection",legacy)
        self.assertEqual([r["name"] for r in legacy["traits"]],[r["name"] for r in other["traits"]])

    def test_every_phb_ancestry_cites_its_granted_entries(self):
        for race in identity_facts.RACE_PAGES:
            with self.subTest(race=race):
                _,card=self.character(race)
                profile=identity_facts.racial_profile(card)
                refs=[r["source"] for r in profile["traits"]]+[profile["language_source"]]
                self.assertTrue(all(r and r["id"].startswith("phb:") for r in refs))
                self.assertTrue(all(r["quote"] in library.read(r["id"])["text"] for r in refs))

    def test_wild_shape_and_polymorph_do_not_borrow_racial_traits(self):
        _,card=self.character()
        op={"ability":"int","skill":"历史","reason":"辨认石柱的起源"}
        card["form_state"]={"layers":[{"kind":"变形术"}]}
        self.assertFalse(stone.applies(card,op))
        card["form_state"]["layers"][0]["kind"]="荒野形态"
        self.assertTrue(stone.applies(card,op))
