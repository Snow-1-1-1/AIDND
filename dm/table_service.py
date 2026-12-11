"""Campaign lifecycle and spawned per-book workers."""
from storage import persistence, snapshots
from view import projection
from dm import turns
from engine import characters
import copy
import json
import os
import sqlite3
import threading
import uuid
from contextlib import closing
from concurrent.futures import ProcessPoolExecutor
from books import adventure_registry as registry, library
from books.table_store import attach, legacy, lobby, lookup, roster_db, scope, sync
from view import reference_service

READ_OPS=frozenset({"snapshot","reference","references","catalog"})
READ_WORKERS=max(1,int(os.getenv("AIDM_READ_WORKERS","2") or "2"))
WRITE_WORKERS=max(1,int(os.getenv("AIDM_WRITE_WORKERS","2") or "2"))
_pools={}
_read_pools={}
_save_locks={}
_lock=threading.Lock()

def initialize():
    persistence.init()
    with closing(sqlite3.connect(roster_db())) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS saves(id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS heroes(id TEXT PRIMARY KEY,card TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS visits(hero TEXT,save TEXT,book TEXT,place TEXT,PRIMARY KEY(hero,save));""")
        db.execute("BEGIN IMMEDIATE")
        if "title" not in {column[1] for column in db.execute("PRAGMA table_info(saves)")}:
            db.execute("ALTER TABLE saves ADD COLUMN title TEXT")
    with persistence.connection() as db:
        attach(db)
        row=db.execute("INSERT OR IGNORE INTO roster.saves(id,campaign_id) VALUES('legacy',?)",(registry.LOST,))
        if row.rowcount:
            state,world=persistence.game(db)
            sync(db,state["party"].get("hero"),world,{"id":"legacy","campaign_id":registry.LOST})


def create(book, title=None):
    if book not in registry.registry(library.BOOKS):raise ValueError("战役不存在")
    clean = title.strip()[:80] if isinstance(title, str) and title.strip() else None
    table={"campaign_id":book,"id":uuid.uuid4().hex,"title":clean}
    with scope(table):
        persistence.init()
        with persistence.connection() as db:
            attach(db)
            s,w=persistence.game(db);w["campaign_id"]=book
            s["campaign_id"]=book
            s["combat_difficulty"]="adaptive"
            db.execute("UPDATE game SET state=?,world=? WHERE id=1",(persistence.dump(s),persistence.dump(w)))
            db.execute("INSERT INTO roster.saves(id,campaign_id,title) VALUES(?,?,?)",(table["id"],book,clean))
    return table


# Transfer character-owned progression, never a world, encounter, or summon.
PERMANENT=set("""id name race class background abilities ability_generation skills saves inventory level xp hit_die hit_pool
resources armor shield subclass max_hp ac slot_max spells prepared domain_spells racial_spells features spell_naming
domain_table_corrected class_levels subclasses spellbooks choices feats gift_spells unarmored_class hands armor_training traits
background_feature size speed darkvision languages creation_languages tools resistances styles subclass_features alignment
attuned worn_magic item_charges attunement_details pact expertise skill_expertise weapon_training feature_sources
adept_elements secret_spells rituals ritual_book dragon_ancestry ancestry background_choices ability_scores
roleplay fighting_style style weapon_bonds knight_spell_origins favored_enemies favored_terrain craft_expertise feat_choices training languages_learned spell_mastery signature_spells subclass_choices proficiencies racial_choices inventory_history languages_known custom_background""".split())


def import_card(card):
    h={k:copy.deepcopy(v) for k,v in card.items() if k in PERMANENT}
    h.update(hp=h["max_hp"],status="alive",conditions=[],effects=[],concentration=None,temp_hp=0,
             death_success=0,death_fail=0,slots=list(h.get("slot_max",[])),last_long_rest=-1440)
    for pool in [*h.get("resources",{}).values(),*h.get("hit_pool",{}).values(),h.get("pact",{})]:
        if isinstance(pool,dict) and "max" in pool:pool["remaining"]=pool["max"]
    h["hit_dice"]=sum(pool["remaining"] for pool in h.get("hit_pool",{}).values())
    for info in h.get("attunement_details",{}).values():info.pop("away",None)
    for charge in h.get("item_charges",{}).values():charge.pop("day",None)
    characters.recalc_ac(h)
    return h


def seat(table,hero):
    with persistence.connection() as db:
        attach(db);db.execute("BEGIN IMMEDIATE")
        state,world=persistence.game(db)
        if state["party"].get("hero") or db.execute("SELECT 1 FROM turns WHERE stage!='done'").fetchone():raise ValueError("请在尚未建卡且无待结算回合的新局选择角色")
        row=db.execute("SELECT card FROM roster.heroes WHERE id=?",(hero,)).fetchone()
        if not row:raise ValueError("角色不存在")
        state["party"]["hero"]=import_card(json.loads(row[0]))
        db.execute("UPDATE game SET state=?",(persistence.dump(state),))
        sync(db,state["party"]["hero"],world,table)
    return turns.run(uuid.uuid4().hex,"我准备好了，按战役书的开场开始冒险。")


def settings(value):
    from engine import encounter_difficulty
    with persistence.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM turns WHERE stage!='done'").fetchone():
            raise persistence.Conflict("请先完成当前回合，再切换难度。")
        state,_=persistence.game(db)
        encounter_difficulty.set_mode(state,value)
        db.execute("UPDATE game SET state=? WHERE id=1",(persistence.dump(state),))
    return projection.snapshot()


def _worker(book):
    library.bind_adventure(book)


def _execute(table,operation,args):
    with scope(table):
        if operation=="settings":return settings(*args)
        if operation=="seat":return seat(table,*args)
        if operation=="turn":return turns.run(*args)
        if operation=="snapshot":return projection.snapshot()
        if operation=="cancel":
            persistence.cancel(args[0],force=bool(args[1]) if len(args)>1 else False);return projection.snapshot()
        if operation=="rewind":
            info=snapshots.rewind();return {**info,"snapshot":projection.snapshot()}
        if operation=="reference":return reference_service.get_reference(*args)
        if operation=="references":return reference_service.find_references(*args)
        if operation=="catalog":return reference_service.get_catalog()
        raise ValueError("未知存档操作")


def _save_lock(save_id):
    with _lock:
        lock=_save_locks.get(save_id)
        if lock is None:
            lock=threading.Lock()
            _save_locks[save_id]=lock
        return lock


def call(save,operation,*args):
    table=lookup(save);book=table["campaign_id"]
    with _lock:
        if operation in READ_OPS:
            if book not in _read_pools:_read_pools[book]=ProcessPoolExecutor(READ_WORKERS,initializer=_worker,initargs=(book,))
            pool=_read_pools[book]
        else:
            if book not in _pools:_pools[book]=ProcessPoolExecutor(WRITE_WORKERS,initializer=_worker,initargs=(book,))
            pool=_pools[book]
    if operation in READ_OPS:
        return pool.submit(_execute,table,operation,args).result()
    with _save_lock(table["id"]):
        return pool.submit(_execute,table,operation,args).result()


def shutdown():
    with _lock:
        for pool in (*_pools.values(),*_read_pools.values()):pool.shutdown()
        _pools.clear()
        _read_pools.clear()
        _save_locks.clear()
