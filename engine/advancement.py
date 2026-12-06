
from engine import checks


def guarded(state,actor,op,p):
    expected=anchor(actor,p)
    checks.require(all(op.get(k)==v for k,v in expected.items() if k not in {"actor","op"}),
                  "本次升级必须保留玩家已指定的职业、子职或专长。")
    checks.require(p.get("_checking") is True and all(op.get(k)==v for k,v in p["options"].items()),
                  "本次升级仍在等待玩家明确补选；请保留角色等级和当前选择。")


def anchor(actor,p):
    op={"op":"level","actor":actor,"class":p["class"]}
    if "hp_method" in p:op["hp_method"]=p["hp_method"]
    if p["kind"] in {"feat","subclass"}:op[p["kind"]]=p["choice"]
    return op


KEY="pending_advancement"


MARTIAL="战技"


ART="战争学徒"


def remove(state,actor):
    sessions=state.get(KEY,{})
    sessions.pop(actor,None)
    if not sessions:state.pop(KEY,None)


def same_actor(card,p):
    return bool(card and card.get("id")==p["id"] and card["level"]==p["level"] and
                card.get("class_levels",{}).get(p["class"],0)==p["class_level"] and card.get("status")!="dead")


def get(state,actor):
    pending=state.get(KEY,{}).get(actor)
    return pending if pending and same_actor(state["party"].get(actor),pending) else None


def guard(state,actor,op):
    p=get(state,actor)
    if not p:return
    if "hp_method" in p:checks.require(op.get("hp_method","fixed")==p["hp_method"],"须保留已选的升级生命值方式")
    if "kind" in p:
        return guarded(state,actor,op,p)
    choices=op.get("choices",{})
    checks.require(op.get("class",state["party"][actor]["class"])==p["class"] and op.get("subclass")==p["subclass"],
                  "正在补选战斗大师，此次升级须保留已指定的职业与子职。")
    maneuvers=choices.get(MARTIAL);tool=choices.get(ART)
    checks.require(isinstance(maneuvers,list) and len(maneuvers)==3 and set(p["maneuvers"])==set(maneuvers)
                  and p["tool"] and tool==[p["tool"]],
                  "战斗大师需明确三项不同战技和一项工匠工具，并保留已选内容。")
