import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dm import campaign
from books import library
from engine import trade as library_trade
from engine import rules as r
from engine import rules_goodberry as b
from engine import rules_supplies as food
from engine import rules_travel as travel
from benches.bench_goodberry import PLACE,setup


class GoodberryTests(unittest.TestCase):
    def setUp(self):
        self.s=setup()

    def card(self,k="hero"):return r.actor(self.s,k)
    def go(self,*ops):return r.apply(self.s,list(ops))
    def cast(self,n=10,**args):return self.go({"op":"cast","spell":b.NAME,"quantity":n,**args})
    def berry(self,mode,**op):return self.go({"op":"berry","mode":mode,**op})
    def count(self,c,item=b.ITEM):return c["inventory"].get(item,0)

    def test_local_header_material_maximum_no_upcast_bonus_no_concentration(self):
        src=library.read(b.REF)["text"]
        self.assertTrue(all(x in src for x in ("槲寄生","至多 10","24 小时","动作吃下","1 点生命值")))
        before=copy.deepcopy(self.s)
        for bad in (11,-1,2.5,True):
            with self.assertRaises(ValueError):self.cast(bad)
            self.assertEqual(self.s,before)
        with self.assertRaises(ValueError):self.cast(3,target="companion")
        c=self.card();c["inventory"].pop("德鲁伊法器",None);c["slots"]=[2,1]
        with self.assertRaises(ValueError):self.cast(4,item="槲寄生")
        c["inventory"]["槲寄生"]=1;c.update(concentration="祝福术",concentration_until=99)
        cast_start=self.s["minutes"]
        self.cast(rank=2,item="槲寄生")
        c=self.card()
        self.assertEqual((self.count(c),c["slots"],c["concentration"],c["inventory"]["槲寄生"]),(10,[2,0],"祝福术",1))
        self.assertAlmostEqual(self.s["minutes"]-cast_start,.1)
        self.assertEqual(c["goodberry_batches"][0]["expires"],round(self.s["minutes"]+1440,2))
        self.cast(0,item="槲寄生")
        self.assertEqual((self.count(self.card()),len(self.card()["goodberry_batches"])),(10,1))

    def test_batches_move_oldest_first_and_expiry_keeps_inert_physical_fruit(self):
        self.cast(4);r.clock(self.s,60);self.cast(5)
        batches=copy.deepcopy(self.card()["goodberry_batches"])
        self.berry("give",target="companion",quantity=6)
        self.assertEqual([(v["id"],v["quantity"]) for v in self.card("companion")["goodberry_batches"]],
                         [(batches[0]["id"],4),(batches[1]["id"],2)])
        r.clock(self.s,batches[0]["expires"]-self.s["minutes"])
        c=self.card("companion")
        self.assertEqual((self.count(c),self.count(c,b.STALE),self.count(self.card())),(2,4,3))
        self.berry("eat",actor="companion")
        r.clock(self.s,61)
        self.assertEqual((self.count(self.card("companion")),self.count(self.card("companion"),b.STALE),self.count(self.card(),b.STALE)),(0,5,3))
        with self.assertRaises(ValueError):self.berry("eat",actor="companion")

    def test_hp_caps_inability_to_heal_and_no_feeding_fallen(self):
        self.cast(4);self.berry("give",target="companion",quantity=2)
        c=self.card("companion");hp=c["hp"]
        c["effects"].append({"name":"冻寒之触","until":5,"source":"冻寒之触"})
        self.berry("eat",actor="companion")
        self.assertEqual(self.card("companion")["hp"],hp)
        self.assertIn("goodberry_food_at",self.card("companion")["nutrition"]["days"]["0"])
        maxhp=self.card()["max_hp"];lines=self.berry("eat")
        self.assertEqual(self.card()["hp"],maxhp);self.assertIn("实际恢复0点","".join(lines))
        self.card("companion").update(hp=0,status="dying")
        for op in ({"op":"berry","mode":"eat","target":"companion"},{"op":"berry","mode":"eat","actor":"companion"}):
            before=copy.deepcopy(self.s)
            with self.assertRaises(ValueError):self.go(op)
            self.assertEqual(self.s,before)

    def test_action_distance_and_invalid_batch_roll_back(self):
        self.cast(6)
        self.s["scene_positions"][PLACE]["companion"]=15
        with self.assertRaisesRegex(ValueError,"5尺"):self.berry("give",target="companion",quantity=2)
        self.go({"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","companion","g"],"positions":{"hero":0,"companion":5,"g":50}})
        self.s["combat"].update(order=["hero","companion","g"],index=0)
        before=copy.deepcopy(self.s)
        with self.assertRaises(ValueError):self.berry("give",target="companion",quantity=7)
        self.assertEqual(before,self.s)
        self.berry("give",target="companion",quantity=2)
        self.berry("eat")
        self.assertEqual(self.s["combat"]["budgets"]["hero"]["action"],0)
        with self.assertRaises(ValueError):self.berry("eat")
        self.go({"op":"turn"});self.berry("eat",actor="companion")
        self.assertEqual(self.s["combat"]["budgets"]["companion"]["action"],0)

    def test_same_day_not_banked_or_drunk_and_long_rest_uses_real_water(self):
        self.cast(3)
        ctx={"origin":PLACE};src=food.references("饮食")
        self.go({"op":"provisions","mode":"begin","hot":False})
        c=self.card();c["inventory"]["水袋"]=2;c["water_containers"]={"水袋":128}
        n=c["inventory"]["口粮"]
        self.berry("eat");self.berry("eat")
        row=self.card()["nutrition"]["days"]["0"]
        self.assertEqual((row["food"],row["water"]),(0,0))
        self.assertFalse(food.nourished(self.card(),row))
        r.apply(self.s,[{"op":"rest","kind":"long","meals":{"hero":{"water":"水袋","water_gal":1,"hot":False}}}],src,travel_context=ctx)
        c=self.card();row=c["nutrition"]["days"]["0"]
        self.assertEqual((c["inventory"]["口粮"],row["water"],c["water_containers"].get("水袋",0)),(n,128,0))
        r.clock(self.s,1440-self.s["minutes"]+.3)
        self.assertEqual(c["nutrition"]["hunger"],0)
        r.clock(self.s,1440)
        self.assertEqual(c["nutrition"]["hunger"],1)
        self.assertEqual(r.conditions.fatigue(c),1)

    def test_wilderness_travel_foraging_and_water_remain_separate(self):
        self.cast(2);self.berry("eat");c=self.card();n=c["inventory"]["口粮"]
        quote="树屋周边的林地里有充分的可食浆果和泉水。"
        ctx={"origin":PLACE,"routes":[{"id":"scene","title":PLACE,"text":quote}],"last_scene":quote}
        src=food.references("觅食")+[library.read(s) for s in (travel.PACE,travel.MARCH,travel.DIFFICULT,travel.RANGER,travel.NAV,travel.TERRAIN)]
        op={"op":"travel","minutes":60,"pace":"正常","terrain":"森林","party":["hero"],"hot":False,
            "forage":{"actors":["hero"],"abundance":"充分","quote":quote}}
        with patch("engine.checks.dice",return_value=1):r.apply(self.s,[op],src,travel_context=ctx)
        c=self.card();self.assertTrue(c["nutrition"]["active"])
        r.clock(self.s,1440)
        self.assertEqual((c["nutrition"]["hunger"],r.conditions.fatigue(c),c["inventory"]["口粮"]),(0,1,n))

    def test_ground_pickup_and_actual_estate_preserve_lot_across_sqlite(self):
        self.cast(4);lot=self.card()["goodberry_batches"][0]["id"]
        self.berry("drop",quantity=2)
        self.s["scene_positions"][PLACE]["companion"]=6
        with self.assertRaises(ValueError):self.go({"op":"pickup","actor":"companion","item":b.ITEM})
        self.s["scene_positions"][PLACE]["companion"]=5
        self.go({"op":"pickup","actor":"companion","item":b.ITEM})
        a=self.card();a["status"]="dead";a["hp"]=0
        self.go({"op":"recover","actor":"companion","from_id":a["id"],"item":b.ITEM,"quantity":1,"reason":"在树屋接过其背包"})
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"test.sqlite3")):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(self.s),))
            with campaign.connection() as db:self.s,_=campaign.game(db)
        self.assertEqual(self.card("companion")["goodberry_batches"][0]["id"],lot)
        r.clock(self.s,1440)
        self.assertEqual(self.count(self.card("companion"),b.STALE),2)
        self.assertEqual((self.s["ground_items"][0]["item"],self.s["ground_items"][0]["quantity"]),(b.STALE,1))

    def quote(self,side,n=2,cp=6):
        witness=f"这{n}枚神莓，我{'收' if side=='sell' else '卖'}，总共{cp}枚铜币。"
        draft={"observations":"塔林说：“"+witness+"”","location":PLACE,
               "offers":[{"merchant":"塔林","item":b.ITEM,"lots":n,"side":side,"amount_cp":cp,"witness":witness}]}
        library_trade.record_offers(self.s,draft,{"当前地点":PLACE,"输入":"谈谈这些神莓。"})
        return self.s["market_offers"][-1]["id"]

    def trade(self,side,n=2,**kw):
        return self.go({"op":"trade","side":side,"merchant":"塔林","item":b.ITEM,"lots":n,**kw})

    def test_buyer_needs_real_active_stock_and_witnessed_price(self):
        self.cast(3);money=library_trade.balance(self.card()["inventory"])
        with self.assertRaises(ValueError):self.trade("sell")
        with self.assertRaises(ValueError):self.quote("buy")
        with self.assertRaises(ValueError):self.trade("buy")
        self.trade("sell",quote_id=self.quote("sell"))
        self.assertEqual((self.count(self.card()),library_trade.balance(self.card()["inventory"])),(1,money+6))
        shop=b.shop(self.s,PLACE,"塔林");lot=shop["goodberry_batches"][0]["id"]
        self.trade("buy",1,quote_id=self.quote("buy",1,4))
        c=self.card();self.assertEqual((self.count(c),library_trade.balance(c["inventory"])),(2,money+2))
        self.assertEqual(c["goodberry_batches"][0]["id"],lot)
        r.clock(self.s,1440)
        self.assertEqual(self.count(b.shop(self.s,PLACE,"塔林"),b.STALE),1)
        with self.assertRaises(ValueError):self.quote("buy",1,4)

    def test_old_unproven_stock_and_generic_effects_do_not_create_valid_berries(self):
        self.card()["inventory"][b.ITEM]=24
        self.go({"op":"advance","minutes":0})
        self.assertEqual(self.count(self.card(),b.UNCERTAIN),24)
        self.assertEqual(self.count(self.card()),0)
        for op in ({"op":"berry","mode":"eat"},{"op":"item","item":b.ITEM,"quantity":8,"reason":"玩家声称拥有"},
                   {"op":"ruling","kind":"healing","source":b.REF},{"op":"use","name":"吃一枚神莓"}):
            before=copy.deepcopy(self.s)
            with self.assertRaises(ValueError):self.go(op)
            self.assertEqual(before,self.s)

    def test_fresh_fruit_survives_meld_and_dropped_fruit_still_expires(self):
        self.card()["xp"]=300;self.go({"op":"level","subclass":"月亮结社"})
        self.cast(4);lot=self.card()["goodberry_batches"][0]["id"]
        self.berry("give",target="companion",quantity=2)
        self.go({"op":"spawn","id":"wolf","monster":"狼"})
        self.go({"op":"wild_shape","target":"wolf"})
        self.assertEqual(self.count(self.card()),0)
        with self.assertRaises(ValueError):self.berry("eat")
        self.berry("give",actor="companion",target="hero",quantity=1)
        self.berry("eat")
        self.go({"op":"wild_shape","mode":"revert"})
        self.assertEqual((self.count(self.card()),self.card()["goodberry_batches"][0]["id"]),(2,lot))
        self.go({"op":"wild_shape","form":"狼","gear":{b.ITEM:"drop"}})
        row=next(e for e in self.s["ground_items"] if e["item"]==b.ITEM)
        self.assertEqual((row["quantity"],row["goodberry_batches"][0]["id"]),(2,lot))
        self.go({"op":"wild_shape","mode":"revert"})
        r.clock(self.s,1440);self.assertEqual(self.s["ground_items"][-1]["item"],b.STALE)
        self.assertEqual(self.count(self.card()),0)

    def test_invalid_trade_quotes_and_player_specified_cast_count(self):
        before=copy.deepcopy(self.s)
        with self.assertRaises(ValueError):
            r.apply(self.s,[{"op":"cast","spell":b.NAME}],user_request="我只创造六枚神莓。")
        self.assertEqual(before,self.s)
        self.cast(4)
        for who,line,qty in (("塔林","听说有人肯出6枚铜币买两枚神莓。",2),
                             ("塔林","这2枚神莓，我收，总共6枚铜币。",3),
                             ("你","这2枚神莓，我收，总共6枚铜币。",2)):
            scene={"observations":who+"说：“"+line+"”","location":PLACE,"offers":[{"merchant":"塔林","item":b.ITEM,
                  "lots":qty,"side":"sell","amount_cp":6,"witness":line}]}
            with self.assertRaises(ValueError):library_trade.record_offers(self.s,scene,{"当前地点":PLACE,"输入":"卖神莓"})
        token=self.quote("sell")
        with self.assertRaises(ValueError):
            self.go({"op":"trade","side":"sell","item":b.ITEM,"merchant":"假买家","lots":2,"quote_id":token})
        self.assertEqual(self.count(self.card()),4)

    def test_nutrition_through_next_morning_without_prepaying_second_full_day(self):
        self.go({"op":"provisions","mode":"begin","hot":False})
        r.clock(self.s,1380)
        self.cast(1);self.berry("eat")
        c=self.card();r.clock(self.s,180)
        n=c["nutrition"];row=food.day(n,food.index(n,self.s["minutes"]))
        row.update(water=128,hot=False)
        self.assertTrue(food.nourished(c,row,self.s["minutes"]))
        r.clock(self.s,1440)
        self.assertEqual(n["hunger"],1)


if __name__=="__main__":unittest.main()
