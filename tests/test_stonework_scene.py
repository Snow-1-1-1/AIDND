import copy
import unittest
from unittest.mock import patch

from dm import director
from engine import rules
from engine import rules_stonecunning
from dm import stonework_scene as scene


PLACE="档案馆门廊"
SIGHT="门廊石座上立着一块石碑，边缘留有凿痕，正面没有署名。"
GUESS="灰炉氏族制作"
BASE="我猜这块石碑是灰炉氏族制作的。我用石中精妙辨认石碑的起源，请做一次公开的智力（历史）检定。"


class StoneworkEvidence(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial()
        rules.apply(self.state,[{"op":"create","name":"苔石","race":"丘陵矮人","class":"战士","background":"士兵"}])
        self.state["scene_location"]=PLACE
        self.op={"op":"check","actor":"hero","ability":"int","skill":"历史","dc":12,"reason":"辨认石碑的起源：灰炉氏族制作"}
        self.ctx={"输入":BASE,"当前地点":PLACE,"当前主角视角编号":0,"权威角色与战局":copy.deepcopy(self.state),"近期对话":[],
                  "世界档案":[{"text":SIGHT,"kind":"event","topic":"石碑","visible":True,"epoch":0,"source":"本次亲历 · "+PLACE}]}

    def roll(self,ops,face=1):
        with patch("engine.checks.dice",return_value=face):
            out=rules.apply(self.state,ops,user_request=self.ctx["输入"])
        return out,self.state["rolls"][:]

    def test_failure_only_adds_failed_check_keeps_actual_local_sight(self):
        for field,v in (("visible",False),("epoch",2),("source","本次亲历 · 另一座门廊"),("witness_ids",{"companion":"别人"})):
            old={**self.ctx["世界档案"][0],"text":"这块石碑是"+GUESS,field:v}
            self.ctx["世界档案"].append(old)
        public,rolls=self.roll([self.op])
        self.assertTrue(rolls[0]["stonecunning"]);self.assertNotIn(GUESS,str(public)+str(rolls))
        plan={"ops":[self.op],"risk":GUESS,"guidance":GUESS}
        with patch("dm.deepseek.ask",side_effect=AssertionError("独立失败不需重述")):
            draft=director.resolve(self.ctx,plan,public,rolls,self.state)
        self.assertIn(SIGHT,draft["observations"]);self.assertNotIn(GUESS,director.narrate(draft,plan["risk"]))
        w=director.fresh_world();w["location"]=PLACE
        director.remember(w,draft,0,"turn")
        self.assertNotIn(GUESS,str(w));self.assertFalse(w["people"])

    def test_compound_keeps_equipment_and_independent_character_response(self):
        self.ctx["输入"]+= "然后我收起自己主手的武器，向老卓道谢。"
        equip={"op":"equip","actor":"hero","main":""}
        with self.assertRaisesRegex(ValueError,"持物"):
            self.roll([self.op])
        public,rolls=self.roll([self.op,equip])
        def rest(ctx,plan,public,rolls,state,people=None):
            self.assertNotIn(GUESS,ctx["输入"])
            self.assertEqual(plan["ops"],[equip]);self.assertFalse(rolls)
            return {"observations":"老卓向你回礼。","memories":[],"location":PLACE,"minutes":2,"canonical_scene":True}
        with patch("dm.deepseek.ask",return_value={"valid":True}):
            draft=scene.resolve(self.ctx,{"ops":[self.op,equip]},public,rolls,self.state,None,rest)
        self.assertFalse(self.state["party"]["hero"]["hands"]["main"])
        self.assertIn("老卓向你回礼",draft["observations"]);self.assertIn("没能辨明",draft["observations"])

    def test_public_success_and_hidden_failure_remain_with_existing_director(self):
        public,rows=self.roll([self.op],20)
        self.assertIsNone(scene.resolve(self.ctx,{"ops":[self.op]},public,rows,self.state,None,None))
        self.state["rolls"].clear()
        public,rows=self.roll([{**self.op,"hidden":True}])
        self.assertFalse(public)
        self.assertIsNone(scene.resolve(self.ctx,{"ops":[self.op]},public,rows,self.state,None,None))

    def test_unsupported_extra_record_is_rejected_before_commit(self):
        from dm import deepseek
        self.ctx["输入"]+="然后我问老卓今天几点关门。"
        public,rolls=self.roll([self.op])
        def rest(*args,**kwargs):
            return {"observations":"老卓向你招手。","npc_updates":[{"name":"老卓","field":"知识","fact":"该石碑是"+GUESS}],"memories":[]}
        with patch.object(deepseek,"ask",return_value={"valid":False}),self.assertRaises(deepseek.ModelError):
            scene.resolve(self.ctx,{"ops":[self.op]},public,rolls,self.state,None,rest)

    def test_rejects_unconditional_lore_but_keeps_records_conditional_on_success(self):
        lore={"op":"ruling","kind":"note","name":"石碑","text":"灰炉氏族制作，年代已有千年"}
        with self.assertRaisesRegex(ValueError,"无条件"):
            scene.guard_plan(self.state,[self.op,lore])
        scene.guard_plan(self.state,[self.op,{**lore,"when":"success"}])
        other=scene.ground_request(self.state,[{**self.op,"reason":"辨认石碑的碑文中记载的王朝史"}],BASE)
        self.assertNotEqual(other[0]["reason"],"辨认石碑的起源")

    def test_real_planner_paraphrases_are_the_same_check(self):
        card=self.state["party"]["hero"]
        for reason in ("观察门廊石座上那块边缘留有凿痕、正面无署名的石碑，辨认其石料与制作工艺是否出自矮人之手",
                       "观察门廊石座上石碑的凿痕与形制，辨认它是否出自矮人之手及其起源"):
            with self.subTest(reason=reason):
                self.assertTrue(rules_stonecunning.applies(card,{**self.op,"reason":reason}))

    def test_recall_only_reports_last_matching_visible_receipt_without_guess_or_reroll(self):
        public,rows=self.roll([self.op])
        actor=self.state["party"]["hero"]
        message={"role":"assistant","witnessed_for":{"hero":actor["id"]},"rolls":public}
        text="我翻看刚才的冒险记录。上次辨认石碑的检定结果是什么？我有证据确定石碑是矮人制作的吗？"
        reply,sources=scene.recall(text,self.state,[message])
        self.assertIn("总计 4",reply);self.assertNotIn("矮人制作",reply)
        self.assertEqual(sources[0]["id"],"phb:p20")
        self.assertIsNone(scene.recall(text+"我重新检查。",self.state,[message]))
        self.assertIsNone(scene.recall(text,self.state,[{**message,"witnessed_for":{"hero":"旧角色"}}]))
        self.assertIsNone(scene.recall(text,self.state,[]))
        self.state["rolls"].append({**rows[0],"success":True})
        self.assertIsNone(scene.recall(text,self.state,[message]))

