import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid
from copy import deepcopy
from unittest.mock import patch

from dm import campaign
from dm import director
from books import library
from engine import rules
from engine import rules_images as image
from dm import spell_case


def wizard(level=1,sub=None,minor=True):
    s=rules.initial();s["scene_location"]="谷仓"
    init={"op":"create","name":"纸鸢","class":"法师","race":"人类","background":"智者","spells":[image.SILENT]+([image.MINOR] if minor else []),"prepared":[image.SILENT]}
    rules.apply(s,[init])
    for n in range(2,level+1):
        c=s["party"]["hero"];c["xp"]=library.xp_thresholds()[n-1]
        op={"op":"level","asi":sorted(c["abilities"],key=c["abilities"].get)[:2]}
        if n==2:op["subclass"]=sub or "防护学派"
        if n==5:op["spells"]=c["spells"]+[image.MAJOR,image.DISPEL]
        rules.apply(s,[op])
    if level>=5:
        rules.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":[image.SILENT,image.MAJOR,image.DISPEL]}])
    rules.apply(s,[{"op":"equip","main":"","off":"","shield":False}])
    s["party"]["hero"]["inventory"]["材料包"]=1
    return s


def cast(spell,form="object",name="假木箱",point=5,extent=3,rank=None,**options):
    data={"name":name,"form":form,"point":point,"visible":True,**options}
    if form!="sound":data["extent"]=extent
    return {"op":"cast","spell":spell,"illusion":data,**({"rank":rank} if rank is not None else {})}


def latest(s):
    return list(s["images"].values())[-1]


def operation(s,mode,actor="hero",ident=None,**kwargs):
    return rules.apply(s,[{"op":"image_interact","mode":mode,"illusion_id":ident or latest(s)["id"],"actor":actor,**kwargs}])


class ImageTests(unittest.TestCase):
    def test_minor_image_spoken_distances_and_requested_form(self):
        state=wizard()
        state["scene_positions"]={"谷仓":{"hero":10}}
        for description,point in (("坡边二十尺处",30),("弯道对面坡上，距阿吟约25尺",35)):
            rules.apply(state,[cast(image.MINOR,point=description,extent="边长五尺")])
            self.assertEqual(latest(state)["point"],point)
        for field,value in (("point","坡边"),("point","十尺或二十尺"),("extent","很大")):
            with self.assertRaisesRegex(ValueError,r"illusion\."+field):
                rules.apply(state,[cast(image.MINOR,**{field:value})])
        self.assertIn("object/sound/creature",image.CONTRACTS[image.MINOR])
        with self.assertRaisesRegex(image.ImpossibleImage,"第260页"):
            rules.apply(state,[cast(image.MINOR,form="creature",name="晃动的人影",point="坡边")])

    def test_minor_creature_rejection_precedes_extra_field_validation(self):
        with self.assertRaisesRegex(image.ImpossibleImage,"第260页"):
            rules.apply(wizard(),[cast(image.MINOR,form="creature",name="人影",details="来回晃动")])

    def test_minor_sound_replacement_observers_and_long_range_audibility(self):
        s=wizard();rules.apply(s,[cast(image.MINOR,form="sound",name="分三段的敲门声",point=30)])
        e=latest(s);self.assertEqual(e["senses"]["sound"],"分三段的敲门声");self.assertFalse(s["party"]["hero"]["concentration"])
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}]);s["scene_positions"]={"谷仓":{"g":0,"hero":0}}
        with self.assertRaisesRegex(ValueError,"感知"):operation(s,"observe","g")
        self.assertEqual(operation(s,"observe","g",audible=True),[]);self.assertNotIn("g",latest(s)["recognized"])
        with self.assertRaisesRegex(ValueError,"声音"):operation(s,"touch","g")
        with self.assertRaisesRegex(ValueError,"移动"):operation(s,"move",point=10)
        with patch("engine.checks.dice",return_value=20):operation(s,"investigate","g",audible=True)
        self.assertIn("g",latest(s)["recognized"])
        old=e["id"];rules.apply(s,[cast(image.MINOR)]);self.assertNotIn(old,s["images"])
        self.assertNotIn("g",latest(s)["recognized"])
        operation(s,"dismiss");self.assertFalse(s["images"])

    def test_illegal_casts_rollback_slots_time_and_prior_concentration(self):
        s=wizard(5);rules.apply(s,[cast(image.SILENT)])
        for op in [cast(image.MINOR,form="creature"),cast(image.MINOR,sound="兽吼"),cast(image.MINOR,extent=5.1),
                   cast(image.SILENT,sound="钟声"),cast(image.SILENT,extent=16),cast(image.SILENT,point=61),
                   cast(image.MAJOR,smell="使人中毒"),cast(image.MAJOR,extent=21),cast(image.MAJOR,point=3,visible=False),cast(image.MINOR,clear_path=False),
                   {**cast(image.MAJOR),"damage":"1d6"},{**cast(image.SILENT),"target":"hero"}]:
            before=deepcopy(s)
            with self.subTest(op=op):
                with self.assertRaises(ValueError):rules.apply(s,[op])
                self.assertEqual(s,before)
        s["party"]["hero"]["conditions"].append("目盲")
        with self.assertRaisesRegex(ValueError,"看见"):rules.apply(s,[cast(image.SILENT)])

    def test_creature_specific_touch_dc_and_combat_actions(self):
        s=wizard()
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"},{"op":"spawn","id":"h","monster":"地精"},
                       {"op":"start_combat","actors":["hero","g","h"],"positions":{"hero":0,"g":5,"h":10}}])
        def turn(k):
            s["combat"]["index"]=s["combat"]["order"].index(k)
            s["combat"]["budgets"][k]=rules.budget_for(rules.actor(s,k))
        turn("hero");rules.apply(s,[cast(image.SILENT,form="creature",name="青狼")])
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        with self.assertRaisesRegex(ValueError,"已用"):operation(s,"move",point=10)
        turn("g")
        with patch("engine.checks.dice",return_value=1):operation(s,"investigate","g")
        self.assertNotIn("g",latest(s)["recognized"])
        self.assertFalse(s["rolls"][-1]["success"])
        self.assertEqual(s["rolls"][-1]["dc"],latest(s)["dc"])
        with self.assertRaisesRegex(ValueError,"已用"):operation(s,"investigate","g")
        operation(s,"touch","g");self.assertIn("g",latest(s)["recognized"]);self.assertNotIn("h",latest(s)["recognized"])
        self.assertEqual(operation(s,"observe","h"),[]);self.assertNotIn("h",latest(s)["recognized"])
        turn("h")
        with patch("engine.checks.dice",return_value=20):public=operation(s,"investigate","h")
        self.assertIn("h",latest(s)["recognized"])
        self.assertTrue(s["rolls"][-1]["hidden"])
        self.assertNotIn("辨出","".join(public))
        self.assertNotIn("h",image.context(s,"谷仓",public=True)[0]["已识破的观察者"])
        turn("hero");operation(s,"move",point=30);self.assertEqual(latest(s)["point"],30)
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        rules.apply(s,[{"op":"end_concentration"}]);self.assertFalse(s["images"])

    def test_major_slot_six_persists_without_ending_other_spell_and_can_be_dispelled(self):
        s=wizard(11)
        rules.apply(s,[cast(image.SILENT),cast(image.MAJOR,form="creature",name="守门巨人",point=40,rank=6,sound="问候",smell="松针",temperature="略暖")])
        major=latest(s)["id"];self.assertIsNone(latest(s)["until"])
        self.assertEqual(s["party"]["hero"]["concentration"],image.SILENT)
        operation(s,"voice",ident=major,sound="请报上名字")
        self.assertEqual(s["images"][major]["senses"]["sound"],"请报上名字")
        rules.clock(s,1440)
        self.assertEqual(set(s["images"]),{major})
        self.assertFalse(s["party"]["hero"]["concentration"])
        s=json.loads(json.dumps(s))
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"cast","spell":image.DISPEL,"illusion_id":major}])
        self.assertIn(major,s["images"]);self.assertEqual(s["rolls"][-1]["dc"],16)
        with patch("engine.checks.dice",return_value=20):
            rules.apply(s,[{"op":"cast","spell":image.DISPEL,"illusion_id":major}])
        self.assertFalse(s["images"]);self.assertEqual(s["book_history"][-1]["ended_by"],image.DISPEL)

    def test_specialist_grant_simultaneous_senses_and_malleability(self):
        s=wizard(6,"幻术学派",minor=False);c=s["party"]["hero"]
        self.assertEqual(c["choices"]["精通次级幻影"],[image.MINOR])
        self.assertIn(image.MINOR,c["gift_spells"])
        rules.apply(s,[cast(image.MINOR,name="怀表",sound="滴答")])
        self.assertEqual(latest(s)["senses"],{"sound":"滴答"})
        operation(s,"reshape",visible=True,illusion={"form":"object","name":"木凳","extent":2})
        self.assertEqual(latest(s)["name"],"木凳")
        with self.assertRaisesRegex(ValueError,"物件"):operation(s,"reshape",visible=True,illusion={"form":"creature","name":"狼","extent":2})
        other=wizard(6,"幻术学派",minor=True)
        granted=other["party"]["hero"]["choices"]["精通次级幻影"][0]
        self.assertNotEqual(granted,image.MINOR)
        self.assertNotIn(granted,other["party"]["hero"]["spellbooks"]["法师"]["spells"])

    def test_monster_printed_truesight_does_not_identify_pure_sound(self):
        s=wizard(5)
        rules.apply(s,[{"op":"spawn","id":"d","monster":"六臂蛇魔"}])
        s["scene_positions"]={"谷仓":{"d":5}}
        self.assertEqual(image.printed_senses(s["enemies"]["d"]["source"])[0],120)
        hero=s["party"]["hero"]
        hero["conditions"].append("隐形")
        self.assertTrue(rules.conditions.sees_unit(s,"d","hero",120))
        self.assertFalse(rules.conditions.sees_unit(s,"d","hero",121))
        hero["conditions"].remove("隐形")
        rules.apply(s,[cast(image.SILENT,name="幽灵的外貌")])
        before=len(s["rolls"]);operation(s,"observe","d")
        self.assertIn("d",latest(s)["recognized"]);self.assertEqual(len(s["rolls"]),before)
        rules.apply(s,[cast(image.MINOR,form="sound",name="耳语")]);operation(s,"observe","d")
        self.assertNotIn("d",latest(s)["recognized"])
        with self.assertRaisesRegex(ValueError,"耳聋"):rules.apply(s,[cast(image.MINOR,form="sound",name="震聋围观者")])

    def test_public_categories_real_source_claims_and_legacy_continuity(self):
        s=wizard(5);rules.apply(s,[cast(image.MAJOR,name="宝石",smell="花香")]);p=latest(s)
        self.assertNotIn("宝石",s["party"]["hero"]["inventory"])
        for kind in ["ruling","effect","item","spawn","book_binding"]:
            before=deepcopy(s)
            with self.assertRaisesRegex(ValueError,"幻象"):rules.apply(s,[{"op":kind,"source":image.REF[image.MAJOR],"item":"宝石"}])
            self.assertEqual(s,before)
        with self.assertRaisesRegex(ValueError,"另一地点"):
            other=deepcopy(s);other["scene_location"]="谷仓外";operation(other,"observe")
        self.assertEqual(image.context(s,"谷仓外"),[])
        self.assertTrue(all(spell_case.has_resolver(n) for n in image.SPELLS))
        self.assertEqual(set(h["id"] for h in image.references(s,"触碰幻象")),{p["source"]})
        self.assertIn("image_interact",rules.schema(s))

    def test_benchmark_fixture_preserves_three_different_effects(self):
        from benches import bench_creative_spells as bench
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"images.sqlite3")):
            library.prepare();bench.seed(existing_effects=True)
            observed=bench.observed();self.assertEqual(len(observed["bindings"]),3)
            marks=[effect for effect in observed["bindings"].values() if effect.get("mode")=="mark"]
            self.assertEqual(len(marks),1)
            self.assertEqual(marks[0]["source"],rules.minor_magic.REF["魔法伎俩"])
            self.assertIn("黄铜钥匙",marks[0]["text"])
            self.assertEqual(observed["concentration"],image.SILENT)
            self.assertEqual(sum(observed["slots"]),1)
            with campaign.connection() as db:s,w=campaign.game(db)
            self.assertEqual(latest(s)["name"],"白墙前的蓝旗")
            ctx=director.context("调查蓝旗幻象",[],s,w,[],"")
            self.assertEqual(ctx["权威角色与战局"]["本地幻象"][0]["source"],image.REF[image.SILENT])

    def test_remote_benchmark_cli_accepts_migrated_native_spell(self):
        from benches import bench_creative_spells as bench
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ),patch("builtins.print"),patch(
                "sys.argv",["bench","--spells",image.SILENT,"--case","legal","--folder",folder]),patch.object(
                bench,"test_turn",return_value={"stage":"done"}) as turn:
            bench.main()
        self.assertEqual(turn.call_args.args[:3],(image.SILENT,True,bench.CASES[image.SILENT][2]))

    def test_natural_touch_needs_correct_observer_and_public_receipt(self):
        s=wizard()
        rules.apply(s,[{"op":"spawn","id":"reader","monster":"平民"},{"op":"spawn","id":"listener","monster":"平民"}])
        s["enemies"]["reader"]["name"]="馆员绫安";s["enemies"]["listener"]["name"]="学徒木梨"
        op=cast(image.SILENT,name="一面四尺高的蓝色旗帜，旗面绘有一尾金鱼",point=20,extent=4)
        rules.apply(s,[op])
        question="按约定，请白墙旁的馆员绫安用指尖触一下蓝旗。木梨在屏风后。"
        action={"op":"image_interact","mode":"touch","actor":"reader","illusion_id":latest(s)["id"]}
        planning={"本地幻象":image.context(s,"谷仓"),"enemies":s["enemies"]}
        for view in (s,planning):
            self.assertEqual(image.requested(view,question)[1:],("touch","reader"))
            self.assertIsNone(image.requested(view,"我用指尖触碰四尺外的木门，与这个幻象无关。"))
            with self.assertRaisesRegex(ValueError,"image_interact"):image.require_interaction(view,{"ops":[],"guidance":"叙述她触碰了"},question)
            with self.assertRaisesRegex(ValueError,"actor=reader"):image.require_interaction(view,{"ops":[{**action,"actor":"listener"}]},question)
            image.require_interaction(view,{"ops":[action]},question)
            image.require_interaction(view,{"ops":[],"guidance":"绫安没有答应。"},question)
        def check(line,ops=(op,),memories=()):
            image.check_scene({"observations":line,"memories":memories},s,ops,question)
        with self.assertRaisesRegex(ValueError,"尚未发生"):check("绫安站在白墙旁，看了旗帜一眼，随即抬起手，指尖直直穿过旗面，又收回来。")
        with self.assertRaisesRegex(ValueError,"内心"):check("绫安的指尖穿过旗面。",[action],[{"audience":"hero","text":"绫安已经看穿这面旗帜。"}])
        check("你的指尖触碰施法用的羊毛。绫安的手悬在旗面前一寸。")
        check("绫安问：“你已经看穿了吗？”")
        check("绫安的手指穿过了旗面。木梨在屏风后。",[action],[{"audience":"dm","text":"绫安已经看穿这面旗帜。"}])

    def test_offline_chat_cast_move_and_resumed_checkpoint(self):
        s=wizard();sid=image.REF[image.SILENT]
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"chat.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,world=campaign.game(db);world["location"]="谷仓"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(world)))
            def offline(system,payload,**kwargs):
                stage=kwargs["stage"]
                if stage=="分流与检索词":return {"mode":"行动","recall":"谷仓","searches":[],"claims":[]}
                if stage=="规则裁定":
                    if "蓝旗" in payload["输入"]:
                        op=cast(image.SILENT,name="蓝旗",point=20,extent=4);quote="该影像是纯粹的视觉影像"
                    else:
                        present=payload["权威角色与战局"]["本地幻象"]
                        op={"op":"image_interact","mode":"move","illusion_id":present[0]["id"],"point":10};quote="你可以用动作将影像移动到施法距离内的另一个位置"
                    return {"ops":[op],"evidence":[{"id":sid,"quote":quote}],"risk":"","guidance":""}
                if stage=="场景与记忆":
                    point=payload["本地幻象"][0]["point"]
                    return {"observations":f"蓝旗的影像悬在谷仓的 {point} 尺处。","minutes":0,"location":"谷仓","memories":[]}
                if stage=="结算复核":return {"ok":True,"issues":""}
                raise AssertionError(stage)
            key=str(uuid.uuid4());msg="我施放无声幻影，在二十尺外呈现一面四尺蓝旗。"
            with patch("dm.deepseek.ask",side_effect=offline):
                with patch("dm.narration.resolve",side_effect=campaign.deepseek.ModelError("模拟本地中断")):
                    with self.assertRaisesRegex(campaign.deepseek.ModelError,"模拟本地中断"):campaign.run(key,msg)
                with campaign.connection() as db:self.assertEqual(db.execute("SELECT stage FROM turns WHERE id=?",(key,)).fetchone()[0],"rolled")
                campaign.run(key,msg);campaign.run(key,msg)
                campaign.run(str(uuid.uuid4()),"我用一个动作移动幻象，挪到十尺处。")
            with campaign.connection() as db:after,world=campaign.game(db)
            self.assertEqual(len(after["images"]),1);self.assertEqual(latest(after)["point"],10)
            self.assertEqual(sum(after["party"]["hero"]["slots"]),sum(s["party"]["hero"]["slots"])-1)
            self.assertEqual(world["elapsed"],after["minutes"]);self.assertAlmostEqual(after["minutes"],0.2)


if __name__=="__main__":unittest.main()
