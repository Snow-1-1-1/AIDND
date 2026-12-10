from storage import world as world_defaults
from engine import ability_generation
from engine import checks
from engine import initiative
from books import catalog as rules_catalog
from engine import rules_exploration_magic
from engine import rules_mending
from engine import rules_parry
from pathlib import Path
from contextlib import contextmanager
import json
from books import library
import os
import sqlite3
from books import table_store
import time


class Conflict(Exception):
    pass


def database():
    if table:=table_store.current.get():return table_store.path(table)
    return Path(os.environ.get("AIDM_SAVE", Path(__file__).parents[1] / ".aidm" / "campaign.sqlite3"))


@contextmanager
def connection():
    path = database()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",",":"))


def init():
    with connection() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS game(id INTEGER PRIMARY KEY, state TEXT, world TEXT);
            CREATE TABLE IF NOT EXISTS turns(id TEXT PRIMARY KEY, input TEXT NOT NULL, stage TEXT NOT NULL,
                checkpoint TEXT NOT NULL DEFAULT '{}', message TEXT, epoch INTEGER NOT NULL DEFAULT 0);
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON turns((1)) WHERE stage!='done';
            CREATE TABLE IF NOT EXISTS api_calls(turn_id TEXT,stage TEXT,ms INTEGER,input INTEGER,output INTEGER,cached INTEGER,ok INTEGER);
            CREATE INDEX IF NOT EXISTS calls_by_turn ON api_calls(turn_id);
        """)
        db.execute("BEGIN IMMEDIATE")
        if "started_ms" not in {col["name"] for col in db.execute("PRAGMA table_info(turns)")}:
            db.execute("ALTER TABLE turns ADD COLUMN started_ms INTEGER")
        db.execute("INSERT OR IGNORE INTO game VALUES(1,?,?)", (dump(checks.initial()), dump(world_defaults.fresh_world())))


def recover_unfinished_hero(state):
    hero = state.get("party", {}).get("hero")
    if not isinstance(hero,dict):
        state.get("party",{}).pop("hero",None)
        if isinstance(hero,str) and hero.strip():
            state.setdefault("unfinished_hero",{}).setdefault("name",hero.strip())
    else:
        scores = hero.get("abilities")
        if (any(not isinstance(hero.get(key),str) or not hero[key].strip() for key in ("id", "name", "class", "race", "background"))
                or any(type(hero.get(key)) is not int for key in ("level","hp","max_hp","ac"))
                or not 1<=hero["level"]<=20
                or not isinstance(hero.get("inventory"),dict)
                or not isinstance(scores, dict)
                or any(type(scores.get(key)) is not int for key in rules_catalog.ABILITIES)):
            draft=state.setdefault("unfinished_hero",{})
            for key,value in state["party"].pop("hero").items():
                if key in draft and (value is None or isinstance(value,str) and not value.strip()):continue
                if key=="choices" and isinstance(draft.get(key),dict):
                    if isinstance(value,dict):draft[key].update(value)
                    continue
                draft[key]=value
        else:
            return
    for key in ("trail_fall_choice","bardic_pending","precision_pending","spell_die_pending",*rules_parry.REPLY_OPTIONS):
        state.pop(key,None)
    ability_generation.recover_rolled(state)


def game(db):
    row = db.execute("SELECT state,world FROM game WHERE id=1").fetchone()
    state,world=json.loads(row["state"]),json.loads(row["world"])
    recover_unfinished_hero(state)
    for card in state["party"].values():
        inventory=card.get("inventory",{})
        for alias,name in library.AMMO_ALIASES.items():
            if alias in inventory:inventory[name]=inventory.get(name,0)+inventory.pop(alias)
        if card.get("status")=="dead":initiative.end_attunement_on_death(card)
    rules_exploration_magic.migrate(state)
    from storage import door_history as scene_doors
    scene_doors.migrate(world)
    for role,card in state["party"].items():
        rules_mending.record_visible(state,rules_mending.witnesses(world,role,card),role)
    return state,world


def messages(db, epoch, limit=None):
    sql = "SELECT id,input,message FROM turns WHERE stage='done' AND epoch=? ORDER BY rowid"
    if limit is None:
        rows = db.execute(sql,(epoch,))
        include_opening = True
    else:
        rows = list(reversed(db.execute(sql+" DESC LIMIT ?",(epoch,limit)).fetchall()))
        include_opening = len(rows)<limit
    result = [{"role":"assistant","text":world_defaults.OPENING}] if epoch==0 and include_opening else []
    for r in rows:
        result.extend([{"role":"user","text":r["input"],"action_id":r["id"]},json.loads(r["message"])])
    return result


def saw_contest(epoch,hero,left,right):
    with connection() as db:
        return bool(db.execute("""SELECT 1 FROM turns WHERE stage='done' AND epoch=?
            AND json_extract(message,'$.witnessed_for.hero')=?
            AND EXISTS(SELECT 1 FROM json_each(message,'$.rolls') WHERE value=?)
            AND EXISTS(SELECT 1 FROM json_each(message,'$.rolls') WHERE value=?) LIMIT 1""",
            (epoch,hero,left,right)).fetchone())


def witnessed_turn(action,epoch,hero):
    with connection() as db:
        return bool(db.execute("""SELECT 1 FROM turns WHERE id=? AND epoch=? AND stage='done'
            AND json_extract(message,'$.witnessed_for.hero')=?""",(action,epoch,hero)).fetchone())


def last_observation(epoch,role,character_id):
    with connection() as db:
        row=db.execute("""SELECT message FROM turns WHERE stage='done' AND epoch=?
              AND json_extract(message,'$.witness_version')=1 AND json_extract(message,'$.observation')=1
              AND (json_extract(message,?)=? OR json_extract(message,?)=?) ORDER BY rowid DESC LIMIT 1""",
              (epoch,"$.witnessed_for."+role,character_id,"$.individual_accounts."+role+".id",character_id)).fetchone()
    return json.loads(row[0]) if row else None


def can_discard(row,state,world):
    if row["stage"] in ("new","retrieved"):
        return True
    if row["stage"] not in ("initiative","rolled"):
        return False
    ck=json.loads(row["checkpoint"])
    return ck.get("rolls")==[] and ck.get("state")==state and ck.get("world",world)==world


def pending(row,state,world):
    return {"id":row["id"],"text":row["input"],"can_discard":can_discard(row,state,world)}


def call_totals(db,action_id):
    row=db.execute("SELECT count(*),sum(input),sum(output),sum(ms),sum(cached) FROM api_calls WHERE turn_id=?",(action_id,)).fetchone()
    return dict(zip(("calls","input_tokens","output_tokens","api_ms","cached_tokens"),(n or 0 for n in row)))


def start(action_id, text):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        r = db.execute("SELECT * FROM turns WHERE id=?",(action_id,)).fetchone()
        if r:
            if r["input"]!=text:
                raise Conflict("同一行动编号已用于另一段输入。")
            return
        other=db.execute("SELECT * FROM turns WHERE stage!='done'").fetchone()
        if other:
            choice="继续或撤回" if can_discard(other,*game(db)) else "继续"
            raise Conflict(f"请先{choice}待完成的行动。")
        db.execute("INSERT INTO turns(id,input,stage,started_ms) VALUES(?,?,'new',?)",(action_id,text,time.time_ns()//1_000_000))


def cancel(action_id, *, force=False):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM turns WHERE id=?",(action_id,)).fetchone()
        if row is None or row["stage"]=="done":
            raise Conflict("待完成的行动不存在或已结束。")
        if not force and not can_discard(row,*game(db)):
            age_ms=(time.time_ns()//1_000_000)-(row["started_ms"] or 0)
            failed=db.execute("SELECT count(*) FROM api_calls WHERE turn_id=? AND ok=0",(action_id,)).fetchone()[0]
            ck=json.loads(row["checkpoint"]) if row["checkpoint"] else {}
            only_hidden=all(isinstance(r,dict) and r.get("hidden") for r in ck.get("rolls",[]))
            if not (failed>=2 and (only_hidden or age_ms>=60_000)):
                raise Conflict("行动已开始结算，请继续该回合（若已超时卡死可强制放弃）。")
        db.execute("DELETE FROM turns WHERE id=?",(action_id,))


def advance(action_id, old, new, checkpoint):
    with connection() as db:
        cur = db.execute("UPDATE turns SET stage=?,checkpoint=? WHERE id=? AND stage=?",
                         (new,dump(checkpoint),action_id,old))
        if not cur.rowcount:
            raise Conflict("行动状态已改变，请刷新。")


def turn_progress(action_id):
    """Read checkpoint data only after mechanical settlement."""
    with connection() as db:
        row = db.execute(
            "SELECT stage,input,CASE WHEN stage IN ('rolled','resolved') THEN checkpoint END AS preview "
            "FROM turns WHERE id=?", (action_id,),
        ).fetchone()
        if row is None:
            return None
        checkpoint = json.loads(row["preview"]) if row["preview"] else None
        return row["stage"], call_totals(db, action_id), checkpoint, row["input"]
