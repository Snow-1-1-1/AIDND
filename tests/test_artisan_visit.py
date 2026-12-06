import unittest
from unittest.mock import patch

from dm import director
from engine import rules
from dm import town_visit
from tests.test_rules import make


class ArtisanVisit(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial();make(self.state,"德鲁伊")
        self.world={**director.fresh_world(),"location":"无冬城 · 货车旁"}

    def context(self,text):
        return director.context(text,[],self.state,self.world,[],"")

    def test_look_for_someone_who_might_teach_is_a_visit(self):
        text="我想把出城的事放一放，去找一位做风灯的手艺人。我想学会分辨灯罩上的印记，有没有人愿意聊？"
        ctx=self.context(text)
        self.assertTrue(town_visit.fits(ctx))
        with patch("dm.deepseek.ask",return_value={"ops":[]}) as ask:director.plan_ops(ctx)
        self.assertIn(rules.schema(self.state,ctx,[]),ask.call_args.args[0])
        self.assertEqual(ask.call_count,1)

    def test_costs_training_travel_and_hazards_keep_full_rules(self):
        for suffix in ("，先给他十枚金币","，去邻镇找他","，我趁机偷听","，正式开始训练","，去那里要三天","，我已经学会了玻璃匠工具熟练"):
            self.assertFalse(town_visit.fits(self.context("我想去找铜匠师傅，问问他愿意教吗"+suffix)))
        self.state["enemies"]["watch"]={"name":"阻拦者","status":"alive","location":self.world["location"]}
        self.assertFalse(town_visit.fits(self.context("我想去找手艺人，问问谁愿意聊。")))
