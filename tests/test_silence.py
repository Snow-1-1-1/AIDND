import copy
import unittest
from unittest.mock import patch

from books import library
from engine import rules as r
from books.catalog import spell_details

ROOM = "石廊"


def priest():
    s=r.initial()
    r.apply(s,[{"op":"create","class":"牧师","race":"人类","name":"归声","background":"侍僧"}])
    for xp in (300,900):
        s["party"]["hero"]["xp"]=xp
        r.apply(s,[{"op":"level"}])
    r.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":["沉默术","疗伤术"]},
               {"op":"equip","main":"","off":""}])
    s["scene_location"]=ROOM
    s["scene_positions"]={ROOM:{"hero":0}}
    return s


def cast(s,**extra):
    return r.apply(s,[{"op":"cast","spell":"沉默术",**extra}])


class Silence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base=priest()
    def setUp(self):self.s=copy.deepcopy(self.base)
    def card(self,key="hero"):return r.actor(self.s,key)
    def names(self,key="hero"):return r.conditions.all_names(self.card(key))

    def test_sphere_range_clear_path_and_distinct_place(self):
        s=self.s
        for op in ({"point":[10,120,0]},{"point":121},{"point":float("nan")},{"clear_path":False},{"targets":["hero"]}):
            with self.assertRaises(ValueError):cast(s,**op)
            self.assertEqual(s,self.base)
        cast(s,point=[0,0,120])
        self.assertTrue(r.silence.contains(s,ROOM,[0,0,100]))
        self.assertFalse(r.silence.contains(s,ROOM,[1,0,100]))
        self.assertFalse(r.silence.contains(s,"门外",[0,0,120]))
        self.assertNotIn("耳聋",self.names())

    def test_concentration_overlap_fixed_points_and_other_deafness(self):
        s=self.s
        other=copy.deepcopy(self.card())
        other.update(id="other-caster",name="同伴")
        s["party"]["companion"]=other
        s["scene_positions"][ROOM]["companion"]=30
        self.card()["conditions"].append("耳聋")
        cast(s,point=0)
        cast(s,actor="companion",point=5)
        r.apply(s,[{"op":"end_concentration"}])
        self.assertEqual([a["owner"] for a in r.silence.active(s)],["companion"])
        self.assertIn("沉默",self.names())
        r.apply(s,[{"op":"silence_walk","feet":30}])
        self.assertNotIn("沉默",self.names())
        self.assertIn("耳聋",self.names())
        self.assertEqual(next(r.silence.active(s))["point"],[5,0,0])
        r.clock(s,10)
        self.assertFalse(list(r.silence.active(s)))
        self.assertIn("耳聋",self.names())

    def test_partial_creature_and_located_objects(self):
        s=self.s
        r.apply(s,[{"op":"spawn","monster":"狼","id":"w"}])
        s["scene_positions"][ROOM]["w"]=20
        cast(s)
        self.assertIn("沉默",self.names("w"))
        self.assertNotIn("耳聋",self.names("w"))
        before=self.card("w")["hp"]
        r.harm(s,"w",2,[],damage_type="雷鸣")
        self.assertEqual(self.card("w")["hp"],before-2)
        self.assertTrue(r.silence.object_protected(s,{"place":ROOM,"point":15,"extent":10}))
        self.assertFalse(r.silence.object_protected(s,{"place":ROOM,"point":16,"extent":10}))
        self.assertFalse(r.silence.object_protected(s,{"place":ROOM,"point":0}))
        s["ground_items"]=[{"item":"铜铃","location":ROOM,"position":10,"extent":1,"quantity":1}]
        self.assertEqual(r.silence.covered_objects(s,ROOM),["铜铃"])
        before=self.card()["hp"]
        r.harm(s,"hero",6,[],damage_type="雷鸣",bypass_resistance=True)
        self.assertEqual(self.card()["hp"],before)

    def test_source_listener_and_mixed_senses(self):
        s=self.s
        r.apply(s,[{"op":"spawn","monster":"狼","id":"w"}])
        s["scene_positions"][ROOM]["w"]=30
        cast(s)
        for a,b in (("hero","w"),("w","hero")):
            self.assertFalse(r.silence.sound_reaches(s,a,b))
            r.apply(s,[{"op":"check","actor":b,"target":a,"sense":"hearing","ability":"wis","dc":10}])
            self.assertEqual(s["rolls"][-1]["faces"],[])
        r.apply(s,[{"op":"check","actor":"hero","target":"w","sense":"sight","ability":"wis","dc":10}])
        self.assertTrue(s["rolls"][-1]["faces"])
        row={"place":ROOM,"point":0,"form":"object","senses":{"sound":"钟鸣"}}
        self.assertEqual(r.images.sense(s,"w",row,{"visible":True,"audible":True}),(True,False))

    def test_hearing_located_sound_at_sphere_edge(self):
        cast(self.s,point=[0,0,50])
        for point,blocked in (([0,0,30],True),([0,0,29],False),(0,False)):
            with self.subTest(point=point):
                r.apply(self.s,[{"op":"check","sense":"hearing","point":point,"ability":"wis","dc":10}])
                self.assertEqual(self.s["rolls"][-1]["faces"]==[],blocked)
        r.apply(self.s,[{"op":"spawn","monster":"狼","id":"w"}])
        self.s["scene_positions"][ROOM]["w"]=[0,0,50]
        r.apply(self.s,[{"op":"check","target":"w","point":0,"sense":"hearing","ability":"wis","dc":10}])
        self.assertEqual(self.s["rolls"][-1]["faces"],[])

    def test_verbal_atomicity_nonverbal_and_subtle_spell(self):
        s=self.s
        cast(s)
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"言语"):r.apply(s,[{"op":"cast","spell":"疗伤术","target":"hero"}])
        self.assertEqual(s,before)
        r.check_spell_components(self.card(),"牧师",spell_details()["次级幻影"],None)
        with self.assertRaisesRegex(ValueError,"尚未习得"):
            r.apply(s,[{"op":"cast","spell":"疗伤术","target":"hero","metamagic":"精妙法术"}])
        self.assertEqual(s,before)
        self.card().setdefault("choices",{})["超魔法"]=["精妙法术"]
        self.card()["resources"]["术法点"]={"remaining":1,"max":3}
        r.apply(s,[{"op":"cast","spell":"疗伤术","target":"hero","metamagic":"精妙法术"}],user_request="用精妙法术对自己施展疗伤术")
        self.assertEqual(self.card()["resources"]["术法点"]["remaining"],0)

    def test_ritual_casting_time_and_interrupted_initiative(self):
        s=self.s;before=s["minutes"];slots=list(self.card()["slots"])
        cast(s,ritual=True)
        self.assertAlmostEqual(s["minutes"]-before,10.1)
        self.assertEqual(self.card()["slots"],slots)
        r.apply(s,[{"op":"end_concentration"},{"op":"spawn","id":"w","monster":"狼"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","w"],"positions":{"hero":0,"w":40}}])
        cast(s,ritual=True)
        self.assertFalse(list(r.silence.active(s)))
        self.assertEqual(self.card()["long_cast"]["required"],101)
        r.effects.stop_concentration(s,"hero",[])
        self.assertNotIn("long_cast",self.card())
        self.assertFalse(list(r.silence.active(s)))

    def test_complete_full_initiative_ritual_only_after_the_last_round(self):
        s=self.s
        r.apply(s,[{"op":"spawn","id":"w","monster":"狼"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","w"],"positions":{"hero":0,"w":40}}])
        before=s["minutes"];slots=list(self.card()["slots"])
        cast(s,ritual=True)
        for i in range(100):
            r.next_turn(s,[]);r.next_turn(s,[])
            r.long_cast.advance(s,"hero",[])
        self.assertFalse(list(r.silence.active(s)))
        r.next_turn(s,[]);r.next_turn(s,[])
        self.assertIn("耳聋",self.names())
        self.assertNotIn("long_cast",self.card())
        self.assertEqual(self.card()["slots"],slots)
        self.assertAlmostEqual(s["minutes"]-before,10.1)

    def test_move_outside_combat_transition_preserves_exact_position(self):
        s=self.s
        del s["scene_positions"]
        r.apply(s,[{"op":"spawn","id":"w","monster":"狼"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","w"],"positions":{"hero":5,"w":50}}])
        cast(s)
        r.apply(s,[{"op":"move","feet":30},{"op":"end_combat"}])
        self.assertEqual(r.silence.location(s,"hero"),(ROOM,35))
        self.assertEqual(next(r.silence.active(s))["point"],[5,0,0])
        self.assertNotIn("耳聋",self.names())

    def test_native_book_and_same_source_replay(self):
        from dm import spell_case
        self.assertTrue(spell_case.has_resolver("沉默术"))
        hit=library.read(r.silence.REF)
        self.assertIn("无法产生任何声音",hit["text"])
        with self.assertRaisesRegex(ValueError,"实际施法"):
            r.apply(self.s,[{"op":"effect","target":"hero","name":"耳聋","source":r.silence.REF}],[hit])

    def test_private_contact_survives_an_inaccessible_sound(self):
        from dm import party_witnesses
        cast(self.s)
        scene={"location":ROOM,"memories":[],"observations":"你的指尖感到坚硬的石面。你听见远处传来脚步。"}
        receipt=party_witnesses.settle(self.s,{},scene,"我用手指触摸地板，听听有无声音。")
        self.assertIn("hero",receipt["witnessed_for"])
        self.assertIn("坚硬",scene["observations"])
        self.assertNotIn("脚步",str(scene))

    def test_shatter_shares_roll_and_respects_cover_of_mundane_objects(self):
        from tools.audit_spell_capabilities import fresh,level
        s=fresh("吟游诗人")
        level(s);level(s,{"spells":["粉碎音波"]})
        r.apply(s,[{"op":"equip","main":"","off":""}])
        s["scene_location"]=ROOM
        s["scene_positions"]={ROOM:{"hero":0,"companion":55}}
        other=copy.deepcopy(self.card())
        other.update(id="second-priest",name="同伴")
        s["party"]["companion"]=other
        cast(s,actor="companion",point=50)
        s["ground_items"]=[{"item":"火把","quantity":1,"position":58,"extent":2,"hp":6,"location":ROOM},
                           {"item":"灯笼","quantity":1,"position":70,"extent":2,"hp":6,"magical":False,"location":ROOM},
                           {"item":"圣物","quantity":1,"position":68,"extent":1,"hp":6,"magical":True,"location":ROOM}]
        prior=copy.deepcopy(s)
        with self.assertRaises(ValueError):
            r.apply(s,[{"op":"cast","spell":"粉碎音波","point":61}])
        self.assertEqual(s,prior)
        with patch("engine.checks.dice",return_value=3):
            out=r.apply(s,[{"op":"cast","spell":"粉碎音波","point":60}])
        self.assertEqual([r["hp"] for r in s["ground_items"]],[6,0,6])
        self.assertEqual(s["ground_items"][1]["thunder_damage_taken"],9)
        self.assertEqual(s["party"]["companion"]["hp"],other["hp"])
        self.assertTrue(any("火把" in a and "免疫" in a for a in out))
