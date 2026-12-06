import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import dmg_facts
from books import library


RING="我戴着公羊戒指，消耗2发充能攻击一个60尺内能看见的生物，命中后它受到多少伤害并被推开多远？"
STEED="我骑乘速度100尺的魅影驹以快速步调旅行，1小时能走多少里？"
SHIELD="我左臂持盾，敌人从我的左后方攻击我，盾牌的AC加值还算吗？"


class HandbookExamples(unittest.TestCase):
    def test_squeezing_cost_and_combat_modifiers(self):
        from dm import handbook_service as handbook
        text,refs=handbook.local_facts("挤过狭窄通道，前进10尺要多少移动力？")
        for fact in ("前进 10 尺需要 20 尺","敏捷豁免有劣势","攻击检定有优势"):
            self.assertIn(fact,text)
        self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
        self.assertIsNone(handbook.local_facts("我挤过狭窄通道，然后袭击地精。"))

    def result(self,q,*tokens):
        text,refs=dmg_facts.answer(q)
        for token in tokens:self.assertIn(token,text)
        for ref in refs:self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        return text

    def test_shield_default_facing_arc_and_bisected_cells(self):
        self.result(SHIELD,"AC 加 2","单凭方位描述","一半在左侧弧、一半在后弧，归左侧弧，可以计入")
        self.result(SHIELD.replace("左臂","右臂").replace("左后方","左弧"),"右臂持盾","题中指定的弧区不能获得")
        self.result(SHIELD.replace("左后方","前弧"),"题中指定的弧区能获得")
        self.assertIsNone(dmg_facts.answer("我左臂持盾，现在改变朝向并用反应拦住地精；护甲等级还算吗？"))

    def test_printed_paces_charges_and_actual_actions(self):
        for charge,damage,move in [("一","2d10","5 尺"),("2","4d10","10 尺"),("三","6d10","15 尺")]:
            self.result(RING.replace("2发",charge+"发"),damage,move)
        self.result(RING.replace("2发","4发"),"1 至 3","不能按 4 发结算")
        for pace,distance in [("普通",10),("快速",13),("慢速",7)]:self.result(STEED.replace("快速",pace),f"1 小时可行 {distance} 里")
        for action in ("我戴着公羊戒指，立即消耗两发充能攻击铜铃，再算伤害。","我以快速步调骑魅影驹赶往凡达林，1小时能走多少里？",
                       STEED.replace("100尺","60尺"),STEED.replace("1小时","5小时"),"公羊戒指消耗两发充能打门，能推开多远？"):
            self.assertIsNone(dmg_facts.answer(action),action)

    def test_normal_chat_answers_without_creating_or_changing_party(self):
        with TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"table.sqlite3")),patch("dm.deepseek.ask",side_effect=AssertionError):
            campaign.init()
            with campaign.connection() as db:before=campaign.game(db)
            for q in (SHIELD,RING,STEED):
                uid=str(uuid4());snap=campaign.run(uid,q);reply=snap["messages"][-1]
                self.assertEqual(reply["stats"]["calls"],0);self.assertEqual(reply["rolls"],[])
                self.assertTrue(reply["evidence"]);self.assertEqual(campaign.run(uid,q),snap)
            with campaign.connection() as db:self.assertEqual(campaign.game(db),before)
