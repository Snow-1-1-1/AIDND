"""Explicit state machine for non-trade physical transfers and escrowed items."""
from uuid import uuid4

from books.library import AMMO_ALIASES
from engine import characters, checks, rules_build, rules_minor_magic

SCHEMA = (
    "custody 管理非买卖的实物交接、借贷款项与抵押托管："
    "mode:settle(transfer_id) 按 pending_transfers 编号原子入账或扣账（escrow:true 时同时记入 escrow）；"
    "mode:escrow(actor,holder,item,quantity,condition?,reason) 直接将背包中确有的物品/钱币押给对方托管（原子扣背包并记入 escrow）；"
    "mode:return_escrow(escrow_id,reason?) 从 escrow 赎回或取回物品（原子退回背包并销账）；"
    "mode:cancel(transfer_id) 取消或放弃一笔 pending_transfers。"
)


def _adjust_inventory(state, key, raw_name, change, reason):
    card = checks.actor(state, key)
    name = AMMO_ALIASES.get(checks.string(raw_name, "物品", 80), checks.string(raw_name, "物品", 80))
    qty = card["inventory"].get(name, 0) + change
    checks.require(qty >= 0 and change != 0, f"物品「{name}」不足或数量无变化")
    card["inventory"][name] = qty
    card.setdefault("inventory_history", []).append({"item": name, "quantity": change, "source": reason})
    if change < 0 and qty == 1 and all(card.get("hands", {}).get(slot) == name for slot in ("main", "off")):
        rules_build.equip_hands(card, {"off": ""})
    if not qty:
        rules_minor_magic.consumed(state, key, name, reason)
        card.get("worn_magic", {}).pop(name, None)
        for slot, held in card.get("hands", {}).items():
            if held == name:
                card["hands"][slot] = ""
        if name == card.get("armor"):
            card["armor"] = ""
        if characters.enchanted(name, {"木盾", "盾牌"})[0]:
            card["shield"] = bool(characters.enchanted(card.get("hands", {}).get("off"), {"盾牌", "木盾"})[0])
        characters.recalc_ac(card)
    return card, name, qty


def active_pending(state, location="", now=None):
    """Return unsettled, unexpired pending transfers at the current location."""
    if not isinstance(state, dict):
        return []
    if now is None:
        now = state.get("minutes", 0)
    rows = []
    for entry in state.get("pending_transfers", []):
        if not isinstance(entry, dict):
            continue
        if location and entry.get("location") != location:
            continue
        if entry.get("expires", 0) < now:
            continue
        rows.append(entry)
    return rows


def active_escrow(state, actor_key=None):
    """Return items currently pledged or held in safekeeping outside inventory."""
    if not isinstance(state, dict):
        return []
    entries = [e for e in state.get("escrow", []) if isinstance(e, dict)]
    if actor_key and actor_key in state.get("party", {}):
        aid = state["party"][actor_key].get("id")
        return [e for e in entries if e.get("actor_id") == aid]
    return entries


def record_pending(state, draft, ctx):
    """Freeze a narrated pending handover/loan/pledge offer into explicit engine state."""
    location = draft.get("location") or ctx.get("当前地点", "")
    now = max(ctx.get("累计游戏分钟", 0) + (draft.get("minutes", 0) if isinstance(draft.get("minutes", 0), (int, float)) else 0),
              state.get("minutes", 0))
    live = [row for row in state.get("pending_transfers", [])
            if isinstance(row, dict) and row.get("location") == location and row.get("expires", 0) >= now]
    proposed = draft.get("transfers", [])
    if proposed is None:
        proposed = []
    if not isinstance(proposed, list) or len(proposed) > 6:
        raise ValueError("待交接清单须是至多六项的数组。")
    scene = draft.get("observations", "")
    for row in proposed:
        if not isinstance(row, dict):
            raise ValueError("每笔待交接记录须为对象。")
        actor_key = row.get("actor", "hero")
        actor = state.get("party", {}).get(actor_key)
        direction = row.get("direction")
        counterparty = row.get("counterparty")
        raw_item = row.get("item")
        qty = row.get("quantity")
        witness = row.get("witness")
        if not (actor and direction in ("receive", "give")
                and isinstance(counterparty, str) and 1 <= len(counterparty.strip()) <= 80
                and isinstance(raw_item, str) and 1 <= len(raw_item.strip()) <= 80
                and type(qty) is int and 1 <= qty <= 1000000
                and isinstance(witness, str) and len(witness.strip()) >= 4 and witness.strip() in scene):
            raise ValueError("待交接记录须含有效方向、对方、物品、正整数数量及正文逐字见证。")
        name = AMMO_ALIASES.get(raw_item.strip(), raw_item.strip())
        if direction == "give" and actor.get("inventory", {}).get(name, 0) < qty:
            raise ValueError(f"角色背包中没有足够数量的「{name}」可供交出或抵押。")
        escrow_flag = bool(row.get("escrow", False))
        condition = str(row.get("condition") or "").strip()[:200]
        reason = str(row.get("reason") or f"与{counterparty.strip()}交接{name}").strip()[:200]
        record = {
            "id": uuid4().hex[:12],
            "actor": actor_key,
            "actor_id": actor["id"],
            "direction": direction,
            "counterparty": counterparty.strip(),
            "item": name,
            "quantity": qty,
            "escrow": escrow_flag,
            "condition": condition,
            "reason": reason,
            "location": location,
            "witness": witness.strip()[:400],
            "expires": now + 120,
        }
        live = [
            old for old in live
            if (old.get("actor_id"), old.get("counterparty"), old.get("direction"), old.get("item"))
            != (record["actor_id"], record["counterparty"], record["direction"], record["item"])
        ]
        live.append(record)
    state["pending_transfers"] = live[-16:]


def consume_matching_pending(state, actor_key, item_name, change):
    """If an explicit item op settles a matching pending transfer, consume it to prevent double credit."""
    rows = state.get("pending_transfers")
    if not rows or not change:
        return
    card = state.get("party", {}).get(actor_key)
    if not card:
        return
    direction = "receive" if change > 0 else "give"
    qty = abs(change)
    loc = state.get("scene_location", "")
    for idx, entry in enumerate(rows):
        if (entry.get("actor_id") == card.get("id")
                and entry.get("direction") == direction
                and entry.get("item") == item_name
                and entry.get("quantity") == qty
                and (not loc or entry.get("location") == loc)):
            rows.pop(idx)
            return


def apply(state, op, out):
    mode = op.get("mode")
    checks.require(mode in ("settle", "escrow", "return_escrow", "cancel"),
                   "custody.mode 须为 settle、escrow、return_escrow 或 cancel。")
    loc = state.get("scene_location", "")
    now = state.get("minutes", 0)

    if mode == "settle":
        tid = checks.string(op.get("transfer_id"), "待交接编号", 40)
        pending = state.get("pending_transfers", [])
        entry = next((row for row in pending if row.get("id") == tid), None)
        checks.require(entry is not None, f"未找到待交接记录 {tid}。")
        checks.require(entry.get("expires", 0) >= now, "该笔待交接记录已过期，请重新确认。")
        if loc and entry.get("location") and entry["location"] != loc:
            raise ValueError(f"这笔待交接实物位于「{entry['location']}」，不在当前地点。")
        actor_key = op.get("actor") or entry.get("actor", "hero")
        card = checks.actor(state, actor_key)
        checks.require(card["id"] == entry.get("actor_id"), "交接对象与当前角色不符。")
        qty = entry["quantity"]
        change = qty if entry["direction"] == "receive" else -qty
        reason = checks.string(op.get("reason") or entry.get("reason") or "实物交接", "交接依据", 200)
        card, name, after = _adjust_inventory(state, actor_key, entry["item"], change, reason)
        pending.remove(entry)
        if entry["direction"] == "give" and entry.get("escrow"):
            escrow_row = {
                "id": uuid4().hex[:12],
                "actor": actor_key,
                "actor_id": card["id"],
                "holder": entry["counterparty"],
                "item": name,
                "quantity": qty,
                "location": loc or entry.get("location", ""),
                "condition": entry.get("condition", ""),
                "reason": reason,
                "at": now,
            }
            state.setdefault("escrow", []).append(escrow_row)
            out.append(f"{card['name']}将{name} ×{qty}押交{entry['counterparty']}托管（{reason}），背包余{after}。")
        elif change > 0:
            out.append(f"{card['name']}收下{entry['counterparty']}交付的{name} +{qty}（{reason}），现有{after}。")
        else:
            out.append(f"{card['name']}向{entry['counterparty']}交出{name} -{qty}（{reason}），背包余{after}。")
        return

    if mode == "escrow":
        actor_key = op.get("actor", "hero")
        holder = checks.string(op.get("holder"), "托管方", 80)
        raw_item = checks.string(op.get("item"), "托管物品", 80)
        qty = checks.integer(op.get("quantity", 1), 1, 1000000, "托管数量")
        condition = str(op.get("condition") or "").strip()[:200]
        reason = checks.string(op.get("reason") or f"押给{holder}作信物", "托管依据", 200)
        card, name, after = _adjust_inventory(state, actor_key, raw_item, -qty, reason)
        consume_matching_pending(state, actor_key, name, -qty)
        escrow_row = {
            "id": uuid4().hex[:12],
            "actor": actor_key,
            "actor_id": card["id"],
            "holder": holder,
            "item": name,
            "quantity": qty,
            "location": loc,
            "condition": condition,
            "reason": reason,
            "at": now,
        }
        state.setdefault("escrow", []).append(escrow_row)
        out.append(f"{card['name']}将{name} ×{qty}押交{holder}托管（{reason}），背包余{after}。")
        return

    if mode == "return_escrow":
        eid = checks.string(op.get("escrow_id"), "托管编号", 40)
        ledger = state.get("escrow", [])
        entry = next((row for row in ledger if row.get("id") == eid), None)
        checks.require(entry is not None, f"未找到托管记录 {eid}。")
        actor_key = op.get("actor") or entry.get("actor", "hero")
        card = checks.actor(state, actor_key)
        checks.require(card["id"] == entry.get("actor_id"), "取回对象与原托管角色不符。")
        reason = checks.string(op.get("reason") or f"从{entry['holder']}处取回托管物", "取回依据", 200)
        card, name, after = _adjust_inventory(state, actor_key, entry["item"], entry["quantity"], reason)
        ledger.remove(entry)
        out.append(f"{card['name']}从{entry['holder']}处取回托管物{name} +{entry['quantity']}（{reason}），现有{after}。")
        return

    # mode == "cancel"
    tid = checks.string(op.get("transfer_id"), "待交接编号", 40)
    pending = state.get("pending_transfers", [])
    entry = next((row for row in pending if row.get("id") == tid), None)
    checks.require(entry is not None, f"未找到待交接记录 {tid}。")
    pending.remove(entry)
    out.append(f"取消与{entry['counterparty']}的{entry['item']} ×{entry['quantity']}待交接安排。")
