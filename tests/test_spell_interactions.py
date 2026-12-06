"""Cross-spell integration through rules.apply and the application's SQLite serializer."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import director
from engine import rules
from engine import rules_sleep as sleep
from engine import rules_thoughts as thoughts
from engine import rules_web as web


PLACE="法术练习回廊"
CONTEXT={"origin":PLACE,"web_terrain":["回廊的石板地面平整。"]}


class InteractingSpells(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env=patch.dict(os.environ,AIDM_SAVE=str(Path(directory.name)/"桌面.sqlite3"))
        env.start();self.addCleanup(env.stop)
        campaign.init()
        self.s=rules.initial()
        self.apply({"op":"create","actor":"hero","race":"人类","class":"法师","background":"智者","name":"苏荷",
                    "equipment":["长棍","材料包","探索套组","法术书"]})
        for xp,choices in ((300,{}),(900,{"spells":[web.NAME,thoughts.NAME]})):
            self.card("hero")["xp"]=xp
            self.apply({"op":"level",**choices})
        self.apply({"op":"create","actor":"companion","race":"人类","class":"法师","background":"智者",
                    "name":"明灯","spells":[sleep.NAME]})
        for xp,choices in ((300,{}),(900,{"spells":[thoughts.NAME]})):
            self.card("companion")["xp"]=xp
            self.apply({"op":"level","actor":"companion",**choices})
        self.apply({"op":"rest","kind":"long"},{"op":"prepare","prepared":[web.NAME,thoughts.NAME]},
                   {"op":"prepare","actor":"companion","prepared":[sleep.NAME,thoughts.NAME]})
        self.s["scene_location"]=PLACE
        self.apply({"op":"equip","actor":"hero","main":"","off":""})
        self.apply({"op":"web","mode":"light_torch","actor":"hero"})
        self.apply({"op":"spawn","id":"wolf","monster":"狼"},{"op":"spawn","id":"guard","monster":"地精"})
        with patch("engine.checks.dice",side_effect=(20,15,8,1)):
            self.apply({"op":"start_combat","actors":["hero","companion","wolf","guard"],
                        "positions":{"hero":20,"companion":0,"wolf":25,"guard":50}})
        self.assertEqual(self.s["combat"]["order"],["hero","companion","wolf","guard"])

    def apply(self,*ops):
        return rules.apply(self.s,list(ops),travel_context=CONTEXT)

    def card(self,role):
        return rules.actor(self.s,role)

    def save_and_reopen(self):
        world={**director.fresh_world(),"location":PLACE,"elapsed":self.s["minutes"]}
        with campaign.connection() as db:
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(world)))
        with campaign.connection() as db:self.s,world=campaign.game(db)
        self.assertEqual(world["location"],PLACE)
        self.assertEqual(campaign.snapshot()["location"],PLACE)

    def test_focused_conjuration_preserves_web_until_incapacitated(self):
        self.card("hero")["subclass_features"]["法师"]=["咒法专注"]
        self.apply({"op":"cast","spell":web.NAME,"point":25,"anchor":"floor","anchor_quote":"石板地面"})
        hero=self.card("hero")
        with patch("engine.checks.dice",side_effect=AssertionError("咒法专注无需掷骰")):
            rules.harm(self.s,"hero",1,[],"guard")
            self.assertEqual(hero["concentration"],web.NAME)
            rules.harm(self.s,"hero",hero["hp"],[],"guard")
        self.assertFalse(hero["concentration"])

    def establish(self):
        self.apply({"op":"cast","spell":web.NAME,"point":25,"anchor":"floor","anchor_quote":"石板地面"})
        self.apply({"op":"turn"})
        with patch("engine.checks.dice",return_value=5):
            self.apply({"op":"cast","spell":sleep.NAME,"point":45,"actor":"companion"})
        self.assertTrue(sleep.sleeping(self.card("wolf")));self.assertTrue(sleep.sleeping(self.card("guard")))
        self.assertFalse(sleep.sleeping(self.card("hero")));self.assertFalse(sleep.sleeping(self.card("companion")))
        self.save_and_reopen()
        start=len(self.s["rolls"])
        with patch("engine.checks.dice",side_effect=AssertionError("An unconscious creature must fail this Dex save without rolling.")):
            self.apply({"op":"turn"})
        new=self.s["rolls"][start:]
        self.assertEqual(len(new),1);self.assertFalse(new[0]["success"]);self.assertEqual(new[0]["faces"],[])
        self.assertTrue(new[0]["automatic"]);self.assertIn("自动失败",new[0]["text"])
        self.assertIn("束缚",rules.effects.effect_names(self.card("wolf")))
        self.assertTrue(sleep.sleeping(self.card("wolf")))
        self.apply({"op":"turn"},{"op":"turn"})
        self.assertEqual(self.s["combat"]["order"][self.s["combat"]["index"]],"hero")
        self.save_and_reopen()

    def test_burning_web_wakes_one_sleeper_without_releasing_them(self):
        self.establish()
        before=self.card("wolf")["hp"];other_hp=self.card("guard")["hp"]
        self.apply({"op":"web","mode":"ignite","point":25})
        self.apply({"op":"turn"})
        self.save_and_reopen()
        # A successful new Dex save does not escape a previous restraint.
        start=len(self.s["rolls"])
        with patch("engine.checks.dice",side_effect=lambda sides:2 if sides==4 else 20):
            self.apply({"op":"turn"})
        fresh=self.s["rolls"][start:]
        self.assertEqual([die["faces"] for die in fresh],[[2,2],[20,20]])
        self.assertEqual(self.card("wolf")["hp"],before-4)
        self.assertFalse(sleep.sleeping(self.card("wolf")));self.assertIn("倒地",self.card("wolf")["conditions"])
        self.assertIn("束缚",rules.effects.effect_names(self.card("wolf")))
        self.assertTrue(sleep.sleeping(self.card("guard")));self.assertEqual(self.card("guard")["hp"],other_hp)
        self.save_and_reopen()
        self.assertEqual(set(web.rows(self.s)[0]["burning"]),{"0"})
        self.assertEqual(self.card("hero")["concentration"],web.NAME)
        self.assertTrue(sleep.sleeping(self.card("guard")))

    def test_replacing_web_concentration_preserves_other_casters_sleep(self):
        self.establish()
        before=self.card("hero")["slots"][1];sleep_effects=[dict(f) for f in self.card("wolf")["effects"] if sleep.is_sleep(f)]
        self.apply({"op":"cast","actor":"hero","spell":thoughts.NAME,"mode":"ready"})
        self.save_and_reopen()
        self.assertFalse(web.rows(self.s));self.assertNotIn("束缚",rules.effects.effect_names(self.card("wolf")))
        self.assertEqual([f for f in self.card("wolf")["effects"] if sleep.is_sleep(f)],sleep_effects)
        self.assertTrue(sleep.sleeping(self.card("guard")))
        self.assertEqual(self.card("hero")["slots"][1],before-1)
        self.assertEqual(self.card("hero")["concentration"],thoughts.NAME)
        self.assertTrue(thoughts.active(self.s,"hero"));self.assertFalse(thoughts.active(self.s,"companion"))
        with patch("engine.checks.dice",side_effect=AssertionError("A discarded area must not ask for a save.")):
            self.apply({"op":"turn"},{"op":"turn"})
        self.assertTrue(sleep.sleeping(self.card("wolf")));self.assertNotIn("束缚",rules.effects.effect_names(self.card("wolf")))

    def test_all_three_coexist_when_two_people_concentrate(self):
        self.establish()
        self.apply({"op":"turn"})
        self.apply({"op":"cast","spell":thoughts.NAME,"actor":"companion","mode":"ready"})
        self.save_and_reopen()
        self.assertEqual(self.card("hero")["concentration"],web.NAME)
        self.assertEqual(self.card("companion")["concentration"],thoughts.NAME)
        self.assertTrue(sleep.sleeping(self.card("wolf")));self.assertTrue(sleep.sleeping(self.card("guard")))
        self.assertTrue(thoughts.active(self.s,"companion"));self.assertEqual(web.rows(self.s)[0]["caster"],self.card("hero")["id"])
        with patch("engine.checks.dice",side_effect=AssertionError("The continuing sleep still gives an automatic Dex failure.")):
            self.apply({"op":"turn"})
        self.assertIn("束缚",rules.effects.effect_names(self.card("wolf")))
        self.apply({"op":"end_concentration","actor":"hero"})
        self.save_and_reopen()
        self.assertFalse(web.rows(self.s));self.assertNotIn("束缚",rules.effects.effect_names(self.card("wolf")))
        self.assertTrue(thoughts.active(self.s,"companion"));self.assertTrue(sleep.sleeping(self.card("wolf")))

    def test_illegal_new_focus_rolls_back_current_web_sleep_and_spell_slot(self):
        self.establish()
        encoded=campaign.dump(self.s)
        with self.assertRaises(ValueError):
            self.apply({"op":"cast","spell":thoughts.NAME,"mode":"deep","mind_target":"wolf"})
        self.assertEqual(encoded,campaign.dump(self.s))
        self.save_and_reopen()
        self.assertTrue(web.rows(self.s));self.assertTrue(sleep.sleeping(self.card("wolf")))
        self.assertIn("束缚",rules.effects.effect_names(self.card("wolf")))
        self.assertFalse(thoughts.active(self.s,"hero"))


if __name__=="__main__":unittest.main()

