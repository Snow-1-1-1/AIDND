"""Exercise the ordinary engine against both real Obelisk campaign identities."""
import unittest
from unittest.mock import patch

from adventures import hooks
from books import adventure_registry
from dm import goodberry_chat, party_witnesses
from engine import barbarian_instinct, rules
from tests import test_dancing_lights, test_hex, test_message_spell, test_midlevel_protocol
from tests.test_progressions import career
from benches import bench_goodberry

CAMPAIGNS = (adventure_registry.FULL, adventure_registry.PART)


class MultiCampaignHooks(unittest.TestCase):
    def test_move_attack_hex_and_opportunity(self):
        for campaign_id in CAMPAIGNS:
            with self.subTest(campaign=campaign_id):
                state = test_hex.game()
                state["campaign_id"] = campaign_id
                rules.apply(state,[{"op":"equip","main":"匕首","off":""}])
                with patch("engine.checks.dice",side_effect=[20,1]):
                    rules.apply(state,[{"op":"start_combat","actors":["hero","foe"],"positions":{"hero":0,"foe":5}}])
                # Imported encounter flags must not activate another adventure's terrain.
                state["combat"].update(kennel=True,lookout=True)
                test_hex.curse(state)
                rules.apply(state,[{"op":"opportunity","weapon":"匕首","target":"foe"},{"op":"turn"}])
                with patch("engine.checks.dice",side_effect=lambda n:18 if n==20 else 1):
                    rules.apply(state,[{"op":"move","actor":"foe","feet":10}])
                self.assertEqual(state["combat"]["positions"]["foe"],15)
                self.assertEqual(state["combat"]["budgets"]["hero"]["reaction"],0)
                self.assertFalse(hooks.for_campaign(state).pack_advantage(state,"hero","foe"))

    def test_targeted_spells(self):
        for campaign_id in CAMPAIGNS:
            with self.subTest(campaign=campaign_id):
                state=test_message_spell.setup()
                state["campaign_id"]=campaign_id
                test_message_spell.send(state)
                self.assertTrue(state["message_threads"])
                with patch("engine.checks.dice",return_value=5):
                    rules.apply(state,[{"op":"cast","spell":"火焰箭","target":"scout"}])
                self.assertTrue(any("火焰箭" in roll["text"] for roll in state["rolls"]))
                state=test_midlevel_protocol.ProtocolTurnTests().party("法师","任意门")
                state["campaign_id"]=campaign_id
                rules.apply(state,[{"op":"cast","spell":"任意门","targets":["companion"],"willing_targets":["companion"],"point":100}])
                self.assertEqual(state["scene_positions"]["庭院"],{"hero":100,"companion":100})
                state=test_dancing_lights.table()
                state["campaign_id"]=campaign_id
                rules.apply(state,[{"op":"cast","spell":"舞光术","lights":{"form":"光球","points":[0,10]}}])
                self.assertTrue(state["light_sources"])
                self.assertTrue(party_witnesses.senses(state,"hero",state["scene_location"],["sight"]))

    def test_surprise_and_berry_dialogue(self):
        for campaign_id in CAMPAIGNS:
            with self.subTest(campaign=campaign_id):
                state=career("野蛮人","狂战士道途",7)
                state.update(campaign_id=campaign_id,scene_location="克拉摩窝点")
                rules.apply(state,[{"op":"spawn","id":"foe","monster":"地精"}])
                with patch("engine.checks.dice",side_effect=[20,19,1]):
                    rules.apply(state,[{"op":"start_combat","actors":["hero","foe"],"surprised":["hero"]}])
                self.assertTrue(barbarian_instinct.can_open(state,"hero"))
                self.assertTrue(barbarian_instinct.native(state,"hero","蛛网术"))
                state=bench_goodberry.setup()
                state["campaign_id"]=campaign_id
                del state["party"]["companion"]
                rules.apply(state,[{"op":"cast","spell":"神莓术","quantity":2}])
                world={"location":bench_goodberry.PLACE,"memories":[],"people":{},"epoch":0}
                ck=goodberry_chat.checkpoint("我吃一枚神莓。",state,world,[])
                self.assertEqual(ck["plan"]["ops"][0]["mode"],"eat")

    def test_pack_tactics_uses_allies_on_the_map(self):
        from engine import rules_effects
        for campaign_id in CAMPAIGNS:
            with self.subTest(campaign=campaign_id):
                state=test_hex.game(enemies={"wolf":"狼","ally":"地精"})
                state["campaign_id"]=campaign_id
                rules.apply(state,[{"op":"start_combat","actors":["hero","wolf","ally"],
                                    "positions":{"hero":0,"wolf":5,"ally":5}}])
                def advantage():
                    return rules_effects.roll_adjustments(state,"wolf","hero",True,None,0,False,None,False)[0]
                self.assertEqual(advantage(),1)
                state["combat"]["positions"]["ally"]=30
                self.assertEqual(advantage(),0)
