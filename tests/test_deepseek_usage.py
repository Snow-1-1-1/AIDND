import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from dm import deepseek


def response(usage):
    return io.BytesIO(json.dumps({
        "choices": [{"message": {"content": "{}"}}], "usage": usage
    }).encode())


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, MODEX_REVIEWER_API_KEY="test"))
        self.events = []
        self.enterContext(deepseek.observe(self.events.append))

    def test_retry_records_both_attempts_and_only_reported_tokens(self):
        busy = HTTPError("https://example.invalid", 503, "busy", {}, None)
        with patch("dm.deepseek.open_response", side_effect=[
            busy, response({"prompt_tokens": 100, "completion_tokens": 20,
                            "prompt_cache_hit_tokens": 75})
        ]), patch("dm.deepseek.time.sleep") as delay:
            self.assertEqual(deepseek.ask("主持", {}), {})
        delay.assert_called_once()
        self.assertEqual([(e["ok"], e["input"], e["output"], e["cached"])
                          for e in self.events], [(False, None, None, None),
                                                  (True, 100, 20, 75)])

    def test_invalid_usage_keeps_valid_reply_and_valid_counts(self):
        for usage in ([], "unknown", {"prompt_tokens": True, "completion_tokens": 0,
                                      "prompt_cache_hit_tokens": -2}):
            with self.subTest(usage=usage), patch("dm.deepseek.open_response", return_value=response(usage)):
                self.assertEqual(deepseek.ask("主持", {}), {})
                event = self.events[-1]
                self.assertTrue(event["ok"])
                self.assertIsNone(event["input"])
                self.assertIsNone(event["cached"])
                self.assertEqual(event["output"], 0 if isinstance(usage, dict) else None)

    def test_malformed_reply_records_one_failure(self):
        for body in (b"[]", b'{"choices":[null]}', b'{"choices":null}'):
            with self.subTest(body=body), patch("dm.deepseek.open_response", return_value=io.BytesIO(body)) as send:
                with self.assertRaises(deepseek.ModelError):
                    deepseek.ask("主持", {})
                send.assert_called_once()
                self.assertFalse(self.events[-1]["ok"])
