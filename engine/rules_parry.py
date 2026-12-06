"""PHB Chinese v1.72 p74. Replay the interrupted native attack before applying HP."""
from engine import rules_feat_support
from engine import checks
from engine import rules_build
import copy
from contextvars import ContextVar
import re

from engine import rules_precision as precision

NAME="格挡"
_frame=ContextVar("parry_rolls",default=None)
SCHEMA="战技格挡按本地PHB74。maneuver(name:格挡,mode:ask或auto,target:可选特定攻击者)，预定询问或授权自动格挡下次实际近战伤害。mode:cancel撤回。parry_decision(actor:防守者,use:true/false)以原攻击与伤害骰恢复。这版中译只扣卓越骰。"


class Pause(Exception):
    def __init__(self,question):self.question=question


def entropy(sides,draw):
    frame=_frame.get()
    if frame is None:return draw()
    i=frame["index"];tape=frame["tape"]
    if i<len(tape):
        size,value=tape[i]
        if size!=sides:raise ValueError("格挡待决攻击的骰型改变，原伤害尚未结算。")
    else:
        value=draw();tape.append([sides,value])
    frame["index"]+=1
    return value


def answer(text):
    text=re.sub(r"[。！!，,\s]","",text)
    if re.fullmatch(r"(?:我|这次|现在|决定)*(?:保留|不用|不使用|不消耗|放弃)(?:这次|我的|这枚)?(?:格挡|卓越骰|专长骰|职业骰)?",text):return False
    if re.fullmatch(r"(?:我|这次|现在|决定)*(?:使用|发动|用|选择|进行|消耗)?(?:格挡|这枚卓越骰|卓越骰|职业骰|专长骰)",text):return True
    return None


def prompt(state,pending):
    q=pending["question"]
    decision="使用职业骰、使用专长骰，还是保留卓越骰？" if q.get("pools") else "使用格挡，还是保留卓越骰？"
    return f"{checks.actor(state,q['attacker'])['name']}的近战攻击命中{checks.actor(state,q['defender'])['name']}。伤害掷出{q['raw']}点，按当前防护将承受{q['expected']}点。"+decision


def endurance_answer(text):
    line=text.strip(" 。！？!?")
    if line in {"用","使用","发动","使用坚韧不屈","发动坚韧不屈","保留1点生命值"}:return True
    if line in {"不用","放弃","不使用","保留次数","这次不用"}:return False


def endurance_prompt(state,pending):
    name=state["party"][pending["question"]["actor"]]["name"]
    return f"{name}即将降至 0 生命值。使用坚韧不屈保留 1 点生命值，还是保留次数？"


def fighter_save_answer(text):
    line=text.strip(" 。！？!?")
    if line in {"重掷","我重掷","使用不屈","用不屈重掷","发动不屈"}:return True
    if line in {"不用","放弃","不重掷","保留次数","保留原结果"}:return False


def fighter_save_prompt(state,pending):
    q=pending["question"]
    if q.get("hidden"):return "一次秘密豁免可以使用不屈。要重掷，还是保留次数？"
    return f"{state['party'][q['actor']]['name']}的{q['reason']}未通过（d20 {q['faces']}，合计 {q['total']}）。要使用不屈重掷，还是保留次数？"


def diamond_answer(text):
    line=text.strip(" 。！？!?")
    if line in {"重掷","我重掷","使用金刚魂","花气重掷","好"}:return True
    if line in {"放弃","保留气","保留原结果","不用","不重掷"}:return False


def diamond_prompt(state,pending):
    q=pending["question"]
    detail=f"（d20 {pending['public_faces']}，合计 {q['total']}）" if pending.get("public_faces") else ""
    return f"{state['party'][q['actor']]['name']}豁免失败{detail}。是否用金刚魂花 1 点气重掷并采用新结果？可回复“重掷”或“保留气”。"


def weapon_answer(text):
    line=text.strip(" 。！!")
    if line in {"重掷","我重掷","重掷这枚"}:return True
    if line in {"保留","保留这枚","不重掷"}:return False


def weapon_prompt(state,pending):
    q=pending["question"]
    return f"{q['weapon']}的原始伤害骰为 {q['faces']}。第 {q['index']+1} 枚是 {q['faces'][q['index']]}，要使用巨武器战斗吗？回复“重掷”或“保留”。"


def optional(actor,feature,prompt):
    return decide({"type":"optional","actor":actor,"feature":feature,"prompt":prompt})


REPLY_OPTIONS={
    "optional_pending":("采用","保留"),
    "weapon_die_pending":("重掷这枚","保留这枚"),
    "primal_pending":("使用不屈勇武","保留原总值"),
    "relentless_pending":("发动坚韧狂暴","放弃这次体质豁免"),
    "endurance_pending":("使用坚韧不屈","保留次数"),
    "fighter_save_pending":("用不屈重掷","保留次数"),
    "diamond_pending":("花气重掷","保留气"),
    "parry_pending":("使用格挡","保留卓越骰"),
}


def pending_type(state):
    return next((key for key in REPLY_OPTIONS if state.get(key)),None)


def options(key):
    if key=="optional_pending":
        return "optional_decision","actor",lambda text:{"采用":True,"保留":False}.get(text.strip(" 。！")),lambda state,p:p["question"]["prompt"]+"（采用 / 保留）"
    if key=="weapon_die_pending":return "weapon_die_decision","actor",weapon_answer,weapon_prompt
    if key=="endurance_pending":return "endurance_decision","actor",endurance_answer,endurance_prompt
    if key=="fighter_save_pending":return "fighter_save_decision","actor",fighter_save_answer,fighter_save_prompt
    if key=="diamond_pending":
        return "diamond_decision","actor",diamond_answer,diamond_prompt
    if key=="primal_pending":
        from engine import rules_primal
        return "primal_decision","actor",rules_primal.answer,rules_primal.prompt
    if key=="relentless_pending":
        from engine import rules_rage
        return "relentless_decision","actor",rules_rage.answer,rules_rage.prompt
    return "parry_decision","defender",answer,prompt


def run(execute,state,ops,sources,kwargs):
    """Only armed batches need a die tape. A decision resumes the entire atomic batch."""
    from engine import rules_primal as primal
    from engine import rules_rage
    pending_key=pending_type(state)
    p=state.get(pending_key)
    if p:
        command,field,reader,describe=options(pending_key)
        checks.require(isinstance(ops,list) and len(ops)==1 and isinstance(ops[0],dict) and ops[0].get("op")==command,describe(state,p))
        op=ops[0];q=p["question"]
        checks.require(q[field]==op.get("actor","hero") and type(op.get("use")) is bool,"须由持有该项能力的角色决定。")
        if kwargs.get("user_request") is not None:
            checks.require(reader(kwargs["user_request"]) is op["use"],"请按角色的实际选择使用或保留。")
        tape=copy.deepcopy(p["tape"]);choices=[*p["choices"],{**q,"use":op["use"]}]
        if pending_key=="parry_pending" and op["use"]:
            selected=precision.named_pool(kwargs.get("user_request") or "") or op.get("maneuver_pool")
            if q.get("pools"):
                checks.require(selected in q["pools"],"请选择使用职业骰或使用专长骰。")
                choices[-1]["selected_pool"]=selected
            elif selected:
                reserve_pool=state["combat"].get("parry_reserves",{}).get(q["defender"],{}).get("pool")
                checks.require(selected in precision.available(checks.actor(state,q["defender"]),NAME) and reserve_pool in (None,selected),"所选来源与预定格挡不符。")
                choices[-1]["selected_pool"]=selected
        ops,sources,kwargs=p["ops"],p["sources"],p["kwargs"]
        work=copy.deepcopy(state);work.pop(pending_key)
    else:
        if isinstance(ops,list) and any(isinstance(o,dict) and o.get("op") in ("parry_decision","primal_decision","relentless_decision","diamond_decision","endurance_decision","fighter_save_decision","weapon_die_decision") for o in ops):raise ValueError("没有待结算的掷骰选择。")
        armed=any(row["mode"]=="ask" for row in state.get("combat",{}).get("parry_reserves",{}).values())
        arming=isinstance(ops,list) and any(isinstance(o,dict) and o.get("name")==NAME and o.get("mode")=="ask" for o in ops)
        asking=primal.may_ask(state,kwargs.get("user_request")) or rules_rage.may_ask(state,ops)
        if isinstance(ops,list):
            asking=asking or any(isinstance(o,dict) and o.get("great_weapon_reroll")=="ask" for o in ops)
        monk=any(rules_build.diamond_soul(card) for card in state.get("party",{}).values())
        optional_resource=any(card.get("resources",{}).get(name,{}).get("remaining",0)>0
                              for card in state.get("party",{}).values() for name in ("不屈","坚韧不屈","幸运点"))
        asking=asking or any(c.get("class_levels",{}).get("游荡者",0)>=5 or c.get("class_levels",{}).get("武僧",0)>=3 for c in state.get("party",{}).values())
        if _frame.get() or not (armed or arming or asking or monk or optional_resource):return primal.run(execute,state,ops,sources,kwargs)
        tape=[];choices=[];work=state
    frame={"tape":tape,"index":0,"choices":choices,"step":0}
    token=_frame.set(frame)
    try:
        result=primal.run(execute,work,ops,sources,kwargs)
        if work is not state:state.clear();state.update(work)
        return result
    except Pause as exc:
        key={"optional":"optional_pending","indomitable":"primal_pending","relentless":"relentless_pending","endurance":"endurance_pending","fighter_save":"fighter_save_pending","diamond":"diamond_pending","weapon_die":"weapon_die_pending"}.get(exc.question.get("type"),"parry_pending")
        if p:state.pop(pending_key)
        state[key]={"question":exc.question,"tape":tape,"choices":choices,"ops":copy.deepcopy(ops),
                    "sources":copy.deepcopy(list(sources)),"kwargs":copy.deepcopy(kwargs)}
        if getattr(exc,"public_rolls",None):state[key]["public_rolls"]=exc.public_rolls
        if getattr(exc,"public_faces",None):state[key]["public_faces"]=exc.public_faces
        return [options(key)[3](state,state[key])]
    except ValueError as exc:
        if not p:raise
        state.pop(pending_key)
        if pending_key!="parry_pending":return [f"原行动有未满足的条件，检定及后续操作均已撤回。{exc}"]
        return [f"原行动有未满足的条件，整批撤回；本次伤害和卓越骰尚未结算。{exc}"]
    finally:_frame.reset(token)


def reserve(state,op,out):
    a=op.get("actor","hero");other=op.get("target")
    store=state["combat"].setdefault("parry_reserves",{})
    if op.get("mode")=="cancel":
        checks.require(a in store,"没有预定的格挡。")
        store.pop(a);out.append(f"{checks.actor(state,a)['name']}取消预定格挡。");return
    checks.require(op.get("mode") in ("ask","auto"),"请选择遇到近战伤害时询问，或预定自动格挡。")
    rules_maneuvers.real_positions(state,a,*([other] if other else []))
    checks.require(other!=a,"格挡应对其他生物的近战攻击。")
    if op["mode"]=="ask" and not op.get("maneuver_pool"):precision.available(checks.actor(state,a),NAME)
    else:precision.pool(checks.actor(state,a),op.get("maneuver_pool"),NAME)
    store[a]={"mode":op["mode"],"target":other,"pool":op.get("maneuver_pool")}
    out.append("下次符合条件的近战伤害掷出后将询问是否格挡。" if op["mode"]=="ask" else "已授权在下次符合条件的近战攻击造成伤害时格挡。")


def can_prompt():
    return _frame.get() is not None


def decide(question,*,public_faces=None):
    frame=_frame.get()
    if frame is None:raise ValueError("请在一次可保存的行动内选择。")
    i=frame["step"];frame["step"]+=1
    if i==len(frame["choices"]):
        pending=Pause(question)
        pending.public_faces=public_faces
        raise pending
    choice=frame["choices"][i]
    if not all(choice.get(k)==v for k,v in question.items() if k!="pools" or k in choice):raise ValueError("此前待决的行动或骰值已经改变。")
    return choice.get("selected_pool",choice["use"])


def reduction(s,a,b,raw,expected,out,attack_roll_start=None):
    policy=s["combat"].get("parry_reserves",{}).get(b)
    if not policy or policy["target"] not in (None,a) or not a or a==b or not expected:return 0
    target=checks.actor(s,b)
    if not rules_feat_support.awake(target):return 0
    try:
        pools=precision.available(target,NAME)
        deferred=policy["mode"]=="ask" and not policy["pool"] and len(pools)>1
        if not deferred:resource,size=precision.pool(target,policy["pool"],NAME)
    except ValueError:
        s["combat"]["parry_reserves"].pop(b);out.append("预定格挡已无可用卓越骰。");return 0
    question={"defender":b,"attacker":a,"raw":raw,"expected":expected}
    if deferred:question["pools"]=list(pools)
    if policy["mode"]=="ask":
        try:
            use=decide(question)
        except Pause as exc:
            if attack_roll_start is not None:
                exc.public_rolls=[{"text":r["text"],"faces":r["faces"]} for r in s["rolls"][attack_roll_start:]
                                  if r["faces"] and not r.get("hidden")]
            raise
    else:use=True
    s["combat"]["parry_reserves"].pop(b)
    if not use:
        out.append(f"{target['name']}保留格挡卓越骰。");return 0
    if deferred:resource,size=precision.pool(target,use if isinstance(use,str) else None,NAME)
    target["resources"][resource]["remaining"]-=1
    die=attacks.damage_roll(s,f"1d{size}",out,"格挡卓越骰")
    amount=min(raw,max(0,die+checks.mod(target,"dex")))
    out.append(f"{target['name']}格挡，使此次近战伤害减少{amount}点。")
    return amount


def bind_rule_extensions(
    *, attacks_provider, rules_maneuvers_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, rules_maneuvers
    attacks = attacks_provider
    rules_maneuvers = rules_maneuvers_provider
