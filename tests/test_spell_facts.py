from books import catalog as printed_catalog
import os
import re
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import director
from dm import handbook_service as handbook
from books import library
from dm import spell_case
from dm import spell_facts
from books.catalog import spell_details,tables


class SpellFactsTests(unittest.TestCase):
    def test_material_consumption_distinguishes_reusable_tools_from_reagents(self):
        for name,expected in (("鉴定术","重复使用"),("回生术","消耗这些钻石"),("通晓传奇","象牙板可以重复使用"),
                              ("获得魔宠","黄铜盆可以重复使用"),("护盾术","不需要物质成分")):
            with self.subTest(name=name):
                reply,refs=spell_facts.answer(name+"会不会消耗材料？")
                self.assertIn(expected,reply)
                self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
        self.assertIsNone(spell_facts.answer("我施放回生术。"))

    def test_every_explicitly_consumed_component_has_a_cited_answer(self):
        for name,spell in spell_details().items():
            if not re.search("消耗|耗材|烧尽|耗尽",spell["components"]):continue
            with self.subTest(spell=name):
                reply,refs=spell_facts.answer(name+"会不会消耗材料？")
                self.assertIn("材料消耗",reply)
                self.assertEqual(len(refs),1)
                self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
                self.assertRegex(refs[0]["quote"].replace("\n",""),"消耗|耗材|烧尽|耗尽")

    def test_mage_armor_rule_and_duration_share_printed_evidence(self):
        reply,refs=spell_facts.answer("查规则：法师护甲如何计算 AC，持续多久？")
        for term in ("13","敏捷调整值","8 小时","未着装护甲","自愿"):self.assertIn(term,reply)
        self.assertIn(refs[0]["quote"],library.read(refs[0]["id"])["text"])
        self.assertIsNone(spell_facts.answer("给我施放法师护甲，我现在的 AC 怎么算？"))

    def test_every_spell_has_cited_header_and_class_list(self):
        pools={j:v for j,v in tables()[0].items() if j in printed_catalog.PHB_CLASSES}
        names=set().union(*pools.values())
        self.assertEqual(len(names),361+len(printed_catalog.supplements.CANTRIPS))
        for name in sorted(names):
            with self.subTest(spell=name):
                question=f"{name}的环阶、学派、施法时间、施法距离、成分、持续时间、专注、仪式和基础职业法术表？"
                answer=spell_facts.answer(question)
                self.assertIsNotNone(answer)
                text,refs=answer
                self.assertTrue(all(label+"：" in text for label in spell_facts.FIELDS))
                meta=spell_details()[name]
                for label,key in (("施法时间","time"),("施法距离","distance"),("法术成分","components"),("持续时间","duration")):
                    self.assertIn(handbook.normalize(label+"："+meta[key]),handbook.normalize(text))
                self.assertTrue(all(job+" [" in text for job,pool in pools.items() if name in pool))
                sources={r["id"]:library.read(r["id"])["text"] for r in {r["id"]:r for r in refs}.values()}
                self.assertTrue(all(r["quote"] and r["quote"] in sources[r["id"]] for r in refs))

    def test_multiple_titles_and_exceptions_after_duration(self):
        msg,refs=spell_facts.answer("完全变形术和变形术在持续时间上有什么区别？")
        self.assertIn("永久",msg.split("\n\n")[0])
        self.assertNotIn("永久",msg.split("\n\n")[1])
        self.assertIn("0",msg.split("\n\n")[1])
        self.assertEqual(len({r["id"] for r in refs}),2)
        msg,_=spell_facts.answer("造物术持续多久？")
        self.assertIn("其中最短",msg)
        self.assertIn("12 小时",msg)
        msg,_=spell_facts.answer("法术反制的施法时间？")
        self.assertIn("反应",msg)
        self.assertIn("60 尺",msg)
        msg,_=spell_facts.answer("净化灵光属于几环？")
        self.assertIn("4 环",msg)

    def test_action_and_mixed_questions_retain_full_dm_flow(self):
        for q in ("请施放光亮术，持续时间多久？","我现在能维持光亮术多久？",
                  "比较火球术和闪电束的距离与伤害","法术反制和隐形术的施法时间，以及怎么解除它们？",
                  "我能用仪式施展侦测魔法吗？","火球术能否命中距离我一百尺的隐形生物？",
                  "德鲁伊用什么职业特性能学会火球术？","先查火球术的射程，然后对地精施放",
                  "通晓语言和我当前的法术位","光亮术维持一小时后，我接着调查仓库。"):
            with self.subTest(q=q):self.assertIsNone(spell_facts.answer(q))

    def test_chat_with_no_api_no_time_and_openable_sources(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"demo.sqlite3")),patch.object(deepseek,"ask",side_effect=AssertionError("Unexpected API call")):
            campaign.init()
            with campaign.connection() as db:before=campaign.game(db)
            action=str(uuid.uuid4())
            q="侦测魔法能否作为仪式？是否需要专注？"
            turn=campaign.run(action,q)
            msg=turn["messages"][-1]
            self.assertEqual(msg["stats"]["calls"],0)
            self.assertEqual(msg["stats"]["input_tokens"]+msg["stats"]["output_tokens"],0)
            self.assertEqual(msg["text"],handbook.answer(q,before[0],[])[0])
            self.assertIn("有仪式标记",msg["text"])
            self.assertIn("需要专注",msg["text"])
            for r in msg["evidence"]:self.assertIn(r["quote"],library.read(r["id"])["text"])
            self.assertEqual(campaign.run(action,q),turn)
            with campaign.connection() as db:self.assertEqual(campaign.game(db),before)

    def test_first_planning_call_contains_native_fields_and_cast_owns_its_entry(self):
        q="我对窗台石子施放光亮术。"
        with patch.object(deepseek,"ask",return_value={"ops":[]}) as api:
            director.plan_ops({"输入":q})
        self.assertIn("object:{name,holder",api.call_args.args[0])
        ref=handbook.spell_references("光亮术")[0]
        cast={"op":"cast","spell":"光亮术","object":{"name":"窗台石子","extent":1}}
        duplicate={"op":"book_binding","name":"光亮术","source":ref["id"],"subject":"窗台石子"}
        outside={**duplicate,"subject":"钟楼的观察记录","name":"守钟人的目击"}
        end={**duplicate,"mode":"end"}
        plan={"ops":[cast,duplicate,outside,end]}
        with patch.object(deepseek,"ask",side_effect=AssertionError("专用法术重复请求情境核验")):
            spell_case.adjudicate({},plan,[("光亮术",ref)])
        self.assertEqual(plan["ops"],[cast,outside,end])


if __name__=="__main__":
    unittest.main()
