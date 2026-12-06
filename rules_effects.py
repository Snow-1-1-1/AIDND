"""Mechanical duration and targeting rules shared by spellcasting and turn resolution."""
import copy
import re

import rules as r
from rules_catalog import ABILITY_NAMES

TARGETS = {"祝福术":3,"灾祸术":3,"加速术":1,"隐形术":1,"高等隐形术":1,"虔诚护盾":1,
           "神导术":1,"提升抗性":1}
DESCRIPTIONS = {
    "祝福术":"攻击检定与豁免检定各加 1d4。", "灾祸术":"攻击检定与豁免检定各减 1d4。",
    "加速术":"速度翻倍，AC +2，敏捷豁免有优势，每回合获得一个受限的额外动作。",
    "加速倦怠":"直到下个回合结束，无法移动或执行动作。",
    "隐形术":"隐形期间的攻防按可见性结算；攻击或施法后显形。",
    "高等隐形术":"隐形期间的攻防按可见性结算，攻击或施法后仍维持隐形。",
    "妖火":"无法受益于隐形。能看见目标的攻击者获得优势。",
    "护盾术":"AC +5，魔法飞弹无法造成伤害，持续到你下回合开始。",
    "虔诚护盾":"AC +2。","法师护甲":"未着甲时可使用 13 + 敏捷调整值计算 AC。",
    "神导术":"可在一次属性检定上加 1d4，随后法术结束。","提升抗性":"可在一次豁免检定上加 1d4，随后法术结束。"
}

INCAPACITATED = {"失能","昏迷","麻痹","震慑","石化"}


def effect_names(card):
    return r.conditions.all_names(card)


def speed(card):
    names=effect_names(card)
    fatigue=r.conditions.fatigue(card)
    if names & r.conditions.NO_MOVE or fatigue>=5 or card.get("status") in {"dead","escaped"}:return 0
    base=max(0,r.book_actions.magic_bonus(card,"speed")+r.build.walk_speed(card)+10*("大步奔行" in names)-10*("冷冻射线" in names))
    if any(f.get("speed_zero") for f in card.get("effects",[])):return 0
    if any(f.get("half_speed") for f in card.get("effects",[])):base//=2
    return base*(2 if "加速术" in names else 1)//(2 if fatigue>=2 else 1)


def ac_bonus(card):
    names=effect_names(card)
    return [(n,k) for n,k in (("虔诚护盾",2),("加速术",2),("护盾术",5)) if n in names]


def refresh(card):
    if "armor" in card:
        r.recalc_ac(card)
    else:
        card.setdefault("base_ac",card["ac"])
        base=card["base_ac"]
        if "法师护甲" in effect_names(card):
            owner_bonus=card["owner_stats"][1] if card.get("owner_stats") else 0
            shield=max((fx.get("shield_bonus",0) for fx in card.get("effects",[]) if fx["name"]=="法师护甲"),default=0)
            base=max(base,13+r.mod(card,"dex")+owner_bonus+shield)
        card["ac"]=base+sum(v for _,v in ac_bonus(card))
        if "树肤术" in effect_names(card):card["ac"]=max(16,card["ac"])


def all_units(state):
    return {**state.get("party",{}),**state.get("enemies",{}),**r.beasts.units(state),**r.familiars.units(state)}


def grant_temp_hp(state,key,amount,source,choice=None,until=None):
    card=r.actor(state,key)
    r.require(choice in (None,"keep","replace"),"临时生命可选择保留现有值或采用新值。")
    previous=card.get("temp_hp",0)
    old_until=next((e["until"] for e in card.get("effects",[]) if e.get("grants_temp_hp")),float("inf"))
    later=until is None or until>=old_until
    if previous and (choice=="keep" or choice is None and (amount<previous or amount==previous and not later)):
        return False
    card["effects"]=[e for e in card.get("effects",[]) if not e.get("grants_temp_hp")]
    card.update(temp_hp=amount,temp_hp_source=source)
    if until is not None:
        card["effects"].append({"name":source,"source":source,"grants_temp_hp":True,"until":until})
    return True


def remove(state, key, predicate, *, ended_at=None):
    card=r.actor(state,key)
    before=effect_names(card)
    previous_form=r.forms.active(card)
    old_speed=speed(card) if previous_form or "大步奔行" in before else 0
    origin=card.get("temp_hp_source")
    old_grant=any(e.get("grants_temp_hp") and e.get("source")==origin for e in card.get("effects",[]))
    removed=[];retained=[]
    for e in card.get("effects",[]):
        (removed if predicate(e) else retained).append(e)
    card["effects"]=retained
    r.planar.restore(state,key,removed)
    r.social_magic.removed(state,key,removed,ended_at)
    if old_grant and not any(e.get("grants_temp_hp") and e.get("source")==origin for e in card["effects"]):
        card.pop("temp_hp_source",None)
        card.pop("temp_hp",None)
    r.forms.sync(card)
    if card.get("aid_bonus") or any("aid_amount" in fx for fx in removed) or previous_form and r.aid.winner(card):
        r.aid.update(state,key,[])
    lost_haste="加速术" in before and "加速术" not in effect_names(card)
    combat=state.get("combat") or {}
    if (previous_form and previous_form is not r.forms.active(card) or "大步奔行" in before and "大步奔行" not in effect_names(card)) and key in combat.get("budgets",{}):
        budget=combat["budgets"][key]
        budget["feet"]=max(0,budget["feet"]+(speed(card)-old_speed)*(1+budget.get("dash_count",int(budget.get("dashed",False)))))
    if lost_haste:
        end = (state["minutes"] if ended_at is None else ended_at)+0.1
        if end>state["minutes"] or combat.get("active"):
            turn_stop = 1 + int(bool(combat.get("active") and combat["order"][combat["index"]]==key))
            card["effects"].append({"name":"加速倦怠","source":"加速术","until":end,"end_turns":turn_stop})
        if key in combat.get("budgets",{}):
            combat["budgets"][key].update(feet=0,haste=0)
    refresh(card)


def stop_concentration(state, key, out, *, ended_at=None):
    caster=r.actor(state,key)
    name=caster.get("concentration")
    if not name:return
    caster["concentration"]=""
    caster.pop("long_cast",None)
    caster.pop("concentration_until",None)
    if name=="剑刃护壁":caster.pop("blade_barrier",None)
    if name==r.thoughts.NAME:r.thoughts.clear(state,key)
    if name==r.silence.NAME:r.silence.service(state)
    if name==r.hexes.NAME:r.hexes.clear(state,key)
    r.exploration_magic.service(state,out)
    r.web.service(state,out)
    r.images.service(state)
    bindings=state.get("book_bindings",{})
    for tag in [tag for tag,b in bindings.items() if b.get("caster")==key and b.get("concentration_spell")==name]:
        r.book_actions.finish_binding(state,tag,"专注结束",ended_at)
    for other,card in all_units(state).items():
        if any(e.get("caster_id")==key and e.get("concentration") for e in card.get("effects",[])):
            remove(state,other,lambda e:e.get("caster_id")==key and e.get("concentration"),ended_at=ended_at)
    out.append(f"{caster['name']}结束了对{name}的专注。")


def tick(state):
    r.wild_shape.tick(state)
    now=state["minutes"]+1e-8
    active=state.get("combat",{}).get("active")
    units=all_units(state)
    for key,c in units.items():
        if c.get("concentration") and (c.get("concentration_until",float("inf"))<=now and not r.tactical_cantrips.interval_open(state,key) or effect_names(c)&INCAPACITATED or c.get("status") in ("dying","stable","dead")):
            stop_concentration(state,key,[],ended_at=min(now,c.get("concentration_until",now)))
    for key,c in units.items():
        stone_end=max((e["until"] for e in c.get("effects",[]) if e["name"]=="石化"),default=now)
        def expired(e):
            if e.get("concentration") and units.get(e.get("caster_id"),{}).get("concentration")!=e.get("source"):return True
            if "suspended_left" in e:return False
            if e.get("quiet_turn") and r.tactical_cantrips.interval_open(state,key):return False
            if active and (e.get("next_turn_start") or e.get("end_turns") or e.get("anchor") in state["combat"].get("order",[])):return False
            if active and e.get("turn_limit"):return False
            return e["until"]<=now
        if any(expired(e) for e in c.get("effects",[])):
            remove(state,key,expired)
        r.conditions.sync_ailments(c,min(state["minutes"],stone_end))
        if any(expired(e) for e in c.get("effects",[])):remove(state,key,expired)


def before_turn_end(state,key,out):
    r.actor(state,key).pop("mage_distraction",None)
    r.tactical_cantrips.end_turn(state,key,out)
    r.spell_hits.turn_edge(state,key,"end")
    unit=r.actor(state,key)
    for e in list(unit.get("effects",[])):
        if e.get("end_turns"):
            e["end_turns"]-=1
            if not e["end_turns"]:remove(state,key,lambda effect:effect is e)
        if "suspended_left" not in e and e.get("repeat_dc") and e.get("repeat_ability"):
            if "repeat_beyond" in e and r.distance(state,key,e["caster_id"])<=e["repeat_beyond"]:continue
            ability=e["repeat_ability"]
            against={"against_ailment":e.get("recuperation_id") or e["name"]} if e.get("ailment") in ("disease","poison") or e["name"]=="中毒" else {}
            if e["name"]=="中毒":against["against_condition"]="中毒"
            if e["name"] in {"魅惑","恐慌","附身"}:
                against.update(against_condition=e["name"],origin=e.get("caster_id"))
            source=e.get("source") or e["name"]
            if source in {"人类定身术","怪物定身术"} and e.get("caster_id") in all_units(state):
                against["spell_caster"]=e["caster_id"]
            reason=f"{unit['name']}在回合末对{source}的{ABILITY_NAMES[ability]}豁免"
            passed,_=r.d20(state,out,reason,r.save_bonus(state,key,ability),e["repeat_dc"],actor_key=key,save_ability=ability,context=against)
            if passed:
                remove(state,key,lambda effect:effect is e)
                out.append(f"{unit['name']}挣脱了{source}的影响。")


def before_turn_start(state,key):
    r.tactical_cantrips.start_turn(state,key)
    r.actor(state,key).pop("dodging",None)
    r.spell_hits.turn_edge(state,key,"start")
    if any(e.get("next_turn_start") for e in r.actor(state,key).get("effects",[])):
        remove(state,key,lambda e:e.get("next_turn_start"))


def break_invisibility(state,key):
    unit=r.actor(state,key)
    ended=[e for e in unit.get("effects",[]) if e.get("source")=="隐形术"]
    if not ended:return
    remove(state,key,lambda e:e.get("source")=="隐形术")
    for e in ended:
        owner=e.get("caster_id")
        if owner and r.actor(state,owner).get("concentration")=="隐形术" and not any(
                fx.get("source")=="隐形术" and fx.get("caster_id")==owner for c in all_units(state).values() for fx in c.get("effects",[])):
            stop_concentration(state,owner,[])


def roll_adjustments(state,actor_key,target_key,attack,save_ability,advantage,one_shot,ability,disadvantage,context=None,*,helped=False,reckless=False):
    adjustments=[]
    if not actor_key:return advantage,adjustments
    unit=r.actor(state,actor_key);names=effect_names(unit)
    flags={advantage}
    traits=unit.get("stat_traits",{})
    if save_ability and "魔法抗性" in traits and ((context or {}).get("spell_caster") or (context or {}).get("magical") or r._casting_magic.get()):flags.add(1)
    if attack and "集群战术" in traits:
        positions=state.get("combat",{}).get("positions",{})
        if target_key in positions and any(other not in (actor_key,target_key) and r.feat_support.friendly(state,other)==r.feat_support.friendly(state,actor_key)
                and r.feat_support.awake(r.actor(state,other)) and r.distance(state,other,target_key)<=5 for other in positions):flags.add(1)
    if r.barbarian_instinct.danger(state,actor_key,save_ability,context):flags.add(1)
    if helped or reckless:flags.add(1)
    if (save_ability in {"int","wis","cha"} and "侏儒狡黠" in unit.get("traits",[])
            and (context or {}).get("spell_caster") in all_units(state) and (context or {}).get("op")!="check"):
        flags.add(1)
    if r.beasts.help_attack(state,actor_key,target_key,attack,save_ability,(context or {}).get("skill")):flags.add(1)
    sense_key=r.familiars.sensory_actor(state,actor_key,context) if not attack and not save_ability and context and context.get("via_familiar") else actor_key
    if r.beasts.trait_advantage(state,sense_key,target_key,attack,save_ability,context or {}):flags.add(1)
    if attack and state.get("combat",{}).get("kennel"):
        import adventure_kennel
        if adventure_kennel.pack(state,actor_key,target_key):flags.add(1)
    if r.inspiration.use_for_roll(unit,attack,save_ability,ability,target_key,context):
        flags.add(1)
        adjustments.append(("使用激励获得优势",0))
    context=context or {}
    if (save_ability and context.get("op")!="check" and context.get("spell_caster") in all_units(state)
            and r.dmg_options.has(unit,"法术抗性")):
        flags.add(1)
        adjustments.append(("法术抗性",0))
    condition=context.get("against_condition")
    origin=context.get("origin") or context.get("spell_caster")
    if (save_ability and condition in ("魅惑","恐慌","附身") and origin in all_units(state)
            and any(e["caster_id"]==origin for e in r.conditions.origins(unit,condition))
            and r.conditions.ward_against(state,actor_key,origin)):
        flags.add(1)
        adjustments.append(("防护善恶：对抗已有"+condition,0))
    check=not attack and not save_ability
    combat=state.get("combat",{})
    if (check and ability=="dex" and context.get("skill") in {"隐匿","潜行"} and not context.get("passive")
            and context.get("supreme_sneak") is not False and r.mobility.second_story(unit)
            and unit["class_levels"]["游荡者"]>=9 and combat.get("active") and combat["order"][combat["index"]]==actor_key):
        budget=combat["budgets"][actor_key]
        if "distance_moved" in budget and budget["distance_moved"]<=speed(unit)//2:
            flags.add(1)
            budget["supreme_sneak"]=True
            adjustments.append(("极效潜行",0))
    if (save_ability=="str" or check and ability=="str") and r.rage.benefits(unit):
        flags.add(1)
        adjustments.append(("狂暴赋予力量优势",0))
    if check and r.social_magic.advantages(state,actor_key,target_key or context.get("social_npc"),ability,context):flags.add(1)
    if check and r.hexes.disadvantage(state,actor_key,ability):flags.add(-1)
    if check and r.web.obscured(state,actor_key,target_key,context):flags.add(-1)
    if check and r.exploration_magic.dancing.sight(state,sense_key,target_key,context):flags.add(-1)
    if not attack:
        good,bad=r.feat_rules.check_flags(unit,context,ability or save_ability,save_ability)
        if good:flags.add(1)
        if bad:flags.add(-1)
    caster=context.get("spell_caster")
    if save_ability and caster and "巫师杀手" in unit.get("feats",[]) and state["combat"].get("active") and r.distance(state,actor_key,caster)<=5:flags.add(1)
    fatigue=r.conditions.fatigue(unit)
    if fatigue>=3 or (check and fatigue>=1):flags.add(-1)
    if not save_ability and ("中毒" in names or any(r.conditions.fears(state,actor_key,context.get("unseen_origins",[])))):flags.add(-1)
    if check and target_key and context.get("social") and any(e["caster_id"]==actor_key for e in r.conditions.origins(r.actor(state,target_key),"魅惑")):flags.add(1)
    if disadvantage:flags.add(-1)
    if (attack or save_ability=="dex") and r.conditions.squeezing(state,actor_key):flags.add(-1)
    if attack and target_key and r.conditions.squeezing(state,target_key):flags.add(1)
    if (save_ability or ability) in {"str","dex"} and r.build.armor_penalty(unit):flags.add(-1)
    if attack and "恶言相加" in names:flags.add(-1)
    if attack and target_key:
        if r.mage_hand.advantage(state,actor_key,target_key):flags.add(1);adjustments.append(("万能诡术",0))
        if r.tactical_cantrips.advantage(state,actor_key,target_key):
            flags.add(1);adjustments.append((r.tactical_cantrips.STRIKE,0))
        flags.update(r.maneuvers.attack_flags(state,actor_key,target_key,context))
        if not context.get("nonvisual") and r.dmg_options.shadowed(state,target_key):flags.add(-1)
        other=effect_names(r.actor(state,target_key))
        defender=r.actor(state,target_key)
        if (defender.get("dodging") and r.feat_support.awake(defender) and speed(defender)>0
                and r.conditions.sees_unit(state,target_key,actor_key,r.distance(state,actor_key,target_key))
                and not r.hiding.hidden_from(state,actor_key,target_key)
                and not r.exploration_magic.dancing.naturally_unseen(state,target_key,actor_key)):
            flags.add(-1)
        mount=r.feat_support.active_mount(state,unit)
        if mount and "骑乘战斗" in unit.get("feats",[]) and context.get("ranged_attack") is False and not defender.get("mounted_on"):
            if r.feat_support.size(mount)>r.feat_support.size(defender):flags.add(1)
        if "曳光弹" in other:flags.add(1)
        if any(e["name"]=="冻寒之触（亡灵）" and e.get("caster_id")==target_key for e in unit.get("effects",[])):flags.add(-1)
        if context.get("metal_advantage") and r.spell_hits.metal_armor(r.actor(state,target_key)):flags.add(1)
        if context.get("ranged_attack") and r.spell_hits.near_enemy(state,actor_key):flags.add(-1)
        distance=r.distance(state,actor_key,target_key)
        unseen=not r.conditions.sees_unit(state,target_key,actor_key,distance)
        target_unseen=not r.conditions.sees_unit(state,actor_key,target_key,distance)
        alert="警觉" in defender.get("feats",[])
        if state.get("hiding"):
            unseen=unseen or r.hiding.hidden_from(state,actor_key,target_key)
            target_unseen=target_unseen or r.hiding.hidden_from(state,target_key,actor_key)
        if unseen or r.exploration_magic.dancing.naturally_unseen(state,target_key,actor_key):
            if alert:adjustments.append(("警觉：未见攻击者不提供优势",0))
            else:flags.add(1)
        if target_unseen or r.exploration_magic.dancing.naturally_unseen(state,actor_key,target_key):flags.add(-1)
        if other&{"麻痹","束缚","震慑","昏迷","石化"} or "妖火" in other and not target_unseen:flags.add(1)
        if "擒抱者" in unit.get("feats",[]) and any(f["caster_id"]==actor_key for f in r.conditions.origins(r.actor(state,target_key),"擒抱")):flags.add(1)
        if "倒地" in other:flags.add(1 if r.distance(state,actor_key,target_key)<=5 else -1)
        if "倒地" in names:flags.add(-1)
        if names&{"束缚","中毒"}:flags.add(-1)
        if (1 in flags and defender.get("class_levels",{}).get("游荡者",0)>=18
                and "失能" not in r.conditions.all_names(defender)):
            flags.discard(1)
            adjustments.append(("飘忽不定取消攻击优势",0))
    if save_ability=="dex" and "加速术" in names: flags.add(1)
    if save_ability=="dex" and "束缚" in names:flags.add(-1)
    if save_ability:
        if r.restoration.protects_poison_save(unit,context):flags.add(1)
        if r.recuperation.save_advantage(unit,context,state["minutes"]):flags.add(1)
        if save_ability=="dex" and unit.get("dodging") and r.feat_support.awake(unit) and speed(unit)>0:flags.add(1)
        if save_ability=="dex" and context.get("single_target") and (shield:=r.feat_support.shield_value(unit)):
            adjustments.append(("盾牌大师",shield))
        from book_actions import magic_bonus
        bonus=magic_bonus(unit,"save")
        if bonus:adjustments.append(("已穿戴魔法物品",bonus))
    if attack or save_ability:
        for spell,direction in (("祝福术",1),("灾祸术",-1)):
            if spell in names and not (spell=="祝福术" and context.get("decline_bless")):adjustments.append((spell,direction*r.dice(4)))
    one_shot_name="提升抗性" if save_ability else "神导术"
    if one_shot is True and not attack and one_shot_name in names and not context.get("passive"):
        adjustments.append(r.spell_d4.consume(state,actor_key,one_shot_name))
    return int(1 in flags)-int(-1 in flags),adjustments


def attach(state,op,out,key,spell,level,rank,dc,meta):
    if spell in r.spell_d4.REF:
        r.spell_d4.eligible(state,op,key,spell,rank)
        return r.spell_d4.attach(state,op,out,key,spell,rank,dc)
    ids=op.get("targets") or ([op["target"]] if op.get("target") else [])
    r.require(isinstance(ids,list) and ids and len(set(ids))==len(ids),"需要列出不同的实际法术目标")
    limit=TARGETS[spell]+(rank-level if spell=="隐形术" else 0)
    r.require(len(ids)<=limit,"法术目标数量超过本次环阶")
    data=re.match(r"(\d+)\s*尺",meta.get("distance",""))
    reach=int(data[1]) if data else 5
    for t in ids:
        c=r.actor(state,t)
        r.require(r.distance(state,r.familiars.origin(key,op),t)<=reach,"目标在法术距离外")
        before=effect_names(c)
        c.setdefault("effects",[]).append({"name":spell,"source":spell,"until":r.actor(state,key)["concentration_until"],
                                           "caster_id":key,"concentration":True})
        if spell=="加速术" and spell not in before and t in state["combat"].get("budgets",{}):
            budget=state["combat"]["budgets"][t]
            budget["haste"]=1
            budget["feet"]+=speed(c)//2
        refresh(c)
        out.append(f"{c['name']}受到{spell}。")


def try_shield(state,key,out):
    if key not in state["party"]: return
    c=r.actor(state,key)
    if "护盾术" in effect_names(c) or not c.get("shield_policy"):return
    op={"actor":key,"spell":"护盾术"}
    # A reaction promised earlier can become unavailable before its trigger.
    try:r.cast(copy.deepcopy(state),op,[],shield_trigger=True)
    except ValueError:return
    r.cast(state,op,out,shield_trigger=True)
    c["shield_policy"]=False
