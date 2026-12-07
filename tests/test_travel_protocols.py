import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adventures.lost_mine import adventure_road as road
from dm import campaign, director
from engine import protocols, rules, rules_travel, transactions


class TravelProtocolTests(unittest.TestCase):
    def setUp(self):
        self.state = rules.initial()
        rules.apply(self.state, [{"op": "create", "class": "战士", "race": "人类", "background": "士兵", "name": "阿茴"}])

    def test_travel_contract_follows_intent_input_and_journey(self):
        for ctx in ({"输入": "我驾着货车出发前往凡达林"}, {"输入": "继续走"},
                    {"protocol_intents": ["travel"]}, {"受托货车仍可用": True}):
            with self.subTest(ctx=ctx):
                guide = protocols.assemble(self.state, ctx)
                self.assertIn("travel", guide)
                self.assertIn("transport", guide)
        self.assertIn("transport", protocols.assemble({**self.state, "road_journey": {"miles": 3}}))

    def test_exploration_contracts_are_selective(self):
        base = protocols.assemble(self.state, {"protocol_intents": ["combat"]})
        for op in ("transport", "drink_healing_potion", "social_request"):
            self.assertNotIn(op, base)
        self.assertLessEqual(len(base), 4847)
        self.assertIn("social_request", protocols.assemble(self.state, {"输入": "我请求守卫放行"}))
        self.state["party"]["hero"]["inventory"]["强效治疗药水"] = 1
        self.assertIn("drink_healing_potion", protocols.assemble(self.state))
        self.assertIn("provisions", protocols.assemble(self.state, {"输入": "找水装满水袋"}))

    def test_special_contracts_follow_their_sources_and_owners(self):
        hero = self.state["party"]["hero"]
        for item, operation in (("防护法杖", "staff_mage_armor"), ("法力再生珍珠", "pearl_of_power"), ("公羊戒指", "ram_ring")):
            with self.subTest(item=item):
                hero["inventory"][item] = 1
                self.assertIn(operation, protocols.assemble(self.state))
                del hero["inventory"][item]
        for question, operation in (("立定跳远", "jump"), ("我想休养", "recuperate"), ("改人设", "character_detail"),
                                    ("我想赎罪", "oath_atone"), ("启用破誓者选项", "oathbreak")):
            self.assertIn(operation, protocols.assemble(self.state, {"输入": question}))
        guide = protocols.assemble(self.state, sources=[{"id": "dmg:t-dice-example"}])
        for operation in ("book_option", "book_table", "book_progress"):
            self.assertIn(operation, guide)
        ctx = director.context("我要交货", [], self.state, {**director.fresh_world(), "location": "凡达林 · 巴森补给店"}, [], "")
        self.assertIn("barthen_delivery", protocols.assemble(self.state, ctx))

    def test_saved_wagon_journey_commits_travel_at_encounter(self):
        world = director.fresh_world()
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, AIDM_SAVE=str(Path(folder)/"table.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?,world=?", (campaign.dump(self.state), campaign.dump(world)))
            campaign.run("start", "开始吧")
            with campaign.connection() as db:
                self.assertEqual(campaign.game(db)[1]["location"], "无冬城 · 货车旁")
            def model(system, payload, **options):
                if options["stage"] == "规则裁定":
                    self.assertIn(rules_travel.SCHEMA, system)
                    return {"ops": [{"op": "travel", "transport": "货车", "road": True,
                                     "destination": "凡达林", "days": 3, "pace": "正常"}],
                            "evidence": [{"id": rules_travel.PACE, "quote": "正常 300 尺 3 里 24 里"},
                                         {"id": rules_travel.MARCH, "quote": "乘坐客车，货车，或其他陆上载具的角色可以自选旅行步调"}]}
                return {"intent": "other"}

            with patch.object(transactions, "apply", wraps=transactions.apply) as apply, patch("dm.deepseek.ask", side_effect=model) as ask:
                campaign.run("drive-to-waypoint", "我驾着货车出发前往凡达林，沿路按正常步调走三天。")
            self.assertIn("规则裁定", [call.kwargs["stage"] for call in ask.call_args_list])
            self.assertTrue(any(op.get("op") == "travel" for call in apply.call_args_list for op in call.args[1]))
            with campaign.connection() as db:
                state, world = campaign.game(db)
            self.assertEqual(world["location"], road.SITE)
            self.assertEqual(state["travel"]["hero_last"]["location"], road.SITE)
            self.assertIsNotNone(road.record(state))
