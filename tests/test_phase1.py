import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from adventures import hooks
from books import handbook, library
from dm import action_plans, table_service
from view import projection


class PhaseOneTests(unittest.TestCase):
    def test_old_roster_and_title_round_trip(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEMP")) as folder, patch.dict(
                os.environ, {"AIDM_SAVE":str(Path(folder)/"game.sqlite3")}):
            with closing(sqlite3.connect(table_service.roster_db())) as db, db:
                db.executescript("""
                    CREATE TABLE saves(id TEXT PRIMARY KEY,campaign_id TEXT,created TEXT);
                    INSERT INTO saves VALUES('old','lost_mine','2025');
                    CREATE TABLE heroes(id TEXT PRIMARY KEY,card TEXT NOT NULL);
                """)
            self.assertIsNone(table_service.lobby()["saves"][0]["title"])
            table_service.initialize()
            table_service.initialize()
            for raw, expected in [("  中文桌  ","中文桌"), ("甲"*81,"甲"*80), ("  ",None), (3,None)]:
                table=table_service.create("lost_mine",raw)
                self.assertEqual(table["title"],expected)
                saved=next(row for row in table_service.lobby()["saves"] if row["id"]==table["id"])
                self.assertEqual(saved["title"],expected)

    def test_campaign_ammunition_and_default_hooks(self):
        sentinel={"adventure_site":"cragmaw-overpass","inventory":{"标枪":1}}
        attack={"weapon":"标枪","thrown":True}
        for campaign in ("custom","shattered_obelisk"):
            generic=hooks.for_campaign({"campaign_id":campaign})
            generic.consume_thrown_weapon(sentinel,attack)
            self.assertFalse(generic.initialize_site_combat({}))
            self.assertFalse(generic.encounter_ops)
        self.assertEqual(sentinel["inventory"]["标枪"],1)
        mine=hooks.for_campaign({})
        mine.consume_thrown_weapon(sentinel,attack)
        with self.assertRaises(ValueError):
            mine.consume_thrown_weapon(sentinel,attack)

    def test_player_projection_filters_location_and_private_fields(self):
        empty=projection.travel_and_custody({},"村口")
        self.assertEqual(empty,dict(vehicles=[],entourage=[],escrow=[],pending_transfers=[]))
        transfer={"location":"村口","expires":11,"item":"绳索","witness":"后台"}
        state={"minutes":10,"vehicles":[{"name":"货车","status":"following"},{"status":"released"}],
               "entourage":[{"status":"waiting","location":"村口","name":"向导","notes":"后台"}],
               "escrow":[{"item":"盾牌","holder":"商人","reason":"后台"}],
               "pending_transfers":[transfer,{**transfer,"expires":9},{**transfer,"location":"山道"}]}
        data=projection.travel_and_custody(state,"村口")
        self.assertEqual(data["pending_transfers"],[{"item":"绳索"}])
        self.assertEqual(data["vehicles"],[{"name":"货车","status":"following"}])
        self.assertNotIn("notes",data["entourage"][0])
        self.assertEqual(data["escrow"],[{"item":"盾牌","holder":"商人"}])

    def test_setup_only_ignores_unmatched_summary_of_involved_monster(self):
        goblin=library.monster("地精")
        ref=library.statblock_id(goblin["source"])
        ops=[{"op":"spawn","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}]
        setup=action_plans.combat_statblock_refs(ops,{})
        self.assertEqual(setup,{ref})
        self.assertEqual(action_plans.combat_statblock_refs(ops[1:],{"enemies":{"g":goblin}}),setup)
        self.assertFalse(action_plans.combat_statblock_refs([*ops,{"op":"cast"}],{}))
        hit=library.read(ref)
        quote={"id":ref,"quote":"**先攻** +1 (11)"}
        self.assertEqual(handbook.proof([quote],[hit],optional_statblocks=setup),[])
        chunk=ref+":1"
        self.assertEqual(handbook.proof([{**quote,"id":chunk}],[{**hit,"id":chunk}],optional_statblocks=setup),[])
        with self.assertRaises(ValueError):
            handbook.proof([{**quote,"quote":"**特性** 虚构怪物能力"}],[hit],optional_statblocks=setup)
        for protected in ("phb:r1","tce:L123","monster:L1"):
            with self.subTest(protected=protected),self.assertRaises(ValueError):
                handbook.proof([{**quote,"id":protected}],[{**hit,"id":protected}],optional_statblocks=setup)
