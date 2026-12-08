from engine import encounter_difficulty
from contextvars import ContextVar
from engine import rules_beasts as beasts
from engine import rules_build as build
from engine import rules_conditions as conditions
import copy
from engine import rules_effects as effects
from engine import rules_familiar as familiars
from engine import rules_forms as forms
from engine import rules_hex as hexes
from engine import rules_mobility as mobility
from engine import rules_parry as parry
from engine import rules_rage as rage
from engine import rules_restoration as restoration
from engine import rules_silence as silence
from engine import rules_sleep as sleep_magic
from engine import rules_charm as social_magic
from engine import rules_spell_hits as spell_hits
from engine import rules_tactical_cantrips as tactical_cantrips
from engine import checks
from engine import initiative
from engine import rules_xp


def award_xp(state, enemy, out, killer):
    if enemy.get("awarded") or enemy.get("allied_mount"): return
    enemy["awarded"]=True
    active=state["combat"].get("active") and enemy["id"] in state["combat"]["actors"]
    participants=state["combat"]["actors"] if active else [killer]
    recipients=[role for role in participants if role in state["party"]]
    if not recipients: return
    amount=enemy["xp"]/len(recipients)
    prior={role:state["party"][role].get("xp",0) for role in recipients}
    for role in recipients:
        card=state["party"][role]
        card["xp"]+=amount
        if card["xp"]==int(card["xp"]): card["xp"]=int(card["xp"])
    out.append(f"击杀{enemy['name']}，参战者各得 {amount:g} EXP。")
    rules_xp.threshold_notice(state, recipients, out, prior)


def mitigated_damage(state,unit,amount,out,killer,damage_type,nonmagical_weapon=False,spell=False,bypass_resistance=False,trap=False,weapon_name="",weapon_attack=False):
    if damage_type=="毒素" and spell_hits.purity_of_body(unit,damage_type):
        out.append(f"{unit['name']}因百病不侵免疫毒素伤害（玩家手册第79页）。")
        return 0
    if damage_type=="雷鸣" and state.get("silence_areas"):
        key=next((k for k,v in effects.all_units(state).items() if v is unit),None)
        if key and "沉默术·雷鸣免疫" in silence.projected(state,key,unit):
            out.append(f"{unit['name']}完全在沉默术内，免疫此次雷鸣伤害。")
            return 0
    if nonmagical_weapon and damage_type in {"钝击","穿刺","挥砍"} and "重甲大师" in unit.get("feats",[]) and build.armor_category(unit.get("armor",""))=="重甲":
        remaining=max(0,amount-3)
        out.append(f"重甲大师抵减 {amount-remaining} 点非魔法武器伤害：{amount} 点{damage_type}减至 {remaining} 点。")
        amount=remaining
    resisted=set(unit.get("resistances",[]))|restoration.resistances(unit)|{d for spec in book_actions.active_worn(unit) for d in spec.get("resists",[])}
    if damage_type and damage_type!="力场" and any(f.get("source")=="空灵体" for f in unit.get("effects",[])):
        resisted.add(damage_type)
    spell_resistant=spell and dmg_options.has(unit,"法术抗性")
    from engine.rules_spells import active_affinity
    if affinity:=active_affinity(unit,state["minutes"]):resisted.add(affinity["element"])
    if tactical_cantrips.ward_resistance(unit,damage_type,weapon_attack):
        resisted.add(damage_type)
        out.append("剑刃防护适用于这次武器攻击。")
    damage_names={"冷冻","寒冷"} if damage_type in {"冷冻","寒冷"} else {"黯蚀","死灵"} if damage_type in {"黯蚀","死灵"} else {damage_type} if damage_type else set()
    vulnerable=bool(damage_names.intersection(unit.get("vulnerabilities",[])))
    immune=bool(damage_names.intersection(unit.get("damage_immunities",[])))
    if unit.get("species") and damage_type:
        for mode,types,needs_nonmagic,exception in forms.damage_traits(unit["species"]):
            if damage_names.intersection(types) and (not needs_nonmagic or nonmagical_weapon and not (exception and exception in weapon_name)):
                if mode=="immune":immune=True
                elif mode=="vulnerable":vulnerable=True
                else:resisted.add(damage_type)
    if nonmagical_weapon and dmg_options.has(unit,"超然抗性"):resisted.update(("穿刺","挥砍","钝击"))
    adept=bool(spell and killer and damage_names.intersection(checks.actor(state,killer).get("adept_elements",[])))
    if rage.benefits(unit):
        resisted.update(["穿刺","挥砍","钝击"])
    if immune or any(spell_hits.immunity(unit,dtype) for dtype in damage_names) or damage_type=="毒素" and "石化" in effects.effect_names(unit):
        if amount:out.append(f"{unit['name']}免疫{damage_type}伤害，{amount} 点降至 0 点。")
        amount=0
    elif not (adept or bypass_resistance) and (spell_resistant or "石化" in effects.effect_names(unit) or damage_names.intersection(resisted) or trap and "地城探索者" in unit.get("feats",[])):
        source="法术抗性" if spell_resistant else damage_type+"抗性"
        out.append(f"{unit['name']}的{source}将伤害减半：{amount} 点降至 {amount//2} 点。")
        amount//=2
    if vulnerable and amount:
        out.append(f"{unit['name']}对{damage_type}易伤，伤害加倍：{amount} 点增至 {amount*2} 点。")
        amount*=2
    return amount


_weapon_hit=ContextVar("weapon_hit",default=None)


def optional_reaction(state,key,name,prompt):
    unit=checks.actor(state,key)
    if not parry.can_prompt() or unit["status"]!="alive":return False
    if effects.effect_names(unit)&(effects.INCAPACITATED|{"加速倦怠","驱散","电爪"}):return False
    budget=initiative.turn_budget(state,key)
    if budget is not None and (not budget.get("reaction") or key in state["combat"].get("surprised",[])):return False
    if not parry.optional(key,name,prompt):return False
    initiative.spend(state,key,"reaction")
    return True


def land(state,target,amount,out,*,trap=False):
    if harm(state,target,amount,out,damage_type="钝击",trap=trap):
        conditions.apply_condition(state,target,"倒地",{},out)


def fall(state,target,feet,out,*,trap=False,reason="坠落",authorized=False):
    count=min(checks.integer(feet,0,1000000,"坠落高度")//10,20)
    if not count:return
    raw=attacks.damage_roll(state,f"{count}d6",out,reason)
    level=checks.actor(state,target).get("class_levels",{}).get("武僧",0)
    if level>=4:
        if trap:
            try:initiative.spend(copy.deepcopy(state),target,"reaction")
            except ValueError:authorized=False
            else:
                if not authorized:
                    state["trail_fall_choice"]={"actor":target,"damage":raw,"reduction":5*level}
                    return
                initiative.spend(state,target,"reaction")
        else:
            authorized=optional_reaction(state,target,"轻身坠",f"坠落伤害 {raw} 点，用轻身坠减免至多 {5*level} 点？")
        if authorized:
            prevented=min(raw,5*level)
            raw-=prevented
            out.append(f"轻身坠减免 {prevented} 点坠落伤害。")
    land(state,target,raw,out,trap=trap)


def turn_undead(state,key,out):
    from fractions import Fraction
    cleric=checks.actor(state,key)
    level=cleric.get("class_levels",{}).get("牧师",0)
    pool=cleric.get("resources",{}).get("引导神力",{})
    checks.require(level>=2 and pool.get("remaining",0)>0,"需要牧师的引导神力次数")
    initiative.spend(state,key,"action")
    pool["remaining"]-=1
    dc=8+checks.proficiency(cleric)+checks.mod(cleric,"wis")
    limit=next((cr for threshold,cr in ((17,4),(14,3),(11,2),(8,1),(5,.5)) if level>=threshold),-1)
    positions=state["combat"].get("positions",{}) if state["combat"].get("active") else state.get("scene_positions",{}).get(state.get("scene_location",""),{} if state.get("scene_location") else state["combat"].get("positions",{}))
    for target in positions:
        victim=checks.actor(state,target)
        if target==key or victim["status"]!="alive" or attacks.distance(state,key,target)>30:continue
        if spell_hits.current_creature_type(victim) not in ("亡灵","不死生物","undead"):continue
        if ("耳聋" in conditions.all_names(victim) or not silence.sound_reaches(state,key,target)) and not conditions.sees_unit(state,target,key,attacks.distance(state,key,target)):continue
        if checks.d20(state,out,victim["name"]+"对抗驱散",checks.save_bonus(state,target,"wis"),dc,actor_key=target,save_ability="wis")[0]:continue
        block=forms.block(victim.get("species",""))
        cr=victim.get("cr",block[3] if block else None)
        if cr is not None and Fraction(str(cr))<=limit:
            victim.update(hp=0,status="dead",died_at=state["minutes"])
            effects.stop_concentration(state,target,out)
            conditions.drop_held(state,target,out)
            initiative.end_attunement_on_death(victim)
            if target in state["enemies"]:award_xp(state,victim,out,key)
            out.append(victim["name"]+"被摧毁。")
        else:
            victim.setdefault("effects",[]).append({"name":"驱散","source":"驱散不死生物","caster_id":key,"until":state["minutes"]+1})
            out.append(victim["name"]+"被驱散，持续一分钟或直到受到伤害。")


def harm(state,target,amount,out,killer=None,critical=False,nonlethal=False,damage_type="",*,nonmagical_weapon=False,spell=False,bypass_resistance=False,trap=False,weapon_name="",attack_hit=False,melee_hit=False,delivery=None,weapon_attack=False,attack_roll_start=None,disintegrate=False,hp_floor=0,unmitigated=False):
    unit=checks.actor(state,target)
    if unit["status"]=="dead": return 0
    if attack_hit and damage_type:amount+=maneuvers.feint_damage(state,killer,target,critical,out)
    extra=hexes.rider(state,killer,target,out,critical) if attack_hit else 0
    poison=0
    if attack_hit and weapon_name=="蜘蛛法杖" and weapon_name in checks.actor(state,killer).get("attuned",[]):
        poison=attacks.damage_roll(state,"1d6",out,"蜘蛛法杖·毒素",critical)
    if extra and damage_type in {"黯蚀","死灵"} and not bypass_resistance:
        same_mitigation=True
        if not spell and dmg_options.has(unit,"法术抗性"):
            # Compare an even amount before deciding whether to round the hit together.
            primary=mitigated_damage(state,unit,2,[],killer,damage_type,nonmagical_weapon,trap=trap,weapon_name=weapon_name,weapon_attack=weapon_attack)
            rider=mitigated_damage(state,unit,2,[],killer,"黯蚀",spell=True)
            same_mitigation=primary==rider
        if same_mitigation:
            amount+=extra;extra=0
    levels=unit.get("class_levels",{})
    if attack_hit and amount and weapon_attack and not melee_hit and levels.get("武僧",0)>=3 and optional_reaction(state,target,"拨挡飞弹",f"远程武器命中，伤害 {amount} 点。使用拨挡飞弹？"):
        reduction=checks.dice(10)+checks.mod(unit,"dex")+levels["武僧"]
        amount=max(0,amount-reduction)
        out.append(f"拨挡飞弹减免至多 {reduction} 点。")
    if melee_hit and target in state["combat"].get("parry_reserves",{}):
        primary=mitigated_damage(state,unit,amount,[],killer,damage_type,nonmagical_weapon,spell,bypass_resistance,trap,weapon_name,weapon_attack)
        rider=mitigated_damage(state,unit,extra,[],killer,"黯蚀",spell=True) if extra else 0
        venom=mitigated_damage(state,unit,poison,[],killer,"毒素") if poison else 0
        blocked=parry.reduction(state,delivery or killer,target,amount+extra+poison,primary+rider+venom,out,attack_roll_start)
        first=min(amount,blocked) if primary else 0
        second=min(extra,blocked-first) if rider else 0
        amount-=first;extra-=second;poison=max(0,poison-(blocked-first-second))
    packet=_weapon_hit.get()
    if packet and packet.get("double") and packet["actors"]==(killer,target):
        amount*=2
        extra*=2
        poison*=2
    if not unmitigated:amount=mitigated_damage(state,unit,amount,out,killer,damage_type,nonmagical_weapon,spell,bypass_resistance,trap,weapon_name,weapon_attack)
    if extra:amount+=mitigated_damage(state,unit,extra,out,killer,"黯蚀",spell=True)
    if poison:amount+=mitigated_damage(state,unit,poison,out,killer,"毒素")
    if attack_hit and amount and killer and levels.get("游荡者",0)>=5 and conditions.sees_unit(state,target,delivery or killer,attacks.distance(state,target,delivery or killer)) and optional_reaction(state,target,"直觉闪避",f"这次攻击将造成 {amount} 点伤害。使用直觉闪避？"):
        packet=_weapon_hit.get()
        if packet is not None:packet["dodged"]=True
        else:amount//=2
        out.append("直觉闪避使本次命中的伤害减半。")
    packet=_weapon_hit.get()
    if packet and packet.get("dodged") and (killer,target)==packet["actors"]:
        accumulated=amount+packet["remainder"]
        amount,packet["remainder"]=divmod(accumulated,2)
    if amount and "驱散" in effects.effect_names(unit):effects.remove(state,target,lambda fx:fx["name"]=="驱散")
    if amount>0 and state.get("combat_difficulty")=="story" and encounter_difficulty.enemy_hit(state,killer,target):
        amount=max(1,amount*3//5)
    was=unit["hp"]
    if hp_floor:
        amount=min(amount,max(0,was-hp_floor)+unit.get("temp_hp",0))
    suffered=amount
    suppression=unit.get("regeneration",{}).get("suppressed_by",[])
    if suffered and (damage_type in suppression or weapon_name in suppression):
        unit["regeneration_suppressed"]=True
    stomach=effects.all_units(state).get(killer,{}).get("stomach",{}) if killer else {}
    if suffered and stomach.get("owner")==target and stomach.get("threshold"):
        tally=unit.setdefault("stomach_damage",{"amount":0,"threshold":stomach["threshold"],"dc":stomach["dc"]})
        tally["amount"]+=suffered
    if suffered and unit.get("effects"):
        for fx in list(unit["effects"]):
            name=fx.get("source")
            if name=="摄心目光" and fx["name"]=="昏迷" or name=="群体暗示术" and killer==fx.get("caster_id"):
                effects.remove(state,target,lambda e:e is fx)
            elif name=="支配怪物":
                if checks.d20(state,out,"受伤后抵抗支配",checks.save_bonus(state,target,"wis"),fx["save_dc"],actor_key=target,save_ability="wis",context={"spell_caster":fx.get("caster_id")})[0]:
                    effects.remove(state,target,lambda e:e is fx)
    if suffered>0:rage.note(state,target,"damaged")
    if suffered and killer:social_magic.harmed(state,killer,[target],out,damage=True)
    if suffered>0:familiars.awaken(state,target,out)
    if suffered>0:sleep_magic.remove(state,target,out)
    hostile=target in state["enemies"] and not unit.get("allied_mount") and unit.get("controller") not in state["party"]
    absorbed=min(amount,unit.get("temp_hp",0))
    if absorbed:
        unit["temp_hp"]-=absorbed;amount-=absorbed
        source=unit.get("temp_hp_source")
        origin=f"（{source}）" if source else ""
        remaining="" if hostile else f"，由 {unit['temp_hp']+absorbed} 点降至 {unit['temp_hp']} 点"
        out.append(f"{unit['name']}的临时 HP{origin}吸收 {absorbed} 点伤害{remaining}。")
    if unit.get("form_state") and amount>=was:
        amount=forms.spill(state,target,amount,out)
        was=unit["hp"]
    unit["hp"]=max(0,was-amount)
    if was and not unit["hp"] and "不死坚韧" in unit.get("stat_traits",{}) and not critical and damage_type!="光耀":
        if checks.d20(state,out,"不死坚韧",checks.save_bonus(state,target,"con"),5+suffered,actor_key=target,save_ability="con")[0]:unit["hp"]=1
    rage.resist_zero(state,target,was,amount,out)
    endurance=unit.get("resources",{}).get("坚韧不屈",{})
    if was and not unit["hp"] and amount-was<unit["max_hp"] and endurance.get("remaining",0):
        if target in state["party"] and parry.can_prompt() and parry.decide(
            {"type":"endurance","actor":target,"previous_hp":was,"damage":amount}
        ):
            endurance["remaining"]-=1
            unit["hp"]=1
            out.append("坚韧不屈使生命值保持在1点。")
    hp_result=f"剩余 HP {unit['hp']}"
    if absorbed:
        hp_result=f"生命值保持在 {was} 点" if was==unit["hp"] else f"生命值由 {was} 点变为 {unit['hp']} 点"
    if hostile:
        hp_result="倒地" if not unit["hp"] else "重伤" if unit["hp"]*2<=unit["max_hp"] else "轻伤" if unit["hp"]<unit["max_hp"] else "未受伤"
    out.append(f"{unit['name']} 受到 {suffered} 点伤害，{hp_result}。")
    if suffered and unit.get("concentration"):
        from books.catalog import spell_details
        slayer=killer and "巫师杀手" in checks.actor(state,killer).get("feats",[])
        focused=dmg_options.has(unit,"咒法专注") and "咒法" in spell_details().get(unit["concentration"],{}).get("school","")
        if unit["hp"] and focused:
            out.append(f"{unit['name']}凭咒法专注继续维持{unit['concentration']}。")
        elif not unit["hp"] or not checks.d20(state,out,"维持专注",checks.save_bonus(state,target,"con"),max(10,suffered//2),int("战地施法者" in unit.get("feats",[])),actor_key=target,save_ability="con",disadvantage=bool(slayer))[0]:
            effects.stop_concentration(state,target,out)
    if unit["hp"] or suffered<=0: return suffered
    if familiars.vanish(state,target,out):return suffered
    if was:hexes.reached_zero(state,target)
    if disintegrate and was:
        unit["status"]="dead"
    elif nonlethal and was:
        stabilization.mark_stable(state,unit)
    elif (target in state["enemies"] or beasts.owner_of(state,target)) and was and not unit.get("uses_death_saves"):
        unit["status"]="dead"
    elif amount-was>=unit["max_hp"]:
        unit["status"]="dead"
        out.append(f"{unit['name']}伤势过重，立即死亡。" if hostile else f"降至 0 HP 后余下 {amount-was} 点伤害，达到生命值上限 {unit['max_hp']}，触发立即死亡。")
    elif was==0:
        if unit["status"]=="stable": unit["death_fail"]=unit["death_success"]=0
        failures=2 if critical else 1
        unit["death_fail"]+=failures
        cause="重击" if critical else "伤害"
        out.append(f"在 0 HP 时受到{cause}，死亡豁免增加 {failures} 次失败，累计失败 {unit['death_fail']} 次。")
        unit["status"]="dead" if unit["death_fail"]>=3 else "dying"
    else:
        unit["status"]="dying"; unit["death_fail"]=unit["death_success"]=0
    if rage.active(unit):rage.finish(state,target,out,"陷入昏迷或死亡")
    if unit["status"]!="stable":unit.pop("wakes_at",None)
    if unit["status"]=="dying":unit.setdefault("death_due",round(state["minutes"]+.1,2))
    else:unit.pop("death_due",None)
    if unit["status"]=="dead":
        unit["died_at"]=state["minutes"]
        credited=beasts.owner_of(state,killer) or familiars.own(state,killer) or killer
        if target in state["enemies"] and credited in state["party"]:award_xp(state,unit,out,credited)
    if was and disintegrate:
        from engine import rules_spells
        rules_spells.disintegrate_gear(state,target,out)
    elif was:conditions.drop_held(state,target,out)
    if unit["status"]=="dead":initiative.end_attunement_on_death(unit)
    out.append(f"{unit['name']}：{ {'dead':'死亡','dying':'濒死','stable':'昏迷但伤势稳定'}[unit['status']]}。")
    return suffered


def heal(unit,amount,out):
    checks.require(unit["status"]!="dead","死者需要复活")
    if "冻寒之触" in effects.effect_names(unit):
        out.append(f"{unit['name']}受冻寒之触影响，无法恢复生命值。");return
    previous=unit["hp"]
    was_dying=unit["status"]=="dying"
    was_stable=unit["status"]=="stable"
    unit["hp"]=min(unit["max_hp"],previous+amount)
    if unit["hp"]>0:
        unit.update(status="alive",death_success=0,death_fail=0)
        unit.pop("wakes_at",None)
        unit.pop("death_due",None)
    gained=unit["hp"]-previous
    receipt=f"{unit['name']}实际恢复 {gained} 点生命值，当前 HP {unit['hp']}/{unit['max_hp']}。"
    if unit.get("species") and not any(unit.get(k) for k in ("owner","controller","allied_mount")):
        out.append(f"{unit['name']}的伤势得到治疗。" if gained else f"{unit['name']}的伤势没有变化。")
        return
    if amount>gained:receipt+=f"超过上限的 {amount-gained} 点治疗未计入。"
    if previous==0 and gained>0:
        if was_dying:receipt+=" 已脱离濒死，死亡豁免的成功与失败次数均已清零。"
        elif was_stable:receipt+=" 已从伤势稳定的 0 HP 状态恢复。"
    out.append(receipt)


def survivor_start(card,out):
    if not (0<card["hp"] and 2*card["hp"]<card["max_hp"] and card["status"]=="alive"):return
    if not mobility.champion(card):return
    fighter=card.get("class_levels",{}).get("战士",card.get("level",0) if card.get("class")=="战士" else 0)
    if fighter<18:return
    amount=max(0,5+checks.mod(card,"con"))
    out.append(f"{card['name']}的生还者在回合开始时触发（5 + 体质调整值，合计 {amount}）。")
    heal(card,amount,out)


def bind_rule_extensions(
    *, attacks_provider, book_actions_provider, dmg_options_provider, maneuvers_provider,
    stabilization_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, book_actions, dmg_options, maneuvers, stabilization
    attacks = attacks_provider
    book_actions = book_actions_provider
    dmg_options = dmg_options_provider
    maneuvers = maneuvers_provider
    stabilization = stabilization_provider
