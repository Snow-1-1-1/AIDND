"""DMG 180–181 conversation reactions. NPC motives stay behind the screen."""
from engine import checks
from books import catalog as rules_catalog
from engine import rules_charm
from engine import rules_feat_support
from engine import rules_forms
import re

from books import book_tables
from books import library


ATTITUDES=("敌对","冷漠","友善")
RISKS=("无","轻微","重大")
ALIASES={"hostile":"敌对","indifferent":"冷漠","冷淡":"冷漠","friendly":"友善","友好":"友善",
         "none":"无","minor":"轻微","较小":"轻微","major":"重大"}
SKILLS={"游说","欺瞒","威吓"}
SCHEMA="""
社交请先扮演。对已在场的NPC提出有结果的请求，用social_request：actor、npc（沿用姓名；有单位用target传稳定id）、
request（具体要对方做什么）、risk:none/minor/major（由NPC承担的风险或牺牲）、skill:游说/欺瞒/威吓、approach（当场的说辞或行为）。
初遇传attitude:friendly/indifferent/hostile与attitude_reason（已知私下动机或互动事实），以后沿用。实际触及理想、牵绊、缺点或冒犯时可传
shift:improve/worsen、shift_reason，默认只在本场交谈生效。重大事件有永久后果时permanent:true。协助者必须实际参与，contributors:[{actor,effect:help/hinder,reason}]。
特定敌对NPC确实断绝外交时可传closed_reason。不能借玩家宣称或自然20强迫对方；没有交谈结果的闲聊无需掷骰。
同场重复同一请求时填changed，说明主持为何允许再试（如换人致歉、新证据、改变条件）；单纯反复要骰则沿用已有答复。交谈确已结束时end_conversation(npc或target)。social_request之后可用when:success/failure。
"""


def relevant(text):
    return bool(re.search(r"游说|说服|谈判|讨价|议价|交涉|威吓|威胁|欺瞒|劝说|劝服|拉拢|求情|央求|套话|请求.{0,16}(?:帮|借|带|给|交|开|放|救|冒险)",text))


def references(text):
    if not relevant(text) and not re.search(r"(?:请|让).{1,16}(?:当面|当众|公开)复述",text):return []
    table=book_tables.local_tables()["dmg:t-reaction"]
    return [library.read(src) for src in table.sources]


def _value(value,allowed,label):
    value=ALIASES.get(value,value) if isinstance(value,str) else value
    checks.require(value in allowed,f"{label}须为{'、'.join(allowed)}")
    return value


def _group(line):
    if "重大" in line:return 2
    if "较小" in line:return 1
    if "不承担风险" in line:return 0
    if "不提供帮助" in line:return -1
    if "作对" in line:return -2
    raise ValueError("本地城主指南对话反应表缺少可识别的结果")


def _identity(state,op):
    if key:=op.get("target"):
        checks.require(key not in state["party"],"用实际在场的NPC作为谈话对象")
        npc=checks.actor(state,key)
        checks.require(rules_feat_support.awake(npc),"该NPC当前不能进行交谈")
        return key,npc["name"]
    name=checks.string(op.get("npc"),"场上NPC姓名",80)
    found=[k for k,v in state["enemies"].items() if name in (k,v["name"])]
    if found:
        checks.require(len(found)==1,"同名NPC请用target指定其编号")
        return _identity(state,{"target":found[0]})
    return name,name


def end(state,op,out):
    npc,name=_identity(state,op)
    contact=state.get("social_contacts",{}).get(npc)
    checks.require(contact and contact.get("session"),"当前没有与这位NPC进行中的对话")
    contact.pop("session");out.append(f"与{name}的这场交谈结束了。")


def _session(state,op,key,name):
    contacts=state.setdefault("social_contacts",{})
    if key not in contacts:
        initial=_value(op.get("attitude"),ATTITUDES,"起始态度")
        reason=checks.string(op.get("attitude_reason"),"既有态度依据",260)
        contacts[key]={"name":name,"baseline":initial,"reason":reason,"requests":[]}
    contact=contacts[key];loc=state.get("scene_location","")
    existing=contact.get("session")
    if not existing or existing["location"]!=loc:
        contact["session"]={"location":loc,"starting":contact["baseline"],"current":contact["baseline"],"requests":[]}
    session=contact["session"]
    if op.get("attitude"):
        given=_value(op["attitude"],ATTITUDES,"态度")
        checks.require(given in (session["starting"],session["current"],rules_charm.current(state,op.get("actor","hero"),key,session["current"])),"须沿用已登记的态度；角色扮演带来变化时传shift与依据")
    if op.get("shift"):
        direction={"improve":1,"worsen":-1}.get(checks.string(op["shift"],"态度变化",16))
        checks.require(direction,"态度变化仅可为improve或worsen")
        reason=checks.string(op.get("shift_reason"),"这次对话如何打动或冒犯对方",260)
        cid=rules_charm.relation_key(state,op.get("actor","hero"));tid=rules_charm.relation_key(state,key)
        relation=state.get("social_magic_memory",{}).get(tid,{}).get(cid,{})
        if relation.get("attitude"):
            start=ATTITUDES.index(relation["attitude"])
            before=ATTITUDES.index(session.get("personal",{}).get(cid,relation["attitude"]))
            shifted=ATTITUDES[min(2,start+1,max(0,start-1,before+direction))]
            session.setdefault("personal",{})[cid]=shifted
            if op.get("permanent"):relation.update(attitude=shifted,reason=reason)
            return contact,session
        start=ATTITUDES.index(session["starting"])
        current=ATTITUDES.index(session["current"])
        new=ATTITUDES[max(0,start-1,min(2,start+1,current+direction))]
        session.update(current=new,shift_reason=reason)
        if op.get("permanent"):contact.update(baseline=new,reason=reason)
    return contact,session


def _help(state,key,op):
    helpers=op.get("contributors",[])
    checks.require(isinstance(helpers,list),"contributors须为参与者数组")
    seen=set();effects=set()
    for h in helpers:
        checks.require(isinstance(h,dict),"协助者须说明人物与贡献")
        actor=h.get("actor")
        checks.require(actor in state["party"] and actor!=key and actor not in seen and
                  rules_feat_support.awake(checks.actor(state,actor)),"须由实际参与对话的另一位清醒同伴协助")
        seen.add(actor);modifier=h.get("effect")
        checks.require(modifier in ("help","hinder"),"贡献须为help或hinder")
        checks.string(h.get("reason"),"实际说或做了什么",260);effects.add(modifier)
    return effects


def request(state,op,out):
    key=op.get("actor","hero");speaker=checks.actor(state,key)
    checks.require(key in state["party"] and rules_feat_support.awake(speaker),"须由能够行动且参与对话的角色提出请求")
    checks.require(not rules_forms.active(speaker) or rules_forms.wild(speaker) and rules_forms.active(speaker).get("form_languages") or op.get("channel")=="gesture","当前形态不能说话，可尝试对方能理解的非语言行动")
    npc,name=_identity(state,op)
    risk=_value(op.get("risk"),RISKS,"请求风险")
    label=checks.string(op.get("skill"),"交涉技能",20)
    skill=rules_catalog.SKILL_ALIAS.get(label,label)
    checks.require(skill in SKILLS,"选择符合实际交谈方式的游说、欺瞒或威吓")
    asked=checks.string(op.get("request"),"具体请求",260)
    approach=checks.string(op.get("approach"),"实际交谈方式",350)
    contact,session=_session(state,op,npc,name)
    history=contact["requests"]
    attitude=rules_charm.current(state,key,npc,session["current"])
    magic_help=rules_charm.advantages(state,key,npc,"cha",{})
    if asked in session["requests"]:
        last=next(h for h in reversed(history) if h["request"]==asked)
        changed_magic=last.get("actor")==speaker["id"] and (last["attitude"]!=attitude or last.get("friends",False)!=magic_help)
        if not (op.get("changed") or op.get("shift_reason") or changed_magic):
            out.append(f"{name}仍然"+("愿意" if last["accepted"] else "没有答应")+"此前的请求。")
            return last["accepted"]
        if not changed_magic:checks.string(op.get("changed") or op["shift_reason"],"这次再试为何可能有效",260)
    want=RISKS.index(risk)
    table=book_tables.local_tables()["dmg:t-reaction"]
    rows=[(int(dc),_group(line)) for stance,dc,line in table.rows if stance==attitude]
    checks.require(len(rows)==3,"缺少城主指南对话反应表")
    dc=next((dc for dc,group in rows if group>=want),None)
    helpers=_help(state,key,op)
    response=-3;total=None
    if op.get("closed_reason"):
        checks.require(attitude=="敌对","只有确实完全拒绝外交的敌对生物可直接判外交无效")
        checks.string(op["closed_reason"],"无法通过外交影响此NPC的现场依据",260)
        response=-2
    elif dc==0 and not op.get("roll"):
        response=0
    else:
        from engine.knowledge_domain import check_bonus
        training=check_bonus(speaker,"cha",skill,None,False)
        bonus=checks.mod(speaker,"cha")+checks.dragon_interaction_bonus(speaker,state,npc,"cha",training)
        # Where the request is beyond the best row, the roll still determines how the NPC responds.
        checks.d20(state,out,f"{speaker['name']}向{name}{skill}",bonus,dc or 0,int("help" in helpers),True,
              actor_key=key,target_key=npc if npc in state["enemies"] else None,ability="cha",
              disadvantage="hinder" in helpers,one_shot=op.get("use_effect",False),context={"skill":skill,"social":True,"social_npc":npc})
        roll=state["rolls"][-1];total=roll.get("total")
        if total is not None:response=max((group for threshold,group in rows if total>=threshold),default=-3)
        if not op.get("hidden") and total is not None:out.append(f"{speaker['name']}的魅力（{skill}）检定合计 {total}。")
    accepted=response>=want
    if accepted:message=f"{name}愿意应下“{asked}”。"
    elif response==-2:message=f"{name}拒绝了“{asked}”，并可能出面阻挠。"
    elif response==-1:message=f"{name}对此保持中立，没有答应“{asked}”。"
    elif response==-3:message=f"{name}没有答应“{asked}”，具体回应由主持依现场决定。"
    else:message=f"{name}没有答应“{asked}”所要求的代价，仍愿考虑"+("不承担风险的帮助。" if response==0 else "较小的风险或牺牲。")
    out.append(message)
    event={"actor":speaker["id"],"request":asked,"risk":risk,"approach":approach,"skill":skill,"attitude":attitude,
           "total":total,"dc":dc,"reaction":response,"accepted":accepted,"minute":state["minutes"],"source":table.sources[0]}
    for k in ("contributors","changed","closed_reason"):
        if op.get(k):event[k]=op[k]
    if magic_help:event["friends"]=True
    history.append(event);session["requests"].append(asked)
    return accepted
