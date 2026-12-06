import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from adventures.lost_mine import adventure_delivery as delivery
from adventures.lost_mine import adventure_opening as opening
from adventures.lost_mine import adventure_road as road
from dm import campaign
from dm import director
from books import library
from engine import rules
from engine import rules_travel as travel
from adventures.lost_mine import wagon_observation


DRIVE="现在我决定继续刚铎的护送委托。坐上原先那辆货车，握住缰绳，驾车沿大公路向南，再转三猪小径去凡达林。平静的路程可以略过，遇到需要我决定的情况就停下。"
INSPECT="我向奥仑道谢，和他道别，步行沿来时的小巷返回无冬城先前停货车的地方，继续刚铎交给我的护送委托。我先到车旁，看看两头牛、缰绳和车是否还在；是否出发由我接下来决定。"


class EntrustedJourneyTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial();self.w=director.fresh_world()
        rules.apply(self.s,[{"op":"create","class":"战士","race":"人类","background":"士兵","name":"苇墨"}])
        initial=opening.checkpoint("按战役书的开场，听听委托，我暂不出发。",self.s,self.w)
        director.remember(self.w,initial["plan"]["road_scene"],0,"original-wagon")
        self.s["scene_location"]=self.w["location"]
        self.refs=[library.read(src) for src in (travel.PACE,travel.MARCH)]

    def ctx(self,text):
        return {"origin":self.s.get("travel",{}).get("hero_last",{}).get("location",opening.PLACE),
                "road_origin":opening.PLACE,"road_hook":True,"road_route":"主线","request":text}

    def leg(self,text,**fields):
        rules.apply(self.s,[{"op":"travel","destination":"凡达林","road":True,"pace":"正常",**fields}],
                    self.refs,travel_context=self.ctx(text))
        return self.s["travel"]["hero_last"]

    def test_full_original_chat_uses_actual_wagon_and_preserves_side_memory(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"save.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError("确定路程不调用模型")):
            campaign.init()
            witness="我们约好下次进店时再对暗号。"
            director.remember(self.w,{"observations":witness,"location":"无冬城 · 灯铺","storyline":{"route":"支线"},
                              "memories":[{"kind":"event","topic":"灯铺约定","text":witness,"witness":witness,"source":"现场","audience":"hero"}]},5,"at-shop")
            director.remember(self.w,{"observations":"你沿原路回到车旁。","location":opening.PLACE,"memories":[]},3,"return")
            self.s["minutes"]=self.w["elapsed"]
            with campaign.connection() as db:db.execute("update game set state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            got=campaign.run("depart",DRIVE)
            self.assertEqual(got,campaign.run("depart",DRIVE))
            with campaign.connection() as db:
                state,world=map(json.loads,db.execute("select state,world from game").fetchone())
                self.assertEqual(db.execute("select count(*) from api_calls").fetchone()[0],0)
            self.assertIn("两天",got["messages"][-1]["text"]);self.assertEqual(got["minutes"]-self.s["minutes"],3120)
            self.assertEqual(world["location"],road.SITE);self.assertTrue(any(m["text"]==witness for m in world["memories"]))
            self.assertEqual(state["travel"]["hero_last"]["transport"],"货车");self.assertEqual(state["road_journey"]["miles"],60)
            self.assertTrue(delivery.wagon_here(state,road.SITE));self.assertEqual(delivery.ledger(state)["paid"],{})
            self.assertEqual(state["combat"].get("active",False),False)

    def test_concrete_drive_synonyms_keep_unresolved_choices_for_the_dm(self):
        for text in (DRIVE,DRIVE.replace("现在我决定","我现在要").replace("再转","然后拐入"),
                     DRIVE.replace("再转","随后向东转入").split("，遇到")[0]+"。"):
            self.assertEqual(road.local_intent(text,self.s,self.w),"resume",text)
        for text in ("我坐上货车，还不出发。","如果我驾车去凡达林会怎样？",
                     DRIVE.replace("原先那辆","另一个商人的"),DRIVE.replace("平静的路程","先在出城时打探旧事。平静的路程"),
                     DRIVE.replace("遇到需要我决定的情况就停下","先只走一小时"),DRIVE.replace("沿大公路向南","绕开大公路抄近路"),
                     DRIVE.replace("大公路向南","大公路向东"),DRIVE.replace("沿大公路向南，再转三猪小径","先走三猪小径，再转大公路")):
            self.assertIsNone(road.local_intent(text,self.s,self.w),text)

    def test_fallback_without_transport_or_with_fictitious_total_rolls_back(self):
        start=copy.deepcopy(self.s)
        for vehicle in (None,"步行","马车"):
            with self.subTest(vehicle=vehicle),self.assertRaisesRegex(ValueError,"transport"):
                self.leg("我握住缰绳，驾车前往凡达林，只走一小时。",hours=1,transport=vehicle)
            self.assertEqual(self.s,start)
        q="从无冬城·货车旁到凡达林全程二十四英里。"
        with self.assertRaisesRegex(ValueError,"模组的原护送路线"):
            rules.apply(self.s,[dict(op="travel",road=True,transport="货车",destination="凡达林",days=1,
                route_miles=24,route_quote=q)],self.refs,travel_context={**self.ctx(DRIVE),"routes":[{"title":opening.PLACE,"text":q}]})
        self.assertEqual(self.s,start)

    def test_old_commission_does_not_move_vehicle_or_grant_another_wagon(self):
        for origin,text in (("荒野小屋","我驾货车上路"),(opening.PLACE,"我驾驶另一辆商人的货车去凡达林。")):
            with self.assertRaisesRegex(ValueError,"实际可用"):
                rules.apply(self.s,[dict(op="travel",transport="货车",destination="凡达林",hours=1)],self.refs,
                            travel_context={**self.ctx(text),"origin":origin})
        context={"当前地点":opening.PLACE,"输入":DRIVE,"玩家选择的路线":"沿用","主线与人物":{"当前路线":"支线","最近主线锚点":[]},
                 "已见证的原货车出发地":opening.PLACE,"受托货车仍可用":True}
        inferred=road.travel_context(context)
        self.assertTrue(inferred["road_hook"]);self.assertEqual(inferred["road_route"],"主线")
        self.assertEqual(road.travel_context({**context,"玩家选择的路线":"支线"})["road_route"],"支线")

    def test_partial_legs_keep_driver_custody_clock_and_actual_road(self):
        leg=self.leg("我握住缰绳，驾着货车走一天",transport="货车",days=1)
        self.assertEqual((leg["route_miles"],leg["road_section"],leg["transport"]),(24,"大公路","货车"))
        self.assertEqual(self.s["road_journey"]["driver"],self.s["party"]["hero"]["id"])
        self.assertTrue(delivery.wagon_here(self.s,leg["location"]));self.assertNotIn("barthen_road",self.s)
        self.s=json.loads(json.dumps(self.s));rules.clock(self.s,960)
        leg=self.leg("继续驾车一天",transport="货车",days=1)
        self.assertEqual((leg["route_miles"],leg["road_section"]),(48,"三猪小径"));self.assertFalse(road.record(self.s))
        rules.clock(self.s,960);leg=self.leg("沿小径继续驾车",transport="货车",days=1)
        self.assertEqual((leg["route_miles"],leg["location"]),(60,road.SITE));self.assertTrue(delivery.wagon_here(self.s,road.SITE))
        self.assertEqual(self.s["barthen_road"]["left"],12);self.assertEqual(self.s["minutes"],3120)

    def test_first_day_blocks_false_turnoff_in_narration_memory_and_story(self):
        self.leg("驾车南下，只走一天",transport="货车",days=1)
        ctx={"权威角色与战局":{}}
        for draft in ({"observations":"大公路在一处岔口分出向东的小径。你赶车转入三猪小径。"},
                      {"observations":"你继续在大公路上。","memories":[{"topic":"已经转上三猪小径"}]},
                      {"observations":"你停车休息。","storyline":{"cause":"距离凡达林只剩半日。"}}):
            with self.assertRaisesRegex(ValueError,"大公路"):road.validate_journey(draft,ctx,self.s)
        for text in ("你仍在大公路上，还没转进三猪小径。","再向南几日才转入三猪小径。",
                     "一块路牌指向三猪小径。","你在大公路边停下，准备明天继续赶车。"):
            road.validate_journey({"observations":text},ctx,self.s)

    def test_detour_preserves_actual_cargo_and_leaving_vehicle_parks_it(self):
        saved=copy.deepcopy(self.s)
        leg=self.leg("我驾车绕开大公路，先去近郊的磨坊。",transport="货车",hours=1)
        self.assertFalse(self.s.get("road_journey"));self.assertFalse(road.record(self.s))
        self.assertTrue(delivery.wagon_here(self.s,leg["location"]))
        self.s=saved
        self.leg("我把货车留在无冬城，独自徒步沿大公路去凡达林。",hours=1)
        shipment=delivery.ledger(self.s)
        self.assertEqual((shipment["custody"],shipment["location"]),("parked",opening.PLACE))
        self.assertFalse(self.s["road_journey"]["wagon"]);self.assertNotIn("driver",self.s["road_journey"])

    def test_actual_lamp_shop_inspection_blocks_player_reins_boarding_and_departure(self):
        self.w["location"]="无冬城 · 奥仑的旧灯铺"
        ctx=director.context(INSPECT,[],self.s,self.w,[],"")
        self.assertEqual(wagon_observation.permissions(ctx),set())
        for scene in ("巷口偶尔有人推着小车经过，没人靠近这辆车。你站在车旁，手里握着缰绳的一端。",
                      "你看向两头牛，坐上了原先的四轮货车。","你握紧缰绳，赶车驶出巷口。"):
            with self.subTest(scene=scene),self.assertRaisesRegex(ValueError,"玩家尚未选择"):
                director._validate_scene({"location":opening.PLACE,"observations":scene,"memories":[]},ctx,self.s)
        for field in ("topic","text"):
            draft={"observations":"两头牛站在原地。","memories":[{field:"你坐在车座上。"}]}
            with self.assertRaisesRegex(ValueError,"上车"):wagon_observation.validate(draft,ctx)

    def test_inspection_differentiates_driver_ox_tack_and_personal_choices(self):
        ctx={"当前地点":opening.PLACE,"已见证的原货车出发地":opening.PLACE,"受托货车仍可用":True,"输入":INSPECT}
        for line in ("你站在车旁，两头牛的缰绳拴在车辕上。","你看到车把式手里握着缰绳。",
                     "车夫经过你的身边，他握着自己的缰绳。","你没有握住缰绳，也没有上车。",
                     "你站在车旁，可以握住缰绳，也可以继续查看。","你想起刚铎提醒你出发之前看看车轮。"):
            wagon_observation.validate({"observations":line},ctx)
        local={**ctx,"输入":"我先查看货车，再坐上车，握住缰绳；这次只坐在车上观察，不出发。"}
        self.assertEqual(wagon_observation.permissions(local),{"握缰","上车"})
        wagon_observation.validate({"observations":"你坐上货车，手里握着缰绳。"},local)
        with self.assertRaisesRegex(ValueError,"驾驶"):wagon_observation.validate({"observations":"你赶车出城。"},local)
        self.assertIsNone(wagon_observation.permissions({**ctx,"受托货车仍可用":False}))
        self.assertIsNone(wagon_observation.permissions({**ctx,"输入":"我看看另一辆货车。"}))
        self.assertIsNone(wagon_observation.permissions({**ctx,"输入":DRIVE}))

