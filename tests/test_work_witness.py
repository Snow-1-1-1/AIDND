import unittest
from copy import deepcopy
from engine import rules
from engine import rules_downtime as work


class WorkshopWitnessTests(unittest.TestCase):
    prior="他合上册子：“格伦·塔斯克。想学地精语？行，我教得动。规矩是一天一枚金币，学多久付多久，但头一天的钱得先摆到桌上。”"
    current="格伦听你说完，敲了敲桌面。“一天一付，开课那天先把当天的钱摆上桌——这个我认。”他把册子推过来，“一天八小时，跟着念，我教的是正经通译的路子。”"
    acceptance="一天一付，开课那天先把当天的钱摆上桌——这个我认。"
    name="格伦·塔斯克"

    def state(self):
        s=rules.initial()
        rules.apply(s,[{"op":"create","name":"学徒","class":"战士","race":"人类","background":"智者"}])
        return s

    def note(self,state,scene,prior,subject="地精语",who=None,claim=None,role="assistant",request=None):
        row={"kind":"teacher","name":who or self.name,"subject":subject,"witness":claim or self.acceptance}
        draft={"observations":scene,"location":"会馆","work_offers":[row]}
        ctx={"输入":request or "请问老师，地精语的课谈妥了吗？","当前地点":"会馆","近期对话":[{"role":role,"text":prior}]}
        work.record_offers(state,draft,ctx)

    def test_short_spoken_acceptance_keeps_full_canonical_name_and_both_witnesses(self):
        s=self.state()
        self.note(s,self.current,self.prior,claim="这个我认。",who="格伦")
        offer=s["downtime_offers"][0]
        self.assertEqual(offer["name"],self.name);self.assertEqual(offer["subject"],"地精语")
        self.assertIn(offer["witness"],self.current);self.assertIn(offer["prior_witness"],self.prior)
        self.assertIn("地精语",offer["prior_witness"]);self.assertEqual(s["minutes"],0)

    def test_no_reported_consent_uncertain_names_or_unmet_conditions(self):
        cases=[
            (self.current,self.prior,"user","地精语",None),
            (self.current,self.prior.replace(self.name,"苏恩·铁砧"),"assistant","地精语",None),
            (self.current,self.prior.replace("地精语","兽人语"),"assistant","地精语",None),
            (self.current,self.prior.replace("一枚金币","十枚金币"),"assistant","地精语",None),
            (self.current,self.prior.replace("行，我教得动","除非你偷来图纸，我才肯教"),"assistant","地精语",None),
            ("你向格伦说：“"+self.acceptance+"”",self.prior,"assistant","地精语",None),
            (self.current.replace("这个我认","我没答应"),self.prior,"assistant","地精语",None),
            (self.current,self.prior,"assistant","地精语","我愿教你地精语，立刻生效。"),
        ]
        for scene,prior,role,subject,claim in cases:
            with self.subTest(scene=scene,prior=prior,role=role):
                s=rules.initial();before=deepcopy(s)
                with self.assertRaises(ValueError):self.note(s,scene,prior,subject,role=role,claim=claim)
                self.assertEqual(s,before)

    def test_no_structured_row_can_derive_only_an_actual_course(self):
        s=self.state()
        ctx={"输入":"我想跟老师学地精语。","当前地点":"会馆","近期对话":[{"role":"assistant","text":self.prior}]}
        work.record_offers(s,{"observations":self.current,"location":"会馆"},ctx)
        self.assertEqual(s["downtime_offers"][0]["name"],self.name)
        self.assertEqual(s["downtime_offers"][0]["place"],"会馆")
        before=deepcopy(s)
        work.record_offers(s,{"observations":"格伦说：“要是能取得公会印章，我才愿意教你兽人语。”","location":"会馆"},
                           {**ctx,"输入":"我也想学兽人语。"})
        self.assertEqual(s,before)

    def test_not_an_offer_to_this_student_and_explicit_script_in_course_name(self):
        s=self.state()
        line="地精语我教得，有几个跑商的都跟我学过。你先说说，学它做什么用？我挑学生。"
        bad="格伦说：“"+line+"”"
        with self.assertRaises(ValueError):self.note(s,bad,"",claim=line)
        straight="我，韦洛·灰须，教你地精语和地精文字。一天一金币，明早你来，我翻书开讲。"
        self.note(s,"韦洛说：“"+straight+"”","",who="韦洛·灰须",subject="地精语与地精文字",claim=straight)
        self.assertEqual(s["downtime_offers"][0]["subject"],"地精语")

    def test_schedule_requires_same_teacher_and_actual_current_dialogue(self):
        s=self.state();base="我教你地精语，一天一金币，一天都不能少。";who="格伦·塔斯克"
        line="格伦说：“"+base+"”他又说：“明早来开课。”"
        self.note(s,line,"",who=who,claim=base)
        self.assertEqual(s["downtime_offers"][0]["not_before"],1440)
        s=self.state()
        draft={"observations":"格伦说：“"+base+"”你问格伦：“明早来开课？”","location":"会馆",
               "work_offers":[{"kind":"teacher","name":who,"subject":"地精语","witness":base,"_schedule_witness":"明早来开课？"}]}
        work.record_offers(s,draft,{"输入":"我想学地精语。"})
        self.assertNotIn("not_before",s["downtime_offers"][0])

    def test_first_lesson_paper_and_pen_is_only_required_by_this_teachers_words(self):
        base="我教你地精语。一天一金币。"
        for scene,required in [
            ("格伦说：“"+base+"”她走了两步又回头：“对了，头一堂课带上你自己的纸笔。我的册子不外借。”",True),
            ("格伦说：“"+base+"上课时不用自备纸笔。”",False),
            ("格伦说：“"+base+"”你向格伦说：“头一堂课我会自备纸笔。”",False),
        ]:
            with self.subTest(scene=scene):
                state=self.state()
                work.record_offers(state,{"observations":scene,"location":"会馆","work_offers":[{
                    "kind":"teacher","name":self.name,"subject":"地精语","witness":base,
                    "_supplies":["书写材料"],"_supplies_witness":"头一堂课自备纸笔。"}]},
                    {"输入":"我想学地精语。"})
                self.assertEqual(bool(state["downtime_offers"][0].get("first_class_supplies")),required)


if __name__=="__main__":unittest.main()
