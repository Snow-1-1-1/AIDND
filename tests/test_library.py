import unittest
from books import library
from engine.trade import record_offers, trade


class LocalBooks(unittest.TestCase):
    def test_advancement_and_class_tables(self):
        self.assertEqual(library.xp_thresholds(), [
            0,300,900,2700,6500,14000,23000,34000,48000,64000,
            85000,100000,120000,140000,165000,195000,225000,265000,305000,355000])
        for name in "野蛮人 吟游诗人 牧师 德鲁伊 战士 武僧 圣武士 游侠 游荡者 术士 邪术师 法师".split():
            with self.subTest(name=name):
                rows = library.class_rows(name)
                self.assertEqual(len(rows),20)
                for level, row in enumerate(rows,1):
                    self.assertRegex(row,rf"^{level}(st|nd|rd|th)\s+\+{2+(level-1)//4}\s")
        self.assertIn("不屈（三次）",library.class_rows("战士")[16])
        for level, expected in enumerate(
            "2 3 42 43 432 433 4331 4332 43331 43332 433321 433321 4333211 4333211 43332111 43332111 433321111 433331111 433332111 433332211".split()
        ):
            for cls in ("法师","德鲁伊","牧师","术士","吟游诗人"):
                with self.subTest(name=cls,level=level+1):
                    slots = library.class_rows(cls)[level].split()[-9:]
                    self.assertEqual("".join(s for s in slots if s.isdigit()), expected)

    def test_monster_source_and_kill_awards(self):
        goblin = library.monster("goblin")
        self.assertEqual(goblin,library.monster("地精"))
        self.assertEqual((goblin["xp"],goblin["hp"],goblin["ac"],goblin["dex"]), (50,7,15,14))
        self.assertEqual((goblin["damage"],goblin["attack_bonus"]), ("1d6+2",4))
        self.assertEqual(library.monster("Frog")["xp"],0)
        self.assertEqual(library.monster("狼人")["ac"],11)
        self.assertIsNone(library.monster("不存在的自定义数据块"))

    def test_named_lookup_and_citation(self):
        for kind,query,fragment in [("phb","水上行走 Water Walk","施法时间"),
                ("monster","地精","**生命值**"),("campaign","冒险引子","冒险引子"),
                ("phb","长休","Long Rest")]:
            row, = library.search(query,kind,1)
            self.assertEqual(kind,row["kind"])
            self.assertIn(fragment,row["text"])
            self.assertEqual(row, library.entry(row["id"]))
        self.assertEqual([],library.search("!"))
        self.assertEqual([],library.search("地精",[]))
        self.assertIsNone(library.entry("missing"))

    def test_equipment_numbers(self):
        weapons = library.page("phb",149)
        self.assertRegex(weapons,r"匕首 dagger 2 gp 1d4")
        self.assertRegex(weapons,r"巨剑 greatsword 50 gp 2d6")
        armor = library.page("phb",145)
        self.assertRegex(armor,r"链甲 chain mail 75 gp 16 力量 13")
        self.assertRegex(armor,r"盾牌 shield 10 gp \+2")

    def test_campaign_specific_variants(self):
        for name, base, hp in [("耶米克","地精",12),("格罗尔国王","熊地精",45),
                ("斯纳尔","狼",18),("塔戈尔·血剑","大地精",20)]:
            with self.subTest(name=name):
                npc = library.monster(name)
                self.assertEqual(npc["hp"],hp)
                self.assertEqual(npc["xp"],library.monster(base)["xp"])
                self.assertIn("凡戴尔",npc["source"])
        self.assertEqual(library.monster("黑蜘蛛")["xp"],450)
        self.assertEqual(library.monster("缚灵·墨梅斯克")["attack_bonus"],5)

    def test_trade_prices_lots_and_purse(self):
        me = {"name":"秋岚","status":"alive","inventory":{"金币":2}}
        state = {"party":{"hero":me}}
        def exchange(side, name, lots):
            trade(state,{"side":side,"merchant":"集市商人","item":name,"lots":lots},[])
        exchange("buy","盐",1)
        receipt=me["inventory_history"][-1]
        self.assertEqual(receipt["coin_changes"],{"金币":-1,"银币":9,"铜币":5})
        self.assertEqual(receipt["cash_change_cp"],-5)
        me["inventory"]={"金币":2}
        self.assertEqual(library.item("crossbow bolts")["weight_lb"],1.5)
        exchange("buy","弩矢",1)
        self.assertEqual(me["inventory"]["弩矢"],20)
        self.assertEqual(me["inventory"]["金币"],1)
        exchange("sell","弩矢",1)
        self.assertEqual(me["inventory"]["弩矢"],0)
        self.assertEqual(me["inventory"]["银币"],5)
        exchange("buy","盐",2)
        exchange("sell","盐",2)
        self.assertEqual(me["inventory_history"][-1]["cash_change_cp"],10)
        self.assertEqual(me["inventory_history"][-1]["quantity"],-2)
        before = me["inventory"].copy()
        for side,name in [("buy","治疗药水"),("sell","板甲")]:
            with self.assertRaises(ValueError):
                exchange(side,name,1)
            self.assertEqual(before,me["inventory"])

    def test_confirmed_quote_cannot_be_repriced_or_reused(self):
        me = {"id":"mira","name":"秋岚","status":"alive","inventory":{"麻绳":1}}
        state = {"party":{"hero":me}}
        line = "商人说：「这捆麻绳，我愿出四十铜币。」"
        quoted = {"merchant":"商人","item":"麻绳","lots":1,"side":"sell",
                  "amount_cp":40,"witness":line}
        ctx = {"当前地点":"集市"}
        with self.assertRaises(ValueError):
            record_offers(state,{"observations":line,"offers":[{**quoted,"amount_cp":4000}]},ctx)
        record_offers(state,{"observations":line,"offers":[quoted]},ctx)
        offer = state["market_offers"][0]
        acceptance = {"item":"麻绳","merchant":"商人","side":"sell","lots":1,"quote_id":offer["id"]}
        trade(state,acceptance,[])
        self.assertEqual(me["inventory"]["银币"],4)
        self.assertEqual(me["inventory"]["麻绳"],0)
        with self.assertRaises(ValueError):
            trade(state,acceptance,[])
        record_offers(state,{"observations":line,"offers":[quoted]},ctx)
        record_offers(state,{"observations":"动身","location":"旅馆"},ctx)
        self.assertEqual(state["market_offers"],[])

    def test_quote_uses_full_mixed_coin_price(self):
        for join in ("","和","加上"):
            me={"id":"mira","name":"秋岚","status":"alive","inventory":{"麻绳":1}}
            state={"party":{"hero":me}}
            line=f"商人说：「这捆麻绳我出一金币{join}五银币。」"
            row={"item":"麻绳","merchant":"商人","side":"sell","lots":1,"witness":line}
            def quote(amount):
                record_offers(state,{"observations":line,"offers":[{**row,"amount_cp":amount}]},{"当前地点":"集市"})
            for partial in (50,100):
                with self.assertRaises(ValueError):quote(partial)
            quote(150)
            trade(state,{**row,"quote_id":state["market_offers"][0]["id"]},[])
            self.assertEqual(me["inventory_history"][-1]["cash_change_cp"],150)
            self.assertEqual(me["inventory"]["麻绳"],0)

    def test_departed_trader_cannot_redeem_quote_or_switch_merchant(self):
        member={"id":"scout","name":"青枝","status":"alive","inventory":{"麻绳":1}}
        state={"party":{"companion":member},"scene_location":"集市"}
        row={"actor":"companion","item":"麻绳","side":"sell","lots":1,"merchant":"布商"}
        line="布商说：这捆麻绳我出五银币。"
        record_offers(state,{"observations":line,"location":"集市","offers":[{**row,"amount_cp":50,"witness":line}]},{})
        op={**row,"quote_id":state["market_offers"][0]["id"]}
        member.update(travel_location="桥头",travel_separated=True)
        with self.assertRaisesRegex(ValueError,"当前地点"):trade(state,op,[])
        member["travel_location"]="集市"
        with self.assertRaisesRegex(ValueError,"报价"):trade(state,{**op,"merchant":"铁匠"},[])
        self.assertEqual(member["inventory"],{"麻绳":1})
        trade(state,op,[])
        self.assertEqual(member["inventory"]["银币"],5)
        self.assertFalse(state["market_offers"])

    def test_decimal_quote_settles_only_whole_copper(self):
        from engine.trade import _prices
        self.assertEqual(_prices("两捆合计1.5金币加2.5银币"),[175])
        self.assertEqual(_prices("一捆0.5铜币"),[])
        self.assertEqual(_prices("先付0.25金币，取货时再付2银币"),[25,20])

    def test_approximate_market_price_cannot_be_saved(self):
        from engine.trade import _prices
        state={"party":{"hero":{"id":"m","inventory":{"麻绳":1}}}}
        for price in ("两三枚银币","大概三银币","2到3银币","二银币至三银币","三银币左右"):
            line=f"商人说：「麻绳我愿出{price}。」"
            quote=dict(merchant="商人",item="麻绳",lots=1,side="sell",amount_cp=30,witness=line)
            with self.subTest(price=price),self.assertRaises(ValueError):
                record_offers(state,{"observations":line,"offers":[quote]},{"当前地点":"集市"})
            self.assertNotIn("market_offers",state)
        self.assertEqual(_prices("原先估两三枚银币，现在合计二十三枚银币。"),[230])


if __name__ == "__main__":
    unittest.main()
