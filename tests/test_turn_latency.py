import http.client
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

from dm import deepseek, narration, persistence, retrieval
from engine import rules
from tests.test_rules import make


class TurnLatencyTests(unittest.TestCase):
    def test_context_prefix_and_feedback_order(self):
        ctx=retrieval.context("等候",[],rules.initial(),retrieval.fresh_world(),[],"")
        self.assertEqual(list(ctx)[:6],list(deepseek.STABLE))
        self.assertEqual(list(ctx)[-3:],["资料摘录","近期对话","输入"])
        payload={**ctx,"刚才的草稿":{},"修正要求":"重试","引擎上次提示":"错误"}
        ordered=deepseek.ordered_payload(payload)
        self.assertEqual(ordered,payload)
        self.assertEqual(list(ordered)[-3:],list(deepseek.TAIL[-3:]))

    def test_visible_quote_repair_and_fabrication(self):
        ctx={"输入":"我等在这里。","世界档案":[],"资料摘录":[],"当前地点":"营地"}
        scene="石壁上，出现了一道冰纹。"
        def draft(quote):
            return {"observations":scene,"minutes":0,"memories":[{"kind":"event","topic":"冰纹",
                    "text":scene,"audience":"hero","witness":quote,"source":"现场"}]}
        for quote,calls in (("石壁上出现一道冰纹",1),("石壁上藏着一道暗门",2)):
            with patch.object(deepseek,"ask",side_effect=[draft(quote),draft(scene)]) as ask:
                reply=narration.resolve(ctx,{"ops":[]},[],[],{"party":{}})
            self.assertEqual(ask.call_count,calls)
            self.assertIn(reply["memories"][0]["witness"],scene)

    def test_keepalive_reuses_then_reconnects_on_body_truncation(self):
        def reply(truncated=False):
            response=MagicMock(status=200)
            response.read.return_value=b'{"choices":[{"message":{"content":"{}"}}]}'
            if truncated:response.read.side_effect=http.client.IncompleteRead(b"{")
            return nullcontext(response)
        first,second=MagicMock(),MagicMock()
        first.getresponse.side_effect=[reply(),reply(),reply(True)]
        second.getresponse.return_value=reply()
        with patch.dict(os.environ,MODEX_REVIEWER_API_KEY="test",MODEX_REVIEWER_BASE_URL="https://test.invalid"),patch(
                "urllib.request.getproxies",return_value={}),patch.object(deepseek,"_transport",type("Local",(),{})()),patch(
                "http.client.HTTPSConnection",side_effect=[first,second]) as factory,patch.object(deepseek.time,"sleep"):
            for _ in range(3):self.assertEqual(deepseek.ask("test",{}),{})
        self.assertEqual(factory.call_count,2)
        self.assertEqual(first.request.call_count,3)
        first.close.assert_called_once()
        second.request.assert_called_once()

    def test_only_settled_public_receipts_are_previewed(self):
        state=rules.initial()
        make(state)
        rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}])
        ck={"state":state,"outcomes":["可见检定","私骰"],"rolls":[{"text":"可见检定","faces":[12]},
            {"text":"私骰","faces":[3],"hidden":True}],"sources":["秘密条文"]}
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"test.sqlite")):
            persistence.init()
            persistence.start("a","出手")
            previous="new"
            for stage in ("retrieved","initiative","rolled","resolved"):
                persistence.advance("a",previous,stage,ck)
                result=persistence.public_progress("a")
                if stage in ("rolled","resolved"):
                    self.assertEqual(result["rolls"],["可见检定"])
                    self.assertEqual(result["faces_by_row"],[[12]])
                    enemy=next(u for u in result["combat"]["units"] if not u["ally"])
                    self.assertFalse({"hp","ac","max_hp"} & enemy.keys())
                    self.assertNotIn("秘密条文",json.dumps(result,ensure_ascii=False))
                else:self.assertEqual(set(result),{"label","stats"})
                previous=stage
            for flag in ({"private_message_query":True},{"witness_receipt":{"withheld":True}}):
                persistence.advance("a","resolved","resolved",{**ck,**flag})
                self.assertEqual(set(persistence.public_progress("a")),{"label","stats"})
