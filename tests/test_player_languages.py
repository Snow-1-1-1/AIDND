import copy
import unittest
from unittest.mock import patch

from books import library
from dm import player_catalog
from dm import player_languages as langs
from engine import rules


def scene(languages=("巨人语",),monster="石巨人"):
    s=rules.initial()
    rules.apply(s,[{"op":"create","name":"榆青","race":"人类","class":"战士","background":"士兵","languages":list(languages)}])
    s["scene_location"]="钟亭"
    rules.apply(s,[{"op":"spawn","monster":monster,"name":"守门者","id":"guard"}])
    return s,{"location":"钟亭"}


def say(s,w,lang="通用语"):
    return langs.speech("我用"+lang+"向守门者问好。",s,w)


class PlayerLanguages(unittest.TestCase):
    def test_established_druidic_mark_uses_observers_language_or_fixed_dc(self):
        s,w=scene()
        rules.apply(s,[{"op":"create","actor":"companion","class":"德鲁伊","name":"青枝","race":"人类","background":"士兵"}])
        op={"op":"check","druidic_mark":True,"ability":"str","skill":"运动","dc":4}
        for face in (2,19):
            with patch("engine.checks.dice",return_value=face):rules.apply(s,[op])
            row=s["rolls"][-1]
            self.assertEqual(row["dc"],15)
            self.assertEqual(row["success"],face==19)
            self.assertEqual(row["modifier"],rules.mod(s["party"]["hero"],"wis")+rules.proficiency(s["party"]["hero"])*("察觉" in s["party"]["hero"]["skills"]))
        prior=len(s["rolls"])
        with patch("engine.checks.dice",side_effect=AssertionError):
            out=rules.apply(s,[{**op,"actor":"companion"}])
        self.assertIn("自动注意到暗记","".join(out))
        self.assertEqual(len(s["rolls"]),prior)
        plan={"ops":[{**op,"actor":"companion"}]};sources=[]
        langs.cite_mark([],out,plan,sources)
        langs.cite_mark(s["rolls"],[],plan,sources)
        self.assertEqual(plan["citations"],[langs.SECRET["德鲁伊语"]])
        self.assertEqual(len(plan["verified"]),1)
        self.assertIn(plan["verified"][0]["quote"],sources[0]["text"])
        for hidden in (True,False):
            hidden_op={**op,"hidden":hidden}
            out=rules.apply(s,[hidden_op]);receipt={"ops":[hidden_op]}
            langs.cite_mark(s["rolls"][-1:],out,receipt,[])
            self.assertEqual("verified" in receipt,not hidden)
            if hidden:self.assertEqual(out,[])

    def test_druidic_marks_separate_detection_from_reading(self):
        s,w=scene()
        rules.apply(s,[{"op":"create","actor":"companion","class":"德鲁伊","name":"青枝","race":"人类","background":"士兵"}])
        before=copy.deepcopy(s)
        for q,expected in (("我能读懂德鲁伊语暗记吗？","DC 15"),("同伴能注意到德鲁伊语留下的隐藏信息吗？","自动注意到")):
            ck=langs.checkpoint(q,s,w)
            self.assertIn(expected,ck["fixed_reply"])
            self.assertEqual(ck["evidence"][0]["id"],langs.SECRET["德鲁伊语"])
        action="我搜寻门框上的德鲁伊语暗记，然后去找同伴。"
        self.assertIsNone(langs.checkpoint(action,s,w))
        ctx={"输入":action}
        langs.context(ctx,s,w)
        self.assertIn("DC15",ctx["德鲁伊语暗记规则"]["条文"]["quote"])
        self.assertEqual(s,before)

    def test_comprehension_of_secret_speech_and_spoken_druidic(self):
        s,w=scene()
        info=langs.checkpoint("通晓语言能听懂盗贼黑话里的隐藏信息吗？",s,w)
        self.assertIn("四倍时间",info["fixed_reply"])
        self.assertEqual({ref["id"] for ref in info["evidence"]},{"phb:r224-702",langs.SECRET["盗贼黑话"]})
        card=s["party"]["hero"]
        card["languages"]=["德鲁伊语"]
        with patch.object(langs,"voice_line",return_value={"known":{"德鲁伊语"},"complete":True,"no_voice":False,"telepathy":False}):
            self.assertTrue(say(s,w,"德鲁伊语")["spoken"])
        card["languages"]=["盗贼黑话"]
        self.assertIn("四倍",say(s,w,"盗贼黑话")["guidance"])

    def test_multiclass_secret_languages_granted_and_recovered_on_old_cards(self):
        from tests.test_build import raise_level
        for job,lang in (("德鲁伊","德鲁伊语"),("游荡者","盗贼黑话")):
            with self.subTest(job=job):
                state,_=scene()
                card=state["party"]["hero"]
                card["abilities"].update(str=14,dex=14,wis=14)
                raise_level(state,job)
                card=state["party"]["hero"]
                self.assertIn(lang,card["languages"])
                card["languages"].remove(lang)
                for _ in range(2):rules.build.init_card(card)
                self.assertEqual(card["languages"].count(lang),1)
                reply,refs=langs.sheet_answer(f"我会{lang}吗？",state)
                self.assertIn("现在可以用"+lang,reply)
                self.assertIn(langs.SECRET[lang],{ref["id"] for ref in refs})

    def test_draconic_language_preserves_optional_language_and_both_sources(self):
        op={"op":"create","name":"兰","race":"人类","class":"术士","subclass":"龙族血脉","background":"士兵"}
        state=rules.initial()
        with self.assertRaises(ValueError):rules.apply(state,[{**op,"languages":["龙语"]}])
        rules.apply(state,[{**op,"languages":["巨人语"]}])
        card=state["party"]["hero"]
        self.assertEqual(card["creation_languages"]["selected"],["巨人语"])
        self.assertIn("龙语",card["languages"])
        rules.apply(state,[{**op,"actor":"companion","race":"龙裔"}])
        card=state["party"]["companion"]
        self.assertEqual(card["languages"].count("龙语"),1)
        row=next(row for row in langs.profile(card) if row["name"]=="龙语")
        self.assertEqual({g["label"] for g in row["grants"]},{"龙裔固定语言","术士·巨龙先祖"})
        self.assertIn("你可以说、读、写龙语",library.read(row["grants"][-1]["ref"])["text"])

    def test_16_original_rows_scripts_typical_speakers_and_dialects(self):
        rows=langs.table()
        self.assertEqual(len(rows),16)
        self.assertEqual(sum(r["ref"]==langs.STANDARD for r in rows.values()),8)
        self.assertEqual(rows["深潜语"]["speakers"],"底栖魔鱼、蛰伏伪怪")
        self.assertEqual(rows["深潜语"]["script"],"—");self.assertEqual(rows["巨人语"]["script"],"矮人语")
        reply,refs=langs.sheet_answer("火族语和水族语能交流吗？",{})
        self.assertIn("可以交流",reply);self.assertEqual(refs[0]["id"],langs.RULE)
        self.assertEqual({langs.family(n) for n in langs.DIALECTS},{"原初语"})
        self.assertEqual(set(rows),set(rules.build.LANGUAGES))
        self.assertTrue(all(r["source_id"] in (langs.STANDARD,langs.EXOTIC) for r in player_catalog.catalog()["groups"]["language"]))

    def test_card_sources_real_candidates_and_speech_does_not_grant_language(self):
        s,w=scene();before=copy.deepcopy(s)
        with patch("dm.deepseek.ask",side_effect=AssertionError):
            result=langs.checkpoint("我会说哪些语言？",s,w)
            self.assertIn("人类的建卡自选",result["fixed_reply"])
            self.assertIn("没有掌握龙语",langs.checkpoint("我直接学会龙语，把它记在角色卡上。",s,w)["fixed_reply"])
        self.assertEqual(s,before)
        card=s["party"]["hero"];card["languages"].append("木族语")
        self.assertFalse(next(r for r in langs.profile(card) if r["name"]=="木族语")["grants"])
        card["downtime"]={"training":{"木族语":{"days":249}}}
        self.assertFalse(next(r for r in langs.profile(card) if r["name"]=="木族语")["grants"])
        card["downtime"]["training"]["木族语"]["days"]=250
        self.assertEqual(next(r for r in langs.profile(card) if r["name"]=="木族语")["grants"][0]["ref"],langs.TRAIN)

    def test_proven_recipient_matching_unrelated_script_or_unknown_does_not_imply_language(self):
        s,w=scene();self.assertTrue(say(s,w,"巨人语")["spoken"])
        self.assertFalse(say(s,w)["spoken"])
        self.assertIn("没有建立",langs.checkpoint("我用通用语向守门者问好。",s,w)["fixed_reply"])
        self.assertIsNone(langs.checkpoint("我向守门者问好。",s,w))
        self.assertIsNone(langs.speech("我向守门者问好。",s,w)["spoken"])
        s["party"]["hero"]["languages"]=["矮人语"]
        self.assertFalse(langs.speech("我问守门者：“钟往哪边走？”",s,w)["spoken"])
        self.assertIn("没有登记",say(s,w,"龙语")["block"])
        s["enemies"]["guard"]["concealed"]=True
        self.assertNotIn("spoken",say(s,w,"矮人语"))
        self.assertIsNone(langs.checkpoint("我用矮人语向守门者问好。",s,w))
        s["enemies"]["guard"]["concealed"]=False;s["enemies"]["guard"]["location"]="别处"
        self.assertNotIn("spoken",say(s,w,"矮人语"))

    def test_legacy_card_keeps_recorded_languages_without_inventing_a_selection(self):
        s,w=scene();card=s["party"]["hero"];card.pop("class_levels");card.pop("creation_languages")
        card["languages"]=["通用语","侏儒语","木族语"]
        rules.build.init_card(card)
        self.assertEqual(card["languages"],["通用语","侏儒语","木族语"])
        self.assertNotIn("creation_languages",card)
        s,w=scene();c=s["party"]["hero"];c.pop("class_levels");c.pop("languages");c.pop("creation_languages")
        rules.build.init_card(c);self.assertEqual(c["languages"],["通用语"])

    def test_legacy_knowledge_companion_draft_checks_name_slot_and_existing_choice(self):
        from engine import knowledge_domain as knowledge
        s,w=scene();before=copy.deepcopy(s["party"]["hero"])
        rules.apply(s,[{"op":"create","actor":"companion","race":"人类","class":"牧师","subclass":"知识领域","name":"松烟","background":"士兵"}])
        c=s["party"]["companion"];missing=c["choices"].pop("知识祝福语言")
        c["languages"]=[n for n in c["languages"] if n not in missing]
        options=player_catalog.view(c)["blessing_language_choices"]
        self.assertTrue({"巨人语","地精语"}<=set(options));self.assertNotIn("通用语",options)
        bad=knowledge.checkpoint("为同伴「旧人」选择知识祝福语言：巨人语、地精语。",s,w)
        self.assertIn("变更",bad["fixed_reply"]);self.assertNotIn("知识祝福语言",c["choices"])
        knowledge.checkpoint("为同伴「松烟」选择知识祝福语言：巨人语、地精语。",s,w)
        self.assertEqual(s["party"]["companion"]["choices"]["知识祝福语言"],["巨人语","地精语"])
        self.assertNotIn("blessing_language_choices",player_catalog.view(s["party"]["companion"]))
        self.assertEqual(s["party"]["hero"],before);self.assertEqual(s["minutes"],0)

    def test_languages_spells_direction_duration_cannot_speak_secret_or_deafness(self):
        s,w=scene(("矮人语",));hero=s["party"]["hero"];opponent=s["enemies"]["guard"]
        hero["effects"]=[{"name":"通晓语言","until":5}]
        v=say(s,w);self.assertFalse(v["spoken"]);self.assertTrue(v["answer"])
        self.assertIn("不能用它说",say(s,w,"巨人语")["block"])
        s["minutes"]=5;self.assertFalse(say(s,w)["answer"])
        hero["effects"]=[{"name":"巧言术","until":8}];v=say(s,w);self.assertTrue(v["spoken"] and v["answer"])
        opponent["conditions"]=["耳聋"];self.assertFalse(say(s,w)["spoken"])
        opponent["conditions"]=[];hero["conditions"]=["耳聋"];self.assertFalse(say(s,w)["answer"])
        s,w=scene(("地精语",),"骷髅");v=say(s,w)
        self.assertFalse(v["answer"]);self.assertIsNone(v["spoken"])
        with self.assertRaises(ValueError):langs.validate({"observations":"守门者答道：“当然。”"},{"口语交流边界":v})
        langs.validate({"observations":"守门者指了指石门。"},{"口语交流边界":v})

    def test_dialects_and_no_unobserved_language_disclosure(self):
        s,w=scene(("原初语",),"火元素")
        for n in langs.DIALECTS:self.assertTrue(say(s,w,n)["spoken"])
        s["party"]["hero"]["languages"]=["通用语"]
        ck=langs.checkpoint("我用通用语向守门者问好。",s,w)
        self.assertNotIn("火元素",str(ck["fixed_reply"]));self.assertNotIn("火族语",ck["fixed_reply"])
        self.assertTrue(all(e["id"].startswith("phb:") for e in ck["evidence"]))
        s,w=scene(("地精语",),"狼");self.assertIsNone(langs.checkpoint("我用通用语向守门者问好。",s,w))
        self.assertIsNone(langs.checkpoint("我想学巨人语，先在城里找个老师。",s,w))

if __name__=="__main__":unittest.main()
