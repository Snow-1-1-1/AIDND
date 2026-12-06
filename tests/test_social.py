import copy
import json
import unittest
from unittest.mock import patch

from dm import campaign
from engine import rules as r
from tests.test_rules import make


def action(**overrides):
    return {"op":"social_request","npc":"守桥人","request":"让我过桥","attitude":"冷漠","attitude_reason":"守桥人奉命查验旅客",
            "skill":"游说","risk":"none","approach":"出示了关口签发的旅行凭证",**overrides}


class SocialTests(unittest.TestCase):
    def setUp(self):
        self.s=r.initial();make(self.s,"战士")
        c=self.s["party"]["hero"];c["abilities"]["cha"]=10;c["skills"]=[];c["expertise"]=[]
        self.s["scene_location"]="旧桥"

    def test_all_nine_rows_and_three_risk_thresholds(self):
        cases={"友善":(0,1,2),"冷漠":(-1,0,1),"敌对":(-2,-1,0)}
        for attitude,groups in cases.items():
            for total,group in zip((1,10,20),groups):
                for want,risk in enumerate(("无","轻微","重大")):
                    with self.subTest(attitude=attitude,total=total,risk=risk):
                        s=copy.deepcopy(self.s)
                        with patch("engine.checks.dice",return_value=total):
                            r.apply(s,[action(attitude=attitude,risk=risk,roll=True)])
                        event=s["social_contacts"]["守桥人"]["requests"][0]
                        self.assertEqual((event["reaction"],event["accepted"],event["source"]),(group,group>=want,"dmg:r180-1702"))
                        self.assertNotIn("social_contacts",campaign.public_party(s)["hero"])

    def test_creative_approach_shifts_one_step_and_expires(self):
        s=self.s
        with patch("engine.checks.dice",return_value=20):
            r.apply(s,[action(attitude="敌对",shift="improve",shift_reason="带回了他丢失的家书")])
            r.apply(s,[action(attitude="冷漠",request="让我带信",risk="major",shift="improve",shift_reason="答应替他捎信")])
        contact=s["social_contacts"]["守桥人"]
        self.assertEqual(contact["baseline"],"敌对")
        self.assertEqual(contact["session"]["current"],"冷漠")
        self.assertFalse(contact["requests"][-1]["accepted"])
        s=json.loads(json.dumps(s));r.apply(s,[{"op":"end_conversation","npc":"守桥人"}])
        with patch("engine.checks.dice",return_value=20):
            r.apply(s,[action(attitude="敌对",request="送我回营地",risk="minor")])
        self.assertEqual(s["social_contacts"]["守桥人"]["session"]["current"],"敌对")

    def test_repeat_needs_new_circumstances_and_batch_result(self):
        s=self.s
        op=action()
        with patch("engine.checks.dice",return_value=6):
            r.apply(s,[op,{"op":"advance","minutes":3,"when":"success"},{"op":"advance","minutes":1,"when":"failure"}])
        self.assertEqual(s["minutes"],1)
        before=copy.deepcopy(s)
        with patch("engine.checks.dice",side_effect=AssertionError("同样的说辞不能重复刷骰")):r.apply(s,[op])
        self.assertEqual(before,s)
        with patch("engine.checks.dice",return_value=14):
            r.apply(s,[action(changed="收到了守桥人上级的确认函"),{"op":"advance","minutes":3,"when":"success"}])
        self.assertEqual(s["minutes"],4)
        snapshot=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[action(request="带他们过桥"),{"op":"invalid"}])
        self.assertEqual(s,snapshot)

    def test_auto_help_blocked_hostility_and_favor_roll_privacy(self):
        for params,accepted in [(dict(attitude="friendly"),True),
                                (dict(attitude="hostile",closed_reason="其军令只准凭指挥官令牌放行"),False)]:
            s=copy.deepcopy(self.s)
            with patch("engine.checks.dice",side_effect=AssertionError("无须掷骰")):
                out=r.apply(s,[action(**params)])
            self.assertFalse(s["rolls"])
            self.assertEqual(s["social_contacts"]["守桥人"]["requests"][0]["accepted"],accepted)
            self.assertNotIn("其军令","".join(out))
        s=self.s;make(s,"游荡者","companion")
        s["party"]["hero"]["skills"]=["欺瞒"];s["party"]["hero"]["expertise"]=["欺瞒"]
        with patch("engine.checks.dice",side_effect=[2,7]):
            out=r.apply(s,[action(skill="欺诈",hidden=True,contributors=[{"actor":"companion","effect":"help","reason":"拿出了与说辞一致的印鉴"}])])
        result=s["rolls"][-1]
        self.assertEqual((result["advantage"],result["modifier"],result["total"],result["hidden"]),(1,4,11,True))
        self.assertNotIn("11","".join(out))

    def test_charm_and_audited_source_while_actor_and_target_are_real(self):
        s=self.s;r.apply(s,[{"op":"spawn","id":"g","monster":"地精","name":"巡逻兵"}])
        s["enemies"]["g"]["effects"].append({"name":"魅惑","source":"魅惑人类","caster_id":"hero","until":60})
        with patch("engine.checks.dice",side_effect=[1,16]):
            r.apply(s,[action(npc=None,target="g",risk="minor")])
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        self.assertTrue(s["social_contacts"]["g"]["requests"][-1]["accepted"])
        self.assertEqual(r.social.references("我想说服巡逻兵")[0]["id"],"dmg:r180-1702")
