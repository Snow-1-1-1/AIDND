"""Precision Attack, PHB 73–74 and 168. The normal weapon attack owns the die."""
from engine import rules_bardic
from engine import checks
from books import catalog as rules_catalog
import re

NAME="精准攻击"
SOURCE="phb:p74-s3:2"
FEAT_SOURCE="phb:p168-s2:1"
CLASS_SOURCE="phb:p73-s4:1"
IMPROVED="phb:p74-s1:1"
FEAT_POOL="专长卓越骰d6"
CLASS_POOL="卓越骰"
ATTACK_MANEUVERS={"缴械攻击","扰乱打击","诡诈攻击","挑衅攻击","突刺攻击","灵动攻击","恐吓攻击","推撞攻击","横扫攻击","摔绊攻击","反击","指挥官奇袭"}
SCHEMA="已学精准攻击的战斗大师/战技专家对一次真实武器攻击可在 attack 加 precision:'now' 主动消耗卓越骰，或 'after' 先仅掷d20、待玩家看到骰面后决定消耗或保留。一击只用一项战技。precision_pool 可选 feat/class。后续 precision_decision(use:true/false)。不得再附resource/feature/ruling。"
DECLINED=re.compile(r"(?:不要|无需|不用|不使用|不花(?:费|掉)?|不消耗|保留)(?:这次的|这枚|我的)?(?:精准攻击|卓越骰)")


def check(ok,text):
    if not ok:raise ValueError(text)


def available(card,name=NAME):
    level=card.get("class_levels",{}).get("战士",0)
    master=card.get("subclasses",{}).get("战士")=="战斗大师" and level>=3
    adept="战技专家" in card.get("feats",[])
    choices=card.get("choices",{})
    known=(master and name in choices.get("战技",[]) or adept and name in choices.get("专长·战技专家",{}).get("maneuvers",[]))
    check(known,f"必须先实际习得{name}战技。")
    sizes={}
    if master:sizes["class"]=(CLASS_POOL,12 if level>=18 else 10 if level>=10 else 8)
    if adept:sizes["feat"]=(FEAT_POOL,12 if master and level>=18 else 10 if master and level>=10 else 6)
    usable={k:p for k,p in sizes.items() if card.get("resources",{}).get(p[0],{}).get("remaining",0)>0}
    check(usable,"没有剩余卓越骰；完成短休或长休可以恢复。")
    return usable


def pool(card,choice=None,name=NAME):
    usable=available(card,name)
    if choice is None:
        check(len(set(p[1] for p in usable.values()))==1,"本次有两种骰型可用，请选择专长骰或战斗大师职业骰。")
        choice=next(iter(usable))
    check(choice in usable,"该来源的卓越骰未取得或已经用尽。")
    return usable[choice]


def adjustment(state,actor,op,faces,face):
    if not op:return []
    if rules_bardic.decision("precision",actor,"attack",faces,face) is False:return []
    resource,size=pool(checks.actor(state,actor),op.get("precision_pool"))
    checks.actor(state,actor)["resources"][resource]["remaining"]-=1
    return [(f"{NAME} d{size}",checks.dice(size))]


def initiative(card,out):
    """Relentless restores one die only if every superiority die was spent."""
    if card.get("subclasses",{}).get("战士")!="战斗大师" or card.get("class_levels",{}).get("战士",0)<15:return
    stocks=card.get("resources",{})
    if CLASS_POOL in stocks and not any(stocks.get(k,{}).get("remaining",0) for k in (CLASS_POOL,FEAT_POOL)):
        stocks[CLASS_POOL]["remaining"]=1
        out.append(f"{card['name']}掷先攻时已用尽卓越骰，坚韧恢复一枚。")


def answer(text):
    text=re.sub(r"[\s，。！,.!]","",text)
    if re.fullmatch(r"(?:我|决定|这次|这回)*(?:保留|留着|不用|不使用|不花|不加|不消耗)(?:这枚|我的|这次的)?(?:精准攻击|战技骰|卓越骰|骰子)?",text):return False
    if re.fullmatch(r"(?:我|决定|这次|这回|现在)*(?:使用|用|加上|掷|消耗|花掉|花)(?:这枚|我的)?(?:精准攻击|战技骰|(?:职业的?|专长的?|战斗大师的?)?卓越骰|职业骰|专长骰|骰子)",text):return True
    return None


def named_pool(text):
    if re.search("专长骰|专长(?:的)?卓越骰",text):return "feat"
    if re.search("职业骰|(?:职业|战斗大师)(?:的)?卓越骰",text):return "class"
    return None


def reply_options(state):
    pending=state["precision_pending"]
    choices=available(state["party"][pending["actor"]])
    selected=pending["action_op"].get("precision_pool")
    return [label for key,label in (("class","使用职业骰"),("feat","使用专长骰"))
            if key in choices and selected in (None,key)]+["保留卓越骰"]


def guard(state,ops,request):
    p=state.get("precision_pending")
    if p:
        check(len(ops)==1 and ops[0].get("op")=="precision_decision","请先决定是否为刚刚的攻击使用卓越骰。")
        if request is not None:check(answer(request)==ops[0].get("use") and answer(request) is not None,"这次由掷出攻击的玩家决定是否花骰。")
    marked=[op for op in ops if op.get("precision") is not None]
    if request is not None:
        for op in [*marked,*([ops[0]] if p else [])]:
            choice=named_pool(request)
            if choice:check(op.get("precision_pool")==choice,"请使用玩家指定来源的卓越骰。")
            if not choice and op.get("precision_pool") and len(available(state["party"].get(op.get("actor","hero"),{})))>1:
                raise ValueError("有两池可用，请由玩家选用哪一池，或先预览原攻击骰。")
    for op in ops:
        if op.get("op")=="feature" and op.get("name")==NAME:raise ValueError("请在一次真实的武器攻击上使用精准攻击。")
        if op.get("maneuver")==NAME and op.get("precision") is None:
            raise ValueError("请用 precision 选择本次武器攻击立即加骰，或先看 d20。")
        if op.get("op") in {"ruling","effect","book_binding"} and (op.get("name")==NAME or NAME in str(op.get("reason",""))):
            raise ValueError("精准攻击必须加入那次正常的攻击检定。")
    for op in marked:
        check(op.get("op")=="attack" and op["precision"] in ("now","after"),"精准攻击只适用于一次武器攻击。")
        check(not op.get("maneuvers") and op.get("maneuver") in (None,NAME),"每次攻击只能应用一种战技。")
        same_actor=[o for o in ops if o.get("actor","hero")==op.get("actor","hero")]
        if any(o.get("op")=="feature" and o.get("name") in ATTACK_MANEUVERS for o in same_actor):
            raise ValueError("一次攻击只能应用一种战技；另一击的战技请在它自己的攻击中结算。")
        if op["precision"]=="after":check(len(ops)==1,"请单独结算这一次待决定的攻击。")
        if request is not None:
            check(NAME in request or "卓越骰" in request,"花卓越骰需要玩家主动选择。")
            check(not DECLINED.search(request),"玩家决定保留卓越骰。")
            if re.search(r"先.{0,10}(?:看|掷|投).{0,10}(?:骰|点数)|再决定",request):
                check(op["precision"]=="after","须先只掷原攻击的d20，再让玩家决定。")
        check(not any(o.get("op")=="resource" and o.get("name") in (FEAT_POOL,CLASS_POOL) for o in ops),"本次攻击会自动消耗一枚卓越骰。")


def preview(state,op,out,sources):
    key=op.get("actor","hero")
    actor=checks.actor(state,key)
    choices=available(actor)
    pool_choice=op.get("precision_pool")
    if pool_choice is not None or len(choices)==1:display=f"d{pool(actor,pool_choice)[1]} 卓越骰"
    else:display="或".join(("职业骰" if k=="class" else "专长骰")+f" d{size}" for k,(_,size) in choices.items())
    pending=rules_bardic.capture_roll(state,key,"attack",{**op,"precision":"now"},sources,"precision")
    state["precision_pending"]=pending
    out.append(f"{actor['name']}掷出的 d20 为 {pending['faces']}，采用 {pending['face']}。使用{display}进行精准攻击，还是保留？")


def decide(state,op,out,sources):
    pending=state.get("precision_pending")
    check(pending and op.get("actor","hero")==pending["actor"] and type(op.get("use")) is bool,"没有此角色尚待决定的精准攻击。")
    if op["use"]:
        chosen=op.get("precision_pool",pending["action_op"].get("precision_pool"))
        pool(checks.actor(state,pending["actor"]),chosen)
        if chosen:pending["action_op"]["precision_pool"]=chosen
    state.pop("precision_pending")
    rules_bardic.resume_roll(state,pending,op["use"],sources,out)


def references(card):
    from books import library
    ids=[SOURCE]
    if "战技专家" in card.get("feats",[]):ids.append(FEAT_SOURCE)
    if card.get("subclasses",{}).get("战士")=="战斗大师":
        ids.append(CLASS_SOURCE)
        if card["class_levels"]["战士"]>=10:ids.append(IMPROVED)
    found=[library.read(s) for s in ids]
    proof=[]
    for h in found:
        body=h["text"]
        snippet=body[body.index("精准攻击 Precision Attack。"):body.index("推撞攻击 Pushing Attack。")] if h["id"]==SOURCE else body[:330]
        proof.append({"id":h["id"],"title":h["title"],"quote":snippet.strip()})
    return found,proof


def checkpoint(text,state,world):
    pending=state.get("precision_pending")
    hero=state["party"].get("hero")
    if not hero:return None
    if pending:
        key=pending["actor"]
        choice=answer(text)
        op={"op":"precision_decision","actor":key,"use":choice}
    else:
        if NAME not in text or not state["combat"].get("active") or not re.search("攻击|挥|砍|刺|射",text):return None
        if DECLINED.search(text):return None
        if re.search(r"请问|怎么|为何|能不能|规则|同伴|如果|假设|准备.{0,6}下回合|然后|优势|劣势|重击|借机|偷袭|非致命|猛击|顺便|施法|法术|施放|施展|戏法",text):return None
        if any(k!="hero" and c["name"] in text for k,c in state["party"].items()):return None
        key="hero"
        visible=[k for k,c in state["enemies"].items() if c["name"] in text and not c.get("concealed") and k in state["combat"]["actors"]]
        if len(visible)!=1:return None
        held=hero.get("hands",{})
        mentioned=[w for w in rules_catalog.tables()[1] if w in text]
        if len(mentioned)>1 or mentioned and mentioned[0] not in held.values():return None
        wait=re.search(r"先.{0,10}(?:看|掷|投).{0,10}(?:骰|点数)|再决定",text)
        op={"op":"attack","target":visible[0],"precision":"after" if wait else "now"}
        if "徒手" in text:op["weapon"]="徒手"
        if mentioned:op["weapon"]=mentioned[0]
    if source:=named_pool(text):op["precision_pool"]=source
    refs,proof=references(state["party"][key])
    base={"state":state,"world":world,"recall":"","sources":refs,"evidence":proof,"outcomes":[],"plan":{"ops":[]},"rolls":[]}
    if pending and choice is None:
        return {**base,"fixed_reply":f"刚才采用的 d20 为 {pending['face']}。请回复「使用卓越骰」或「保留」。"}
    n=len(state["rolls"])
    try:result=transactions.apply(state,[op],refs,user_request=text)
    except ValueError as e:return {**base,"fixed_reply":str(e)}
    if state.get("precision_pending"):return {**base,"fixed_reply":"\n".join(result),"outcomes":result}
    message="\n".join(result)
    plan={"ops":[op],"verified":proof,"citations":[h["id"] for h in refs],"intrinsic_time_only":True,
          "road_scene":{"observations":message,"location":world["location"],"minutes":0,"canonical_scene":True,
                        "trail_witnesses":{"hero":hero["id"]},"memories":[{"kind":"event","topic":NAME,"text":message,
                                     "witness":message,"source":"现场","audience":"hero"}]}}
    return {**base,"plan":plan,"outcomes":result,"rolls":state["rolls"][n:]}


def bind_rule_extensions(
    *, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global transactions
    transactions = transactions_provider
