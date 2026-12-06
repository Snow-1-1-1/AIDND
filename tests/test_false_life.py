import unittest
from copy import deepcopy
from unittest.mock import patch

from engine import rules
from dm import handbook_service as handbook
from books.catalog import spell_details


class FalseLifeTests(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial()
        rules.apply(self.state,[{"op":"create","race":"人类","class":"法师","background":"智者","name":"北窗",
                                 "spells":["虚假生命"],"prepared":["虚假生命"]}])

    def cast(self,**options):
        with patch("engine.checks.dice",return_value=3):
            return rules.apply(self.state,[{"op":"cast","spell":"虚假生命",**options}])

    def test_source_materials_duration_and_damage_absorption(self):
        meta=spell_details()["虚假生命"]
        self.assertEqual(meta["distance"],"自身")
        self.assertIn("酒",meta["components"])
        self.assertEqual(meta["duration"],"1 小时")
        self.cast()
        c=self.state["party"]["hero"]
        self.assertEqual((c["temp_hp"],c.get("concentration","")),(7,""))
        self.assertIn("7 点（虚假生命）",handbook.sheet_answer("我的临时生命值是多少？",self.state))
        self.assertIsNone(handbook.sheet_answer("我的角色施放虚假生命后临时HP是多少？",self.state))
        hp=c["hp"]
        rules.harm(self.state,"hero",4,[])
        self.assertEqual((c["temp_hp"],c["hp"]),(3,hp))
        rules.clock(self.state,59)
        self.assertEqual(c["temp_hp"],3)
        rules.clock(self.state,1)
        self.assertFalse(c.get("temp_hp"))

    def test_upcast_and_choice_of_temporaries(self):
        self.state["party"]["hero"]["xp"]=900
        rules.apply(self.state,[{"op":"level","subclass":"预言学派"},{"op":"level"}])
        self.cast(rank=2)
        c=self.state["party"]["hero"]
        self.assertEqual(c["temp_hp"],12)
        rules.effects.grant_temp_hp(self.state,"hero",8,"领袖之证")
        self.assertEqual(c["temp_hp_source"],"虚假生命")
        rules.effects.grant_temp_hp(self.state,"hero",8,"领袖之证","replace")
        rules.clock(self.state,61)
        self.assertEqual((c["temp_hp"],c["temp_hp_source"]),(8,"领袖之证"))
        self.cast(temp_hp_choice="keep")
        self.assertEqual(self.state["party"]["hero"]["temp_hp"],8)

    def test_receipt_separates_temp_absorption_from_hp_loss(self):
        self.cast()
        hero=self.state["party"]["hero"]
        hp=hero["hp"]
        out=[]
        rules.harm(self.state,"hero",4,out)
        self.assertIn("临时 HP（虚假生命）吸收 4 点伤害，由 7 点降至 3 点","".join(out))
        self.assertIn(f"生命值保持在 {hp} 点","".join(out))
        out=[]
        rules.harm(self.state,"hero",5,out)
        self.assertEqual((hero["temp_hp"],hero["hp"]),(0,hp-2))
        self.assertIn("吸收 3 点伤害，由 3 点降至 0 点","".join(out))
        self.assertIn(f"生命值由 {hp} 点变为 {hp-2} 点","".join(out))

    def test_other_recipient_or_invalid_choice_rolls_back(self):
        rules.apply(self.state,[{"op":"create","actor":"companion","name":"舟","race":"人类","class":"战士","background":"士兵"}])
        before=deepcopy(self.state)
        for invalid in ({"target":"companion"},{"targets":["companion"]},{"temp_hp_choice":"stack"}):
            with self.assertRaises(ValueError):self.cast(**invalid)
            self.assertEqual(self.state,before)
