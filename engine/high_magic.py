"""Direct high-level effects with fixed healing, hit-point thresholds and save riders."""
from engine import attacks, checks, damage, initiative, rules_conditions, rules_restoration, rules_spell_hits

from engine import spell_areas

HEALING={"医疗术","群体医疗术","再生术","律令医疗"}
WORDS={"律令死亡":(100,"死亡"),"律令震慑":(150,"震慑")}
CONTROL={
    "怪影杀手":("wis","恐慌",1),
    "支配怪物":("wis","魅惑",60),
    "群体暗示术":("wis","暗示",1440),
    "奥图迷舞":(None,"奥图迷舞",1),
    "摄心目光":("wis",None,1),
}
AURAS={"圣洁灵光":30,"法术无效结界":10,"反魔法力场":10}
SPELLS=spell_areas.AREAS.keys() | AURAS.keys() | HEALING | CONTROL.keys() | WORDS.keys() | {"真知术","重伤术","时间停止","预警术","心灵屏障","弱智术","石化术","圣言术","形体变化","完全变形术"}
CONTRACTS={
    **spell_areas.CONTRACTS,
    **{s:s+"以施法者为中心；圣洁灵光用targets指定范围内获得保护的生物。" for s in AURAS},
    "支配怪物":"指定target，正在与目标交战时其豁免具有优势。",
    "群体暗示术":"targets至多12名听懂建议的目标，suggestion为合理建议。",
    "怪影杀手":"用point指定120尺内的恐惧幻象中心，半径30尺。",
    "奥图迷舞":"用target指定可见生物，目标可用break_dance动作进行感知豁免。",
    "摄心目光":"用target和mode:sleep/panic/sicken选择效果，维持时用eyebite动作选新目标。",

    **{s:s+"用target指定目标。" for s in ("真知术","预警术","心灵屏障","弱智术","石化术")},
    **{s:s+"用form指定数据块，target指定生物，willing表明是否自愿。" for s in ("形体变化","完全变形术")},
    "形体变化":"form须为已见形态；专注期间用change_shape(form)花一个动作更换，新形态不额外回血。",
    "完全变形术":"生物变生物用target、form、willing；物件转换用mode:creature_to_object/object_to_creature、subject及原文绑定。",
    "圣言术":"圣言术用targets指定30尺内可见且能听见施法者的生物。",
    "时间停止":"时间停止由引擎掷1d4+1，使用turn轮转额外回合，影响其他生物即恢复时间。",
    "医疗术":"医疗术用target指定一名生物。",
    "群体医疗术":"群体医疗术用allocations:{目标ID:治疗量}分配至多700点，范围60尺。",
    "再生术":"再生术用target指定触及的生物，恢复生命并登记每回合治疗。",
    "律令医疗":"律令医疗用target指定触及的生物；若其倒地且自愿用反应起身，传stand:true。",
    "律令死亡":"律令死亡用target指定可见生物，由引擎按当前HP判定。",
    "律令震慑":"律令震慑用target指定可见生物，由引擎按当前HP判定。",
    "重伤术":"重伤术用target指定可见生物，失败时记录持续一小时的生命上限减损。",
}


def object_transformation(spell,op):
    return spell=="完全变形术" and op.get("mode") in {"creature_to_object","object_to_creature"}


def resolve(state,op,out,key,spell,rank,dc):
    if object_transformation(spell,op):return

    if spell in {"形体变化","完全变形术"}:
        return transform(state,key,op,spell,dc,out)
    if spell in spell_areas.AREAS:return spell_areas.cast(state,op,out,key,spell,rank,dc)
    if spell in AURAS:
        caster=checks.actor(state,key)
        members=op.get("targets") or [key]
        if spell=="圣洁灵光":
            for uid in members:
                checks.require(attacks.distance(state,key,uid)<=30,"圣洁灵光目标须在30尺内")
        caster["effects"].append({"source":spell,"name":spell,"caster_id":key,"until":caster["concentration_until"],"concentration":True,"aura_radius":AURAS[spell],"dc":dc,"rank":rank,"members":members})
        return
    if spell in CONTROL:
        return control(state,op,out,key,spell,rank,dc)
    if spell=="圣言术":
        from engine import rules_silence, rules_effects
        for target in dict.fromkeys(op.get("targets") or [op.get("target")]):
            card=checks.actor(state,target)
            checks.require(attacks.distance(state,key,target)<=30 and rules_conditions.sees_unit(state,key,target,attacks.distance(state,key,target)),"圣言术目标须在30尺内可见")
            if "耳聋" in rules_conditions.all_names(card) or not rules_silence.sound_reaches(state,key,target):continue
            if checks.d20(state,out,spell+"魅力豁免",checks.save_bonus(state,target,"cha"),dc,actor_key=target,save_ability="cha")[0]:continue
            if card["hp"]<=20:
                card.update(hp=0,status="dead",died_at=state["minutes"])
                rules_effects.stop_concentration(state,target,out)
            else:
                count=3 if card["hp"]<=30 else 2 if card["hp"]<=40 else 1 if card["hp"]<=50 else 0
                for name in ("耳聋","目盲","震慑")[:count]:
                    rules_conditions.apply_condition(state,target,name,{"minutes":(1,10,60)[count-1],"source":spell,"origin":key},out)
            kind=rules_spell_hits.current_creature_type(card)
            if kind in {"天界生物","天界","元素","元素生物","精类","妖精","邪魔"} and card.get("native_plane") and card["native_plane"]!=card.get("plane","物质位面"):
                card.update(plane=card["native_plane"],status="escaped",planar_return_after=state["minutes"]+1440)
                state["combat"].get("positions",{}).pop(target,None)
        return
    if spell=="时间停止":
        battle=state["combat"]
        checks.require(battle.get("active"),"时间停止须先建立先攻顺位")
        turns=checks.dice(4)+1
        battle["stopped_time"]={"actor":key,"remaining":turns,"origin":battle["positions"].get(key,0)}
        out.append(f"时间停止，施法者取得{turns}个额外回合。")
        return
    if spell=="群体医疗术":
        amounts=op.get("allocations")
        checks.require(isinstance(amounts,dict) and amounts,"cast.allocations须分配各目标治疗量")
        checks.require(all(type(v) is int and v>0 for v in amounts.values()) and sum(amounts.values())<=700,"cast.allocations合计不能超过700")
        for target,amount in amounts.items():
            checks.require(attacks.distance(state,key,target)<=60,"群体医疗术目标超出60尺")
            restore(state,target,spell,amount,out)
        return
    target=checks.string(op.get("target"),"cast.target");card=checks.actor(state,target)
    if spell=="真知术":
        card["effects"][:]=[fx for fx in card["effects"] if fx.get("source")!=spell]
        card["effects"].append({"source":spell,"name":spell,"caster_id":key,"truesight":120,"until":state["minutes"]+60})
        out.append(card["name"]+"获得120尺真实视觉，持续一小时。")
        return
    if spell in {"预警术","心灵屏障"}:
        from engine import rules_effects
        if spell=="预警术":
            for uid in rules_effects.all_units(state):
                rules_effects.remove(state,uid,lambda fx:fx.get("source")==spell and fx.get("caster_id")==key)
        card["effects"].append({"source":spell,"name":spell,"caster_id":key,"until":state["minutes"]+(480 if spell=="预警术" else 1440)})
        out.append(card["name"]+"受到"+spell+"保护。")
        return
    if spell=="弱智术":
        damage.harm(state,target,attacks.damage_roll(state,"4d6",out,spell),out,key,damage_type="心灵",spell=True)
        if not checks.d20(state,out,"弱智术智力豁免",checks.save_bonus(state,target,"int"),dc,actor_key=target,save_ability="int")[0]:
            if not any(e.get("source")==spell for e in card["effects"]):
                card["effects"].append({"source":spell,"name":spell,"restore_abilities":{a:card["abilities"][a] for a in ("int","cha")},"save_dc":dc,"repeat_at":state["minutes"]+43200})
            card["abilities"].update(int=1,cha=1)
        return
    if spell=="石化术":
        if not checks.d20(state,out,"石化术体质豁免",checks.save_bonus(state,target,"con"),dc,actor_key=target,save_ability="con")[0]:
            before=len(card["effects"])
            rules_conditions.apply_condition(state,target,"束缚",{"source":spell,"origin":key,"minutes":1},out)
            if len(card["effects"])>before:card["effects"][-1].update(petrify_dc=dc,successes=0,failures=0,concentration=True)
        return
    if spell in WORDS:
        threshold,result=WORDS[spell]
        if card["hp"]>threshold:
            out.append(f"{card['name']}生命值高于{threshold}，{spell}未生效。")
        elif result=="死亡":
            card.update(hp=0,status="dead",died_at=state["minutes"])
            from engine import rules_effects
            rules_effects.stop_concentration(state,target,out)
            out.append(f"{card['name']}因{spell}死亡。")
        else:
            rules_conditions.apply_condition(state,target,result,{"source":spell,"origin":key},out)
            # A repeatable save uses the existing end-turn effect queue.
            for row in list(card.get("condition_sources",[])):
                if row["name"]==result and row.get("source")==spell and row.get("caster_id")==key:
                    card["condition_sources"].remove(row)
                    card["effects"].append({**row,"monster_repeat_save":["con",dc]})
        return
    if spell=="重伤术":
        passed=checks.d20(state,out,card["name"]+"重伤术体质豁免",checks.save_bonus(state,target,"con"),dc,actor_key=target,save_ability="con",context={"spell_caster":key})[0]
        amount=attacks.damage_roll(state,"14d6",out,spell)
        dealt=damage.harm(state,target,amount//2 if passed else amount,out,key,damage_type="黯蚀",spell=True,hp_floor=1)
        if not passed and dealt:
            loss=min(dealt,card["max_hp"]-1)
            card["max_hp"]-=loss
            card["effects"].append({"name":spell,"source":spell,"max_hp_reduction":loss,"until":state["minutes"]+60})
        return
    if spell=="再生术":
        damage.heal(card,attacks.damage_roll(state,"4d8+15",out,spell),out)
        card["effects"]=[e for e in card["effects"] if e.get("source")!=spell]
        card["effects"].append({"source":spell,"name":spell,"turn_healing":1,"until":state["minutes"]+60})
        return
    restore(state,target,spell,card["max_hp"] if spell=="律令医疗" else 70+10*(rank-6),out)
    if spell=="律令医疗" and op.get("stand") and "倒地" in rules_conditions.all_names(card):
        initiative.spend(state,target,"reaction")
        rules_conditions.clear(state,target,"倒地",{},out)


def restore(state,target,spell,amount,out):
    card=checks.actor(state,target)
    if rules_spell_hits.current_creature_type(card) in {"不死生物","不死","亡灵","构装","构装体","构装生物"}:
        out.append(f"{spell}对{card['name']}无效。")
        return
    damage.heal(card,amount,out)
    if spell=="医疗术":
        from engine import rules_effects
        rules_effects.remove(state,target,lambda e:e.get("source")=="弱智术")
    names=("魅惑","恐慌","麻痹","震慑") if spell=="律令医疗" else ("目盲","耳聋")
    for name in names:rules_conditions.clear(state,target,name,{},out)
    if spell!="律令医疗":
        while groups:=rules_restoration._sources(card,"disease"):
            rules_restoration._clear_source(state,target,groups[0])

def control(state,op,out,key,spell,rank,dc):
    from engine import rules_divination, rules_exploration_magic, rules_effects, rules_feat_support
    stat,condition,duration=CONTROL[spell]
    targets=op.get("targets") or [op.get("target")]
    if spell=="怪影杀手":
        point=rules_exploration_magic.location_point(op.get("point"))
        here=rules_divination.where(state,key)
        checks.require(here is not None and rules_exploration_magic.separation(here,point)<=120,"幻象中心超出120尺")
        targets=[k for k in rules_effects.all_units(state) if (p:=rules_divination.where(state,k)) is not None and rules_exploration_magic.separation(point,p)<=30]
    elif spell=="群体暗示术":
        checks.require(isinstance(targets,list) and 1<=len(targets)<=12 and len(set(targets))==len(targets),"targets须列一至十二名不同生物")
        checks.string(op.get("suggestion"),"suggestion")
        duration={6:1440,7:14400,8:43200,9:527040}[rank]
    else:checks.require(len(targets)==1,"需要指定一名目标")
    if spell=="摄心目光":
        checks.actor(state,key)["eyebite_dc"]=dc
        condition={"sleep":"昏迷","panic":"恐慌","sicken":"恶心"}.get(op.get("mode"))
        checks.require(condition,"mode须为sleep、panic或sicken")
    for t in targets:
        card=checks.actor(state,t)
        if spell in {"支配怪物","群体暗示术","奥图迷舞"} and rules_spell_hits.immunity(card,"魅惑"):continue
        if spell=="群体暗示术" and "耳聋" in rules_conditions.all_names(card):continue
        if spell=="摄心目光":
            checks.require(t not in checks.actor(state,key).get("eyebite_saves",[]),"该生物已通过本次摄心目光豁免")
            checks.require(attacks.distance(state,key,t)<=60 and rules_conditions.sees_unit(state,key,t,attacks.distance(state,key,t)),"摄心目光须指定60尺内可见生物")
        advantage=int(spell=="支配怪物" and state["combat"].get("active") and rules_feat_support.friendly(state,t)!=rules_feat_support.friendly(state,key))
        if stat and checks.d20(state,out,card["name"]+"对抗"+spell,checks.save_bonus(state,t,stat),dc,advantage,actor_key=t,save_ability=stat,context={"spell_caster":key})[0]:
            if spell=="摄心目光":checks.actor(state,key).setdefault("eyebite_saves",[]).append(t)
            continue
        if spell=="支配怪物":duration={8:60,9:480}[rank]
        fx={"name":condition,"source":spell,"caster_id":key,"save_dc":dc,"until":state["minutes"]+duration,"concentration":spell!="群体暗示术"}
        if spell=="怪影杀手":fx.update(repeat_dc=dc,repeat_ability="wis",failed_save_damage=["4d10","心灵"])
        if spell=="摄心目光" and condition=="恶心":fx.update(repeat_dc=dc,repeat_ability="wis")
        if spell=="群体暗示术":fx["suggestion"]=op["suggestion"]
        if spell=="奥图迷舞":fx["speed_zero"]=True
        card["effects"].append(fx)
        out.append(card["name"]+"受到"+spell+"影响。")

def auras(state,name,target):
    from engine import rules_effects, rules_divination, rules_exploration_magic
    for key,card in rules_effects.all_units(state).items():
        for fx in card.get("effects",[]):
            if fx.get("name")!=name or "aura_radius" not in fx:continue
            there=rules_divination.where(state,target)
            if there is None:continue
            here=rules_divination.where(state,key)
            if here is not None and rules_exploration_magic.separation(here,there)<=fx["aura_radius"]:
                yield key,fx

def transform(state,key,op,spell,dc,out):
    from copy import deepcopy
    from fractions import Fraction
    from engine import rules_forms, rules_feat_support
    caster=checks.actor(state,key)
    target=op.get("target",key)
    card=checks.actor(state,target)
    profile=deepcopy(rules_forms.profile(checks.string(op.get("form"),"cast.form"),any_creature=True))
    cap=card.get("level") or card.get("cr") or rules_forms.block(card["species"])[3]
    checks.require(Fraction(profile["cr"])<=Fraction(str(cap)),"新形态挑战等级过高")
    if spell=="形体变化":
        checks.require(target==key and profile["type"] not in {"构装体","构装生物","不死生物","亡灵"},"形体变化须选择本人及合法形态")
        seen=set(card.get("observed_beasts",[]))|set(card.get("observed_forms",[]))|{u.get("species") for u in state["enemies"].values()}
        checks.require(profile["name"] in seen,"角色须见过这种生物")
    elif not op.get("willing",rules_feat_support.friendly(state,target)):
        if checks.d20(state,out,"抵抗完全变形术",checks.save_bonus(state,target,"wis"),dc,actor_key=target,save_ability="wis")[0]:return
    hit_points=profile["hp"]
    if spell=="形体变化" and rules_forms.shapechanged(card):
        hit_points=min(hit_points,card["hp"])
        rules_forms.lose_layer(state,target,out)
    values=rules_forms.overlay(card,profile,hit_points)
    if spell=="形体变化":
        for attr in ("wis","int","cha"):
            profile["abilities"][attr]=values["abilities"][attr]=card["abilities"][attr]
        for field in ("class","level","class_levels","subclass","subclasses","subclass_features","choices","feats","features","resources","spellbooks","spells","prepared","slots","slot_max","pact","gift_spells"):
            values.pop(field,None)
    rules_forms.enter(state,target,profile,values,source=spell,caster=key,until=caster["concentration_until"],concentration=True)
    out.append(card["name"]+"变为"+profile["name"]+"。")
