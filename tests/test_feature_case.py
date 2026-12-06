import copy
import unittest
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import feature_case
from dm import feature_rules
from books import library
from engine import rules
from tests.test_build import raise_level
from tests.test_rules import make


class FeatureCaseTests(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial()
        make(self.state,"吟游诗人")
        make(self.state,"战士","companion")
        self.ref=library.read("phb:r53-1559")
        self.quote="该生物在进行单次属性检定、攻\n击检定、豁免检定时可以使用该激励骰"
        self.ctx={"输入":"唱歌激励听得见的同伴","当前地点":"营地","近期对话":[],"先查书":True,
                  "资料摘录":[self.ref],"权威角色与战局":self.state}
        self.op={"op":"feature","actor":"hero","target":"companion","name":"诗人激励","action":"bonus"}
        self.binding={"op":"book_binding","actor":"hero","name":"诗人激励","subject":"companion","source":self.ref["id"],
                      "quote":self.quote,"reason":"已听到同伴唱的曲子","trigger":"检定、攻击或豁免",
                      "consequence":"由持有者选择追加一枚 d6，使用后失去。","end_condition":"一次使用或经过10分钟","minutes":10}

    def plan(self,ops):
        return {"ops":copy.deepcopy(ops),"verified":[{"id":self.ref["id"],"quote":self.quote}]}

    def verdict(self,needs=None):
        needs=[{"step":1,"kind":"lasting","when":"always"}] if needs is None else needs
        return {"ok":True,"decisions":[{"step":0,"source":self.ref["id"],"resolution":"获得一次持续十分钟的激励骰。",
                                        "narrative_only":not needs,"needs":needs}]}

    def test_same_heading_uses_actual_job_race_and_class_path(self):
        for j,ability,page in (("武僧","无甲防御",78),("野蛮人","无甲防御",48),("德鲁伊","施法",66),("吟游诗人","施法",52)):
            with self.subTest(job=j):
                c=make(rules.initial(),j)
                self.assertEqual([r["start"] for r in feature_rules.sources(c,ability)],[page])
        elf=make(rules.initial(),"德鲁伊",race="木精灵")
        orc=make(rules.initial(),"战士",race="半兽人")
        for card,page in ((elf,23),(orc,41)):
            ref=feature_rules.sources(card,"黑暗视觉")[0]
            self.assertEqual(ref["start"],page)
            self.assertIn(ref["feature_text"],library.read(ref["id"])["text"])
        for dom,damage in (("生命领域","光耀"),("诡术领域","毒素")):
            state=rules.initial();make(state,"牧师",subclass=dom)
            for _ in range(7):raise_level(state)
            hit=feature_rules.sources(state["party"]["hero"],"神圣打击")
            self.assertEqual(len(hit),1)
            self.assertIn(damage,hit[0]["text"])
        state=rules.initial();make(state,"战士")
        raise_level(state);raise_level(state,subclass="战斗大师")
        fighter=state["party"]["hero"]
        maneuver=fighter["choices"]["战技"][0]
        hit=feature_rules.sources(fighter,maneuver)[0]
        self.assertIn(maneuver,hit["feature_text"])
        self.assertIn(hit["feature_text"],library.read(hit["id"])["text"])

    def test_open_feature_writes_once_and_expires_without_duplicate_review(self):
        plan=self.plan([self.op,self.binding])
        plan["evidence"]=plan["verified"]
        old=copy.deepcopy(self.state)
        with patch("dm.planning.plan_ops",return_value=plan),patch("dm.deepseek.ask",return_value=self.verdict()) as ask:
            chosen,after,public,_=campaign.apply_plan(self.ctx,self.state,[self.ref])
        self.assertEqual(ask.call_count,1)
        payload=ask.call_args.args[1]
        self.assertEqual(payload["原文"][self.ref["id"]],self.ref["text"])
        self.assertNotIn("spells",payload["角色与对象"]["hero"])
        self.assertEqual(self.state,old)
        self.assertEqual(after["party"]["hero"]["resources"]["诗人激励"]["remaining"],old["party"]["hero"]["resources"]["诗人激励"]["remaining"]-1)
        self.assertEqual(after["book_bindings"]["companion/诗人激励"]["until"],10)
        self.assertEqual(chosen["feature_decisions"][0]["steps"],[1])
        saved=copy.deepcopy(after)
        with self.assertRaisesRegex(ValueError,"已经持有"):rules.apply(after,chosen["ops"],[self.ref])
        self.assertEqual(after,saved)
        rules.apply(after,[{"op":"advance","minutes":10,"reason":"10分钟过去"}])
        self.assertFalse(after["book_bindings"])

    def test_no_fake_success_even_with_optimistic_reviewer(self):
        invalid=[
            ([self.op],self.verdict([])),
            ([self.op],self.verdict()),
            ([self.op,{**self.binding,"subject":"hero"}],self.verdict()),
            ([self.op,{**self.binding,"source":"phb:r60-1824"}],self.verdict()),
            ([self.op,{**self.binding,"mode":"end"}],self.verdict()),
            ([self.op,{**self.binding,"minutes":8}],self.verdict()),
            ([self.op,{"op":"resource","name":"诗人激励"},self.binding],self.verdict([{"kind":"lasting","step":2,"when":"always"}])),
            ([self.op,{**self.binding,"when":"failure"}],self.verdict()),
            ([self.binding,self.op],self.verdict()),
        ]
        for ops,review in invalid:
            with self.subTest(ops=ops),patch("dm.deepseek.ask",return_value=review):
                with self.assertRaises(ValueError):feature_case.adjudicate(self.ctx,self.state,self.plan(ops))
        plan=self.plan([self.op])
        plan["evidence"]=plan["verified"]
        old=copy.deepcopy(self.state)
        with patch("dm.planning.plan_ops",side_effect=lambda *a:copy.deepcopy(plan)),patch("dm.deepseek.ask",return_value=self.verdict([])):
            with self.assertRaises(deepseek.ModelError):campaign.apply_plan(self.ctx,self.state,[self.ref])
        self.assertEqual(self.state,old)

    def test_owner_and_source_before_model_native_uses_skip_model(self):
        with patch("dm.deepseek.ask",side_effect=AssertionError("不应调用主持")):
            for op in ({**self.op,"name":"德鲁伊语"},{**self.op,"source":"phb:r66-111"},{"op":"resource","name":"诗人激励"}):
                with self.assertRaises(ValueError):feature_case.adjudicate(self.ctx,self.state,self.plan([op]))
            self.assertEqual(feature_case.adjudicate(self.ctx,self.state,self.plan([{"op":"feature","name":"回气","actor":"companion"}])),set())
            self.assertEqual(feature_case.adjudicate(self.ctx,self.state,{"ops":[]}),set())

    def test_immediate_observation_requires_own_actual_clause(self):
        state=rules.initial();make(state,"德鲁伊")
        ref=library.read("phb:r66-111")
        quote="懂得这门语言的人（包括你自己）会自动注"
        self.assertIn(quote,"".join(ref["text"].split()))
        plan={"ops":[{"op":"feature","name":"德鲁伊语"}],"verified":[{"id":ref["id"],"quote":"德鲁伊语 Druidic"}]}
        row={"step":0,"source":ref["id"],"resolution":"自动注意到此前同伴留下的记号。","narrative_only":True,"needs":[]}
        for clause,valid in (("不知道的通行密语肯定有效。",False),(quote,True)):
            with self.subTest(valid=valid),patch("dm.deepseek.ask",return_value={"ok":True,"decisions":[{**row,"immediate_quote":clause}]}):
                if valid:self.assertEqual(feature_case.adjudicate(self.ctx,state,plan),set())
                else:
                    with self.assertRaises(ValueError):feature_case.adjudicate(self.ctx,state,plan)

    def test_weapon_hit_trigger_uses_real_attack_and_cannot_replay(self):
        state=rules.initial();make(state,"牧师",subclass="生命领域")
        for _ in range(7):raise_level(state)
        rules.apply(state,[{"op":"spawn","id":"foe","monster":"食人魔"}])
        ref=feature_rules.sources(state["party"]["hero"],"神圣打击")[0]
        ops=[{"op":"feature","name":"神圣打击","target":"foe"},
             {"op":"ruling","kind":"damage","target":"foe","source":ref["id"],"reason":"命中后的神圣打击","dice":"1d8","damage_type":"光耀"}]
        plan={"ops":ops,"verified":[{"id":ref["id"],"quote":"击额外造成 1d8 的光耀伤害。"}]}
        with patch("dm.deepseek.ask",side_effect=AssertionError("须先有命中")):
            with self.assertRaisesRegex(ValueError,"武器命中"):feature_case.adjudicate(self.ctx,state,plan)
        attack={"op":"attack","actor":"hero","target":"foe","weapon":"徒手"}
        with patch("engine.checks.dice",return_value=1):rules.apply(state,[attack])
        self.assertFalse(feature_case.confirmed_weapon_hit(state,"hero","foe","神圣打击"))
        with patch("engine.checks.dice",return_value=19):rules.apply(state,[attack])
        review={"ok":True,"decisions":[{"source":ref["id"],"step":0,"resolution":"已命中，追加1d8光耀伤害。","narrative_only":False,
                                       "needs":[{"kind":"roll","step":1,"when":"always"}]}]}
        with patch("dm.deepseek.ask",return_value=review):
            for bad in ({"damage_type":"火焰"},{"dice":"8d8"},{"target":"hero"}):
                wrong={**plan,"ops":[ops[0],{**ops[1],**bad}]}
                with self.assertRaisesRegex(ValueError,"1d8 光耀"):feature_case.adjudicate(self.ctx,state,wrong)
            covered=feature_case.adjudicate(self.ctx,state,plan)
        self.assertEqual(covered,{id(ops[1])})
        rules.apply(state,ops,[ref])
        with self.assertRaisesRegex(ValueError,"命中"):rules.apply(state,ops,[ref])

    def test_same_source_resource_plus_target_effect_pays_once(self):
        eq={"op":"effect","actor":"companion","source":self.ref["id"],"minutes":10,"name":"激励 d6","reason":"获得诗人激励"}
        plan=self.plan([{"op":"resource","name":"诗人激励","amount":1},eq])
        review=self.verdict([{"kind":"cost","step":0,"when":"always"},{"kind":"lasting","step":1,"when":"always"}])
        with patch("dm.deepseek.ask",return_value=review):
            feature_case.adjudicate(self.ctx,self.state,plan)
        activation,effect=plan["ops"]
        self.assertEqual((activation["op"],activation["action"],activation["target"]),("feature","bonus","companion"))
        self.assertEqual((effect["actor"],effect["target"]),("hero","companion"))


if __name__=="__main__":
    unittest.main()
