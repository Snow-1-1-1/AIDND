import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import uuid

from builder import quick_build as qb
from dm import campaign
from dm import director
from engine import rules
from tests import test_quick_build as base


class NoviceCreationTests(unittest.TestCase):
    setUp = base.QuickBuildTests.setUp

    def test_name_normalization_sentence_and_consent_accept_without_loop(self):
        # 1) DM proposed "莉芙·雀舌", player writes dotless full sentence "就叫莉芙雀舌啊..."
        state = rules.initial()
        recent = [
            {"role": "user", "text": "你随便给我起个名字吧，我啥都不懂，全听你的"},
            {"role": "assistant", "text": "好，叫「莉芙·雀舌」，轻足半身人游荡者，骗子背景。你点头我就建卡。"},
        ]
        op = {"op": "create", "name": "莉芙·雀舌", "race": "轻足半身人", "class": "游荡者", "background": "骗子"}
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op}):
            res = qb.setup_dialogue("就叫莉芙雀舌啊，你刚才不是说好了吗", state, director.fresh_world(), recent)
        self.assertTrue(res["outcomes"], res.get("fixed_reply"))
        self.assertEqual(state["party"]["hero"]["name"], "莉芙雀舌")
        self.assertEqual(state["party"]["hero"]["race"], "轻足半身人")
        self.assertEqual(state["party"]["hero"]["class"], "游荡者")

        # 2) Player simply nods ("行行行，就这个，咱们赶紧出发吧") to DM-proposed name
        state2 = rules.initial()
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op}):
            res2 = qb.setup_dialogue("行行行，就这个，咱们赶紧出发吧", state2, director.fresh_world(), recent)
        self.assertTrue(res2["outcomes"], res2.get("fixed_reply"))
        self.assertEqual(state2["party"]["hero"]["name"], "莉芙·雀舌")

        # 3) One-turn full delegation with naming
        state3 = rules.initial()
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op}):
            res3 = qb.setup_dialogue("我想演个机灵姑娘，你随便给我起个名字，全听你的直接建吧", state3, director.fresh_world(), [])
        self.assertTrue(res3["outcomes"], res3.get("fixed_reply"))
        self.assertEqual(state3["party"]["hero"]["name"], "莉芙·雀舌")

        # 4) Without user name or naming delegation, LLM must not fabricate a name,
        #    yet valid race/class/background are preserved in unfinished_hero.
        state4 = rules.initial()
        hallucinated = {"op": "create", "name": "艾伦", "race": "轻足半身人", "class": "游荡者", "background": "骗子"}
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": hallucinated}):
            res4 = qb.setup_dialogue("我想建个轻足半身人游荡者，骗子背景", state4, director.fresh_world(), [])
        self.assertFalse(state4["party"])
        self.assertIn("名字", res4["fixed_reply"])
        self.assertEqual(state4["unfinished_hero"]["race"], "轻足半身人")
        self.assertEqual(state4["unfinished_hero"]["class"], "游荡者")
        self.assertNotIn("name", state4["unfinished_hero"])

    def test_draft_persists_across_turns_and_clears_stale_fields_on_switch(self):
        state = rules.initial()
        world = director.fresh_world()

        # Turn 1: discuss proposes a Dragonborn Sorcerer draft
        discuss_sorc = {
            "mode": "discuss",
            "reply": "我建议：莉芙·雀舌，龙裔术士（龙族血脉·红龙），贵族背景。确认我就建卡。",
            "draft": {
                "name": "莉芙·雀舌",
                "race": "龙裔",
                "class": "术士",
                "background": "贵族",
                "subclass": "龙族血脉",
                "ancestry": "红龙",
                "dragon_ancestor": "红龙",
            },
        }
        with patch("llm.deepseek.ask", return_value=discuss_sorc):
            r1 = qb.setup_dialogue("帮我配个酷一点的施法者", state, world, [])
        self.assertFalse(state["party"])
        self.assertEqual(state["unfinished_hero"]["race"], "龙裔")
        self.assertEqual(state["unfinished_hero"]["class"], "术士")
        self.assertEqual(state["unfinished_hero"]["subclass"], "龙族血脉")
        self.assertEqual(state["unfinished_hero"]["choices"]["龙族先祖"], "红龙")
        self.assertEqual(state["unfinished_hero"]["choices"]["巨龙先祖"], ["红龙"])
        self.assertEqual(state["unfinished_hero"]["proposed_name"], "莉芙·雀舌")
        self.assertNotIn("name", state["unfinished_hero"])

        # Turn 2: even with empty recent window, confirming inherits the locked draft completely
        state_confirm = rules.initial()
        state_confirm["unfinished_hero"] = dict(state["unfinished_hero"])
        state_confirm["unfinished_hero"]["choices"] = dict(state["unfinished_hero"]["choices"])
        partial_op = {"op": "create", "race": "龙裔", "class": "术士", "background": "贵族"}
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": partial_op}):
            r_ok = qb.setup_dialogue("确认吧，就这样建", state_confirm, world, [])
        self.assertTrue(r_ok["outcomes"], r_ok.get("fixed_reply"))
        hero = state_confirm["party"]["hero"]
        self.assertEqual((hero["name"], hero["race"], hero["class"], hero["subclass"]), ("莉芙·雀舌", "龙裔", "术士", "龙族血脉"))
        self.assertEqual(hero["choices"]["龙族先祖"], "红龙")
        self.assertEqual(hero["choices"]["巨龙先祖"], ["红龙"])

        # Turn 3: player confirms name, then switches to Fighter -> stale Sorcerer/Dragonborn fields cleared
        with patch("llm.deepseek.ask", return_value={
            "mode": "discuss",
            "reply": "好，名字记作莉芙雀舌，换成半兽人战士、士兵背景。",
            "draft": {"name": "莉芙雀舌", "race": "半兽人", "class": "战士", "background": "士兵"},
        }):
            qb.setup_dialogue("我名字叫莉芙雀舌，别用法术了，换个会打架的", state, world, [])
        self.assertEqual(state["unfinished_hero"]["name"], "莉芙雀舌")
        self.assertEqual(state["unfinished_hero"]["race"], "半兽人")
        self.assertEqual(state["unfinished_hero"]["class"], "战士")
        self.assertNotIn("subclass", state["unfinished_hero"])
        self.assertNotIn("龙族先祖", state["unfinished_hero"].get("choices", {}))
        self.assertNotIn("巨龙先祖", state["unfinished_hero"].get("choices", {}))

    def test_delegated_dragonborn_sorcerer_english_spells_and_slot_routing(self):
        # Exact replay of Turns 7-10 where DM suggested "prestidigitation（小把戏）" + Red Dragonborn Sorcerer
        state = rules.initial()
        state["unfinished_hero"] = {"name": "莉芙雀舌"}
        recent = [
            {"role": "assistant", "text": "术士走龙族血脉、龙裔选红龙血统。戏法选火焰箭、冷冻射线、法师之手、prestidigitation（小把戏）；已知法术选燃烧之手、护盾术。"},
        ]
        op = {
            "op": "create",
            "name": "莉芙雀舌",
            "race": "龙裔",
            "class": "术士",
            "background": "贵族",
            "subclass": "龙族血脉",
            "ancestry": "红龙",
            "dragon_ancestor": "红龙",
            "cantrips": ["火焰箭", "冷冻射线", "法师之手", "prestidigitation（小把戏）"],
            "known": ["燃烧之手", "护盾术"],
        }
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op}):
            res = qb.setup_dialogue("好，都听你的，快建好让我出发", state, director.fresh_world(), recent)
        self.assertTrue(res["outcomes"], res.get("fixed_reply"))
        hero = state["party"]["hero"]
        self.assertEqual(hero["choices"]["龙族先祖"], "红龙")
        self.assertIn("魔法伎俩", hero["spells"])
        self.assertIn("护盾术", hero["spells"])

        # Dragonborn Draconic Sorcerer with ancestry="红龙" and omitted dragon_ancestor aligns both to 红龙
        state_align = rules.initial()
        op_align = {
            "op": "create",
            "name": "赤鳞",
            "race": "色彩龙裔",
            "class": "术士",
            "background": "贵族",
            "subclass": "龙族血脉",
            "ancestry": "红龙",
        }
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_align}):
            res_align = qb.setup_dialogue("确认吧，就这样建", state_align, director.fresh_world(), [
                {"role": "assistant", "text": "叫赤鳞，色彩龙裔红龙血统，龙族血脉术士，贵族背景。"}
            ])
        self.assertTrue(res_align["outcomes"], res_align.get("fixed_reply"))
        self.assertEqual(state_align["party"]["hero"]["choices"]["龙族先祖"], "红龙")
        self.assertEqual(state_align["party"]["hero"]["choices"]["巨龙先祖"], ["红龙"])

        # Delegated Dragonborn without named ancestry succeeds via delegation phrase
        state_del = rules.initial()
        op_del = {"op": "create", "name": "赤焰", "race": "龙裔", "class": "战士", "background": "士兵"}
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_del}):
            res_del = qb.setup_dialogue("叫赤焰，龙裔战士士兵，其余都听你的，快建吧", state_del, director.fresh_world(), [])
        self.assertTrue(res_del["outcomes"], res_del.get("fixed_reply"))
        self.assertIn("龙族先祖", state_del["party"]["hero"]["choices"])

        # LLM outputs "known" instead of "prepared" for Cleric -> auto-routed cleanly in setup_dialogue
        state_cleric = rules.initial()
        op_cleric = {
            "op": "create",
            "name": "白桦",
            "race": "人类",
            "class": "牧师",
            "background": "侍僧",
            "subclass": "生命领域",
            "known": ["曳光弹"],
        }
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_cleric}):
            res_cleric = qb.setup_dialogue("叫白桦，人类生命领域牧师侍僧，选曳光弹，其余按手册", state_cleric, director.fresh_world(), [])
        self.assertTrue(res_cleric["outcomes"], res_cleric.get("fixed_reply"))
        self.assertIn("曳光弹", state_cleric["party"]["hero"]["prepared"])

        # DM-hallucinated illegal spell in delegated build is dropped instead of deadlocking
        state_drop = rules.initial()
        recent_bad = [{"role": "assistant", "text": "术士戏法选火焰箭、不存在的假法术。"}]
        op_drop = {
            "op": "create",
            "name": "星火",
            "race": "人类",
            "class": "术士",
            "background": "贵族",
            "cantrips": ["火焰箭", "不存在的假法术"],
        }
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_drop}):
            res_drop = qb.setup_dialogue("叫星火，好，都听你的，快建吧", state_drop, director.fresh_world(), recent_bad)
        self.assertTrue(res_drop["outcomes"], res_drop.get("fixed_reply"))
        self.assertIn("火焰箭", state_drop["party"]["hero"]["spells"])

    def test_explicit_invalid_choices_surface_real_reason_and_options(self):
        # 1) User explicitly demands a level-3 spell at level 1 -> clear error naming spell & candidates
        state = rules.initial()
        op_fireball = {
            "op": "create",
            "name": "炎羽",
            "race": "人类",
            "class": "术士",
            "background": "智者",
            "known": ["火球术"],
        }
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_fireball}):
            res = qb.setup_dialogue("叫炎羽，人类术士智者，1级法术我要选火球术，其他按手册", state, director.fresh_world(), [])
        self.assertFalse(state["party"])
        self.assertIn("火球术", res["fixed_reply"])
        self.assertIn("可选如", res["fixed_reply"])
        self.assertNotIn("请确认子职和所选法术", res["fixed_reply"])

        # 2) User explicitly requests level-3 Fighter subclass at level 1 -> explains unlock level
        state2 = rules.initial()
        op_sub = {
            "op": "create",
            "name": "铁砧",
            "race": "人类",
            "class": "战士",
            "background": "士兵",
            "subclass": "战斗大师",
        }
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_sub}):
            res2 = qb.setup_dialogue("叫铁砧，人类战士士兵，子职要战斗大师，建卡", state2, director.fresh_world(), [])
        self.assertFalse(state2["party"])
        self.assertIn("3 级", res2["fixed_reply"])

        # 3) Dragonborn without ancestry and without delegation -> surfaces real ancestry list (never swallowed)
        state3 = rules.initial()
        op_db = {"op": "create", "name": "赤鳞", "race": "龙裔", "class": "战士", "background": "士兵"}
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_db}):
            res3 = qb.setup_dialogue("创建龙裔战士，士兵背景，叫赤鳞", state3, director.fresh_world(), [])
        self.assertFalse(state3["party"])
        self.assertIn("龙裔先祖", res3["fixed_reply"])
        self.assertIn("红龙", res3["fixed_reply"])

        # 4) Missing background -> names the exact missing field while preserving locked fields
        state4 = rules.initial()
        op_missing = {"op": "create", "name": "青岚", "race": "木精灵", "class": "游侠"}
        with patch("llm.deepseek.ask", return_value={"mode": "create", "operation": op_missing}):
            res4 = qb.setup_dialogue("叫青岚，木精灵游侠", state4, director.fresh_world(), [])
        self.assertFalse(state4["party"])
        self.assertIn("背景", res4["fixed_reply"])
        self.assertIn("青岚", res4["fixed_reply"])
        self.assertEqual(state4["unfinished_hero"]["race"], "木精灵")

    def test_campaign_run_persists_unfinished_hero_across_turns(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"AIDM_SAVE": str(Path(folder) / "campaign.sqlite3")}):
            campaign.init()
            t1_resp = {
                "mode": "discuss",
                "reply": "我替你配了一套：莉芙·雀舌，轻足半身人游荡者，骗子背景。点头就建卡。",
                "draft": {"name": "莉芙·雀舌", "race": "轻足半身人", "class": "游荡者", "background": "骗子"},
            }
            with patch("llm.deepseek.ask", return_value=t1_resp):
                snap1 = campaign.run(str(uuid.uuid4()), "我想演个机灵嘴甜的小姑娘，别的你帮我配")
            self.assertFalse(snap1["party"])
            self.assertEqual(snap1["unfinished_hero_choices"]["race"], "轻足半身人")
            self.assertEqual(snap1["unfinished_hero_choices"]["class"], "游荡者")
            self.assertEqual(snap1["unfinished_hero_choices"]["background"], "骗子")
            self.assertEqual(snap1["unfinished_hero_name"], "")

            t2_resp = {
                "mode": "create",
                "operation": {"op": "create", "name": "莉芙·雀舌", "race": "轻足半身人", "class": "游荡者", "background": "骗子"},
            }
            with patch("llm.deepseek.ask", return_value=t2_resp):
                snap2 = campaign.run(str(uuid.uuid4()), "行行行，就这个，咱们赶紧出发吧")
            self.assertIn("hero", snap2["party"])
            hero = snap2["party"]["hero"]
            self.assertEqual((hero["name"], hero["race"], hero["class"], hero["background"]), ("莉芙·雀舌", "轻足半身人", "游荡者", "骗子"))
            self.assertEqual(snap2["unfinished_hero_name"], "")
            self.assertEqual(snap2["unfinished_hero_choices"], {})

    def test_natural_opening_phrases_and_travel_location_sync_on_rename(self):
        from adventures.opening import opening_request
        for ok in ("出发吧，天刚亮正好赶路。", "我想出发了", "好的，咱们赶紧上路吧！", "开始吧", "准备好了"):
            self.assertTrue(opening_request(ok), ok)
        for bad in (
            "出发吧，这会儿外面天色怎么样？",
            "开始冒险，然后找一名向导打听刚铎的出发时间。",
            "按战役书的开场开始冒险，但我拒绝护送。",
            "先建卡，等我决定再出发。",
            "我先留在无冬城做生意，不出发。",
        ):
            self.assertFalse(opening_request(bad), bad)

        # After a travel op sets hero.travel_location, a subsequent narrator rename of location
        # must keep unseparated hero synced so later observation turns are NOT withheld.
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"AIDM_SAVE": str(Path(folder) / "sync.sqlite3")}):
            campaign.init()
            campaign.run(str(uuid.uuid4()), base.request(name="林小满", race="半精灵", job="吟游诗人", bg="骗子"))
            with campaign.connection() as db:
                st, w = campaign.game(db)
                st["scene_location"] = w["location"] = "无冬城 · 往凡达林 24里处"
                st["party"]["hero"]["travel_location"] = "无冬城 · 往凡达林 24里处"
                st["party"]["hero"]["travel_separated"] = False
                w["story"] = [{"route": "主线", "location": w["location"], "id": "test", "cause": "赶路"}]
                db.execute("UPDATE game SET state=?,world=?", (campaign.dump(st), campaign.dump(w)))

            renamed_draft = {
                "observations": "岔路口歪着一块被风雨磨旧的木牌，指向西南林边。",
                "location": "三猪小径 · 缓坡岔路口",
                "minutes": 5,
                "memories": [],
            }
            inspect_draft = {
                "observations": "你凑近木牌，勉强辨认出上面刻着「凡达林」和一个斑驳的箭头。",
                "location": "三猪小径 · 缓坡岔路口",
                "minutes": 5,
                "memories": [],
            }
            with (
                patch("dm.action_plans.apply_plan", side_effect=lambda ctx, state, sources, **k: ({"ops": [], "citations": []}, state, [], [])),
                patch("dm.retrieval.look_up", return_value=([], "", [], False)),
                patch("dm.narration.resolve", side_effect=[renamed_draft, inspect_draft]),
            ):
                s1 = campaign.run(str(uuid.uuid4()), "看看路口情况")
                self.assertEqual(s1["location"], "三猪小径 · 缓坡岔路口")
                self.assertNotIn("没有取得可确认的见闻", s1["messages"][-1]["text"])
                s2 = campaign.run(str(uuid.uuid4()), "我凑近看看木牌上写的啥")
                self.assertIn("凡达林", s2["messages"][-1]["text"])
                self.assertNotIn("没有取得可确认的见闻", s2["messages"][-1]["text"])

    def test_travel_location_does_not_stack_and_errors_and_receipts_stay_novice_friendly(self):
        from dm import action_plans
        from llm import deepseek
        from view import player_journal

        # 1) Birth receipt uses plain Chinese 生命/护甲 instead of HP/AC
        s = rules.initial()
        out = rules.apply(s, [{"op": "create", "name": "莉拉", "race": "轻足半身人", "class": "吟游诗人", "background": "骗子"}])
        self.assertIn("生命 ", out[-1])
        self.assertIn("护甲 ", out[-1])
        self.assertNotIn("HP ", out[-1])
        self.assertNotIn("AC ", out[-1])

        # 2) Multi-leg travel along the same corridor accumulates miles cleanly instead of stacking "里处"
        s["scene_location"] = "无冬城，旅店后院"
        from books import library
        from engine import rules_travel
        pace_ref = [library.read(rules_travel.PACE), library.read(rules_travel.MARCH)]
        rules.apply(
            s,
            [{"op": "travel", "hours": 2, "pace": "正常", "destination": "凡达林方向的大路"}],
            sources=pace_ref,
            travel_context={"origin": "无冬城，旅店后院"},
        )
        loc1 = s["travel"]["last"]["location"]
        self.assertEqual(loc1, "无冬城，旅店后院 · 往凡达林方向的大路 6里处")
        s["scene_location"] = loc1
        rules.apply(
            s,
            [{"op": "travel", "hours": 1, "pace": "正常", "destination": "凡达林"}],
            sources=pace_ref,
            travel_context={"origin": loc1},
        )
        loc2 = s["travel"]["last"]["location"]
        self.assertEqual(loc2, "无冬城，旅店后院 · 往凡达林 9里处")
        self.assertEqual(loc2.count("里处"), 1)

        # Even if switching to a brand-new destination mid-road, never stack nested "里处"
        s["scene_location"] = loc2
        rules.apply(
            s,
            [{"op": "travel", "hours": 1, "pace": "正常", "destination": "峭壁堡"}],
            sources=pace_ref,
            travel_context={"origin": loc2},
        )
        loc3 = s["travel"]["last"]["location"]
        self.assertEqual(loc3, "无冬城，旅店后院 · 往峭壁堡 3里处")
        self.assertEqual(loc3.count("里处"), 1)

        # 3) Agreement regex catches escort contract phrasing
        self.assertTrue(player_journal.AGREEMENT.search("你受托把货车安全送到凡达林的巴森补给店，店主会在货到后付你十枚金币。"))

        # 4) Action plan error sanitizer never leaks raw "-10000" bounds to players
        ctx = {"输入": "冲上去砍", "当前地点": "林边", "权威角色与战局": s, "资料摘录": [], "世界档案": [], "近期对话": []}
        with patch("dm.planning.plan_ops", return_value={"ops": [{"op": "move", "to": "invalid"}]}):
            with self.assertRaises(deepseek.ModelError) as err:
                action_plans.apply_plan(ctx, s, [])
        self.assertIn("本轮动作未通过规则校验", str(err.exception))
        self.assertNotIn("-10000", str(err.exception))


