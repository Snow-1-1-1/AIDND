"""Verify the planner respected choices recorded before it saw a previous failed plan."""


def validate(operations, constraints):
    if not isinstance(constraints, list):
        return
    for choice in constraints:
        if not isinstance(choice, dict):
            continue
        selector = choice.get("match")
        if not isinstance(selector, dict) or not selector.get("op"):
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
