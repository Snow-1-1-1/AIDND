"""Local save directory and global character roster. Save and roster writes share one transaction."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
import json
import os
import sqlite3
import uuid

from books import adventure_registry as registry

current=ContextVar("adventure_table",default=None)


def legacy():
    return Path(os.environ.get("AIDM_SAVE",Path(__file__).parents[1]/".aidm"/"campaign.sqlite3")).resolve()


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


def lobby():
    from books import library
    from books.library_trade import balance
    books=registry.registry(library.BOOKS)
    with closing(sqlite3.connect(roster_db())) as db:
        db.row_factory=sqlite3.Row
        saves=[{"title":None, **dict(row)} for row in db.execute("SELECT * FROM saves ORDER BY created DESC,rowid DESC")]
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
