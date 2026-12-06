import json
import unittest

from dm import player_journal


class PlayerJournal(unittest.TestCase):
    def test_later_names_do_not_relabel_earlier_promises(self):
        people={"阿林·铁枝":{"history":[{"turn":"b"}]},"阿林·灰石":{"history":[{"turn":"c"}]}}
        chat=[{"role":"assistant","action_id":turn,"scene_place":"渡口","text":text}
              for turn,text in [("a","旅人答应替阿林送信。"),("b","阿林·铁枝点点头。\n\n阿林答应交货。"),
                                ("c","阿林·灰石来到渡口。\n\n信里写着：阿林答应付清余款。")]]
        notes=player_journal.notebook({"people":people},chat)
        self.assertEqual([row["people"] for row in notes if row["agreement"]],[[],["阿林·铁枝"],[]])

    def test_overlapping_public_names_keep_separate_promises(self):
        speakers={"a":"灰雀","b":"小灰雀","c":"灰雀和小灰雀"}
        world={"people":{name:{"history":[{"turn":turn},{"turn":"c"}]}
                         for turn,name in (("a","灰雀"),("b","小灰雀"))}}
        chat=[{"role":"assistant","action_id":turn,"text":name+"答应明早交货。"}
              for turn,name in speakers.items()]
        notes=player_journal.notebook(world,chat)
        self.assertEqual([n["people"] for n in notes],[["灰雀"],["小灰雀"],sorted(["灰雀","小灰雀"])])
        self.assertTrue(all(n["agreement"] for n in notes))

    def test_public_words_can_identify_a_person_without_unmasking_them(self):
        scene = "柜台后的灰雀抬起头。\n\n灰雀说：“我们约好明天下午在渡口交货。”"
        world = {"epoch": 3, "people": {
            "隐瞒真名": {"aliases": ["灰雀", "隐瞒代号"], "history": [{"turn": "a", "field": "承诺", "fact": "隐瞒动机"}]},
            "离线人物": {"history": [{"turn": "past", "place": "隐瞒地点"}]}},
            "memories": [
                {"epoch": 3, "action": "a", "visible": True, "kind": "clue", "source": "本次亲历 · 渡口",
                 "text": scene.split("\n\n")[1], "topic": "隐瞒主题", "anchor": "隐瞒线索", "time": 14},
                {"epoch": 3, "action": "a", "visible": True, "kind": "secret", "source": "本次亲历 · 渡口", "text": "隐瞒后台"},
                {"epoch": 3, "action": "a", "visible": False, "kind": "npc", "text": "隐瞒账目"},
                {"epoch": 2, "action": "past", "visible": True, "kind": "event", "source": "本次亲历 · 渡口", "text": "隐瞒前任"},
                {"epoch": 3, "action": "a", "visible": True, "kind": "event", "source": "亲历", "text": "隐瞒旧稿"},
            ]}
        chat = [{"role": "user", "action_id": "a", "text": "离线人物的秘密是什么？"},
                {"role": "assistant", "action_id": "a", "text": scene}]
        notes = player_journal.notebook(world, chat)
        self.assertEqual({n["text"] for n in notes}, set(scene.split("\n\n")))
        for note in notes:
            self.assertEqual(note["people"], ["灰雀"])
            self.assertEqual(note["place"], "渡口")
            self.assertEqual(note["agreement"], "约好" in note["text"])
        serialized = json.dumps(notes, ensure_ascii=False)
        for hidden in ("离线人物", "隐瞒"):
            self.assertNotIn(hidden, serialized)

    def test_public_dialogue_uses_its_own_visit_after_leaving_town(self):
        world={"location":"山道","people":{"梅丽尔":{"history":[{"turn":"a"}]}}}
        message={"role":"assistant","action_id":"a","text":"梅丽尔答应明天修钟。",
                 "scene_place":"钟表铺","scene_moment":[14.1,None,None]}
        note,=player_journal.notebook(world,[message])
        self.assertEqual((note["place"],note["minutes"]),("钟表铺",14.1))
        for flag in ("withheld","scene_relay"):
            note,=player_journal.notebook(world,[{**message,flag:True}])
            self.assertEqual((note["place"],note["minutes"]),("",None))

    def test_anonymous_traveler_promise_uses_only_the_witnessed_scene(self):
        prefix="回顾铁匠阿林的旧委托。\n\n"
        promise="旅人说：“我答应明早把你的信带到渡口。”"
        msg={"role":"assistant","action_id":"x","text":prefix+promise,"scene_offset":len(prefix),
             "scene_place":"营火旁","scene_moment":[23,None,None]}
        world={"people":{"阿林":{"history":[{"turn":"x"}]}}}
        row,=player_journal.notebook(world,[msg])
        self.assertEqual(row,{"text":promise,"agreement":True,"place":"营火旁","minutes":23,"people":[]})
        self.assertEqual(player_journal.notebook({},[{**msg,"withheld":True}]),[])
        self.assertEqual(player_journal.notebook({},[{**msg,"scene_relay":True}]),[])

    def test_legacy_witness_never_displays_unverified_source(self):
        world = {"epoch": 0, "memories": [{"epoch": 0, "visible": True, "kind": "event",
                 "source": "地图库里的幕后据点", "topic": "未知代号", "text": "河水漫过石阶。"}]}
        chat = [{"role": "assistant", "action_id": "old", "text": "河水漫过石阶。"}]
        self.assertEqual(player_journal.notebook(world, chat), [
            {"text": "河水漫过石阶。", "place": "", "people": [], "agreement": False, "minutes": None}])
        self.assertEqual(player_journal.notebook(world, []), [])

    def test_people_and_promises_in_public_dialogue_without_a_memory(self):
        text = "玛拉说：“我答应过把钥匙归还给你。现在它在这里。”"
        world = {"epoch": 0, "people": {"玛拉": {"history": [{"turn": "a", "subject": "无关幕后交易"}]}}}
        chat = [{"role": "assistant", "action_id": "a", "text": text}]
        self.assertEqual(player_journal.notebook(world, chat), [
            {"text": text, "place": "", "people": ["玛拉"], "agreement": True, "minutes": None}])

    def test_old_visit_recovers_pronoun_promise_and_keeps_later_refusal(self):
        opening = "梅丽尔放下镊子，看了一眼铁盒。"
        promise = "她点头应下：“我明天这个时辰告诉你。”"
        later = "她说：“我没答应替你买下来。”"
        world = {"epoch": 1, "people": {"梅丽尔": {"history": [{"turn": "a"}, {"turn": "b"}]}},
                 "memories": [{"visible": True, "epoch": 1, "action": turn, "kind": "event",
                               "source": "本次亲历 · 钟表铺", "text": quote}
                              for turn, quote in [("a", opening), ("a", promise[:7]), ("b", later)]]}
        chat = [{"role": "assistant", "action_id": k, "text": opening+"\n\n"+line}
                for k,line in [("a",promise),("b",later)]]
        notes = player_journal.notebook(world, chat)
        quotes = [n["text"] for n in notes if n["agreement"] and "梅丽尔" in n["people"]]
        self.assertEqual(quotes,[promise,later])
        self.assertTrue(all(n["place"]=="钟表铺" for n in notes))
