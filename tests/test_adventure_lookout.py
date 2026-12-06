import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from adventures.lost_mine import adventure_lookout as guard
from dm import campaign
from dm import director
from engine import rules
from tests.test_adventure_trail import camp


def setup():
    s,w=camp(wagon=True)
    s["scene_location"]=w["location"]=guard.MOUTH
    for c in s["party"].values():c["travel_location"]=guard.MOUTH
    guard.prepare(s,w["location"])
    return s,w


class LookoutTests(unittest.TestCase):
    def setUp(self):self.s,self.w=setup()

    def chat(self,text):
        intent=guard.local_intent(text,self.s,self.w)
        self.assertIsNotNone(intent,text)
        draft,out=guard.execute(intent,self.s,self.w)
        director.remember(self.w,draft,0,str(uuid4()))
        return draft["observations"],out

    def test_sources_and_ordinary_creek_crossing_both_aware(self):
        self.assertIn("双方都不会突袭",guard.sources()[2]["text"])
        self.assertIn("四分之三掩护",guard.sources()[1]["text"])
        self.assertEqual([(self.s["enemies"][k]["hp"],self.s["enemies"][k]["xp"]) for k in guard.IDS],[(7,50),(7,50)])
        phrase,_=self.chat("我们涉水过溪。")
        self.assertIn("两名",phrase);self.assertEqual(self.w["location"],guard.BANK)
        c=self.s["combat"];self.assertTrue(c["active"]);self.assertFalse(c.get("surprised"));self.assertEqual(len(c["actors"]),4)
        self.assertEqual(guard.cover(self.s,"hero",guard.IDS[0]),"half")

    def test_stay_hidden_watch_once_per_character_records_evidence(self):
        with patch("engine.checks.dice",side_effect=[20,15,1]):phrase,out=self.chat("我不靠近，只在原地观察。")
        self.assertNotIn("地精",phrase);self.assertNotIn("两名",phrase);self.assertFalse(out)
        count=len(self.s["rolls"]);self.s=json.loads(json.dumps(self.s))
        with patch("engine.checks.dice",side_effect=AssertionError("重复掷骰")):self.chat("我继续留在原地观察。")
        self.assertEqual(count,len(self.s["rolls"]));self.assertEqual(self.w["location"],guard.MOUTH)
        self.assertFalse(self.s["combat"].get("active"));self.assertTrue(all(r["hidden"] for r in self.s["rolls"][-3:]))

    def test_west_blocked_dry_path_return_grants_nothing(self):
        xp=self.s["party"]["hero"]["xp"]
        self.assertIn("密墙",self.chat("我穿过西岸的灌木。")[0])
        view,_=self.chat("我不涉水，沿右岸的干路进入洞穴。")
        self.assertNotIn("地精",view);self.assertEqual(self.w["location"],guard.INSIDE)
        self.chat("我退回洞口。");self.assertEqual(self.w["location"],guard.MOUTH);self.assertEqual(xp,self.s["party"]["hero"]["xp"])
        self.assertEqual(guard.local_intent("我施展隐身术偷听他们讲话。",self.s,self.w),None)

    def test_stealth_each_entrant_and_failed_one_prevents_surprise(self):
        rolls=[20,20,1,1]+[11]*6
        with patch("engine.checks.dice",side_effect=rolls):phrase,_=self.chat("我们小心涉水渡溪。")
        self.assertIn("发现",phrase);self.assertFalse(self.s["combat"].get("surprised"));self.assertTrue(self.s["combat"]["active"])
        hidden=[r for r in self.s["rolls"] if "放轻脚步" in r["text"]]
        self.assertEqual(len(hidden),2);self.assertEqual([r["success"] for r in hidden],[True,False])

    def test_scout_bypass_and_return_no_remote_witness_or_xp(self):
        with patch("engine.checks.dice",return_value=19):self.chat("我独自悄悄涉水过溪侦察。")
        self.assertEqual(self.w["location"],guard.BANK);self.assertFalse(self.s["combat"].get("active"))
        self.assertTrue(self.s["party"]["companion"]["travel_separated"])
        self.assertNotIn(self.s["party"]["companion"]["id"],guard.entry(self.s)["witnesses"])
        self.s=json.loads(json.dumps(self.s))
        with patch("engine.checks.dice",side_effect=AssertionError("同一段潜行不重复")):self.chat("我绕过岗哨进入洞穴。")
        self.assertEqual(self.w["location"],guard.INSIDE)
        self.chat("我折回洞口。")
        self.assertFalse(self.s["party"]["companion"]["travel_separated"]);self.assertEqual(len(guard._live(self.s)),2)

    def test_scout_can_choose_ambush_or_talk(self):
        with patch("engine.checks.dice",return_value=16):self.chat("我自己放轻脚步，涉水过溪侦察。")
        self.assertIsNone(guard.local_intent("我压低声音用通用语跟守卫交涉，先问他们想要什么。",self.s,self.w))
        self.assertTrue(guard.context(self.s,guard.BANK)["本人辨认过岗哨"])
        self.chat("我发动突袭。")
        self.assertCountEqual(self.s["combat"]["surprised"],list(guard.IDS));self.assertNotIn("companion",self.s["combat"]["actors"])

    def test_noise_surprise_and_cover_difficult_ground(self):
        with patch("engine.checks.dice",return_value=19):self.chat("我们在洞口砍伐灌木。")
        c=self.s["combat"];self.assertCountEqual(c["surprised"],["hero","companion"]);k=guard.IDS[0]
        self.assertEqual(guard.attack_context(self.s,"hero",k,{"cover":"none"})["cover"],"three_quarters")
        self.assertEqual(guard.attack_context(self.s,"hero",k,{"cover":"total"})["cover"],"total")
        with patch("engine.checks.dice",return_value=10):
            rules.d20(self.s,[],"隔灌木射击",0,15,attack=True,actor_key="hero",target_key=k,context={"op":"attack","ranged_attack":True})
        self.assertEqual(self.s["rolls"][-1]["dc"],20)
        c["positions"]["hero"]=0;c["index"]=c["order"].index("hero");c["surprised"]=[]
        c["budgets"]["hero"]=rules.budget_for(self.s["party"]["hero"])
        move=[{"op":"move","actor":"hero","feet":25}]
        with self.assertRaisesRegex(ValueError,"移动距离"):rules.apply(self.s,move)
        c["budgets"]["hero"]["feet"]=35
        rules.apply(self.s,move);self.assertEqual(self.s["combat"]["budgets"]["hero"]["feet"],0)
        self.assertEqual(guard.cover(self.s,"hero",k),"none")

    def test_model_cannot_duplicate_guards_and_dead_or_missing_stay_gone(self):
        ctx={"当前地点":guard.MOUTH,"近期对话":[]}
        with self.assertRaisesRegex(ValueError,"固定"):guard.guard_plan(self.s,[{"op":"spawn","monster":"地精","id":"new"}],ctx)
        for k in guard.IDS:rules.harm(self.s,k,40,[],"hero")
        xp=self.s["party"]["hero"]["xp"]
        guard.prepare(self.s,guard.MOUTH);self.chat("我涉水渡溪。")
        self.assertEqual(self.s["party"]["hero"]["xp"],xp);self.assertFalse(self.s["combat"].get("active"))
        self.assertFalse(guard._live(self.s))

    def test_peaceful_passage_checks_success_actual_speaker_and_both_guards(self):
        with patch("engine.checks.dice",return_value=20):self.chat("我们悄悄涉水过溪。")
        self.assertFalse(self.s["combat"].get("active"))
        ctx={"当前地点":guard.BANK,"输入":"我与两名守卫交涉，请他们放行我。"}
        for g in guard.IDS:
            op={"op":"social_request","actor":"hero","target":g,"request":"放行我","skill":"游说","risk":"none",
                "attitude":"friendly","attitude_reason":"现场握手言和，因帮忙寻回失物愿意协助","approach":"我指向窄路，请它让我独自通过"}
            guard.guard_plan(self.s,[op],ctx)
            rules.apply(self.s,[op])
        self.assertFalse(guard._on_duty(self.s,["hero"]))
        self.assertEqual(guard._on_duty(self.s,["companion"]),list(guard.IDS))
        self.assertEqual(guard._on_duty(self.s,["hero","companion"]),list(guard.IDS))
        self.chat("我自己沿窄路进洞。")
        self.assertFalse(self.s["combat"].get("active"));self.assertEqual(self.w["location"],guard.INSIDE)

    def test_conditional_requests_and_talking_never_assume_immediate_hostility(self):
        for line in ("我不扎营，只想站一会儿。","我先仔细观察，再决定是否涉水过溪。","一旦水面起波纹我就撤回洞口。"):
            self.assertIsNone(guard.local_intent(line,self.s,self.w))
        ctx={"当前地点":guard.MOUTH}
        guard.observe(self.s,ctx,{"observations":"灌木里的守卫没有回答。"})
        self.assertFalse(guard.entry(self.s).get("alerted"))
        guard.observe(self.s,ctx,{"observations":"持弓的地精朝你喊了一句通用语。"})
        self.assertTrue(guard.entry(self.s)["alerted"])
        self.assertFalse(self.s["combat"].get("active"))

    def test_previous_day_is_full_when_returning_to_the_entrance(self):
        from adventures.lost_mine import adventure_trail as trail
        s,w=camp(companion=False)
        def step(text):
            op=trail.local_intent(text,s,w)
            draft,_=trail.execute(op,s,w)
            director.remember(w,draft,draft["minutes"],str(uuid4()))
            return draft
        step("我检查伏击现场，辨认脚印。")
        e=trail.record(s);e["traps"]={n:{"known":True,"bypass":True} for n,_,_ in trail.HAZARDS}
        ledger=rules.rules_travel.march_windows(s,["hero"])["hero"]
        ledger["minutes"]=475
        d=step("我自己沿小径走向窝点。")
        self.assertIn("八小时",d["observations"])
        with patch("engine.checks.dice",return_value=20):
            d=step("我愿意强行军，沿小径继续走到窝点。")
        self.assertEqual(w["location"],guard.MOUTH)
        self.assertTrue(any("强行军" in v["text"] for v in s["rolls"]))

    def test_campaign_chat_persists_repeat_id_and_conceals_labels(self):
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,AIDM_SAVE=str(Path(t)/"slot.db")),patch("dm.deepseek.ask",side_effect=AssertionError("不应远程调用")):
            campaign.init()
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(self.w)))
            ident=str(uuid4())
            with patch("engine.checks.dice",side_effect=[20,20,1]):
                a=campaign.run(ident,"我留在原地观察洞口。");b=campaign.run(ident,"我留在原地观察洞口。")
            self.assertEqual(a,b)
            last=a["messages"][-1];public=json.dumps(last,ensure_ascii=False)
            for secret in ("地精","岗哨","被动察觉","察觉：","cragmaw-lookout","L289"):self.assertNotIn(secret,public)
            self.assertEqual(last["rolls"],[]);self.assertEqual(last["stats"]["calls"],0)
            campaign.run(str(uuid4()),"我不涉水，沿右岸的干路进入洞穴。")
            with campaign.connection() as db:
                s,w=campaign.game(db);self.assertEqual(w["location"],guard.INSIDE);self.assertEqual(guard.entry(s)["roster"],list(guard.IDS))

if __name__=="__main__":unittest.main()
