"""Regression coverage for manuscript routing through the regular turn engine."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import director
from dm import handbook_service as handbook
from books import library
from engine import rules
from dm import table_service as table_store
from dm import worldbook
from tests.test_quick_build import request
from tests.test_wizard_book_limit import BUILD


class CampaignRoutingTests(unittest.TestCase):
    def test_lost_mine_scene_search(self):
        world=director.fresh_world()
        hints={"searches":[{"kind":"campaign","q":"在凡达林见我"}],"mode":"交谈"}
        with patch("dm.retrieval.lookup_hints",return_value=hints):
            hits,*_=director.look_up("在凡达林见我",[],rules.initial(),world)
        self.assertTrue(any("在凡达林见我" in h["title"] for h in hits))

    def test_part_two_regular_turns(self):
        book="shattered_obelisk_part2"
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"campaign.sqlite3")),patch.dict(library.PATTERNS),patch.dict(library.LABELS),patch.object(library,"DB"),patch.object(library,"_ready",None):
            library.bind_adventure(book)
            table_store.initialize()
            table=table_store.create(book)
            with table_store.scope(table):
                self.run_table()

    def run_table(self):
        def say(text):
            return campaign.run(str(uuid.uuid4()),text)
        snap=say(BUILD.replace("其余","职业戏法选光亮术。其余"))
        self.assertIn("镇长",snap["messages"][-1]["text"])
        self.assertIn("companion",say(request("同伴","拂晓","人类","战士","士兵"))["party"])
        reading=say("给我看看玩家手册里不谐低语的原文。")["messages"][-1]
        self.assertTrue(reading["evidence"])
        with campaign.connection() as db:
            s,w=campaign.game(db)
            rules.apply(s,[{"op":"rest","kind":"long"}])
            db.execute("UPDATE game SET state=?",(campaign.dump(s),))
        preparation=say("今天只准备法师护甲")["messages"][-1]
        self.assertTrue(preparation["evidence"])
        with campaign.connection() as db:
            s,w=campaign.game(db)
            self.assertEqual(s["party"]["hero"]["spellbooks"]["法师"]["prepared"],["法师护甲"])
            rules.apply(s,[{"op":"spawn","id":"foe","monster":"畸变狂热者"},{"op":"start_combat","actors":["hero","foe"]}])
            s["combat"]["index"]=s["combat"]["order"].index("hero")
            db.execute("UPDATE game SET state=?",(campaign.dump(s),))
        ref=handbook.spell_references("光亮术")[0]
        plans=iter([{"ops":[{"op":"invalid"}]}, {"ops":[{"op":"cast","spell":"光亮术","target":"窗台石子"}],"evidence":[{"id":ref["id"],"quote":"持续时间：1 小时"}]}])
        stages=[]
        def model(system,payload,*,stage,**kwargs):
            stages.append(stage)
            if stage=="规则裁定":return next(plans)
            if stage=="场景与记忆" and stages.count(stage)==1:
                raise deepseek.ModelError("模拟叙事请求中断")
            return {"分流与检索词":{"mode":"行动","searches":[{"kind":"phb","q":"光亮术"}],"claims":[]},
                    "特殊法术裁定":{"ok":True,"decisions":[{"spell":"光亮术","resolution":"石子照亮周围。","subject":"窗台石子","trigger":"没有遮盖时照亮四周","end":"一小时或再次施放","lasting":True}]},
                    "场景与记忆":{"observations":"石子照亮了窗台。","location":"凡达林","minutes":0,"memories":[]},
                    "结算复核":{"ok":True}}[stage]
        with patch.object(deepseek,"ask",side_effect=model):
            action=str(uuid.uuid4())
            prompt="我使用材料包触碰石子，施放光亮术，然后把它留在窗台。"
            with self.assertRaisesRegex(deepseek.ModelError,"模拟叙事请求中断"):
                campaign.run(action,prompt)
            with campaign.connection() as db:
                self.assertEqual(db.execute("SELECT stage FROM turns WHERE id=?",(action,)).fetchone()[0],"rolled")
            message=campaign.run(action,prompt)["messages"][-1]
            self.assertEqual(campaign.run(action,prompt)["messages"][-1],message)
        self.assertEqual(stages.count("规则裁定"),2)
        self.assertIn(ref["id"],[h["id"] for h in message["evidence"]])
        self.assertIn("窗台",message["text"])
        self.assertIsNone(campaign.snapshot()["pending"])
