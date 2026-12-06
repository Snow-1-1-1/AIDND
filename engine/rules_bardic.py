"""Bardic Inspiration receipts and spending after the d20, before its outcome."""
from engine import checks
from books import catalog as rules_catalog
from contextvars import ContextVar
import copy
import re
import unicodedata


SOURCE="phb:r53-1559"
JACK_SOURCE="phb:r54-0"
SUPERIOR_SOURCE="phb:r54-1060"
NAME="诗人激励"
SCHEMA="""吟游诗人授予诗人激励用feature+effect/book_binding，附赠动作、60尺、须听见的一名其他生物，10分钟。受益者自己的激励骰用 bardic（与扮演激励 inspiration 分开）。玩家主动花这枚骰时，先 bardic,actor:受益者,mode:reserve,roll:check/save/attack，可给 ability/target/max_face(仅在骰面不高于该值时使用)，后接正常的检定、攻击或触发豁免的行动。若要求先看d20再决定，仅提交 bardic,actor,mode:preview,action_op:{一次该受益者的常规check或attack操作}；下一条聊天回答使用或保留即可。检定与骰值均由引擎生成，mode:cancel仅撤销预留。"""
_phase=ContextVar("bardic_d20_phase",default=None)


def sides(card):
    level=card.get("class_levels",{}).get("吟游诗人",0)
    return 6+2*sum(level>=n for n in (5,10,15))


def jack_bonus(card):
    levels=card.get("class_levels")
    level=levels.get("吟游诗人",0) if levels is not None else card.get("level",0) if card.get("class")=="吟游诗人" else 0
    return checks.proficiency(card)//2 if level>=2 else 0


def jack_question(text,state,world):
    match=re.fullmatch(r"(我|主角|同伴|队友)?(?:现在|目前)?(?:的)?(万事通|先发激励)(?:加多少|加几|的加值是多少|怎么用|是什么|解锁了吗|怎么触发|对先攻有用吗|能加豁免吗)?",text.strip(" 。？！!?"))
    if not match:return
    card=state["party"].get("companion" if match[1] in ("同伴","队友") else "hero")
    superior=match[2]=="先发激励"
    proof=rules_primal.evidence(SUPERIOR_SOURCE if superior else JACK_SOURCE)
    if superior:proof["quote"]=proof["quote"].split("吟游诗人学院",1)[0].strip()
    reply=proof["quote"]
    if card and superior:
        if card.get("class_levels",{}).get("吟游诗人",0)>=20:
            count=card["resources"][NAME]["remaining"]
            reply+=f"\n{card['name']}已取得先发激励，当前剩余 {count} 次诗人激励。"
        else:reply+=f"\n{card['name']}需要达到吟游诗人 20 级才取得先发激励。"
    elif card:
        bonus=jack_bonus(card)
        if bonus:
            reply+=f"\n{card['name']}的熟练加值为 +{checks.proficiency(card)}，万事通可为尚未计入熟练加值的属性检定提供 +{bonus}。先攻属于敏捷检定；攻击和豁免没有这项加值。"
        else:reply+=f"\n{card['name']}需要达到吟游诗人 2 级才取得万事通。"
    return {"state":state,"world":world,"sources":[],"plan":{},"outcomes":[],"evidence":[proof],"fixed_reply":reply}


def die_size(row):
    text=" ".join(str(row.get(k,"")) for k in ("name","consequence","trigger"))
    match=re.search(r"d(6|8|10|12)(?!\d)",unicodedata.normalize("NFKC",text),re.I)
    return int(match[1]) if match else None


def stamp(card,op):
    expected=sides(card)
    printed=die_size(op)
    if printed and printed!=expected:raise ValueError(f"本次激励骰应按吟游诗人职业等级取 d{expected}。")
    if not printed:
        if op["op"]=="effect":op["name"]=str(op.get("name") or NAME)+f"（d{expected}）"
        else:op["consequence"]=str(op.get("consequence",""))+f" 本次激励骰为 d{expected}。"


def receipts(state,key):
    card=checks.actor(state,key)
    for e in card.get("effects",[]):
        if e.get("source")==SOURCE and e.get("until",0)>state["minutes"] and die_size(e):
            yield "effect",e
    for name,b in state.get("book_bindings",{}).items():
        if b.get("source")==SOURCE and b.get("subject") in {key,card["name"]} and (b.get("until") or 0)>state["minutes"] and die_size(b):
            yield name,b


def receipt(state,key):
    rows=list(receipts(state,key))
    if len(rows)!=1:raise ValueError("受益者需持有一枚仍有效且可核对骰型的诗人激励。")
    return rows[0]


def batch(state,ops):
    pending=state.get("bardic_pending")
    if pending and (len(ops)!=1 or ops[0].get("op")!="bardic" or ops[0].get("mode")!="decide"):
        raise ValueError("须先选择是否花掉激励骰，完成刚刚已掷出的检定。")
    if any(o.get("op")=="bardic" and o.get("mode")=="preview" for o in ops) and len(ops)!=1:
        raise ValueError("先看骰面须作为一个独立待定行动。")
    slots={}
    for i,o in enumerate(ops):
        if o.get("op")=="feature" and o.get("name")==NAME:
            end=next((j for j in range(i+1,len(ops)) if ops[j].get("op") in {"feature","cast"}),len(ops))
            links=[v for v in ops[i+1:end] if v.get("source")==SOURCE and v.get("op") in {"effect","book_binding"} and v.get("mode")!="end"]
            if len(links)!=1:raise ValueError("诗人激励须登记给一个受益者，并保存10分钟。")
            slots[id(links[0])]=o
        if o.get("op") not in {"effect","book_binding"} or o.get("mode")=="end" or o.get("source")!=SOURCE:continue
        origin=slots.get(id(o))
        if not origin:raise ValueError("授予诗人激励骰需要此前同一批真实的吟游诗人特性使用。")
        actor=origin.get("actor","hero")
        card=state.get("party",{}).get(actor,{})
        if (card.get("class_levels",{}).get("吟游诗人",0)<1 or o.get("actor","hero")!=actor
                or o.get("minutes")!=10 or o.get("when")!=origin.get("when")):
            raise ValueError("激励骰需与施予者、使用条件和10分钟持续时间匹配。")
        target=origin.get("target")
        unit=state.get("party",{}).get(target) or state.get("enemies",{}).get(target) or {}
        if not target or (o.get("subject") if o["op"]=="book_binding" else o.get("target",actor)) not in {target,unit.get("name")}:
            raise ValueError("诗人激励必须登记在实际受益者身上。")
        stamp(card,o)


def authorized(text,mode):
    if not isinstance(text,str):return False
    last=text.splitlines()[-1]
    if mode=="decide":return answer_text(last) is not None
    if not re.search("激励骰|诗人激励|吟游.*激励",last):return False
    if mode=="preview":return bool(re.search(r"先.{0,12}(看|掷|投)|看.{0,8}(骰面|点数)|再决定",last))
    if mode=="cancel":return bool(re.search("取消|撤销|撤回|不再预留",last))
    if re.search(r"暂时|先留|保留|别用|不用|不使用|不要用|不花|不消耗|不动用|不在.{0,6}掷",last):return False
    return bool(re.search(r"(?:使用|动用|用掉|用|掷|投|花|加上|消耗|预留).{0,12}(?:激励骰|诗人激励)|(?:激励骰|诗人激励).{0,12}(?:掷出|掷掉|用掉|加在|加到|消耗|用于)",last))


def honor_choice(state,text,plan):
    """When the player explicitly asks to see a face, preserve the planned action and defer its outcome."""
    if not authorized(text,"preview"):return
    ops=plan.get("ops",[])
    previews=[o for o in ops if o.get("op")=="bardic" and o.get("mode")=="preview"]
    if previews:
        if len(previews)==1:
            preview=previews[0]
            inner=preview.get("action_op")
            if isinstance(inner,dict) and inner.get("op") not in {"contest","group_check"}:
                inner.setdefault("actor",preview.get("actor","hero"))
        return
    actions=[o for o in ops if o.get("op") in {"check","contest","group_check","group_join","attack","death_save"}]
    if len(actions)!=1 or any(o not in actions and not(o.get("op")=="bardic" and o.get("mode")=="reserve") for o in ops):
        if ops:raise ValueError("玩家要求先看 d20 才决定是否使用诗人激励。请单独规划此次可预览的检定、豁免或攻击。")
        return
    action=actions[0];key=action.get("actor","hero")
    if action["op"]=="group_check":
        from engine.rules_group_checks import members
        choices=members(state,action)
        for k in choices:
            c=state["party"].get(k)
            if c and re.search(r"(?:让|请|由)(?:"+re.escape(c["name"])+("|同伴" if k=="companion" else "")+r")(?:自己)?先(?:看|掷|投)",text):key=k
    if action["op"]=="contest":
        from engine import rules_contests
        left,right=rules_contests.participants(state,action);key=left
        other=state["party"].get(right)
        if other and re.search(r"(?:让|请|由)(?:"+re.escape(other["name"])+r"|同伴)(?:自己)?先(?:看|掷|投)",text):key=right
    receipt(state,key)
    plan["ops"]=[{"op":"bardic","actor":key,"mode":"preview","action_op":action}]


def use_evidence():
    from books import library
    h=library.read(SOURCE)
    match=re.search("在接下来的.*?激励一旦使用即被消耗掉。",h["text"],re.S)
    if not match:raise ValueError("无法核对诗人激励的原文使用时机。")
    return h,{"id":h["id"],"title":h["title"],"quote":match[0]}


def answer_text(text):
    s=re.sub(r"[\s，,。!！?？]","",text)
    if re.fullmatch(r"(?:我|同伴|她|他)?(?:决定)?(?:保留|留着|不用|不使用|不花|不加|跳过|不消耗)(?:这枚|该|我的|她的|他的)?(?:诗人激励骰?|激励骰|骰子)?",s):return False
    if re.fullmatch(r"(?:我|同伴|她|他)?(?:决定)?(?:现在)?(?:用|使用|用掉|花|花掉|加上|消耗|掷)(?:这枚|该|我的|她的|他的)?(?:诗人激励骰?|激励骰|骰子)?",s):return True
    return None


def entropy(sides,draw):
    phase=_phase.get()
    if phase is None:return 1+draw(sides)
    tape=phase["tape"]
    if phase["mode"]=="replay" and phase["index"]<len(tape):
        shape,value=tape[phase["index"]]
        if shape!=sides:raise ValueError("待定检定的骰型已改变。")
        phase["index"]+=1
        return value
    value=1+draw(sides)
    if phase["mode"]=="preview":tape.append([sides,value])
    return value


class _AwaitDecision(Exception):
    pass


def capture_roll(state,actor,kind,action,sources,origin):
    """Roll once on a scratch copy and suspend before attack/check consequences."""
    phase={"mode":"preview","actor":actor,"kind":kind,"origin":origin,"tape":[]}
    token=_phase.set(phase)
    try:
        transactions.apply(copy.deepcopy(state),[copy.deepcopy(action)],sources)
    except _AwaitDecision:
        return {**{k:phase[k] for k in ("actor","kind","origin","tape","faces","face")},"action_op":copy.deepcopy(action)}
    finally:_phase.reset(token)
    raise ValueError("这个行动没有产生可选择加骰的 d20 检定。")


def resume_roll(state,pending,use,sources,out):
    phase={**pending,"mode":"replay","index":0,"use":use,"reached":False}
    token=_phase.set(phase)
    try:out.extend(transactions.apply(state,[pending["action_op"]],sources))
    finally:_phase.reset(token)
    checks.require(phase["reached"],"未能重现此前的待定检定。")


def decision(origin,actor,kind,faces,face):
    phase=_phase.get()
    if not phase or phase.get("origin","bardic")!=origin or phase["actor"]!=actor or phase["kind"]!=kind or phase.get("reached"):
        return None
    phase["reached"]=True
    if phase["mode"]=="preview":
        phase.update(faces=faces[:],face=face)
        raise _AwaitDecision()
    if phase["index"]!=len(phase["tape"]) or faces!=phase["faces"]:
        raise ValueError("待定检定无法重现此前骰面。")
    return phase["use"]


def extra(state,key,attack,save,ability,target,faces,face):
    if not key:return []
    card=checks.actor(state,key)
    kind="attack" if attack else "save" if save else "check"
    spend=decision("bardic",key,kind,faces,face)
    if spend is not None:
        card.pop("bardic_plan",None)
    else:
        plan=card.get("bardic_plan")
        if not plan or plan.get("roll")!=kind or plan.get("ability",save or ability)!=(save or ability) or plan.get("target",target)!=target:return []
        card.pop("bardic_plan",None)
        if plan.get("until",0)<=state["minutes"]:return []
        spend=face<=plan.get("max_face",20)
    if not spend:return []
    slot,row=receipt(state,key)
    n=die_size(row)
    if slot=="effect":card["effects"].remove(row)
    else:
        from engine import item_actions as book_actions
        book_actions.finish_binding(state,slot,"受益者使用了激励骰")
    return [(f"诗人激励 d{n}",checks.dice(n))]


def operate(state,op,out,sources):
    key=op.get("actor","hero");mode=op.get("mode","reserve")
    card=checks.actor(state,key)
    if mode=="cancel":
        card.pop("bardic_plan",None);out.append(f"{card['name']}取消预留激励骰。");return
    if mode=="decide":
        pending=state.get("bardic_pending")
        checks.require(pending and pending["actor"]==key and type(op.get("use")) is bool,"须由刚刚掷骰的受益者决定是否使用。")
        state.pop("bardic_pending")
        resume_roll(state,pending,op["use"],sources,out)
        return
    _,row=receipt(state,key)
    if mode=="reserve":
        kind=op.get("roll");checks.require(kind in {"check","attack","save"},"请选择属性检定、攻击或豁免。")
        plan={"roll":kind,"until":row["until"]}
        if "ability" in op:
            checks.require(op["ability"] in (*rules_catalog.ABILITIES,"death") and kind!="attack","本次预留的属性不适用。")
            plan["ability"]=op["ability"]
        if "target" in op:checks.actor(state,op["target"]);plan["target"]=op["target"]
        if "max_face" in op:plan["max_face"]=checks.integer(op["max_face"],1,20,"触发的最高d20骰面")
        card["bardic_plan"]=plan
        out.append(f"{card['name']}为下一次指定检定预留一枚 d{die_size(row)} 诗人激励。");return
    checks.require(mode=="preview","诗人激励支持 reserve/preview/decide/cancel。")
    action=op.get("action_op")
    checks.require(isinstance(action,dict) and action.get("op") in {"check","contest","group_check","group_join","attack","death_save"} and
              not any(action.get(k) for k in ("passive","when")),"请指定受益者一次真实掷骰的攻击、属性检定或豁免。")
    if action["op"]=="group_check":
        from engine.rules_group_checks import members
        checks.require(key in members(state,action),"受益者须实际参加这次团体检定。")
    elif action["op"]=="contest":
        from engine import rules_contests
        checks.require(key in rules_contests.participants(state,action),"受益者须实际参加这次对抗。")
    else:checks.require(action.get("actor","hero")==key,"这次掷骰须由受益者进行。")
    kind="attack" if action["op"]=="attack" else "save" if action.get("save") or action["op"]=="death_save" else "check"
    pending=capture_roll(state,key,kind,action,sources,"bardic")
    state["bardic_pending"]=pending
    out.append(f"{card['name']}掷出的 d20 为 {pending['faces']}，采用 {pending['face']}。现在使用 d{die_size(row)} 诗人激励，还是保留？")


def bind_rule_extensions(
    *, rules_primal_provider, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global rules_primal, transactions
    rules_primal = rules_primal_provider
    transactions = transactions_provider
