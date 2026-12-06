"""Capability-selected protocol contracts, independent of player phrasing."""
import unittest
from unittest.mock import patch

from dm import deepseek, director
from engine import rules
from tests.test_rules import make


class DynamicSchemaTests(unittest.TestCase):
    def test_exploration_and_combat_budget(self):
        state=rules.initial()
        make(state,"战士")
        make(state,"法师","companion")
        for active in (False, True):
            state["combat"]["active"]=active
            guide=rules.schema(state)
            self.assertLessEqual(len(guide),8500)
            self.assertEqual("start_combat(" in guide,active)
            for unrelated in ("震慑拳","荒野形态","完全复生术","roll_abilities("):
                self.assertNotIn(unrelated,guide)
            self.assertIn("回气",guide)
            self.assertIn("奥术回想",guide)

    def test_unlock_levels(self):
        for job,level,name in (("武僧",7,"心如止水"),("武僧",5,"震慑拳"),("野蛮人",1,"狂暴"),
                               ("圣武士",1,"圣疗"),("德鲁伊",2,"荒野形态"),("吟游诗人",1,"诗人激励")):
            with self.subTest(job=job,feature=name):
                card={"class_levels":{job:level}}
                self.assertIn(name,rules.schema({"party":{"hero":card}}))
                card["class_levels"][job]-=1
                self.assertNotIn(name,rules.schema({"party":{"hero":card}}))

    def test_spell_sources_and_sheet(self):
        fields={"高等复原术":"cast.cure","任意门":"willing_targets","放逐术":"targets","蛛网术":"anchor_quote",
                "剑刃护壁":"diameter","沉默术":"沉默术","法师之手":"法师之手","无声幻影":"image_interact",
                "神莓术":"神莓术","获得魔宠":"获得魔宠"}
        for name,field in fields.items():
            for from_book in (True,False):
                with self.subTest(spell=name,from_book=from_book):
                    card={"spells":[] if from_book else [name]}
                    ctx={"输入":"照刚才说的办。","权威角色与战局":{"party":{"hero":card}},
                         "资料摘录":[{"title":"玩家手册 · "+name}] if from_book else []}
                    with patch.object(deepseek,"ask",return_value={"ops":[]}) as ask:director.plan_ops(ctx)
                    self.assertIn(field,ask.call_args.args[0])

    def test_each_registered_spell_can_be_selected(self):
        from engine.protocols import SPELL_CONTRACTS, SPELL_SOURCES
        for name, guide in SPELL_CONTRACTS.items():
            with self.subTest(spell=name):
                self.assertIn(guide,rules.schema({"party":{"hero":{"spells":[name]}}}))
                self.assertIn(guide,rules.schema({"party":{"hero":{}}},sources=[{"title":name}]))
        for ref,name in SPELL_SOURCES.items():
            with self.subTest(ref=ref):
                self.assertIn(SPELL_CONTRACTS[name],rules.schema({"party":{"hero":{}}},sources=[{"id":ref}]))

    def test_structured_action_choices_survive_replanning(self):
        from engine.plan_contracts import validate
        match={"op":"cast","spell":"酸液飞溅","actor":"hero"}
        action={"op":"cast","spell":"酸液飞溅","targets":["one","two"]}
        validate([action],[{"match":match,"count":1}])
        with self.assertRaisesRegex(ValueError,"targets"):
            validate([action,action],[{"match":match,"count":1}])
        short={"op":"rest","kind":"short"}
        constraints=[{"match":short,"fields":{"song_of_rest":"companion"}}]
        with self.assertRaisesRegex(ValueError,"rest.song_of_rest"):
            validate([short],constraints)
        validate([{**short,"song_of_rest":"companion"}],constraints)

    def test_initiative_boundary_only_before_combat(self):
        state={"party":{"hero":{}}}
        self.assertNotIn("本批只提交",rules.schema(state))
        self.assertIn("本批只提交",rules.schema(state,{"protocol_intents":["combat"]}))
        state["combat"]={"active":True}
        guide=rules.schema(state)
        self.assertIn("start_combat(",guide)
        self.assertNotIn("本批只提交",guide)

    def test_individual_spell_contracts(self):
        from engine import rules_forms, rules_mobility, rules_images, rules_minor_magic, rules_exploration_magic
        for module in (rules_forms,rules_mobility,rules_images,rules_minor_magic,rules_exploration_magic):
            for spell,contract in module.CONTRACTS.items():
                with self.subTest(spell=spell):
                    guide=rules.schema({"party":{"hero":{"spells":[spell]}}})
                    self.assertIn(contract,guide)
                    for sibling in module.CONTRACTS.keys()-{spell}:
                        self.assertNotIn(sibling,guide)
