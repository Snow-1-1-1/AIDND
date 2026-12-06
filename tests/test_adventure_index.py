from collections import Counter
import copy
import unittest
from unittest.mock import patch

from books import adventure_index as index
from dm import director
from books import library
from engine import rules
from dm import worldbook


class AdventureIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = library._files()["campaign"]
        cls.rows = index.catalog(path, path.stat().st_mtime_ns)
        cls.lines = path.read_text(encoding="utf-8-sig").splitlines()

    def lookup(self, place, text, *, trail=None, people=None, route="主线"):
        world = {"location": place, "story": trail or [], "people": people or {}, "route": route}
        unchanged = copy.deepcopy(world)
        hits = worldbook.anchors(text, world)
        self.assertEqual(world, unchanged)
        return [h["start"] for h in hits]

    def test_physical_source_and_all_room_numbers_and_duplicate_subheads(self):
        self.assertEqual(len(self.rows), 283)
        totals = Counter()
        duplicates = Counter()
        for row in self.rows:
            with self.subTest(line=row.line):
                self.assertEqual(library.read(row.ref)["text"].splitlines()[0], self.lines[row.line-1])
                if index.NUMBERED.match(row.title):
                    totals[row.site] += 1
                    self.assertEqual(self.lookup(row.site, f"去{row.room}号房")[0], row.line)
                if row.title in {"宝藏", "发展"}:
                    duplicates[row.title] += 1
                    place = row.site+"·"+(f"{row.room}号房" if row.room else row.scene)
                    self.assertEqual(self.lookup(place, "查看这里的"+row.title)[0], row.line)
        self.assertEqual(totals, {"红标帮窝点": 12, "克拉摩窝点": 8, "回声洞": 20, "雷树废墟": 13, "克拉摩堡": 14})
        self.assertEqual(duplicates, {"宝藏": 31, "发展": 20})

    def test_local_anchor_named_rooms_and_change_of_destination(self):
        castle = [{"id": "campaign:L1847:1", "location": "城堡内的窄道"}]
        self.assertEqual(self.lookup("城堡内的窄道", "回到警卫营房", trail=castle)[0], 1836)
        self.assertEqual(self.lookup("红标帮窝点", "回到警卫营房")[0], 1029)
        self.assertEqual(self.lookup("克拉摩堡", "从九号房去十二号房")[0], 1836)
        self.assertEqual(self.lookup("雷树", "我要进七号房")[0], 1476)
        self.assertEqual(self.lookup("克拉摩堡·地精圣坛", "我想去回声洞的第六号房间", trail=castle), [2075])
        self.assertEqual(self.lookup("回声洞", "到第十九号房调查宝藏")[:2], [2323, 2283])
        self.assertEqual(self.lookup("克拉摩堡·地精圣坛", "不想去回声洞，继续留在这里"), [1797])
        self.assertEqual(self.lookup("凡达林", "我去石丘旅馆"), [584])
        self.assertEqual(self.lookup("凡达林", "我查一下第三号房"), [])
        self.assertEqual(self.lookup("无冬城·艾琳新开的铜器店", "查看3号房的宝藏", trail=castle), [])
        self.assertEqual(self.lookup("无冬城·艾琳新开的铜器店", "看看店里的摆设", trail=castle, route="支线"), [])
        self.assertEqual(self.lookup("无冬城·自选地点", "我听说过回声洞吗"), [])

    def test_related_scene_uses_printed_cross_reference_and_missing_room_stays_put(self):
        self.assertEqual(self.lookup("克拉摩窝点·洞口", "附近有哪些通道？"), [276, 289])
        self.assertIn("area 2", library.read("campaign:L276")["text"])
        self.assertEqual(self.lookup("克拉摩窝点·洞口", "去十九号房"), [230])
        self.assertEqual(index.room_number("我拿出3号车上的绳索"), None)
        self.assertEqual(index.room_number("掷2枚金币"), None)

    def test_known_contact_reads_recorded_encounter_and_ambiguous_alias_defers(self):
        people = {"德鲁普": {"aliases": ["老朋友"], "history": [
            {"turn": "seen", "place": "警卫营房", "source": "campaign:L1042:1"}]}}
        self.assertEqual(self.lookup("无冬城·自选地点", "我想回去找老朋友", people=people)[0], 1042)
        self.assertEqual(self.lookup("红标帮窝点", "我找德鲁普", people=people)[0], 1042)
        people["另一人"] = {"aliases": ["老朋友"], "history": [{"place": "回声洞", "source": "campaign:L2203"}]}
        self.assertEqual(self.lookup("无冬城·自选地点", "我想找老朋友", people=people), [])

    def test_real_director_lookup_ignores_invented_destination_and_wrong_search_hit(self):
        world = {**director.fresh_world(), "location": "回声洞·十四号房"}
        hints = {"recall": "克拉摩堡九号房的宝藏", "mode": "交谈", "searches": [{"kind": "campaign", "q": "宝藏"}]}
        other_site = [library.read(f"campaign:L{n}") for n in (1808, 1634)]
        with patch.object(director.deepseek, "ask", return_value=hints), patch.object(director.handbook, "lookup", return_value=other_site):
            hits = director.look_up("查找眼前房间的宝藏", [], rules.initial(), world)[0]
        refs = [h["id"] for h in hits if h["kind"] == "campaign"]
        self.assertEqual(refs, ["campaign:L2211", "campaign:L2188"])
