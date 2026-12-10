"""Verify the planner respected choices recorded before it saw a previous failed plan."""
from books import handbook


def _norm_value(key, value):
    if key == "spell" and isinstance(value, str):
        from engine import characters
        return handbook.resolve_spell_name(value, characters.SPELL_ALIAS)
    return value


def _describe_selector(selector):
    op = selector.get("op", "操作")
    if op == "cast" and selector.get("spell"):
        return f"施放「{_norm_value('spell', selector['spell'])}」"
    if op == "rest" and selector.get("kind"):
        return "短休" if selector["kind"] == "short" else "长休" if selector["kind"] == "long" else "休息"
    return f"{op} 操作"


def validate(operations, constraints, *, exploring=False):
    if not isinstance(constraints, list):
        return
    opening=exploring and any(op.get("op")=="start_combat" for op in operations)
    turn_actions={"cast","attack","feature","use","move","scene_object","tactic"}
    if opening and any(op.get("op") in turn_actions for op in operations):
        raise ValueError("请先单独结算先攻，轮到角色后才能执行回合内动作。")
    for choice in constraints:
        if not isinstance(choice, dict):
            continue
        selector = choice.get("match")
        if not isinstance(selector, dict) or not selector.get("op"):
            continue
        if opening and selector["op"] in turn_actions:
            continue
        norm_sel = {k: _norm_value(k, v) for k, v in selector.items()}
        matches = [op for op in operations if isinstance(op, dict) and
                   all(_norm_value(key, op.get(key, "hero" if key == "actor" else None)) == value
                       for key, value in norm_sel.items())]
        limit = choice.get("count")
        if type(limit) is int and len(matches) != limit:
            raise ValueError(f"预定的{_describe_selector(norm_sel)}需要 {limit} 次，实际为 {len(matches)} 次；多目标施法请合并到同一次施法的目标列表。")
        fields = choice.get("fields")
        if not isinstance(fields, dict):
            continue
        for op in matches:
            for key, value in fields.items():
                if _norm_value(key, op.get(key)) != _norm_value(key, value):
                    raise ValueError(f"请保留玩家指定的{key}选择（{_norm_value(key, value)}）。")
