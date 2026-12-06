import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import check_request as checks
from dm import deepseek
from dm import director
from engine import rules
from books import library
from tests.test_rules import make

ORIGINAL="我选她给的第一条路，现在再试一遍听音复述。我不再靠记木片位置，先在心里按节奏把短音分组，听完一组再复述。让骰子决定是否过关，然后听赫莎告诉我她愿不愿意教我地精语。"
CHECK={"op":"check","actor":"hero","ability":"wis","dc":12,"reason":"听音复述"}
PLACE="河湾镇 · 公会会馆"
RETRY="赫莎朝你推回木片：“我允许你现在再试一遍听音复述。”"


class ExplicitCheck(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,AIDM_SAVE=str(Path(tmp.name)/"new-game.db"));env.start();self.addCleanup(env.stop)
        campaign.init()
        with campaign.connection() as db:
            s,w=campaign.game(db);w["location"]=s["scene_location"]=PLACE
            make(s,"游侠",name="新测听者")
            with patch("engine.checks.dice",return_value=1):rules.apply(s,[CHECK,dict(CHECK,ability="dex",reason="临摹书写")])
            draft={"observations":RETRY,"location":PLACE,"minutes":0,"memories":[{"kind":"event","topic":"新的机会","text":RETRY,"source":"现场","audience":"hero","witness":RETRY}]}
            director.remember(w,draft,0,"fixture")
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
        self.before=self.read()[0]["rolls"]

    def read(self):
        with campaign.connection() as db:return campaign.game(db)

    def run_chat(self,text,plans,scenes=None,die=20):
        ident=str(uuid4());scenes=iter(scenes or [])
        def llm(system,payload,**kw):
            if kw["stage"]=="场景与记忆":return {"observations":next(scenes),"location":PLACE,"minutes":0,"memories":[]}
            if kw["stage"]=="结算复核":return {"ok":True}
            raise AssertionError(kw["stage"])
        # The router's ordinary-chat suggestion deliberately exercises the previous failure.
        ref=library.read(checks.PHB)
        for plan in plans:
            if plan.get("ops"):plan["evidence"]=[{"id":checks.PHB,"quote":"某项考验"}]
        with patch("dm.retrieval.look_up",return_value=([ref],{"topic":"本轮考核","mode":"交谈"},[],False)),patch("dm.planning.plan_ops",side_effect=plans) as planner,patch("dm.deepseek.ask",side_effect=llm),patch("engine.checks.dice",return_value=die):
            msg=campaign.run(ident,text)["messages"][-1]
            self.assertEqual(msg,campaign.run(ident,text)["messages"][-1])
        return msg,planner.call_count

    def test_retries_real_action_not_previous_results_or_scene_winner(self):
        msg,count=self.run_chat(ORIGINAL,[{"ops":[]},{"ops":[CHECK]}],["这次听音检定未通过。","你通过了这一轮听音考核。"])
        self.assertEqual(count,2);self.assertEqual(len(self.read()[0]["rolls"]),3)
        self.assertIn("成功",msg["rolls"][-1]);self.assertIn("通过了",msg["text"])
        self.assertEqual(self.read()[0]["rolls"][-1]["check_reason"],"听音复述")

    def test_failure_has_actual_roll(self):
        msg,_=self.run_chat(ORIGINAL,[{"ops":[CHECK]}],["你这次考过了。","这次听音检定没过。"],die=1)
        self.assertIn("失败",msg["rolls"][-1]);self.assertIn("没过",msg["text"])

    def test_requested_perception_roll_visibility(self):
        for mode, visible in (("", True), ("秘密", False)):
            text=f"我现在做一次{mode}感知（察觉）检定，听听台下有没有脚步声，请掷骰。"
            msg,_=self.run_chat(text,[{"ops":[dict(CHECK,skill="察觉",hidden=True)]}],["你凝神细听。"])
            self.assertEqual(bool(msg["rolls"]),visible)
            self.assertEqual(bool(self.read()[0]["rolls"][-1].get("hidden")),not visible)

    def test_no_new_roll_cannot_announce_result_or_collect_fees(self):
        msg,count=self.run_chat(ORIGINAL,[{"ops":[{"op":"advance","minutes":5}]},{"ops":[]}])
        self.assertEqual(count,2);self.assertIn("待定",msg["text"]);self.assertFalse(msg["rolls"])
        self.assertEqual(self.read()[0]["rolls"],self.before);self.assertFalse(self.read()[0].get("downtime_offers"))

    def test_real_block_can_end_without_exam_or_disclosure(self):
        reason="考场今天已经结束，本日不能再重考"
        with campaign.connection() as db:
            s,w=campaign.game(db);w["memories"].append({"kind":"event","visible":True,"topic":"考场关闭","epoch":0,"time":0,"source":"现场","text":reason})
            db.execute("UPDATE game SET world=?",(campaign.dump(w),))
        msg,count=self.run_chat(ORIGINAL,[{"ops":[],"blocked_check":reason}])
        self.assertEqual(count,1);self.assertIn(reason,msg["text"]);self.assertFalse(msg["rolls"])
        self.assertNotIn("你通过",msg["text"])

    def test_rule_or_history_question_has_no_new_check(self):
        for text in ("我只想知道，让骰子决定是否过关的规则是什么？","怎样用骰子决定成败？","上次听音掷骰是多少？","不用掷骰，我现在只问上次的结果。"):
            self.assertNotEqual(checks.intent(text),"current")
            with patch("dm.retrieval.look_up",return_value=([],{"mode":"交谈","topic":""},[],False)),patch("dm.planning.plan_ops",side_effect=AssertionError("不应判一次新考核")),patch("dm.narration.resolve",return_value={"location":PLACE,"observations":"在这里回顾刚才的检定。","minutes":0,"memories":[]}),patch("dm.handbook_service.answer",return_value=("可以回看先前的骰据。",[])):
                msg=campaign.run(str(uuid4()),text)["messages"][-1]
            self.assertFalse(msg["rolls"]);self.assertEqual(self.read()[0]["rolls"],self.before)

    def test_dice_for_character_generation_or_damage_remain_native(self):
        for text in ("让骰子决定我的初始属性","让骰子决定走哪条路","请直接掷伤害骰"):
            self.assertNotEqual(checks.intent(text),"current")

    def test_bogus_block_and_passive_check_cannot_qualify(self):
        msg,_=self.run_chat(ORIGINAL,[{"ops":[],"blocked_check":"老师拒绝了任何尝试"},{"ops":[dict(CHECK,skill="察觉",passive=True)]}])
        self.assertIn("待定",msg["text"]);self.assertEqual(self.read()[0]["rolls"],self.before)

    def test_downtime_request_is_an_action_if_router_selects_lookup(self):
        with patch("dm.retrieval.look_up",return_value=([],{"mode":"查规则","topic":""},[],False)),patch("dm.planning.plan_ops",return_value={"ops":[]} ) as planner,patch("dm.handbook_service.answer",side_effect=AssertionError("这不是查规则")):
            msg=campaign.run(str(uuid4()),ORIGINAL)["messages"][-1]
        self.assertEqual(planner.call_count,2);self.assertIn("待定",msg["text"])


if __name__=="__main__":unittest.main()
