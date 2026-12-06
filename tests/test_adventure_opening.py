import copy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from adventures.lost_mine import adventure_opening as opening
from adventures.lost_mine import adventure_road
from dm import campaign
from dm import director
from engine import rules


CREATE="请为主角「阿黛」建卡：种族为木精灵，职业为游侠，背景为化外之民。其余按手册快速建卡。"
OPEN="我准备好了，按战役书的开场开始冒险。先让我听听委托人请我做什么，等我决定再动身。"


class EscortOpening(unittest.TestCase):
    def test_opening_is_on_the_actual_hook_and_road_text(self):
        hook,road=opening.sources()
        self.assertIn("角色们身处无冬城时",hook["text"])
        self.assertIn("安全送达该贸易站时",hook["text"])
        self.assertIn("骑马先行出发",road["text"]);self.assertIn("两头牛拉动货车",road["text"])
        self.assertIn("如果没有人握住缰绳，牛会停在原地",road["text"])
        self.assertTrue(adventure_road.has_hook([{"id":hook["id"]}]))

    def test_ordinary_chat_keeps_the_wagon_parked_and_terms_unpaid(self):
        with TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"story.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError):
            campaign.init();campaign.run(str(uuid4()),CREATE)
            with campaign.connection() as db:before,world=campaign.game(db)
            uid=str(uuid4());snap=campaign.run(uid,OPEN);self.assertEqual(campaign.run(uid,OPEN),snap)
            msg=snap["messages"][-1];line=msg["text"]
            self.assertIn("凡达林的巴森补给店",line);self.assertIn("两头拉车的牛",line);self.assertIn("骑马先行",line)
            self.assertEqual(msg["stats"]["calls"],0);self.assertEqual(msg["evidence"],[])
            self.assertNotIn("地精",line);self.assertEqual(snap["location"],opening.PLACE)
            with campaign.connection() as db:state,world=campaign.game(db)
            self.assertEqual(state["minutes"],0);self.assertEqual(before["party"],state["party"])
            self.assertEqual(world["location"],opening.PLACE);self.assertEqual(len(world["story"]),1)
            self.assertFalse(state.get("road_journey"));self.assertFalse(state.get("barthen_road"))
            self.assertTrue(adventure_road.wagon_offered(world))
            self.assertEqual({e["text"] for e in world["memories"] if e.get("visible")},{opening.INTRO,opening.JOB,opening.DEPARTED})
            line=campaign.run(str(uuid4()),"我想回忆刚铎当初是怎么说的。")["messages"][-1]
            self.assertEqual(line["stats"]["calls"],0);self.assertIn("骑马先行",line["text"])
            with campaign.connection() as db:self.assertEqual(campaign.game(db),(state,world))
            world["route"]="支线"
            world["location"]="钟表铺"
            from adventures.lost_mine import adventure_delivery
            pay="我的护送报酬到账了吗？"
            for settled in (False,True):
                branch=copy.deepcopy(state)
                if settled:branch.setdefault("adventure_sites",{})[adventure_delivery.SITE_KEY]={"paid":{branch["party"]["hero"]["id"]:10}}
                before_query=copy.deepcopy(branch)
                result=opening.checkpoint(pay,branch,world,campaign.witnessed_turn)
                self.assertIn("领取了 10 金币" if settled else "还没有你领取",result["fixed_reply"])
                self.assertIn("巴森",result["fixed_reply"])
                self.assertEqual(result["state"],before_query)
            question="回忆一下当初的护送委托的委托人、交货地点和报酬。"
            recap=opening.checkpoint(question,state,world,campaign.witnessed_turn)
            self.assertIn("在无冬城托付",recap["fixed_reply"])
            self.assertEqual(recap["world"]["route"],"支线")
            for memory in world["memories"]:
                if memory["text"]==opening.DEPARTED:memory["action"]="other-turn"
            partial=opening.checkpoint(question,state,world,campaign.witnessed_turn)
            self.assertIn("巴森",partial["fixed_reply"])
            self.assertNotIn("骑马先行",partial["fixed_reply"])
            state["party"]["hero"]["id"]="new-hero"
            foreign=opening.checkpoint(question,state,world,campaign.witnessed_turn)
            self.assertNotIn("巴森",foreign["fixed_reply"])
            self.assertIsNone(opening.checkpoint("回忆护送委托的报酬，然后出门找人加价。",state,world))

    def test_side_actions_custom_intro_and_other_characters_stay_with_the_dm(self):
        state=rules.initial();rules.apply(state,[{"op":"create","name":"蓝松","race":"人类","class":"战士","background":"士兵"}])
        world=director.fresh_world()
        for text in ("开始冒险，然后找一名向导打听刚铎的出发时间。","按战役书的开场开始冒险，但我拒绝护送。","改用自创的开场：我经营一家书摊。",
                     "按战役书的开场开始冒险，先设法和刚铎本人见面。","我先留在无冬城做生意，不出发。"):
            self.assertIsNone(opening.checkpoint(text,state,world),text)
        self.assertIsNone(opening.checkpoint(OPEN,rules.initial(),world))
        later={**world,"epoch":1,"memories":[{"visible":True,"epoch":0,"text":opening.JOB}]}
        self.assertIsNone(opening.checkpoint("回想刚铎当初怎么说",state,later))

    def test_compound_uses_only_evidenced_hook_facts_and_distinguishes_flashback(self):
        initial=director.fresh_world();ctx={"当前地点":initial["location"],"输入":"按战役书开场，我先在城里找线索，暂不动身。",
                                       "权威角色与战局":{"party":{"hero":{"name":"阿黛"}}}}
        opening.frame(ctx,initial);self.assertIn("护送开场原文边界",ctx)
        for place,line in (("无冬城 · 巴森补给店后院","车还在院子里。"),("无冬城","两匹拉车的驮马饿了。"),
                           ("无冬城","刚铎此刻正站在货车旁。"),("凡达林 · 巴森补给店","店主推门相迎。")):
            with self.assertRaises(ValueError):opening.validate({"location":place,"observations":line},ctx)
        opening.validate({"location":"无冬城","observations":"你记得，刚铎当时正站在货车旁。此刻他已先走。"},ctx)
        opening.validate({"location":"无冬城 · 城门","observations":"你来到城门，打听两位骑手何时离城。"},ctx)
        other=copy.deepcopy(ctx);other.pop("护送开场原文边界");other["输入"]="我不按原书，另选开场，在凡达林处理自己的事。"
        opening.frame(other,initial);self.assertNotIn("护送开场原文边界",other)
