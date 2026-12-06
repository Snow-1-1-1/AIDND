from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from books import library
from engine import rules as r
from engine import rules_recuperation as rec
from benches.bench_recuperation import patient


class RecuperationTests(unittest.TestCase):
    def test_song_die_scales_by_bard_level(self):
        from tests.test_progressions import career
        for level,die in ((8,6),(9,8),(13,10),(17,12)):
            with self.subTest(level=level):
                state=career("吟游诗人","逸闻学院",level)
                r.apply(state,[{"op":"rest","kind":"short","song_of_rest":"hero"}])
                self.assertEqual(state["party"]["hero"]["rest_song"]["die"],die)

    def test_song_of_rest_requires_hearing_and_one_hit_die_per_listener(self):
        from tests.test_rules import make
        from tests.test_build import raise_level
        from dm.campaign import hit_die_reply
        state=r.initial()
        make(state,"吟游诗人")
        raise_level(state)
        make(state,"战士","companion")
        state["party"]["companion"]["conditions"].append("耳聋")
        for card in state["party"].values():card["hp"]=1
        with patch("engine.checks.dice",return_value=2):
            result=r.apply(state,[{"op":"rest","kind":"short","song_of_rest":"hero","hit_dice":{"companion":1}}])
            self.assertFalse(any("额外恢复" in row for row in result))
            self.assertEqual(state["party"]["hero"]["hp"],1)
            from dm.campaign import public_party
            self.assertEqual(public_party(state)["hero"]["short_rest_recovery"]["song_die"],6)
            self.assertNotIn("short_rest_recovery",public_party(state)["companion"])
            first=hit_die_reply("用一粒生命骰",state,{})
            self.assertIsNone(public_party(state)["hero"]["short_rest_recovery"]["song_die"])
            second=hit_die_reply("再用一粒生命骰",state,{})
            self.assertNotIn("short_rest_recovery",public_party(state)["hero"])
            self.assertIn("休憩曲额外恢复：1d6",first["fixed_reply"])
            self.assertNotIn("额外恢复",second["fixed_reply"])
            self.assertEqual({ref["id"] for ref in first["evidence"]},{"phb:r186-1215","phb:r54-88"})
            self.assertEqual([ref["id"] for ref in second["evidence"]],["phb:r186-1215"])
            self.assertEqual((len(first["rolls"]),len(second["rolls"])),(2,1))

    def test_multiclass_die_choice_through_chat(self):
        import os
        import tempfile
        from pathlib import Path
        from uuid import uuid4
        from dm import campaign
        from benches.bench_alarm import host
        from tests.test_build import make, raise_level

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"AIDM_SAVE":str(Path(folder)/"chat.sqlite3"),"MODEX_REVIEWER_API_KEY":""}):
            campaign.init()
            state=r.initial()
            make(state,"游侠",abilities=dict(str=10,dex=14,con=12,int=14,wis=13,cha=10))
            raise_level(state,"法师")
            state["party"]["hero"]["hp"]=1
            r.apply(state,[{"op":"rest","kind":"short"}])
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=? WHERE id=1",(campaign.dump(state),))
            with host() as client:
                def send(text,action_id):
                    return client.post("/api/turn",json={"id":action_id,"text":text}).raise_for_status().json()
                for text in ("用一粒生命骰","用一粒 d12 生命骰"):
                    result=send(text,str(uuid4()))
                    msg=result["messages"][-1]
                    self.assertIn("d10（剩余 1 粒）",msg["text"])
                    self.assertIn("d6（剩余 1 粒）",msg["text"])
                    self.assertEqual(result["party"]["hero"]["hit_dice"],2)
                    self.assertEqual(msg["stats"]["calls"],0)
                action=str(uuid4())
                result=send("用一粒 d6 生命骰",action)
                retry=send("用一粒 d6 生命骰",action)
                self.assertEqual(result["party"],retry["party"])
                card=result["party"]["hero"]
                self.assertEqual(card["hit_pool"],{"6":{"remaining":0,"max":1},"10":{"remaining":1,"max":1}})
                self.assertGreater(card["hp"],1)
                self.assertEqual(result["messages"][-1]["stats"]["calls"],0)
                with campaign.connection() as db:
                    saved,_=campaign.game(db)
                self.assertEqual(saved["party"]["hero"]["hit_pool"],card["hit_pool"])
                self.assertEqual(saved["minutes"],state["minutes"])

    def test_decide_after_each_short_rest_die(self):
        from dm.campaign import hit_die_reply
        from tests.test_progressions import career
        state=career("战士","勇士",3)
        state["party"]["hero"]["hp"]=1
        r.apply(state,[{"op":"rest","kind":"short"}])
        minute=state["minutes"]
        with patch("engine.checks.dice",return_value=3):
            for remaining in (2,1):
                receipt=hit_die_reply("我再用一粒生命骰",state,{})
                self.assertEqual(receipt["evidence"][0]["id"],"phb:r186-1215")
                self.assertEqual(len(receipt["rolls"]),1)
                self.assertEqual(state["party"]["hero"]["hit_dice"],remaining)
                self.assertEqual(state["minutes"],minute)
        state["minutes"]+=1
        self.assertEqual(hit_die_reply("用一粒生命骰",state,{})["rolls"],[])

    def setUp(self):
        self.s=patient();self.source=[library.read(rec.SOURCE),library.read(r.rules_downtime.DAY)]

    def act(self,mode="work",request=None,**op):
        return r.apply(self.s,[{"op":"recuperate","mode":mode,**op}],self.source,user_request=request)

    def stage(self):
        return self.s["party"]["hero"]["downtime"]["recuperation"]

    def reject(self,mode="work",request=None,**op):
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):self.act(mode,request,**op)
        self.assertEqual(before,self.s)

    def success(self):
        self.act(days=3)
        with patch("engine.checks.dice",return_value=20):self.act("roll")
        self.assertEqual(self.stage()["stage"],"choose")

    def test_partial_nonconsecutive_days_and_no_free_hp_or_slots(self):
        c=self.s["party"]["hero"];c["hp"]=2;funds=deepcopy(c["inventory"])
        self.act(days=2,hours=4)
        self.assertEqual((self.s["minutes"],self.stage()["total"]),(1680,0))
        self.act(hours=4);self.assertEqual(self.stage()["total"],1)
        self.reject(request="我今天继续休养一天。")
        self.reject("roll")
        r.clock(self.s,4000)
        self.act(days=2)
        self.assertEqual(self.stage()["stage"],"roll");c=self.s["party"]["hero"]
        self.assertEqual((c["hp"],c["inventory"]),(2,funds))
        self.assertFalse(self.s["rolls"])

    def test_failure_consumes_three_days_and_save_survives_reload(self):
        self.act(days=3);self.s=json.loads(json.dumps(self.s))
        with patch("engine.checks.dice",return_value=1):self.act("roll")
        rolled=self.s["rolls"][-1]
        self.assertEqual((rolled["success"],rolled["dc"],rolled["faces"]),(False,15,[1]))
        self.reject("roll");self.reject("choose",subject="下水道瘟疫",benefit="advantage")
        self.assertEqual(self.s["minutes"],3360)
        self.act(days=3);self.assertEqual(self.stage()["total"],6)

    def test_advantage_only_same_ongoing_ailment_and_first_24h(self):
        r.conditions.apply_condition(self.s,"hero","蛇毒",{"ailment":"poison","source":"蛇咬"},[])
        self.success()
        self.reject("choose",benefit="advantage",subject="虚构疾病")
        self.reject("choose",benefit="advantage",subject="下水道瘟疫",request="我还没选。")
        self.act("choose",benefit="advantage",subject="下水道瘟疫");self.s=json.loads(json.dumps(self.s))
        c=self.s["party"]["hero"];until=self.stage()["advantage"]["until"]
        self.assertEqual(until,self.s["minutes"]+1440)
        def check(name):
            r.apply(self.s,[{"op":"check","ability":"con","save":True,"reason":"抵抗"+name,"against_ailment":name,"dc":11}])
            return self.s["rolls"][-1]["advantage"]
        self.assertEqual(check("下水道瘟疫"),1);self.assertEqual(check("蛇毒"),0)
        r.clock(self.s,1439);self.assertEqual(check("下水道瘟疫"),1)
        r.clock(self.s,1);self.assertEqual(check("下水道瘟疫"),0)
        self.assertIn("下水道瘟疫",r.conditions.all_names(self.s["party"]["hero"]))
        self.reject("choose",benefit="end",subject="下水道瘟疫")

    def test_success_ends_one_actual_healing_block_not_disease(self):
        self.success();before=deepcopy(self.s);self.act("choose",benefit="end",subject="下水道瘟疫")
        c=self.s["party"]["hero"];self.assertFalse(rec.long_rest_block(c));self.assertIn("下水道瘟疫",r.conditions.all_names(c))
        self.assertEqual(rec.hit_die_recovery(c,5),2)
        for state,expected in ((self.s,c["max_hp"]),(before,2)):
            state["party"]["hero"]["hp"]=2
            with patch("engine.checks.dice",return_value=5):r.apply(state,[{"op":"rest","kind":"long"}])
            self.assertEqual(state["party"]["hero"]["hp"],expected)
        r.conditions.clear(self.s,"hero","下水道瘟疫",{},[])
        self.assertEqual(rec.hit_die_recovery(self.s["party"]["hero"],5),5)

    def test_no_advantage_for_reinfection_or_treatment_of_new_effect(self):
        self.success();r.conditions.clear(self.s,"hero","下水道瘟疫",{},[])
        r.conditions.apply_condition(self.s,"hero","下水道瘟疫",{"source":rec.PLAGUE,"ailment":"disease"},[])
        self.reject("choose",subject="下水道瘟疫",benefit="end")
        self.act("decline",request="我放弃这次休养收益。")
        self.assertTrue(rec.long_rest_block(self.s["party"]["hero"]))

    def test_only_real_elapsed_time_and_authorized_operands(self):
        self.reject(days=3,roll=True,request="我先实际休养三天，到时候再决定是否进行休养豁免。")
        r.apply(self.s,[{"op":"provisions","mode":"begin","actor":"hero","hot":False}],[library.read(r.rules_supplies.DIET)])
        self.act(days=3);self.assertEqual((self.s["minutes"],self.stage()["total"]),(1440,1))
        self.reject("roll")
        self.reject(days=3,request="我今天休养一天。")
        self.reject(days=3,request="我早已休养三天。")
        self.reject(days=1,dc=1)
        with self.assertRaises(ValueError):r.apply(self.s,[{"op":"recuperate"}],[])
        with self.assertRaises(ValueError):r.apply(self.s,[{"op":"recuperate"},{"op":"advance","minutes":480}],self.source)


if __name__=="__main__":unittest.main()
