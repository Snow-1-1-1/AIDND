from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from dm import director
from books import library
from engine import rules
from engine import rules_travel as travel


class TrailTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        rules.apply(self.s,[{"op":"create","class":"战士","race":"人类","name":"砾","background":"士兵"}])
        self.refs=[library.read(s) for s in (travel.PACE,travel.MARCH,travel.DIFFICULT,travel.NAV,travel.TERRAIN,travel.TRACK,travel.RANGER)]
        self.ctx={"origin":"灰塔","routes":[]}

    def go(self,**op):
        out=rules.apply(self.s,[{"op":"travel",**op}],self.refs,travel_context=self.ctx)
        latest=self.s["travel"]["last"]
        if "hero" in latest["party"]:self.ctx["origin"]=latest["location"]
        return out,latest

    def test_table_units_terrain_and_recorded_route_only(self):
        for unit,value,pace,expected in (("minutes",3,"快速",1200/5280),("hours",2,"快速",8),("days",1,"快速",30),
                                          ("days",1,"慢速",18),("hours",2,"慢速",4),("days",1,"正常",24)):
            with self.subTest(unit=unit,pace=pace):
                self.setUp()
                inventory=deepcopy(self.s["party"]["hero"]["inventory"])
                _,leg=self.go(**{unit:value,"pace":pace,"difficult":True,"destination":"古桥"})
                self.assertAlmostEqual(leg["distance_miles"],expected/2)
                self.assertFalse(leg["arrived"]);self.assertNotEqual(leg["location"],"古桥")
                self.assertEqual(inventory,self.s["party"]["hero"]["inventory"])
        self.setUp()
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):self.go(hours=2,destination="古桥",route_miles=6,route_quote="我说古桥肯定只有六里")
        self.assertEqual(before,self.s)
        self.ctx["routes"]=[{"id":"scene","title":"","text":"灰塔沿大道到古桥共六里。"}]
        _,leg=self.go(hours=1,destination="古桥",route_miles=6,route_quote="灰塔沿大道到古桥共六里。")
        self.assertEqual(leg["route_miles"],3)
        _,leg=self.go(hours=5)
        self.assertEqual((leg["route_miles"],leg["elapsed"],leg["location"],self.s["minutes"]),(6,60,"古桥",120))

    def test_cumulative_march_no_free_roll_and_exhaustion_stops(self):
        rules.apply(self.s,[{"op":"create","actor":"companion","name":"雨","race":"人类","class":"法师","background":"士兵"}])
        self.go(hours=7.5)
        _,leg=self.go(hours=2)
        self.assertEqual(leg["elapsed"],30)
        self.assertFalse(self.s["rolls"])
        with patch("engine.checks.dice",return_value=1):
            _,leg=self.go(minutes=30,push_on=True)
            self.assertEqual(leg["distance_miles"],1.5)
            self.assertFalse(self.s["rolls"])
            self.go(minutes=30,push_on=True)
            self.assertEqual([r["dc"] for r in self.s["rolls"]],[11,11])
            self.go(hours=1,push_on=True)
            self.assertEqual([r["dc"] for r in self.s["rolls"]],[11,11,12,12])
            _,leg=self.go(hours=5,push_on=True)
        self.assertEqual([r["dc"] for r in self.s["rolls"]],[11,11,12,12,13,13,14,14,15,15])
        self.assertEqual(leg["elapsed"],180)
        self.assertEqual(leg["distance_miles"],4.5)
        self.assertEqual(self.s["minutes"],780)
        for c in self.s["party"].values():self.assertEqual(rules.conditions.fatigue(c),5)

    def test_eight_hour_wagon_stop_and_road_navigation_retry(self):
        from dm import action_plans, planning

        self.s["party"]["hero"]["inventory"]["货车"] = 1
        out, leg = self.go(hours=8, road=True, transport="货车")
        self.assertEqual((leg["distance_miles"], leg["elapsed"]), (24, 480))
        self.assertIn("已满八小时", leg["stopped"])
        scene = " ".join(out)
        self.assertIn(leg["stopped"], scene)
        world = {**director.fresh_world(), "location": leg["location"]}
        sources = [h for h in self.refs if h["id"] not in (travel.NAV, travel.TERRAIN)]
        ctx = director.context("继续走吧", [], self.s, world, sources, "")
        ctx["近期对话"] = [{"role": "assistant", "text": scene}]
        def plan(context, feedback):
            ids = {h["id"] for h in context["资料摘录"]}
            for ref in (travel.NAV, travel.TERRAIN):
                self.assertEqual(ref in ids, bool(feedback))
            return {"ops": [{"op": "travel", "transport": "货车", "road": True,
                             "navigate": "hero", "hours": 1, "push_on": True}],
                    "evidence": [{"id": travel.PACE, "quote": "正常 300 尺 3 里 24 里"}]}

        with patch.object(planning, "plan_ops", side_effect=plan) as planner, patch("engine.checks.dice", return_value=20):
            _, state, _, _ = action_plans.apply_plan(ctx, self.s, sources, world=world)
        self.assertEqual(planner.call_count, 2)
        self.assertTrue({travel.NAV, travel.TERRAIN} <= {h["id"] for h in sources})
        self.assertEqual(state["minutes"] - self.s["minutes"], 60)
        self.assertEqual(state["travel"]["last"]["distance_miles"], 3)
        self.assertEqual([r["dc"] for r in state["rolls"]], [11])

    def test_arrival_at_eight_hours_keeps_its_stop_reason(self):
        quote = "灰塔沿大道到古桥共二十四里。"
        self.ctx["routes"] = [{"id": "scene", "title": "", "text": quote}]
        _, leg = self.go(hours=8, destination="古桥", route_miles=24, route_quote=quote)
        self.assertEqual((leg["elapsed"], leg["stopped"]), (480, "抵达目的地"))

    def test_failed_navigation_and_bounded_recovery(self):
        with patch("engine.checks.dice",side_effect=[1,3]):
            _,leg=self.go(hours=1,destination="古桥",terrain="森林",navigate="hero")
        self.assertTrue(leg["lost"]);self.assertEqual(leg["route_miles"],0)
        with self.assertRaisesRegex(ValueError,"偏离"):self.go(hours=1,destination="南门")
        _,leg=self.go(mode="recover",hours=1)
        self.assertTrue(leg["lost"]);self.assertEqual(leg["elapsed"],60)
        _,leg=self.go(mode="recover",hours=8)
        self.assertFalse(leg["lost"]);self.assertEqual(leg["elapsed"],120)
        self.assertEqual(self.s["minutes"],240)
        self.assertEqual(leg["route_miles"],0)
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"地图"):self.go(hours=1,terrain="山地",navigate="hero",map_item="炫光地图")
        self.assertEqual(before,self.s)

    def test_player_decides_whether_to_march_after_eight_hours(self):
        self.ctx["request"]="普通赶路，到时候停一下。"
        _,leg=self.go(hours=10,push_on=True)
        self.assertEqual(leg["elapsed"],480)
        self.ctx["request"]="不要强行军。"
        _,leg=self.go(hours=1,push_on=True)
        self.assertEqual(leg["elapsed"],0)
        self.ctx["request"]="再坚持走一小时。"
        with patch("engine.checks.dice",return_value=20):
            _,leg=self.go(hours=1,push_on=True)
        self.assertEqual(leg["elapsed"],60)
        self.assertEqual(self.s["rolls"][-1]["dc"],11)
        self.assertTrue(travel.accepts_forced_march({"request":"我决定连续走十小时"}))
        self.assertTrue(travel.accepts_forced_march({"request":"继续。","last_scene":"已满八小时。要强行军还是扎营？"}))
        self.assertFalse(travel.accepts_forced_march({"request":"去古桥扎营。","last_scene":"已满八小时。要强行军还是扎营？"}))

    def test_favored_terrain_and_multiple_jobs(self):
        self.s=rules.initial()
        rules.apply(self.s,[{"op":"create","name":"松","class":"游侠","race":"人类","background":"士兵","choices":{"偏好地形":["森林"]}}])
        with patch("engine.checks.dice",side_effect=AssertionError("favored forest should not roll navigation")):
            _,leg=self.go(hours=2,terrain="丛林",pace="正常",difficult=True,navigate="hero",stealth=True)
        self.assertEqual(leg["distance_miles"],6)
        route=next(iter(self.s["travel"]["routes"].values()))
        self.assertEqual(route["watchers"],{"hero":0})
        with self.assertRaisesRegex(ValueError,"同时负责"):self.go(hours=1,navigate="hero",tracking={"surface":"草地"})
        with self.assertRaisesRegex(ValueError,"隐匿"):self.go(hours=1,terrain="丘陵",stealth=True)

    def test_tracking_failures_retry_cost_and_source_modifiers(self):
        with patch("engine.checks.dice",return_value=1):
            self.go(mode="track",tracking={"surface":"草地","days_old":2,"clues":["断枝","拖痕"]})
        self.assertEqual(self.s["rolls"][-1]["dc"],15)
        self.assertEqual(self.s["minutes"],0)
        with self.assertRaisesRegex(ValueError,"丢失"):self.go(mode="track",tracking={"surface":"草地"})
        with self.assertRaisesRegex(ValueError,"丢失"):self.go(mode="track",destination="新路标",tracking={"surface":"草地"})
        with patch("engine.checks.dice",return_value=20):self.go(mode="retrack")
        self.assertEqual(self.s["minutes"],60)
        with self.assertRaisesRegex(ValueError,"之前没有"):self.go(mode="retrack")
        self.go(mode="track",tracking={"surface":"石地","indoors":True,"no_signs":True})
        self.go(mode="retrack")
        self.assertEqual(self.s["minutes"],70)

    def test_route_time_anchor_and_split_party(self):
        rules.apply(self.s,[{"op":"create","actor":"companion","name":"溪","race":"人类","class":"法师","background":"士兵"}])
        self.go(hours=1,party=["hero"])
        _,leg=self.go(hours=1);self.assertEqual(leg["party"],["hero"])
        self.assertEqual(self.s["party"]["companion"]["travel_location"],"灰塔")
        with self.assertRaisesRegex(ValueError,"未在当前地点会合"):self.go(hours=2,party=["hero","companion"])
        p={"ops":[{"op":"travel","hours":2},{"op":"advance","minutes":120}]}
        campaign.reconcile_action_time(p,"我正常走两个小时。");self.assertEqual(len(p["ops"]),1)
        self.assertTrue(p["intrinsic_time_only"])
        p={"ops":[{"op":"travel","hours":2},{"op":"advance","minutes":60,"additional_for":"再等一小时"}]}
        campaign.reconcile_action_time(p,"走两个小时，再等一小时。");self.assertEqual(len(p["ops"]),2)

    def test_offline_chat_entry_persists_one_leg(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,AIDM_SAVE=str(Path(d)/"journey.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w["location"]="灰塔"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            text="我们从灰塔朝古桥方向，以正常步调步行两小时，到时停下。"
            calls=[]
            def local_reply(system,payload,**kwargs):
                stage=kwargs["stage"];calls.append(stage)
                if "分流" in stage:return {"mode":"行动","searches":[],"claims":[],"requires_items":False,"recall":"灰塔周边"}
                if "规则规划" in stage or "行动规划" in stage or "裁定" in stage:
                    if calls.count(stage)==1:
                        return {"ops":[{"op":"advance","minutes":120}],"evidence":[]}
                    self.assertIn("travel",payload["引擎上次提示"])
                    return {"ops":[{"op":"travel","hours":2,"pace":"正常","destination":"古桥"},{"op":"advance","minutes":120}],
                            "evidence":[{"id":travel.PACE,"quote":"正常 300 尺 3 里 24 里"}],"risk":""}
                if "场景与记忆" in stage:
                    self.assertFalse(payload["权威行程"]["arrived"])
                    return {"observations":"古桥还在前方，队伍在路旁停下。","location":"擅自填入的终点","minutes":240,"memories":[],"offers":[]}
                if "核" in stage:return {"ok":True}
                raise AssertionError(stage)
            with patch("dm.deepseek.ask",side_effect=local_reply):
                action=str(uuid.uuid4())
                result=campaign.run(action,text)
                self.assertEqual(result["minutes"],120)
                result=campaign.run(action,text)
                self.assertEqual(result["minutes"],120)
            with campaign.connection() as db:s,w=campaign.game(db)
            self.assertEqual(s["travel"]["last"]["route_miles"],6)
            self.assertEqual(w["location"],"灰塔 · 往古桥 6里处")
            self.assertEqual(w["elapsed"],s["minutes"])
            self.assertIn("场景与记忆",calls)
            self.assertEqual(self.s["party"]["hero"]["inventory"],s["party"]["hero"]["inventory"])


if __name__=="__main__":unittest.main()
