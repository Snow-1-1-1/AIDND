"""PHB pp. 193-195 first-class combat maneuvers: Grapple, Shove, Release/Escape and Ready Action."""
import math

from engine import checks
from engine import scene_coordinates as geo


SCHEMA = (
    "战斗战术特技用 tactic(mode:grapple/shove/release/ready/trigger_ready)："
    "grapple(actor,target) 耗一次攻击与空手进行力量(运动)对抗，胜出令目标擒抱；"
    "shove(actor,target,effect:prone/push) 耗一次攻击对抗，胜出令目标倒地或强制推开5尺（推入火焰/陷阱自动结算）；"
    "release(actor,target?) 擒抱方自由松手或被擒方耗动作对抗挣脱；"
    "ready(actor,trigger,response) 耗动作预备动作，触发时用 trigger_ready(actor) 消耗反应结算。"
)


def _best_evasion(card):
    skills = set(card.get("skills", []))
    expertise = set(card.get("expertise", []))
    prof = checks.proficiency(card) if card.get("level") else 0
    str_score = checks.mod(card, "str") + (prof * (2 if "运动" in expertise else 1) if "运动" in skills else 0)
    dex_score = checks.mod(card, "dex") + (prof * (2 if "体操" in expertise else 1) if "体操" in skills else 0)
    return ("str", "运动") if str_score >= dex_score else ("dex", "体操")


def _opposed_roll(state, actor_key, target_key, atk_spec, def_spec, reason, out):
    a_ab, a_skill = atk_spec
    d_ab, d_skill = def_spec
    a_row = checks.resolve_check(
        state,
        {"actor": actor_key, "target": target_key, "ability": a_ab, "skill": a_skill, "reason": reason},
        out, opposed=True,
    )
    d_row = checks.resolve_check(
        state,
        {"actor": target_key, "target": actor_key, "ability": d_ab, "skill": d_skill, "reason": f"抵抗{reason}"},
        out, opposed=True,
    )
    a_total = a_row.get("total")
    d_total = d_row.get("total")
    return a_total is not None and (d_total is None or a_total > d_total)


def _require_combat_melee(state, key, target, *, reach=5):
    from engine import attacks
    from engine import rules_beasts
    from engine import rules_effects
    from engine import rules_feat_support
    combat = state["combat"]
    actor = checks.actor(state, key)
    foe = checks.actor(state, target)
    checks.require(key != target, "不能以自己为目标")
    checks.require(actor["status"] == "alive" and not rules_effects.effect_names(actor) & rules_effects.INCAPACITATED, "当前不能执行该战术动作")
    checks.require(rules_beasts.on_turn(state, key), "只能在自己的战斗回合执行该战术动作")
    checks.require(foe["status"] not in {"dead", "escaped"} and target in combat.get("positions", {}), "目标未在当前战场或已出局")
    dist = attacks.distance(state, key, target)
    checks.require(dist <= reach + 1e-7, f"{foe['name']}在 {dist:g} 尺外，超过 {reach} 尺触及范围。")
    checks.require(rules_feat_support.size(foe) <= rules_feat_support.size(actor) + 1, "目标体型最多比自身大一级。")
    return actor, foe


def _grapple(state, op, out):
    from engine import attacks
    from engine import rules_conditions as conditions
    key = op.get("actor", "hero")
    target = checks.string(op.get("target"), "擒抱目标")
    actor, foe = _require_combat_melee(state, key, target, reach=5)
    if key in state["party"]:
        hands = actor.get("hands", {})
        checks.require(not hands.get("main") or not hands.get("off"), "擒抱需要至少一只空手。")
    conditions.check_hostility(state, key, [target])
    attacks.spend_attack(state, key, op)
    def_choice = op.get("defense")
    def_spec = ("str", "运动") if def_choice == "运动" else ("dex", "体操") if def_choice == "体操" else _best_evasion(foe)
    won = _opposed_roll(state, key, target, ("str", "运动"), def_spec, f"擒抱{foe['name']}", out)
    if won:
        conditions.apply_condition(state, target, "擒抱", {"origin": key, "reach": 5}, out)
        out.append(f"{actor['name']}成功擒抱住{foe['name']}（速度降为 0）。")
    else:
        out.append(f"{foe['name']}摆脱了{actor['name']}的擒抱尝试。")


def _push_destination(state, attacker_key, target_key, feet=5):
    pos = state["combat"]["positions"]
    a = geo.to_xyz(pos[attacker_key])
    t = geo.to_xyz(pos[target_key])
    dx, dy = t[0] - a[0], t[1] - a[1]
    length = math.hypot(dx, dy)
    if length <= 1e-7:
        step_x, step_y = feet, 0
    else:
        step_x = round((dx / length) * feet)
        step_y = round((dy / length) * feet)
        if step_x == 0 and step_y == 0:
            step_x = feet if dx >= 0 else -feet
    dest = [t[0] + step_x, t[1] + step_y, t[2]]
    return dest if isinstance(pos[target_key], (list, tuple)) else dest[0]


def _shove(state, op, out):
    from engine import attacks
    from engine import rules_conditions as conditions
    key = op.get("actor", "hero")
    target = checks.string(op.get("target"), "推撞目标")
    raw_effect = op.get("effect", "push")
    effect = {"prone": "prone", "倒地": "prone", "推倒": "prone", "push": "push", "推开": "push"}.get(raw_effect)
    checks.require(effect in {"prone", "push"}, "shove.effect 须为 prone（推倒）或 push（推开 5 尺）")
    actor, foe = _require_combat_melee(state, key, target, reach=5)
    conditions.check_hostility(state, key, [target])
    attacks.spend_attack(state, key, op)
    def_choice = op.get("defense")
    def_spec = ("str", "运动") if def_choice == "运动" else ("dex", "体操") if def_choice == "体操" else _best_evasion(foe)
    label = f"推倒{foe['name']}" if effect == "prone" else f"推开{foe['name']}"
    won = _opposed_roll(state, key, target, ("str", "运动"), def_spec, label, out)
    if not won:
        out.append(f"{foe['name']}稳住身形，挡住了{actor['name']}的推撞。")
        return
    if effect == "prone":
        conditions.apply_condition(state, target, "倒地", {}, out)
        out.append(f"{actor['name']}将{foe['name']}推倒在地。")
    else:
        dest = _push_destination(state, key, target, feet=5)
        out.append(f"{actor['name']}将{foe['name']}向后推开 5 尺。")
        conditions.move(state, target, {"to": dest}, out, forced=True)


def _release(state, op, out):
    from engine import initiative
    from engine import rules_beasts
    from engine import rules_conditions as conditions
    from engine import rules_effects
    key = op.get("actor", "hero")
    actor = checks.actor(state, key)
    checks.require(actor["status"] == "alive" and not rules_effects.effect_names(actor) & rules_effects.INCAPACITATED, "当前无法执行松手或挣脱")
    checks.require(rules_beasts.on_turn(state, key), "只能在自己的战斗回合松手或挣脱")

    # Case 1: Grappler freely releasing a grappled creature
    target = op.get("target")
    if target:
        foe = checks.actor(state, target)
        holding = any(fx.get("caster_id") == key for fx in conditions.origins(foe, "擒抱"))
        if holding:
            conditions.clear(state, target, "擒抱", {"origin": key}, out)
            out.append(f"{actor['name']}主动松开了对{foe['name']}的擒抱。")
            return

    # Case 2: Grappled creature spending its action to escape
    grapplers = conditions.origins(actor, "擒抱")
    checks.require(bool(grapplers), f"{actor['name']}当前既未擒抱他人，也未被擒抱。")
    origin = target if target and any(fx.get("caster_id") == target for fx in grapplers) else grapplers[0]["caster_id"]
    holder = checks.actor(state, origin)
    initiative.spend(state, key, "action")
    choice = op.get("skill")
    esc_spec = ("str", "运动") if choice == "运动" else ("dex", "体操") if choice == "体操" else _best_evasion(actor)
    won = _opposed_roll(state, key, origin, esc_spec, ("str", "运动"), f"挣脱{holder['name']}的擒抱", out)
    if won:
        conditions.clear(state, key, "擒抱", {"origin": origin}, out)
        out.append(f"{actor['name']}成功挣脱了{holder['name']}的擒抱。")
    else:
        out.append(f"{actor['name']}未能挣脱{holder['name']}的擒抱。")


def _ready(state, op, out):
    from engine import initiative
    from engine import rules_beasts
    from engine import rules_effects
    key = op.get("actor", "hero")
    actor = checks.actor(state, key)
    checks.require(actor["status"] == "alive" and not rules_effects.effect_names(actor) & rules_effects.INCAPACITATED, "当前不能预备动作")
    checks.require(rules_beasts.on_turn(state, key), "只能在自己的战斗回合预备动作")
    trigger = checks.string(op.get("trigger"), "预备触发条件", 120)
    response = checks.string(op.get("response"), "预备响应动作", 120)
    initiative.spend(state, key, "action")
    state["combat"].setdefault("readied", {})[key] = {"trigger": trigger, "response": response}
    out.append(f"{actor['name']}预备了动作：当“{trigger}”发生时，以反应执行“{response}”。")


def _trigger_ready(state, op, out):
    from engine import initiative
    from engine import rules_effects
    key = op.get("actor", "hero")
    actor = checks.actor(state, key)
    checks.require(actor["status"] == "alive" and not rules_effects.effect_names(actor) & rules_effects.INCAPACITATED, "失能时不能触发预备动作")
    combat = state["combat"]
    entry = combat.get("readied", {}).get(key)
    checks.require(entry is not None, f"{actor['name']}当前没有正在等待触发的预备动作。")
    initiative.spend(state, key, "reaction")
    combat["readied"].pop(key, None)
    combat["ready_firing"] = {"actor": key, "round": combat["round"], "index": combat["index"]}
    out.append(f"{actor['name']}触发预备动作（{entry['trigger']} → {entry['response']}），消耗反应。")


def begin_turn(state, key):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return
    combat.get("readied", {}).pop(key, None)
    firing = combat.get("ready_firing")
    if firing and (firing.get("round") != combat.get("round") or firing.get("index") != combat.get("index")):
        combat.pop("ready_firing", None)


def is_ready_reaction(state, key):
    combat = state.get("combat") or {}
    firing = combat.get("ready_firing")
    return bool(
        combat.get("active")
        and firing
        and firing.get("actor") == key
        and firing.get("round") == combat.get("round")
        and firing.get("index") == combat.get("index")
    )


def consume_ready_reaction(state, key):
    if not is_ready_reaction(state, key):
        return False
    state["combat"].pop("ready_firing", None)
    return True


def public_readied(state, key):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return None
    entry = (combat.get("readied") or {}).get(key)
    return dict(entry) if isinstance(entry, dict) else None


def apply(state, op, out):
    checks.require(state.get("combat", {}).get("active"), "tactic 仅用于战斗中的战术动作")
    mode = op.get("mode")
    if mode == "grapple":
        return _grapple(state, op, out)
    if mode == "shove":
        return _shove(state, op, out)
    if mode == "release":
        return _release(state, op, out)
    if mode == "ready":
        return _ready(state, op, out)
    if mode == "trigger_ready":
        return _trigger_ready(state, op, out)
    checks.require(False, f"不支持的 tactic.mode：{mode}")
