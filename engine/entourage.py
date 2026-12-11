"""First-class state machine for accompanying vehicles and non-party entourage NPCs."""
from uuid import uuid4

from engine import checks

SCHEMA = (
    "entourage 管理随行载具（货车/牛车/马车/客车/小船等）与非队友随行NPC（车夫/向导/雇工/护送对象）："
    "mode:register_vehicle(name,kind?,driver?,cargo?,owner?) 登记随行载具并置为跟随(following)；"
    "mode:park_vehicle(vehicle,location?) 将载具停放留在原地(parked，后续行程不再自动跟随)；"
    "mode:board_vehicle(vehicle,driver?) 重新驾回停放在当前地点的载具(following)；"
    "mode:release_vehicle(vehicle,reason?) 交付/归还/失去载具(released)；"
    "mode:join(name,role?,vehicle?,notes?) 登记一名非队友NPC随行(following)；"
    "mode:leave(name,status?:waiting|left,notes?) 记录随行NPC暂留原地或离队。"
)

_WAGON_GROUP = frozenset({"货车", "牛车", "四轮货车"})


def _vehicle_matches(entry, query):
    if not isinstance(entry, dict):
        return False
    q = str(query or "").strip()
    if not q:
        return True
    name = str(entry.get("name") or "").strip()
    kind = str(entry.get("kind") or "").strip()
    vid = str(entry.get("id") or "").strip()
    if q in (vid, name, kind):
        return True
    if q in _WAGON_GROUP and (name in _WAGON_GROUP or kind in _WAGON_GROUP or any(w in name for w in _WAGON_GROUP)):
        return True
    return len(q) >= 2 and (q in name or name in q)


def _find_vehicle(vehicles, query, *, statuses=None):
    allowed = set(statuses) if statuses is not None else None
    candidates = [v for v in vehicles if isinstance(v, dict) and (allowed is None or v.get("status") in allowed)]
    if not query and len(candidates) == 1:
        return candidates[0]
    for v in reversed(candidates):
        if _vehicle_matches(v, query):
            return v
    return None


def _find_member(members, query):
    q = str(query or "").strip()
    for m in reversed(members):
        if not isinstance(m, dict):
            continue
        if q in (m.get("id"), m.get("name")) or (len(q) >= 2 and q in str(m.get("name", ""))):
            return m
    return None


def active_vehicles(state, location=None):
    """Return active (following or parked-here) vehicles."""
    if not isinstance(state, dict):
        return []
    loc = str(location or "").strip()
    rows = []
    for v in state.get("vehicles", []):
        if not isinstance(v, dict):
            continue
        status = v.get("status")
        if status == "following":
            rows.append(v)
        elif status == "parked" and (not loc or v.get("location") == loc):
            rows.append(v)
    return rows


def following_vehicles(state):
    if not isinstance(state, dict):
        return []
    return [v for v in state.get("vehicles", []) if isinstance(v, dict) and v.get("status") == "following"]


def active_entourage(state, location=None):
    """Return active (following or waiting-here) non-party accompanying NPCs."""
    if not isinstance(state, dict):
        return []
    loc = str(location or "").strip()
    rows = []
    for m in state.get("entourage", []):
        if not isinstance(m, dict):
            continue
        status = m.get("status")
        if status == "following":
            rows.append(m)
        elif status == "waiting" and (not loc or m.get("location") == loc):
            rows.append(m)
    return rows


def following_entourage(state):
    if not isinstance(state, dict):
        return []
    return [m for m in state.get("entourage", []) if isinstance(m, dict) and m.get("status") == "following"]


def has_following_vehicle(state, vehicle_name="", location=""):
    """Check whether a matching vehicle is currently accompanying the party (or parked right here)."""
    if not isinstance(state, dict):
        return False
    loc = str(location or state.get("scene_location") or "").strip()
    for v in state.get("vehicles", []):
        if not isinstance(v, dict):
            continue
        if not _vehicle_matches(v, vehicle_name):
            continue
        if v.get("status") == "following":
            return True
        if v.get("status") == "parked" and loc and v.get("location") == loc:
            return True
    return False


def ensure_vehicle(state, name, *, kind=None, location="", driver="", cargo="", owner=""):
    """Idempotently register or update a following vehicle when travel uses an authorized transport."""
    clean = str(name or "").strip()[:60]
    if not clean:
        return None
    vehicles = state.setdefault("vehicles", [])
    loc = str(location or state.get("scene_location") or "").strip()
    now = int(state.get("minutes") or 0)
    existing = _find_vehicle(vehicles, clean, statuses=("following", "parked"))
    if existing:
        existing["status"] = "following"
        if loc:
            existing["location"] = loc
        if driver:
            existing["driver"] = str(driver).strip()[:60]
        if cargo:
            existing["cargo"] = str(cargo).strip()[:160]
        if owner:
            existing["owner"] = str(owner).strip()[:60]
        existing["updated_at"] = now
        return existing
    row = {
        "id": "v_" + uuid4().hex[:8],
        "name": clean,
        "kind": str(kind or clean).strip()[:30],
        "location": loc,
        "status": "following",
        "driver": str(driver or "").strip()[:60],
        "cargo": str(cargo or "").strip()[:160],
        "owner": str(owner or "").strip()[:60],
        "updated_at": now,
    }
    vehicles.append(row)
    return row


def release_matching(state, query, *, reason=""):
    """Mark matching active vehicles as released (e.g. delivered or stolen)."""
    vehicles = state.get("vehicles")
    if not isinstance(vehicles, list):
        return False
    now = int(state.get("minutes") or 0)
    changed = False
    for v in vehicles:
        if isinstance(v, dict) and v.get("status") in ("following", "parked") and _vehicle_matches(v, query):
            v["status"] = "released"
            v["updated_at"] = now
            if reason:
                v["release_reason"] = str(reason).strip()[:120]
            changed = True
    return changed


def sync_location(state, old_loc, new_loc, *, move_vehicles=True, move_entourage=True):
    """Keep all following vehicles and non-party entourage synced across location changes."""
    dest = str(new_loc or "").strip()
    if not dest or dest == str(old_loc or "").strip():
        return
    now = int(state.get("minutes") or 0)
    if move_vehicles:
        for v in state.get("vehicles", []):
            if isinstance(v, dict) and v.get("status") == "following":
                v["location"] = dest
                v["updated_at"] = now
    if move_entourage:
        for m in state.get("entourage", []):
            if isinstance(m, dict) and m.get("status") == "following":
                m["location"] = dest
                m["updated_at"] = now


def projection(state, location=None):
    """Build clean context projection for lookup_hints, Planner, and Narrator."""
    out = {}
    vehicles = active_vehicles(state, location)
    if vehicles:
        out["当前随行载具"] = [
            {k: v[k] for k in ("id", "name", "kind", "status", "location", "driver", "cargo", "owner") if v.get(k)}
            for v in vehicles
        ]
    members = active_entourage(state, location)
    if members:
        out["当前随行人员"] = [
            {k: m[k] for k in ("id", "name", "role", "status", "location", "vehicle_id", "notes") if m.get(k)}
            for m in members
        ]
    return out


def apply(state, op, out):
    mode = op.get("mode")
    checks.require(
        mode in ("register_vehicle", "park_vehicle", "board_vehicle", "release_vehicle", "join", "leave"),
        "entourage.mode 须为 register_vehicle、park_vehicle、board_vehicle、release_vehicle、join 或 leave。",
    )
    loc = str(op.get("location") or state.get("scene_location") or "").strip()
    now = int(state.get("minutes") or 0)

    if mode == "register_vehicle":
        name = checks.string(op.get("name") or op.get("vehicle") or op.get("kind"), "载具名称", 60)
        kind = str(op.get("kind") or name).strip()[:30]
        driver = str(op.get("driver") or "").strip()[:60]
        cargo = str(op.get("cargo") or "").strip()[:160]
        owner = str(op.get("owner") or "").strip()[:60]
        row = ensure_vehicle(state, name, kind=kind, location=loc, driver=driver, cargo=cargo, owner=owner)
        extra = f"（车夫/驾车：{row['driver']}）" if row.get("driver") else ""
        out.append(f"登记随行载具「{row['name']}」{extra}，当前位于{row['location'] or '当前地点'}并随队同行。")
        return row

    if mode == "park_vehicle":
        vehicles = state.get("vehicles", [])
        target = _find_vehicle(vehicles, op.get("vehicle") or op.get("name"), statuses=("following", "parked"))
        checks.require(target is not None, "未找到可停放的随行载具。")
        target["status"] = "parked"
        if loc:
            target["location"] = loc
        target["updated_at"] = now
        out.append(f"已将「{target['name']}」停放在{target['location'] or '当前地点'}，后续步行行程暂不随行。")
        return target

    if mode == "board_vehicle":
        vehicles = state.get("vehicles", [])
        target = _find_vehicle(vehicles, op.get("vehicle") or op.get("name"), statuses=("following", "parked"))
        checks.require(target is not None, "未找到可重新驾回的载具。")
        if target.get("status") == "parked" and loc and target.get("location") and target["location"] != loc:
            raise ValueError(f"「{target['name']}」目前停放在「{target['location']}」，不在当前地点。")
        target["status"] = "following"
        if loc:
            target["location"] = loc
        if op.get("driver"):
            target["driver"] = str(op["driver"]).strip()[:60]
        target["updated_at"] = now
        out.append(f"队伍重新启用「{target['name']}」，恢复随行状态。")
        return target

    if mode == "release_vehicle":
        vehicles = state.get("vehicles", [])
        target = _find_vehicle(vehicles, op.get("vehicle") or op.get("name"), statuses=("following", "parked"))
        checks.require(target is not None, "未找到可交付或销账的载具。")
        reason = str(op.get("reason") or "已交付或不再随行").strip()[:120]
        target["status"] = "released"
        target["release_reason"] = reason
        target["updated_at"] = now
        out.append(f"「{target['name']}」不再随队（{reason}）。")
        return target

    if mode == "join":
        name = checks.string(op.get("name"), "随行人物名", 60)
        role = str(op.get("role") or "随行人员").strip()[:40]
        notes = str(op.get("notes") or "").strip()[:200]
        vehicle_ref = op.get("vehicle")
        vehicle_id = ""
        if vehicle_ref:
            linked = _find_vehicle(state.get("vehicles", []), vehicle_ref, statuses=("following", "parked"))
            if linked:
                vehicle_id = linked["id"]
        members = state.setdefault("entourage", [])
        existing = _find_member(members, name)
        if existing:
            existing.update(status="following", role=role, location=loc or existing.get("location", ""),
                            updated_at=now)
            if notes:
                existing["notes"] = notes
            if vehicle_id:
                existing["vehicle_id"] = vehicle_id
            row = existing
        else:
            row = {
                "id": "e_" + uuid4().hex[:8],
                "name": name,
                "role": role,
                "location": loc,
                "status": "following",
                "vehicle_id": vehicle_id,
                "notes": notes,
                "updated_at": now,
            }
            members.append(row)
        out.append(f"非队友人物「{row['name']}」（{row['role']}）加入随行队列，当前同在{row['location'] or '当前地点'}。")
        return row

    # mode == "leave"
    name = checks.string(op.get("name"), "随行人物名", 60)
    target_status = op.get("status", "left")
    checks.require(target_status in ("waiting", "left"), "entourage.leave 的 status 须为 waiting 或 left。")
    members = state.get("entourage", [])
    existing = _find_member(members, name)
    checks.require(existing is not None, f"随行队列中未找到「{name}」。")
    existing["status"] = target_status
    if loc:
        existing["location"] = loc
    if op.get("notes"):
        existing["notes"] = str(op["notes"]).strip()[:200]
    existing["updated_at"] = now
    verb = f"暂留在{existing['location'] or '当前地点'}等候" if target_status == "waiting" else "离开随行队列"
    out.append(f"「{existing['name']}」{verb}。")
    return existing
