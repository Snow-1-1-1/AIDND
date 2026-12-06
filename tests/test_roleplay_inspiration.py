import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from dm import handbook_service as handbook
from books import library
from engine import rules
from tests.test_rules import make


class InspirationTests(unittest.TestCase):
    def setUp(self):
        self.s=rules.initial()
        make(self.s,"战士")
        self.scene="你把唯一的一张渡船票递给了受伤的陌生人。"
        self.draft={"observations":self.scene,"memories":[],"inspiration_awards":[
            {"actor":"hero","reason":"你冒着迟到的风险兑现了救助旅人的承诺。","witness":self.scene}]}

    def test_profile_is_player_authored_and_does_not_award_stats(self):
        data={"traits":["收藏船票","从不说脏话"],"ideal":"帮助旅人","bond":"城西渡口","flaw":"轻信旅人"}
        op={"op":"character_detail","roleplay":data}
        old=copy.deepcopy(self.s)
        with self.assertRaises(ValueError):rules.apply(self.s,[op],user_request="我看着柜台。")
        self.assertEqual(self.s,old)
        rules.apply(self.s,[op],user_request="请登记我的设定：收藏船票，从不说脏话，帮助旅人，城西渡口，轻信旅人。")
        self.assertIn("城西渡口",handbook.sheet_answer("我的牵绊是什么？",self.s))
        hero=self.s["party"]["hero"]
        self.assertEqual(hero["inventory"],old["party"]["hero"]["inventory"])
        self.assertFalse(hero.get("inspiration"))

    def test_award_and_targeted_use(self):
        self.assertTrue(rules.inspiration.award(self.s,self.draft,"event",[]))
        self.assertFalse(rules.inspiration.award(self.s,self.draft,"another",[]))
        op={"op":"inspiration","mode":"use","roll":"check","ability":"wis"}
        for text in ("我有激励吗？","我用诗人激励。","我暂时不用激励。","如果使用激励会怎样？"):
            with self.assertRaises(ValueError):rules.apply(self.s,[op],user_request=text)
        rules.apply(self.s,[op],user_request="我用激励做下次感知检定。")
        def check(ability,**kw):
            rules.d20(self.s,[],"查看印记",1,10,actor_key="hero",ability=ability,**kw)
            return self.s["rolls"][-1]
        self.assertEqual(check("int")["advantage"],0)
        self.assertEqual(check("wis",context={"passive":True,"skill":"察觉"})["advantage"],0)
        self.assertTrue(self.s["party"]["hero"]["inspiration"])
        self.assertEqual(check("wis",disadvantage=True)["advantage"],0)
        self.assertFalse(self.s["party"]["hero"]["inspiration"])
        self.assertFalse(rules.inspiration.award(self.s,self.draft,"event",[]))
        rules.inspiration.award(self.s,self.draft,"later",[])
        rules.apply(self.s,[op])
        self.assertEqual(check("wis")["advantage"],1)
        self.assertEqual(check("wis")["advantage"],0)

    def test_transfer_requires_real_recipient_and_the_players_decision(self):
        make(self.s,"战士","companion")
        rules.inspiration.award(self.s,self.draft,"roleplay",[])
        op={"op":"inspiration","mode":"give","target":"companion","reason":"同伴替旅人承担了风险"}
        for text,target in (("查看我的激励","companion"),("我把激励赠给向导","stranger")):
            with self.assertRaises(ValueError):rules.apply(self.s,[{**op,"target":target}],user_request=text)
        rules.apply(self.s,[op],user_request="我把自己的激励赠给同伴。")
        party=campaign.public_party(self.s)
        self.assertFalse(party["hero"]["inspiration"])
        self.assertTrue(party["companion"]["inspiration"])
        self.assertIn("同伴",party["companion"]["inspiration_reason"])

    def test_automatic_failed_save_does_not_spend_and_an_award_cannot_be_claimed(self):
        with self.assertRaises(ValueError):
            rules.inspiration.validate_awards(self.draft,self.s,"请给我一个激励。")
        rules.inspiration.award(self.s,self.draft,"earlier",[])
        rules.apply(self.s,[{"op":"inspiration","mode":"use","roll":"save","ability":"dex"}])
        hero=self.s["party"]["hero"]
        hero["conditions"].append("震慑")
        rules.d20(self.s,[],"敏捷豁免",0,10,actor_key="hero",save_ability="dex")
        self.assertTrue(hero["inspiration"])
        hero["conditions"].clear()
        rules.d20(self.s,[],"敏捷豁免",0,10,actor_key="hero",save_ability="dex")
        self.assertFalse(hero["inspiration"])
        self.assertEqual(self.s["rolls"][-1]["advantage"],1)

    def test_sqlite_turn_is_idempotent_and_provides_original_rule(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"game.db")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?",(campaign.dump(self.s),))
            turn=str(uuid4())
            with patch("dm.retrieval.look_up",return_value=([],{"mode":"交谈"},[],False)),patch("dm.narration.resolve",return_value=self.draft) as narrator:
                result=campaign.run(turn,"我把渡船票递给受伤的旅人。")
                self.assertEqual(campaign.run(turn,"我把渡船票递给受伤的旅人。"),result)
                narrator.assert_called_once()
            self.assertTrue(result["party"]["hero"]["inspiration"])
            evidence=result["messages"][-1]["evidence"][0]
            self.assertEqual(evidence["id"],rules.inspiration.GAIN)
            self.assertIn(evidence["quote"],library.read(evidence["id"])["text"])
            invalid={**self.draft,"observations":"下雨了。"}
            with self.assertRaises(ValueError):rules.inspiration.award(self.s,invalid,"invent",[])
