import copy
import json
import unittest
from unittest.mock import patch

from books import library
from engine import rules as r
from dm import mage_hand_chat
from engine import rules_mage_hand as hand
from tests.test_rules import make

ROOM="借阅台"
def table(rogue=0):
    s=r.initial();s["scene_location"]=ROOM
    for key,job in [("hero","游荡者" if rogue else "法师"),("companion","游荡者")]:
        if job=="法师":r.apply(s,[{"op":"create","class":job,"name":"芦笛","race":"人类","background":"智者","spells":[hand.NAME,"火焰箭"]}])
        else:make(s,job,key,name="青槐" if key=="companion" else "芦笛")
    if rogue:
        s["party"]["hero"]["xp"]=355000
        for n in range(2,rogue+1):
            op={"op":"level"}
            if n==3:op["subclass"]="诡术师"
            if n in (4,8,10,12):op["asi"]=["str","cha"]
            r.apply(s,[op])
    r.apply(s,[{"op":"equip","main":"","off":""}])
    s["scene_positions"]={ROOM:{"hero":0,"companion":5}}
    return s

def ground(s,n,p,**attrs):
    s.setdefault("ground_items",[]).append({"item":n,"location":ROOM,"position":p,"quantity":1,**attrs})

def cast(s,**args):return r.apply(s,[{"op":"cast","spell":hand.NAME,**args}])
def act(s,m,ctx=None,**args):return r.apply(s,[{"op":"mage_hand","mode":m,**args}],travel_context=ctx)
def reject(test,s,fn):
    old=copy.deepcopy(s)
    with test.assertRaises(ValueError):fn()
    test.assertEqual(s,old)

def combat(s):
    r.apply(s,[{"op":"spawn","id":"g","monster":"地精","name":"斥候"}])
    with patch("engine.checks.dice",side_effect=[20,8,1]):
        r.apply(s,[{"op":"start_combat","actors":["hero","companion","g"],"positions":{**s["scene_positions"][ROOM],"g":15}}])
    assert s["combat"]["order"][0]=="hero"

class MageHandTests(unittest.TestCase):
    def test_chat_moves_vertically_from_hand_and_preserves_fractional_axes(self):
        s=table()
        cast(s,point=[2,0,5])
        world={"location":ROOM,"epoch":0,"memories":[]}
        for instruction,position in (("上升二点五尺",[2,0,7.5]),("下降1.25尺",[2,0,6.25]),
                                    ("飘到坐标（负一点五，2.25，六）",[-1.5,2.25,6])):
            mage_hand_chat.checkpoint("我让幽灵手"+instruction+"。",s,world,[])
            self.assertEqual(hand.current(s)["point"],position)
        before=copy.deepcopy(s)
        reply=mage_hand_chat.checkpoint("我让幽灵手上升二十五尺。",s,world,[])
        self.assertIn("超出施法者30尺",reply["fixed_reply"])
        self.assertEqual(s,before)

    def test_witnessed_fractional_reach(self):
        for scene,expected in (("前方29.75尺处",29.75),("坐标负三十点零尺",-30),
                               ("距你30.01尺处",None),("战线-30.01尺",None)):
            with self.subTest(scene=scene):
                s=table()
                cast(s)
                ctx={"origin":ROOM,"web_terrain":[scene+"，铜块重一磅。"]}
                if expected is None:
                    before=copy.deepcopy(s)
                    with self.assertRaisesRegex(ValueError,"超出施法者30尺"):
                        act(s,"lift",ctx,item="铜块")
                    self.assertEqual(s,before)
                else:
                    act(s,"lift",ctx,item="铜块")
                    self.assertEqual(hand.current(s)["point"],expected)

    def test_witnessed_decimal_weight_controls_lift(self):
        for description,allowed in (("铜块重9.75磅",True),("重十点零零磅的铜块",True),
                                    ("铜块实重10.01磅",False),("重十点零一磅的铜块",False)):
            with self.subTest(description=description):
                s=table()
                cast(s)
                ctx={"origin":ROOM,"web_terrain":["前方5尺处，"+description+"。"]}
                if allowed:
                    act(s,"lift",ctx,item="铜块")
                    self.assertEqual(hand.current(s)["cargo"]["item"],"铜块")
                else:
                    before=copy.deepcopy(s)
                    with self.assertRaisesRegex(ValueError,"超过10磅"):
                        act(s,"lift",ctx,item="铜块")
                    self.assertEqual(s,before)

    def test_charge_record_follows_unlit_staff_through_hand(self):
        s=table()
        item="防护法杖"
        charge=dict(remaining=2,max=10,day=0)
        ground(s,item,5,weight_lb=3,item_charge=charge.copy())
        cast(s)
        act(s,"lift",item=item)
        act(s,"receive")
        self.assertEqual(s["party"]["hero"]["item_charges"][item],charge)
        act(s,"lift",holder="hero",item=item)
        self.assertNotIn(item,s["party"]["hero"]["item_charges"])
        s=json.loads(json.dumps(s))
        act(s,"drop")
        self.assertEqual(s["ground_items"][0]["item_charge"],charge)

    def test_picked_container_keeps_lock_and_contents_when_dropped_again(self):
        for contents in ([],[{"item":"钥匙","quantity":1}]):
            s=table()
            ground(s,"锁箱",5,container=True,locked=True,opened=False,contents=contents,lock_dc=14)
            r.apply(s,[{"op":"pickup","item":"锁箱"}])
            s=json.loads(json.dumps(s))
            card=s["party"]["hero"]
            box=card["hand_packs"]["锁箱"]
            self.assertEqual((box["contents"],box["lock_dc"]),(contents,14))
            with self.assertRaisesRegex(ValueError,"上锁"):hand.container(box,"take")
            card["hands"]["main"]="锁箱"
            r.conditions.drop_held(s,"hero",[])
            self.assertNotIn("锁箱",card["hand_packs"])
            row=next(row for row in s["ground_items"] if row["item"]=="锁箱")
            self.assertEqual((row["position"],row["locked"],row["contents"]),(0,True,contents))
            r.apply(s,[{"op":"pickup","actor":"companion","item":"锁箱"}])
            self.assertEqual(s["party"]["companion"]["hand_packs"]["锁箱"]["contents"],contents)

    def test_cast_limits_actions_recast_dismiss_and_two_distinct_casters(self):
        s=table();ground(s,"岩钉",21)
        reject(self,s,lambda:cast(s,point=31));reject(self,s,lambda:cast(s,invisible=True))
        s["party"]["hero"]["concentration"]="无声幻影"
        cast(s,point=21);self.assertFalse(hand.current(s)["invisible"])
        self.assertEqual(s["party"]["hero"]["concentration"],"无声幻影")
        act(s,"lift",item="岩钉");self.assertFalse(s["ground_items"])
        cast(s,point=0);self.assertEqual(s["ground_items"][0]["position"],21)
        self.assertNotIn("cargo",hand.current(s));act(s,"dismiss");self.assertFalse(hand.current(s))
        reject(self,s,lambda:act(s,"move",point=0))
        # A second caster cannot terminate the first caster's hand.
        other=table(3);other["party"]["companion"]["xp"]=900
        r.apply(other,[{"op":"level","actor":"companion"},{"op":"level","actor":"companion","subclass":"诡术师"},{"op":"equip","actor":"companion","main":"","off":""}])
        cast(other,invisible=True);cast(other,actor="companion")
        act(other,"dismiss");self.assertIsNotNone(hand.current(other,"companion"))

    def test_caster_and_hand_movement_each_have_distinct_limits_safe_reload(self):
        s=table();cast(s,point=-30)
        reject(self,s,lambda:act(s,"move",point=30))
        act(s,"move",point=0);act(s,"move",point=30)
        s=json.loads(json.dumps(s,ensure_ascii=False));self.assertEqual(hand.current(s)["point"],30)
        ground(s,"小石块",30,weight_lb=1);act(s,"lift",item="小石块")
        s["scene_positions"][ROOM]["hero"]=-1
        r.clock(s,.1);self.assertFalse(hand.current(s));self.assertEqual(s["ground_items"][0]["position"],30)
        cast(s);until=hand.current(s)["until"];r.clock(s,until-s["minutes"]-.01);self.assertTrue(hand.current(s))
        r.clock(s,.01);self.assertFalse(hand.current(s))

    def test_inventory_ground_and_container_conserve_weight_and_quantity(self):
        s=table();ground(s,"木箱",10,container=True,locked=False,opened=False)
        ground(s,"砝码",6,weight_lb=10);ground(s,"大砝码",5,weight_lb=10.01)
        cast(s);reject(self,s,lambda:act(s,"lift",item="大砝码"))
        act(s,"lift",item="砝码");reject(self,s,lambda:act(s,"put",container="木箱"))
        act(s,"open",item="木箱");act(s,"put",container="木箱")
        reject(self,s,lambda:act(s,"take",container="木箱",item="宝石"))
        act(s,"take",container="木箱",item="砝码");act(s,"receive");self.assertEqual(s["party"]["hero"]["inventory"]["砝码"],1)
        reject(self,s,lambda:act(s,"take",container="木箱",item="砝码"))
        act(s,"lift",holder="hero",item="砝码");self.assertFalse(s["party"]["hero"]["inventory"].get("砝码"))
        act(s,"drop",point=3);self.assertEqual(sum(row["quantity"] for row in s["ground_items"] if row["item"]=="砝码"),1)

    def test_complete_weight_including_contents_no_unbounded_fictional_weight(self):
        s=table();ground(s,"竹篮",5,weight_lb=3,contents=[{"item":"铜块","quantity":2,"weight_lb":4}])
        ground(s,"未称的包裹",5)
        cast(s)
        for n in ("竹篮","未称的包裹","虚构珠宝"):
            reject(self,s,lambda:act(s,"lift",item=n,weight_lb=0,point=5))

    def test_mixed_three_dimensional_positions_keep_original_and_use_real_distances(self):
        s=table();s["scene_positions"][ROOM]["hero"]=[2,6,3]
        ground(s,"岩钉",[14,9,6]);cast(s,point=[10,0,0]);act(s,"lift",item="岩钉");act(s,"receive")
        self.assertEqual(s["scene_positions"][ROOM]["hero"],[2,6,3]);self.assertEqual(hand.current(s)["point"],[2,6,3])
        reject(self,s,lambda:act(s,"move",point=[2,28,27]))
        kept=json.loads(json.dumps(s));world={"location":ROOM,"epoch":0,"memories":[]}
        q=mage_hand_chat.checkpoint("我让幽灵手移动到十五尺外。",s,world,[]);self.assertIn("方向",q["fixed_reply"]);self.assertEqual(s,kept)
        ans=mage_hand_chat.checkpoint("我让幽灵手飘到坐标（1，9，7）。",s,world,[])
        self.assertIn(hand.REF,ans["plan"]["citations"]);self.assertEqual(hand.current(s)["point"],[1,9,7])
        s["scene_positions"][ROOM]["hero"]={"x":0,"y":0,"z":0};r.clock(s,.1);self.assertTrue(hand.current(s))
        s["scene_positions"][ROOM]["hero"]=[1,50,7];r.clock(s,.1);self.assertFalse(hand.current(s))

    def test_exact_witnessed_scene_door_content_and_grounds_do_not_regenerate(self):
        s=table();cast(s)
        ctx={"origin":ROOM,"web_terrain":["战线15尺处的木匣未上锁。木匣内有一根岩钉。战线15尺处的铁门锁着。"]}
        reject(self,s,lambda:act(s,"open",ctx,item="铁门",locked=False))
        act(s,"open",ctx,item="木匣");act(s,"take",ctx,container="木匣",item="岩钉");act(s,"drop",point=0)
        reject(self,s,lambda:act(s,"take",ctx,container="木匣",item="岩钉"))
        reject(self,s,lambda:act(s,"open",{"origin":"异地","web_terrain":["战线0尺处金库门未上锁。"]},item="金库门"))
        s=json.loads(json.dumps(s,ensure_ascii=False));self.assertTrue(s["hand_fixtures"][ROOM]["木匣"]["opened"])
        act(s,"close",ctx,item="木匣");self.assertFalse(s["hand_fixtures"][ROOM]["木匣"]["opened"])

    def test_pour_is_an_ordinary_physical_operation_and_not_an_attack(self):
        s=table();cast(s)
        ground(s,"玻璃小瓶",10,weight_lb=.4,liquid="蓝墨水")
        act(s,"pour",item="玻璃小瓶");self.assertEqual(s["hand_spills"][-1]["liquid"],"蓝墨水");reject(self,s,lambda:act(s,"pour",item="玻璃小瓶",liquid="再生药"))
        for mode in ("attack","activate"):reject(self,s,lambda:act(s,mode,item="玻璃小瓶"))
        reject(self,s,lambda:r.apply(s,[{"op":"mage_hand","mode":"move","point":2},{"op":"item","item":"红宝石","quantity":1,"reason":"借用幽灵手"}]))

    def test_free_physical_manipulation_of_witnessed_handle_no_sham_mechanism(self):
        s=table();cast(s);ctx={"origin":ROOM,"web_terrain":["战线12尺处有一只铜把手。"]}
        act(s,"manipulate",ctx,item="铜把手",gesture="turn")
        row=s["hand_fixtures"][ROOM]["铜把手"];self.assertEqual(row["last_hand_gesture"]["gesture"],"turn");self.assertNotIn("locked",row)
        reject(self,s,lambda:act(s,"manipulate",ctx,item="铜把手",gesture="activate"))

    def test_per_turn_action_and_optional_rogue_bonus_cannot_be_reused(self):
        s=table();combat(s);cast(s);reject(self,s,lambda:act(s,"move",point=5));reject(self,s,lambda:act(s,"move",point=5,bonus=True))
        s=table(3);combat(s);cast(s,invisible=True);act(s,"move",point=5,bonus=True)
        b=r.turn_budget(s,"hero");self.assertEqual((b["action"],b["bonus"]),(0,0));reject(self,s,lambda:act(s,"move",point=0,bonus=True))
        reject(self,s,lambda:act(s,"dismiss",bonus=True))

    def test_worn_packs_and_secret_contest_discovery_is_not_moved_twice(self):
        s=table();ground(s,"岩钉",1);cast(s);act(s,"lift",item="岩钉")
        reject(self,s,lambda:act(s,"put",holder="companion",container="背包"))
        s=table(3);ground(s,"岩钉",1);cast(s);act(s,"lift",item="岩钉")
        with patch("engine.checks.dice",side_effect=[20,1]):
            act(s,"put",container="背包",holder="companion",stealth=True)
        self.assertFalse(s["hand_notices"][-1]["noticed"]);self.assertEqual([v["check_actor"] for v in s["rolls"][-2:]],["hero","companion"])
        s=json.loads(json.dumps(s,ensure_ascii=False))
        with patch("engine.checks.dice",side_effect=[1,20]):act(s,"take",container="背包",item="岩钉",holder="companion",stealth=True)
        self.assertTrue(s["hand_notices"][-1]["noticed"]);self.assertEqual(hand.current(s)["cargo"]["item"],"岩钉")

    def test_trickster_remote_tools_use_real_inventory_dc_and_roll(self):
        s=table(3);cast(s,invisible=True);ground(s,"锁箱",12,locked=True,lock_dc=15,armed=True,trap_dc=12)
        reject(self,s,lambda:act(s,"unlock",item="锁箱",dc=1))
        act(s,"lift",item="盗贼工具",holder="hero")
        self.assertNotIn("盗贼工具",s["party"]["hero"]["inventory"])
        with patch("engine.checks.dice",return_value=1):act(s,"unlock",item="锁箱",dc=1)
        self.assertTrue(s["ground_items"][0]["locked"]);self.assertEqual(s["rolls"][-1]["dc"],15)
        with patch("engine.checks.dice",return_value=20):
            act(s,"unlock",item="锁箱");act(s,"disarm",item="锁箱");act(s,"open",item="锁箱")
        self.assertFalse(s["ground_items"][0]["armed"]);act(s,"receive");self.assertEqual(s["party"]["hero"]["inventory"]["盗贼工具"],1)

    def test_named_owners_existing_item_needs_both_custody_and_prior_observation(self):
        s=table(3);cast(s);owner=s["party"]["companion"];before=owner["inventory"]["岩钉"]
        reject(self,s,lambda:act(s,"take",container="背包",item="岩钉",holder="companion",stealth=True))
        ctx={"origin":ROOM,"web_terrain":["青槐的背包内有一根岩钉。"]}
        with patch("engine.checks.dice",side_effect=[18,1]):act(s,"take",ctx,container="背包",item="岩钉",holder="companion",stealth=True)
        self.assertEqual(s["party"]["companion"]["inventory"]["岩钉"],before-1)
        act(s,"drop");reject(self,s,lambda:act(s,"take",ctx,container="背包",item="岩钉",holder="companion"))

    def test_natural_unfamiliar_item_name_comes_from_observed_contents(self):
        s=table();world={"location":ROOM,"epoch":0,"memories":[{"kind":"event","source":"本次亲历 · "+ROOM,"text":"战线15尺处的木匣未上锁。木匣内有一根岩钉。","epoch":0,"visible":True}]}
        cast(s);mage_hand_chat.checkpoint("我让幽灵手掀开木匣。",s,world,[])
        result=mage_hand_chat.checkpoint("我让幽灵手从木匣里取出岩钉。",s,world,[])
        self.assertEqual(result["plan"]["ops"],[{"op":"mage_hand","mode":"take","container":"木匣","item":"岩钉"}])
        self.assertEqual(hand.current(s)["cargo"]["item"],"岩钉")

    def test_versatile_trickster_attack_advantage_until_own_turn_end(self):
        s=table(13);combat(s);cast(s,point=25)
        reject(self,s,lambda:act(s,"distract",target="companion"))
        s=table(13);combat(s);cast(s,point=10);act(s,"distract",target="companion")
        with patch("engine.checks.dice",return_value=12):
            r.d20(s,[],"一次攻击",3,12,0,False,actor_key="hero",target_key="companion",attack=True)
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        r.apply(s,[{"op":"turn"}]);self.assertFalse(hand.advantage(s,"hero","companion"))

    def test_natural_chat_cites_edition_and_unwitnessed_target_not_acquired(self):
        s=table();world={"location":ROOM,"epoch":0,"memories":[{"kind":"event","source":"本次亲历 · "+ROOM,"text":"战线15尺处有一只木匣未上锁。","epoch":0,"visible":True}]}
        ans=mage_hand_chat.checkpoint("我施放法师之手，让它出现在战线15尺处。",s,world,[])
        self.assertIn(hand.REF,ans["plan"]["citations"])
        ans=mage_hand_chat.checkpoint("我用幽灵手掀开木匣。",s,world,[]);self.assertEqual(ans["plan"]["ops"][0]["mode"],"open")
        self.assertTrue(s["hand_fixtures"][ROOM]["木匣"]["opened"])
        self.assertIsNone(mage_hand_chat.checkpoint("法师之手是什么？",s,world,[]))
