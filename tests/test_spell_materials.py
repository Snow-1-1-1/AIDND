import unittest

from tools import audit_spell_capabilities as audit
from engine import rules
from books.catalog import spell_details


class SpellMaterials(unittest.TestCase):
    def test_prices_compare_full_amount_and_denomination(self):
        card = audit.fresh("法师")["party"]["hero"]
        for label, valid in (("0.500gp", False), ("49.999金币", False),
                             ("-50gp", False), ("4,99银币", False),
                             ("500银币", True), ("5PP", True), ("50.01金币", True)):
            item = label + "象牙板"
            with self.subTest(label=label):
                card["inventory"][item] = 4
                card["inventory"]["250gp熏香"] = 1
                for check in (lambda: rules.material(card,item,50),
                              lambda: rules.mixed_materials.apply(card,"通晓传奇",["250gp熏香",item],False)):
                    if valid:
                        check()
                    else:
                        with self.assertRaises(ValueError):
                            check()

    def test_legend_lore_cast_requires_four_ivory_strips_before_spending(self):
        from copy import deepcopy

        spell = "通晓传奇"
        state = audit.fresh("法师")
        for _ in range(7):
            audit.level(state)
        state = audit.build({("法师", 9): state}, "法师", 5, spell)
        card = state["party"]["hero"]
        card["inventory"]["50gp象牙板"] = 3
        cast = {"op": "cast", "spell": spell, "materials": list(audit.MIXED[spell])}
        before = deepcopy(state)
        with self.assertRaises(ValueError):
            rules.apply(state, [cast])
        self.assertEqual(state, before)

        state["party"]["hero"]["inventory"]["50gp象牙板"] = 4
        rules.apply(state, [cast])
        card = state["party"]["hero"]
        self.assertEqual(card["inventory"]["50gp象牙板"], 4)
        self.assertEqual(card["inventory"]["250gp熏香"], 0)
        self.assertEqual(sum(card["slots"]), sum(before["party"]["hero"]["slots"]) - 1)
        self.assertEqual(state["minutes"] - before["minutes"], 10)

    def test_protection_touch_checks_geometry_before_spending_holy_water(self):
        from copy import deepcopy
        from tests.test_rules import make
        state=rules.initial()
        make(state,"牧师",spells=["防护善恶"])
        make(state,"战士",role="companion",name="明灯")
        card=rules.actor(state,"hero")
        card["inventory"]["圣水"]=1
        rules.build.equip_hands(card,{"main":"圣水","off":""})
        state.update(scene_location="林地",scene_positions={"林地":{"hero":0}})
        op={"op":"cast","spell":"防护善恶","targets":["companion"],"ward_type":"元素生物",
            "item":"圣水","willing_targets":["companion"]}
        for position,cover in ((None,"none"),([0,4,4],"none"),([0,3,4],"total")):
            if position:state["scene_positions"]["林地"]["companion"]=position
            before=deepcopy(state)
            with self.assertRaises(ValueError):rules.apply(state,[{**op,"cover":cover}])
            self.assertEqual(before,state)
        rules.apply(state,[op])
        self.assertEqual(rules.actor(state,"hero")["inventory"]["圣水"],0)
        self.assertTrue(any(e.get("ward_type")=="元素生物" for e in rules.actor(state,"companion")["effects"]))

    def test_light_material_requires_an_available_hand_even_with_war_caster(self):
        from engine import rules_armor
        from dm import player_catalog
        state=audit.fresh("法师")
        c=state["party"]["hero"]
        c["feats"].append("战地施法者")
        c["hands"]={"main":"匕首","off":"匕首"}
        c["inventory"]["匕首"]=2
        c["inventory"]["材料包"]=1
        meta=spell_details()["光亮术"]
        with self.assertRaisesRegex(ValueError,"取用施法材料"):
            rules.check_spell_components(c,"法师",meta,None,spell="光亮术")
        c["hands"]["off"]=""
        rules.check_spell_components(c,"法师",meta,None,spell="光亮术")
        c["inventory"]["奥术法器"]=1
        receipt=rules_armor.checkpoint("我将奥术法器换至副手。",state,{"location":"旅店"})
        self.assertIn("phb:r203-385",receipt["plan"]["citations"])
        c=state["party"]["hero"]
        self.assertEqual(c["hands"]["off"],"奥术法器")
        gear=player_catalog.view(c)["equipment_view"]
        self.assertTrue(next(it for it in gear["items"] if it["name"]=="奥术法器")["casting_gear"])
        rules.check_spell_components(c,"法师",meta,None,spell="光亮术")

    def test_named_foci_equip_and_match_spell_source(self):
        from dm import player_catalog
        from engine import rules_armor
        for owner,items in (("德鲁伊",rules.DRUID_FOCI),("牧师",rules.HOLY_FOCI),("法师",rules.ARCANE_FOCI)):
            for item in items:
                with self.subTest(owner=owner,item=item):
                    state=audit.fresh(owner)
                    c=state["party"]["hero"]
                    c["inventory"].update({item:1,"匕首":1})
                    c["hands"]={"main":"匕首","off":""}
                    rules_armor.checkpoint(f"我将{item}换至副手。",state,{"location":"旅店"})
                    c=state["party"]["hero"]
                    self.assertEqual(c["hands"]["off"],item)
                    gear=player_catalog.view(c)["equipment_view"]["items"]
                    self.assertTrue(next(row for row in gear if row["name"]==item)["casting_gear"])
                    meta=spell_details()["光亮术"]
                    rules.check_spell_components(c,owner,meta,None,consume=True,spell="光亮术")
                    with self.assertRaises(ValueError):
                        rules.check_spell_components(c,"游侠",meta,None,consume=True,spell="光亮术")

    def test_priced_chinese_currency_and_thousands_separator(self):
        c=audit.fresh("法师")["party"]["hero"]
        c["inventory"]["1,000gp钻石"]=1
        rules.material(c,"1,000gp钻石",1000)
        c["inventory"]["24金币熏香和祭品"]=1
        with self.assertRaisesRegex(ValueError,"25 gp"):
            rules.check_spell_components(c,"牧师",spell_details()["预言术"],"24金币熏香和祭品")

    def test_all_mixed_sets_require_reusable_part_and_spend_only_consumables(self):
        for name,kit in audit.MIXED.items():
            c=audit.fresh("法师")["party"]["hero"];c["inventory"].update(kit)
            kept=list(kit)[-1]
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError,"材料"):
                    rules.check_spell_components(c,"法师",spell_details()[name],None,consume=True,spell=name,materials=list(kit)[:-1])
                self.assertTrue(all(c["inventory"][item]==qty for item,qty in kit.items()))
                start=len(c.get("inventory_history",[]))
                rules.check_spell_components(c,"法师",spell_details()[name],None,consume=True,spell=name)
                receipts=c["inventory_history"][start:]
                self.assertEqual({row["item"]:row["quantity"] for row in receipts},{item:-q for item,q in kit.items() if item!=kept})
                self.assertTrue(all(row["source"]==name+"消耗材料" for row in receipts))
                self.assertEqual({item:c["inventory"][item] for item in kit},{item:q if item==kept else 0 for item,q in kit.items()})

    def test_unpriced_consumable_is_an_actual_inventory_item(self):
        c=audit.fresh("法师")["party"]["hero"]
        meta=spell_details()["防护善恶"]
        c["inventory"]["材料包"]=1
        with self.assertRaisesRegex(ValueError,"消耗"):
            rules.check_spell_components(c,"法师",meta,None,consume=True)
        c["inventory"]["圣水"]=1
        rules.build.equip_hands(c,{"main":"圣水","off":""})
        rules.check_spell_components(c,"法师",meta,"圣水",consume=True)
        self.assertEqual(c["inventory"]["圣水"],0)
        self.assertEqual(c["hands"]["main"],"")

