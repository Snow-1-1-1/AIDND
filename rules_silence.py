"""Silence (PHB 276). Area geometry belongs to the place, never to its caster."""
import math
import re
from uuid import uuid4

import rules as r

NAME = "沉默术"
REF = "phb:r276-0"
SCHEMA = "沉默术用cast选择固定point（已记录的战线尺数，或[x,y,z]）或已定位生物所在的点；默认施法者脚下。完全掩护须填clear_path:false。范围内无声，不能提供V成分。仅在生物或物件整体入球时免疫雷鸣。silence_walk用feet在非先攻现场实测移动；先攻用move。听觉检定用sense:hearing，生物声源用target，当前场景已定位的其他声源用point；手势、笔谈和看见动作要单独判断。精妙法术用cast.metamagic=精妙法术。"
FOOTPRINT = (2.5, 5, 5, 10, 15, 20)


def coordinates(raw):
    if type(raw) in (int, float):
        raw = [raw, 0, 0]
    r.require(isinstance(raw, (list, tuple)) and len(raw) == 3 and
              all(type(n) in (int, float) and math.isfinite(n) and abs(n) <= 10000 for n in raw),
              "源点需要已确定的战线尺数或三个有限坐标。")
    return list(raw)


def location(s, key):
    card = r.effects.all_units(s).get(key)
    if not card or card.get("status") == "escaped":
        return None, None
    return r.web.place_of(s, key), r.web.position(s, key)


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
        width = FOOTPRINT[r.feat_support.size(card)]
    except ValueError:
        return marks
    if contains(s, place, point, width):
        marks.add("沉默术·雷鸣免疫")
        if not r.spell_hits.immunity(card, "耳聋"):
            marks.add("耳聋")
    return marks


def object_protected(s, obj):
    if obj.get("holder"):
        owner = r.effects.all_units(s).get(obj["holder"])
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
    for key, card in r.effects.all_units(s).items():
        effects = card.get("effects", [])
        effects[:] = [e for e in effects if e.get("area_source") != REF]
        if rows:
            for name in sorted(projected(s, key, card)):
                effects.append({"name":name, "source":NAME, "area_source":REF, "until":max(row["until"] for row in rows)})
    if not rows:
        del s["silence_areas"]


def center(s, op, key, *, establish=False):
    here = s.get("scene_location")
    r.require(here and r.web.place_of(s, key) == here, "先核实施法者所在地点。")
    r.require(not op.get("targets") and not op.get("object") and not op.get("via_familiar"), "沉默术选择一处固定源点。")
    r.require(op.get("clear_path", True) is True, "施法者与源点间有完全掩护。")
    if establish and not s["combat"].get("active") and key == "hero":
        s.setdefault("scene_positions", {}).setdefault(here, {}).setdefault(key, 0)
    if establish and s["combat"].get("active"):
        s.setdefault("scene_positions", {}).setdefault(here, {})
    place, origin = location(s, key)
    target = op.get("target")
    other, position = location(s, target) if target else (place, origin)
    r.require(origin is not None and other == place and (not target or position is not None), "先核实此处施法者、目标的位置。")
    point = coordinates(op.get("point", position))
    r.require(not target or point == coordinates(position), "目标位置与给出的源点不一致。")
    r.require(math.dist(coordinates(origin), point) <= 120, "沉默术的源点超出120尺。")
    return point


def cast(s, op, out, key):
    point = center(s, op, key, establish=True)
    card = r.actor(s, key)
    s.setdefault("silence_areas", []).append({"id":uuid4().hex[:12], "owner":key, "owner_id":card["id"],
        "place":s["scene_location"], "point":point, "until":card["concentration_until"], "source":REF})
    service(s)
    label = f"战线 {point[0]:g} 尺" if point[1:] == [0,0] else str(point)
    out.append(f"{label}处形成固定的20尺半径球形区域，区域内无法发声，外界的声音也传不进去。")


def walk(s, op, out):
    key = op.get("actor", "hero")
    place, p = location(s, key)
    r.require(not s["combat"].get("active") and p is not None and place == s.get("scene_location")
              and any(row["place"] == place for row in active(s)), "需要同一地点已定位的沉默区域；战斗中按正常移动。")
    c = r.actor(s,key)
    r.require(c["status"] == "alive" and not r.feat_support.active_mount(s,c), "需要能独立移动。")
    feet = r.integer(op.get("feet"), -10000, 10000, "移动尺数")
    if r.web.areas(s, key):
        r.web.operate(s, {**op,"mode":"cross"}, out)
    else:
        cost = abs(feet) * (1 + int("倒地" in r.conditions.all_names(c)))
        r.require(cost <= r.effects.speed(c), "本回合移动距离不足。")
        s["scene_positions"][place][key] = p + feet
        r.clock(s, .1)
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


def checkpoint(text,s,world,recent):
    """Only a single, fully stated act at a quiet table can bypass the DM."""
    from simple_cast import quiet_scene
    import library
    import spell_case
    import spell_clauses
    card=s.get("party",{}).get("hero")
    if not card or not quiet_scene(s,world,recent) or card.get("travel_separated"):return None
    query=text.strip().strip("。！!")
    cast_match=re.fullmatch(r"我(?:要|想)?(?:以(?:自己|我自己|自身)为(?:圆心|中心)[，,]?)?(?:用(?:一枚|一个)?(?:二|2)环法术位|(?:以|用)?仪式(?:的方式)?)?(?:施放|施展|释放)沉默术(?:[，,]?(?:以(?:自己|自身)为(?:中心|圆心)|中心(?:选|定)在(?:我)?脚下))?",query)
    step=re.fullmatch(r"我(?:沿(?:原来的)?(?:战线|通道))?向(前|后)(?:走|退|移动)(\d+)尺",query)
    sound=re.fullmatch(r"我(?:在原地|原地)?(?:拍一下手|拍手|打个响指)[，,]?(?:只)?(?:听听|听)(?:我)?自己(?:能不能|能否|是否能)听(?:见|到)(?:声音|响声|掌声)?[？?]?",query)
    touch_trial=(not step and not sound and len(query)<220 and "我" in query and
                 re.search(r"指尖|手指|指腹|手掌|掌心|手心",query) and re.search(r"敲|踏|跺|拍|叩",query)
                 and re.search(r"地面|石地|石面|地板|石板",query) and re.search(r"听|声音|声响",query)
                 and not re.search(r"有人|敌|门后|门外|远处|脚步|守卫|暗门|开门|鉴别|陷阱|施法|摧毁|同伴|移动|走向",query))
    facts=[m["text"] for m in world.get("memories",[]) if m.get("visible") and m.get("kind")=="event"
           and m.get("source")=="本次亲历 · "+world["location"] and m.get("epoch")==world.get("epoch")]
    if cast_match:
        op={"op":"cast","spell":NAME,"ritual":"仪式" in query}
    elif not any(row["place"]==world["location"] for row in active(s)):
        return None
    elif re.fullmatch(r"我(?:主动)?(?:结束|停止|放弃)(?:对)?沉默术(?:的)?专注",query):
        if card.get("concentration")!=NAME:return None
        op={"op":"end_concentration"}
    elif step:
        # A distance alone does not establish a safe route through an unexplored room.
        if not any(re.search(r"空旷|笔直.{0,6}通道|平直.{0,6}(?:走廊|石廊)|通畅可走",fact) for fact in facts):return None
        op={"op":"silence_walk","feet":int(step[2])*(1 if step[1]=="前" else -1)}
    elif sound:
        if location(s,"hero")[1] is None:return None
        op=None
    elif touch_trial and contains(s,*location(s,"hero")) and any(re.search(r"石廊|石地|石板|石面|地板",fact) for fact in facts):
        op=None
    else:return None
    ref=library.read(REF)
    if not ref:return None
    proof=[spell_case.exact_clause(ref,part["quote"]) for row in spell_clauses.clauses_for(NAME) for part in row["parts"]][:4]
    if not proof:return None
    plan={"ops":[op] if op else [],"verified":proof,"citations":[REF],"intrinsic_time_only":True}
    base={"sources":[ref],"recall":"","plan":plan,"state":s}
    if op:
        try:out=r.apply(s,[op],[ref],user_request=text,travel_context={"origin":world["location"]})
        except ValueError as exc:
            return {**base,"plan":{"ops":[]},"world":world,"fixed_reply":str(exc),"outcomes":[],"evidence":proof}
    elif touch_trial:
        import deepseek
        experiment=deepseek.ask("把玩家描述的个人感官试验转为 JSON。foot_tap 表示玩家亲自用脚或靴跟敲地；hand_tap 表示用手敲地；contact 表示自己的手确实贴到身旁地面；other 表示还有未处理的行动、要推断远处的人或事、假设、隔着障碍或有其他参与者。四项布尔值。只判断输入语义。",
            {"玩家":text,"当地事实":"已亲历的石质或铺板通道","已核对的条文":ref["text"]},stage="现场感官试验",temperature=0,max_tokens=100)
        if (not isinstance(experiment,dict) or experiment.get("other") is not False or experiment.get("contact") is not True
                or not any(experiment.get(v) is True for v in ("foot_tap","hand_tap"))):return None
        action="靴跟敲下" if experiment.get("foot_tap") is True and "靴" in text else "脚落下" if experiment.get("foot_tap") is True else "手敲下去"
        out=[f"{action}时，你听不见敲击声。贴着地面的手指能感到坚硬的表面和按压的力道。"]
    else:
        if not sound_reaches(s,"hero","hero"):out=["双掌相触。你感觉到掌心的碰撞，耳边没有掌声。"]
        elif "耳聋" in r.conditions.all_names(card):out=["双掌相触，你现在无法听见掌声。"]
        else:out=["双掌相触，你听见了自己的掌声。"]
    line="".join(out)
    plan["road_scene"]={"observations":line,"minutes":0,"location":world["location"],"canonical_scene":True,
                        "trail_witnesses":{"hero":card["id"]},"memories":[{"kind":"event","topic":NAME,
                        "text":line,"witness":line,"source":"现场","audience":"hero"}]}
    return {**base,"outcomes":out,"rolls":[]}
