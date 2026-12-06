"""Initial ability scores and the player's allocation of a saved six-roll pool."""
from engine import checks
from collections import Counter
import re

from books import library

GENERATE="phb:r12-1647"
VARIANT="phb:r13-695"
COST_TABLE="phb:r13-1029"
MODIFIERS="phb:r13-1114"
NAMES=dict(zip(("str","dex","con","int","wis","cha"),"力量 敏捷 体质 智力 感知 魅力".split()))
ATTR={name:key for key,name in NAMES.items()}
STANDARD=(15,14,13,12,10,8)
COST=(0,1,2,3,4,5,7,9)
METHODS={"array":"标准数组","point_buy":"27点购点","rolled":"掷骰"}
TOPIC=re.compile(r"初始属性|起始属性|建卡属性|掷.{0,4}六组|4d6|购点|标准数组",re.I)
SCHEMA=("玩家还在分配初始属性时用 roll_abilities(actor) 或 assign_abilities(actor,abilities:{str:实际值,…})。"
        "读取此角色位的 pending_abilities 与 ability_allocations。玩家亲自分配的数值优先；只在授权代选时按职业优先顺序填余项。"
        "create 使用 score_method:rolled、array 或 point_buy，abilities 始终是种族加值前的数值。角色位使用 hero 或 companion。")


def refs(method):
    ids=[GENERATE,MODIFIERS]
    if method=="point_buy":ids[1:1]=[VARIANT,COST_TABLE]
    result=[]
    for sid in ids:
        row=library.read(sid)
        body=row["text"].split("\n",2)[2]
        if sid==GENERATE:
            body=body[body.index("随机产生"):body.index("在分配完属性后")]
        result.append({"id":sid,"title":row["title"],"quote":body.strip()})
    return result


def pending(state,role):
    pool=state.get("pending_abilities",{}).get(role)
    if not pool:return None
    return {"pool":list(pool),"assigned":dict(state.get("ability_allocations",{}).get(role,{})),
            "dice":[list(v) for v in state.get("ability_draws",{}).get(role,[])]}


def roll(state,role,out):
    checks.require(role in {"hero","companion"},"请选择主角或同伴。")
    current=state["party"].get(role)
    checks.require(not current or current["status"]=="dead","在世角色不能重掷初始属性")
    if prior:=pending(state,role):
        out.append("已掷出的六项属性："+str(prior["pool"]));return
    rows=[[checks.dice(6) for _ in range(4)] for _ in range(6)]
    scores=[sum(row)-min(row) for row in rows]
    for index,(faces,total) in enumerate(zip(rows,scores),1):
        checks.record(state,out,f"第{index}组初始属性4d6弃最低：{faces} → {total}",faces,total=total)
    state.setdefault("pending_abilities",{})[role]=scores
    state.setdefault("ability_draws",{})[role]=rows


def assign(state,role,choices,out):
    draft=pending(state,role)
    checks.require(draft and (role not in state["party"] or state["party"][role]["status"]=="dead"),"请先为这个角色位掷出六项初始属性。")
    checks.require(isinstance(choices,dict) and choices and set(choices)<=set(NAMES) and all(type(v) is int for v in choices.values()),"请指定属性和对应的实际骰值。")
    merged=merged_assignment(draft,choices)
    state.setdefault("ability_allocations",{})[role]=merged
    out.append("已分配"+"、".join(NAMES[k]+str(v) for k,v in merged.items())+"。")


def merged_assignment(draft,choices):
    merged={**draft["assigned"],**choices}
    if Counter(merged.values())-Counter(draft["pool"]):
        raise ValueError("这次分配超出了实际骰值或相同数值的可用次数。可在同一句中交换两项。")
    return merged


def scores_for(state,op,priority):
    role=op.get("actor","hero"); draft=pending(state,role)
    method=op.get("score_method")
    checks.require(method in (None,*METHODS),"属性方式须为标准数组、购点或实际掷骰。")
    supplied=op.get("abilities")
    if supplied is not None:
        checks.require(isinstance(supplied,dict) and set(supplied)==set(NAMES) and all(type(v) is int for v in supplied.values()),"需要六项种族加值前的整数属性。")
    if not method:
        if draft:
            if len(draft["assigned"])==6 or supplied is not None and isinstance(supplied,dict) and Counter(supplied.values())==Counter(draft["pool"]):
                method="rolled"
            else:raise ValueError("这个角色位已掷出六项初始属性。请先分配骰值，或明确选择标准数组、购点或委托分配。")
        elif supplied is None or isinstance(supplied,dict) and sorted(supplied.values())==sorted(STANDARD):method="array"
        else:method="point_buy"
    if method=="rolled":
        checks.require(bool(draft),"请先执行 roll_abilities 掷出六项属性")
        fixed=draft["assigned"]
        available=sorted((Counter(draft["pool"])-Counter(fixed.values())).elements(),reverse=True)
        if supplied is None:supplied={**fixed,**dict(zip((k for k in priority.split() if k not in fixed),available))}
    elif supplied is None:supplied=dict(zip(priority.split(),STANDARD))
    checks.require(isinstance(supplied,dict) and set(supplied)==set(NAMES) and all(type(v) is int for v in supplied.values()),"需要六项种族加值前的整数属性。")
    note={"method":method,"base":dict(supplied)}
    if method=="rolled":
        checks.require(Counter(supplied.values())==Counter(draft["pool"]),"必须分配实际掷出的六项属性")
        checks.require(all(supplied[k]==v for k,v in draft["assigned"].items()),"请保留玩家已经分配的骰值。要互换已定属性时，先按玩家的新选择执行 assign_abilities。")
        note.update(pool=draft["pool"],dice=draft["dice"])
    elif method=="array":
        checks.require(sorted(supplied.values())==sorted(STANDARD),"标准数组须逐一使用15、14、13、12、10、8。")
    else:
        checks.require(all(8<=v<=15 for v in supplied.values()),"购点预算27，种族加值前各属性8–15")
        spent=sum(COST[v-8] for v in supplied.values())
        checks.require(spent<=27,"购点预算27，种族加值前各属性8–15")
        note["spent"]=spent
    return note


def clear(state,role):
    for k in ("pending_abilities","ability_draws","ability_allocations"):
        if k in state:
            state[k].pop(role,None)
            if not state[k]:state.pop(k)


def recover_rolled(state):
    if "hero" in state["party"] or "hero" in state.get("pending_abilities",{}):return
    origin=state.get("unfinished_hero",{}).get("ability_generation")
    if not isinstance(origin,dict) or origin.get("method")!="rolled":return
    dice=origin.get("dice")
    if not isinstance(dice,list) or len(dice)!=6:return
    if any(not isinstance(row,list) or len(row)!=4 or
           any(type(face) is not int or not 1<=face<=6 for face in row) for row in dice):return
    pool=[sum(row)-min(row) for row in dice]
    base=origin.get("base")
    if origin.get("pool")!=pool or not isinstance(base,dict) or set(base)!=set(NAMES):return
    if any(type(v) is not int for v in base.values()) or Counter(base.values())!=Counter(pool):return
    state.setdefault("pending_abilities",{})["hero"]=pool
    state.setdefault("ability_draws",{})["hero"]=[list(row) for row in dice]
    state.setdefault("ability_allocations",{})["hero"]=base.copy()


def recover_fixed(state):
    """Read the pre-racial allocation recorded when this incomplete card was built."""
    origin=state.get("unfinished_hero",{}).get("ability_generation")
    if not isinstance(origin,dict) or origin.get("method") not in ("array","point_buy"):return None
    base=origin.get("base")
    if not isinstance(base,dict) or not base:return None
    try:
        return scores_for(state,{"score_method":origin["method"],"abilities":base},"")
    except ValueError:
        return None


def format_draft(data):
    rows=["掷出的六个分数是 "+"、".join(map(str,data["pool"]))+"。"]
    if data["assigned"]:rows.append("已分配"+"、".join(NAMES[k]+str(v) for k,v in data["assigned"].items())+"。")
    rest=Counter(data["pool"])-Counter(data["assigned"].values())
    if rest:rows.append("待分配 "+"、".join(map(str,sorted(rest.elements(),reverse=True)))+"。")
    return "".join(rows)


def point_quote(text):
    if "购点" not in text and "买点" not in text:return
    match=re.fullmatch(r"(?:建卡时?|按|用|以|27点|二十七点|购点|买点|制|[，, ])*(?:把|将)?(?:力量|敏捷|体质|智力|感知|魅力|属性值?|一项属性)?(?:从(\d{1,2})(?:点)?(?:升到|买到|加到|提高到)|(?:买到|加到|设为|为)?)(\d{1,2})点?(?:[，, ]*)?(?:一共|总共|还|得|要|需|需要|花|花费|消耗|多少|几|购点|买点|点数|点)+[？?。]?",text)
    if not match:return
    start=int(match[1]) if match[1] else 8
    finish=int(match[2])
    if not 8<=start<=finish<=15:return "购点的基础属性范围是 8–15，种族加值另算。"
    return f"从 {start} 到 {finish} 需要 {COST[finish-8]-COST[start-8]} 点。基础属性 {finish} 的总花费是 {COST[finish-8]} 点，本桌预算为 27 点。"


def cite_actions(plan,state,sources):
    for op in plan["ops"]:
        if op.get("op") not in {"roll_abilities","assign_abilities","create"}:continue
        role=op.get("actor","hero")
        note=state["party"].get(role,{}).get("ability_generation",{}) if op["op"]=="create" else {}
        for ref in refs(note.get("method","rolled")):
            if not any(h["id"]==ref["id"] for h in sources):sources.append(library.read(ref["id"]))
            if ref["id"] not in plan.setdefault("citations",[]):plan["citations"].append(ref["id"])
            if not any(v["id"]==ref["id"] for v in plan.setdefault("verified",[])):plan["verified"].append(ref)


def checkpoint(text,state,world):
    if quote:=point_quote(text.strip()):
        return {"state":state,"world":world,"sources":[],"evidence":refs("point_buy"),"outcomes":[],"plan":{},"fixed_reply":quote}
    q=text.strip().strip("。！？!?？ ")
    asking=text.strip().rstrip("。!！ ").endswith(("？","?"))
    role="companion" if re.search("同伴|队友",q) else "hero"
    label="同伴" if role=="companion" else "主角"
    simple=re.sub(r"^(?:请|麻烦|先|帮我|替我|给|帮|为|我|主角|同伴|队友|角色位|这个角色|这个人物|的)+","",q)
    draw=bool(re.fullmatch(r"(?:用)?(?:4[dD]6(?:弃最低|取高三)?(?:来)?)?(?:掷(?:出)?|骰(?:出)?|投(?:出)?|摇)(?:一(?:次|下))?(?:六组|六项|六个)?(?:人物|角色|建卡)?(?:的)?(?:初始|起始|建卡)属性(?:值|骰)?(?:[，,]?(?:每组)?4[dD]6(?:弃最低|取高三)?)?",simple))
    query=bool(re.fullmatch(r"(?:查看|看看|回顾|显示|查一下)?(?:我|主角|同伴|队友)?(?:此前|已经|刚才|上次|已)?(?:掷出|骰出|分配|掷|骰)?(?:的)?(?:六组|六项|六个)?(?:初始|起始|建卡)属性(?:值|骰)?(?:是(?:什么|多少)|都有(?:哪些|多少)|怎么(?:来|分配)的?)?",simple))
    draft=pending(state,role)
    changes=None
    ability="("+ "|".join(ATTR)+")"
    swap=re.fullmatch(r"(?P<hypothesis>如果|假如|要是)?(?:把|将)?(?:主角的|同伴的|队友的)?"+ability+r"(?:和|与|跟)"+ability+
                      r"(?:的骰值|的分数)?(?:对调|互换|交换)(?:一下)?(?P<question>[，,]?(?:会变成多少|会是多少|会怎样|可以吗|吗))?",simple)
    if swap and draft:
        left,right=ATTR[swap[2]],ATTR[swap[3]]
        assigned=draft["assigned"]
        if left not in assigned or right not in assigned:
            return {"state":state,"world":world,"sources":[],"evidence":refs("rolled"),"outcomes":[],"plan":{},
                    "fixed_reply":label+"需要先给这两项属性都分配骰值。"+format_draft(draft)}
        changes={left:assigned[right],right:assigned[left]}
        if swap["hypothesis"] or swap["question"] or asking:
            return {"state":state,"world":world,"sources":[],"evidence":refs("rolled"),"outcomes":[],"plan":{},
                    "fixed_reply":f"对调后，{label}的基础{NAMES[left]}为{assigned[right]}，{NAMES[right]}为{assigned[left]}。当前分配仍是{NAMES[left]}{assigned[left]}、{NAMES[right]}{assigned[right]}。"}
    if draft and not draw and not query and not changes:
        phrase=re.sub(r"^(?:请|我|把|将|想|给(?:主角|同伴)|为(?:主角|同伴)|主角|同伴|的|初始属性|骰出的属性|分配(?:为)?|安排(?:为)?|[：:，, ])+","",q)
        fields=re.split(r"(?:[，,、；;]|然后|再把|再将|\s)+",phrase)
        values=sorted(draft["pool"],reverse=True)
        ranks={"最高":values[0],"最高的":values[0],"最低":values[-1],"最低的":values[-1],"第二高":values[1],"次高":values[1]}
        value=r"(最高的?|最低的?|第二高|次高|\d{1,2})"
        choices={}
        for field in fields:
            m=re.fullmatch(r"(?:把|将)?"+value+r"(?:值|点)?(?:给|分给|分配给|放在|放到)"+ability,field)
            if m:v,attribute=m.groups()
            else:
                m=re.fullmatch(ability+r"(?:分配为|设为|用|选|放|给|取|为|=)?"+value+r"点?",field)
                if not m:break
                attribute,v=m.groups()
            if ATTR[attribute] in choices:break
            choices[ATTR[attribute]]=int(v) if v.isdigit() else ranks[v]
        else:
            if choices:changes=choices
    if not draw and not query and not changes:return
    ck={"state":state,"world":world,"sources":[],"evidence":refs("rolled"),"outcomes":[],"plan":{}}
    if asking and draw:
        return {**ck,"fixed_reply":label+format_draft(draft) if draft else "可以用 4d6 弃最低，掷六组初始属性。要开始时说「为"+label+"掷六组初始属性」。"}
    if asking and changes:
        try:merged=merged_assignment(draft,changes)
        except ValueError as err:return {**ck,"fixed_reply":str(err)}
        return {**ck,"fixed_reply":"分配预览："+format_draft({**draft,"assigned":merged})+"这次仅预览。"}
    if draw or changes:
        op={"op":"roll_abilities","actor":role} if draw else {"op":"assign_abilities","actor":role,"abilities":changes}
        try:ck["outcomes"]=transactions.apply(state,[op],user_request=text)
        except ValueError as err:return {**ck,"fixed_reply":str(err)}
        ck["plan"]={"ops":[op]};draft=pending(state,role)
    if draft:
        return {**ck,"fixed_reply":label+format_draft(draft)}
    current=state["party"].get(role,{})
    note=current.get("ability_generation")
    if note:
        base="、".join(NAMES[k]+str(note["base"][k]) for k in NAMES)
        ck.update(evidence=refs(note["method"]),fixed_reply=current["name"]+"建卡时采用"+METHODS[note["method"]]+"。种族加值前为"+base+"。")
    else:ck["fixed_reply"]=("这张旧角色卡没有单独保存建卡属性分配。" if current else label+"尚未掷初始属性。可以说「为"+label+"掷六组初始属性」。")
    return ck


def bind_rule_extensions(
    *, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global transactions
    transactions = transactions_provider
