from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from engine import ability_sources as source
from dm import campaign
from dm import director
from dm import handbook_service as handbook
from books import library
from engine import rules
from tests.test_rules import make


class CheckSourcesTests(unittest.TestCase):
    def test_inferred_impersonation_reads_actor_rule_for_either_side_before_rolling(self):
        listener={"ability":"wis","skill":"洞悉"}
        performer={"ability":"cha","skill":"欺瞒","impersonating":True}
        for first,second in ((listener,performer),(performer,listener)):
            hits=[]
            op={"op":"contest",**first,"opponent":second,"reason":"辨别真假"}
            added=source.read_for_plan({},hits,[op])
            self.assertEqual(added.count(source.ACTOR),1)
            self.assertIn("至少 1 分钟",next(h["text"] for h in hits if h["id"]==source.ACTOR))
        self.assertNotIn(source.ACTOR,source.for_side({"ability":"cha","skill":"欺瞒"}))
        self.assertIn(source.ACTOR,source.for_side({**listener,"reason":"辨认模仿船长的声音"}))

    def test_all_eighteen_skills_have_their_exact_printed_section_before_rolling(self):
        for skill,ability in rules.SKILL.items():
            with self.subTest(skill=skill):
                ctx={"资料摘录":[]};hits=[];op={"op":"check","ability":ability,"skill":skill}
                refs=source.read_for_plan(ctx,hits,[op])
                self.assertIn(source.skill_ref(skill),refs)
                proof=source.proof(op,hits)
                self.assertTrue(any(e["quote"].startswith(skill+" ") for e in proof))
                for e in proof:self.assertIn(e["quote"],library.read(e["id"])["text"])
                self.assertEqual(source.read_for_plan(ctx,hits,[op]),[])

    def test_variant_passive_tool_and_save_read_distinct_rules_and_hidden_rolls_stay_private(self):
        ctx={"资料摘录":[]};hits=[]
        cases=[({"op":"check","ability":"str","skill":"威吓"},source.VARIANT),
               ({"op":"check","ability":"int","skill":"调查","passive":True},source.PASSIVE),
               ({"op":"check","ability":"dex","tool":"木雕工具"},source.TOOL),
               ({"op":"check","ability":"con","save":True},source.SAVE)]
        for op,key in cases:
            source.read_for_plan(ctx,hits,[op])
            self.assertIn(key,[e["id"] for e in source.proof(op,hits)])
            self.assertFalse(source.proof({**op,"hidden":True},hits))
        self.assertNotIn(source.VARIANT,source.for_side(cases[-1][0]))

    def test_player_can_get_the_jump_and_balance_text_without_naming_a_skill(self):
        self.assertIn("phb:r182-786",[h["id"] for h in handbook.query_hits("查规则，我助跑后跳过裂缝，最多能跳多远？")])
        s=rules.initial();make(s);w=director.fresh_world()
        q="我想沿湿滑的窄木梁保持平衡，试着走到铃旁。"
        with patch("dm.deepseek.ask",return_value={"searches":[],"claims":[],"mode":"行动"}):
            hits,*_=director.look_up(q,[],s,w)
        self.assertIn(source.ABILITY["dex"],[h["id"] for h in hits])

    def test_repeated_passive_task_uses_ten_and_five_for_advantage_without_a_d20(self):
        s=rules.initial();make(s);base=rules.mod(s["party"]["hero"],"str")
        s["party"]["hero"]["feats"].append("观察力")
        with patch("engine.checks.dice",side_effect=AssertionError("被动检定没有d20")):
            for n in (1,0,-1):
                rules.apply(s,[{"op":"check","ability":"str","dc":12,"passive":True,"advantage":n,"reason":"反复抬起吊杆"}])
                self.assertEqual(s["rolls"][-1]["total"],10+base+5*n)

    def test_inferred_unanticipated_skill_gets_a_second_ruling_before_the_first_die(self):
        s=rules.initial();make(s);q="我尝试还原这个古老的习惯。";w=director.fresh_world()
        ctx=director.context(q,[],s,w,[],"");ctx["先查书"]=True;calls=[]
        def infer(context,feedback=""):
            calls.append({h["id"] for h in context["资料摘录"]})
            self.assertFalse(s["rolls"])
            return {"ops":[{"op":"check","actor":"hero","ability":"int","skill":"历史","dc":13,"reason":"还原习惯的历史"}]}
        with patch("dm.planning.plan_ops",side_effect=infer),patch("engine.checks.dice",return_value=14) as dice:
            plan,after,_,_=campaign.apply_plan(ctx,s,[])
        self.assertNotIn(source.ABILITY["int"],calls[0])
        self.assertIn(source.ABILITY["int"],calls[1])
        self.assertEqual(dice.call_count,1)
        self.assertIn(source.ABILITY["int"],plan["citations"]);self.assertEqual(len(after["rolls"]),1)

    def test_actual_private_and_mixed_checks_keep_private_sources_out_of_public_receipts(self):
        state=rules.initial();make(state)
        public={"op":"check","ability":"cha","skill":"表演","dc":12,"reason":"招呼客人"}
        secret={"op":"check","ability":"int","skill":"调查","dc":12,"reason":"辨认痕迹","hidden":True}
        for ops in ([secret],[secret,public]):
            ctx=director.context("我在集市看看。",[],state,director.fresh_world(),[],"")
            ctx["先查书"]=True
            with patch("dm.planning.plan_ops",side_effect=lambda *args:{"ops":deepcopy(ops)}),patch("engine.checks.dice",return_value=5):
                plan,after,shown,_=campaign.apply_plan(ctx,state,[])
            self.assertEqual(len(after["rolls"]),len(ops))
            self.assertNotIn("调查",str(plan["verified"]));self.assertNotIn(source.ABILITY["int"],plan["citations"])
            self.assertFalse(any("辨认痕迹" in item for item in shown))
            if len(ops)==1:self.assertEqual(plan["verified"],[])
            else:self.assertIn(source.ABILITY["cha"],plan["citations"])


class ContestTests(unittest.TestCase):
    def test_recall_voice_contest_uses_visible_saved_rolls(self):
        from engine import rules_contests
        question="刚才声音模仿被识破了吗？"
        op={"op":"contest","ability":"wis","skill":"洞悉","reason":"辨认模仿船长的声音",
            "opponent":{"actor":"companion","ability":"cha","skill":"欺瞒"}}
        for faces,expected in (([20,1],"听出了"),([1,20],"没能辨出"),([10,11],"维持原状")):
            state=deepcopy(self.s)
            with patch("engine.checks.dice",side_effect=faces):rules.apply(state,[op])
            saved=json.loads(json.dumps(state))
            reply,refs=rules_contests.recall(question,saved,lambda *_:True)
            self.assertEqual((reply,refs),rules_contests.recall("刚才的模仿被识破了吗？",saved,lambda *_:True))
            self.assertIn(expected,reply)
            passage=next(ref["quote"] for ref in refs if ref["id"]==source.ACTOR)
            self.assertIn("至少 1 分钟",passage)
            self.assertIn("便会意识到声音是模仿出来的",passage)
            self.assertIn(passage,library.read(source.ACTOR)["text"])
            private,refs=rules_contests.recall(question,saved,lambda *_:False)
            self.assertIn("没有可核对",private)
            self.assertEqual(refs,[])
            with patch("engine.checks.dice",side_effect=[1,5]):rules.apply(saved,[self.op])
            self.assertIsNone(rules_contests.recall("刚才的模仿被识破了吗？",saved,lambda *_:True))
            self.assertEqual(reply,rules_contests.recall("上次那段声音模仿，有人听出来了吗？",saved,lambda *_:True)[0])

    def test_listener_contests_an_actors_impersonation(self):
        self.s["party"]["companion"]["feats"].append("演员")
        question="我仔细听，想听出对方是不是在模仿船长的声音。"
        self.assertIn("phb:r165-1077",source.anticipated(question))
        self.assertFalse(source.simple_check(question))
        for skill,faces in (("欺瞒",[3,4,18]),("表演",[3,4,18]),("游说",[3,4])):
            state=deepcopy(self.s)
            op={"op":"contest","ability":"wis","skill":"洞悉","reason":"识别假船长",
                "opponent":{"actor":"companion","ability":"cha","skill":skill,"impersonating":True}}
            with patch("engine.checks.dice",side_effect=faces):rules.apply(state,[op])
            self.assertEqual([r["faces"] for r in state["rolls"]],[[3],faces[1:]])

    def setUp(self):
        self.s=rules.initial();make(self.s,"战士",name="阿衡");make(self.s,"战士",role="companion",name="阿槐")
        self.s["scene_location"]="集市"
        self.op={"op":"contest","ability":"dex","opponent":{"actor":"companion","ability":"dex"},"reason":"同时抢到架上彩带"}

    def test_escape_only_releases_the_contested_hold_on_a_win(self):
        from engine import rules_contests
        target=self.s["party"]["hero"]
        target["condition_sources"]=[{"name":"擒抱","caster_id":"companion"}]
        text="我试着用体操挣脱他的擒抱。"
        ref="phb:p195-s8:1"
        self.assertIn(ref,source.anticipated(text))
        contest={**self.op,"skill":"体操","opponent":{"actor":"companion","ability":"str","skill":"运动"},"reason":"挣脱擒抱"}
        clear={"op":"ruling","kind":"clear","name":"擒抱","when":"success","target":"hero","origin":"companion","source":ref,"reason":"成功挣脱"}
        for wrong in ([contest],[contest,{**clear,"when":"tie"}],[contest,{**clear,"origin":None}]):
            with self.assertRaises(ValueError):rules_contests.require_plan(text,wrong,self.s)
        for faces,held in (([20,1],False),([1,20],True)):
            state=deepcopy(self.s)
            ops=[contest,clear]
            rules_contests.require_plan(text,ops,state)
            with patch("engine.checks.dice",side_effect=faces):rules.apply(state,ops,[library.read(ref)])
            self.assertEqual(bool(rules.conditions.origins(state["party"]["hero"],"擒抱")),held)

    def test_escape_in_combat_spends_action_even_on_tie_or_loss(self):
        from engine import rules_contests
        rules.apply(self.s,[dict(op="spawn",id="g",monster="地精")])
        with patch("engine.checks.dice",side_effect=[20,8,1]):
            rules.apply(self.s,[dict(op="start_combat",actors=["hero","companion","g"],positions={"hero":0,"companion":5,"g":15})])
        ref="phb:p195-s8:1"
        hits=[library.read(ref)]
        rules.conditions.apply_condition(self.s,"hero","擒抱",dict(origin="companion",source=ref),[])
        text="我用运动挣脱他的擒抱。"
        for faces,verdict in (([9,9],"tie"),([1,20],"loss"),([20,1],"win")):
            state=deepcopy(self.s)
            plan=rules_contests.escape_plan(text,state,hits)
            with patch("engine.checks.dice",side_effect=faces):rules.apply(state,plan["ops"],hits)
            self.assertEqual(state["rolls"][-2]["contest_outcome"],verdict)
            self.assertEqual(bool(rules.conditions.origins(state["party"]["hero"],"擒抱")),verdict!="win")
            self.assertEqual(state["combat"]["budgets"]["hero"]["action"],0)
            self.assertEqual(state["combat"]["budgets"]["companion"]["action"],1)
            if verdict!="win":
                saved=deepcopy(state)
                with self.assertRaisesRegex(ValueError,"行动已用"),patch("engine.checks.dice",side_effect=AssertionError):
                    rules.apply(state,plan["ops"],hits)
                self.assertEqual(state,saved)

    def test_ankheg_escape_uses_printed_dc_and_one_action(self):
        from engine import rules_contests
        rules.apply(self.s,[{"op":"spawn","id":"bug","monster":"掘地虫"}])
        with patch("engine.checks.dice",side_effect=[20,1]):
            rules.apply(self.s,[{"op":"start_combat","actors":["hero","bug"],"positions":{"hero":0,"bug":5}}])
        ref=library.statblock_id(rules.actor(self.s,"bug")["source"])
        rules.conditions.apply_condition(self.s,"hero","擒抱",{"origin":"bug","source":ref},[])
        for named,skill,face,held in (("运动","运动",1,True),("敏捷（特技）","体操",20,False),("杂技","体操",1,True)):
            text=f"我用{named}挣脱他的擒抱。"
            state=deepcopy(self.s)
            hits=[library.read(ref)]
            plan=rules_contests.escape_plan(text,state,hits)
            self.assertEqual(plan["ops"][1]["skill"],skill)
            rules_contests.require_plan(text,plan["ops"],state)
            with patch("engine.checks.dice",side_effect=[face]):rules.apply(state,plan["ops"],hits)
            self.assertEqual(state["rolls"][-1]["dc"],13)
            self.assertEqual(state["combat"]["budgets"]["hero"]["action"],0)
            self.assertEqual(bool(rules.conditions.origins(state["party"]["hero"],"擒抱")),held)

    def test_totals_have_no_dc_and_exactly_one_conditional_branch_can_run(self):
        for faces,verdict,minutes in (([20,2],"win",1),([1,19],"loss",2),([8,8],"tie",3)):
            s=deepcopy(self.s)
            with self.subTest(verdict=verdict),patch("engine.checks.dice",side_effect=faces):
                output=rules.apply(s,[self.op,*[{"op":"advance","when":k,"minutes":i} for i,k in enumerate(("success","failure","tie"),1)]])
            a,b=s["rolls"];self.assertEqual(a["contest_outcome"],verdict)
            self.assertNotIn("dc",a);self.assertNotIn("dc",b)
            self.assertEqual(s["minutes"],minutes)
            self.assertFalse(any("目标 10" in v for v in output))
            if verdict=="tie":
                self.assertIsNone(a["contest_winner"]);self.assertIsNone(b["contest_winner"])
                self.assertTrue(any("维持对抗前" in v for v in output))

    def test_a_monsters_printed_skill_and_each_sides_advantage_are_applied(self):
        rules.apply(self.s,[{"op":"spawn","id":"g","monster":"地精"}])
        plan={**self.op,"advantage":1,"opponent":{"actor":"g","ability":"dex","skill":"隐匿","advantage":-1}}
        with patch("engine.checks.dice",side_effect=[4,15,20,7]):rules.apply(self.s,[plan])
        a,b=self.s["rolls"];self.assertEqual(a["faces"],[4,15]);self.assertEqual(b["faces"],[20,7])
        self.assertEqual(b["modifier"],6)
        self.assertEqual(b["total"],13)

    def test_remote_passive_self_or_forged_dc_rejected_atomically(self):
        for bad in ({"dc":5},{"opponent":{"actor":"hero","ability":"str"}},
                    {"opponent":{"actor":"companion","ability":"dex","passive":True}},
                    {"opponent":{"actor":"somebody","ability":"dex"}}):
            before=deepcopy(self.s)
            with self.subTest(bad=bad),self.assertRaises(ValueError):rules.apply(self.s,[{**self.op,**bad}])
            self.assertEqual(before,self.s)
        self.s["party"]["companion"]["travel_location"]="桥头"
        with self.assertRaisesRegex(ValueError,"在场"):rules.apply(self.s,[self.op])

    def test_no_public_rolls_in_a_hidden_contest_and_no_item_granted_for_winning(self):
        inv=deepcopy(self.s["party"]["hero"]["inventory"])
        with patch("engine.checks.dice",side_effect=[20,1]):
            self.assertEqual(rules.apply(self.s,[{**self.op,"hidden":True}]),[])
        self.assertEqual(self.s["party"]["hero"]["inventory"],inv)
        self.assertTrue(all(r["hidden"] for r in self.s["rolls"]))

    def test_initiator_spends_the_action_in_combat_and_defender_keeps_theirs(self):
        rules.apply(self.s,[{"op":"spawn","id":"g","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=[20,2,1]):rules.apply(self.s,[{"op":"start_combat","actors":["hero","companion","g"]}])
        before=deepcopy(self.s)
        other={**self.op,"actor":"companion","opponent":{"actor":"hero","ability":"dex"}}
        with self.assertRaises(ValueError):rules.apply(self.s,[other])
        self.assertEqual(before,self.s)
        with patch("engine.checks.dice",side_effect=[8,15]):rules.apply(self.s,[self.op])
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["action"],0)
        self.assertEqual(self.s["combat"]["budgets"].get("companion"),before["combat"]["budgets"].get("companion"))

    def test_preview_opponents_die_then_resume_the_same_competition(self):
        from dm import check_request
        b=rules.bardic
        self.s["party"]["companion"]["effects"]=[{"name":"诗人激励(d6)","source":b.SOURCE,"until":10}]
        q="现在请给我掷骰，我和同伴同时抢同一条彩带，让同伴先看骰面再决定是否用激励骰。"
        plan={"ops":[self.op]}
        b.honor_choice(self.s,q,plan);preview=plan["ops"][0]
        self.assertEqual(preview["actor"],"companion");self.assertIsNone(check_request.validate_plan({"输入":q},self.s,plan))
        with patch("engine.rules.secrets.randbelow",side_effect=[9,7]):
            msg=rules.apply(self.s,[preview],user_request=q)
        self.assertIn("[8]",str(msg));self.assertEqual(self.s["rolls"],[])
        s=json.loads(json.dumps(self.s))
        with patch("engine.rules.secrets.randbelow",side_effect=[5]) as entropy:
            rules.apply(s,[{"op":"bardic","mode":"decide","actor":"companion","use":True}],user_request="使用激励骰")
        self.assertEqual(entropy.call_count,1)
        a,c=s["rolls"];self.assertEqual((a["faces"],c["faces"]),([10],[8]))
        self.assertEqual(c["contest_winner"],"companion");self.assertIn(("诗人激励 d6",6),c["extra"])

    def test_recalled_contest_needs_both_public_rolls_and_the_current_heros_witness(self):
        from engine import rules_contests as contests
        with patch("engine.checks.dice",side_effect=[4,12,19,1]):rules.apply(self.s,[self.op,{**self.op,"hidden":True}])
        q="刚才那场对抗检定谁赢了？"
        observed=self.s["rolls"][:2];ident=self.s["party"]["hero"]["id"]
        visible=lambda who,a,b:who==ident and [a,b]==[r["text"] for r in observed]
        text,proof=contests.recall(q,self.s,visible)
        self.assertIn("阿槐胜出",text);self.assertIn("[4]",text);self.assertEqual(proof[0]["id"],source.CONTEST)
        self.assertFalse(contests.recall(q,self.s,lambda *args:False)[1])
        self.s["party"]["hero"]["id"]="different"
        self.assertFalse(contests.recall(q,self.s,lambda *args:True)[1])
        self.assertIsNone(contests.recall(q+"然后我再跟她比一次。",self.s,visible))

    def test_visible_scene_cannot_award_a_tied_prize_or_reverse_the_winner(self):
        from engine import rules_contests as contests
        for faces in ([9,9],[1,16]):
            s=deepcopy(self.s)
            with patch("engine.checks.dice",side_effect=faces):rules.apply(s,[self.op])
            with self.assertRaises(ValueError):contests.verify_scene({"observations":"阿衡率先抓住彩带。"},s["rolls"])
            contests.verify_scene({"observations":"如果阿衡赢了，下次就让他先挑颜色。"},s["rolls"])
