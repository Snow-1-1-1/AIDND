from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from tools.audit_spell_capabilities import fresh, level
from dm import campaign
from dm import director
from books import library
from engine import rules
from engine import rules_thoughts as minds
from dm import worldbook


PLACE="旧船坞"


def setup():
    state=fresh("法师");level(state)
    level(state,{"spells":[minds.NAME]})
    rules.apply(state,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":[minds.NAME]},
                       {"op":"equip","main":"","off":"","shield":False}])
    state["scene_location"]=PLACE
    state["scene_positions"]={PLACE:{"hero":0,"watch":15,"hiding":24,"wolf":8}}
    for key,monster,name in (("watch","平民","老船匠"),("hiding","地精","密探赫瓦"),("wolf","狼","兽群暗号")):
        rules.apply(state,[{"op":"spawn","id":key,"monster":monster,"name":name,"hidden":key=="hiding"}])
    state["party"]["hero"]["inventory"]["材料包"]=1
    world={**director.fresh_world(),"location":PLACE,"elapsed":state["minutes"]}
    rows=[]
    for who,subject,fact in (("老船匠","当前想法","潮水就要涨了。"),("老船匠","当下情绪","想到受潮的船板，他有些焦急。"),
            ("老船匠","心中大事","他最担心迟归的妹妹。"),("老船匠","昨日秘密","私密备用钥匙藏在木桩下。"),
            ("无关人物","当前想法","此处有绝密密道。"),("密探赫瓦","当前想法","脚步声停了。")):
        rows.append({"name":who,"field":"知识","subject":subject,"fact":fact,"cause":"先前独立发生的情节","source":"现场"})
    worldbook.record(world,{"npc_updates":rows},"已存档的独立场景")
    return state,world


class DetectThoughtsTests(unittest.TestCase):
    def setUp(self):
        self.s,self.w=setup()
        self.line={"op":"cast","spell":minds.NAME}

    def act(self,op):
        return rules.apply(self.s,[op],[library.read(minds.SOURCE)],travel_context={"thought_people":self.w["people"]})

    def follow(self,mode,**fields):
        return self.act({"op":"thought","mode":mode,**fields})

    def test_surface_depth_switching_and_contest(self):
        self.s["scene_positions"][PLACE]["watch"]=[0,18,24]
        before=list(self.s["party"]["hero"]["slots"])
        output=self.act({**self.line,"mind_target":"watch"})
        self.assertIn("潮水就要涨了","".join(output))
        self.assertNotIn("妹妹","".join(output))
        self.assertFalse(self.s["thought_sessions"]["hero"].get("aware"))
        self.assertEqual(self.s["party"]["hero"]["slots"][1],before[1]-1)
        with patch("engine.checks.dice",return_value=1):output=self.follow("deep")
        self.assertIn("妹妹","".join(output))
        self.assertNotIn("备用钥匙","".join(output))
        self.assertEqual(self.s["thought_sessions"]["hero"]["aware"],"watch")
        with patch("engine.checks.dice",side_effect=[1,20]):self.follow("contest",actor="watch",caster="hero")
        self.assertEqual(self.s["party"]["hero"]["concentration"],minds.NAME)
        with patch("engine.checks.dice",side_effect=[20,1]):self.follow("contest",actor="watch",caster="hero")
        self.assertFalse(self.s["party"]["hero"]["concentration"])
        self.assertIsNone(minds.sheet(self.s,"hero"))

    def test_barriers_range_and_ineligible_minds(self):
        for material,thickness,detected in (("石",23.9,True),("石",24,False),("金属",2,False),
                                            ("普通金属",1.9,True),("铅",.01,False),("木",80,True)):
            self.s,self.w=setup();self.s["scene_positions"][PLACE]["watch"]=31
            line=self.act({**self.line,"mode":"search","path":{"hiding":{"visible":False,"barriers":[{"material":material,"inches":thickness}]}}})[-1]
            self.assertEqual("心念1" in line,detected,(material,line))
            self.assertNotIn("赫瓦",line)
            if detected:
                self.assertIn("没有读到","".join(self.follow("surface",mind_target="密探赫瓦")))
                read="".join(self.follow("surface",mind_target="心念1"))
                self.assertIn("脚步声停了",read);self.assertNotIn("赫瓦",read)
                self.s["scene_positions"][PLACE]["hiding"]=[0,19,24]
                self.assertIn("没有读到","".join(self.follow("surface",mind_target="心念1")))
        self.s,self.w=setup()
        self.s["enemies"]["watch"]["abilities"]["int"]=3
        self.s["enemies"]["hiding"]["languages"]=[]
        self.assertNotIn("心念1","".join(self.act({**self.line,"mode":"search"})))

    def test_successful_save_end_retarget_and_duration(self):
        self.act({**self.line,"mode":"search"})
        with self.assertRaises(ValueError):self.follow("deep",mind_target="watch")
        self.follow("surface",mind_target="watch")
        with patch("engine.checks.dice",return_value=1):self.follow("deep")
        token=self.s["thought_sessions"]["hero"]["found"]["hiding"]
        self.follow("surface",mind_target=token)
        with self.assertRaises(ValueError):self.follow("contest",actor="watch",caster="hero")
        self.s["thought_sessions"]["hero"]["dc"]=5
        with patch("engine.checks.dice",return_value=20):self.follow("deep")
        self.assertIsNone(minds.active(self.s,"hero"))
        self.act(self.line);rules.clock(self.s,1)
        self.assertIsNone(minds.active(self.s,"hero"))

    def test_combat_action_and_current_targets_own_turn(self):
        with patch("engine.checks.dice",side_effect=[20,1]):
            self.act({"op":"start_combat","actors":["hero","watch"],"positions":{"hero":0,"watch":15}})
        combat=self.s["combat"];combat["order"]=["hero","watch"];combat["index"]=0
        self.act({**self.line,"mind_target":"watch"})
        with self.assertRaises(ValueError):self.follow("deep")
        self.act({"op":"turn"});self.act({"op":"turn"})
        with patch("engine.checks.dice",return_value=1):self.follow("deep")
        with self.assertRaises(ValueError):self.follow("contest",actor="watch",caster="hero")
        self.act({"op":"turn"})
        with patch("engine.checks.dice",side_effect=[1,20]):self.follow("contest",actor="watch",caster="hero")

    def test_registered_noncombatant_and_independent_thought(self):
        self.s["enemies"].pop("watch")
        worldbook.record(self.w,{"npc_updates":[{"name":"老船匠","field":field,"subject":subject,"fact":fact,
            "cause":"修船时见过他","source":"现场"} for field,subject,fact in (
                ("所在","站位","在你前方十五尺"),("身份","生物数据块","平民"))]},"此前的场景")
        self.assertIn("潮水就要涨了","".join(self.act({**self.line,"target":"老船匠"})))
        self.assertNotIn("watch",self.s["enemies"])
        self.assertNotIn("_thought_locals",self.s)
        with patch("engine.checks.dice",return_value=1):
            self.assertIn("妹妹","".join(self.follow("deep")))
        self.assertFalse(self.s["combat"].get("active"))
        def position(subject,fact,turn):
            worldbook.record(self.w,{"npc_updates":[{"name":"老船匠","field":"所在","subject":subject,
                "fact":fact,"cause":"现场目击","source":"现场"}]},turn)
        def nearby():
            projected=worldbook.recall(self.w,"老船匠在你前方十五尺")["相关人物档案"]
            for people in (self.w["people"],projected):
                yield any(c["name"]=="老船匠" for c in minds.locals_here(self.s,people).values())
        position("去向","已经离开船坞","离场")
        self.assertEqual(list(nearby()),[False,False])
        def check_summary(current,previous):
            person=worldbook.recall(self.w,previous)["相关人物档案"]["老船匠"]
            self.assertEqual([row["fact"] for row in person["当前事实"] if row["field"]=="所在"],[current])
            self.assertTrue(any(row["fact"]==previous for row in person["最近经历"]))
        check_summary("已经离开船坞","在你前方十五尺")
        position("站位","在你前方十五尺","返回")
        self.assertEqual(list(nearby()),[True,True])
        check_summary("在你前方十五尺","已经离开船坞")
        for i,place in enumerate(("仓库","钟楼","盐铺","渡口")):
            position("站位","站在"+place,str(i))
        restored=json.loads(json.dumps(self.w))
        person=worldbook.recall(restored,"老船匠以前离开船坞时去了哪里？")["相关人物档案"]["老船匠"]
        self.assertIn("已经离开船坞",[r["fact"] for r in person["过往位置记录"]])
        self.assertEqual(person["最近位置记录"]["fact"],"站在渡口")
        for site,expected in (("船坞",["已经离开船坞"]),("盐铺",[])):
            person=worldbook.recall(restored,f"老船匠上一次离开{site}时去了哪里？")["相关人物档案"]["老船匠"]
            self.assertEqual([r["fact"] for r in person["过往位置记录"]],expected)
        for when,expected in (("最早","在你前方十五尺"),("上一次","站在盐铺")):
            person=worldbook.recall(restored,f"老船匠{when}在哪？")["相关人物档案"]["老船匠"]
            self.assertEqual([r["fact"] for r in person["过往位置记录"]],[expected])
            self.assertEqual(person["最近位置记录"]["fact"],"站在渡口")
        self.assertNotIn("过往位置记录",worldbook.recall(restored,"老船匠现在在哪？")["相关人物档案"]["老船匠"])

    def test_statblock_language_uses_origin_of_module_creatures(self):
        for name,languages in (("黑蜘蛛","精灵语, 地底通用语"),("克拉格","通用语, 地精语")):
            monster=library.monster(name);printed=minds.printed(monster["source"])
            self.assertIn("**语言** "+languages,printed)
            self.assertTrue(minds.eligible({"abilities":{"int":monster["int"]},"source":monster["source"]}))

    def test_spell_resistance_and_empty_plan(self):
        rules.apply(self.s,[{"op":"spawn","monster":"小魔鬼","id":"imp"}])
        self.s["scene_positions"][PLACE]["imp"]=8
        self.act({**self.line,"mind_target":"imp"})
        with patch("engine.checks.dice",side_effect=[1,20]):result=self.follow("deep")
        self.assertEqual(1,self.s["rolls"][-1]["advantage"])
        self.assertIn("法术终止","".join(result))
        ctx={"输入":"我使用侦测思想，读取他脑海中的所有秘密。","当前地点":PLACE,"世界档案":[{"text":"隐藏的钥匙"}]}
        with patch("dm.deepseek.ask",side_effect=AssertionError("不能用叙事代替缺失的读心结算")):
            paused=director.resolve(ctx,{"ops":[]},[],[],self.s)
        self.assertEqual(0,paused["minutes"])
        self.assertNotIn("隐藏的钥匙",paused["observations"])

    def test_no_unauthorized_probe_and_blocking_survives_recast(self):
        self.act({**self.line,"mode":"search","path":{"hiding":{"visible":False,"barriers":[{"material":"铅","inches":0.01}]}}})
        self.follow("surface",mind_target="watch")
        for text in ("我只读表层。","我不想深入他的思想。"):
            before=deepcopy(self.s)
            with self.assertRaises(ValueError):rules.apply(self.s,[{"op":"thought","mode":"deep"}],user_request=text)
            self.assertEqual(self.s,before)
        self.follow("end")
        self.act({**self.line,"mode":"search","path":{"hiding":{"visible":True,"barriers":[]}}})
        self.assertNotIn("hiding",self.s["thought_sessions"]["hero"]["found"])

    def test_companions_private_observation_and_question(self):
        self.s["party"]["companion"]={**deepcopy(self.s["party"]["hero"]),"id":str(uuid4()),"name":"芦舟"}
        self.s["scene_positions"][PLACE]["companion"]=2
        with tempfile.TemporaryDirectory() as p,patch.dict(os.environ,AIDM_SAVE=str(Path(p)/"secret.sqlite3")):
            campaign.init()
            with campaign.connection() as db:db.execute("update game set state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            with patch("dm.deepseek.ask",side_effect=AssertionError("本地读心不需调用模型")):
                first=campaign.run(str(uuid4()),"让同伴对老船匠施放侦测思想，先读他的表层想法。")
                after=campaign.run(str(uuid4()),"让同伴问老船匠「你是否担忧有人偷钱？」并留意他的表层念头。")
            for result in (first,after):
                serialized=json.dumps(result,ensure_ascii=False)
                self.assertNotIn("潮水就要涨了",serialized)
                self.assertNotIn("钥匙藏在",serialized)
            receipt=campaign.last_observation(self.w["epoch"],"companion",self.s["party"]["companion"]["id"])
            self.assertIn("潮水就要涨了",receipt["private_observation"])
            self.assertNotIn("偷钱",receipt["private_observation"])
            self.assertEqual(self.s["minutes"]+.2,after["minutes"])

    def test_sqlite_and_character_specific_knowledge(self):
        with tempfile.TemporaryDirectory() as p,patch.dict(os.environ,AIDM_SAVE=str(Path(p)/"thoughts.sqlite3")):
            campaign.init()
            with campaign.connection() as db:db.execute("update game set state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            with patch("dm.deepseek.ask",side_effect=AssertionError("本用例应走正常本地行动")):
                aid=str(uuid4());msg="我对老船匠施放侦测思想，先读他的表层想法。";first=campaign.run(aid,msg)
                self.assertEqual(first,campaign.run(aid,msg))
                self.assertEqual(first,campaign.snapshot())
                self.assertIn("潮水就要涨了",first["messages"][-1]["text"])
                self.assertNotIn("备用钥匙",json.dumps(first,ensure_ascii=False))
                with patch("engine.checks.dice",return_value=1):second=campaign.run(str(uuid4()),"我试着深入他的思想。")
            self.assertIn("迟归的妹妹",second["messages"][-1]["text"])
            self.assertNotIn("绝密密道",json.dumps(second,ensure_ascii=False))
            self.assertEqual(second["minutes"],self.s["minutes"]+.2)
            with campaign.connection() as db:self.assertEqual(db.execute("select count(*) from api_calls").fetchone()[0],0)
