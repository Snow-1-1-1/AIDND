from engine import scene_coordinates as geo
from engine import campaign_hooks as adventure_hooks
from books.catalog import ABILITIES
from books.catalog import SKILL
from books.catalog import SKILL_ALIAS
import re
from engine import rules_ranger
import secrets


def initial():
    return {"combat_difficulty":"raw", "party": {}, "enemies": {}, "combat": {}, "fallen": [], "rolls": [], "minutes": 0}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, low, high, label):
    require(type(value) is int and low <= value <= high, f"{label}须为 {low} 至 {high} 的整数")
    return value


def string(value, label, length=100):
    require(isinstance(value, str) and 0 < len(value.strip()) <= length, f"{label}为空或过长")
    return value.strip()


def names(value, label):
    require(isinstance(value, list) and all(isinstance(v,str) and v for v in value), f"{label}须为名称数组")
    require(len(value)==len(set(value)), f"{label}有重复选择")
    return value


from contextvars import ContextVar

maximized_spell_damage=ContextVar("maximized_spell_damage",default=False)


def mod(card, ability):
    return (card["abilities"][ability]-10)//2


def proficiency(card):
    if profile:=forms.active(card):return profile["pb"]
    return 2+(card.get("level",1)-1)//4


class ActionUnavailable(ValueError):
    def __init__(self, message, actor, *, final=False):
        super().__init__(message)
        self.actor=actor
        self.final=final


def _entity_matches(unit, cleaned):
    name=str(unit.get("name") or "").strip()
    aliases=[str(a).strip() for a in (unit.get("aliases") or ()) if isinstance(a,str) and a.strip()]
    if cleaned==name or cleaned in aliases:
        return "exact"
    if len(cleaned)>=2:
        if (name and (cleaned in name or name in cleaned)) or any(cleaned in a or a in cleaned for a in aliases):
            return "partial"
    return None


def _resolve_entity_slot(state, key):
    cleaned=key.strip()
    if not cleaned:
        return key
    groups=(state["party"],state["enemies"],beasts.units(state),familiars.units(state))
    all_items=[(slot,unit) for group in groups for slot,unit in group.items()]
    combat=state.get("combat") or {}
    combat_actors=set(combat.get("actors") or ()) if combat.get("active") else set()
    loc=state.get("scene_location","")
    scopes=[]
    if combat_actors:
        scopes.append([(s,u) for s,u in all_items if s in combat_actors and u.get("status")=="alive"])
        scopes.append([(s,u) for s,u in all_items if s in combat_actors])
    if loc:
        scopes.append([(s,u) for s,u in all_items if u.get("status")=="alive" and (s in state["party"] or u.get("location")==loc)])
    scopes.append([(s,u) for s,u in all_items if u.get("status")=="alive"])
    scopes.append(all_items)
    for scope in scopes:
        if not scope:
            continue
        exact=[s for s,u in scope if _entity_matches(u,cleaned)=="exact"]
        if len(exact)==1:
            return exact[0]
        if len(exact)>1:
            return key
        partial=[s for s,u in scope if _entity_matches(u,cleaned)=="partial"]
        if len(partial)==1:
            return partial[0]
        if len(partial)>1:
            return key
    return key


def slot_key(state, key):
    if not isinstance(key,str):
        return key
    groups=(state["party"],state["enemies"],beasts.units(state),familiars.units(state))
    if any(key in group for group in groups):
        return key
    by_id=next((slot for group in groups for slot,unit in group.items() if unit.get("id")==key),None)
    if by_id is not None:
        return by_id
    return _resolve_entity_slot(state,key)


def normalize_op(state, op):
    result=dict(op)
    for field in ("actor","target","defender","attacker","toward","away_from"):
        if field in result:
            result[field]=slot_key(state,result[field])
    for field in ("actors","targets","willing_targets","surprised"):
        if isinstance(result.get(field),list):
            result[field]=[slot_key(state,key) for key in result[field]]
    for field in ("positions","allocations"):
        if isinstance(result.get(field),dict):
            result[field]={slot_key(state,key):value for key,value in result[field].items()}
    if isinstance(result.get("opponent"),dict):
        result["opponent"]=normalize_op(state,result["opponent"])
    return result


def actor(state, key):
    key=slot_key(state,key)
    unit = state["party"].get(key) or state["enemies"].get(key) or beasts.units(state).get(key) or familiars.units(state).get(key)
    require(unit is not None, f"角色编号不存在：{key}")
    return unit


def dice(sides):
    return parry.entropy(sides,lambda:bardic.entropy(sides,secrets.randbelow))


def aura_bonus(state,key):
    if key not in state["party"] and key not in beasts.units(state) and key not in familiars.units(state) and not state["enemies"].get(key,{}).get("allied_mount"):return 0
    best=0
    for owner,pal in state["party"].items():
        level=pal.get("class_levels",{}).get("圣武士",0)
        if level<6 or pal.get("status")!="alive" or conditions.all_names(pal)&conditions.INCAPACITATED:continue
        if key!=owner:
            a,b=divination.where(state,key),divination.where(state,owner)
            if a is None or b is None or exploration_magic.separation(a,b)>(30 if level>=18 else 10):continue
        best=max(best,1,mod(pal,"cha"))
    return best


def save_bonus(state,key,ability):
    return _base_save_bonus(state,key,ability)+aura_bonus(state,key)


def _base_save_bonus(state,key,ability):
    card=actor(state,key)
    bonus=mod(card,ability)+proficiency(card)*(ability in card.get("saves",[]))
    # d20 applies the ranger companion and Wild Shape adjustments once.
    if beasts.owner_of(state,key) or forms.wild(card):return bonus
    if form:=forms.active(card):return form["save_bonus"].get(ability,bonus)
    if key in state["enemies"] and (block:=forms.block(card.get("species",""))):
        return forms.printed_bonuses(block[-1])[1].get(ability,bonus)
    return bonus


def roll_expr(expr, critical=False):
    expr=str(expr).replace(" ","").lower()
    if expr.isdecimal():
        return integer(int(expr),0,1000,"常数"), []
    match=re.fullmatch(r"(\d{1,2})d(\d+)([+-]\d+)?",expr)
    require(match, "骰式示例 2d6+3")
    count,sides,bonus=int(match[1]),int(match[2]),int(match[3] or 0)
    require(1<=count<=40 and sides in {2,3,4,6,8,10,12,20,100} and abs(bonus)<=100, "骰式超出范围")
    faces=[dice(sides) for _ in range(count*(2 if critical else 1))]
    return max(0,sum(faces)+bonus),faces


def record(state, out, text, faces, hidden=False, **details):
    state["rolls"].append({"text":text,"faces":faces,"hidden":bool(hidden),**details})
    if not hidden: out.append(text)


def d20(state, out, reason, bonus, dc, advantage=0, hidden=False, attack=False, critical_at=20, *, actor_key=None, target_key=None, save_ability=None, one_shot=False, ability=None, disadvantage=False,context=None,superiority=None,proficient_check=None,strength_melee=False):
    if owner:=(context or {}).get("flash_of_genius"):
        require(not attack and actor_key and (ability or save_ability),"灵光一闪仅限属性检定或豁免")
        helper=actor(state,owner)
        pool=helper.get("resources",{}).get("灵光一闪",{})
        require(pool.get("remaining",0)>0,"灵光一闪次数用尽")
        origin,destination=divination.where(state,owner),divination.where(state,actor_key)
        require(origin is not None and destination is not None and geo.distance(origin,destination)<=30 and
                conditions.sees_unit(state,owner,actor_key,geo.distance(origin,destination)),"灵光一闪需要30尺内可见的目标")
        conditions.initiative.spend(state,owner,"reaction")
        pool["remaining"]-=1
        bonus+=mod(helper,"int")
        out.append(f"{helper['name']}使用灵光一闪，检定加值{mod(helper,'int'):+d}。")
    reckless=[]
    if attack:
        barbarian_attacks.first_attack(state,actor_key,context,out)
        reckless=barbarian_attacks.advantages(state,actor_key,target_key,strength_melee)
        rage.attack_attempt(state,actor_key,target_key)
    if attack and state.get("hiding") and hiding.guessed_wrong(state,actor_key,target_key,context):
        effects.break_invisibility(state,actor_key)
        hiding.reveal(state,actor_key)
        record(state,out,"这次攻击没有命中。",[],hidden,success=False)
        return False,0
    if save_ability and beasts.owner_of(state,actor_key):
        pet=actor(state,actor_key)
        if save_ability in pet["save_bonus"]:
            bonus+=pet["save_bonus"][save_ability]-mod(pet,save_ability)-proficiency(pet)
    if save_ability and actor_key and forms.wild(unit:=actor(state,actor_key)):
        prof=forms.active(unit)["save_bonus"]
        if save_ability in prof:
            bonus+=prof[save_ability]-mod(unit,save_ability)-proficiency(unit)*int(save_ability in unit["saves"])
    advantage=integer(advantage,-1,1,"优势标志")
    if attack and target_key and (step:=state.get("combat",{}).get("footwork")) and step["actor"]==target_key:
        dc+=step["ac"]
    save_cover=(context or {}).get("save_cover_bonus",0) if save_ability=="dex" else 0
    if actor_key and target_key:
        if attack:context=adventure_hooks.for_campaign(state).attack_context(state,actor_key,target_key,context)
        if save_ability=="dex":
            save_cover=max(save_cover,{"half":2,"three_quarters":5}.get(adventure_hooks.for_campaign(state).terrain_cover(state,target_key,actor_key),0))
    if attack and actor_key and target_key and blade_wall.blade_wall_cover(state,actor_key,target_key):
        old=(context or {}).get("cover","none")
        if isinstance(old,dict):old=old.get(target_key,"none")
        if old in ("none","无","half","半身"):
            context={**(context or {}),"cover":"three_quarters"}
    from engine import rules_scene_objects as scene_objects
    if attack and actor_key and target_key:
        obj_cover=scene_objects.cover_between(state,actor_key,target_key)
        if obj_cover!="none":
            old=(context or {}).get("cover","none")
            if isinstance(old,dict):old=old.get(target_key,"none")
            best=scene_objects.max_cover(old,obj_cover)
            if best!=old or not (context and "cover" in context):
                context={**(context or {}),"cover":best}
    if save_ability=="dex" and actor_key:
        origin=target_key or (context or {}).get("cover_origin")
        if origin and blade_wall.blade_wall_cover(state,origin,actor_key):save_cover=max(save_cover,5)
        if origin:
            save_cover=max(save_cover,{"half":2,"three_quarters":5}.get(scene_objects.cover_between(state,origin,actor_key),0))
        cover=(context or {}).get("cover","none")
        if isinstance(cover,dict):cover=cover.get(actor_key,"none")
        bonus+=max(save_cover,{"half":2,"半身":2,"three_quarters":5,"四分之三":5}.get(cover,0))
    if attack and actor_key and target_key and context and "cover" in context:
        dc+=feat_rules.cover_bonus(state,actor_key,target_key,context)
    automatic=""
    if actor_key:
        disadvantage=disadvantage or any(f.get("legendary_disadvantage") for f in actor(state,actor_key).get("effects",[]))
        if save_ability in {"str","dex"} and effects.effect_names(actor(state,actor_key))&{"麻痹","震慑","石化","昏迷"}:
            automatic="当前状态使力量和敏捷豁免自动失败"
        elif not attack and not save_ability:automatic=conditions.check_context(state,actor_key,target_key,context or {})
    if automatic:
        if save_ability and statblocks.resistance(state["enemies"].get(actor_key,{}),state["minutes"]):
            record(state,out,reason+"：当前状态使豁免自动失败（原始未过，因传奇抗性改为成功）。",[],hidden,success=True,dc=dc,legendary_resistance=True)
            return True,0
        record(state,out,f"{reason}：{automatic}。",[],hidden,success=False,dc=dc,automatic=True)
        return False,0
    assistance=cooperation.consume(state,actor_key,target_key,attack,save_ability,ability,context)
    if attack and actor_key and target_key:
        disadvantage=disadvantage or conditions.ward_against(state,target_key,actor_key)
    environment=state.get("scene_lighting",{}).get(state.get("scene_location",""),state.get("environment",{}))
    info=context or {}
    if actor_key and actor(state,actor_key).get("race")=="卓尔" and (
            attack or not save_ability and info.get("skill")=="察觉" and info.get("sense") in ("sight","视觉")):
        disadvantage=disadvantage or any(value is True for value in
            (environment.get("direct_sunlight"),info.get("direct_sunlight"),actor(state,actor_key).get("direct_sunlight"),
             target_key and actor(state,target_key).get("direct_sunlight")))
    if save_ability and actor_key and book_actions.save_advantage(actor(state,actor_key),save_ability,context):
        disadvantage=disadvantage or advantage<0
        advantage=1
    advantage,extra=effects.roll_adjustments(state,actor_key,target_key,attack,save_ability,advantage,one_shot,ability,disadvantage,context,helped=bool(assistance),reckless=bool(reckless))
    receipt={"assisted_by":assistance} if assistance else {}
    if reckless:
        receipt["reckless_source"]=barbarian_attacks.R_REF
        reason+="（"+"、".join(reckless)+"）"
    if barbarian_instinct.danger(state,actor_key,save_ability,context):
        reason+="（险境感知）"
        receipt["instinct_ref"]=barbarian_instinct.DANGER
    if assistance:reason+="（"+"、".join(v["name"] for v in assistance)+"协助）"
    if context and context.get("passive"):
        require(actor_key and not attack and not save_ability and dc is not None,"被动检定须为有难度的属性检定")
        feats=actor(state,actor_key).get("feats",[])
        skill=SKILL_ALIAS.get(context.get("skill"),context.get("skill"))
        if "观察力" in feats and (ability,skill) in {("wis","察觉"),("int","调查")}:extra.append(("观察力",5))
        if context.get("fast_pace") and skill=="察觉" and "地城探索者" not in feats:extra.append(("快速步调",-5))
        total=10+bonus+5*advantage+sum(v for _,v in extra)
        total,source=primal.resolve_total(state,actor_key,ability,attack,save_ability,total,reason,hidden,receipt)
        record(state,out,f"{reason}：被动值 {total}{source}，目标 {dc}，{'成功' if total>=dc else '失败'}。",[],hidden,total=total,dc=dc,extra=extra,success=total>=dc,advantage=advantage,**receipt)
        return total>=dc,0
    faces=[dice(20) for _ in range(1+int(bool(advantage)))]
    face=min(faces) if advantage<0 else max(faces)
    roller=state.get("party",{}).get(actor_key,{})
    if "半身人" in roller.get("race","") and 1 in faces:
        index=faces.index(1)
        faces[index]=dice(20)
        reason+=f"（半身人幸运：1 重掷为 {faces[index]}）"
        receipt["halfling_luck"]={"original":1,"index":index,"replacement":faces[index]}
        face=min(faces) if advantage<0 else max(faces)
    lucky_users=[]
    for owner in dict.fromkeys([actor_key,target_key] if attack else [actor_key]):
        pool=state.get("party",{}).get(owner,{}).get("resources",{}).get("幸运点",{})
        if pool.get("remaining") and not hidden and parry.can_prompt():
            if parry.optional(owner,"幸运点",f"{reason}，d20 {faces}。花1点幸运点加掷一颗？"):
                pool["remaining"]-=1
                lucky_users.append(owner)
    if len(lucky_users)==1:
        owner=lucky_users[0]
        additional=dice(20)
        if parry.optional(owner,"选择骰面",f"原骰 {faces}，额外骰 {additional}。采用额外骰？"):
            face=additional
        elif len(set(faces))>1:
            alternate=next(n for n in faces if n!=face)
            if parry.optional(owner,"选择原骰",f"按优劣势原取 {face}，改选另一枚 {alternate}？"):
                face=alternate
        faces=[*faces,additional]
        reason+=f"（幸运点：采用 {face}）"
    elif lucky_users:
        reason+="（双方幸运点相互抵消）"
    if (face<10 and ability and not attack and not save_ability and roller.get("class_levels",{}).get("游荡者",0)>=11
            and (context or {}).get("use_reliable_talent") is not False):
        if proficient_check is None:
            from engine.knowledge_domain import check_bonus
            skill=(context or {}).get("skill")
            proficient_check=check_bonus(roller,ability,SKILL_ALIAS.get(skill,skill),(context or {}).get("tool"),False)>=proficiency(roller)
        if proficient_check:
            receipt["reliable_talent"]={"source":"phb:r96-1326","rolled":face,"used":10}
            reason+="（可靠才能：骰面 "+str(face)+" 视为 10）"
            face=10
    if not any(name in spell_d4.SINGLE for name,_ in extra):
        extra.extend(spell_d4.after_die(state,actor_key,attack,save_ability,context,faces,face))
    if superiority:extra.extend(precision.adjustment(state,actor_key,superiority,faces,face))
    extra.extend(bardic.extra(state,actor_key,attack,save_ability,ability,target_key,faces,face))
    total=face+bonus+sum(v for _,v in extra)
    added="".join("（克敌机先提供优势）" if n==tactical_cantrips.STRIKE else f" {v:+}（{n}）" for n,v in extra)
    total,source=primal.resolve_total(state,actor_key,ability,attack,save_ability,total,reason,hidden,receipt)
    added+=source
    if dc is None:
        require(not attack and not save_ability,"对抗双方分别作属性检定。")
        record(state,out,f"{reason}：d20 {faces} {bonus:+}{added} = {total}",faces,hidden,
               total=total,modifier=bonus,extra=extra,advantage=advantage,**receipt)
        return None,face
    if attack and target_key and (face>=critical_at or face!=1 and total>=dc):
        dc+=feat_rules.defend(state,target_key,total,dc,face>=critical_at,context,out)
        previous_ac=actor(state,target_key)["ac"]
        if face>=critical_at or total>=dc: effects.try_shield(state,target_key,out)
        dc+=actor(state,target_key)["ac"]-previous_ac
    def save_passes(face,total):
        if save_ability=="death" and face in (1,20):return face==20
        return total>=dc
    success=save_passes(face,total) if not attack else (face>=critical_at or face!=1 and total>=dc)
    rogue=state["party"].get(actor_key,{})
    if not success and not save_ability and (attack or ability) and rogue.get("class_levels",{}).get("游荡者",0)>=20:
        pool=rogue.setdefault("resources",{}).setdefault("幸运一击",{"max":1,"remaining":1,"rest":"short"})
        if pool["remaining"] and parry.can_prompt() and parry.optional(actor_key,"幸运一击","花费幸运一击将未命中改为命中，或将失败检定的骰面视为20？"):
            pool["remaining"]-=1
            if attack:success=True
            else:
                total+=20-face
                face=20
                success=total>=dc
            reason+="（幸运一击）"
    if save_ability and not success and statblocks.resistance(state["enemies"].get(actor_key,{}),state["minutes"]):
        success=True
        receipt["legendary_resistance"]=True

    saver=state["party"].get(actor_key) if save_ability and not success else None
    if saver and build.diamond_soul(saver) and saver.get("resources",{}).get("气",{}).get("remaining",0)>0 and parry.can_prompt():
        if parry.decide({"type":"diamond","actor":actor_key,"reason":reason,"total":total,"dc":dc},
                        public_faces=None if hidden else faces):
            saver["resources"]["气"]["remaining"]-=1
            receipt["diamond_soul"]={"source":"phb:r79-578","original_faces":faces,"original_total":total}
            faces=[dice(20) for _ in range(1+int(bool(advantage)))]
            face=min(faces) if advantage<0 else max(faces)
            total=face+bonus+sum(v for _,v in extra)
            success=save_passes(face,total)
            reason+="（金刚魂消耗 1 点气重掷）"
        elif not hidden:
            receipt["previewed_save"]=True
    fighter_pool=(saver or {}).get("resources",{}).get("不屈",{})
    if not success and fighter_pool.get("remaining",0)>0 and parry.can_prompt():
        question={"type":"fighter_save","actor":actor_key,"reason":reason,"faces":faces,"total":total,"dc":dc,"hidden":hidden}
        if parry.decide(question):
            receipt.pop("previewed_save",None)
            fighter_pool["remaining"]-=1
            receipt["fighter_save"]={"source":"phb:r72-1203","original_faces":faces,"original_total":total}
            faces=[dice(20) for _ in faces]
            face=min(faces) if advantage<0 else max(faces)
            total=face+bonus+sum(v for _,v in extra)
            success=save_passes(face,total)
            reason+="（不屈重掷）"
        elif not hidden:
            receipt["previewed_save"]=True
    if attack and state.get("combat",{}).get("active"):
        state["combat"].pop("melee_miss",None)
        if not success and context and context.get("ranged_attack") is False:state["combat"]["melee_miss"]=[actor_key,target_key]
    text=f"{reason}：d20 {faces} {bonus:+}{added} = {total}，目标 {dc}，{'成功' if success else '失败'}"
    if attack:
        text=f"{reason}：d20 {faces} {bonus:+}{added} = {total}，{'命中目标' if success else '未命中目标'}"
    if receipt.get("legendary_resistance"):text+="（原始未过，因传奇抗性改为成功）"
    if attack and critical_at<20 and face>=critical_at:
        text+=f"（勇士武器重击，骰面 {critical_at}–20）"
    record(state,out,text,faces,hidden,total=total,modifier=bonus,extra=extra,dc=dc,success=success,advantage=advantage,**receipt)
    if attack and target_key and "曳光弹" in effects.effect_names(actor(state,target_key)):effects.remove(state,target_key,lambda fx:fx["name"]=="曳光弹")
    if attack and actor_key and "恶言相加" in effects.effect_names(actor(state,actor_key)):effects.remove(state,actor_key,lambda fx:fx["name"]=="恶言相加")
    if attack and actor_key:
        effects.break_invisibility(state,actor_key)
        if state.get("hiding"):hiding.reveal(state,actor_key)
    return success,face


def dragon_interaction_bonus(card,state,target,ability,bonus):
    if ability!="cha" or "龙族血脉" not in (card.get("subclass"), *card.get("subclasses",{}).values()):
        return bonus
    creature=state["enemies"].get(target) or state["party"].get(target) or {}
    species=creature.get("species")
    if species and bonus==proficiency(card) and rules_ranger.subject(species)[0]=="龙类":
        return 2*bonus
    return bonus


_OBSTACLE_GENERIC = frozenset({"检定","属性","技能","尝试","行动","考验","判定","结果","失败","成功"})


def _obstacle_tokens(text):
    clean = re.sub(r"[^\u3400-\u9fff]+", "", str(text or ""))
    return {clean[i:i+2] for i in range(len(clean)-1) if clean[i:i+2] not in _OBSTACLE_GENERIC}


def _track_obstacle_attempt(updated, op, ability, skill, dc, reason, succeeded):
    if updated.get("combat",{}).get("active") or op.get("save") or op.get("hidden") or dc is None:
        return
    if op.get("actor","hero") not in updated.get("party",{}):
        return
    location = str(updated.get("scene_location") or "").strip()
    now = int(updated.get("minutes") or 0)
    skill_key = skill or ability
    label = str(reason or skill_key)[:80]
    tokens = _obstacle_tokens(label)
    existing = updated.get("obstacle_attempts")
    if not isinstance(existing, list):
        if succeeded:
            return
        existing = []
        updated["obstacle_attempts"] = existing
    # Prune entries older than 24 hours.
    kept = [e for e in existing if isinstance(e, dict) and now - int(e.get("at", 0)) <= 1440]
    match_idx = None
    for idx in range(len(kept) - 1, -1, -1):
        entry = kept[idx]
        if entry.get("location") != location:
            continue
        age = now - int(entry.get("at", 0))
        if age > 60:
            continue
        same_skill = entry.get("ability") == ability and entry.get("skill") == skill_key
        prev_tokens = set().union(*(_obstacle_tokens(r) for r in entry.get("reasons", []))) if tokens else set()
        shared_subject = bool(tokens and prev_tokens and tokens.intersection(prev_tokens))
        same_physical_dc = (age <= 30 and entry.get("dc") == dc
                            and ability in {"str", "dex"} and entry.get("ability") in {"str", "dex"})
        if same_skill or shared_subject or same_physical_dc:
            match_idx = idx
            break
    if succeeded:
        if match_idx is not None:
            kept.pop(match_idx)
        updated["obstacle_attempts"] = kept[-12:]
        return
    if match_idx is not None:
        entry = dict(kept[match_idx])
        entry["fails"] = int(entry.get("fails", 0)) + 1
        entry["at"] = now
        entry["dc"] = dc
        entry["ability"] = ability
        entry["skill"] = skill_key
        reasons = list(entry.get("reasons", []))
        if label and (not reasons or reasons[-1] != label):
            reasons.append(label)
        entry["reasons"] = reasons[-4:]
        kept[match_idx] = entry
    else:
        kept.append({"location": location, "ability": ability, "skill": skill_key,
                     "dc": dc, "fails": 1, "reasons": [label] if label else [], "at": now})
    updated["obstacle_attempts"] = kept[-12:]


def resolve_check(updated,op,out,ranger_context=None,*,opposed=False):
    from engine import knowledge_domain
    card=actor(updated,op.get("actor","hero"))
    if op.get("druidic_mark") is True:
        require(not opposed and not op.get("save") and not op.get("tool"),"发现德鲁伊语暗记使用察觉检定。")
        if "德鲁伊语" in card.get("languages",[]):
            if not op.get("hidden"):out.append(f"{card['name']}懂得德鲁伊语，自动注意到暗记。")
            return True
        op={**op,"ability":"wis","skill":"察觉","dc":15,"reason":"发现德鲁伊语暗记"}
    ability=op.get("ability","wis"); skill=SKILL_ALIAS.get(op.get("skill"),op.get("skill"))
    require(ability in ABILITIES and (not skill or skill in SKILL),"属性或技能无效")
    tool=knowledge_domain.check_tool(updated,card,op,ranger_context)
    training,training_source=knowledge_domain.check_training(card,ability,skill,tool,op.get("save"))
    if not op.get("save"):
        training=dragon_interaction_bonus(card,updated,op.get("target"),ability,training)
    bonus=mod(card,ability)+training
    if (op.get("actor","hero") in updated["enemies"] and card.get("species") and not forms.active(card)
            and not beasts.owner_of(updated,op.get("actor")) and not familiars.own(updated,op.get("actor"))):
        block=forms.block(card["species"])
        if block:
            skills,saves=forms.printed_bonuses(block[-1])
            if op.get("save"):bonus=saves.get(ability,bonus)
            elif skill in skills:bonus=skills[skill]+mod(card,ability)-mod(card,SKILL[skill])
    if (beasts.owner_of(updated,op.get("actor")) or familiars.own(updated,op.get("actor"))) and not op.get("save") and skill in card["skill_bonus"]:
        bonus=card["skill_bonus"][skill]+mod(card,ability)-mod(card,SKILL[skill])
    if profile:=forms.active(card):
        if op.get("save") and not forms.wild(card):bonus=profile["save_bonus"].get(ability,bonus)
        elif not op.get("save") and skill in profile["skill_bonus"]:bonus=profile["skill_bonus"][skill]+mod(card,ability)-mod(card,SKILL[skill])
    enemy,related=rules_ranger.check(card,updated,op,ranger_context,skill,ability)
    borrowed=knowledge_domain.current(card)
    trained_terrain=related and skill and (skill in card.get("skills",[]) or (borrowed or {}).get("subject")==skill)
    if trained_terrain:
        bonus=max(bonus,mod(card,ability)+2*proficiency(card))
    if op.get("save"):bonus+=aura_bonus(updated,op.get("actor","hero"))
    base=op.get("advantage",0)
    from engine import rules_stonecunning
    stone=rules_stonecunning.applies(card,op)
    if stone:bonus=max(bonus,mod(card,ability)+2*proficiency(card))
    lore=gnomes.lore(card,ability,skill,op,ranger_context)
    if lore:bonus=max(bonus,mod(card,ability)+2*proficiency(card))
    if base==1 and not enemy and (op.get("ranger_enemy") or
            "宿敌" in (op.get("reason") or "")+" "+(ranger_context or {}).get("request","")):base=0
    start=len(updated["rolls"])
    reason=string(op.get("reason") or skill or tool or "属性检定","检定")
    if training_source=="专精（双倍熟练加值）" and bonus==mod(card,ability)+2*proficiency(card):
        reason+=f"（专精：双倍熟练加值 +{2*proficiency(card)}）"
    if stone:reason+="（石中精妙）"
    if lore:reason+="（工匠学识）"
    uses_knowledge=bool(borrowed and borrowed["subject"] in (skill,tool) and not op.get("save"))
    if uses_knowledge:
        reason+="（岁月知识·"+borrowed["subject"]+"）"
    dc=None if opposed else integer(op.get("dc"),1,40,"DC")
    last,_=d20(updated,out,card["name"]+" "+reason,bonus,dc,1 if enemy else base,op.get("hidden",False),actor_key=op.get("actor","hero"),target_key=op.get("target"),save_ability=ability if op.get("save") else None,one_shot=op.get("use_effect",False),ability=ability,disadvantage=enemy and base<0,context=op,proficient_check=bonus-mod(card,ability)>=proficiency(card))
    if updated["rolls"][start:]:
        updated["rolls"][-1].update(check_actor=op.get("actor","hero"),check_reason=op.get("reason") or skill or "属性检定")
        if op.get("druidic_mark") is True:updated["rolls"][-1]["druidic_mark"]=True
        if stone:
            row=updated["rolls"][-1];row["stonecunning"]=True
            from engine import stonework as stonework_scene
            stonework_scene.neutral_roll(row,out,card["name"],op.get("reason"))
        if uses_knowledge:
            updated["rolls"][-1]["knowledge_proficiency"]=borrowed["kind"]
            if tool in knowledge_domain.VEHICLE_REFS:updated["rolls"][-1]["vehicle_source"]=knowledge_domain.VEHICLE_REFS[tool]
        if enemy:updated["rolls"][-1]["ranger_enemy_source"]=rules_ranger.ENEMY
        if trained_terrain:updated["rolls"][-1]["ranger_terrain_source"]=rules_ranger.EXPLORER
    if not opposed and dc is not None and isinstance(last, bool):
        _track_obstacle_attempt(updated, op, ability, skill, dc, op.get("reason") or skill or tool or "属性检定", last)
    return updated["rolls"][-1] if opposed else last


def bind_rule_extensions(
    *, barbarian_attacks_provider, barbarian_instinct_provider, bardic_provider, beasts_provider,
    blade_wall_provider, book_actions_provider, build_provider, conditions_provider,
    cooperation_provider, divination_provider, effects_provider, exploration_magic_provider,
    familiars_provider, feat_rules_provider, forms_provider, gnomes_provider, hiding_provider,
    parry_provider, precision_provider, primal_provider, rage_provider, spell_d4_provider,
    statblocks_provider, tactical_cantrips_provider,
):
    """Install domain providers during engine initialization."""
    global barbarian_attacks, barbarian_instinct, bardic, beasts, blade_wall, book_actions, build
    global conditions, cooperation, divination, effects, exploration_magic, familiars, feat_rules
    global forms, gnomes, hiding, parry, precision, primal, rage, spell_d4, statblocks
    global tactical_cantrips
    barbarian_attacks = barbarian_attacks_provider
    barbarian_instinct = barbarian_instinct_provider
    bardic = bardic_provider
    beasts = beasts_provider
    blade_wall = blade_wall_provider
    book_actions = book_actions_provider
    build = build_provider
    conditions = conditions_provider
    cooperation = cooperation_provider
    divination = divination_provider
    effects = effects_provider
    exploration_magic = exploration_magic_provider
    familiars = familiars_provider
    feat_rules = feat_rules_provider
    forms = forms_provider
    gnomes = gnomes_provider
    hiding = hiding_provider
    parry = parry_provider
    precision = precision_provider
    primal = primal_provider
    rage = rage_provider
    spell_d4 = spell_d4_provider
    statblocks = statblocks_provider
    tactical_cantrips = tactical_cantrips_provider
