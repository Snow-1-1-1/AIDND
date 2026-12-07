import re
import unittest

from books import catalog, library, supplements
from dm import reference_service
from engine import characters, item_actions, protocols, rules, rules_build
from tests.test_rules import make


@unittest.skipUnless(all((supplements.ROOT / f).is_file() for f in supplements.FILES.values()), "需要本地扩展书")
class SupplementTests(unittest.TestCase):
    def test_search_routes_and_public_sources(self):
        for kind, query in {"sac":"豁免", "mpmm":"人马", "tce":"奇械师", "xge":"法师"}.items():
            with self.subTest(kind=kind):
                hits=library.search(query,[kind],limit=2)
                self.assertTrue(hits)
                self.assertLessEqual(len(hits),2)
                for hit in hits:
                    self.assertEqual(reference_service.get_reference(hit["id"])["kind"],kind)
        self.assertEqual(set(library.search_kinds(["monster"])),{"mpmm","monster"})

    def test_optional_discovery_and_excerpt_budget(self):
        from books import handbook
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as folder:
            root=Path(folder)
            patterns={k:f"{k}.md" for k in ("phb","dmg","monster","campaign")}
            for file in patterns.values():(root/file).touch()
            with patch.object(library,"BOOKS",root),patch.object(library,"PATTERNS",patterns):
                self.assertEqual(set(library._files()),set(patterns))
        for kind in ("monster","phb","dmg"):
            hits=library.search("豁免",[kind],limit=4)
            self.assertLessEqual(len(hits),4)
            self.assertLessEqual(sum(len(handbook.focus(h,"豁免",1500)["text"]) for h in hits),4*1500)

    def test_all_monsters_round_trip(self):
        text=library._files()["mpmm"].read_text(encoding="utf8")
        blocks=re.findall(r"^>## [^\n]+\n(?:^>(?!## )[^\n]*\n?)*",text,re.M)
        self.assertEqual(len(blocks),260)
        for block in blocks:
            parsed=library._parse_monster(block.splitlines(),"mpmm")
            self.assertIsNotNone(parsed)
            record=library.monster(parsed["name"])
            self.assertIsNotNone(record,parsed["name"])
            self.assertTrue(library.statblock_id(record["source"]))
            for key in ("resistances","damage_immunities","vulnerabilities"):
                self.assertNotIn("暗蚀",parsed.get(key,[]))
        self.assertIn("黯蚀",library.monster("扎瑞尔")["damage_immunities"])

    def test_race_features(self):
        self.assertEqual(len(supplements.RACES),33)
        custom=make(rules.initial(),"战士",race="木精灵",custom_origin=True,race_abilities=["str","con"])
        self.assertEqual(custom["ability_generation"]["racial"]["str"],2)
        for name,field,value in [("阿斯莫","darkvision",60),("人马","speed",40),
                                 ("鸟羽人","flight_speed",30),("仙灵","flight_speed",30),
                                 ("半羊人","speed",35)]:
            card=make(rules.initial(),"战士",race=name,race_abilities=["wis","con","dex"])
            self.assertEqual(card[field],value)
            self.assertTrue(card["traits"])
        elemental=make(rules.initial(),"战士",race="火元素裔")
        self.assertIn("火焰",elemental["resistances"])

    def test_artificer_progression(self):
        s=rules.initial()
        c=make(s,"奇械师",race="阿斯莫")
        self.assertEqual(c["slot_max"],[2])
        self.assertEqual(set(c["saves"]),{"con","int"})
        for n in range(2,21):
            c["xp"]=400000
            op={"op":"level"}
            if n==2:op["infusions_known"]=["强化防御","强化武器"]
            if n==3:op["subclass"]="战斗铁卫"
            if rules_build.allows_asi("奇械师",n):
                op["asi"]=sorted(c["abilities"],key=c["abilities"].get)[:2]
            rules.apply(s,[op])
            c=s["party"]["hero"]
            self.assertEqual(c["level"],n)
            self.assertEqual(item_actions.attunement_capacity(c),3+sum(n>=lv for lv in (10,14,18)))
            self.assertEqual(c["slot_max"],characters.SLOTS[(n+1)//2-1])
        self.assertEqual(c["resources"]["物品注法"]["max"],6)
        self.assertIn("灵光一闪",c["resources"])
        from engine import checks, recovery
        before=c["resources"]["灵光一闪"]["remaining"]
        checks.d20(s,[],"辨识",0,10,actor_key="hero",ability="int",context={"flash_of_genius":"hero"})
        self.assertEqual(c["resources"]["灵光一闪"]["remaining"],before-1)
        recovery.rest(s,{"kind":"long","infusions":{"hero":{c["armor"]:"强化防御"}}},[])
        self.assertEqual(c["infused_items"][c["armor"]],"强化防御")
        self.assertEqual(c["resources"]["物品注法"]["remaining"],5)

    def test_multiclass_and_half_feats(self):
        s=rules.initial()
        c=make(s,"奇械师")
        c["xp"]=400000
        rules.apply(s,[{"op":"level","class":"法师"}])
        self.assertEqual(s["party"]["hero"]["slot_max"],[3])
        c=s["party"]["hero"]
        for feat,ability in (("大厨","con"),("精类之触","int")):
            before=c["abilities"][ability]
            rules_build.take_feat(c,feat,{"ability":ability})
            self.assertEqual(c["abilities"][ability],min(20,before+1))
        self.assertIn("厨师工具",c["tools"])
        self.assertIn("迷踪步",c["gift_spells"])

    def test_printed_actions_execute(self):
        from unittest.mock import patch
        from engine import rules_statblocks
        s=rules.initial()
        c=make(s,"战士")
        c.update(hp=200,max_hp=200)
        rules.apply(s,[{"op":"spawn","id":"devil","monster":"扎瑞尔"},{"op":"start_combat","actors":["devil","hero"]}])
        s["combat"].update(order=["devil","hero"],index=0,positions={"devil":0,"hero":5})
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"monster_action","actor":"devil","target":"hero","name":"邪秽之触"}])
            self.assertIn("邪秽之触",s["enemies"]["devil"]["spent_actions"])
            hp=s["party"]["hero"]["hp"]
            self.assertLess(hp,200)
            rules_statblocks.legendary_end(s,"hero",[],{"devil":{"name":"焚祭凝视","target":"hero"}})
            self.assertLess(s["party"]["hero"]["hp"],hp)
            self.assertEqual(s["enemies"]["devil"]["legendary_remaining"],1)
        card=library.monster("亚比莎蓝龙魔")
        self.assertIn("传送术",card["bonus_actions"])
        self.assertEqual(card["innate_uses"]["解除魔法"],2)

    def test_catalog_and_protocol(self):
        self.assertEqual(len(supplements.FEATS),15)
        self.assertIn("剑咏者",catalog.SUBCLASS["法师"][1].split())
        self.assertIn("暮光领域",catalog.SUBCLASS["牧师"][1].split())
        s=rules.initial()
        make(s,"战士")
        make(s,"法师","companion")
        guide=protocols.assemble(s)
        self.assertLessEqual(len(guide),4547)
        self.assertLessEqual(len(protocols.assemble(s,{"protocol_intents":["combat"]})),4847)
        self.assertNotIn("灵光一闪",guide)
        self.assertLessEqual(len(guide),8500)
