from books.monster_text import (NUM, STEMS, stem, weapon, combo, STATS, DAMAGE, save_profile)
"""Read attack vocabulary and saving-throw profiles from a monster's printed actions."""
from engine import scene_coordinates as geo
from engine import attacks
from engine import checks
from engine import damage as damage_module
from engine import rules_conditions
from engine import rules_effects
import re





def upgrade(card):
    """Refresh printed rules on older saved monsters while preserving live resources."""
    if not card.get("statblock_actions_v2") or card.get("printed_actions_version")==1:return
    from books.library import monster
    parsed=monster(card.get("species",""))
    if not parsed:return
    for field in ("attacks","stat_traits","bonus_actions","save_actions","random_actions","flight_speed",
                  "regeneration","legendary_actions","charged_actions","charge_options"):
        if field in parsed:card[field]=parsed[field]
    card["printed_actions_version"]=1


def resistance(unit,minutes):
    cap=unit.get("legendary_resistance",0)
    day=int(minutes//1440)
    if not cap:return False
    pool=unit.get("legendary_resistance_pool",{})
    left=pool.get("remaining",cap) if pool.get("day")==day else cap
    if not left:return False
    unit["legendary_resistance_pool"]={"day":day,"remaining":left-1}
    return True

def resolve_save_action(state,key,name,body,op,out,*,reach=None):
    spec=save_profile(body)
    if not spec:return False
    if reach is not None:spec["reach"]=reach
    pos=state["combat"]["positions"];origin=pos[key]
    target=op.get("target") or next(iter(op.get("targets",[])),None)
    checks.require(target in pos,"请指明范围方向或目标")
    text=spec["text"];zone=spec["zone"];point=op.get("point",pos[target])
    if "半径" in text and "球心" in text or "开启一道" in text:
        checks.require(geo.distance(point,origin)<=spec["reach"],"中心点超出射程")
        center=point
    else:center=origin
    if zone=="chosen":
        targets=op.get("targets",[target])
        limit=2 if "两个" in text else len(pos) if "选择的生物" in text else 1
        checks.require(isinstance(targets,list) and 0<len(targets)<=limit and len(set(targets))==len(targets),"目标数不符")
        checks.require(all(t in pos and t!=key and geo.distance(pos[t],origin)<=spec["reach"] for t in targets),"目标超出射程")
    else:
        direction=geo.delta(origin,pos[target])
        targets=[t for t,p in pos.items() if (t!=key or center!=origin) and geo.distance(p,center)<=spec["radius"]
                 and (zone!="cone" or geo.dot(geo.delta(origin,p),direction)>=0)]
        checks.require(target in targets,"目标不在模板内")
    if "传送至" in text:
        dest=geo.normalize(op.get("destination"))
        checks.require(geo.distance(origin,dest)<=spec["reach"],"传送落点超出射程")
        checks.require(all(geo.distance(dest,p)>0 for p in pos.values()),"落点已被占据")
        pos[key]=dest
    rolls=[] if "回合开始时受到" in text else [(attacks.damage_roll(state,d,out,name),kind) for d,kind in spec["damage"]]
    for t in targets:
        c=checks.actor(state,t)
        excluded=re.search(r"(?:且不是|且非)([㐀-鿿]+?)(?:的生物|的每个生物)",text)
        if excluded and any(excluded[1] in label for label in (c.get("creature_type",""),c.get("species",""))):continue
        if "可见" in text or "看到" in text:
            if not rules_conditions.sees_unit(state,key,t,attacks.distance(state,key,t)):continue
        ctx={**op,"against_condition":spec["condition"],"breath":"吐息" in name,"source_type":checks.actor(state,key).get("creature_type")}
        immunity=f"{key}/{name}"
        timed_immunity="24小时" in text and "免疫" in text
        if c.get("action_immunities",{}).get(immunity,-1)>state["minutes"]:continue
        passed=checks.d20(state,out,name+"豁免",checks.save_bonus(state,t,spec["stat"]),spec["dc"],actor_key=t,save_ability=spec["stat"],context=ctx)[0]
        margin=spec["dc"]-(state.get("rolls") or [{}])[-1].get("total",spec["dc"])
        if passed and timed_immunity:c.setdefault("action_immunities",{})[immunity]=state["minutes"]+1440
        for amount,kind in rolls:
            value=amount if not passed else amount//2 if spec["half"] else 0
            if value:damage_module.harm(state,t,value,out,key,damage_type=kind)
        if passed:continue
        if "专注状态将被打破" in text:rules_effects.stop_concentration(state,t,out)
        if "被拉至" in text:
            pos[t]=nearest(center,[p for k,p in pos.items() if k!=t])
        if "解离" in text and c["hp"]==0:
            c.update(status="dead",disintegrated=True,died_at=state["minutes"])
        if "移动" in text and ("念力" in text or "心灵遥控" in name or "念力" in name):
            move=re.search(r"移动(?:至多|最多)?(\d+)尺",text)
            if move:
                feet=checks.integer(op.get("feet",0),-int(move[1]),int(move[1]),"射线位移尺数")
                rules_conditions.move(state,t,{"feet":feet},out,forced=True)
                size=len(c.get("effects",[]))
                rules_conditions.apply_condition(state,t,"束缚",{"origin":key,"source":name,"minutes":1},out)
                if len(c["effects"])>size:c["effects"][-1].update(turn_limit=[key,"start"],end_if_owner_incapacitated=True)
        if "直接死亡" in text and c["hp"]==0:
            c.update(status="dead",died_at=state["minutes"])
        if "击倒" in text or "并倒地" in text:rules_conditions.apply_condition(state,t,"倒地",{},out)
        if "石化" in text and "束缚" in text:
            immediate=re.search(r"差值[^。]*?(\d+)点",text)
            if immediate and margin>=int(immediate[1]):
                rules_conditions.apply_condition(state,t,"石化",{},out)
            else:
                count=len(c["effects"])
                rules_conditions.apply_condition(state,t,"束缚",{"minutes":1,"source":name,"origin":key},out)
                if len(c["effects"])>count:c["effects"][-1].update(monster_repeat_save=[spec["stat"],spec["dc"]],failed_condition="石化")
            continue
        condition=spec["condition"]
        if not condition and "沉睡" in text:condition="昏迷"
        if not condition and "魅惑" in text:condition="魅惑"
        fx=None
        if condition:
            before=len(c.get("effects",[]))
            rules_conditions.apply_condition(state,t,condition,{"minutes":60 if "1小时" in text else 1,"origin":key,"source":name},out)
            if len(c["effects"])>before:fx=c["effects"][-1]
        elif "速度减半" in text:
            fx={"name":name,"until":state["minutes"]+1};c.setdefault("effects",[]).append(fx)
        elif re.search(r"速度.{0,5}(?:0尺|为0)",text):
            fx={"name":name,"speed_zero":True};c.setdefault("effects",[]).append(fx)
        if fx is not None:
            if timed_immunity:fx["immunity_on_save"]=immunity
            if spec["repeat"]:fx["monster_repeat_save"]=[spec["stat"],spec["dc"]]
            if "分钟" not in text and "小时" not in text:
                fx["until"]=state["minutes"]+.2
                fx["turn_limit"]=[t if re.search("其(?:下个|下一个)回合",text) else key,"start" if "回合开始" in text else "end"]
                if fx["turn_limit"]==[key,"end"]:fx["skip_boundary"]=True
            if "速度减半" in text:fx["half_speed"]=True
            if "无法采取反应" in text:fx["no_reaction"]=True
            if "回合开始时受到" in text:fx["turn_damage"]=spec["damage"]
    return True

def nearest(point,occupied):
    occupied={tuple(geo.to_xyz(p)) for p in occupied}
    for n in range(len(occupied)+1):
        for dx in (5*n,-5*n):
            p=geo.shift(point,dx)
            if tuple(geo.to_xyz(p)) not in occupied:return p

def swallow(state,owner,target,body,out):
    from engine import rules_feat_support
    limit=re.search(r"(微型|小型|中型|大型|巨型|超巨型)(?:或|及)更小",body)
    c=checks.actor(state,target)
    if limit and rules_feat_support.size(c)>rules_feat_support.SIZE.index(limit[1]):return
    if "受擒" in body or "擒抱" in body.split("吞下",1)[0]:
        if not any(row.get("caster_id")==owner and row.get("name")=="擒抱" for row in c.get("condition_sources",[])+c.get("effects",[])):return
    save=re.search(r"DC\s*(\d+)的(力量|敏捷|体质)豁免",body.split("吞下",1)[0])
    if save:
        stat=STATS[save[2]]
        if checks.d20(state,out,c["name"]+"抵抗吞咽",checks.save_bonus(state,target,stat),int(save[1]),actor_key=target,save_ability=stat)[0]:return
    acid=re.search(r"\((\d+d\d+)\)(?:点|的)?强酸",re.sub(r"\s+","",body))
    if not acid:return
    rules_conditions.clear(state,target,"擒抱",{"origin":owner},out)
    c["stomach"]={"owner":owner,"acid":acid[1]}
    threshold=re.search(r"(\d+)(?:点或更多|或更高|或更多|点以上|点来自)",body.partition("强酸")[2])
    dc=re.search(r"DC\s*(\d+)的体质豁免",body.partition("强酸")[2])
    if threshold and dc:c["stomach"].update(threshold=int(threshold[1]),dc=int(dc[1]))
    for condition in ("目盲","束缚"):
        rules_conditions.apply_condition(state,target,condition,{"source":"吞咽","origin":owner},out)
    out.append(c["name"]+"被吞下。")


def release_swallowed(state,owner,out):
    for key,c in rules_effects.all_units(state).items():
        if c.get("stomach",{}).get("owner")!=owner:continue
        c.pop("stomach")
        for name in ("目盲","束缚"):rules_conditions.clear(state,key,name,{"origin":owner},out)
        rules_conditions.apply_condition(state,key,"倒地",{},out)
        out.append(c["name"]+"脱离吞咽，倒在地上。")


def antimagic(state,target):
    positions=state.get("combat",{}).get("positions",{})
    if target not in positions:return False
    return suppressed_point(state,positions[target],target)


def suppressed_point(state,point,subject=None):
    from engine import rules_exploration_magic as space
    positions=state.get("combat",{}).get("positions",{})
    for key,card in rules_effects.all_units(state).items():
        if key in positions and any(f.get("source")=="反魔法力场" and space.separation(point,positions[key])<=f.get("aura_radius",10) for f in card.get("effects",[])):return True
        cone=card.get("antimagic_cone",{})
        if not cone or key not in positions or card["status"]!="alive":continue
        xyz=geo.delta(positions[key],point)
        delta=xyz[0]*cone["direction"]
        if key!=subject and 0<=delta<=cone["reach"] and (xyz[1]**2+xyz[2]**2)**0.5<=delta/2:return True
    return False


def boundary(state,key,phase,out):
    if state.get("spell_areas"):
        from engine import spell_areas
        spell_areas.boundary(state,key,phase,out)
    for t,c in rules_effects.all_units(state).items():
        due=[f for f in c.get("effects",[]) if f.get("turn_limit")==[key,phase] and not f.pop("skip_boundary",False)]
        if due:rules_effects.remove(state,t,lambda f:f in due)
    if phase=="end":
        for owner,card in rules_effects.all_units(state).items():
            stomach=card.pop("stomach_damage",{})
            if stomach and stomach["amount"]>=stomach["threshold"]:
                if not checks.d20(state,out,card["name"]+"抵抗呕吐",checks.save_bonus(state,owner,"con"),stomach["dc"],actor_key=owner,save_ability="con")[0]:
                    release_swallowed(state,owner,out)
    if phase=="start":
        for target,corpse in list(rules_effects.all_units(state).items()):
            rise=corpse.get("rise_as",{})
            if rise.get("controller")!=key:continue
            corpse.pop("rise_as")
            if corpse.get("status")!="dead":continue
            from engine import operations, initiative
            uid=target+"_undead"
            while uid in rules_effects.all_units(state):uid+="_"
            operations.process(state,{"op":"spawn","id":uid,"monster":rise["monster"],"name":corpse["name"]+"的僵尸"},out,[])
            unit=state["enemies"][uid]
            unit["controller"]=key
            combat=state["combat"]
            if combat.get("active"):
                combat["actors"].append(uid)
                combat["order"].append(uid)
                combat["positions"][uid]=combat["positions"].get(target,0)
                combat["budgets"][uid]=initiative.budget_for(unit)
        for t,c in rules_effects.all_units(state).items():
            stomach=c.get("stomach",{})
            if stomach.get("owner")==key and checks.actor(state,key)["status"]=="alive" and c["status"]!="dead":
                damage_module.harm(state,t,attacks.damage_roll(state,stomach["acid"],out,"胃酸"),out,key,damage_type="强酸")
        card=checks.actor(state,key)
        for owner,creature in rules_effects.all_units(state).items():
            if key==owner or owner not in state["combat"]["positions"] or key not in state["combat"]["positions"]:continue
            if creature.get("status")!="alive" or rules_conditions.all_names(creature)&rules_conditions.INCAPACITATED:continue
            for name,body in creature.get("stat_traits",{}).items():
                if "凝视" not in name or "石化" not in body or "回合" not in body:continue
                distance=attacks.distance(state,key,owner)
                profile=save_profile(body)
                if not profile or distance>profile["reach"] or owner in card.get("averted_gaze",[]):continue
                if any(e.get("source")==name and e.get("caster_id")==owner for e in card["effects"]):continue
                if rules_conditions.sees_unit(state,key,owner,distance) and rules_conditions.sees_unit(state,owner,key,distance):
                    resolve_save_action(state,owner,name,body,{"target":key},out)
        recovery=card.get("regeneration")
        blocked=card.pop("regeneration_suppressed",False)
        env=state.get("scene_lighting",{}).get(state.get("scene_location",""),state.get("environment",{}))
        if recovery and not blocked and card["hp"]>0 and card["hp"]<card["max_hp"]:
            exposed=recovery["avoid_sun_water"] and (card.get("direct_sunlight") or card.get("running_water") or env.get("direct_sunlight") or env.get("running_water"))
            if not exposed:damage_module.heal(card,recovery["amount"],out)
        if card.get("legendary_max"):card["legendary_remaining"]=card["legendary_max"]
        for fx in list(card.get("effects",[])):
            if fx.get("turn_healing") and card["status"]!="dead":damage_module.heal(card,fx["turn_healing"],out)
            for dice,kind in fx.get("turn_damage",[]):
                damage_module.harm(state,key,attacks.damage_roll(state,dice,out,fx["name"]),out,fx.get("caster_id"),damage_type=kind)

def legendary_end(state,previous,out,choices):
    combat=state["combat"]
    for key in combat["order"]:
        c=checks.actor(state,key);actions=c.get("legendary_actions",{})
        if not actions or key==previous or c["status"]!="alive" or c.get("banished") or key in combat.get("surprised",[]) or rules_conditions.all_names(c)&rules_conditions.INCAPACITATED:continue
        budget=c.get("legendary_remaining",c["legendary_max"])
        enemies=[t for t in state["party"] if t in combat["positions"] and checks.actor(state,t)["status"]=="alive"]
        choice=choices.get(key)
        if not enemies or not choice:continue
        checks.require(isinstance(choice,dict),"传奇动作须给出名称与目标")
        target=choice.get("target",min(enemies,key=lambda t:attacks.distance(state,key,t)))
        checks.require(target in combat["positions"],"传奇动作目标不在场上")
        for name,entry in actions.items():
            if choice.get("name")!=name or budget<entry["cost"]:continue
            body=entry["text"];reach=re.search(r"(\d+)(?:英)?尺",body)
            if reach and attacks.distance(state,key,target)>int(reach[1]):continue
            if name in c.get("random_actions",{}):
                resolve_random(state,key,name,{**choice,"target":target},out,count=1)
            elif "不利" in body or "劣势" in body:
                if any(f.get("name")==name for f in checks.actor(state,target).get("effects",[])):continue
                checks.actor(state,target).setdefault("effects",[]).append({"name":name,"legendary_disadvantage":True,"until":state["minutes"]+.2,"turn_limit":[target,"end"]})
            elif save_profile(body):resolve_save_action(state,key,name,body,{**choice,"target":target},out)
            elif "攻击" in body or any(a["name"]==name for a in c.get("attacks",[])):
                w=weapon(c,name) or weapon(c,body)
                if not w:continue
                distance=re.search(r"(?:触及|范围)(?:范围)?\s*(\d+)",c["stat_traits"].get(w,""))
                if attacks.distance(state,key,target)>int(distance[1] if distance else 5):continue
                attacks.attack(state,{"actor":key,"target":target,"weapon":w},out,legendary=True)
            elif "察觉" in body and "检定" in body:
                checks.d20(state,out,c["name"]+"传奇察觉",checks.mod(c,"wis"),None,actor_key=key,ability="wis",context={"skill":"察觉"})
            elif "移动" in body:
                feet=checks.integer(choice.get("feet",0),-rules_effects.speed(c),rules_effects.speed(c),"传奇移动")
                combat["positions"][key]=geo.shift(combat["positions"][key],feet)
            else:continue
            if "飞行速度一半" in body and choice.get("feet"):
                limit=c.get("flight_speed",0)//2
                combat["positions"][key]=geo.shift(combat["positions"][key],checks.integer(choice["feet"],-limit,limit,"飞行尺数"))
            c["legendary_remaining"]=budget-entry["cost"]
            out.append(f"{c['name']}使用传奇动作{name}，剩余{c['legendary_remaining']}次。");break

def resolve_random(state,key,name,op,out,*,count=None):
    unit=checks.actor(state,key)
    entries=list(unit["random_actions"][name])
    body=unit["stat_traits"][name]
    reach=int(re.search(r"(\d+)(?:英)?尺",body)[1])
    if count is None:
        quantity=re.search(r"([一两二三四五六七八九1-9])束",body)
        count=NUM.get(quantity[1],0) or int(quantity[1]) if quantity else 1
    if op.get("object"):
        from engine import rules_mage_hand as hand, rules_exploration_magic as space
        row,point,place=hand.physical(state,key,op["object"],None,{})
        checks.require(space.separation(state["combat"]["positions"][key],point)<=reach,"物件超出射程")
        for _ in range(count):
            entry=entries.pop(checks.dice(len(entries))-1)
            out.append(f"{unit['name']}随机选中{entry['index']}号{entry['name']}。")
            if suppressed_point(state,point) or antimagic(state,key):
                out.append("射线被反魔法区域压制。")
                continue
            if "物件" not in entry["text"] or "磅" not in entry["text"]:
                out.append("该射线没有适用于此物件的结算。")
                continue
            cap=int(re.search(r"(\d+)磅",entry["text"])[1])
            checks.require(not row.get("holder") and not row.get("worn") and hand.weight(row)<=cap,"物件须未穿戴、未携带且符合重量限制")
            mode=op.get("mode","move")
            if mode=="move":
                offset=checks.integer(op.get("feet"),-30,30,"射线位移尺数")
                checks.require(place=="ground" and row.get("quantity",1)==1,"只能整体移动一件独立可移动实物")
                pos=row["position"]
                row["position"]=pos+offset if isinstance(pos,(int,float)) else [pos[0]+offset,*pos[1:]]
                if obj:=state.get("light_objects",{}).get(row.get("light_object")):obj["point"]=row["position"]
            elif mode in {"open","close"}:
                checks.require(hand.DOOR.search(row["item"]) or hand.CONTAINER.search(row["item"]) or row.get("container"),"该物件不是门或容器")
                checks.require(row.get("locked") is False or row.get("opened") is True,"门或容器须确认未上锁")
                row["opened"]=mode=="open"
                if obj:=state.get("light_objects",{}).get(row.get("light_object")):obj.setdefault("minor_facts",{})["open"]=row["opened"]
            elif mode=="manipulate":
                gesture=checks.string(op.get("gesture"),"gesture",40)
                checks.require(gesture in row.get("gestures",[]),"请选择该实物记录的普通操作")
                row["last_hand_gesture"]={"gesture":gesture,"minute":state["minutes"],"actor":key}
            else:raise ValueError("mode须为move/open/close/manipulate")
            out.append(row["item"]+"受到念力操控。")
        return
    targets=op.get("targets") or [op.get("target")]
    checks.require(1<=len(targets)<=count and all(t in state["combat"]["positions"] and t!=key and attacks.distance(state,key,t)<=reach and rules_conditions.sees_unit(state,key,t,attacks.distance(state,key,t)) for t in targets),"射线目标须可见且在范围内")
    for i in range(count):
        selected=entries.pop(checks.dice(len(entries))-1)
        target=targets[i%len(targets)]
        out.append(f"{unit['name']}随机选中{selected['index']}号{selected['name']}。")
        from engine.high_magic import auras
        if antimagic(state,target) or any(auras(state,"反魔法力场",target)) or any(auras(state,"反魔法力场",key)):
            out.append("射线被反魔法区域压制。");continue
        resolve_save_action(state,key,selected["name"],selected["text"],{**op,"target":target,"targets":[target]},out,reach=reach)
