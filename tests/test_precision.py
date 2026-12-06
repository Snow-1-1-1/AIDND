import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benches import bench_precision
from dm import deepseek
from engine import rules as r
from engine import rules_precision as p
from tests.test_build import raise_level
from tests.test_rules import make


class Precision(unittest.TestCase):
    def state(self,feat=True,battle=False,level=1,knows=True):
        s=r.initial()
        options={"race":"变体人类","feat":"战技专家","feat_choices":{"maneuvers":[p.NAME if knows else "格挡","反击"]}} if feat else {"race":"人类"}
        make(s,"战士",**options)
        for n in range(2,level+1):
            selection=["格挡","鼓舞","摔绊攻击"] if feat else [p.NAME if knows else "格挡","鼓舞","摔绊攻击"]
            raise_level(s,**({"subclass":"战斗大师","choices":{"战技":selection}} if battle and n==3 else {}))
        r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":5}}])
        return s

    def attack(self,s,timing,**opts):
        return r.apply(s,[{"op":"attack","target":"g","precision":timing,**opts}])

    def test_dual_sources_keep_own_counts_and_use_either_on_acquired_maneuver(self):
        s=self.state(True,True,3)
        with self.assertRaisesRegex(ValueError,"两种骰型"):self.attack(s,"now")
        with patch("secrets.randbelow",return_value=2):self.attack(s,"now",precision_pool="class")
        c=s["party"]["hero"]
        self.assertEqual((c["resources"][p.CLASS_POOL]["remaining"],c["resources"][p.FEAT_POOL]["remaining"]),(3,1))
        self.assertIn(["精准攻击 d8",3],json.loads(json.dumps(s["rolls"][-1]["extra"])))
        r.apply(s,[{"op":"end_combat"},{"op":"rest","kind":"short"}])
        self.assertEqual(s["party"]["hero"]["resources"][p.CLASS_POOL]["remaining"],4)
        with patch("secrets.randbelow",return_value=2):self.attack(s,"now",precision_pool="feat")
        c=s["party"]["hero"];self.assertEqual((c["resources"][p.CLASS_POOL]["remaining"],c["resources"][p.FEAT_POOL]["remaining"]),(4,0))
        r.apply(s,[{"op":"rest","kind":"long"}])
        self.assertEqual(s["party"]["hero"]["resources"][p.FEAT_POOL]["remaining"],1)

    def test_battlemaster_class_levels_and_automatic_hit_miss_rules(self):
        for lv,die,cap in [(3,8,4),(7,8,5),(10,10,5),(18,12,6)]:
            with self.subTest(level=lv):
                s=self.state(False,True,lv);c=s["party"]["hero"];self.assertEqual(p.pool(c),(p.CLASS_POOL,die))
                with patch("secrets.randbelow",side_effect=(0,die-1)):self.attack(s,"now")
                self.assertFalse(s["rolls"][-1]["success"]);self.assertEqual(s["party"]["hero"]["resources"][p.CLASS_POOL]["remaining"],cap-1)
        for lv,size in [(10,10),(18,12)]:self.assertEqual(p.pool(self.state(True,True,lv)["party"]["hero"],"feat"),(p.FEAT_POOL,size))

    def test_advantage_preview_after_roll_damage_only_after_decision_and_no_reroll(self):
        s=self.state()
        with patch("secrets.randbelow",side_effect=[2,6]):self.attack(s,"after",advantage=1)
        self.assertEqual(s["precision_pending"]["faces"],[3,7]);old=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"先决定"):r.apply(s,[{"op":"turn"}])
        self.assertEqual(s,old)
        s=json.loads(json.dumps(s))
        def final_roll(n):
            self.assertNotEqual(n,20)
            return 3 if n==6 else 0
        with patch("secrets.randbelow",side_effect=final_roll):r.apply(s,[{"op":"precision_decision","use":True}])
        atk=next(row for row in reversed(s["rolls"]) if row.get("extra"))
        self.assertEqual(atk["faces"],[3,7]);self.assertEqual(atk["total"],16);self.assertTrue(atk["success"])
        self.assertEqual(s["enemies"]["g"]["hp"],3);self.assertNotIn("precision_pending",s)
        with self.assertRaises(ValueError):r.apply(s,[{"op":"precision_decision","use":True}])

    def test_keep_keeps_die_and_result_once_no_switch_to_other_actor(self):
        s=self.state()
        with patch("secrets.randbelow",return_value=3):self.attack(s,"after")
        with self.assertRaisesRegex(ValueError,"此角色"):r.apply(s,[{"op":"precision_decision","actor":"g","use":True}])
        with patch("secrets.randbelow",side_effect=AssertionError("不能重掷原骰")):
            r.apply(s,[{"op":"precision_decision","use":False}],user_request="保留。")
        self.assertEqual(s["party"]["hero"]["resources"][p.FEAT_POOL]["remaining"],1)
        self.assertEqual(s["enemies"]["g"]["hp"],7);self.assertFalse(s["rolls"][-1]["success"])
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)

    def test_only_learned_maneuver_weapon_attack_and_no_double_booking(self):
        s=self.state(knows=False);old=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"习得"):self.attack(s,"now")
        self.assertEqual(s,old);s=self.state()
        op={"op":"attack","target":"g","precision":"now"};old=copy.deepcopy(s)
        for operations in ([{**op,"op":"cast","spell":"火焰箭"}],[{**op,"op":"check"}],
                           [op,{"op":"resource","name":p.FEAT_POOL}],[{**op,"maneuver":"格挡"}],
                           [op,{"op":"feature","name":"缴械攻击","target":"g"}],
                           [{"op":"feature","name":p.NAME}], [{**op,"precision":"after"},{"op":"turn"}]):
            with self.assertRaises(ValueError):r.apply(s,operations)
            self.assertEqual(s,old)
        with self.assertRaisesRegex(ValueError,"主动选择"):r.apply(s,[op],user_request="我挥剑进攻")
        with self.assertRaisesRegex(ValueError,"先只掷"):r.apply(s,[op],user_request=bench_precision.SWING)

    def test_normal_chat_with_two_idempotent_retries(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ),patch.object(deepseek,"ask",side_effect=AssertionError("本地入口")):
            evidence=bench_precision.run(Path(tmp)/"campaign.sqlite3")
        self.assertEqual(len(evidence["log"]),5)
        self.assertTrue(all(e["stat"]["calls"]==0 for e in evidence["log"]))
        self.assertIn(p.SOURCE,evidence["log"][1]["sources"])

    def test_fifteenth_level_relentless_recovery_requires_every_pool_empty(self):
        s=self.state(True,True,15);r.apply(s,[{"op":"end_combat"}])
        hero=s["party"]["hero"]
        hero["resources"][p.CLASS_POOL]["remaining"]=0
        for feat_dice,expected in [(1,0),(0,1)]:
            hero=s["party"]["hero"];hero["resources"][p.FEAT_POOL]["remaining"]=feat_dice
            with patch("engine.checks.dice",side_effect=(20,1)):
                r.apply(s,[{"op":"start_combat","actors":["hero","g"]}])
            self.assertEqual(s["party"]["hero"]["resources"][p.CLASS_POOL]["remaining"],expected)
            r.apply(s,[{"op":"end_combat"}])

    def test_reserved_bardic_die_and_precision_can_share_one_attack(self):
        s=self.state()
        c=s["party"]["hero"]
        c["effects"].append({"name":"诗人激励（d6）","until":s["minutes"]+10,"source":r.bardic.SOURCE})
        r.apply(s,[{"op":"bardic","mode":"reserve","roll":"attack"}])
        with patch("secrets.randbelow",return_value=4):self.attack(s,"after")
        self.assertEqual(len(list(r.bardic.receipts(s,"hero"))),1)
        with patch("secrets.randbelow",return_value=2):r.apply(s,[{"op":"precision_decision","use":True}])
        hit=next(row for row in reversed(s["rolls"]) if row.get("extra"))
        self.assertEqual(dict(hit["extra"]),{"精准攻击 d6":3,"诗人激励 d6":3})
        self.assertEqual(len(list(r.bardic.receipts(s,"hero"))),0)

    def test_delay_pool_choice_until_after_d20_without_losing_the_pending_roll(self):
        s=self.state(True,True,3)
        with patch("secrets.randbelow",return_value=5):
            message=self.attack(s,"after")
        self.assertTrue(any("职业骰 d8" in x and "专长骰 d6" in x for x in message))
        old=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"两种骰型"):r.apply(s,[{"op":"precision_decision","use":True}],user_request="使用卓越骰")
        self.assertEqual(s,old)
        with patch("secrets.randbelow",return_value=2):
            r.apply(s,[{"op":"precision_decision","use":True,"precision_pool":"feat"}],user_request="使用专长骰")
        c=s["party"]["hero"];self.assertEqual((c["resources"][p.CLASS_POOL]["remaining"],c["resources"][p.FEAT_POOL]["remaining"]),(4,0))
