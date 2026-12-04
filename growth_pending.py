"""Player-owned, interruptible level choices. The submitted level op remains authoritative."""
import re

import library
import rules
import rules_paths

KEY="pending_advancement"
MASTER="战斗大师"
MARTIAL="战技"
ART="战争学徒"
REFERENCES=("phb:r73-352","phb:r73-683","phb:r74-189")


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


def begin(state,actor,op,needs=()):
    c=state["party"][actor]
    p={"id":c["id"],"level":c["level"],"class":op["class"],"class_level":c["class_levels"].get(op["class"],0)}
    if "hp_method" in op:p["hp_method"]=op["hp_method"]
    if op.get("subclass")==MASTER:p.update(subclass=MASTER,maneuvers=[],tool=None)
    else:
        kind="feat" if "feat" in op else "subclass" if "subclass" in op else "multiclass"
        p.update(kind=kind,choice=op.get(kind,op["class"]),options={},needs=list(needs))
    state.setdefault(KEY,{})[actor]=p


def guard(state,actor,op):
    p=get(state,actor)
    if not p:return
    if "hp_method" in p:rules.require(op.get("hp_method","fixed")==p["hp_method"],"须保留已选的升级生命值方式")
    if "kind" in p:
        import growth_options
        return growth_options.guarded(state,actor,op,p)
    choices=op.get("choices",{})
    rules.require(op.get("class",state["party"][actor]["class"])==p["class"] and op.get("subclass")==p["subclass"],
                  "正在补选战斗大师，此次升级须保留已指定的职业与子职。")
    maneuvers=choices.get(MARTIAL);tool=choices.get(ART)
    rules.require(isinstance(maneuvers,list) and len(maneuvers)==3 and set(p["maneuvers"])==set(maneuvers)
                  and p["tool"] and tool==[p["tool"]],
                  "战斗大师需明确三项不同战技和一项工匠工具，并保留已选内容。")


def evidence():
    refs=[]
    for key in REFERENCES:
        h=library.read(key);refs.append({"id":key,"title":h["title"],"quote":h["text"].split("\n",1)[-1][:300].strip()})
    return refs


def checkpoint(state,world,text):
    sessions=state.get(KEY,{})
    if not sessions:return None
    raw=re.sub(r"\s+","",text).strip("。！!")
    role=re.match(r"(?:我)?(?:为|给|帮|让)?(主角|同伴)(?:的)?[，,:：]?",raw)
    if role:raw=raw[role.end():]
    live=[k for k in sessions if get(state,k)]
    actor=("hero" if role[1]=="主角" else "companion") if role else live[0] if len(live)==1 else None
    candidate=get(state,actor)
    if candidate and "kind" in candidate:
        import growth_options
        return growth_options.checkpoint(state,world,raw,actor,candidate)
    if len(live)>1 and actor is None and re.search(r"我选|补选|选择|这次升级",raw) and not re.search(r"[?？]|然后|先去",raw):
        return {"state":state,"world":world,"plan":{},"sources":[],"evidence":[],"recall":"","outcomes":[],
                "fixed_reply":"两位队员各有待选升级，请说明是为主角还是同伴选择。"}
    cancel=re.fullmatch(r"(?:我)?(?:先)?(?:取消|放弃)(?:这次|之前的|刚才的|待选的)?(?:战斗大师)?(?:的)?(?:升级|升职|补选)",raw)
    resume=re.fullmatch(r"(?:我)?(?:继续|接着)(?:之前的|上次的|刚才的|待选的)?(?:战斗大师)?(?:的)?(?:升级|升职|补选|选战技)",raw)
    known=rules_paths.MANEUVERS+rules.build.ARTISAN
    names=re.findall("|".join(map(re.escape,sorted(known,key=len,reverse=True))),raw)
    rest=re.sub("|".join(map(re.escape,known)),"",raw)
    if not (cancel or resume):
        # A standalone choice list is safe; other actions and open questions stay with the DM.
        if not names or not re.fullmatch(r"(?:三项|两项|一项|三个|最后|剩下|另外|补上|补选|再选|先选|选取|选择|我选|选|定为|战技|战争学徒|工匠工具|工具|熟练项|熟练|我要|我|分别|就是|是|为|的|和|及|与|还|、|[，,；;：:「」])*",rest):
            return None
    ck={"state":state,"world":world,"sources":[],"evidence":evidence(),"recall":"","plan":{},"outcomes":[]}
    if actor is None:
        if not live:
            for k in list(sessions):remove(state,k)
            return {**ck,"fixed_reply":"原来的待选角色已变更，这份选择已经失效。"}
        return {**ck,"fixed_reply":"两位队员各有待选升级，请说明是为主角还是同伴选择。"}
    p=get(state,actor)
    if not p:
        remove(state,actor)
        return {**ck,"fixed_reply":"这个角色位置没有有效的待选升级。"}
    c=state["party"][actor]
    if cancel:
        remove(state,actor);return {**ck,"fixed_reply":c["name"]+"已取消这次待选升级，保留原职业等级与经验。"}
    if c["status"]!="alive" or c["level"]>=20 or c["xp"]<library.xp_thresholds()[c["level"]] or c.get("form_state",{}).get("layers"):
        return {**ck,"fixed_reply":"角色目前不符合这次升级资格，已作的选择仍保留。"}
    maneuvers=[n for n in names if n in rules_paths.MANEUVERS]
    tools=[n for n in names if n in rules.build.ARTISAN]
    if len(maneuvers)!=len(set(maneuvers)) or len(set(p["maneuvers"]+maneuvers))>3 or len(tools)>1 or (tools and p["tool"] and tools[0]!=p["tool"]):
        return {**ck,"fixed_reply":"需选三项不同战技和一种工匠工具，原来已确认的选择仍保留。"}
    if tools and tools[0] in c.get("tools",[]):return {**ck,"fixed_reply":"角色已熟练该工具。请选择另一种工匠工具。"}
    selected=list(dict.fromkeys(p["maneuvers"]+maneuvers));tool=tools[0] if tools else p["tool"]
    p.update(maneuvers=selected,tool=tool)
    if len(selected)<3 or not tool:
        needs=("；还需 "+str(3-len(selected))+" 项战技" if len(selected)<3 else "")+("；还需一种工匠工具" if not tool else "")
        return {**ck,"fixed_reply":f"{c['name']}仍待升战斗大师。战技：{'、'.join(selected) or '待选'}；工匠工具：{tool or '待选'}"+needs+"。"}
    op={"op":"level","actor":actor,"class":p["class"],"subclass":p["subclass"],"choices":{MARTIAL:selected,ART:[tool]}}
    if "hp_method" in p:op["hp_method"]=p["hp_method"]
    try:out=rules.apply(state,[op],user_request=text)
    except ValueError as err:return {**ck,"fixed_reply":str(err)}
    from growth_drafts import hp_evidence,health_receipt
    updated=state["party"][actor]
    ck["evidence"].append(hp_evidence(p["class"]))
    return {**ck,"fixed_reply":f"{updated['name']}现在是战士 {updated['class_levels']['战士']} 级、战斗大师。战技为{'、'.join(selected)}，战争学徒获得{tool}熟练。"+health_receipt(out,c["max_hp"],updated["max_hp"]),"plan":{"ops":[op]},"outcomes":out}
