"""PHB 259. Only a prior, witnessed physical defect can be mended."""
import re

from books.book_tables import integer

NAME = "修复术"
REF = "phb:r259-966"
SCHEMA = """修复术 cast.spell=修复术，object 为现实保管或场景中已见的物件名，可传 defect 区分指定破损，join:true 表示亲自将已在手边的两部分对合。先前已见证的破损、大小和接触位置由引擎核对，不能把玩家说法或规则举例当成现场。inspect_damage(object,actor?,defect?)读取已见状况。修复不产生物品、金币、魔力或HP，勿再附 item/effect/ruling/book_binding。"""
DAMAGE = re.compile(r"裂口|裂缝|裂纹|断口|破口|破洞|豁口|断面|断裂处|断成(?:了)?两(?:半|截|段)|碎成(?:了)?两半|撕裂处")
UNCONFIRMED = re.compile(r"你说|声称|据说|听说|传闻|如果|假如|也许|可能|看不清|猜测|想象|假设|是否|不知道|似乎|声称|自称|自述|你提到|认为|你觉得|宣称|计划|并无.{0,8}(?:裂|破)|没有.{0,8}(?:裂|破)")
SPLIT = re.compile(r"(?:断|碎|分)成了?两(?:半|截|段|片)|断开成两半|分离的两半")
MISSING = re.compile(r"(?:一半|一截|一片|碎片|部分|另一半|另一截).{0,8}(?:缺失|不见|失落|丢失|不在|远处)|(?:缺少|少了|丢失|找不到|缺失).{0,5}(?:一半|一截|一块|碎片|部分)")
TOGETHER = re.compile(r"(?:两半|两截|两段|两片|两端|断面).{0,7}(?:贴合|相接|对合|拼合|对齐|接触)")
AVAILABLE = re.compile(r"(?:两半|两截|两段|两片|两端|两块碎片|两部分).{0,7}(?:均|都|一并|同在|齐全|完整保留)|(?:手中|手边|台上).{0,6}(?:两半|两截|两片)")
NEAR = re.compile(r"在手中|手边|伸手可及|触手可及|面前的|手里的|交到你手中|捧在手中")
FAR = re.compile(r"远处|够不着|无法触及|触不到|隔着.{0,8}(?:门|栏|玻璃)|上锁的.{0,8}(?:内|里)")
NUM = r"(?:\d+(?:\.\d+)?|[一二两三四五六七八九十百零]+|半)"
MEASURE = re.compile(r"("+NUM+r")\s*(英尺|英寸|尺|寸|厘米|毫米|米)(?!外|之外|远)")
PART = re.compile(r"左袖|右袖|左侧|右侧|底部|顶部|边缘|肩部|底角|袋底|袋口|袖口|左端|右端|上端|下端")
NOUN = re.compile(r"(?:一[件把块条片个只具张枚柄口面副]|(?:台|桌|架|柜|地|手)(?:面)?(?:上|旁|边|里|中)(?:的|放着|摆着|压着|有)|(?:放着|摆着|挂着))([^\s，。；、：]{1,22}?)(?=上?有|上?带有|出现|断成|碎成|分成|裂开|的(?:左袖|右袖|底部|边缘|断面|裂口)|[，,]|$)")


def need(ok, message):
    if not ok:
        raise ValueError(message)


def extent(text):
    """Read the damage's measurements, excluding dimensions of the whole item."""
    marker = DAMAGE.search(text)
    if not marker:
        return None
    clauses = re.split(r"[，,；;]", text)
    sizes = []
    for clause in clauses:
        match = DAMAGE.search(clause)
        if match:
            # Parts of the sentence naming the intact object's size aren't defect measurements.
            before = re.split(r"(?:上?有|出现|留有|可见|带有|发现|处是|处为|处|一道)", clause[:match.start()])[-1]
            if not re.fullmatch(r"[\d.一二两三四五六七八九十百零半英尺寸厘毫米长宽厚深高达乘×xX和约的完整条\s]*",before):
                before=""
            if not before and re.search(r"每个方向.{0,3}(?:不超过|至多)|各方向.{0,3}(?:不超过|至多)",clause):
                before=clause
            scope=before+clause[match.start():]
        elif sizes or marker.start()<text.find(clause):
            if not re.match(r"(?:断面|长|宽|厚|深|直径|最长|最大|各方向|各维|仅|最宽)",clause):
                continue
            scope=clause
        else:
            continue
        if re.search(r"超过|大于",scope) and not re.search(r"不超过|不大于",scope):
            return None
        if re.search(NUM+r"\s*(?:英尺|尺|米)(?:零|又)?(?:半|"+NUM+r"\s*(?:英寸|寸|厘米|毫米))",scope):
            # An unsupported compound must never be rounded down to the larger unit.
            scope=re.sub(r"("+NUM+r")\s*(英尺|尺|米)(零|又)?(半|"+NUM+r"\s*(?:英寸|寸|厘米|毫米))",
                         lambda m:compound(m),scope)
        if re.search(NUM+r"\s*[×xX乘]\s*"+NUM,scope):
            group=re.search(r"((?:"+NUM+r"\s*[×xX乘]\s*)+"+NUM+r")\s*(英尺|英寸|尺|寸|厘米|毫米|米)",scope)
            if not group:return None
            dims=re.split(r"\s*[×xX乘]\s*",group[1])
            scope=scope.replace(group[0],"、".join(n+group[2] for n in dims))
        for n,u in MEASURE.findall(scope):
            val=.5 if n=="半" else float(n) if n[0].isdigit() else integer(n)
            if val is not None:sizes.append(val*{"尺":1,"英尺":1,"寸":1/12,"英寸":1/12,"厘米":1/30.48,"毫米":1/304.8,"米":1/.3048}[u])
    return round(max(sizes),6) if sizes and min(sizes)>0 else None


def compound(match):
    def number(n):
        return .5 if n=="半" else float(n) if n[0].isdigit() else integer(n)
    n,unit,_,extra=match.groups()
    base=number(n)
    if extra=="半":return f"{base+.5}{unit}"
    sub=MEASURE.fullmatch(extra)
    if not sub:return match[0]
    scale={"寸":1/12,"英寸":1/12,"厘米":.01,"毫米":.001}
    if unit=="米" and sub[2] in {"寸","英寸"} or unit!="米" and sub[2] in {"厘米","毫米"}:return "尺寸未明"
    return f"{base+number(sub[1])*scale[sub[2]]}{unit}"


def rows(card):
    inv=card.get("inventory",{})
    return [r for r in card.get("item_defects",[]) if inv.get(r["name"],0)==1 and r["custody"]==custody(card,r["name"])]


def custody(card,name):
    return sum(1 for h in card.get("inventory_history",[]) if h.get("item")==name)


def sheet(card):
    return [{"name":r["name"],"defect":r["defect"],"status":r["status"],"holder":card["name"],"source":r["source"],
             **({"rule_source":REF} if r.get("spell_source")==REF else {})} for r in rows(card)]


def witnesses(world,role="hero",card=None):
    place=world.get("location",""); epoch=world.get("epoch",0)
    for m in world.get("memories",[]):
        if m.get("kind")!="event" or m.get("epoch")!=epoch or m.get("unverified_damage"):continue
        if role=="hero":
            if not m.get("visible"):continue
        elif (m.get("witness_ids") or {}).get(role)!=(card or {}).get("id"):continue
        text=m.get("text","");src=m.get("source","")
        if src=="本次亲历 · "+place or (src=="进门时的检查" and text.startswith(place+"。")):
            yield {"text":text,"source":src,"action":m.get("action",""),"time":m.get("time",0)}


def distinguish_claim(world,action,request):
    """An echo of the player's description is not an independent observation."""
    if not DAMAGE.search(request):return
    if re.search(r"(?:我|我们|我要|我来|我想|先|再)(?:.{0,8})(?:量一量|实测|测量|量出|用尺|量一下|仔细检查|剪开|切开|撕开|折断|砸断)",request):return
    sizes={n+u for n,u in MEASURE.findall(request)}
    self_report=re.search(r"(?:我(?:的|早有|本来有|原本有|带着|有)|我背包里的).{0,30}(?:裂|破|断|碎)",request)
    for m in world.get("memories",[]):
        if m.get("action")!=action or not DAMAGE.search(m.get("text","")):continue
        if (sizes & {n+u for n,u in MEASURE.findall(m["text"])}) or self_report:
            m["unverified_damage"]=True


def record_visible(state, facts, role="hero"):
    """Facts come from committed player-visible records at this location, never from an op."""
    card=state.get("party",{}).get(role)
    if not card or card.get("travel_separated"):return
    place=state.get("scene_location","")
    if not place:return
    for m in facts:
        for line in re.split(r"[。！？；;\n]",m["text"]):
            if not DAMAGE.search(line) or UNCONFIRMED.search(line) or re.search(r"已(?:经)?(?:修复|补好)|不留痕迹|完好如初",line):continue
            if re.search(r"[「“『]|(?:说|表示|告诉你|写着|记载|画着|声称)[：:，]",line):continue
            # Possession and physical defect must refer to the same object.
            owners=[(k,owner,name) for k,owner in state["party"].items() if not owner.get("travel_separated")
                    for name,qty in owner["inventory"].items() if qty==1 and re.search(
                    r"(?:"+re.escape(owner["name"])+r"的"+(r"|你的|你手里的|你背包里的" if k==role else "")
                    +r")"+re.escape(name)+r"(?=上|有|的|断|碎|裂|出现|[，,]|"+PART.pattern+r")",line)]
            owner_role,owner,owned=max(owners,key=lambda t:len(t[2])) if owners else (None,None,None)
            matches=[m for m in NOUN.finditer(line[:DAMAGE.search(line).start()]) if m[1]]
            match=matches[-1] if matches else NOUN.search(line)
            name=owned or (match[1].strip("的") if match else None)
            if name and not owned:
                if re.search(r"你的|你(?:从|的)?(?:背包|手|口袋|行囊)(?:里|中)|你(?:拿出|取出|掏出|拿着|带着)|你身上",line):continue
                name=re.sub(r"^.*一[件把块条片个只具张枚柄口面副]","",name)
            if not name or len(name)>32 or DAMAGE.search(name):continue
            rest=line[line.index(name)+len(name):]
            crack=DAMAGE.search(rest)
            if not crack or re.search(r"(?:还有|另有|旁边的|旁的|另一[把个件]|另一个)",rest[:crack.start()]):continue
            size=extent(rest)
            section=PART.search(rest[:crack.end()])
            label=(section[0] if section else "")+("断口" if SPLIT.fullmatch(crack[0]) else crack[0])
            store=owner.setdefault("item_defects",[]) if owned else state.setdefault("scene_defects",{}).setdefault(place,[])
            held=custody(owner,name) if owned else None
            old=next((x for x in store if x["name"]==name and x["defect"]==label and x["custody"]==held),None)
            if old:
                if card["id"] not in old["viewers"]:old["viewers"].append(card["id"])
                if old["status"]=="已修复" or m["time"]<old["observed_at"] or (old["receipt"],old["quote"])==(m["action"],line.strip()):continue
            same=[x for x in store if x["name"]==name and x["custody"]==held and x["status"]=="已修复"]
            if not old and same and not section and not re.search("新出现|再次断|重新裂|又裂|新添",line):continue
            # Physical dimensions are independent from the object's value, magic or creature HP.
            entry={"name":name,"defect":label,"status":"破损","source":m["source"],"receipt":m["action"],
                   "quote":line.strip(),"observed_at":m["time"],"custody":held,"feet":size if size is not None else (old or {}).get("feet"),
                   "split":bool(SPLIT.search(rest)),"missing":bool(MISSING.search(rest)),
                   "together":bool(TOGETHER.search(rest)),"available":bool(AVAILABLE.search(rest)),
                   "reach":bool(owner_role==role or NEAR.search(line)) and not FAR.search(line),
                   "viewers":(old or {}).get("viewers",[card["id"]]),"holder":owner_role,
                   "anchor":state.get("scene_positions",{}).get(place,{}).get(role)}
            if old:old.update(entry)
            else:store.append(entry)


def available(state,role):
    card=state["party"][role]
    here=card.get("travel_location") if card.get("travel_separated") else state.get("scene_location","")
    carried=[r for k,holder in state["party"].items() if k==role or not holder.get("travel_separated") and not card.get("travel_separated")
             for r in rows(holder) if card["id"] in r["viewers"]]
    return carried+[r for r in state.get("scene_defects",{}).get(here,[]) if card["id"] in r["viewers"]]


def select(state,op):
    role=op.get("actor","hero")
    need(role in state.get("party",{}),"请指定在场的施法者。")
    obj=op.get("object")
    name=obj.get("name") if isinstance(obj,dict) else obj
    need(isinstance(name,str) and name,"请指定要检查的物件以及哪一处破损。")
    holder=obj.get("holder") if isinstance(obj,dict) else None
    candidates=[r for r in available(state,role) if r["name"]==name and (not holder or r["holder"]==holder)]
    need(candidates,"还没有这件物品及破损的现场见证。请先核对实物、保管人和破损大小。")
    if op.get("defect"):candidates=[r for r in candidates if op["defect"]==r["defect"]]
    if len(candidates)>1:candidates=[r for r in candidates if r["status"]=="破损"]
    need(len(candidates)==1,"请指明其中一处已记录的破损："+ "、".join(r["defect"] for r in candidates))
    return candidates[0]


def inspect(state,op,out):
    row=select(state,op)
    out.append(f"{row['name']}的{row['defect']}：{row['status']}。现场记录为「{row['quote']}」。")


def target(state,op,delivery):
    row=select(state,op)
    need(not op.get("targets") and not op.get("target"),"一次修复术只能触及一个物件或构装体的一处实际破损。")
    need(row["status"]=="破损","这处破损已经修复。")
    here=state.get("scene_location","")
    pos=state["combat"]["positions"] if state["combat"].get("active") else state.get("scene_positions",{}).get(here,{})
    actual=pos.get(delivery)
    anchor=pos.get(row["holder"],row["anchor"]) if row["custody"] is not None else row["anchor"]
    if not row["holder"]:
        need(not any(c["name"]==row["name"] for c in state["party"].values()),"修复术不能治疗生物的伤势。")
    for unit,creature in state.get("enemies",{}).items():
        if not row["holder"] and creature.get("name")==row["name"]:
            from engine.rules_spell_hits import monster_traits
            need("构装" in (creature.get("creature_type") or monster_traits(creature.get("source",""))[0]),"修复术只能修补物件或构装体的物理破损。")
            need(creature.get("location",here)==here,"该构装体目前不在同一地点。")
            anchor=pos.get(unit,anchor)
    changed=[b for b in state.get("broken_objects",{}).get(here,{}).values() if b["name"]==row["name"] and not row["holder"]]
    need(not any(row["observed_at"]<b["minute"] for b in changed),"该物件后来又被破开或毁坏，须先检查现存碎片与断口。")
    near=(row["reach"] or row["holder"]==delivery) and (actual is None or anchor is None or abs(actual-anchor)<=5)
    need(near and (not op.get("via_familiar") or actual is not None and anchor is not None),
         "目前没有施法者触手可及的现场依据。可先走近检查实物。")
    need(row["feet"] is not None,"尚未实际量清这处破损；请先检查它的最大尺寸。")
    need(row["feet"]<=1,"这道破损在至少一个方向超过一尺，一次修复术不能将它修好。")
    need(not row["missing"],"缺失的部分不在现场，修复术不能造出缺件。")
    need(not row["split"] or row["together"] or row["available"] and op.get("join") is True,
         "两部分须都在手边并对合。请先确认缺片去向，或把已经找到的两半拼在一起。")
    return row,changed


def cast(state,op,out,delivery):
    row,changed=target(state,op,delivery)
    stored=state["party"][op.get("actor","hero")]
    row.update(status="已修复",repaired_at=state["minutes"],repaired_by=stored["id"],spell_source=REF)
    for b in changed:b.setdefault("physical_repairs",[]).append({"defect":row["defect"],"minute":state["minutes"],"source":REF})
    out.append(f"{row['name']}的{row['defect']}接合，破损处已修复，不留痕迹。")


def guard(ops):
    casts=[o for o in ops if o.get("op")=="cast" and o.get("spell")==NAME]
    for op in ops:
        if casts and op.get("op")=="advance" and op.get("minutes")==1 and not op.get("additional_for"):
            raise ValueError("修复术本身的一分钟已经由施法计时。")
        if op.get("op") in {"item","effect","ruling","book_binding","book_progress","heal","advance"}:
            why=str(op.get("reason",""))+str(op.get("name",""))
            if op.get("source") in {REF,"phb:p259-s3:1"} or NAME in why or casts and op.get("op")=="item" and any(
                    op.get("item")== (o.get("object",{}).get("name") if isinstance(o.get("object"),dict) else o.get("object")) for o in casts):
                raise ValueError("修复术的一分钟及物理修补由一次实际施法结算，不可额外登记时间、物资或魔力。")


def materials(card,item):
    if item in {"磁石","天然磁石"}:
        need(card["inventory"].get(item,0)>=2,"修复术需要两块天然磁石，可改用材料包或适用的施法法器。")
        return item
    if not item and card["inventory"].get("天然磁石",0)>=2:return "天然磁石"
    if item and item in "两块天然磁石":raise ValueError("物质成分需要两块实际持有的天然磁石。")
    return item
