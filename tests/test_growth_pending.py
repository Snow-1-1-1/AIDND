import copy
import json
import unittest

from dm import growth_drafts
from dm import growth_pending
from engine import rules
from tests.test_growth_drafts import game,advance,ready


class GrowthPending(unittest.TestCase):
    def setUp(self):
        self.s=game();advance(self.s);ready(self.s);self.w={"location":"旧港"}
    def say(self,text):
        return growth_drafts.checkpoint(text,self.s,self.w)
    def first(self):
        self.say("我升战士三级，子职业选战斗大师。")
    def test_partial_reload_side_action_resume_then_final(self):
        self.first();self.say("战技我先选格挡、精准攻击。")
        self.assertIsNone(self.say("先到桥边找船夫。"))
        rules.apply(self.s,[{"op":"advance","minutes":10}])
        self.s=json.loads(json.dumps(self.s));self.w["location"]="旧港小桥"
        resume=self.say("继续之前的战斗大师升级。");self.assertIn("格挡、精准攻击",resume["fixed_reply"])
        last=self.say("最后选缴械攻击，工匠工具选木匠工具。");self.assertIn("战争学徒",last["fixed_reply"])
        c=self.s["party"]["hero"];self.assertEqual(c["subclasses"]["战士"],"战斗大师")
        self.assertEqual(c["choices"]["战技"],["格挡","精准攻击","缴械攻击"]);self.assertIn("木匠工具",c["tools"])
        self.assertEqual(c["choices"]["战争学徒"],["木匠工具"]);self.assertEqual(self.s["minutes"],10)
        self.assertNotIn("木匠工具",c["inventory"]);self.assertNotIn(growth_pending.KEY,self.s)
    def test_cancel_duplicate_and_stale_replacement(self):
        self.first();msg=self.say("战技选格挡、格挡、精准攻击。")
        self.assertIn("不同",msg["fixed_reply"]);self.assertEqual(self.s[growth_pending.KEY]["hero"]["maneuvers"],[])
        self.say("取消这次升级。");self.assertNotIn(growth_pending.KEY,self.s);self.assertEqual(self.s["party"]["hero"]["level"],2)
        self.first();self.s["party"]["hero"]["status"]="dead"
        rules.apply(self.s,[{"op":"create","name":"继任","race":"人类","class":"战士","background":"士兵"}])
        reply=self.say("我选格挡、精准攻击、缴械攻击，工具选木匠工具。")
        self.assertIn("失效",reply["fixed_reply"]);self.assertNotIn(growth_pending.KEY,self.s)
        self.assertEqual(self.s["party"]["hero"]["level"],1)
    def test_protect_pending_from_wrong_dm_ops_and_leave_other_actor_free(self):
        self.first();self.say("我选格挡。");before=copy.deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"保留已指定"):rules.apply(self.s,[{"op":"level","class":"战士","subclass":"勇士"}])
        with self.assertRaisesRegex(ValueError,"明确三项"):rules.apply(self.s,[{"op":"level","class":"战士","subclass":"战斗大师","choices":{"战技":["鼓舞","反击","精准攻击"],"战争学徒":["木匠工具"]}}])
        with self.assertRaisesRegex(ValueError,"明确三项"):rules.apply(self.s,[{"op":"level","class":"战士","subclass":"战斗大师","choices":{"战技":["格挡","反击","精准攻击"],"战争学徒":["木匠工具"]}}])
        self.assertEqual(self.s,before)
        rules.apply(self.s,[{"op":"create","actor":"companion","name":"白露","race":"人类","class":"战士","background":"士兵"}])
        self.s["party"]["companion"]["xp"]=300
        rules.apply(self.s,[{"op":"level","actor":"companion","class":"战士"}])
        self.assertIn("hero",self.s[growth_pending.KEY]);self.assertEqual(self.s["party"]["companion"]["level"],2)
    def test_rechecks_experience_before_spending_and_can_handle_tool_first(self):
        self.first();hero=self.s["party"]["hero"];hero["xp"]=300
        self.assertIn("不符合",self.say("工具选木匠工具。")["fixed_reply"])
        hero["xp"]=900;self.say("工具选木匠工具。")
        self.assertIsNone(self.say("如果选格挡会怎么样？"))
        result=self.say("三项战技我选缴械攻击、精准攻击和格挡。")
        self.assertTrue(result["plan"]["ops"]);self.assertEqual(self.s["minutes"],0)

    def test_two_characters_waiting_never_share_choices(self):
        self.first()
        rules.apply(self.s,[{"op":"create","actor":"companion","name":"白露","race":"人类","class":"战士","background":"士兵"}])
        self.s["party"]["companion"]["xp"]=300
        rules.apply(self.s,[{"op":"level","actor":"companion","class":"战士"}])
        self.s["party"]["companion"]["xp"]=900
        self.say("让同伴升战士三级，子职业选战斗大师。")
        self.assertIn("两位",self.say("我选格挡。")["fixed_reply"])
        self.say("给同伴选格挡。");self.say("给主角选精准攻击。")
        self.assertEqual(self.s[growth_pending.KEY]["companion"]["maneuvers"],["格挡"])
        self.assertEqual(self.s[growth_pending.KEY]["hero"]["maneuvers"],["精准攻击"])


if __name__=="__main__":unittest.main()
