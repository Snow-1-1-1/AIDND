import http.client
import os
import unittest
import tempfile
from pathlib import Path
from books import catalog
from dm import campaign, retrieval
from copy import deepcopy
from unittest.mock import patch

from dm import action_plans, deepseek, narration, persistence
from engine import casting, checks, high_magic, initiative, rules, rules_conditions, rules_images, rules_statblocks
from tests.test_rules import make


class TurnResilience(unittest.TestCase):
    def test_settled_empty_plan_uses_public_receipt(self):
        ctx={"输入":"等等","世界档案":[],"资料摘录":[],"当前地点":"营地","_engine_settled":True}
        public=["冰墙出现在30尺处。"]
        with patch.object(deepseek,"ask",return_value={"observations":"","memories":[]}) as model:
            scene=narration.resolve(ctx,{"ops":[],"guidance":"庄家藏了牌"},public,[],{"party":{}})
        self.assertEqual(model.call_count,3)
        self.assertIn(public[0],scene["observations"])
        self.assertNotIn("藏了牌",scene["observations"])

    def test_pure_narrative_and_campaign_anchors(self):
        ctx={"输入":"我听他继续说。","世界档案":[],"当前地点":"营地",
             "资料摘录":[{"id":"campaign:L134:1","kind":"campaign","title":"沿途","text":"车队经过。"}],
             "主线与人物":{"最近主线锚点":[{"id":"campaign:L122"}]}}
        body="雨点敲在车篷上，车夫停下来听你说话。"
        for anchor,expected,count in (("campaign:L122","",1),("campaign:L134","campaign:L134:1",1),("campaign:L999","",3)):
            draft={"observations":body,"location":"营地","minutes":0,"memories":[],
                   "storyline":{"id":anchor,"cause":"车队经过","route":"主线"}}
            with self.subTest(anchor=anchor), patch.object(deepseek,"ask",side_effect=lambda *a,**kw:deepcopy(draft)) as model:
                result=narration.resolve(ctx,{"ops":[]},[],[],{"party":{}})
                self.assertEqual((result["observations"],result["storyline"]["id"],model.call_count),(body,expected,count))
                if count==3:self.assertIn("campaign:L134:1",model.call_args_list[1].args[1]["修正要求"])
        with patch.object(deepseek,"ask",return_value={"observations":"","memories":[]}):
            with self.assertRaises(deepseek.ModelError):narration.resolve(ctx,{"ops":[]},[],[],{"party":{}})

    def test_colloquial_opening(self):
        for prompt in ("开始吧","开始","我准备好了","准备好了","出发","出发吧","启程","动身","走吧"):
            with self.subTest(prompt=prompt), tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"table.sqlite")):
                persistence.init()
                with persistence.connection() as db:
                    state,world=persistence.game(db)
                    make(state)
                    db.execute("UPDATE game SET state=?", (persistence.dump(state),))
                with patch.object(deepseek,"ask",side_effect=AssertionError("标准开场无需模型")):
                    result=campaign.run("start",prompt)
                self.assertIn("无冬城",result["location"])
                with persistence.connection() as db:
                    _,world=persistence.game(db)
                    self.assertTrue(world["story"][0]["id"].startswith("campaign:"))

    def test_resume_or_cancel_empty_rolled_save(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"turn.sqlite")):
            persistence.init()
            with persistence.connection() as db:
                state,world=persistence.game(db)
                make(state)
                db.execute("UPDATE game SET state=?", (persistence.dump(state),))
            with persistence.connection() as db:state,world=persistence.game(db)
            ck={"rolls":[],"state":state,"world":world,"plan":{"ops":[]},"sources":[],"outcomes":[]}
            for action in ("discard","opening"):
                persistence.start(action,"我在这里等候。")
                persistence.advance(action,"new","rolled",ck)
                self.assertTrue(campaign.snapshot()["pending"]["can_discard"])
                if action=="discard":persistence.cancel(action)
                else:
                    with patch.object(deepseek,"ask",return_value={"observations":"","memories":[]}):
                        result=campaign.run(action,"我在这里等候。")
                        self.assertIn("无冬城",result["location"])
                    with persistence.connection() as db:
                        self.assertEqual(db.execute("SELECT stage FROM turns WHERE id=?",(action,)).fetchone()[0],"done")
                self.assertIsNone(campaign.snapshot()["pending"])

    def test_known_transformation_retrieves_exact_rule(self):
        state=checks.initial()
        make(state)
        state["party"]["hero"]["prepared"]=["完全变形术"]
        with patch.object(retrieval,"lookup_hints",return_value={"mode":"行动","searches":[]}):
            hits,*_=retrieval.look_up("把这块石头变成一只猫",[],state,retrieval.fresh_world())
        self.assertTrue(any("完全变形术" in h["title"] for h in hits))

    def test_discard_requires_unchanged_checkpoint(self):
        state=checks.initial()
        for stage in ("initiative","rolled"):
            for rolls,after,expected in (([],state,True),([{"hidden":True}],state,False),([],{**state,"minutes":8},False)):
                row={"stage":stage,"checkpoint":persistence.dump({"rolls":rolls,"state":after})}
                self.assertEqual(persistence.can_discard(row,state,{}),expected)

    def test_incomplete_body_retries_once(self):
        with patch.dict(os.environ,MODEX_REVIEWER_API_KEY="fixture"), patch.object(deepseek.time,"sleep"), patch(
                "dm.deepseek.open_response",side_effect=http.client.IncompleteRead(b"{}")) as transport:
            with self.assertRaises(deepseek.ModelError) as error:deepseek.ask("test",{})
        self.assertIsInstance(error.exception.__cause__,http.client.IncompleteRead)
        self.assertEqual([c.kwargs["timeout"] for c in transport.call_args_list],[60,60])

    def test_measurements(self):
        for text,expected in (("专注，至多一小时",60),("1 日",1440),("7 日",10080),("10 日",14400),
                              ("半小时",30),("九十九分钟",99)):
            self.assertEqual(casting.duration_minutes(text),expected)
        self.assertEqual(casting.duration_minutes(catalog.spell_details()["蛛网术"]["duration"]),60)
        for text,expected in (("5尺",5),("五尺",5),("15",15)):
            self.assertEqual(rules_images.number(text,"边长"),expected)
        with self.assertRaises(rules_images.ImpossibleImage):
            rules_images.image_spec({},"次级幻影",{"form":"creature","name":"人影"})

    def test_true_seeing_and_uuid(self):
        state=checks.initial()
        make(state)
        hero=state["party"]["hero"]
        self.assertIs(checks.actor(state,hero["id"]),hero)
        state["enemies"]["foe"]={"conditions":["隐形"]}
        self.assertFalse(rules_conditions.sees_unit(state,"hero","foe",5))
        high_magic.resolve(state,{"target":"hero"},[],"hero","真知术",6,15)
        self.assertEqual(hero["effects"][-1]["until"],state["minutes"]+60)
        self.assertTrue(rules_conditions.sees_unit(state,"hero","foe",120))
        self.assertFalse(rules_conditions.sees_unit(state,"hero","foe",121))

    def test_exhausted_named_ally_stops_after_one_retry(self):
        state=checks.initial()
        make(state)
        state["party"]["companion"]=deepcopy(state["party"]["hero"])
        state["party"]["companion"].update(id="a"*32,name="夜歌")
        state["campaign_id"]="shattered_obelisk_part2"
        ctx={"输入":"请夜歌行动","资料摘录":[],"世界档案":[],"当前地点":"营地","近期对话":[]}
        op={"op":"use","actor":"a"*32,"name":"回避"}
        with patch("dm.planning.plan_ops",return_value={"ops":[op]}) as planner, patch(
                "engine.transactions.apply",side_effect=checks.ActionUnavailable("本回合该类行动已用","companion")) as apply:
            plan,after,public,rolls=action_plans.apply_plan(ctx,state,[])
        self.assertEqual(planner.call_count,2)
        self.assertEqual(apply.call_args.args[1][0]["actor"],"companion")
        self.assertIn("本回合该类行动已用",plan["unrolled"])
        self.assertIs(after,state)
        self.assertEqual(public+rolls,[])

    def test_legendary_choice_save_and_downed_party(self):
        state=checks.initial()
        make(state)
        rules.apply(state,[{"op":"spawn","id":"m","monster":"远古红龙"},{"op":"start_combat","actors":["hero","m"]}])
        before=deepcopy(state)
        rules_statblocks.legendary_end(state,"hero",[],{})
        self.assertEqual(state,before)
        lines=[]
        with patch.object(checks,"dice",return_value=1):
            self.assertTrue(checks.d20(state,lines,"魅力豁免",0,19,actor_key="m",save_ability="cha")[0])
        self.assertIn("原始未过，因传奇抗性改为成功",state["rolls"][-1]["text"])
        state["party"]["hero"].update(status="dying",hp=0)
        initiative.next_turn(state,[])
        self.assertFalse(state["combat"]["active"])
