from copy import deepcopy
import unittest
from unittest.mock import patch

from dm import deepseek
from dm import director
from engine import rules
from engine import spell_material_story as material
from tests.test_aid import party, PLACE


class SpellMaterialStoryTests(unittest.TestCase):
    def setUp(self):
        self.s=party()
        self.op={"op":"cast","spell":"援助术","target":"companion"}
        self.text="我把圣徽托在掌心，让鸣沙听见我小声说“稳住”，接着只给鸣沙施放二环援助术。"
        self.bad="白色的布片在指间一捻，二环的援助术落在鸣沙身上。"

    def test_real_failed_narration_is_rewritten_without_repeating_spell(self):
        prior=deepcopy(self.s)
        with material.record(self.text) as receipt:
            result=rules.apply(self.s,[self.op],user_request=self.text)
        self.assertEqual([r["实际用物"] for r in receipt],["圣徽"])
        ctx={"输入":self.text,"当前地点":PLACE,"近期对话":[],"世界档案":[],"玩家选择的路线":"沿用",
             "权威角色与战局":prior,"资料摘录":[]}
        fine="灯芯托起圣徽向鸣沙低声说了句“稳住”。"
        drafts=[{"location":PLACE,"observations":text,"minutes":0,"memories":[]} for text in (self.bad,fine)]
        prompts=[]
        def answer(_,data,**kwargs):
            if kwargs.get("stage")=="结算复核":
                return {"ok":True,"issues":""}
            prompts.append(deepcopy(data));return drafts[len(prompts)-1]
        with patch.object(deepseek,"ask",side_effect=answer):
            scene=director.resolve(ctx,{"ops":[self.op],material.FIELD:receipt},result,[],self.s)
        self.assertEqual(scene["observations"],fine)
        self.assertIn("实际使用圣徽",prompts[1]["修正要求"])
        self.assertEqual(prior["party"]["hero"]["slots"][1]-self.s["party"]["hero"]["slots"][1],1)
        self.assertNotIn("白布",self.s["party"]["hero"]["inventory"])

    def test_actual_chosen_white_cloth_is_allowed_even_with_holy_symbol_available(self):
        hero=self.s["party"]["hero"];hero["inventory"]["白布"]=1
        text="我用白布向同伴施放援助术。"
        with material.record(text) as receipt:
            rules.apply(self.s,[self.op],user_request=text)
        self.assertEqual(receipt[0]["实际用物"],"白布")
        material.validate({"observations":self.bad},receipt)
        self.assertEqual(self.s["party"]["hero"]["inventory"]["白布"],1)

    def test_component_pouch_and_costly_items_do_not_trigger_focus_substitution(self):
        c=self.s["party"]["hero"];c["inventory"]={"材料包":1}
        with material.record("我用材料包。") as receipts:
            rules.apply(self.s,[self.op])
        self.assertEqual(receipts[0]["实际用物"],"材料包")
        material.validate({"observations":self.bad},receipts)
        c=self.s["party"]["hero"];c["inventory"]["100gp珍珠"]=1
        with material.record("我拿出珍珠。") as receipts:
            rules.check_spell_components(c,"法师",{"components":"V、S、M（价值100gp的珍珠）"},"100gp珍珠",consume=True)
        self.assertEqual(receipts,[])

    def test_different_spell_and_remembrance_distinguish_book_from_inventory(self):
        self.op["spell"]="祝福术"
        with material.record("我托起圣徽。") as receipts:
            rules.apply(self.s,[self.op])
        self.assertEqual(receipts[0]["书面材料"],["圣水"])
        material.validate({"observations":"手册里说平常会洒圣水，灯芯此次托起圣徽。"},receipts)
        with self.assertRaisesRegex(ValueError,"圣徽"):
            material.validate({"observations":"灯芯托起圣徽。","memories":[{"text":"灯芯向鸣沙撒圣水。"}]},receipts)

    def test_unowned_player_claim_does_not_create_raw_material(self):
        before=deepcopy(self.s)
        with material.record("我取出白布给同伴施放援助术。"):
            with self.assertRaisesRegex(ValueError,"实际持有"):rules.apply(self.s,[self.op])
        self.assertEqual(self.s,before)

    def test_carrying_a_focus_does_not_override_deliberate_use_of_real_material(self):
        self.s["party"]["hero"]["inventory"]["白布"]=1
        with material.record("我手持圣徽，但用白布施展援助术。") as receipts:
            rules.apply(self.s,[self.op])
        self.assertEqual(receipts[0]["实际用物"],"白布")
        material.validate({"observations":self.bad},receipts)
