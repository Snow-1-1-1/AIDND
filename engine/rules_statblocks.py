from books.monster_text import (NUM, STEMS, stem, weapon, combo, STATS, DAMAGE, save_profile)
"""Read attack vocabulary and saving-throw profiles from a monster's printed actions."""
from engine import attacks
from engine import checks
from engine import damage as damage_module
from engine import rules_conditions
from engine import rules_effects
import re





def resistance(unit,minutes):
    cap=unit.get("legendary_resistance",0)
    day=int(minutes//1440)
    if not cap:return False
    pool=unit.get("legendary_resistance_pool",{})
    left=pool.get("remaining",cap) if pool.get("day")==day else cap
    if not left:return False
    unit["legendary_resistance_pool"]={"day":day,"remaining":left-1}
    return True

def resolve_save_action(state,key,name,body,op,out):
    spec=save_profile(body)
    if not spec:return False
    pos=state["combat"]["positions"];origin=pos[key]
    target=op.get("target") or next(iter(op.get("targets",[])),None)
    checks.require(target in pos,"请指明范围方向或目标")
    text=spec["text"];zone=spec["zone"];point=op.get("point",pos[target])
    if "半径" in text and "球心" in text or "开启一道" in text:
        checks.require(abs(point-origin)<=spec["reach"],"中心点超出射程")
        center=point
    else:center=origin
    if zone=="chosen":
        targets=op.get("targets",[target])
        limit=2 if "两个" in text else len(pos) if "选择的生物" in text else 1
        checks.require(isinstance(targets,list) and 0<len(targets)<=limit and len(set(targets))==len(targets),"目标数不符")
        checks.require(all(t in pos and t!=key and abs(pos[t]-origin)<=spec["reach"] for t in targets),"目标超出射程")
    else:
        direction=1 if pos[target]>=origin else -1
        targets=[t for t,p in pos.items() if (t!=key or center!=origin) and abs(p-center)<=spec["radius"]
                 and (zone!="cone" or (p-origin)*direction>=0)]
        checks.require(target in targets,"目标不在模板内")
    if "传送至" in text:
        dest=checks.integer(op.get("destination"),origin-spec["reach"],origin+spec["reach"],"传送落点")
        checks.require(dest not in pos.values(),"落点已被占据")
        pos[key]=dest
    rolls=[] if "回合开始时受到" in text else [(attacks.damage_roll(state,d,out,name),kind) for d,kind in spec["damage"]]
    for t in targets:
        c=checks.actor(state,t)
        excluded=re.search(r"(?:且不是|且非)([㐀-鿿]+?)(?:的生物|的每个生物)",text)
        if excluded and any(excluded[1] in label for label in (c.get("creature_type",""),c.get("species",""))):continue
        if "可见" in text or "看到" in text:
            if not rules_conditions.sees_unit(state,key,t,attacks.distance(state,key,t)):continue
        ctx={**op,"against_condition":spec["condition"],"breath":"吐息" in name,"source_type":checks.actor(state,key).get("creature_type")}
        passed=checks.d20(state,out,name+"豁免",checks.save_bonus(state,t,spec["stat"]),spec["dc"],actor_key=t,save_ability=spec["stat"],context=ctx)[0]
        for amount,kind in rolls:
            value=amount if not passed else amount//2 if spec["half"] else 0
            if value:damage_module.harm(state,t,value,out,key,damage_type=kind)
        if passed:continue
        if "专注状态将被打破" in text:rules_effects.stop_concentration(state,t,out)
        if "被拉至" in text:
            pos[t]=nearest(center,{p for k,p in pos.items() if k!=t})
        condition=spec["condition"]
        fx=None
        if condition:
            before=len(c.get("effects",[]))
            rules_conditions.apply_condition(state,t,condition,{"minutes":1,"origin":key,"source":name},out)
            if len(c["effects"])>before:fx=c["effects"][-1]
        elif re.search(r"速度.{0,5}(?:0尺|为0)",text):
            fx={"name":name,"speed_zero":True};c.setdefault("effects",[]).append(fx)
        if fx is not None:
            if spec["repeat"]:fx["monster_repeat_save"]=[spec["stat"],spec["dc"]]
            if "分钟" not in text:
                fx["until"]=state["minutes"]+.2
                fx["turn_limit"]=[t if re.search("其(?:下个|下一个)回合",text) else key,"start" if "回合开始" in text else "end"]
                if fx["turn_limit"]==[key,"end"]:fx["skip_boundary"]=True
            if "速度减半" in text:fx["half_speed"]=True
            if "无法采取反应" in text:fx["no_reaction"]=True
            if "回合开始时受到" in text:fx["turn_damage"]=spec["damage"]
    return True

def nearest(point,occupied):
    for n in range(len(occupied)+1):
        for p in (point+5*n,point-5*n):
            if p not in occupied:return p

def boundary(state,key,phase,out):
    for t,c in rules_effects.all_units(state).items():
        due=[f for f in c.get("effects",[]) if f.get("turn_limit")==[key,phase] and not f.pop("skip_boundary",False)]
        if due:rules_effects.remove(state,t,lambda f:f in due)
    if phase=="start":
        card=checks.actor(state,key)
        if card.get("legendary_max"):card["legendary_remaining"]=card["legendary_max"]
        for fx in list(card.get("effects",[])):
            for dice,kind in fx.get("turn_damage",[]):
                damage_module.harm(state,key,attacks.damage_roll(state,dice,out,fx["name"]),out,fx.get("caster_id"),damage_type=kind)

def legendary_end(state,previous,out,choices):
    combat=state["combat"]
    for key in combat["order"]:
        c=checks.actor(state,key);actions=c.get("legendary_actions",{})
        if not actions or key==previous or c["status"]!="alive" or c.get("banished") or key in combat.get("surprised",[]) or rules_conditions.all_names(c)&rules_conditions.INCAPACITATED:continue
        budget=c.get("legendary_remaining",c["legendary_max"])
        enemies=[t for t in state["party"] if t in combat["positions"] and checks.actor(state,t)["status"]=="alive"]
        choice=choices.get(key,{})
        if not enemies or choice is None:continue
        checks.require(isinstance(choice,dict),"传奇动作须给出名称与目标")
        target=choice.get("target",min(enemies,key=lambda t:attacks.distance(state,key,t)))
        checks.require(target in combat["positions"],"传奇动作目标不在场上")
        for name,entry in actions.items():
            if choice.get("name",name)!=name or budget<entry["cost"]:continue
            body=entry["text"];reach=re.search(r"(\d+)(?:英)?尺",body)
            if reach and attacks.distance(state,key,target)>int(reach[1]):continue
            if "不利" in body or "劣势" in body:
                if any(f.get("name")==name for f in checks.actor(state,target).get("effects",[])):continue
                checks.actor(state,target).setdefault("effects",[]).append({"name":name,"legendary_disadvantage":True,"until":state["minutes"]+.2,"turn_limit":[target,"end"]})
            elif save_profile(body):resolve_save_action(state,key,name,body,{**choice,"target":target},out)
            elif "攻击" in body:
                term=re.search(r"(?:一次|进行)([^。]+?)攻击",body);w=weapon(c,term[1]) if term else None
                if not w:continue
                distance=re.search(r"(?:触及|范围)(?:范围)?\s*(\d+)",c["stat_traits"].get(w,""))
                if attacks.distance(state,key,target)>int(distance[1] if distance else 5):continue
                attacks.attack(state,{"actor":key,"target":target,"weapon":w},out,legendary=True)
            elif "移动" in body:
                feet=checks.integer(choice.get("feet",0),-rules_effects.speed(c),rules_effects.speed(c),"传奇移动")
                combat["positions"][key]+=feet
            else:continue
            c["legendary_remaining"]=budget-entry["cost"]
            out.append(f"{c['name']}使用传奇动作{name}，剩余{c['legendary_remaining']}次。");break
