"""The one-round personal ward and directed divination in the local PHB."""
from engine import checks
from engine import rules_d4
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_hiding
import re


WARD="剑刃防护"
STRIKE="克敌机先"
REF={WARD:"phb:r218-1817",STRIKE:"phb:r284-837"}
PHYSICAL={"穿刺","挥砍","钝击"}
SCHEMA="剑刃防护用 cast，目标自身。克敌机先用 cast.target 指向30尺内已定位生物；后续按真实攻击和施法者下个回合检查。此两法术的抗性和优势由引擎结算，不另设effect、ruling或attack.advantage。"


def marked(card):
    return next((e for e in card.get("effects",[]) if e.get("name")==STRIKE and e.get("rule")==REF[STRIKE] and "suspended_left" not in e),None)


def validate_target(state,key,op):
    ids=rules_d4.targets(op)
    checks.require(len(ids)==1,"克敌机先须指向一个实际生物")
    target=ids[0];unit=checks.actor(state,target)
    checks.require(unit.get("status") not in {"dead","escaped"} and unit.get("presence","present")=="present","需要在场的生物")
    a,b=rules_divination.where(state,key),rules_divination.where(state,target)
    positions=(state["combat"]["positions"] if state["combat"].get("active") else state.get("scene_positions",{}).get(state.get("scene_location",""),{}))
    if target!=key:
        checks.require(key in positions and target in positions and a is not None and b is not None,"先定位双方所在场景和位置，再指出实际生物。")
        checks.require(not unit.get("concealed") and not (state.get("hiding") and rules_hiding.hidden_from(state,target,key)),"尚未发现该生物的位置，无法指向它。")
        checks.require(rules_exploration_magic.separation(a,b)<=30,"克敌机先限30尺内")
        rules_d4.clear_path(state,op,key,target,a,b)
    return target


def cast(state,op,out,key,spell,share):
    card=checks.actor(state,key);combat=state["combat"]
    edges={"anchor":key,"edge":"end","skip_edge":int(bool(combat.get("active") and combat["order"][combat["index"]]==key))}
    fx={"name":spell,"source":spell,"rule":REF[spell],"caster_id":key,"until":round(state["minutes"]+0.1,2),**edges}
    if spell==WARD:
        if "target" in op or "targets" in op:checks.require(rules_d4.targets(op)==[key],"剑刃防护只以自己为施法目标")
        for recipient in [key]+([share] if share and op.get("share") is not False else []):
            unit=checks.actor(state,recipient)
            unit["effects"]=[e for e in unit.get("effects",[]) if not (e.get("name")==WARD and e.get("caster_id")==key)]
            unit["effects"].append(fx.copy())
            out.append(f"{unit['name']}对武器攻击的钝击、穿刺和挥砍伤害具有抗性，直到施法者的下一回合结束。")
        return
    target=validate_target(state,key,op)
    unit=checks.actor(state,target)
    fx.update(target=target,target_id=unit["id"],concentration=True,ready=False,used=False)
    card.setdefault("effects",[]).append(fx)
    out.append(f"{card['name']}指向{unit['name']}并开始专注；在自己的下一回合，对它的第一次攻击检定具有优势。")


def ward_resistance(card,damage_type,weapon_attack):
    return weapon_attack and damage_type in PHYSICAL and any(
        e.get("name")==WARD and e.get("rule")==REF[WARD] and "suspended_left" not in e for e in card.get("effects",[]))


def start_turn(state,key):
    if fx:=marked(checks.actor(state,key)):fx["ready"]=True


def end_turn(state,key,out):
    unit=checks.actor(state,key);fx=marked(unit)
    if fx and fx["ready"] and unit.get("concentration")==STRIKE:rules_effects.stop_concentration(state,key,out)


def interval_open(state,key):
    card=checks.actor(state,key)
    if card.get("concentration")!=STRIKE:return False
    fx=marked(card)
    return bool(fx and ((state["combat"].get("active") and key in state["combat"]["order"])
                        or fx.get("quiet_turn") and state["minutes"]<=fx["until"]+1e-8))


def quiet_actions(state,ops):
    """Without initiative, a new independent main action is the next actor turn."""
    if state["combat"].get("active") or any(o.get("op")=="start_combat" for o in ops):return {}
    actions={"cast","attack","check","dash","dodge","disengage","help","hide","search"}
    result={}
    for key,card in state["party"].items():
        fx=marked(card) if card.get("concentration")==STRIKE else None
        if (fx and fx["until"]>state["minutes"] and any(o.get("actor","hero")==key and o.get("op") in actions
                and o.get("action","action")=="action" for o in ops)):
            fx.update(quiet_turn=True,ready=True);result[key]=fx
    return result


def finish_quiet(state,turns,out):
    for key,fx in turns.items():
        if marked(checks.actor(state,key)) is fx:end_turn(state,key,out)


def leave_combat(state,out):
    for key,card in state["party"].items():
        fx=marked(card)
        if fx and (fx["ready"] or fx["until"]<=state["minutes"]+1e-8):
            rules_effects.stop_concentration(state,key,out)
    for key,card in rules_effects.all_units(state).items():
        if any(e.get("rule")==REF[WARD] and e["until"]<=state["minutes"]+1e-8 for e in card.get("effects",[])):
            rules_effects.remove(state,key,lambda e:e.get("rule")==REF[WARD] and e["until"]<=state["minutes"]+1e-8)


def advantage(state,actor,target):
    card=checks.actor(state,actor)
    if card.get("concentration")!=STRIKE:return False
    fx=marked(card);combat=state["combat"]
    if not fx or fx["target"]!=target or fx["target_id"]!=checks.actor(state,target)["id"] or fx["used"] or not fx["ready"]:return False
    if combat.get("active"):
        if combat["order"][combat["index"]]!=actor:return False
    elif not fx.get("quiet_turn"):return False
    fx["used"]=True
    return True


def guard(ops):
    for op in ops:
        if op.get("op") in {"attack","cast"} and op.get("advantage")==1:
            basis=" ".join(str(op.get(k,"")) for k in ("source","reason","advantage_source"))
            checks.require(STRIKE not in basis and REF[STRIKE] not in basis,"克敌机先的优势按目标和首次真实攻击自动判定。")
        if op.get("op")=="cast" and op.get("spell") in REF:
            checks.require(op.get("rank") in (None,0),"这两项戏法不使用法术位，也不能升环")
            if op.get("spell")==STRIKE or "target" in op or "targets" in op:
                ids=rules_d4.targets(op)
                checks.require(len(ids)==1,"请指定一个实际法术目标")
            checks.require(not set(op)&{"amount","resistances","advantage","duration","until","rounds","ready","used","damage_type"},
                      "此戏法的抗性、优势和回合时机均按原文和实际攻击结算")
        if op.get("op") in {"effect","ruling","book_binding","book_progress"}:
            checks.require(op.get("name") not in REF and op.get("source") not in {*REF,*REF.values()},"此戏法的效果须由真正的施法和攻击产生")


def declaration(words,known):
    if re.fullmatch(r"(?:我)?(?:对自己|给自己)?(?:施放|施展|使用)(?:戏法)?[《「]?剑刃防护[」》]?",words):
        return {"op":"cast","actor":"hero","spell":WARD},WARD
    if re.fullmatch(r"(?:我)?(?:解除|主动结束|结束|放弃)(?:对)?[《「]?克敌机先[」》]?(?:的)?专注",words):
        return {"op":"end_concentration","actor":"hero","expected_spell":STRIKE},STRIKE
    noun="(?:"+"|".join(sorted(map(re.escape,known),key=len,reverse=True))+")"
    mark=re.fullmatch(rf"(?:我)?(?:伸手|用手指)?(?:指向|指着|朝|对|向)(?P<target>{noun})[，,]?(?:施放|施展|使用)(?:戏法)?[《「]?克敌机先[」》]?",words)
    if mark and (target:=known.get(mark["target"])):return {"op":"cast","actor":"hero","spell":STRIKE,"target":target},STRIKE

