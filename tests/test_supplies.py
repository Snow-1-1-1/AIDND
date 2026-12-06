from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from books import library
from engine import rules
from engine import rules_travel as t
from engine import rules_supplies as z


class SuppliesTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        rules.apply(self.s,[{"op":"create","class":"战士","race":"人类","background":"士兵","name":"砾"}])
        self.quote="灰塔沿途有丰富的可食浆果和可饮用的泉水。"
        self.ctx={"origin":"灰塔","routes":[{"id":"scene","title":"灰塔","text":self.quote}],"last_scene":self.quote}
        self.src=z.references("觅食")+[library.read(s) for s in (t.PACE,t.MARCH,t.DIFFICULT,t.RANGER,t.NAV,t.TERRAIN)]

    def card(self,k="hero"):return self.s["party"][k]

    def ops(self,*ops):return rules.apply(self.s,list(ops),self.src,travel_context=self.ctx)

    def provision(self,mode,**data):return self.ops({"op":"provisions","mode":mode,**data})

    def march(self,**options):
        op={"op":"travel","hours":1,"pace":"正常","forage":{"actors":["hero"],"abundance":"充分","quote":self.quote},**options}
        public=self.ops(op)
        self.ctx["origin"]=self.s["travel"]["last"]["location"]
        return public

    def site(self):return self.s.setdefault("supply_sites",{}).setdefault(self.ctx["origin"],{"food":0,"water":0})

    def test_local_tables_and_individual_forage_yield(self):
        pounds,capacity,dcs=z.tables(library._ready)
        self.assertEqual(pounds["微型"],(2,32));self.assertEqual(pounds["超巨型"],(512,8192))
        self.assertEqual(capacity["水袋"],64);self.assertEqual(capacity["瓶子"],24)
        self.assertEqual(dcs,{"充分":10,"有限":15,"稀少":20})
        rules.apply(self.s,[{"op":"create","actor":"companion","class":"游侠","race":"人类","background":"士兵","name":"松","choices":{"偏好地形":["森林"]}}])
        prior=[deepcopy(c["inventory"]) for c in self.s["party"].values()]
        with patch("engine.checks.dice",side_effect=[1,20,2,5]):
            self.march(terrain="森林",forage={"actors":["hero","companion"],"abundance":"充分","quote":self.quote})
        wis=rules.mod(self.card("companion"),"wis")
        self.assertEqual(self.site(),{"food":16*(2+wis),"water":128*(5+wis)})
        self.assertEqual([r["dc"] for r in self.s["rolls"] if "dc" in r],[10,10])
        self.assertEqual(prior,[c["inventory"] for c in self.s["party"].values()])
        self.assertEqual(self.s["travel"]["last"]["watchers"],{"companion":0})

    def test_forage_requires_observation_pace_and_able_worker(self):
        for op in [dict(pace="快速"),dict(navigate="hero"),
                   dict(forage={"actors":["hero"],"abundance":"充分","quote":"我说这里有水有肉"})]:
            before=deepcopy(self.s)
            with self.assertRaises(ValueError):self.march(**op)
            self.assertEqual(before,self.s)
        self.card()["conditions"].append("失能")
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"不能自行"):self.march()
        self.assertEqual(before,self.s)

    def test_wanderer_uses_actual_feature_land_climate_and_daily_limit(self):
        self.s=rules.initial()
        for who,bg in [("hero","化外之民"),("companion","士兵")]:
            rules.apply(self.s,[{"op":"create","actor":who,"class":"战士","race":"人类","background":bg,"name":who}])
        method={"actors":["hero"],"abundance":"充分","quote":self.quote,"wanderer":{"hero":["hero","companion"]}}
        with patch("engine.checks.dice",side_effect=AssertionError("wanderer does not roll")):
            with self.assertRaisesRegex(ValueError,"天气"):self.march(forage=method)
            self.march(forage=method,hot=True)
        self.assertEqual(self.site(),{"food":16,"water":512})
        self.ctx["last_scene"]=self.quote
        with self.assertRaisesRegex(ValueError,"已经用过"):self.march(forage=method)
        self.assertEqual(self.site(),{"food":16,"water":512})

    def test_shared_consumption_uses_owner_stock_and_current_water_source(self):
        self.ops({"op":"create","actor":"companion","class":"战士","race":"人类","background":"士兵","name":"伙伴"})
        self.card()["inventory"]["水袋"]=1;self.card()["inventory"]["口粮"]=1
        self.provision("collect",water_gal=.5,container="水袋",spring=True,source_quote=self.quote)
        self.provision("consume",actor="companion",food="口粮",food_from="hero",food_lb=.5,water="水袋",water_from="hero",water_gal=.5)
        self.assertEqual((self.card()["inventory"][z.RATION_PART],self.card("companion")["nutrition"]["days"]["0"]["water"]),(4,64))
        self.assertNotIn("nutrition",self.card())
        self.card("companion")["travel_separated"]=True;self.card("companion")["travel_location"]="城里"
        with self.assertRaisesRegex(ValueError,"不在当前"):self.provision("consume",actor="companion",food="口粮",food_from="hero",food_lb=.5)
        self.ctx.update(origin="远山",witness_location="灰塔")
        with self.assertRaisesRegex(ValueError,"未找到"):self.provision("collect",water_gal=.5,container="水袋",spring=True,source_quote=self.quote)
        with self.assertRaisesRegex(ValueError,"实际取得"):campaign.reconcile_action_time({"ops":[{"op":"item","item":"口粮","quantity":8}]},"我在林中觅食")

    def test_container_capacity_fractional_shares_and_no_free_rest(self):
        self.site().update(food=16,water=256)
        inv=self.card()["inventory"];inv["水袋"]=1;inv["口粮"]=1
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"容器"):self.provision("collect",container="水袋",food_lb=1,water_gal=1)
        self.assertEqual(before,self.s)
        self.provision("collect",container="水袋",food_lb=.5,water_gal=.5)
        self.assertEqual(self.card()["water_containers"]["水袋"],64)
        self.assertEqual(self.site(),{"food":12,"water":192})
        self.provision("consume",food="口粮",food_lb=.5,water="水袋",water_gal=.25,hot=False)
        self.assertEqual(self.card()["inventory"]["口粮"],0);self.assertEqual(self.card()["inventory"][z.RATION_PART],4)
        self.provision("consume",food="野外食物",food_lb=.5,water="现场",water_gal=.75)
        row=self.card()["nutrition"]["days"]["0"]
        self.assertEqual((row["food"],row["water"]),(8,128))
        self.assertEqual(self.card()["water_containers"]["水袋"],32)
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):self.ops({"op":"rest","kind":"long","meals":{"hero":{"food":"口粮","water":"营地已取饮水","hot":False}}})
        self.assertEqual(before,self.s)
        self.card()["exhaustion"]=2
        self.ops({"op":"rest","kind":"long"})
        self.assertEqual(self.card()["exhaustion"],1)
        self.assertEqual(self.card()["inventory"][z.RATION_PART],4)
        self.assertEqual(self.card()["water_containers"]["水袋"],32)
        self.card()["inventory"]["水袋"]=0
        self.ops({"op":"advance","minutes":1})
        self.assertFalse(self.card()["water_containers"])

    def test_half_water_hot_day_and_double_exhaustion_only_once(self):
        self.provision("begin",hot=True)
        self.site().update(food=40,water=500)
        self.provision("consume",food="现场",food_lb=1,water="现场",water_gal=1)
        with patch("engine.checks.dice",return_value=1):
            self.ops({"op":"advance","minutes":1440})
        c=self.card()
        self.assertEqual(c["exhaustion"],1);self.assertEqual(c["nutrition"]["locked"],1)
        self.assertEqual([r["dc"] for r in self.s["rolls"] if "dc" in r],[15])
        self.provision("climate",hot=False)
        self.provision("consume",food="现场",food_lb=1,water="现场",water_gal=.25)
        self.ops({"op":"advance","minutes":1440})
        self.assertEqual(self.card()["exhaustion"],3)
        z.service(self.s,[]);self.assertEqual(self.card()["exhaustion"],3)
        rules.conditions.change_fatigue(self.s,"hero",-2,[]);self.assertEqual(self.card()["exhaustion"],3)
        self.provision("climate",hot=False)
        self.provision("consume",food="现场",food_lb=1,water="现场",water_gal=1)
        self.assertEqual(self.card()["nutrition"]["locked"],0)
        self.ops({"op":"rest","kind":"long"});self.assertEqual(self.card()["exhaustion"],2)

    def test_hunger_half_days_and_normal_food_reset_per_person(self):
        self.card()["abilities"]["con"]=6
        self.provision("begin",hot=False)
        self.site().update(food=32,water=700)
        for i,f in enumerate([0,.5,.5,1]):
            if i:self.provision("climate",hot=False)
            self.provision("consume",food="现场",food_lb=f,water="现场",water_gal=1)
            self.ops({"op":"advance","minutes":1440})
            self.assertEqual(self.card()["nutrition"]["hunger"],[1,1.5,2,0][i])
            self.assertEqual(rules.conditions.fatigue(self.card()),[0,0,1,1][i])

    def test_unsettled_climate_and_no_retroactive_food(self):
        self.provision("begin")
        self.site().update(food=24,water=512)
        self.provision("consume",food="现场",food_lb=.5,water="现场",water_gal=.75)
        self.ops({"op":"advance","minutes":1440})
        self.assertEqual(self.card()["nutrition"]["next"],0)
        self.provision("consume",food="现场",food_lb=1,water="现场",water_gal=2)
        self.provision("climate",day=0,hot=True)
        c=self.card()
        self.assertEqual(c["nutrition"]["next"],1);self.assertEqual(c["nutrition"]["days"]["0"]["food"],4)
        self.assertEqual((c["exhaustion"],c["nutrition"]["locked"]),(1,0))
        with self.assertRaisesRegex(ValueError,"已结算"):self.provision("climate",day=0,hot=False)

    def test_partial_day_top_up_and_late_table_ruling_after_sqlite_reload(self):
        self.provision("begin",hot=False);self.site().update(food=64,water=512)
        self.provision("consume",food="现场",food_lb=.75,water="现场",water_gal=.75)
        self.ops({"op":"advance","minutes":1200})
        self.provision("consume",food="现场",food_lb=.25,water="现场",water_gal=.25)
        self.ops({"op":"advance","minutes":240})
        self.assertEqual(self.card()["nutrition"]["next"],1)
        self.provision("climate",hot=False)
        self.provision("consume",food="现场",food_lb=.75,water="现场",water_gal=.75)
        self.ops({"op":"advance","minutes":1440})
        self.assertEqual(self.card()["nutrition"]["next"],1)
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,AIDM_SAVE=str(Path(d)/"daily.sqlite3")):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(self.s),))
            with campaign.connection() as db:self.s,_=campaign.game(db)
            # Other actions are still playable while the previous day awaits a ruling.
            self.ops({"op":"advance","minutes":10})
            before=deepcopy(self.s)
            with self.assertRaisesRegex(ValueError,"相邻"):self.provision("assess",day=1,food_grade="空腹",ruling="本桌按空腹折算。")
            self.assertEqual(self.s,before)
            with patch("engine.checks.dice",return_value=1):
                self.provision("assess",day=1,food_grade="半份",water_grade="半份",ruling="这一天两项实得四分之三份，本桌均按半份折算。")
            c=self.card();row=c["nutrition"]["days"]["1"]
            self.assertEqual((row["food"],row["water"],row["levels"],c["nutrition"]["hunger"]),(6,96,1,.5))
            self.assertEqual(row["rulings"][0]["water_gal"],.75)
            with self.assertRaisesRegex(ValueError,"已结算"):self.provision("assess",day=1,water_grade="全份",ruling="本桌改为全份。")
            self.assertEqual(c["exhaustion"],1)

    def test_purchased_rations_use_original_coin_and_pack_records(self):
        from engine import trade as library_trade
        inv=self.card()["inventory"];inv["金币"]=2;inv["口粮"]=0
        def wallet():return sum(self.card()["inventory"].get(name,0)*value for name,value in library_trade.COINS.items())
        before=wallet()
        self.ops({"op":"trade","side":"buy","merchant":"营地商人","item":"口粮","lots":1})
        self.assertEqual(wallet(),before-50)
        self.provision("consume",food="口粮",food_lb=.5)
        self.assertEqual(wallet(),before-50)
        self.assertEqual(self.card()["inventory"][z.RATION_PART],4)
        self.assertEqual(self.card()["inventory_history"][-1]["cash_change_cp"],-50)

    def test_offline_chat_sqlite_retry_no_duplicate_yield_or_water(self):
        text="我们正常步行一小时，沿路觅食，把一磅食物和半加仑水装入已有的水袋。"
        self.card()["inventory"]["水袋"]=1
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,AIDM_SAVE=str(Path(d)/"forage.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w["location"]="灰塔"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
                db.execute("INSERT INTO turns(id,input,stage,message,epoch) VALUES(?,?,'done',?,?)",("prev","环顾四周",campaign.dump({"role":"assistant","text":self.quote}),0))
            resumed=False
            def local(system,payload,**kwargs):
                nonlocal resumed
                stage=kwargs["stage"]
                if "分流" in stage:return {"mode":"行动","searches":[],"claims":[],"recall":"灰塔"}
                if "裁定" in stage:
                    return {"ops":[{"op":"travel","hours":1,"pace":"正常","forage":{"actors":["hero"],"abundance":"充分","quote":self.quote}},
                                   {"op":"provisions","mode":"collect","food_lb":1,"water_gal":.5,"container":"水袋"}],
                            "evidence":[{"id":t.PACE,"quote":"正常 300 尺 3 里 24 里"},{"id":z.YIELD,"quote":"充分来源 10"},{"id":z.CAPACITY,"quote":"水袋 waterskin 4 品脱液体"}]}
                if "场景与记忆" in stage:
                    if not resumed:
                        resumed=True
                        raise campaign.deepseek.ModelError("离线模拟在骰结果持久化后中断")
                    return {"observations":"你把采到的食物包好，装满水袋之后停下来。","location":"路边","minutes":60,"memories":[],"offers":[]}
                if "核" in stage:return {"ok":True}
                raise AssertionError(stage)
            with patch("dm.deepseek.ask",side_effect=local),patch("engine.checks.dice",side_effect=[20,3,4]) as dice:
                aid=str(uuid.uuid4())
                with self.assertRaisesRegex(campaign.deepseek.ModelError,"中断"):campaign.run(aid,text)
                with campaign.connection() as db:
                    self.assertEqual(db.execute("SELECT stage FROM turns WHERE id=?",(aid,)).fetchone()[0],"rolled")
                first=campaign.run(aid,text);again=campaign.run(aid,text)
                self.assertEqual(first["minutes"],60);self.assertEqual(again["minutes"],60);self.assertEqual(dice.call_count,3)
            with campaign.connection() as db:s,w=campaign.game(db)
            c=s["party"]["hero"];site=s["supply_sites"][w["location"]];wis=rules.mod(c,"wis")
            self.assertEqual(c["water_containers"]["水袋"],64);self.assertEqual(c["inventory"][z.FOOD_ITEM],8)
            self.assertEqual(site["water"],128*(4+wis)-64);self.assertEqual(site["food"],8*(3+wis)-8)


if __name__=="__main__":unittest.main()
