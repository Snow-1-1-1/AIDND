"""PHB 202. An actor spends each of its own actions until the casting time elapses."""
import copy
import re

import rules_mending as m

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
    import rules as r
    from rules_catalog import spell_details
    card=state["party"][key]
    _,_,owner,_,gift=r.build.spell_context(card,op,op["spell"])
    meta=spell_details()[op["spell"]]
    r.require(card["status"]=="alive" and not r.conditions.all_names(card)&r.conditions.INCAPACITATED,"施法者无法保持清醒与专注。")
    r.check_spell_components(card,owner,meta,m.materials(card,op.get("item")),gift is not None,spell=op["spell"],subtle=op.get("metamagic")=="精妙法术")
    return meta


def identity(state,op,key):
    if op["spell"]==PRAYER:
        return sorted(op.get("targets") or [op["target"]])
    delivery=key+"_familiar" if op.get("via_familiar") else key
    row,_=m.target(state,op,delivery)
    return [row["name"],row["defect"],row["custody"],state["party"][row["holder"]]["id"] if row["holder"] else state["scene_location"]]


def start(state,key,op,out,minutes):
    import rules as r
    card=state["party"][key]
    if op["spell"]==PRAYER:
        level,_,_,_,gift=r.build.spell_context(card,op,PRAYER)
        if not gift:r.build.spend_slot(copy.deepcopy(card),level,op)
        for t in identity(state,op,key):r.require(r.distance(state,key,t)<=30,"超出治疗祷言的30尺施法距离")
    else:r.require(not op.get("rank") and not op.get("ritual"),"修复术不消耗法术位，也不能作为仪式施放。")
    target=identity(state,op,key)
    current=card.get("long_cast")
    if current and current["spell"]==op["spell"] and current["target"]==target:
        return advance(state,key,out)
    check_components(state,key,op)
    r.spend(state,key,"action")
    if op.get("metamagic")=="精妙法术":r.spend_subtle(card)
    r.effects.stop_concentration(state,key,out)
    r.effects.break_invisibility(state,key)
    card["concentration"]=op["spell"]
    card["long_cast"]={"spell":op["spell"],"target":target,"op":copy.deepcopy(op),"actions":1,
                       "required":round(minutes*10),"started":state["minutes"],"last_round":state["combat"]["round"]}
    page=267 if op["spell"]==PRAYER else 259
    out.append(f"{card['name']}开始施展{op['spell']}，已花第 1/{round(minutes*10)} 个动作，正在专注。 PHB 第202、{page}页。")


def start_silence(state,key,op,out,owner,racial,meta):
    import rules as r
    card=r.actor(state,key)
    point=r.silence.center(state,op,key,establish=True)
    current=card.get("long_cast")
    if current and current["spell"]==r.silence.NAME and current["target"]==point:
        return advance(state,key,out)
    r.require(card["status"]=="alive" and not r.conditions.all_names(card)&r.conditions.INCAPACITATED,"仪式需要持续清醒与专注。")
    subtle=op.get("metamagic")=="精妙法术"
    r.check_spell_components(card,owner,meta,None,racial,subtle=subtle)
    r.spend(state,key,"action")
    if subtle:r.spend_subtle(card)
    r.effects.stop_concentration(state,key,out)
    r.effects.break_invisibility(state,key)
    card["concentration"]=r.silence.NAME
    card["long_cast"]={"spell":r.silence.NAME,"target":point,"place":state["scene_location"],
                       "op":{**op,"point":point,"target":None},"owner":owner,"racial":racial,"actions":1,
                       "required":101,"started":state["minutes"],"last_round":state["combat"]["round"]}
    out.append("开始沉默术仪式，已投入第1个动作；施法完成时才会出现区域。 PHB 第201、202、276页。")


def finish(state,key,out):
    import rules as r
    card=state["party"][key]
    cast=card.get("long_cast")
    if not cast:return
    op=cast["op"]
    if cast["spell"]==PRAYER:
        r.effects.stop_concentration(state,key,[])
        trial=copy.deepcopy(state)
        resolved=[]
        try:r.cast(trial,op,resolved,completed_prayer=True)
        except ValueError as exc:
            out.append(f"治疗祷言未完成：{exc}。")
            return
        state.update(trial)
        out.extend(resolved)
        return
    if cast["spell"]==r.alarm.NAME:
        return r.alarm.finish_long(state,key,cast,out)
    if cast["spell"]==r.silence.NAME:
        from rules_catalog import spell_details
        try:
            r.require(state["scene_location"]==cast["place"],"仪式选择的地点已经改变。")
            r.silence.center(state,op,key)
            r.check_spell_components(card,cast["owner"],spell_details()[r.silence.NAME],None,cast["racial"],subtle=op.get("metamagic")=="精妙法术")
        except ValueError as exc:
            r.effects.stop_concentration(state,key,out)
            out.append(f"仪式未完成：{exc}")
            return
        card.pop("long_cast")
        card["concentration_until"]=round(state["minutes"]+10,2)
        r.silence.cast(state,op,out,key)
        out.append("沉默术仪式完成。 PHB 第276页。")
        return
    try:
        meta=check_components(state,key,op)
        r.require(identity(state,op,key)==cast["target"],"原物件或保管关系已经改变。")
        delivery=r.familiars.delivery(state,key,op,meta,out)
        m.cast(state,op,out,delivery)
    except ValueError as e:
        r.effects.stop_concentration(state,key,out)
        out.append(f"{cast['spell']}未完成：{e}再试时须重新施展。")
        return
    card.pop("long_cast")
    r.effects.stop_concentration(state,key,[])
    out.append(f"{card['name']}施放{cast['spell']}（戏法）。 PHB 第259页。")


def advance(state,key,out):
    import rules as r
    card=r.actor(state,key)
    cast=card.get("long_cast")
    r.require(cast and card.get("concentration")==cast["spell"],"目前没有正在维持的长时间施法；请重新开始。")
    if state["combat"].get("active"):
        r.require(cast["actions"]<cast["required"],"最后一个动作已投入，等待这一整轮结束。")
        r.require(cast["last_round"]!=state["combat"]["round"],"本轮已经投入过施法动作。")
        if cast["spell"]==r.alarm.NAME:
            r.alarm.check_long(state,key,cast)
        elif cast["spell"]==r.silence.NAME:
            from rules_catalog import spell_details
            r.check_spell_components(card,cast["owner"],spell_details()[r.silence.NAME],None,cast["racial"],subtle=cast["op"].get("metamagic")=="精妙法术")
        else:check_components(state,key,cast["op"])
        r.spend(state,key,"action")
        cast["actions"]+=1
        cast["last_round"]=state["combat"]["round"]
        out.append(f"{card['name']}继续施展{cast['spell']}，已花 {cast['actions']}/{cast['required']} 个动作。")
    else:
        # Outside initiative one ordinary request can use uninterrupted remaining time.
        elapsed=min(cast["actions"]/10,max(0,state["minutes"]-cast["started"]))
        cast["finishing"]=True
        r.clock(state,round(cast["required"]/10-elapsed,2))
        if not card.get("long_cast"):
            out.append("持续施法受到中断。")
            return
        finish(state,key,out)


def end_turn(state,key,out):
    import rules as r
    card=state["party"].get(key,{})
    cast=card.get("long_cast")
    if cast and cast["last_round"]!=state["combat"]["round"]:
        r.effects.stop_concentration(state,key,out)
        out.append("本回合没有用动作继续施法；再试时须从头开始。")


def start_turn(state,key,out):
    cast=state["party"].get(key,{}).get("long_cast")
    if cast and cast["actions"]==cast["required"] and state["minutes"]+1e-8>=cast["started"]+cast["required"]/10:
        finish(state,key,out)


def out_of_combat_time(state):
    import rules as r
    if state["combat"].get("active"):return
    for key,card in state["party"].items():
        if (p:=card.get("long_cast")) and not p.get("finishing"):
            r.effects.stop_concentration(state,key,[])
