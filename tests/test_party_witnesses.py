"""Scenarios at the normal chat and NPC request boundaries, without paid API calls."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from adventures.lost_mine import adventure_kennel as den
from dm import campaign
from dm import director
from dm import party_witnesses as witnesses
from engine import rules
from tests.test_rules import make


class PartyWitnessTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,AIDM_SAVE=str(Path(tmp.name)/"sessions.db"));env.start();self.addCleanup(env.stop)
        self.s=rules.initial();make(self.s,"游侠",name="枫弦",race="木精灵");make(self.s,"战士","companion",name="岚")
        self.w={**director.fresh_world(),"location":"大厅"};self.s["scene_location"]="大厅"
        campaign.init();self.save()

    def save(self):
        with campaign.connection() as db:
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))

    def surprised_companion(self):
        from tests.test_progressions import career
        ally=career("野蛮人","狂战士道途",7)["party"]["hero"]
        ally["name"]="岚"
        self.s["party"]["companion"]=ally
        rules.apply(self.s,[{"op":"spawn","id":"foe","monster":"食人魔"},
                            {"op":"start_combat","actors":["companion","foe","hero"],"surprised":["companion"]}])
        while self.s["combat"]["order"][self.s["combat"]["index"]]!="companion":
            rules.apply(self.s,[{"op":"turn"}])
        return {"state":self.s,"sources":[],"outcomes":[],"rolls":[]}

    def test_surprised_companion_can_choose_rage_before_acting(self):
        ck=self.surprised_companion()
        rage={"op":"feature","name":"狂暴","actor":"companion"}
        dodge={"op":"use","name":"闪避","actor":"companion"}
        ctx={"输入":"我让岚先狂暴，再闪避。"}
        for ops in ([dodge,rage],[rage,rage]):
            with patch("dm.deepseek.ask",return_value={"ops":ops}),self.assertRaises(ValueError):
                director.npc_actions(ctx,self.s,"companion","")
        with patch("dm.deepseek.ask",return_value={"ops":[] }):
            self.assertEqual(director.npc_actions(ctx,self.s,"companion",""),[])
        before=self.s["party"]["companion"]["resources"]["狂暴"]["remaining"]
        with patch("dm.deepseek.ask",return_value={"ops":[rage,dodge]}) as llm:
            self.assertTrue(campaign.npc_step(ctx,ck))
        self.assertEqual(llm.call_count,1)
        self.assertEqual(llm.call_args.args[1]["野性直觉"]["规则"]["id"],rules.barbarian_instinct.FERAL)
        self.assertIn("闪避"," ".join(ck["outcomes"]))
        self.assertEqual(self.s["party"]["companion"]["resources"]["狂暴"]["remaining"],before-1)

    def narrate(self,text,line):
        with campaign.connection() as db:_,w=campaign.game(db)
        draft={"canonical_scene":True,"location":w["location"],"minutes":0,"observations":line,
            "memories":[{"kind":"event","audience":"hero","topic":"现场","text":line,"witness":line,"source":"现场"}]}
        with patch("dm.retrieval.look_up",return_value=([],"",[],False)),patch("dm.planning.plan_ops",return_value={"ops":[]}),patch("dm.narration.resolve",return_value=draft):
            return campaign.run(str(uuid4()),text)

    def test_normal_private_observer_stays_private_after_separation(self):
        from adventures.lost_mine import adventure_lookout as guard
        self.w["location"]=den.DOOR
        for c in self.s["party"].values():c["travel_location"]=den.DOOR
        guard.prepare(self.s,den.DOOR);den.prepare(self.s,den.DOOR);self.save()
        stair=campaign.run(str(uuid4()),"我独自走上东侧石阶。")
        self.assertEqual(set(stair["messages"][-1]["witnessed_for"]),{"hero"})
        b=self.narrate("我留在原处用指节轻敲岩角，辨认岩上的刻痕。","只有你看清了交错的双环刻痕。")
        self.assertEqual(set(b["messages"][-1]["witnessed_for"]),{"hero"})
        self.assertIn("双环",str(b["notebook"]))
        remote=campaign.run(str(uuid4()),"我把刚才看到的告诉岚。")
        self.assertIn("同一地点",remote["messages"][-1]["text"])
        with campaign.connection() as db:state,w=campaign.game(db);rows=campaign.messages(db,w["epoch"])
        self.assertNotIn("双环",str(witnesses.dialogue(rows,state,"companion")))

    def test_companion_observer_then_heard_report_and_private_persistence(self):
        line="岚辨认出一对钴蓝色细纹。"
        b=self.narrate("我请岚独自仔细观察柜脚。",line)
        self.assertEqual(set(b["messages"][-1]["witnessed_for"]),{"companion"})
        self.assertNotIn("钴蓝",json.dumps(b,ensure_ascii=False))
        with campaign.connection() as db:
            state,w=campaign.game(db);rows=campaign.messages(db,w["epoch"])
            for n in range(11):
                db.execute("INSERT INTO turns(id,input,stage,message,epoch) VALUES(?,?,'done',?,0)",(str(uuid4()),"等待",campaign.dump({"role":"assistant","text":"你停在原处。"})))
        self.assertIn("钴蓝",str(witnesses.dialogue(rows,state,"companion")))
        self.assertNotIn("钴蓝",str(witnesses.dialogue(rows,state,"hero")))
        with patch("dm.deepseek.ask",side_effect=AssertionError("ordinary reporting is local")):
            b=campaign.run(str(uuid4()),"请岚把刚才看到的告诉我。")
        self.assertIn("钴蓝",b["messages"][-1]["text"]);self.assertIn("钴蓝",str(b["notebook"]))
        self.assertEqual(set(b["messages"][-1]["witnessed_for"]),{"hero","companion"})

    def test_spoken_question_must_reach_the_companion_before_the_report(self):
        self.narrate("我请岚独自仔细观察柜脚。","岚辨认出一对钴蓝色细纹。")
        with campaign.connection() as db:self.s,self.w=campaign.game(db)
        with patch("dm.deepseek.ask",side_effect=AssertionError("local")):
            for role,condition,reply in (("companion","耳聋","听不见"),("hero","麻痹","无法开口"),("companion","震慑","断断续续"),("hero","沉默","无法开口")):
                with self.subTest(role=role,condition=condition):
                    self.s["party"][role]["conditions"].append(condition)
                    self.save()
                    snap=campaign.run(str(uuid4()),"岚，刚才看见了什么？")
                    self.assertIn(reply,snap["messages"][-1]["text"])
                    self.assertNotIn("钴蓝",str(snap["notebook"]))
                    self.s["party"][role]["conditions"].remove(condition)
            self.save()
            snap=campaign.run(str(uuid4()),"岚，刚才看见了什么？")
            self.assertIn("钴蓝",str(snap["notebook"]))

    def test_group_perception_holds_individual_senses(self):
        line="你们看清了木门上的铜环。"
        b=self.narrate("我们一起观察木门。",line)
        self.assertEqual(set(b["messages"][-1]["witnessed_for"]),{"hero","companion"})
        for condition,text,res in [("目盲","我们一起观察横梁。","你们看清了横梁。"),("耳聋","我们一起侧耳辨听。","你们听到了三声钟鸣。")]:
            with campaign.connection() as db:self.s,self.w=campaign.game(db)
            self.s["party"]["companion"]["conditions"]=[condition];self.save()
            b=self.narrate(text,res)
            self.assertEqual(set(b["messages"][-1]["witnessed_for"]),{"hero"})
        self.s["party"]["hero"]["conditions"]=["目盲"];self.s["party"]["companion"]["conditions"]=["目盲"];self.save()
        b=self.narrate("我们一起观察屋顶。","你们看见了暗门。")
        self.assertNotIn("暗门",b["messages"][-1]["text"])

    def test_spoken_repetition_only_reaches_present_hearing_party(self):
        question="请巡哨向我们复述刚才的心语。"
        line="巡哨当面复述：“蓝羽向北。”"
        ally=self.s["party"]["companion"]
        for changes,heard in (({},True),({"conditions":["耳聋"]},False),
                             ({"travel_separated":True,"travel_location":"城外"},False)):
            with self.subTest(changes=changes),patch.dict(ally,changes):
                receipt=witnesses.settle(self.s,{},{"observations":line,"location":"大厅"},question)
                recent=[{"role":"assistant","text":line,**receipt}]
                self.assertEqual(bool(witnesses.dialogue(recent,self.s,"companion")),heard)
                self.assertEqual(witnesses.dialogue(recent,self.s,"hero")[0]["text"],line)

    def test_silence_at_either_speaker_prevents_request_and_at_listener_blocks_only_their_account(self):
        from dm import message_chat
        question="请巡哨向我们复述刚才的心语。"
        rules.apply(self.s,[dict(op="spawn",id="scout",monster="地精",name="巡哨")])
        self.s["scene_positions"]={"大厅":{"hero":0,"scout":35,"companion":70}}
        hero=self.s["party"]["hero"]
        hero["concentration"]="沉默术"
        area={"owner":"hero","owner_id":hero["id"],"until":10,"place":"大厅"}
        self.s["silence_areas"]=[area]
        for point in (0,35):
            area["point"]=[point,0,0]
            ck=message_chat.checkpoint(question,self.s,self.w,[])
            self.assertIn("没有传达",ck["fixed_reply"])
            self.assertEqual(ck["evidence"][0]["id"],rules.silence.REF)
        area["point"]=[70,0,0]
        self.assertIsNone(message_chat.checkpoint(question,self.s,self.w,[]))
        receipt=witnesses.settle(self.s,{},{"observations":"巡哨开口复述。","location":"大厅"},question)
        self.assertEqual(set(receipt["witnessed_for"]),{"hero"})

    def test_private_engine_check_is_only_owned_by_its_actor(self):
        from books import library
        self.s["party"]["companion"]["languages"].append("德鲁伊语")
        self.save()
        ref=library.read("phb:r66-111")
        line="岚读到暗记的留言：月井北岸见。"
        draft={"location":"大厅","minutes":0,"observations":line,"canonical_scene":True,"memories":[]}
        op={"op":"check","actor":"companion","druidic_mark":True}
        with patch("dm.retrieval.look_up",return_value=([ref],"",[],False)),patch("dm.planning.plan_ops",return_value={"ops":[op]}),patch("dm.narration.resolve",return_value=draft):
            snap=campaign.run(str(uuid4()),"我们站在大厅，请岚查看德鲁伊语暗记。")
        self.assertNotIn("月井",json.dumps(snap,ensure_ascii=False))
        recall=campaign.run(str(uuid4()),"我回想刚才亲眼看到的留言内容。")
        self.assertNotIn("月井",recall["messages"][-1]["text"])
        report=campaign.run(str(uuid4()),"请岚把刚才看到的告诉我。")
        self.assertIn("月井北岸见",report["messages"][-1]["text"])
        self.assertIn("月井北岸见",str(report["notebook"]))

    def test_mark_check_belongs_to_named_reader_without_skill_field(self):
        draft={"location":"大厅","observations":"暗记写着月井北岸见。","memories":[]}
        op={"op":"check","actor":"companion","druidic_mark":True}
        result=witnesses.settle(self.s,{"ops":[op]},draft,"我们一起站在大厅。")
        self.assertEqual(set(result["witnessed_for"]),{"companion"})
        self.assertNotIn("月井",draft["observations"])
        self.assertIn("月井",result["private_observation"])

    def test_hidden_investigation_belongs_to_actor(self):
        scene={"observations":"木料里有一道点漆。","location":"大厅"}
        op={"op":"check","actor":"companion","skill":"调查","hidden":True,"sense":"sight"}
        rec=witnesses.settle(self.s,{"ops":[op]},scene,"我们站在柜边。")
        self.assertEqual(set(rec["witnessed_for"]),{"companion"})
        self.assertNotIn("点漆",scene["observations"])
        self.assertIn("点漆",rec["private_observation"])
        self.s["party"]["companion"]["travel_location"]="旅店"
        scene["observations"]="她看见了蓝环。"
        rec=witnesses.settle(self.s,{"ops":[op]},scene,"我让岚仔细观察。")
        self.assertFalse(rec["witnessed_for"]);self.assertNotIn("蓝环",scene["observations"]);self.assertNotIn("private_observation",rec)

    def test_two_simultaneous_private_checks_have_separate_receipts(self):
        scene={"location":"大厅","observations":"你认出紫色印记。岚听见北边一声钟鸣。地板下藏有金库。"}
        ops=[{"op":"check","actor":"hero","skill":"调查","sense":"sight"},{"op":"check","actor":"companion","skill":"察觉","sense":"hearing"}]
        receipt=witnesses.settle(self.s,{"ops":ops},scene,"我检查色彩，让岚辨听响动。")
        row={"role":"assistant","text":scene["observations"],**receipt}
        self.assertEqual(scene["observations"],"你认出紫色印记。")
        self.assertEqual(set(receipt["witnessed_for"]),{"hero"})
        self.assertEqual(witnesses.dialogue([row],self.s,"companion")[0]["text"],"岚听见北边一声钟鸣。")
        self.assertNotIn("金库",str(receipt));self.assertNotIn("钟鸣",str(witnesses.player_messages([row])))
        with campaign.connection() as db:
            db.execute("INSERT INTO turns(id,input,stage,message,epoch) VALUES(?,?,'done',?,0)",(str(uuid4()),"检查",campaign.dump(row)))
        self.assertEqual(witnesses.account_text(campaign.last_observation(0,"companion",self.s["party"]["companion"]["id"]),"companion"),"岚听见北边一声钟鸣。")

    def test_npc_payload_excludes_other_persons_knowledge_and_legacy_rows(self):
        party=self.s["party"];comp=party["companion"];hero=party["hero"]
        hero["downtime"]={"research":["账房藏有紫封套"]}
        self.s["combat"]={"active":True,"order":["hero","companion"],"index":1}
        rows=[{"role":"user","text":"我打算隐瞒石室钥匙"},{"role":"assistant","text":"旧金库图","witnessed_for":{"companion":comp["id"]}},
              {"role":"assistant","text":"地窖的黑印","witness_version":1,"witnessed_for":{"hero":hero["id"]}},
              {"role":"assistant","text":"木门敞开","witness_version":1,"witnessed_for":{"companion":comp["id"]}}]
        ctx={"输入":"我盘算钥匙的事，但让岚保护门口。","近期对话":rows,"资料摘录":[{"title":"幕后","kind":"campaign","text":"旧金库图"}],
             "主线与人物":{"相关人物档案":{"外人":{"秘密":"地窖的黑印"}}},"本单位亲历":witnesses.dialogue(rows,self.s,"companion")}
        with patch("dm.deepseek.ask",return_value={"ops":[]}) as llm:
            director.npc_actions(ctx,self.s,"companion","")
        view=llm.call_args.args[1];raw=json.dumps(view,ensure_ascii=False)
        self.assertEqual(view["玩家的安排"],"保护门口");self.assertIn("木门敞开",raw)
        for phrase in ("旧金库图","地窖的黑印","钥匙","紫封套"):self.assertNotIn(phrase,raw)
        comp["id"]="different-incarnation";self.assertFalse(witnesses.dialogue(rows,self.s,"companion"))


if __name__=="__main__":unittest.main()
