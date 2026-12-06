"""PHB 49. Indomitable Might and Primal Champion use the actual barbarian's scores."""
from engine import rules_parry
from engine import transactions
from contextvars import ContextVar
import re

from books import library

MIGHT="phb:r49-663"
CHAMPION="phb:r49-731"
NAME="不屈勇武"
_choice=ContextVar("strength_check_choice",default=None)


def barbarian_level(card):
    levels=card.get("class_levels")
    if levels is not None:return levels.get("野蛮人",0)
    return card.get("level",0) if card.get("class")=="野蛮人" else 0


def evidence(sid):
    hit=library.read(sid)
    return {"id":sid,"title":hit["title"],"quote":hit["text"].split("\n",2)[2].strip()}


def grant_champion(card,out):
    evidence(CHAMPION)
    before={a:card["abilities"][a] for a in ("str","con")}
    for a,value in before.items():
        card["abilities"][a]=max(value,min(24,value+4))
    after={a:card["abilities"][a] for a in before}
    card["primal_champion"]={"before":before,"after":after}
    out.append(f"原初斗士：力量 {before['str']} → {after['str']}，体质 {before['con']} → {after['con']}；两项上限为24。")


def sheet(state,key):
    card=state["party"].get(key,{})
    level=barbarian_level(card)
    if level<18:return {}
    row={"might":True,"champion":level>=20,"strength":card["abilities"]["str"],"constitution":card["abilities"]["con"],
         "caps":{"str":24,"con":24} if level>=20 else {},"choice":card.get("primal_choice","higher")}
    if "primal_champion" in card:row["grant"]=card["primal_champion"]
    return {"primal":row}


def requested_choice(text):
    if not text or NAME not in text:return
    if re.search(r"先(?:看|掷|投|让我看).{0,25}(?:再|才).{0,7}(?:决定|选择)|(?:先问我|等我决定)",text):return "ask"
    if re.search(r"(?:不使用|不用|不发动|放弃)不屈勇武|保留(?:这次|实际|原始|原来|原)?(?:的)?(?:检定|掷骰|骰子|骰面|骰值|总值).{0,4}(?:结果|总值)?",text):return "rolled"
    if re.search(r"(?:使用|用|发动|采用)不屈勇武|(?:自动|直接)(?:取高|择高|选较高)",text):return "higher"


def actor_in(text):
    return "companion" if re.search(r"同伴|队友",text or "") else "hero"


def run(execute,state,ops,sources,kwargs):
    request=kwargs.get("user_request") or ""
    policy=requested_choice(request)
    token=_choice.set((actor_in(request),policy) if policy else _choice.get())
    try:return execute(state,ops,sources,**kwargs)
    finally:_choice.reset(token)


def may_ask(state,text):
    key=actor_in(text)
    return requested_choice(text)=="ask" and barbarian_level(state.get("party",{}).get(key,{}))>=18


def resolve_total(state,key,ability,attack,save,total,reason,hidden,receipt):
    if attack or save or ability!="str":return total,""
    card=state.get("party",{}).get(key,{})
    if barbarian_level(card)<18:return total,""
    strength=card["abilities"]["str"]
    if total>=strength:return total,""
    evidence(MIGHT)
    override=_choice.get()
    policy=override[1] if override and override[0]==key else card.get("primal_choice","higher")
    use=policy!="rolled"
    if policy=="ask" and not hidden:
        from engine import rules_parry
        use=rules_parry.decide({"type":"indomitable","actor":key,"reason":reason,"raw":total,"strength":strength})
    receipt["indomitable"]={"source":MIGHT,"raw":total,"strength":strength,"used":use}
    return (strength,f"（不屈勇武：原总值 {total}，改用力量值 {strength}）") if use else (total,"（保留原检定总值）")


def answer(text):
    s=(text or "").strip(" 。？！!?")
    if re.fullmatch(r"(?:我|这次|决定|选择)*(?:保留|不用|不使用|放弃)(?:原来的|原|实际|这次的)?(?:不屈勇武|骰值|骰面|检定总值|总值|结果)?",s):return False
    if re.fullmatch(r"(?:我|这次|决定|选择)*(?:使用|发动|用|采用)?(?:不屈勇武|力量值)(?:替代|代替)?",s):return True


def prompt(state,pending):
    q=pending["question"]
    return f"{state['party'][q['actor']]['name']}的{q['reason']}原总值为 {q['raw']}，力量值为 {q['strength']}。使用不屈勇武，还是保留原总值？"


def checkpoint(text,state,world):
    ck={"state":state,"world":world,"sources":[],"outcomes":[],"plan":{}}
    pending_key=rules_parry.pending_type(state)
    if pending_key in ("optional_pending","primal_pending","relentless_pending","weapon_die_pending","endurance_pending","fighter_save_pending","diamond_pending"):
        from engine import rules_rage
        pending=state[pending_key]
        command,field,read,describe=rules_parry.options(pending_key)
        proof=None if pending_key=="optional_pending" else evidence({"primal_pending":MIGHT,"relentless_pending":rules_rage.RELENTLESS,"endurance_pending":"phb:r41-815","fighter_save_pending":"phb:r72-1203","diamond_pending":"phb:r79-578","weapon_die_pending":"phb:r72-350"}[pending_key])
        use=read(text)
        if use is None:return {**ck,"evidence":[proof] if proof else [],"fixed_reply":describe(state,pending)}
        before=len(state["rolls"])
        result=transactions.apply(state,[{"op":command,"actor":pending["question"][field],"use":use}],user_request=text)
        return {**ck,"evidence":[proof] if proof else [],"outcomes":result,"fixed_reply":"\n".join(result),
                "rolls":state["rolls"][before:]}
    if not re.search(r"不屈勇武|原初斗士|坚韧狂暴",text):return
    key=actor_in(text);card=state.get("party",{}).get(key,{})
    q=text.strip(" 。！？!?？")
    if re.fullmatch(r"(?:我|同伴|队友|主角|现在|目前|的|能用|查看|请问)*坚韧狂暴(?:怎么用|怎么结算|什么时候能用|有什么作用|是什么|能用吗|解锁了吗|的难度是多少|吗)?",q):
        from engine import rules_rage
        ref=evidence(rules_rage.RELENTLESS)
        reply=ref["quote"]
        if card:
            if barbarian_level(card)<11:
                reply+="\n达到野蛮人 11 级时取得这项特性。"
            else:
                reply+=f"\n{card['name']}已取得这项特性，当前{'正在狂暴' if rules_rage.active(card) else '未处于狂暴'}，下次体质豁免 DC {card.get('relentless_dc',10)}。"
        return {**ck,"evidence":[ref],"fixed_reply":reply}
    if re.fullmatch(r"(?:请|我|看看|查看|查一下|想知道|的|主角|同伴|队友|现在|已经|能用)*(?:我的|目前的|现在的)?(?:不屈勇武|原初斗士)(?:怎么用|怎么结算|什么时候能用|有什么作用|的上限|的效果|是什么|能用吗|解锁了吗|了吗|吗)?",q):
        sid=CHAMPION if "原初斗士" in q else MIGHT
        ref=evidence(sid)
        text=ref["quote"]
        if card:
            level=barbarian_level(card)
            text+=f"\n\n{card['name']}的野蛮人职业等级为 {level}，力量 {card['abilities']['str']}、体质 {card['abilities']['con']}。"
            needed=20 if sid==CHAMPION else 18
            text+=("已取得这项特性。" if level>=needed else f"达到野蛮人 {needed} 级时取得这项特性。")
            if sid==MIGHT and level>=18:text+="当前选择为"+("保留原总值。" if card.get("primal_choice")=="rolled" else "总值较低时自动采用力量值。")
        return {**ck,"evidence":[ref],"fixed_reply":text}
    m=re.fullmatch(r"(?:请|我|让同伴|同伴|队友)*(?:以后|之后|今后|默认|总是)(?:的力量检定)?(?:都|默认)?(?:使用|采用|不用|不使用|放弃)不屈勇武",q)
    if m:
        ref=evidence(MIGHT)
        if barbarian_level(card)<18:return {**ck,"evidence":[ref],"fixed_reply":"这项选择需要野蛮人职业18级。"}
        card["primal_choice"]=requested_choice(q)
        return {**ck,"evidence":[ref],"fixed_reply":card["name"]+"以后的力量检定"+("保留原总值。" if card["primal_choice"]=="rolled" else "在原总值较低时使用力量值。")}
