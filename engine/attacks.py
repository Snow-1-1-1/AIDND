from engine import scene_coordinates as geo
from engine import encounter_difficulty
from engine import campaign_hooks as adventure_hooks
from engine import rules_barbarian_attack as barbarian_attacks
from engine import rules_beasts as beasts
from engine import rules_build as build
from engine import rules_conditions as conditions
from engine import rules_divination as divination
from engine import rules_effects as effects
from engine import rules_exploration_magic as exploration_magic
from engine import rules_familiar as familiars
from engine import rules_feats as feat_rules
from engine import rules_feat_support as feat_support
from engine import rules_forms as forms
from engine import rules_hex as hexes
from engine import rules_hiding as hiding
from books.adventure_registry import is_lost
from engine import rules_parry as parry
from engine import rules_precision as precision
from engine import rules_rage as rage
import re
from engine import rules_shillelagh as shillelagh
from engine import rules_charm as social_magic
from engine import rules_spell_hits as spell_hits
from engine import rules_tactics as tactics
from books.catalog import tables
from engine import rules_vigor as vigor
from engine import rules_weapon_bond as weapon_bond
from engine import characters
from engine import checks
from engine import damage as damage_rules
from engine import initiative


def weapon_proficient(card, weapon, category):
    job=card["class"]
    if weapon in card.get("weapon_training",[]): return True
    if any(j in card.get("class_levels",{}) for j in {"战士","野蛮人","圣武士","游侠"}): return True
    if job in {"战士","野蛮人","圣武士","游侠"}: return True
    if "矮人" in card["race"] and weapon in {"战斧","手斧","轻锤","战锤"}: return True
    if card["race"] in {"木精灵","高等精灵","雅灵"} and weapon in {"长剑","短剑","短弓","长弓"}: return True
    if (card.get("subclasses",{}).get("牧师") in {"死亡领域","风暴领域","战争领域"} or card.get("subclasses",{}).get("吟游诗人")=="勇气学院") and "军用" in category:return True
    if card["race"]=="卓尔" and weapon in {"刺剑","短剑","手弩"}: return True
    if job in {"法师","术士"}: return weapon in {"匕首","飞镖","投石索","长棍","轻弩"}
    if job=="德鲁伊": return weapon in {"短棒","匕首","飞镖","标枪","硬头锤","长棍","弯刀","镰刀","投石索","矛"}
    if card["subclass"] in {"风暴领域","战争领域","勇气学院"}: return True
    if category.startswith("简易"): return True
    return (job in {"吟游诗人","游荡者"} and weapon in {"手弩","长剑","刺剑","短剑"}) or (job=="武僧" and weapon=="短剑")


def distance(state,a,b):
    battle=state["combat"]
    location=state.get("scene_location","")
    if battle.get("active"):
        pos=battle["positions"]
    else:
        local=state.get("scene_positions",{})
        pos=local.get(location,{} if location else battle.get("positions",{}))
    origin=pos.get(a,0 if a=="hero" else None)
    target=pos.get(b,0 if b=="hero" else None)
    return exploration_magic.separation(origin,target) if origin is not None and target is not None else 0


def damage_roll(state,expr,out,reason,critical=False,*,caster=None,element=None,affinity=0,evocation=0,reroll_low=False,weapon_actor=None):
    amount,faces=checks.roll_expr(expr,critical)
    if checks.maximized_spell_damage.get() and faces:
        sides=int(re.match(r"\d+d(\d+)",expr)[1])
        amount+=sides*len(faces)-sum(faces)
        faces=[sides]*len(faces)
        reason+="（超限导能）"
    if reroll_low and any(face<=2 for face in faces):
        match=re.fullmatch(r"\d+d(\d+)([+-]\d+)?",expr)
        old=faces
        faces=old.copy()
        changed=False
        for index,face in enumerate(old):
            if face>2:continue
            if reroll_low=="ask" and not parry.decide({"type":"weapon_die","actor":weapon_actor,"weapon":reason,"faces":old,"index":index}):continue
            faces[index]=checks.dice(int(match[1]))
            changed=True
        amount=max(0,sum(faces)+int(match[2] or 0))
        if changed:reason+=f"（巨武器战斗，原骰 {old}，采用重掷结果）"
    if affinity:
        amount+=affinity
        reason+=f"（元素亲和 {affinity:+}）"
    if evocation:
        amount+=evocation
        reason+=f"（强效塑能 {evocation:+}）"
    if caster and element in checks.actor(state,caster).get("adept_elements",[]) and 1 in faces:
        amount+=faces.count(1);reason+="（元素导师将伤害骰的1视作2）"
    checks.record(state,out,f"{reason}：{expr}{'（重击加倍骰数）' if critical else ''} {faces} = {amount}",faces,total=amount)
    return amount


def spend_attack(state,a,op,*,sacrifice=False):
    me=checks.actor(state,a);budget=initiative.turn_budget(state,a)
    if budget and not budget["action"] and not budget["attacks"] and not sacrifice and budget.get("haste") and op.get("action","action")=="action":
        op={**op,"action":"haste"}
    if budget and budget["attacks"] and op.get("action","action")=="action":
        if not beasts.on_turn(state,a):raise checks.ActionUnavailable("还未轮到该角色",a)
        budget["attacks"]-=1
    else:
        initiative.spend(state,a,op.get("action","action"))
        if budget and op.get("action","action")=="action":budget.pop("loading_action",None)
        levels=me.get("class_levels",{})
        extra_attack=any(levels.get(job,0)>=5 for job in ("战士","圣武士","武僧","野蛮人","游侠"))
        valor=levels.get("吟游诗人",0)>=6 and me.get("subclasses",{}).get("吟游诗人")=="勇气学院"
        if budget and op.get("action","action")=="action" and (extra_attack or valor):
            fighter=me["class_levels"].get("战士",0);budget["attacks"]=1+int(fighter>=11)+int(fighter>=20)
    return op


def stunning_strike(state,key,target,out):
    card=checks.actor(state,key)
    battle=state["combat"]
    event=battle.get("last_weapon_attack",{})
    checks.require(card.get("class_levels",{}).get("武僧",0)>=5,"震慑拳需要5级武僧")
    checks.require(battle.get("active") and event.get("actor")==key and event.get("target")==target
            and event.get("hit") and event.get("melee_weapon") and event.get("round")==battle["round"]
            and event.get("index")==battle["index"] and not event.get("stunning_spent"),
            "震慑拳需要本次尚未用于震慑的近战武器命中")
    enemy=checks.actor(state,target)
    checks.require(enemy["status"] not in {"dead","escaped"},"震慑拳需要仍在场的目标")
    ki=card["resources"].get("气",{})
    checks.require(ki.get("remaining",0)>0,"震慑拳需要1点气")
    ki["remaining"]-=1
    event["stunning_spent"]=True
    out.append(f"{card['name']}发动震慑拳，剩余 {ki['remaining']} 气。")
    dc=8+checks.proficiency(card)+checks.mod(card,"wis")
    passed,_=checks.d20(state,out,enemy["name"]+"对震慑拳的体质豁免",checks.save_bonus(state,target,"con"),dc,
                 actor_key=target,save_ability="con",context={"against_condition":"震慑"})
    if not passed:
        if spell_hits.immunity(enemy,"震慑"):
            out.append(enemy["name"]+"免疫震慑。")
        else:
            spell_hits.add(state,key,target,"震慑",key,"end",out,source="震慑拳")
            effects.stop_concentration(state,target,out)
            conditions.release_grapples(state)


def attack(state,op,out,*,opportunity=False,familiar_strike=False,command_die=None,legendary=False):
    attack_roll_start=len(state["rolls"])
    a=op.get("actor","hero"); b=op.get("target")
    checks.require(not familiars.own(state,a) or familiar_strike,"普通魔宠不能攻击。")
    b=feat_support.redirect(state,a,b,out)
    op={**op,"target":b}
    if command_die:op["_commanded"]=True
    if is_lost(state) and state["combat"].get("kennel"):

        adventure_hooks.for_campaign(state).on_attack(state,a,b)
    me,foe=checks.actor(state,a),checks.actor(state,b)
    if op.get("weapon")=="徒手打击" and not any(row["name"]=="徒手打击" for row in me.get("attacks",[])):
        op={**op,"weapon":"徒手"}
    if is_lost(state) and me.get("adventure_site")=="cragmaw-overpass" and op.get("weapon")=="标枪" and op.get("thrown"):
        checks.require(me.get("inventory",{}).get("标枪",0)>0,"哨兵目前没有已登记可投掷的标枪。")
        me["inventory"]["标枪"]-=1
    if op.get("precision"):precision.available(me)
    checks.require(not feat_support.rider_of(state,a),"受控坐骑只能疾走、撤离或闪避，不能发动攻击")
    checks.require(not effects.effect_names(me)&(effects.INCAPACITATED|{"加速倦怠"}),"当前不能发动攻击")
    checks.require(me["status"]=="alive" and foe["status"] not in {"dead","escaped"},"攻击者或目标无效")
    conditions.check_hostility(state,a,[b])
    if state["combat"].get("social_reprisals",{}).get(a)==b:state["combat"]["social_reprisals"].pop(a)
    if not hiding.guessed_wrong(state,a,b,op):social_magic.harmed(state,a,[b],out)
    adv=checks.integer(op.get("advantage",0),-1,1,"优势")
    budget=initiative.turn_budget(state,a)
    checks.require(not budget or b in state["combat"]["budgets"],"目标未加入本次战斗")
    using=op.get("action","action")
    ready_reaction=using=="reaction" and tactics.is_ready_reaction(state,a)
    checks.require(using!="reaction" or opportunity or familiar_strike or command_die or ready_reaction or op.get("maneuver")==maneuvers.RIPOSTE and maneuvers.riposte_trigger(state,a,b) or feat_rules.counter_attack(state,a,b,op),"反应攻击须有移动、邻近攻击或施法的真实触发")
    bonus_mode=""
    if using=="bonus" and a in state["party"]:
        bonus_mode=feat_rules.bonus_attack(state,a,op.get("weapon") or me["hands"]["main"] or "徒手",op)
    if using=="flurry":
        checks.require(budget and beasts.on_turn(state,a) and me.get("class_levels",{}).get("武僧",0)>=2,
                "疾风连击需要至少2级武僧并在本人回合使用")
        checks.require(op.get("weapon","徒手")=="徒手" and not op.get("thrown"),"疾风连击只能发动徒手打击")
        op={**op,"weapon":"徒手"}
        if not budget.pop("flurry_second",False):
            checks.require(budget.pop("flurry_ready",False),"疾风连击须紧接本回合的攻击动作")
            ki=me.get("resources",{}).get("气",{})
            checks.require(ki.get("remaining",0)>0,"疾风连击需要1点气")
            initiative.spend(state,a,"bonus")
            ki["remaining"]-=1
            budget["attacks"]=0
            budget["flurry_second"]=True
            out.append(f"{me['name']}使用疾风连击，剩余 {ki['remaining']} 气。")
    elif not legendary and not (ready_reaction and tactics.consume_ready_reaction(state,a)):
        op=spend_attack(state,a,op)
    reach=5; long_range=5; dmg_type=""; use_strength=False; magical=False; enchanted_ability=None
    weapon=op.get("weapon")
    can_reroll_low=False
    traits=""
    natural=bool(forms.active(me) and not (forms.wild(me) and weapon and weapon in me.get("hands",{}).values()))
    if a in state["enemies"] or beasts.owner_of(state,a) or familiar_strike or natural:
        actions=[act for act in me.get("attacks",[]) if act["name"] not in me.get("disarmed_weapons",[]) or me.get("inventory",{}).get(act["name"],0)>0]
        selected=statblocks.weapon(me,weapon) if weapon else None
        choice=next((v for v in actions if not weapon or selected==v["name"]),None)
        checks.require(choice is not None,"请查阅怪物动作，特殊动作使用有来源的 ruling")
        bonus,expr=choice["attack_bonus"],choice["damage"]
        weapon=choice["name"];traits=choice.get("text") or me.get("stat_traits",{}).get(weapon) or forms.attack_detail(me.get("species"),weapon)
        printed_type=re.search(statblocks.DAMAGE+r"(?:伤害|damage)",traits or "")
        dmg_type=printed_type[1] if printed_type else next((t for t in ("钝击","挥砍","穿刺","火焰","寒冷","闪电","强酸","雷鸣","力场") if t in traits),characters.weapon_data(weapon).get("type",""))
        magical="魔法武器" in traits or bool(me.get("magic_weapons"))
        tag=re.search(r"射程\s*(\d+)\s*/\s*(\d+)",traits)
        printed=re.search(r"触及\s*(\d+)",traits)
        if printed and (not tag or not op.get("thrown") and distance(state,a,b)<=int(printed[1])):
            reach=long_range=int(printed[1])
        elif tag: reach,long_range=map(int,tag.groups())
        elif ranged_limit:=re.search(r"射程\s*(\d+)(?:英)?尺",traits):reach=long_range=int(ranged_limit[1])
        elif any(s in weapon for s in ("弓","弩","标枪","飞镖")): reach,long_range=(30,120) if "标枪" in weapon else (80,320)
        else: reach=long_range=choice.get("reach",5)
    else:
        weapons=tables()[1]
        held=me.get("hands",{})
        weapon=weapon or held.get("main") or "徒手"
        altered=None
        if weapon=="天生武器":
            altered=next((e for e in me.get("effects",[]) if e.get("source")=="变身术" and e["name"]=="天生武器"),None)
            checks.require(altered is not None,"当前没有变身术赋予的天生武器。")
            weapon="徒手"
        if weapon!="徒手" and weapon not in held.values():
            budget=initiative.turn_budget(state,a)
            checks.require(not budget or not budget.get("drawn"),"本回合已进行过物品交互")
            checks.require(not budget or not held.get("main"),"战斗中请先用 equip 更换持握武器")
            build.equip_hands(me,{"main":weapon})
            held=me["hands"]
            if budget: budget["drawn"]=True
        if weapon=="徒手":
            expr="1d4" if "斗殴高手" in me.get("feats",[]) else "1"; dmg_type="钝击";stat=checks.mod(me,"str");use_strength=True; bonus=stat+checks.proficiency(me)
            magical=me["class_levels"].get("武僧",0)>=6
            if feat_rules.martial_arts(me):
                if op.get("martial_die") is not False:expr=f"1d{feat_rules.martial_die(me)}"
                use_strength=barbarian_attacks.select_ability(me,op,("str","dex"))=="str"
                stat=checks.mod(me,"str" if use_strength else "dex"); bonus=stat+checks.proficiency(me)
            if altered:
                expr="1d6" if expr in {"1","1d4"} else expr
                dmg_type=altered["damage_type"]
                bonus+=1
                stat+=1
                magical=True
        else:
            w=characters.weapon_data(weapon,me);checks.require(w and me["inventory"].get(weapon,0)>0,"没有可用的该武器")
            magical=bool(w["bonus"] or w.get("magical"))
            dmg_type=w.get("type",""); traits=w["traits"]; expr=w["dice"]; ranged="远程" in w["category"]
            martial=feat_rules.martial_arts(me) and feat_rules.monk_weapon(weapon)
            choices=("str","dex") if "灵巧" in traits or martial else ("dex",) if ranged else ("str",)
            attack_stat=barbarian_attacks.select_ability(me,op,choices)
            stat=checks.mod(me,attack_stat)
            use_strength=attack_stat=="str"
            enchanted_ability=shillelagh.for_attack(me,weapon,op,bonus_mode=="双武器战斗")
            if enchanted_ability:
                stat=checks.mod(me,enchanted_ability);use_strength=enchanted_ability=="str";magical=True
            bonus=w["bonus"]+stat+checks.proficiency(me)*int(weapon_proficient(me,w["base"],w["category"]))
            styles=build.fighting_styles(me)
            if bonus_mode=="双武器战斗" and "双武器战斗" not in styles:stat=min(0,stat)
            stat+=w["bonus"]
            if "箭术" in styles and ranged: bonus+=2
            other=held.get("off") if held.get("main")==weapon else held.get("main")
            both_hands="双手" in traits or bool(op.get("two_handed"))
            if both_hands:
                checks.require(not other,"用这把武器双手攻击前需要腾出另一只手。")
                if "双手" not in traits:
                    versatile=re.search(r"两用[（(](\d+d\d+)",traits)
                    checks.require(versatile and not ranged and not op.get("thrown"),"两用武器的双手伤害骰适用于近战攻击。")
                    expr=versatile[1]
            if enchanted_ability:expr="1d8"
            if martial and op.get("martial_die") is not False:
                sides=feat_rules.martial_die(me)
                if op.get("martial_die") is True or (re.fullmatch(r"1d\d+",expr) and sides>int(expr[2:])):
                    expr=f"1d{sides}"
            can_reroll_low=both_hands and not ranged and not op.get("thrown") and "巨武器战斗" in styles and ("双手" in traits or "两用" in traits)
            if "对决" in styles and not ranged and not both_hands and not characters.weapon_data(other): stat+=2
            if "触及" in traits: reach=long_range=10
            if ranged or op.get("thrown"):
                tag=re.search(r"射程\s*(\d+)\s*/\s*(\d+)",traits)
                checks.require(tag,"这把武器没有投掷射程")
                reach,long_range=map(int,tag.groups())
                if "弹药" in traits and "双手" not in traits:
                    checks.require(not all(held.values()),"为单手弹药武器装入弹药需要空闲的另一只手")
                if budget and "装填" in traits:
                    load_key="loading_"+op.get("action","action")
                    expert="强弩专家" in me["feats"] and "弩" in w["base"] and weapon_proficient(me,w["base"],w["category"])
                    checks.require(expert or weapon not in budget.get(load_key,[]),"具有装填属性的武器在同一动作中只能射击一次")
                    budget.setdefault(load_key,[]).append(weapon)
                ammo=({"吹箭筒":"吹矢","投石索":"投石索弹丸"}.get(w["base"]) or ("弩矢" if "弩" in w["base"] else "箭")) if "弹药" in traits else weapon
                checks.require(me["inventory"].get(ammo,0)>0,"所需弹药已用尽")
                if ammo==weapon:
                    hand="off" if held.get("main")!=weapon or (bonus_mode=="双武器战斗" and held.get("off")==weapon) else "main"
                    bond=weapon_bond.grips(state,me).get(hand) if state.get("bond_weapons") else None
                    loc=state.get("scene_location","")
                    row={"item":weapon,"quantity":1,"location":loc,"position":state["combat"].get("positions",{}).get(b),"owner":me["name"]}
                    state.setdefault("ground_items",[]).append(row)
                    exploration_magic.dropped(state,a,weapon,row)
                    if bond:weapon_bond.dropped(state,me,row,[bond])
                    divination.transfer(state,me["id"],loc,weapon)
                    build.equip_hands(me,{hand:""})
                me["inventory"][ammo]-=1
                if "弹药" in traits and state["combat"].get("active") and a in state["party"]:
                    spent=state["combat"].setdefault("spent_ammo",{}).setdefault(me["id"],{})
                    spent[ammo]=spent.get(ammo,0)+1
                    site=state.setdefault("battlefield_ammo",{}).setdefault(state.get("scene_location",""),{})
                    stock=site.setdefault(me["id"],{})
                    stock[ammo]=stock.get(ammo,0)+int(spent[ammo]%2==0)
                source=f"{weapon}射击消耗" if "弹药" in traits else "投掷武器"
                me.setdefault("inventory_history",[]).append({"item":ammo,"quantity":-1,"source":source})
        if bonus_mode=="长柄武器大师":expr="1d4";dmg_type="钝击"
        if bonus_mode=="冲锋手" and abs((budget or {}).get("last_move",0))>=10:stat+=5
        if long_range<=10 and use_strength and rage.benefits(me):
            stat+=rage.damage_bonus(me)
        if re.fullmatch(r"\d+",expr): expr=str(max(0,int(expr)+stat))
        else: expr+=f"{stat:+}"
    reroll_low=op.get("great_weapon_reroll",False)
    checks.require((isinstance(reroll_low,bool) or reroll_low=="ask") and (not reroll_low or can_reroll_low),"巨武器战斗重掷须有该风格，并双手持用双手或两用近战武器。")
    dist=hiding.attack_distance(state,a,b,op)
    bonus_reach=maneuvers.prepare(state,op,long_range<=10,reach,out)
    max_range=long_range+bonus_reach
    if dist>max_range+1e-6:
        dist_txt=geo.format_feet(dist)
        range_txt=geo.format_feet(max_range)
        if budget and budget.get("feet",0)>0:
            rem_txt=geo.format_feet(budget["feet"])
            if dist-max_range<=budget["feet"]+1e-6:
                raise ValueError(f"目标在{dist_txt}尺外，超过{weapon}范围（{range_txt}尺）；{me['name']}本回合仍有{rem_txt}尺移动力。若玩家要求先贴近再攻击，请先提交 move(actor='{a}', toward='{b}', reach={max_range}) 再 attack。")
            raise ValueError(f"目标在{dist_txt}尺外，超过{weapon}范围（{range_txt}尺），即便用尽本回合剩余{rem_txt}尺移动力也够不到；可先 move(toward='{b}') 靠近或改用远程/疾走，或返回空 ops 说明距离不够。")
        raise ValueError(f"目标在{dist_txt}尺外，超过{weapon}范围（{range_txt}尺）")
    if using=="reaction" and not command_die and not ready_reaction:checks.require(long_range<=10,"此反应只可进行近战攻击")
    checks.require(not op.get("nonlethal") or long_range<=10,"只有近战攻击可令目标昏迷")
    fighter=me.get("class_levels",{}).get("战士",0);critical_at=(18 if fighter>=15 else 19) if me.get("subclasses",{}).get("战士")=="勇士" else 20
    from engine import rules_combat
    to_hit,power=rules_combat.adjustments(state,op,weapon,adv);bonus+=to_hit
    before=foe["hp"];critical=False
    start_roll=len(state["rolls"])
    if natural:use_strength=barbarian_attacks.printed_ability(me,expr,traits,long_range==reach)=="str"
    hit,face=checks.d20(state,out,f"{me['name']}以{weapon}攻击{foe['name']}",bonus,foe["ac"],adv,attack=True,critical_at=critical_at,actor_key=a,target_key=b,strength_melee=use_strength and long_range<=10,ability=enchanted_ability or ("str" if use_strength else "dex"),disadvantage=dist>reach+bonus_reach and "神射手" not in me.get("feats",[]),context={**op,"ranged_attack":long_range>10},superiority=op if op.get("precision") else None)
    attack_roll=state["rolls"][-1] if op.get("maneuver")==maneuvers.SWEEP and len(state["rolls"])>start_roll else None
    if me.get("species") and characters.weapon_data(weapon):
        if op.get("thrown") or long_range>10 and "投掷" in characters.weapon_data(weapon)["traits"]:me.pop("last_held_weapon",None)
        else:me["last_held_weapon"]=weapon
    if hit:
        melee=long_range<=10
        if a in state["enemies"] or beasts.owner_of(state,a) or familiar_strike or natural:
            melee=bool(printed and reach==long_range and "近战" in traits) if traits else long_range<=10
        if melee and spell_hits.current_creature_type(me) in {"不死生物","亡灵","邪魔"}:
            from engine.high_magic import auras
            for owner,zone in auras(state,"圣洁灵光",b):
                if b not in zone["members"]:continue
                dc=zone["dc"]
                if not checks.d20(state,out,"圣洁灵光体质豁免",checks.save_bonus(state,a,"con"),dc,actor_key=a,save_ability="con",context={"spell_caster":owner})[0]:
                    conditions.apply_condition(state,a,"目盲",{"source":"圣洁灵光","origin":owner,"minutes":1},out)
                    for fx in me["effects"]:
                        if fx.get("source")=="圣洁灵光" and fx.get("name")=="目盲":fx["until"]=zone["until"];fx["concentration"]=True
        frost=vigor.frost(foe) if melee else 0
        actual_adv=next((row["advantage"] for row in reversed(state["rolls"]) if "advantage" in row),adv)
        critical=face>=critical_at or conditions.critical_near(state,a,b)
        if critical and encounter_difficulty.suppress_critical(state,a,b):critical=False
        if expr=="—":
            foe.setdefault("conditions",[]).append("束缚")
            checks.require(op.get("maneuver")!=maneuvers.SWEEP,"这次攻击没有可传递给横扫目标的伤害类型。")
            maneuvers.on_hit(state,op,critical,out,has_damage=False)
            maneuvers.apply_hit(state,op,attack_roll,face,critical_at,dmg_type,magical,out)
            if hexes.effective(state,b)==a:damage_rules.harm(state,b,0,out,a,critical,attack_hit=True)
        else:
            damage_label=f"天生武器（{dmg_type}）" if op.get("weapon")=="天生武器" and weapon=="徒手" else weapon
            melee_weapon=melee and "法术攻击" not in traits
            amount=barbarian_attacks.weapon_damage(state,me,op,expr,out,damage_label,critical,melee_weapon)
            spec=book_actions.equipment(weapon) if a in state["party"] and weapon not in tables()[1] else {}
            if spec and (not spec["need"] or weapon in me.get("attuned",[])):
                creature=spell_hits.current_creature_type(foe)
                if creature=="亡灵":creature="不死生物"
                if creature==spec["maximum"]:
                    die=re.fullmatch(r"(\d+)d(\d+)([+-]\d+)?",expr)
                    if die:amount=int(die[1])*int(die[2])*(2 if critical else 1)+int(die[3] or 0)
                if spec["extra"] and creature==spec["extra"][0] and (not spec["lit_only"] or me.get("lit_weapon")==weapon):
                    _,dice_expr,kind=spec["extra"]
                    damage_rules.harm(state,b,damage_roll(state,dice_expr,out,weapon,critical),out,a,damage_type=kind)
            if (a in state["enemies"] or natural or familiar_strike or beasts.owner_of(state,a)) and choice.get("extra_weapon_dice"):
                amount+=damage_roll(state,choice["extra_weapon_dice"],out,weapon,critical)
            amount+=maneuvers.on_hit(state,op,critical,out)
            if command_die:amount+=damage_roll(state,f"1d{command_die}",out,"指挥官奇袭卓越骰",critical)
            amount+=power+rules_combat.physical_riders(state,op,weapon,actual_adv,critical,out)
            amount+=dmg_options.hate_bonus(state,a,long_range<=10 and weapon!="徒手")
            is_weapon_attack=not (a in state["enemies"] or natural or beasts.owner_of(state,a) or familiar_strike) or "法术攻击" not in traits
            fatal=False
            if me.get("class_levels",{}).get("游荡者",0)>=17 and me.get("subclasses",{}).get("游荡者",me.get("subclass"))=="刺客" and b in state["combat"].get("surprised",[]):
                dc=8+checks.proficiency(me)+checks.mod(me,"dex")
                fatal=not checks.d20(state,out,foe["name"]+"抵抗死亡袭击",checks.save_bonus(state,b,"con"),dc,actor_key=b,save_ability="con")[0]
            hit_token=damage_rules._weapon_hit.set({"actors":(a,b),"remainder":0,"double":fatal})
            try:
                rider=me.get("stat_traits",{}).get(weapon,"")
                if re.search(r"专注(?:状态)?.{0,5}(?:打破|中断)",rider):effects.stop_concentration(state,b,out)
                primary_dealt=damage_rules.harm(state,b,amount,out,a,critical,op.get("nonlethal",False),damage_type=dmg_type,nonmagical_weapon=not magical and is_weapon_attack,weapon_name=weapon,attack_hit=True,melee_hit=melee,weapon_attack=is_weapon_attack,attack_roll_start=attack_roll_start)
                maneuvers.apply_hit(state,op,attack_roll,face,critical_at,dmg_type,magical,out)
                if a in state["enemies"] and weapon in me.get("stat_traits",{}):
                    monster_rider(state,a,b,me["stat_traits"][weapon],critical,out,primary_dealt)
                elif natural and forms.active(me) or beasts.owner_of(state,a):forms.after_natural_hit(state,a,b,choice,out)
                if familiar_strike:familiars.after_strike(state,a,b,choice,out)
                dmg_options.after_weapon_hit(state,op,long_range<=10,weapon,critical,out)
                rules_combat.radiant_rider(state,op,weapon,out,critical)
            finally:
                damage_rules._weapon_hit.reset(hit_token)
        vigor.retaliate(state,a,b,frost,out)
    feat_rules.after_attack(state,a,b,weapon,op.get("action","action"),long_range<=10,critical,before>0 and foe["hp"]==0,out)
    if budget and me.get("class_levels",{}).get("武僧",0)>=2 and op.get("action","action") in {"action","haste"}:
        budget["flurry_ready"]=True
    if budget:state["combat"]["reaction_event"]={"kind":"attack","actor":a,"target":b,"hit":hit,"melee":long_range<=10}
    state["combat"]["last_weapon_attack"]={"actor":a,"target":b,"hit":hit,"critical":critical,"weapon":weapon,
                                        "melee_weapon":bool(hit and melee and "法术攻击" not in traits),
                                        "round":state["combat"].get("round"),"index":state["combat"].get("index"),"at":state["minutes"]}
    if hit and op.get("stunning_strike") is True and foe["status"] not in {"dead","escaped"}:
        stunning_strike(state,a,b,out)
    if budget and beasts.owner_of(state,a) and beasts.on_turn(state,a):budget["attacked"]=True
    if not hit and long_range<=10:maneuvers.prepared_riposte(state,a,b,out)
    return hit


def monster_rider(state,key,target,text,critical,out,primary_dealt=0):
    victim=checks.actor(state,target)
    if victim["status"]=="dead":return
    if "吞下" in text and "强酸" in text:statblocks.swallow(state,key,target,text,out)
    extra=re.search(r"(?:加上|外加)(?:\d+点?\()?\s*(\d+d\d+)\)?点?(\w{2})(?:伤害|damage)",re.sub(r"\s+","",text))
    dealt=primary_dealt
    if extra:
        dealt=damage_rules.harm(state,target,damage_roll(state,extra[1],out,extra[2],critical),out,key,damage_type=extra[2])
    if dealt and "生命值上限" in text and "长休" in text and re.search(r"等[于同量]|等值",text):
        resist=re.search(r"DC\s*(\d+)的体质豁免[^。]*否则其?生命值上限",text)
        if resist and checks.d20(state,out,victim["name"]+"抵抗生命上限减损",checks.save_bonus(state,target,"con"),int(resist[1]),actor_key=target,save_ability="con")[0]:
            return
        loss=min(victim["max_hp"],dealt)
        victim["max_hp"]-=loss
        victim["hp"]=min(victim["hp"],victim["max_hp"])
        victim["effects"].append({"name":"生命上限减损","max_hp_reduction":loss,"until_long_rest":True})
        if not victim["max_hp"]:victim.update(status="dead",died_at=state["minutes"])
        if "回复等量" in text or "恢复等量" in text:damage_rules.heal(checks.actor(state,key),dealt,out)
    check=re.search(r"DC\s*(\d+)的(力量|敏捷|体质|感知)豁免",text)
    if not check or not any(word in text for word in ("击倒地","击倒在地","麻痹状态","震慑状态","中毒状态","豁免失败则受到")):return
    if "不是精灵" in text and victim.get("race") in {"木精灵","高等精灵","卓尔","精灵"}:return
    if "不是不死生物" in text and spell_hits.current_creature_type(victim) in {"亡灵","不死生物"}:return
    dc=int(check[1]);stat={"体质":"con","力量":"str","敏捷":"dex","感知":"wis"}[check[2]]
    passed=checks.d20(state,out,"抵抗附带效果",checks.save_bonus(state,target,stat),dc,actor_key=target,save_ability=stat)[0]
    damage=re.search(r"豁免失败则受到\d+\((\d+d\d+)\)点(\w{2})伤害",text)
    if damage:
        amount=damage_roll(state,damage[1],out,damage[2])
        damage_rules.harm(state,target,amount if not passed else amount//2 if "伤害减半" in text else 0,out,key,damage_type=damage[2])
    elif not passed and "倒地" in text:conditions.apply_condition(state,target,"倒地",{},out)
    elif not passed and (m:=re.search(r"陷入(\d+)分钟的(麻痹|震慑|中毒)状态",text)):
        before=len(victim["effects"])
        conditions.apply_condition(state,target,m[2],{"minutes":int(m[1]),"origin":key},out)
        if len(victim["effects"])>before and "回合结束时再次" in text:victim["effects"][-1]["monster_repeat_save"]=[stat,dc]


def multiattack_combo(unit,option=1):
    return statblocks.combo(unit,checks.integer(option,1,9,"组合编号"))


def monster_action(state,op,out):
    key=op.get("actor");unit=checks.actor(state,key);name=op.get("name");target=op.get("target")
    checks.require(key in state["enemies"] and state["combat"].get("active"),"需由参战怪物使用数据块动作")
    body=unit.get("stat_traits",{}).get(name,"")
    charged=unit.get("charged_actions",{}).get(name)
    bonus_names={entry.split("(充能",1)[0].strip() for entry in unit.get("bonus_actions",())}
    budget_kind="bonus" if name in bonus_names else "action"
    if charged:body=charged["text"]
    if "传送" in body and "未占据" in body and "豁免" not in body and budget_kind=="bonus":
        reach=re.search(r"(\d+)\s*(?:英)?尺",body)
        checks.require(reach,"条文未列传送距离")
        pos=state["combat"]["positions"]
        n=int(reach[1])
        point=geo.normalize(op.get("destination"))
        checks.require(geo.distance(pos[key],point)<=n,"传送落点超出射程")
        checks.require(all(geo.distance(point,p)>0 for p in pos.values()) and not conditions.all_names(unit)&{"目盲"},"需要可见且未占据的落点")
        initiative.spend(state,key,budget_kind)
        if charged:
            checks.require(name not in unit.get("spent_actions",()),"该动作尚未充能")
            unit.setdefault("spent_actions",[]).append(name)
        pos[key]=point
        out.append(f"{unit['name']}使用{name}传送至{point}尺。")
        return
    if "锥状区域的反魔法" in body:
        checks.require(state["combat"]["order"][state["combat"]["index"]]==key,"只能在自己的回合调整锥域")
        direction=op.get("direction")
        checks.require(direction in (-1,0,1),"direction须为-1、0（关闭）或1")
        reach=re.search(r"(\d+)尺",body)
        unit["antimagic_cone"]={"direction":direction,"reach":int(reach[1])} if direction else {}
        return
    if "吞下" in body and "强酸" in body and name not in [a["name"] for a in unit.get("attacks",[])]:
        checks.require(any(row.get("caster_id")==key and row.get("name")=="擒抱" for row in checks.actor(state,target).get("condition_sources",[])+checks.actor(state,target).get("effects",[])),"吞咽需要该怪物已经擒抱目标")
        if attack(state,{"actor":key,"target":target,"weapon":statblocks.weapon(unit,body) or statblocks.weapon(unit,"啃咬")},out):
            statblocks.swallow(state,key,target,body,out)
        return
    if "凝视" in name and "回合" in body and "石化" in body:
        raise ValueError("该凝视在目标回合开始时结算")
    if "束缚" in body and "石化" in body and "豁免" in body:
        initiative.spend(state,key,"action")
        return statblocks.resolve_save_action(state,key,name,body,op,out)
    if name in unit.get("random_actions",{}):
        initiative.spend(state,key,"action")
        return statblocks.resolve_random(state,key,name,op,out)
    if name=="多重攻击":
        combo=multiattack_combo(unit,op.get("option",1))
        checks.require(combo,"数据块未明确此组合")
        targets=op.get("targets",[target]*len(combo))
        checks.require(isinstance(targets,list) and len(targets)==len(combo),"须为组合中的每次攻击指定目标")
        initiative.spend(state,key,"action")
        budget=initiative.turn_budget(state,key)
        text=unit["stat_traits"]["多重攻击"]
        opening=re.search(r"先(?:使用|发动|施展)([^。；;,，]+)",text)
        if opening:
            choices=[n for n in unit.get("save_actions",{}) if n in opening[1]]
            selected=op.get("opening_action",choices[0] if choices else None)
            if selected:
                checks.require(selected in choices,"opening_action须选用数据块所列前置动作")
                statblocks.resolve_save_action(state,key,selected,unit["stat_traits"][selected],{"target":targets[0]},out)
        for index,(weapon,target) in enumerate(zip(combo,targets)):
            if checks.actor(state,target)["status"]=="dead":continue
            budget["attacks"]=1
            penalty=index==1 and "第二次攻击具有劣势" in unit["stat_traits"]["多重攻击"]
            attack(state,{"actor":key,"target":target,"weapon":weapon,"advantage":-int(penalty)},out)
        return
    spec=unit.get("charged_actions",{}).get(name)
    if spec is None:
        body=unit.get("stat_traits",{}).get(name,"")
        checks.require(name in unit.get("save_actions",{}) and statblocks.save_profile(body),"没有此豁免动作")
        initiative.spend(state,key,budget_kind)
        statblocks.resolve_save_action(state,key,name,body,op,out)
        return
    checks.require(name not in unit.get("spent_actions",[]),"该动作尚未充能")
    pos=state["combat"]["positions"]
    target=target or next(iter(op.get("targets") or []),None)
    checks.require(target in pos and target!=key,"须指定参战目标")
    body=spec["text"];initiative.spend(state,key,budget_kind);unit.setdefault("spent_actions",[]).append(name)
    if "选择以下选项之一" in body:
        choices=unit.get("charge_options",{}).get(name,{})
        selection=op.get("option") or next(iter(choices),None)
        checks.require(selection in choices,"请选择充能动作中的一项")
        body=choices[selection]
    if statblocks.resolve_save_action(state,key,name,body,op,out):return
    shot=re.search(r"命中\s*([+-]\d+).*?射程\s*(\d+)/(\d+)",body)
    checks.require(shot and "束缚" in body and distance(state,key,target)<=int(shot[3]),"无法按数据块结算此动作")
    if checks.d20(state,out,name,int(shot[1]),checks.actor(state,target)["ac"],attack=True,actor_key=key,target_key=target,disadvantage=distance(state,key,target)>int(shot[2]))[0]:
        conditions.apply_condition(state,target,"束缚",{"source":unit["source"],"origin":key},out)


def bind_rule_extensions(
    *, book_actions_provider, dmg_options_provider, maneuvers_provider, statblocks_provider,
):
    """Install domain providers during engine initialization."""
    global book_actions, dmg_options, maneuvers, statblocks
    book_actions = book_actions_provider
    dmg_options = dmg_options_provider
    maneuvers = maneuvers_provider
    statblocks = statblocks_provider
