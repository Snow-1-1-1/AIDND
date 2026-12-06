import copy
import json
import unittest
from unittest.mock import patch

from dm import director
from dm import handbook_service as handbook
from engine import rules as r
from books.catalog import spell_details
from engine import rules_exploration_magic as magic


class ExplorationMagic(unittest.TestCase):
    def setUp(self):
        self.s=r.initial();self.s["scene_location"]="钟楼"
        for role,job in [("hero","法师"),("companion","牧师")]:
            self.ops({"op":"create","actor":role,"name":role,"class":job,"race":"人类","background":"智者"})
            c=self.card(role);c["level"]=c["class_levels"][job]=9
            known=[s for s in magic.SPELLS if s in r.spells_for(c)]
            for book in (c,c["spellbooks"][job]):
                book["spells"]=known[:];book["prepared"]=known[:]
            c["slots"]=[4,3,3,3,1];c["inventory"].update({"材料包":1,"鹅卵石":1})
            c["hands"]={"main":"","off":""};c.update(armor="",shield=False)
        self.ops({"op":"spawn","id":"g","monster":"地精"})

    def card(self,key="hero"):return r.actor(self.s,key)

    def test_combat_imports_axis_coordinates_without_erasing_height(self):
        positions={"hero":[-5,0,0],"g":[10,0,8]}
        self.s["scene_positions"]={"钟楼":positions}
        start={"op":"start_combat","actors":["hero","g"]}
        with self.assertRaisesRegex(ValueError,"偏离当前战线"):
            self.ops(start)
        self.assertEqual(self.s["scene_positions"]["钟楼"]["g"],[10,0,8])
        positions["g"]=[10,0,0]
        self.ops(start)
        self.assertEqual(r.distance(self.s,"hero","g"),15)

    def test_distance_uses_current_field_and_three_dimensional_scene(self):
        self.s["scene_positions"]={"钟楼":{"hero":[0,0,6],"g":[3,4,18]}}
        battle=self.s["combat"]
        battle.update(active=True,positions={"hero":2,"g":30})
        self.assertEqual(r.distance(self.s,"hero","g"),28)
        battle["active"]=False
        self.assertEqual(r.distance(self.s,"hero","g"),13)
        self.s["scene_location"]="集市"
        self.assertEqual(r.distance(self.s,"hero","g"),0)

    def ops(self,*ops):return r.apply(self.s,list(ops))

    def cast(self,s,actor="hero",**kw):return self.ops({"op":"cast","actor":actor,"spell":s,**kw})

    def lights(self,scene=None):return magic.context(self.s,scene or self.s["scene_location"])["照明"]

    def light(self):
        self.cast("光亮术",object={"name":"鹅卵石","extent":0.2,"holder":"hero"},color="蓝色")
        return self.lights()[0]["物件编号"]

    def use(self,oid,mode,actor="hero",**kw):return self.ops({"op":"light_object","object_id":oid,"mode":mode,"actor":actor,**kw})

    def test_lit_staff_transfers_charge_through_handoff_drop_and_pickup(self):
        item="防护法杖"
        charge={"remaining":3,"max":10,"day":0}
        self.card()["inventory"][item]=1
        self.card()["item_charges"]={item:charge.copy()}
        self.s["scene_positions"]={"钟楼":{"hero":0,"companion":0}}
        self.cast("光亮术",object={"name":item,"extent":5,"holder":"hero"})
        oid=self.lights()[0]["物件编号"]
        self.use(oid,"give",target="companion")
        self.assertNotIn(item,self.card()["item_charges"])
        self.assertEqual(self.card("companion")["item_charges"][item],charge)
        self.use(oid,"drop","companion")
        self.assertNotIn(item,self.card("companion")["item_charges"])
        self.assertEqual(self.s["ground_items"][0]["item_charge"],charge)
        self.use(oid,"take")
        self.assertEqual(self.card()["item_charges"][item],charge)

    def test_sources_and_fixed_radius_through_edges(self):
        for s in magic.SPELLS:
            p=spell_details()[s]["page"]
            self.assertEqual(p,magic.LIGHT[s][2] if s in magic.LIGHT else magic.SPEECH[s][1])
            self.assertEqual(handbook.spell_references(s)[0]["start"],p)
        self.light()
        self.assertEqual([magic.illumination(self.s,d) for d in [0,20,21,40,41]],["明亮","明亮","微光","微光","环境光"])
        self.assertEqual(self.lights()[0]["颜色"],"蓝色")

    def test_largest_dimension_range_and_hostile_bearer(self):
        before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"十尺"):self.cast("光亮术",object={"name":"巨钟","extent":11})
        self.assertEqual(self.s,before)
        with self.assertRaisesRegex(ValueError,"距离"):self.cast("光亮术",point=30,object={"name":"路牌","extent":2})
        with patch("engine.checks.dice",return_value=20):
            self.cast("光亮术",object={"holder":"g","name":"弯刀","extent":3})
        self.assertFalse(self.lights());self.assertTrue(self.s["rolls"][-1]["success"])

    def test_handoff_drop_cover_travel_reload_return_and_expiry(self):
        oid=self.light()
        self.use(oid,"give",target="companion");self.assertEqual(self.lights()[0]["持有人"],"companion")
        self.s["scene_location"]="林缘";self.assertEqual(self.lights()[0]["中心"],"鹅卵石")
        self.use(oid,"drop","companion")
        self.s=json.loads(json.dumps(self.s));self.s["scene_location"]="客栈"
        self.assertFalse(self.lights())
        with self.assertRaisesRegex(ValueError,"触及"):self.use(oid,"take")
        self.s["scene_location"]="林缘";self.assertIsNone(self.lights()[0]["持有人"])
        self.use(oid,"cover",complete=True,opaque=True);self.assertEqual(magic.illumination(self.s,0),"环境光")
        self.use(oid,"uncover");self.use(oid,"take");self.assertEqual(self.lights()[0]["持有人"],"hero")
        self.assertEqual(self.card()["inventory"]["鹅卵石"],1);self.assertEqual(self.card("companion")["inventory"]["鹅卵石"],1)
        self.assertFalse(self.s["ground_items"])
        self.ops({"op":"advance","minutes":60})
        self.assertFalse(self.lights());self.assertEqual(self.s["book_history"][-1]["ended"],60.1)

    def test_concentration_overlap_upcast_cover_and_movement(self):
        self.cast("黑暗术",point=50)
        self.cast("昼明术","companion",point=-26)
        self.assertEqual(self.card()["concentration"],"黑暗术")
        self.cast("昼明术","companion",point=-25)
        self.assertFalse(self.card()["concentration"])
        self.assertEqual([x["法术"] for x in self.lights()],["昼明术","昼明术"])
        self.cast("黑暗术",rank=4,point=50)
        self.assertEqual(magic.illumination(self.s,50),"微光")
        self.assertTrue(self.card()["concentration"])
        self.ops({"op":"end_concentration"})
        self.assertFalse(self.card()["concentration"])

    def test_overlapping_darkness_dispels_covered_light_only_on_uncover(self):
        oid=self.light();self.use(oid,"cover",complete=True,opaque=True)
        self.cast("黑暗术",point=0)
        self.assertEqual(len(self.lights()),2)
        self.use(oid,"uncover")
        self.assertEqual([x["法术"] for x in self.lights()],["黑暗术"])
        with self.assertRaisesRegex(ValueError,"持握"):self.cast("黑暗术",object={"name":"鹅卵石","holder":"hero"})
        self.ops({"op":"equip","main":"鹅卵石"})
        self.cast("黑暗术",object={"name":"鹅卵石","holder":"hero"})
        self.ops({"op":"advance","minutes":10})
        self.assertFalse(self.card()["concentration"]);self.assertFalse(self.lights())

    def test_recast_and_dismiss_individual_caster_only(self):
        self.light();self.cast("光亮术","companion",object={"name":"钟盘","extent":4})
        self.cast("光亮术",target="窗台石子");self.assertEqual({x["中心"] for x in self.lights()},{"窗台石子","钟盘"})
        self.ops({"op":"dismiss_light"});self.assertEqual([x["中心"] for x in self.lights()],["钟盘"])

    def test_approaching_with_a_lit_object_dispels_at_actual_overlap(self):
        self.light();self.cast("黑暗术",point=60)
        self.assertEqual(len(self.lights()),2)
        self.ops({"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":100}})
        self.s["combat"]["index"]=self.s["combat"]["order"].index("hero")
        self.ops({"op":"move","feet":5})
        self.assertEqual([v["法术"] for v in self.lights()],["黑暗术"])
        self.assertEqual(self.card()["inventory"]["鹅卵石"],1)

    def test_darkness_vision_and_actual_spell_attack_action(self):
        self.cast("黑暗术",point=0)
        self.card()["darkvision"]=120
        self.ops({"op":"check","sense":"sight","dc":5,"reason":"辨认记号"})
        self.assertTrue(self.s["rolls"][-1]["automatic"])
        self.card()["choices"]["魔能祈唤"]=["魔能视界"]
        self.assertTrue(magic.dark_line(self.s,"hero"))
        self.card()["choices"]["魔能祈唤"]=["魔鬼视界"]
        self.assertFalse(magic.dark_line(self.s,"hero"))

    def test_sight_checks_trace_to_observed_point_and_invocation_range(self):
        self.cast("黑暗术",point=50)
        def check(point):
            self.ops({"op":"check","skill":"察觉","sense":"视觉","point":point,"dc":10})
            return bool(self.s["rolls"][-1].get("automatic"))
        self.assertFalse(check(-50))
        self.assertTrue(check(50))
        self.card()["choices"]["魔能祈唤"]=["魔鬼视界"]
        self.assertFalse(check(120))
        self.assertTrue(check(121))
        self.s["scene_positions"]={"钟楼":{"hero":0,"g":120}}
        for feet,advantage in ((120,1),(121,0)):
            self.s["scene_positions"]["钟楼"]["g"]=feet
            r.d20(self.s,[],"隔着黑暗的攻击",0,20,attack=True,actor_key="hero",target_key="g")
            self.assertEqual(self.s["rolls"][-1]["advantage"],advantage)

    def test_printed_senses_reach_through_magical_darkness(self):
        self.cast("黑暗术",point=0)
        self.ops({"op":"spawn","id":"bat","monster":"蝙蝠"},{"op":"spawn","id":"angel","monster":"异界神侍"})
        positions=self.s.setdefault("scene_positions",{}).setdefault("钟楼",{})
        positions.update(hero=0,bat=60,angel=120)
        for key,reach,condition in (("bat",60,"耳聋"),("angel",120,"目盲")):
            with self.subTest(key=key):
                self.assertFalse(magic.dark_line(self.s,key,"hero"))
                self.assertTrue(r.conditions.sees_unit(self.s,key,"hero",reach))
                r.d20(self.s,[],"穿过黑暗的攻击",0,20,attack=True,actor_key=key,target_key="hero")
                self.assertEqual(self.s["rolls"][-1]["advantage"],1)
                positions[key]=reach+1
                self.assertTrue(magic.dark_line(self.s,key,"hero"))
                r.d20(self.s,[],"超出感官范围的攻击",0,20,attack=True,actor_key=key,target_key="hero")
                self.assertEqual(self.s["rolls"][-1]["advantage"],0)
                positions[key]=reach
                self.card(key)["conditions"].append(condition)
                self.assertTrue(magic.dark_line(self.s,key,"hero"))

    def test_speech_restrictions_read_rate_ritual_slots_and_touched_target(self):
        slots=self.card()["slots"][:];self.cast("通晓语言",ritual=True)
        self.assertEqual(self.card()["slots"],slots);self.assertAlmostEqual(self.s["minutes"],10.1)
        self.ops({"op":"read_magic","pages":2,"touch":True,"writing":"plain"})
        self.assertAlmostEqual(self.s["minutes"],12.1)
        for kw in [{"touch":False,"writing":"plain"},{"touch":True,"writing":"cipher"},{"touch":True,"writing":"sigil"}]:
            with self.assertRaises(ValueError):self.ops({"op":"read_magic","pages":1,**kw})
        with self.assertRaisesRegex(ValueError,"时间不够"):self.ops({"op":"read_magic","pages":59,"touch":True,"writing":"plain"})
        with self.assertRaises(ValueError):self.cast("通晓语言",target="companion")
        self.cast("巧言术",target="companion")
        scene=magic.context(self.s,"钟楼")
        self.assertTrue(any(z["人物"]=="companion" and "至少懂得一门语言" in z["能力和限制"] for z in scene["交流"]))

    def test_beast_facts_and_limits_delivered_to_director_then_expire(self):
        s=r.initial();r.apply(s,[{"op":"create","class":"德鲁伊","race":"人类","background":"士兵","name":"阿灰","spells":["动物交谈"]}])
        r.apply(s,[{"op":"equip","main":"","off":"","shield":False},{"op":"cast","spell":"动物交谈","ritual":True}])
        ctx=director.context("那头牛昨晚看见了什么？",[],s,director.fresh_world(),[],"")
        fact=ctx["权威角色与战局"]["现场探索法术"]["交流"][0]
        self.assertIn("野兽",fact["能力和限制"]);self.assertIn("前一日",fact["能力和限制"])
        r.clock(s,10);self.assertFalse(magic.context(s,"")["交流"])

    def test_migrate_dated_legacy_object_once_then_visit_after_time_passes(self):
        self.s["book_bindings"]={"窗台石子/光亮术":{"name":"光亮术","subject":"窗台石子","actor":"hero","place":"旅店",
            "source":"phb:p255","start":2,"until":62}}
        self.ops({"op":"advance","minutes":3})
        self.assertFalse(self.lights());self.assertFalse(self.s["book_bindings"])
        self.s=json.loads(json.dumps(self.s));self.s["scene_location"]="旅店"
        self.assertEqual([(x["中心"],x["到期分钟"]) for x in self.lights()],[("窗台石子",62)])
        self.ops({"op":"advance","minutes":60})
        self.assertFalse(self.lights());self.assertEqual(self.s["book_history"][-1]["subject"],"窗台石子")
