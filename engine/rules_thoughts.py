"""Detect Thoughts (PHB 231, 233). Only the caster receives a mental observation."""
from engine import checks
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_effects
from engine import rules_exploration_magic
import re
import hashlib
from functools import lru_cache

from books import library
from engine import rules_divination as div

NAME="侦测思想"
SOURCE="phb:r231-1523"
SCHEMA="""侦测思想用 cast.spell=侦测思想，mode 可为 surface（另给 mind_target 实际生物位）、search（寻找看不见的思想）或 ready。续用 thought:{actor,mode:surface/search/deep/end,mind_target}；察觉被深入的目标在其回合可用 thought:{actor:该目标,caster:施法者位,mode:contest}。使用真实场景位置和已有生物卡。路径用 path（同 arcane_observe）记明真实视线及阻隔；勿替玩家把猜测当现场事实。当前的表层想法、推理、情绪、牵挂可在 NPC 的本人档案以“知识”与对应 subject 登记，必须据实际剧情，不能凭玩家提问制造事实。未知目标的搜索只报告存在。"""


@lru_cache(maxsize=512)
def printed(source):
    ref=library.statblock_id(source)
    return (library.read(ref) or {}).get("text","") if ref else ""


def eligible(card):
    if card.get("abilities",{}).get("int",0)<=3 or card.get("status") in {"dead","escaped"}:return False
    known=card.get("languages")
    if known is not None:return bool(known)
    lang=re.search(r"\*\*语言\*\*\s*([^\r\n]*)",printed(card.get("source","")))
    languages=re.sub(r"心灵感应\s*\d*\s*尺","",lang[1]) if lang else ""
    return bool(languages.strip("—–－-：: .。，,") and languages.strip() not in {"无","无语言"})


def active(state,key):
    unit=state.get("party",{}).get(key) or state.get("enemies",{}).get(key,{})
    session=state.get("thought_sessions",{}).get(key)
    return session if session and unit.get("id")==session["caster_id"] and unit.get("concentration")==NAME and state["minutes"]<session["until"] else None


def units(state):
    return {**state.get("_thought_locals",{}),**rules_effects.all_units(state)}


def locals_here(state,people):
    """A town NPC can use an independently established stat block without entering initiative."""
    from engine.trade import _number
    place=state.get("scene_location","")
    base=div.where(state,"hero")
    if not place or base is None:return {}
    actors={}
    occupied={c["name"] for c in rules_effects.all_units(state).values()}
    for name,person in people.items():
        if name in occupied:continue
        rows=person.get("当前事实") or list(person.get("facts",{}).values())
        site=person.get("最近位置记录") or next((v for v in reversed(person.get("history",[])) if v.get("field")=="所在"),None)
        if not site:
            site=max((v for v in rows if v.get("field")=="所在"),key=lambda row:row.get("time",0),default=None)
        if not site:continue
        if site.get("place")!=place or state["minutes"]-site.get("time",-10000)>1.1:continue
        passage=site.get("fact","")
        if re.search(r"不在|失踪|离开|据说|传闻|大概|可能",passage):continue
        distance=re.search(r"(?:距(?:离)?(?:你|主角)|(?:在)?(?:你|主角)的?(?:面前|前方|身前|旁边|身后))[约\s]*([0-9一二两三四五六七八九十百]+)\s*尺",passage)
        if not distance:continue
        species=next((v.get("fact","").strip("。 ") for v in rows if v.get("field")=="身份" and v.get("subject") in {"生物数据块","生物种类","种类"} and v.get("source") and v.get("cause")),None)
        book=library.monster(species) if species else None
        if not book:continue
        ident="mind_"+hashlib.sha256(name.encode()).hexdigest()[:16]
        obstruction=bool(re.search(r"墙后|门后|看不见|不可见|隐形|遮住|隔着",passage))
        x,y,z=rules_exploration_magic.coords(base)
        offset=(-1 if "身后" in distance[0] else 1)*_number(distance[1])
        actors[ident]={**book,"id":ident,"name":name,"status":"alive","effects":[],"conditions":[],"location":place,
            "abilities":{a:book[a] for a in rules_catalog.ABILITIES},"point":rules_exploration_magic.location_point([x+offset,y,z]),
            "concealed":obstruction,"unknown_barrier":bool(re.search(r"墙后|门后|隔着",passage))}
    return actors


def clear(state,key):
    state.get("thought_sessions",{}).pop(key,None)


def labels(role):
    return {"surface":{"当前想法","表层想法","表面想法","此刻所想","当下所思"},
            "reason":{"当前推理","眼下推理"},"emotion":{"当下情绪","此刻情绪"},
            "concern":{"当前牵挂","心中大事","重大顾虑"}}[role]


def guard(ops,request=None):
    reads=[o for o in ops if o.get("op")=="thought" or o.get("op")=="cast" and o.get("spell")==NAME]
    if len({o.get("caster",o.get("actor","hero")) for o in reads})>1:
        raise ValueError("不同施法者的心念属于不同见证者，请分开处理。")
    if request and any(o.get("mode")=="deep" for o in reads) and (
            not re.search("深入|深层|更深|深处",request) or re.search(r"(?:不(?:要|想|必)?|不要替我|别|避免)(?:试着|继续)?深入|只读表层",request)):
        raise ValueError("深入探查会被对方察觉，需要施法者明确选择。")
    if any(o.get("source")==SOURCE and o.get("op") in {"ruling","effect","book_binding","book_progress","item","check"} for o in ops):
        raise ValueError("请通过实际施法及读心行动取得结果。")


def mental_fact(state,target,role):
    """Only an authored, subject-specific thought of this actual creature is returned."""
    name=target["name"]
    if sum(c["name"]==name for c in units(state).values())>1:return ""
    records=state.get("_thought_people",{}).get(name,{})
    rows=records.get("当前事实",[]) or list(records.get("facts",{}).values())
    here=state.get("scene_location")
    rows=sorted(rows,key=lambda r:r.get("time",0),reverse=True)
    for row in rows:
        if row.get("subject") not in labels(role) or row.get("field") not in ("知识","性格","目标","变化"):continue
        if row.get("place")!=here or not row.get("source") or not row.get("cause"):continue
        if role!="concern" and abs(state["minutes"]-row.get("time",-10000))>1.1:continue
        value=row.get("fact","").strip()
        if value and len(value)<=220:return value
    if role=="concern":
        item=next((row for row in rows if row.get("field")=="目标" and row.get("fact")
                   and len(row["fact"])<=180 and row.get("cause") and row.get("source")),None)
        if item:return item["fact"]
    return ""


def reachable(state,session,key,target,op):
    card=units(state).get(target)
    if not card or not eligible(card) or "心灵屏障" in rules_effects.effect_names(card):return False,False
    here=div.where(state,key);there=card["point"] if target in state.get("_thought_locals",{}) else div.where(state,target)
    if here is None or there is None or rules_exploration_magic.separation(here,there)>30:return False,False
    where=state.get("scene_location","")
    supplied=div.paths(op)
    travel=state.setdefault("arcane_paths",{}).setdefault(where+"/"+session["caster_id"],{})
    previous=travel.get(target,{})
    choice=supplied.get(target,supplied.get(card["name"]))
    same=previous.get("origin")==here and previous.get("point")==there
    path=previous.get("path",{}) if same else {}
    if choice is not None and not same:
        path=choice
        travel[target]={"origin":here,"point":there,"path":choice}
    if previous.get("path",{}).get("barriers") and not same and choice is None:return False,False
    if card.get("unknown_barrier") and not path.get("barriers"):return False,False
    sums={"石":0,"金属":0,"铅":0}
    for wall in path.get("barriers",[]):
        material="金属" if wall["material"]=="普通金属" else wall["material"]
        if material in sums:sums[material]+=wall["inches"]
    if sums["石"]>=24 or sums["金属"]>=2 or sums["铅"]>0:return False,False
    seen=(path.get("visible",True) and not any(w["inches"]>0 and w["material"]!="其他" for w in path.get("barriers",[]))
          and not card.get("concealed") and "隐形" not in rules_conditions.all_names(card)
          and not rules_effects.effect_names(card)&{"隐形术","高等隐形术"}
          and "目盲" not in rules_conditions.all_names(checks.actor(state,key))
          and not rules_exploration_magic.dark_line(state,key,point=there))
    return True,seen


def current_target(state,session,requested):
    if not requested:return session.get("focus")
    roster=units(state)
    if requested in roster:return requested
    matches=[key for key,card in roster.items() if card["name"]==requested]
    if len(matches)==1:return matches[0]
    return next((k for k,v in session["found"].items() if v==requested),None)


def operate(state,key,session,op,out):
    mode=op.get("mode","surface");roster=units(state)
    if mode=="ready":
        out.append("你可以把注意力集中在三十尺内看得见的生物上，或搜索附近的思想。");return
    if mode=="search":
        detected=[]
        for who,card in roster.items():
            if who==key or not reachable(state,session,key,who,op)[0]:continue
            handle=session["found"].setdefault(who,"心念"+str(len(session["found"])+1))
            detected.append(handle)
        out.append("三十尺内感应到可辨认的思想："+ "、".join(detected)+"。可以选择其中之一。" if detected else "在目前可核对的位置和阻隔范围内，没有感应到可辨认的其他思想。")
        return
    checks.require(mode in {"surface","deep"},"请选择搜索、读取表层、深入当前目标或结束专注。")
    selected=op.get("mind_target") or op.get("target")
    who=current_target(state,session,selected)
    if (who not in roster or who==key or not (reach:=reachable(state,session,key,who,op))[0] or
            not (reach[1] or who in session["found"] and selected in (None,session["found"][who]))):
        out.append("此刻没有读到指定生物的思想。");return
    c=roster[who]
    displayed=c["name"] if reach[1] else session["found"][who]
    if mode=="deep":
        checks.require(who==session.get("focus"),"先集中注意力读取其表层，再用一个动作深入同一目标。")
        bonus=checks.mod(c,"wis")
        if who in state["party"]:bonus+=checks.proficiency(c)*int("wis" in c.get("saves",[]))
        else:
            actual=re.search(r"\*\*豁免(?:检定)?\*\*[^\n]*?(?:感知|Wis)\s*([+\-]\d+)",printed(c.get("source","")),re.I)
            if actual:bonus=int(actual[1])
        session["aware"]=who
        roll_state=with_locals(state)
        resistant=("侏儒狡黠" in c.get("traits",[]) or bool(re.search(r"\*\*\*魔法抗性[.。]",printed(c.get("source","")))))
        passed,_=checks.d20(roll_state,out,"深入心念的感知豁免",bonus,session["dc"],advantage=int(resistant),
                       hidden=True,actor_key=who,save_ability="wis",context={"spell":NAME,"spell_caster":key})
        if passed:
            rules_effects.stop_concentration(state,key,out)
            out.append(displayed+"察觉到有人窥探其思想，感知豁免成功，法术终止。");return
        ideas=[mental_fact(state,c,field) for field in ("reason","emotion","concern")]
        out.append(displayed+"察觉到有人窥探其思想。感知豁免失败。"+(" ".join(filter(None,ideas)) or "你感到对方的注意力被这次侵入打断，未得到更具体的念头。"))
    else:
        if who!=session.get("focus"):session.pop("aware",None)
        session["focus"]=who
        text=mental_fact(state,c,"surface")
        if not text and op.get("question") and "耳聋" not in rules_conditions.all_names(c):
            text="你留意着提问有没有引起具体联想，此刻还没辨出明确的答案。"
        out.append(displayed+"的表层念头："+(text or "你暂时辨不出更具体的念头。"))


def cast(state,key,op,out,dc):
    unit=checks.actor(state,key)
    session={"caster_id":unit["id"],"dc":dc,"until":unit["concentration_until"],"found":{}}
    state.setdefault("thought_sessions",{})[key]=session
    checks.require(op.get("mode")!="deep","施法当下只能先读表层或搜索；深入需要额外动作。")
    mode=op.get("mode") or ("surface" if op.get("mind_target") or op.get("target") not in (None,key) else "ready")
    operate(state,key,session,{**op,"mode":mode},out)


def follow(state,op,out):
    who=op.get("actor","hero");mode=op.get("mode")
    key=op.get("caster",who) if mode=="contest" else who
    session=active(state,key)
    checks.require(session,"没有这名施法者仍在持续的侦测思想。")
    if mode=="end":
        rules_effects.stop_concentration(state,key,out);return
    if mode=="contest":checks.require(session.get("aware")==who==session.get("focus"),"须由察觉深入、仍被关注的生物进行对抗。")
    roll_state=with_locals(state)
    if who in state.get("_thought_locals",{}):checks.require(not state["combat"].get("active"),"战斗中的目标须在先攻顺序中使用动作。")
    initiative.spend(roll_state,who,"action")
    if mode=="contest":
        totals=[]
        for actor in (who,key):
            c=checks.actor(roll_state,actor)
            checks.d20(roll_state,out,"抵抗读心的智力检定",checks.mod(c,"int"),0,hidden=True,actor_key=actor,ability="int")
            totals.append(state["rolls"][-1]["total"])
        if totals[0]>totals[1]:rules_effects.stop_concentration(state,key,out);out.append("目标赢得智力对抗，读心终止。")
        else:out.append("目标没有赢得智力对抗，读心仍在持续。")
    else:operate(state,key,session,op,out)
    if not state["combat"].get("active"):initiative.clock(state,0.1)


def sheet(state,key):
    session=active(state,key)
    if not session:return None
    return {"remaining":max(0,round((session["until"]-state["minutes"])*60)),"source":SOURCE,
            "focused":bool(session.get("focus")) if key=="hero" else False,
            "handles":list(session["found"].values()) if key=="hero" else []}


def with_locals(state):
    return {**state,"enemies":{**state["enemies"],**state.get("_thought_locals",{})}}


def bind_rule_extensions(
    *, initiative_provider,
):
    """Install domain providers during engine initialization."""
    global initiative
    initiative = initiative_provider
