from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from engine import ability_sources
from dm import campaign
from dm import check_request
from dm import director
from books import library
from dm import party_witnesses
from engine import rules
from engine import rules_group_checks as group
from dm import scene_position
from tests.test_rules import make


class GroupChecks(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        make(self.s,name="砚青");make(self.s,role="companion",name="垂柳")
        self.s["scene_location"]="河岸"
        self.op={"op":"group_check","members":["hero","companion"],"ability":"wis","skill":"求生","dc":12,"reason":"查看浅滩的水纹"}

    def test_even_half_passes_and_branches_and_witnesses_follow_the_group(self):
        for faces,won in (([1,20],True),([20,1],True),([1,1],False)):
            s=deepcopy(self.s)
            with self.subTest(faces=faces),patch("engine.checks.dice",side_effect=faces):
                out=rules.apply(s,[self.op,{"op":"advance","minutes":3,"when":"success"},{"op":"advance","minutes":7,"when":"failure"}])
            self.assertEqual(s["minutes"],3 if won else 7)
            self.assertEqual(len(s["rolls"]),2);self.assertEqual(s["rolls"][-1]["group_success"],won)
            self.assertEqual(s["rolls"][0]["group_required"],1)
            ctx={"输入":"现在我来掷骰，检定这次全队观察浅滩的结果。"}
            self.assertEqual(check_request.receipts(ctx,s,[self.op],s["rolls"])[0]["success"],won)
            draft={"observations":"你们辨认了岸边的水纹。","location":"河岸"}
            receipt=party_witnesses.settle(s,{"ops":[self.op]},draft,ctx["输入"])
            self.assertEqual(set(receipt["witnessed_for"]),{"hero","companion"});self.assertIn("2 人",out[-2])

    def test_odd_group_uses_monsters_printed_bonuses_and_individual_advantage(self):
        for k in ("甲","乙","丙"):rules.apply(self.s,[{"op":"spawn","id":k,"monster":"地精"}])
        op={**self.op,"ability":"dex","skill":"隐匿","dc":15,"members":[{"actor":"甲","advantage":1},"乙","丙"]}
        with patch("engine.checks.dice",side_effect=[1,11,2,3]):rules.apply(self.s,[op])
        a,b,c=self.s["rolls"];self.assertEqual(a["faces"],[1,11]);self.assertEqual([r["modifier"] for r in (a,b,c)],[6,6,6])
        self.assertEqual(c["group_passed"],1);self.assertEqual(c["group_required"],2);self.assertFalse(c["group_success"])

    def test_invalid_members_saves_and_remote_or_unconsenting_members_are_atomic(self):
        rules.apply(self.s,[{"op":"spawn","id":"g","name":"榛木","monster":"地精"}])
        for change in ({"members":["hero","hero"]},{"members":["hero","g"]},{"members":["hero",{"actor":"companion","dc":2}]},
                       {"save":True},{"members":["hero"]},{"members":["hero","ghost"]}):
            original=deepcopy(self.s)
            with self.subTest(change=change),self.assertRaises(ValueError):rules.apply(self.s,[{**self.op,**change}])
            self.assertEqual(self.s,original)
        self.s["party"]["companion"]["travel_location"]="村内"
        with self.assertRaisesRegex(ValueError,"在此"):rules.apply(self.s,[self.op])
        quote="榛木点头，答应和你一同查看浅滩的水纹。"
        with patch("engine.checks.dice",side_effect=[20,4]):rules.apply(self.s,[{**self.op,"members":["hero","g"],"agreements":{"g":quote}}],travel_context={"group_witnesses":[quote]})
        self.assertTrue(self.s["rolls"][-1]["group_success"])

    def test_hidden_checks_read_the_source_and_never_surface_in_recall(self):
        ctx={"资料摘录":[]};hits=[];op={**self.op,"hidden":True}
        self.assertIn(group.SOURCE,ability_sources.read_for_plan(ctx,hits,[op]))
        internal=ability_sources.proof(op,hits,private=True)
        self.assertTrue(any("否则团体检定失败" in p["quote"] for p in internal))
        self.assertFalse(ability_sources.proof(op,hits))
        with patch("engine.checks.dice",side_effect=[12,14]):self.assertEqual(rules.apply(self.s,[op]),[])
        text,evidence=group.recall("刚才的团体检定结果如何？",self.s,lambda *args:True)
        self.assertFalse(evidence);self.assertNotIn("12",text)

    def test_initiative_contributions_require_each_actual_turn_and_survive_reload(self):
        rules.apply(self.s,[{"op":"spawn","id":"g","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=[20,14,1]):rules.apply(self.s,[{"op":"start_combat","actors":["hero","companion","g"]}])
        with patch("engine.checks.dice",return_value=20):
            first=rules.apply(self.s,[self.op,{"op":"advance","when":"success","minutes":3}])
        self.assertTrue(any("结果待定" in s for s in first));self.assertEqual(self.s["minutes"],0)
        with self.assertRaises(ValueError):rules.apply(self.s,[{"op":"group_join","actor":"companion"}])
        state=json.loads(json.dumps(self.s))
        rules.apply(state,[{"op":"turn"}])
        with patch("engine.checks.dice",return_value=1):out=rules.apply(state,[{"op":"group_join","actor":"companion","task":"团体1"}])
        self.assertIn("1 人通过",out[-1]);self.assertEqual(state["combat"]["group_checks"],{})
        self.assertEqual([state["combat"]["budgets"][k]["action"] for k in ("hero","companion")],[0,0])
        with self.assertRaises(ValueError):rules.apply(state,[{"op":"group_join","actor":"companion"}])

    def test_replay_checks_witness_and_returns_original_group_totals(self):
        with patch("engine.checks.dice",side_effect=[18,2]):out=rules.apply(self.s,[self.op])
        visible=lambda who,a,b:who==self.s["party"]["hero"]["id"] and a in out and b in out
        reply,refs=group.recall("刚才我们俩的团体求生检定结果怎样？",self.s,visible)
        self.assertIn("1 人通过",reply);self.assertEqual(refs[0]["id"],group.SOURCE)
        self.s["party"]["hero"]["id"]="新角色"
        self.assertFalse(group.recall("刚才的团体检定结果如何？",self.s,visible)[1])

    def test_team_can_scout_a_crossing_without_walking_it(self):
        q="我和垂柳检视浅滩的水纹，找出能让我们俩一起通过的路线。"
        ctx={"输入":q,"当前地点":"河岸","权威角色与战局":self.s}
        self.assertTrue(scene_position.route_study(q))
        with self.assertRaisesRegex(ValueError,"勘察通路"):
            scene_position.validate({"location":"浅滩中段","observations":"两人一步步踩过去。"},ctx,self.s)
        scene_position.validate({"location":"河岸","observations":"你看见两排行迹；若沿石脊走，你们可以试着到达对岸。"},ctx,self.s)
        self.assertFalse(scene_position.route_study(q+"找到后就直接过河。"))
        self.assertFalse(scene_position.route_study("我从渡口步行穿过浅滩，边走边观察水纹。"))

    def test_group_rule_is_retrieved_and_cited_before_dice(self):
        q="我们都参加这次团体感知（求生）检定，请实际掷骰。"
        self.assertTrue(group.requested(q))
        self.assertIn(group.SOURCE,ability_sources.anticipated(q))
        ctx=director.context(q,[],self.s,director.fresh_world(),[],"")
        ctx["先查书"]=True
        with patch("dm.planning.plan_ops",side_effect=lambda *args:{"ops":[deepcopy(self.op)]}),patch("engine.checks.dice",side_effect=[18,2]):
            plan,after,_,_=campaign.apply_plan(ctx,self.s,[])
        self.assertIn(group.SOURCE,plan["citations"]);self.assertEqual(len(after["rolls"]),2)
        self.assertTrue(all(p["quote"] in library.read(p["id"])["text"] for p in plan["verified"]))

    def test_shared_stakes_in_plain_speech_have_both_collective_and_helper_rules(self):
        text="我们各看不同的水纹，合起来判断一条大家都能走的路线。"
        self.assertTrue(group.requested(text))
        self.assertTrue({group.SOURCE,group.COOP}<=set(ability_sources.anticipated(text)))
        self.assertFalse(group.requested("我和同伴比试，看谁先找到路线。"))
        self.assertFalse(group.requested("不要做团体感知检定，各走各的。"))

    def test_bardic_decision_from_the_second_member_preserves_the_first_roll(self):
        b=rules.bardic
        self.s["party"]["companion"]["effects"]=[{"name":"诗人激励(d6)","source":b.SOURCE,"until":10}]
        q="让同伴先看骰面，再决定团体检定中是否使用激励骰。"
        plan={"ops":[self.op]}
        b.honor_choice(self.s,q,plan)
        with patch("engine.rules.secrets.randbelow",side_effect=[3,7]):result=rules.apply(self.s,plan["ops"],user_request=q)
        self.assertIn("[8]",str(result));self.assertEqual(self.s["rolls"],[])
        state=json.loads(json.dumps(self.s))
        with patch("engine.rules.secrets.randbelow",side_effect=[5]):
            rules.apply(state,[{"op":"bardic","actor":"companion","mode":"decide","use":True}],user_request="使用激励骰")
        self.assertEqual([r["faces"] for r in state["rolls"]],[[4],[8]])
        self.assertTrue(state["rolls"][-1]["group_success"])
