from copy import deepcopy
import unittest
from unittest.mock import patch

from adventures.lost_mine import adventure_opening as opening
from adventures.lost_mine import adventure_road as road
from dm import campaign
from dm import director
from books import library
from engine import rules


ORIGINAL="我握住这辆受托货车的缰绳，亲自驾车，按约定的路线往凡达林出发。到第一个需要我作决定的地方停下来。"
FREE="我抖抖袖口的石粉，把受托的货车赶向凡达林；让车轮慢慢唱自己的曲子，等真要我拿主意时再喊我。"


class CommissionDepartureTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial();self.w=director.fresh_world()
        rules.apply(self.s,[{"op":"create","class":"德鲁伊","name":"白荻","background":"智者","race":"人类"}])
        ck=opening.checkpoint("按战役书的开场，听听委托，我暂不出发。",self.s,self.w)
        director.remember(self.w,ck["plan"]["road_scene"],0,"actual-job")
        self.s["scene_location"]=self.w["location"]
        self.s["minutes"]=self.w["elapsed"]=35
        self.w["route"]="支线"
        self.op={"op":"travel","actor":"hero","destination":"凡达林","transport":"货车","hours":8,"pace":"正常","road":True}

    def test_witnessed_handover_and_destination_reach_the_module_decision(self):
        for q in (ORIGINAL,"我接过那辆牛车的缰绳，自己驾车，依照先前约好的路线往凡达林出发。到下一处需要我选择的地方就停下。"):
            with self.subTest(q=q):
                s=deepcopy(self.s)
                self.assertEqual(road.local_intent(q,s,self.w),"resume")
                ck=road.checkpoint("resume",s,self.w)
                leg=s["travel"]["hero_last"]
                self.assertEqual((leg["location"],leg["distance_miles"],s["minutes"]),(road.SITE,60,3155))
                self.assertEqual(ck["plan"]["road_scene"]["storyline"]["id"],road.sources()[1]["id"])
                self.assertEqual(s["party"]["hero"]["inventory"],self.s["party"]["hero"]["inventory"])
                self.assertEqual(s["party"]["hero"]["xp"],0)
                self.assertNotIn("地精",ck["plan"]["road_scene"]["observations"])

    def test_freely_worded_departure_uses_actual_travel_operation_and_module(self):
        self.assertIsNone(road.local_intent(FREE,self.s,self.w))
        self.assertTrue(road.preparing_commission(self.s,self.w,FREE))
        ctx=director.context(FREE,[],self.s,self.w,[],"")
        ctx["玩家选择的路线"]="支线"
        with patch("dm.planning.plan_ops",return_value={"ops":[self.op]}):
            plan,after,_,_=campaign.apply_plan(ctx,self.s,[],world=self.w)
        self.assertEqual(after["road_journey"]["driver"],self.s["party"]["hero"]["id"])
        self.assertEqual(plan["road_scene"]["location"],road.SITE)
        self.assertEqual(after["road_journey"]["origin"],opening.PLACE)
        self.assertEqual(after["road_journey"]["source"],road.sources()[0]["id"])

    def test_looking_walking_another_cart_and_custom_destinations_stay_free(self):
        cases=["我只握着受托货车的缰绳留在原地，看看拉车的牛，想象自己到了凡达林。",
               "我徒步去凡达林，货车仍旧留在原地。","我绕着货车四处闲逛，暂时不打算驾车去凡达林。",
               "我驾车去凡达林，不过先去找一位采药人。","我把另一辆货车赶向凡达林，到下一处需要我选择的地方停下。",
               "我驾车去凡达林，想另选一条路线，到第一个需要我决定的地方停下。","我在考虑以后再驾车往凡达林出发。",
               "我问这辆货车去凡达林该走哪里？","我暂时不想握住受托货车的缰绳前往凡达林。"]
        for q in cases:
            with self.subTest(q=q):
                self.assertIsNone(road.local_intent(q,self.s,self.w))
                self.assertFalse(road.preparing_commission(self.s,self.w,q))
        for op in ({**self.op,"transport":"步行"}, {**self.op,"destination":"另一座城"},
                   {**self.op,"road":False},{**self.op,"party":["companion"]},{"op":"move","feet":30}):
            ctx={"输入":FREE}
            self.assertFalse(road.planned_departure(self.s,[op],ctx))
            self.assertNotIn("本段受托货车行程",ctx)

    def test_departure_from_shop_identifies_handover_without_starting_trip(self):
        here="无冬城 · 铜齿轮钟表铺"
        self.w["location"]=self.s["scene_location"]=here
        text="我接下原来的委托，驾着货车从无冬城出发，沿大公路南行再转上三猪小径，目的地是凡达林。我按正常步调安排四天赶路，路上若有需要决定的事情就停下。"
        refs=[library.read(ref) for ref in (rules.rules_travel.PACE,rules.rules_travel.MARCH)]
        ctx=director.context(text,[],self.s,self.w,refs,"")
        before=deepcopy(self.s)
        with patch("dm.planning.plan_ops",return_value={"ops":[self.op]}):
            plan,after,_,_=campaign.apply_plan(ctx,self.s,refs,world=self.w)
        self.assertIn(here,plan["unrolled"])
        self.assertIn(opening.PLACE,plan["unrolled"])
        self.assertEqual(after,before)

    def test_using_canonical_road_respects_requested_time_and_partial_progress(self):
        for cap in ("只走一小时","先走三里"):
            s=deepcopy(self.s)
            text="我把受托的货车赶向凡达林，"+cap+"就停下来，再作决定。"
            ctx=director.context(text,[],s,self.w,[],"");ctx["玩家选择的路线"]="支线"
            self.assertTrue(road.preparing_commission(s,self.w,text))
            op={**self.op,"hours":1}
            self.assertFalse(road.planned_departure(s,[op],ctx))
            travel_ctx=rules.rules_travel.context(ctx)
            self.assertEqual(travel_ctx["road_route"],"主线")
            rules.apply(s,[op],[library.read(rules.rules_travel.PACE),library.read(rules.rules_travel.MARCH)],travel_context=travel_ctx)
            self.assertEqual(s["road_journey"]["miles"],3)
            self.assertFalse(road.record(s))
            scene=road.waypoint_scene(s,{"权威角色与战局":self.s})
            self.assertEqual(scene["storyline"]["route"],"主线")
            self.assertIn("大公路",scene["observations"])
            self.assertNotIn("倒木",scene["observations"])

    def test_no_spoofed_handover_wrong_site_and_no_second_departure(self):
        for w in ({**self.w,"location":"无冬城 · 旅店"},{**self.w,"memories":[]},{**self.w,"story":[]}):
            self.assertFalse(road.preparing_commission(self.s,w,FREE))
        s=deepcopy(self.s);s["road_journey"]={"miles":24,"at":opening.PLACE}
        self.assertFalse(road.preparing_commission(s,self.w,FREE))
        s=deepcopy(self.s);s["adventure_sites"]={"barthen-consignment":{"custody":"stolen","location":"","cargo":"missing"}}
        self.assertFalse(road.preparing_commission(s,self.w,FREE))

    def test_nearby_decision_preempts_jump_past_food_or_marching_order(self):
        for reason in ("nutrition","order"):
            s=deepcopy(self.s)
            if reason=="nutrition":
                s["minutes"]=1400
                s["party"]["hero"]["nutrition"]={"start":0,"next":0,"days":{},"active":True,"hunger":0,"locked":0}
            else:
                rules.apply(s,[{"op":"create","actor":"companion","class":"战士","name":"云","race":"人类","background":"士兵"}])
            self.assertEqual(road.local_intent(ORIGINAL,s,self.w),"resume")
            before=s["minutes"]
            result=road.checkpoint("resume",s,self.w)["plan"]["road_scene"]
            self.assertEqual(result["location"],opening.PLACE)
            self.assertEqual(s["minutes"],before)
            self.assertNotIn("road_journey",s)
