import copy
import json
import unittest
from unittest.mock import patch

from adventures.lost_mine import adventure_bridge as b
from dm import director
from engine import rules
from tests.test_rules import make


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial();make(self.s,"游侠",name="苔枝",race="木精灵");make(self.s,"战士","companion",name="温岚")
        self.w=director.fresh_world();self.w["location"]=self.s["scene_location"]=b.HALL
        for c in self.s["party"].values():c["travel_location"]=b.HALL
        b.prepare(self.s,b.HALL)
        self.assertTrue(b.site(self.s))

    def act(self,text):
        op=b.local_intent(text,self.s,self.w);self.assertIsNotNone(op,text)
        draft,out=b.execute(op,self.s,self.w);self.w["location"]=draft["location"]
        return draft["observations"],out

    def fork(self):return self.act("我独自沿溪上行到岔口。")

    def test_adjacent_approach_solo_west_return_reload_and_no_city_shortcut(self):
        self.assertIsNone(b.local_intent("我走到木桥下。",self.s,self.w))
        self.fork()
        self.assertEqual(self.s["party"]["companion"]["travel_location"],b.HALL)
        self.act("我沿西侧岔道走到碎石坡脚。");self.assertEqual(self.w["location"],b.WEST)
        self.assertIsNone(b.local_intent("我把绳子系在石柱上，借助它攀过岩架。",self.s,self.w))
        self.act("我折回溪边岔口。");self.act("我退回主通道下段。")
        self.s=json.loads(json.dumps(self.s));self.fork()
        self.assertEqual(b.site(self.s)["visits"][self.s["party"]["hero"]["id"]][b.FORK],3)
        self.assertEqual(len([k for k in self.s["enemies"] if k in (b.GUARD,*b.CREW)]),4)
        c={**self.w,"location":"凡达林镇"};self.assertIsNone(b.local_intent("我走到天桥下。",self.s,c))
        with self.assertRaises(ValueError):b.validate({"当前地点":b.FORK,"输入":"我在原地望向北方。"},{"observations":"你走到城里。","location":"石丘旅馆"},self.s)

    def test_darkness_hearing_discovery_and_changed_character(self):
        self.fork();hero=self.s["party"]["hero"];hero["darkvision"]=0
        scene,_=self.act("我留在原地抬头看看高处木桥。");self.assertIn("黑暗",scene)
        n=len(self.s["rolls"])
        hero["conditions"].append("耳聋")
        self.assertIn("听不见",self.act("我侧耳细听。")[0]);self.assertEqual(len(self.s["rolls"]),n)
        hero["conditions"].remove("耳聋")
        with patch("engine.checks.dice",return_value=20):scene,_=self.act("我侧耳细听。")
        self.assertNotIn("地精",scene);self.assertEqual(self.s["rolls"][-1]["dc"],15)
        hero["darkvision"]=60
        with patch("engine.checks.dice",side_effect=[3,20,20]):scene,_=self.act("我仰望桥面，观察上面。")
        self.assertIn("身影",scene);n=len(self.s["rolls"])
        self.act("我再抬头看看木桥。");self.assertEqual(len(self.s["rolls"]),n)
        self.s["party"]["hero"]["id"]="新来者"
        with patch("engine.checks.dice",return_value=1):scene,_=self.act("我抬头看看木桥。")
        self.assertNotIn("身影",scene)

    def test_approach_light_checked_not_inventory_and_each_quiet_member_rolls(self):
        self.fork()
        self.s["party"]["hero"]["inventory"]["火把"]=10
        with patch("engine.checks.dice",return_value=20):self.act("我独自悄悄走到木桥下。")
        self.assertEqual(self.w["location"],b.UNDER)
        self.assertFalse(b.site(self.s)["warned"]);self.assertFalse(self.s["combat"].get("active"))
        with patch("engine.checks.dice",return_value=20):txt,_=self.act("我独自放轻脚步，沿石级往东走到瀑声前。")
        self.assertEqual(self.w["location"],b.STAIR);self.assertIn("两边的池",txt)
        self.s=json.loads(json.dumps(self.s));b.site(self.s)["pools"]=[False,True]
        self.assertIn("一边水池几乎排空",self.act("我在石阶上观察洞室。")[0])
        self.act("我沿原路退回桥下。");self.assertEqual(self.w["location"],b.UNDER)

    def test_no_warning_from_looking_only_and_guard_can_be_stopped_before_report(self):
        self.fork();self.s["party"]["hero"]["effects"].append({"name":"点燃的火把","until":100})
        self.act("我抬头看看木桥。")
        self.assertFalse(b.site(self.s)["warned"])
        self.act("我独自悄悄走到木桥下。")
        self.assertTrue(self.s["combat"]["active"]);self.assertEqual(self.w["location"],b.FORK)
        self.assertEqual(self.s["combat"]["positions"][b.GUARD][2],20)
        self.assertFalse(b.site(self.s)["warned"])
        self.s["enemies"][b.GUARD]["conditions"].append("昏迷")
        self.assertEqual(b.tactics(self.s,b.GUARD),[])
        self.assertTrue(all(b.site(self.s)["pools"]))

    def signal(self,*,under=False):
        self.fork()
        if under:b._move(self.s,b.FORK,b.UNDER,["hero"])
        b._noticed(self.s,["hero"],under,[])
        c=self.s["combat"];c["index"]=c["order"].index(b.GUARD);self.w["location"]=self.s["scene_location"]
        rules.apply(self.s,[{"op":"bridge_notice","actor":b.GUARD}])
        return self.s["combat"]

    def test_round_timing_receivers_reload_flushed_to_mouth_and_no_auto_second_order(self):
        c=self.signal();e=b.site(self.s)
        self.assertTrue(e["warned"]);self.assertTrue(all(self.s["enemies"][k]["bridge_alarm"] for k in b.CREW))
        self.assertEqual(self.s["enemies"][b.GUARD]["location"],b.POOL)
        c["round"]=2;b.tick(self.s,[],initiative="hero");self.assertEqual(e["pending"]["phase"],"ordered")
        b.tick(self.s,[],initiative=b.GUARD);self.assertEqual(e["pending"]["phase"],"pulling");self.assertEqual(e["pools"],[True,True])
        self.s=json.loads(json.dumps(self.s));self.s["combat"]["round"]=3;out=[]
        with patch("engine.checks.dice",return_value=1):b.tick(self.s,out,initiative=b.GUARD)
        self.assertEqual(b.site(self.s)["pools"],[False,True]);self.assertEqual(self.s["scene_location"],b.MOUTH)
        self.assertIn("倒地",rules.conditions.all_names(self.s["party"]["hero"]))
        self.assertNotIn("pending",b.site(self.s));self.assertEqual(b.tactics(self.s,b.GUARD),[])
        b.tick(self.s,[],initiative=b.GUARD);self.assertEqual(b.site(self.s)["pools"],[False,True])
        draft={"observations":"你刚停下。","location":b.FORK};b.reconcile(self.s,draft,out)
        self.assertEqual(draft["location"],b.MOUTH);self.assertIn("被冲到洞口",draft["observations"])

    def test_anchoring_under_bridge_climbing_above_and_second_signal_must_be_seen(self):
        c=self.signal(under=True);e=b.site(self.s);out=[]
        with patch("engine.checks.dice",return_value=20):
            c["round"]=3;b.tick(self.s,out,initiative=b.GUARD)
        self.assertEqual(self.s["scene_location"],b.UNDER)
        self.assertEqual(next(r for r in reversed(self.s["rolls"]) if r.get("check_actor")=="hero")["dc"],15)
        self.assertEqual(e["pools"],[False,True])
        self.assertEqual(b.tactics(self.s,b.GUARD)[0]["op"],"bridge_notice")
        c["index"]=c["order"].index(b.GUARD);rules.apply(self.s,[{"op":"bridge_notice","actor":b.GUARD}])
        b._move(self.s,b.UNDER,b.TOP,["hero"]);c=self.s["combat"];c["round"]+=2
        n=len(self.s["rolls"]);b.tick(self.s,[],initiative=b.GUARD)
        self.assertEqual(b.site(self.s)["pools"],[False,False])
        self.assertFalse(any(r.get("check_actor")=="hero" for r in self.s["rolls"][n:]))
        self.assertEqual(self.s["scene_location"],b.TOP)

    def test_silence_or_absent_receivers_and_freeform_views(self):
        self.fork();b._noticed(self.s,["hero"],True,[]);c=self.s["combat"]
        c["index"]=c["order"].index(b.GUARD)
        with patch.object(rules.silence,"sound_reaches",return_value=False):rules.apply(self.s,[{"op":"bridge_notice","actor":b.GUARD}])
        self.assertFalse(b.site(self.s)["warned"])
        for k in b.CREW:self.s["enemies"][k]["status"]="dead"
        rules.apply(self.s,[{"op":"bridge_notice","actor":b.GUARD}]);self.assertFalse(b.site(self.s)["warned"])
        with self.assertRaises(ValueError):b.validate({"当前地点":b.FORK,"输入":"我把手贴到岩石上。"},{"location":b.FORK,"observations":"你辨出了上游的双子池。"},self.s)
        with self.assertRaises(ValueError):b.guard_plan(self.s,[{"op":"attack","target":b.CREW[0]}],{"当前地点":b.FORK})

    def test_dex_refuge_moves_each_creature_and_preserves_separate_party(self):
        self.signal()
        e=b.site(self.s);c=self.s['combat'];c['round']=3
        rules.apply(self.s,[{'op':'spawn','monster':'地精','id':'passing','hidden':True}])
        self.s['enemies']['passing']['location']=b.FORK
        with patch('engine.checks.dice',return_value=20):b.tick(self.s,[],initiative=b.GUARD)
        self.assertEqual(self.s['scene_location'],b.WEST)
        self.assertEqual(self.s['party']['companion']['travel_location'],b.kennel.STEPS)
        self.assertTrue(self.s['party']['companion']['travel_separated'])
        self.assertEqual(self.s['enemies']['passing']['location'],b.WEST)
        self.assertEqual(b.site(self.s)['pools'],[False,True])
        self.assertFalse(self.s['combat']['active'])

    def test_current_attack_and_room_state_do_not_leak_from_risk_or_turn_text(self):
        self.signal(under=True)
        c=self.s['combat'];c['index']=c['order'].index(b.GUARD)
        op={'op':'attack','actor':b.GUARD,'target':'hero','weapon':'标枪','thrown':True}
        with patch('engine.checks.dice',return_value=1):out=rules.apply(self.s,[op])
        self.assertEqual(self.s['enemies'][b.GUARD]['inventory']['标枪'],0)
        with self.assertRaises(ValueError):rules.apply(self.s,[op])
        self.assertFalse(any(o.get('weapon')=='标枪' for o in b.tactics(self.s,b.GUARD)))
        ctx={'当前地点':b.UNDER,'输入':'我结束自己的回合。'}
        risk=b.public_risk(ctx,self.s,'桥上矮小身影仍在。哨兵已通知上游水坝，下轮会放水。')
        self.assertEqual(risk,'桥上矮小身影仍在')
        # Reuse actual receipts and suppress an unearned claim that the lookout fled to the pools.
        scene=b.turn_scene(ctx,self.s,{'ops':[{'op':'turn'}]},out)
        self.assertIn('标枪',scene['observations']);self.assertNotIn('水坝',scene['observations'])
        self.w['location']=b.UNDER
        with self.assertRaises(ValueError):b.validate(ctx,{'location':b.UNDER,'observations':'那身影已经不在桥面上了。'},self.s)
        self.assertNotIn(b.POOLS,{v['id'] for v in b.references(b.FORK)})
        self.assertIn(b.POOLS,{v['id'] for v in b.references(b.STAIR)})

    def test_occupied_upper_bridge_and_active_scout_do_not_count_as_second_order(self):
        self.signal(under=True);c=self.s['combat'];c['round']=3
        with patch('engine.checks.dice',return_value=20):b.tick(self.s,[],initiative=b.GUARD)
        self.s['party']['hero']['conditions'].append('隐形')
        c['index']=c['order'].index(b.GUARD);rules.apply(self.s,[{'op':'bridge_notice','actor':b.GUARD}])
        self.assertNotIn('pending',b.site(self.s))
        self.s['party']['hero']['conditions'].remove('隐形')
        b._move(self.s,b.UNDER,b.TOP,['hero'])
        rules.apply(self.s,[{'op':'bridge_notice','actor':b.GUARD}])
        self.assertNotIn('pending',b.site(self.s))

    def test_freeform_pool_entry_uses_actual_check_or_encounter_and_consumes_no_reward(self):
        self.fork();b._move(self.s,b.FORK,b.STAIR,['hero'])
        ctx={'当前地点':b.STAIR,'输入':'我独自贴着入口的阴影潜入双子池洞室。'}
        d={'location':'双子池洞室','observations':'你靠近了洞室。','bridge_entry_party':['hero']}
        with self.assertRaises(ValueError):b.validate(ctx,d,self.s)
        with patch('engine.checks.dice',return_value=20):r=b._skill(self.s,'hero','dex','利用阴影潜行入室',[],skill='隐匿',dc=9)
        b.validate(ctx,d,self.s,rolls=[r]);b.reconcile(self.s,d,[])
        self.assertEqual(self.s['scene_location'],b.POOL)
        self.assertEqual(self.s['party']['companion']['travel_location'],b.HALL)
        self.assertEqual(len(b.context(self.s,b.POOL)['已到场守池者']),3)
        self.assertFalse(b.site(self.s)['warned'])
