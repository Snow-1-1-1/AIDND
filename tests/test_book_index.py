import unittest
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from books import library
from books.catalog import tables


class BookReferences(unittest.TestCase):
    def test_publish_while_reader_keeps_database_handle_open(self):
        with tempfile.TemporaryDirectory() as work:
            paths=[Path(work)/f"{n}.sqlite3" for n in ("live","new")]
            for path,value in zip(paths,("old","new")):
                with closing(sqlite3.connect(path)) as conn:
                    conn.execute("CREATE TABLE version(v TEXT)")
                    conn.execute("INSERT INTO version VALUES(?)",(value,))
                    conn.commit()
            with closing(sqlite3.connect(paths[0])) as reader:
                reader.execute("BEGIN")
                self.assertEqual(reader.execute("SELECT v FROM version").fetchone()[0],"old")
                with subprocess.Popen([sys.executable,"-c",
                        "from books import library; import sys; print('ready',flush=True); library._publish_index(*sys.argv[1:])",
                        str(paths[1]),str(paths[0])],stdout=subprocess.PIPE,text=True) as builder:
                    self.assertEqual(builder.stdout.readline().strip(),"ready")
                    self.assertEqual(reader.execute("SELECT v FROM version").fetchone()[0],"old")
                    reader.commit()
                    self.assertEqual(builder.wait(timeout=15),0)
                self.assertEqual(reader.execute("SELECT v FROM version").fetchone()[0],"new")
    def test_every_physical_page_can_be_recovered(self):
        for kind,count in (("phb",313),("dmg",236)):
            for n in range(1,count+1):
                self.assertEqual(library.read(f"{kind}:p{n}")["text"],library.page(kind,n))
                self.assertEqual(library.read(f"{kind}:p{n}:layout")["start"],n)
            self.assertIsNone(library.read(f"{kind}:p{count+1}"))

    def test_spell_retrieval_returns_description_for_every_class_list_entry(self):
        spell_lists,_=tables()
        for name in set.union(*(set(s) for s in spell_lists.values())):
            with self.subTest(spell=name):
                rec=library.lookup(name,kinds="phb",limit=1)[0]
                self.assertIn("施法时间",rec["text"][:290])
                self.assertIn("持续时间",rec["text"][:450])
                self.assertEqual(library.read(rec["id"])["text"],rec["text"])
        wish=library.lookup("Wish","phb",1)[0]
        self.assertEqual((288,289),(wish["start"],wish["end"]))
        self.assertIn("33%",wish["text"])
        objects=library.lookup("Animate Objects","phb",1)[0]
        self.assertIn("Animated Object Statistics",objects["text"])
        self.assertIn("微型",objects["text"])

    def test_roll_tables_preserve_top_rows_and_nested_dice(self):
        for suffix in "ABCDEFGHI":
            with self.subTest(table=suffix):
                rec=library.lookup("Magic Item Table "+suffix,"dmg",1)[0]
                for face in (1,50,100):
                    result=library.roll_table(rec["id"],face)
                    self.assertLessEqual(result["range"][0],face)
                    self.assertGreaterEqual(result["range"][1],face)
        g=library.lookup("魔法物品表 G","dmg",1)[0]["id"]
        self.assertEqual(library.roll_table(g,12)["subdie"],8)
        self.assertIn("onyx",library.roll_table(g,12,7)["subresult"])
        with self.assertRaises(ValueError):
            library.roll_table(g,12,9)

    def test_illustrated_and_markdown_sources(self):
        self.assertEqual(library.read("phb:p303")["figure"]["id"],"phb:i303")
        self.assertIn("元素",library.lookup("Great Wheel Cosmology Planes","phb",1)[0]["text"])
        self.assertIn("**生命值**",library.read("monster:L1860")["text"])
        duplicate=library.read("campaign:L3181")
        self.assertLessEqual(duplicate["start"],3181)
        self.assertGreaterEqual(duplicate["end"],3181)
        self.assertIn("Goblin",duplicate["text"])

    def test_compound_questions_and_displaced_tables(self):
        found=library.lookup("林地的精灵大致多重，族内一般多少岁才成年？",["phb","dmg"],5)
        evidence="".join(r["text"] for r in found)
        self.assertIn("145 磅",evidence)
        self.assertIn("750 岁",evidence)
        plus=library.lookup("地窖里找到一支+2弹药，它要同调吗？","dmg",1)[0]
        self.assertIn("弹药",plus["title"])
        self.assertIn("珍稀",plus["text"])
        feat=library.lookup("观察力专长对被动察觉有哪些帮助？","phb",1)[0]
        self.assertIn("Observant",feat["title"])
        wand=library.lookup("Wand of Wonder","dmg",1)[0]
        self.assertIn("fireball",library.roll_table(wand["id"],75)["text"])
        well=library.lookup("Well of Many Worlds","dmg",1)[0]
        self.assertNotIn("70~79",well["text"])
        builders=library.lookup("Dungeon Creator","dmg",1)[0]
        self.assertIn("精灵",library.roll_table(builders["id"],9)["text"])


if __name__=="__main__":
    unittest.main()
