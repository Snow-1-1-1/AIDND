import copy
import json
import unittest

from dm import player_catalog
from engine import rules
from engine import rules_build
from books import library


class PlayerCatalogTests(unittest.TestCase):
    def test_chat_known_and_prepared_match_cleric_sheet(self):
        from dm import handbook_service as handbook
        from tests.test_silence import priest
        state=priest()
        known=handbook.sheet_answer("我学会了哪些法术？",state)
        prepared=handbook.sheet_answer("查看已准备的法术",state)
        self.assertIn("神导术（戏法）",known)
        self.assertNotIn("沉默术",known)
        self.assertIn("沉默术（已准备）",prepared)
        self.assertIn("命令术（始终准备）",prepared)

    def test_known_patron_spells_link_the_table_without_granting_other_options(self):
        from tests.test_rules import make
        for patron,chosen,other in (("旧日支配者","不谐低语","塔莎狂笑术"),("邪魔","命令术","燃烧之手"),("至高妖精","妖火","睡眠术")):
            with self.subTest(patron=patron):
                card=make(rules.initial(),"邪术师",subclass=patron,spells=["魔能爆","魔法伎俩",chosen,"巫术箭"])
                rows={r["name"]:r for r in player_catalog.spellbook(card)}
                ref,=rows[chosen]["grant_sources"]
                self.assertIn(patron,ref["name"])
                self.assertIn(chosen,library.read(ref["id"])["text"])
                self.assertIn("已习得",rows[chosen]["labels"])
                self.assertNotIn(other,rows)
                self.assertFalse(rows["巫术箭"]["grant_sources"])

    def test_each_class_opens_its_own_quick_build(self):
        rows=player_catalog.catalog()["groups"]["class"]
        rows=[r for r in rows if r["source_id"].startswith("phb:")]
        self.assertEqual(len({r["source_id"] for r in rows}),12)
        for row in rows:
            ref=library.read(row["source_id"])
            with self.subTest(job=row["name"]):
                self.assertIn("快速建卡",ref["title"])
                self.assertIn("一名"+row["name"],ref["text"].replace("\n",""))
                wealth=row["starting_wealth"]
                self.assertIn(f"{row['name']} {wealth['formula']} gp",library.read(wealth["source"])["text"])
                count,_,factor=wealth["formula"].partition("×")
                minimum=int(count.removesuffix("d4"))*int(factor or 1)
                self.assertEqual((wealth["min_gp"],wealth["max_gp"]),(minimum,4*minimum))

    def test_variant_background_links_open_the_variant_section(self):
        backgrounds={row["name"]:row for row in player_catalog.catalog()["groups"]["background"]}
        for name,printed in (("间谍","密探"),("角斗士","角斗士"),("公会商人","公会商人"),("骑士","骑士"),("海盗","海盗")):
            with self.subTest(name=name):
                row=backgrounds[name]
                ref=library.read(row["source_id"])
                self.assertEqual(row["source"],ref["title"])
                self.assertIn("："+printed,ref["text"].splitlines()[1])

    def test_phb_racial_spell_links_open_the_granting_trait(self):
        from tests.test_rules import make
        for race,trait in (("提夫林","地狱遗赠"),("卓尔","卓尔魔法"),("森林侏儒","自然幻术师"),("高等精灵","戏法")):
            with self.subTest(race=race):
                state=rules.initial()
                card=make(state,"战士",race=race)
                row,=player_catalog.spellbook(card)
                source,=row["grant_sources"]
                self.assertIn(trait,library.read(source["id"])["text"])
                self.assertNotEqual(source["id"],row["source_id"])

    def test_feat_spell_menus_match_the_printed_class_lists_and_ritual_tags(self):
        from tests.test_rules import make
        for feat in ("魔法学徒","仪式施法者","法术射手"):
            card=make(rules.initial(),"法师",race="变体人类",feat=feat)
            granted=[row for row in player_catalog.spellbook(card) if feat in row["origins"]]
            self.assertTrue(granted)
            for row in granted:
                source=next(ref for ref in row["grant_sources"] if ref["name"]==feat)
                self.assertIn(feat,library.read(source["id"])["title"])
                self.assertNotEqual(source["id"],row["source_id"])
        groups=player_catalog.catalog()["groups"]
        feats={row["name"]:row for row in groups["feat"]}
        rituals=feats["仪式施法者"]["spell_choices"]
        for job,choices in rituals.items():
            expected={s["name"] for s in groups["spell"] if job in s["owners"] and s["rank"]==1 and "仪式" in s["detail"]}
            self.assertEqual(set(choices),expected)
        self.assertIn("获得魔宠",rituals["法师"])
        self.assertNotIn("护盾术",rituals["法师"])
        self.assertEqual(set(feats["法术射手"]["spell_choices"]["德鲁伊"]),{"荆棘之鞭","燃火术"})

    def test_all_361_catalog_spells_have_exact_public_descriptions_and_printed_fields(self):
        import re
        from books.book_tables import spell_entries
        rows=player_catalog.catalog()["groups"]["spell"];classes=spell_entries()
        from books.supplements import CANTRIPS
        self.assertEqual(len(rows),361+len(CANTRIPS));self.assertEqual(len({s["source_id"] for s in rows}),len(rows))
        compact=lambda s:re.sub(r"\s+","",s)
        for row in rows:
            with self.subTest(spell=row["name"]):
                hit=library.read(row["source_id"]);self.assertEqual(hit["kind"],"scag" if row["name"] in CANTRIPS else "phb")
                if hit["kind"]=="scag":self.assertEqual(set(row["owners"]),{"法师","术士","邪术师","奇械师"})
                self.assertEqual({job:pool[row["name"]][0] for job,pool in classes.items() if row["name"] in pool},
                                 {job:row["rank"] for job in row["owners"] if job in classes and row["name"] not in CANTRIPS})
                for key in ("time","distance","components","duration","summary"):
                    self.assertTrue(row[key])
                    if key!="summary":self.assertIn(compact(row[key]),compact(hit["text"]))
        self.assertIn("动物交谈术",next(r for r in rows if r["name"]=="动物交谈")["aliases"])
        self.assertIn("wish",next(r for r in rows if r["name"]=="祈愿术")["aliases"])

    def test_catalog_reading_and_character_projection_preserve_actual_membership(self):
        from app import get_catalog,get_reference
        c=self.hero("法师",spells=["魔法飞弹","护盾术"],prepared=["魔法飞弹"])
        original=copy.deepcopy(c);pool=get_catalog()["groups"]["spell"]
        for name in ("魔法飞弹","护盾术","祈愿术"):
            item=next(s for s in pool if s["name"]==name);self.assertEqual(get_reference(item["source_id"])["id"],item["source_id"])
        book={s["name"]:s for s in player_catalog.view(c)["spellbook"]}
        self.assertIn("法术书已收录",book["护盾术"]["labels"]);self.assertIn("尚未准备",book["护盾术"]["labels"])
        self.assertIn("已准备",book["魔法飞弹"]["labels"]);self.assertNotIn("祈愿术",book)
        self.assertIn("飞镖",book["魔法飞弹"]["summary"])
        self.assertIn("AC",book["护盾术"]["effect"])
        self.assertEqual(c,original)

    def test_prepared_spell_links_to_its_description(self):
        card=self.hero("牧师",spells=["祝福术"],prepared=["祝福术"])
        spell=next(row for row in player_catalog.spellbook(card) if row["name"]=="祝福术")
        source=library.read(spell["source_id"])
        self.assertEqual(source["start"],219)
        self.assertIn("法术成分",source["text"])
        self.assertIn("d4",source["text"])

    def hero(self,job,**fields):
        state=rules.initial()
        rules.apply(state,[dict({"op":"create","name":"秋","class":job,"race":"人类","background":"智者"},**fields)])
        return state["party"]["hero"]

    def test_handbook_options_and_legacy_actor_are_read_only(self):
        groups=player_catalog.catalog()["groups"]
        self.assertEqual({o["name"] for o in groups["feat"]},set(rules_build.FEATS))
        self.assertEqual({row["name"] for row in groups["class"]},set(player_catalog.CLASS))
        self.assertIn("变体人类",{o["name"] for o in groups["race"]})
        card=self.hero("战士")
        for k in ("class_levels","subclasses","hands","traits","spellbooks","feats","gift_spells","unarmored_class"):
            card.pop(k,None)
        snapshot=copy.deepcopy(card)
        view=player_catalog.view(card)
        self.assertEqual(card,snapshot)
        self.assertEqual(view["ac"],sum(p["value"] for p in view["ac_explanation"]))
        self.assertEqual(view["equipment_view"]["slots"]["身体"],card["armor"])
        self.assertIn("盾牌",view["equipment_view"]["slots"].values())

    def test_readiness_and_sources_follow_the_selected_spellbook(self):
        card=self.hero("法师",spells=["魔法飞弹","护盾术"],prepared=["魔法飞弹"])
        spell=lambda: {r["name"]:r for r in player_catalog.view(card)["spellbook"]}
        book=spell()
        self.assertTrue(book["魔法飞弹"]["available"])
        self.assertTrue(book["魔法飞弹"]["source"].endswith("页"))
        self.assertFalse(book["护盾术"]["available"])
        card["slots"]=[0]
        self.assertFalse(spell()["魔法飞弹"]["available"])
        self.assertTrue(any(s["available"] and s["rank"]==0 for s in spell().values()))

    def test_rage_blocks_prepared_spells_and_rituals_on_sheet(self):
        card=self.hero("法师",spells=["侦测魔法"],prepared=["侦测魔法"])
        def detect():
            return next(row for row in player_catalog.spellbook(card) if row["name"]=="侦测魔法")
        self.assertTrue(detect()["ritual"])
        card.setdefault("effects",[]).append({"name":rules.rage.NAME,"until":1})
        row=detect()
        self.assertFalse(row["ritual"] or row["available"])
        self.assertIn("狂暴",row["readiness"])
        self.assertIn("prepared",row["scopes_by_origin"]["法师"])
        self.assertNotIn("available",row["scopes_by_origin"]["法师"])
        card["effects"].pop()
        self.assertTrue(detect()["available"])

    def test_wizard_and_ritual_feat_keep_their_separate_books(self):
        card=self.hero("法师",race="变体人类",feat="仪式施法者",
                       feat_choices={"spell_class":"法师","rituals":["侦测魔法","获得魔宠"]},
                       spells=["侦测魔法"],prepared=["侦测魔法"])
        card["inventory"].pop("法术书")
        card["hands"]={"main":"仪式书","off":""}
        row=next(r for r in player_catalog.spellbook(card) if r["name"]=="侦测魔法")
        self.assertIn("法术书已收录",row["labels_by_origin"]["法师"])
        self.assertIn("法师仪式须持法术书",row["labels_by_origin"]["法师"])
        self.assertEqual(row["labels_by_origin"]["仪式施法者"],["仪式书"])
        self.assertNotIn("ritual",row["scopes_by_origin"]["法师"])
        self.assertIn("ritual",row["scopes_by_origin"]["仪式施法者"])

    def test_weapon_grip_and_damage_follow_properties_and_actual_hands(self):
        card=self.hero("野蛮人")
        card["inventory"].update({"盾牌":1,"长剑 +1":1})
        def gear(name):
            view=player_catalog.view(card)["equipment_view"]
            return view["slots"], next(r for r in view["items"] if r["name"]==name)
        slots,axe=gear("巨斧")
        self.assertEqual((slots["主手"],slots["副手"]),("巨斧",""))
        self.assertIn("攻击时须双手持握",axe["properties"])
        rules.build.equip_hands(card,{"off":"盾牌"})
        self.assertIn("须先腾出持盾牌的手",gear("巨斧")[1]["properties"])
        rules.build.equip_hands(card,{"main":"长剑 +1"})
        sword=gear("长剑 +1")[1]
        self.assertIn("1d8+1",sword["detail"])
        self.assertIn("双手近战伤害 1d10+1 挥砍",sword["properties"])
        self.assertIn("持盾牌时使用单手伤害",sword["properties"])

    def test_equipped_monk_weapon_shows_current_optional_die(self):
        card=self.hero("武僧")
        card["inventory"].update({"长棍":1,"匕首":1,"盾牌":1})
        rules.build.equip_hands(card,{"main":"长棍","off":""})
        def items():
            return {row["name"]:row for row in player_catalog.view(card)["equipment_view"]["items"]}
        for level,die in ((1,"1d4"),(5,"1d6"),(11,"1d8"),(17,"1d10")):
            card["class_levels"]["武僧"]=level
            rows=items()
            self.assertEqual(rows["长棍"]["martial_arts_die"],die)
            self.assertIn("双手近战伤害 1d8",rows["长棍"]["properties"])
            self.assertNotIn("martial_arts_die",rows["匕首"])
        rules.build.equip_hands(card,{"off":"盾牌"})
        self.assertNotIn("martial_arts_die",items()["长棍"])

    def test_armor_and_dual_wield_use_live_equipment(self):
        card=self.hero("战士")
        card.update(armor="鳞甲",feats=["中甲大师","双持客"])
        card["abilities"]["dex"]=18
        card["inventory"].update({"长剑":1,"巨斧":1})
        with self.assertRaisesRegex(ValueError,"足够"):
            rules.build.equip_hands(card,{"main":"长剑","off":"长剑"})
        card["inventory"]["长剑"]=2
        rules.build.equip_hands(card,{"main":"长剑","off":"长剑"})
        self.assertEqual(card["ac"],19)  # scale mail, Dex +3, Defense style +1, Dual Wielder +1
        view=player_catalog.view(card)
        self.assertEqual(view["ac"],card["ac"])
        swords=next(item for item in view["equipment_view"]["items"] if item["name"]=="长剑")
        self.assertEqual((swords["quantity"],swords["equipped"]),(2,["主手","副手"]))
        rules.build.equip_hands(card,{"main":"巨斧"})
        self.assertEqual(card["ac"],18)
        card["hands"]["off"]="";rules.recalc_ac(card)
        self.assertEqual(card["ac"],18)
