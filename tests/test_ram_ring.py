import copy
import json
import unittest
from unittest.mock import patch

from books import library
from engine import rules as r
from engine.rules_ram_ring import ITEM,SOURCE
from tests.test_rules import make


RING=library.read(SOURCE)
DOOR=library.read("campaign:L950")
SOURCES=[RING,DOOR]
EQUIP=[{"op":"attune","item":ITEM,"source":SOURCE},{"op":"wear_magic","item":ITEM,"source":SOURCE}]
DOOR_QUOTE="这些门也可以通过凶蛮之力，在成功通过DC 22的力量检定后强行拉开。"


def activate(**kwargs):
    return {"op":"ram_ring","source":SOURCE,"amount":1,**kwargs}


def condition(s,ops):
    return r.apply(s,ops,SOURCES,travel_context={"last_scene":"守卫把一枚公羊戒指交给你。"})


class RingTests(unittest.TestCase):
    def setUp(self):
        self.s=r.initial();make(self.s,"战士")
        self.s["scene_location"]="红标帮窝点·奴隶围栏"
        self.grant={"op":"item","item":ITEM,"quantity":1,"reason":"接过守卫赠送的戒指"}
        condition(self.s,[self.grant,*EQUIP,{"op":"spawn","id":"ogre","monster":"食人魔"}])
        self.s["enemies"]["ogre"].update(ac=13,hp=120,max_hp=120)

    def value(self,s):return s["party"]["hero"]["item_charges"][ITEM]["remaining"]

    def test_creature_hit_miss_push_per_charge_and_dawn(self):
        s=self.s
        with patch("engine.checks.dice",side_effect=[8,4,3,6,7]):
            r.apply(s,[activate(target="ogre",point=-30,amount=2)],SOURCES)
        self.assertEqual(s["enemies"]["ogre"]["hp"],100)
        self.assertEqual(self.value(s),1)
        self.assertEqual(s["scene_positions"][s["scene_location"]]["ogre"],-40)
        self.assertEqual(s["rolls"][-2]["modifier"],7)
        with patch("engine.checks.dice",return_value=3):
            r.apply(s,[activate(target="ogre")],SOURCES)
        self.assertEqual(self.value(s),0);self.assertEqual(s["enemies"]["ogre"]["hp"],100)
        old=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[activate(target="ogre")],SOURCES)
        self.assertEqual(old,s)
        s=json.loads(json.dumps(s));r.apply(s,[{"op":"advance","minutes":1440}])
        with patch("engine.checks.dice",return_value=2):r.apply(s,[{"op":"charges","item":ITEM,"mode":"dawn","source":SOURCE}],SOURCES)
        self.assertEqual(self.value(s),2)
        with self.assertRaisesRegex(ValueError,"黎明"):r.apply(s,[{"op":"charges","item":ITEM,"mode":"dawn","source":SOURCE}],SOURCES)

    def test_in_combat_one_action_fixed_bonus_crit_and_forced_move(self):
        s=self.s
        with patch("engine.checks.dice",side_effect=[20,1]):r.apply(s,[{"op":"start_combat","actors":["hero","ogre"],"positions":{"hero":0,"ogre":20}}])
        with patch("engine.checks.dice",side_effect=[20,2,2,2,2]):
            r.apply(s,[activate(target="ogre")],SOURCES)
        self.assertEqual(s["combat"]["positions"]["ogre"],25);self.assertEqual(s["enemies"]["ogre"]["hp"],112)
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        before=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[activate(target="ogre")],SOURCES)
        self.assertEqual(before,s)

    def test_object_two_checks_from_book_only_one_break_check(self):
        obj=activate(object="牢房门",quote=DOOR_QUOTE,cr_source=DOOR["id"],point=20,amount=2)
        s=self.s
        with patch("engine.checks.dice",return_value=11):
            r.apply(s,[obj,{"op":"advance","minutes":1,"when":"failure"}],SOURCES)
        self.assertEqual(self.value(s),1)
        row=s["rolls"][-1]
        self.assertEqual((row["modifier"],row["dc"],row["total"],row["success"]),(10,22,21,False))
        with patch("engine.checks.dice",return_value=18):
            r.apply(s,[{**obj,"amount":1},{"op":"advance","minutes":1,"when":"success"}],SOURCES)
        self.assertEqual(self.value(s),0)
        broken=list(s["broken_objects"][s["scene_location"]].values())[0]
        self.assertEqual((broken["result"],broken["source"],broken["dc"]),("已破开",DOOR["id"],22))
        s=json.loads(json.dumps(s));s["party"]["hero"]["item_charges"][ITEM]["remaining"]=1
        for point in (20,30):
            snapshot=copy.deepcopy(s)
            with self.assertRaises(ValueError):r.apply(s,[{**obj,"point":point,"amount":1}],SOURCES)
            self.assertEqual(s,snapshot)

    def test_missing_gear_or_authentic_witness_never_spends_or_creates(self):
        bare=r.initial();make(bare,"法师")
        for op in (self.grant,activate(target="hero"),*EQUIP):
            before=copy.deepcopy(bare)
            with self.subTest(op=op),self.assertRaises(ValueError):r.apply(bare,[op],SOURCES)
            self.assertEqual(before,bare)
        condition(bare,[self.grant])
        with self.assertRaisesRegex(ValueError,"已经入账"):condition(bare,[self.grant])
        for k in ("attuned","worn_magic","inventory"):
            s=copy.deepcopy(self.s)
            c=s["party"]["hero"]
            if k=="attuned":c[k].remove(ITEM)
            else:del c[k][ITEM]
            before=copy.deepcopy(s)
            with self.subTest(k=k),self.assertRaises(ValueError):r.apply(s,[activate(target="ogre")],SOURCES)
            self.assertEqual(before,s)

    def test_invalid_target_dc_visibility_and_duplicate_rolls_rollback(self):
        s=self.s;obj=activate(object="牢房门",quote=DOOR_QUOTE,cr_source=DOOR["id"],point=20)
        bad=({"point":61},{"object":"凭空出现的铁栏"},{"quote":"牢房门需通过DC 1的力量检定才能撞开。"},
             {"quote":"牢房门装有简易锁，需要使用*盗贼工具*并通过一次DC 10的敏捷检定才能撬开。"},
             {"dc":1},{"amount":4},{"source":"dmg:p144"},{"target":"ogre"})
        for opts in bad:
            before=copy.deepcopy(s)
            with self.subTest(opts=opts),self.assertRaises(ValueError):r.apply(s,[{**obj,**opts}],SOURCES)
            self.assertEqual(s,before)
        for extras in ([{"op":"check","ability":"str","dc":22,"reason":"破开牢房门"}],
                       [{"op":"charges","item":ITEM,"amount":1,"source":SOURCE}]):
            before=copy.deepcopy(s)
            with self.assertRaises(ValueError):r.apply(s,[obj,*extras],SOURCES)
            self.assertEqual(s,before)
        s["party"]["hero"]["conditions"]=["目盲"]
        with self.assertRaisesRegex(ValueError,"看见"):r.apply(s,[obj],SOURCES)
        s["party"]["hero"]["conditions"]=[];s["enemies"]["ogre"]["conditions"]=["隐形"]
        with self.assertRaisesRegex(ValueError,"隐形"):r.apply(s,[activate(target="ogre")],SOURCES)
        with self.assertRaisesRegex(ValueError,"60尺"):r.apply(s,[activate(target="ogre",point=65)],SOURCES)
        with self.assertRaisesRegex(ValueError,"60尺"):r.apply(s,[activate(target="ogre",distance=65)],SOURCES)
        s["scene_location"]="旅馆"
        with self.assertRaisesRegex(ValueError,"现场"):r.apply(s,[obj],SOURCES)
        s["scene_location"]="奴隶围栏"
        s["light_objects"]={"cell":{"id":"cell","name":"牢房门","place":"奴隶围栏","point":5,"holder":"hero"}}
        with self.assertRaisesRegex(ValueError,"携带"):r.apply(s,[{**obj,"object_id":"cell"}],SOURCES)

    def test_target_in_darkness_using_echolocation(self):
        s=self.s
        hero=r.actor(s,"hero")
        hero.update(blindsight=30)
        hero["traits"].append("回声定位")
        hero["conditions"].append("耳聋")
        enemy=r.actor(s,"ogre")
        enemy["conditions"].append("隐形")
        until=s["minutes"]+10
        enemy.update(concentration="黑暗术",concentration_until=until)
        s["light_sources"]=[dict(name="黑暗术",caster="ogre",caster_uid=enemy["id"],
                                 rank=2,place=s["scene_location"],point=20,until=until)]
        use=activate(target="ogre",point=30)
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"黑暗"):r.apply(s,[use],SOURCES)
        self.assertEqual(s,before)
        r.actor(s,"hero")["conditions"].remove("耳聋")
        with patch("engine.checks.dice",return_value=1):r.apply(s,[use],SOURCES)
        self.assertEqual(self.value(s),2)

    def test_scene_target_at_height(self):
        s=self.s
        places={"hero":[2,3,4],"ogre":[2,39,53]}
        s.setdefault("scene_positions",{})[s["scene_location"]]=places
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"超过60尺"):
            r.apply(s,[activate(target="ogre")],SOURCES)
        self.assertEqual(s,before)
        s["scene_positions"][s["scene_location"]]["ogre"]=[2,39,52]
        with patch("engine.checks.dice",side_effect=[15,2,3]):
            r.apply(s,[activate(target="ogre",distance=60)],SOURCES)
        self.assertEqual(s["scene_positions"][s["scene_location"]]["ogre"],[2,42,56])
        self.assertEqual(self.value(s),2)

    def test_actual_hoard_roll_claimable_once(self):
        s=r.initial();make(s);s["scene_location"]="宝库"
        table=library.read("dmg:r115-0")
        ctx={"last_scene":"你已打开宝箱，可以领取其中的战利品。"}
        with patch("engine.checks.dice",return_value=71):
            r.apply(s,[{"op":"book_table","source":table["id"],"table":"魔法物品表 G"},self.grant],
                    [table],travel_context=ctx)
        self.assertEqual(s["party"]["hero"]["inventory"][ITEM],1)
        with self.assertRaisesRegex(ValueError,"尚未领取"):r.apply(s,[self.grant],[table],travel_context=ctx)
