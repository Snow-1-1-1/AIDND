from engine import scene_coordinates as geo
from engine import encounter_difficulty
from engine import campaign_hooks as adventure_hooks
from engine import rules_barbarian_attack as barbarian_attacks
from engine import barbarian_instinct
from engine import rules_bardic as bardic
from engine import rules_beasts as beasts
from engine import rules_build as build
from engine import rules_conditions as conditions
from engine import rules_effects as effects
from engine import rules_exploration_magic as exploration_magic
from engine import rules_feat_support as feat_support
from engine import rules_goodberry as goodberry
from engine import rules_hex as hexes
from engine import rules_images as images
from books.adventure_registry import is_lost
from engine import rules_minor_magic as minor_magic
from engine import rules_precision as precision
from engine import rules_rage as rage
from engine import rules_scene_objects as scene_objects
from engine import rules_silence as silence
from engine import rules_tactics as tactics
from engine import rules_vigor as vigor
from engine import rules_xp
from engine import characters
from engine import checks


def turn_budget(state,key):
    combat=state["combat"]
    if not combat.get("active"): return None
    checks.require(key in combat["budgets"],"该单位未参战")
    return combat["budgets"][key]


def spend(state,key,kind):
    unit=checks.actor(state,key)
    if kind=="reaction":checks.require(not any(f.get("no_reaction") for f in unit.get("effects",[])),"当前效果禁止反应")
    if kind=="reaction":checks.require("驱散" not in effects.effect_names(unit),"受驱散时无法使用反应")
    if kind=="reaction":checks.require("电爪" not in effects.effect_names(unit),"电爪使其本回合无法执行反应")
    checks.require(unit["status"]=="alive" and not effects.effect_names(unit)&(effects.INCAPACITATED|{"加速倦怠"}),"失能或加速倦怠时不能主动行动")
    budget=turn_budget(state,key)
    if budget is None: return
    checks.require(key not in state["combat"].get("surprised",[]),"受突袭者首回合结束前不能执行动作、附赠动作或反应")
    checks.require(kind in {"action","bonus","reaction","haste"},"行动类型无效")
    combat=state["combat"]
    if kind!="reaction" and not beasts.on_turn(state,key):raise checks.ActionUnavailable("还未轮到该角色",key)
    if budget.get(kind,0)<=0:raise checks.ActionUnavailable("本回合该类行动已用",key)
    budget[kind]-=1


def budget_for(card):
    return {"action":1,"bonus":1,"reaction":1,"feet":effects.speed(card),"distance_moved":0,"attacks":0,"haste":int("加速术" in effects.effect_names(card))}


def clock(state,minutes,out=None):
    finish=round(state["minutes"]+minutes,2)
    if out is None:out=[]
    if minutes>0.1:
        # Apply Aid's HP loss at its actual expiry, before later recovery from
        # zero HP or the end of a long rest passed by a single clock advance.
        limits={e["until"] for card in effects.all_units(state).values() for e in card.get("effects",[])
                if "aid_amount" in e and state["minutes"]<e["until"]<finish}
        for limit in sorted(limits):
            stabilization.time_until(state,limit,out)
    stabilization.time_until(state,finish,out)


def _clock_step(state,minutes,out):
    if minutes>0:long_cast.out_of_combat_time(state)
    for c in effects.all_units(state).values():conditions.sync_ailments(c,state["minutes"])
    start=state["minutes"]
    state["minutes"]=round(start+minutes,2)
    if not state.get("combat",{}).get("active"):
        for unit in effects.all_units(state).values():
            for fx in unit.get("effects",[]):
                if fx.get("turn_healing") and unit["status"]!="dead":
                    ticks=int(round(min(state["minutes"],fx["until"])*10,6))-int(round(start*10,6))
                    if ticks>0:damage.heal(unit,ticks*fx["turn_healing"],out)

    for uid,unit in effects.all_units(state).items():
        for fx in list(unit.get("effects",[])):
            while fx.get("source")=="弱智术" and fx.get("repeat_at",float("inf"))<=state["minutes"]:
                fx["repeat_at"]+=43200
                if checks.d20(state,out,"弱智术三十日智力豁免",checks.save_bonus(state,uid,"int"),fx["save_dc"],actor_key=uid,save_ability="int")[0]:
                    effects.remove(state,uid,lambda e:e is fx)
                    break
    book_actions.service_attunement(state)
    book_actions.recharge_items(state,start,out)
    alarm.service(state)
    gnomes.service(state)
    familiars.tick(state)
    rage.service(state,[])
    effects.tick(state)
    for card in effects.all_units(state).values():
        if (card["status"]=="stable" and card.get("wakes_at",float("inf"))<=state["minutes"]
                and "冻寒之触" not in effects.effect_names(card)):
            damage.heal(card,1,out)
    goodberry.service(state)
    vigor.outside_rounds(state)
    web.service(state,[])
    silence.service(state)
    minor_magic.service(state)
    mage_hand.service(state,[])
    exploration_magic.service(state,[])
    images.service(state)
    book_actions.expire_bindings(state)
    rules_supplies.service(state,[])


def end_attunement_on_death(card):
    if card.get("attuned"):
        card["attuned"].clear()
        if "hands" in card:characters.recalc_ac(card)


def death_roll(state,key,out):
    unit=checks.actor(state,key)
    checks.require(unit["status"]=="dying","只有濒死角色进行死亡豁免")
    soul=build.diamond_soul(unit)
    passed,face=checks.d20(state,out,unit["name"]+" 死亡豁免"+("（金刚魂）" if soul else ""),(checks.proficiency(unit) if soul else 0)+checks.aura_bonus(state,key),10,actor_key=key,save_ability="death")
    unit["death_due"]=round(state["minutes"]+.1,2)
    if face==20:
        healing=[]
        damage.heal(unit,1,healing)
        outcome="死亡豁免掷出自然 20，尝试恢复 1 点生命值。"+"".join(healing)
    else:
        if passed: unit["death_success"]+=1
        else: unit["death_fail"]+=2 if face==1 else 1
        outcome=f"累计成功 {unit['death_success']} 次，失败 {unit['death_fail']} 次。"
        if face==1:outcome="死亡豁免掷出自然 1，计为两次失败。"+outcome
        if unit["death_success"]>=3:
            stabilization.mark_stable(state,unit)
            outcome+=stabilization.receipt(unit)
        elif unit["death_fail"]>=3:
            unit.update(status="dead",died_at=state["minutes"])
            end_attunement_on_death(unit)
            unit.pop("death_due",None)
            outcome+=f"{unit['name']}死亡。"
    roll=state["rolls"][-1]
    roll["text"]+="。"+outcome
    out[-1]=roll["text"]


def end_combat(state,out):
    for card in state["party"].values():card.pop("mage_distraction",None)
    checks.require(state["combat"].get("active"),"当前没有战斗")
    location=state.get("scene_location","")
    if location or location in state.get("scene_positions",{}):
        state.setdefault("scene_positions",{}).setdefault(location,{}).update(state["combat"]["positions"])
    scene_objects.persist_combat(state)
    rules_xp.settle_incapacitated_combatants(state,out)
    encounter_difficulty.restore(state)
    state["combat"]["active"]=False
    rage.leave_combat(state)
    tactical_cantrips.leave_combat(state,out)
    state["combat"].pop("group_checks",None)
    for card in state["party"].values():
        if card.get("long_cast"):card["long_cast"]["last_round"]=None
    for c in effects.all_units(state).values():
        c.pop("dodging",None);c.pop("mount_orders",None);c.pop("beast_help",None)
    for pet in familiars.units(state).values():pet.pop("orders",None)
    for c in beasts.units(state).values():c["speed"]=beasts.eligible(c["species"])["speed"]
    out.append("战斗结束。")


def next_turn(state,out,legendary_choices=None):
    c=state["combat"]; checks.require(c.get("active"),"当前未进入战斗")
    order=c["order"]
    units=effects.all_units(state)
    present={feat_support.friendly(state,key) for key in order if key in units
             and units[key].get("status")=="alive" and not units[key].get("away")
             and (key in c.get("positions",{}) or units[key].get("in_maze")) and not units[key].get("banished")}
    if len(present)<2:
        if adventure_hooks.for_campaign(state).settle_defeat(state,out):return
        out.append("一方已无人能继续行动，先攻轮转结束。")
        end_combat(state,out)
        return
    for _ in order:
        previous=order[c["index"]]
        gnomes.toy_step(state,previous,out)
        rage.turn_end(state,previous,out)
        minor_magic.turn_end(state,previous)
        long_cast.end_turn(state,previous,out)
        pet_owner=beasts.owner_of(state,previous)
        beasts.end_turn(state,pet_owner or previous,out)
        for fx in list(checks.actor(state,previous).get("effects",[])):
            if dc:=fx.get("petrify_dc"):
                ok=checks.d20(state,out,"石化术回合末体质豁免",checks.save_bonus(state,previous,"con"),dc,actor_key=previous,save_ability="con")[0]
                result="successes" if ok else "failures"
                fx[result]+=1
                if fx[result]>=3:
                    if ok:effects.remove(state,previous,lambda e:e is fx)
                    else:fx.update(name="石化",petrify_dc=None)
            if retry:=fx.get("monster_repeat_save"):
                stat,dc=retry
                if checks.d20(state,out,"回合末再次豁免",checks.save_bonus(state,previous,stat),dc,actor_key=previous,save_ability=stat)[0]:
                    effects.remove(state,previous,lambda e:e is fx)
                    if immunity:=fx.get("immunity_on_save"):
                        checks.actor(state,previous).setdefault("action_immunities",{})[immunity]=state["minutes"]+1440
                elif result:=fx.get("failed_condition"):
                    effects.remove(state,previous,lambda e:e is fx)
                    conditions.apply_condition(state,previous,result,{},out)
        if not pet_owner:effects.before_turn_end(state,previous,out)
        if previous in c.get("surprised",[]):
            c["surprised"].remove(previous);c["budgets"][previous]["reaction"]=1
        statblocks.boundary(state,previous,"end",out)
        stopped=c.get("stopped_time",{})
        if stopped.get("actor")==previous and stopped["remaining"]>0:
            stopped["remaining"]-=1
        else:
            c.pop("stopped_time",None)
            statblocks.legendary_end(state,previous,out,legendary_choices or {})
            while True:
                c["index"]=(c["index"]+1)%len(order)
                if c["index"]==0:
                    if regular:=c.pop("regular_order",None):order[:]=regular
                    c["round"]+=1; clock(state,0.1)
                if c.get("mount_turn_used",{}).pop(order[c["index"]],None)!=c["round"]:break
        key=order[c["index"]]; card=checks.actor(state,key)
        if card.get("banished"):continue
        statblocks.boundary(state,key,"start",out)
        barbarian_attacks.begin_turn(state,key)
        tactics.begin_turn(state,key)
        rage.turn_start(state,key,out)
        message_spell.turn(state,key)
        if is_lost(state) and c.get("cragmaw_bridge"):

            adventure_hooks.for_campaign(state).on_initiative(state,out,initiative=key)
            if not c.get("active"):return
        cooperation.begin_turn(state,key)
        familiars.tick(state,key)
        if familiars.own(state,key):card.pop("beast_help",None);card.pop("dodging",None)
        pet_owner=beasts.owner_of(state,key)
        beasts.begin_turn(state,pet_owner or key)
        hexes.turn(state)
        web.turn_start(state,key,out)
        blade_wall.blade_wall_trigger(state,key,out)
        if pet_owner:continue
        effects.before_turn_start(state,key)
        damage.survivor_start(card,out)
        long_cast.start_turn(state,key,out)
        vigor.turn_start(state,key)
        dmg_options.dread_start(state,key,out)
        if card["status"]=="dying": death_roll(state,key,out)
        if card["status"]=="alive":
            for name in list(card.get("spent_actions",[])):
                spec=card["charged_actions"][name]
                face=checks.dice(6)
                checks.record(state,out,f"{name}充能：d6 [{face}]",[face])
                if spec["low"]<=face<=spec["high"]:card["spent_actions"].remove(name)
            c["budgets"][key]=budget_for(card)
            web.mark_turn_budget(state,key)
            if key in c.get("surprised",[]):c["budgets"][key].update(action=0,bonus=0,reaction=0,feet=0,haste=0)
            out.append(f"第 {c['round']} 轮，轮到{card['name']}。")
            if key=="hero" and barbarian_instinct.can_open(state,key):out.append(barbarian_instinct.CHOICE)
            return
    end_combat(state,out)


def start_combat(state,op,out):
    ids=checks.names(op.get("actors"),"参战者")
    ids=list(ids)
    loc=state.get("scene_location","")
    excluded=set(op.get("exclude_actors") or ())
    batch_spawned=set(op.get("_batch_spawned") or ())
    include_all=bool(op.get("include_present_enemies"))
    for eid,enemy in state.get("enemies",{}).items():
        if (eid not in ids and eid not in excluded
                and (not loc or enemy.get("location")==loc)
                and enemy.get("status")=="alive"
                and not enemy.get("allied_mount")
                and not enemy.get("away")
                and not enemy.get("banished")
                and enemy.get("hostile") is not False
                and (enemy.get("hostile") is True or eid in batch_spawned or include_all)):
            ids.append(eid)
    for uid,pet in familiars.units(state).items():
        pet.pop("orders",None)
        if pet["owner"] in ids and uid not in ids and pet["presence"]=="present" and pet.get("location")==state.get("scene_location","") and familiars.point(state,uid) is not None:ids.append(uid)
    for key in ids[:]:
        if owner:=beasts.owner_of(state,key):
            if owner in ids:ids.remove(key)
    controlled_mounts={}
    for key in ids[:]:
        rider=checks.actor(state,key);mount=feat_support.active_mount(state,rider)
        if mount:
            controlled_mounts[rider["mounted_on"]]=key
            if rider["mounted_on"] not in ids:ids.append(rider["mounted_on"])
    checks.require(not state["combat"].get("active"),"战斗已开始")
    checks.require(any(k in state["party"] for k in ids) and any(k in state["enemies"] and not checks.actor(state,k).get("allied_mount") for k in ids),"须有敌我双方")
    pos=op.get("positions",{})
    checks.require(isinstance(pos,dict),"positions 应为对象")
    original_ids=set(ids)
    ids=encounter_difficulty.adapt(state,ids,out)
    order=[]
    for key in ids:
        unit=checks.actor(state,key); checks.require(unit["status"]=="alive","参战者已失能")
        if key in controlled_mounts:continue
        initiative_key=beasts.owner_of(state,key) or key
        card=checks.actor(state,initiative_key)
        feral=barbarian_instinct.level(card)>=7
        adv,extra=effects.roll_adjustments(state,initiative_key,None,False,None,int(feral),False,"dex",False,op)
        faces=[checks.dice(20) for _ in range(1+int(bool(adv)))]
        value=min(faces) if adv<0 else max(faces)
        from engine.knowledge_domain import check_bonus
        training=check_bonus(card,"dex",None,None,False)
        bonus=checks.mod(card,"dex")+training+5*int("警觉" in card.get("feats",[]))+sum(v for _,v in extra)
        label="（野性直觉）" if feral else ""
        if conditions.fatigue(card)>=1:
            label+="（力竭使先攻检定具有劣势"+("，与优势抵消" if adv==0 else "")+"）"
        if "警觉" in card.get("feats",[]):label+="（警觉 +5）"
        if mobility.champion(card):label+=f"（含运动健将 +{training}）"
        companion=unit.get("beast_companion")
        if unit.get("mounted_on") in controlled_mounts:
            label+=f"（坐骑{checks.actor(state,unit['mounted_on'])['name']}共用骑手先攻）"
        if companion and companion["status"]=="alive":
            label+=f"（{companion['name']}随行，共用此次先攻）"
        checks.record(state,out,f"{unit['name']} 先攻：{faces} {bonus:+} = {value+bonus}{label}",faces,total=value+bonus,advantage=adv,
               **({"instinct_ref":barbarian_instinct.FERAL} if feral else {}))
        precision.initiative(unit,out)
        for job,resource,amount,feature,source,field in (
                ("吟游诗人","诗人激励",1,"先发激励",bardic.SUPERIOR_SOURCE,"superior_inspiration_source"),
                ("武僧","气",4,"超凡入圣","phb:r79-879","perfect_self_source")):
            pool=unit.get("resources",{}).get(resource)
            if unit.get("class_levels",{}).get(job,0)>=20 and pool and pool["remaining"]==0:
                pool["remaining"]=amount
                state["rolls"][-1][field]=source
                out.append(f"{unit['name']}的{feature}恢复 {amount} {'点' if resource=='气' else '次'}{resource}。")
        order.append((value+bonus,card["abilities"]["dex"],key))
    initiatives={k:total for total,_,k in order}
    order=[v[2] for v in sorted(order,reverse=True)]
    for mount,rider in controlled_mounts.items():
        initiatives[mount]=initiatives[rider]
        order.insert(order.index(rider)+1,mount)
    scene_positions=state.get("scene_positions",{}).get(state.get("scene_location",""),{})
    positions={}
    for key in ids:
        point=pos.get(key,scene_positions.get(key,0 if key in state["party"] else 5))
        try:
            positions[key]=geo.normalize(point)
        except ValueError as err:
            raise ValueError(f"positions[{key!r}] 坐标无效：{err}") from err
    state["combat"]={"active":True,"round":1,"actors":ids,"order":order,"index":0,
          "positions":positions,
          "budgets":{k:budget_for(checks.actor(state,k)) for k in ids}}
    landmarks=op.get("landmarks",[])
    normalized=scene_objects.normalize_landmarks(landmarks)
    if normalized:
        state["combat"]["landmarks"]=normalized
    scene_objects.hydrate_combat(state)
    beasts.attach(state,pos)
    for key,pet in beasts.units(state).items():
        if key in state["combat"]["actors"] and pet["owner"] in initiatives:
            initiatives[key]=initiatives[pet["owner"]]
    state["combat"]["initiative_totals"]=initiatives
    surprised=op.get("surprised",[])
    positions=state["combat"]["positions"]
    for mount,rider in controlled_mounts.items():
        if rider in pos and mount in pos:
            checks.require(geo.distance(positions[rider],positions[mount])==0,"骑乘中的骑手与坐骑应在同一位置")
        use_mount=rider not in pos and (mount in pos or rider not in scene_positions and mount in scene_positions)
        positions[mount]=positions[rider]=positions[mount if use_mount else rider]
    checks.require(isinstance(surprised,list) and all(k in original_ids or k in positions for k in surprised),"突袭对象须为本次参战生物")
    for k in dict.fromkeys(k for k in surprised if k in positions):
        card=checks.actor(state,k)
        if "预警术" in effects.effect_names(card):continue
        if "警觉" in card.get("feats",[]) and "昏迷" not in effects.effect_names(card):
            out.append(f"{card['name']}因警觉而免于突袭。");continue
        state["combat"].setdefault("surprised",[]).append(k)
        state["combat"]["budgets"][k].update(action=0,bonus=0,reaction=0,feet=0,haste=0)
    second={}
    for uid in ids:
        card=checks.actor(state,uid)
        if uid not in state["combat"].get("surprised",[]) and card.get("class_levels",{}).get("游荡者",0)>=17 and card.get("subclasses",{}).get("游荡者",card.get("subclass"))=="盗贼":
            second[uid]=initiatives[uid]-10
    if second:
        state["combat"]["regular_order"]=list(order)
        slots=[(initiatives[k],i,k) for i,k in enumerate(order)]
        slots.extend((total,len(order)+i,k) for i,(k,total) in enumerate(second.items()))
        order[:]=[k for _,_,k in sorted(slots,key=lambda row:(-row[0],row[1]))]
    out.append(f"轮到{checks.actor(state,order[0])['name']}。")
    if order[0]=="hero" and barbarian_instinct.can_open(state,order[0]):out.append(barbarian_instinct.CHOICE)
    statblocks.boundary(state,order[0],"start",out)
    familiars.tick(state,order[0])
    hexes.turn(state)
    web.turn_start(state,order[0],out)
    blade_wall.blade_wall_trigger(state,order[0],out)
    tactical_cantrips.start_turn(state,order[0])
    damage.survivor_start(checks.actor(state,order[0]),out)
    if not beasts.owner_of(state,order[0]):vigor.turn_start(state,order[0])
    if beasts.owner_of(state,order[0]):next_turn(state,out)


def bind_rule_extensions(
    *, alarm_provider, blade_wall_provider, book_actions_provider, cooperation_provider,
    damage_provider, dmg_options_provider, familiars_provider, gnomes_provider,
    long_cast_provider, mage_hand_provider, message_spell_provider, mobility_provider,
    rules_supplies_provider, stabilization_provider, statblocks_provider,
    tactical_cantrips_provider, web_provider,
):
    """Install domain providers during engine initialization."""
    global alarm, blade_wall, book_actions, cooperation, damage, dmg_options, familiars, gnomes
    global long_cast, mage_hand, message_spell, mobility, rules_supplies, stabilization
    global statblocks, tactical_cantrips, web
    alarm = alarm_provider
    blade_wall = blade_wall_provider
    book_actions = book_actions_provider
    cooperation = cooperation_provider
    damage = damage_provider
    dmg_options = dmg_options_provider
    familiars = familiars_provider
    gnomes = gnomes_provider
    long_cast = long_cast_provider
    mage_hand = mage_hand_provider
    message_spell = message_spell_provider
    mobility = mobility_provider
    rules_supplies = rules_supplies_provider
    stabilization = stabilization_provider
    statblocks = statblocks_provider
    tactical_cantrips = tactical_cantrips_provider
    web = web_provider
