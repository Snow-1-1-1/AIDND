"""Translate authoritative engine settlement receipts into clear, novice-friendly Chinese labels."""
import re

_PENDING_ROLL = re.compile(r"掷出(?:的)?\s*d20\s*(?:为\s*)?\[\s*\d+(?:\s*[,，、]\s*\d+)*\s*\][，,]\s*采用\s*\d+", re.I)
_INITIATIVE = re.compile(r"^(.+?)\s*先攻：\[[^\]]+\]\s*[+-]?\d+[^=]*=\s*(-?\d+)(.*)$")
_DEATH_SAVE = re.compile(
    r"^(.+?)\s*死亡豁免((?:（[^）]*）)?)\s*：d20\s*\[[^\]]+\][^=]*=\s*(-?\d+)，目标\s*(\d+)，(成功|失败)(.*)$"
)
_ATTACK_DC = re.compile(
    r"^(.+?)以(.+?)攻击(.+?)：d20\s*\[[^\]]+\][^=]*=\s*(-?\d+)，目标\s*(\d+)，(成功|失败)(.*)$"
)
_ATTACK_HIT = re.compile(
    r"^(.+?)以(.+?)攻击(.+?)：d20\s*\[[^\]]+\][^=]*=\s*(-?\d+)，(命中目标|未命中目标)(.*)$"
)
_SPELL_HIT = re.compile(
    r"^(.+?)：d20\s*\[[^\]]+\][^=]*=\s*(-?\d+)，(命中目标|未命中目标)(.*)$"
)
_CHECK_DC = re.compile(
    r"^(.+?)：d20\s*\[[^\]]+\][^=]*=\s*(-?\d+)，目标\s*(\d+)，(成功|失败)(.*)$"
)
_CHECK_OPEN = re.compile(
    r"^(.+?)：d20\s*\[[^\]]+\][^=]*=\s*(-?\d+)(.*)$"
)
_BARE_DIE = re.compile(r"^(.+?)：d(\d+)\s*\[(\d+)\](.*)$")
_DICE_EXPR = re.compile(r"^(.+?)：(\d+d\d+(?:[+-]\d+)?)\s*\[[^\]]+\][^=]*=\s*(-?\d+)(.*)$")
_CAST_PAGE = re.compile(r"^(.+?)施放(.+?)。\s*(?:PHB|DMG|XGE|TCE|FTD)\s*第\s*\d+\s*页。?$")
_JOIN_SCENE = re.compile(r"^(.+?)加入场景。?$")
_ROUND_TURN = re.compile(r"^第\s*(\d+)\s*轮，轮到(.+?)。?$")
_SOLO_TURN = re.compile(r"^轮到(.+?)。?$")
_MOVE_LINE = re.compile(r"^(.+?)(被移动|移动)(\d+(?:\.\d+)?)尺。$")
_INLINE_PAGE = re.compile(r"（(?:PHB|DMG|XGE|TCE|FTD)\s*第?\s*\d+\s*页?）")


def _clean_feet(raw):
    val = round(float(raw), 1)
    return str(int(val)) if val.is_integer() else f"{val:g}"


def _clean_hp_terms(text):
    text = re.sub(r"\s*已从伤势稳定的\s*0\s*HP\s*状态恢复。", "已从昏迷稳定状态苏醒恢复。", text)
    text = re.sub(r"当前\s*HP\s*(\d+)/(\d+)", r"当前生命 \1/\2", text)
    text = re.sub(r"剩余\s*HP\s*(\d+)", r"剩余生命 \1", text)
    text = re.sub(r"\b0\s*HP\b", "0 生命", text)
    text = _INLINE_PAGE.sub("", text)
    return text.strip()


def _clean_skill_label(label):
    return re.sub(r"（([^）]+)）$", r"·\1", label.strip())


def format_line(line):
    """Format one authoritative receipt string for players while keeping numbers transparent."""
    if not isinstance(line, str) or not line.strip():
        return line
    text = line.strip()
    if _PENDING_ROLL.search(text):
        return text

    if m := _INITIATIVE.match(text):
        actor, total, tail = m.groups()
        return _clean_hp_terms(f"{actor.strip()}（出手顺序判定）：{total}{tail}")

    if m := _DEATH_SAVE.match(text):
        actor, note, total, dc, result, tail = m.groups()
        tail = tail.replace("。死亡豁免掷出自然 20，尝试恢复 1 点生命值。", "，掷出奇迹 20，尝试恢复 1 点生命！")
        tail = tail.replace("。死亡豁免掷出自然 1，计为两次失败。", "，掷出致命 1，伤势急剧恶化！")
        tail = re.sub(r"。?累计成功\s*(\d+)\s*次，失败\s*(\d+)\s*次。", r"（成功 \1/3，恶化 \2/3）。", tail)
        tail = tail.replace("生命值仍为0", "生命仍为 0").replace("暂时无需死亡豁免", "暂时无需生死判定")
        verdict = "撑住" if result == "成功" else "恶化"
        return _clean_hp_terms(f"{actor.strip()}（生死判定{note or ''}）：投出 {total}（需 {dc}），{verdict}{tail}")

    if m := _ATTACK_DC.match(text):
        actor, weapon, target, total, dc, result, tail = m.groups()
        verdict = f"命中{target.strip()}" if result == "成功" else f"未命中{target.strip()}"
        return _clean_hp_terms(f"{actor.strip()} · {weapon.strip()}（命中判定）：投出 {total}（需 {dc}），{verdict}{tail}")

    if m := _ATTACK_HIT.match(text):
        actor, weapon, target, total, hit, tail = m.groups()
        verdict = f"命中{target.strip()}" if hit == "命中目标" else f"未命中{target.strip()}"
        return _clean_hp_terms(f"{actor.strip()} · {weapon.strip()}（命中判定）：投出 {total}，{verdict}{tail}")

    if m := _SPELL_HIT.match(text):
        label, total, hit, tail = m.groups()
        return _clean_hp_terms(f"{label.strip()}（命中判定）：投出 {total}，{hit}{tail}")

    if m := _CHECK_DC.match(text):
        label, total, dc, result, tail = m.groups()
        label = label.strip()
        if label == "维持专注":
            tagged = "维持专注（专注判定）"
        elif "豁免" in label:
            base = label.removesuffix("豁免").strip() or label
            tagged = f"{base}（抗拒判定）"
        else:
            tagged = f"{_clean_skill_label(label)}（技能判定）"
        return _clean_hp_terms(f"{tagged}：投出 {total}（需 {dc}），{result}{tail}")

    if m := _CHECK_OPEN.match(text):
        label, total, tail = m.groups()
        return _clean_hp_terms(f"{_clean_skill_label(label)}（技能判定）：投出 {total}{tail}")

    if m := _BARE_DIE.match(text):
        label, _, face, tail = m.groups()
        return _clean_hp_terms(f"{label.strip()}（判定）：投出 {face}{tail}")

    if m := _DICE_EXPR.match(text):
        label, _, total, tail = m.groups()
        label = label.strip()
        if "丢弃" in text or "属性" in label:
            return _clean_hp_terms(f"{label}：投出 {total}{tail}")
        if "生命值池" in label:
            return _clean_hp_terms(f"{label}：总计 {total}{tail}")
        if any(w in label for w in ("治疗", "疗伤", "回气", "生命骰", "恢复", "药水", "休憩曲", "振奋")):
            return _clean_hp_terms(f"{label}（恢复判定）：恢复 {total}{tail}")
        if any(w in label for w in ("激励", "神导", "祝福", "卓越", "战技")):
            return _clean_hp_terms(f"{label}（加值判定）：+{total}{tail}")
        return _clean_hp_terms(f"{label}（伤害判定）：造成 {total} 点伤害{tail}")

    if m := _CAST_PAGE.match(text):
        return _clean_hp_terms(f"{m[1].strip()} 施放了{m[2].strip()}。")

    if m := _JOIN_SCENE.match(text):
        return f"{m[1].strip()} 加入战局。"

    if m := _ROUND_TURN.match(text):
        return f"第 {m[1]} 回合 · 轮到{m[2].strip()}行动。"

    if m := _SOLO_TURN.match(text):
        return f"轮到{m[1].strip()}行动。"

    if text == "一方已无人能继续行动，先攻轮转结束。":
        return "一方已无人能继续行动，战斗交锋结束。"

    if m := _MOVE_LINE.match(text):
        return f"{m[1].strip()}{m[2]} {_clean_feet(m[3])} 尺。"

    return _clean_hp_terms(text)


def format_lines(lines):
    """Return (formatted_lines, raw_lines) preserving 1-to-1 alignment with faces_by_row."""
    raw = list(lines or [])
    return [format_line(item) for item in raw], raw


def format_message(msg):
    """Return a copy of a projected message with player-friendly rolls and preserved rolls_raw."""
    rolls = msg.get("rolls")
    if not rolls:
        return msg
    formatted, raw = format_lines(rolls)
    if formatted == raw:
        return msg
    updated = dict(msg)
    updated["rolls"] = formatted
    updated["rolls_raw"] = raw
    return updated
