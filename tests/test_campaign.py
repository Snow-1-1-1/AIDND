import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import director
from engine import rules


class SavedTurnTests(unittest.TestCase):
    def test_unclear_market_quantity_does_not_charge(self):
        with campaign.connection() as db:before=campaign.game(db)
        with patch.object(deepseek,"ask",side_effect=AssertionError):
            for text in ("我买两三支箭。","我想买2到3组箭。","我卖掉几支箭。"):
                last=campaign.run(str(uuid.uuid4()),text)["messages"][-1]
                self.assertIn("每组有 20 件",last["text"])
                self.assertIn("确切数量",last["text"])
                with campaign.connection() as db:self.assertEqual(campaign.game(db),before)

    def test_release_one_named_or_numbered_hold(self):
        with campaign.connection() as db:
            state,_=campaign.game(db)
            for key,name in (("a","灰耳"),("b","铜铃")):
                rules.apply(state,[dict(op="spawn",id=key,name=name,monster="地精")])
                rules.conditions.apply_condition(state,key,"擒抱",dict(origin="hero",source="phb:p195-s8:1"),[])
            rules.conditions.apply_condition(state,"b","擒抱",dict(origin="a",source="phb:p195-s8:1"),[])
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        def say(text):
            return campaign.run(str(uuid.uuid4()),text)["messages"][-1]
        with patch.object(deepseek,"ask",side_effect=AssertionError),patch("engine.checks.dice",side_effect=AssertionError):
            self.assertIn("灰耳",say("我松手。")["text"])
            say("算了")
            self.assertIn("铜铃",say("放开他")["text"])
            for invalid in ("0","第三个"):
                self.assertIn("这个编号没有对应的目标",say(invalid)["text"])
                with campaign.connection() as db:self.assertEqual(campaign.game(db)[0],state)
            self.assertEqual(say("放开第二个。")["text"],"你松开了铜铃。")
        with campaign.connection() as db:saved,_=campaign.game(db)
        for key,owner in (("a","hero"),("b","a")):
            self.assertEqual([e["caster_id"] for e in rules.conditions.origins(rules.actor(saved,key),"擒抱")],[owner])

    def test_staff_final_die_is_saved_once_and_retry_keeps_it(self):
        from books import library
        s=rules.initial()
        item="防护法杖"
        hit=library.lookup(item,["campaign"],1)[0]
        rules.apply(s,[dict(op="create",race="人类",name="秋",background="智者",**{"class":"法师"}),
                       dict(op="item",item=item,quantity=1,reason="庭院所得"),
                       dict(op="equip",main=item),dict(op="attune",item=item,source=hit["id"])],[hit])
        s["party"]["hero"]["item_charges"]={item:{"remaining":2,"max":10,"day":0}}
        with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(s),))
        text="我用防护法杖施放护盾术。"
        with patch("engine.checks.dice",return_value=1) as dice,patch.object(deepseek,"ask",side_effect=AssertionError):
            campaign.run(self.action_id,text)
            campaign.run(self.action_id,text)
            dice.assert_called_once_with(20)
        result=campaign.snapshot()
        msg=result["messages"][-1]
        rows=[(line,faces) for line,faces in zip(msg["rolls"],msg["faces_by_row"]) if faces]
        self.assertEqual(rows,[("充能耗尽（判定）：投出 1",[1])])
        self.assertIn("充能耗尽：d20 [1]",msg["rolls_raw"])
        self.assertFalse(result["party"]["hero"]["inventory"].get(item))

    def test_old_dead_character_sheet_drops_stale_attunement(self):
        with campaign.connection() as db:
            s,_=campaign.game(db)
            hero=s["party"]["hero"]
            hero["inventory"]["防御戒指"]=1
            hero.update(status="dead",hp=0,attuned=["防御戒指"],
                        worn_magic={"防御戒指":{"requires_attunement":True,"AC":1,"save":1}})
            rules.recalc_ac(hero)
            boosted=hero["ac"]
            db.execute("UPDATE game SET state=?",(campaign.dump(s),))
        with campaign.connection() as db:s,_=campaign.game(db)
        sheet=campaign.public_party(s)["hero"]
        self.assertEqual(sheet["ac"],boosted-1)
        self.assertEqual(sheet["attuned"],[])
        ring=next(row for row in sheet["equipment_view"]["items"] if row["name"]=="防御戒指")
        self.assertEqual(ring["equipped"],["已佩戴"])
        self.assertEqual(ring["attunement"],"尚未同调")
        self.assertIn("同调后生效",ring["wear_bonus"])

    def test_reopened_survey_and_narrator_receive_local_ground_changes(self):
        with campaign.connection() as db:
            s,w=campaign.game(db)
            place=w["location"]
            s["scene_location"]=place
            row={"item":"灌木","quantity":1,"location":place,"position":12,"withered":True,"magical":False}
            s["ground_items"]=[row,{**row,"item":"柳树","location":"山顶"},
                               {**row,"item":"银币","hidden":True},{**row,"item":"树苗","quantity":0}]
            db.execute("UPDATE game SET state=?",(campaign.dump(s),))
        with campaign.connection() as db:s,w=campaign.game(db)
        ctx=director.context("我留在原地看看附近的植物。",[],s,w,[],"")
        expected=[{"item":"灌木","quantity":1,"position":12,"withered":True}]
        self.assertEqual(director.survey_context(ctx)["权威角色与战局"]["现场地面物件"],expected)
        with patch.object(deepseek,"ask",side_effect=RuntimeError("捕获叙述请求")) as api:
            with self.assertRaisesRegex(RuntimeError,"捕获叙述请求"):
                director.resolve(ctx,{"ops":[],"citations":[]},[],[],s)
        self.assertEqual(api.call_args.args[1]["结算后现场地面物件"],expected)

    def test_initial_class_skills_read_only_the_saved_source(self):
        with campaign.connection() as db:state,_=campaign.game(db)
        selected=state["party"]["hero"]["choices"]["职业技能"]
        with patch.object(deepseek,"ask",side_effect=AssertionError("直接读取原始选择")):
            reply=campaign.run(self.action_id,"我建卡时选了哪些职业技能？")["messages"][-1]
            self.assertEqual(reply["stats"]["calls"],0)
            self.assertIn("、".join(selected),reply["text"])
            del state["party"]["hero"]["choices"]["职业技能"]
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            legacy=campaign.run(str(uuid.uuid4()),"我的初始职业技能有哪些？")["messages"][-1]
            self.assertIn("没有单独记录",legacy["text"])

    def test_compare_two_feats_in_chat(self):
        from books import library
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["party"].pop("hero")
            state["unfinished_hero"]={"name":"霍格","class":"邪术师"}
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("专长对照可查本地手册")):
            snapshot=campaign.run(self.action_id,"演员和警觉这两个专长分别有什么效果？")
            reply=snapshot["messages"][-1]
            resume=campaign.run(str(uuid.uuid4()),"我是一个人上路")
        self.assertTrue(resume["messages"][-1]["open_hero_builder"])
        for result in (snapshot,resume):
            self.assertNotIn("hero",result["party"])
            self.assertEqual(result["unfinished_hero_name"],"霍格")
            self.assertEqual(result["unfinished_hero_choices"]["class"],"邪术师")
            self.assertEqual((result["location"],result["minutes"]),(world["location"],world["elapsed"]))
        self.assertEqual(reply["stats"]["calls"],0)
        self.assertIn("至少 1 分钟",reply["text"])
        self.assertIn("先攻",reply["text"])
        self.assertEqual(len(reply["evidence"]),2)
        for name,row in zip(("演员","警觉"),reply["evidence"]):
            self.assertIn(name,row["title"])
            self.assertIn(row["quote"],library.read(row["id"])["text"])

    def test_actor_listening_rule_from_chat_is_cited_and_costs_no_call(self):
        from books import library
        question="我有演员专长，模仿别人的声音要听多久？"
        with campaign.connection() as db:before,_=campaign.game(db)
        with patch.object(deepseek,"ask",side_effect=AssertionError("本地专长原文可回答")):
            reply=campaign.run(self.action_id,question)["messages"][-1]
        self.assertIn("至少 1 分钟",reply["text"])
        self.assertEqual(reply["stats"]["calls"],0)
        evidence=reply["evidence"][0]
        self.assertEqual(evidence["id"],"phb:r165-1077")
        self.assertIn(evidence["quote"],library.read(evidence["id"])["text"])
        with campaign.connection() as db:self.assertEqual(before,campaign.game(db)[0])

    def test_hypothetical_falling_damage_uses_book_without_rolling(self):
        with campaign.connection() as db:
            initial,world=campaign.game(db)
        for question,damage in (("从9尺高处摔下来会受到多少伤害？","0 点坠落伤害"),
                                ("如果我从三十五尺高处掉下去，会受到多少伤害？","3d6"),
                                ("坠落250尺要掷几颗伤害骰？","20d6")):
            with self.subTest(question=question),patch.object(deepseek,"ask",side_effect=AssertionError("规则可本地查询")):
                result=campaign.run(str(uuid.uuid4()),question)
                reply=result["messages"][-1]
                self.assertIn(damage,reply["text"])
                self.assertEqual(reply["stats"]["calls"],0)
                self.assertEqual(reply["evidence"][0]["id"],"phb:r183-705")
                self.assertEqual(result["minutes"],world["elapsed"])
                with campaign.connection() as db:
                    self.assertEqual(campaign.game(db)[0],initial)

    def test_passage_width_uses_current_room_and_only_public_description(self):
        for place,expected in (("回声洞·冶炼洞窟","十英尺宽"),("峭壁堡·营房废墟","不能确定")):
            with self.subTest(place=place),campaign.connection() as db:
                state,world=campaign.game(db)
                world["location"]=state["scene_location"]=place
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
            with patch.object(deepseek,"ask",side_effect=AssertionError("现场有原文")):
                result=campaign.run(str(uuid.uuid4()),"这条通道有多宽？")
            reply=result["messages"][-1]
            self.assertIn(expected,reply["text"])
            self.assertFalse(any(word in reply["text"] for word in ("地精","丧尸","燃焰之颅")))
            self.assertEqual(reply["stats"]["calls"],0)
        world["location"]="旅店"
        self.assertIsNone(campaign.known_answer("这条通道有多宽？",state,world,[]))
        for place in ("支线铜矿·冶炼洞窟","旧哨所/营房废墟","回声洞·支线矿井·冶炼洞窟"):
            world["location"]=place
            self.assertIsNone(campaign.known_answer("这条通道有多宽？",state,world,[]))
        world["location"]="剑山 / 回声洞穴 ／ 冶炼洞窟"
        self.assertIn("十英尺宽",campaign.known_answer("这条通道有多宽？",state,world,[])["fixed_reply"])
        world.update(location="冶炼洞窟",story=[])
        self.assertIsNone(campaign.known_answer("这条通道有多宽？",state,world,[]))
        world["story"]=[{"location":"冶炼洞窟","id":"campaign:L2158:1"}]
        self.assertIn("十英尺宽",campaign.known_answer("这条通道有多宽？",state,world,[])["fixed_reply"])
        world["route"]="支线"
        self.assertIsNone(campaign.known_answer("这条通道有多宽？",state,world,[]))

    def test_smelter_channel_depth_and_ceiling_are_separate(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            world["location"]=state["scene_location"]="回声洞·冶炼洞窟"
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        for question,expected in (("水渠有多深？","底部比地面低5尺"),
                                  ("通道离开房间后天花板多高？","离开这个房间后天花板只有5尺高"),
                                  ("通道在房间内的净高是多少？","房间地面到顶是20尺")):
            with self.subTest(question=question),patch.object(deepseek,"ask",side_effect=AssertionError("应使用本地战役书")):
                result=campaign.run(str(uuid.uuid4()),question)
                self.assertIn(expected,result["messages"][-1]["text"])
                self.assertEqual(result["minutes"],world["elapsed"])

    def test_legacy_scam_prop_exchange_once(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            card=state["party"]["hero"]
            card["background"]="骗子"
            card["inventory"].update({"骗术道具":1,"彩色液体塞口瓶":2})
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        text="我补选行骗道具为彩色液体塞口瓶。"
        with patch.object(deepseek,"ask",side_effect=AssertionError("本地补选")):
            result=campaign.run(self.action_id,text)
            self.assertTrue(result["messages"][-1]["evidence"])
            campaign.run(self.action_id,text)
            again=campaign.run(str(uuid.uuid4()),text)
        self.assertIn("没有待补选",again["messages"][-1]["text"])
        with campaign.connection() as db:
            card=campaign.game(db)[0]["party"]["hero"]
        self.assertNotIn("骗术道具",card["inventory"])
        self.assertEqual(card["inventory"]["彩色液体塞口瓶"],12)
        self.assertEqual(card["choices"]["行骗道具"],"彩色液体塞口瓶")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ,AIDM_SAVE=str(Path(directory.name)/"game.sqlite3"))
        env.start()
        self.addCleanup(env.stop)
        campaign.init()
        with campaign.connection() as db:
            state, world = campaign.game(db)
            rules.apply(state,[{"op":"create","actor":"hero","name":"岚","class":"战士","race":"人类","background":"士兵"}],[])
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        self.action_id = str(uuid.uuid4())

    def test_messenger_context_keeps_active_and_recalls_expired_by_name(self):
        with campaign.connection() as db:state,world=campaign.game(db)
        state["minutes"]=1441
        records=[{"name":"灰耳","rank":2,"origin":"林间","until":1440},
                 {"name":"白羽","rank":3,"origin":"古塔","until":4320}]
        state["party"]["hero"]["animal_messengers"]=records
        def recalled(text):
            hero=director.context(text,[],state,world,[],"")["权威角色与战局"]["party"]["hero"]
            self.assertNotIn("animal_messengers",hero)
            return hero["动物信使施法记录（期限不代表送达）"]
        self.assertEqual(recalled("我在镇上寻找铁匠"),records[1:])
        self.assertEqual(recalled("灰耳上次从哪里出发？"),records)
        self.assertEqual(recalled("我想回忆一下林间发生过的事"),records)
        world["location"]="林间"
        self.assertEqual(recalled("我在此地做过些什么？"),records)
        world["location"]="渡口"
        self.assertEqual(recalled("我在此地做过些什么？"),records[1:])
        self.assertEqual(len(state["party"]["hero"]["animal_messengers"]),2)

    def test_messenger_recalls_entrusted_words_without_inventing_delivery(self):
        with campaign.connection() as db:state,world=campaign.game(db)
        record=dict(name="白羽",rank=2,until=0)
        state["party"]["hero"]["last_animal_messenger"]=record
        with patch.object(deepseek,"ask",side_effect=AssertionError):
            for fields,expected in (({},("收信人描述：未登记","口信原文：未登记")),
                                    (dict(recipient="戴尖帽的矮人",message="钟响后见。"),("戴尖帽的矮人","「钟响后见。」"))):
                record.update(fields)
                with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(state),))
                answer=campaign.run(str(uuid.uuid4()),"我上次让信使给谁带了什么话？")["messages"][-1]
                for fragment in expected:self.assertIn(fragment,answer["text"])
                self.assertNotIn("已送达",answer["text"])
                self.assertEqual(answer["stats"]["calls"],0)
                with campaign.connection() as db:self.assertEqual(campaign.game(db),(state,world))

    def test_remaining_messenger_range_after_reload(self):
        with campaign.connection() as db:
            state,_=campaign.game(db)
        record=dict(name="白羽",rank=2,until=1440)
        state["party"]["hero"]["last_animal_messenger"]=record
        with patch.object(deepseek,"ask",side_effect=AssertionError):
            for minutes,speed,expected in ((720,None,"非飞行估算最多 12.50 里"),(720,50,"还能行进 25.00 里"),(1440,50,"剩余送信行程为 0 里")):
                state["minutes"]=minutes
                if speed:record["miles_per_day"]=speed
                with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(state),))
                msg=campaign.run(str(uuid.uuid4()),"我的动物信使现在最多还能走多远？")["messages"][-1]
                self.assertIn(expected,msg["text"])
                self.assertEqual(msg["evidence"][0]["id"],"phb:r212-736")

    def test_named_messenger_range_returns_each_matching_dispatch(self):
        with campaign.connection() as db:
            state,_=campaign.game(db)
            state["minutes"]=720
            state["party"]["hero"]["animal_messengers"]=[
                dict(name=n,origin=o,until=t,miles_per_day=d,rank=2)
                for n,o,t,d in (("灰耳","树林",1440,25),("灰耳","渡口",720,25),("白羽","营地",1440,50))]
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError):
            for name,expected in (("灰耳",["树林","12.50 里","渡口","0 里"]),("「白羽」",["25.00 里"]),("红尾",["没有名为"])):
                reply=campaign.run(str(uuid.uuid4()),f"我的动物信使{name}现在还能走多远？")["messages"][-1]["text"]
                for fragment in expected:self.assertIn(fragment,reply)
                if name=="灰耳":self.assertNotIn("白羽",reply)

    def test_dispatch_name_recall_uses_hero_and_exact_origin(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            world["location"]="渡口"
            state["party"]["hero"]["animal_messengers"]=[{"name":"灰耳","origin":"林间","until":2,"rank":2}]
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        with patch.object(deepseek,"ask",side_effect=AssertionError("出发地查询应读取角色记录")):
            for place,expected in (("这里","没有标注从渡口"),("林间","灰耳")):
                msg=campaign.run(str(uuid.uuid4()),f"我在{place}派出的信使叫什么？")["messages"][-1]
                self.assertIn(expected,msg["text"])
                self.assertEqual(msg["stats"]["calls"],0)
        with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))

    def test_animal_shapes_target_consultation_preserves_game(self):
        with campaign.connection() as db:before=campaign.game(db)
        with patch.object(deepseek,"ask",side_effect=AssertionError("目标规则可由手册回答")):
            for topic in ("能对自己施放吗","需要目标自愿吗","能同时影响多少人","能让不同目标变成不同野兽吗"):
                msg=campaign.run(str(uuid.uuid4()),"动物形态"+topic+"？")["messages"][-1]
                self.assertIn("30 尺内任意数量的其他自愿生物",msg["text"])
                self.assertIn("不同的合法野兽形态",msg["text"])
                self.assertEqual(msg["evidence"][0]["id"],"phb:r212-1205")
                self.assertEqual(msg["stats"]["calls"],0)
        with campaign.connection() as db:self.assertEqual(before,campaign.game(db))

    def test_messenger_rule_questions_leave_world_unchanged(self):
        with campaign.connection() as db:before=campaign.game(db)
        with patch.object(deepseek,"ask",side_effect=AssertionError("书内规则可本地回答")):
            for question,clause in (("动物信使能把信送到我没去过的地方吗？","曾经造访"),("三环动物信使能送多远？","150 里"),
                                    ("动物信使到期时还没赶到目的地，会怎样？","返回施法地点")):
                msg=campaign.run(str(uuid.uuid4()),question)["messages"][-1]
                self.assertIn(clause,msg["text"])
                self.assertEqual(msg["evidence"][0]["id"],"phb:r212-736")
                self.assertEqual(msg["stats"]["calls"],0)
        with campaign.connection() as db:self.assertEqual(before,campaign.game(db))

    def test_equipment_chat_tracks_shield_and_matches_public_card(self):
        for shield in (True,False):
            with campaign.connection() as db:
                state,world=campaign.game(db)
                rules.apply(state,[{"op":"equip","main":"长剑","off":"盾牌" if shield else "","shield":shield}])
                db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            with patch.object(deepseek,"ask",side_effect=AssertionError("装备查询应读取角色卡")):
                question="我的 AC 是多少？" if shield else "我现在穿着什么护甲、手里拿着什么？"
                result=campaign.run(str(uuid.uuid4()),question)
            quotes=[r["quote"] for r in result["messages"][-1]["evidence"]]
            self.assertEqual(any("盾牌 shield 10 gp +2" in q for q in quotes),shield)
            answer=result["messages"][-1]["text"]
            self.assertIn(f"护甲等级 AC {result['party']['hero']['ac']}（",answer)
            self.assertIn("副手："+("盾牌" if shield else "空手"),answer)
            with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))

    def test_ac_spell_bonus_quotes_follow_active_effects(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
        hero=state["party"]["hero"]
        base=hero["ac"]
        for name,bonus,sid in (("护盾术",5,"phb:r275-955"),("加速术",2,"phb:r250-0"),("虔诚护盾",2,"phb:r275-1115")):
            for active in (True,False):
                hero["effects"]=[{"name":name,"until":10}] if active else []
                rules.recalc_ac(hero)
                with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(state),))
                result=campaign.run(str(uuid.uuid4()),"我的 AC 是多少？")
                msg=result["messages"][-1]
                self.assertIn(f"AC {base+(bonus if active else 0)}（",msg["text"])
                quotes=[e["quote"] for e in msg["evidence"] if e["id"]==sid]
                self.assertEqual(len(quotes),int(active))
                if active:self.assertIn(f"+{bonus}",quotes[0])

    def test_wallet_and_pack_queries_after_purchase(self):
        from engine import trade as library_trade
        with campaign.connection() as db:
            state,world=campaign.game(db)
            library_trade.trade(state,{"side":"buy","merchant":"集市商人","item":"盐","lots":1},[])
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("应读取钱袋")):
            wallet=campaign.run(self.action_id,"我现在还有多少钱？")
            pack=campaign.run(str(uuid.uuid4()),"我的背包里有什么？")
        value=wallet["party"]["hero"]["equipment_view"]["wallet_cp"]
        self.assertIn(f"合计 {value} 铜币",wallet["messages"][-1]["text"])
        self.assertIn("盐 × 1",pack["messages"][-1]["text"])
        with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))
        self.assertIsNone(library_trade.inventory_query("我现在还有多少钱？然后买一袋盐。",state,world))
        with patch.object(deepseek,"ask",side_effect=AssertionError("随身物品查询无需模型")):
            for question in ("还剩多少钱？","请问，我手头还剩下多少钱呢？","帮我看看背包","背包里有啥？"):
                msg=campaign.run(str(uuid.uuid4()),question)["messages"][-1]
                self.assertIn(f"合计 {value} 铜币",msg["text"])
                self.assertEqual("盐 × 1" in msg["text"],"背包" in question)
                self.assertEqual(msg["stats"]["calls"],0)
        with patch.object(deepseek,"ask",side_effect=AssertionError("零钱按存档逐枚查询")):
            for coin in library_trade.COINS:
                msg=campaign.run(str(uuid.uuid4()),f"我身上还剩几枚{coin}？")["messages"][-1]
                count=state["party"]["hero"]["inventory"].get(coin,0)
                self.assertIn(f"实际持有的{coin}有 {count} 枚",msg["text"])
                self.assertIn(f"合计 {value} 铜币",msg["text"])
                self.assertEqual(msg["stats"]["calls"],0)
        self.assertIsNone(library_trade.inventory_query("我还有多少金币可以买装备？",state,world))
        with patch.object(deepseek,"ask",side_effect=AssertionError("按背包查询物品数量")):
            for prompt,name in (("我的背包里还有多少盐？","盐"),("我身上还剩几把长剑？","长剑"),("背包里还有几瓶圣水？","圣水")):
                msg=campaign.run(str(uuid.uuid4()),prompt)["messages"][-1]
                self.assertEqual(msg["text"],f"随身物品：{name} × {state['party']['hero']['inventory'].get(name,0)}。")
                self.assertEqual(msg["stats"]["calls"],0)
        self.assertIsNone(library_trade.inventory_query("我还有多少盐可以买？",state,world))
        for action in ("打开商人的背包","看看背包里的地图","看看背包，然后把盐交给店主"):
            self.assertIsNone(library_trade.inventory_query(action,state,world))
        with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))

    def test_ammunition_lots_and_aliases_share_inventory_count(self):
        from engine import trade as library_trade
        with campaign.connection() as db:
            state,world=campaign.game(db)
            inventory=state["party"]["hero"]["inventory"]
            inventory["弩箭"]=3
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            state,world=campaign.game(db)
            rules.apply(state,[{"op":"item","item":"弩箭","quantity":2,"reason":"从箱内取得"}])
            inventory=state["party"]["hero"]["inventory"]
            self.assertNotIn("弩箭",inventory)
            self.assertEqual(state["party"]["hero"]["inventory_history"][-1]["item"],"弩矢")
            before=library_trade.balance(inventory)
            counts={key:inventory.get(key,0) for key in ("箭","弩矢")}
            for alias in ("箭矢","弩箭"):
                library_trade.trade(state,{"side":"buy","merchant":"集市商人","item":alias,"lots":1},[])
            self.assertEqual(library_trade.balance(inventory),before-200)
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("弹药数按存档查询")):
            for alias,key in (("箭支","箭"),("箭矢","箭"),("弩箭","弩矢")):
                result=campaign.run(str(uuid.uuid4()),f"我还有多少支{alias}？")
                self.assertEqual(result["party"]["hero"]["inventory"][key],counts[key]+20)
                self.assertEqual(result["messages"][-1]["text"],f"随身物品：{key} × {counts[key]+20}。")

    def test_defense_style_query_requires_worn_armor(self):
        state=rules.initial()
        rules.apply(state,[{"op":"create","name":"岚","class":"战士","race":"人类","background":"士兵","style":"防御"}])
        for armor in ("链甲",""):
            rules.apply(state,[{"op":"equip","armor":armor,"main":"长剑","off":"盾牌","shield":True}])
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            result=campaign.run(str(uuid.uuid4()),"我的 AC 是多少？")
            message=result["messages"][-1]
            self.assertIn("盾牌 +2",message["text"])
            self.assertEqual("防御战斗风格 +1" in message["text"],bool(armor))
            self.assertEqual("当前没有获得这项 +1" in message["text"],not armor)
            self.assertIn("phb:r72-259",[p["id"] for p in message["evidence"]])

    def test_unarmored_ac_query_uses_owned_class_rule(self):
        for job,source,attr in (("武僧","phb:r78-0","感知"),("野蛮人","phb:r48-482","体质")):
            state=rules.initial()
            rules.apply(state,[{"op":"create","name":"岚","class":job,"race":"人类","background":"士兵"}])
            card=state["party"]["hero"]
            card["inventory"]["盾牌"]=1
            for shield in (False,True):
                rules.apply(state,[{"op":"equip","armor":"","off":"盾牌" if shield else "","shield":shield}])
                with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(state),))
                result=campaign.run(str(uuid.uuid4()),"我的 AC 是怎么算出来的？")
                message=result["messages"][-1]
                self.assertIn(source,[p["id"] for p in message["evidence"]])
                self.assertEqual(attr+" · 无甲防御" in message["text"],job=="野蛮人" or not shield)
                self.assertEqual("无甲防御未生效" in message["text"],job=="武僧" and shield)
                self.assertIn(f"AC {result['party']['hero']['ac']}（",message["text"])

    def test_second_wind_chat_persists_one_roll_and_one_use(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["party"]["hero"]["hp"]=1
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        for text in ("我能用回气吗？","我先不用回气","我使用回气，然后去追马车"):
            self.assertIsNone(campaign.fighter_activation(text,state,world))
        with patch.object(deepseek,"ask",side_effect=AssertionError("明确的回气请求可在本地结算")):
            result=campaign.run(self.action_id,"我现在使用回气。")
            message=result["messages"][-1]
            self.assertEqual(message["evidence"][0]["id"],"phb:r72-604")
            self.assertEqual(len([faces for faces in message["faces_by_row"] if faces]),1)
            hero=result["party"]["hero"]
            self.assertGreater(hero["hp"],1)
            self.assertEqual(hero["resources"]["回气"]["remaining"],0)
            self.assertEqual(campaign.run(self.action_id,"我现在使用回气。")["messages"][-1],message)
            failed=campaign.run(str(uuid.uuid4()),"我用回气")
            self.assertEqual(failed["party"]["hero"]["hp"],hero["hp"])
            self.assertFalse(failed["messages"][-1]["rolls"])

    def test_action_surge_in_chat(self):
        from tests.test_build import raise_level
        with campaign.connection() as db:
            state,world=campaign.game(db)
            raise_level(state)
            rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}])
            if state["combat"]["order"][state["combat"]["index"]]!="hero":
                rules.apply(state,[{"op":"turn"}])
            rules.spend(state,"hero","action")
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        for text in ("我能发动动作如潮吗？","我不用动作如潮","我用动作如潮，然后冲过去帮他"):
            self.assertIsNone(campaign.fighter_activation(text,state,world))
        with patch.object(deepseek,"ask",side_effect=AssertionError("明确使用动作如潮可在本地结算")):
            result=campaign.run(self.action_id,"我发动动作如潮！")
            message=result["messages"][-1]
            self.assertIn("还有 1 个动作",message["text"])
            self.assertEqual(message["evidence"][0]["id"],"phb:r72-708")
            self.assertEqual(result["party"]["hero"]["resources"]["动作如潮"]["remaining"],0)
            denied=campaign.run(str(uuid.uuid4()),"我使用动作如潮。")
            self.assertIn("本回合无法再次使用",denied["messages"][-1]["text"])
            with campaign.connection() as db:
                saved,_=campaign.game(db)
            self.assertEqual(rules.turn_budget(saved,"hero")["action"],1)

    def test_carried_container_chat(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            hero=state["party"]["hero"]
            hero["inventory"]["旅行木箱"]=1
            hero.setdefault("hand_packs",{})["旅行木箱"]={"opened":False,"locked":False,"contents":[{"item":"蓝玻璃珠","quantity":3}]}
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("本地结算")):
            for action,opened in (("打开",True),("合上",False)):
                result=campaign.run(str(uuid.uuid4()),f"我{action}背包里的旅行木箱。")
                item=next(i for i in result["party"]["hero"]["equipment_view"]["items"] if i["name"]=="旅行木箱")
                self.assertEqual("visible_contents" in item,opened)
                if opened:self.assertEqual(item["visible_contents"],[{"name":"蓝玻璃珠","quantity":3}])

    def test_ground_pickup_chat_uses_saved_stock_once(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["ground_items"]=[{"item":"银币","quantity":6,"position":0,"location":world["location"]}]
            state["party"]["hero"]["inventory"].pop("银币",None)
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("明确的拾取由存档结算")):
            text="我捡起脚边的五枚银币。"
            first=campaign.run(self.action_id,text)
            wallet=first["party"]["hero"]["equipment_view"]["wallet_cp"]
            self.assertEqual(campaign.run(self.action_id,text)["messages"],first["messages"])
            refused=campaign.run(str(uuid.uuid4()),"我拾起地上的两枚银币。")
        self.assertIn("没有足够",refused["messages"][-1]["text"])
        with campaign.connection() as db:
            saved,_=campaign.game(db)
        self.assertEqual(saved["ground_items"][0]["quantity"],1)
        self.assertEqual(saved["party"]["hero"]["inventory"]["银币"],5)
        self.assertIsNone(campaign.ground_pickup("我捡起五枚银币，然后藏进靴子里。",saved,world))
        with patch.object(deepseek,"ask",side_effect=AssertionError("剩余数量可由存档核对")):
            last=campaign.run(str(uuid.uuid4()),"我再捡起剩下的一枚银币。")
        self.assertEqual(last["party"]["hero"]["equipment_view"]["wallet_cp"],wallet+10)
        with campaign.connection() as db:
            saved,_=campaign.game(db)
        self.assertEqual(saved["ground_items"],[])
        self.assertEqual(saved["party"]["hero"]["inventory"]["银币"],6)

    def test_pick_up_all_reachable_coins(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["ground_items"]=[dict(item="银币",quantity=n,position=p,location=world["location"])
                                   for n,p in [(2,0),(3,5),(7,15)]]
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        before=campaign.snapshot()["party"]["hero"]["equipment_view"]["wallet_cp"]
        with patch.object(deepseek,"ask",side_effect=AssertionError("伸手可及的库存已知")):
            reply=campaign.run(self.action_id,"我捡起地上剩下的银币。")
            self.assertEqual(reply["party"]["hero"]["equipment_view"]["wallet_cp"],before+50)
            refused=campaign.run(str(uuid.uuid4()),"我拾起所有的银币。")
            self.assertIn("伸手可及",refused["messages"][-1]["text"])
        with campaign.connection() as db:
            saved,_=campaign.game(db)
        self.assertEqual([(r["position"],r["quantity"]) for r in saved["ground_items"]],[(15,7)])

    def test_pickup_without_quantity_checks_height_and_takes_one(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            loc=world["location"]
            state["scene_positions"]={loc:{"hero":[0,0,10]}}
            state["ground_items"]=[dict(item="银币",quantity=3,position=[0,3,14],location=loc),
                                   dict(item="银币",quantity=4,position=[0,0,4],location=loc)]
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("已登记的掉落物可本地判定")):
            for vague in ("我捡起十几枚银币。","我捡起两三枚银币。","十几枚吧。","2到3枚","大约两枚。"):
                reply=campaign.run(str(uuid.uuid4()),vague)
                self.assertIn("具体数量",reply["messages"][-1]["text"])
                self.assertEqual(reply["messages"][-1]["pickup_quantity_item"],"银币")
                if vague.startswith("我捡起十几"):
                    cancelled=campaign.run(str(uuid.uuid4()),"算了。")
                    self.assertIn("留在了原处",cancelled["messages"][-1]["text"])
                with campaign.connection() as db:self.assertEqual(campaign.game(db)[0],state)
            before=campaign.snapshot()["party"]["hero"]["equipment_view"]["wallet_cp"]
            denied=campaign.run(str(uuid.uuid4()),"四枚。")
            self.assertIn("数量为 3",denied["messages"][-1]["text"])
            with campaign.connection() as db:self.assertEqual(campaign.game(db)[0],state)
            for added,request in ((10,"那就一枚。"),(30,"我拾起所有的银币。"),(30,"我捡起银币。")):
                action=str(uuid.uuid4())
                snap=campaign.run(action,request)
                self.assertEqual(snap["messages"][-1]["stats"]["calls"],0)
                self.assertEqual(snap["party"]["hero"]["equipment_view"]["wallet_cp"],before+added)
                if request!="我捡起银币。":
                    self.assertIn(f"钱袋合计折合 {before+added} 铜币",snap["messages"][-1]["text"])
                    retry=campaign.run(action,request)
                    self.assertEqual(retry["party"]["hero"]["equipment_view"]["wallet_cp"],before+added)
                if request.startswith("我拾起"):self.assertIn("× 2",snap["messages"][-1]["text"])
            self.assertIn("伸手可及",snap["messages"][-1]["text"])
        with campaign.connection() as db:saved,_=campaign.game(db)
        self.assertEqual(saved["ground_items"],[state["ground_items"][1]])

    def test_continuous_sheet_and_reload(self):
        from tests.test_rules import make
        with campaign.connection() as db:
            state, world = campaign.game(db)
            state["party"].clear()
            hero = make(state, spells=["法师护甲"], prepared=["法师护甲","护盾术"])
            hero["xp"] = 300
            hero["inventory"]["盾牌"] = 1
            state["ground_items"] = [{"item":"银币","quantity":1,"position":0,"location":world["location"]}]
            db.execute("UPDATE game SET state=?", (campaign.dump(state),))

        def play(text, op=None):
            scene = {"observations":"你完成了这项行动。","minutes":0,"memories":[]}
            with patch("dm.retrieval.look_up",return_value=([],"",[],False)), patch("dm.planning.plan_ops",return_value={"ops":[op] if op else []}), patch("dm.narration.resolve",return_value=scene):
                snap = campaign.run(str(uuid.uuid4()),text)
            card = snap["party"]["hero"]
            self.assertEqual(card, campaign.snapshot()["party"]["hero"])
            return card

        initial = campaign.snapshot()["party"]["hero"]
        card = play("我向杂货商买一组弩矢。",{"op":"trade","side":"buy","merchant":"杂货商","item":"弩矢","lots":1})
        self.assertEqual(card["equipment_view"]["wallet_cp"],initial["equipment_view"]["wallet_cp"]-100)
        self.assertEqual(card["inventory"]["弩矢"],initial["inventory"].get("弩矢",0)+20)
        cash = card["equipment_view"]["wallet_cp"]
        self.assertEqual(play("我捡起脚边的一枚银币。")["equipment_view"]["wallet_cp"], cash+10)
        self.assertEqual(play("我装备盾牌")["ac"], initial["ac"]+2)
        self.assertEqual(play("我卸下盾牌")["ac"], initial["ac"])
        self.assertEqual(play("我施放法师护甲。",{"op":"cast","spell":"法师护甲"})["slots"],[1])
        self.assertEqual(play("我要长休。",{"op":"rest","kind":"long"})["slots"],[2])
        self.assertEqual(play("我升到二级，选择塑能学派。",{"op":"level","subclass":"塑能学派"})["level"],2)

    def test_departure_requires_saved_hero(self):
        with campaign.connection() as db:
            state, world = campaign.game(db)
            state["party"]["companion"] = state["party"].pop("hero")
            db.execute("UPDATE game SET state=?", (campaign.dump(state),))
        for text in ("我是一个人上路","那我独自赶着马车出发去凡达林。","好的，我决定骑马启程。",
                     "独自前往渡鸦谷。","现在步行赶往临河村。"):
            with self.subTest(text=text),patch.object(deepseek,"ask",side_effect=AssertionError("建卡前的出发请求应在本地处理")):
                result = campaign.run(str(uuid.uuid4()), text)
                self.assertIn("主角卡尚未保存", result["messages"][-1]["text"])
                self.assertTrue(result["messages"][-1]["open_hero_builder"])
                self.assertEqual(result["messages"][-1]["stats"]["calls"],0)
        with patch.object(deepseek,"ask",return_value={"mode":"premature_action"}) as classify:
            result=campaign.run(str(uuid.uuid4()),"我在货车轮子上画一只眼睛，然后钻进草丛。")
        self.assertEqual(classify.call_args.kwargs["stage"],"建卡意图")
        self.assertTrue(result["messages"][-1]["open_hero_builder"])
        with campaign.connection() as db:
            self.assertEqual((state, world), campaign.game(db))
        self.assertFalse(campaign.departure_before_creation("前往渡鸦谷的理由是寻找家人。",[]))

    def test_name_only_hero_can_resume_creation_before_departure(self):
        with campaign.connection() as db:
            state, world = campaign.game(db)
            state["party"]["hero"] = {"name":"霍格"}
            db.execute("UPDATE game SET state=?", (campaign.dump(state),))
        with patch.object(deepseek, "ask", side_effect=AssertionError("应直接引导建卡")):
            result = campaign.run(self.action_id, "我独自赶着货车前往雾溪村。")
        self.assertTrue(result["messages"][-1]["open_hero_builder"])
        self.assertNotIn("hero", result["party"])
        self.assertEqual(result["unfinished_hero_name"], "霍格")
        self.assertEqual(result["location"], world["location"])
        self.assertEqual(result["minutes"], world["elapsed"])

    def test_partial_abilities_restore_existing_builder_choices(self):
        with campaign.connection() as db:
            state,world = campaign.game(db)
            card = state["party"]["hero"]
            card.update({"class":"邪术师","subclass":"旧日支配者"})
            choices = {key:card[key] for key in ("race","class","background","subclass")}
            card["abilities"].pop("wis")
            db.execute("UPDATE game SET state=?", (campaign.dump(state),))
        result = campaign.run(self.action_id,"我是一个人上路")
        self.assertTrue(result["messages"][-1]["open_hero_builder"])
        self.assertEqual(result["unfinished_hero_choices"], choices)
        self.assertNotIn("hero",result["party"])
        self.assertEqual(result["minutes"],world["elapsed"])

    def test_legacy_empty_hero_slot_keeps_existing_builder_draft(self):
        with campaign.connection() as db:original,world=campaign.game(db)
        for placeholder in (None,{},[], "霍格"):
            with self.subTest(placeholder=placeholder):
                original["party"]["hero"]=placeholder
                original["unfinished_hero"]={"name":"霍格","class":"邪术师"}
                with campaign.connection() as db:
                    db.execute("UPDATE game SET state=?",(campaign.dump(original),))
                with patch.object(deepseek,"ask",side_effect=AssertionError("local")):
                    snap=campaign.run(str(uuid.uuid4()),"我独自出发")
                self.assertTrue(snap["messages"][-1]["open_hero_builder"])
                self.assertEqual(snap["unfinished_hero_choices"]["class"],"邪术师")
                self.assertEqual(snap["location"],world["location"])

    def test_resume_uses_only_verified_pre_racial_allocation(self):
        with campaign.connection() as db:original,_=campaign.game(db)
        card=original["party"]["hero"]
        card.pop("inventory")
        for method,values,valid in (("array",[8,10,12,13,14,15],True),("point_buy",[15,15,15,8,8,8],True),
                                    ("point_buy",[15]*6,False),("array",[12]*6,False)):
            base=dict(zip(rules.ABILITIES,values))
            card["ability_generation"]={"method":method,"base":base}
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?",(campaign.dump(original),))
            recovered=campaign.snapshot()["unfinished_ability_allocation"]
            self.assertEqual(recovered and recovered["base"],base if valid else None)

    def test_creation_choices_and_scores_alone_do_not_unlock_departure(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            card=state["party"]["hero"]
            draft={key:card[key] for key in ("name","race","class","background","abilities")}
            state["party"]["hero"]=draft
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("未完成的角色应直接续建")):
            result=campaign.run(self.action_id,"我独自出发")
        self.assertTrue(result["messages"][-1]["open_hero_builder"])
        self.assertNotIn("hero",result["party"])
        with campaign.connection() as db:
            saved,after=campaign.game(db)
        self.assertEqual(saved["unfinished_hero"],draft)
        self.assertEqual(after,world)

    def test_level_zero_placeholder_recovers_draft_while_zero_hp_hero_remains_saved(self):
        with campaign.connection() as db:state,_=campaign.game(db)
        card=state["party"]["hero"]
        card["hp"]=0
        campaign.recover_unfinished_hero(state)
        self.assertIs(state["party"]["hero"],card)
        card["level"]=0
        campaign.recover_unfinished_hero(state)
        self.assertNotIn("hero",state["party"])
        self.assertEqual(state["unfinished_hero"]["name"],card["name"])
        state["party"]["hero"]={"name":"  ","class":None,"background":"智者"}
        campaign.recover_unfinished_hero(state)
        self.assertEqual(state["unfinished_hero"]["name"],card["name"])
        self.assertEqual(state["unfinished_hero"]["class"],card["class"])
        self.assertEqual(state["unfinished_hero"]["background"],"智者")

    def test_resume_background_kit_uses_current_background_options(self):
        with campaign.connection() as db:
            state,_=campaign.game(db)
            state["unfinished_hero"]={"race":"半精灵","background":"士兵","choices":{
                "种族属性加值":["int","wis"],"游戏用具":"骰子","额外语言":["矮人语"]}}
            state["party"]["hero"]={"name":"霍格","choices":{"游戏用具":"纸牌"}}
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        campaign.run(self.action_id,"我独自出发")
        with campaign.connection() as db:recovered,_=campaign.game(db)
        self.assertEqual(campaign.unfinished_background_kit(recovered),"纸牌")
        self.assertEqual(campaign.unfinished_race_abilities(recovered),["int","wis"])
        self.assertEqual(recovered["unfinished_hero"]["choices"]["额外语言"],["矮人语"])
        self.assertEqual(campaign.snapshot()["unfinished_extra_languages"],["矮人语"])
        recovered["unfinished_hero"]["creation_languages"]={"selected":["巨人语"]}
        self.assertEqual(campaign.unfinished_extra_languages(recovered),["巨人语"])

    def test_resumed_kit_belongs_to_current_background(self):
        for background,label,kit,expected in (
            ("士兵","游戏用具","纸牌","纸牌"),("侍僧","祈祷用品","经轮","经轮"),
            ("角斗士","背景起始工具","捕网","捕网"),("公会商人","背景起始工具","骡子","骡子"),
            ("公会工匠","背景起始工具","骡子",""),("骗子","游戏用具","纸牌",""),
        ):
            with self.subTest(background=background):
                state={"unfinished_hero":{"background":background,"choices":{label:kit}}}
                self.assertEqual(campaign.unfinished_background_kit(state),expected)

    def test_half_elf_recovers_two_different_non_charisma_bonuses(self):
        for picks,expected in ((["int","wis"],["int","wis"]),(["cha","dex"],[]),(["dex","dex"],[])):
            with self.subTest(picks=picks):
                state={"unfinished_hero":{"race":"半精灵","choices":{"种族属性加值":picks}}}
                self.assertEqual(campaign.unfinished_race_abilities(state),expected)

    def test_resumed_scene_cannot_advance_before_creation(self):
        with campaign.connection() as db:
            state, world = campaign.game(db)
            state["party"].clear()
            db.execute("UPDATE game SET state=?", (campaign.dump(state),))
        campaign.start(self.action_id, "我也是心甘情愿的")
        campaign.advance(self.action_id, "new", "resolved", {
            "state":state, "world":dict(world, location="城外"), "plan":{},
            "outcomes":[], "sources":[], "fixed_reply":"马车驶出了城。"})
        result = campaign.run(self.action_id, "我也是心甘情愿的")
        self.assertIn("主角卡尚未保存", result["messages"][-1]["text"])
        with campaign.connection() as db:
            self.assertEqual((state, world), campaign.game(db))

    def test_resumed_local_scene_change_with_unchanged_world_and_clock(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["party"].clear()
            state["unfinished_hero"]={"name":"霍格","class":"邪术师"}
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        text="我把缰绳轻轻一抖。"
        campaign.start(self.action_id,text)
        campaign.advance(self.action_id,"new","resolved",{
            "state":dict(state,scene_location="东门外"),"world":world,"plan":{},
            "outcomes":[],"sources":[],"fixed_reply":"马车已经到了东门外。"})
        result=campaign.run(self.action_id,text)
        self.assertTrue(result["messages"][-1]["open_hero_builder"])
        self.assertNotIn("东门外",result["messages"][-1]["text"])
        with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))

    def test_unfinished_hero_does_not_inherit_pending_trap_reaction(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["party"]["hero"]={"name":"霍格","class":"邪术师"}
            state["trail_fall_choice"]={"actor":"hero","damage":7,"reduction":20}
            state["bardic_pending"]={"actor":"hero","face":13}
            state["spell_die_pending"]={"actor":"hero","spell":"神导术"}
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("建卡检查应在本地完成")):
            result=campaign.run(self.action_id,"我是一个人上路")
        self.assertTrue(result["messages"][-1]["open_hero_builder"])
        with campaign.connection() as db:
            recovered,after_world=campaign.game(db)
        self.assertNotIn("trail_fall_choice",recovered)
        self.assertNotIn("bardic_pending",recovered)
        self.assertNotIn("spell_die_pending",recovered)
        self.assertFalse(result["messages"][-1].get("reply_options"))
        self.assertEqual(recovered["unfinished_hero"]["name"],"霍格")
        self.assertEqual(after_world,world)

    def test_short_departure_choice_in_legacy_transcript(self):
        legacy={"role":"assistant","text":"霍格就此备妥。你是一个人上路，还是先找个人搭伴？"}
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["party"].clear()
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            db.execute("INSERT INTO turns(id,input,stage,message,epoch) VALUES(?,?,'done',?,?)",
                       (str(uuid.uuid4()),"我带上了骰子",campaign.dump(legacy),world["epoch"]))
        with patch.object(deepseek,"ask",side_effect=AssertionError("出发前应先检查存档")):
            result=campaign.run(self.action_id,"那就一个人吧。")
        self.assertIn("主角卡尚未保存",result["messages"][-1]["text"])
        with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))
        self.assertFalse(campaign.departure_before_creation("好",[{"role":"assistant","text":"出发前，我们先选背景。你想选骗子吗？"}]))
        self.assertFalse(campaign.departure_before_creation("好",[{"role":"assistant","text":"出发之前，你想选骗子背景吗？"}]))
        self.assertTrue(campaign.departure_before_creation("好",[{"role":"assistant","text":"出发前的准备已经完成，现在就启程吗？"}]))
        for question,reply,leaves in (
                ("要把“天亮就出发”写进角色的座右铭吗？","好",False),
                ("你愿意说说霍格为什么独自上路吗？","可以",False),
                ("要先写下出发的理由还是现在动身？","前者",False),
                ("要先写下出发的理由还是现在动身？","后者",True),
                ("你要现在动身还是先补背景？","选第一项",True),
                ("你是一个人上路，还是先找个人搭伴？","那我选前者。",True),
                ("你要先完成建卡，还是现在就出发？","第二个",True),
                ("你要先完成建卡，还是现在就出发？\r\n","２",True),
                ("你想现在启程，还是先选背景？","我选第二项",False),
                ("你要先完成建卡，还是现在就出发？","我选第一个",False),
                ("你想立即启程，还是先补全角色卡？","后者",False)):
            with self.subTest(question=question,reply=reply):
                self.assertEqual(campaign.departure_before_creation(reply,[{"role":"assistant","text":question}]),leaves)

    def test_resume_committed_dice_and_no_double_execution(self):
        plan = {"ops":[{"op":"check","ability":"dex","dc":12,"reason":"翻窗"}],"risk":"窗沿很滑。"}
        resolve = {"observations":"你摸到了窗沿。","location":"旅店","minutes":1,"memories":[]}
        with patch("dm.retrieval.look_up",return_value=([], "", [], False)), patch("dm.planning.plan_ops",return_value=plan) as planner, patch("dm.narration.resolve",side_effect=deepseek.ModelError("断开")):
            with self.assertRaises(deepseek.ModelError):
                campaign.run(self.action_id,"我翻窗。")
        planner.assert_called_once()
        self.assertFalse(campaign.snapshot()["pending"]["can_discard"])
        with campaign.connection() as db:
            checkpoint = json.loads(db.execute("SELECT checkpoint FROM turns").fetchone()[0])
        rolled = checkpoint["rolls"]
        with campaign.connection() as db:
            db.execute("UPDATE turns SET started_ms=started_ms-30000 WHERE id=?",(self.action_id,))
            db.execute("INSERT INTO api_calls VALUES(?,?,?,?,?,?,?)",(self.action_id,"结算",125,None,None,None,0))
        self.assertEqual(1,len(rolled))
        with self.assertRaises(campaign.Conflict):
            campaign.cancel(self.action_id)
        with self.assertRaises(campaign.Conflict):
            campaign.start(str(uuid.uuid4()),"另一个动作")
        with patch("dm.narration.resolve",return_value=resolve), patch("dm.narration.narrate",return_value="你摸到了窗沿。"):
            first = campaign.run(self.action_id,"我翻窗。")
        self.assertEqual(first,campaign.run(self.action_id,"我翻窗。"))
        stats=first["messages"][-1]["stats"]
        self.assertGreaterEqual(stats["elapsed_ms"],30000)
        self.assertEqual((stats["api_ms"],stats["unreported_calls"]),(125,1))
        with campaign.connection() as db:
            actual, world = campaign.game(db)
        self.assertEqual(actual["rolls"],rolled)
        self.assertEqual(1,world["elapsed"])

    def test_unowned_claim_cannot_create_a_prop(self):
        with patch("dm.retrieval.look_up",return_value=([],"",["国王通行证"],True)), patch("dm.planning.plan_ops",side_effect=AssertionError()):
            s = campaign.run(self.action_id,"我出示通行证。")
        self.assertIn("没有国王通行证",s["messages"][-1]["text"])
        self.assertNotIn("国王通行证",s["party"]["hero"]["inventory"])
        self.assertFalse(s["journal"])

    def test_progress_is_read_only_and_hides_private_rolls_and_sources(self):
        self.assertIsNone(campaign.public_progress(self.action_id))
        campaign.start(self.action_id,"我观察车轮。")
        campaign.advance(self.action_id,"new","retrieved",{"secret":"车轴有封信"})
        with campaign.connection() as db:
            db.execute("INSERT INTO api_calls VALUES(?,?,?,?,?,?,?)",(self.action_id,"秘密来源",125,450,80,320,1))
        result=campaign.public_progress(self.action_id)
        self.assertEqual(result,{"label":"正在核对行动","stats":{
            "calls":1,"input_tokens":450,"output_tokens":80,"api_ms":125,"cached_tokens":320}})
        self.assertTrue(campaign.snapshot()["pending"]["can_discard"])

    def test_accepted_purchase_requires_engine_settlement(self):
        with campaign.connection() as db:
            state,_ = campaign.game(db)
        before = state["party"]["hero"]["inventory"].get("麻绳",0)
        transaction = {"ops":[{"op":"trade","actor":"hero","side":"buy","item":"麻绳","merchant":"商人","lots":1}]}
        with patch("dm.planning.plan_ops",side_effect=[{"ops":[]}, transaction]), patch("dm.planning.audit_empty_plan",return_value="本轮已接受购买，须结算 trade"):
            _,after,receipts,_ = campaign.apply_plan({"输入":"买一捆麻绳"},state,[])
        self.assertEqual(after["party"]["hero"]["inventory"]["麻绳"],before+1)
        self.assertIn("现有麻绳",receipts[-1])

    def test_ammunition_purchase_replay_preserves_lot_and_payment(self):
        from engine.trade import balance
        before=campaign.snapshot()["party"]["hero"]["inventory"]
        trade={"op":"trade","actor":"hero","side":"buy","item":"弩矢","merchant":"杂货商","lots":2}
        text="我向杂货商买两组弩矢。"
        resolved={"observations":"杂货商递来两组弩矢。","minutes":1,"memories":[]}
        with patch("dm.retrieval.look_up",return_value=([],"",[],False)), patch("dm.planning.plan_ops",return_value={"ops":[trade]}) as plan, patch("dm.narration.resolve",return_value=resolved), patch("dm.narration.narrate",return_value=resolved["observations"]):
            result=campaign.run(self.action_id,text)
            self.assertEqual(result,campaign.run(self.action_id,text))
        plan.assert_called_once()
        card=campaign.snapshot()["party"]["hero"]
        self.assertEqual(card["inventory"]["弩矢"],before.get("弩矢",0)+40)
        self.assertEqual(balance(card["inventory"]),balance(before)-200)
        self.assertEqual(card["equipment_view"]["wallet_cp"],balance(card["inventory"]))
        receipt=card["equipment_view"]["history"][0]
        self.assertEqual((receipt["item"],receipt["lots"],receipt["lot_size"],receipt["quantity"],receipt["cash_change_cp"]),
                         ("弩矢",2,20,40,-200))

    def test_chat_retries_declined_handoff_without_double_purchase(self):
        from engine.trade import balance
        with campaign.connection() as db:
            state,_=campaign.game(db)
            rules.apply(state,[{"op":"create","actor":"companion","name":"旅伴","class":"战士","race":"人类","background":"士兵"}])
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        before=campaign.snapshot()["party"]
        buy={"op":"trade","side":"buy","item":"弩矢","merchant":"杂货商","lots":2}
        wrong=[buy,*[{"op":"item","actor":role,"item":"弩矢","quantity":qty,"reason":"队内交接"}
                     for role,qty in (("hero",-20),("companion",20))]]
        text="买两组弩矢，先别交给同伴。"
        scene={"observations":"杂货商把两组弩矢递给你。","minutes":1,"memories":[]}
        with patch("dm.retrieval.look_up",return_value=([],"",[],False)),patch("dm.planning.plan_ops",side_effect=[{"ops":wrong},{"ops":[buy]}]) as planner,patch("dm.narration.resolve",return_value=scene),patch("dm.narration.narrate",return_value=scene["observations"]):
            result=campaign.run(self.action_id,text)
            self.assertEqual(result,campaign.run(self.action_id,text))
        self.assertEqual(planner.call_count,2)
        self.assertIn("保留购买",planner.call_args.args[1])
        after=campaign.snapshot()["party"]
        self.assertEqual(after["companion"]["inventory"],before["companion"]["inventory"])
        self.assertEqual(after["hero"]["inventory"]["弩矢"],before["hero"]["inventory"].get("弩矢",0)+40)
        self.assertEqual(balance(before["hero"]["inventory"])-balance(after["hero"]["inventory"]),200)

    def test_explicit_lot_handoff_rejects_missing_or_wrong_quantity(self):
        from engine.trade import check_purchase_handoff
        request="买两组弩矢，把其中一组二十支交给身旁的同伴。"
        purchase={"op":"trade","side":"buy","item":"弩矢","lots":2}
        for quantity in (0,1,20):
            ops=[purchase]
            if quantity:
                ops.extend({"op":"item","actor":actor,"item":"弩矢","quantity":change}
                           for actor,change in (("hero",-quantity),("companion",quantity)))
            with self.subTest(quantity=quantity):
                if quantity==20:check_purchase_handoff(request,ops)
                else:
                    with self.assertRaises(ValueError):check_purchase_handoff(request,ops)
        aliases=request.replace("弩矢","弩箭")
        with self.assertRaisesRegex(ValueError,"20件"):
            check_purchase_handoff(aliases,[purchase])
        mixed=[dict(purchase,item="弩箭"),ops[1],dict(ops[2],item="弩箭")]
        check_purchase_handoff(request,mixed)
        check_purchase_handoff("买一组箭和两组弩箭，把其中一组二十支交给同伴。",
                               [dict(purchase,item="箭",lots=1),*mixed])
        with self.assertRaisesRegex(ValueError,"保留购买"):
            check_purchase_handoff("买两组弩箭，先别交给同伴。",ops)
        check_purchase_handoff("买两组弩矢，先别交给同伴。",[purchase])
        with self.assertRaisesRegex(ValueError,"保留购买"):
            check_purchase_handoff("买两组弩矢，先别交给同伴。",ops)
        with campaign.connection() as db:state,_=campaign.game(db)
        rules.apply(state,[{"op":"create","actor":"companion","name":"旅伴","class":"战士","race":"人类","background":"士兵"}])
        state["scene_location"]="集市"
        state["party"]["companion"].update(travel_separated=True,travel_location="桥头")
        before=campaign.dump(state)
        with self.assertRaisesRegex(ValueError,"同一现场"):
            rules.apply(state,[{**purchase,"merchant":"杂货商"},*ops[1:]],user_request=request)
        self.assertEqual(campaign.dump(state),before)

    def test_draft_pack_query_keeps_starting_equipment_uncommitted(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["party"].clear()
            state["unfinished_hero"]={"name":"霍格","class":"邪术师","inventory":{"金币":10}}
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("库存状态在本地检查")):
            for prompt in ("查看我的背包","我还有多少金币？","我身上还剩几把长剑？","我的 AC 是多少？","我手里拿着什么？",
                           "我的法术书里有哪些法术？","我今天准备了哪些法术？","我学会了哪些法术？","我可以施放哪些法术？"):
                msg=campaign.run(str(uuid.uuid4()),prompt)["messages"][-1]
                self.assertTrue(msg["open_hero_builder"])
                self.assertIn("主角卡尚未保存",msg["text"])
                self.assertNotIn("10",msg["text"])
                self.assertEqual(msg["stats"]["calls"],0)
        with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))

    def test_solo_pack_query_preserves_party_and_world(self):
        from engine import trade as library_trade
        with campaign.connection() as db:
            state,world=campaign.game(db)
            state["party"].pop("companion",None)
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("队伍成员可直接从存档读取")):
            for prompt in ("查看同伴的背包","同伴还有多少钱？","同伴身上还有多少支弩箭？"):
                msg=campaign.run(str(uuid.uuid4()),prompt)["messages"][-1]
                self.assertEqual(msg["text"],"当前队伍中没有同伴可供查看。")
                self.assertEqual(msg["stats"]["calls"],0)
        self.assertIsNone(library_trade.inventory_query("同伴身上还有多少支弩箭可以买？",state,world))
        with campaign.connection() as db:self.assertEqual((state,world),campaign.game(db))

    def test_companion_pack_reads_recipient_after_transfer(self):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            rules.apply(state,[{"op":"create","actor":"companion","name":"旅伴","class":"战士","race":"人类","background":"士兵"}])
            recipient=state["party"]["companion"]["inventory"].get("弩矢",0)
            rules.apply(state,[{"op":"trade","side":"buy","merchant":"商人","item":"弩箭","lots":1},
                               {"op":"item","item":"弩矢","quantity":-3,"reason":"交给旅伴"},
                               {"op":"item","actor":"companion","item":"弩箭","quantity":3,"reason":"从主角收到"}],
                        user_request="买一组弩箭，把其中三支交给同伴。")
            db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        with patch.object(deepseek,"ask",side_effect=AssertionError("查询同伴行囊应读取存档")):
            for prompt in ("同伴身上还有多少支弩箭？","查看同伴的背包"):
                msg=campaign.run(str(uuid.uuid4()),prompt)["messages"][-1]
                self.assertIn("同伴「旅伴」",msg["text"])
                self.assertIn(f"弩矢 × {recipient+3}",msg["text"])
                self.assertEqual(msg["stats"]["calls"],0)

    def test_chat_dice_include_only_the_new_public_roll(self):
        with campaign.connection() as db:
            state, world = campaign.game(db)
        outcomes = []
        rules.record(state,outcomes,"遗失方向，需要两小时重新寻路。",[2])
        rules.record(state,outcomes,"主持人的感知暗骰",[17],hidden=True)
        outcomes.append("你停下来观察。")
        rules.record(state,outcomes,outcomes[0],[16],hidden=True)
        rules.record(state,outcomes,outcomes[0],[5])
        campaign.start(self.action_id,"我辨认方向")
        campaign.advance(self.action_id,"new","resolved",{
            "state":state,"world":world,"plan":{},"outcomes":outcomes,
            "sources":[],"fixed_reply":"你重新找到了方向。"})
        result = campaign.run(self.action_id,"我辨认方向")
        message = result["messages"][-1]
        self.assertEqual(message["faces_by_row"],[[2],None,[5]])
        self.assertNotIn("主持人的感知暗骰",json.dumps(result,ensure_ascii=False))
        self.assertEqual(message,campaign.snapshot()["messages"][-1])

    def test_weapon_preview_marks_original_faces_only_at_first_choice(self):
        for index,expected in ((1,[[5,2,1]]),(2,[None])):
            with campaign.connection() as db:
                state,world=campaign.game(db)
            pending={"question":{"type":"weapon_die","actor":"hero","weapon":"巨剑","faces":[5,2,1],"index":index}}
            state["weapon_die_pending"]=pending
            prompt=rules.parry.weapon_prompt(state,pending)
            aid=str(uuid.uuid4())
            campaign.start(aid,"查看这枚骰子")
            campaign.advance(aid,"new","resolved",{"state":state,"world":world,"plan":{},"outcomes":[prompt],
                                                    "sources":[],"fixed_reply":prompt})
            msg=campaign.run(aid,"查看这枚骰子")["messages"][-1]
            self.assertEqual(msg["faces_by_row"],expected)
            self.assertEqual(msg["reply_options"],["重掷这枚","保留这枚"])
            self.assertEqual(campaign.snapshot()["messages"][-1],msg)

    def test_roll_choice_buttons_submit_the_intended_decisions(self):
        for key,(use,keep) in rules.parry.REPLY_OPTIONS.items():
            with self.subTest(choice=key):
                reader=rules.parry.options(key)[2]
                self.assertIs(reader(use),True)
                self.assertIs(reader(keep),False)

    def test_secret_is_immutable_and_not_exposed(self):
        world = director.fresh_world()
        for truth in ["追债人留下的暗号","裁缝的新商标"]:
            director.remember(world,{"minutes":0,"observations":"你看见一道刻痕。","memories":[
                {"kind":"secret","topic":"廊下刻痕","text":truth,"source":"现场","audience":"hero",
                 "actor":"追债人","motive":"追债","evidence":"刻刀上的缺口与之吻合"}
            ]},0,self.action_id)
        self.assertEqual(len(world["memories"]),1)
        self.assertIn("追债人",world["memories"][0]["text"])
        with campaign.connection() as db:
            db.execute("UPDATE game SET world=?",(campaign.dump(world),))
        self.assertNotIn("追债人",json.dumps(campaign.snapshot(),ensure_ascii=False))

if __name__ == "__main__":
    unittest.main()

