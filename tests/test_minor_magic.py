import copy
import json
import unittest
from unittest.mock import patch

from books import library
from dm import minor_magic_chat
from engine import rules as r
from engine import rules_minor_magic as m

ROOM="园丁的工坊"
FACTS=["战线5尺处有一扇未上锁的木门。","战线5尺处有一枚体积不到一立方尺的木杯。",
       "战线8尺处有一枚种子。","战线8尺处有一朵鲜花。","战线8尺处有一片叶蕾。",
       "战线5尺处有一支还没点燃的蜡烛。","战线7尺处有一扇已经上锁的铁门。"]
CTX={"origin":ROOM,"web_terrain":FACTS}
JOBS={m.DRUID:"德鲁伊",m.PREST:"法师",m.THAUM:"牧师"}


def create(spell):
    s=r.initial()
    r.apply(s,[{"op":"create","name":"禾青","race":"人类","class":JOBS[spell],"background":"智者","spells":[spell]},
               {"op":"equip","main":"","off":""}])
    s["scene_location"]=ROOM;s["scene_positions"]={ROOM:{"hero":0}}
    return s


def cast(s,spell,mode,**spec):
    return r.apply(s,[{"op":"cast","spell":spell,"utility":{"mode":mode,**spec}}],travel_context=CTX)


class MinorMagic(unittest.TestCase):
    def test_chat_creation_can_choose_one_class_cantrip_and_fill_remaining(self):
        from dm import quick_build
        for name,job in JOBS.items():
            s=r.initial()
            q=f"请为主角「禾青」建卡：种族为人类，职业为{job}，背景为智者。戏法选择{name}。其余按手册快速建卡。"
            ck=quick_build.checkpoint(q,s,{"location":ROOM})
            self.assertTrue(ck and name in ck["state"]["party"]["hero"]["spells"])

    def test_three_distinct_effects_reject_fourth_and_dismiss_one(self):
        s=create(m.PREST)
        cast(s,m.PREST,"mark",subject="木杯",detail="蓝色新月")
        cast(s,m.PREST,"flavor",subject="木杯",detail="薄荷")
        cast(s,m.PREST,"warm",subject="木杯")
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"三个"):cast(s,m.PREST,"chill",subject="木杯")
        self.assertEqual(s,before)
        cast(s,m.PREST,"clean",subject="木杯")
        r.apply(s,[{"op":"minor_dismiss","effect_id":s["minor_effects"][0]["id"]}])
        cast(s,m.PREST,"chill",subject="木杯")
        self.assertEqual(len(s["minor_effects"]),3)
        r.clock(s,60)
        self.assertFalse(s["minor_effects"]);self.assertTrue(next(iter(s["light_objects"].values()))["minor_facts"]["clean"])

    def test_each_spell_geometry_and_real_subject(self):
        for spell,limit in ((m.PREST,10),(m.THAUM,30),(m.DRUID,30)):
            s=create(spell)
            mode="sound" if spell==m.THAUM else "sensory"
            cast(s,spell,mode,point=limit,channel="sound",detail="鸦鸣")
            before=copy.deepcopy(s)
            for spec in ({"point":limit+1},{"point":0,"clear_path":False}):
                with self.assertRaises(ValueError):cast(s,spell,mode,channel="sound",detail="鸦鸣",**spec)
                self.assertEqual(s,before)
        s=create(m.PREST)
        with self.assertRaisesRegex(ValueError,"核实"):cast(s,m.PREST,"clean",subject="虚构的铜壶",point=0)
        with self.assertRaisesRegex(ValueError,"立方尺"):cast(s,m.PREST,"soil",subject="木门")
        with self.assertRaisesRegex(ValueError,"法术没有"):cast(s,m.PREST,"silver",subject="木杯")
        self.assertNotIn("light_objects",s)

    def test_three_druid_growth_choices_and_5_foot_cube(self):
        s=create(m.DRUID)
        for mode,subject in (("bloom","鲜花"),("germinate","种子"),("bud","叶蕾")):
            cast(s,m.DRUID,mode,subject=subject)
        self.assertEqual({r["minor_facts"]["growth"] for r in s["light_objects"].values()},{"绽放","破壳","发芽"})
        with self.assertRaisesRegex(ValueError,"对应"):cast(s,m.DRUID,"bloom",subject="种子")
        with self.assertRaises(ValueError):cast(s,m.DRUID,"sensory",detail="树叶的香味",channel="smell",extent=6)

    def test_forecast_is_world_state_after_sign_ends_and_reload(self):
        s=create(m.DRUID)
        with patch("engine.checks.dice",return_value=20):cast(s,m.DRUID,"forecast")
        days=copy.deepcopy(s["minor_forecasts"]);r.clock(s,.1)
        self.assertFalse(s["minor_effects"])
        with patch("engine.checks.dice",side_effect=AssertionError):cast(s,m.DRUID,"forecast")
        self.assertEqual(days,s["minor_forecasts"])
        self.assertEqual(json.loads(json.dumps(s))["minor_forecasts"],days)
        self.assertIn("未来24小时",s["minor_effects"][0]["text"])
        note={"kind":"event","visible":True,"epoch":1,"source":"本次亲历 · "+ROOM,"time":s["minutes"],"text":"记录员预报未来24小时保持晴朗无风。"}
        with patch("engine.checks.dice",side_effect=AssertionError):
            self.assertIn("晴朗无风",m.forecast(s,ROOM,[],m.weather_reports([note],ROOM,1)))
        self.assertFalse(m.weather_reports([note],ROOM,2))

    def test_unlocked_door_and_flame_after_reload(self):
        s=create(m.THAUM)
        cast(s,m.THAUM,"open",subject="木门")
        s=json.loads(json.dumps(s));cast(s,m.THAUM,"close",subject="木门")
        self.assertFalse(next(iter(s["light_objects"].values()))["minor_facts"]["open"])
        with self.assertRaisesRegex(ValueError,"未上锁"):cast(s,m.THAUM,"open",subject="铁门")
        with self.assertRaisesRegex(ValueError,"已点燃"):cast(s,m.THAUM,"flame",subject="蜡烛",detail="变蓝")
        cast(s,m.THAUM,"voice");cast(s,m.THAUM,"tremor",point=30);cast(s,m.THAUM,"eyes",detail="琥珀色")
        self.assertEqual(len(s["minor_effects"]),3)

    def test_cannot_borrow_a_nearby_objects_position_or_a_stale_unlocked_state(self):
        s=create(m.THAUM)
        ctx={"origin":ROOM,"web_terrain":["战线5尺处有木杯，战线40尺处是一扇未上锁的红门。"]}
        op={"op":"cast","spell":m.THAUM,"utility":{"mode":"open","subject":"红门","point":5}}
        with self.assertRaisesRegex(ValueError,"位置"):r.apply(s,[op],travel_context=ctx)
        op["utility"]["point"]=40
        with self.assertRaisesRegex(ValueError,"超出"):r.apply(s,[op],travel_context=ctx)
        op["utility"].update(subject="木门",point=5)
        ctx["web_terrain"]=[FACTS[0],"战线5尺处的木门已上锁。"]
        with self.assertRaisesRegex(ValueError,"未上锁"):r.apply(s,[op],travel_context=ctx)
        ctx["web_terrain"].append("战线5尺处的木门现在没锁。")
        r.apply(s,[op],travel_context=ctx)
        self.assertTrue(next(iter(s["light_objects"].values()))["minor_facts"]["open"])
        ctx["web_terrain"]=["战线5尺处的铁门被锁得严严实实，旁边的木门没锁。"]
        op["utility"]["subject"]="铁门"
        with self.assertRaisesRegex(ValueError,"未上锁"):r.apply(s,[op],travel_context=ctx)

    def test_candle_torch_remaining_fuel_and_physical_light(self):
        s=create(m.PREST);c=s["party"]["hero"];c["inventory"].update({"蜡烛":1,"火把":1})
        cast(s,m.PREST,"ignite",subject="蜡烛",holder="hero")
        self.assertEqual(r.exploration_magic.illumination(s,5,ROOM),"明亮")
        self.assertEqual(r.exploration_magic.illumination(s,10,ROOM),"微光")
        r.clock(s,10)
        cast(s,m.PREST,"extinguish",subject="点燃的蜡烛",holder="hero")
        self.assertEqual(r.exploration_magic.illumination(s,0,ROOM),"环境光")
        cast(s,m.PREST,"ignite",subject="蜡烛",holder="hero")
        cast(s,m.PREST,"ignite",subject="火把",holder="hero")
        r.clock(s,50)
        self.assertEqual(s["party"]["hero"]["inventory"].get("点燃的蜡烛",0),0)
        self.assertEqual(r.exploration_magic.illumination(s,20,ROOM),"明亮")
        r.clock(s,11);self.assertEqual(r.exploration_magic.illumination(s,0,ROOM),"环境光")

    def marked_rope(self,quantity):
        s=create(m.PREST);c=s["party"]["hero"];c["inventory"]["麻绳"]=quantity
        for b in [c,c["spellbooks"]["法师"]]:
            if "光亮术" not in b["spells"]:b["spells"].append("光亮术")
        cast(s,m.PREST,"mark",subject="麻绳",holder="hero",detail="蓝月")
        return s,s["minor_effects"][0]["object_id"]

    def test_marked_sale_reload_other_town_and_verified_buyback(self):
        s,oid=self.marked_rope(1)
        def trade(side,merchant="条纹商人",**kwargs):return r.apply(s,[{"op":"trade","side":side,"item":"麻绳","merchant":merchant,"lots":1,**kwargs}])
        def glow():return r.apply(s,[{"op":"cast","spell":"光亮术","object":{"id":oid,"extent":1}}])
        def move(place):
            s["scene_location"]=place;s["scene_positions"].setdefault(place,{"hero":0})
        # The rope is coiled and touchable during the original cast.
        glow();self.assertEqual(r.exploration_magic.illumination(s,0,ROOM),"明亮")
        move("货栈");self.assertIn("实收 50",trade("sell")[0]);self.assertEqual(s["party"]["hero"]["inventory"]["麻绳"],0)
        s=json.loads(json.dumps(s))
        for place in ("旅馆",ROOM,"货栈"):
            move(place)
            self.assertFalse(m.context(s,place)["当前现象"])
            self.assertEqual(r.exploration_magic.illumination(s,0,place),"环境光")
            before=copy.deepcopy(s)
            with self.assertRaises(ValueError):glow()
            with self.assertRaises(ValueError):r.apply(s,[{"op":"light_object","mode":"take","object_id":oid}])
            if place!="货栈":
                with self.assertRaises(ValueError):trade("buy",object_id=oid)
            self.assertEqual(s,before)
        with self.assertRaises(ValueError):trade("buy","路过商人",object_id=oid)
        trade("buy");self.assertFalse(m.context(s,"货栈")["当前现象"])
        trade("buy",object_id=oid);move("旅馆")
        self.assertIn("蓝月",m.context(s,"旅馆")["当前现象"][0]["现象"])
        self.assertEqual(r.exploration_magic.illumination(s,0,"旅馆"),"明亮")

    def test_partial_stack_chosen_instance_and_ordinary_sale(self):
        s,oid=self.marked_rope(3)
        op={"op":"trade","side":"sell","item":"麻绳","merchant":"条纹商人","lots":1}
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"有标记"):r.apply(s,[op])
        with self.assertRaisesRegex(ValueError,"普通"):r.apply(s,[{**op,"plain":True,"lots":3}])
        self.assertEqual(s,before)
        r.apply(s,[{**op,"plain":True}]);self.assertEqual(s["party"]["hero"]["inventory"]["麻绳"],2)
        self.assertTrue(m.context(s,ROOM)["当前现象"])
        before=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[{**op,"object_id":"别处的编号"}])
        self.assertEqual(s,before)
        r.apply(s,[{**op,"object_id":oid}]);self.assertEqual(s["party"]["hero"]["inventory"]["麻绳"],1)
        self.assertFalse(m.context(s,ROOM)["当前现象"])

    def test_completely_consumed_mark_and_light_cannot_reappear_on_new_rope(self):
        s,oid=self.marked_rope(1)
        op={"op":"cast","spell":"光亮术","object":{"id":oid,"extent":1}}
        r.apply(s,[op]);r.apply(s,[{"op":"item","item":"麻绳","quantity":-1,"reason":"工坊将最后一捆麻绳彻底烧毁。"}])
        s=json.loads(json.dumps(s))
        self.assertFalse(s["minor_effects"]);self.assertFalse(s["light_sources"])
        self.assertEqual(s["light_objects"][oid]["minor_custody"]["state"],"已消耗")
        r.apply(s,[{"op":"trade","side":"buy","item":"麻绳","merchant":"条纹商人","lots":1}])
        self.assertFalse(m.context(s,ROOM)["当前现象"])
        with self.assertRaises(ValueError):r.apply(s,[op])
        cast(s,m.PREST,"mark",subject="麻绳",holder="hero",detail="红日")
        self.assertNotEqual(s["minor_effects"][0]["object_id"],oid)

    def test_next_turn_trinket_real_and_image_not_pickable(self):
        s=create(m.PREST)
        r.apply(s,[{"op":"spawn","monster":"狼","id":"w"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            r.apply(s,[{"op":"start_combat","actors":["hero","w"],"positions":{"hero":0,"w":30}}])
        cast(s,m.PREST,"trinket",detail="蓝色棋子")
        item=s["minor_effects"][0]["temporary_item"]
        r.apply(s,[{"op":"pickup","item":item}])
        self.assertEqual(s["party"]["hero"]["inventory"].get(item),1)
        r.apply(s,[{"op":"turn"},{"op":"turn"}])
        self.assertIn(item,s["party"]["hero"]["inventory"])
        cast(s,m.PREST,"image",detail="纸鹤")
        r.apply(s,[{"op":"turn"}])
        self.assertNotIn(item,s["party"]["hero"]["inventory"])
        self.assertEqual([f["mode"] for f in s["minor_effects"]],["image"])
        self.assertFalse(s["ground_items"])

    def test_grounded_chat_reads_actual_clause_and_asks_before_unverified_action(self):
        s=create(m.PREST);w={"epoch":0,"location":ROOM,"people":{},"memories":[]}
        with patch("dm.deepseek.ask",return_value={"mode":"mark","subject":"猜想的门","point":0,"detail":"蓝点"}):
            before=copy.deepcopy(s);result=minor_magic_chat.checkpoint("我用魔法伎俩在猜想的门上留蓝点。",s,w,[])
        self.assertIn("核实",result["fixed_reply"]);self.assertEqual(s,before)
        self.assertTrue(any("色斑" in it["quote"] for it in result["evidence"]))
        self.assertIn("你在一个物件",library.read(m.REF[m.PREST])["text"])

    def test_legacy_mark_counts_and_can_be_dismissed_and_recalled_without_a_turn(self):
        s=create(m.PREST);key="铜片/魔法伎俩"
        s["book_bindings"]={key:{"subject":"铜片","name":m.PREST,"source":m.REF[m.PREST],"actor":"hero","place":ROOM,
                                  "consequence":"铜片上的旧圆点","until":60,"start":0}}
        cast(s,m.PREST,"warm",subject="木杯");cast(s,m.PREST,"mark",subject="木门",detail="星")
        with self.assertRaisesRegex(ValueError,"三个"):cast(s,m.PREST,"image",detail="纸飞机")
        w={"location":ROOM,"epoch":0};before=copy.deepcopy(s)
        reply=minor_magic_chat.checkpoint("我的魔法伎俩还有哪些效果？",s,w,[])
        self.assertIn("旧圆点",reply["fixed_reply"]);self.assertEqual(s,before)
        r.apply(s,[{"op":"minor_dismiss","effect_id":"legacy:"+key}])
        self.assertNotIn(key,s["book_bindings"]);self.assertTrue(s["book_history"])
