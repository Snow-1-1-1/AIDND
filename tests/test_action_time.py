import unittest
from unittest.mock import patch

from dm import campaign
from engine import rules
from tests.test_rules import make


class ActionTimeTests(unittest.TestCase):
    def test_ritual_requires_concentration_during_cast_even_without_concentration_afterward(self):
        state=rules.initial()
        wizard=make(state,"法师",spells=["通晓语言"])
        wizard.update(concentration="隐形术",concentration_until=60)
        from dm.player_catalog import spellbook
        entry=next(row for row in spellbook(wizard) if row["name"]=="通晓语言")
        self.assertEqual(entry["ritual_minutes"],10.1)
        clock=rules.clock
        def check_clock(s,minutes):
            self.assertFalse(s["party"]["hero"].get("concentration"))
            return clock(s,minutes)
        with patch("engine.initiative.clock",side_effect=check_clock):
            rules.apply(state,[{"op":"cast","spell":"通晓语言","ritual":True}])
        self.assertAlmostEqual(state["minutes"],10.1)
        self.assertIn("通晓语言",[fx["name"] for fx in state["party"]["hero"]["effects"]])

    def test_two_rituals_and_separate_wait(self):
        casts=[{"op":"cast","spell":spell,"ritual":True} for spell in ("侦测魔法","通晓语言")]
        wait={"op":"advance","minutes":20,"additional_for":"再等待二十分钟"}
        text="两个仪式共二十分钟，再等待二十分钟。"
        for duration in (20,20.2):
            plan={"ops":[*casts,{"op":"advance","minutes":duration,"additional_for":"两个仪式共二十分钟"},wait]}
            campaign.reconcile_action_time(plan,text)
            self.assertEqual(plan["ops"],[*casts,wait])
            state=rules.initial()
            wizard=make(state,"法师",spells=["侦测魔法","通晓语言"])
            slots=wizard["slots"].copy()
            rules.apply(state,plan["ops"],user_request=text)
            self.assertAlmostEqual(state["minutes"],40.2)
            wizard=state["party"]["hero"]
            self.assertEqual(wizard["slots"],slots)
            self.assertFalse(wizard.get("concentration"))
            effect=next(fx for fx in wizard["effects"] if fx["name"]=="通晓语言")
            self.assertAlmostEqual(effect["until"]-state["minutes"],40)

    def test_ritual_and_long_rest_account_for_their_own_duration(self):
        for op,minutes in [({"op":"cast","spell":"动物交谈","ritual":True},10),({"op":"cast","spell":"克隆术"},60),({"op":"rest","kind":"long"},480)]:
            for extra in ({},{"additional_for":"愿意花十分钟"}):
                p={"ops":[op,{"op":"advance","minutes":minutes,**extra}]}
                campaign.reconcile_action_time(p,"我愿意花十分钟")
                self.assertEqual(p["ops"],[op]);self.assertTrue(p["intrinsic_time_only"])

    def test_distinct_wait_and_travel_are_preserved(self):
        cast={"op":"cast","spell":"动物交谈","ritual":True}
        wait={"op":"advance","minutes":10,"additional_for":"再等待十分钟"}
        p={"ops":[cast,wait]}
        campaign.reconcile_action_time(p,"仪式完成后，再等待十分钟");self.assertEqual(p["ops"],[cast,wait])
        p={"ops":[cast,{"op":"advance","minutes":17}]}
        campaign.reconcile_action_time(p,"沿路继续前进");self.assertEqual(len(p["ops"]),2)
