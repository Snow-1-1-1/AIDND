"""Local save directory and global character roster. Save and roster writes share one transaction."""
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
import copy
import json
import os
import sqlite3
import threading
import uuid

import adventure_registry as registry

current=ContextVar("adventure_table",default=None)
_pools={}
_lock=threading.Lock()


def legacy():
    return Path(os.environ.get("AIDM_SAVE",Path(__file__).parent/".aidm"/"campaign.sqlite3")).resolve()


def roster_db():
    return legacy().parent/"roster.sqlite3"


def attach(db):
    db.execute("ATTACH DATABASE ? AS roster",(str(roster_db()),))


def sync(db,card,world,table):
    if not card:return
    db.execute("INSERT INTO roster.heroes VALUES(?,?) ON CONFLICT(id) DO UPDATE SET card=excluded.card",
               (card["id"],json.dumps(card,ensure_ascii=False)))
    db.execute("INSERT OR REPLACE INTO roster.visits VALUES(?,?,?,?)",
               (card["id"],table["id"],table["campaign_id"],world["location"]))


def initialize():
    import campaign
    campaign.init()
    with closing(sqlite3.connect(roster_db())) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS saves(id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS heroes(id TEXT PRIMARY KEY,card TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS visits(hero TEXT,save TEXT,book TEXT,place TEXT,PRIMARY KEY(hero,save));""")
    with campaign.connection() as db:
        attach(db)
        row=db.execute("INSERT OR IGNORE INTO roster.saves(id,campaign_id) VALUES('legacy',?)",(registry.LOST,))
        if row.rowcount:
            state,world=campaign.game(db)
            sync(db,state["party"].get("hero"),world,{"id":"legacy","campaign_id":registry.LOST})


def lobby():
    import library
    from library_trade import balance
    books=registry.registry(library.BOOKS)
    with closing(sqlite3.connect(roster_db())) as db:
        saves=[dict(id=i,campaign_id=k,created=t) for i,k,t in db.execute("SELECT * FROM saves ORDER BY created DESC,rowid DESC")]
        heroes=[]
        for i,card in db.execute("SELECT id,card FROM heroes ORDER BY rowid DESC"):
            h=json.loads(card)
            visits=[{"campaign_id":k,"place":p} for k,p in db.execute("SELECT DISTINCT book,place FROM visits WHERE hero=?",(i,))]
            heroes.append({**{k:h.get(k) for k in ("id","name","race","class","level","hp","max_hp","ac")},"copper":balance(h["inventory"]),"visits":visits})
    return {"books":[{k:v for k,v in b.items() if k not in ("path","anchor","place")} for b in books.values()],"saves":saves,"heroes":heroes}


def lookup(save):
    with closing(sqlite3.connect(roster_db())) as db:
        row=db.execute("SELECT campaign_id FROM saves WHERE id=?",(save,)).fetchone()
    if not row:raise ValueError("存档不存在")
    return {"id":save,"campaign_id":row[0]}


def path(table):
    return legacy() if table["id"]=="legacy" else legacy().parent/"tables"/(uuid.UUID(table["id"]).hex+".sqlite3")


@contextmanager
def scope(table):
    token=current.set(table)
    try:yield
    finally:current.reset(token)


def create(book):
    import library,campaign
    if book not in registry.registry(library.BOOKS):raise ValueError("战役不存在")
    table={"campaign_id":book,"id":uuid.uuid4().hex}
    with scope(table):
        campaign.init()
        with campaign.connection() as db:
            attach(db)
            s,w=campaign.game(db);w["campaign_id"]=book
            s["campaign_id"]=book
            db.execute("UPDATE game SET state=?,world=? WHERE id=1",(campaign.dump(s),campaign.dump(w)))
            db.execute("INSERT INTO roster.saves(id,campaign_id) VALUES(?,?)",(table["id"],book))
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
    import rules
    h={k:copy.deepcopy(v) for k,v in card.items() if k in PERMANENT}
    h.update(hp=h["max_hp"],status="alive",conditions=[],effects=[],concentration=None,temp_hp=0,
             death_success=0,death_fail=0,slots=list(h.get("slot_max",[])),last_long_rest=-1440)
    for pool in [*h.get("resources",{}).values(),*h.get("hit_pool",{}).values(),h.get("pact",{})]:
        if isinstance(pool,dict) and "max" in pool:pool["remaining"]=pool["max"]
    h["hit_dice"]=sum(pool["remaining"] for pool in h.get("hit_pool",{}).values())
    for info in h.get("attunement_details",{}).values():info.pop("away",None)
    for charge in h.get("item_charges",{}).values():charge.pop("day",None)
    rules.recalc_ac(h)
    return h


def seat(table,hero):
    import campaign
    with campaign.connection() as db:
        attach(db);db.execute("BEGIN IMMEDIATE")
        state,world=campaign.game(db)
        if state["party"].get("hero") or db.execute("SELECT 1 FROM turns WHERE stage!='done'").fetchone():raise ValueError("请在尚未建卡且无待结算回合的新局选择角色")
        row=db.execute("SELECT card FROM roster.heroes WHERE id=?",(hero,)).fetchone()
        if not row:raise ValueError("角色不存在")
        state["party"]["hero"]=import_card(json.loads(row[0]))
        db.execute("UPDATE game SET state=?",(campaign.dump(state),))
        sync(db,state["party"]["hero"],world,table)
    return campaign.run(uuid.uuid4().hex,"我准备好了，按战役书的开场开始冒险。")


def _worker(book):
    import library
    library.bind_adventure(book)


def _execute(table,operation,args):
    import app,campaign
    with scope(table):
        if operation=="seat":return seat(table,*args)
        if operation=="turn":return campaign.run(*args)
        if operation=="snapshot":return campaign.snapshot()
        if operation=="cancel":
            campaign.cancel(*args);return campaign.snapshot()
        if operation=="reference":return app.get_reference(*args)
        if operation=="references":return app.find_references(*args)
        if operation=="catalog":return app.get_catalog()
        raise ValueError("未知存档操作")


def call(save,operation,*args):
    table=lookup(save);book=table["campaign_id"]
    with _lock:
        if book not in _pools:_pools[book]=ProcessPoolExecutor(1,initializer=_worker,initargs=(book,))
        pool=_pools[book]
    return pool.submit(_execute,table,operation,args).result()


def shutdown():
    for pool in _pools.values():pool.shutdown()
    _pools.clear()
