from engine import attacks
import re
from engine import rules_conditions


def _flat(s):
    return "".join(s.split())


def hit_trigger(body):
    return bool(re.search(r"攻击命中.{0,16}额外造成",_flat(body)))


def confirmed_weapon_hit(state,actor,target,name):
    battle=state.get("combat",{})
    event=battle.get("last_weapon_attack",{})
    return (event.get("hit") and event.get("actor")==actor and event.get("target")==target and
            event.get("at")==state["minutes"] and event.get("round")==battle.get("round") and
            event.get("index")==battle.get("index") and name not in event.get("spent",[]))


def recipient_ready(state,actor,op,ref):
    body=_flat(ref.get("feature_text",ref["text"]))
    if not re.search(r"在接下来的\d+(分钟|小时|轮)内[，,]该生物",body):return
    units={**state.get("party",{}),**state.get("enemies",{})}
    target=op.get("target")
    if target not in units:raise ValueError("须指定本能力的真实受益角色。")
    if target==actor and "不能指定你自身" in body:raise ValueError("该能力不能指定使用者自身。")
    reach=re.search(r"指定身边(\d+)尺内",body)
    if reach and attacks.distance(state,actor,target)>int(reach[1]):
        raise ValueError(f"{op['name']} 的受益者超出来源规定的范围。")
    if "能听到你声音" in body and "耳聋" in rules_conditions.all_names(units[target]):
        raise ValueError("受益者当前无法听见使用者。")
    if re.search(r"同一时间.{0,5}只能(?:保有|具有|拥有)",body):
        existing=any(e.get("source")==ref["id"] and e.get("until",0)>state["minutes"] for e in units[target].get("effects",[]))
        existing|=any(b.get("subject") in {target,units[target].get("name")} and b.get("source")==ref["id"]
                      for b in state.get("book_bindings",{}).values())
        if existing:raise ValueError(f"{target}已经持有这项尚未使用的效果。")
