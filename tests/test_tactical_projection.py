import copy
import json
import unittest

from dm import campaign
from engine import rules
from tests.test_rules import make


class TacticalProjection(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial()
        self.state["scene_location"]="林间"
        make(self.state)
        self.assertEqual(campaign.public_combat(self.state),{})
        rules.apply(self.state,[{"op":"spawn","id":"secret-id","monster":"地精","name":"密探"},
                                {"op":"start_combat","actors":["hero","secret-id"],"positions":{"hero":0,"secret-id":10}}])
        self.hero=self.state["party"]["hero"]
        self.foe=self.state["enemies"]["secret-id"]
        self.battle=self.state["combat"]

    def project(self):
        original=copy.deepcopy(self.state)
        view=campaign.public_combat(self.state)
        self.assertEqual(original,self.state)
        return view

    def test_visible_and_budget(self):
        self.battle["index"]=self.battle["order"].index("hero")
        self.battle["budgets"]["hero"].update(bonus=0,feet=15)
        self.hero["temp_hp"]=3
        self.foe.update(max_hp=10,conditions=["倒地","束缚"])
        for hp,wound in ((10,"未受伤"),(6,"轻伤"),(5,"重伤"),(0,"倒地/出局")):
            self.foe["hp"]=hp
            view=self.project()
            self.assertEqual(view["budget"]["feet"],15)
            self.assertEqual(view["budget"]["bonus"],0)
            units={u["slot"]:u for u in view["units"]}
            self.assertEqual(units[view["active_slot"]]["position"],0)
            self.assertEqual(units["hero"]["temp_hp"],3)
            foe=next(u for u in units.values() if not u["ally"])
            self.assertFalse({"hp","max_hp","ac","traits","temp_hp"}&foe.keys())
            self.assertEqual((foe["wound"],foe["position"],foe["distance"],foe["out"]),(wound,10,10,hp==0))
            self.assertEqual(set(foe["conditions"]),{"倒地","束缚"})

    def test_hidden_then_heard_then_revealed(self):
        self.battle["index"]=self.battle["order"].index("secret-id")
        self.state["hiding"]={"secret-id":{"id":self.foe["id"],"place":"林间","point":10,
            "ground":{"kind":"heavy"},"noticed":{self.hero["id"]:False}}}
        view=self.project()
        self.assertEqual(len(view["units"]),1)
        self.assertEqual(view["sounds"],[])
        self.assertIsNone(view["active_slot"])
        self.assertNotIn("budget",view)
        self.hero["class_levels"]["游荡者"]=14
        heard=self.project()
        self.assertEqual(heard,{**view,"sounds":[[10,0,0]]})
        self.assertNotIn("密探",json.dumps(heard,ensure_ascii=False))
        self.state["hiding"].clear()
        self.foe["conditions"]=["隐形"]
        self.assertEqual(heard,self.project())
        self.hero["conditions"]=["识破隐形"]
        self.assertEqual(len(self.project()["units"]),2)
