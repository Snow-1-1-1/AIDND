from dm import alarm_observations
import copy
import unittest
from unittest.mock import patch

from dm import alarm_chat
from books import library
from engine import rules as r
from engine import rules_alarm as alarm


SITE="营地石廊"


def table():
    s=r.initial()
    for key,name in (("hero","宿星"),("companion","柯禾")):
        r.apply(s,[{"op":"create","actor":key,"role":key,"race":"人类","class":"法师","background":"智者","name":name,
                    "spells":["警报术","法师护甲","护盾术","魔法飞弹","侦测魔法","睡眠术"],"prepared":["警报术"]}])
    s["scene_location"]=SITE;s["scene_positions"]={SITE:{"hero":0,"companion":-5}}
    return s


def ward(s,*,actor="hero",ritual=False,kind="cube",mode="mental",**a):
    spec={"kind":kind,"mode":mode,**a}
    if kind=="cube":spec.setdefault("side",10)
    return r.apply(s,[{"op":"cast","actor":actor,"spell":alarm.NAME,"ritual":ritual,"alarm":spec}])


def step(s,key,feet):
    return r.apply(s,[{"op":"alarm_action","actor":key,"mode":"walk","feet":feet}])


class AlarmRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base=table()
    def setUp(self):self.s=copy.deepcopy(self.base)

    def test_source_slot_ritual_concentration_and_eight_hours(self):
        s=self.s;c=s["party"]["hero"]
        self.assertIn("微型或更大体型",library.read(alarm.REF)["text"])
        c["concentration"]="侦测魔法"
        ward(s,ritual=True);c=s["party"]["hero"]
        self.assertEqual((s["minutes"],c["slots"][0],c["concentration"]),(11,2,""))
        ward(s,point=5);self.assertEqual((s["minutes"],s["party"]["hero"]["slots"][0]),(12,1))
        r.clock(s,479);self.assertEqual(len(alarm.active(s)),1)
        r.clock(s,1);self.assertFalse(alarm.active(s))

    def test_ranges_real_opening_and_atomic_refusal(self):
        s=self.s
        for args in ({"side":21},{"side":0},{"point":31},{"exempt":["凭空的人"]},{"kind":"opening","name":"橡木门","point":0}):
            with self.subTest(args=args), self.assertRaises(ValueError):ward(s,**args)
            self.assertEqual(s,self.base)
        door={"id":"gate","name":"橡木门","place":SITE,"point":4,"holder":None}
        s["light_objects"]={"gate":door}
        ward(s,kind="opening",name="橡木门",exempt=["hero"])
        self.assertFalse(any("乒" in t for t in r.apply(s,[{"op":"alarm_action","mode":"touch","name":"橡木门"}])))
        step(s,"companion",9)
        self.assertFalse(s.get("alarm_receipts"),"Passing a door on the coordinate axis is not touching it.")
        r.apply(s,[{"op":"alarm_action","actor":"companion","mode":"touch","name":"橡木门"}])
        self.assertEqual(len(s["alarm_receipts"]),1)

    def test_tiny_creature_touching_cube_corner_triggers_without_entering(self):
        for height,exempt,expected in ((5,False,1),(5.01,False,0),(5,True,0)):
            with self.subTest(height=height,exempt=exempt):
                state=copy.deepcopy(self.base)
                state["party"]["companion"]["size"]="微型"
                ward(state,side=10,exempt=["companion"] if exempt else [])
                # Both endpoints lie outside. The segment grazes (0,5,5).
                alarm.movement(state,"companion",SITE,[-2,3,height],[2,7,height],[])
                receipts=state.get("alarm_receipts",[])
                self.assertEqual(len(receipts),expected)
                if expected:self.assertEqual(receipts[0]["viewer"],state["party"]["hero"]["id"])

    def test_raw_components_require_both_and_book_only_for_ritual(self):
        s=self.s;c=s["party"]["hero"];inv=c["inventory"]
        for n in ("材料包","奥术法器","法术书"):inv.pop(n,None)
        inv["小铃铛"]=1
        with self.assertRaises(ValueError):ward(s)
        inv["银线"]=1
        with self.assertRaisesRegex(ValueError,"法术书"):ward(s,ritual=True)
        ward(s);self.assertEqual(s["party"]["hero"]["inventory"]["银线"],1)

    def test_mental_wakes_only_caster_keeps_intruder_private(self):
        s=self.s;ward(s,exempt=["hero"]);r.apply(s,[{"op":"alarm_action","mode":"sleep"}])
        out=step(s,"companion",20)
        self.assertTrue(any("惊醒" in line for line in out))
        self.assertEqual([(e["viewer"],"柯禾" in e["text"]) for e in s["alarm_receipts"]],[(s["party"]["hero"]["id"],False)])
        self.assertNotIn("alarm_watch",s["party"]["hero"])
        step(s,"companion",-6)
        self.assertEqual(len(s["alarm_receipts"]),2)
        step(s,"companion",-3)
        self.assertEqual(len(s["alarm_receipts"]),2)

    def test_audible_extent_sixty_feet_deafness_and_late_listener(self):
        s=self.s;ward(s,side=20,mode="audible");s["scene_positions"][SITE]["hero"]=81
        step(s,"companion",10)
        self.assertFalse(any(v["viewer"]==s["party"]["hero"]["id"] for v in s["alarm_receipts"]))
        step(s,"hero",-1)
        self.assertIn("还在回响",s["alarm_receipts"][-1]["text"])
        before=len(s["alarm_receipts"]);r.clock(s,.1)
        self.assertFalse(s.get("alarm_bells"))
        s["party"]["hero"]["conditions"].append("耳聋");step(s,"companion",-10);step(s,"companion",10)
        self.assertFalse(any(v["viewer"]==s["party"]["hero"]["id"] for v in s["alarm_receipts"][before:]))

    def test_one_mile_boundary_separate_site_and_replacement(self):
        s=self.s;ward(s)
        s["scene_positions"][SITE]["hero"]=5291;step(s,"companion",10)
        self.assertFalse(s.get("alarm_receipts"))
        s["scene_positions"][SITE]["hero"]=5290;step(s,"companion",-10);step(s,"companion",10)
        self.assertEqual(len(s["alarm_receipts"]),1)
        s["party"]["hero"].update(travel_separated=True,travel_location="另一处");step(s,"companion",-10);step(s,"companion",10)
        self.assertEqual(len(s["alarm_receipts"]),1)
        s["party"]["hero"].update(travel_separated=False,id="新角色");step(s,"companion",-10);step(s,"companion",10)
        self.assertEqual(len(s["alarm_receipts"]),1)

    def test_creatures_from_combat_only_real_movement_and_available_size(self):
        s=self.s;ward(s,exempt=["hero"])
        r.apply(s,[{"op":"spawn","monster":"狼","id":"w"}])
        with patch("engine.checks.dice",side_effect=(1,20)):
            r.apply(s,[{"op":"start_combat","actors":["hero","w"],"positions":{"hero":0,"w":-10}}])
        self.assertFalse(s.get("alarm_receipts"))
        r.apply(s,[{"op":"move","actor":"w","feet":15}]);self.assertEqual(len(s["alarm_receipts"]),1)
        wolf=s["enemies"]["w"];wolf["size"]="微型";self.assertTrue(alarm.living(s,"w"))
        wolf.update(size="物体",source="");self.assertFalse(alarm.living(s,"w"))
        with self.assertRaises(ValueError):r.apply(s,[{"op":"alarm_action","actor":"w","mode":"walk","feet":5}],user_request="敌人来了。")

    def test_own_initiative_actions_interrupt_and_finish_without_double_slot(self):
        s=self.s;r.apply(s,[{"op":"spawn","monster":"狼","id":"w"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","w"],"positions":{"hero":0,"w":40}}])
        ward(s);c=s["party"]["hero"];self.assertEqual((c["slots"][0],c["long_cast"]["required"]),(2,10))
        r.effects.stop_concentration(s,"hero",[]);self.assertFalse(s.get("alarms"));self.assertEqual(c["slots"][0],2)
        r.apply(s,[{"op":"turn"},{"op":"turn"}]);ward(s)
        for _ in range(9):
            r.apply(s,[{"op":"turn"},{"op":"turn"},{"op":"continue_cast"}])
        self.assertFalse(s.get("alarms"));r.apply(s,[{"op":"turn"},{"op":"turn"}])
        self.assertEqual((len(s["alarms"]),s["party"]["hero"]["slots"][0],s["party"]["hero"]["concentration"]),(1,1,""))

    def test_unsupported_claims_do_not_trigger_or_dictate_exemptions(self):
        s=self.s;ward(s)
        w={"location":SITE,"epoch":0}
        ck=alarm_chat.checkpoint("敌人闯入营地，我的警报术响了吗？",s,w,[])
        self.assertIn("没有收到",ck["fixed_reply"]);self.assertFalse(s.get("alarm_receipts"))
        with self.assertRaises(ValueError):alarm.check_scene(s,{"observations":"你的精神警报响了。"},[])
        with self.assertRaises(ValueError):r.apply(s,[{"op":"cast","spell":alarm.NAME,"alarm":{"kind":"cube","side":20,"mode":"mental","exempt":["companion"]}}],user_request="我施放警报术，用精神警报。")
        self.assertIsNone(alarm_chat.cast_op("我布下警报术，脚下向前10尺立方体，精神警报；我去搜查帐篷。",s,w))

    def test_mental_and_audible_can_coexist_and_silence_blocks_only_sound(self):
        s=self.s;ward(s,mode="audible");ward(s,actor="companion",point=0)
        c=s["party"]["hero"];c["concentration"]="沉默术"
        s["silence_areas"]=[{"owner":"hero","owner_id":c["id"],"place":SITE,"point":[0,0,0],"until":80}]
        step(s,"companion",10)
        self.assertEqual([(e["viewer"],"乒" in e["text"]) for e in s["alarm_receipts"]],[(s["party"]["companion"]["id"],True)])
        self.assertFalse(s.get("alarm_bells"))

    def test_confirmed_half_mile_journey_keeps_mental_channel(self):
        s=self.s;ward(s);refs=[library.read(i) for i in (r.rules_travel.PACE,r.rules_travel.MARCH)]
        r.apply(s,[{"op":"travel","party":["hero"],"miles":.5,"pace":"正常","destination":"古桥"}],refs,travel_context={"origin":SITE,"routes":[]})
        where=s["travel"]["last"]["location"];s["scene_location"]=where
        self.assertEqual(alarm.listener_distance(s,"hero",s["alarms"][0]),2640)
        step(s,"companion",10)
        self.assertTrue(any("乒" in e["text"] for e in s["alarm_receipts"]))
        s["scene_location"]="未知去处";alarm.scene_changed(s,"未知去处")
        self.assertEqual(alarm.listener_distance(s,"hero",s["alarms"][0]),float("inf"))

    def test_horizontal_jump_crosses_once_vertical_jump_stays_at_horizontal_point(self):
        s=self.s;ward(s,actor="companion",point=0)
        s["scene_positions"][SITE]["hero"]=-1
        r.apply(s,[{"op":"jump","kind":"high","feet":1}])
        self.assertEqual(s["scene_positions"][SITE]["hero"],-1);self.assertFalse(s.get("alarm_receipts"))
        r.apply(s,[{"op":"jump","kind":"long","feet":3}])
        self.assertEqual(s["scene_positions"][SITE]["hero"],2)
        self.assertEqual(len(s["alarm_receipts"]),1);self.assertEqual(s["alarm_receipts"][0]["viewer"],s["party"]["companion"]["id"])

    def test_actual_known_creature_opening_door_and_unsupported_claim(self):
        s=self.s
        s["light_objects"]={"gate":{"id":"gate","name":"橡木门","place":SITE,"point":4}}
        r.apply(s,[{"op":"spawn","monster":"地精","id":"guard"}])
        s["scene_positions"][SITE]["guard"]=4
        ward(s,kind="opening",name="橡木门")
        world={"location":SITE,"elapsed":s["minutes"],"doors":{SITE:{"橡木门":{}}}}
        draft={"location":SITE,"observations":"地精推开了橡木门。","minutes":0}
        alarm_observations.observed_doors(s,world,dict(draft),"我说地精推开了橡木门。",[],{})
        self.assertFalse(s.get("alarm_receipts"))
        alarm_observations.observed_doors(s,world,dict(draft),"我继续守夜。",[],{})
        self.assertEqual(len(s["alarm_receipts"]),1)

    def test_ordinary_cast_cannot_be_changed_to_ritual_by_host(self):
        s=self.s
        op={"op":"cast","spell":alarm.NAME,"ritual":True,"alarm":{"kind":"cube","side":10,"mode":"audible"}}
        with self.assertRaisesRegex(ValueError,"施法方式"):
            r.apply(s,[op],user_request="我使用一环法术位施放警报术，选声音警报。")
        self.assertEqual(s,self.base)

    def test_passage_through_witnessed_window_without_changing_its_state(self):
        s=self.s;s["light_objects"]={"window":{"name":"百叶窗","place":SITE,"point":2}}
        ward(s,kind="opening",name="百叶窗")
        w={"location":SITE,"elapsed":1};line={"location":SITE,"observations":"你跨过了百叶窗。"}
        alarm_observations.observed_doors(s,w,dict(line,observations="你想象自己跨过了百叶窗。"),"我跨过百叶窗。",[],{})
        self.assertFalse(s.get("alarm_receipts"))
        alarm_observations.observed_doors(s,w,dict(line),"我跨过百叶窗。",[],{})
        self.assertEqual(len(s["alarm_receipts"]),1)
