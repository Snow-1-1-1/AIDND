import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import director
from engine import rules
from engine import rules_group_checks as group
from dm import scene_position
from tests.test_rules import make


class GroupBoundaries(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial()
        make(self.state,name="书程")
        make(self.state,role="companion",name="晚棠")
        self.state["scene_location"]="上游河岸"
        self.start={"op":"group_check","members":["hero","companion"],"ability":"str","skill":"运动","dc":12,
                    "reason":"两人必须同时扶住桥板，供队友过河"}
        self.join={"op":"group_join","task":"团体1","actor":"companion"}

    def test_independent_tasks_accept_separate_rolls_and_refuse_forced_group(self):
        for text in ("我们先各自调查两条街，分别记下自己的发现，回来再互相补足。",
                     "这次不用大家一起行动，我和同伴各自调查，不作团体检定。",
                     "团体检定留到明天，今天我们各走各的，各自调查各自的线索。",
                     "我们各走各的，各自调查各自的线索。"):
            with self.subTest(text=text):
                self.assertFalse(group.requested(text))
                group.require_plan(text,[{"op":"check"},{"op":"check"}])
                with self.assertRaises(ValueError):group.require_plan(text,[self.start])

    def test_distinct_subtasks_may_be_followed_by_a_real_group_activity(self):
        text="我们先各自调查门上的印记，然后一起抬起闸门做团体检定。"
        group.require_plan(text,[{"op":"check"},{"op":"check"},self.start])
        group.require_plan("我们分头调查门口，不作团体检定，然后一起抬起闸门做团体检定。",[{"op":"check"},self.start])
        self.assertTrue(group.requested("我们各自调查同一座闸门的两侧，全队一起成败，做团体检定。"))
        self.assertTrue(group.requested("我们各看不同的水纹，合起来判断一条大家都能走的路线。"))
        self.assertTrue(group.requested("全队做团体检定，每个人各自掷骰。"))

    def test_approach_before_inspecting_is_authorized(self):
        ctx={"当前地点":"上游河岸","权威角色与战局":{"party":{}}}
        for text in ("我先赶往南岸，抵达以后再观察浅滩的水纹。",
                     "我先向下游走二十步，再勘察哪里能下脚。",
                     "我和同伴先走到木桥桥头，再观察浅滩的水纹。",
                     "我先到石桥上，再判断从桥上看到的浅滩能不能过。",
                     "我先走到桥头，然后观察浅滩的水纹。"):
            with self.subTest(text=text):
                self.assertFalse(scene_position.route_study(text))
                scene_position.validate({"location":"桥头","observations":"你在桥头观察水纹。"},{**ctx,"输入":text})
        for text in ("我只观察浅滩的水纹，不渡河。","我留在岸上观察浅滩，找出路线之前不出发。",
                     "我和同伴不赶往南岸，先观察浅滩的水纹。",
                     "我想判断浅滩哪里能过，再决定是否出发。"):
            with self.subTest(text=text):
                self.assertTrue(scene_position.route_study(text))
                with self.assertRaises(ValueError):
                    scene_position.validate({"location":"桥头","observations":"你们已经走到桥头。"},{**ctx,"输入":text})

    def test_active_physical_work_requires_each_actual_participant_to_be_capable(self):
        for condition in ("失能","震慑","麻痹"):
            with self.subTest(condition=condition):
                s=copy.deepcopy(self.state);s["party"]["companion"]["conditions"].append(condition)
                before=copy.deepcopy(s)
                with self.assertRaises(ValueError):rules.apply(s,[self.start])
                self.assertEqual(before,s)
                with self.assertRaises(ValueError):rules.apply(s,[{**self.start,"trigger":"凭空出的声响"}])
                with self.assertRaises(ValueError):
                    rules.apply(s,[{**self.start,"trigger":"木板正向下沉"}],travel_context={"group_witnesses":["木板正向下沉"]})

    def pending(self,op):
        s=copy.deepcopy(self.state)
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=(20,14,1)):
            rules.apply(s,[{"op":"start_combat","actors":["hero","companion","g"]}])
        with patch("engine.checks.dice",return_value=20):rules.apply(s,[op])
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,{"AIDM_SAVE":str(Path(t)/"test.sqlite3")}):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(s),))
            with campaign.connection() as db:s,_=campaign.game(db)
        rules.apply(s,[{"op":"turn"}])
        return s

    def test_prior_simultaneous_contributor_must_still_be_present_and_able_after_reload(self):
        base=self.pending(self.start)
        for field,value in (("status","dead"),("travel_location","城内"),("id","新的主角"),("conditions",["失能"])):
            with self.subTest(field=field):
                s=copy.deepcopy(base);s["party"]["hero"][field]=value
                # Old pending records have no explicit continuity flag.
                del s["combat"]["group_checks"]["团体1"]["continuous"]
                n=len(s["rolls"]);minutes=s["minutes"];action=s["combat"]["budgets"]["companion"]["action"]
                out=rules.apply(s,[self.join,{"op":"advance","when":"success","minutes":2},{"op":"advance","when":"failure","minutes":4}])
                self.assertIn("中断","".join(out));self.assertNotIn("团体检定成功","".join(out))
                self.assertEqual((len(s["rolls"]),s["minutes"],s["combat"]["budgets"]["companion"]["action"]),(n,minutes,action))
                self.assertEqual(s["combat"]["group_checks"],{})

    def test_deposited_results_survive_prior_scout_leaving_and_joiner_status_is_transactional(self):
        s=self.pending({**self.start,"reason":"汇总两人在木板上留下的调查记录","ability":"int","skill":"调查"})
        s["party"]["hero"]["travel_location"]="码头"
        for key,v in (("id","替换人"),("conditions",["震慑"]),("travel_location","林外")):
            invalid=copy.deepcopy(s);invalid["party"]["companion"][key]=v
            before=copy.deepcopy(invalid)
            with self.assertRaises(ValueError):rules.apply(invalid,[self.join])
            self.assertEqual(invalid,before)
        with patch("engine.checks.dice",return_value=1):out=rules.apply(s,[self.join])
        self.assertIn("1 人通过",out[-1])


class GroupWitnessPipeline(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        env=patch.dict(os.environ,{"AIDM_SAVE":str(Path(folder.name)/"scene.sqlite3")})
        env.start();self.addCleanup(env.stop)
        no_api=patch.object(deepseek,"ask",side_effect=AssertionError("只允许本地规则结算"))
        no_api.start();self.addCleanup(no_api.stop)
        campaign.init()
        self.s=rules.initial();make(self.s,name="砚青");make(self.s,role="companion",name="垂柳")
        self.world=director.fresh_world();self.world["location"]=self.s["scene_location"]="河岸"
        rules.apply(self.s,[{"op":"spawn","id":"g","monster":"地精","name":"榛木"}])
        with patch("engine.checks.dice",side_effect=(20,12,1)):
            rules.apply(self.s,[{"op":"start_combat","actors":["hero","companion","g"]}])
        self.op={"op":"group_check","actor":"hero","members":["hero","companion"],"ability":"dex","dc":12,
                 "reason":"两人同时稳住自己的重心，免于摔倒"}
        self.work={**self.op,"members":["hero","g"],"ability":"wis","skill":"求生","reason":"查看浅滩的水纹"}

    def record(self,scene,*,risk="",place="河岸",viewers=("hero","companion"),relayed=False,old=False):
        with campaign.connection() as db:number=db.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
        key=f"scene-{number}";text="我们一起观察眼前的动静。"
        world={**self.world,"location":place}
        draft={"observations":scene,"location":place,"relayed":relayed}
        receipt={"witness_version":1,"witnessed_for":{k:self.s["party"][k]["id"] for k in viewers}}
        if old:receipt["witnessed_for"]["hero"]="前任主角"
        ck={"world":world,"state":self.s,"draft":draft,"outcomes":[],"sources":[],"witness_receipt":receipt,
            "plan":{"ops":[],"risk":risk}}
        campaign.start(key,text);campaign.advance(key,"new","resolved",ck)
        campaign.run(key,text)
        with campaign.connection() as db:return campaign.messages(db,0)[-1]

    def plan(self,op,request="我们一起应对眼前的事。",state=None):
        state=state if state is not None else self.s
        with campaign.connection() as db:recent=campaign.messages(db,0,limit=9)
        ctx=director.context(request,recent,state,self.world,[],"")
        with patch("dm.planning.plan_ops",side_effect=lambda *_:{"ops":[copy.deepcopy(op)]}),patch("engine.checks.dice",return_value=15):
            return campaign.apply_plan(ctx,state,[])

    def test_saved_consent_allows_normal_action_and_cannot_be_a_trigger(self):
        quote="榛木点头，答应和你一同查看浅滩的水纹。"
        self.record(quote)
        _,after,_,rows=self.plan({**self.work,"agreements":{"g":quote}})
        self.assertEqual(len(rows),1);self.assertTrue(rows[0]["group_pending"])
        self.assertEqual(after["combat"]["budgets"]["hero"]["action"],0)
        self.assertEqual(after["combat"]["budgets"]["g"]["action"],1)
        with self.assertRaises(deepseek.ModelError):
            self.plan({**self.op,"trigger":"答应和你一同查看浅滩的水纹"})
        self.record("榛木说：“我不愿再和你查看浅滩的水纹。”")
        with self.assertRaises(deepseek.ModelError):self.plan({**self.work,"agreements":{"g":quote}})

    def test_remote_old_role_relay_and_conditional_consent_are_not_authorization(self):
        quote="榛木愿意和你一同查看浅滩的水纹"
        for scene,opts in ((quote+"。",{"place":"村内"}),(quote+"。",{"old":True}),
                           (quote+"。",{"viewers":("companion",)}),(quote+"。",{"relayed":True}),
                           ("如果先付两枚金币，"+quote+"。",{}),("你听到路人说："+quote+"。",{})):
            with self.subTest(scene=scene,opts=opts):
                self.record(scene,**opts)
                with self.assertRaises(deepseek.ModelError):self.plan({**self.work,"agreements":{"g":quote}})
        self.record("榛木愿意和你一同查看门上的箭痕。")
        with self.assertRaises(deepseek.ModelError):
            self.plan({**self.work,"agreements":{"g":"榛木愿意和你一同查看门上的箭痕"}})
        different_speaker="榛木没有开口，渡船夫愿意和你一同查看浅滩的水纹。"
        self.record(different_speaker)
        with self.assertRaises(deepseek.ModelError):self.plan({**self.work,"agreements":{"g":different_speaker}})

    def test_current_shared_event_consumed_once_and_survives_save_reload(self):
        scene="你们脚下的木板突然下沉，两人都晃了一下。远处传来一声钟响。"
        m=self.record(scene,risk="离开岸边可能遇到麻烦。")
        self.assertEqual(m["text"][m["scene_offset"]:],scene);self.assertEqual(m["scene_moment"],group.moment(self.s))
        op={**self.op,"trigger":"木板突然下沉"}
        _,after,_,rows=self.plan(op)
        self.assertEqual(len(rows),2);self.assertEqual(rows[-1]["group_trigger_event"],[m["action_id"],m["scene_offset"]])
        self.assertTrue(rows[-1]["group_success"])
        self.assertEqual(after["combat"]["budgets"],self.s["combat"]["budgets"])
        with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(after),))
        with campaign.connection() as db:reloaded,_=campaign.game(db)
        with self.assertRaises(deepseek.ModelError):self.plan({**op,"trigger":"脚下的木板突然下沉"},state=reloaded)
        _,_,_,bell=self.plan({**op,"trigger":"远处传来一声钟响","reason":"及时辨清钟声来自哪个方向","ability":"wis"},state=reloaded)
        self.assertNotEqual(bell[-1]["group_trigger_event"],rows[-1]["group_trigger_event"])
        new_companion=copy.deepcopy(self.s);new_companion["party"]["companion"]["id"]="新同行者"
        with self.assertRaises(deepseek.ModelError):self.plan(op,state=new_companion)
        with self.assertRaises(deepseek.ModelError):self.plan({**op,"reason":"主动勘察桥上的水纹"})
        with self.assertRaises(deepseek.ModelError):self.plan(op,"我们先调查桥上的水纹。")
        rules.apply(self.s,[{"op":"turn"}])
        with self.assertRaises(deepseek.ModelError):self.plan(op)

    def test_risk_reported_conditional_future_and_older_scene_never_trigger(self):
        trigger="木板突然下沉";op={**self.op,"trigger":trigger}
        for scene,opts in (("太阳还在河面上。",{"risk":trigger+"。"}),
                           ("如果踩上去，"+trigger+"，你们就会滑落。",{}),
                           ("桥工喊：“昨天木板突然下沉。今天我才来报信。”",{}),
                           ("木板突然下沉了。",{"place":"村里"}),("木板突然下沉了。",{"old":True}),
                           ("木板突然下沉了。",{"viewers":("hero",)}),("木板突然下沉了。",{"relayed":True})):
            with self.subTest(scene=scene,opts=opts):
                self.record(scene,**opts)
                with self.assertRaises(deepseek.ModelError):self.plan(op)
        self.record("木板会突然下沉。")
        with self.assertRaises(deepseek.ModelError):self.plan({**op,"trigger":"木板会突然下沉"})
        self.record("木板突然下沉了。");self.record("桥面已经恢复平稳。")
        with self.assertRaises(deepseek.ModelError):self.plan(op)
