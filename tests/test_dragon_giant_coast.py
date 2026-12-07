import unittest
from unittest.mock import patch

from books import adventure_registry, catalog, handbook, library, supplements
from dm import player_catalog, reference_service
from engine import rules, rules_build, rules_dragonborn, rules_statblocks
from tests.test_rules import make


@unittest.skipUnless(all((supplements.ROOT/supplements.FILES[k]).exists() for k in ("ftd","scag","bgg")), "需要三本扩展书")
class DragonGiantCoast(unittest.TestCase):
    def test_search_and_catalog(self):
        scripts={book["path"].name for book in adventure_registry.registry(library.BOOKS).values()}
        for kind in ("ftd","scag","bgg"):
            self.assertNotIn(supplements.FILES[kind],scripts)
            hits=library.search("法术",[kind],limit=2)
            self.assertTrue(hits)
            self.assertLessEqual(len(hits),2)
            self.assertEqual(reference_service.get_reference(hits[0]["id"])["kind"],kind)
        spells={row["name"]:row for row in player_catalog.catalog()["groups"]["spell"]}
        for name in ("轰雷剑","翠炎剑","闪电牵引","剑刃爆发"):
            row=spells[name]
            self.assertEqual(set(row["owners"]),{"奇械师","邪术师","法师","术士"})
            self.assertEqual(handbook.spell_references(name)[0]["id"],row["source_id"])
            self.assertIn(name,reference_service.get_reference(row["source_id"])["text"])
            self.assertEqual(catalog.spell_details()[name]["school"].split()[-1],"戏法")
        self.assertEqual(catalog.SUBCLASS["法师"][1].split().count("剑咏者"),1)

    def test_races_domain_oath_and_feats(self):
        for race,ancestry,damage in (("色彩龙裔","红龙","火焰"),("金属龙裔","银龙","寒冷"),("龙裔 (宝石)","翡翠龙","心灵")):
            c=make(rules.initial(),"战士",race=race,ancestry=ancestry,race_abilities=["cha","dex","int"])
            self.assertIn(damage,c["resistances"])
            self.assertEqual(c["ability_generation"]["racial"]["cha"],1)
            self.assertEqual(rules_dragonborn.profile(c)["dice"],"1d10")
            self.assertEqual(c["resources"]["吐息武器"]["rest"],"long")
        c=make(rules.initial(),"战士",race="半身人 (鬼智)")
        self.assertIn("鬼灵言语",c["traits"])
        self.assertIn("半身人语",c["languages"])
        self.assertEqual((c["speed"],c["size"],c["ability_generation"]["racial"]["wis"]),(25,"小型",1))
        for job,branch,spells in (("牧师","奥秘领域",{"魔法飞弹","侦测魔法"}),("圣武士","王冠之誓",{"命令术","强令对决"})):
            s=rules.initial()
            c=make(s,job,**({"subclass":branch} if job=="牧师" else {}))
            if job=="圣武士":
                c["xp"]=900
                rules.apply(s,[{"op":"level"},{"op":"level","subclass":branch}])
            self.assertEqual(set(s["party"]["hero"]["domain_spells"]),spells)
        c=make(rules.initial(),"战士")
        c["level"]=4
        with self.assertRaises(ValueError):rules_build.take_feat(c,"火巨人之余烬",{})
        rules_build.take_feat(c,"巨人打击",{"strike":"火焰打击"})
        with self.assertRaises(ValueError):rules_build.take_feat(c,"霜巨人之狂怒",{})
        rules_build.take_feat(c,"火巨人之余烬",{"ability":"con"})
        self.assertEqual(rules_build.FEAT_ABILITY["宝石龙赋礼"].split(),["int","wis","cha"])

    def test_gem_dragon_printed_actions(self):
        s=rules.initial()
        hero=make(s,"战士")
        hero["hp"]=hero["max_hp"]=500
        rules.apply(s,[{"op":"spawn","id":"gem","monster":"远古紫晶龙"},{"op":"start_combat","actors":["hero","gem"]}])
        battle=s["combat"]
        battle["index"]=battle["order"].index("gem")
        battle["positions"].update(hero=0,gem=5)
        unit=s["enemies"]["gem"]
        self.assertTrue(rules_statblocks.resistance(unit,0))
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"monster_action","actor":"gem","name":"奇点吐息","target":"hero"}])
        self.assertLess(s["party"]["hero"]["hp"],500)
        self.assertIn("奇点吐息",s["enemies"]["gem"]["spent_actions"])
        rules.apply(s,[{"op":"monster_action","actor":"gem","name":"灵能跨步","destination":-5}])
        self.assertEqual(s["combat"]["positions"]["gem"],-5)
        rules_statblocks.legendary_end(s,"hero",[],{"gem":{"name":"爪击","target":"hero"}})
        self.assertEqual(s["enemies"]["gem"]["legendary_remaining"],2)
