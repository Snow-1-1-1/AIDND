import unittest
from unittest.mock import patch

from adventures.lost_mine import adventure_delivery as delivery
from books import library
from dm import narration, protocol_commands, worldbook
from engine import custody, protocols, rules
from engine import rules_travel as travel
from llm import deepseek


def _make_wizard(state):
    rules.apply(
        state,
        [
            {
                "op": "create",
                "name": "林逸尘",
                "class": "法师",
                "race": "高等精灵",
                "background": "智者",
            }
        ],
    )


class Round6StateArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        library.prepare()

    def test_pending_transfer_lifecycle_and_no_double_settlement(self):
        s = rules.initial()
        _make_wizard(s)
        s["minutes"] = 3128.0
        s["scene_location"] = "凡达林 · 巴森补给店内"
        before_gold = s["party"]["hero"]["inventory"].get("金币", 0)

        # Turn N: Barthen counts 50 gp onto counter -> recorded explicitly in state["pending_transfers"]
        draft = {
            "observations": "他打开钱箱，把柜台上的五十金币数进一只旧皮袋推到你面前：“数清了，五十个。”",
            "location": "凡达林 · 巴森补给店内",
            "minutes": 2,
            "transfers": [
                {
                    "actor": "hero",
                    "direction": "receive",
                    "counterparty": "艾尔玛·巴森",
                    "item": "金币",
                    "quantity": 50,
                    "reason": "向艾尔玛·巴森借取赎金",
                    "witness": "把柜台上的五十金币数进一只旧皮袋推到你面前：“数清了，五十个。”",
                }
            ],
        }
        custody.record_pending(s, draft, {"当前地点": "凡达林 · 巴森补给店内", "累计游戏分钟": 3128.0})
        pending = custody.active_pending(s, "凡达林 · 巴森补给店内", 3130.0)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["quantity"], 50)
        self.assertEqual(custody.active_pending(s, "凡达林 · 镇公所楼上", 3130.0), [])

        # Protocol automatically exposes custody schema when pending_transfers exists
        contract = protocols.assemble(s, {"输入": "我继续"})
        self.assertIn("custody", contract)

        # Turn N+1: settle via custody(mode="settle") -> atomic +50 gp and removes pending transfer
        tid = pending[0]["id"]
        out = rules.apply(s, [{"op": "custody", "mode": "settle", "transfer_id": tid}])
        self.assertEqual(s["party"]["hero"]["inventory"]["金币"], before_gold + 50)
        self.assertEqual(custody.active_pending(s, "凡达林 · 巴森补给店内", 3130.0), [])
        self.assertTrue(any("艾尔玛·巴森" in line and "+50" in line for line in out))

        # Re-settling same transfer_id fails cleanly (idempotent / no double credit)
        with self.assertRaisesRegex(ValueError, "未找到待交接记录"):
            rules.apply(s, [{"op": "custody", "mode": "settle", "transfer_id": tid}])

    def test_item_op_consumes_matching_pending_transfer(self):
        s = rules.initial()
        _make_wizard(s)
        s["minutes"] = 100.0
        s["scene_location"] = delivery.SHOP
        draft = {
            "observations": "巴森把五十金币装袋搁在柜台上。",
            "location": delivery.SHOP,
            "minutes": 0,
            "transfers": [
                {
                    "direction": "receive",
                    "counterparty": "艾尔玛·巴森",
                    "item": "金币",
                    "quantity": 50,
                    "witness": "巴森把五十金币装袋搁在柜台上。",
                }
            ],
        }
        custody.record_pending(s, draft, {"当前地点": delivery.SHOP, "累计游戏分钟": 100.0})
        self.assertEqual(len(s["pending_transfers"]), 1)

        # Direct item op matching pending_transfer automatically consumes it
        rules.apply(s, [{"op": "item", "actor": "hero", "item": "金币", "quantity": 50, "reason": "借取赎金"}])
        self.assertEqual(s["pending_transfers"], [])
        from dm import retrieval
        world = {"location": delivery.SHOP, "elapsed": 100.0, "epoch": 0, "memories": [], "people": {}, "story": []}
        ctx = retrieval.context("点清五十金币", [], s, world, [], "")
        ledger = ctx["权威角色与战局"].get("近期账本变动", [])
        self.assertTrue(any(row["item"] == "金币" and row["quantity"] == 50 for row in ledger))

    def test_escrow_deducts_spellbook_prevents_double_pledge_and_returns_atomically(self):
        s = rules.initial()
        _make_wizard(s)
        s["scene_location"] = "凡达林南道 · 废弃伐木营地"
        self.assertEqual(s["party"]["hero"]["inventory"].get("法术书"), 1)

        # Pledge spellbook into explicit escrow ledger
        rules.apply(
            s,
            [
                {
                    "op": "custody",
                    "mode": "escrow",
                    "actor": "hero",
                    "holder": "营地头目",
                    "item": "法术书",
                    "quantity": 1,
                    "condition": "明午携五十金币赎回",
                    "reason": "押给营地头目作信物",
                }
            ],
        )
        self.assertEqual(s["party"]["hero"]["inventory"].get("法术书"), 0)
        escrow = custody.active_escrow(s, "hero")
        self.assertEqual(len(escrow), 1)
        self.assertEqual(escrow[0]["holder"], "营地头目")

        # Cannot pledge spellbook a second time (Barthen cannot take what is already in escrow!)
        with self.assertRaisesRegex(ValueError, "不足"):
            rules.apply(
                s,
                [
                    {
                        "op": "custody",
                        "mode": "escrow",
                        "actor": "hero",
                        "holder": "艾尔玛·巴森",
                        "item": "法术书",
                        "quantity": 1,
                        "reason": "重复抵押法术书",
                    }
                ],
            )
        # Cannot even register a pending give transfer for an item not in inventory
        bad_draft = {
            "observations": "巴森让你把法术书摆上柜台作押。",
            "location": delivery.SHOP,
            "minutes": 0,
            "transfers": [
                {
                    "direction": "give",
                    "counterparty": "艾尔玛·巴森",
                    "item": "法术书",
                    "quantity": 1,
                    "escrow": True,
                    "witness": "巴森让你把法术书摆上柜台作押。",
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "没有足够数量"):
            custody.record_pending(s, bad_draft, {"当前地点": delivery.SHOP, "累计游戏分钟": 200.0})

        # Redeem from escrow -> atomically returns to inventory and clears escrow
        rules.apply(s, [{"op": "custody", "mode": "return_escrow", "escrow_id": escrow[0]["id"]}])
        self.assertEqual(s["party"]["hero"]["inventory"].get("法术书"), 1)
        self.assertEqual(custody.active_escrow(s, "hero"), [])

    def test_state_driven_review_triggers_without_prose_regexes(self):
        s = rules.initial()
        _make_wizard(s)
        s["minutes"] = 3128.0
        s["scene_location"] = delivery.SHOP
        ctx = {
            "输入": "我继续",
            "当前地点": delivery.SHOP,
            "累计游戏分钟": 3128.0,
            "资料摘录": [],
            "世界档案": [],
            "protocol_intents": [],
            "主线与人物": {"最近主线锚点": [], "当前路线": "主线", "相关人物档案": {}},
            "权威角色与战局": {"minutes": 3128.0, "party": {"hero": {"name": "林逸尘", "inventory": {"金币": 10}}}},
        }
        # No pending transfer, no custody intent -> no unnecessary review
        self.assertFalse(narration._needs_review(ctx, {"ops": []}, [], s))

        # Explicit custody intent triggers review
        self.assertTrue(narration._needs_review({**ctx, "protocol_intents": ["custody"]}, {"ops": []}, [], s))

        # Explicit pending_transfers in state triggers review even when player only says "我继续"
        custody.record_pending(
            s,
            {
                "observations": "巴森把五十金币推到你手边。",
                "location": delivery.SHOP,
                "minutes": 0,
                "transfers": [
                    {
                        "direction": "receive",
                        "counterparty": "艾尔玛·巴森",
                        "item": "金币",
                        "quantity": 50,
                        "witness": "巴森把五十金币推到你手边。",
                    }
                ],
            },
            {"当前地点": delivery.SHOP, "累计游戏分钟": 3128.0},
        )
        self.assertTrue(narration._needs_review(ctx, {"ops": []}, [], s))

        # Unsettled pending transfer causes _review_scene to catch phantom claim and repair it
        phantom_draft = {
            "observations": "你把皮袋收进怀里，五十枚金币一枚不少。",
            "location": delivery.SHOP,
            "minutes": 0,
            "memories": [],
        }
        repaired_draft = {
            "observations": "装有五十金币的旧皮袋还搁在你手边的柜台上，等着你决定是否收下。",
            "location": delivery.SHOP,
            "minutes": 0,
            "memories": [],
        }
        verdicts = [
            phantom_draft,
            {"ok": False, "issues": "待交接实物尚未入账，背包金币仍为10，不得写已收进怀里。"},
            repaired_draft,
            {"ok": True, "issues": ""},
        ]
        with patch.object(deepseek, "ask", side_effect=verdicts) as ask:
            resolved = narration.resolve(ctx, {"ops": []}, [], [], s, people={})
        self.assertEqual(ask.call_count, 4)
        self.assertNotIn("一枚不少", resolved["observations"])

    def test_return_time_follows_semantic_time_skip_field(self):
        ctx = {
            "输入": "我说五十个金币，明天中午前回来",
            "当前地点": "凡达林南道 · 废弃伐木营地",
            "累计游戏分钟": 2251,
            "主线与人物": {"相关人物档案": {}},
        }
        # Semantic classifier marks spoken promise as time_skip="none" -> zero jump
        self.assertEqual(narration.return_time({**ctx, "time_skip": "none"}), 0)
        # Semantic classifier marks real next-day return as "next_day_return" -> advances to next day
        self.assertEqual(
            narration.return_time({**ctx, "输入": "我等到次日回访", "time_skip": "next_day_return"}),
            1440 - (2251 % 1440),
        )

    def test_worldbook_validate_resolves_alias_interest_and_degrades_on_last_attempt(self):
        ctx = {
            "资料摘录": [],
            "本轮利益交锋对象": ["艾尔玛·巴森"],
            "主线与人物": {
                "当前路线": "主线",
                "最近主线锚点": [],
                "相关人物档案": {
                    "坡上草棚守火人": {
                        "别名": ["瘦脸汉子"],
                        "利害档案": {
                            "性格": "警觉",
                            "底线": "不让生人靠近",
                            "作风": "先喝问再动手",
                            "态度": "催促",
                            "利害关系": "守着草棚",
                            "手段": "灰色",
                            "阶段": 2,
                            "劝退原话": "你要走，我不拦；你要留，就得按这儿的规矩来。",
                        },
                    }
                },
            },
        }
        draft_alias = {
            "observations": "瘦脸汉子把弩一横，眯着眼看你。",
            "npc_updates": [
                {
                    "name": "瘦脸汉子",
                    "field": "关系",
                    "subject": "主角",
                    "fact": "瘦脸汉子仍保持戒备。",
                    "cause": "玩家空手归来。",
                    "source": "现场",
                    "interest": {"impact": "中性", "attitude": "戒备"},
                }
            ],
            "storyline": {"route": "主线"},
        }
        worldbook.validate(draft_alias, {**ctx, "本轮利益交锋对象": []}, last_attempt=False)

        draft_bad_interest = {
            "observations": "巴森皱了皱眉，把算盘往旁边一推。",
            "npc_updates": [
                {
                    "name": "艾尔玛·巴森",
                    "field": "关系",
                    "subject": "主角",
                    "fact": "巴森对空口字据不满。",
                    "cause": "条款不清",
                    "source": "现场",
                    "interest": {"impact": "施压", "attitude": "不满"},
                }
            ],
            "storyline": {"route": "主线", "id": "", "cause": ""},
        }
        with self.assertRaises(ValueError):
            worldbook.validate(draft_bad_interest, ctx, last_attempt=False)
        worldbook.validate(draft_bad_interest, ctx, last_attempt=True)
        self.assertNotIn("interest", draft_bad_interest["npc_updates"][0])

    def test_travel_known_corridor_state_and_clean_lost_location(self):
        self.assertEqual(travel._format_lost_location("凡达林 · 镇公所楼上"), "凡达林附近 · 偏离原路线")
        self.assertEqual(travel._format_lost_location("凡达林南道 · 坡上密林 · 草棚外"), "凡达林南道附近 · 偏离原路线")

        refs = [library.read(sid) for sid in (travel.PACE, travel.MARCH, travel.NAV, travel.TERRAIN)]
        s = rules.initial()
        _make_wizard(s)
        # First trip on road records known corridor in state["travel"]["known_corridors"]
        rules.apply(
            s,
            [{"op": "travel", "pace": "正常", "hours": 1, "destination": "伐木营地", "road": True}],
            refs,
            travel_context={"origin": "凡达林 · 主街", "request": "沿南道去伐木营地", "routes": []},
        )
        self.assertIn(["伐木营地", "凡达林"], s["travel"]["known_corridors"])

        # Return trip along the already-walked corridor skips wild nav purely via state (no phrase regex!)
        with patch("engine.checks.dice", side_effect=AssertionError("known corridor should not roll wild nav")):
            out = rules.apply(
                s,
                [{"op": "travel", "pace": "快速", "hours": 1, "destination": "凡达林", "terrain": "森林", "navigate": "hero"}],
                refs,
                travel_context={"origin": "伐木营地 · 木棚后", "request": "回镇", "routes": []},
            )
        self.assertFalse(s["travel"]["last"]["lost"])
        self.assertIn("沿明确路线前进。", out)

        # Uncharted wilderness still rolls navigation and formats lost location without indoor room suffix
        s2 = rules.initial()
        _make_wizard(s2)
        with patch("engine.checks.dice", side_effect=[1, 2]):
            rules.apply(
                s2,
                [{"op": "travel", "pace": "正常", "hours": 1, "destination": "未知深谷", "terrain": "森林", "navigate": "hero"}],
                refs,
                travel_context={"origin": "凡达林 · 镇公所楼上", "request": "去深谷", "routes": []},
            )
        self.assertTrue(s2["travel"]["last"]["lost"])
        self.assertEqual(s2["travel"]["last"]["location"], "凡达林附近 · 偏离原路线")

    def test_barthen_delivery_guard_allows_loan_blocks_escort_fee_and_protocol_commands_work(self):
        s = rules.initial()
        _make_wizard(s)
        shop_ctx = {"当前地点": delivery.SHOP, "输入": "我把钱袋收好，点清五十枚金币"}
        delivery.guard_plan(s, [{"op": "item", "actor": "hero", "item": "金币", "quantity": 50, "reason": "巴森交付的五十金币赎金借款"}], shop_ctx)
        with self.assertRaisesRegex(ValueError, "barthen_delivery"):
            delivery.guard_plan(s, [{"op": "item", "actor": "hero", "item": "金币", "quantity": 10, "reason": "护送报酬"}], shop_ctx)

        # Protocol commands helper works cleanly outside turns._run()
        world = {"location": delivery.SHOP, "elapsed": 0, "epoch": 0}
        res = protocol_commands.checkpoint("我身上还有多少钱", s, world, [])
        self.assertIsNotNone(res)
        self.assertIn("金币", res["fixed_reply"])


if __name__ == "__main__":
    unittest.main()
