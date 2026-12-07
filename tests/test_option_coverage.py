"""Cross-check the playable catalog against independently read handbook pages."""
import json
import re
import sqlite3
import unittest

from books.library import page
from tools.audit_spell_capabilities import base_levels, build
from engine import rules
from engine import rules_build
from books.catalog import CASTER, PHB_CLASSES as CLASS, PHB_RACES as RACE, SPELL_NAMES, PHB_SUBCLASSES as SUBCLASS, spell_details, tables
from tests.test_rules import make

TITLE = re.compile(r"^([\u3400-\u9fff／/·]+) ([A-Z][A-Za-z’\x27 /,-]+)$")
def canonical(name):
    return SPELL_NAMES.get(name.replace("／","/"),name.replace("／","/"))


def source_spells():
    lists={}
    job=rank=None
    text="\n".join(page("phb",n) for n in range(207,212)).split("法术详述 Spell Descriptions")[0]
    for row in text.splitlines():
        header=re.match(r"^([\u3400-\u9fff]+)法术(?: |$)",row)
        if header and header[1] in CASTER:
            job=header[1];lists[job]={};rank=None
        elif re.match(r"^\d\s*环",row):
            rank=int(row[0])
        elif job and rank is not None and (m:=TITLE.fullmatch(row)):
            lists[job][canonical(m[1])]=rank
    descriptions={}
    for n in range(211,290):
        lines=page("phb",n).splitlines()
        for idx,row in enumerate(lines):
            if not row.startswith("施法时间"): continue
            for prev in reversed(lines[max(0,idx-4):idx]):
                m=TITLE.fullmatch(prev)
                if m:
                    descriptions[canonical(m[1])]=n;break
    return lists,descriptions


def from_database(state):
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE saves(body TEXT)")
        db.execute("INSERT INTO saves VALUES(?)",(json.dumps(state,ensure_ascii=False),))
        return json.loads(db.execute("SELECT body FROM saves").fetchone()[0])["party"]["hero"]


class Coverage(unittest.TestCase):
    def test_races_and_classes(self):
        contents=page("phb",3)
        def chapter(a,b):return contents.split(a,1)[1].split(b,1)[0]
        classes={m[1] for line in chapter("第 3 章：职业 Classes","第 4 章").splitlines() if (m:=TITLE.fullmatch(line))}
        self.assertEqual(classes,set(CLASS))
        roots={m[1] for line in chapter("选择一个种族 Choosing a Race","第 3 章").splitlines() if (m:=TITLE.fullmatch(line))}
        self.assertEqual(len(roots),9)
        leaves=roots-{"矮人","精灵","半身人","侏儒"}
        race_text="\n".join(page("phb",n) for n in range(18,44))
        for m in re.finditer(r"^(\S+) (?:Hill Dwarf|Mountain Dwarf|High Elf|Wood Elf|Dark Elf|Lightfoot|Stout|Rock Gnome|Forest Gnome|Variant Human Traits)(?:（卓尔 Drow）)?$",race_text,re.M):
            leaves.add({"黑暗精灵":"卓尔","变体人类特质":"变体人类"}.get(m[1],m[1]))
        self.assertEqual(leaves,set(RACE))
        for race in leaves:
            s=rules.initial();make(s,race=race)
            self.assertEqual(from_database(s)["race"],race)
        self.assertIn("地底侏儒 Deep Gnomes",page("phb",37))
        self.assertIn("灰矮人",page("phb",20))

    def test_subclasses_from_headings(self):
        groups={}
        for label,start,end,exp in [
          ("野蛮人",49,50,"Path of the (?:Berserker|Totem Warrior)"),("吟游诗人",54,55,"College of (?:Lore|Valor)"),
          ("牧师",59,63,r"(?:Knowledge|Life|Light|Nature|Tempest|Trickery|War) Domai(?:ns?)?"),("德鲁伊",68,69,"Circle of the (?:Land|Moon)"),
          ("战士",72,75,"Champion|Battle Master|Eldritch Knight"),("武僧",79,81,"Way of (?:the Open Hand|Shadow|the Four Elements)"),
          ("圣武士",85,88,"Oath of (?:Devotion|the Ancients|Vengeance)"),("游侠",92,93,"Hunter|Beast Master"),("游荡者",97,98,"Thief|Assassin|Arcane Trickster"),
          ("术士",102,104,"Draconic Bloodline|Wild Magic"),("邪术师",108,110,"The (?:Archfey|Fiend|Great Old One)"),("法师",115,119,"School of [a-z]+")]:
            txt="\n".join(page("phb",n) for n in range(start,end+1))
            groups[label]=set(re.findall(r"^([\u3400-\u9fff]+) (?:"+exp+r")$",txt,re.I|re.M))
        self.assertEqual(groups,{j:set(opts.split()) for j,(_,opts) in SUBCLASS.items()})
        self.assertEqual(sum(map(len,groups.values())),40)

    def test_each_feat_persisted_and_sourced(self):
        by_name={}
        for n in range(165,171):
            for row in page("phb",n).splitlines():
                m=TITLE.fullmatch(row)
                if m and m[1]!="专长":by_name[m[1]]=n
        self.assertEqual(set(by_name),set(rules_build.PHB_FEATS))
        for feat in by_name:
            with self.subTest(feat=feat):
                job="法师" if feat in {"战地施法者","元素导师","法术射手"} else "战士"
                s=rules.initial();make(s,job,race="变体人类",feat=feat,
                    abilities={"str":13,"dex":13,"con":12,"int":13,"wis":10,"cha":13})
                self.assertIn(feat,from_database(s)["feats"])
                self.assertIn(feat,page("phb",by_name[feat]))

    def test_each_spell_learned_and_reloaded(self):
        lists,descriptions=source_spells()
        from books.supplements import CANTRIPS
        for j in ("法师","术士","邪术师"):lists[j].update(dict.fromkeys(CANTRIPS,0))
        descriptions.update({n:spec["page"] for n,spec in CANTRIPS.items()})
        self.assertEqual(lists,{j:v for j,v in tables()[0].items() if j in CLASS})
        self.assertEqual(set(descriptions),set().union(*[set(v) for v in lists.values()]))
        self.assertEqual(len(descriptions),361+len(CANTRIPS))
        prior=base_levels(lists)
        for name,pageno in descriptions.items():
            self.assertEqual(spell_details()[name]["page"],pageno)
            possibilities=[(k,job) for job,spells in lists.items() if (k:=spells.get(name)) is not None]
            rank,job=min(possibilities,key=lambda pair:(pair[1] in {"游侠","圣武士","邪术师"},pair[0]))
            with self.subTest(spell=name,job=job):
                saved=from_database(build(prior,job,rank,name))
                book=saved["spellbooks"][job]
                if name in book["domain_spells"]:
                    self.assertEqual(book["domain_spells"][name],rank)
                    self.assertNotIn(name,book["prepared"])
                elif job=="邪术师" and rank>5:
                    self.assertEqual(saved["gift_spells"][name]["rank"],rank)
                    self.assertEqual(saved["gift_spells"][name]["source"],"玄奥秘法")
                elif rank and job in rules.PREPARED:
                    self.assertIn(name,book["prepared"])
                    if job=="法师":self.assertIn(name,book["spells"])
                else:
                    self.assertIn(name,book["spells"])
                self.assertEqual(rules_build.spell_context(saved,{},name)[0],rank)

if __name__=="__main__": unittest.main()

