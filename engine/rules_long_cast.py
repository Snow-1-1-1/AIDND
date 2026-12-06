"""PHB 202. An actor spends each of its own actions until the casting time elapses."""
from engine import attacks
from engine import casting as casting_module
from engine import checks
from engine import initiative
from engine import rules_alarm
from engine import rules_build
from engine import rules_conditions
from engine import rules_effects
from engine import rules_familiar
from engine import rules_silence
import copy
import re

from engine import rules_mending as m

REF="phb:p202-s5:1"
PRAYER="治疗祷言"
SUPPORTED={m.NAME,"警报术",PRAYER}
SCHEMA="先攻内修复术先 cast 指定物件，之后本人每个回合 continue_cast 花普通动作维持，整分钟结束前无修补效果。失去专注或漏用自己的动作从头再来；战斗结束后可主动继续剩余时长。"
SCHEMA+="治疗祷言同样需要持续施法：起始 cast 指定至多六个目标，10分钟共100个动作，完成时扣法术位并治疗；中断可重新开始。"


def guard(state,ops,request):
    if request is None:return
    casting=any(o.get("op")=="continue_cast" or o.get("op")=="cast" and (o.get("spell") in SUPPORTED or o.get("spell")=="沉默术" and o.get("ritual")) for o in ops)
    if not casting:return
    if any(o.get("op")=="continue_cast" for o in ops) and (not re.search(r"继续|接着|维持|保持|念完|吟唱|专注|施法|施展|修复术|修补|咒语",request) or re.search(r"不(?:再|要)?继续|停止施法|放弃施法",request)):
        raise ValueError("须由施法者决定继续用动作施法。")
    if state.get("combat",{}).get("active") and (sum(o.get("op")=="turn" for o in ops)>1 or any(o.get("op")=="end_combat" for o in ops)):
        raise ValueError("不能替敌方跳过回合或提前结束战斗来完成长时间施法。")


def check_components(state,key,op):
    from books.catalog import spell_details
    card=state["party"][key]
    _,_,owner,_,gift=rules_build.spell_context(card,op,op["spell"])
    meta=spell_details()[op["spell"]]
    checks.require(card["status"]=="alive" and not rules_conditions.all_names(card)&rules_conditions.INCAPACITATED,"施法者无法保持清醒与专注。")
    casting_module.check_spell_components(card,owner,meta,m.materials(card,op.get("item")),gift is not None,spell=op["spell"],subtle=op.get("metamagic")=="精妙法术")
    return meta


def identity(state,op,key):
    if op["spell"]==PRAYER:
        return sorted(op.get("targets") or [op["target"]])
    delivery=key+"_familiar" if op.get("via_familiar") else key
    row,_=m.target(state,op,delivery)
    return [row["name"],row["defect"],row["custody"],state["party"][row["holder"]]["id"] if row["holder"] else state["scene_location"]]


def start(state,key,op,out,minutes):
    card=state["party"][key]
    if op["spell"]==PRAYER:
        level,_,_,_,gift=rules_build.spell_context(card,op,PRAYER)
        if not gift:rules_build.spend_slot(copy.deepcopy(card),level,op)
        for t in identity(state,op,key):checks.require(attacks.distance(state,key,t)<=30,"超出治疗祷言的30尺施法距离")
    else:checks.require(not op.get("rank") and not op.get("ritual"),"修复术不消耗法术位，也不能作为仪式施放。")
    target=identity(state,op,key)
    current=card.get("long_cast")
    if current and current["spell"]==op["spell"] and current["target"]==target:
        return advance(state,key,out)
    check_components(state,key,op)
    initiative.spend(state,key,"action")
    if op.get("metamagic")=="精妙法术":casting_module.spend_subtle(card)
    rules_effects.stop_concentration(state,key,out)
    rules_effects.break_invisibility(state,key)
    card["concentration"]=op["spell"]
    card["long_cast"]={"spell":op["spell"],"target":target,"op":copy.deepcopy(op),"actions":1,
                       "required":round(minutes*10),"started":state["minutes"],"last_round":state["combat"]["round"]}
    page=267 if op["spell"]==PRAYER else 259
    out.append(f"{card['name']}开始施展{op['spell']}，已花第 1/{round(minutes*10)} 个动作，正在专注。 PHB 第202、{page}页。")


def start_silence(state,key,op,out,owner,racial,meta):
    card=checks.actor(state,key)
    point=rules_silence.center(state,op,key,establish=True)
    current=card.get("long_cast")
    if current and current["spell"]==rules_silence.NAME and current["target"]==point:
        return advance(state,key,out)
    checks.require(card["status"]=="alive" and not rules_conditions.all_names(card)&rules_conditions.INCAPACITATED,"仪式需要持续清醒与专注。")
    subtle=op.get("metamagic")=="精妙法术"
    casting_module.check_spell_components(card,owner,meta,None,racial,subtle=subtle)
    initiative.spend(state,key,"action")
    if subtle:casting_module.spend_subtle(card)
    rules_effects.stop_concentration(state,key,out)
    rules_effects.break_invisibility(state,key)
    card["concentration"]=rules_silence.NAME
    card["long_cast"]={"spell":rules_silence.NAME,"target":point,"place":state["scene_location"],
                       "op":{**op,"point":point,"target":None},"owner":owner,"racial":racial,"actions":1,
                       "required":101,"started":state["minutes"],"last_round":state["combat"]["round"]}
    out.append("开始沉默术仪式，已投入第1个动作；施法完成时才会出现区域。 PHB 第201、202、276页。")


def finish(state,key,out):
    card=state["party"][key]
    cast=card.get("long_cast")
    if not cast:return
    op=cast["op"]
    if cast["spell"]==PRAYER:
        rules_effects.stop_concentration(state,key,[])
        trial=copy.deepcopy(state)
        resolved=[]
        try:casting_module.cast(trial,op,resolved,completed_prayer=True)
        except ValueError as exc:
            out.append(f"治疗祷言未完成：{exc}。")
            return
        state.update(trial)
        out.extend(resolved)
        return
    if cast["spell"]==rules_alarm.NAME:
        return rules_alarm.finish_long(state,key,cast,out)
    if cast["spell"]==rules_silence.NAME:
        from books.catalog import spell_details
        try:
            checks.require(state["scene_location"]==cast["place"],"仪式选择的地点已经改变。")
            rules_silence.center(state,op,key)
            casting_module.check_spell_components(card,cast["owner"],spell_details()[rules_silence.NAME],None,cast["racial"],subtle=op.get("metamagic")=="精妙法术")
        except ValueError as exc:
            rules_effects.stop_concentration(state,key,out)
            out.append(f"仪式未完成：{exc}")
            return
        card.pop("long_cast")
        card["concentration_until"]=round(state["minutes"]+10,2)
        rules_silence.cast(state,op,out,key)
        out.append("沉默术仪式完成。 PHB 第276页。")
        return
    try:
        meta=check_components(state,key,op)
        checks.require(identity(state,op,key)==cast["target"],"原物件或保管关系已经改变。")
        delivery=rules_familiar.delivery(state,key,op,meta,out)
        m.cast(state,op,out,delivery)
    except ValueError as e:
        rules_effects.stop_concentration(state,key,out)
        out.append(f"{cast['spell']}未完成：{e}再试时须重新施展。")
        return
    card.pop("long_cast")
    rules_effects.stop_concentration(state,key,[])
    out.append(f"{card['name']}施放{cast['spell']}（戏法）。 PHB 第259页。")


def advance(state,key,out):
    card=checks.actor(state,key)
    cast=card.get("long_cast")
    checks.require(cast and card.get("concentration")==cast["spell"],"目前没有正在维持的长时间施法；请重新开始。")
    if state["combat"].get("active"):
        checks.require(cast["actions"]<cast["required"],"最后一个动作已投入，等待这一整轮结束。")
        checks.require(cast["last_round"]!=state["combat"]["round"],"本轮已经投入过施法动作。")
        if cast["spell"]==rules_alarm.NAME:
            rules_alarm.check_long(state,key,cast)
        elif cast["spell"]==rules_silence.NAME:
            from books.catalog import spell_details
            casting_module.check_spell_components(card,cast["owner"],spell_details()[rules_silence.NAME],None,cast["racial"],subtle=cast["op"].get("metamagic")=="精妙法术")
        else:check_components(state,key,cast["op"])
        initiative.spend(state,key,"action")
        cast["actions"]+=1
        cast["last_round"]=state["combat"]["round"]
        out.append(f"{card['name']}继续施展{cast['spell']}，已花 {cast['actions']}/{cast['required']} 个动作。")
    else:
        # Outside initiative one ordinary request can use uninterrupted remaining time.
        elapsed=min(cast["actions"]/10,max(0,state["minutes"]-cast["started"]))
        cast["finishing"]=True
        initiative.clock(state,round(cast["required"]/10-elapsed,2))
        if not card.get("long_cast"):
            out.append("持续施法受到中断。")
            return
        finish(state,key,out)


def end_turn(state,key,out):
    card=state["party"].get(key,{})
    cast=card.get("long_cast")
    if cast and cast["last_round"]!=state["combat"]["round"]:
        rules_effects.stop_concentration(state,key,out)
        out.append("本回合没有用动作继续施法；再试时须从头开始。")


def start_turn(state,key,out):
    cast=state["party"].get(key,{}).get("long_cast")
    if cast and cast["actions"]==cast["required"] and state["minutes"]+1e-8>=cast["started"]+cast["required"]/10:
        finish(state,key,out)


def out_of_combat_time(state):
    if state["combat"].get("active"):return
    for key,card in state["party"].items():
        if (p:=card.get("long_cast")) and not p.get("finishing"):
            rules_effects.stop_concentration(state,key,[])
