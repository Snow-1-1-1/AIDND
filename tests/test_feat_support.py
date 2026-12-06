import copy
import unittest
from unittest.mock import patch

from engine import rules
from dm import campaign
from tests.test_rules import make
from tests.test_feats import arena,attack


class SupportFeats(unittest.TestCase):
    def test_owned_mount_stays_where_the_rider_dismounted(self):
        s=rules.initial();make(s,"战士")
        s["party"]["hero"]["inventory"]["乘用马"]=1
        s["scene_location"]="城门"
        rules.apply(s,[{"op":"spawn","id":"horse","monster":"乘用马"},{"op":"mount","target":"horse"}])
        s["scene_location"]="石桥"
        rules.apply(s,[{"op":"mount","mode":"dismount"}])
        self.assertEqual(s["enemies"]["horse"]["location"],"石桥")
        s["scene_location"]="集市"
        with self.assertRaisesRegex(ValueError,"当前地点"):
            rules.apply(s,[{"op":"mount","target":"horse"}])
        self.assertNotIn("mounted_on",s["party"]["hero"])
        s["scene_location"]="石桥"
        rules.apply(s,[{"op":"mount","target":"horse"}])
        self.assertEqual(s["party"]["hero"]["mounted_on"],"horse")

    def test_mounted_pair_starts_at_its_witnessed_position(self):
        s=rules.initial();make(s,"战士")
        s["party"]["hero"]["inventory"]["乘用马"]=1
        rules.apply(s,[{"op":"spawn","id":"horse","monster":"乘用马"},{"op":"spawn","id":"g","monster":"地精"},
                       {"op":"mount","target":"horse"}])
        s["scene_location"]="道路"
        s["scene_positions"]={"道路":{"horse":30}}
        for supplied,expected in [({},30),({"hero":15},15),({"horse":25},25)]:
            battle=copy.deepcopy(s)
            rules.apply(battle,[{"op":"start_combat","actors":["hero","g"],"positions":supplied}])
            p=battle["combat"]["positions"]
            self.assertEqual((p["hero"],p["horse"]),(expected,expected))
        with self.assertRaisesRegex(ValueError,"同一位置"):
            rules.apply(s,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"horse":25}}])
        self.assertFalse(s["combat"].get("active"))

    def test_mounted_pair_keeps_final_position_when_reentering_same_scene(self):
        import json
        s=rules.initial();make(s,"战士")
        s["party"]["hero"]["inventory"]["乘用马"]=1
        s["scene_location"]="石桥"
        rules.apply(s,[{"op":"spawn","id":"horse","monster":"乘用马"},{"op":"spawn","id":"g","monster":"地精"},
                       {"op":"mount","target":"horse"}])
        start={"op":"start_combat","actors":["hero","g"]}
        with patch("engine.checks.dice",side_effect=[20,1]):
            rules.apply(s,[{**start,"positions":{"hero":10,"g":40}}])
        rules.apply(s,[{"op":"turn"},{"op":"move","actor":"horse","feet":10},{"op":"end_combat"}])
        s=json.loads(json.dumps(s))
        self.assertEqual(s["scene_positions"]["石桥"],{"hero":20,"horse":20,"g":40})
        rules.apply(s,[start])
        self.assertEqual(s["combat"]["positions"],s["scene_positions"]["石桥"])

    def test_mounting_during_combat_shares_initiative_without_second_turn(self):
        for horse_first in (True,False):
            s=rules.initial();make(s,"战士")
            s["party"]["hero"]["inventory"]["乘用马"]=1
            rules.apply(s,[{"op":"spawn","id":"horse","monster":"乘用马"},{"op":"spawn","id":"g","monster":"地精"}])
            with patch("engine.checks.dice",side_effect=[12,20 if horse_first else 1,6]):
                rules.apply(s,[{"op":"start_combat","actors":["hero","horse","g"],"positions":{"hero":0,"horse":0,"g":5}}])
            if horse_first:rules.apply(s,[{"op":"turn"}])
            rules.apply(s,[{"op":"mount","target":"horse"},{"op":"turn"}])
            b=s["combat"]
            self.assertEqual(b["initiative_totals"]["horse"],b["initiative_totals"]["hero"])
            self.assertEqual(b["order"][b["index"]],"g" if horse_first else "horse")
            if horse_first:
                rules.apply(s,[{"op":"turn"},{"op":"turn"}])
                b=s["combat"]
                self.assertEqual((b["round"],b["order"][b["index"]]),(2,"horse"))

    def test_healing_kit_uses_rests_and_stabilizing(self):
        s=rules.initial();make(s,"战士",race="变体人类",feat="医疗师");make(s,"战士",role="companion")
        hero=s["party"]["hero"];ally=s["party"]["companion"]
        s["scene_location"]="营地";s["scene_positions"]={"营地":{"hero":0,"companion":5}}
        hero["inventory"]["医疗包"]=1;ally["hp"]=1
        op={"op":"feature","name":"医疗师","target":"companion"}
        with patch("engine.checks.dice",return_value=2):rules.apply(s,[op])
        self.assertEqual(s["party"]["companion"]["hp"],8)
        self.assertEqual(s["party"]["hero"]["inventory"]["医疗包（剩余9次）"],1)
        saved=copy.deepcopy(s)
        with self.assertRaises(ValueError):rules.apply(s,[op])
        self.assertEqual(saved,s)
        rules.apply(s,[{"op":"rest","kind":"short"}])
        s["party"]["companion"].update(hp=0,status="dying")
        rules.apply(s,[{"op":"stabilize","kit":True,"actor":"hero","target":"companion"}])
        self.assertEqual(s["party"]["companion"]["hp"],1)
        self.assertEqual(s["party"]["hero"]["inventory"]["医疗包（剩余8次）"],1)

    def test_leader_range_time_temporary_hp_and_recovery(self):
        s=rules.initial()
        c=make(s,"战士",race="变体人类",feat="领袖之证",abilities=dict(str=13,dex=13,con=12,int=13,wis=10,cha=13))
        make(s,"战士",role="companion");hp=s["party"]["companion"]["hp"]
        op={"op":"feature","name":"领袖之证","targets":["hero","companion"]}
        with self.assertRaises(ValueError):rules.apply(s,[{**op,"distances":{"companion":31}}])
        self.assertEqual(s["minutes"],0)
        rules.apply(s,[op]);self.assertEqual(s["minutes"],10)
        amt=s["party"]["companion"]["temp_hp"];self.assertEqual(amt,c["level"]+rules.mod(c,"cha"))
        with self.assertRaises(ValueError):rules.apply(s,[op])
        rules.harm(s,"companion",amt+1,[]);self.assertEqual(s["party"]["companion"]["hp"],hp-1)
        rules.apply(s,[{"op":"rest","kind":"short"}])
        s["party"]["companion"]["temp_hp"]=10
        rules.apply(s,[op]);self.assertEqual(s["party"]["companion"]["temp_hp"],10)
        rules.apply(s,[{"op":"rest","kind":"long"}]);self.assertFalse(s["party"]["companion"].get("temp_hp"))

    def test_mounted_advantage_redirect_evasion_and_movement(self):
        s=rules.initial();make(s,"战士",race="变体人类",feat="骑乘战斗")
        rules.apply(s,[{"op":"spawn","id":"mount","monster":"乘用马"},{"op":"spawn","monster":"地精","id":"g"}])
        op={"op":"mount","target":"mount"}
        with self.assertRaises(ValueError):rules.apply(s,[op])
        s["party"]["hero"]["inventory"]["乘用马"]=1;rules.apply(s,[op])
        with patch("engine.checks.dice",side_effect=[20,5]):
            rules.apply(s,[{"op":"start_combat","actors":["mount","hero","g"],"positions":{"hero":0,"g":5}}])
        self.assertEqual(s["combat"]["initiative_totals"]["hero"],s["combat"]["initiative_totals"]["mount"])
        self.assertTrue(any("坐骑乘用马共用骑手先攻" in row["text"] for row in s["rolls"]))
        self.assertEqual(s["combat"]["order"],["hero","mount","g"])
        with patch("engine.checks.dice",return_value=1):attack(s)
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        rules.apply(s,[{"op":"feature","name":"骑乘战斗","mode":"guard"},{"op":"turn"},{"op":"move","actor":"mount","feet":3},{"op":"turn"}])
        self.assertEqual(s["combat"]["positions"]["hero"],3)
        before=s["enemies"]["mount"]["hp"]
        with patch("engine.checks.dice",side_effect=lambda n:min(n,18)):
            rules.apply(s,[{"op":"attack","actor":"g","target":"mount","weapon":"弯刀"}])
        self.assertEqual(s["enemies"]["mount"]["hp"],before)
        self.assertTrue(any("攻击hero" in l["text"] for l in s["rolls"]))
        self.assertEqual(rules.feat_support.half_damage(s,"mount",False,9,[]),4)
        self.assertEqual(rules.feat_support.half_damage(s,"mount",True,9,[]),0)
        s["party"]["hero"]["conditions"].append("失能")
        self.assertEqual(rules.feat_support.half_damage(s,"mount",True,9,[]),4)

    def test_shield_shove_single_target_save_and_reaction(self):
        s=arena("盾牌大师")
        op={"op":"feature","name":"盾牌大师","mode":"shove","target":"g","result":"push"}
        with self.assertRaises(ValueError):rules.apply(s,[op])
        with patch("engine.checks.dice",side_effect=[1,2,19]):rules.apply(s,[{"op":"attack","target":"g"},op])
        self.assertEqual(s["combat"]["positions"]["g"],10)
        self.assertEqual(s["combat"]["budgets"]["hero"]["bonus"],0)
        for scoped in (True,False):
            rules.apply(s,[{"op":"check","save":True,"ability":"dex","dc":15,"single_target":scoped}])
            self.assertEqual(("盾牌大师",2) in s["rolls"][-1]["extra"],scoped)
        rules.apply(s,[{"op":"feature","name":"盾牌大师","mode":"block"}])
        self.assertEqual(rules.feat_support.half_damage(s,"hero",True,10,[]),0)
        self.assertEqual(s["combat"]["budgets"]["hero"]["reaction"],0)
        self.assertEqual(rules.feat_support.half_damage(s,"hero",True,10,[]),5)

    def test_mount_orders_public_projection_and_hostile_end(self):
        s=rules.initial();c=make(s,"战士",race="变体人类",feat="骑乘战斗")
        c["temp_hp"]=4;c["inventory"]["乘用马"]=1
        rules.apply(s,[{"op":"spawn","id":"horse","monster":"乘用马"},{"op":"spawn","monster":"地精","id":"g"},{"op":"mount","target":"horse"}])
        with patch("engine.checks.dice",side_effect=[20,1,12]):
            rules.apply(s,[{"op":"start_combat","actors":["hero","g"]}])
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"mount","mode":"command","orders":[{"op":"attack","target":"g"}]}])
        sheet=campaign.public_party(s)["hero"]
        self.assertEqual(sheet["mount"]["name"],"乘用马");self.assertEqual(sheet["temp_hp"],4)
        self.assertNotIn("attacks",sheet["mount"])
        rules.apply(s,[{"op":"mount","mode":"command","orders":[{"op":"use","name":"回避"}]}])
        self.assertEqual(s["enemies"]["horse"]["mount_orders"],[{"op":"use","name":"闪避"}])
        rules.apply(s,[{"op":"mount","mode":"command","orders":[{"op":"use","name":"疾走"},{"op":"move","feet":65}]},{"op":"turn"}])
        self.assertEqual(campaign.public_combat(s)["active"],"mount")
        ck={"state":s,"rolls":[],"outcomes":[],"sources":[]}
        with patch("dm.director.deepseek.ask",side_effect=AssertionError("受控坐骑应直接执行骑手指令")):
            self.assertTrue(campaign.npc_step({},ck))
        self.assertEqual(s["combat"]["positions"]["hero"],65)
        self.assertNotIn("mount_orders",s["enemies"]["horse"])
        s["enemies"]["g"]["status"]="dead"
        self.assertFalse(campaign.npc_step({},ck))
        self.assertFalse(s["combat"]["active"])

if __name__=="__main__":unittest.main()
