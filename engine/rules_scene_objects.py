"""Battlefield scene objects, location persistence, footprints, geometric cover, interaction and destruction (PHB pp. 190, 196; DMG pp. 246-247)."""
import copy
import math
import re

from books.catalog import ABILITIES
from engine import checks
from engine import scene_coordinates as geo


KINDS = ("cover", "door", "light", "hazard", "container", "mechanism", "terrain", "loot", "prop")
COVER_ALIASES = {
    "none": "none", "无": "none",
    "half": "half", "半身": "half", "半掩护": "half",
    "three_quarters": "three_quarters", "四分之三": "three_quarters", "3/4": "three_quarters",
    "total": "total", "全身": "total", "全掩护": "total",
}
COVER_RANK = {"none": 0, "half": 1, "three_quarters": 2, "total": 3}
COVER_LABELS = {"none": "无掩护", "half": "半身掩护", "three_quarters": "四分之三掩护", "total": "全身掩护"}
MATERIAL_AC = {
    "布": 11, "纸": 11, "绳": 11, "绳索": 11,
    "水晶": 13, "玻璃": 13, "冰": 13,
    "木": 15, "木头": 15, "骨": 15,
    "石": 17, "岩石": 17,
    "铁": 19, "钢": 19,
    "秘银": 21, "精金": 23,
}
DESTROYED_STATES = {"损毁", "毁坏", "烧毁", "破碎", "断裂"}
DEFAULT_SIZES = (
    (re.compile(r"码头|栈桥"), [15, 6]),
    (re.compile(r"栅栏|矮墙|石墙|船舷"), [10, 3]),
    (re.compile(r"(?:帆|渔|小|木|划|渡|驳)?[船舟艇筏](?!舷|锚|舱|板)"), [12, 6]),
    (re.compile(r"帐篷|营帐|大帐"), [10, 10]),
    (re.compile(r"货车|马车|牛车|木桥|石桥|绳桥|桥|楼梯|台阶"), [10, 5]),
    (re.compile(r"吧台|柜台|长桌|餐桌"), [10, 4]),
    (re.compile(r"大树|古树|松树|橡树|椰树|棕榈|树冠"), [9, 9]),
    (re.compile(r"礁石|巨石"), [8, 8]),
    (re.compile(r"床|榻"), [7, 5]),
    (re.compile(r"书架|书柜|货架|衣柜"), [6, 3]),
    (re.compile(r"荆棘|树丛|灌木|草丛|藤蔓|树"), [6, 6]),
    (re.compile(r"门|闸|窗"), [5, 2]),
    (re.compile(r"椅|凳"), [3, 3]),
)
NAMED_COVER_SPECS = (
    (re.compile(r"^(灌木|树丛)后的"), lambda _: {"name": "路边灌木丛", "cover": "half", "difficult": True, "size": [6, 6], "state": "茂密", "note": "灌木丛可作掩体或藏身", "y_off": 5.5}),
    (re.compile(r"^(椰树|棕榈)后的"), lambda n: {"name": f"海边{n}", "cover": "three_quarters", "size": [9, 9], "ac": 15, "hp": 30, "max_hp": 30, "state": "完好", "note": "树干提供四分之三掩护", "y_off": 6.5}),
    (re.compile(r"^(大树|古树|树)后的"), lambda _: {"name": "路边大树", "cover": "three_quarters", "size": [9, 9], "ac": 15, "hp": 30, "max_hp": 30, "state": "完好", "note": "粗壮树干提供四分之三掩护", "y_off": 6.5}),
    (re.compile(r"^(礁石|岩石|巨石)后的"), lambda n: {"name": f"现场{n}", "cover": "three_quarters", "size": [8, 8] if n == "礁石" else [6, 6], "ac": 17, "hp": 35, "max_hp": 35, "state": "完好", "y_off": 6.0}),
    (re.compile(r"^(石柱|立柱|矮墙|石墙|船舷)后的"), lambda n: {"name": f"现场{n}", "cover": "three_quarters", "size": default_size(n, "cover"), "ac": 15 if n == "船舷" else 17, "hp": 30, "max_hp": 30, "state": "完好", "y_off": 5.5}),
    (re.compile(r"^(木门|门)后的"), lambda n: {"name": f"现场{n}", "kind": "door", "cover": "total", "size": [5, 2], "ac": 15, "hp": 18, "max_hp": 18, "state": "关闭", "y_off": 5.5}),
    (re.compile(r"^(吧台|柜台|长桌|木桌|餐桌|书柜|书架)后的"), lambda n: {"name": f"现场{n}", "cover": "half", "size": default_size(n, "cover"), "ac": 15, "hp": 18, "max_hp": 18, "state": "完好", "y_off": 5.5}),
    (re.compile(r"^(木箱|货箱|酒桶)后的"), lambda n: {"name": f"现场{n}", "kind": "container", "cover": "half", "size": [5, 5], "ac": 15, "hp": 15, "max_hp": 15, "state": "完好", "y_off": 5.5}),
)

SCHEMA = (
    "战斗场景物体互动用 scene_object(mode:register/interact/attack)："
    "register 补录现场已有物体(name,coords,id?,size?:[长,宽],kind?:cover/door/light/hazard/container/mechanism/terrain/prop,"
    "cover?:none/half/three_quarters/total,state?,difficult?,ac?,hp?,hazard?:{dice,damage_type,dc,save,radius,active},note?)，不耗动作；"
    "interact(actor,object,intent,action?:free/action/bonus/haste,state?,cover?,difficult?,to?/dx/dy/dz,take_cover?,hazard?,targets?,note?) "
    "在5尺内互动（首件免费物件互动，再互动耗动作，盗贼快手用bonus），可借掩体、开关门、翻桌作掩体、推箱、踢翻火盆并结算targets豁免；"
    "attack(actor,object,weapon?,action?,thrown?,two_handed?,material?,on_destroy?) 按DMG物体AC/HP破坏物体并触发on_destroy。"
)


def canonical_cover(value, default="none"):
    if value is None:
        return default
    checks.require(isinstance(value, str) and value in COVER_ALIASES, "掩护须为 none/half/three_quarters/total")
    return COVER_ALIASES[value]


def max_cover(first, second):
    a = COVER_ALIASES.get(first, "none") if isinstance(first, str) else "none"
    b = COVER_ALIASES.get(second, "none") if isinstance(second, str) else "none"
    return a if COVER_RANK[a] >= COVER_RANK[b] else b


def default_size(name, kind="prop"):
    if kind == "loot":
        return [3, 3]
    if kind == "door":
        return [5, 2]
    text = str(name or "")
    for pattern, size in DEFAULT_SIZES:
        if pattern.search(text):
            return list(size)
    return [5, 5]


def _normalize_size(raw, name, kind):
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        checks.require(1 <= raw <= 60, "物体尺寸须在 1 至 60 尺之间")
        val = round(float(raw), 1)
        return [val, val]
    if isinstance(raw, str):
        text = raw.strip()
        pair = re.search(r"(\d+(?:\.\d+)?)\s*[×xX*]\s*(\d+(?:\.\d+)?)", text)
        if pair:
            a = min(60.0, max(1.0, float(pair[1])))
            b = min(60.0, max(1.0, float(pair[2])))
            return [round(a, 1), round(b, 1)]
        single = re.search(r"(\d+(?:\.\d+)?)\s*(?:尺|英尺|ft)", text, re.I)
        if single:
            length = min(60.0, max(1.0, float(single[1])))
            width = default_size(name, kind)[1]
            return [round(length, 1), round(float(width), 1)]
        return [round(float(v), 1) for v in default_size(name, kind)]
    checks.require(isinstance(raw, (list, tuple)) and len(raw) == 2, "size 须为 [长, 宽] 两项尺数")
    out = []
    for val in raw:
        checks.require(isinstance(val, (int, float)) and not isinstance(val, bool) and 1 <= val <= 60, "物体尺寸须在 1 至 60 尺之间")
        out.append(round(float(val), 1))
    return out


def _normalize_kind(raw_kind, name, cover):
    if raw_kind is None:
        return None
    if raw_kind in KINDS:
        return raw_kind
    if not isinstance(raw_kind, str) or not raw_kind.strip():
        return "prop"
    text = f"{raw_kind} {name}".lower()
    if re.search(r"门|闸|窗|\bdoor\b|\bgate\b", text):
        return "door"
    if re.search(r"火盆|火把|篝火|壁炉|提灯|油灯|灯|蜡烛|\blight\b|\bbrazier\b", text):
        return "light"
    if re.search(r"陷阱|火坑|毒雾|酸池|熔岩|尖刺|落石|\bhazard\b|\btrap\b", text):
        return "hazard"
    if re.search(r"宝箱|战利品|财宝|遗物|\bloot\b", text):
        return "loot"
    if re.search(r"箱|柜|桶|袋|筐|盒|\bcontainer\b|\bchest\b|\bbarrel\b", text):
        return "container"
    if re.search(r"机关|拉杆|踏板|开关|锁|齿轮|\bmechanism\b|\blever\b", text):
        return "mechanism"
    if re.search(r"泥潭|浅沟|斜坡|水流|溪|河|池|坑|草地|林地|雪地|地面|\bterrain\b", text):
        return "terrain"
    if cover not in (None, "none", "无") or re.search(r"横木|木|树|灌木|车|石|岩|墙|柱|桌|椅|吧台|柜台|栏|栅|船|帐|掩体|\bcover\b", text):
        return "cover"
    return "prop"


def _extract_coords(raw, name):
    for key in ("coords", "position", "pos", "point"):
        if raw.get(key) is not None:
            try:
                return geo.to_xyz(raw[key])
            except ValueError as err:
                raise ValueError(f"地标「{name}」的 {key} 坐标无效，请使用 [x,y,z] 数字数组（单位尺）。") from err
    if "x" in raw and raw.get("x") is not None:
        try:
            return geo.to_xyz([raw.get("x"), raw.get("y", 0), raw.get("z", 0)])
        except ValueError as err:
            raise ValueError(f"地标「{name}」的 x/y/z 坐标无效，请使用 coords:[x,y,z] 数字数组。") from err
    raise ValueError(f"地标「{name}」缺少 coords 坐标，请填 coords:[x,y,z]（如 [20,-5,0]）。")


def _normalize_hazard(raw):
    if raw is None:
        return None
    checks.require(isinstance(raw, dict), "hazard 须为对象")
    dice = str(raw.get("dice", "")).strip()
    checks.require(bool(re.fullmatch(r"\d+(?:d\d+(?:[+-]\d+)?)?", dice)), "hazard.dice 格式无效")
    save = raw.get("save", "dex")
    checks.require(save in ABILITIES, "hazard.save 须为六维属性缩写")
    dc = checks.integer(raw.get("dc", 12), 1, 30, "hazard.dc")
    radius = checks.integer(raw.get("radius", 5), 0, 60, "hazard.radius")
    dtype = str(raw.get("damage_type", "")).strip()[:20]
    note = str(raw.get("note", "")).strip()[:120]
    out = {"dice": dice, "damage_type": dtype, "dc": dc, "save": save, "radius": radius, "active": bool(raw.get("active", True))}
    if note:
        out["note"] = note
    return out


def _next_id(used):
    index = 1
    while f"obj-{index}" in used:
        index += 1
    return f"obj-{index}"


def normalize_landmark(raw, used_ids=None, *, allow_hidden=False):
    checks.require(isinstance(raw, dict), "公开地标需要名称和坐标")
    raw_name = raw.get("name")
    if not (isinstance(raw_name, str) and raw_name.strip()):
        fallback_kind = raw.get("kind")
        if isinstance(fallback_kind, str) and fallback_kind.strip() and fallback_kind.strip() not in KINDS:
            raw_name = fallback_kind.strip()
        else:
            raise ValueError("公开地标需要名称和坐标（每项须含 name 与 coords:[x,y,z]）。")
    if not allow_hidden:
        checks.require(not raw.get("hidden"), "公开地标需要名称和坐标")
    used = used_ids if used_ids is not None else set()
    oid = raw.get("id")
    if oid is not None:
        oid = checks.string(oid, "物体编号", 40)
    else:
        oid = _next_id(used)
    used.add(oid)
    name = raw_name.strip()[:80]
    cover_raw = raw.get("cover")
    kind = _normalize_kind(raw.get("kind"), name, cover_raw)
    entry = {"id": oid, "name": name, "coords": _extract_coords(raw, name)}
    if raw.get("hidden"):
        entry["hidden"] = True
    if kind is not None:
        entry["kind"] = kind
    size = _normalize_size(raw.get("size"), name, kind or "prop")
    if size is not None:
        entry["size"] = size
    if cover_raw is not None:
        entry["cover"] = canonical_cover(cover_raw)
    state_text = raw.get("state")
    if state_text is not None:
        entry["state"] = str(state_text).strip()[:40]
    if "difficult" in raw:
        entry["difficult"] = bool(raw["difficult"])
    if raw.get("ac") is not None:
        entry["ac"] = checks.integer(raw["ac"], 1, 30, "物体 AC")
    elif raw.get("material") in MATERIAL_AC:
        entry["ac"] = MATERIAL_AC[raw["material"]]
    if raw.get("hp") is not None:
        hp = checks.integer(raw["hp"], 0, 10000, "物体生命值")
        max_hp = checks.integer(raw.get("max_hp", max(1, hp)), max(1, hp), 10000, "物体生命上限")
        entry["hp"] = hp
        entry["max_hp"] = max_hp
    if raw.get("hazard") is not None:
        entry["hazard"] = _normalize_hazard(raw["hazard"])
    if raw.get("note") is not None:
        entry["note"] = str(raw["note"]).strip()[:160]
    return entry


def normalize_landmarks(raw_list):
    checks.require(isinstance(raw_list, list) and len(raw_list) <= 64, "地标须为列表（最多64处）")
    used = set()
    return [normalize_landmark(item, used, allow_hidden=False) for item in raw_list]


def _view_item(raw, index):
    coords = geo.to_xyz(raw.get("coords"))
    oid = raw.get("id") or f"obj-{index + 1}"
    cover = COVER_ALIASES.get(raw.get("cover"), "none") if raw.get("cover") else "none"
    kind = raw.get("kind") if raw.get("kind") in KINDS else "prop"
    size = raw.get("size") if (isinstance(raw.get("size"), (list, tuple)) and len(raw["size"]) == 2) else default_size(raw["name"], kind)
    return {
        "id": oid,
        "name": raw["name"],
        "coords": coords,
        "kind": kind,
        "size": [round(float(size[0]), 1), round(float(size[1]), 1)],
        "cover": cover,
        "state": raw.get("state", ""),
        "difficult": bool(raw.get("difficult", False)),
        "ac": raw.get("ac"),
        "hp": raw.get("hp"),
        "max_hp": raw.get("max_hp"),
        "hazard": raw.get("hazard"),
        "note": raw.get("note", ""),
        "hidden": bool(raw.get("hidden", False)),
        "auto": bool(raw.get("auto", False)),
        "ephemeral": bool(raw.get("ephemeral", False)),
    }


def _auto_wagon(state, existing_names, existing_ids):
    if "auto-wagon" in existing_ids or any("车" in n for n in existing_names):
        return None
    here = state.get("scene_location", "")
    sites = state.get("adventure_sites") or {}
    cons = sites.get("barthen-consignment") if isinstance(sites, dict) else None
    road = state.get("road_journey") if isinstance(state.get("road_journey"), dict) else {}
    has_wagon = False
    if isinstance(cons, dict) and cons.get("custody") == "escorting" and cons.get("cargo") != "absent":
        if cons.get("location") == here or (road.get("wagon") and any(t in here for t in ("货车", "牛车", "弯道", "大路", "商路", "小径", "营地"))):
            has_wagon = True
    elif road.get("wagon") and any(t in here for t in ("货车", "牛车", "弯道")):
        has_wagon = True
    if not has_wagon:
        return None
    pos = (state.get("combat") or {}).get("positions", {})
    # Anchor parked wagon to the combat's starting origin so it never slides with hero during movement.
    anchor = (state.get("combat") or {}).get("wagon_origin")
    if anchor is None:
        hx, hy, hz = (0.0, 0.0, 0.0) if "hero" in pos and not (state.get("combat") or {}).get("landmarks") else geo.to_xyz(pos.get("hero", 0))
    else:
        hx, hy, hz = geo.to_xyz(anchor)
    vehicle = (cons or {}).get("vehicle", "两头牛拉的四轮货车")
    cargo = (cons or {}).get("consignment", "补给物资")
    return {
        "id": "auto-wagon",
        "name": "刚铎的货车",
        "coords": [round(hx - 7.5, 1), round(hy, 1), round(hz, 1)],
        "kind": "cover",
        "size": [10, 5],
        "cover": "three_quarters",
        "state": "完好",
        "ac": 15,
        "hp": 27,
        "max_hp": 27,
        "note": f"{vehicle}，载有{cargo}",
        "auto": True,
    }


def _auto_adventure_terrain(state, existing_names, existing_ids):
    rows = []
    combat = state.get("combat") or {}
    lookout = combat.get("lookout")
    if lookout and "auto-lookout-brush" not in existing_ids and not any(re.search(r"荆棘|灌木", n) for n in existing_names):
        near = lookout.get("near", 15) if isinstance(lookout, dict) else 15
        far = lookout.get("far", 25) if isinstance(lookout, dict) else 25
        rows.append({
            "id": "auto-lookout-brush",
            "name": "荆棘灌木丛",
            "coords": [round((near + far) / 2, 1), 0.0, 0.0],
            "kind": "cover",
            "size": [max(5, far - near), 10],
            "cover": "half",
            "difficult": True,
            "state": "茂密",
            "note": "洞口溪岸荆棘丛，提供掩护且为困难地形",
            "auto": True,
        })
    here = state.get("scene_location", "")
    if here == "克拉摩窝点 · 东侧小室" and "auto-kennel-pillar" not in existing_ids and not any("石笋" in n for n in existing_names):
        rows.append({
            "id": "auto-kennel-pillar",
            "name": "石笋与铁杆",
            "coords": [10.0, 5.0, 0.0],
            "kind": "mechanism",
            "size": [5, 5],
            "cover": "half",
            "state": "拴着铁链",
            "ac": 17,
            "hp": 25,
            "max_hp": 25,
            "note": "拴狼铁链锚固在石笋根部的铁杆上",
            "auto": True,
        })
    return rows


def _auto_ground_loot(state, existing_ids):
    here = state.get("scene_location", "")
    rows = []
    for idx, item in enumerate(state.get("ground_items", [])):
        if not isinstance(item, dict) or item.get("location") != here or item.get("quantity", 0) <= 0:
            continue
        if any(item.get(k) for k in ("hidden", "concealed", "covered")) or item.get("position") is None:
            continue
        oid = f"ground-{idx + 1}"
        if oid in existing_ids:
            continue
        qty = item["quantity"]
        rows.append({
            "id": oid,
            "name": str(item["item"])[:80],
            "coords": geo.to_xyz(item["position"]),
            "kind": "loot",
            "size": [3, 3],
            "cover": "none",
            "state": f"地面散落 ×{qty}" if qty > 1 else "地面散落",
            "note": "靠近 5 尺内可拾取",
            "auto": True,
            "ephemeral": True,
        })
    return rows


def _auto_named_enemy_cover(state, explicit_landmarks):
    """For legacy combats started with zero explicit landmarks, surface cover explicitly named in visible enemies' titles."""
    if explicit_landmarks:
        return []
    combat = state.get("combat") or {}
    positions = combat.get("positions", {})
    if "hero" not in positions:
        return []
    from engine import rules_conditions
    from engine import rules_hiding
    rows = []
    side = 1
    for key in combat.get("order", []):
        if key not in state.get("enemies", {}) or key not in positions:
            continue
        enemy = state["enemies"][key]
        if enemy.get("status") in {"dead", "escaped"} or enemy.get("allied_mount"):
            continue
        ep = geo.to_xyz(positions[key])
        dist = geo.distance(positions["hero"], ep)
        if rules_hiding.hidden_from(state, key, "hero") or not rules_conditions.sees_unit(state, "hero", key, dist):
            continue
        spec = None
        ename = str(enemy.get("name", ""))
        for pattern, builder in NAMED_COVER_SPECS:
            match = pattern.match(ename)
            if match:
                spec = builder(match.group(1))
                break
        if not spec:
            continue
        y_off = spec.pop("y_off", 5.5) * side
        side *= -1
        rows.append({
            "id": f"auto-cover-{key}",
            "kind": spec.pop("kind", "cover"),
            "coords": [round(ep[0], 1), round(ep[1] + y_off, 1), round(ep[2], 1)],
            **spec,
            "auto": True,
        })
    return rows


def auto_entities(state):
    """Pure read-only discovery of confirmed physical entities (wagon, adventure terrain, ground loot, legacy named cover)."""
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return []
    explicit = [m for m in combat.get("landmarks", []) if isinstance(m, dict) and m.get("name")]
    existing_names = [m["name"] for m in explicit]
    existing_ids = {m["id"] for m in explicit if m.get("id")}
    rows = []
    if wagon := _auto_wagon(state, existing_names, existing_ids):
        rows.append(wagon)
        existing_names.append(wagon["name"])
        existing_ids.add(wagon["id"])
    for item in _auto_adventure_terrain(state, existing_names, existing_ids):
        rows.append(item)
        existing_names.append(item["name"])
        existing_ids.add(item["id"])
    for item in _auto_ground_loot(state, existing_ids):
        rows.append(item)
        existing_ids.add(item["id"])
    for item in _auto_named_enemy_cover(state, explicit):
        if item["id"] not in existing_ids:
            rows.append(item)
            existing_ids.add(item["id"])
    return rows


def objects(state, *, include_hidden=False):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return []
    rows = []
    seen_ids = set()
    for index, raw in enumerate(combat.get("landmarks", [])):
        if not isinstance(raw, dict) or not raw.get("name"):
            continue
        item = _view_item(raw, index)
        seen_ids.add(item["id"])
        if include_hidden or not item["hidden"]:
            rows.append(item)
    offset = len(rows)
    for idx, raw in enumerate(auto_entities(state)):
        if raw["id"] in seen_ids:
            continue
        item = _view_item(raw, offset + idx)
        if include_hidden or not item["hidden"]:
            rows.append(item)
    return rows


def hydrate_combat(state):
    """Merge persisted location objects and confirmed campaign entities into active combat.landmarks."""
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return
    here = state.get("scene_location", "")
    persisted = copy.deepcopy((state.get("scene_objects") or {}).get(here, []))
    marks = combat.setdefault("landmarks", [])
    seen_ids = {m.get("id") for m in marks if isinstance(m, dict) and m.get("id")}
    seen_names = {m.get("name") for m in marks if isinstance(m, dict) and m.get("name")}
    for item in persisted:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        if item.get("id") in seen_ids or item.get("name") in seen_names:
            continue
        marks.append(item)
        if item.get("id"):
            seen_ids.add(item["id"])
        seen_names.add(item["name"])
    for item in auto_entities(state):
        if item.get("ephemeral"):
            continue
        if item["id"] in seen_ids or item["name"] in seen_names:
            continue
        clean = {k: v for k, v in item.items() if k not in {"auto", "ephemeral"}}
        marks.append(clean)
        seen_ids.add(clean["id"])
        seen_names.add(clean["name"])
    if not marks:
        combat.pop("landmarks", None)


def persist_combat(state):
    """Save non-ephemeral battlefield objects back to state['scene_objects'][location] when combat ends."""
    here = state.get("scene_location", "")
    combat = state.get("combat") or {}
    marks = [
        copy.deepcopy({k: v for k, v in m.items() if k not in {"auto", "ephemeral"}})
        for m in combat.get("landmarks", [])
        if isinstance(m, dict) and m.get("name") and not m.get("ephemeral") and m.get("kind") != "loot"
    ]
    if here and marks:
        state.setdefault("scene_objects", {})[here] = marks


def _is_destroyed(obj):
    if obj.get("state") in DESTROYED_STATES:
        return True
    return obj.get("hp") is not None and obj["hp"] <= 0


def _half_extents(obj):
    size = obj.get("size")
    if not (isinstance(size, (list, tuple)) and len(size) == 2):
        size = default_size(obj.get("name", ""), obj.get("kind", "prop"))
    return max(2.5, float(size[0]) / 2.0), max(2.5, float(size[1]) / 2.0)


def _edge_distance(point, obj):
    """Distance from point to the object's physical 2D footprint box (plus Z delta)."""
    px, py, pz = geo.to_xyz(point)
    ox, oy, oz = geo.to_xyz(obj["coords"])
    hx, hy = _half_extents(obj)
    # Subtract standard 2.5ft single-tile center allowance so 5x5 objects match exact center distance.
    dx = max(0.0, abs(px - ox) - max(0.0, hx - 2.5))
    dy = max(0.0, abs(py - oy) - max(0.0, hy - 2.5))
    dz = pz - oz
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _ensure_mutable_ids(combat):
    marks = combat.setdefault("landmarks", [])
    used = {m["id"] for m in marks if isinstance(m, dict) and m.get("id")}
    for m in marks:
        if isinstance(m, dict) and not m.get("id"):
            m["id"] = _next_id(used)
            used.add(m["id"])
    return marks


def _find_mut(state, ref):
    checks.require(isinstance(ref, str) and ref.strip(), "请指定场景物体编号或名称")
    target = ref.strip()
    marks = _ensure_mutable_ids(state["combat"])
    for row in marks:
        if row.get("hidden"):
            continue
        if row.get("id") == target or row.get("name") == target:
            return row
    # Materialize a confirmed auto-entity into combat.landmarks on first interaction/attack!
    for item in auto_entities(state):
        if item.get("ephemeral"):
            continue
        if item["id"] == target or item["name"] == target:
            clean = {k: v for k, v in item.items() if k not in {"auto", "ephemeral"}}
            marks.append(clean)
            return clean
    checks.require(False, f"战场上找不到名为“{target}”的公开场景物体，请先登记或核对名称。")


def _segment_projection(point, start, end):
    a, b, p = geo.to_xyz(start), geo.to_xyz(end), geo.to_xyz(point)
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    seg_sq = dx * dx + dy * dy + dz * dz
    if seg_sq <= 1e-9:
        return 0.0, geo.distance(a, p)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy + (p[2] - a[2]) * dz) / seg_sq
    clamped = max(0.0, min(1.0, t))
    proj = [a[0] + clamped * dx, a[1] + clamped * dy, a[2] + clamped * dz]
    return t, geo.distance(proj, p)


def _facing_cover(defender_pos, obj, attacker_pos, cover_tier):
    d_edge = _edge_distance(defender_pos, obj)
    if d_edge > 5 + 1e-7:
        return False
    o_pos = obj["coords"]
    if geo.distance(defender_pos, o_pos) <= 1e-7:
        return cover_tier == "total" or geo.distance(attacker_pos, defender_pos) > 5 + 1e-7
    return geo.dot(geo.delta(defender_pos, o_pos), geo.delta(defender_pos, attacker_pos)) >= -1e-7


def cover_between(state, attacker, defender):
    combat = state.get("combat") or {}
    if not combat.get("active") or not attacker or not defender or attacker == defender:
        return "none"
    pos = combat.get("positions", {})
    if attacker not in pos or defender not in pos:
        return "none"
    a_pos, d_pos = geo.to_xyz(pos[attacker]), geo.to_xyz(pos[defender])
    taken = (combat.get("cover_by") or {}).get(defender)
    best = "none"
    for obj in objects(state):
        tier = obj["cover"]
        if tier == "none" or _is_destroyed(obj):
            continue
        o_pos = obj["coords"]
        if taken == obj["id"] and _facing_cover(d_pos, obj, a_pos, tier):
            best = max_cover(best, tier)
            continue
        hx, hy = _half_extents(obj)
        block_r = min(5.0, max(2.5, min(hx, hy)))
        t, perp = _segment_projection(o_pos, a_pos, d_pos)
        if 1e-6 < t < 1 - 1e-6 and perp <= block_r + 1e-7:
            a_edge = _edge_distance(a_pos, obj)
            d_edge = _edge_distance(d_pos, obj)
            if tier == "total" or a_edge > 5 + 1e-7 or d_edge <= 5 + 1e-7:
                best = max_cover(best, tier)
    return best


def clear_stale_cover(state, actor_key):
    combat = state.get("combat") or {}
    taken = combat.get("cover_by")
    if not combat.get("active") or not taken or actor_key not in taken:
        return
    pos = combat.get("positions", {}).get(actor_key)
    oid = taken[actor_key]
    obj = next((o for o in objects(state) if o["id"] == oid and not _is_destroyed(o) and o["cover"] != "none"), None)
    if obj is None or pos is None or _edge_distance(pos, obj) > 5 + 1e-7:
        taken.pop(actor_key, None)


def hiding_object(state, actor_key, ref=None):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return None
    pos = combat.get("positions", {}).get(actor_key)
    if pos is None:
        return None
    taken = (combat.get("cover_by") or {}).get(actor_key)
    candidates = []
    for obj in objects(state):
        if _is_destroyed(obj) or obj["cover"] == "none":
            continue
        if _edge_distance(pos, obj) > 5 + 1e-7:
            continue
        if ref is not None:
            if obj["id"] == ref or obj["name"] == ref:
                return obj
            continue
        if obj["cover"] in {"three_quarters", "total"} or obj["id"] == taken or obj["state"] == "翻倒":
            candidates.append(obj)
        elif obj["cover"] == "half":
            candidates.append(obj)
    if not candidates:
        return None
    candidates.sort(key=lambda o: (o["id"] != taken, -COVER_RANK[o["cover"]]))
    return candidates[0]


def hiding_object_valid(state, hider, observer, ground):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return False
    pos = combat.get("positions", {})
    if hider not in pos or observer not in pos:
        return False
    oid = ground.get("object_id")
    obj = next((o for o in objects(state) if o["id"] == oid and not _is_destroyed(o) and o["cover"] != "none"), None)
    if obj is None:
        return False
    h_pos, obs_pos = geo.to_xyz(pos[hider]), geo.to_xyz(pos[observer])
    if _edge_distance(h_pos, obj) > 5 + 1e-7:
        return False
    return _facing_cover(h_pos, obj, obs_pos, obj["cover"])


def difficult_terrain_at(state, point):
    px, py, pz = geo.to_xyz(point)
    for obj in objects(state):
        if not obj["difficult"]:
            continue
        ox, oy, oz = obj["coords"]
        hx, hy = _half_extents(obj)
        if abs(px - ox) <= hx + 1e-7 and abs(py - oy) <= hy + 1e-7 and abs(pz - oz) <= 5 + 1e-7:
            return True
    return False


def difficult_parameters(state, start, end):
    a = geo.to_xyz(start)
    dx, dy, dz = geo.delta(start, end)
    qa = dx * dx + dy * dy + dz * dz
    if qa <= 1e-9:
        return []
    cuts = []
    for obj in objects(state):
        if not obj["difficult"]:
            continue
        ox, oy, oz = obj["coords"]
        hx, hy = _half_extents(obj)
        rad = max(hx, hy)
        fx, fy, fz = a[0] - ox, a[1] - oy, a[2] - oz
        qb = 2 * (fx * dx + fy * dy + fz * dz)
        qc = fx * fx + fy * fy + fz * fz - rad * rad
        disc = qb * qb - 4 * qa * qc
        if disc <= 0:
            continue
        root = disc ** 0.5
        for t in ((-qb - root) / (2 * qa), (-qb + root) / (2 * qa)):
            if 1e-6 < t < 1 - 1e-6:
                cuts.append(t)
    return cuts


def difficult_segments(state, start, end):
    low, high = sorted((start, end))
    segments = []
    for obj in objects(state):
        if not obj["difficult"]:
            continue
        ox, oy, oz = obj["coords"]
        hx, hy = _half_extents(obj)
        if abs(oy) > hy or abs(oz) > 2.5:
            continue
        a, b = max(low, ox - hx), min(high, ox + hx)
        if b > a:
            segments.append((a, b))
    return segments


def _resolve_hazard(state, actor_key, obj, targets, out):
    from engine import damage as damage_rules
    from engine import rules_conditions as conditions
    hazard = obj.get("hazard")
    if not hazard or not hazard.get("active"):
        return
    combat = state["combat"]
    pos = combat.get("positions", {})
    o_pos = geo.to_xyz(obj["coords"])
    radius = hazard["radius"]
    seen = set()
    valid = []
    for target in targets:
        if target in seen or target not in pos:
            continue
        seen.add(target)
        unit = checks.actor(state, target)
        if unit.get("status") in {"dead", "escaped"}:
            continue
        checks.require(geo.distance(o_pos, pos[target]) <= radius + 1e-7, f"{unit['name']}不在{obj['name']}影响范围内（{radius} 尺）。")
        valid.append(target)
    if not valid:
        return
    hostile = [t for t in valid if t != actor_key]
    if hostile:
        conditions.check_hostility(state, actor_key, hostile)
    for target in valid:
        unit = checks.actor(state, target)
        save_ab = hazard["save"]
        passed, _ = checks.d20(
            state, out, f"{unit['name']}对{obj['name']}的豁免",
            checks.save_bonus(state, target, save_ab), hazard["dc"],
            actor_key=target, save_ability=save_ab,
            context={"cover_origin": actor_key, "trap": True},
        )
        raw_amount, faces = checks.roll_expr(hazard["dice"])
        amount = raw_amount // 2 if passed else raw_amount
        dtype = hazard.get("damage_type", "")
        checks.record(
            state, out,
            f"{obj['name']}{dtype}伤害：{hazard['dice']} {faces} = {raw_amount}" + (f"（豁免减半为 {amount}）" if passed else ""),
            faces, total=amount,
        )
        if amount > 0:
            damage_rules.harm(state, target, amount, out, actor_key, damage_type=dtype, trap=True)


def enter_hazards(state, actor_key, start, end, out):
    combat = state.get("combat") or {}
    if not combat.get("active") or actor_key not in combat.get("positions", {}):
        return
    marker = f"{combat['round']}-{combat['index']}"
    triggered = combat.setdefault("hazard_triggered", {})
    for obj in objects(state):
        hazard = obj.get("hazard")
        if not hazard or not hazard.get("active"):
            continue
        token = f"{marker}:{actor_key}:{obj['id']}"
        if triggered.get(token):
            continue
        start_dist = geo.distance(start, obj["coords"])
        _, perp = _segment_projection(obj["coords"], start, end)
        entered_radius = start_dist > hazard["radius"] + 1e-7 and perp <= hazard["radius"] + 1e-7
        stepped_on_core = start_dist >= 2.5 - 1e-7 and perp < 2.5 - 1e-7
        if entered_radius or stepped_on_core:
            triggered[token] = True
            _resolve_hazard(state, actor_key, obj, [actor_key], out)


def _register(state, op, out):
    combat = state["combat"]
    marks = _ensure_mutable_ids(combat)
    used = {m["id"] for m in marks}
    existing = None
    if op.get("id"):
        existing = next((m for m in marks if m.get("id") == op["id"]), None)
    if existing is None and op.get("name"):
        existing = next((m for m in marks if m.get("name") == op["name"] and not m.get("hidden")), None)
    if existing is not None:
        merged = {**existing, **{k: v for k, v in op.items() if k not in {"op", "mode", "actor"} and v is not None}}
        updated = normalize_landmark(merged, used - {existing["id"]}, allow_hidden=False)
        existing.clear()
        existing.update(updated)
        out.append(f"已更新战场物体：{existing['name']}（{existing['id']}）。")
        return
    checks.require(len(marks) < 64, "战场物体最多登记 64 处")
    payload = {k: v for k, v in op.items() if k not in {"op", "mode", "actor"} and v is not None}
    entry = normalize_landmark(payload, used, allow_hidden=False)
    marks.append(entry)
    extras = []
    if entry.get("cover", "none") != "none":
        extras.append(COVER_LABELS[entry["cover"]])
    if entry.get("state"):
        extras.append(entry["state"])
    suffix = f"（{'，'.join(extras)}）" if extras else ""
    out.append(f"已登记战场物体：{entry['name']}{suffix}。")


def _spend_interact_action(state, key, action_kind):
    from engine import initiative
    from engine import rules_mobility
    card = checks.actor(state, key)
    budget = initiative.turn_budget(state, key)
    checks.require(action_kind in {"free", "action", "bonus", "haste"}, "互动动作须为 free/action/bonus/haste")
    if action_kind == "free":
        if budget is not None:
            if budget.get("drawn"):
                initiative.spend(state, key, "action")
                return "动作"
            budget["drawn"] = True
        return "免费物件互动"
    if action_kind == "bonus":
        checks.require(rules_mobility.second_story(card), "附赠动作使用物件需要盗贼3级快手特性")
        initiative.spend(state, key, "bonus")
        return "附赠动作"
    initiative.spend(state, key, action_kind)
    return "加速额外动作" if action_kind == "haste" else "动作"


def _interact(state, op, out):
    from engine import rules_beasts
    from engine import rules_effects
    key = op.get("actor", "hero")
    card = checks.actor(state, key)
    combat = state["combat"]
    checks.require(card["status"] == "alive" and not rules_effects.effect_names(card) & rules_effects.INCAPACITATED, "失能时无法与场景物体互动")
    checks.require(rules_beasts.on_turn(state, key), "只能在自己的战斗回合与场景物体互动")
    obj = _find_mut(state, op.get("object"))
    actor_pos = combat["positions"].get(key)
    checks.require(actor_pos is not None, "角色缺少战场位置")
    dist = _edge_distance(actor_pos, obj)
    checks.require(dist <= 5 + 1e-7, f"{card['name']}距{obj['name']} {dist:g} 尺，需要靠近到 5 尺内才能直接互动。")
    intent = checks.string(op.get("intent", "与场景物体互动"), "互动说明", 120)
    spent_label = _spend_interact_action(state, key, op.get("action", "free"))

    if any(k in op for k in ("to", "dx", "dy", "dz")):
        dest = geo.to_xyz(geo.destination(obj["coords"], op))
        moved = geo.distance(obj["coords"], dest)
        checks.require(moved <= 15 + 1e-7, "单次推拉场景物体不能超过 15 尺")
        obj["coords"] = dest
    if "state" in op and op["state"] is not None:
        obj["state"] = str(op["state"]).strip()[:40]
    if "cover" in op and op["cover"] is not None:
        obj["cover"] = canonical_cover(op["cover"])
    if "difficult" in op and op["difficult"] is not None:
        obj["difficult"] = bool(op["difficult"])
    if "note" in op and op["note"] is not None:
        obj["note"] = str(op["note"]).strip()[:160]
    if "hazard" in op:
        if op["hazard"] is None:
            obj.pop("hazard", None)
        else:
            obj["hazard"] = _normalize_hazard(op["hazard"])

    if _is_destroyed(obj):
        combat.get("cover_by", {}).pop(key, None)
        for k, oid in list(combat.get("cover_by", {}).items()):
            if oid == obj["id"]:
                combat["cover_by"].pop(k, None)

    take_cover = op.get("take_cover")
    if take_cover is True:
        checks.require(not _is_destroyed(obj) and canonical_cover(obj.get("cover")) != "none", f"{obj['name']}当前不提供可用掩护")
        combat.setdefault("cover_by", {})[key] = obj["id"]
    elif take_cover is False:
        if combat.get("cover_by", {}).get(key) == obj["id"]:
            combat["cover_by"].pop(key, None)

    summary = f"{card['name']}（{spent_label}）对{obj['name']}执行“{intent}”。"
    details = []
    if obj.get("state"):
        details.append(f"状态：{obj['state']}")
    if canonical_cover(obj.get("cover")) != "none":
        details.append(COVER_LABELS[canonical_cover(obj.get("cover"))])
    if take_cover is True:
        details.append("已依托掩体")
    if details:
        summary += f"（{'，'.join(details)}）"
    out.append(summary)

    targets = op.get("targets")
    if targets is None and op.get("target"):
        targets = [op["target"]]
    if targets:
        checks.require(isinstance(targets, list), "targets 须为列表")
        _resolve_hazard(state, key, obj, targets, out)


def _attack_object(state, op, out):
    from engine import attacks
    from engine import characters
    from engine import rules_beasts
    from engine import rules_effects
    key = op.get("actor", "hero")
    card = checks.actor(state, key)
    combat = state["combat"]
    checks.require(card["status"] == "alive" and not rules_effects.effect_names(card) & (rules_effects.INCAPACITATED | {"加速倦怠"}), "当前不能发动攻击")
    checks.require(rules_beasts.on_turn(state, key), "只能在自己的战斗回合攻击场景物体")
    obj = _find_mut(state, op.get("object"))
    checks.require(not _is_destroyed(obj), f"{obj['name']}已经损毁。")

    if obj.get("ac") is None and op.get("material") in MATERIAL_AC:
        obj["ac"] = MATERIAL_AC[op["material"]]
    checks.require(obj.get("ac") is not None and obj.get("hp") is not None, f"{obj['name']}尚未登记物体 AC 与生命值，请先用 register 或传 material/ac/hp。")
    ac = int(obj["ac"])

    weapon = op.get("weapon") or (card.get("hands", {}).get("main") if key in state["party"] else "") or "徒手"
    w = characters.weapon_data(weapon)
    checks.require(w is not None, "未知武器：" + str(weapon))
    traits = w.get("traits", "")
    ranged = "远程" in w["category"] or (bool(op.get("thrown")) and "投掷" in traits)
    reach = 10 if "触及" in traits and not ranged else 5
    long_range = reach
    if ranged:
        tag = re.search(r"射程\s*(\d+)\s*/\s*(\d+)", traits)
        if tag:
            reach, long_range = int(tag[1]), int(tag[2])
    dist = _edge_distance(combat["positions"][key], obj)
    checks.require(dist <= long_range + 1e-7, f"{obj['name']}在 {dist:g} 尺外，超过{weapon}范围。")

    attacks.spend_attack(state, key, op)

    if key in state["party"] and weapon != "徒手":
        held = card.get("hands", {})
        checks.require(weapon in held.values() or card.get("inventory", {}).get(weapon, 0) > 0, f"角色当前未持有{weapon}")
        if "弹药" in traits:
            ammo = {"吹箭筒": "吹矢", "投石索": "投石索弹丸"}.get(w["base"]) or ("弩矢" if "弩" in w["base"] else "箭")
            checks.require(card["inventory"].get(ammo, 0) > 0, "所需弹药已用尽")
            card["inventory"][ammo] -= 1
            card.setdefault("inventory_history", []).append({"item": ammo, "quantity": -1, "source": f"{weapon}攻击物体消耗"})
        elif op.get("thrown") and "投掷" in traits:
            checks.require(card["inventory"].get(weapon, 0) > 0, f"{weapon}数量不足")
            card["inventory"][weapon] -= 1
            if card["inventory"][weapon] <= 0:
                for slot in ("main", "off"):
                    if held.get(slot) == weapon:
                        held[slot] = ""
            state.setdefault("ground_items", []).append({
                "item": weapon, "quantity": 1, "location": state.get("scene_location", ""),
                "position": list(obj["coords"]), "owner": card["name"],
            })
            card.setdefault("inventory_history", []).append({"item": weapon, "quantity": -1, "source": f"投掷{weapon}攻击物体"})

    stat_name = "dex" if ("远程" in w["category"] or ("灵巧" in traits and checks.mod(card, "dex") > checks.mod(card, "str"))) else "str"
    stat = checks.mod(card, stat_name)
    prof = checks.proficiency(card) if (key not in state["party"] or attacks.weapon_proficient(card, w["base"], w["category"])) else 0
    bonus = stat + prof + w.get("bonus", 0)
    expr = w["dice"]
    if op.get("two_handed") and (vers := re.search(r"两用[（(](\d+d\d+)", traits)):
        expr = vers[1]
    dmg_expr = str(max(0, int(expr) + stat)) if re.fullmatch(r"\d+", expr) else f"{expr}{stat + w.get('bonus', 0):+}"

    disadv = ranged and dist > reach + 1e-7 and "神射手" not in card.get("feats", [])
    hit, face = checks.d20(
        state, out, f"{card['name']}以{weapon}攻击{obj['name']}", bonus, ac,
        advantage=checks.integer(op.get("advantage", 0), -1, 1, "优势"),
        attack=True, actor_key=key, ability=stat_name, disadvantage=disadv,
    )
    if not hit:
        out.append(f"{card['name']}未能击破{obj['name']}。")
        return

    amount = attacks.damage_roll(state, dmg_expr, out, f"{weapon}击中{obj['name']}", critical=(face == 20))
    obj["hp"] = max(0, int(obj["hp"]) - amount)
    if obj["hp"] > 0:
        out.append(f"{obj['name']}受损（剩余生命 {obj['hp']}/{obj.get('max_hp', obj['hp'])}）。")
        return

    on_destroy = op.get("on_destroy") if isinstance(op.get("on_destroy"), dict) else {}
    obj["state"] = str(on_destroy.get("state", "损毁")).strip()[:40]
    obj["cover"] = canonical_cover(on_destroy.get("cover"), default="none")
    if "difficult" in on_destroy:
        obj["difficult"] = bool(on_destroy["difficult"])
    if "note" in on_destroy:
        obj["note"] = str(on_destroy["note"]).strip()[:160]
    if "hazard" in on_destroy and on_destroy["hazard"] is not None:
        obj["hazard"] = _normalize_hazard(on_destroy["hazard"])
    elif obj.get("hazard"):
        obj["hazard"] = {**obj["hazard"], "active": True}

    for unit_key, oid in list(combat.get("cover_by", {}).items()):
        if oid == obj["id"]:
            combat["cover_by"].pop(unit_key, None)

    out.append(f"{obj['name']}被摧毁（{obj['state']}）！")

    targets = op.get("targets") or on_destroy.get("targets")
    if targets is None and obj.get("hazard") and obj["hazard"].get("active"):
        radius = obj["hazard"]["radius"]
        targets = [
            k for k, p in combat.get("positions", {}).items()
            if geo.distance(obj["coords"], p) <= radius + 1e-7 and checks.actor(state, k).get("status") not in {"dead", "escaped"}
        ]
    if targets:
        _resolve_hazard(state, key, obj, list(targets), out)


def apply(state, op, out):
    checks.require(state.get("combat", {}).get("active"), "scene_object 仅用于战斗中的场景物体互动")
    mode = op.get("mode", "interact")
    if mode == "register":
        return _register(state, op, out)
    if mode == "interact":
        return _interact(state, op, out)
    if mode == "attack":
        return _attack_object(state, op, out)
    checks.require(False, f"不支持的 scene_object.mode：{mode}")


def public_unit_cover(state, key):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return None
    oid = (combat.get("cover_by") or {}).get(key)
    if not oid:
        return None
    pos = combat.get("positions", {}).get(key)
    obj = next((o for o in objects(state) if o["id"] == oid and not _is_destroyed(o) and o["cover"] != "none"), None)
    if obj is None or pos is None or _edge_distance(pos, obj) > 5 + 1e-7:
        return None
    return {"cover": obj["cover"], "label": COVER_LABELS[obj["cover"]], "source": obj["name"], "object_id": obj["id"]}


def public_landmarks(state):
    combat = state.get("combat") or {}
    if not combat.get("active"):
        return []
    hero_pos = combat.get("positions", {}).get("hero")
    rows = []
    for obj in objects(state):
        destroyed = _is_destroyed(obj)
        dist = round(_edge_distance(hero_pos, obj), 1) if hero_pos is not None else None
        hazard = obj.get("hazard") or {}
        row = {
            "id": obj["id"],
            "name": obj["name"],
            "coords": obj["coords"],
            "kind": obj["kind"],
            "size": obj["size"],
            "cover": "none" if destroyed else obj["cover"],
            "state": obj["state"],
            "difficult": obj["difficult"],
            "destructible": bool(obj.get("max_hp")),
            "destroyed": destroyed,
            "loot": obj["kind"] == "loot",
            "hazard": bool(hazard.get("active")),
            "hazard_radius": hazard.get("radius", 0) if hazard.get("active") else 0,
            "hazard_type": hazard.get("damage_type", "") if hazard.get("active") else "",
            "distance": dist,
            "note": obj["note"],
        }
        if obj.get("max_hp"):
            hp = obj.get("hp", obj["max_hp"])
            row["condition"] = "损毁" if hp <= 0 else "受损" if hp < obj["max_hp"] else "完好"
        rows.append(row)
    return rows
