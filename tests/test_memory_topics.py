import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from dm import memory_topics
from engine import rules
from tests.test_rules import make


PLACE="兔莓镇外，无冬森林古径的最后一个弯道"
REQUEST="我决定今天就到此为止。向屋里郑重道别，我沿刚进入的低门退出，顺原路走回刚才那个还能看见枝条圆顶的弯道，就在弯道停下，不继续赶路。"
WITNESS="转过一个弯，枝条编成的圆顶重新从树影间露出来，你就在弯道停住，不再往前赶路。四周安静，暮色正一点点沉进无冬森林。"
TITLE="在弯道停下过夜"


def draft(topic,witness,minutes):
    return {"canonical_scene":True,"location":PLACE,"minutes":minutes,"observations":witness,
            "memories":[{"kind":"event","topic":topic,"text":witness,"witness":witness,"source":"现场","audience":"hero"}]}


class MemoryTopicTests(unittest.TestCase):
    def test_witness_is_retained_but_the_extra_night_does_not_reach_sqlite_or_recall(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"bend.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                state,world=campaign.game(db);make(state);state["minutes"]=3
                world.update(elapsed=3,location=PLACE)
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
            record=draft(TITLE,WITNESS,6)
            with patch("dm.retrieval.look_up",return_value=([],{"mode":"行动"},[],False)),\
                 patch("dm.action_plans.apply_plan",return_value=({"ops":[],"citations":[]},state,[],[])),\
                 patch("dm.narration.resolve",return_value=record):
                key=str(uuid4());response=campaign.run(key,REQUEST)
                self.assertEqual(campaign.run(key,REQUEST),response)
            with campaign.connection() as db:
                state,world=campaign.game(db)
                row=world["memories"][-1]
                self.assertEqual((world["elapsed"],state["minutes"]),(9,9))
                self.assertEqual(row["text"],WITNESS);self.assertEqual(row["topic"],"你就在弯道停住")
                self.assertNotIn("过夜",str(director.entries(world,"昨夜在哪儿睡的？")))
            self.assertTrue(any(WITNESS in row for row in campaign.snapshot()["journal"]))

    def test_overnight_actual_camp_setup_and_future_plan_have_different_meanings(self):
        camp=draft("在渡口扎营","你在渡口搭好帐篷，打算明天一早进城。",6)
        enough=draft("扎营过夜","你在渡口扎营，翌日清晨醒来才把帐篷收起。",480)
        plan=draft("打算在渡口过夜","你打算今晚在渡口过夜，等同伴回来再搭帐篷。",1)
        for entry in (camp,enough,plan):
            world=director.fresh_world();old=entry["memories"][0]["topic"]
            director.remember(world,entry,entry["minutes"],"action",outcomes=[])
            self.assertEqual(world["memories"][0]["topic"],old)
        self.assertIn("打算",memory_topics.grounded("在渡口过夜",plan["observations"],1,set()))
        self.assertEqual(memory_topics.grounded("在渡口过夜","你在渡口扎营，朝水中抛下鱼线。",6,set()),"你在渡口扎营，朝水中抛下鱼线")

    def test_npc_quote_historical_report_and_refusal_do_not_settle_players_night(self):
        tales=("老猎人说：“我昨夜在旧井边过夜。”","守卫提到自己曾经在桥洞里留宿。","你说：“下一次可以来这里过夜。”",
               "你没在村里过夜，只停下问了路。")
        for tale in tales:
            title=memory_topics.grounded("在村里过夜",tale,2,set())
            self.assertNotEqual(title,"在村里过夜");self.assertIn(title,tale)
        self.assertEqual(memory_topics.grounded("守卫提及过夜","守卫说：“我昨夜在村外留宿。”",1,set()),"守卫提及过夜")
        self.assertEqual(memory_topics.grounded("拒绝在村里过夜",tales[-1],1,set()),"拒绝在村里过夜")
        quoted="“昨晚我在桥下过夜。”老兵说完又看了一眼桥洞。"
        self.assertIn("老兵",memory_topics.grounded("队伍在桥下过夜",quoted,1,set()))

    def test_clocks_and_actual_rest_not_just_time_spent_cannot_be_invented_in_title(self):
        for kind,hours,label in (("short",1,"短休"),("long",8,"长休")):
            s=rules.initial();make(s);logs=rules.apply(s,[{"op":"rest","kind":kind}])
            right="完成"+label
            world=director.fresh_world()
            director.remember(world,draft(right,"你与队员结束了"+label+"。",hours*60),s["minutes"],"rest",outcomes=logs)
            self.assertEqual(world["memories"][-1]["topic"],right)
            world=director.fresh_world()
            director.remember(world,draft(right,"你提起背包。",hours*60),s["minutes"],"walk",outcomes=[])
            self.assertNotIn(label,world["memories"][-1]["topic"])
        w="你在雨棚下等候六分钟，潮声重新变近。"
        self.assertNotIn("三小时",memory_topics.grounded("守候三小时",w,6,set()))
        self.assertEqual(memory_topics.grounded("等候六分钟",w,6,set()),"等候六分钟")
        self.assertEqual(memory_topics.grounded("计划等候三小时","你计划等候三小时。",0,set()),"计划等候三小时")

    def test_narration_cannot_advance_an_explicit_halt_but_the_party_may_choose_to_stay(self):
        fake=draft("休息","你停下脚步，在弯道过夜。",6)
        with self.assertRaisesRegex(ValueError,"6分钟"):memory_topics.validate_scene(fake,REQUEST,6,[])
        for scene,request in ((WITNESS,REQUEST),("你打算明晚在弯道过夜。",REQUEST),
                              ("守卫说：“你昨天也曾在村里过夜。”",REQUEST),
                              ("你在桥边停下，扎营过夜。","我就在桥边停下，扎营过夜。")):
            memory_topics.validate_scene(draft("停留",scene,480),request,480,[])

    def test_legacy_recall_projects_only_published_witnesses_and_preserves_old_save(self):
        world=director.fresh_world()
        world["memories"]=[{"kind":"event","visible":True,"epoch":0,"topic":TITLE,"text":WITNESS,"source":"本次亲历 · "+PLACE},
                           {"kind":"secret","visible":False,"epoch":0,"topic":"守卫过夜","text":"看守伏击。","source":"幕后"}]
        old=copy.deepcopy(world)
        result=director.entries(world,"过夜")
        self.assertEqual(result[0]["topic"],"你就在弯道停住")
        self.assertEqual(result[1]["topic"],"守卫过夜");self.assertEqual(old,world)
