"""Verify the planner respected choices recorded before it saw a previous failed plan."""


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
        matches = [op for op in operations if isinstance(op, dict) and
                   all(op.get(key, "hero" if key == "actor" else None) == value
                       for key, value in selector.items())]
        limit = choice.get("count")
        if type(limit) is int and len(matches) != limit:
            raise ValueError(f"{selector} 需要 {limit} 个操作，实际 {len(matches)} 个。多目标施法请合并到 cast.targets。")
        fields = choice.get("fields")
        if not isinstance(fields, dict):
            continue
        for op in matches:
            for key, value in fields.items():
                if op.get(key) != value:
                    raise ValueError(f"{op['op']}.{key} 应为 {value}，请保留玩家的选择。")
