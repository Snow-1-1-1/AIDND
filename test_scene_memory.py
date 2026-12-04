import unittest
from unittest.mock import patch

import deepseek
import director
import worldbook
import rules
from test_rules import make


class SceneMemoryTests(unittest.TestCase):
    def test_hearing_review_keeps_full_settlement_for_mixed_turn(self):
        hearing=[{"角色":"青苔","听见巨响":True}]
        for extra in ("","然后买一根绳子"):
            ctx={"输入":"我问青苔听见什么，顺便看看他的表情。"+extra}
            with patch.object(deepseek,"ask",return_value={"ok":True}) as api:
                director._review_scene(ctx,{},[],{},{"observations":"青苔点头说听见雷声。"},hearing=hearing)
            payload=api.call_args.args[1]
            self.assertEqual(payload["用户本轮行动"],ctx["输入"])
            self.assertEqual(payload["个人听闻记录"],hearing)
            self.assertEqual("结算后行囊" in payload,bool(extra))

    def test_hearing_review_rejects_added_location_and_tremor(self):
        ctx={"输入":"你听到什么？"}
        for line in ("青苔说：“就在头顶炸开。”","青苔说：“我脚下都震了一下。”"):
            with self.subTest(line=line),patch.object(deepseek,"ask",side_effect=AssertionError("本地核对")):
                with self.assertRaisesRegex(ValueError,"个人听闻"):
                    director._review_scene(ctx,{},[],{},{"observations":line},hearing=[{"角色":"青苔","听见巨响":True}])
        draft={"observations":"铜耳说：“我听见的是别的——很轻的一声，像铜片磕了一下。”"}
        with self.assertRaisesRegex(ValueError,"另一种声音"):
            director._review_scene(ctx,{},[],{},draft,hearing=[{"角色":"铜耳","听见巨响":False}])

    def test_nearby_shop_protocol_keeps_the_npc_and_full_scene(self):
        import town_visit
        state=rules.initial();make(state)
        text="我到货栈旁边的小铺看看橱窗，问铺主该怎么称呼。就看和聊，不买东西。"
        ctx=director.context(text,[],state,{**director.fresh_world(),"location":"无冬城货栈"},[],"")
        self.assertTrue(town_visit.fits(ctx))
        with patch("deepseek.ask",return_value={"ops":[]}) as api:
            director.plan_ops(ctx)
        self.assertIn(town_visit.PROTOCOL,api.call_args.args[0])
        self.assertEqual(api.call_args.args[1]["世界档案"],ctx["世界档案"])
        for addition in ("我想买灯油。","趁机偷一盏。","如果有守卫就绕路。","用侦测魔法查店员。","沿街跟踪店主。"):
            self.assertFalse(town_visit.fits({**ctx,"输入":text+addition}))
        self.assertFalse(town_visit.fits({**ctx,"当前地点":"地精洞穴"}))
        self.assertFalse(town_visit.fits({**ctx,"无法执行的部分":{"物品":"王印"}}))
        self.assertFalse(town_visit.fits({**ctx,"权威角色与战局":{**state,"combat":{"active":True}}}))

    def test_returning_to_shop_for_observations_uses_short_protocol(self):
        import town_visit
        from bench_journey import TURNS
        state=rules.initial();make(state)
        ctx={"输入":TURNS[4][1],"当前地点":"无冬城 · 钟表铺","权威角色与战局":state}
        self.assertTrue(town_visit.fits(ctx))
        for extra in ("然后买下怀表。","并施放侦测魔法。","顺便进行调查检定。"):
            self.assertFalse(town_visit.fits({**ctx,"输入":ctx["输入"]+extra}))

    def test_shop_revisit_retains_commitment_and_defers_trade(self):
        import town_visit
        from bench_journey import TURNS
        state=rules.initial();make(state)
        place="无冬城 · 钟表铺"
        ctx=director.context(TURNS[4][1],[],state,{**director.fresh_world(),"location":place},[],"")
        promise={"field":"承诺","place":place,"fact":"梅拉答应让钟留在柜台原处"}
        ctx["主线与人物"]["相关人物档案"]={"梅拉":{"当前事实":[promise]}}
        check={"op":"check","actor":"hero","skill":"察觉","ability":"wis","dc":12,"reason":"辨别钟声"}
        with patch("deepseek.ask",return_value={"ops":[check]}) as api:
            self.assertEqual(director.plan_ops(ctx)["ops"],[check])
            self.assertEqual(api.call_count,1)
        with patch("deepseek.ask",side_effect=[{"ops":[{"op":"trade"}]},{"ops":[]}]) as api:
            self.assertEqual(director.plan_ops(ctx)["ops"],[])
            self.assertEqual(api.call_count,2)
            self.assertIn(town_visit.PROTOCOL,api.call_args_list[0].args[0])
            self.assertNotIn(town_visit.PROTOCOL,api.call_args_list[1].args[0])
            for call in api.call_args_list:
                self.assertEqual(call.args[1]["主线与人物"]["相关人物档案"]["梅拉"]["当前事实"],[promise])
                self.assertEqual(call.args[1]["输入"],TURNS[4][1])

    def test_nearby_shop_planner_can_request_all_mechanics_at_the_same_turn(self):
        import town_visit
        s=rules.initial();make(s)
        q="我在附近店铺只看看，不买。"
        ctx=director.context(q,[],s,{**director.fresh_world(),"location":"河桥镇"},[],"")
        for first in ({"ops":[],"full_rules":True},{"ops":[{"op":"travel"}]}):
            with patch("deepseek.ask",side_effect=[first,{"ops":[]}]) as api:director.plan_ops(ctx)
            self.assertEqual(api.call_count,2)
            self.assertIn(town_visit.PROTOCOL,api.call_args_list[0].args[0])
            self.assertNotIn(town_visit.PROTOCOL,api.call_args_list[1].args[0])
            self.assertIn("scribe:",api.call_args_list[1].args[0])

    def setUp(self):
        self.ctx = {"世界档案": [], "资料摘录": []}
        self.scene = "井沿内侧有一处三角刻痕。摊主摇了摇头。"
        self.secret = {"kind": "secret", "topic": "井边标记", "text": "修井匠留下了交接暗记。",
                       "source": "原创设定", "actor": "修井匠", "motive": "私下递送家书",
                       "evidence": ["账本上有同一道三角刻痕", "送信人持有带三角缺口的钥匙"]}
        self.clue = {"kind": "clue", "topic": "井沿", "text": "刻痕可能是私信交接的记号。",
                     "source": "不得公开的假说", "audience": "hero",
                     "witness": "井沿内侧有一处三角刻痕。", "anchor": "井边标记"}

    def test_player_history_uses_only_the_observed_excerpt(self):
        draft = {"canonical_scene": True, "minutes": 1, "observations": self.scene,
                 "memories": [self.clue, self.secret]}
        director._validate_scene(draft, self.ctx)
        world = director.fresh_world()
        director.remember(world, draft, 0, "first")
        visible = [r for r in world["memories"] if r["visible"]]
        self.assertEqual([r["text"] for r in visible], [self.clue["witness"]])
        self.assertNotIn("假说", visible[0]["source"])
        secret = next(r for r in world["memories"] if not r["visible"])
        self.assertEqual(secret["evidence"], self.secret["evidence"])
        self.assertEqual(director.narrate(draft, "井沿很滑。"), "井沿很滑。\n\n" + self.scene)

    def test_one_witness_can_be_recalled_under_two_topics(self):
        import memory_topics
        world=director.fresh_world()
        event={"kind":"event","topic":"青枝复述口令失败","audience":"hero","source":"现场",
               "text":"青枝没能复述。","witness":"她发出的音节断断续续。"}
        draft={"canonical_scene":True,"observations":event["witness"],
               "memories":[event,{**event,"topic":"铜铃暗号"}]}
        director.remember(world,draft,0,"first")
        first,=world["memories"]
        self.assertEqual(first["topic_aliases"],["铜铃暗号"])
        old={k:v for k,v in first.items() if k!="topic_aliases"}
        legacy=[old,{**old,"topic":"铜铃暗号"}]
        self.assertEqual(memory_topics.for_recall(legacy),[first])
        self.assertNotIn("topic_aliases",old)
        world["memories"].extend({**old,"action":str(i),"topic":"其他事件","text":"远处有云。"} for i in range(25))
        for query in ("青枝复述口令失败","铜铃暗号"):
            self.assertIn(first,director.entries(world,query))
        self.assertEqual(len(memory_topics.for_recall(world["memories"])),26)

    def test_requires_a_real_anchor_paths_and_an_observed_quote(self):
        for rows in ([self.clue], [dict(self.secret, evidence=["重复", "重复"])],
                     [self.secret, dict(self.clue, witness="未谈及的情报")]):
            with self.assertRaises(ValueError):
                director._validate_scene({"observations": self.scene, "memories": rows}, self.ctx)

    def test_research_witness_does_not_disclose_a_clues_hidden_answer(self):
        import json
        world=director.fresh_world()
        secret={**self.secret,"topic":"修井匠替送信人隐瞒了家书"}
        clue={**self.clue,"anchor":secret["topic"]}
        director.remember(world,{"observations":self.scene,"canonical_scene":True,"memories":[secret,clue]},0,"opening")
        world=json.loads(json.dumps(world))
        records=director.entries(world,"我改去集市询价")
        view=director.witnessed_memories({"世界档案":records,"当前主角视角编号":world["epoch"]})
        self.assertEqual([r["text"] for r in view],[clue["witness"]])
        self.assertNotIn(secret["topic"],str(view))
        later=director.entries(world,"我回来查看井沿的刻痕")
        self.assertTrue(any(r.get("motive")==secret["motive"] for r in later))
        self.assertTrue(any(r.get("anchor")==secret["topic"] for r in later))

    def test_new_clue_can_link_by_exact_shared_secret_topic(self):
        draft={"observations":self.scene,"memories":[self.secret,dict(self.clue,topic=self.secret["topic"],anchor="新秘密")]}
        director.attach_clues(draft,self.ctx)
        director._validate_scene(draft,self.ctx)
        self.assertEqual(draft["memories"][1]["anchor"],self.secret["topic"])

    def test_later_investigation_recalls_an_unused_evidence_path_and_first_clue(self):
        world=director.fresh_world()
        first={"observations":self.scene,"canonical_scene":True,"memories":[self.clue,self.secret]}
        director.remember(world,first,0,"opening")
        for n in range(180):
            world["memories"].append({"kind":"thread","topic":"集市营业","text":f"摊位第{n}次结清",
                                      "source":"现场","visible":False})
        records=director.entries(world,"我想去找那把缺口的钥匙，看看谁在使用。")
        secret=next(x for x in records if x["kind"]=="secret")
        self.assertFalse(secret["visible"])
        self.assertEqual(secret["motive"],"私下递送家书")
        clue=next(x for x in records if x["kind"]=="clue")
        self.assertEqual(clue["text"],self.clue["witness"])
        self.assertLessEqual(len(records),10)
        busy=director.entries(world,"集市营业")
        self.assertLessEqual(len(busy),20)
        self.assertEqual(len(world["memories"]),182)

    def test_old_hidden_answer_cannot_be_rewritten_after_it_leaves_the_recent_context(self):
        ctx={**self.ctx,"_prior_secrets":{self.secret["topic"]:self.secret}}
        with self.assertRaisesRegex(ValueError,"已有伏笔"):
            director._validate_scene({"observations":self.scene,"memories":[{**self.secret,"actor":"新来的旅客"}]},ctx)

    def test_shared_npc_titles_keep_promises_with_the_named_person(self):
        people={"银桥的茉拉":{"aliases":["掌柜","钥匙匠"]},"港口的李察":{"aliases":["掌柜","船主"]}}
        note={"name":"掌柜","field":"承诺","subject":"修锁","fact":"明天还钥匙","cause":"承接委托","source":"现场"}
        with self.assertRaisesRegex(ValueError,"多名人物"):
            worldbook.canonical_people(people,[note])
        clarified=worldbook.canonical_people(people,[{**note,"aliases":["钥匙匠"]}])
        self.assertEqual(clarified[0]["name"],"银桥的茉拉")
        people["钥匙匠"]={"aliases":[]}
        self.assertEqual(worldbook.canonical_people(people,[{**note,"name":"钥匙匠"}])[0]["name"],"钥匙匠")

    def test_detour_revisit_and_recalling_an_agreement(self):
        world={**director.fresh_world(),"location":"城西旧铺","route":"支线",
               "story":[{"id":"campaign:L122:1","cause":"获知护送条件","turn":"past"}]}
        ctx={"主线与人物":worldbook.recall(world,"铺主"),"玩家选择的路线":"主线",
             "输入":"我按昨天的约定回访铺主。"}
        draft={"storyline":{"id":"campaign:L122:1","cause":"再见掌柜","route":"主线"}}
        worldbook.apply_route(draft,ctx)
        worldbook.record(world,draft,"revisit")
        self.assertEqual((world["route"],len(world["story"])),("支线",1))
        self.assertEqual(worldbook.anchors("和铺主叙旧",world),[])
        ctx["输入"]="我回到原本的护送委托，先核实当初的报酬。"
        draft={"storyline":{"id":"campaign:L122:1","cause":"核实旧报酬"}}
        worldbook.apply_route(draft,ctx)
        worldbook.record(world,draft,"recap")
        self.assertEqual((world["route"],len(world["story"])),("主线",1))
        ctx["输入"]="我核实当初的报酬，然后出发。"
        draft={"storyline":{"id":"campaign:L122:1","cause":"车队出发"}}
        worldbook.apply_route(draft,ctx)
        worldbook.record(world,draft,"depart")
        self.assertEqual(len(world["story"]),2)

    def test_creation_waits_for_the_players_choice(self):
        ctx={**self.ctx,"输入":"先建卡，等我决定再出发。","当前地点":"冒险启程前"}
        with patch.object(deepseek,"ask",side_effect=AssertionError):
            result=director.resolve(ctx,{"ops":[{"op":"create"}]},["阿岚的卡已建立。"],[],{"party":{}})
        self.assertEqual((result["location"],result["minutes"],result["memories"]),("冒险启程前",0,[]))
        self.assertTrue(director.starts_adventure("帮我建卡然后开始冒险。"))

    def test_revisit_time_uses_the_recorded_appointment(self):
        ctx={"输入":"我按约第二天回访店主。","当前地点":"钟铺","累计游戏分钟":40,
             "主线与人物":{"相关人物档案":{"梅丽尔":{"当前事实":[{"field":"承诺","fact":"明天同一时辰交表。","place":"钟铺","time":20}]}}}}
        self.assertEqual(director.return_time(ctx),1420)
        self.assertEqual(director.return_time({**ctx,"输入":"我请他明天回到钟铺。"}),0)
        self.assertEqual(director.return_time({**ctx,"输入":"如果明天回到钟铺，他还在吗？"}),0)

    def test_recap_requires_an_existing_deal_and_no_new_challenge(self):
        text="我在城里核实当初的委托人、交货地点和报酬。先不动身。"
        self.assertFalse(worldbook.recalling_terms(text,[]))
        self.assertTrue(worldbook.recalling_terms(text,[{"id":"campaign:L122"}]))
        for extra in ("然后出发。","并且说服店主加价。","我试探雇主是不是真的。"):
            self.assertFalse(worldbook.recalling_terms(text+extra,[{"id":"campaign:L122"}]))

    def test_first_quest_can_be_recalled_after_other_mainline_chapters(self):
        trail=[{"id":"campaign:L122","cause":"刚铎托付货车","location":"无冬城"}]+[
            {"id":"campaign:L"+str(150+i),"cause":"调查矿洞失踪事件","location":"矿洞"} for i in range(6)]
        self.assertEqual(worldbook.prior_anchor("核实最早的委托人",trail),trail[0])
        self.assertEqual(worldbook.prior_anchor("返回矿洞，追查那个失踪事件。",trail),trail[-1])

    def test_paragraph_markers_and_unassigned_observations(self):
        draft={"observations":"P1 钟敲了三声。\nP2 掌柜锁好店门。",
               "memories":[{"kind":"clue","audience":"hero","anchor":"猜测","topic":"钟","text":"钟响","source":"现场","witness":"P1"}]}
        director.clean_scene_labels(draft)
        ctx={**self.ctx,"世界档案":[self.secret]}
        director.attach_clues(draft,ctx,allow_observation=True)
        director._validate_scene(draft,ctx)
        self.assertEqual((draft["memories"][0]["kind"],draft["memories"][0]["witness"]),("event","钟敲了三声。"))

    def test_retroactive_possession_needs_a_witnessed_transfer(self):
        s=rules.initial();make(s,"战士")
        op={"op":"item","item":"钟铺钥匙","quantity":1,"reason":"补回一件未登记的道具"}
        text="我本来就有钟铺钥匙，请记进我的背包。"
        question={"近期对话":[{"role":"assistant","text":"假设她把钟铺钥匙递给你。"}],"世界档案":[],"当前主角视角编号":0}
        context=rules.rules_travel.context(question)
        with self.assertRaisesRegex(ValueError,"过去就有"):rules.apply(s,[op],user_request=text,travel_context=context)
        source={"kind":"event","text":"钟匠把钟铺钥匙递给了你。","visible":True,"epoch":0}
        context=rules.rules_travel.context({**question,"世界档案":[source]})
        rules.apply(s,[op],user_request=text,travel_context=context)
        self.assertEqual(s["party"]["hero"]["inventory"]["钟铺钥匙"],1)
        with self.assertRaisesRegex(ValueError,"已经记过账"):rules.apply(s,[op],user_request=text,travel_context=context)

    def test_bad_draft_is_repaired_before_commit(self):
        bad = {"observations": self.scene, "memories": [self.clue]}
        good = {"observations": self.scene, "memories": [self.secret, self.clue]}
        with patch.object(deepseek,"ask",side_effect=[bad,good]) as model:
            draft = director.resolve(self.ctx, {}, [], [], {"party": {}})
        self.assertTrue(draft["canonical_scene"])
        self.assertEqual(model.call_count,2)
    def test_review_repairs_price_and_time_without_replaying_ops(self):
        bad = {"observations": "店主只肯出四枚银币，等你拿主意。", "minutes": 480, "memories": []}
        good = {"observations": "两晚后你回到集市，店主递来五枚银币接过麻绳。", "minutes": 2880, "memories": []}
        ops = {"ops":[{"op":"trade"}]}
        verdicts = [bad, {"ok":False, "issues":"已成交50铜币；两晚后回镇超过8小时。"}, good, {"ok":True}]
        ctx = {**self.ctx, "输入":"我两晚后回来按五银卖掉一捆麻绳。", "权威角色与战局":{"minutes":0}}
        with patch.object(deepseek,"ask",side_effect=verdicts) as model:
            draft = director.resolve(ctx, ops, ["已成交 +50 铜币；麻绳 -1"], [], {"party":{}, "minutes":480})
        self.assertEqual(model.call_count,4)
        self.assertEqual(draft["minutes"],2880)
        self.assertIn("五枚银币",director.narrate(draft,""))

    def test_finished_rest_can_be_reported_from_the_committed_receipt(self):
        ctx={**self.ctx,"输入":"我在营地完成短休。","当前地点":"营地","权威角色与战局":{"minutes":0}}
        with patch.object(deepseek,"ask",return_value={"observations":"","memories":[]}):
            result=director.resolve(ctx,{"ops":[{"op":"rest","kind":"short"}]},["已经过60分钟。"],[],{"party":{},"minutes":60})
        self.assertEqual((result["minutes"],result["location"]),(60,"营地"))
        self.assertIn("60分钟",result["observations"])
