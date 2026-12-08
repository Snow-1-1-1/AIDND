"""Modular D&D 5e (2014) XP distribution, nonlethal defeat settlement & book-grounded milestones."""
import re

from books import library
from engine import checks

SCHEMA = (
    "award_xp：仅两种合规用法（禁止凭空造经验）："
    "1) 和平克服/劝降/智取已登记敌人：targets([敌方槽位键])、reason；按怪物手册XP结算且防重。"
    "2) 原书明确写明经验值的里程碑：amount(正整数)、milestone_id(唯一短键)、source(当前检索到的campaign/dmg条目id)、"
    "quote(逐字包含该数字的原文短句)、reason、per_member(可选布尔，原书写'每个角色'时为true)。"
)

_NUMBER_RE = re.compile(r"\d[\d,]*")
_MAX_MILESTONE_XP = 50000


def _normalize_xp(value):
    return int(value) if value == int(value) else round(value, 2)


def active_party_roles(state, preferred=None):
    party = state.get("party", {})
    if preferred:
        roles = [r for r in preferred if r in party]
        if roles:
            return roles
    live = [r for r, c in party.items() if c.get("status") != "dead" and not c.get("away")]
    return live or list(party.keys())


def threshold_notice(state, roles, out, prior_xp=None):
    """Emit a clear level-up notice when any recipient reaches or crosses the next level XP threshold."""
    thresholds = library.xp_thresholds()
    prior_xp = prior_xp or {}
    for role in roles:
        card = state.get("party", {}).get(role)
        if not card:
            continue
        lv = int(card.get("level", 1))
        if lv >= 20 or lv >= len(thresholds):
            continue
        need = thresholds[lv]
        xp = card.get("xp", 0)
        was = prior_xp.get(role, 0)
        if xp >= need and was < need:
            out.append(f"★ {card['name']}累计经验达到 {xp:g} / {need} EXP，已满足升至 {lv + 1} 级门槛！")


def grant_party_xp(state, roles, amount, out, label, *, split=True, milestone_key=None):
    """Add XP cleanly to party recipients with optional milestone deduplication and level-up notice."""
    recipients = active_party_roles(state, roles)
    if not recipients or amount <= 0:
        return 0
    if milestone_key:
        claimed = state.setdefault("xp_milestones", [])
        if milestone_key in claimed:
            return 0
        claimed.append(milestone_key)
    each = (amount / len(recipients)) if split else amount
    each = _normalize_xp(each)
    prior = {role: state["party"][role].get("xp", 0) for role in recipients}
    for role in recipients:
        card = state["party"][role]
        card["xp"] = _normalize_xp(card.get("xp", 0) + each)
    who = "参战者各得" if split and len(recipients) > 1 else ("队伍成员各得" if not split and len(recipients) > 1 else f"{state['party'][recipients[0]]['name']}获得")
    out.append(f"{label}，{who} {each:g} EXP。")
    threshold_notice(state, recipients, out, prior)
    return each


def settle_incapacitated_combatants(state, out):
    """Award monster-manual XP at combat end for hostile foes knocked unconscious (nonlethal) or left dying."""
    combat = state.get("combat", {})
    if not combat.get("active"):
        return
    actors = combat.get("actors", [])
    recipients = [r for r in actors if r in state.get("party", {})]
    if not recipients:
        return
    enemies = state.get("enemies", {})
    for sid in actors:
        enemy = enemies.get(sid)
        if not enemy or enemy.get("awarded") or enemy.get("allied_mount"):
            continue
        if enemy.get("controller") in state.get("party", {}):
            continue
        if enemy.get("status") not in ("stable", "dying"):
            continue
        xp = enemy.get("xp", 0)
        enemy["awarded"] = True
        if xp > 0:
            grant_party_xp(state, recipients, xp, out, f"制服{enemy['name']}", split=True)


def _quote_numbers(quote):
    return {int(tok.replace(",", "")) for tok in _NUMBER_RE.findall(quote or "")}


def _apply_overcome_targets(state, op, out):
    targets = op.get("targets")
    checks.require(isinstance(targets, list) and len(targets) > 0, "targets 须为非空敌方槽位列表")
    enemies = state.get("enemies", {})
    combat = state.get("combat", {})
    reason = str(op.get("reason") or "克服遭遇").strip()[:60]
    preferred = combat.get("actors") if combat.get("active") else None
    recipients = active_party_roles(state, preferred)
    checks.require(bool(recipients), "当前无有效可获得经验的队员")

    total = 0
    names = []
    chosen = []
    for sid in dict.fromkeys(targets):
        checks.require(isinstance(sid, str) and sid in enemies, f"未找到已登记敌人 {sid}")
        enemy = enemies[sid]
        checks.require(not enemy.get("allied_mount") and enemy.get("controller") not in state.get("party", {}),
                       f"{enemy['name']}属于友方单位，不能结算敌方经验")
        checks.require(not enemy.get("awarded"), f"{enemy['name']}的经验已经结算过，不可重复领取")
        checks.require(enemy.get("status") != "dead", f"{enemy['name']}已死亡并应由击杀结算")
        xp = enemy.get("xp", 0)
        checks.require(xp > 0, f"{enemy['name']}没有可分配的标准经验值")
        chosen.append(enemy)
        total += xp
        names.append(enemy["name"])

    for enemy in chosen:
        enemy["awarded"] = True
        if enemy.get("status") == "alive":
            enemy["status"] = "overcome"

    grant_party_xp(state, recipients, total, out, f"{reason}（{'、'.join(names)}）", split=True)


def _apply_milestone(state, op, out, sources):
    amount = op.get("amount")
    checks.require(isinstance(amount, (int, float)) and not isinstance(amount, bool) and amount == int(amount),
                   "里程碑经验 amount 须为正整数")
    amount = int(amount)
    checks.require(0 < amount <= _MAX_MILESTONE_XP, f"里程碑经验须在 1 至 {_MAX_MILESTONE_XP} 之间")

    source_id = checks.string(op.get("source"), "里程碑经验须提供检索到的原书条目 source")
    quote = checks.string(op.get("quote"), "里程碑经验须提供包含具体数值的原书逐字 quote")
    reason = checks.string(op.get("reason"), "里程碑经验须写明达成原因 reason")[:80]
    milestone_id = str(op.get("milestone_id") or reason).strip()[:80]

    hit = next((s for s in (sources or ()) if isinstance(s, dict) and s.get("id") == source_id), None)
    checks.require(hit is not None and hit.get("kind") in {"campaign", "dmg"},
                   "里程碑经验须引用当前检索到的模组（campaign）或城主指南（dmg）原文")
    text = hit.get("text", "")
    compact_text = "".join(text.split())
    compact_quote = "".join(quote.split())
    checks.require(len(compact_quote) >= 6 and compact_quote in compact_text,
                   "quote 须为所引用原文中的逐字连续短句")
    checks.require(amount in _quote_numbers(quote),
                   f"amount ({amount}) 须与所引用原文 quote 中写明的经验数字一致")

    key = f"{source_id}:{milestone_id}"
    checks.require(key not in state.get("xp_milestones", []), "该里程碑经验已经发放过，不可重复领取")

    per_member = bool(op.get("per_member", False))
    if per_member:
        checks.require(
            any(tok in quote for tok in ("每个角色", "每位角色", "每人", "各得", "各获", "每名角色")),
            "仅当原书明确写明'每个/每位角色'时才可使用 per_member:true"
        )
    grant_party_xp(state, None, amount, out, f"达成里程碑「{reason}」", split=not per_member, milestone_key=key)


def apply_op(state, op, out, sources=()):
    """Execute op:'award_xp' for either overcome enemies (targets) or a book-quoted milestone (amount+source+quote)."""
    if op.get("targets"):
        checks.require(not op.get("amount"), "克服敌人经验请直接传 targets，无需手填 amount")
        _apply_overcome_targets(state, op, out)
    else:
        _apply_milestone(state, op, out, sources)
