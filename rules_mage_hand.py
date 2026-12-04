"""Mage Hand (PHB 256) and Arcane Trickster (PHB 98), with actual object custody."""
import re
import math
import library
import rules as r

NAME="法师之手"
REF="phb:r256-1135"
TRICK="phb:p98"
MODES={"move","lift","take","put","drop","receive","open","close","pour","unlock","disarm","dismiss","distract","manipulate"}
SCHEMA=("法师之手cast(spell,point?,invisible?)在施法者附近或指定的战线坐标显现。控制用mage_hand(mode,point?,item?,container?,holder?,observer?,stealth?,bonus?,target?)，"
        "每次一项动作，移动最多30尺。move移动；lift取场地物或自己点位的物资（holder指定自己）；take从container取item；put把手中一件物品放入container；"
        "drop放在地点；receive把持物送到施法者身边亲手收进背包；open/close操作真实未锁容器或门；pour倒空已知小瓶，item填瓶名；manipulate对确认的钟、把手、按钮等指定gesture=tap/pull/turn/press；dismiss用动作解除。"
        "诡术师可选择bonus控制、隐形手、从别人的佩带容器取放、用真正盗贼工具unlock/disarm，stealth需observer真角色对抗；13级在自己回合distract。"
        "不在操作里填重量、锁、DC、内容或归属，取自实际场景。不能攻击、激活魔法物品或搬超过10磅。不额外发item、ruling、binding。")
NUMBER=r"(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百]+(?:点[零一二三四五六七八九]+)?)"
CONTAINER=re.compile(r"箱|盒|匣|袋|包|筐|篮|柜|桶|罐|瓶|囊")
DOOR=re.compile(r"门|窗扇")
VIAL=re.compile(r"小瓶|药瓶|玻璃瓶|试剂瓶|墨水瓶")
TOOLS="盗贼工具"

def level(card):
    return card.get("class_levels",{}).get("游荡者",0) if (card.get("subclasses",{}).get("游荡者") or card.get("subclass"))=="诡术师" else 0

def point(raw):
    if isinstance(raw,dict) and set(raw)=={"x","y","z"}:raw=[raw[v] for v in ("x","y","z")]
    x,y,z=r.silence.coordinates(raw)
    return x if y==0 and z==0 else [x,y,z]

def distance(a,b):
    return math.dist(r.silence.coordinates(point(a)),r.silence.coordinates(point(b)))

def at(p):
    return ("坐标（"+"，".join(map(str,p))+"）处") if isinstance(p,list) else f"{p}尺处"

def pos(s,k):
    here,p=r.silence.location(s,k)
    if p is None and k=="hero" and here==s.get("scene_location"):p=0
    return here,point(p) if p is not None else None

def current(s,k="hero"):
    return s.get("mage_hands",{}).get(k)

def public(s,k):
    h=current(s,k)
    if not h:return None
    return {"位置尺":h["point"],"地点":h["place"],"隐形":h["invisible"],"截止分钟":h["until"],"持物":h.get("cargo",{}).get("item"),"source":REF}

def move_light(s,row,place,point):
    obj=s.get("light_objects",{}).get((row or {}).get("light_object"))
    if obj:obj.update(holder=None,holder_uid=None,place=place,point=point)
    for child in (row or {}).get("contents",[]):move_light(s,child,place,point)

def leave(s,h):
    row=h.pop("cargo",None)
    if row:
        row.update(location=h["place"],position=h["point"],quantity=1)
        s.setdefault("ground_items",[]).append(row)
        move_light(s,row,h["place"],h["point"])
    return row

def end(s,k,reason,out):
    h=s["mage_hands"].pop(k)
    cargo=leave(s,h)
    msg=f"{NAME}在{h['place']}{at(h['point'])}{reason}消失。"
    if cargo:msg+=f"{cargo['item']}落在原处。"
    out.append(msg)

def service(s,out):
    for c in s.get("party",{}).values():
        for name,row in list(c.get("hand_packs",{}).items()):
            if c.get("inventory",{}).get(name,0)<1:
                c["hand_packs"].pop(name)
                if row.get("contents"):
                    s.setdefault("former_containers",[]).append({"container":row,"previous_holder":c["id"],"minute":s["minutes"]})
    for k,h in list(s.get("mage_hands",{}).items()):
        unit=r.effects.all_units(s).get(k)
        here,raw=r.silence.location(s,k) if unit else (None,None)
        if raw is None and k=="hero" and here==s.get("scene_location"):raw=0
        try:outside=raw is not None and distance(raw,h["point"])>30
        except ValueError:outside=False
        if not unit or unit.get("id")!=h["owner_id"] or here!=h["place"] or outside:
            end(s,k,"因离开维系范围",out)
        elif h["until"]<=s["minutes"]+1e-8:end(s,k,"到期",out)

def cast(s,k,op,out):
    card=r.actor(s,k);here,p=pos(s,k)
    r.require(p is not None and not op.get("target") and not op.get("targets") and not op.get("via_familiar"),"请指定施法者30尺内的一个点。")
    q=point(op.get("point",p))
    r.require(distance(q,p)<=30,"幽灵手只能出现在施法者30尺内。")
    invisible=op.get("invisible",False)
    r.require(isinstance(invisible,bool) and (not invisible or level(card)>=3),"只有拥有法师之手诈术的诡术师可将幽灵手变为隐形。")
    if current(s,k):end(s,k,"因再次施法",out)
    for tag,b in list(s.get("book_bindings",{}).items()):
        if b.get("name")==NAME and b.get("source")==REF and b.get("actor","hero")==k:
            s["book_bindings"].pop(tag);s.setdefault("book_history",[]).append({**b,"ended":s["minutes"],"ended_by":"同一施法者重施法师之手"})
    s.setdefault("mage_hands",{})[k]={"owner_id":card["id"],"place":here,"point":q,"until":round(s["minutes"]+1,2),"invisible":invisible,"source":REF}
    out.append(f"{card['name']}的{'隐形' if invisible else '可见'}幽灵手在{at(q)}显现，可维持一分钟。")

def printed_weight(name):
    row=library.item(name) or {}
    value=row.get("weight_lb")
    return value/row.get("lot_size",1) if value is not None else None

def weight(row):
    w=row.get("weight_lb",row.get("ledge_unit_lb"))
    if w is None:w=printed_weight(row["item"])
    r.require(type(w) in (int,float) and w>=0,"这件物品的实际重量尚未确认。")
    return w+sum(weight(v)*v.get("quantity",1) for v in row.get("contents",[]))

def numeric(raw):
    if raw.startswith(("-","负")):return -numeric(raw[1:])
    if re.fullmatch(r"-?\d+(?:\.\d+)?",raw):return float(raw)
    if "点" in raw:
        whole,fraction=raw.split("点")
        return float(f"{r.mobility.number(whole)}."+fraction.translate(str.maketrans("零一二三四五六七八九","0123456789")))
    return r.mobility.number(raw)

def clauses(ctx,here,name):
    if not ctx or ctx.get("origin")!=here:return []
    return [part for line in ctx.get("web_terrain",[]) for part in re.split("[。！？；\n]",line) if name in part and
            not re.search(r"假如|假设|如果|据说|并没有|不存在|无法确认|没有看见",part)]

def details(row,lines):
    n=re.escape(row["item"])
    for line in lines:
        if "weight_lb" not in row:
            m=re.search(n+r"(?:的重量为|重约|重达|实重|重量为|重)\s*("+NUMBER+r")\s*磅",line)
            if not m:m=re.search(r"(?:称量重|实重|重约|重达|重)\s*("+NUMBER+r")\s*磅的"+n,line)
            if m:row["weight_lb"]=numeric(m[1])
        if "locked" not in row:
            m=re.search(r"(未上锁|未锁|没有锁|没上锁|上了锁|上锁|锁住|锁着)(?:的)?(?:空|那只)?"+n+"|"+n+r"(?:的盖子|的锁)?(?:是|仍|已|没有)?(未上锁|未锁|没上锁|没有上锁|没有锁|上了锁|锁住|锁着)",line)
            if m:row["locked"]=not bool(re.search("未|没",m[1] or m[2]))
        if re.search(r"(?:敞开|敞着|打开着|敞口)的?"+n+"|"+n+r"(?:正|仍|已)?(?:敞开|敞着|打开着)",line):
            row.setdefault("opened",True)
        if m:=re.search(n+r"(?:中|内|里)(?:盛着|装着|盛有)([^，。；]{1,12})(?:，|$)",line):
            if VIAL.search(row["item"]) and "liquid" not in row:row["liquid"]=m[1]
        for gate,activity in (("lock_dc","开锁|撬锁"),("trap_dc","解除陷阱|拆除陷阱")):
            m=re.search(n+r"(?:的)?(?:"+activity+r")(?:难度|检定)?(?:为|是)?\s*DC\s*(\d{1,2})(?!\d)",line,re.I)
            if m and 1<=int(m[1])<=40:row.setdefault(gate,int(m[1]))
        if re.search(n+r"(?:上的|的)?陷阱(?:仍|已经|已|正)?(?:启动|布置就绪|待触发|处于待触发状态)",line):
            row.setdefault("armed",True)
    return row

def physical(s,key,name,holder,ctx):
    name=r.string(name,"现场实物名称",70);here,pp=pos(s,key)
    lines=clauses(ctx,here,name)
    if holder:
        unit=r.actor(s,holder);loc,p=pos(s,holder)
        r.require(loc==here and p is not None and unit.get("inventory",{}).get(name,0)>0,"指定的持有者没有这件在场实物。")
        packs=unit.setdefault("hand_packs",{})
        return details(packs.setdefault(name,{"item":name}),lines),p,holder
    gs=[v for v in s.get("ground_items",[]) if v.get("location")==here and v.get("item")==name and v.get("quantity",0)>0]
    r.require(len(gs)<=1,"同地存在多个同名物件，请先分辨具体位置。")
    if gs:
        row=gs[0];r.require(row.get("position") is not None,"实物的距离尚未确认。")
        return details(row,lines),point(row["position"]),"ground"
    fixtures=s.setdefault("hand_fixtures",{}).setdefault(here,{})
    lit=[o for o in s.get("light_objects",{}).values() if o.get("name")==name and not o.get("holder") and not o.get("minor_custody") and o.get("place")==here]
    if len(lit)==1 and name not in fixtures and not any((h.get("cargo") or {}).get("light_object")==lit[0]["id"] for h in s.get("mage_hands",{}).values()):
        obj=lit[0];fixtures[name]={"item":name,"point":obj["point"],"light_object":obj["id"],"quantity":1}
    if name not in fixtures:
        found=set()
        for l in lines:
            for m in re.finditer(r"(?:坐标|战线|标尺)\s*([-负]?"+NUMBER+r")\s*尺",l):found.add(numeric(m[1]))
            if pp==0:
                for m in re.finditer(r"(?:^|距你|在|前方|离你|正前方)\s*("+NUMBER+r")\s*尺(?:外|处)",l):found.add(numeric(m[1]))
        r.require(len(found)==1,"缺少这件实物的亲历与明确位置，请先在现场查明。")
        observed=details({"item":name},lines)
        r.require(CONTAINER.search(name) or DOOR.search(name) or re.search("钟|铃|按钮|把手|手柄|拉绳|摇柄|旋钮|拉杆",name) or "weight_lb" in observed,
                  "场景尚未确认这是一件可单独操控的实物。")
        fixtures[name]={**observed,"point":found.pop(),"quantity":1,"source":lines[0]}
    row=fixtures[name];r.require(row.get("quantity",1)>0,"这件物品已从原位取走。")
    if row.get("light_object") and len(lit)==1:
        props=lit[0].get("minor_facts",{})
        if "locked" in props:row["locked"]=props["locked"]
        if "open" in props:row["opened"]=props["open"]
    return details(row,lines),row["point"],"fixture"

def take_one(rows,row):
    r.require(row.get("quantity",1)>0,"这件物品已被取走。")
    if row.get("quantity",1)==1:
        rows.remove(row);return row
    r.require(not any(row.get(x) for x in ("light_object","bond_ids","contents","goodberry_batches","item_charge")),"请先辨认这摞中具体的一件。")
    row["quantity"]-=1
    return {**row,"quantity":1}

def collected(card,row):
    if any(v in row for v in ("container","contents","liquid","trap_dc","lock_dc","weight_lb","opened","locked","armed")):
        name=row["item"]
        r.require(card.get("inventory",{}).get(name,0)==1,"同名物件须先区分；仍可将这件实物放在脚边。")
        card.setdefault("hand_packs",{})[name]={**row,"quantity":1}

def container(row,mode):
    r.require(CONTAINER.search(row["item"]) or "contents" in row or row.get("container") is True,"请指定真实容器。")
    if row.get("locked") is True:raise ValueError("容器仍上锁。")
    intrinsically_open=bool(re.search("筐|篮|背包|布袋|小袋|囊",row["item"]))
    if mode in {"put","take"}:r.require(row.get("opened",intrinsically_open),"请先打开容器。")
    return row.setdefault("contents",[])

def observed_content(row,name,lines,carrier=None):
    if row.get("loaded_items",{}).get(name):return
    n=re.escape(row["item"]);item=re.escape(name)
    for line in lines:
        if re.search(n+r"(?:中|内|里)(?:只有|有|装有|装着|放着|放有|摆着|留着)\s*(?:一(?:把|枚|个|件|根|支|只|颗|块|瓶))?"+item+r"(?:[，,；。]|$)",line):
            if carrier and (carrier["name"] not in line or carrier["inventory"].get(name,0)<1):continue
            item=details({"item":name,"quantity":1},lines)
            if carrier:item["inventory_reference"]=True
            row.setdefault("contents",[]).append(item)
            row.setdefault("loaded_items",{})[name]=True;return

def reach(s,key,h,destination):
    here,p=pos(s,key)
    r.require(here==h["place"] and p is not None and distance(destination,p)<=30,"目标超出施法者30尺范围。")
    r.require(distance(h["point"],destination)<=30,"一次操控中幽灵手最多移动30尺。")
    h["point"]=destination;move_light(s,h.get("cargo"),here,destination)

def drop_from_character(s,holder,unit,row):
    name=row["item"]
    equipped=set(unit.get("hands",{}).values())|{unit.get("armor")}
    r.require(name not in equipped,"请由持有人先放下已持握或穿戴的物品。")
    r.require(not r.weapon_bond.protected(s,holder,name) and name!=r.goodberry.ITEM,"这种绑定或分批到期的物品需先实际放在地上并确认是哪件。")
    tracks=[o for o in s.get("light_objects",{}).values() if o["name"]==name and o.get("holder")==holder and o.get("holder_uid")==unit["id"]]
    r.require(len(tracks)<=1 and (not tracks or unit["inventory"][name]==1),"请先分辨同名物件。")
    cargo=unit.setdefault("hand_packs",{}).pop(name,row)
    if tracks:cargo["light_object"]=tracks[0]["id"]
    unit["inventory"][name]-=1
    if not unit["inventory"][name]:del unit["inventory"][name]
    r.exploration_magic.detach_charges(unit,name,cargo)
    return {**cargo,"quantity":1,"owner":unit["name"]}

def guard(ops):
    active=any(o.get("op")=="mage_hand" or o.get("spell")==NAME for o in ops)
    for op in ops:
        if op.get("op") in {"book_binding","ruling","item","effect","book_progress","check","contest"}:
            same=op.get("source")==REF or op.get("name")==NAME or NAME in str(op.get("reason",""))
            r.require(not same and not(active and op.get("op")=="item"),"法师之手只能操控实物；物品、判定和法术效果由实际操作登记。")

def control(s,op,out,ctx):
    k=op.get("actor","hero");c=r.actor(s,k);h=current(s,k);mode=op.get("mode")
    r.require(h and h["owner_id"]==c["id"],"场上没有该角色的法师之手，请先施放。")
    r.require(mode in MODES,"法师之手不能攻击、激活魔法物品或执行这种动作。")
    rogue=level(c);q=op.get("point");cargo=h.get("cargo");holder=op.get("holder")
    r.require(not any(op.get(v) for v in ("attack","damage","activate","cast","spell","magic_activation")),"幽灵手不能用来攻击、施法或激活魔法物品。")
    stealth=op.get("stealth",False);observer=op.get("observer") or (holder if holder!=k else None)
    r.require(not op.get("bonus") or rogue>=3 and mode!="dismiss","只有诡术师能用附赠动作控制幽灵手；解散仍需动作。")
    r.require(not stealth or rogue>=3 and observer and observer!=k and mode in {"put","take","unlock","disarm"},"隐秘的法师之手诈术需要指定在场的观察者及特殊任务。")
    r.require(not stealth or not holder or holder==k or observer==holder,"携带容器的目标生物须亲自作察觉对抗。")
    r.spend(s,k,"bonus" if mode=="distract" or op.get("bonus") else "action")
    name=op.get("item");slot=op.get("container")
    if mode=="take":name=r.string(name,"要取出的物品",70)
    row=None;src=None;p=h["point"];here,own=pos(s,k)
    if mode=="dismiss":
        end(s,k,"被主动解散",out)
    elif mode=="distract":
        t=op.get("target");loc,target_point=pos(s,t)
        r.require(rogue>=13 and s["combat"].get("active") and r.beasts.on_turn(s,k) and t!=k and t in s["combat"]["actors"]
                  and loc==here and target_point is not None and distance(target_point,h["point"])<=5,"万能诡术须在自己回合指定幽灵手周边5尺内的生物。")
        c["mage_distraction"]={"target":r.actor(s,t)["id"],"round":s["combat"]["round"]}
        out.append(f"万能诡术令{r.actor(s,t)['name']}分心；本回合内你的攻击对其具有优势。")
    else:
        if mode in {"lift","open","close","take","put","unlock","disarm","pour","manipulate"}:
            if mode=="pour" and cargo and cargo["item"]==name:row=cargo
            else:row,p,src=physical(s,k,slot if mode in {"take","put"} else name,holder,ctx)
        if mode=="receive":p=own
        if q is not None:
            q=point(q)
            r.require(mode in {"move","drop"} or distance(p,q)==0,"指定的位置与该实物或受领者不符。");p=q
        if mode=="move":r.require(q is not None,"请指定幽灵手的移动终点。")
        reach(s,k,h,p)
        if mode in {"take","put"}:
            r.require(holder in (None,k) or rogue>=3,"其他生物所携带或穿戴的容器需要法师之手诈术。")
            contents=container(row,mode)
        elif holder not in (None,k):
            raise ValueError("不能从其他生物的手中或身上直接夺取物件。")
        if mode=="lift":
            r.require(not cargo,"幽灵手已经持有一件物品。")
            r.require(not DOOR.search(name) and not row.get("fixed"),"这不是可搬离的活动物件。")
            r.require(weight(row)<=10,"物品及内容超过10磅，幽灵手无法承载。")
            if src=="ground":cargo=take_one(s["ground_items"],row)
            elif src=="fixture":cargo={**row,"quantity":1};row["quantity"]=0
            else:cargo=drop_from_character(s,src,r.actor(s,src),row)
            h["cargo"]=cargo;move_light(s,cargo,here,p);msg=f"拿起了{name}"
        elif mode=="take":
            r.require(not cargo,"幽灵手已持有物品。")
            observed_content(row,name,clauses(ctx,here,slot)+clauses(ctx,here,name),r.actor(s,holder) if holder else None)
            choices=[v for v in contents if v["item"]==name and v.get("quantity",1)>0]
            r.require(len(choices)==1,"容器中没有已确认的这一件物品，不能凭空取出。")
            r.require(weight(choices[0])<=10,"物品及内容超过10磅。")
            selected=take_one(contents,choices[0])
            if selected.pop("inventory_reference",False):
                selected=drop_from_character(s,holder,r.actor(s,holder),selected)
            h["cargo"]=selected;move_light(s,h["cargo"],here,p);msg=f"从{slot}取出{name}"
        elif mode=="put":
            r.require(cargo and (not name or name==cargo["item"]),"只能放入幽灵手实际持有的物品。")
            contents.append(h.pop("cargo"));msg=f"把{cargo['item']}放入{slot}"
        elif mode=="drop":
            r.require(cargo,"幽灵手中没有物品。");leave(s,h);msg=f"放下{cargo['item']}"
        elif mode=="receive":
            r.require(cargo,"幽灵手中没有物品。");name=cargo["item"]
            if cargo.get("goodberry_batches"):r.goodberry.put(c,cargo["goodberry_batches"])
            if cargo.get("bond_ids"):r.weapon_bond.picked(s,c,cargo)
            c["inventory"][name]=c["inventory"].get(name,0)+1
            r.exploration_magic.collected(s,k,cargo)
            collected(c,cargo);h.pop("cargo");msg=f"送到{c['name']}身边，{name}已收入行囊"
        elif mode in {"open","close"}:
            r.require(DOOR.search(name) or CONTAINER.search(name) or row.get("container"),"目标不是门或容器。")
            r.require(row.get("locked") is False or row.get("opened") is True,"须先确认这扇门或容器没有上锁。")
            row["opened"]=mode=="open";msg=("打开" if row["opened"] else "关上")+name
            obj=s.get("light_objects",{}).get(row.get("light_object"))
            if obj:obj.setdefault("minor_facts",{})["open"]=row["opened"]
        elif mode=="pour":
            r.require(VIAL.search(name) and row.get("liquid"),"只可倾倒已确认装有液体的小瓶。")
            r.require(weight(row)<=10,"装满的小瓶超过10磅。")
            liquid=row["liquid"];row["liquid"]=""
            s.setdefault("hand_spills",[]).append({"liquid":liquid,"place":here,"point":p,"source":REF,"minute":s["minutes"]})
            msg=f"将{name}里的{liquid}倒在此处，瓶子现已倒空"
        elif mode=="manipulate":
            gesture=op.get("gesture")
            options={"tap":("轻敲","钟|铃|门|窗|箱|匣|盒"),"pull":("拉动","把手|手柄|拉绳|拉杆|铃绳"),"turn":("转动","把手|摇柄|旋钮|手柄"),"press":("按下","按钮|键钮")}
            r.require(gesture in options and re.search(options[gesture][1],name),"请先确认该实物能以这项普通手部动作操控。")
            row["last_hand_gesture"]={"gesture":gesture,"minute":s["minutes"],"actor":c["id"]}
            msg=options[gesture][0]+name
        elif mode in {"unlock","disarm"}:
            r.require(rogue>=3 and cargo and cargo["item"]==TOOLS,"需要法师之手诈术，且幽灵手必须实际持有盗贼工具。")
            gate="lock_dc" if mode=="unlock" else "trap_dc";flag="locked" if mode=="unlock" else "armed"
            r.require(row.get(flag) is True and type(row.get(gate)) is int,"需要已确认的锁或陷阱与其实际难度。")
            roll={"actor":k,"ability":"dex","tool":TOOLS,"dc":row[gate],"reason":"以法师之手携带盗贼工具处理"+name}
            # The kit is physically in the hand, not duplicated into the owner's inventory.
            success=r.resolve_check(s,roll,out,{"mage_hand_tools":True})
            if success:row[flag]=False
            msg=("成功处理" if success else "尝试处理但未能解除")+name
        else:msg="移动到指定位置"
        out.append(f"{NAME}在{at(p)}{msg}。")
        if stealth:
            loc,tpos=pos(s,observer)
            r.require(loc==here and tpos is not None and observer!=k,"须指定现场真正的观察者。")
            scores=[r.resolve_check(s,{"actor":a,"ability":b,"skill":skill,"reason":"法师之手诈术能否避开目标注意","hidden":True},out,opposed=True)["total"]
                    for a,b,skill in ((k,"dex","巧手"),(observer,"wis","察觉"))]
            unseen=scores[0]>scores[1]
            s.setdefault("hand_notices",[]).append({"observer":r.actor(s,observer)["id"],"actor":c["id"],"noticed":not unseen,"mode":mode,"minute":s["minutes"]})
            out.append("手的动作已结算；对方是否察觉已暗骰登记。")
    if not s["combat"].get("active"):r.clock(s,.1,out)

def advantage(s,k,t):
    if not k or not t or not s.get("combat",{}).get("active"):return False
    c=r.actor(s,k);d=c.get("mage_distraction",{})
    return bool(d and r.beasts.on_turn(s,k) and d["round"]==s["combat"]["round"] and d["target"]==r.actor(s,t)["id"])
