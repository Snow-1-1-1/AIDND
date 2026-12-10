"""PHB 224, 230, 255, 277 and 283. A scalar measures feet along the scene's x-axis."""
from engine import characters
from engine import checks
from engine import rules_silence
import math
from books.catalog import DANCING_NAME, DANCING_LIMIT


LIGHT={"光亮术":(20,40,255),"昼明术":(60,120,230),"黑暗术":(0,15,230)}
LIGHT_INFO={"光亮术":"有色光随物移动，完全遮住即阻光；同一施法者重新施放或以动作解除时结束。",
            "昼明术":"半径六十尺明亮，再向外六十尺微光。与其重叠的三环及以下造暗术解除。适用阳光的能力仍须另有阳光依据。",
            "黑暗术":"黑暗绕过拐角，普通黑暗视觉无法看穿，非魔法照明无效。重叠的二环及以下造光术解除。"}
SPEECH={
    "动物交谈":(10,277,"受术者能理解野兽并与其交谈。回答限于野兽的认知和亲历，包括附近和前一日的见闻。请求帮助仍须结合其意愿裁定。"),
    "通晓语言":(60,224,"受术者听懂话语的字面意义，可触碰文字并以每页一分钟读懂字义。密码、密语及非文字的魔法图形仍需另行解读。该能力不赋予说外语的能力。"),
    "巧言术":(60,283,"受术者能听懂任何语言。受术者说话时，能够听见且至少懂得一门语言的生物能听懂。读写、说服与真伪仍依场景裁定。"),
}
SPELLS=set(LIGHT)|set(SPEECH)
LIGHT[DANCING_NAME]=(0,10,230)
LIGHT_INFO[DANCING_NAME]=DANCING_LIMIT
SPELLS.add(DANCING_NAME)
LIGHT_OBJECT = ("object:{name,holder,extent}指定物体、持有人和最长边；地面省略holder，已登记物件用object:{id}。"
    "light_object(actor,object_id,mode:drop/take/give/cover/uncover)，give指定target，cover须opaque:true、complete:true。")
CONTRACTS = {
    "光亮术": "光亮术指定真实物件，可选color；dismiss_light(actor)解除自己的光亮术。"+LIGHT_OBJECT,
    "昼明术": "昼明术用point标记固定光源，或选自己持握或无人携带的物件。"+LIGHT_OBJECT,
    "黑暗术": "黑暗术用point标记固定源点，或选自己持握或无人携带的物件。"+LIGHT_OBJECT,
    "动物交谈": "动物交谈作用自身，野兽依亲历知识和意愿答复。",
    "通晓语言": "通晓语言作用自身，read_magic(actor,pages,touch:true,writing:plain/cipher/sigil)，触摸文字每页一分钟。",
    "巧言术": "巧言术用target指定触及生物，默认自身。",
}
SCHEMA = "\n".join(CONTRACTS.values())

def pos(state,key):
    combat=state.get("combat") or {}
    return (combat.get("positions",{}) if combat.get("active") else
            state.get("scene_positions",{}).get(state.get("scene_location",""),{})).get(key,0)


def coords(raw):
    return rules_silence.coordinates(raw)


def location_point(raw):
    x,y,z=coords(raw)
    return x if y==z==0 else [x,y,z]


def axis_point(raw,*,label="现场位置"):
    point=location_point(raw)
    checks.require(not isinstance(point,list),label+"不在当前战线上；请明确每处光源的三维坐标（横、纵、高）或先确认前进方向。")
    return point


def separation(a,b):
    if type(a) in (int,float) and type(b) in (int,float):return abs(a-b)
    return math.dist(coords(a),coords(b))


def known_distance(a,b):
    try:return separation(a,b)
    except ValueError:return None


def segment_sphere(start,end,center,radius):
    """Parameters of the segment inside the closed sphere, including tangency."""
    a,b,c=coords(start),coords(end),coords(center)
    v=[y-x for x,y in zip(a,b)];d=[x-y for x,y in zip(a,c)]
    vv=sum(n*n for n in v);dd=sum(n*n for n in d)-radius*radius
    if not vv:return (0,1) if dd<=0 else None
    dv=sum(x*y for x,y in zip(d,v));disc=dv*dv-vv*dd
    if disc<0:return None
    root=math.sqrt(disc);lo=max(0,(-dv-root)/vv);hi=min(1,(-dv+root)/vv)
    return (lo,hi) if lo<=hi else None


def place(state,key,fallback):
    if key in state["party"]:return fallback
    return state.get("enemies",{}).get(key,{}).get("location",fallback)


def anchor_position(state,src,scene=None):
    loc=state.get("scene_location","") if scene is None else scene
    obj=state.get("light_objects",{}).get(src.get("object_id"))
    if not obj:return (src.get("place",loc),src.get("point",0))
    if obj.get("minor_custody"):return None,None
    owner=obj.get("holder")
    if owner:
        c=rules_effects.all_units(state).get(owner)
        if c and c.get("id")==obj.get("holder_uid") and c.get("status")!="escaped":
            return place(state,owner,loc),pos(state,owner)
    return obj["place"],obj["point"]


def obscured(state,src):
    obj=state.get("light_objects",{}).get(src.get("object_id"),{})
    return bool(obj.get("covered") or obj.get("minor_custody"))


def active(state,key,spell):
    return any(e["name"]==spell and e.get("until",0)>state["minutes"] for e in checks.actor(state,key).get("effects",[]))


_SMALL_LIGHT_ITEMS = (
    "石子","小石头","石块","火把","硬币","铜币","匕首","木盒","钥匙",
    "长棍","法杖","短剑","长剑","细剑","刺剑","盾牌","木盾","提灯","挂坠","徽记","法器","短弓","轻弩","短斧","手斧",
)


def _resolve_holder(state, caster, holder, item_name):
    if not holder:
        return None
    units = rules_effects.all_units(state)
    if holder in units:
        return holder
    for uid, card in units.items():
        if card.get("name") == holder:
            return uid
    if holder == item_name:
        if checks.actor(state, caster).get("inventory", {}).get(item_name, 0) > 0:
            return caster
        return None
    return holder


def normalize(state,op,key,spell):
    """Accept historical scene_subject, single non-unit targets, and commonly named small physical objects."""
    if spell==dancing.NAME or spell not in LIGHT:return op
    existing = op.get("object")
    if isinstance(existing, dict):
        obj = dict(existing)
        item_name = obj.get("name")
        if obj.get("holder"):
            obj["holder"] = _resolve_holder(state, key, obj["holder"], item_name)
            if obj["holder"] is None:
                obj.pop("holder", None)
        if spell=="光亮术" and obj.get("extent") is None and isinstance(item_name, str) and any(item_name.endswith(s) for s in _SMALL_LIGHT_ITEMS):
            obj["extent"] = 1
        return {**op, "object": obj}
    name=op.get("scene_subject") or op.get("target")
    targets=op.get("targets")
    if not name and isinstance(targets, list) and len(targets)==1 and isinstance(targets[0], str):
        name=targets[0]
    if not isinstance(name,str) or name in rules_effects.all_units(state):return op
    obj={"name":name}
    if checks.actor(state,key).get("inventory",{}).get(name,0)>0:obj["holder"]=key
    if spell=="光亮术" and any(name.endswith(s) for s in _SMALL_LIGHT_ITEMS):obj["extent"]=1
    cleaned={**op,"target":None,"object":obj}
    if targets and name in targets:cleaned.pop("targets",None)
    return cleaned


def source_object(state,caster,data,point):
    objects=state.setdefault("light_objects",{})
    if data.get("id"):
        obj=objects.get(data["id"]);checks.require(obj,"场上没有这个施法物件")
        checks.require(not obj.get("minor_custody"),"这件实物已不在可接触的位置。")
        return obj
    name=checks.string(data.get("name"),"被施法的物件名称")
    holder=data.get("holder");loc=state.get("scene_location","")
    if holder:
        holder=_resolve_holder(state,caster,holder,name)
    if holder:
        units=rules_effects.all_units(state)
        checks.require(holder in units,"object.holder 须填角色槽位编号（如 hero 或 companion）；若对现场环境物体施法请省略 holder。")
        unit=units[holder]
        # Creatures from the local monster book can carry an item in the
        # stat block even when they have no player-style inventory ledger.
        inventory=unit.get("inventory",{})
        if holder in state["enemies"] and not inventory.get(name):
            from books.library import entry
            import re
            m=re.search(r"第\s*(\d+)\s*行",unit.get("source",""))
            raw=(entry(f"monster:L{m[1]}:1") or {}).get("text","") if m else ""
            gear=next((line for line in raw.splitlines() if "**装备**" in line),"")
            checks.require(name in gear or any(x.get("name")==name for x in unit.get("attacks",[])),"没有该敌人正持有该物品的依据")
        else:checks.require(inventory.get(name,0)>0,f"持有者的背包中没有「{name}」；若对现场环境物体（如石头、树枝、货车）施法请省略 holder，若对随身物品施法请使用背包已有物品名，或改用舞光术。")
        loc=place(state,holder,loc);point=pos(state,holder)
    candidates=[obj for obj in objects.values() if not obj.get("minor_custody") and obj["name"]==name and obj.get("holder")==holder and
                (holder and obj.get("holder_uid")==unit["id"] or not holder and obj["place"]==loc and obj["point"]==point)]
    if len(candidates)==1:return candidates[0]
    checks.require(not candidates,"存在多个同名物件，请指定 object.id")
    seq=state.get("light_object_seq",0)+1;state["light_object_seq"]=seq
    obj={"id":f"light-object-{seq}","name":name,"holder":holder,"holder_uid":unit["id"] if holder else None,
         "place":loc,"point":point,"extent":data.get("extent"),"covered":False}
    objects[obj["id"]]=obj
    if not holder:
        row=next((d for d in state.get("ground_items",[]) if d["item"]==name and d["location"]==loc and d.get("position") in (None,point) and not d.get("light_object") and d.get("quantity",0)>0),None)
        if row:
            if row["quantity"]>1:
                row["quantity"]-=1;row={**row,"quantity":1};state["ground_items"].append(row)
            row["light_object"]=obj["id"]
    return obj


def finish(state,src,reason,at=None):
    state["light_sources"].remove(src)
    subject=state.get("light_objects",{}).get(src.get("object_id"),{}).get("name") or src.get("place","光源")
    state.setdefault("book_history",[]).append({"name":src["name"],"subject":subject,"place":anchor_position(state,src)[0],
                                               "actor":src["caster"],"ended":state["minutes"] if at is None else at,
                                               "ended_by":reason,"source":f"phb:p{LIGHT[src['name']][2]}"})


def migrate(state):
    """Keep old, dated, object-bound spell records when opening pre-template saves."""
    ledger=state.get("book_bindings",{})
    for tag,row in list(ledger.items()):
        spell=row.get("name");until=row.get("until");key=row.get("actor") or "hero"
        c=rules_effects.all_units(state).get(key)
        if spell==dancing.NAME or spell not in SPELLS or not isinstance(until,(int,float)) or not c:continue
        if until<=state["minutes"]:
            book_actions.finish_binding(state,tag,"持续时间结束",until);continue
        if spell in SPEECH:
            target=key if spell!="巧言术" else row.get("subject")
            dst=rules_effects.all_units(state).get(target)
            if not dst:continue
            if not any(f["name"]==spell and f.get("caster_id")==key and abs(f["until"]-until)<1e-7 for f in dst.get("effects",[])):
                dst.setdefault("effects",[]).append({"name":spell,"source":spell,"caster_id":key,"until":until})
        else:
            prior=state.get("scene_location","");state["scene_location"]=row.get("place") or prior
            obj=source_object(state,key,{"name":row["subject"]},0)
            state["scene_location"]=prior
            lights=state.setdefault("light_sources",[])
            if not any(s["name"]==spell and s.get("object_id")==obj["id"] and s.get("caster_uid")==c["id"] and abs(s["until"]-until)<1e-7 for s in lights):
                lights.append({"name":spell,"caster":key,"caster_uid":c["id"],"rank":{"光亮术":0,"黑暗术":2,"昼明术":3}[spell],
                               "until":until,"object_id":obj["id"],"place":obj["place"],"point":0})
        del ledger[tag]


def service(state,out):
    sources=state.get("light_sources",[])
    if not sources:return
    units=rules_effects.all_units(state);now=state["minutes"]
    def current(s):
        c=units.get(s["caster"])
        return s["until"]>now and (s["name"] not in {"黑暗术",dancing.NAME} or c and c.get("id")==s["caster_uid"] and c.get("concentration")==s["name"])
    for s in list(sources):
        if not current(s):finish(state,s,"持续时间结束" if s["until"]<=now else "专注结束",min(now,s["until"]))
        elif s["name"]==dancing.NAME and dancing.out_of_range(state,s):
            finish(state,s,"超出120尺施法距离")
            out.append(f"舞光术第{s['lamp']}处光源已超出120尺，随即熄灭。")
            if not dancing.owned(state,s["caster"]):rules_effects.stop_concentration(state,s["caster"],out)
    for obj in state.get("light_objects",{}).values():
        if obj.get("holder"):
            cell=anchor_position(state,{"object_id":obj["id"]})
            obj["place"],obj["point"]=cell
            holder=units.get(obj["holder"])
            if not holder or holder.get("id")!=obj["holder_uid"] or ("inventory" in holder and holder["inventory"].get(obj["name"],0)<1):
                obj.update(holder=None,holder_uid=None,minor_custody={"state":"去向待核","last_place":cell[0]})
    removed=[]
    for dark in (e for e in sources if e["name"]=="黑暗术" and not obscured(state,e)):
        dloc,x=anchor_position(state,dark)
        for light in (e for e in sources if e["name"]!="黑暗术" and not obscured(state,e)):
            loc,y=anchor_position(state,light)
            spread=known_distance(x,y) if loc==dloc else None
            if spread is None or spread>15+LIGHT[light["name"]][1]:continue
            # PHB p230 defines Daylight's sphere as 60 ft; its dim light
            # extends beyond that area. Darkness instead tests any magical light.
            if light["name"]=="昼明术" and spread<=15+LIGHT["昼明术"][0] and dark["rank"]<=3:removed.append(dark)
            elif light["rank"]<=2:removed.append(light)
    for src in removed:
        if src not in sources:continue
        finish(state,src,"光照和魔法黑暗相交")
        out.append(f"{src['name']}因魔法光照与黑暗的范围相交而解除。")
        if src["name"] in {"黑暗术",dancing.NAME} and current(src):rules_effects.stop_concentration(state,src["caster"],out)


def cast(state,op,out,key,spell,rank,dc):
    c=checks.actor(state,key);loc=state.get("scene_location","")
    if spell==dancing.NAME:return dancing.cast(state,key,op,out)
    if spell in SPEECH:
        target=op.get("target") or key
        checks.require(not op.get("targets") and (target==key or spell=="巧言术"),"该法术的受术目标不符")
        dst=checks.actor(state,target);minutes,page,limit=SPEECH[spell]
        checks.require(dst["status"]!="dead","受术者须是活着的生物")
        dst["effects"].append({"name":spell,"source":spell,"caster_id":key,"until":round(state["minutes"]+minutes,2)})
        out.append(f"{dst['name']}获得{spell}，持续 {minutes} 分钟（PHB {page}）。{limit}")
        return
    checks.require(not op.get("target") and not op.get("targets"),"照明法术请选择物件 object 或位置 point；目标不能直接是生物")
    point=location_point(op.get("point",pos(state,key)))
    src={"name":spell,"rank":rank,"caster":key,"caster_uid":c["id"],"place":loc,"point":point,
         "until":round(state["minutes"]+(10 if spell=="黑暗术" else 60),2)}
    data=op.get("object")
    checks.require(spell!="光亮术" or isinstance(data,dict),"光亮术须触碰一个物件")
    if data is not None:
        checks.require(isinstance(data,dict),"object 需给出实际物件")
        obj=source_object(state,key,data,point);src["object_id"]=obj["id"]
        holder=obj.get("holder")
        if spell=="光亮术":
            extent=data.get("extent",obj.get("extent"))
            checks.require(type(extent) in (int,float) and 0<extent<=10,"请核对物件尺寸，每个方向均不能超过十尺");obj["extent"]=extent
        elif holder:
            checks.require(holder==key and obj["name"] in c.get("hands",{}).values(),"施法点只能附于你正持握或未被穿戴携带的物件")
        src["place"],src["point"]=anchor_position(state,src)
    checks.require(src["place"]==loc and separation(src["point"],pos(state,rules_familiar.origin(key,op)))<=(5 if spell=="光亮术" else 60),"法术中心在当前施法距离之外")
    sources=state.setdefault("light_sources",[])
    if spell=="光亮术":
        for s in list(sources):
            if s["name"]==spell and s["caster_uid"]==c["id"]:finish(state,s,"同一施法者再次施放")
        src["color"]=checks.string(op.get("color","白色"),"光照颜色",16)
        hostile=obj.get("holder") in state["enemies"] or op.get("hostile") is True
        if hostile and holder:
            foe=checks.actor(state,holder);bonus=checks.mod(foe,"dex")+checks.proficiency(foe)*("dex" in foe.get("saves",[]))
            passed,_=checks.d20(state,out,foe["name"]+" 对光亮术豁免",bonus,dc,actor_key=holder,save_ability="dex")
            if passed:
                out.append(f"{foe['name']}避开了对物件的光亮术。");return
    sources.append(src)
    label=obj["name"] if data is not None else f"{loc}的 {point} 尺处"
    bright,outer,page=LIGHT[spell]
    result=f"半径 {bright} 尺明亮，再向外 {outer-bright} 尺微光" if bright else "半径 15 尺魔法黑暗，普通黑暗视觉不能看穿"
    out.append(f"{label}成为{spell}的中心，{result}（PHB {page}）。")
    service(state,out)


def interaction(state,key):
    c=checks.actor(state,key)
    checks.require(c["status"]=="alive" and not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"当前不能操作物件")
    if state["combat"].get("active"):
        b=initiative.turn_budget(state,key)
        checks.require(state["combat"]["order"][state["combat"]["index"]]==key,"未到持有者回合")
        if b.get("drawn"):initiative.spend(state,key,"action")
        b["drawn"]=True


def detach_charges(card,name,ground):
    charges=card.get("item_charges",{})
    if name in charges and not card.get("inventory",{}).get(name):
        ground["item_charge"]=charges.pop(name)


def dropped(state,key,name,ground):
    detach_charges(checks.actor(state,key),name,ground)
    objects=state.get("light_objects",{})
    affected=[o for o in objects.values() if o["name"]==name and o.get("holder")==key and o.get("holder_uid")==checks.actor(state,key)["id"]]
    for obj in affected[:ground["quantity"]]:
        obj.update(holder=None,holder_uid=None,place=ground["location"],point=ground.get("position") or 0)
        if ground["quantity"]>1:
            ground["quantity"]-=1
            state["ground_items"].append({**ground,"quantity":1,"light_object":obj["id"]})
        else:ground["light_object"]=obj["id"]


def attach_charges(card,row):
    if "item_charge" in row:
        charges=card.setdefault("item_charges",{})
        checks.require(row["item"] not in charges or card["inventory"].get(row["item"])==1,
                  "两件同名充能物品需先区分具体实物，才能分别记录剩余充能。")
        charges[row["item"]]=row.pop("item_charge")


def collected(state,key,row):
    attach_charges(checks.actor(state,key),row)
    obj=state.get("light_objects",{}).get(row.get("light_object"))
    if obj:obj.update(holder=key,holder_uid=checks.actor(state,key)["id"])


def operate(state,op,out):
    key=op.get("actor","hero");c=checks.actor(state,key);kind=op["op"];loc=state.get("scene_location","")
    if kind=="read_magic":
        checks.require(active(state,key,"通晓语言"),"本角色没有生效的通晓语言")
        checks.require(c["status"]=="alive" and not rules_conditions.all_names(c)&{"石化","昏迷"},"受术者当前无法感知文字")
        checks.require(op.get("writing")=="plain" and op.get("touch") is True,"需触摸实际书写的语言，密文与魔法图形不在解读范围内")
        pages=checks.integer(op.get("pages"),1,1000,"阅读页数")
        expiry=max(fx["until"] for fx in c["effects"] if fx["name"]=="通晓语言")
        checks.require(state["minutes"]+pages<=expiry+1e-8,"剩余法术时间不够读完这些页")
        checks.require(not state["combat"].get("active"),"整页阅读需要连续一分钟，在战斗后进行")
        initiative.clock(state,pages);out.append(f"{c['name']}触读 {pages} 页文字的字面意义，用时 {pages} 分钟。");return
    if kind=="dismiss_light":
        sources=state.get("light_sources",[])
        owned=[s for s in sources if s["name"]=="光亮术" and s["caster_uid"]==c["id"]]
        checks.require(owned,"角色没有可解散的光亮术");initiative.spend(state,key,"action")
        for s in owned:finish(state,s,"施法者以动作解除")
        out.append(f"{c['name']}以动作解散光亮术。");return
    obj=state.get("light_objects",{}).get(op.get("object_id"));checks.require(obj,"请指定场上已有的 object_id")
    cell,point=anchor_position(state,{"object_id":obj["id"]});checks.require(cell==loc and separation(pos(state,key),point)<=5,"物件不在触及范围")
    mode=op.get("mode");holder=obj.get("holder");name=obj["name"]
    checks.require(holder in (None,key),"应由物件的持有人操作或交付")
    if mode=="take":
        checks.require(not holder,"该物件已被携带")
        rules_conditions.pickup(state,key,{"item":name,"light_object":obj["id"]},out);return
    interaction(state,key)
    if mode in {"cover","uncover"}:
        if mode=="cover":checks.require(op.get("complete") is True and op.get("opaque") is True,"须完全盖上不透明遮挡物")
        obj["covered"]=mode=="cover";out.append(f"{name}的法术中心"+("已遮住。" if obj["covered"] else "重新露出。"));return
    checks.require(mode in {"drop","give"} and holder==key and c.get("inventory",{}).get(name,0)>0,"只能移动实际持有的物品")
    checks.require(name!=c.get("armor") and not (c.get("shield") and name==c.get("hands",{}).get("off")),"须先卸下所穿戴的护甲或盾牌")
    c["inventory"][name]-=1
    for slot,v in c.get("hands",{}).items():
        if v==name:c["hands"][slot]="";break
    if c.get("armor")==name:c["armor"]=""
    c["shield"]=bool(characters.enchanted(c["hands"]["off"],{"木盾","盾牌"})[0]);characters.recalc_ac(c)
    if mode=="drop":
        row={"item":name,"quantity":1,"location":loc,"position":point,"owner":c["name"],"light_object":obj["id"]}
        detach_charges(c,name,row)
        state.setdefault("ground_items",[]).append(row);obj.update(holder=None,holder_uid=None,place=loc,point=point)
        out.append(f"{c['name']}将{name}留在{loc}。");return
    target=op.get("target");dst=checks.actor(state,target)
    checks.require(target!=key and place(state,target,loc)==loc and separation(pos(state,target),point)<=5 and "inventory" in dst,"须有在触及范围内可接物的受领者")
    dst["inventory"][name]=dst["inventory"].get(name,0)+1;obj.update(holder=target,holder_uid=dst["id"])
    transfer={"item":name}
    detach_charges(c,name,transfer)
    attach_charges(dst,transfer)
    out.append(f"{c['name']}把{name}交给{dst['name']}。")


def context(state,scene):
    lights=[]
    for s in state.get("light_sources",[]):
        if s["until"]<=state["minutes"]:continue
        loc,p=anchor_position(state,s,scene)
        if loc!=scene:continue
        obj=state.get("light_objects",{}).get(s.get("object_id"),{})
        bright,outer,page=LIGHT[s["name"]]
        lights.append({"法术":s["name"],"中心":obj.get("name",s["place"]),"位置尺":p,"物件编号":obj.get("id"),"持有人":obj.get("holder"),
                       "遮挡":obscured(state,s),"明亮半径尺":bright,"最外半径尺":outer,"颜色":s.get("color"),"到期分钟":s["until"],"PHB页":page,"条文限度":LIGHT_INFO[s["name"]]})
        if s["name"]==dancing.NAME:lights[-1].update(形态=s["form"],灯序=s["lamp"])
    speech=[]
    for key,c in rules_effects.all_units(state).items():
        if place(state,key,scene)!=scene:continue
        for name,(duration,page,limit) in SPEECH.items():
            if active(state,key,name):
                barriers=sorted(rules_conditions.all_names(c)&{"耳聋","昏迷","石化","麻痹"})
                speech.append({"人物":c["name"],"法术":name,"能力和限制":limit,"当前感官或说话限制":barriers,"PHB页":page})
    return {"照明":lights,"交流":speech}


def illumination(state,at,scene=None):
    """Only report light changed by a spell. Ambient illumination is a scene fact."""
    scene=state.get("scene_location","") if scene is None else scene
    bright=dim=dark=False
    for s in state.get("light_sources",[]):
        if s["until"]<=state["minutes"] or obscured(state,s):continue
        loc,p=anchor_position(state,s,scene)
        if loc!=scene:continue
        distance=known_distance(at,p);inner,outer,_=LIGHT[s["name"]]
        if distance is None:continue
        if s["name"]=="黑暗术":dark|=distance<=outer
        elif inner and distance<=inner:bright=True
        elif distance<=outer:dim=True
    physical=0 if dark else rules_minor_magic.light(state,scene,at)
    return "明亮" if bright or physical==2 else "微光" if dim or physical==1 else "魔法黑暗" if dark else "环境光"


def dark_line(state,actor,target=None,*,point=None):
    if not any(s["name"]=="黑暗术" and s["until"]>state["minutes"] and not obscured(state,s) for s in state.get("light_sources",[])):return False
    c=checks.actor(state,actor);a=pos(state,actor);b=point if point is not None else pos(state,target) if target else a
    scene=place(state,actor,state.get("scene_location",""))
    # A line can enter and leave several overlapping sphere intervals.
    bounds={0,1};a=coords(a);b=coords(b)
    for s in state["light_sources"]:
        loc,p=anchor_position(state,s)
        if loc!=scene or p is None or obscured(state,s):continue
        for length in LIGHT[s["name"]][:2]:
            interval=segment_sphere(a,b,p,length)
            if interval:bounds.update(interval)
    points=sorted(bounds)
    distance=math.dist(a,b)
    if distance<=120 and "魔鬼视界" in c.get("choices",{}).get("魔能祈唤",[]):return False
    conditions=rules_conditions.all_names(c)
    blind=rules_conditions.blindsight(c,conditions)
    true=rules_images.truesight(c) if "目盲" not in conditions else 0
    if (special:=max(true,blind)) and distance<=special:return False
    return any(illumination(state,[x+(y-x)*t for x,y in zip(a,b)],scene)=="魔法黑暗"
               for t in points+[(x+y)/2 for x,y in zip(points,points[1:])])


def bind_rule_extensions(
    *, book_actions_provider, dancing_provider, initiative_provider, rules_conditions_provider,
    rules_effects_provider, rules_familiar_provider, rules_images_provider,
    rules_minor_magic_provider,
):
    """Install domain providers during engine initialization."""
    global book_actions, dancing, initiative, rules_conditions, rules_effects, rules_familiar
    global rules_images, rules_minor_magic
    book_actions = book_actions_provider
    dancing = dancing_provider
    initiative = initiative_provider
    rules_conditions = rules_conditions_provider
    rules_effects = rules_effects_provider
    rules_familiar = rules_familiar_provider
    rules_images = rules_images_provider
    rules_minor_magic = rules_minor_magic_provider
