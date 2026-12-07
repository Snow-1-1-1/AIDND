"""PHB feat interactions for consumables, temporary HP, shields and mounts."""
from engine import scene_coordinates as geo
from engine import characters
from engine import checks
from engine import rules_conditions
from engine import rules_effects
from engine import rules_sleep
from functools import lru_cache
import re

from books import library


SCHEMA="""
feature 医疗师：target；mode:treat/stabilize；从实际持有的医疗包扣一用，治疗同一目标须等其休息。stabilize(kit:true)也可用医疗包。
feature 领袖之证传targets和共通的language（可省略），战外花10分钟，30尺内至多6个能理解且能看/听到演说的友方；可传distances记录散队距离。
mount: actor,target（已生成、实际拥有的坐骑ID；借用需willing:true与本批来源source），mode:mount/dismount。战斗中骑乘双方都应列入start_combat.actors。feature 骑乘战斗 mode:guard 预定将下一次对坐骑的攻击转给骑手，可enabled:false取消。骑手随坐骑位移。
骑手自己的回合用 mount(mode:command,orders:[{op:move,feet:有正负的尺数},{op:use,name:疾走/撤离/闪避}]) 指挥，下一坐骑回合执行。未下令时坐骑留在原地闪避。
feature 盾牌大师 mode:shove,target,result:prone/push；需已持盾且本回合已做攻击动作；mode:block 预定在成功敏捷减半豁免时以反应免除伤害。独占目标的敏捷豁免自动加盾牌AC；场景独立check可传single_target:true。
feature 冲锋手 mode:shove,target,result:prone/push。疾走后消耗附赠动作；若刚直线移动至少10尺，推开距离 feet 至多10尺，默认10。
"""
SIZE=["微型","小型","中型","大型","巨型","超巨型"]


@lru_cache(maxsize=300)
def creature_data(source):
    m=re.search(r"第\s*(\d+)\s*行",source or "")
    if not m:return "",0
    h=library.read("monster:L"+m[1])
    body=h["text"] if h else ""
    size=re.search(r"(?m)^>\*\s*(超巨型|巨型|大型|中型|小型|微型)",body)
    hd=re.search(r"\*\*生命值\*\*[^\n（(]*[（(]\s*(\d+)d",body,re.I)
    return size[1] if size else "",int(hd[1]) if hd else 0


def size(c):
    value=c.get("size") or creature_data(c.get("source"))[0]
    checks.require(value in SIZE,"需从该生物的数据块确定体型")
    return SIZE.index(value)


def awake(c):
    return c["status"]=="alive" and not rules_effects.effect_names(c)&rules_conditions.INCAPACITATED


def active_mount(state,rider):
    key=rider.get("mounted_on")
    mount=rules_effects.all_units(state).get(key)
    if not mount or mount.get("mount_rider")!=rider["id"] or not awake(rider) or mount["status"]!="alive":return None
    return mount


def rider_of(state,key):
    return next((c for c in state["party"].values() if c.get("mounted_on")==key and active_mount(state,c)),None)


def friendly(state,key):
    return key in state["party"] or checks.actor(state,key).get("controller") in state["party"] or bool(rules_beasts.owner_of(state,key) or rules_familiar.own(state,key) or checks.actor(state,key).get("allied_mount"))


def mount(state,key,op,out,sources):
    c=checks.actor(state,key);checks.require(key in state["party"] and awake(c),"需由可行动的队员骑乘")
    mode=op.get("mode","mount");dismount=mode=="dismount"
    if mode=="command":
        animal=active_mount(state,c);combat=state["combat"]
        checks.require(animal and combat.get("active") and combat["order"][combat["index"]]==key,"只能由骑手在自己的回合指挥所骑的坐骑")
        orders=op.get("orders");checks.require(isinstance(orders,list) and 1<=len(orders)<=8,"需要1至8个移动或受控坐骑动作")
        plan=[];used=False;feet=rules_effects.speed(animal)
        current=combat["positions"][c["mounted_on"]]
        for order in orders:
            checks.require(isinstance(order,dict),"坐骑指令须为动作")
            if order.get("op")=="move":
                end=geo.destination(current,order,combat["positions"])
                step=geo.distance(current,end)
                checks.require(step<=feet,"坐骑的剩余移动不足")
                feet-=step
                current=end
                plan.append({k:v for k,v in order.items() if k in ("op","feet","to","dx","dy","dz","toward","away_from")})
            else:
                name=order.get("name")
                name={"疾行":"疾走","撤退":"撤离","回避":"闪避"}.get(name,name) if isinstance(name,str) else None
                checks.require(order.get("op")=="use" and not used and name in {"疾走","撤离","闪避"},"受控坐骑可执行一次疾走、撤离或闪避")
                used=True;feet+=rules_effects.speed(animal) if name=="疾走" else 0;plan.append({"op":"use","name":name})
        animal["mount_orders"]=plan;out.append(f"{c['name']}已向{animal['name']}下达本轮指令。");return
    checks.require(mode in {"mount","dismount"},"骑乘操作为mount/dismount")
    target=c.get("mounted_on") if dismount else op.get("target")
    animal=checks.actor(state,target)
    if not dismount:
        checks.require(not c.get("mounted_on") and not animal.get("mount_rider"),"骑手或坐骑已经配对")
        checks.require(rules_sleep.present(state,c) and rules_sleep.present(state,animal),"骑手与坐骑须在当前地点才能上马")
        checks.require(awake(animal) and size(animal)>size(c) and attacks.distance(state,key,target)<=5,"需要相邻且至少比骑手大一个体型的可行动坐骑")
        species=animal.get("species")
        owned=any(a["inventory"].get(species,0)>0 for a in state["party"].values())
        source=next((s for s in sources if s.get("id")==op.get("source")),None)
        checks.require(owned or op.get("willing") is True and source and species and species in source["text"],"须有实际拥有的坐骑或场景中愿意载人的适用生物与来源")
        checks.require(owned or op.get("suitable") is True,"这类借用生物需要确认体型构造适合骑乘")
    combat=state["combat"]
    if combat.get("active"):
        b=initiative.turn_budget(state,key);cost=rules_effects.speed(c)//2
        checks.require(target in combat["order"] and combat["order"][combat["index"]]==key and not b.get("mounted_action") and cost>0 and b["feet"]>=cost,"上下坐骑每回合一次，耗一半速度且需双方均已参战")
        b["feet"]-=cost;b["mounted_action"]=True;combat["positions"][key]=combat["positions"][target]
    if dismount:
        c.pop("mounted_on",None);animal.pop("mount_rider",None);c.pop("guard_mount",None)
        if state.get("scene_location"):animal["location"]=state["scene_location"]
        animal.pop("mount_orders",None)
    else:
        c["mounted_on"]=target;animal["mount_rider"]=c["id"];animal["allied_mount"]=True
        if combat.get("active"):
            order=combat["order"]
            if order.index(target)<combat["index"]:
                combat.setdefault("mount_turn_used",{})[target]=combat["round"]
            order.remove(target)
            combat["index"]=order.index(key)
            order.insert(combat["index"]+1,target)
            totals=combat.get("initiative_totals",{})
            if key in totals:totals[target]=totals[key]
    out.append(f"{c['name']}{'离开' if dismount else '骑上'}{animal['name']}。")


def redirect(state,key,target,out):
    rider=rider_of(state,target)
    if not rider or not rider.get("guard_mount") or "骑乘战斗" not in rider["feats"]:return target
    rider.pop("guard_mount",None)
    replacement=next(k for k,c in state["party"].items() if c is rider)
    out.append(f"{rider['name']}将本次对坐骑的攻击转向自己。");return replacement


def consume_kit(c):
    inv=c["inventory"]
    partial=[(int(m[1]),name) for name,count in inv.items() if count and (m:=re.fullmatch(r"医疗包（剩余([1-9])次）",name))]
    left,used=min(partial) if partial else (10,"医疗包")
    checks.require(inv.get(used,0)>0,"需要尚有使用次数的医疗包")
    inv[used]-=1
    if left>1:
        new=f"医疗包（剩余{left-1}次）";inv[new]=inv.get(new,0)+1


def medical(state,key,op,out):
    c=checks.actor(state,key);t=op.get("target",key);patient=checks.actor(state,t)
    stabilize=op.get("mode","treat")=="stabilize"
    feat="医疗师" in c.get("feats",[])
    checks.require(op.get("mode","treat") in {"treat","stabilize"} and (feat or stabilize),"治疗需要医疗师专长")
    checks.require(attacks.distance(state,key,t)<=5 and patient["status"] not in {"dead","escaped"},"需要触及仍可救治的目标")
    rules_stabilizing.touch(state,key,t,op)
    checks.require((patient["status"]=="dying" and patient["hp"]==0) if stabilize else not patient.get("healer_treated"),"目标并非濒死或已在本次休息前接受过治疗")
    initiative.spend(state,key,"action");consume_kit(c)
    if stabilize:
        rules_stabilizing.mark_stable(state,patient,0 if state["combat"].get("active") else .1)
        if feat and not patient.get("healer_treated"):damage.heal(patient,1,out)
        if patient["status"]=="stable":out.append(rules_stabilizing.receipt(patient))
        else:out.append(f"{patient['name']}恢复了意识。")
    else:
        hd=patient.get("level") or creature_data(patient.get("source"))[1]
        checks.require(hd,"请从目标的数据块确认生命骰数量")
        damage.heal(patient,attacks.damage_roll(state,f"1d6+{4+hd}",out,"医疗包治疗"),out)
        patient["healer_treated"]=True
    if not state["combat"].get("active"):initiative.clock(state,.1,out)


def inspire(state,key,op,out):
    c=checks.actor(state,key)
    checks.require(not state["combat"].get("active") and awake(c),"鼓舞需十分钟连续演说，应在战斗外进行")
    ids=checks.names(op.get("targets",[key]),"演说对象")
    checks.require(1<=len(ids)<=6,"一次可鼓舞1至6名友方")
    distances=op.get("distances",{});checks.require(isinstance(distances,dict),"distances须按目标指定")
    value=max(0,c["level"]+checks.mod(c,"cha"))
    for target in ids:
        v=checks.actor(state,target)
        checks.require(target in state["party"] or v.get("allied_mount"),"鼓舞对象须为实际友方")
        checks.require((checks.integer(distances[target],0,10000,"相距尺数") if target in distances else attacks.distance(state,key,target))<=30,"鼓舞对象须在30尺内")
        spoken=set(c.get("languages",[]))&set(v.get("languages",[]))
        checks.require((target==key or bool(spoken)) and (not op.get("language") or op["language"] in spoken),"目标须能理解演说所用语言")
        senses=rules_effects.effect_names(v)
        checks.require(v["status"]=="alive" and not senses&{"昏迷","石化"} and not {"目盲","耳聋"}<=senses and not v.get("leader_inspired"),"目标须能看见或听见演说，且自上次鼓舞后已完成休息")
        rules_effects.grant_temp_hp(state,target,value,"领袖之证",op.get("temp_hp_choice"))
        v["leader_inspired"]=True
        out.append(f"{v['name']}受到鼓舞，临时 HP 为{v['temp_hp']}。")
    initiative.clock(state,10)


def shield_value(c):
    if not c.get("shield") or "盾牌大师" not in c.get("feats",[]) or not awake(c):return 0
    return 2+characters.enchanted(c.get("hands",{}).get("off"),{"盾牌","木盾"})[1]


def half_damage(state,key,passed,amount,out,*,area=False):
    c=checks.actor(state,key);rider=rider_of(state,key)
    levels=c.get("class_levels",{})
    if area and (max(levels.get("游荡者",0),levels.get("武僧",0))>=7 or "反射闪避" in c.get("choices",{}).get("高效猎人防术",[])):
        reduced=0 if passed else amount//2
        out.append(f"{c['name']}使用反射闪避，伤害由 {amount} 降至 {reduced}。")
        return reduced
    if rider and "骑乘战斗" in rider["feats"]:return 0 if passed else amount//2
    if passed and shield_value(c) and c.get("shield_block"):
        try:initiative.spend(state,key,"reaction")
        except ValueError:pass
        else:
            c.pop("shield_block",None);out.append("盾牌大师消耗反应挡住伤害。");return 0
    return amount//2 if passed else amount


def shove(state,key,op,out):
    c=checks.actor(state,key);target=op.get("target");v=checks.actor(state,target);b=initiative.turn_budget(state,key)
    charger=op["name"]=="冲锋手"
    if charger:
        checks.require(b and b.get("dashed"),"冲锋手须先执行疾走动作")
    else:
        checks.require(shield_value(c) and b and b.get("attack_weapons"),"盾牌推撞需已执行攻击动作并持盾")
    checks.require(target in state["combat"]["order"] and target!=key and attacks.distance(state,key,target)<=5 and size(v)<=size(c)+1,"目标须在5尺内且至多大一型")
    reach=10 if charger and abs(b.get("last_move",0))>=10 else 5
    feet=checks.integer(op.get("feet",reach),1 if reach==10 else 5,reach,"推开距离") if charger and op.get("result")=="push" else reach
    rules_conditions.check_hostility(state,key,[target]);initiative.spend(state,key,"bonus")
    result=op.get("result","prone");checks.require(result in {"prone","push"},"推撞须选择击倒或推开")
    def skill(unit,stat,name):
        return checks.mod(unit,stat)+checks.proficiency(unit)*(int(name in unit.get("skills",[]))+int(name in unit.get("expertise",[])))
    choices=[(skill(v,"str","运动"),"str"),(skill(v,"dex","体操"),"dex")]
    bonus,ability=max(choices) if not op.get("defense") else next((x for x in choices if x[1]==op["defense"]),(None,None))
    checks.require(ability,"抵抗推撞使用力量运动或敏捷体操")
    success=bool(rules_conditions.all_names(v) & rules_conditions.INCAPACITATED)
    if success:
        out.append("目标处于失能状态，推撞自动成功。")
    else:
        checks.d20(state,out,"抵抗推撞",bonus,None,actor_key=target,ability=ability,
              context={"skill":"运动" if ability=="str" else "体操"})
        target_value=state["rolls"][-1]["total"]
        success,_=checks.d20(state,out,"冲锋推撞" if charger else "盾牌推撞",skill(c,"str","运动"),target_value+1,
                        actor_key=key,ability="str",context={"skill":"运动"})
    if success and result=="prone":rules_conditions.apply_condition(state,target,"倒地",{"actor":key},out)
    if success and result=="push":
        p=state["combat"]["positions"]
        rules_conditions.move(state,target,{"away_from":key,"feet":feet} if attacks.distance(state,key,target) else {"feet":feet},out,forced=True)


def feature(state,key,op,out):
    name=op["name"];c=checks.actor(state,key);checks.require(name in c.get("feats",[]),"角色未取得该专长")
    if name=="医疗师":medical(state,key,op,out)
    elif name=="领袖之证":inspire(state,key,op,out)
    elif name=="骑乘战斗":
        checks.require(op.get("mode","guard")=="guard" and active_mount(state,c),"骑手需正骑乘可行动的坐骑")
        c["guard_mount"]=bool(op.get("enabled",True));out.append("已更新保护坐骑的安排。")
    elif name=="冲锋手" or op.get("mode","shove")=="shove":
        checks.require(op.get("mode","shove")=="shove","冲锋手可用附赠动作推撞")
        shove(state,key,op,out)
    else:
        checks.require(op.get("mode")=="block" and shield_value(c),"须持盾预定盾牌大师反应")
        c["shield_block"]=bool(op.get("enabled",True));out.append("已更新以盾牌阻挡伤害的安排。")


def bind_rule_extensions(
    *, attacks_provider, damage_provider, initiative_provider, rules_beasts_provider,
    rules_familiar_provider, rules_stabilizing_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, damage, initiative, rules_beasts, rules_familiar, rules_stabilizing
    attacks = attacks_provider
    damage = damage_provider
    initiative = initiative_provider
    rules_beasts = rules_beasts_provider
    rules_familiar = rules_familiar_provider
    rules_stabilizing = rules_stabilizing_provider
