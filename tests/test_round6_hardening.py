import unittest
from unittest.mock import patch

from books import library
from dm import narration, worldbook
from engine import rules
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


class Round6HardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        library.prepare()

    def test_return_time_ignores_spoken_promises_and_deadlines(self):
        ctx = {
            "当前地点": "凡达林南道 · 废弃伐木营地",
            "累计游戏分钟": 2251,
            "主线与人物": {"相关人物档案": {}},
        }
        # Exact T46 blind-test utterance that previously jumped +629 minutes to Day 3 06:00.
        for spoken in (
            "我说五十个金币，明天中午前回来",
            "我提议明天中午回来赎人",
            "我答应他次日天亮前回来送钱",
            "我跟巴森说好明天回来结账",
            "我在字据上写明天回来还清",
            "“明天中午前回来，”我朝头儿点点头",
        ):
            self.assertEqual(narration.return_time({**ctx, "输入": spoken}), 0, spoken)

        # Genuine next-day waits and return visits still advance the clock.
        self.assertGreater(narration.return_time({**ctx, "输入": "我等到第二天再去拜访他"}), 0)
        self.assertGreater(narration.return_time({**ctx, "输入": "第二天一早我回到铺子赴约"}), 0)

    def test_continuation_after_npc_offer_does_not_bypass_planner(self):
        barthen_offer = [
            {"role": "user", "text": "那就把期限缩到一个月，我认这个数"},
            {
                "role": "assistant",
                "text": "他打开钱箱，把柜台上的五十金币一枚一枚数进一只旧皮袋，推到袋口朝你这边：“数清了，五十个。”",
            },
        ]
        self.assertTrue(narration.continuation_needs_plan("我继续", barthen_offer))
        self.assertTrue(narration.continuation_needs_plan("好", barthen_offer))
        self.assertTrue(narration.continuation_needs_plan("拿走", barthen_offer))

        quiet_scene = [
            {"role": "user", "text": "我看看天色"},
            {"role": "assistant", "text": "风从松林间吹过，远处乌云缓缓散开。"},
        ]
        self.assertFalse(narration.continuation_needs_plan("我继续", quiet_scene))

    def test_zero_op_continue_draft_claiming_coins_or_pledge_triggers_review(self):
        ctx = {
            "输入": "我继续",
            "当前地点": "凡达林 · 巴森补给店内",
            "累计游戏分钟": 3135,
            "资料摘录": [],
            "世界档案": [],
            "主线与人物": {"最近主线锚点": [], "当前路线": "主线", "相关人物档案": {}},
            "权威角色与战局": {"minutes": 3135, "party": {"hero": {"name": "林逸尘", "inventory": {"金币": 10}}}},
        }
        phantom_draft = {
            "observations": "你把皮袋收进怀里，五十枚金币一枚不少，沉甸甸地压着衣襟。",
            "location": "凡达林 · 巴森补给店内",
            "minutes": 0,
            "memories": [],
        }
        self.assertTrue(narration._needs_review(ctx, {"ops": []}, [], phantom_draft))

        pledge_draft = {
            "observations": "头儿把那本册子从你腰后抽了出来，往自己怀里一塞：“这玩意儿我收着。”",
            "location": "凡达林南道 · 废弃伐木营地",
            "minutes": 0,
            "memories": [],
        }
        self.assertTrue(narration._needs_review(ctx, {"ops": []}, [], pledge_draft))
        self.assertTrue(narration.mechanical_request("我把法术书押给他当信物"))

        # End-to-end inside narration.resolve: phantom 50 gp on "我继续" with ops=[] is caught and repaired!
        good_draft = {
            "observations": "柜台上的皮袋还搁在你手边，巴森正等着你收起钱袋动身。",
            "location": "凡达林 · 巴森补给店内",
            "minutes": 0,
            "memories": [],
        }
        state = rules.initial()
        _make_wizard(state)
        state["party"]["hero"]["inventory"]["金币"] = 10
        state["minutes"] = 3135
        verdicts = [
            phantom_draft,
            {"ok": False, "issues": "本轮未执行 item，背包仍为 10 金币，不得叙述五十枚金币一枚不少。"},
            good_draft,
        ]
        with patch.object(deepseek, "ask", side_effect=verdicts) as ask:
            resolved = narration.resolve(ctx, {"ops": []}, [], [], state, people={})
        self.assertEqual(ask.call_count, 3)
        self.assertNotIn("五十枚金币一枚不少", resolved["observations"])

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
        # Using alias "瘦脸汉子" should find prior profile & preserved warning without error!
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
        ctx_no_trade = {**ctx, "本轮利益交锋对象": []}
        worldbook.validate(draft_alias, ctx_no_trade, last_attempt=False)

        # Missing warning quote raises on early attempts, but degrades cleanly on last_attempt=True.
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
                    "interest": {"impact": "施压", "attitude": "不满"},  # missing profile on new NPC
                }
            ],
            "storyline": {"route": "主线", "id": "", "cause": ""},
        }
        with self.assertRaises(ValueError):
            worldbook.validate(draft_bad_interest, ctx, last_attempt=False)
        worldbook.validate(draft_bad_interest, ctx, last_attempt=True)
        self.assertNotIn("interest", draft_bad_interest["npc_updates"][0])

    def test_travel_known_road_skips_wild_nav_and_lost_location_strips_indoor_room(self):
        self.assertEqual(travel._format_lost_location("凡达林 · 镇公所楼上"), "凡达林附近 · 偏离原路线")
        self.assertEqual(travel._format_lost_location("凡达林南道 · 坡上密林 · 草棚外"), "凡达林南道附近 · 偏离原路线")
        self.assertEqual(travel._format_lost_location("冒险启程前"), "无冬城附近 · 偏离原路线")

        refs = [library.read(sid) for sid in (travel.PACE, travel.MARCH, travel.NAV, travel.TERRAIN)]
        # On explicit road / town departure, omitting road:true should not trigger wilderness survival check.
        s = rules.initial()
        _make_wizard(s)
        ctx_road = {"origin": "凡达林 · 镇公所楼上", "request": "说完我就出镇南行，直奔伐木营地", "routes": []}
        with patch("engine.checks.dice", side_effect=AssertionError("known road should not roll wilderness navigation")):
            out = rules.apply(
                s,
                [{"op": "travel", "pace": "快速", "hours": 1, "destination": "伐木营地", "terrain": "森林", "navigate": "hero"}],
                refs,
                travel_context=ctx_road,
            )
        self.assertFalse(s["travel"]["last"]["lost"])
        self.assertIn("沿明确路线前进。", out)

        # Off-road wilderness still rolls navigation and formats lost location cleanly without indoor suffix!
        s2 = rules.initial()
        _make_wizard(s2)
        ctx_wild = {"origin": "凡达林 · 镇公所楼上", "request": "我钻进陌生密林抄近道", "routes": []}
        with patch("engine.checks.dice", side_effect=[1, 2]):
            rules.apply(
                s2,
                [{"op": "travel", "pace": "正常", "hours": 1, "destination": "营地", "terrain": "森林", "navigate": "hero"}],
                refs,
                travel_context=ctx_wild,
            )
        self.assertTrue(s2["travel"]["last"]["lost"])
        self.assertEqual(s2["travel"]["last"]["location"], "凡达林附近 · 偏离原路线")

    def test_bidirectional_item_ledger_for_loan_and_collateral_pledge(self):
        s = rules.initial()
        _make_wizard(s)
        hero = s["party"]["hero"]
        before_gold = hero["inventory"].get("金币", 0)
        self.assertEqual(hero["inventory"].get("法术书"), 1)

        # Outbound collateral pledge (-1 法术书)
        rules.apply(s, [{"op": "item", "actor": "hero", "item": "法术书", "quantity": -1, "reason": "押给营地头目作信物"}])
        self.assertEqual(s["party"]["hero"]["inventory"].get("法术书"), 0)
        # Cannot pledge spellbook a second time once gone!
        with self.assertRaisesRegex(ValueError, "物品不足"):
            rules.apply(s, [{"op": "item", "actor": "hero", "item": "法术书", "quantity": -1, "reason": "再次抵押法术书"}])

        # Inbound NPC loan (+50 金币)
        rules.apply(s, [{"op": "item", "actor": "hero", "item": "金币", "quantity": 50, "reason": "向艾尔玛·巴森借取赎金"}])
        self.assertEqual(s["party"]["hero"]["inventory"].get("金币"), before_gold + 50)

        # Barthen's delivery guard allows ransom loans even when reason says "交付", while still blocking wagon escort fees.
        from adventures.lost_mine import adventure_delivery as delivery
        shop_ctx = {"当前地点": delivery.SHOP, "输入": "我把钱袋收好，点清五十枚金币"}
        delivery.guard_plan(s, [{"op": "item", "actor": "hero", "item": "金币", "quantity": 50, "reason": "巴森交付的五十金币赎金借款"}], shop_ctx)
        with self.assertRaisesRegex(ValueError, "barthen_delivery"):
            delivery.guard_plan(s, [{"op": "item", "actor": "hero", "item": "金币", "quantity": 10, "reason": "护送报酬"}], shop_ctx)


if __name__ == "__main__":
    unittest.main()
