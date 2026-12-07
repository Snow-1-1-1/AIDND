import copy
import json
import unittest
from unittest.mock import patch

from adventures.lost_mine import adventure_mine_route as mine
from dm import director, deepseek
from engine import rules
from dm import worldbook


class MineRouteTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        rules.apply(self.s,[{"op":"create","class":"战士","name":"芦笛","race":"人类","background":"士兵"}])
        self.s["scene_location"]="凡达林"
        self.w={**director.fresh_world(),"location":"凡达林","epoch":1,"route":"主线"}
        worldbook.record(self.w,{"npc_updates":[{"name":mine.DWARF,"field":"所在","subject":"镇口",
            "fact":"刚铎带着收回的矿图，和芦笛一同回到凡达林。","cause":"此前救出刚铎并找回矿图。","source":"campaign:L1929"}]},"早先")
        self.request="我请刚铎给我看一眼原图，让他沿图指出从凡达林去回声洞的路线，不带走他的图。"

    def run_turn(self,text,key="test"):
        return mine.checkpoint(text,self.s,self.w,key)

    def ask(self,choice="出示"):
        with patch.object(deepseek,"ask",return_value={"decision":choice,"reply":"谢谢你之前救我"}):
            return self.run_turn(self.request,"提供路线")

    def test_unknown_stays_put_and_refusal_is_a_real_choice(self):
        pre=copy.deepcopy(self.s)
        draft=self.run_turn("我想直接去回声洞。如果还不知道怎么认路，就留在凡达林。")
        self.assertEqual(draft["draft"]["location"],"凡达林")
        self.assertNotIn("十五",draft["draft"]["observations"])
        self.assertEqual(self.s,pre);self.assertFalse(self.w["memories"])
        self.ask("拒绝")
        self.assertIsNone(mine.known(self.s["party"]["hero"],self.w))
        self.assertNotIn("指给",str(self.w["people"]))
        for q in ("我暂不出发去回声洞，先去旅店打听。","我自己搜索山麓，试着找到回声洞。","我问酒馆老板如何前往回声洞。"):
            self.assertIsNone(self.run_turn(q))

    def test_source_actor_and_real_map(self):
        before=dict(self.s["party"]["hero"]["inventory"])
        self.ask();card=self.s["party"]["hero"]
        self.assertIn("凡达林以东十五英里",mine.known(card,self.w)["witness"])
        self.assertEqual(card["inventory"],before)
        self.assertIn("芦笛",self.w["people"][mine.DWARF]["facts"]["知识 给冒险者的指引"]["fact"])
        other=copy.deepcopy(card);other.pop("known_routes");other["id"]="new"
        self.assertIsNone(mine.known(other,{**self.w,"epoch":2}))
        for q in ("我打算明天再去回声洞，今晚待在旅店。","我先不动身去回声洞。"):
            self.assertIsNone(self.run_turn(q))

    def test_a_generic_map_and_a_claim_grant_nothing(self):
        self.w["location"]="市集"
        self.assertIsNone(mine.map_owner(self.w))
        self.s["party"]["hero"]["inventory"]["普通地图"]=1
        self.assertIsNone(self.run_turn("我展开自己的回声洞地图。"))
        self.w["memories"].append({"kind":"event","visible":True,"epoch":1,
            "text":"你告诉刚铎，自己在图上看见回声洞入口在凡达林以东十五英里。"})
        self.assertIsNone(mine.known(self.s["party"]["hero"],self.w))
        self.w["location"]="凡达林"
        self.w["people"][mine.DWARF]["history"].append({"field":"变化","fact":"刚铎的矿图已经遗失。"})
        self.assertIsNone(mine.map_owner(self.w))

    def test_map_owner_can_read_an_actual_specific_map(self):
        self.s["party"]["hero"]["inventory"]["刚铎通往回声洞的地图"]=1
        self.run_turn("我展开随身的刚铎矿图，看看回声洞的入口。")
        self.assertEqual(mine.known(self.s["party"]["hero"],self.w)["source"],"campaign:L1907")
        self.assertEqual(len(self.w["people"][mine.DWARF]["history"]),1)

    def test_actual_oral_route_is_not_the_same_as_a_promise_or_request(self):
        hero=self.s["party"]["hero"]
        m={"visible":True,"source":"本次亲历 · 阿加莎巢穴内","kind":"event","epoch":1}
        for text in ("阿加莎答应下次向你指明通往回声洞的路线。","你请阿加莎告诉你通往回声洞的路线。"):
            self.w["memories"]=[{**m,"text":text}]
            self.assertIsNone(mine.known(hero,self.w))
        self.w["memories"]=[{**m,"text":"阿加莎向你指明了通往回声洞的路线。"}]
        self.assertEqual(mine.known(hero,self.w)["giver"],"阿加莎")
        with patch("engine.checks.dice",return_value=5):
            scene=self.run_turn("我前往回声洞，先徒步一小时。")["draft"]["observations"]
        self.assertIn("获知的路线",scene)
        self.assertNotIn("图示",scene)

    def test_route_and_distance_persist_across_split_and_no_implicit_rewards(self):
        self.ask();hero=self.s["party"]["hero"];inv=copy.deepcopy(hero["inventory"]);xp=hero["xp"]
        with patch("engine.checks.dice",return_value=10) as dice:
            first=self.run_turn("我从凡达林向回声洞徒步，只走一小时。")
            self.assertEqual(self.s["travel"]["hero_last"]["distance_miles"],3)
            self.assertIn("本桌按十五英里",first["draft"]["observations"])
            self.s,self.w=json.loads(json.dumps([self.s,self.w]))
            start=self.s["minutes"]
            finish=self.run_turn("沿原路继续走到入口就停。")
            self.assertEqual(self.w["location"],mine.GOAL)
            self.assertEqual(self.s["travel"]["hero_last"]["distance_miles"],12)
            self.assertEqual(self.s["minutes"]-start,240)
            self.assertEqual(dice.call_count,1)
        self.assertEqual(self.s["party"]["hero"]["inventory"],inv)
        self.assertEqual(self.s["party"]["hero"]["xp"],xp)
        self.assertNotRegex(finish["draft"]["observations"],r"尸体|黑蜘蛛|陷坑")

    def test_wilderness_encounter_stops_at_an_actual_position(self):
        self.ask()
        with patch("engine.checks.dice",side_effect=[18,4]):
            result=self.run_turn("我正常步调，徒步去回声洞。","途中遭遇")
        evt=self.s["mine_approach"]["pending"]
        self.assertEqual(evt["name"],"食人魔")
        self.assertEqual(self.s["travel"]["hero_last"]["route_miles"],1)
        self.assertEqual(self.s["enemies"][evt["units"][0]]["location"],self.w["location"])
        self.assertFalse(self.s["travel"]["hero_last"]["arrived"])
        self.assertIn("前方出现",result["draft"]["observations"])
        stop=self.s["minutes"]
        self.run_turn("继续走到回声洞入口。")
        self.assertEqual(self.s["minutes"],stop)
        self.s["enemies"][evt["units"][0]]["hp"]=0
        self.run_turn("继续走到回声洞入口。")
        self.assertEqual(self.w["location"],mine.GOAL)

    def test_dusk_is_a_new_encounter_period_and_interruption(self):
        self.ask()
        rules.clock(self.s,700-self.s["minutes"])
        self.w["elapsed"]=700
        with patch("engine.checks.dice",side_effect=[9,8]):
            self.run_turn("我徒步去回声洞入口。")
            self.assertAlmostEqual(self.s["minutes"],720)
            self.assertFalse(self.s["travel"]["hero_last"]["arrived"])
            self.run_turn("我继续走到回声洞入口。")
        self.assertTrue(self.s["travel"]["hero_last"]["arrived"])
        self.assertEqual(set(self.s["mine_approach"]["checks"]),{"0-白天","0-夜晚"})

    def test_party_order_and_other_travel_methods_go_to_the_dm(self):
        self.ask()
        self.assertIsNone(self.run_turn("我要向回声洞前进，绕开小径走山上的捷径。"))
        rules.apply(self.s,[{"op":"create","actor":"companion","name":"杉木","class":"战士","race":"人类","background":"士兵"}])
        self.assertIsNone(self.run_turn("我们出发前往回声洞。"))
        self.assertNotIn("travel",self.s)

    def test_normal_dm_for_other_methods_and_guard_against_unpaid_arrival(self):
        for q in ("我施放法术寻找回声洞。","我跟随向导去回声洞，留意路上的陷阱。"):
            self.assertIsNone(self.run_turn(q))
        ctx=director.context("我从凡达林步行去回声洞。",[],self.s,self.w,[mine.sources()[0][1938]],"")
        self.assertNotIn("私下核对的地理",ctx["终章入口的情报"])
        self.assertFalse(any(h.get("start")==1938 for h in ctx["资料摘录"]))
        with self.assertRaisesRegex(ValueError,"实际取得"):
            mine.validate({"observations":"你知道洞口在凡达林以东十五英里。","location":"凡达林"},ctx,self.s)
        with self.assertRaisesRegex(ValueError,"实际行程"):
            mine.validate({"observations":"你眨眼就已抵达。","location":mine.GOAL},ctx,self.s)
