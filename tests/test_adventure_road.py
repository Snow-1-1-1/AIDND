import copy
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from adventures.lost_mine import adventure_road as road
from benches import bench_road as journey
from dm import campaign
from dm import director
from engine import rules


class RoadEncounterTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        rules.apply(self.s,[{"op":"create","class":"战士","race":"人类","background":"士兵","name":"茴"}])
        self.w={**director.fresh_world(),"location":"无冬城","story":[{"id":"campaign:L122","location":"无冬城","cause":"接到护送委托","time":0}]}

    def play(self,text,expected):
        choice=road.local_intent(text,self.s,self.w)
        self.assertEqual(choice,expected)
        draft,out=road.execute(choice,self.s,self.w)
        director.remember(self.w,draft,draft["minutes"],str(uuid.uuid4()))
        return draft,out

    def test_party_formation_then_approach_and_attack(self):
        rules.apply(self.s,[{"op":"create","actor":"companion","class":"战士","race":"人类","background":"士兵","name":"石头"}])
        self.play(journey.DRIVE,"journey")
        self.s=json.loads(json.dumps(self.s))
        self.assertIn("pending_departure",self.s)
        with patch("dm.deepseek.ask",return_value={"intent":"depart","positions":{"hero":"driver","companion":"front"}}):
            choice=road.interpret_transition("缰绳交给我，另一位到车前看路。",self.s,self.w,[],"formation")
        draft,_=road.execute(choice,self.s,self.w)
        director.remember(self.w,draft,draft["minutes"],str(uuid.uuid4()))
        self.assertNotIn("pending_departure",self.s)
        with patch("dm.deepseek.ask",return_value={"intent":"contact"}):
            choice=road.interpret_transition("我凑过去解开鞍袋的搭扣。",self.s,self.w,[],"ambush")
        self.assertEqual(choice,"approach")
        road.execute(choice,self.s,self.w)
        self.assertTrue(self.s["combat"]["active"])
        self.assertEqual(set(self.s["combat"]["order"]),{"hero","companion",*road.IDS})

    def test_rejected_scenes_return_only_the_committed_action(self):
        ctx=director.context("我尝试推开箱子",[],self.s,self.w,[],"")
        with patch("dm.deepseek.ask",return_value={}) as ask:
            draft=director.resolve(ctx,{"ops":[{"op":"check","actor":"hero"}]},["力量检定：13"],[],self.s)
        self.assertEqual(ask.call_count,3)
        self.assertEqual(draft["location"],ctx["当前地点"])
        self.assertEqual(draft["memories"],[])
        self.assertNotIn("地精",draft["observations"])

    def test_waypoint_is_optional_and_obeys_travel_time(self):
        self.assertIsNone(road.local_intent(journey.DRIVE,self.s,{**self.w,"story":[]}))
        for text in ("我不接护送，快进无事的旅途去凡达林。","从书上查护送货车去凡达林是不是要快进几天？",
                     "先在城里找证人，再护送货车，快进到凡达林。","我出发走一小时，护送货车。", "我把货车留在城里去当学徒。"):
            self.assertIsNone(road.local_intent(text,self.s,self.w))
        self.w["route"]="支线"
        self.assertIsNone(road.local_intent(journey.DRIVE,self.s,self.w))
        self.w["route"]="主线"
        before=copy.deepcopy(self.s["party"]["hero"]["inventory"])
        d,out=self.play(journey.DRIVE,"journey")
        self.assertEqual(self.w["elapsed"],3120)
        self.assertEqual(before,self.s["party"]["hero"]["inventory"])
        self.assertEqual(self.s["travel"]["hero_last"]["location"],road.SITE)
        self.assertEqual(self.s["travel"]["hero_last"]["route_miles"],60)
        self.assertNotIn("地精",d["observations"])
        self.assertFalse(out)
        self.assertFalse(self.s["combat"].get("active"))
        self.assertEqual(road.record(self.s)["source"],road.sources()[1]["id"])

    def test_one_group_stealth_and_no_resets_on_return(self):
        self.play(journey.DRIVE,"journey")
        goblin=self.s["enemies"][road.IDS[0]]
        goblin["hp"]-=1
        hp=goblin["hp"]
        with patch("engine.checks.dice",return_value=15):
            self.play(journey.WATCH,"watch")
        n=len(self.s["rolls"])
        self.play(journey.BACK,"withdraw")
        self.play(journey.RETURN,"return")
        self.play(journey.WATCH,"watch")
        self.assertEqual(n,len(self.s["rolls"]))
        self.assertEqual(road.record(self.s)["visits"],2)
        self.s=json.loads(json.dumps(self.s,ensure_ascii=False))
        with patch("engine.checks.dice",return_value=10):
            d,_=self.play(journey.APPROACH,"approach")
        self.assertEqual(len(self.s["enemies"]),4)
        self.assertEqual(self.s["enemies"][road.IDS[0]]["hp"],hp)
        self.assertEqual(self.s["combat"]["surprised"],["hero"])
        self.assertEqual([r["total"] for r in self.s["rolls"] if r["text"]=="伏击者的一次集体隐匿检定"],[21])
        self.assertNotIn("隐匿",d["observations"])
        self.assertEqual([self.s["combat"]["positions"][i] for i in road.IDS],[[5,5,0],[5,-5,0],[25,15,0],[25,-15,0]])

    def test_discovery_prevents_surprise_and_last_survivor_attempts_retreat(self):
        self.play(journey.DRIVE,"journey")
        with patch("engine.checks.dice",side_effect=[2,17]):
            self.play(journey.WATCH,"watch")
        self.play(journey.APPROACH,"approach")
        self.assertNotIn("hero",self.s["combat"].get("surprised",[]))
        for i in road.IDS[:3]:
            self.s["enemies"][i].update(status="stable",hp=0)
        last=road.IDS[-1]
        self.assertEqual(road.last_raider_turn(self.s,last),[{"op":"escape","actor":last}])
        self.s["enemies"][last]["conditions"].append("束缚")
        self.assertIsNone(road.last_raider_turn(self.s,last))
        self.assertEqual(len(self.s["enemies"]),4)

    def test_creative_tactics_and_changed_scenery_use_real_dm(self):
        self.play(journey.DRIVE,"journey")
        for text in ("我假装走近那两匹死马。","我想上前施放侦测魔法，检查马尸。",
                     "我留在原地观察路旁树林，然后叫同伴射击。","先不观察道路两侧。","我让同伴走近死马。"):
            self.assertIsNone(road.local_intent(text,self.s,self.w),text)
        with self.assertRaisesRegex(ValueError,"固定编号"):
            road.guard_spawns(self.s,[{"op":"spawn","id":"又一只","monster":"地精"}],{})
        line="赶来的援兵从北面进入弯道。"
        road.guard_spawns(self.s,[{"op":"spawn","id":"援兵","monster":"地精","arrival_witness":line}],
                          {"近期对话":[{"role":"assistant","text":line}]})
        road.track_scene(self.s,{"当前地点":road.SITE},{},{"observations":"你和同伴已经把两匹倒下的马移到了林子里。"})
        self.assertIsNone(road.local_intent(journey.APPROACH,self.s,self.w))
        self.play(journey.BACK,"withdraw")
        d,_=self.play(journey.RETURN,"return")
        self.assertNotIn("两匹倒下的马还在",d["observations"])

    def test_chat_reload_and_duplicate_request_do_not_replay_or_reveal(self):
        import os
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"test.sqlite3")),patch("dm.deepseek.ask",return_value={"intent":"other"}) as classifier:
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            key=str(uuid.uuid4())
            result=campaign.run(key,journey.DRIVE)
            public=copy.deepcopy(result)
            chain=next(it for it in public["party"]["hero"]["equipment_view"]["items"] if it["name"]=="链甲")
            public_rule="着装时敏捷（隐匿）检定劣势"
            self.assertIn(public_rule,chain["properties"])
            chain["properties"]=chain["properties"].replace(public_rule,"")
            # The player sheet always lists Stealth, even before an encounter.
            self.assertIsInstance(public["party"]["hero"]["base_skill_modifiers"].pop("隐匿"),int)
            for field in ["地精","road_goblin_","stealth","隐匿","campaign:L180"]:
                self.assertNotIn(field,json.dumps(public,ensure_ascii=False))
            self.assertEqual(result,campaign.run(key,journey.DRIVE))
            campaign.run(str(uuid.uuid4()),journey.BACK)
            campaign.run(str(uuid.uuid4()),journey.RETURN)
            with campaign.connection() as db:
                s,w=campaign.game(db)
                self.assertEqual((road.record(s)["visits"],len(s["enemies"]),w["elapsed"]),(2,4,3120))
                self.assertTrue(all(call.kwargs["stage"] in {"护送行动意图","现场行动识别"} for call in classifier.call_args_list))

    def test_defeat_robs_the_wagon_and_purse_only_once(self):
        self.play(journey.DRIVE,"journey")
        self.play(journey.APPROACH,"approach")
        c=self.s["party"]["hero"]
        c.update(status="dying",hp=0)
        self.assertFalse(road.defeat(self.s,[]))
        c.update(status="stable",wakes_at=self.s["minutes"]+60)
        from engine.trade import COINS
        c["inventory"].update({coin:n for n,coin in enumerate(COINS,1)})
        equipped=campaign.public_party(self.s)["hero"]["equipment_view"]["slots"]
        before=c["inventory"].copy()
        out=[]
        self.assertTrue(road.defeat(self.s,out))
        self.assertFalse(road.defeat(self.s,out))
        self.assertIn("货车不见了",out[-1])
        hero=self.s["party"]["hero"]
        self.assertEqual((hero["status"],hero["hp"]),("alive",1))
        self.assertEqual(hero["inventory"].get("金币",0),0)
        self.assertEqual(road.record(self.s)["robbed"]["coins"][hero["id"]]["金币"],before["金币"])
        self.assertEqual(hero["inventory"]["链甲"],before["链甲"])
        self.assertEqual(road.record(self.s)["robbed"]["coins"][hero["id"]],{coin:before[coin] for coin in COINS})
        self.assertEqual({k:v for k,v in hero["inventory"].items() if k not in COINS},
                         {k:v for k,v in before.items() if k not in COINS})
        sheet=campaign.public_party(json.loads(json.dumps(self.s)))["hero"]["equipment_view"]
        self.assertEqual(sheet["wallet_cp"],0)
        self.assertEqual(sheet["slots"],equipped)
        self.assertEqual({x["status"] for x in self.s["enemies"].values()},{"escaped"})

    def test_measured_ordinary_travel_stops_at_same_encounter(self):
        from books import library
        from engine import rules_travel as travel
        refs=[library.read(i) for i in (travel.MARCH,travel.PACE)]
        op={"op":"travel","hours":4,"pace":"正常","destination":"凡达林","transport":"货车"}
        ctx={"road_hook":True,"road_route":"主线","origin":"无冬城","request":"我护送货车前往凡达林。"}
        rules.apply(self.s,[op],refs,travel_context=ctx)
        self.assertEqual(self.s["road_journey"]["miles"],12)
        self.assertFalse(self.s["enemies"])
        for _ in range(2):
            rules.clock(self.s,1440)
            ctx.update(origin=self.s["travel"]["hero_last"]["location"],request="接着走一天。")
            rules.apply(self.s,[{**op,"hours":8}],refs,travel_context=ctx)
        self.assertEqual(len(self.s["enemies"]),4)
        self.assertEqual(self.s["travel"]["hero_last"]["location"],road.SITE)
        self.assertEqual(self.s["road_journey"]["miles"],60)
        self.assertEqual(road.waypoint_scene(self.s,{"权威角色与战局":{}})["location"],road.SITE)

    def test_long_journey_cannot_skip_past_an_unseen_decision(self):
        from books import library
        from engine import rules_travel as travel
        refs=[library.read(i) for i in (travel.MARCH,travel.PACE)]
        ctx={"road_hook":True,"road_route":"主线","origin":"无冬城","request":"我护送货车前往凡达林。"}
        leg={"op":"travel","days":5,"destination":"凡达林","pace":"正常"}
        with self.assertRaisesRegex(ValueError,"遇到了新情况"):
            rules.apply(self.s,[leg,{"op":"advance","minutes":60}],refs,travel_context=ctx)
        self.assertFalse(self.s.get("road_journey"))
        rules.apply(self.s,[leg],refs,travel_context=ctx)
        self.assertEqual(self.s["travel"]["hero_last"]["route_miles"],60)
        self.assertEqual(self.s["minutes"],3120)
        self.assertFalse(self.s["combat"].get("active"))

    def test_public_wagon_and_unmentioned_paper_are_not_missing_inventory(self):
        proposed={"mode":"行动","recall":"货车","claims":[{"item":"盖蜡印的送货凭据","mention":"之前的凭据"},
                    {"item":"四轮货车及货物","mention":"驾着货车"}],"requires_items":True}
        with patch("dm.deepseek.ask",return_value=proposed):
            _,_,missing,_=director.look_up("我驾着货车出发，沿大公路去凡达林。",[],self.s,self.w)
        self.assertEqual(missing,[])
        proposed["claims"]=[{"item":"盖蜡印的通行文书","mention":"关牒"}]
        with patch("dm.deepseek.ask",return_value=proposed):
            _,_,missing,_=director.look_up("我出示关牒。",[],self.s,self.w)
        self.assertEqual(missing,["盖蜡印的通行文书"])
        self.assertFalse(road.entrusted_wagon("货车","我想把货车卖掉",self.s,self.w))

    def test_limits_negation_and_named_actors_leave_their_choice_open(self):
        for phrase in ("只快进平静路程的一英里就停车","快进到第一个岔路就停车"):
            self.assertIsNone(road.local_intent("我护送货车去凡达林，"+phrase+"。",self.s,self.w))
        self.play(journey.DRIVE,"journey")
        for text in ("我避免靠近马尸。","我不退回去。","只往后退开半步。","同伴乙独自走近马尸。"):
            self.assertIsNone(road.local_intent(text,self.s,self.w))
        self.play(journey.BACK,"withdraw")
        self.assertIsNone(road.local_intent("我不返回弯道。",self.s,self.w))
        for ops in ([{"op":"travel","hours":1}]*2,[{"op":"travel","hours":3}]):
            with self.assertRaisesRegex(ValueError,"超过"):
                campaign.reconcile_action_time({"ops":ops},"沿路往石桥走，今天只步行一小时就停。")

    def test_known_total_separated_companion_and_vehicle_left_in_town(self):
        from books import library
        from engine import rules_travel as travel
        rules.apply(self.s,[{"op":"create","actor":"companion","name":"乙","class":"战士","race":"人类","background":"士兵"}])
        origin="无冬城"
        self.s["party"]["companion"]["travel_location"]=origin
        quote="沿大公路和三猪小径，从无冬城到凡达林还有九十英里。"
        refs=[library.read(i) for i in (travel.MARCH,travel.PACE)]
        ctx={"road_hook":True,"road_route":"主线","origin":origin,"request":"我把货车留在无冬城，独自徒步沿大公路去凡达林。",
             "routes":[{"title":"","text":quote}]}
        leg={"op":"travel","party":["hero"],"days":5,"destination":"凡达林","pace":"正常","route_miles":90,"route_quote":quote}
        rules.apply(self.s,[leg],refs,travel_context=ctx)
        self.assertEqual(self.s["travel"]["last"]["route_miles"],78)
        self.assertEqual(self.s["travel"]["hero_last"]["location"],road.SITE)
        self.assertEqual(self.s["party"]["companion"]["travel_location"],origin)
        self.assertFalse(road.record(self.s)["wagon"])
        self.assertFalse(road.entrusted_wagon("货车","我想驾着货车",self.s,{"location":road.SITE}))

    def test_revoked_hook_does_not_create_a_wagon(self):
        self.w["story"].append({"id":"campaign:L122","cause":"你拒绝受托，货主亲自带走了货车。","time":10})
        self.assertFalse(road.entrusted_wagon("货车","我驾着货车去凡达林",self.s,self.w))
        self.assertIsNone(road.local_intent(journey.DRIVE,self.s,self.w))

    def side_trip(self):
        anchor="无冬城货栈";shop=anchor+"隔壁的钟表铺"
        self.w.update(location=shop,route="支线",elapsed=15)
        self.w["story"][0].update(location=anchor,cause="刚铎已把货车交给你，你当面接受了护送委托。")
        self.w["memories"].append({"kind":"event","topic":"走访","visible":True,"time":5,"epoch":0,
                                   "source":"本次亲历 · "+shop,"text":"你沿小巷走回货栈，隔壁店家还在修钟。"})
        self.s.update(scene_location=shop,minutes=15)
        return "我先步行返回无冬城货栈，驾驶受托的货车前往凡达林，遇到下一处要我做选择的地方就停车，暂不领取酬金。"

    def test_recalled_handover_does_not_restore_stolen_commission_cart(self):
        request=self.side_trip()
        for line in ("铺主问：“货车被抢了吗？”","受托货车被抢了吗？","如果货车失窃，就去找守卫。",
                     "受托货车并没有失窃。","万一货车被偷走怎么办？"):
            self.w["memories"].append({"time":15,"text":line,"visible":True})
            self.assertTrue(road.wagon_offered(self.w),line)
            self.assertEqual(road.local_intent(request,self.s,self.w),"resume",line)
        self.w["story"].append({"time":16,"cause":"受托货车失窃了。"})
        for time,line in enumerate(("你记得刚铎把货车交给你。","掌柜再次委托你修理油灯。",
                                    "货主准备把货车交还给你。"),17):
            self.w["memories"].append({"time":time,"text":line,"visible":True})
            self.assertFalse(road.wagon_offered(self.w))
            self.assertIsNone(road.local_intent(request,self.s,self.w))
        self.w["story"].append({"time":21,"cause":"守卫找到了原车，把受托货车交还给你。"})
        self.assertTrue(road.wagon_offered(self.w))
        self.assertEqual(road.local_intent(request,self.s,self.w),"resume")

    def test_repaired_wagon_requires_each_broken_part_and_an_open_exit(self):
        request=self.side_trip()
        def remember(t,line):
            self.w["memories"].append({"visible":True,"epoch":0,"time":t,"text":line})
        remember(16,"受托货车的车轮损坏了，车轴也断了。")
        remember(17,"受托货车的车轮已修好。")
        remember(18,"如果受托货车的车轴已修好，就可以启程。")
        self.assertIsNone(road.local_intent(request,self.s,self.w))
        remember(20,"受托货车的车轴已修复。")
        self.assertEqual(road.local_intent(request,self.s,self.w),"resume")
        remember(21,"城门被封锁。")
        self.assertIsNone(road.local_intent(request,self.s,self.w))

    def test_witnessed_side_trip_and_durable_departure(self):
        text=self.side_trip()
        start=self.w["location"];card=copy.deepcopy(self.s["party"]["hero"])
        draft,_=self.play(text,"resume")
        progress=self.s["road_journey"]
        self.assertEqual((progress["origin"],progress["at"],progress["miles"],progress["departure_minute"]),
                         ("无冬城货栈",road.SITE,60,16))
        self.assertEqual(progress["return_walk"],{"from":start,"to":"无冬城货栈","minutes":1})
        self.assertEqual(progress["driver"],card["id"])
        self.assertEqual(self.s["party"]["hero"]["inventory"],card["inventory"])
        self.assertEqual(self.s["party"]["hero"]["xp"],card["xp"])
        self.assertEqual(self.w["elapsed"],self.s["minutes"])
        self.assertEqual(self.s["minutes"],3136)
        self.assertEqual(self.w["story"][-1]["id"],road.sources()[1]["id"])
        self.assertEqual(self.s["travel"]["routes"][card["id"]]["origin"],"无冬城货栈")
        self.assertNotRegex(draft["observations"],r"地精|地图匣|鞍囊|它们属于")
        self.assertFalse(self.s["combat"].get("active"))
        self.assertFalse(road.local_intent(text,self.s,self.w))

    def test_variants_and_unobservable_or_changed_route(self):
        text=self.side_trip()
        self.w["people"]={"沉钟":{"facts":{}}}
        self.w["memories"][0].update(kind="npc",topic="沉钟")
        self.assertEqual(road.local_intent("我跟沉钟道别，折返回货栈。",self.s,self.w),None)
        self.assertEqual(road.local_intent("我向沉钟道别，回货栈，把刚铎托付的货车赶出城，沿大路去凡达林。到第一个需要我决定的地方就停。",self.s,self.w),"resume")
        self.assertEqual(road.local_intent(text,self.s,self.w),"resume")
        for clause in ("路上先找间客栈休息，","出发前打开货物分些面粉，","先前往桥头等同伴，",
                       "绕路去铁匠家，","我猜那辆货车还在，","我想悄悄绕过城门，","只走两小时，","不要停车，"):
            self.assertIsNone(road.local_intent(clause+text,self.s,self.w),clause)
        for site in ("无冬城货栈以西四十里","无冬城货栈旁巷 · 往荒地 24里处","凡达林 · 巴森补给店","另一座城里的钟表铺"):
            w={**self.w,"location":site};s={**self.s,"scene_location":site}
            self.assertIsNone(road.local_intent(text,s,w),site)
            self.assertFalse(road.entrusted_wagon("货车","我想驾驶货车",s,w),site)
        self.assertIsNone(road.local_intent(text,self.s,{**self.w,"memories":[]}))
        self.assertIsNone(road.local_intent(text,self.s,{**self.w,"epoch":1}))
        self.assertIsNone(road.local_intent(text,self.s,{**self.w,"story":[]}))
        for fact in ("牛车的车轴已经断了。","昨晚货车被劫走。","城门被封锁。","钟表匠拦住你，不许你走。"):
            w=copy.deepcopy(self.w);w["memories"].append({**self.w["memories"][0],"text":fact})
            self.assertIsNone(road.local_intent(text,self.s,w),fact)
        self.s.setdefault("adventure_sites",{})["barthen-consignment"]={"custody":"stolen","location":"","cargo":"missing"}
        self.assertIsNone(road.local_intent(text,self.s,self.w))

    def test_first_genuine_decision_can_precede_the_bend(self):
        text=self.side_trip()
        card=self.s["party"]["hero"]
        card["nutrition"]={"start":15,"next":0,"days":{},"active":True,"hunger":0,"locked":0}
        inventory=dict(card["inventory"])
        d,_=self.play(text,"resume")
        self.assertIn("饮水",d["observations"])
        self.assertEqual(self.s["travel"]["hero_last"]["route_miles"],24)
        self.assertEqual(self.s["minutes"],496)
        self.assertFalse(road.record(self.s))
        self.assertFalse(self.s["enemies"])
        self.assertEqual(self.s["party"]["hero"]["inventory"],inventory)
        self.assertEqual(self.s["road_journey"]["at"],d["location"])

    def test_existing_nutrition_deadline_or_unassigned_companion_stops_at_depot(self):
        text=self.side_trip()
        for reason in ("diet","order"):
            s=copy.deepcopy(self.s);w=copy.deepcopy(self.w)
            if reason=="diet":
                s["minutes"]=w["elapsed"]=1400
                s["party"]["hero"]["nutrition"]={"start":0,"next":0,"days":{},"active":True,"hunger":0,"locked":0}
            else:
                rules.apply(s,[{"op":"create","actor":"companion","name":"柏","class":"战士","race":"人类","background":"士兵"}])
            self.assertEqual(road.local_intent(text,s,w),"resume")
            d,_=road.execute("resume",s,w)
            self.assertEqual(d["location"],"无冬城货栈")
            self.assertEqual(d["minutes"],1)
            self.assertNotIn("road_journey",s)
            self.assertFalse(s["enemies"])
