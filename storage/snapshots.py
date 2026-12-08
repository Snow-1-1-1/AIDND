"""Atomic per-turn pre-state snapshots for safe tabletop rewind (undo last turn)."""
import json
import time

from books import table_store
from storage import persistence


MAX_SNAPSHOTS = 25


def ensure_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS turn_snapshots(
            turn_id TEXT PRIMARY KEY,
            epoch INTEGER NOT NULL,
            prev_state TEXT NOT NULL,
            prev_world TEXT NOT NULL,
            created_ms INTEGER NOT NULL
        )
    """)


def _has_table(db):
    return bool(db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='turn_snapshots'"
    ).fetchone())


def capture(db, turn_id, epoch):
    """Capture the exact pre-turn DB state inside the turn commit transaction."""
    ensure_table(db)
    row = db.execute("SELECT state, world FROM game WHERE id=1").fetchone()
    if not row:
        return
    now_ms = time.time_ns() // 1_000_000
    db.execute(
        "INSERT OR REPLACE INTO turn_snapshots(turn_id, epoch, prev_state, prev_world, created_ms) VALUES(?,?,?,?,?)",
        (turn_id, int(epoch), row["state"], row["world"], now_ms),
    )
    db.execute("""
        DELETE FROM turn_snapshots
        WHERE turn_id NOT IN (
            SELECT turn_id FROM turn_snapshots ORDER BY created_ms DESC LIMIT ?
        )
    """, (MAX_SNAPSHOTS,))


def can_rewind(db, epoch):
    """Read-only check whether the latest completed turn in this epoch can be rewound."""
    if not _has_table(db):
        return False
    if db.execute("SELECT 1 FROM turns WHERE stage!='done' LIMIT 1").fetchone():
        return False
    latest = db.execute(
        "SELECT id FROM turns WHERE stage='done' AND epoch=? ORDER BY rowid DESC LIMIT 1",
        (int(epoch),),
    ).fetchone()
    if not latest:
        return False
    return bool(db.execute(
        "SELECT 1 FROM turn_snapshots WHERE turn_id=? LIMIT 1",
        (latest["id"],),
    ).fetchone())


def rewind():
    """Atomically roll back the latest completed turn and restore its prior game/world state."""
    with persistence.connection() as db:
        table = table_store.current.get()
        if table:
            table_store.attach(db)
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM turns WHERE stage!='done' LIMIT 1").fetchone():
            raise persistence.Conflict("请先完成或取消当前回合，再执行回溯。")
        if not _has_table(db):
            raise ValueError("当前存档还没有可回溯的回合记录。")
        _, world = persistence.game(db)
        epoch = int(world.get("epoch", 0))
        latest = db.execute(
            "SELECT id, input FROM turns WHERE stage='done' AND epoch=? ORDER BY rowid DESC LIMIT 1",
            (epoch,),
        ).fetchone()
        if not latest:
            raise ValueError("当前没有可回溯的上一回合。")
        snap = db.execute(
            "SELECT prev_state, prev_world FROM turn_snapshots WHERE turn_id=?",
            (latest["id"],),
        ).fetchone()
        if not snap:
            raise ValueError("上一回合缺少回溯快照，无法安全回退。")
        db.execute(
            "UPDATE game SET state=?, world=? WHERE id=1",
            (snap["prev_state"], snap["prev_world"]),
        )
        db.execute("DELETE FROM turns WHERE id=?", (latest["id"],))
        db.execute("DELETE FROM api_calls WHERE turn_id=?", (latest["id"],))
        db.execute("DELETE FROM turn_snapshots WHERE turn_id=?", (latest["id"],))
        if table:
            prev_state = json.loads(snap["prev_state"])
            prev_world = json.loads(snap["prev_world"])
            table_store.sync(db, prev_state.get("party", {}).get("hero"), prev_world, table)
        return {"turn_id": latest["id"], "restored_input": latest["input"]}
