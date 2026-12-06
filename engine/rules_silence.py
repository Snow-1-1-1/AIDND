"""Silence (PHB 276). Area geometry belongs to the place, never to its caster."""
from engine import checks
import math
import re
from uuid import uuid4


NAME = "沉默术"
REF = "phb:r276-0"
SCHEMA = "沉默术用cast选择固定point（已记录的战线尺数，或[x,y,z]）或已定位生物所在的点；默认施法者脚下。完全掩护须填clear_path:false。范围内无声，不能提供V成分。仅在生物或物件整体入球时免疫雷鸣。silence_walk用feet在非先攻现场实测移动；先攻用move。听觉检定用sense:hearing，生物声源用target，当前场景已定位的其他声源用point；手势、笔谈和看见动作要单独判断。精妙法术用cast.metamagic=精妙法术。"
FOOTPRINT = (2.5, 5, 5, 10, 15, 20)


def coordinates(raw):
    if type(raw) in (int, float):
        raw = [raw, 0, 0]
    checks.require(isinstance(raw, (list, tuple)) and len(raw) == 3 and
              all(type(n) in (int, float) and math.isfinite(n) and abs(n) <= 10000 for n in raw),
              "源点需要已确定的战线尺数或三个有限坐标。")
    return list(raw)


def location(s, key):
    card = rules_effects.all_units(s).get(key)
    if not card or card.get("status") == "escaped":
        return None, None
    return rules_web.place_of(s, key), rules_web.position(s, key)


def active(s):
    for row in s.get("silence_areas", []):
        owner = s.get("party", {}).get(row["owner"], {})
        if (owner.get("id") == row["owner_id"] and owner.get("concentration") == NAME
                and not owner.get("long_cast") and s["minutes"] + 1e-8 < row["until"]):
            yield row


def contains(s, place, point, extent=0):
    if point is None or not place:
        return False
    return any(row["place"] == place and math.dist(coordinates(point), row["point"]) + extent / 2 <= 20
               for row in active(s))


def sound_reaches(s, speaker, listener, *, point=None):
    """False means Silence blocks this sound. Unknown locations imply no proved block."""
    if not s.get("silence_areas"):
        return True
    receiver = location(s, listener)
    source = (receiver[0], point) if speaker is None else location(s, speaker)
    return not (contains(s, *source) or contains(s, *receiver))


def projected(s, key, card):
    place, point = location(s, key)
    if not contains(s, place, point):
        return set()
    marks = {"沉默"}
    try:
        width = FOOTPRINT[rules_feat_support.size(card)]
    except ValueError:
        return marks
    if contains(s, place, point, width):
        marks.add("沉默术·雷鸣免疫")
        if not rules_spell_hits.immunity(card, "耳聋"):
            marks.add("耳聋")
    return marks


def object_protected(s, obj):
    if obj.get("holder"):
        owner = rules_effects.all_units(s).get(obj["holder"])
        if not owner or obj.get("holder_uid", owner["id"]) != owner["id"]:
            return False
        place, point = location(s, obj["holder"])
    else:
        place = obj.get("place", obj.get("location"))
        point = obj.get("point", obj.get("position"))
    extent = obj.get("extent")
    return type(extent) in (int, float) and extent >= 0 and contains(s, place, point, extent)


def service(s):
    if "silence_areas" not in s:
        return
    rows = list(active(s))
    s["silence_areas"] = rows
    for key, card in rules_effects.all_units(s).items():
        effects = card.get("effects", [])
        effects[:] = [e for e in effects if e.get("area_source") != REF]
        if rows:
            for name in sorted(projected(s, key, card)):
                effects.append({"name":name, "source":NAME, "area_source":REF, "until":max(row["until"] for row in rows)})
    if not rows:
        del s["silence_areas"]


def center(s, op, key, *, establish=False):
    here = s.get("scene_location")
    checks.require(here and rules_web.place_of(s, key) == here, "先核实施法者所在地点。")
    checks.require(not op.get("targets") and not op.get("object") and not op.get("via_familiar"), "沉默术选择一处固定源点。")
    checks.require(op.get("clear_path", True) is True, "施法者与源点间有完全掩护。")
    if establish and not s["combat"].get("active") and key == "hero":
        s.setdefault("scene_positions", {}).setdefault(here, {}).setdefault(key, 0)
    if establish and s["combat"].get("active"):
        s.setdefault("scene_positions", {}).setdefault(here, {})
    place, origin = location(s, key)
    target = op.get("target")
    other, position = location(s, target) if target else (place, origin)
    checks.require(origin is not None and other == place and (not target or position is not None), "先核实此处施法者、目标的位置。")
    point = coordinates(op.get("point", position))
    checks.require(not target or point == coordinates(position), "目标位置与给出的源点不一致。")
    checks.require(math.dist(coordinates(origin), point) <= 120, "沉默术的源点超出120尺。")
    return point


def cast(s, op, out, key):
    point = center(s, op, key, establish=True)
    card = checks.actor(s, key)
    s.setdefault("silence_areas", []).append({"id":uuid4().hex[:12], "owner":key, "owner_id":card["id"],
        "place":s["scene_location"], "point":point, "until":card["concentration_until"], "source":REF})
    service(s)
    label = f"战线 {point[0]:g} 尺" if point[1:] == [0,0] else str(point)
    out.append(f"{label}处形成固定的20尺半径球形区域，区域内无法发声，外界的声音也传不进去。")


def walk(s, op, out):
    key = op.get("actor", "hero")
    place, p = location(s, key)
    checks.require(not s["combat"].get("active") and p is not None and place == s.get("scene_location")
              and any(row["place"] == place for row in active(s)), "需要同一地点已定位的沉默区域；战斗中按正常移动。")
    c = checks.actor(s,key)
    checks.require(c["status"] == "alive" and not rules_feat_support.active_mount(s,c), "需要能独立移动。")
    feet = checks.integer(op.get("feet"), -10000, 10000, "移动尺数")
    if rules_web.areas(s, key):
        rules_web.operate(s, {**op,"mode":"cross"}, out)
    else:
        cost = abs(feet) * (1 + int("倒地" in rules_conditions.all_names(c)))
        checks.require(cost <= rules_effects.speed(c), "本回合移动距离不足。")
        s["scene_positions"][place][key] = p + feet
        initiative.clock(s, .1)
        out.append(f"{c['name']}从 {p:g} 尺处走到 {p+feet:g} 尺处。")
    service(s)


def context(s, place):
    return [{"固定源点":row["point"], "半径尺":20, "剩余分钟":round(row["until"]-s["minutes"],2)}
            for row in active(s) if row["place"] == place]


def covered_objects(s, place):
    result=[]
    for obj in [*s.get("light_objects",{}).values(),*s.get("ground_items",[])]:
        if obj.get("holder"):
            here,_=location(s,obj["holder"])
        else:
            here=obj.get("place",obj.get("location"))
        if here==place and obj.get("quantity",1)>0 and object_protected(s,obj):
            result.append(obj.get("name") or obj.get("item"))
    return result


def bind_rule_extensions(
    *, initiative_provider, rules_conditions_provider, rules_effects_provider,
    rules_feat_support_provider, rules_spell_hits_provider, rules_web_provider,
    transactions_provider,
):
    """Install domain providers during engine initialization."""
    global initiative, rules_conditions, rules_effects, rules_feat_support, rules_spell_hits
    global rules_web, transactions
    initiative = initiative_provider
    rules_conditions = rules_conditions_provider
    rules_effects = rules_effects_provider
    rules_feat_support = rules_feat_support_provider
    rules_spell_hits = rules_spell_hits_provider
    rules_web = rules_web_provider
    transactions = transactions_provider
