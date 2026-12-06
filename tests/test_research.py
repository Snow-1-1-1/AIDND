from dm import research_review
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from dm import campaign
from dm import director
from books import library
from engine import rules
from engine import rules_downtime as work
from engine import rules_research as research


class ResearchTests(unittest.TestCase):
    access="管理员把旧桥维修卷宗放上桌，允许你查阅和抄录。"
    alternate="另一册有监工签名的账簿已经开放查阅。"
    topic="旧桥铜楔的来历"
    clue="维修卷宗中记有柏松工坊交来的三枚铜楔。"

    def setUp(self):
        self.state=rules.initial()
        rules.apply(self.state,[{"op":"create","name":"迟杉","race":"人类","background":"公会工匠","class":"战士"}])
        self.refs=[library.read(i) for i in (work.DAY,research.SOURCE)]
        self.place="河湾档案室"
        self.world={**director.fresh_world(),"location":self.place}
        self.ctx={"origin":self.place,"research_witnesses":[self.access],"research_clues":{"秘密：旧桥":[self.clue]}}
        self.design={"days_required":1,"finding":{"source":"秘密：旧桥","quote":self.clue},"checks":[],"items":[]}
        self.op={"op":"downtime","mode":"research","topic":self.topic,"access":"渠道1","design":self.design}

    def run_op(self,op,t=None):
        return rules.apply(self.state,[op],self.refs,user_request=t,travel_context=self.ctx)

    def row(self):
        return self.state["party"]["hero"]["downtime"]["research"][0]

    def test_hours_fees_visibility_and_no_second_reward(self):
        a=self.run_op({**self.op,"hours":4},"我花四小时查阅卷宗，研究旧桥铜楔的来历。")
        self.assertEqual((self.row()["days"],self.row()["fees_cp"],self.state["minutes"]),(0,0,240))
        public=campaign.public_party(self.state)
        self.assertNotIn(self.clue,str(public)+str(a))
        self.assertNotIn("research_plans",director.context("继续查档",[],self.state,self.world,self.refs,"")["权威角色与战局"])
        follow={"op":"downtime","mode":"research","project":self.row()["id"],"hours":4}
        b=self.run_op(follow,"继续研究旧桥铜楔的来历，投入四小时。")
        self.assertEqual((self.row()["result"],self.row()["days"],self.row()["fees_cp"],self.state["minutes"]),(self.clue,1,100,480))
        self.assertIn(self.clue,b)
        with self.assertRaisesRegex(ValueError,"结题"):self.run_op(follow)

    def test_check_failure_needs_a_different_source_and_keeps_earned_work(self):
        self.design["checks"]=[{"day":1,"skill":"调查","dc":40}]
        self.run_op(self.op)
        self.assertEqual((self.row()["status"],self.row()["fees_cp"],len(self.state["rolls"])),("待新线索",100,1))
        op={"op":"downtime","mode":"research","project":self.row()["id"]}
        with self.assertRaisesRegex(ValueError,"受阻"):self.run_op(op)
        with self.assertRaisesRegex(ValueError,"新"):self.run_op({**op,"resume_access":"维修卷宗放上桌"})
        self.ctx["research_witnesses"].append(self.alternate)
        with patch("engine.checks.resolve_check",return_value=True):
            self.run_op({**op,"resume_access":"渠道2"})
        self.assertEqual((self.row()["status"],self.row()["fees_cp"],self.state["minutes"]),("已结题",100,480))

    def test_require_materials_witnesses_funds_and_factual_evidence(self):
        cases=[{**self.op,"access":"我有档案可以看"},{**self.op,"design":{**self.design,"items":["私人印鉴"]}},
               {**self.op,"design":{**self.design,"finding":{"source":"秘密：旧桥","quote":"桥匠把秘密直接告诉了我。"}}},
               {**self.op,"design":{**self.design,"finding":{"source":"campaign:L1:1","quote":self.clue}}}]
        before=deepcopy(self.state)
        for op in cases:
            with self.subTest(op=op),self.assertRaises(ValueError):self.run_op(op)
            self.assertEqual(self.state,before)
        self.state["party"]["hero"]["inventory"].clear()
        with self.assertRaises(ValueError):self.run_op(self.op)
        self.assertNotIn("research_plans",self.state)
        self.assertEqual(self.state["minutes"],0)

    def test_denied_archives_and_revoked_permission(self):
        self.ctx["research_witnesses"]=["这些旧桥维修卷宗不对外开放。"]
        with self.assertRaises(ValueError):self.run_op({**self.op,"access":"旧桥维修卷宗"})
        self.ctx["research_witnesses"]=[self.access]
        self.run_op({**self.op,"hours":4})
        self.ctx["research_witnesses"].append("管理员说这些旧桥维修卷宗不再开放。")
        with self.assertRaisesRegex(ValueError,"收回"):self.run_op({"op":"downtime","mode":"research","project":self.row()["id"],"hours":4})
        self.assertEqual((self.state["minutes"],self.row()["fees_cp"]),(240,0))

    def test_time_budget_and_unknown_finding(self):
        self.design.update(days_required=2,finding=None)
        self.run_op({**self.op,"days":2},"我研究旧桥铜楔的来历，投入两天，最多一金币。")
        self.assertEqual((self.row()["days"],self.row()["fees_cp"]),(1,100))
        self.assertNotIn("result",self.row())
        self.run_op({"op":"downtime","mode":"research","project":self.row()["id"]})
        self.assertIn("所选渠道",self.row()["result"])
        self.assertEqual(self.state["minutes"],1920)

    def test_scope_and_normalized_topic(self):
        request="我今天花四小时查阅卷宗，研究旧桥铜楔的来历。"
        self.run_op({**self.op,"topic":request,"hours":4},request)
        self.assertEqual(self.row()["topic"],self.topic)
        full=deepcopy(self.world)
        full["memories"]=[{"kind":"event","topic":"档案","source":"本次亲历 · "+self.place,
                           "text":self.access,"epoch":1,"visible":True}]
        ctx=director.context(request,[],self.state,full,self.refs,"")
        self.assertEqual(research.context(ctx)["research_witnesses"],[])
        self.assertTrue(research.undertaking("我继续研究旧桥铜楔的来历，再投入四小时。"))
        self.assertFalse(research.undertaking("我的研究进度和调查开销是多少？"))

    def test_permitted_campaign_fact_requires_exact_local_passage(self):
        hit=library.read("campaign:L1:1")
        if not hit:
            hit=next(iter(library.search("凡达林",["campaign"],1)))
        clause=next(c.strip() for c in hit["text"].replace("！","。").split("。") if len(c.strip())>=5 and "DM" not in c and "玩家" not in c)
        check={"source":hit["id"],"quote":clause[-20:]}
        self.assertEqual(research._finding(check,[hit],{}),check)
        with self.assertRaises(ValueError):research._finding(check,[],{})

    def test_review_failure_cannot_become_a_player_facing_message(self):
        self.run_op({**self.op,"hours":4})
        with patch("dm.research_review.review",side_effect=research.ResearchReviewError(self.clue)):
            ck=research_review.continuation("我继续研究旧桥铜楔的来历，再投入四小时。",self.state,self.world,[])
        self.assertIsNone(ck)
        self.assertNotIn(self.clue,json.dumps(campaign.public_party(self.state),ensure_ascii=False))

    def test_companion_can_report_an_earned_discovery_only_when_reunited(self):
        rules.apply(self.state,[{"op":"create","actor":"companion","name":"露西","race":"人类","background":"智者","class":"战士"}])
        results=self.run_op({**self.op,"actor":"companion"},"让同伴独自调查旧桥铜楔的来历一天。")
        self.assertNotIn(self.clue,str(results)+str(campaign.public_party(self.state)))
        c=self.state["party"]["companion"]
        r=c["downtime"]["research"][0]
        self.assertEqual(self.state["research_plans"][r["id"]]["discovered"],self.clue)
        c.update(travel_separated=True,travel_location="另一座城")
        request="请同伴向我汇报旧桥铜楔的来历的调查结果。"
        self.assertNotIn(self.clue,research.report(request,self.state,self.world)["fixed_reply"])
        c.pop("travel_separated")
        rules.conditions.apply_condition(self.state,"hero","耳聋",{},[])
        self.assertNotIn(self.clue,research.report(request,self.state,self.world)["fixed_reply"])
        ck=research.report(request.replace("向我汇报","写给我看"),self.state,self.world)
        self.assertIn(self.clue,ck["plan"]["road_scene"]["observations"])
        self.assertIn(self.clue,str(campaign.public_party(self.state)))
        self.state["party"]["hero"]["id"]="另一个人"
        self.assertNotIn(self.clue,str(campaign.public_party(self.state)))

    def test_companion_needs_their_own_access_to_private_records(self):
        rules.apply(self.state,[{"op":"create","actor":"companion","name":"露西","race":"人类","background":"智者","class":"战士"}])
        self.ctx.update(research_by_role={"hero":[self.access],"companion":[]},hero_research_witnesses=[self.access])
        with self.assertRaisesRegex(ValueError,"本人"):self.run_op({**self.op,"actor":"companion"})
        self.ctx["research_by_role"]["companion"].append(self.access)
        self.run_op({**self.op,"actor":"companion"})
        self.assertEqual(self.state["minutes"],480)

    def test_first_partial_session_is_visible_in_character_sheet(self):
        self.run_op({**self.op,"hours":3})
        self.assertIn("180/480",str(campaign.public_party(self.state)))

    def test_can_approach_an_unfamiliar_librarian_without_granting_access(self):
        request="我花一天在档案室向管理员申请借阅卷宗，考证旧桥铜楔的来历。"
        ctx=director.context(request,[],self.state,self.world,self.refs,"")
        self.assertTrue(research.seeking_access(ctx))
        with patch("dm.planning.plan_ops",side_effect=AssertionError("开场只寻找渠道")):
            plan,s,lines,rolls=campaign.apply_plan(ctx,self.state,self.refs)
        self.assertTrue(plan["seeking_research"])
        self.assertEqual((s["minutes"],lines,rolls),(0,[],[]))
        self.assertNotIn("research_plans",s)

    def test_compound_research_keeps_dialogue_without_sending_secret_to_narrator(self):
        self.run_op({**self.op,"hours":4})
        context=director.context("研究旧桥铜楔的来历，并问管理员我们还能坐多久。",[],self.state,self.world,self.refs,"")
        context["世界档案"]=[{"kind":"secret","topic":"旧桥","text":self.clue,"visible":False}]
        routed=[]
        real=director.resolve
        def next_scene(ctx,plan,lines,rolls,state,**kw):
            routed.append((ctx,plan))
            return {"observations":"管理员指了指墙上的钟。","memories":[],"location":self.place,"minutes":0}
        with patch("dm.narration.resolve",side_effect=next_scene):
            scene=real(context,{"ops":[self.op],"guidance":self.clue},["已经查阅三小时。"],[],self.state)
        self.assertIn("墙上的钟",scene["observations"])
        self.assertNotIn(self.clue,str(routed)+str(scene))
