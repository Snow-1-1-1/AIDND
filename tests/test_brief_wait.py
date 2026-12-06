from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from dm import director
from engine import knowledge_domain
from engine import rules


class ShortWaitTests(TestCase):
    def setUp(self):
        self.state=rules.initial()
        rules.apply(self.state,[{"op":"create","name":"知秋","race":"人类","class":"牧师","subclass":"知识领域","background":"士兵"}])
        world={**director.fresh_world(),"location":"木匠工坊"}
        self.question="我在工坊原地等待十分钟。"
        self.ctx=director.context(self.question,[],self.state,world,[],"")

    def test_existing_scene_and_appointments_reach_the_model_with_the_wait(self):
        self.ctx["世界档案"]=[{"topic":"约好午前敲门","text":"五分钟后有人敲门。"}]
        with patch("dm.deepseek.ask",return_value={"ops":[{"op":"advance","minutes":5}]}) as ask:
            plan=director.plan_ops(self.ctx)
        self.assertTrue(director.brief_wait(self.ctx))
        self.assertIn("推进到中断",ask.call_args.args[0])
        self.assertIn("五分钟后有人敲门",str(ask.call_args.args[1]))
        self.assertEqual(plan["ops"][0]["minutes"],5)
        with patch("dm.deepseek.ask",return_value={"ops":[]}) as ask:
            director.plan_ops(self.ctx,"需要重新处理实际的阻拦事件")
        self.assertIn("推进到中断",ask.call_args.args[0])
        self.assertEqual(ask.call_args.args[1]["引擎上次提示"],"需要重新处理实际的阻拦事件")

    def test_questions_new_locations_combat_and_compound_actions_use_full_rules(self):
        for question in ("可以原地等待十分钟吗？","我在城堡原地等待十分钟。","我原地等待十分钟然后追查脚印。",
                         "我原地停留三小时。","我原地等待十分钟，同时观察屋里。"):
            with self.subTest(question=question):self.assertFalse(director.brief_wait({**self.ctx,"输入":question}))
        self.assertFalse(director.brief_wait({**self.ctx,"此处原模组与实际变化":{"冒险原文":"有巡逻"}}))
        for field,value in (("combat",{"active":True}),("enemies",{"wolf":{"status":"alive","location":"木匠工坊"}})):
            ctx=deepcopy(self.ctx);ctx["权威角色与战局"][field]=value
            self.assertFalse(director.brief_wait(ctx))

    def test_wait_reads_active_rule_and_records_only_an_actual_expiry(self):
        c=self.state["party"]["hero"];c["xp"]=300
        rules.apply(self.state,[{"op":"level"},{"op":"feature","name":"岁月知识","skill":"巧手"}])
        world={**director.fresh_world(),"location":"木匠工坊"}
        with patch("dm.deepseek.ask",return_value={"searches":[],"claims":[],"mode":"行动"}):
            sources,*_=director.look_up(self.question,[],self.state,world)
        self.assertIn(knowledge_domain.AGES_REF,{r["id"] for r in sources})
        later=deepcopy(self.state)
        rules.clock(later,4)
        self.assertIsNone(knowledge_domain.expiry_receipt(self.state,later))
        rules.clock(later,6)
        self.assertIn("巧手的临时熟练到期",knowledge_domain.expiry_receipt(self.state,later))
        self.assertIsNone(knowledge_domain.expiry_receipt(later,later))
