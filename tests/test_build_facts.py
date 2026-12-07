import re
import unittest

from dm import build_facts as facts
from books import library
from engine.rules_build import PHB_FEATS as FEATS
from books.catalog import PHB_SUBCLASSES as SUBCLASS


class BuildFactsTests(unittest.TestCase):
    def test_proficiency_questions_quote_only_the_requested_category(self):
        for job in SUBCLASS:
            for label in ("护甲","武器","工具","豁免"):
                with self.subTest(job=job,label=label):
                    reply,refs=facts.answer(f"{job}的{label}熟练项有哪些？")
                    self.assert_sourced(refs)
                    quote=refs[0]["quote"]
                    self.assertTrue(quote.startswith(label+"："))
                    self.assertEqual(quote.count("："),1)
                    self.assertIn(quote.replace("\n",""),reply)
        self.assertIn("金属质的护甲和盾",facts.answer("德鲁伊擅长哪些护甲？")[0])

    def test_class_skill_lists_match_playable_options_and_source(self):
        from books.catalog import PHB_CLASSES as CLASS
        for job,(_,_,_,count,skills) in CLASS.items():
            with self.subTest(job=job):
                reply,refs=facts.answer(job+"建卡时能从哪些技能里选几个？")
                self.assertIn({2:"两项",3:"三项",4:"四项"}[count],reply)
                for name in skills.split() if skills!="*" else ["自选"]:
                    self.assertIn(name,reply)
                self.assert_sourced(refs)
        self.assertIsNone(facts.answer("我选战士的职业技能运动和察觉。"))

    def test_wealth_answers_include_actual_dice_and_equipment_tradeoff(self):
        for job in SUBCLASS:
            reply,refs=facts.answer(f"{job}的起始财富怎么掷？")
            self.assertIn(refs[0]["quote"].split()[1],reply)
            self.assertIn("替代职业和背景",reply)
            self.assert_sourced(refs)
            if job=="武僧":self.assertIn("5 至 20 金币",reply)
        self.assertIsNone(facts.answer("我决定给武僧掷起始金币。"))

    def test_precreation_equipment_questions_cover_all_classes(self):
        from dm import handbook_service as handbook
        from dm.player_catalog import STARTING_EQUIPMENT_REFS
        for job in SUBCLASS:
            with self.subTest(job=job):
                question=job+"建卡时能带什么装备？"
                reply,refs=handbook.local_facts(question)
                self.assertIn(job,reply)
                self.assertEqual(refs[0]["id"],STARTING_EQUIPMENT_REFS[job])
                self.assertIn("•",reply)
                self.assert_sourced(refs)
        self.assertIsNone(facts.answer("法师的起始装备有哪些？我想把法术书卖掉。"))

    def test_voice_listening_requirement_uses_the_actor_entry(self):
        from dm import handbook_service as handbook
        for question in ("演员专长模仿别人的声音要听多久？","查规则：有演员专长要听对方说话多久才能模仿他的声音？"):
            reply,refs=handbook.local_facts(question)
            self.assertIn("至少 1 分钟",reply)
            self.assertIn("感知（洞悉）",reply)
            self.assertEqual(refs[0]["id"],"phb:r165-1077")
            self.assert_sourced(refs)
        self.assertIsNone(facts.answer("我有演员专长，我现在模仿船长的声音让守卫开门。"))

    def test_action_surge_recovery_and_unlock_are_grounded(self):
        reply,refs=facts.answer("查规则：战士几级获得动作如潮？短休能恢复吗？")
        for term in ("2 级","短休或长休","17 级","每一回合只能使用一次"):self.assertIn(term,reply)
        self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
        self.assertIsNone(facts.answer("我使用动作如潮再攻击一次。"))

    def test_third_caster_slots_quote_each_printed_level(self):
        from dm import build_facts
        from books import library
        for job,sid in (("奥法骑士","phb:r75-1084"),("诡术师","phb:r98-1052")):
            for level in range(1,21):
                with self.subTest(job=job,level=level):
                    answer,refs=build_facts.answer(f"{job}在{level}级时能使用几环法术？")
                    ref=refs[0]
                    self.assertIn(ref["quote"],library.read(ref["id"])["text"])
                    if level<3:
                        self.assertIn("尚未获得",answer)
                        continue
                    rank=1+sum(level>=n for n in (7,13,19))
                    self.assertEqual(ref["id"],sid)
                    self.assertIn(f"最高有 {rank} 环",answer)
                    self.assertIn(f"共 {ref['quote'].split()[-4:][rank-1]} 个",answer)

    def test_every_named_feat_effect_question_returns_its_complete_description(self):
        for feat in FEATS:
            with self.subTest(feat=feat):
                answer,refs=facts.answer(f"{feat}专长有哪些效果？")
                self.assertEqual(len(refs),1)
                self.assert_sourced(refs)
                entry=library.read(refs[0]["id"])
                lines=entry["text"].splitlines()
                if lines[-1].strip()==str(entry["end"]):lines.pop()
                head=next(i for i,line in enumerate(lines) if line.startswith(feat+" "))
                self.assertEqual(refs[0]["quote"],"\n".join(lines[head+1:]).strip())
                self.assertIn(lines[-1].strip(),answer)
                self.assertFalse(answer.endswith(str(entry["end"])))
        answer,_=facts.answer("查规则：警觉专长的三项效果分别是什么？")
        self.assertIn("先攻",answer)
        self.assertIn("清醒",answer)
        self.assertIn("获得优势",answer)
        for q in ("警觉专长对我这次挨打有什么效果？","给我加上警觉专长，它有什么效果？","警觉专长在昏迷时有什么效果？","演员有什么效果？"):
            self.assertIsNone(facts.answer(q),q)

    def assert_sourced(self,refs):
        self.assertTrue(refs)
        for ref in refs:
            source=library.read(ref["id"])
            self.assertIn(ref["quote"],source["text"])
            self.assertIn("玩家手册",ref["title"])

    def test_all_42_against_independently_located_phb_headings(self):
        source={}
        for page in range(165,171):
            lines=library.page("phb",page).splitlines()
            for i,line in enumerate(lines):
                n=line.split(" ",1)[0]
                if n in FEATS and re.fullmatch(r"[^\s]+ [A-Za-z][A-Za-z -]*",line):
                    first=lines[i+1]
                    source[n]=(page,first.partition("：")[2] if first.startswith("先决条件") else None)
        self.assertEqual(len(source),42)
        self.assertEqual(sum(bool(v[1]) for v in source.values()),12)
        for n,(page,rule) in source.items():
            with self.subTest(feat=n):
                reply,refs=facts.answer("查规则："+n+"的先决条件是什么？")
                self.assertIn(rule or "条目未列先决条件",reply);self.assertIn(f"第 {page} 页",reply)
                self.assertEqual(len(refs),1);self.assert_sourced(refs)

    def test_prerequisite_and_no_prerequisite_queries_are_distinct(self):
        for q,number in [("列出所有有门槛的专长",12),("哪些专长未列先决条件？",30),("所有42个专长的先决条件",42)]:
            with self.subTest(q=q):
                answer,refs=facts.answer(q)
                self.assertIn(f"共 {number} 项",answer);self.assertEqual(len(refs),number)
        reply,sources=facts.answer("请比较仪式施法者与魔法学徒的先决条件。")
        self.assertIn("智力或感知",reply);self.assertIn("魔法学徒，该条目未列先决条件",reply)
        self.assertEqual(len(sources),2);self.assert_sourced(sources)
        reply,refs=facts.answer("长柄武器大师与巨武器大师的门槛有什么区别？")
        self.assertEqual(len(refs),2)

    def test_character_decisions_followups_and_compound_actions_fall_through(self):
        for q in ["查规则：我能选防御式决斗吗？","对照我的角色卡，我符合战地施法者的先决条件吗？",
                  "仪式施法者的门槛是什么？还有什么效果？","比较元素导师与战地施法者的加成和门槛。",
                  "选双持客，先决条件是什么？","我要选仪式施法者，先决条件够吗？","没有前置的话就替我选警觉",
                  "哪些专长有等级要求？","重甲大师和自创玉甲大师有什么前置？",
                  "帮我创建一个三级法师，选择幻术学派","我的战士能选战斗大师吗？","查规则：城主指南有哪些专长有门槛？",
                  "推荐无门槛的专长","选择子职业后能获得什么？","如果我升级，我的法师可以选预言学派吗？"]:
            with self.subTest(q=q):
                self.assertIsNone(facts.answer(q));self.assertFalse(facts.matches(q))

    def test_subclass_selection_uses_each_class_table_and_supports_two_class_comparison(self):
        for job,(level,_) in SUBCLASS.items():
            with self.subTest(job=job):
                reply,sources=facts.answer(job+"几级选择子职业？")
                self.assertIn(f"本职业第 {level} 级",reply)
                self.assert_sourced(sources);self.assertIn(facts.FEATURES[job],sources[0]["quote"])
        reply,refs=facts.answer("战士和法师分别几级选子职业？")
        self.assertEqual(len(refs),2);self.assertIn("第 2 级",reply);self.assertIn("第 3 级",reply)
        reply,refs=facts.answer("战斗大师几级解锁？")
        self.assertIn("战士",reply);self.assert_sourced(refs)
