from copy import deepcopy
from unittest.mock import patch
import unittest

from dm import handbook_service as handbook
from engine import rules as r
from engine import rules_restoration as wards
from dm import spell_case
from benches.bench_restoration import PLACE,party


class RestorationTests(unittest.TestCase):
    def setUp(self):
        self.s=party()

    def cast(self,name,target="companion",**kwargs):
        return r.apply(self.s,[{"op":"cast","spell":name,"target":target,**kwargs}])

    def mark(self,name,**kwargs):
        r.conditions.apply_condition(self.s,"companion",name,kwargs,[])

    def invalid(self,op,**context):
        original=deepcopy(self.s)
        with self.assertRaises(ValueError):r.apply(self.s,[op],**context)
        self.assertEqual(original,self.s)

    def test_full_local_entries_match_and_no_duplicate_generic_effect(self):
        for name,ref in wards.REF.items():
            hit=next(h for h in handbook.spell_references(name) if h["id"]==ref)
            self.assertIn("施法距离：触及",hit["text"])
            self.assertIn({wards.LESSER:"该状态可以是目盲",wards.POISON:"选择其一进行中和",wards.ENERGY:"强酸、冷冻、火焰、闪电、雷鸣"}[name],hit["text"])
            self.assertTrue(spell_case.has_resolver(name))
            self.invalid({"op":"ruling","kind":"condition","target":"companion","name":"无敌","source":ref})

    def test_sheet_energy_selection_matches_target_and_element(self):
        from dm import simple_cast
        for element in wards.ELEMENTS:
            text=f"让主角「星河」施放「防护能量伤害」，抵抗{element}，目标是自己。"
            state=deepcopy(self.s)
            op=simple_cast.parse(text,state["party"])
            self.assertEqual((op["element"],op["target"]),(element,"hero"))
            self.invalid({**op,"target":"companion"},user_request=text)
            r.apply(state,[{**op,"element":"错误类型"}],user_request=text)
            self.assertEqual(state["party"]["hero"]["concentration"],wards.ENERGY)
            self.assertIn(element,str(state["party"]["hero"]["effects"]))

    def test_energy_followup_keeps_original_actor_and_spends_only_after_choice(self):
        from dm import simple_cast
        world={"location":PLACE}
        text="让主角「星河」施放「防护能量伤害」，目标是自己。"
        before=deepcopy(self.s)
        first=simple_cast.checkpoint(text,self.s,world,[])
        self.assertEqual(first["fixed_reply"],simple_cast.ENERGY_PROMPT)
        self.assertEqual(self.s,before)
        recent=[{"role":"user","text":text},{"role":"assistant","text":first["fixed_reply"]}]
        self.assertIsNone(simple_cast.checkpoint("火焰和闪电有什么区别？",self.s,world,recent))
        result=simple_cast.checkpoint("我选寒冷。",self.s,world,recent)
        self.assertIn("冷冻伤害抗性",str(result["outcomes"]))
        self.assertEqual(self.s["party"]["hero"]["slots"][2],before["party"]["hero"]["slots"][2]-1)

    def test_lesser_selects_one_disease_or_one_specific_condition(self):
        for name in ("耳聋","恐慌","麻痹"):self.mark(name)
        for name in ("下水道瘟疫","癫笑热"):self.mark(name,ailment="disease",source="同一医案")
        base={"op":"cast","spell":wards.LESSER,"target":"companion"}
        for opts in ({},{"cure":"恐慌"},{"cure":"耳聋","disease":"下水道瘟疫"},{"disease":"没得过的病"}):
            self.invalid({**base,**opts})
        self.cast(wards.LESSER,cure="耳聋")
        old={"恐慌","麻痹","下水道瘟疫","癫笑热"}
        self.assertTrue(old<=r.conditions.all_names(self.s["party"]["companion"]))
        self.cast(wards.LESSER,disease="下水道瘟疫")
        now=r.conditions.all_names(self.s["party"]["companion"])
        self.assertFalse(now&{"下水道瘟疫","耳聋"});self.assertTrue(old-{"下水道瘟疫"}<=now)

    def test_poison_cures_one_known_or_random_and_saves_have_limits(self):
        for src in ("蓝蛇毒","灰蛛毒"):self.mark("中毒",ailment="poison",source=src,minutes=240)
        self.mark("癫笑热",ailment="disease",source="旧医案")
        op={"op":"cast","spell":wards.POISON,"target":"companion","poison":"蓝蛇毒"}
        self.invalid(op,user_request="我自称知道鸣沙中了蓝蛇毒。")
        self.invalid(op,travel_context={"last_scene":"鸣沙说，你猜测中了蓝蛇毒，但尚未确认。"})
        s0=deepcopy(self.s)
        r.apply(self.s,[op],travel_context={"last_scene":"鸣沙已请你辨认过，他所中的一种是蓝蛇毒。"})
        unit=self.s["party"]["companion"]
        active=lambda u:{fx["source"] for fx in u["effects"] if fx["name"]=="中毒"}
        self.assertEqual(active(unit),{"灰蛛毒"})
        self.assertIn("癫笑热",r.conditions.all_names(unit))
        with patch("engine.checks.dice",return_value=2):r.apply(s0,[{k:v for k,v in op.items() if k!="poison"}])
        self.assertEqual(active(s0["party"]["companion"]),{"蓝蛇毒"})
        self.assertFalse(self.s["party"]["hero"]["concentration"])
        with patch("engine.checks.dice",return_value=10):
            r.spell_hits.after_hit(self.s,{},[],"hero","companion","致病射线",15)
            self.assertEqual(self.s["rolls"][-1]["advantage"],1)
            for ability,context in (("con",{}),("death",{})):
                r.d20(self.s,[],"无关豁免",0,10,actor_key="companion",save_ability=ability,context=context)
                self.assertEqual(self.s["rolls"][-1]["advantage"],0)
        unit["resistances"]=["毒素"]
        hp=unit["hp"];r.harm(self.s,"companion",5,[],damage_type="毒素");self.assertEqual(unit["hp"],hp-2)
        r.clock(self.s,60)
        self.assertFalse(wards.protects_poison_save(unit,{"against_condition":"中毒"}))
        self.assertEqual(wards.resistances(unit),set())
        self.assertEqual(unit["resistances"],["毒素"])

    def test_energy_uses_one_element_actual_damage_and_concentration(self):
        op={"op":"cast","spell":wards.ENERGY,"target":"companion","willing_targets":["companion"]}
        for opt in ({"element":"毒素"},{"element":"力场"},{"element":["火焰","雷鸣"]},{"element":"火焰","willing":False},{"element":"火焰","duration":600}):
            self.invalid({**op,**opt})
        r.apply(self.s,[{**op,"element":"冷冻"}]);card=self.s["party"]["companion"]
        hp=card["hp"];r.harm(self.s,"companion",5,[],damage_type="寒冷")
        self.assertEqual(card["hp"],hp-2)
        r.harm(self.s,"companion",3,[],damage_type="雷鸣");self.assertEqual(card["hp"],hp-5)
        r.apply(self.s,[{"op":"end_concentration"}]);card=self.s["party"]["companion"]
        self.assertEqual(wards.resistances(card),set());r.harm(self.s,"companion",3,[],damage_type="冷冻")
        self.assertEqual(card["hp"],hp-8)

    def test_disallowed_distant_unwilling_or_not_a_creature_rolls_back(self):
        base={"op":"cast","spell":wards.ENERGY,"target":"companion","willing_targets":["companion"],"element":"雷鸣"}
        self.s["scene_positions"][PLACE]["companion"]=10
        for op in (base,{"op":"cast","spell":wards.LESSER,"target":"companion"},{"op":"cast","spell":wards.POISON,"target":"companion"},
                   {**base,"target":"一张纸"},{**base,"targets":["hero","companion"]}):self.invalid(op)
        self.s["scene_positions"][PLACE]["companion"]=5
        r.apply(self.s,[{"op":"spawn","id":"g","monster":"地精","name":"瓦洛"}])
        self.s["scene_positions"][PLACE]["g"]=5
        op={**base,"target":"g","willing_targets":["g"]}
        self.invalid(op,user_request="我说瓦洛自愿。",travel_context={"last_scene":"瓦洛没有答应。"})
        self.invalid(op,user_request="我对瓦洛施法。",travel_context={"last_scene":"瓦洛愿意接受英雄气概。"})
        r.apply(self.s,[op],user_request="我对瓦洛施法。",travel_context={"last_scene":"瓦洛同意接受防护能量伤害。"})
        self.assertEqual(wards.resistances(self.s["enemies"]["g"]),{"雷鸣"})
        r.clock(self.s,60)
        self.assertEqual(wards.resistances(self.s["enemies"]["g"]),set())

    def test_preventive_cast_on_healthy_target_has_no_healing(self):
        self.cast(wards.POISON);c=self.s["party"]["companion"]
        self.assertEqual(wards.resistances(c),{"毒素"});self.assertEqual(c["hp"],c["max_hp"])
        self.assertNotIn("中毒",r.conditions.all_names(c));self.assertFalse(r.spell_hits.immunity(c,"中毒"))
        self.assertEqual(self.s["party"]["hero"]["slots"][1],2)

    def test_overlapping_equal_strength_energy_uses_latest_then_restores_earlier(self):
        from dm.campaign import public_party
        # PHB p205. Both characters earned the spell via the normal class progression.
        other=deepcopy(self.s["party"]["hero"]);other.update(id="test-second-cleric",name="青郁")
        self.s["party"]["companion"]=other
        self.s["party"]["hero"]["resistances"]=["火焰"]
        self.cast(wards.ENERGY,target="hero",element="强酸")
        self.cast(wards.ENERGY,actor="companion",target="hero",element="雷鸣",willing_targets=["hero"])
        self.assertEqual(wards.resistances(self.s["party"]["hero"]),{"雷鸣"})
        self.assertEqual(public_party(self.s)["hero"]["resistances"],["火焰","雷鸣"])
        r.apply(self.s,[{"op":"end_concentration","actor":"companion"}])
        self.assertEqual(wards.resistances(self.s["party"]["hero"]),{"强酸"})
        self.assertEqual(public_party(self.s)["hero"]["resistances"],["火焰","强酸"])
        r.clock(self.s,60);self.assertEqual(wards.resistances(self.s["party"]["hero"]),set())
        self.assertEqual(public_party(self.s)["hero"]["resistances"],["火焰"])


if __name__=="__main__":unittest.main()
