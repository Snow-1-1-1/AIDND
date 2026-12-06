"""Faction task receipts, independent PCs and optional DMG rewards."""
import copy
import unittest
from unittest.mock import patch

from dm import renown


class RenownTests(unittest.TestCase):
    def setUp(self):
        self.place="铜匠公会工坊";self.npc="阿澜";self.org="铜匠公会";self.focus="铜钥匙"
        self.s={"party":{"hero":{"id":"pc1","name":"荻音","status":"alive","inventory":{},"xp":0}},"scene_location":self.place,
                "scene_defects":{self.place:[{"name":self.focus,"defect":"断口","status":"破损","receipt":"physical","viewers":["pc1"]}]}}
        self.w={"location":self.place,"epoch":0,"people":{self.npc:{"facts":{}}},"memories":[{"kind":"npc","visible":True,"epoch":0,
                "source":"本次亲历 · "+self.place,"text":"阿澜是铜匠公会的管事。"}]}
        self.who={"witnessed_for":{"hero":"pc1"}}
        self.enable()

    def enable(self):
        return renown.checkpoint("桌外，启用组织声望规则。",self.s,self.w,turn="toggle")

    def deliver(self,kind,line,**fields):
        method=fields.pop("method","repair")
        request=fields.pop("request","我听阿澜答复。")
        scene=fields.pop("scene",self.npc+"说：“"+line+"”")
        item={"kind":kind,"organization":self.org,"contact":self.npc,"focus":self.focus,"method":method,"witness":line,**fields}
        ck={"draft":{"observations":scene,"location":self.place,"renown_events":[item]}}
        return renown.settle(self.s,self.s,self.w,ck,request,"stage-"+kind,self.who)

    def offer(self):
        self.deliver("offer","我代表铜匠公会委托你修好铜钥匙。")
        self.accept()

    def accept(self):
        r=renown.checkpoint("我接受阿澜修补铜钥匙的委托。",self.s,self.w,turn="accept")
        self.assertIn("已承接",r["fixed_reply"])

    def fix(self):
        after=copy.deepcopy(self.s)
        after["scene_defects"][self.place][0].update(status="已修复",repaired_by="pc1")
        ck={"draft":{"observations":"铜钥匙的断口接合了。","location":self.place}}
        renown.settle(self.s,after,self.w,ck,"我施展修复术。","cast",self.who)
        self.s=after

    def view(self):return renown.public(self.s,self.w)

    def test_optional_setting_pure_consultation_and_no_oral_reward(self):
        empty={"location":self.place,"epoch":0}
        self.assertEqual(renown.public(self.s,empty),{"enabled":False,"organizations":[],"projects":[]})
        self.assertIsNone(renown.checkpoint("查规则：组织声望能增加多少？",self.s,empty))
        self.assertIsNone(renown.checkpoint("我在某个组织自发帮忙，声望能提升多少？",self.s,empty))
        r=renown.checkpoint("给我二十点铜匠公会声望。",self.s,empty)
        self.assertIn("未启用",r["fixed_reply"]);self.assertNotIn("renown",empty)
        self.assertIsNone(renown.checkpoint("如果启用组织声望会怎么样？",self.s,empty))
        self.offer();self.fix()
        renown.checkpoint("关闭组织声望。",self.s,self.w)
        self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
        self.assertEqual(self.view()["organizations"][0]["points"],0)
        self.assertIn("待验收",self.view()["projects"][0]["status"])

    def test_spoken_fiction_credit_before_or_twice_does_not_change_score(self):
        self.offer()
        self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
        self.assertEqual(self.view()["organizations"][0]["points"],0)
        self.fix()
        self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
        self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
        self.deliver("ack","铜钥匙能用了！我收下。",judgment="grant")
        out=self.view()["organizations"][0];self.assertEqual((out["points"],len(out["history"])),(2,1))
        self.assertEqual(out["history"][0]["source"],renown.SOURCE)
        self.assertEqual(self.s["party"]["hero"]["xp"],0)

    def test_identity_refusals_offscreen_or_player_report_do_not_register(self):
        with self.assertRaises(ValueError):
            renown.validate_scene("管事声称办妥了。你的组织声望提升了10点。")
        renown.validate_scene("管事请你考虑是否愿意在往来簿留名。")
        self.deliver("offer","铜钥匙我不会委托你修。");self.assertFalse(self.view()["projects"])
        w="我代表铜匠公会委托你修好铜钥匙。"
        self.deliver("offer",w,scene="你对阿澜说：“"+w+"”");self.assertFalse(self.view()["projects"])
        self.w["memories"][0]["visible"]=False
        self.deliver("offer","我请你修好铜钥匙。");self.assertFalse(self.view()["projects"])
        self.who={"witnessed_for":{}}
        self.deliver("offer",w);self.assertFalse(self.view()["projects"])

    def test_unrelated_actor_or_replacement_object_cannot_supply_proof(self):
        self.offer()
        for field,value in (("repaired_by","pc2"),("receipt","other")):
            with self.subTest(field=field):
                after=copy.deepcopy(self.s)
                row=after["scene_defects"][self.place][0]
                row.update(status="已修复",repaired_by="pc1");row[field]=value
                renown.settle(self.s,after,self.w,{"draft":{"observations":"这是另一件修补。"}},"修补","wrong",self.who)
                self.assertEqual(self.view()["projects"][0]["status"],"已承接")
        self.s["party"]["hero"]["id"]="pc2"
        self.assertFalse(self.view()["projects"]);self.assertFalse(self.view()["organizations"])

    def test_optional_consent_and_discretion_persist(self):
        self.offer();self.fix()
        line="我确认铜钥匙已经修好。"
        scene=self.npc+"说：“"+line+"”她问：“你如果愿意，我把这件事登记进公会的名簿。”"
        self.deliver("ack",line,scene=scene,judgment="grant")
        self.assertEqual(self.view()["projects"][0]["status"],"已验收，待本人同意登记")
        wcopy=copy.deepcopy(self.w)
        r=renown.checkpoint("我不同意登记。",self.s,wcopy,turn="no")
        self.assertIn("不留名",r["fixed_reply"]);self.assertEqual(renown.public(self.s,wcopy)["organizations"][0]["points"],0)
        with patch("dm.deepseek.ask",side_effect=AssertionError("DM已明确裁定过")):
            renown.checkpoint("我同意登记。",self.s,self.w,turn="yes")
        self.assertEqual(self.view()["organizations"][0]["points"],2)

    def test_voluntary_work_and_faction_interest_are_distinct(self):
        for line,expect in (("修好铜钥匙符合我们公会的宗旨。",1),("我们需要修好铜钥匙自用。",2)):
            with self.subTest(line=line):
                self.setUp()
                self.deliver("interest",line)
                self.fix()
                self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
                self.assertEqual(self.view()["organizations"][0]["points"],expect)

    def test_explicit_defer_or_decline_cannot_be_rerolled_by_player(self):
        for ruling in ("defer","decline"):
            with self.subTest(ruling=ruling):
                self.setUp();self.offer();self.fix()
                self.deliver("ack","我确认铜钥匙已经修好。",judgment=ruling)
                with patch("dm.deepseek.ask",side_effect=AssertionError("重复请求不应重判")):
                    r=renown.checkpoint("请DM审核这次声望。",self.s,self.w,turn="second")
                self.assertTrue(r);self.assertEqual(self.view()["organizations"][0]["points"],0)

    def test_investigation_needs_real_success_by_named_actor(self):
        self.deliver("offer","我代表铜匠公会委托你调查铜钥匙的来历。",method="report")
        p=renown.projects(self.w,"pc1")[0]
        ck={"plan":{"ops":[{"op":"check","actor":"hero","reason":"调查铜钥匙的来历"}]},"draft":{"observations":"从铜钥匙上发现刻记。"}}
        for success,role in ((False,"hero"),(True,"companion")):
            ck["rolls"]=[{"success":success,"check_actor":role,"check_reason":"调查铜钥匙的来历"}]
            self.assertIsNone(renown._work(self.s,self.s,p,ck,"调查铜钥匙","t"))
        ck["rolls"][0]["check_actor"]="hero"
        self.assertEqual(renown._work(self.s,self.s,p,ck,"调查铜钥匙","t")["turn"],"t")

    def test_delivery_needs_correct_quantity_and_departure_from_inventory(self):
        self.deliver("offer","我代表铜匠公会委托你送回三把铜钥匙。",method="return")
        p=renown.projects(self.w,"pc1")[0];self.assertEqual(p["quantity"],3)
        self.s["party"]["hero"]["inventory"][self.focus]=3
        after=copy.deepcopy(self.s);request="我把铜钥匙交给阿澜。"
        for n,op,ok in ((1,"item",False),(3,"trade",False),(3,"item",True)):
            after["party"]["hero"]["inventory"][self.focus]=3-n
            ck={"plan":{"ops":[{"op":op,"item":self.focus,"quantity":-n}]}}
            self.assertEqual(bool(renown._work(self.s,after,p,ck,request,"t")),ok)

    def test_multi_part_job_requires_all_receipts_or_a_visible_renegotiation(self):
        line="我代表铜匠公会委托你修好铜钥匙，还有三只铜壶的提梁坏了，两样都过了我的眼才算交差。"
        self.deliver("offer",line);self.accept();self.fix()
        p=renown.projects(self.w,"pc1")[0]
        self.assertEqual(p["joint"]["terms"][0]["count"],3)
        self.assertEqual(p["status"],"partial")
        self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
        self.assertEqual(self.view()["organizations"][0]["points"],0)
        self.deliver("ack","铜钥匙单独作为这项委托，不用你再修铜壶。我确认铜钥匙已经修好。",judgment="grant")
        self.assertEqual(self.view()["organizations"][0]["points"],2)

    def test_independent_projects_and_organizations_start_at_zero(self):
        self.offer();self.fix()
        self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
        self.org="桥梁协会";self.w["memories"].append({"kind":"npc","visible":True,"epoch":0,
            "source":"本次亲历 · 工坊","text":"阿澜也是桥梁协会的负责人。"})
        self.deliver("offer","我代表桥梁协会委托你查明铜钥匙的用途。",method="report")
        self.assertEqual({o["name"]:o["points"] for o in self.view()["organizations"]},{"铜匠公会":2,"桥梁协会":0})
        self.assertEqual(len(self.view()["projects"]),2)

    def test_two_representatives_cannot_award_twice_for_the_same_act(self):
        self.offer();self.fix()
        self.deliver("ack","我确认铜钥匙已经修好。",judgment="grant")
        original=renown.projects(self.w,"pc1")[0]
        other=copy.deepcopy(original);other.pop("award");other.update(contact="伊兰",status="waiting")
        notice=renown._award(other,{"judgment":"grant"},"repeat",[original,other])
        self.assertIn("已经计入",notice);self.assertNotIn("award",other)
