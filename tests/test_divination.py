import unittest
from copy import deepcopy
from unittest.mock import patch
import os
from pathlib import Path
import tempfile
import uuid

from dm import campaign
from books import library
from engine import rules
from engine import rules_divination as d
from dm import spell_case
from tools.audit_spell_capabilities import fresh


class DivinationTests(unittest.TestCase):
    def setUp(self):
        self.s=fresh("法师",["侦测魔法","鉴定术","护盾术"])
        c=self.s["party"]["hero"]
        self.s["scene_location"]="废塔";self.s["scene_positions"]={"废塔":{"hero":0}}
        self.ops({"op":"equip","main":"","off":"","shield":False})
        c=self.s["party"]["hero"];c["inventory"].update({"100gp珍珠":1,"猫头鹰羽毛":1,"材料包":1})
        self.ctx={"origin":"废塔","arcane_facts":[]}

    def ops(self,*ops,src=()):
        return rules.apply(self.s,list(ops),src,travel_context=getattr(self,"ctx",None))

    def cast(self,name,**op):return self.ops({"op":"cast","spell":name,**op})

    def c(self):return self.s["party"]["hero"]

    def report(self):return self.s["arcane_history"][-1]["text"]

    def test_aura_needs_separate_action_does_not_disclose_identity(self):
        self.c()["inventory"]["引弹盾"]=1
        self.cast(d.MAGIC,ritual=True)
        self.assertAlmostEqual(self.s["minutes"],10.1)
        self.assertIn("存在其他魔法",self.report());self.assertNotIn("盾",self.report())
        self.ops({"op":"arcane_observe","mode":"aura"})
        self.assertIn("没有可辨认",self.report())
        self.ops({"op":"arcane_observe","mode":"aura","focus":{"holder":"hero","name":"引弹盾"}})
        self.assertIn("灵光",self.report());self.assertIn("未记载学派",self.report());self.assertNotIn("远程武器",self.report())
        self.ops({"op":"end_concentration"})
        with self.assertRaisesRegex(ValueError,"专注"):self.ops({"op":"arcane_observe"})

    def test_barriers_and_range_type_positions_without_identity_or_alignment(self):
        self.s=fresh("牧师",["侦测善恶"])
        self.s.update(scene_location="废塔",scene_positions={"废塔":{"hero":0,"x":30,"y":31,"n":2}})
        self.ops({"op":"equip","main":"","off":"","shield":False},{"op":"spawn","id":"x","monster":"食尸鬼","name":"幕后真凶"},
                 {"op":"spawn","id":"y","monster":"食尸鬼"},{"op":"spawn","id":"n","monster":"地精"})
        self.cast(d.GOOD)
        self.assertIn("30 尺",self.report());self.assertNotIn("31",self.report());self.assertNotIn("地精",self.report())
        self.assertNotIn("凶",self.report());self.assertNotIn("亡灵",self.report())
        for material,thickness in [("石",12),("金属",1),("铅",.001),("木",36),("泥",36)]:
            for inches,detected in [(thickness,False),(thickness/2,material!="铅")]:
                self.ops({"op":"arcane_observe","path":{"x":{"visible":False,"barriers":[{"material":material,"inches":inches}]}}})
                self.assertEqual("30 尺" in self.report(),detected)
        self.ops({"op":"advance","minutes":10})
        self.assertFalse(d.context(self.s))
        with self.assertRaisesRegex(ValueError,"专注"):self.ops({"op":"arcane_observe"})

    def test_detect_elemental_wild_shape_then_lose_signal_on_reversion(self):
        from tests.test_rules import make
        from tests.test_wild_shape import game,take
        self.s=game(10,True)
        make(self.s,"牧师",role="companion",name="明灯",spells=[d.GOOD])
        self.s.update(scene_location="废塔",scene_positions={"废塔":{"hero":25,"companion":0}})
        self.ops({"op":"equip","actor":"companion","main":"","off":"","shield":False})
        take(self.s,"assume",form="土元素")
        self.cast(d.GOOD,actor="companion")
        self.assertIn("25 尺",self.report())
        self.assertNotIn("土元素",self.report())
        take(self.s,"revert")
        self.ops({"op":"arcane_observe","actor":"companion"})
        self.assertNotIn("25 尺",self.report())

    def test_identify_real_item_curse_and_charge_readout_without_attuning(self):
        self.c()["inventory"]["旧盾"]=1
        op={"op":"arcane_clue","kind":"item","holder":"hero","name":"旧盾","identity_source":"dmg:r148-409","source":"M1","quote":"废塔里的旧盾其实是引弹盾。"}
        with self.assertRaisesRegex(ValueError,"原句"):self.ops(op)
        self.ctx["arcane_facts"]=[{"id":"M1","title":"废塔","text":op["quote"]}]
        self.ops(op)
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"持续触及"):self.cast(d.IDENTIFY,object={"name":"旧盾","holder":"hero"})
        self.assertEqual(before,self.s)
        self.cast(d.IDENTIFY,ritual=True,touch_throughout=True,object={"name":"旧盾","holder":"hero"})
        result=self.report()
        self.assertIn("远程武器",result);self.assertIn("需要同调",result)
        for secret in ("诅咒","引弹盾","幕后","转为攻击"):self.assertNotIn(secret,result)
        self.assertFalse(self.c().get("attuned"));self.assertEqual(self.c()["inventory"]["100gp珍珠"],1)
        self.assertEqual(self.s["minutes"],11)
        self.c()["inventory"]["魔法飞弹魔杖"]=1
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"剩余充能"):self.cast(d.IDENTIFY,touch_throughout=True,object={"holder":"hero","name":"魔法飞弹魔杖"})
        self.assertEqual(self.s,before)
        self.c()["item_charges"]={"魔法飞弹魔杖":{"remaining":2,"max":7}}
        self.cast(d.IDENTIFY,touch_throughout=True,object={"holder":"hero","name":"魔法飞弹魔杖"})
        self.assertIn("目前剩余 2 发",self.report());self.assertEqual(self.c()["item_charges"]["魔法飞弹魔杖"]["remaining"],2)

    def test_touch_created_objects_and_effects_on_creatures(self):
        self.c()["inventory"]["刻字石片"]=1
        evidence="废塔的刻字石片由造物术创造。"
        self.ctx["arcane_facts"]=[{"id":"old","text":evidence}]
        self.ops({"op":"arcane_clue","kind":"creation","holder":"hero","name":"刻字石片","source":"old","quote":evidence,"created_by":"造物术"})
        self.cast(d.IDENTIFY,touch_throughout=True,object={"name":"刻字石片","holder":"hero"})
        self.assertIn("创造它的法术是造物术",self.report())
        self.ops({"op":"spawn","id":"g","monster":"地精"});self.s["scene_positions"]["废塔"]["g"]=4
        self.s["enemies"]["g"]["effects"].append({"name":"光之标记","source":"曳光弹","until":20})
        self.cast(d.IDENTIFY,touch_throughout=True,target="g",ritual=True)
        self.assertIn("曳光弹",self.report());self.assertNotIn("阵营",self.report())
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"阻隔"):self.cast(d.IDENTIFY,touch_throughout=True,target="g",ritual=True,path={"g":{"barriers":[{"material":"木","inches":.5}]}})
        self.assertEqual(self.s,before)

    def test_unknown_target_or_components_cannot_create_facts(self):
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"实物"):self.cast(d.IDENTIFY,touch_throughout=True,object={"name":"无中生有的神器","holder":"hero"})
        self.assertEqual(self.s,before)
        self.c()["inventory"]["奇怪石头"]=1
        with self.assertRaisesRegex(ValueError,"具体条目"):self.cast(d.IDENTIFY,touch_throughout=True,object={"name":"奇怪石头","holder":"hero"})
        self.c()["inventory"]["100gp珍珠"]=0
        self.c()["inventory"]["99gp珍珠"]=1
        with self.assertRaisesRegex(ValueError,"100金币"):self.cast(d.IDENTIFY,touch_throughout=True,target="hero")

    def test_campaign_landmark_keeps_measured_position_on_reload(self):
        import json
        ref=library.read("campaign:L1539:1")
        place="城镇广场";name="木质战士雕像"
        self.s["scene_location"]=place
        clue={"op":"arcane_clue","kind":"object","place":place,"name":name,
              "source":ref["id"],"quote":"广场中央略微倾斜地矗立着一座风化的木质战士雕像"}
        self.ops({**clue,"point":[3,0,4],"visible":True},src=[ref])
        self.s=json.loads(json.dumps(self.s))
        self.ops(clue,src=[ref])
        obj=d.anchor(self.s,{"name":name})
        self.assertEqual((obj["point"],obj["visible"],obj["evidence"],obj["quote"]),
                         ([3,0,4],True,ref["id"],clue["quote"]))
        for point in ([True,0,0],[0,1],[0,0,float("inf")]):
            with self.assertRaises(ValueError):self.ops({**clue,"point":point},src=[ref])

    def test_identify_elevated_creature_and_ground_item(self):
        self.ops({"op":"spawn","id":"g","monster":"地精"})
        self.s["ground_items"]=[{"item":"引弹盾","quantity":1,"location":"废塔","position":[3,0,4]}]
        for op,label in (({"target":"g"},"g"),({"object":{"name":"引弹盾"}},"引弹盾")):
            for height,barrier in ((5,False),(4,True),(4,False)):
                point=[3,0,height]
                self.s["scene_positions"]["废塔"]["g"]=point
                self.s["ground_items"][0]["position"]=point
                args=dict(op,ritual=True,touch_throughout=True)
                if barrier:args["path"]={label:{"barriers":[{"material":"木","inches":1}]}}
                if height==5 or barrier:
                    before=deepcopy(self.s)
                    with self.assertRaisesRegex(ValueError,"阻隔|距离"):self.cast(d.IDENTIFY,**args)
                    self.assertEqual(self.s,before)
                else:
                    self.cast(d.IDENTIFY,**args)
                    self.assertEqual(self.s["arcane_history"][-1]["mode"],"identify")

    def test_detect_magic_checks_the_full_thirty_foot_radius(self):
        self.s["ground_items"]=[{"item":"引弹盾","quantity":1,"location":"废塔","position":[18,0,24]}]
        self.cast(d.MAGIC)
        self.assertIn("存在其他魔法",self.report())
        self.s["ground_items"][0]["position"]=[18,0,25]
        self.ops({"op":"arcane_observe","mode":"sense"})
        self.assertIn("未感到其他魔法",self.report())

    def test_native_followup_has_no_open_spell_model_or_secret_narration(self):
        self.c()["inventory"]["引弹盾"]=1
        self.cast(d.MAGIC)
        before=deepcopy(self.s)
        out=self.ops({"op":"arcane_observe","mode":"aura","focus":{"holder":"hero","name":"引弹盾"}})
        with patch("dm.deepseek.ask",side_effect=AssertionError("observation should be source-bound")):
            plan={"ops":[{"op":"arcane_observe","mode":"aura"}]}
            ctx={"当前地点":"废塔","权威角色与战局":before,"资料摘录":[library.read("dmg:r148-409")],"输入":"看看灵光。"}
            frame=campaign.director.resolve(ctx,plan,out,[],self.s)
            self.assertNotIn("诅咒",frame["observations"])
            self.assertNotIn("抗性",frame["observations"])
            self.assertIn("灵光",frame["observations"])
            self.assertTrue(spell_case.has_resolver(d.IDENTIFY))

    def test_identify_honors_selected_components_without_spending_them(self):
        inv=self.c()["inventory"]
        inv.update({"旧石子":1,"99.999gp珍珠":1})
        for kwargs in ({"item":"旧石子"},{"item":"99.999gp珍珠"},
                       {"materials":["100gp珍珠"]},{"materials":["材料包"]},
                       {"materials":["100gp珍珠","借来的猫头鹰羽毛"]}):
            before=deepcopy(self.s)
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                self.cast(d.IDENTIFY,touch_throughout=True,target="hero",ritual=True,**kwargs)
            self.assertEqual(self.s,before)
        before=deepcopy(inv)
        self.cast(d.IDENTIFY,touch_throughout=True,target="hero",ritual=True,materials=["100gp珍珠","材料包"])
        self.assertEqual(self.c()["inventory"],before)

    def test_sanctity_and_mask_are_tied_to_documented_scene_and_spell(self):
        self.s=fresh("牧师",["侦测善恶"])
        self.s.update(scene_location="废塔",scene_positions={"废塔":{"hero":0,"n":12}})
        self.ops({"op":"equip","main":"","off":"","shield":False},{"op":"spawn","id":"n","monster":"地精","name":"苔影"})
        q="废塔的灰色石坛已被亵渎。";self.ctx["arcane_facts"]=[{"id":"M","text":q}]
        self.ops({"op":"arcane_clue","kind":"sanctity","place":"废塔","name":"灰色石坛","point":15,"sanctity":"亵渎","source":"M","quote":q})
        mask="苔影的生物类别被伪装成亡灵。";self.ctx["arcane_facts"].append({"id":"M2","text":mask})
        clue={"op":"arcane_clue","kind":"mask","target":"n","name":"苔影","type":"亡灵","source":"M2","quote":mask}
        with self.assertRaisesRegex(ValueError,"生效"):self.ops(clue)
        self.s["enemies"]["n"]["effects"].append({"name":"涅斯图魔法灵光","source":"涅斯图魔法灵光","until":3})
        self.ops(clue);self.cast(d.GOOD)
        self.assertIn("12 尺",self.report());self.assertIn("15 尺",self.report());self.assertNotIn("苔影",self.report())
        self.ops({"op":"advance","minutes":4})
        self.assertNotIn("12 尺",self.report());self.assertIn("亵渎",self.report())

    def test_real_spell_school_only_after_visible_aura_and_blocking_layer(self):
        self.c()["effects"].append({"name":"守护","source":"护盾术","until":30})
        self.cast(d.MAGIC);self.assertNotIn("防护",self.report())
        self.ops({"op":"arcane_observe","mode":"aura","path":{"hero":{"visible":False,"barriers":[{"material":"木","inches":1}]}}})
        self.assertNotIn("防护",self.report())
        self.ops({"op":"arcane_observe","mode":"aura","path":{"hero":{"visible":True,"barriers":[]}}})
        self.assertIn("防护",self.report())
        self.assertNotIn("护盾术",self.report())

    def test_separate_scene_objects_not_created_in_inventory_and_wrong_mapping_rejected(self):
        q="废塔的台上有一面旧盾。隔壁有人带着引弹盾。"
        op={"op":"arcane_clue","kind":"item","name":"旧盾","place":"废塔","point":3,"visible":True,"identity_source":"dmg:r148-409","source":"M","quote":q}
        self.ctx["arcane_facts"]=[{"id":"M","text":q}]
        with self.assertRaisesRegex(ValueError,"对应"):self.ops(op)
        self.assertNotIn("arcane_objects",self.s)
        q="废塔台上的旧盾其实是引弹盾。";self.ctx["arcane_facts"]=[{"id":"M","text":q}]
        self.ops({**op,"quote":q})
        self.cast(d.IDENTIFY,object={"name":"旧盾"},touch_throughout=True)
        self.assertIn("需要同调",self.report());self.assertNotIn("旧盾",self.c()["inventory"])

    def test_local_chat_checkpoint_reveals_only_observed_aura(self):
        self.c()["inventory"]["旧盾"]=1
        self.s["arcane_items"]={d.item_key(self.c()["id"],"旧盾"):{"source":"dmg:r148-409","evidence":"M1","quote":"废塔旧盾是引弹盾。"}}
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"magic.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w["location"]="废塔"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            def local(system,payload,**kwargs):
                stage=kwargs["stage"]
                if "分流" in stage:return {"mode":"行动","searches":[{"kind":"dmg","q":"引弹盾"}],"recall":"废塔","claims":[]}
                if "裁定" in stage:
                    op={"op":"cast","spell":d.MAGIC,"ritual":True} if "施放" in payload["输入"] else {"op":"arcane_observe","mode":"aura","focus":{"name":"旧盾","holder":"hero"}}
                    return {"ops":[op],"evidence":[{"id":d.REF[d.MAGIC],"quote":"感测到魔法的存在后"}],"risk":"盾背后是诅咒。"}
                raise AssertionError(stage)
            aid=str(uuid.uuid4());text="我以仪式施放侦测魔法。"
            with patch("dm.deepseek.ask",side_effect=local):
                with patch("dm.narration.resolve",side_effect=campaign.deepseek.ModelError("模拟中断")):
                    with self.assertRaisesRegex(campaign.deepseek.ModelError,"模拟中断"):campaign.run(aid,text)
                with campaign.connection() as db:self.assertEqual(db.execute("SELECT stage FROM turns WHERE id=?",(aid,)).fetchone()[0],"rolled")
                result=campaign.run(aid,text);self.assertAlmostEqual(result["minutes"],10.1)
                result=campaign.run(str(uuid.uuid4()),"我用一个动作观察魔法灵光，仔细看自己的旧盾。")
                self.assertAlmostEqual(result["minutes"],10.2)
                msg=result["messages"][-1]
                self.assertIn("旧盾周围有微弱灵光",msg["text"])
                for secret in ("引弹盾","诅咒","远程武器"):self.assertNotIn(secret,campaign.dump(msg))
            with campaign.connection() as db:saved,_=campaign.game(db)
            self.assertEqual([r["mode"] for r in saved["arcane_history"]],["sense","aura"])
            self.assertEqual(saved["party"]["hero"]["inventory"]["旧盾"],1)


if __name__=="__main__":unittest.main()
