from copy import deepcopy
import unittest
from unittest.mock import patch

from dm import director
from engine import rules
from tests.test_rules import make


class CantripPlanningTests(unittest.TestCase):
    def test_explicit_slot_rejects_wrong_spell_and_duplicate_before_commit(self):
        from dm import campaign
        question="我用一个一环契约位对自己施放法师护甲。"
        before=deepcopy(self.s)
        right={"op":"cast","spell":"法师护甲","target":"hero"}
        for casts,reason in (([{**right,"spell":"护盾术"}],"只要求施放一次法师护甲"),([right,right],"只要求施放一次法师护甲"),
                             ([{**right,"actor":"companion"}],"施法者须为 hero"),
                             ([{**right,"target":"archer"}],"受术目标须为 hero"),
                             ([{**right,"targets":["hero","archer"]}],"受术目标须为 hero")):
            with patch("dm.planning.plan_ops",return_value={"ops":casts}) as planner:
                ctx=director.context(question,[],self.s,self.w,[],"")
                with self.assertRaises(campaign.deepseek.ModelError):
                    campaign.apply_plan(ctx,self.s,[],world=self.w)
            self.assertIn(reason,planner.call_args.args[1])
            self.assertEqual(self.s,before)

    def setUp(self):
        s=rules.initial();make(s,"邪术师")
        s.update(scene_location="训练场",scene_positions={"训练场":{"hero":0,"archer":20}})
        rules.apply(s,[{"op":"spawn","id":"archer","name":"持弓地精","monster":"地精"},
                       {"op":"cast","spell":"脆弱诅咒","target":"archer","ability":"wis"}])
        self.s=s;self.w={**director.fresh_world(),"location":"训练场"}
        self.q="我用魔能爆攻击二十尺外的持弓地精。"

    def test_single_target_spell_and_active_modifier_are_both_retrieved(self):
        with patch("dm.deepseek.ask",return_value={"searches":[],"claims":[],"mode":"行动"}):
            hits,hint,_,_=director.look_up(self.q,[],self.s,self.w)
        refs={h["id"] for h in hits}
        self.assertIn(rules.hexes.REF,refs)
        self.assertTrue(any("魔能爆" in h["title"] for h in hits))
        ctx=director.context(self.q,[],self.s,self.w,hits,hint["topic"])
        self.assertEqual(director.targeted_cantrip(self.q,ctx["权威角色与战局"]),("魔能爆","archer"))
        with patch("dm.deepseek.ask",return_value={"ops":[]}) as api:director.plan_ops(ctx)
        self.assertIn(rules.hexes.SCHEMA,api.call_args.args[0])
        self.assertNotIn("scribe: actor",api.call_args.args[0])

    def test_sheet_ritual_routes_with_exact_material_and_actor(self):
        card=make(self.s,"法师","companion",name="云杉")
        item="100gp珍珠"
        q=f"让同伴「云杉」使用法师来源以仪式施放「鉴定术」，使用材料「{item}」。"
        self.s["party"]["hero"]["inventory"][item]=1
        with patch("dm.deepseek.ask",side_effect=AssertionError("按钮草稿无需模型分流")):
            hits,_,missing,required=director.look_up(q,[],self.s,self.w)
            self.assertTrue(any("鉴定术" in h["title"] for h in hits))
            self.assertEqual((missing,required),([item],True))
            card["inventory"][item]=1
            self.assertEqual(director.look_up(q,[],self.s,self.w)[2:],([],True))
        with patch("dm.deepseek.ask",return_value={"mode":"行动"}) as ai:
            director.lookup_hints(q+"然后我问店主它从哪里来。",[],self.s,self.w)
            ai.assert_called_once()

    def test_every_catalog_ritual_reaches_planner_with_its_own_text(self):
        from dm.player_catalog import catalog
        from books.catalog import spell_details
        metadata=spell_details()
        spells=[entry for entry in catalog()["groups"]["spell"] if "仪式" in metadata[entry["name"]]["school"]]
        self.assertEqual(len({entry["source_id"] for entry in spells}),31)
        hero=self.s["party"]["hero"]["name"]
        with patch("dm.deepseek.ask",side_effect=AssertionError("角色卡仪式查书应在本地完成")):
            for entry in spells:
                name=entry["name"]
                with self.subTest(spell=name):
                    q=f"让主角「{hero}」使用{entry['owners'][0]}来源以仪式施放「{name}」。"
                    hits,hints,_,_=director.look_up(q,[],self.s,self.w)
                    ctx=director.context(q,[],self.s,self.w,hits,hints["topic"])
                    excerpts={h["id"]:h for h in ctx["资料摘录"]}
                    self.assertIn(name,excerpts[entry["source_id"]]["text"])
                    self.assertIn("phb:r201-1938",excerpts)

    def test_creative_actions_new_targets_and_invented_ranges_keep_normal_planner(self):
        s=deepcopy(self.s);s["脆弱诅咒标记"]=rules.hexes.context(s)
        for q in (self.q.replace("二十尺","九十尺"),self.q+"命中后就把墙上的锁打开。",
                  "如果它举弓，我再用魔能爆。","我用魔能爆攻击持刀地精。","我用魔能爆攻击持弓地精和它身后的箱子。"):
            with self.subTest(q=q):self.assertIsNone(director.targeted_cantrip(q,s))
        del s["scene_positions"]["训练场"]["archer"]
        self.assertIsNone(director.targeted_cantrip(self.q,s))
        s["scene_positions"]["训练场"]["archer"]=20
        s.pop("脆弱诅咒标记")
        self.assertIsNone(director.targeted_cantrip(self.q,s))

    def test_only_player_turn_and_unique_enemy_name_in_combat(self):
        with patch("engine.checks.dice",side_effect=[20,1]):
            rules.apply(self.s,[{"op":"start_combat","actors":["hero","archer"],"positions":{"hero":0,"archer":20}}])
        self.assertEqual(director.targeted_cantrip(self.q,self.s),("魔能爆","archer"))
        other=deepcopy(self.s);other["enemies"]["another"]=deepcopy(other["enemies"]["archer"])
        self.assertIsNone(director.targeted_cantrip(self.q,other))
        rules.apply(self.s,[{"op":"turn"}])
        self.assertIsNone(director.targeted_cantrip(self.q,self.s))
