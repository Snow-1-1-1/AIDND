from dm import help_review
from copy import deepcopy
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from dm import help_chat
from engine import rules as r
from tests.test_rules import make


def table(*,initiative=False,job="游荡者"):
    state=r.initial()
    for role,name in (("hero","清弦"),("companion","绿砚")):
        make(state,job,role,name=name)
    state["scene_location"]="营地"
    state["scene_positions"]={"营地":{"hero":0,"companion":3}}
    if initiative:
        for key,name in (("rat","灰耳"),("other","砾尾")):
            r.apply(state,[{"op":"spawn","id":key,"monster":"地精","name":name}])
        with patch("engine.checks.dice",side_effect=[20,15,6,1]):
            r.apply(state,[{"op":"start_combat","actors":["hero","companion","rat","other"],
                           "positions":{"hero":0,"rat":5,"other":10,"companion":20}}])
        assert state["combat"]["order"][0]=="hero"
    return state


def skill_help(**options):
    return {"op":"help","actor":"hero","ally":"companion","task":"抬起木箱","method":"托住另一端一起用力","ability":"str","skill":"运动",**options}


def check(**options):
    return {"op":"check","actor":"companion","ability":"str","skill":"运动","dc":14,"reason":"抬起木箱","help_task":"抬起木箱",**options}


def feint(**options):
    return {"op":"help","actor":"hero","ally":"companion","target":"rat","method":"以假动作干扰灰耳",**options}


class HelpActionTests(unittest.TestCase):
    def test_shared_chess_set_uses_leads_training_and_actual_reach(self):
        s=table()
        task="复盘龙棋残局"
        method="摆出双方刚才的走法"
        op=skill_help(task=task,method=method,ability="int",skill=None,tool="整套龙棋")
        helper,lead=(s["party"][k] for k in ("hero","companion"))
        helper["inventory"]["整套龙棋"]=1
        lead["tools"]=["龙棋"]
        r.apply(s,[op],travel_context={"help_decisions":{("hero","companion",task,method):{"can_attempt":True,"useful":True}}})
        roll=check(ability="int",skill=None,reason=task,help_task=task,tool="整套龙棋")
        s["scene_positions"]["营地"]["companion"]=[0,0,6]
        with self.assertRaisesRegex(ValueError,"实际可用"):r.apply(s,[roll])
        s["scene_positions"]["营地"]["companion"]=[0,3,4]
        with patch("engine.checks.dice",side_effect=[7,14]):r.apply(s,[roll])
        self.assertEqual(s["rolls"][-1]["total"],14+r.mod(lead,"int")+r.proficiency(lead))
        self.assertFalse(s.get("help_actions"))

    def test_descriptive_check_labels_preserve_the_work_and_actual_object(self):
        self.assertTrue(r.cooperation.shares_task("检查同僚的信纸上是否有压痕","在斜光下检查同僚的信纸，寻找书写留下的压痕"))
        self.assertFalse(r.cooperation.shares_task("检查蓝色信纸上的压痕","检查红色信纸上的压痕"))
        self.assertFalse(r.cooperation.shares_task("检查铜门的锁芯","检查铜门的铰链"))

    def test_requested_check_waits_for_matching_lead_while_future_act_stays_pending(self):
        text="我托住另一端帮忙，由绿砚来做运动检定。"
        for ops in ([skill_help()],[skill_help(),check(reason="攀上岩壁")],[skill_help(),check(actor="hero")],[check(advantage=1)]):
            with self.assertRaises(ValueError):r.cooperation.require_plan(text,ops)
        r.cooperation.require_plan(text,[skill_help(),check()])
        r.cooperation.require_plan("我帮忙，下次由绿砚来做运动检定。",[skill_help()])
        s=table();public=r.apply(s,[skill_help()])
        draft=director.resolve({"输入":"我先在旁帮忙。","当前地点":"营地"},{"ops":[skill_help()]},public,[],s)
        self.assertEqual(draft["observations"],public[0]);self.assertEqual(s["rolls"],[])

    def test_only_lead_rolls_and_only_for_this_task(self):
        state=table();r.apply(state,[skill_help()])
        self.assertEqual(state["rolls"],[])
        with patch("engine.checks.dice",return_value=10):
            for options in ({"reason":"攀上岩壁"},{"save":True},{"actor":"hero"},{"skill":"调查"},{"help_task":"抬起石板"}):
                r.apply(state,[check(**options)])
                self.assertNotIn("assisted_by",state["rolls"][-1])
            r.apply(state,[check()])
            self.assertEqual(state["rolls"][-1]["assisted_by"][0]["helper"],"hero")
            self.assertEqual(len(state["rolls"][-1]["faces"]),2)
            r.apply(state,[check()]);self.assertEqual(len(state["rolls"][-1]["faces"]),1)

    def test_cancellation_and_hidden_check_still_consume_once(self):
        state=table();r.apply(state,[skill_help()])
        with patch("engine.checks.dice",return_value=10):out=r.apply(state,[check(advantage=-1,hidden=True)])
        self.assertEqual(out,[]);self.assertEqual(state["rolls"][-1]["advantage"],0)
        self.assertEqual(state["rolls"][-1]["assisted_by"][0]["name"],"清弦")
        self.assertNotIn("help_actions",state)

    def test_only_actual_useful_work_individual_eligibility_and_physical_tools(self):
        state=table()
        with self.assertRaisesRegex(ValueError,"穿针"):r.apply(state,[skill_help(task="给这根针穿针引线")])
        locked=skill_help(task="撬开铜锁",method="稳住锁身并保持张力",ability="dex",skill=None,tool="盗贼工具")
        state["party"]["hero"]["tools"].remove("盗贼工具")
        with self.assertRaisesRegex(ValueError,"熟练"):r.apply(state,[locked])
        state["party"]["hero"]["tools"].append("盗贼工具")
        state["party"]["companion"]["inventory"].pop("盗贼工具",None)
        r.apply(state,[locked])
        self.assertGreater(state["party"]["hero"]["inventory"]["盗贼工具"],0)
        r.apply(state,[check(skill=None,tool="盗贼工具",ability="dex",reason="撬开铜锁",help_task="撬开铜锁")])
        self.assertEqual(len(state["rolls"][-1]["assisted_by"]),1)
        self.assertFalse(state["party"]["companion"]["inventory"].get("盗贼工具"))
        state["party"]["hero"]["inventory"].pop("盗贼工具")
        with self.assertRaisesRegex(ValueError,"真实"):r.apply(state,[locked])

    def test_open_method_uses_book_and_adjudication_while_player_cannot_self_approve(self):
        state=table();op=skill_help(task="辨认受潮的契约",ability="int",skill="调查",method="把两张纸迎着斜光对齐比较水印")
        with self.assertRaisesRegex(ValueError,"核实"):r.apply(state,[{**op,"useful":True}])
        for valid in (False,True):
            with patch("dm.deepseek.ask",return_value={"can_attempt":True,"useful":valid,"reason":"这能帮助看清两处水印。"}):
                decisions=help_review.review(state,[op],{"输入":"我把两张纸迎着光，帮她对照水印。"})
            out=r.apply(state,[op],travel_context={"help_decisions":decisions})
            self.assertEqual(bool(state.get("help_actions")),valid)
            self.assertEqual("未能" in "".join(out),not valid)

    def test_distinct_target_ally_and_next_actual_attack_even_if_disadvantaged(self):
        state=table(initiative=True);r.apply(state,[feint()])
        self.assertEqual(state["combat"]["budgets"]["hero"]["action"],0)
        self.assertEqual(state["combat"]["positions"]["companion"],20)
        def roll(a,t,disadv=False):
            r.d20(state,[],"试验攻击",2,12,attack=True,actor_key=a,target_key=t,disadvantage=disadv)
            return state["rolls"][-1]
        with patch("engine.checks.dice",return_value=2):
            self.assertNotIn("assisted_by",roll("hero","rat"))
            self.assertNotIn("assisted_by",roll("companion","other"))
            result=roll("companion","rat",True)
            self.assertFalse(result["success"]);self.assertEqual(result["advantage"],0)
            self.assertEqual(result["assisted_by"][0]["target"],"rat")
            self.assertNotIn("assisted_by",roll("companion","rat"))

    def test_until_start_of_helpers_next_turn_and_real_weapon_attack(self):
        state=table(initiative=True)
        r.apply(state,[feint(),{"op":"turn"}])
        self.assertEqual(state["combat"]["order"][state["combat"]["index"]],"companion")
        # Use an actual equipped weapon within its legal reach.
        r.apply(state,[{"op":"move","actor":"companion","feet":-12}])
        with patch("engine.checks.dice",return_value=3):
            r.apply(state,[{"op":"attack","actor":"companion","target":"rat"}])
        self.assertTrue(any(row.get("assisted_by") for row in state["rolls"]))
        state=table(initiative=True);r.apply(state,[feint()])
        for _ in range(4):r.apply(state,[{"op":"turn"}])
        self.assertNotIn("help_actions",state)

    def test_cannot_reach_self_or_out_of_turn_atomic_rollback(self):
        state=table(initiative=True)
        for op in (feint(target="other"),feint(target="hero"),feint(action="bonus"),feint(ally="hero"),feint(actor="companion",ally="hero"),feint(ally="rat",target="other")):
            old=deepcopy(state)
            with self.assertRaises(ValueError):r.apply(state,[op])
            self.assertEqual(old,state)
        r.apply(state,[feint()])
        with self.assertRaises(ValueError):r.apply(state,[feint()])

    def test_separation_replacement_and_rest_expire_ongoing_work(self):
        for mode in ("separated","new_id","rest"):
            state=table();r.apply(state,[skill_help()])
            if mode=="separated":state["party"]["hero"].update(travel_separated=True,travel_location="别处")
            elif mode=="new_id":state["party"]["hero"]["id"]="different-character"
            else:r.apply(state,[{"op":"rest","kind":"short"}])
            r.apply(state,[check()])
            self.assertNotIn("assisted_by",state["rolls"][-1]);self.assertNotIn("help_actions",state)

    def test_two_helpers_apply_to_one_roll_and_late_rejection_rolls_back(self):
        state=table()
        for key in ("first","second","attacker"):
            r.apply(state,[{"op":"spawn","id":key,"monster":"地精","name":key}])
        with patch("engine.checks.dice",side_effect=[20,15,10,1]):
            r.apply(state,[{"op":"start_combat","actors":["first","second","attacker","hero"],
                            "positions":{"first":4,"second":5,"attacker":3,"hero":0}}])
        for key in ("first","second"):
            r.apply(state,[feint(actor=key,ally="attacker",target="hero"),{"op":"turn"}])
        with patch("engine.checks.dice",return_value=3):
            r.d20(state,[],"合击",0,15,attack=True,actor_key="attacker",target_key="hero")
            first=state["rolls"][-1]
            self.assertEqual({row["helper"] for row in first["assisted_by"]},{"first","second"})
            self.assertEqual(len(first["faces"]),2)
            r.d20(state,[],"第二击",0,15,attack=True,actor_key="attacker",target_key="hero")
            self.assertEqual(len(state["rolls"][-1]["faces"]),1)
        state=table();r.apply(state,[skill_help()])
        with self.assertRaises(ValueError):r.apply(state,[check(),{"op":"item","item":"油","quantity":-999,"reason":"无效"}])
        self.assertTrue(state["help_actions"]);self.assertEqual(state["rolls"],[])

    def test_limited_shared_tools_cancel_or_commit(self):
        s=table();r.apply(s,[skill_help(),{"op":"abandon_help","actor":"companion"}])
        self.assertFalse(s.get("help_actions"))
        locked=skill_help(task="撬开铜锁",method="保持锁芯张力",ability="dex",skill=None,tool="盗贼工具")
        s["party"]["companion"]["inventory"].pop("盗贼工具")
        r.apply(s,[locked]);s["scene_positions"]["营地"]["companion"]=25
        with self.assertRaises(ValueError):
            r.apply(s,[check(ability="dex",reason="撬开铜锁",help_task="撬开铜锁",tool="盗贼工具",skill=None)])
        self.assertTrue(s["help_actions"])
        s=table(initiative=True);r.apply(s,[feint()])
        with self.assertRaisesRegex(ValueError,"下一回合"):r.apply(s,[{"op":"abandon_help"}])
        self.assertEqual(len(s["help_actions"]),1)

    def test_chat_feint_evidence_current_state_reload_and_retry(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{"AIDM_SAVE":folder+"/game.sqlite3"}):
            campaign.init();state=table(initiative=True)
            with campaign.connection() as db:
                _,world=campaign.game(db);world["location"]="营地"
                db.execute("update game set state=?,world=?",(campaign.dump(state),campaign.dump(world)))
            text="我用协助动作，分散灰耳的注意力，让绿砚更容易攻击它。"
            ident=str(uuid4());msg=campaign.run(ident,text)["messages"][-1]
            self.assertEqual(msg["stats"]["calls"],0);self.assertEqual({v["id"] for v in msg["evidence"]},set(r.cooperation.REFS))
            self.assertEqual(campaign.run(ident,text)["messages"][-1]["text"],msg["text"])
            campaign.init()
            query=campaign.run(str(uuid4()),"我正在协助谁？")["messages"][-1]
            self.assertIn("绿砚",query["text"])
            with campaign.connection() as db:state,_=campaign.game(db)
            self.assertEqual(len(state["help_actions"]),1);self.assertEqual(state["combat"]["budgets"]["hero"]["action"],0)
