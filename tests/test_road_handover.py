import copy
import unittest

from adventures.lost_mine import adventure_opening as opening
from adventures.lost_mine import adventure_road as road
from dm import director
from engine import rules
from engine import rules_travel as travel


DRIVE="我接回刚铎的护送委托，坐上原先那辆货车握住缰绳，驾车沿大公路向南，再沿三猪小径奔凡达林。平静无事的路程可以略过，遇到需要我作决定的情况就停下。"
OTHER="我护送另一辆商贩的货车去凡达林，快进平静的旅程。"
ASK="我打听刚铎的货车是否出发去凡达林，护送报酬怎样计算，快进平静的旅程。"


class RoadHandoverTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial();self.w=director.fresh_world()
        rules.apply(self.s,[{"op":"create","class":"战士","race":"人类","background":"士兵","name":"潮汐"}])
        ck=opening.checkpoint("按战役书的开场，听听委托，我暂不出发。",self.s,self.w)
        director.remember(self.w,ck["plan"]["road_scene"],0,"actual-offer")
        self.s["scene_location"]=self.w["location"];self.hero=self.s["party"]["hero"]

    def test_source_character_and_same_real_handover_event(self):
        self.assertEqual(road._departure(self.w)["location"],opening.PLACE)
        self.assertTrue(road.entrusted_wagon("货车",DRIVE,self.s,self.w))
        for variant in ("other_epoch","other_action","no_memory","another_cart","other_place"):
            with self.subTest(variant=variant):
                w=copy.deepcopy(self.w)
                if variant=="other_epoch":w["epoch"]+=1
                elif variant=="other_action":w["memories"][1]["action"]="different visit"
                elif variant=="no_memory":w["memories"]=[]
                elif variant=="another_cart":w["memories"][0]["text"]="面前是别人的货车。"
                else:w["story"][0]["location"]="无冬城 · 货车旁边的商行"
                self.assertIsNone(road._departure(w))
                self.assertFalse(road.entrusted_wagon("货车",DRIVE,self.s,w))

    def test_legacy_depot_handover_requires_current_hero_witness_after_replacement(self):
        for ending in ("。","，尚未出城，也没有预领报酬。"):
            cause="刚铎把货车交给石榴。石榴已当面接受"+ending
            row={"id":"campaign:L122","location":"无冬城货栈","cause":cause}
            memory={"topic":"已接受的护送委托","source":"在凡达林见我","visible":True,"epoch":0,"text":cause}
            world={"story":[row],"memories":[memory],"epoch":0}
            with self.subTest(ending=ending):
                self.assertTrue(road.wagon_offered(world))
                world["epoch"]=1
                self.assertFalse(road.wagon_offered(world))
                memory["epoch"]=1
                memory["visible"]=False
                self.assertFalse(road.wagon_offered(world))
                memory["visible"]=True
                self.assertTrue(road.wagon_offered(world))

    def test_driving_synonyms_share_pacing_and_nonarrival_references_do_not_stop_departure(self):
        for text in [DRIVE,"我亲自执缰，驾车沿大路南下，转上三猪小径驶向凡达林，遇到需要我决定的情况就停车。",
                     "我接下委托，护送货车前往凡达林。赶路无事的几天直接略过，遇到需要我决定的事情就停下。"]:
            with self.subTest(text=text):
                self.assertEqual(road.local_intent(text,self.s,self.w),"resume")
        self.w["story"].append({"id":road.sources()[1]["id"],"cause":"在原车旁打听如何走到弯道。","location":opening.PLACE})
        self.assertEqual(road.local_intent(DRIVE,self.s,self.w),"resume")
        e=road.checkpoint("resume",self.s,self.w)
        self.assertEqual(self.s["road_journey"]["origin"],opening.PLACE)
        self.assertEqual(self.s["road_journey"]["at"],road.SITE)
        self.assertEqual(self.s["road_journey"]["miles"],60)
        self.assertEqual({q["id"] for q in e["plan"]["verified"]},{travel.PACE,travel.MARCH})
        self.assertFalse(road.local_intent(DRIVE,self.s,self.w))

    def test_other_vehicles_unaccepted_offer_questions_do_not_depart_or_grant_goods(self):
        for place in (opening.PLACE,"无冬城"):
            w=copy.deepcopy(self.w);w["location"]=self.s["scene_location"]=place;w["story"][0]["location"]=place
            for text in (OTHER,ASK):
                self.assertIsNone(road.local_intent(text,self.s,w))
                self.assertFalse(road.entrusted_wagon("货车",text,self.s,w))
        w={"story":[{"id":"campaign:L122","location":"无冬城","cause":"店主想招募护送者，但还没答应委托。"}],"location":"无冬城"}
        self.assertIsNone(road.local_intent(DRIVE,self.s,w))
        self.assertFalse(road.entrusted_wagon("货车","我驾车去凡达林",self.s,w))
        self.assertFalse(road.wagon_offered(w))

    def test_known_departed_legacy_wagon_not_recreated_after_return(self):
        for row in ({"id":road.sources()[1]["id"],"location":road.SITE,"cause":"你当时已驾车行至弯道，看见两匹死马，把车停在原地。"},
                    {"id":"campaign:L649","location":"凡达林 · 巴森补给店","cause":"巴森收下刚铎的车和矿用补给，已付每人十金币。"}):
            w=copy.deepcopy(self.w);w["story"].append(row)
            self.assertFalse(road.wagon_offered(w))
            self.assertIsNone(road.local_intent(DRIVE,self.s,w))
            self.assertFalse(road.entrusted_wagon("货车",DRIVE,self.s,w))

    def test_pending_other_actions_supplies_and_patient_party(self):
        for words in (DRIVE+"我还想先去药铺。","如果铺主同意，我才"+DRIVE,"先不出发。"+DRIVE,
                      "我去找灯婆，然后"+DRIVE,DRIVE+"我先不回主线。"):
            self.assertIsNone(road.local_intent(words,self.s,self.w))
        for variant in ("order","water"):
            s=copy.deepcopy(self.s);w=copy.deepcopy(self.w)
            if variant=="order":rules.apply(s,[{"op":"create","actor":"companion","class":"战士","race":"人类","background":"士兵","name":"篙"}])
            else:
                s["minutes"]=w["elapsed"]=1400
                s["party"]["hero"]["nutrition"]={"start":0,"next":0,"days":{},"active":True,"hunger":0,"locked":0}
            inv=s["party"]["hero"]["inventory"].copy()
            r=road.checkpoint(road.local_intent(DRIVE,s,w),s,w)
            self.assertEqual(r["plan"]["road_scene"]["location"],opening.PLACE)
            self.assertFalse(s.get("road_journey"));self.assertEqual(s["party"]["hero"]["inventory"],inv)

    def test_free_planner_has_travel_sources_and_precise_origin(self):
        for text in (DRIVE,"我沿林边驾车前往凡达林，在路旁寻找野营处。"):
            self.assertTrue(travel.relevant(text))
            self.assertTrue({travel.PACE,travel.MARCH}<={h["id"] for h in travel.references(text,self.s)})
        ctx=director.context("我问刚铎的货车该怎么走。",[],self.s,self.w,[],"")
        self.assertEqual(ctx["已见证的原货车出发地"],opening.PLACE)
        draft={"location":opening.PLACE,"storyline":{"route":"主线","id":road.sources()[1]["id"],"cause":"听说过这条路"}}
        road.track_scene(self.s,ctx,{"ops":[]},draft)
        self.assertEqual(draft["storyline"],{"route":"主线"})
        self.assertFalse(self.s.get("road_journey"))
