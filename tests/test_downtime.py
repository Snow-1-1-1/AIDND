from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from dm import director
from books import library
from engine import trade as library_trade
from engine import rules
from engine import rules_downtime as work


class DowntimeTests(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial()
        for k in ("hero","companion"):
            rules.apply(self.state,[{"op":"create","actor":k,"name":k,"class":"战士","race":"人类","background":"公会工匠",
                                     "tools":{"工艺":["铁匠工具"]}}])
        self.refs=[library.read(i) for i in (work.DAY,work.TRAIN,work.CRAFT)]
        self.ctx={"origin":"河湾镇工坊","downtime_epoch":0}
        self.train={"op":"downtime","mode":"train","subject":"地精语","teacher":"兹拉"}
        self.craft={"op":"downtime","mode":"craft","tool":"铁匠工具","items":[{"item":"短剑","lots":1}]}

    def register(self,kind="teacher"):
        subject="地精语" if kind=="teacher" else "铁匠工具"
        quote="兹拉说：“我愿意教你地精语，每天一金币。”" if kind=="teacher" else "兹拉说：“你可以用我的铁匠工具和熔炉。”"
        work.record_offers(self.state,{"observations":quote,"location":self.ctx["origin"],"work_offers":[
            {"kind":kind,"subject":subject,"name":"兹拉","witness":quote}]},{"当前主角视角编号":0})

    def perform(self,op,text=None):
        return rules.apply(self.state,[op],self.refs,user_request=text,travel_context=self.ctx)

    def purse(self):
        return sum(self.state["party"]["hero"]["inventory"].get(k,0)*v for k,v in library_trade.COINS.items())

    def test_training_needs_actual_teacher_and_honors_location_and_new_character(self):
        first=deepcopy(self.state)
        with self.assertRaisesRegex(ValueError,"导师"):self.perform(self.train)
        self.assertEqual(first,self.state)
        for quote in ("兹拉说：“我不愿意教你地精语。”","兹拉说：“除非你偷来图纸，我才愿意教你地精语。”",
                      "兹拉说：“我愿意教你地精语，每天十金币。”"):
            with self.assertRaises(ValueError):
                work.record_offers(self.state,{"observations":quote,"work_offers":[{"kind":"teacher","name":"兹拉","subject":"地精语","witness":quote}]}, {})
        self.register()
        for k,v in (("origin","别镇"),("downtime_epoch",1)):
            with self.subTest(k=k),patch.dict(self.ctx,{k:v}),self.assertRaisesRegex(ValueError,"导师"):
                self.perform(self.train)
        with self.assertRaisesRegex(ValueError,"休整"):rules.apply(self.state,[self.train],[],travel_context=self.ctx)

    def test_partial_days_separated_sessions_fee_and_completion(self):
        self.register()
        self.perform({**self.train,"hours":4},"先练四小时。")
        self.assertEqual(self.purse(),1400)
        self.perform({**self.train,"hours":4},"再练四小时。")
        p=self.state["party"]["hero"]["downtime"]["training"]["地精语"]
        self.assertEqual((p["days"],p["fees_cp"]),(1,100))
        with self.assertRaisesRegex(ValueError,"今天"):self.perform(self.train,"今天再学八小时。")
        rules.clock(self.state,3*1440)
        self.perform({**self.train,"hours":3},"我学三小时。")
        rules.clock(self.state,1440)
        self.perform({**self.train,"hours":5},"我学五小时。")
        self.assertEqual(self.state["party"]["hero"]["downtime"]["training"]["地精语"]["days"],1)
        before=deepcopy(self.state)
        with self.assertRaisesRegex(ValueError,"钱袋不足"):self.perform({**self.train,"days":249},"我接下来投入二百四十九天学习。")
        self.assertEqual(self.state,before)
        self.state["party"]["hero"]["inventory"]["金币"]=250
        rules.clock(self.state,1440)
        self.perform({**self.train,"days":249},"我接下来投入二百四十九天学习。")
        c=self.state["party"]["hero"]
        self.assertEqual(c["languages"].count("地精语"),1)
        self.assertEqual(c["downtime"]["training"]["地精语"]["days"],250)
        with self.assertRaisesRegex(ValueError,"已经掌握"):self.perform(self.train)

    def test_plan_cannot_spend_unused_days_or_double_award(self):
        with self.assertRaises(ValueError):
            work.guard_batch({"ops":[{**self.train,"days":250}]},"我知道整套要250天，今天只学一天。")
        for extra in ({"op":"advance","minutes":480},{"op":"item","item":"短剑","quantity":1},self.train):
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                work.guard_batch({"ops":[self.train,extra]},"今天学习一天。")
        self.register()
        with self.assertRaises(ValueError):self.perform(self.train,"我只问学多久，不开始。")
        self.assertEqual(self.purse(),1500)

    def test_short_sessions_and_late_hours_use_actual_minutes_each_day(self):
        self.register()
        before=deepcopy(self.state)
        for text in ("先学二十分钟。","我今天只上半小时。","这次练1小时30分钟。"):
            with self.assertRaises(ValueError):self.perform(self.train,text)
        self.assertEqual(self.state,before)
        for op,text in (({"minutes":20},"先学二十分钟。"),({"hours":.5},"今天学半小时。"),
                        ({"minutes":90},"我练1小时30分钟。"),({"hours":1.5},"再学1.5小时。")):
            self.perform({**self.train,**op},text)
        self.assertEqual((self.purse(),self.state["minutes"]),(1400,230))
        self.perform({**self.train,"minutes":250},"再练250分钟。")
        self.assertEqual(self.state["party"]["hero"]["downtime"]["training"]["地精语"]["days"],1)

    def test_lesson_crossing_the_calendar_boundary(self):
        self.register()
        self.perform({**self.train,"minutes":20},"学二十分钟。")
        rules.clock(self.state,1360)
        self.perform({**self.train,"hours":8},"继续跟兹拉学八小时。")
        worklog=self.state["party"]["hero"]["downtime"]
        self.assertEqual((worklog["training"]["地精语"]["days"],self.purse(),self.state["minutes"]),(0,1300,1860))
        self.assertEqual(worklog["calendar"]["minutes"]["学：地精语"],420)

    def test_teacher_speaker_withdrawal_and_atomic_list(self):
        wrong="你对兹拉说：“我愿意教你地精语，每天一金币。”兹拉摇头，没有答应。"
        row={"kind":"teacher","name":"兹拉","subject":"地精语","witness":wrong}
        with self.assertRaises(ValueError):
            work.record_offers(self.state,{"work_offers":[row],"observations":wrong}, {})
        valid="兹拉说：“我愿意教你地精语，每天一金币。”"
        original=deepcopy(self.state)
        with self.assertRaises(ValueError):
            work.record_offers(self.state,{"work_offers":[{**row,"witness":valid},{**row,"subject":"龙语"}],"observations":valid}, {})
        self.assertEqual(self.state,original)
        self.register()
        self.perform(self.train)
        line="兹拉说：“我不再教你地精语了。”"
        work.record_offers(self.state,{"observations":line,"location":self.ctx["origin"]},{})
        with self.assertRaisesRegex(ValueError,"导师"):self.perform(self.train)
        self.assertEqual(self.state["party"]["hero"]["downtime"]["training"]["地精语"]["days"],1)

    def test_overall_budget_and_per_person_budget(self):
        text="兹拉说：“我愿意教你们地精语，每人每天一金币。”"
        work.record_offers(self.state,{"work_offers":[{"kind":"teacher","name":"兹拉","subject":"地精语","witness":text}],
                           "location":self.ctx["origin"],"observations":text},{})
        ops=[self.train,{**self.train,"actor":"companion"}]
        before=deepcopy(self.state)
        with self.assertRaisesRegex(ValueError,"总预算"):
            rules.apply(self.state,ops,self.refs,user_request="我和同伴同时学习地精语，今天总预算一金币。",travel_context=self.ctx)
        self.assertEqual(self.state,before)
        rules.apply(self.state,ops,self.refs,user_request="我和同伴同时学习地精语，今天每人最多一金币。",travel_context=self.ctx)
        self.assertEqual(self.purse(),1400)

    def test_first_class_uses_the_promised_date(self):
        line="兹拉说：“那就说定了，我教你地精语，每天一金币，你明早来，那天就算第一天。”"
        self.state["minutes"]=11
        work.record_offers(self.state,{"observations":line,"location":self.ctx["origin"],"work_offers":[
            {"kind":"teacher","name":"兹拉","subject":"地精语","witness":line}]},{})
        self.assertEqual(self.state["downtime_offers"][0]["not_before"],1440)
        before=deepcopy(self.state)
        with self.assertRaisesRegex(ValueError,"开课时间"):self.perform(self.train)
        world={**director.fresh_world(),"location":self.ctx["origin"],"elapsed":11}
        reply=work.booked_lesson("我今天跟兹拉学习地精语，先学八小时。",self.state,world)
        self.assertIn("还没开始",reply["fixed_reply"])
        self.assertEqual(self.state,before)
        copy=deepcopy(self.state)
        together=work.booked_lesson("我等到明早，再跟兹拉学习地精语八小时，付一天学费。",copy,world)
        self.assertEqual([o["op"] for o in together["plan"]["ops"]],["advance","downtime"])
        self.assertEqual(copy["minutes"],1920)
        self.assertEqual(copy["party"]["hero"]["downtime"]["training"]["地精语"]["fees_cp"],100)
        rules.clock(self.state,1429)
        self.perform(self.train)
        self.assertEqual((self.state["minutes"],self.purse()),(1920,1400))
        for wording in ("今天就可以开课，明早来也行。","你明早来也可以。"):
            self.assertIsNone(work.course_start(wording,11))

    def test_first_class_requires_witnessed_writing_supplies(self):
        quote="兹拉说：“我愿意教你地精语，每天一金币。头一堂课带上你自己的纸笔。”"
        work.record_offers(self.state,{"observations":quote,"location":self.ctx["origin"],"work_offers":[
            {"kind":"teacher","name":"兹拉","subject":"地精语","witness":quote}]},{})
        before=deepcopy(self.state)
        with self.assertRaisesRegex(ValueError,"自备纸笔"):self.perform(self.train)
        self.assertEqual(self.state,before)
        inventory=self.state["party"]["hero"]["inventory"]
        inventory.update({"羊皮纸":1,"墨水笔":1})
        self.perform(self.train)
        self.assertEqual(self.purse(),1400)

    def test_artisan_equipment_is_independent_and_legacy_kit_is_spent_once(self):
        c=self.state["party"]["hero"]
        self.assertEqual(c["inventory"]["铁匠工具"],1)
        s=rules.initial()
        rules.apply(s,[{"op":"create","name":"迟杉","class":"战士","race":"人类","background":"公会工匠",
                        "tools":{"工艺":["铁匠工具"]},"background_gear":"制图工具"}])
        self.assertIn("铁匠工具",s["party"]["hero"]["tools"])
        self.assertNotIn("铁匠工具",s["party"]["hero"]["inventory"])
        self.assertEqual(s["party"]["hero"]["inventory"]["制图工具"],1)
        del c["inventory"]["铁匠工具"];c["inventory"]["工匠工具"]=1
        op={**self.craft,"items":[{"item":"撬棍","lots":1}]}
        self.perform(op)
        self.assertEqual(self.state["party"]["hero"]["inventory"].get("工匠工具",0),0)
        self.assertEqual(self.state["party"]["hero"]["inventory"]["铁匠工具"],1)

    def test_handcraft_daily_value_materials_workshop_and_deliveries(self):
        with self.assertRaisesRegex(ValueError,"熔炉"):self.perform(self.craft)
        self.register("workshop");prior=self.purse()
        self.perform(self.craft)
        c=self.state["party"]["hero"];p=c["downtime"]["crafts"][0]
        self.assertEqual((p["value_cp"],p["total_cp"],c["inventory"].get("短剑",0),prior-self.purse()),(500,1000,0,250))
        self.state=json.loads(json.dumps(self.state,ensure_ascii=False))
        self.perform({"op":"downtime","mode":"craft","project":p["id"]})
        self.assertEqual(self.purse(),prior-500)
        self.assertEqual(self.state["party"]["hero"]["inventory"]["短剑"],1)
        self.assertEqual(self.state["minutes"],1920)
        with self.assertRaisesRegex(ValueError,"已经完成"):self.perform({"op":"downtime","mode":"craft","project":p["id"]})
        many={**self.craft,"items":[{"item":"匕首","lots":2},{"item":"撬棍","lots":1}]}
        self.perform(many)
        self.assertEqual(self.state["party"]["hero"]["inventory"]["匕首"],2)
        self.assertEqual(self.state["party"]["hero"]["downtime"]["crafts"][-1]["value_cp"],500)

    def test_lot_size_and_group_worker_eligibility(self):
        self.register("workshop")
        partner=self.state["party"]["companion"];partner["travel_location"]="远城";partner["travel_separated"]=True
        with self.assertRaisesRegex(ValueError,"同一地点"):self.perform({**self.craft,"helpers":["companion"]})
        partner["travel_separated"]=False
        partner["tools"].remove("铁匠工具")
        with self.assertRaisesRegex(ValueError,"熟练"):self.perform({**self.craft,"helpers":["companion"]})
        partner["tools"].append("铁匠工具");self.perform({**self.craft,"helpers":["companion"]})
        self.assertEqual(self.state["minutes"],480)
        self.assertEqual(self.state["party"]["hero"]["inventory"]["短剑"],1)
        c=self.state["party"]["hero"];c["tools"].append("木雕工具");c["inventory"]["木雕工具"]=1
        self.perform({"op":"downtime","mode":"craft","tool":"木雕工具","items":[{"item":"箭","lots":1}]})
        self.assertEqual(self.state["party"]["hero"]["inventory"]["箭"],20)
        with self.assertRaises(ValueError):self.perform({**self.craft,"items":[{"item":"治疗药水","lots":1}]})

    def test_sqlite_retry_and_read_only_view(self):
        self.register()
        w={**director.fresh_world(),"location":self.ctx["origin"]}
        h=library.read(work.TRAIN)
        plan={"ops":[self.train],"evidence":[{"id":h["id"],"quote":"首先，你必须找到愿意教你的导师。"}]}
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"tmp.sqlite3")):
            campaign.init()
            with campaign.connection() as db:db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.state),campaign.dump(w)))
            with patch("dm.retrieval.look_up",return_value=(self.refs,{"mode":"行动"} ,[],False)),patch("dm.planning.plan_ops",return_value=plan),patch("dm.deepseek.ask",side_effect=AssertionError):
                key=str(uuid.uuid4());line="我今天跟兹拉学习地精语，先学八小时。"
                campaign.run(key,line);result=campaign.run(key,line)
                self.assertIn("1/250",result["party"]["hero"]["downtime_projects"][0]["detail"])
                query=campaign.run(str(uuid.uuid4()),"查一下我的地精语训练进度和已交的学费。")
                self.assertEqual(query["messages"][-1]["stats"]["calls"],0)
                self.assertIn("1 金币",query["messages"][-1]["text"])
                self.assertEqual(query["minutes"],480)
