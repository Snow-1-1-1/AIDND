import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from adventures.lost_mine import adventure_delivery as delivery
from adventures.lost_mine import adventure_road as road
from benches import bench_road
from dm import campaign
from dm import director
from books import library
from engine import trade as library_trade
from engine import rules
from engine import rules_travel


class BarthenDeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, AIDM_SAVE=str(Path(tmp.name)/"test.sqlite3"))
        env.start()
        self.addCleanup(env.stop)
        def road_choice(system,payload,*,stage,**kwargs):
            if stage=="现场行动识别":return {"method":"other"}
            self.assertEqual(stage,"护送行动意图")
            if payload["phase"]=="formation":
                self.assertIn("驾车",payload["input"])
                return {"intent":"depart","positions":{"hero":"driver","companion":"front"}}
            return {"intent":"other"}
        self.offline = patch("dm.deepseek.ask",side_effect=road_choice)
        self.offline.start()
        self.addCleanup(self.offline.stop)
        campaign.init()
        self.state = rules.initial()
        for key, name in [("hero", "蕨"), ("companion", "卢卡")]:
            rules.apply(self.state, [dict(op="create", actor=key, name=name,
                        race="人类", background="士兵", **{"class": "战士"})])
        self.world = {**director.fresh_world(), "location": "无冬城",
                      "story": [{"id": "campaign:L122", "time": 0, "location": "无冬城", "cause": "刚铎交车托付给队员护送。"}]}
        self.save()

    def save(self):
        with campaign.connection() as db:
            db.execute("update game set state=?,world=? where id=1",
                       (campaign.dump(self.state), campaign.dump(self.world)))

    def say(self, words, identifier=None):
        ret = campaign.run(identifier or str(uuid.uuid4()), words)
        with campaign.connection() as db:
            self.state, self.world = campaign.game(db)
        self.assertEqual(ret["messages"][-1]["stats"]["calls"], 0)
        return ret["messages"][-1]["text"]

    def bend(self):
        self.say(bench_road.DRIVE)
        self.assertIn("pending_departure",self.state)
        self.say("我驾车，卢卡在车前探路。")
    def arrive(self): self.say("我们绕过路障，继续驾着货车前往凡达林。")
    def visit(self): self.say("我去巴森补给店。")
    def purse(self): return {k: c["inventory"]["金币"] for k, c in self.state["party"].items()}

    def test_chat_custody_and_per_escort_receipt_once_across_revisit(self):
        before = self.purse()
        self.bend()
        start = self.state["minutes"]
        self.arrive()
        self.assertEqual((self.state["minutes"]-start, self.world["location"]), (240, delivery.TOWN))
        self.assertFalse(self.state["combat"].get("active"))
        self.visit()
        self.assertEqual(delivery.ledger(self.state)["owner"], delivery.EMPLOYER)
        action = str(uuid.uuid4())
        words = "我把刚铎托付的货车和补给交给巴森。"
        reply = self.say(words, action)
        self.assertIn("每人十枚金币", reply)
        self.assertEqual(self.say(words, action), reply)
        self.assertIn("已", self.say(words))
        self.assertEqual(self.purse(), {k: n+10 for k, n in before.items()})
        rec = delivery.ledger(self.state)
        self.assertEqual((rec["owner"], rec["cargo"], set(rec["paid"].values())),
                         (delivery.MERCHANT, "delivered", {10}))
        self.assertEqual(len(rec["paid"]), 2)
        self.assertFalse(road.entrusted_wagon("货车", "我驾着货车", self.state, self.world))
        self.say("我离开巴森补给店，回到主街。")
        self.assertIn("认出你", self.say("我回到巴森补给店。"))
        self.assertIn("已", self.say("请巴森复述当初的护送报酬。"))
        self.assertIn(delivery.MERCHANT, self.world["people"])
        self.assertNotIn("涅兹纳尔", str(campaign.snapshot()))
        self.assertEqual(self.purse(), {k: n+10 for k, n in before.items()})
        self.say("我买一捆麻绳。")
        spent=self.purse()
        self.assertLess(spent["hero"],before["hero"]+10)
        self.say("我离开巴森补给店，回到主街。")
        reply=self.say("我的护送报酬是谁付的？")
        self.assertIn("领取了 10 金币",reply)
        self.assertIn(delivery.MERCHANT,reply)
        self.assertEqual(self.purse(),spent)
        for card in campaign.snapshot()["party"].values():
            history=card["equipment_view"]["history"]
            receipt,=[entry for entry in history if "护送费" in entry["source"]]
            self.assertEqual((receipt["item"],receipt["quantity"],receipt["cash_change_cp"]),("金币",10,1000))

    def test_parked_at_bend_elsewhere_cannot_be_claimed_as_delivery(self):
        before = self.purse()
        self.bend()
        self.say("我把货车留在这里。")
        self.assertIn("没有", self.say("我们驾着货车去凡达林。"))
        self.say("我们绕过死马，步行去凡达林。")
        self.visit()
        self.assertIn("登记", self.say("我取回之前留下的货车。"))
        self.assertIn("当面接收", self.say("我向巴森交货。"))
        self.assertIn("账目", self.say("我谎称已经交过货。"))
        self.assertEqual(self.purse(), before)
        self.assertEqual((delivery.ledger(self.state)["custody"], delivery.ledger(
            self.state)["location"]), ("parked", road.SITE))
        self.assertEqual(delivery.ledger(self.state)["paid"], {})

    def test_lost_or_damaged_cargo_and_replacement_escort(self):
        self.bend()
        self.say("我把货车停在这里。")
        self.say("我取回货车。")
        self.arrive()
        self.visit()
        rec = delivery.ledger(self.state)
        delivery.observe(self.state, {"当前地点": delivery.SHOP}, {
                         "observations": "车上的面粉被搬空了。", "location": delivery.SHOP})
        self.assertEqual(rec["cargo"], "altered")
        self.assertFalse(delivery.payment(self.state, delivery.SHOP)[1])
        rec.update(custody="stolen", cargo="missing", location="")
        self.assertFalse(delivery.payment(self.state, delivery.SHOP)[1])
        rec.update(custody="escorting", cargo="intact", location=delivery.SHOP)
        self.state["party"]["companion"]["id"] = "new-person"
        before = self.purse()
        scene, out = delivery.payment(self.state, delivery.SHOP)
        self.assertTrue(out)
        self.assertNotIn("卢卡", scene)
        self.assertEqual(self.purse(), {**before, "hero": before["hero"]+10})

    def test_partial_normal_travel_shares_balance_with_local_arrival(self):
        self.bend()
        refs = [library.read(source) for source in (rules_travel.PACE, rules_travel.MARCH)]
        op = {"op": "travel", "hours": 1, "destination": "凡达林", "pace": "正常", "transport": "货车"}
        rules.apply(self.state, [op], refs, travel_context={
                    "origin": road.SITE, "road_hook": True, "request": "我先驾着货车往凡达林走一小时。"})
        place = self.state["travel"]["hero_last"]["location"]
        self.assertEqual(self.state["barthen_road"], {"place": place, "left": 9})
        self.assertEqual(delivery.ledger(self.state)["location"], place)
        self.world.update(location=place, elapsed=self.state["minutes"])
        self.save()
        now = self.state["minutes"]
        self.say("我把货车停在路边。")
        self.assertEqual(delivery.ledger(self.state)["custody"],"parked")
        self.say("我取回之前停在这里的货车。")
        self.assertTrue(delivery.wagon_here(self.state,place))
        self.assertEqual(self.state["barthen_road"],{"place":place,"left":9})
        self.assertEqual(delivery.ledger(self.state)["paid"],{})
        self.say("我继续驾着货车前往凡达林。")
        self.assertEqual(self.state["minutes"]-now, 180)
        self.assertEqual(delivery.ledger(self.state)["location"], delivery.TOWN)

    def test_shop_stock_and_no_creative_request_is_autocompleted(self):
        self.bend()
        self.arrive()
        self.visit()
        self.assertIsNone(delivery.checkpoint("我先打听老板的来历，再决定要不要交货。", self.state, self.world, "uncommitted"))
        self.assertIn("武器和护甲", self.say("我向巴森买一把长剑。"))
        self.assertIn("超过二十五", self.say("我买一本法术书。"))
        actor = self.state["party"]["hero"]
        qty = actor["inventory"].get("麻绳", 0)
        wallet=campaign.snapshot()["party"]["hero"]["equipment_view"]["wallet_cp"]
        purchase=str(uuid.uuid4())
        request="我买一捆麻绳。"
        receipt=self.say(request,purchase)
        self.assertIn("已与",receipt)
        self.assertEqual(self.say(request,purchase),receipt)
        card=campaign.snapshot()["party"]["hero"]
        self.assertEqual(card["inventory"].get("麻绳"),qty+1)
        self.assertEqual(card["equipment_view"]["wallet_cp"],wallet-100)
        self.say(request)
        card=campaign.snapshot()["party"]["hero"]
        self.assertEqual(card["inventory"].get("麻绳"),qty+2)
        self.assertEqual(card["equipment_view"]["wallet_cp"],wallet-200)
        with self.assertRaises(ValueError):
            rules.apply(self.state, [dict(op="trade", item="长剑", side="buy", merchant=delivery.MERCHANT)])
        with self.assertRaises(ValueError):
            delivery.guard_plan(self.state, [dict(op="item", item="金币", quantity=100, reason="护送报酬")], {
                                "当前地点": delivery.SHOP, "输入": "我声称交过货。"})

    def test_departed_escort_cannot_be_added_at_the_counter(self):
        self.bend()
        refs = [library.read(x) for x in (rules_travel.PACE, rules_travel.MARCH)]
        ctx = {"road_hook": True, "origin": road.SITE, "request": "同伴留在弯道。我自己驾着货车进凡达林。"}
        rules.apply(self.state, [{"op": "travel", "transport": "货车", "party": ["hero"],
                    "destination": "凡达林", "pace": "正常", "hours": 4}], refs, travel_context=ctx)
        self.assertEqual(self.state["party"]["companion"]["travel_location"], road.SITE)
        delivery._move(self.state, delivery.TOWN, delivery.SHOP, True)
        self.state["party"]["companion"].update(travel_location=delivery.SHOP, travel_separated=False)
        before = self.purse()
        self.assertTrue(delivery.payment(self.state, delivery.SHOP)[1])
        self.assertEqual(self.purse(), {**before, "hero": before["hero"]+10})

    def test_real_quote_and_stock_follow_actual_seller(self):
        self.bend()
        self.arrive()
        self.visit()
        witness="艾尔玛·巴森说：“这捆麻绳只收八枚银币。”"
        offer={"actor":"hero","side":"buy","item":"麻绳","lots":1,"amount_cp":80,"merchant":delivery.MERCHANT,"witness":witness}
        library_trade.record_offers(self.state,{"observations":witness,"location":delivery.SHOP,"offers":[offer]},
                                    {"输入":"这捆麻绳多少钱？","当前地点":delivery.SHOP})
        self.assertIsNone(delivery.checkpoint("我买一捆麻绳。",self.state,self.world,"later"))
        receipt=rules.apply(self.state,[{"op":"trade","item":"麻绳","side":"buy","merchant":delivery.MERCHANT,
                                         "quote_id":self.state["market_offers"][0]["id"]}])
        self.assertIn("80 铜币",receipt[0])

    def test_actual_robbery_revokes_asset_and_quoted_claim_does_not(self):
        self.bend()
        delivery.observe(self.state, {"当前地点": road.SITE}, {"observations": "他声称：“货车被抢走了。”"})
        self.assertTrue(delivery.wagon_here(self.state, road.SITE))
        road.execute("approach", self.state, self.world)
        for card in self.state["party"].values():
            card.update(status="stable", hp=0, wakes_at=self.state["minutes"]+60)
        self.assertTrue(road.defeat(self.state, []))
        self.assertEqual(delivery.ledger(self.state)["custody"], "stolen")
        self.assertFalse(delivery.payment(self.state, delivery.SHOP)[1])
