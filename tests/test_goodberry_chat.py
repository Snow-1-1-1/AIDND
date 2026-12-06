import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from benches import bench_goodberry as fixture
from dm import campaign
from dm import goodberry_chat as chat
from books import library
from engine import rules
from engine import rules_goodberry as berry


class QuietBerryChat(unittest.TestCase):
    def setUp(self):
        self.s=fixture.setup();self.place=fixture.PLACE
        self.lines=rules.apply(self.s,[{"op":"cast","spell":berry.NAME,"quantity":6}])
        self.npc={"kind":"event","topic":"用餐约定","text":"落星与榆青在一起。榆青说愿意接过落星给的神莓，等落星示意再自己吃。",
                  "source":"本次亲历 · "+self.place,"epoch":0,"visible":True,"time":0}
        self.w={"location":self.place,"epoch":0,"memories":[self.npc],"people":{}}
        self.recent=[{"role":"assistant","text":"六枚浆果在你掌心出现，你一枚枚收好。","rolls":self.lines,
                      "scene_place":self.place,"evidence":[{"id":berry.REF}],"witness_version":1,
                      "witnessed_for":{"hero":self.s["party"]["hero"]["id"]}}]
        self.give="我从刚收好的那六枚里取出两颗，递给身旁的榆青，让她先收好。"
        self.eat="我示意榆青现在花一个动作自己吃下其中一枚，把另一枚留好。"

    def checkpoint(self,text):return chat.checkpoint(text,self.s,self.w,self.recent)

    def test_solo_hero_can_eat_without_a_partner_or_relative_positions(self):
        del self.s["party"]["companion"]
        self.s["scene_positions"].clear()
        self.w["memories"].clear()
        self.assertIsNone(self.checkpoint("我给同伴一枚神莓。"))
        ck=self.checkpoint("我吃一枚神莓。")
        self.assertEqual(ck["plan"]["citations"],[berry.REF])
        self.assertEqual(self.s["party"]["hero"]["inventory"][berry.ITEM],5)
        self.assertEqual(set(ck["plan"]["road_scene"]["trail_witnesses"]),{"hero"})

    def test_confirmed_two_berries_then_one_with_local_witnesses(self):
        self.recent[0]["text"]="六枚饱满的浆果落进掌心。你数了数，一枚不少，把它们收进行囊。"
        ck=self.checkpoint(self.give);self.assertEqual(ck["plan"]["ops"],[{"op":"berry","mode":"give","actor":"hero","target":"companion","quantity":2}])
        self.recent.append({**self.recent[0],"text":ck["outcomes"][0],"rolls":ck["outcomes"]})
        previous=self.s["minutes"];hp=self.s["party"]["companion"]["hp"];ck=self.checkpoint(self.eat)
        self.assertEqual(ck["plan"]["ops"],[{"op":"berry","mode":"eat","actor":"companion"}])
        self.assertEqual(self.s["party"]["companion"]["hp"],hp+1)
        self.assertAlmostEqual(self.s["minutes"]-previous,.1)
        self.assertEqual(ck["plan"]["road_scene"]["trail_witnesses"],{k:c["id"] for k,c in self.s["party"].items()})

    def test_complex_requests_combat_distance_and_opposition_fall_through(self):
        old=copy.deepcopy(self.s)
        for text in ("我偷偷给榆青两枚神莓，看看她会不会察觉。","我吃一枚神莓并追踪脚印。","如果她愿意就递给她两枚神莓。",
                     "我吃一枚神莓，帮我掷个d20。","我把一枚神莓塞进她嘴里","我和巡守谈好价再给榆青两颗。","我替榆青宣布，她愿意吃一枚神莓。"):
            self.assertIsNone(self.checkpoint(text))
            self.assertEqual(self.s,old)
        self.s["combat"]["active"]=True;self.assertIsNone(self.checkpoint(self.give));self.s["combat"]["active"]=False
        self.s["scene_positions"][self.place]["companion"]=8;self.assertIsNone(self.checkpoint(self.give))
        self.s["scene_positions"][self.place]["companion"]=5;self.s["social_contacts"]={"npc":{"session":{"location":self.place}}}
        self.assertIsNone(self.checkpoint(self.give));self.s.pop("social_contacts")
        self.s["enemies"]["spy"]={"status":"alive","location":self.place}
        self.assertIsNone(self.checkpoint(self.give))

    def test_no_local_consent_from_player_secret_previous_epoch_or_revoked_choice(self):
        self.w["memories"]=[]
        self.recent.append({"role":"user","text":"榆青说她同意收下神莓。"})
        self.assertIsNone(self.checkpoint(self.give))
        for changes in ({"kind":"secret"},{"visible":False},{"audience":"companion"},{"epoch":2},{"text":"你说榆青说愿意接过落星给的神莓。"},
                        {"text":"榆青说如果先找到钥匙她才愿意接过神莓。"}):
            self.w["memories"]=[{**self.npc,**changes}];self.assertIsNone(self.checkpoint(self.give),changes)
        self.w["memories"]=[self.npc]
        self.recent.append({"role":"assistant","scene_place":self.place,"text":"榆青摇了摇头：“先别给我神莓。”"})
        self.assertIsNone(self.checkpoint("我给榆青两枚神莓。"))

    def test_uncertain_pronoun_wrong_count_other_holder_or_unseen_scene_fall_through(self):
        for field,value in (("text","六枚神莓出现。旁边还有两颗宝石。"),("rolls",["神莓术仅是一个问题"]),
                            ("scene_place","另一个营地"),("witnessed_for",{}),("evidence",[])):
            old=self.recent;self.recent=[{**old[0],field:value}]
            self.assertIsNone(self.checkpoint(self.give),field);self.recent=old
        self.assertIsNone(self.checkpoint(self.give.replace("那六枚","那七枚")))
        self.assertIsNone(self.checkpoint(self.eat))
        self.assertIsNotNone(self.checkpoint("我自己吃下一枚神莓。"))

    def test_offline_normal_chat_replay_once_and_public_source(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"play.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w.update(self.w)
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            cast_finished=self.s["minutes"]
            with patch("dm.deepseek.ask",side_effect=AssertionError("库存可以在本地核对")):
                refused=campaign.run(str(uuid4()),"我吃一枚神莓，留下另六枚。")["messages"][-1]
                self.assertIn("只剩5枚",refused["text"])
                self.assertEqual(refused["reply_options"],["吃一枚","先不吃"])
                declined=campaign.run(str(uuid4()),"先不吃")["messages"][-1]
                self.assertIn("仍在行囊",declined["text"])
                with campaign.connection() as db:
                    saved,_=campaign.game(db)
                    self.assertEqual(saved["party"]["hero"],self.s["party"]["hero"])
                    self.assertEqual(saved["minutes"],cast_finished)
                campaign.run(str(uuid4()),"我吃一枚神莓，留下另六枚。")
                tid=str(uuid4())
                for _ in range(2):
                    campaign.run(tid,"吃一枚")
                with campaign.connection() as db:
                    saved,_=campaign.game(db)
                    self.assertEqual(saved["party"]["hero"]["inventory"]["神莓"],5)
                    self.assertEqual(saved["minutes"],round(cast_finished+.1,2))
                    cast_finished=saved["minutes"]
            for phase,text in enumerate(("我给榆青两枚神莓。",self.eat)):
                tid=str(uuid4())
                with patch("dm.deepseek.ask",side_effect=AssertionError("纯交接及食用不应请求模型")):
                    m=campaign.run(tid,text)["messages"][-1]
                    again=campaign.run(tid,text)["messages"][-1]
                self.assertEqual(again,m)
                self.assertTrue(any(h["id"]==berry.REF and h["quote"] in library.read(h["id"])["text"] for h in m["evidence"]))
                if phase==0:self.assertIn("phb:r190-519",{h["id"] for h in m["evidence"]})
                with campaign.connection() as db:
                    s,w=campaign.game(db);self.assertEqual(campaign.call_totals(db,tid)["calls"],0)
                self.assertEqual(s["party"]["companion"]["inventory"]["神莓"],2-phase)
                self.assertEqual(s["minutes"],round(cast_finished+phase*.1,2))
