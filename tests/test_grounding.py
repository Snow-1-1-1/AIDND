import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import item_actions as book_actions
from dm import campaign
from dm import deepseek
from dm import director
from dm import handbook_service as handbook
from books import library
from engine import rules
from dm import worldbook


class EvidenceTests(unittest.TestCase):
    def test_blade_spell_comparison(self):
        for names in ("剑刃防护和剑刃护壁","剑刃护壁与剑刃防护"):
            reply,refs=handbook.local_facts(names+"有什么区别？")
            self.assertIn("下一回合结束",reply)
            self.assertIn("6d10",reply)
            self.assertEqual(len(refs),2)
            for ref in refs:self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        self.assertIsNone(handbook.local_facts("剑刃防护和剑刃护壁有什么区别？然后我施放剑刃防护。"))

    def test_animal_shapes_reads_both_spell_limits_and_monster_block(self):
        for name,allowed in (("狼",True),("棕熊",True),("大象",False),("猛犸",False),("地精",False)):
            answer,refs=handbook.local_facts(f"动物形态能把同伴变成{name}吗？")
            self.assertIn("这个形态"+("符合" if allowed else "不符合")+"条件",answer)
            self.assertEqual(refs[0]["id"],"phb:r212-1205")
            for ref in refs:self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        self.assertIsNone(handbook.local_facts("我用动物形态把同伴变成狼。"))

    def test_animal_messenger_range_depends_on_slot_and_flight(self):
        for question,hours,flying,ground in (
            ("动物信使能走多远？",24,50,25),("三环动物信使能持续多久？",72,150,75),
            ("用9环法术位施放动物信使能送多远？",360,750,375)):
            reply,refs=handbook.local_facts(question)
            for value in (f"{hours} 小时",f"{flying} 里",f"{ground} 里"):self.assertIn(value,reply)
            self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
        self.assertIsNone(handbook.local_facts("我施放动物信使，让松鸦把信送去码头。"))

    def test_rule_quote_rejects_numeric_and_condition_changes(self):
        source="满足条件时，你的先攻检定获得 +5 加值。"
        hit={"id":"phb:x","title":"测试条文","text":source}
        def verify(text):
            return handbook.proof([{"id":hit["id"],"quote":text}],[hit])
        for quote in (source.replace("+5","-5"),source.replace("+5","+6"),source.replace("满足","不满足")):
            with self.subTest(quote=quote),self.assertRaises(ValueError):verify(quote)
        self.assertEqual(verify(source.replace(" +5 ","＋５"))[0]["quote"],source)

    def test_missing_brazier_keeps_ritual_time_visible(self):
        from tests.test_level_preparation import LevelPreparation
        from dm import player_catalog
        state=LevelPreparation().new("法师",prepared=[])
        spell=next(s for s in player_catalog.spellbook(state["party"]["hero"]) if s["name"]=="获得魔宠")
        self.assertFalse(spell["ritual"])
        self.assertEqual(spell["ritual_minutes"],70)
        answer,refs=handbook.local_facts("我用仪式施放获得魔宠要多久？",state)
        self.assertIn("70 分钟",answer)
        self.assertIn("黄铜盆",answer)
        self.assertIn(spell["source_id"],[r["id"] for r in refs])
        self.assertEqual(state["minutes"],0)

    def test_companion_ritual_time_uses_companions_current_sheet(self):
        from tests.test_rules import make
        state=rules.initial()
        make(state,"战士",name="桑叶")
        companion=make(state,"法师",role="companion",name="白露",spells=["通晓语言"])
        companion.update(concentration="隐形术",concentration_until=60)
        answer,refs=handbook.local_facts("同伴用仪式施放通晓语言要多久？",state)
        self.assertIn("白露",answer)
        self.assertIn("10 分钟 6 秒",answer)
        self.assertIn("隐形术",answer)
        self.assertEqual(len(refs),3)
        companion["inventory"].pop("法术书")
        answer,refs=handbook.local_facts("同伴用仪式施放通晓语言要多久？",state)
        self.assertIn("当前没有携带法术书",answer)
        self.assertIn("10 分钟 6 秒",answer)
        self.assertIn("phb:r114-1908",[h["id"] for h in refs])
        self.assertEqual(state["minutes"],0)

    def test_ritual_declaration_followed_by_question(self):
        for text in ("我念完侦测魔法的仪式。这里能感觉到什么？","我以仪式施放侦测魔法。"):
            self.assertTrue(handbook.explicit_action(text),text)
        for text in ("我可以翻开仪式书，念完侦测魔法的仪式吗？","如果我施放侦测魔法的仪式，会用掉法术位吗？",
                     "我先不念完仪式。","我翻开仪式书，念完侦测魔法的仪式要多久？"):
            self.assertFalse(handbook.explicit_action(text),text)

    def test_rule_mode_and_player_action(self):
        self.assertTrue(handbook.consultation("警觉专长有什么效果？"))
        self.assertTrue(handbook.explicit_action("我想为主角建卡，请按手册带我完成剩余步骤。"))
        self.assertFalse(handbook.consultation("我去问守卫他见过哪些人。"))

    def test_chat_about_current_sheet_does_not_reroute_actions(self):
        s=rules.initial()
        rules.apply(s,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"小钟"}])
        result=campaign.known_answer("我现在的力量调整值是多少？",s,{},[])
        ref,=result["evidence"]
        self.assertIn("[1]",result["fixed_reply"])
        self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        for label,bonus in (("智力","+2"),("力量","+0")):
            result=campaign.known_answer(f"我的{label}豁免加值是多少？",s,{},[])
            self.assertIn("豁免熟练加值 "+bonus,result["fixed_reply"])
            ref,=result["evidence"]
            self.assertEqual(ref["id"],"phb:p179-s2:1")
            self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        self.assertIn("1环",handbook.sheet_answer("我现在还剩几个法术位？",s))
        self.assertIn("护甲",handbook.sheet_answer("我的护甲等级是多少？",s))
        self.assertIn("小钟",handbook.sheet_answer("我可以施放哪些法术？",s))
        self.assertIsNone(handbook.sheet_answer("我用掉一个法术位施放法师护甲",s))
        self.assertIsNone(handbook.sheet_answer("如果卸甲，我的护甲等级是多少？",s))

    def test_source_verification_and_cache(self):
        hit={"id":"phb:x","title":"规则来源","text":"你的先攻获得+5加值。","kind":"phb"}
        bad={"answer":"你有六个法术位[1]","evidence":[{"id":"phb:x","quote":"六个法术位"}]}
        with self.assertRaises(ValueError):handbook.proof(bad["evidence"],[hit])
        good={"answer":"先攻增加5点[1]","evidence":[{"id":"phb:x","quote":"先攻获得+5加值"}]}
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,AIDM_RULE_CACHE=str(Path(t)/"answers.db")),patch.object(handbook,"query_hits",return_value=[hit]),patch.object(deepseek,"ask",side_effect=[good,{"ok":True}]) as api:
            for _ in range(2):
                msg,e=handbook.answer("查规则：警觉",{"party":{}},[])
                self.assertIn("5",msg);self.assertEqual(e[0]["title"],hit["title"])
            self.assertEqual(api.call_count,2)

    def test_mixed_invalid_citations_retry_before_review_and_cache(self):
        hit={"id":"phb:x","title":"测试条文","kind":"phb","text":"满足条件时，你的先攻检定获得 +5 加值。"}
        proof={"id":hit["id"],"quote":hit["text"]}
        good={"answer":"满足条件时先攻加五[1]。","evidence":[proof]}
        for bad in ({"answer":"先攻加六[1]。","evidence":[{**proof,"quote":"满足条件时…你的先攻检定获得 +6 加值。"}]},
                    {**good,"answer":"满足条件时先攻加五[1,9]。"}):
            bad["search"]=["先攻"]
            with self.subTest(bad=bad),tempfile.TemporaryDirectory() as t,patch.dict(os.environ,AIDM_RULE_CACHE=str(Path(t)/"answers.db")),patch.object(handbook,"query_hits",return_value=[hit]),patch.object(handbook.page_search,"reading_list",return_value=[]),patch.object(deepseek,"ask",side_effect=[bad,good,{"ok":True}]) as api:
                for _ in range(2):
                    answer,refs=handbook.answer("查规则：先攻加值的条件",{"party":{}},[])
                    self.assertIn("先攻加五",answer)
                    self.assertEqual([r["quote"] for r in refs],[hit["text"]])
                self.assertEqual([c.kwargs["stage"] for c in api.call_args_list],["查书答疑","查书答疑","核对规则"])

    def test_provider_account_error_can_still_read_local_book(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_RULE_CACHE=str(Path(tmp)/"q.sqlite3")):
            question="查规则：如果我睡着时遭遇突袭，警觉专长的哪项增益还能适用？"
            with patch.object(deepseek,"ask",side_effect=deepseek.AccountError("HTTP 402")) as service:
                simple,exact=handbook.answer("查规则：警觉专长有什么效果？",{"party":{}},[],offline_excerpt=False)
                self.assertIn("先攻",simple);self.assertTrue(exact);service.assert_not_called()
                prose,refs=handbook.answer(question,{"party":{}},[])
                with self.assertRaises(deepseek.AccountError):
                    handbook.answer(question,{"party":{}},[],offline_excerpt=False)
            self.assertIn("HTTP 402",prose);self.assertIn("先攻",prose)
            self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
            with patch.object(deepseek,"ask",side_effect=AssertionError):
                prose,refs=handbook.answer("查看原文：警觉专长",{"party":{}},[])
                self.assertIn("先攻",prose)

    def test_hidden_table_and_progress(self):
        state=rules.initial()
        rules.apply(state,[{"op":"create","race":"人类","class":"战士","name":"秋","background":"士兵"}],[])
        weather=library.lookup("天气 Weather",["dmg"],1)[0]
        with patch("engine.checks.dice",return_value=17):
            visible=rules.apply(state,[{"op":"book_table","source":weather["id"],"table":"风","hidden":True}],[weather])
        self.assertFalse(visible);self.assertIn("微风",state["rolls"][-1]["result"])
        with self.assertRaises(ValueError):
            rules.apply(state,[{"op":"book_progress","name":"假进度","unit":"点","delta":4,"reason":"声称","source":weather["id"],"quote":"根本不存在的句子"}],[weather])

    def test_citations_for_spell_titles_and_distinct_table_rows(self):
        from books.catalog import spell_details
        library.prepare()
        self.assertTrue(set(spell_details())<=handbook._spell_index(library._ready).keys())
        refs=handbook.spell_references("完全变形术和变形术在持续时间上有什么区别")
        self.assertEqual({r["start"] for r in refs},{266,283})
        raw={"id":"phb:x","kind":"phb","title":"测试表","text":"2nd 最初效果\n一些其他行\n17th 额外次数"}
        reply={"answer":"两级起可用[1]。","evidence":[{"id":"phb:x","quote":"2nd 最初效果……17th 额外次数"}]}
        with patch.object(handbook,"query_hits",return_value=[raw]),patch.object(deepseek,"ask",side_effect=[reply,{"ok":True}]):
            answer,evidence=handbook._answer("查规则：职业表",{},[])
        self.assertEqual([e["quote"] for e in evidence],["2nd 最初效果","17th 额外次数"])
        self.assertIn("[1][2]",answer)

    def test_generic_story_spell_records_and_expires_a_scene_fact(self):
        from dm import spell_case
        s=rules.initial()
        rules.apply(s,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"小钟","spells":["油腻术"],"prepared":["油腻术"]}])
        s["scene_location"]="店铺"
        ref=handbook.spell_references("油腻术")[0]
        ctx={"输入":"施放油腻术到空地","近期对话":[],"当前地点":"店铺","权威角色与战局":s}
        plan={"ops":[{"op":"cast","spell":"油腻术"}],"verified":[{"id":ref["id"],"quote":"持续时间：1 分钟"}]}
        row={"spell":"油腻术","subject":"木盒旁的油腻术","lasting":True,"end":"一分钟后","trigger":"在范围内","resolution":"空地被油脂覆盖。",
             "rule_quote":"光滑的油脂以该点为中心覆盖一处 10 尺的方状区域。"}
        with patch.object(deepseek,"ask",return_value={"ok":True,"decisions":[row]}):
            spell_case.adjudicate(ctx,plan,[("油腻术",ref)])
        rules.apply(s,plan["ops"],[ref])
        effect=s["book_bindings"]["木盒旁的油腻术/油腻术"]
        self.assertAlmostEqual(effect["until"]-effect["start"],1);self.assertEqual(effect["place"],"店铺")
        rules.clock(s,2)
        self.assertFalse(s["book_bindings"]);self.assertEqual(s["book_history"][-1]["ended"],effect["until"])

    def test_explicit_spell_limit_returns_a_witnessed_rule_before_spending(self):
        import copy
        from dm import spell_case
        s=rules.initial()
        rules.apply(s,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"小钟","spells":["法师之手"]}])
        ref=handbook.spell_references("法师之手")[0]
        ctx={"输入":"我要用法师之手举起这块30磅的石头。","近期对话":[],"当前地点":"店铺","世界档案":[],
             "资料摘录":[ref],"权威角色与战局":s,"先查书":True}
        p={"ops":[{"op":"cast","spell":"法师之手"}],"evidence":[{"id":ref["id"],"quote":"一只漂浮的幽灵手出现在施法距离内你指定的一点。"}]}
        verdict={"ok":False,"status":"forbidden","spell":"法师之手","rule_quote":"也不能激活魔法物品或承载超过10磅重的物质。",
                 "issue":"法师之手最多承载10磅，这块石头重30磅。"}
        old=copy.deepcopy(s)
        with patch("dm.planning.plan_ops",return_value=p),patch.object(deepseek,"ask",return_value=verdict):
            plan,state,out,rolls=campaign.apply_plan(ctx,s,[ref])
            draft=director.resolve(ctx,plan,out,rolls,state)
        self.assertEqual(state,old)
        self.assertFalse(plan["ops"])
        self.assertIn("10磅",draft["observations"])
        self.assertIn(plan["verified"][0]["quote"],ref["text"])
        from app import get_reference
        entry=get_reference(plan["verified"][0]["clause_id"])
        self.assertEqual(entry["full_id"],ref["id"])
        self.assertIn(plan["verified"][0]["quote"],entry["text"])
        with self.assertRaises(ValueError):spell_case.exact_clause(ref,"能举起300磅")

    def test_special_spell_judge_gets_actual_target_and_recorded_distance(self):
        from dm import spell_case
        s=rules.initial()
        rules.apply(s,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"小钟"},
                       {"op":"spawn","id":"bone","monster":"骷髅"},{"op":"spawn","id":"other","monster":"地精"}])
        s["scene_location"]="桥边"
        s["scene_positions"]={"桥边":{"hero":0,"bone":25}}
        units=spell_case.nearby_units(s,[{"actor":"hero","target":"bone"}])
        self.assertEqual(set(units),{"bone"})
        self.assertEqual(units["bone"]["距施法者尺"],25)
        self.assertIn(units["bone"]["类别"],{"不死生物","亡灵"})
        self.assertIn("中毒",units["bone"]["免疫"])

    def test_omitted_spell_quote_recovers_from_the_original_without_replanning(self):
        from dm import spell_case
        ref=handbook.spell_references("法师之手")[0]
        clause=next(s for s in spell_case.rule_sentences(ref) if "未上锁" in s)
        with patch.object(deepseek,"ask",side_effect=AssertionError):
            evidence=spell_case.decision_clause(ref,{"resolution":"可以打开一扇未上锁的门或容器。"},"我掀开木匣。")
        self.assertEqual(evidence["quote"],clause)
        idx=spell_case.rule_sentences(ref).index(clause)+1
        with patch.object(deepseek,"ask",return_value={"index":idx}) as reviewer:
            recovered=spell_case.decision_clause(ref,{"resolution":"盖子可以掀开。"},"我掀开木匣。")
        reviewer.assert_called_once()
        self.assertEqual(recovered["quote"],clause)

    def test_empty_plan_for_conditional_cast_never_creates_the_hand_or_advances_time(self):
        s=rules.initial()
        rules.apply(s,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"小钟","spells":["法师之手"]}])
        ref=handbook.spell_references("法师之手")[0]
        ctx={"输入":"我让法师之手抬十八磅的砝码，做不到就不施法。","世界档案":[],"资料摘录":[ref],"近期对话":[],
             "权威角色与战局":s,"当前地点":"木屋","先查书":True}
        answer={"status":"blocked","rule_quote":"也不能激活魔法物品或承载超过10磅重的物质。","issue":"砝码超过法师之手十磅的承载上限。"}
        with patch("dm.planning.plan_ops",return_value={"ops":[]}),patch.object(deepseek,"ask",return_value=answer) as reviewer:
            plan,after,out,rolls=campaign.apply_plan(ctx,s,[ref])
            draft=director.resolve(ctx,plan,out,rolls,after)
        self.assertEqual(reviewer.call_count,1)
        self.assertEqual((draft["minutes"],after["minutes"],after.get("book_bindings",{})),(0,0,{}))
        self.assertIn("10磅",draft["observations"])

    def test_conditional_rejection_preserves_an_existing_spell_and_quotes_its_actual_limit(self):
        from dm import spell_case
        s=rules.initial()
        rules.apply(s,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"小钟","spells":["法师之手"]}])
        s["book_bindings"]={"盒边/法师之手":{"name":"法师之手","subject":"盒边","until":1}}
        s["party"]["hero"]["concentration"]="无声幻影"
        result={"status":"blocked","issue":"砝码太重。施法会打断别的专注。",
                "rule_quote":"也不能激活魔法物品或承载超过10磅重的物质。"}
        ctx={"输入":"我让法师之手举起十八磅砝码，做不到就不动它。","世界档案":[]}
        with patch.object(deepseek,"ask",return_value=result):
            plan=spell_case.empty_cast(ctx,s)
        self.assertNotIn("打断",plan["declined_spell"])
        self.assertEqual(s["party"]["hero"]["concentration"],"无声幻影")
        self.assertEqual(s["book_bindings"]["盒边/法师之手"]["until"],1)

    def test_limit_notice_adds_the_printed_range_and_explains_a_finite_list(self):
        from dm import spell_case
        ref=handbook.spell_references("隐形仆役")[0]
        evidence=spell_case.exact_clause(ref,"出现在施法距离内一处未被占据空间的地面上。")
        explanation=spell_case.declined_text("隐形仆役",evidence,"blocked","距离不够。会失去专注。",ref,"我想在九十尺外造一个仆役。")
        self.assertIn("60 尺",explanation)
        self.assertNotIn("失去专注",explanation)
        ref=handbook.spell_references("魔法伎俩")[0]
        evidence=spell_case.exact_clause(ref,"你创造一个巴掌大小的非魔法小玩意或一个虚幻图像")
        explanation=spell_case.declined_text("魔法伎俩",evidence,"blocked","",ref,"我要把黄铜永久变成白银。")
        self.assertIn("永久改变超出",explanation)

    def test_reader_can_correct_citation_numbers_without_changing_prose(self):
        hits=[{"id":f"phb:{i}","kind":"phb","title":"规则","text":line} for i,line in enumerate(("法术持续一分钟。","此术不消耗金币。"),1)]
        reply={"answer":"此术不消耗金币[1]。","evidence":[{"id":h["id"],"quote":h["text"]} for h in hits]}
        verdict={"ok":True,"citations":[{"text":"此术不消耗金币[1]","ids":[2]}]}
        with patch.object(handbook,"query_hits",return_value=hits),patch.object(deepseek,"ask",side_effect=[reply,verdict]):
            self.assertEqual(handbook._answer("查规则：费用",{},[])[0],"此术不消耗金币[2]。")

    def test_object_spell_survives_a_complete_chat_turn_and_reload(self):
        import uuid
        ref=handbook.spell_references("光亮术")[0]
        prompt="我使用材料包触碰石子，施放光亮术，然后把它留在窗台。"
        responses={
            "分流与检索词":{"mode":"行动","searches":[{"kind":"phb","q":"光亮术"}],"recall":"窗台石子","claims":[]},
            "规则裁定":{"ops":[{"op":"cast","spell":"光亮术","target":"窗台石子"}],
                    "evidence":[{"id":ref["id"],"quote":"持续时间：1 小时"}]},
            "特殊法术裁定":{"ok":True,"decisions":[{"spell":"光亮术","resolution":"石子照亮周围。","subject":"窗台石子",
                    "trigger":"没有遮盖时照亮四周","end":"一小时或再次施放","lasting":True}]},
            "场景与记忆":{"observations":"石子照亮了窗台。","location":"钟楼","minutes":0.1,"memories":[]},
            "结算复核":{"ok":True}}
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"turn.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                s,w=campaign.game(db)
                rules.apply(s,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"小钟","spells":["光亮术"]}])
                w["location"]="钟楼"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
            with patch.object(deepseek,"ask",side_effect=lambda *args,**kw: responses[kw["stage"]]):
                message=campaign.run(str(uuid.uuid4()),prompt)["messages"][-1]
            self.assertIn("窗台",message["text"]);self.assertEqual(message["evidence"][0]["id"],ref["id"])
            campaign.init()
            with campaign.connection() as db:
                s,w=campaign.game(db)
                lights=rules.exploration_magic.context(s,w["location"])["照明"]
                self.assertEqual([(b["中心"],b["到期分钟"]) for b in lights],[("窗台石子",60.1)])

    def test_magic_item_requires_inventory_and_attunement(self):
        state=rules.initial()
        rules.apply(state,[{"op":"create","race":"人类","class":"战士","name":"秋","background":"士兵"}],[])
        ring=library.lookup("防御戒指 Ring of Protection",["dmg"],1)[0]
        op={"op":"attune","item":"防御戒指","source":ring["id"]}
        with self.assertRaises(ValueError):rules.apply(state,[op],[ring])
        state["party"]["hero"]["inventory"]["防御戒指"]=1
        ac=state["party"]["hero"]["ac"]
        rules.apply(state,[{**op,"op":"wear_magic"},op],[ring])
        c=state["party"]["hero"]
        self.assertEqual(book_actions.magic_bonus(c,"AC"),1)
        self.assertEqual(c["ac"],ac+1)
        self.assertEqual(state["minutes"],60)
        with self.assertRaises(ValueError):rules.apply(state,[op],[ring])

    def test_campaign_translations_find_the_matching_dmg_item(self):
        for name,heading in (("跑跳之靴","Boots of Striding and Springing"),
                             ("隐形药水","Potion of Invisibility")):
            with self.subTest(item=name):
                hit=library.lookup(name,["dmg"],1)[0]
                self.assertIn(heading,hit["title"])

    def test_campaign_staves_recharge_at_their_own_time(self):
        for item,mode,boundary in (("蜘蛛法杖","dusk",720),("防护法杖","dawn",1440)):
            with self.subTest(item=item):
                source=library.lookup(item,limit=1)[0]
                state=rules.initial()
                base=dict(item=item,source=source["id"])
                regen=dict(op="charges",mode=mode,**base)
                rules.apply(state,[dict(op="create",race="人类",name="秋",background="士兵",**{"class":"战士"}),
                                   dict(op="item",item=item,quantity=1,reason="测试宝藏"),
                                   dict(op="attune",**base)], [source])
                state["minutes"]=boundary-1
                rules.apply(state,[dict(op="charges",amount=8,**base)],[source])
                with self.assertRaises(ValueError):rules.apply(state,[regen],[source])
                state["minutes"]=boundary
                with self.assertRaises(ValueError):
                    rules.apply(state,[{**regen,"mode":"dawn" if mode=="dusk" else "dusk"}],[source])
                with patch("engine.checks.dice",return_value=2):
                    rules.apply(state,[regen],[source])
                self.assertEqual(state["party"]["hero"]["item_charges"][item]["remaining"],8)
                with self.assertRaises(ValueError):rules.apply(state,[regen],[source])

    def test_unattuned_spider_staff_recovers_at_dusk_but_cannot_spend(self):
        item="蜘蛛法杖"
        hit=library.lookup(item,["campaign"],1)[0]
        state=rules.initial()
        rules.apply(state,[dict(op="create",name="秋",race="人类",background="士兵",**{"class":"战士"}),
                           dict(op="item",item=item,quantity=1,reason="洞中拾得")])
        card=state["party"]["hero"]
        card["item_charges"]={item:{"remaining":0,"max":10,"day":-1}}
        op=dict(op="charges",item=item,source=hit["id"])
        state["minutes"]=720
        with patch("engine.checks.dice",return_value=3):
            out=rules.apply(state,[dict(op,mode="dusk")],[hit])
        self.assertTrue(any("7/10" in line for line in out))
        with self.assertRaisesRegex(ValueError,"同调"):
            rules.apply(state,[dict(op,amount=1)],[hit])
        with self.assertRaisesRegex(ValueError,"新的黄昏"):
            rules.apply(state,[dict(op,mode="dusk")],[hit])

    def test_travel_across_dusk_and_dawn_recovers_carried_items(self):
        state=rules.initial()
        rules.apply(state,[dict(op="create",name="秋",race="人类",background="士兵",**{"class":"战士"})])
        card=state["party"]["hero"]
        items={"蜘蛛法杖":10,"防护法杖":10,"魔法飞弹魔杖":7}
        card["inventory"].update(dict.fromkeys(items,1))
        card["item_charges"]={name:dict(remaining=0,max=cap) for name,cap in items.items()}
        state["minutes"]=719
        out=[]
        with patch("engine.checks.dice",return_value=2) as die:
            rules.clock(state,1,out)
            self.assertEqual([c["remaining"] for c in card["item_charges"].values()],[6,0,0])
            rules.clock(state,720,out)
            self.assertEqual([c["remaining"] for c in card["item_charges"].values()],[6,6,3])
            rules.clock(state,1,out)
            self.assertEqual(die.call_count,3)
        self.assertTrue(any("蜘蛛法杖·黄昏充能恢复" in line for line in out))

    def test_staff_left_in_courtyard_recovers_before_pickup(self):
        state=rules.initial()
        rules.apply(state,[dict(op="create",name="秋",race="人类",background="士兵",**{"class":"战士"})])
        item="防护法杖"
        state.update(minutes=1439,scene_location="客栈",ground_items=[
            dict(item=item,quantity=1,position=0,location="庭院",magical=True,
                 item_charge=dict(remaining=2,max=10,day=0))])
        out=[]
        with patch("engine.checks.dice",return_value=3) as die:
            rules.clock(state,1,out)
            die.assert_called_once_with(6)
        self.assertFalse(any(item in line for line in out))
        self.assertFalse(any(item in row["text"] for row in state["rolls"]))
        state["scene_location"]="庭院"
        state["scene_positions"]={"庭院":{"hero":0}}
        rules.apply(state,[dict(op="pickup",item=item)])
        self.assertEqual(state["party"]["hero"]["item_charges"][item]["remaining"],9)
        self.assertFalse(state["ground_items"])

    def test_chat_reads_remaining_item_charges_from_save(self):
        from uuid import uuid4
        item="蜘蛛法杖"
        source=library.lookup(item,limit=1)[0]
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"turn.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                state,_=campaign.game(db)
                rules.apply(state,[dict(op="create",race="人类",name="秋",background="士兵",**{"class":"战士"}),
                                   dict(op="item",item=item,quantity=1,reason="测试宝藏"),
                                   dict(op="attune",item=item,source=source["id"]),
                                   dict(op="charges",amount=2,item=item,source=source["id"])],[source])
                db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            with patch.object(deepseek,"ask",side_effect=AssertionError("角色卡查询无需模型")):
                msg=campaign.run(str(uuid4()),"我的蜘蛛法杖还剩几次充能？")["messages"][-1]
                combined=campaign.run(str(uuid4()),"我的蜘蛛法杖还剩几次充能，什么时候恢复？")["messages"][-1]
                self.assertIn("8 / 10",combined["text"])
                self.assertIn("黄昏",combined["text"])
                absent=campaign.run(str(uuid4()),"我的防护法杖还有几点充能？")["messages"][-1]
                self.assertIn("背包里没有防护法杖",absent["text"])
            self.assertIn("秋的蜘蛛法杖剩余 8 / 10",msg["text"])
            with campaign.connection() as db:
                saved,_=campaign.game(db)
                self.assertEqual(saved["party"]["hero"]["item_charges"][item]["remaining"],8)

    def test_defense_staff_requires_both_attunement_and_a_hand_for_ac(self):
        item="防护法杖"
        source=library.lookup(item,limit=1)[0]
        self.assertIn("护甲等级获得+1",source["text"])
        state=rules.initial()
        rules.apply(state,[dict(op="create",race="人类",name="秋",background="士兵",**{"class":"战士"}),
                           dict(op="item",item=item,quantity=1,reason="测试宝藏"),
                           dict(op="equip",main=item)])
        base=state["party"]["hero"]["ac"]
        rules.apply(state,[dict(op="attune",item=item,source=source["id"])],[source])
        sheet=campaign.public_party(state)["hero"]
        self.assertEqual(sheet["ac"],base+1)
        staff=next(row for row in sheet["equipment_view"]["items"] if row["name"]==item)
        self.assertEqual((staff["category"],staff["equipped"]),("武器",["主手"]))
        self.assertIn("1d8",staff["properties"])
        rules.apply(state,[dict(op="equip",main="")])
        self.assertEqual(state["party"]["hero"]["ac"],base)

    def test_defense_staff_self_cast_requires_a_legal_caster_and_target(self):
        item="防护法杖"
        hit=library.lookup(item,["campaign"],1)[0]
        base=dict(item=item,source=hit["id"])
        for job in ("法师","战士"):
            state=rules.initial()
            rules.apply(state,[dict(op="create",race="人类",name="秋",background="智者",**{"class":job}),
                               dict(op="item",item=item,quantity=1,reason="测试宝藏"),
                               dict(op="equip",main=item)])
            cast=dict(op="staff_self_armor",**base)
            with self.assertRaisesRegex(ValueError,"同调"):rules.apply(state,[cast],[hit])
            rules.apply(state,[dict(op="attune",**base)],[hit])
            if job=="战士":
                with self.assertRaisesRegex(ValueError,"职业法术列表"):rules.apply(state,[cast],[hit])
            else:
                card=state["party"]["hero"]
                card["armor"]="皮甲"
                with self.assertRaisesRegex(ValueError,"着甲"):rules.apply(state,[cast],[hit])
                self.assertNotIn(item,card.get("item_charges",{}))
                card["armor"]=""
                rules.apply(state,[dict(op="equip",main="")])
                with self.assertRaisesRegex(ValueError,"手持"):rules.apply(state,[cast],[hit])

    def test_companion_staff_cast_needs_permission_and_touch(self):
        item="防护法杖"
        hit=library.lookup(item,["campaign"],1)[0]
        state=rules.initial()
        for actor in ("hero","companion"):
            rules.apply(state,[dict(op="create",actor=actor,name=actor,race="人类",background="智者",**{"class":"法师"})])
        rules.apply(state,[dict(op="item",actor="companion",item=item,quantity=1,reason="测试宝藏"),
                           dict(op="attune",actor="companion",item=item,source=hit["id"]),
                           dict(op="equip",actor="companion",main=item)],[hit])
        op=dict(op="staff_mage_armor",actor="companion",target="hero",willing_targets=["hero"],item=item,source=hit["id"])
        with self.assertRaisesRegex(ValueError,"愿意"):
            rules.apply(state,[op],[hit],user_request="同伴举起防护法杖。")
        prompt="我请同伴用防护法杖给我施放法师护甲。"
        places=state.setdefault("scene_positions",{}).setdefault(rules.divination.scene(state),{})
        places["companion"]=10
        self.assertIn("触碰",campaign.staff_armor_reply(prompt,state,{})["fixed_reply"])
        self.assertNotIn(item,state["party"]["companion"].get("item_charges",{}))
        places["companion"]=5
        self.assertIn("9/10",campaign.staff_armor_reply(prompt,state,{})["fixed_reply"])
        self.assertEqual(state["party"]["hero"]["effects"][-1]["caster"],"companion")

    def test_recovered_staff_final_charges_resolve_on_the_actual_wand(self):
        from copy import deepcopy
        state=rules.initial()
        item="防护法杖"
        hit=library.lookup(item,["campaign"],1)[0]
        rules.apply(state,[dict(op="create",race="人类",name="秋",background="智者",**{"class":"法师"})])
        state["scene_location"]="庭院"
        state["scene_positions"]={"庭院":{"hero":0}}
        state["ground_items"]=[{"item":item,"quantity":1,"location":"庭院","position":0,"magical":True,
                                "item_charge":{"remaining":2,"max":10,"day":0}}]
        rules.apply(state,[dict(op="pickup",item=item),dict(op="equip",main=item),
                           dict(op="attune",item=item,source=hit["id"])],[hit])
        self_cast=deepcopy(state)
        reply=campaign.staff_armor_reply("我用防护法杖施放法师护甲。",self_cast,{})
        self.assertIn("1/10",reply["fixed_reply"])
        self.assertEqual(self_cast["party"]["hero"]["effects"][-1]["name"],"法师护甲")
        for face in (1,2):
            trial=deepcopy(state)
            before=trial["party"]["hero"]
            with self.subTest(face=face),patch("engine.checks.dice",return_value=face):
                reply=campaign.staff_armor_reply("我用防护法杖施放护盾术。",trial,{})
                card=trial["party"]["hero"]
                self.assertIn("充能耗尽",reply["fixed_reply"])
                self.assertTrue(any("最后一次充能" in row["quote"] and row["quote"] in hit["text"]
                                    for row in reply["evidence"]))
                self.assertEqual(card["slots"],before["slots"])
                self.assertEqual(card["inventory"].get(item,0),int(face!=1))
                self.assertEqual(item in card["attuned"],face!=1)
                self.assertEqual(card["ac"],before["ac"]+5-int(face==1))
                if face==1:self.assertNotIn(item,card["item_charges"])
                else:self.assertEqual(card["item_charges"][item]["remaining"],0)

    def test_staff_shield_spends_charges_and_expires(self):
        state=rules.initial()
        item="防护法杖"
        hit=library.lookup(item,["campaign"],1)[0]
        rules.apply(state,[dict(op="create",race="人类",name="秋",background="智者",**{"class":"法师"}),
                           dict(op="item",item=item,quantity=1,reason="测试宝藏"),
                           dict(op="equip",main=item),dict(op="attune",item=item,source=hit["id"])],[hit])
        card=state["party"]["hero"]
        ac,slots=card["ac"],card["slots"].copy()
        receipt=campaign.staff_armor_reply("我用防护法杖施放护盾术。",state,{})
        self.assertIn("8/10",receipt["fixed_reply"])
        card=state["party"]["hero"]
        self.assertEqual((card["ac"],card["slots"]),(ac+5,slots))
        rules.clock(state,.1)
        self.assertEqual(card["ac"],ac)
        rules.apply(state,[dict(op="spawn",id="g",monster="地精")])
        with patch("engine.checks.dice",side_effect=[20,1]):
            rules.apply(state,[dict(op="start_combat",actors=["hero","g"])])
        prompt="我用防护法杖施放护盾术。"
        self.assertIn("6/10",campaign.staff_armor_reply(prompt,state,{})["fixed_reply"])
        budget=rules.turn_budget(state,"hero")
        self.assertEqual((budget["action"],budget["reaction"]),(0,1))
        self.assertIn("行动已用",campaign.staff_armor_reply(prompt,state,{})["fixed_reply"])
        rules.apply(state,[dict(op="turn")])
        self.assertEqual(state["party"]["hero"]["ac"],ac+5)
        self.assertIn("还未轮到",campaign.staff_armor_reply(prompt,state,{})["fixed_reply"])
        rules.apply(state,[dict(op="turn")])
        card=state["party"]["hero"]
        self.assertEqual((card["ac"],card["slots"],card["item_charges"][item]["remaining"]),(ac,slots,6))

    def test_adventure_item_questions_open_only_item_rules(self):
        import app
        for item,time,spell in (("蜘蛛法杖","黄昏","蛛网术"),("防护法杖","黎明","护盾术"),("魔法飞弹魔杖","黎明","魔法飞弹")):
            for question,expected in (("什么时候恢复充能？",time),("能施放哪些法术？",spell)):
                reply,refs=handbook.local_facts(item+question)
                self.assertIn(expected,reply)
                self.assertIn(refs[0]["quote"],app.get_reference(refs[0]["id"])["text"])
        with self.assertRaises(app.HTTPException) as denied:app.get_reference("campaign:L1168")
        self.assertEqual(denied.exception.status_code,404)
        self.assertIsNone(handbook.staff_rules("我用蜘蛛法杖施放蛛网术。"))

    def test_named_adventure_appendix_requests(self):
        for name in ("+1 护甲","+1 武器","跑跳之靴","食人魔力量护手","飞行药水","治疗药水","隐形药水",
                     "活力药水","防护戒指","法术卷轴","蜘蛛法杖","防护法杖","魔法飞弹魔杖","Staff of Defense"):
            with self.subTest(name=name):
                body,refs=handbook.named_reading("查看战役附录里的《"+name+"》原文")
                self.assertIn(name,body.splitlines()[0])
                self.assertEqual(body,library.read(refs[0]["id"])["text"])
        self.assertEqual(handbook.named_reading("查看战役附录里的宝藏原文")[1],[])

    def test_healing_potion_chat_is_saved_and_retry_is_idempotent(self):
        from uuid import uuid4
        item="治疗药水"
        prompt="我喝下一瓶治疗药水。"
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"game.db")):
            campaign.init()
            with campaign.connection() as db:
                state,_=campaign.game(db)
                rules.apply(state,[dict(op="create",name="秋",race="人类",background="士兵",**{"class":"战士"}),
                                   dict(op="item",item=item,quantity=1,reason="测试物资")])
                card=state["party"]["hero"]
                card["hp"]=card["max_hp"]-2
                db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            turn=str(uuid4())
            with patch.object(deepseek,"ask",side_effect=AssertionError("药水在本地结算")):
                first=campaign.run(turn,prompt)["messages"][-1]
                self.assertIn("2d4+2",first["text"])
                self.assertIn("实际恢复 2 点生命值",first["text"])
                self.assertIn("超过上限",first["text"])
                self.assertEqual(campaign.run(turn,prompt)["messages"][-1],first)
                self.assertIn("背包",campaign.run(str(uuid4()),prompt)["messages"][-1]["text"])
            with campaign.connection() as db:
                saved=campaign.game(db)[0]["party"]["hero"]
                self.assertEqual((saved["hp"],saved["inventory"][item]),(saved["max_hp"],0))

    def test_potion_grades_use_their_own_inventory_and_table_row(self):
        state=rules.initial()
        rules.apply(state,[dict(op="create",name="秋",race="人类",background="士兵",**{"class":"战士"})])
        for grade,expr in (("高等","4d4+4"),("强效","8d4+8"),("极效","10d4+20")):
            item=grade+"治疗药水"
            prompt="我喝下一瓶"+item+"。"
            rules.apply(state,[dict(op="item",item=item,quantity=1,reason="测试物资")])
            rows=campaign.public_party(state)["hero"]["equipment_view"]["items"]
            entry=next(row for row in rows if row["name"]==item)
            self.assertEqual(entry["potion_source"],"dmg:r140-923")
            self.assertIn(expr,entry["detail"])
            result=campaign.potion_reply(prompt,state,{})
            self.assertIn(expr,result["fixed_reply"])
            self.assertIn(item,result["evidence"][0]["quote"])
            self.assertIn(expr,result["evidence"][0]["quote"])
            self.assertEqual(state["party"]["hero"]["inventory"][item],0)
            self.assertIn("背包",campaign.potion_reply(prompt,state,{})["fixed_reply"])

    def test_administer_healing_potion_to_dying_ally(self):
        state=rules.initial()
        for key in ("hero","companion"):
            rules.apply(state,[dict(op="create",actor=key,name=key,race="人类",background="士兵",**{"class":"战士"})])
        rules.apply(state,[dict(op="item",item="治疗药水",quantity=1,reason="测试物资"),dict(op="spawn",id="g",monster="地精")])
        with patch("engine.checks.dice",side_effect=[20,10,1]):
            rules.apply(state,[dict(op="start_combat",actors=["hero","companion","g"],positions={"hero":0,"companion":10,"g":20})])
        ally=state["party"]["companion"]
        ally.update(hp=0,status="dying",death_fail=2)
        prompt="我给同伴喂一瓶治疗药水。"
        self.assertIn("接触",campaign.potion_reply(prompt,state,{})["fixed_reply"])
        self.assertEqual(rules.turn_budget(state,"hero")["action"],1)
        state["combat"]["positions"]["companion"]=5
        receipt=campaign.potion_reply(prompt,state,{})
        self.assertIn("2d4+2",receipt["fixed_reply"])
        self.assertIn("已脱离濒死",receipt["fixed_reply"])
        self.assertIn("phb:p153",[ref["id"] for ref in receipt["evidence"]])
        ally=state["party"]["companion"]
        self.assertGreater(ally["hp"],0)
        self.assertEqual((ally["status"],ally["death_fail"]),("alive",0))
        self.assertEqual(state["party"]["hero"]["inventory"]["治疗药水"],0)
        self.assertEqual(rules.turn_budget(state,"hero")["action"],0)

    def test_campaign_staves_last_charge(self):
        for item in ("蜘蛛法杖","防护法杖"):
            for face in (1,2):
                with self.subTest(item=item,face=face):
                    source=library.lookup(item+"有几次充能",limit=1)[0]
                    self.assertEqual(source["kind"],"campaign")
                    state=rules.initial()
                    rules.apply(state,[dict(op="create",race="人类",name="秋",background="士兵",**{"class":"战士"}),
                                       dict(op="item",item=item,quantity=1,reason="测试宝藏")])
                    base=dict(item=item,source=source["id"])
                    rules.apply(state,[dict(op="attune",**base)],[source])
                    with patch("engine.checks.dice",return_value=face) as roll:
                        rules.apply(state,[dict(op="charges",amount=10,**base)],[source])
                    roll.assert_called_once_with(20)
                    card=state["party"]["hero"]
                    self.assertEqual(card["inventory"][item],int(face!=1))
                    self.assertEqual(item in card["attuned"],face!=1)
                    if face==1:self.assertNotIn(item,card["item_charges"])
                    else:self.assertEqual(card["item_charges"][item]["remaining"],0)

    def test_campaign_ring_keeps_loot_name_and_uses_dmg_rules(self):
        item="防护戒指"
        ring=library.lookup(item,["dmg"],1)[0]
        self.assertIn("Ring of Protection",ring["title"])
        state=rules.initial()
        rules.apply(state,[dict(op="create",race="人类",name="秋",background="士兵",**{"class":"战士"})])
        ac=state["party"]["hero"]["ac"]
        op=dict(op="attune",item=item,source=ring["id"])
        with self.assertRaisesRegex(ValueError,"背包"):rules.apply(state,[op],[ring])
        rules.apply(state,[dict(op="item",item=item,quantity=1,reason="从科斯特帐篷里的珠宝盒取得")])
        from dm import player_catalog
        carried=player_catalog.view(state["party"]["hero"])["equipment_view"]["items"]
        self.assertEqual(next(row for row in carried if row["name"]==item)["item_source"],ring["id"])
        rules.apply(state,[op,{**op,"op":"wear_magic"}],[ring])
        card=state["party"]["hero"]
        self.assertEqual(card["ac"],ac+1)
        self.assertEqual(book_actions.magic_bonus(card,"save"),1)
        self.assertEqual(card["inventory"][item],1)
        card["inventory"]["防御戒指"]=1
        with self.assertRaisesRegex(ValueError,"同调"):rules.apply(state,[{**op,"item":"防御戒指"}],[ring])

    def test_npc_and_campaign_across_detour(self):
        w=director.fresh_world()
        hook=worldbook.anchors("启程",w)[0]
        self.assertEqual(hook["kind"],"campaign")
        ctx={"资料摘录":[hook]}
        npc={"name":"落叶","aliases":["旧钟匠"],"field":"承诺","subject":"修钟","fact":"三天后送回铜钟","cause":"接受修理委托","source":"现场"}
        for day in range(70):
            draft={"observations":"钟铺打烊了。","minutes":1440,"location":"东街","memories":[],"npc_updates":[npc] if day==0 else [],
                   "storyline":{"id":hook["id"] if not day else "","route":"主线" if not day else "支线","cause":"接受开场委托"}}
            worldbook.validate(draft,ctx); director.remember(w,draft,1440,str(day))
        recalled=worldbook.recall(w,"旧钟匠")
        self.assertIn("三天后送回铜钟",str(recalled))
        self.assertEqual(len(w["story"]),1)
        self.assertIn(hook["id"],[h["id"] for h in worldbook.anchors("重返旧路",w)])

if __name__=="__main__":unittest.main()

