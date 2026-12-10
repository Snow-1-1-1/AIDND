import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import uuid

import app as web_app
from adventures.lost_mine import adventure_delivery
from books import library
from dm import action_plans, campaign, director, narration, retrieval, worldbook
from engine import protocols, rules, rules_travel
from storage import persistence
from tests.test_rules import make


class Round5HardeningTests(unittest.TestCase):
    def test_p0_deadlock_recovery_hidden_roll_and_force_cancel_and_safe_502(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"AIDM_SAVE": str(Path(folder) / "deadlock.sqlite3")}):
            persistence.init()
            with persistence.connection() as db:
                st, w = persistence.game(db)
                make(st, "法师", name="林逸尘")
                db.execute("UPDATE game SET state=?", (persistence.dump(st),))

            # 1) Turn 38 reproduction: stage="rolled", 1 hidden roll, 3 failed narration calls -> cancel() succeeds!
            tid = str(uuid.uuid4())
            persistence.start(tid, "我下到洼地边上看看")
            with persistence.connection() as db:
                st, w = persistence.game(db)
            persistence.advance(tid, "new", "rolled", {
                "state": st, "world": w, "plan": {"ops": []}, "outcomes": [],
                "rolls": [{"text": "察觉：d20 [12] +1 = 13", "hidden": True}],
            })
            with persistence.connection() as db:
                for _ in range(3):
                    db.execute("INSERT INTO api_calls VALUES(?,?,?,?,?,?,?)", (tid, "场景与记忆", 3000, 9000, 200, 0, 0))
            persistence.cancel(tid)
            self.assertIsNone(campaign.snapshot()["pending"])

            # 2) Public roll stuck turn: normal cancel still respects anti-save-scum, force=True clears cleanly
            tid2 = str(uuid.uuid4())
            persistence.start(tid2, "我翻窗")
            persistence.advance(tid2, "new", "rolled", {
                "state": st, "world": w, "plan": {"ops": []}, "outcomes": ["翻窗成功"],
                "rolls": [{"text": "翻窗：d20 [4] +1 = 5", "hidden": False}],
            })
            with self.assertRaises(persistence.Conflict):
                persistence.cancel(tid2)
            persistence.cancel(tid2, force=True)
            self.assertIsNone(campaign.snapshot()["pending"])

        # 3) Unified 502 error sanitizer strips PHB refs, quotes, witness, 资料id
        leaked = web_app._safe_model_error(
            ValueError("本轮动作未通过规则校验（引文必须逐字连续匹配标出的原文。请核对 phb:r178-470 中的「求生 Survival。」）")
        )
        self.assertNotIn("phb:r178-470", leaked)
        self.assertNotIn("引文必须逐字", leaked)
        leaked2 = web_app._safe_model_error(
            ValueError("场景与记录未能对齐。公开记录的witness须从最终场景逐字引用；人物来源须为现场或本轮资料id")
        )
        self.assertNotIn("witness", leaked2)
        self.assertNotIn("资料id", leaked2)

    def test_offscreen_rumor_metadata_decoupled_on_last_attempt_and_fallback_first_person(self):
        ctx = {
            "输入": "我问他红标帮那伙人的事",
            "当前地点": "凡达林 · 石丘旅馆",
            "世界档案": [],
            "资料摘录": [],
            "权威角色与战局": rules.initial(),
            "主线与人物": {"相关人物档案": {}},
        }
        draft = {
            "observations": "托布伦压低声音说，红标帮那伙人近来在镇上横行，北边路上也不太平，常听说有地精出没。",
            "location": "凡达林 · 石丘旅馆",
            "minutes": 2,
            "memories": [
                # Paraphrased clue witness + missing secret anchor (caused 4x 502 in Round 5)
                {"kind": "clue", "topic": "北边地精传闻", "text": "北边有地精", "source": "现场",
                 "audience": "hero", "witness": "老板说北边常有地精出没", "anchor": "不存在的锚点"},
            ],
            "npc_updates": [
                # Spoken speaker name in source (caused 502 in Round 5)
                {"name": "红标帮", "field": "变化", "subject": "凡达林局势", "fact": "近来在镇上横行",
                 "cause": "向托布伦打听", "source": "托布伦·石丘"},
            ],
        }
        narration.align_witnesses(draft, allow_fallback=True)
        narration._validate_scene(draft, ctx, last_attempt=True)
        worldbook.validate(draft, ctx, last_attempt=True)
        self.assertEqual(draft["npc_updates"][0]["source"], "现场")
        # Clue cleanly downgraded to event with verbatim scene witness
        self.assertEqual(draft["memories"][0]["kind"], "event")
        self.assertIn(draft["memories"][0]["witness"], draft["observations"])

        # Fallback prose: hero uses second person "你", and check receipts never leak raw "d20 ["
        s = rules.initial()
        make(s, "战士", name="石锤·卡恩")
        s["combat"] = {"active": True, "order": ["hero", "g1"], "index": 0}
        prose = narration._plain_prose_fallback([
            "石锤·卡恩移动13尺。",
            "石锤·卡恩以长剑攻击瘦高男人：d20 [17] +5 = 22，命中目标",
            "野外导航 · 感知（求生）：d20 [20] +1 = 21，目标 5，成功",
        ], s, "老采石场空地")
        self.assertIn("你迈步拉近距离", prose)
        self.assertIn("你挥起长剑朝瘦高男人攻去", prose)
        self.assertNotIn("石锤·卡恩抢先", prose)
        self.assertNotIn("d20 [", prose)
        self.assertNotIn("目标 5", prose)

    def test_forced_march_barthen_delivery_looting_hostile_and_long_rest_24h(self):
        # 1) Forced march honors engine at_limit state for natural push-on phrasings
        for phrase in ("天还早，我再往前赶一段", "我赶着车继续往前走", "继续赶路，不停下来"):
            self.assertTrue(rules_travel.accepts_forced_march({"request": phrase, "last_scene": "八个小时里没敢松神。"}, at_limit=True), phrase)
        self.assertFalse(rules_travel.accepts_forced_march({"request": "就在路边扎营过夜", "last_scene": "已满八小时"}, at_limit=True))

        # 2) Barthen delivery accepts natural checkout/handover phrases & restores free-form escorted wagon
        s = rules.initial()
        make(s, "法师", name="林逸尘")
        s["scene_location"] = adventure_delivery.SHOP
        s["travel"] = {"hero_last": {"transport": "货车", "location": adventure_delivery.SHOP, "party": ["hero"]}}
        for phrase in ("都对得上，可以结账了", "我跟他进铺子拿钱"):
            adventure_delivery.guard_plan(s, [{"op": "barthen_delivery"}], {
                "当前地点": adventure_delivery.SHOP, "输入": phrase,
                "近期对话": [{"role": "assistant", "text": "艾尔玛核对完货单准备结账十枚金币。"}],
            })
        reply, out = adventure_delivery.payment(s, adventure_delivery.SHOP)
        self.assertIn("收齐了", reply)
        self.assertTrue(out)

        # 3) Looting items just narrated in recent scene is NOT blocked as unowned claim
        w = director.fresh_world()
        w["location"] = "老采石场空地"
        recent = [{"role": "assistant", "text": "你蹲下身翻检尸体，腰间的旧布袋里摸出七枚银币，碎石下还有一封旧信。"}]
        fake_hints = {
            "mode": "行动", "searches": [], "recall": "",
            "claims": [{"item": "七枚银币", "owner": "hero", "inventory_key": "", "mention": "银币"}],
            "requires_items": True,
        }
        with patch("dm.retrieval.lookup_hints", return_value=fake_hints):
            _, _, missing, _ = retrieval.look_up("我把银币和信都收起来，细看信", recent, s, w)
        self.assertEqual(missing, [])

        # 4) Colloquial hostile declarations detected cleanly without false-triggering peaceful verbs
        for hostile in ("我抬手就朝高个的脸上放冷冻射线", "我不管，再朝他们放一发", "我抡起长棍砸他脑袋"):
            self.assertTrue(protocols.is_hostile_declaration(hostile), hostile)
        for peaceful in ("我找人打听哪儿有地精", "我跟门口守卫打招呼", "我打算先放下包裹休息"):
            self.assertFalse(protocols.is_hostile_declaration(peaceful), peaceful)

        # 5) 24h long-rest rejection returns friendly unrolled choices instead of 502
        s_rest = rules.initial()
        make(s_rest, "战士", name="石锤·卡恩")
        s_rest["minutes"] = 540
        s_rest["party"]["hero"]["last_long_rest"] = 0
        ctx = {"输入": "我就在老松底下扎营", "当前地点": "老松下", "权威角色与战局": s_rest,
               "资料摘录": [], "世界档案": [], "近期对话": [], "先查书": False}
        with patch("dm.planning.plan_ops", return_value={"ops": [{"op": "rest", "kind": "long"}]}):
            plan, _, _, _ = action_plans.apply_plan(ctx, s_rest, [])
        self.assertIn("24 小时", plan.get("unrolled", ""))
        self.assertTrue(plan.get("reply_options"))

    def test_travel_location_normalization_never_stacks_or_uses_placeholder(self):
        s = rules.initial()
        make(s, "法师", name="林逸尘")
        sources = [library.read(sid) for sid in (rules_travel.PACE, rules_travel.MARCH)]

        # 1) Departing directly from "冒险启程前" uses "无冬城" instead of placeholder
        out = []
        rules_travel.apply(s, {"op": "travel", "pace": "正常", "hours": 8, "destination": "凡达林"}, out, sources,
                           ctx={"origin": "冒险启程前", "request": "我出发了，直接赶路"})
        self.assertEqual(s["travel"]["hero_last"]["location"], "无冬城 · 往凡达林 24里处")
        self.assertNotIn("冒险启程前", s["travel"]["hero_last"]["location"])

        # 2) Continuing from milestone-prefixed camp never duplicates "往凡达林 X里处 · 往凡达林 Y里处"
        s2 = rules.initial()
        make(s2, "法师", name="林逸尘")
        rules_travel.apply(s2, {"op": "travel", "pace": "正常", "hours": 1, "destination": "凡达林"}, [], sources,
                           ctx={"origin": "往凡达林 27里处 · 坡下草地营地", "request": "继续往西赶路"})
        loc2 = s2["travel"]["hero_last"]["location"]
        self.assertEqual(loc2, "往凡达林 3里处")
        self.assertEqual(loc2.count("里处"), 1)

        # 3) Short intra-town wagon ride arrives cleanly at shop instead of "凡达林 · 往凡达林 · 巴森补给 0.284里处"
        s3 = rules.initial()
        make(s3, "法师", name="林逸尘")
        s3["party"]["hero"]["inventory"]["货车"] = 1
        rules_travel.apply(s3, {"op": "travel", "pace": "正常", "minutes": 5, "transport": "货车",
                                "destination": "凡达林 · 巴森补给"}, [], sources,
                           ctx={"origin": "凡达林 · 木栅门前", "request": "把车赶到巴森补给店门口"})
        self.assertEqual(s3["travel"]["hero_last"]["location"], "凡达林 · 巴森补给")
        self.assertTrue(s3["travel"]["hero_last"]["arrived"])
