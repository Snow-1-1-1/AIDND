from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from engine import custom_background as custom
from dm import director
from dm import identity_facts
from books import library
from dm import quick_build
from engine import rules


CHAT=("请为主角「柳岸」建卡：种族为木精灵，职业为战士，背景为贵族。"
      "自定义背景名选潮港抄图员。背景技能范例选水手。背景特性范例选智者。"
      "背景装备方式选范例装备包。背景工具或语言选制图工具、地精语。重复熟练替换选察觉换成调查。"
      "人物特点选「总要量两次。」、「喜欢唱船歌」。人物理想选「知识应当共享！」。"
      "人物牵绊选「家乡河港」。人物缺点选「不懂讨价还价」。保留以上自选，其余按手册快速建卡。")


class CustomBackgroundTests(unittest.TestCase):
    def setUp(self):
        self.op={"op":"create","name":"芦舟","race":"木精灵","class":"游荡者","background":"港口线人",
                 "custom_background":{"base":"贵族","skill_base":"水手","feature_from":"海盗","languages":["地精语"],
                    "tools":["盗贼工具"],"replacements":{"察觉":"调查","盗贼工具":"制图工具"}}}

    def test_duplicates_have_real_sources_and_same_kind_substitutes(self):
        s=rules.initial();rules.apply(s,[self.op]);c=s["party"]["hero"]
        self.assertEqual(c["custom_background"]["skills"],["运动","调查"])
        self.assertTrue({"运动","调查","察觉"}<=set(c["skills"]))
        self.assertTrue({"制图工具","盗贼工具"}<=set(c["tools"]))
        self.assertEqual(c["background_feature"],"恶名")
        text,refs=identity_facts.background(c)
        self.assertIn("海盗",text);self.assertTrue(refs)
        self.assertEqual(c["inventory"]["金币"],25)
        for fields in ({"skills":["调查","医药"]},{"feature_from":"永生"},
                       {"replacements":{"运动":"医药"}},{"replacements":{"察觉":"盗贼工具"}},
                       {"languages":["地精语","矮人语"]},{"languages":["精灵语"]},{"give_gold":500}):
            s=rules.initial();before=deepcopy(s)
            with self.subTest(fields=fields),self.assertRaises(ValueError):
                rules.apply(s,[{**self.op,"custom_background":{**self.op["custom_background"],**fields}}])
            self.assertEqual(s,before)

    def test_purchase_roll_or_background_and_class_packages(self):
        s=rules.initial()
        op={**self.op,"starting_wealth":True,"shopping":[{"item":"匕首","lots":1}]}
        with patch("engine.checks.dice",return_value=2):rules.apply(s,[op])
        c=s["party"]["hero"]
        self.assertEqual(c["inventory"],{"金币":78,"匕首":1})
        self.assertEqual(c["custom_background"]["equipment_mode"],"职业起始财富")
        self.assertIn("自购",c["inventory_history"][0]["source"])
        for op in ({**op,"equipment":["短剑"]},{**self.op,"shopping":[{"item":"匕首"}]},
                   {**op,"background_gear":"制图工具"}):
            with self.subTest(op=op),self.assertRaises(ValueError):rules.apply(rules.initial(),[op])

    def test_standard_background_purchase_cannot_claim_a_kit_or_silently_skip_shopping(self):
        op={"op":"create","name":"齐安","race":"人类","class":"战士","background":"士兵"}
        for fields in ({"shopping":[{"item":"匕首"}]},{"starting_wealth":"false"},
                       {"starting_wealth":True,"background_gear":"骨骰"}):
            s=rules.initial()
            with self.subTest(fields=fields),patch("engine.checks.dice",side_effect=AssertionError("应先验证选择")),self.assertRaises(ValueError):
                rules.apply(s,[{**op,**fields}])
            self.assertEqual(s,rules.initial())
        s=rules.initial()
        with patch("engine.checks.dice",return_value=2):
            rules.apply(s,[{**op,"starting_wealth":True,"shopping":[{"item":"匕首"}]}])
        self.assertEqual(s["party"]["hero"]["inventory"],{"金币":98,"匕首":1})

    def test_chat_commit_stores_original_text_and_openable_rules(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"background.db")):
            campaign.init();key=str(uuid4())
            with patch("dm.deepseek.ask",side_effect=AssertionError):
                result=campaign.run(key,CHAT)
                self.assertEqual(campaign.run(key,CHAT),result)
                info=campaign.run(str(uuid4()),"我的背景特性是什么？")
            self.assertEqual((result["minutes"],result["journal"]),(0,[]))
            self.assertEqual(result["messages"][-1]["stats"]["calls"],0)
            c=result["party"]["hero"]
            self.assertEqual(c["background"],"潮港抄图员")
            self.assertEqual(c["roleplay"],{"traits":["总要量两次。","喜欢唱船歌"],"ideal":"知识应当共享！","bond":"家乡河港","flaw":"不懂讨价还价"})
            self.assertEqual(c["custom_background"]["base"],"贵族")
            evidence=result["messages"][-1]["evidence"]
            self.assertTrue({custom.SOURCE,custom.PROFICIENCIES}<={v["id"] for v in evidence})
            self.assertIn("研究员",info["messages"][-1]["text"])
            for e in evidence:self.assertIn(e["quote"],library.read(e["id"])["text"])
            self.assertEqual(campaign.snapshot()["party"],result["party"])

    def test_incomplete_or_new_feature_stays_in_chat(self):
        for line in (CHAT.replace("背景特性范例选智者。",""),CHAT.replace("背景特性范例选智者","背景特性范例选凭空获得护城金库"),
                     CHAT.replace("地精语","通用语"),CHAT.replace("其余按手册快速建卡。","然后我们上路。")):
            s=rules.initial()
            with self.subTest(line=line):self.assertIsNone(quick_build.checkpoint(line,s,director.fresh_world()))
            self.assertFalse(s["party"])
