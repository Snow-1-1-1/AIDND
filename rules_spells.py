"""Recurring PHB spell templates. Scene-specific interactions stay in the cited ruling path."""
import math
import re
import rules as r
from rules_catalog import ABILITY_NAMES, spell_details


def life_domain_level(caster):
    domain=caster.get("subclasses",{}).get("牧师",caster.get("subclass") if caster.get("class")=="牧师" else None)
    if domain!="生命领域":return 0
    return caster.get("class_levels",{}).get("牧师",caster.get("level",0) if caster.get("class")=="牧师" else 0)


def bind_thorn_pull(op,text):
    if op.get("actor","hero")!="hero":return op
    pull=None
    for clause in re.split(r"[，,。；;！!]",text):
        if re.search(r"(?:别|不要|不用|不必|不想|不)(?:再)?(?:拉|拖|拽)|只(?:攻击|打伤害|造成伤害)",clause):
            pull=0
        elif match:=re.search(r"(?:拉|拖|拽)(?:近|回|过来|回来)?\s*([0-9]+|[零一二两三四五六七八九十百]+)\s*(?:英)?尺",clause):
            pull=r.mobility.number(match[1])
    return {**op,"pull_feet":pull} if pull is not None else op


def bind_self_healing(op,text):
    if op.get("actor","hero")!="hero" or not text:return op
    decline=r"(?:别|不要|不用|不必|不想|不|放弃)(?:(?:发动|使用|用)神佑医者|神佑医者|(?:给|为)(?:我自己|自己|我)(?:回血|恢复生命值|治疗|疗伤)|自疗)"
    if re.search(decline,text):return {**op,"blessed_healer":False}
    return op


def healing_amount(state,caster,spell,rank,count,sides,modifier,out):
    cleric=life_domain_level(caster)
    label=spell
    if cleric>=1 and rank>=1:
        modifier+=2+rank
        label+=f"（生命门徒 +{2+rank}，PHB 第60页）"
        if cleric>=17:
            amount=max(0,count*sides+modifier)
            out.append(f"{label}：极效治疗取满 {count}d{sides}{modifier:+} = {amount}。")
            return amount
    return r.damage_roll(state,f"{count}d{sides}{modifier:+}",out,label)


def heal_living(unit,amount,out):
    creature=r.spell_hits.current_creature_type(unit)
    if creature in {"不死生物","不死","亡灵","构装","构装体","构装生物"}:
        out.append(f"{unit['name']}未受到治疗效果。")
        return
    r.heal(unit,amount,out)


def heal_targets(caster,targets,amount,rank,op,out):
    use=op.get("blessed_healer",True)
    r.require(type(use) is bool,"神佑医者请选择使用或放弃。")
    healed_other=False
    for target in targets:
        before=target["hp"]
        heal_living(target,amount,out)
        if target is not caster and target["hp"]>before:healed_other=True
    if healed_other and use and rank>=1 and life_domain_level(caster)>=6:
        out.append(f"神佑医者（PHB 第60页）：本次施法可为{caster['name']}恢复 {2+rank} 点生命值。")
        r.heal(caster,2+rank,out)

# Spell ability save, base dice, per upcast level dice, die size, dmg type, half on save.
SAVE_DAMAGE={
"燃烧之手":("dex",3,1,6,"火焰",True),"雷鸣波":("con",2,1,8,"雷鸣",True),"不谐低语":("wis",3,1,6,"心灵",True),
"粉碎音波":("con",3,1,8,"雷鸣",True),"火球术":("dex",8,1,6,"火焰",True),"闪电束":("dex",8,1,6,"闪电",True),
"毒气喷溅":("con",1,0,12,"毒素",False),"酸液飞溅":("dex",1,0,6,"强酸",False),"恶言相加":("wis",1,0,4,"心灵",False),
"炼狱叱喝":("dex",2,1,10,"火焰",True),"寒冰锥":("con",8,1,8,"冷冻",True),"枯萎术":("con",8,1,8,"黯蚀",True),
"死亡法阵":("con",8,2,6,"黯蚀",True),"阳炎射线":("con",6,0,8,"光耀",True),"连锁闪电":("dex",10,0,8,"闪电",True),
"解离术":("dex",10,3,6,"力场",False),"阳炎爆":("con",12,0,6,"光耀",True),"火焰风暴":("dex",7,0,10,"火焰",True),
"死亡一指":("con",7,0,8,"黯蚀",True)}
ROLL_ATTACK={"灼热射线":(2,6,"火焰"),"繁彩球":(3,8,None),"巫术箭":(1,12,"闪电"),"荆棘之鞭":(1,6,"穿刺"),"燃火术":(1,8,"火焰")}
SAVE_CONDITIONS={"人类定身术":("wis","麻痹"),"怪物定身术":("wis","麻痹"),"魅惑人类":("wis","魅惑"),"化兽为友":("wis","魅惑"),"妖火":("dex","妖火"),"纠缠术":("str","束缚"),"恐惧术":("wis","恐慌")}
def bind_fireball_sculpt(state,op,text):
    choice=re.search(r"法术塑形(?:只)?保护([^。！？；，,]+)",text)
    if not choice:return op
    units=r.effects.all_units(state)
    protected=[]
    for name in re.split(r"、|和|与",choice[1].strip()):
        matches=[k for k,v in units.items() if v.get("name")==name.strip() and r.divination.where(state,k) is not None]
        r.require(len(matches)==1,"法术塑形需要可辨认的现场目标。")
        protected.append(matches[0])
    op={**op,"sculpt_targets":protected}
    center=text.partition("为中心")
    if not center[1]:return op
    points=[r.divination.where(state,k) for k,v in units.items() if v.get("name") and v["name"] in center[0] and r.divination.where(state,k) is not None]
    if points and all(r.exploration_magic.separation(points[0],p)==0 for p in points):
        op["point"]=points[0]
    return op


def bind_ray_choices(op,text):
    from library_trade import _number
    choices={}
    for match in re.finditer(r"(元素亲和|强效塑能)(?:加值)?(?:留给|加到|加在|用于|放在)第(十一|[一二三四五六七八九十]|\d{1,2})[束道发]",text or ""):
        field="affinity_ray" if match[1]=="元素亲和" else "evocation_ray"
        choices[field]=_number(match[2])
    return {**op,**choices}


def active_affinity(card,minute):
    return next((fx for fx in card.get("effects",[]) if fx.get("name")=="元素亲和"
                 and fx.get("element") and fx.get("until",0)>minute),None)


def elemental_affinity(state,op,out,c,spell):
    chosen=c.get("choices",{}).get("巨龙先祖",[])
    element=r.build.DRAGONS.get(chosen[0]) if chosen else None
    if spell in SAVE_DAMAGE:damage=SAVE_DAMAGE[spell][4]
    elif spell in ROLL_ATTACK:damage=ROLL_ATTACK[spell][2] or op.get("damage_type","火焰")
    else:damage={"冷冻射线":"冷冻","火焰箭":"火焰","致病射线":"毒素","电爪":"闪电"}.get(spell)
    eligible=(element and element==damage and c.get("subclasses",{}).get("术士")=="龙族血脉"
              and c.get("class_levels",{}).get("术士",0)>=6)
    if "affinity_ray" in op:
        r.require(eligible and spell=="灼热射线" and op.get("affinity_bonus",True),"指定射线需要可用于灼热射线的元素亲和。")
    if op.get("affinity_resistance"):
        r.require(eligible,"元素亲和抗性需要施放与六级龙族血脉术士先祖对应的伤害法术。")
        pool=c["resources"]["术法点"]
        r.require(pool["remaining"]>=1,"元素亲和抗性需要 1 术法点。")
        pool["remaining"]-=1
        c["effects"]=[fx for fx in c["effects"] if fx["name"]!="元素亲和"]
        c["effects"].append({"name":"元素亲和","element":element,"until":state["minutes"]+60,"source":"phb:r103-0"})
        out.append(f"元素亲和消耗 1 术法点，获得 1 小时{element}抗性。")
    return max(0,r.mod(c,"cha")) if eligible and op.get("affinity_bonus",True) else 0


def thunderwave_targets(state,key,op):
    origin=r.silence.coordinates(r.divination.where(state,key))
    if "cube_min" in op:
        corner=r.silence.coordinates(op["cube_min"])
    else:
        named=op.get("target") or next(iter(op.get("targets") or []),None)
        r.require(named,"雷鸣波需要指定立方体范围或朝向的目标。")
        aim=r.silence.coordinates(r.divination.where(state,named))
        axis=max(range(3),key=lambda i:abs(aim[i]-origin[i]))
        r.require(aim[axis]!=origin[axis],"请指定雷鸣波立方体所在的方向。")
        corner=[v-7.5 for v in origin]
        corner[axis]=origin[axis]-(15 if aim[axis]<origin[axis] else 0)
    def inside(p):return all(lo<=v<=lo+15 for lo,v in zip(corner,p))
    r.require(inside(origin) and any(v in (lo,lo+15) for lo,v in zip(corner,origin)),
              "雷鸣波的施法者必须位于15尺立方体的一个面上。")
    affected=[]
    for t,unit in r.effects.all_units(state).items():
        if not r.dragonborn.present(state,t,unit):continue
        point=r.divination.where(state,t)
        r.require(point is not None,"需要先确定同场生物的位置，才能判定雷鸣波范围。")
        p=r.silence.coordinates(point)
        if p!=origin and inside(p):affected.append(t)
    named=op.get("targets") or ([op["target"]] if op.get("target") else [])
    r.require(all(t in affected for t in named),"指定目标在雷鸣波范围之外。")
    return affected,corner


def thunderwave_sound(state,key,out):
    place=state.get("scene_location","")
    origin=r.divination.where(state,key)
    for listener,unit in r.effects.all_units(state).items():
        point=r.divination.where(state,listener)
        if point is None or unit.get("presence","present")!="present":continue
        heard=(not (r.conditions.all_names(unit)&{"耳聋","昏迷"})
               and r.exploration_magic.separation(origin,point)<=300 and r.silence.sound_reaches(state,key,listener))
        unit["thunder_witness"]={"地点":place,"游戏分钟":state["minutes"],"听见巨响":heard}
        if not heard:continue
        unit["last_heard_thunder"]={"place":place,"minute":state["minutes"],"sound":"雷霆巨响"}
        if listener=="hero":out.append("你听见一声雷霆巨响。")


def thunderwave_objects(state,key,corner,out):
    place=state.get("scene_location","")
    origin=r.silence.coordinates(r.divination.where(state,key))
    objects=state.get("light_objects",{})
    for row in state.get("ground_items",[]):
        if row.get("location")!=place or row.get("quantity",0)<=0:continue
        linked=objects.get(row.get("light_object"),{})
        if any(obj.get(flag) for obj in (row,linked) for flag in ("fixed","anchored","holder","living_plant")):continue
        pos=row.get("position")
        extent=row.get("extent",linked.get("extent"))
        if pos is None or type(extent) not in (int,float) or extent<=0:continue
        point=r.silence.coordinates(pos)
        if not all(lo+extent/2<=v<=lo+15-extent/2 for lo,v in zip(corner,point)):continue
        gap=math.dist(point,origin)
        if not gap:continue
        end=r.exploration_magic.location_point([v+10*(v-a)/gap for v,a in zip(point,origin)])
        row["position"]=end
        if linked:linked["point"]=end
        out.append(f"雷鸣波将{row['item']}推离10尺。")


def displace_from_caster(state,key,target,feet,spell,out):
    combat=state["combat"]
    place=state.get("scene_location","")
    positions=combat["positions"] if combat.get("active") else state.get("scene_positions",{}).get(place,{})
    origin=positions.get(key,0 if key=="hero" else None)
    start=positions.get(target,0 if target=="hero" else None)
    r.require(start is not None and origin is not None,"施法位移需要先确认双方的位置。")
    a,b=r.silence.coordinates(origin),r.silence.coordinates(start)
    gap=math.dist(a,b)
    if not gap:
        r.require(feet<=0,"同一位置无法确定推离方向。")
        return
    if combat.get("active"):
        step=max(-abs(start-origin),feet)
        r.conditions.move(state,target,{"feet":step if start>origin else -step},out,forced=True)
    else:
        step=max(-gap,feet)
        end=a if step==-gap else [y+(y-x)*step/gap for x,y in zip(a,b)]
        positions[target]=r.exploration_magic.location_point(end)
        verb="推离" if step>0 else "拉近"
        out.append(f"{spell}将{r.actor(state,target)['name']}{verb}了{abs(step):g}尺。")


def flee_whispers(state,key,target,op,out):
    unit=r.actor(state,target)
    if unit["status"]!="alive":return
    origin=r.divination.where(state,key)
    start=r.divination.where(state,target)
    if not all(type(x) is int for x in (origin,start)) or origin==start:
        out.append("需要根据现场确认安全的远离方向。")
        return
    direction=1 if start>origin else -1
    speed=r.effects.speed(unit)
    if not speed:return
    limit=r.integer(op.get("safe_feet",speed),0,10000,"至明显危险前可安全撤离的尺数")
    feet=direction*min(speed,limit)
    try:r.spend(state,target,"reaction")
    except ValueError as e:
        out.append(f"{unit['name']}无法执行撤离反应：{e}。")
        return
    budget=r.turn_budget(state,target)
    if budget is None:
        if "倒地" in r.conditions.all_names(unit):feet=direction*min(speed//2,limit)
        positions=state["scene_positions"][state["scene_location"]]
        positions[target]=start+feet
        out.append(f"{unit['name']}执行反应，远离施法者{abs(feet)}尺。")
        return
    prior=budget.copy()
    budget.update(feet=speed,dashed=False,disengaged=False)
    try:
        r.conditions.move(state,target,{"feet":feet},out,reaction=True,up_to=True)
    except ValueError as e:
        out.append(f"{unit['name']}无法继续撤离：{e}。")
    finally:
        for field in ("feet","last_move","dashed","disengaged","jump_approach"):
            if field in prior:budget[field]=prior[field]
            else:budget.pop(field,None)


def wither_plant(state,op,key,rank,dc,out):
    name=r.string(op["plant"],"植物名称")
    r.require(not op.get("target") and not op.get("targets"),"一次枯萎术只能指定一个目标。")
    place,origin=r.silence.location(state,key)
    rows=[row for row in state.get("ground_items",[]) if row.get("item")==name
          and row.get("location")==place and row.get("quantity",0)>0]
    r.require(len(rows)==1 and rows[0]["quantity"]==1,"先确认现场中一株可单独辨认的植物。")
    row=rows[0]
    r.require(type(row.get("magical")) is bool and row.get("living_plant",True) is True and
              (row.get("living_plant") or name in {"灌木","树苗","橡树","柳树","松树","白桦树"}),
              "需要确认目标是活植物及其魔法性质。")
    r.require(not row.get("withered"),"这株植物已经枯死。")
    point=row.get("position")
    distance=r.exploration_magic.known_distance(origin,point)
    r.require(distance is not None and distance<=30,"枯萎术需要确认植物位于30尺内。")
    conditions=r.conditions.all_names(r.actor(state,key))
    r.require(not row.get("concealed") and not row.get("covered") and op.get("clear_path",True)
              and op.get("cover") not in ("total","全身") and not r.exploration_magic.dark_line(state,key,point=point)
              and ("目盲" not in conditions or r.conditions.blindsight(r.actor(state,key),conditions)>=distance>0),
              "枯萎术需要看见植物并有畅通的施法路径。")
    if row["magical"]:
        hp=row.get("hp")
        save=row.get("save_bonus",{}).get("con")
        r.require(type(hp) is int and hp>0 and type(save) is int,"先确认魔法植物的生命值和体质豁免加值。")
        passed,_=r.d20(state,out,f"{name}对枯萎术的体质豁免",save,dc,-1)
        maximum=(rank+4)*8
        damage=maximum//2 if passed else maximum
        row["hp"]=max(0,hp-damage)
        out.append(f"枯萎术伤害取最大值 {maximum}，{name}受到 {damage} 点黯蚀伤害，剩余 HP {row['hp']}。")
        if row["hp"]:return
    row["withered"]=True
    out.append(f"{name}枯萎死去。" if row["magical"] else f"{name}枯萎死去，无需豁免。")


def disintegrate_gear(state,key,out):
    import library
    card=r.actor(state,key)
    inventory=card.get("inventory",{})
    weapons=r.tables()[1]
    location=r.web.place_of(state,key)
    position=r.web.position(state,key)
    for name,count in list(inventory.items()):
        if count<=0:continue
        magical=(name in card.get("attuned",[]) or name in card.get("item_charges",{}) or r.enchanted(name,weapons)[1] or
                 r.enchanted(name,r.ARMOR)[1] or r.enchanted(name,{"盾牌","木盾"})[1] or
                 r.divination.item_source(name,library.DB.stat().st_mtime_ns))
        identity=r.divination.item_key(card.get("id"),name)
        known=state.get("arcane_items",{}).get(identity,{})
        surviving=count if magical else int(bool(known.get("source")))
        del inventory[name]
        if surviving:
            row={"item":name,"quantity":surviving,"owner":card["name"],"location":location,"position":position,"magical":True}
            state.setdefault("ground_items",[]).append(row)
            r.exploration_magic.dropped(state,key,name,row)
            r.divination.transfer(state,card.get("id"),location,name)
            out.append(f"{name} × {surviving} 留在原处。")
        for qty,reason in ((surviving,"解离后遗留"),(count-surviving,"随身体解离")):
            if qty:card.setdefault("inventory_history",[]).append({"item":name,"quantity":-qty,"source":reason})
    if "hands" in card:
        card.update(hands={"main":"","off":""},armor="",shield=False)
        card.get("worn_magic",{}).clear()
        r.recalc_ac(card)
    out.append(f"{card['name']}的非魔法随身物品一同化为灰尘。")


def effect(state, op, out, key, s, level, rank, bonus,affinity=0,evocation=0):
    c=r.actor(state,key);dc=8+bonus
    if s=="枯萎术" and "plant" in op:
        wither_plant(state,op,key,rank,dc,out)
        return
    if s not in {*SAVE_DAMAGE,*ROLL_ATTACK,*SAVE_CONDITIONS,"治疗祷言","群体疗伤术","群体治愈真言"}:return
    ids=op.get("targets") or ([op["target"]] if op.get("target") else [])
    field=None
    if s=="粉碎音波" and "point" in op:
        import rules_shatter
        ids,place,point=rules_shatter.area(state,key,op)
        field=(place,point)
        r.conditions.check_hostility(state,key,ids)
    r.require(isinstance(ids,list) and (bool(ids) or field is not None or s=="雷鸣波" or s=="火球术" and "point" in op),"需要传入实际受到影响的 target 或 targets")
    if s!="灼热射线":r.require(len(set(ids))==len(ids),"目标不能重复")
    targets=[r.actor(state,k) for k in ids]
    scale=1+sum(c["level"]>=n for n in (5,11,17))
    if s in SAVE_DAMAGE:
        if s=="雷鸣波" and "cube_min" in op:
            thunderwave_sound(state,key,out)
            thunderwave_objects(state,key,op["cube_min"],out)
        if s=="恶言相加" and ("耳聋" in r.conditions.all_names(targets[0]) or not r.silence.sound_reaches(state,key,ids[0])):
            out.append(f"{targets[0]['name']}听不见咒骂，恶言相加未生效。")
            return
        ability,count,per,sides,dmg,half=SAVE_DAMAGE[s]
        protected=op.get("sculpt_targets",[])
        r.require(isinstance(protected,list) and all(isinstance(t,str) and t in ids and t!=key for t in protected)
                  and len(protected)==len(set(protected)) and len(protected)<=rank+1,"法术塑形只能选择环阶加一以内的不同受影响生物，且不能选择自己。")
        for t in protected:
            distance=r.exploration_magic.known_distance(r.divination.where(state,key),r.divination.where(state,t))
            r.require(distance is not None and r.conditions.sees_unit(state,key,t,distance)
                      and not r.hiding.hidden_from(state,t,key) and not r.exploration_magic.dancing.naturally_unseen(state,key,t),"法术塑形需要能看见受影响的目标。")
        potent=not level and r.images.has(c,"强力戏法")
        half=half or potent
        flat={"解离术":40,"死亡一指":30}.get(s,0)
        count=count*scale if not level else count+per*(rank-level)
        plant=False
        if s=="枯萎术":
            r.require(len(ids)==1,"枯萎术只能指定一个目标。")
            kind=r.spell_hits.current_creature_type(targets[0])
            if kind in {"构装","构装体","构装生物","不死","亡灵","不死生物"}:
                out.append(f"枯萎术对{targets[0]['name']}（{kind}）无效。")
                return
            plant=kind in {"植物","植物生物"}
        if plant:
            amount=count*sides
            out.append(f"枯萎术对植物的{count}d{sides}伤害取最大值 {amount}。")
        else:
            amount=r.damage_roll(state,f"{count}d{sides}+{flat}",out,s,caster=key,element=dmg,affinity=affinity,evocation=evocation)
        if s=="火球术" and "point" in op:r.web.ignite_fireball(state,key,op["point"],out)
        if field is not None:rules_shatter.damage_objects(state,*field,amount,out)
        for t,v in zip(ids,targets):
            if t in protected:
                out.append(f"{v['name']}因法术塑形自动通过{s}豁免，未受伤害。")
                continue
            single=s in {"不谐低语","毒气喷溅","恶言相加","炼狱叱喝","枯萎术","解离术","死亡一指"} or s=="酸液飞溅" and len(ids)==1
            inorganic=s=="粉碎音波" and (v.get("species") in {"石魔像","铁魔像","土元素"} or v.get("body_material") in {"石头","水晶","金属"})
            seen=r.barbarian_instinct.native(state,t,s) if ability=="dex" else {}
            if ability=="dex" and (single or s in {"燃烧之手","闪电束"}):
                seen={**seen,"cover_origin":key}
            reason=f"{v['name']}对{s}的{ABILITY_NAMES[ability]}豁免"
            if s=="不谐低语" and "耳聋" in (r.conditions.all_names(v)|r.silence.projected(state,t,v)):
                passed=True
                out.append(f"{v['name']}处于耳聋状态，对不谐低语的感知豁免自动成功。")
            else:
                if s=="不谐低语":r.require(r.silence.sound_reaches(state,key,t),"低语无法传到目标的位置。")
                passed,_=r.d20(state,out,reason,r.save_bonus(state,t,ability),dc,op.get("save_advantage",0),actor_key=t,save_ability=ability,disadvantage=inorganic or plant,context={"cover":op.get("cover","none"),"spell_caster":key,"single_target":single,**seen})
            reduced=(amount//2 if half else 0) if passed else amount
            if passed and potent:out.append(f"{v['name']}豁免成功，强力戏法使伤害减半。")
            if half and ability=="dex":
                reduced=r.feat_support.half_damage(state,t,passed,amount,out,area=s in {"燃烧之手","火球术","闪电束","火焰风暴"})
            prior_hp=v["hp"]
            r.harm(state,t,reduced,out,key,damage_type=dmg,spell=True,disintegrate=s=="解离术" and not passed)
            if s=="解离术" and not passed and prior_hp>0 and v["hp"]==0:
                v.update(status="dead",disintegrated=True,died_at=state["minutes"])
                v.pop("death_due",None)
                out.append(f"{v['name']}被解离，躯体化为灰尘。")
            if s=="雷鸣波" and not passed:displace_from_caster(state,key,t,10,s,out)
            if s=="不谐低语" and not passed:flee_whispers(state,key,t,op,out)
            if s=="恶言相加" and not passed and v["status"]!="dead":
                r.spell_hits.add(state,key,t,s,t,"end",out)
    elif s in ROLL_ATTACK:
        count,sides,dmg=ROLL_ATTACK[s]
        origin=r.divination.where(state,key)
        for target in dict.fromkeys(ids):
            r.spell_d4.clear_path(state,op,key,target,origin,r.divination.where(state,target))
        if s=="灼热射线":
            if len(ids)==1: ids=ids*(rank+1);targets=targets*(rank+1)
            r.require(len(ids)==rank+1,"每束灼热射线须指定目标")
            if "affinity_ray" in op:r.integer(op["affinity_ray"],1,len(ids),"元素亲和的射线序号")
            if "evocation_ray" in op:r.integer(op["evocation_ray"],1,len(ids),"强效塑能的射线序号")
        else:r.require(len(ids)==1,"此法术需要一个目标")
        if not dmg:
            dmg=op.get("damage_type","火焰");r.require(dmg in ["强酸","冷冻","火焰","闪电","毒素","雷鸣"],"繁彩球属性无效")
        count=count*scale if not level else count+(rank-level if s!="灼热射线" else 0)
        pull=r.integer(op.get("pull_feet",0),0,10,"拉近尺数") if s=="荆棘之鞭" else 0
        for ray,(t,v) in enumerate(zip(ids,targets),1):
            t=r.feat_support.redirect(state,key,t,out);v=r.actor(state,t)
            hit,face=r.d20(state,out,s,bonus,v["ac"],op.get("advantage",0),attack=True,actor_key=key,target_key=t,context={**op,"reckless":op.get("reckless",False) if ray==1 else False,"ranged_attack":s!="荆棘之鞭"})
            if hit:
                frost=r.vigor.frost(v) if s=="荆棘之鞭" else 0
                critical=face==20 or r.conditions.critical_near(state,key,t)
                applied=affinity if op.get("affinity_ray",ray)==ray else 0
                empowered=evocation if op.get("evocation_ray",ray)==ray else 0
                amount=r.damage_roll(state,f"{count}d{sides}",out,s,critical,caster=key,element=dmg,affinity=applied,evocation=empowered)
                if empowered:evocation=0
                if applied:affinity=0
                r.harm(state,t,amount,out,key,critical,damage_type=dmg,spell=True,attack_hit=True,melee_hit=s=="荆棘之鞭")
                r.vigor.retaliate(state,key,t,frost,out)
                if pull and r.feat_support.size(v)<=r.feat_support.SIZE.index("大型"):
                    displace_from_caster(state,key,t,-pull,s,out)
    elif s in SAVE_CONDITIONS:
        ability,name=SAVE_CONDITIONS[s]
        if s in {"人类定身术","怪物定身术","魅惑人类","化兽为友"}:r.require(len(ids)<=1+rank-level,"目标数量超出环阶")
        for t,v in zip(ids,targets):
            if s=="化兽为友":
                kind=r.spell_hits.current_creature_type(v)
                r.require(kind=="野兽","化兽为友须选择野兽。")
                here,there=r.divination.where(state,key),r.divination.where(state,t)
                dist=r.exploration_magic.known_distance(here,there)
                r.require(dist is not None,"须先确认施法者与野兽都在现场及各自的位置。")
                r.require(dist<=30,"化兽为友的目标必须在30尺内。")
                r.spell_d4.clear_path(state,op,key,t,here,there)
                for viewer,subject in ((key,t),(t,key)):
                    r.require(r.conditions.sees_unit(state,viewer,subject,dist) and not r.hiding.hidden_from(state,subject,viewer)
                              and not r.exploration_magic.dancing.naturally_unseen(state,viewer,subject),"施法者和野兽必须能互相看见。")
                r.require("耳聋" not in r.conditions.all_names(v) and r.silence.sound_reaches(state,key,t),"野兽必须能听见施法者。")
                if v["abilities"]["int"]>=4 or r.social_magic._immune(state,t):
                    out.append(f"{s}对{v['name']}无效。")
                    continue
            if s=="怪物定身术" and r.spell_hits.current_creature_type(v) in {"亡灵","不死生物"}:
                out.append(f"{s}对{v['name']}无效。")
                continue
            if name=="麻痹" and r.spell_hits.immunity(v,name):
                out.append(f"{v['name']}免疫麻痹。")
                continue
            if name=="恐慌" and r.spell_hits.immunity(v,name):
                out.append(f"{v['name']}免疫恐慌。");continue
            seen=r.barbarian_instinct.native(state,t,s) if ability=="dex" else {}
            reason=f"{v['name']}对{s}的{ABILITY_NAMES[ability]}豁免"
            passed,_=r.d20(state,out,reason,r.save_bonus(state,t,ability),dc,op.get("save_advantage",0),actor_key=t,save_ability=ability,context={"cover":op.get("cover","none"),"spell_caster":key,**seen})
            if not passed:
                duration=r.duration_minutes(spell_details().get(s,{}).get("duration","")) or 60
                fx={"name":name,"until":state["minutes"]+duration,"source":s,"caster_id":key,"concentration":c.get("concentration")==s}
                if s in {"人类定身术","怪物定身术"}:fx.update(repeat_dc=dc,repeat_ability=ability)
                v.setdefault("effects",[]).append(fx)
                if name in r.effects.INCAPACITATED:r.effects.stop_concentration(state,t,out)
                out.append(f"{v['name']}受到{name}。")
    else:
        count=2+rank-2 if s=="治疗祷言" else 3+rank-5 if s=="群体疗伤术" else 1+rank-3
        sides=4 if s=="群体治愈真言" else 8
        r.require(len(ids)<=6,"群体治疗至多六个目标")
        if s=="群体疗伤术":
            place,origin=r.silence.location(state,key)
            if origin is None and key=="hero":origin=0
            positions=[]
            for target in ids:
                site,pos=r.silence.location(state,target)
                if target==key:pos=origin
                r.require(site==place and pos is not None,"请先确认受治疗生物在同一场景中的位置。")
                positions.append(r.silence.coordinates(pos))
            point=op.get("point",positions[0] if len(ids)==1 else None)
            r.require(point is not None,"请指定群体疗伤术的治疗中心。")
            center=r.silence.coordinates(point)
            r.require(op.get("clear_path",True) is True and math.dist(r.silence.coordinates(origin),center)<=60,
                      "群体疗伤术的中心须在60尺内，且通往中心的路径不能被完全遮挡。")
            r.require(all(math.dist(center,p)<=30 for p in positions),"所选目标必须在治疗中心的30尺半径内。")
        result=healing_amount(state,c,s,rank,count,sides,bonus-r.proficiency(c),out)
        heal_targets(c,targets,result,rank,op,out)

