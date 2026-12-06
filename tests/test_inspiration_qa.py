import unittest
from dm import handbook_service as handbook
from engine import rules_inspiration as inspiration


class InspirationReadingTests(unittest.TestCase):
    def test_keeping_stacking_and_later_use_have_distinct_book_evidence(self):
        ids=[inspiration.GAIN,inspiration.LIMIT,inspiration.TRACK,inspiration.USE]
        for question in ("能同时拥有两个激励吗？","桌上记激励的小筹码能留到下个场景才用吗？","我已拿到的一份激励是否可以保留？"):
            with self.subTest(question=question):self.assertEqual([h["id"] for h in handbook.query_hits(question)[:4]],ids)
        for q in ("诗人激励骰能留到下次吗？","查询神导术","我先留着诗人激励"):
            self.assertFalse(inspiration.holding_question(q))
        self.assertTrue(all(h["kind"]=="phb" for h in handbook.query_hits("只查玩家手册，能同时持有两份激励吗？")))
        self.assertIsNone(handbook.local_facts("我打算把激励留到下次攻击再用。"))
        for q in ("可以把已获得的一份激励留到晚些时候吗？","两份激励能叠加吗？","激励最多持有多少？"):
            text,refs=handbook.local_facts(q)
            self.assertIn("最多持有一个",text);self.assertNotIn("本桌",text)
            self.assertNotIn("攻击检定",text)
            self.assertIn(inspiration.GAIN,[ref["id"] for ref in refs])
            for ref in refs:self.assertIn(ref["quote"],handbook.library.read(ref["id"])["text"])
        self.assertIsNone(handbook.local_facts("我把激励留着，然后攻击地精，可以吗？"))

    def test_holding_needs_actual_tracking_clause_and_not_an_unsupported_expiry(self):
        q="取得激励能留到下次吗？";refs=inspiration.holding_sources()
        for text,evidence in [("我能保留已有的一份",refs[:1]),("获得后必须立即用掉。",refs),
                              ("激励永不过期。",refs),("可以保留到下次。",refs),("这份激励一定能跨场景。",refs),("不能跨场景。",refs)]:
            with self.assertRaises(ValueError):inspiration.check_holding_answer(q,text,evidence,refs)
        for text in ("不能积攒起来留待以后使用。原书没有写明这份激励是否能跨场景。",
                     "已经持有的标记在使用后归还，没有规定必须立即使用。"):
            inspiration.check_holding_answer(q,text,refs,refs)

    def test_actual_question_all_three_rolls_advantage_time_unspecified_and_original_evidence(self):
        q="我拿到激励后能把它存起来以后再用吗？用激励掷骰时具体有什么好处？"
        text,hits=handbook.local_facts(q)
        self.assertIn("最多持有一个",text);self.assertIn("没有写明",text)
        self.assertIn("攻击检定、豁免检定或属性检定",text);self.assertIn("两颗 d20，取较高",text)
        self.assertNotIn("本桌",text)
        for h in hits:self.assertIn(h["quote"],handbook.library.read(h["id"])["text"])

    def test_time_limit_and_session_only_when_explicitly_asking_about_this_table(self):
        for q in ("获得激励后几轮会过期？","激励跨场景能保留吗？","激励一定得立刻用吗？","激励过了长休会失效吗？"):
            ordinary,_=inspiration.holding_answer(q);self.assertIn("没有写明",ordinary);self.assertNotIn("本桌",ordinary)
        table,_=inspiration.holding_answer("我们这桌，激励换场或读档会怎样？")
        self.assertIn("本桌的存档",table);self.assertIn("实际掷骰时才消耗",table)
        for unknown in ("我决定现在用激励来攻击地精。","诗人激励最多能留几轮？","我把激励留着，然后攻击可以吗？","只查玩家手册，激励能保留多久？"):
            self.assertIsNone(inspiration.holding_answer(unknown))
