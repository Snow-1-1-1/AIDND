import copy
import json
import unittest
from unittest.mock import patch

from dm import campaign
from engine import rules as r
from engine import rules_maneuvers as m
from tests.test_maneuvers import battle,go,stock
from tests.test_rules import make


def reserve(s,mode="ask",**kwargs):
    return r.apply(s,[{"op":"maneuver","name":m.PARRY,"target":"foe","mode":mode,**kwargs}])


SWING={"op":"attack","actor":"foe","target":"hero","weapon":"巨棒"}
def choose(s,use):return r.apply(s,[{"op":"parry_decision","use":use}],user_request="格挡。" if use else "保留。")


class ParryTests(unittest.TestCase):
    def test_choose_pool_after_seeing_damage(self):
        s=battle("摔绊攻击",dual=True,first="foe")
        reserve(s)
        with patch("secrets.randbelow",side_effect=[18,1,1]):
            prompt=r.apply(s,[SWING])[0]
        self.assertIn("使用专长骰",prompt)
        for text,costs in (("使用职业骰",(3,1)),("使用专长骰",(4,0)),("保留卓越骰",(4,1))):
            resumed=json.loads(json.dumps(s))
            result=m.checkpoint(text,resumed,{"location":"训练场"})
            self.assertNotIn("parry_pending",resumed,result)
            resources=resumed["party"]["hero"]["resources"]
            self.assertEqual(tuple(resources[k]["remaining"] for k in (r.precision.CLASS_POOL,r.precision.FEAT_POOL)),costs)

    def test_ask_and_keep_original_hit_and_damage_during_npc_with_reconnect(self):
        s=battle(m.PARRY,first="foe");c=s["party"]["hero"]
        c.update(temp_hp=3,concentration="祝福术")
        reserve(s);old=copy.deepcopy(s)
        # Monster attack 19, damage 2d8+4 = 8. The fighter chooses before temp HP/HP/concentration change.
        with patch("secrets.randbelow",side_effect=[18,1,1]):
            out=r.apply(s,[SWING,{"op":"turn"}])
        self.assertIn("8点",out[0]);self.assertEqual(s["party"],old["party"])
        self.assertEqual(s["rolls"],old["rolls"]);self.assertEqual(s["combat"],old["combat"])
        self.assertEqual(s["parry_pending"]["tape"],[[20,19],[8,2],[8,2]])
        s=json.loads(json.dumps(s,ensure_ascii=False));before=copy.deepcopy(s)
        for attempted in ([{"op":"turn"}],[{"op":"parry_decision","actor":"companion","use":True}]):
            with self.assertRaises(ValueError):r.apply(s,attempted)
            self.assertEqual(s,before)
        # Only the concentration save uses new entropy. Keeping consumes no die and no reaction.
        with patch("secrets.randbelow",side_effect=[0]):choose(s,False)
        c=s["party"]["hero"];self.assertEqual((c["temp_hp"],c["hp"],c["concentration"]),(0,old["party"]["hero"]["hp"]-5,""))
        self.assertEqual(stock(s),1);self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],1)
        self.assertNotIn("parry_pending",s)
        self.assertEqual([r["faces"] for r in s["rolls"][len(old["rolls"]):]],[[19],[2,2],[1]])
        with self.assertRaisesRegex(ValueError,"没有待结算"):choose(s,True)

    def test_chinese_text_parry_spends_die_only_and_zero_damage_protects_concentration(self):
        s=battle(m.PARRY,first="foe");hero=s["party"]["hero"]
        hero.update(temp_hp=4,concentration="祝福术")
        # Local PHB74 lists the die but no reaction. The spent reaction remains spent.
        s["combat"]["budgets"]["hero"]["reaction"]=0
        reserve(s);hp=hero["hp"]
        with patch("secrets.randbelow",side_effect=[18,0,0]):r.apply(s,[SWING])
        with patch("secrets.randbelow",side_effect=[5]):out=choose(s,True)
        hero=s["party"]["hero"];self.assertEqual((stock(s),hero["hp"],hero["temp_hp"],hero["concentration"]),(0,hp,4,"祝福术"))
        self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],0);self.assertTrue(any("格挡卓越骰" in a for a in out))
        self.assertFalse(any("维持专注" in row["text"] for row in s["rolls"]))

    def test_triggers_only_on_damaging_melee_attack_by_selected_other_creature(self):
        for style in ("miss","ranged","immune"):
            with self.subTest(style=style):
                s=battle(m.PARRY,first="foe",position=15 if style=="ranged" else 5);reserve(s)
                op={**SWING,"weapon":"标枪","thrown":True} if style=="ranged" else SWING
                if style=="immune":s["party"]["hero"]["immunities"]=["钝击"]
                with patch("secrets.randbelow",side_effect=lambda n:0 if style=="miss" else min(17,n-1)):r.apply(s,[op])
                self.assertNotIn("parry_pending",s);self.assertEqual(stock(s),1)
        s=battle(m.PARRY,first="foe")
        with self.assertRaisesRegex(ValueError,"其他生物"):reserve(s,target="hero")
        s=battle(m.PARRY,first="foe");reserve(s,mode="auto");s["combat"]["budgets"]["hero"]["reaction"]=0
        with patch("secrets.randbelow",side_effect=[18,1,1,4]):r.apply(s,[SWING])
        self.assertEqual(stock(s),0);self.assertNotIn("parry_pending",s)

    def test_touch_spell_is_melee_but_ranged_spell_or_save_triggers_no_parry(self):
        for spell in ("电爪","火焰箭"):
            s=r.initial();make(s,"战士",race="变体人类",feat="战技专家",feat_choices={"maneuvers":[m.PARRY,m.TRIP]})
            make(s,"法师","companion",spells=["电爪","火焰箭"])
            r.apply(s,[{"op":"spawn","id":"foe","monster":"地精"}])
            with patch("engine.checks.dice",side_effect=(1,20,2)):r.apply(s,[{"op":"start_combat","actors":["hero","companion","foe"],"positions":{"hero":0,"companion":5,"foe":40}}])
            reserve(s,target="companion")
            with patch("secrets.randbelow",side_effect=lambda n:min(16,n-1)):
                r.apply(s,[{"op":"cast","actor":"companion","spell":spell,"target":"hero"}])
            self.assertEqual("parry_pending" in s,spell=="电爪")
            if spell=="电爪":
                self.assertEqual(stock(s),1)
                with patch("secrets.randbelow",return_value=1):choose(s,True)
                self.assertEqual(stock(s),0)

    def test_choose_pool_and_cancel_explicit_policy_without_spending(self):
        s=battle(m.PARRY,dual=True)
        with self.assertRaisesRegex(ValueError,"两种骰型"):reserve(s,"auto")
        reserve(s,maneuver_pool="feat");r.apply(s,[{"op":"maneuver","name":m.PARRY,"mode":"cancel"}])
        self.assertFalse(s["combat"]["parry_reserves"]);self.assertEqual(stock(s),1)

    def test_enemy_scheduler_stops_at_decision_and_continues_original_turn_once(self):
        s=battle(m.PARRY,first="foe")
        # Registration and decision use the same Chinese checkpoints as the public chat.
        w={"location":"练剑场"};reg=m.checkpoint("下一次敌手的近战伤害先告诉我，再决定是否格挡。",s,w)
        self.assertEqual(reg["plan"]["ops"][0]["mode"],"ask")
        ck={"state":s,"sources":[],"outcomes":[],"rolls":[]}
        with patch("dm.npc_turns.npc_actions",return_value=[SWING]) as npc,patch("secrets.randbelow",side_effect=[18,1,1]):
            self.assertTrue(campaign.npc_step({},ck))
            self.assertFalse(campaign.npc_step({},ck))
            npc.assert_called_once()
        self.assertEqual(s["combat"]["order"][s["combat"]["index"]],"foe")
        s=json.loads(json.dumps(s));out=m.checkpoint("我决定保留卓越骰。",s,w)
        self.assertEqual(out["plan"]["ops"][0]["op"],"parry_decision")
        self.assertEqual(s["combat"]["order"][s["combat"]["index"]],"hero")
        self.assertEqual(stock(s),1)

    def test_invalid_tail_rolls_back_full_attack_and_releases_the_pending_decision(self):
        s=battle(m.PARRY,first="foe");reserve(s);before=copy.deepcopy(s)
        with patch("secrets.randbelow",side_effect=[18,1,1]):
            r.apply(s,[SWING,{"op":"move","actor":"foe","feet":999}])
        with patch("secrets.randbelow",side_effect=[3]):out=choose(s,True)
        self.assertEqual(s,before);self.assertTrue(any("整批撤回" in t for t in out))
