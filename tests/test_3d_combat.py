import json
import unittest
from unittest.mock import patch

from dm import projection
from engine import rules, rules_spells, scene_coordinates as geo
from tests.test_rules import make


class SpatialCombat(unittest.TestCase):
    def battle(self,hero=0,enemy=5):
        state=rules.initial()
        state["scene_location"]="路边"
        make(state)
        rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},
                           {"op":"start_combat","actors":["hero","g"],"positions":{"hero":hero,"g":enemy},
                            "landmarks":[{"name":"高台","coords":[5,-5,20]}]}])
        b=state["combat"]
        b["index"]=b["order"].index("hero")
        return state

    def test_points_and_motion(self):
        for invalid in ([0,10001],[1],True,float("nan"),[0,0,0,0]):
            with self.assertRaises(ValueError):geo.to_xyz(invalid)
        state=self.battle([0,-5],[0,5,10])
        self.assertAlmostEqual(rules.distance(state,"hero","g"),200**.5)
        rules.apply(state,[{"op":"move","to":[0,0,0]},{"op":"move","dx":3,"dy":4}])
        self.assertEqual(state["combat"]["positions"]["hero"],[3,4,0])
        self.assertEqual(state["combat"]["budgets"]["hero"]["feet"],20)
        legacy=self.battle()
        rules.apply(legacy,[{"op":"move","feet":-5}])
        self.assertEqual(legacy["combat"]["positions"]["hero"],-5)
        self.assertEqual(next(u for u in projection.tactical_view(legacy)["units"] if u["role"]=="hero")["coords"],[-5,0,0])

    def test_flight_climb_and_control(self):
        for flight,cost in ((False,20),(True,10)):
            state=self.battle([0,0,0],[0,10,0])
            if flight:state["party"]["hero"]["flight_speed"]=30
            rules.apply(state,[{"op":"move","dz":10}])
            self.assertEqual(state["combat"]["budgets"]["hero"]["feet"],30-cost)
        for name in ("恐慌","驱散"):
            state=self.battle([0,0,0],[0,10,0])
            state["party"]["hero"]["effects"].append({"name":name,"caster_id":"g"})
            with self.assertRaisesRegex(ValueError,"靠近"):rules.apply(state,[{"op":"move","dy":5}])

    def test_reach_and_spell_distance(self):
        state=self.battle([0,0,0],[0,5,0])
        with patch("engine.checks.dice",return_value=10):
            rules.apply(state,[{"op":"opportunity","actor":"g","target":"hero","weapon":"弯刀"},{"op":"move","dy":-5}])
        self.assertEqual(state["combat"]["budgets"]["g"]["reaction"],0)
        state["combat"]["positions"]["g"]=[0,0,30]
        with self.assertRaisesRegex(ValueError,"15 尺"):
            rules_spells.effect(state,{"target":"g"},[],"hero","燃烧之手",1,1,2)

    def test_radial_push_and_drag(self):
        state=self.battle([0,0,0],[0,3,4])
        rules_spells.displace_from_caster(state,"hero","g",10,"雷鸣波",[])
        self.assertEqual(state["combat"]["positions"]["g"],[0,9,12])
        state["combat"]["positions"]["g"]=[0,3,4]
        state["enemies"]["g"]["condition_sources"]=[{"name":"擒抱","caster_id":"hero","reach":5}]
        rules.apply(state,[{"op":"move","dx":5,"drag":"g"}])
        self.assertEqual(state["combat"]["positions"]["g"],[5,3,4])
        self.assertEqual(state["combat"]["budgets"]["hero"]["feet"],20)

    def test_crossing_web_sideways_costs_movement(self):
        state=self.battle([5,-5,0],[20,0,0])
        state["web_areas"]=[{"id":"web","owner":"g","place":"路边","point":0,"direction":1,
                             "anchor":"floor","burned":[],"dc":1,"burning":{},"until":100}]
        with patch("engine.checks.dice",return_value=20):
            rules.apply(state,[{"op":"move","dy":10}])
        self.assertEqual(state["combat"]["budgets"]["hero"]["feet"],15)
        self.assertEqual(state["combat"]["positions"]["hero"],[5,5,0])

    def test_fog_zones_and_height(self):
        state=self.battle([0,0,0],[0,-6,8])
        state["silence_areas"]=[{"point":[5,5,0],"owner":"hero","place":"路边","until":5}]
        view=projection.tactical_view(state)
        foe=next(u for u in view["units"] if not u["ally"])
        self.assertEqual((foe["height"],foe["distance"]),(8,10))
        self.assertFalse(set(foe)&{"hp","max_hp","ac"})
        self.assertEqual(view["zones"][0]["radius"],20)
        self.assertEqual(view["landmarks"][0]["coords"][2],20)
        state.pop("silence_areas")
        state["scene_location"]="路边"
        state["party"]["hero"]["class_levels"]["游荡者"]=14
        state["enemies"]["g"]["conditions"]=["隐形"]
        view=projection.tactical_view(state)
        self.assertEqual(view["sounds"],[[0,-6,8]])
        self.assertNotIn("地精",json.dumps(view,ensure_ascii=False))
