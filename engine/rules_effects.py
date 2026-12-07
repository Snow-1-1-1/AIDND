from engine import barbarian_instinct
from engine import characters
from engine import checks
from engine import rules_build
from engine import rules_conditions
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_images
from engine import rules_inspiration
from engine import rules_silence
from engine import rules_spell_hits
from engine import campaign_hooks as adventure_hooks
"""Mechanical duration and targeting rules shared by spellcasting and turn resolution."""
import copy
import re

from books.catalog import ABILITY_NAMES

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
    return rules_conditions.all_names(card)


def speed(card):
    names=effect_names(card)
    fatigue=rules_conditions.fatigue(card)
    if names & rules_conditions.NO_MOVE or fatigue>=5 or card.get("status") in {"dead","escaped"}:return 0
    base=max(0,book_actions.magic_bonus(card,"speed")+rules_build.walk_speed(card)+10*("大步奔行" in names)-10*("冷冻射线" in names))
    if any(f.get("speed_zero") for f in card.get("effects",[])):return 0
    if any(f.get("half_speed") for f in card.get("effects",[])):base//=2
    return base*(2 if "加速术" in names else 1)//(2 if fatigue>=2 else 1)


def ac_bonus(card):
    names=effect_names(card)
    return [(n,k) for n,k in (("虔诚护盾",2),("加速术",2),("护盾术",5)) if n in names]


def refresh(card):
    if "armor" in card:
        characters.recalc_ac(card)
    else:
        card.setdefault("base_ac",card["ac"])
        base=card["base_ac"]
        if "法师护甲" in effect_names(card):
            owner_bonus=card["owner_stats"][1] if card.get("owner_stats") else 0
            shield=max((fx.get("shield_bonus",0) for fx in card.get("effects",[]) if fx["name"]=="法师护甲"),default=0)
            base=max(base,13+checks.mod(card,"dex")+owner_bonus+shield)
        card["ac"]=base+sum(v for _,v in ac_bonus(card))
        if "树肤术" in effect_names(card):card["ac"]=max(16,card["ac"])


def all_units(state):
    return {**state.get("party",{}),**state.get("enemies",{}),**rules_beasts.units(state),**rules_familiar.units(state)}


def grant_temp_hp(state,key,amount,source,choice=None,until=None):
    card=checks.actor(state,key)
    checks.require(choice in (None,"keep","replace"),"临时生命可选择保留现有值或采用新值。")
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
    card=checks.actor(state,key)
    before=effect_names(card)
    previous_form=rules_forms.active(card)
    old_speed=speed(card) if previous_form or "大步奔行" in before else 0
    origin=card.get("temp_hp_source")
    old_grant=any(e.get("grants_temp_hp") and e.get("source")==origin for e in card.get("effects",[]))
    removed=[];retained=[]
    for e in card.get("effects",[]):
        (removed if predicate(e) else retained).append(e)
    card["effects"]=retained
    for fx in removed:
        if original:=fx.get("restore_abilities"):card["abilities"].update(original)
    if restored := sum(e.get("max_hp_reduction",0) for e in removed):
        card["max_hp"] += restored
    rules_planar.restore(state,key,removed)
    rules_charm.removed(state,key,removed,ended_at)
    if old_grant and not any(e.get("grants_temp_hp") and e.get("source")==origin for e in card["effects"]):
        card.pop("temp_hp_source",None)
        card.pop("temp_hp",None)
    rules_forms.sync(card)
    if card.get("aid_bonus") or any("aid_amount" in fx for fx in removed) or previous_form and rules_aid.winner(card):
        rules_aid.update(state,key,[])
    lost_haste="加速术" in before and "加速术" not in effect_names(card)
    combat=state.get("combat") or {}
    if (previous_form and previous_form is not rules_forms.active(card) or "大步奔行" in before and "大步奔行" not in effect_names(card)) and key in combat.get("budgets",{}):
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
    caster=checks.actor(state,key)
    name=caster.get("concentration")
    if not name:return
    if name=="完全变形术" and ended_at is not None and ended_at>=caster.get("concentration_until",float("inf")):
        for card in all_units(state).values():
            for fx in card.get("effects",[]):
                if fx.get("caster_id")==key and fx.get("source")==name:
                    fx.pop("until",None)
                    fx["concentration"]=False
    if name=="石化术" and ended_at is not None and ended_at>=caster.get("concentration_until",float("inf")):
        for card in all_units(state).values():
            for fx in card.get("effects",[]):
                if fx.get("name")=="石化" and fx.get("caster_id")==key and fx.get("source")==name:
                    fx.pop("until",None)
                    fx["concentration"]=False
    caster["concentration"]=""
    if key in state.get("spell_areas",{}):
        from engine import spell_areas
        spell_areas.end(state,key,out)
    caster.pop("long_cast",None)
    caster.pop("concentration_until",None)
    if name=="摄心目光":caster.pop("eyebite_saves",None)
    if name=="剑刃护壁":caster.pop("blade_barrier",None)
    if name==rules_thoughts.NAME:rules_thoughts.clear(state,key)
    if name==rules_silence.NAME:rules_silence.service(state)
    if name==rules_hex.NAME:rules_hex.clear(state,key)
    rules_exploration_magic.service(state,out)
    rules_web.service(state,out)
    rules_images.service(state)
    bindings=state.get("book_bindings",{})
    for tag in [tag for tag,b in bindings.items() if b.get("caster")==key and b.get("concentration_spell")==name]:
        book_actions.finish_binding(state,tag,"专注结束",ended_at)
    for other,card in all_units(state).items():
        if any(e.get("caster_id")==key and e.get("concentration") for e in card.get("effects",[])):
            remove(state,other,lambda e:e.get("caster_id")==key and e.get("concentration"),ended_at=ended_at)
    out.append(f"{caster['name']}结束了对{name}的专注。")


def tick(state):
    rules_wild_shape.tick(state)
    now=state["minutes"]+1e-8
    active=state.get("combat",{}).get("active")
    units=all_units(state)
    for key,c in units.items():
        if c.get("concentration") and (c.get("concentration_until",float("inf"))<=now and not rules_tactical_cantrips.interval_open(state,key) or effect_names(c)&INCAPACITATED or c.get("status") in ("dying","stable","dead")):
            stop_concentration(state,key,[],ended_at=min(now,c.get("concentration_until",now)))
    for key,c in units.items():
        stone_end=max((e.get("until",now) for e in c.get("effects",[]) if e["name"]=="石化"),default=now)
        def expired(e):
            if e.get("end_if_owner_incapacitated"):
                owner=units.get(e.get("caster_id"),{})
                if owner.get("status")!="alive" or effect_names(owner)&INCAPACITATED:return True
            if e.get("concentration") and units.get(e.get("caster_id"),{}).get("concentration")!=e.get("source"):return True
            if "suspended_left" in e:return False
            if e.get("quiet_turn") and rules_tactical_cantrips.interval_open(state,key):return False
            if active and (e.get("next_turn_start") or e.get("end_turns") or e.get("anchor") in state["combat"].get("order",[])):return False
            if active and e.get("turn_limit"):return False
            return e.get("until",float("inf"))<=now
        if any(expired(e) for e in c.get("effects",[])):
            remove(state,key,expired)
        rules_conditions.sync_ailments(c,min(state["minutes"],stone_end))
        if any(expired(e) for e in c.get("effects",[])):remove(state,key,expired)


def before_turn_end(state,key,out):
    checks.actor(state,key).pop("mage_distraction",None)
    rules_tactical_cantrips.end_turn(state,key,out)
    rules_spell_hits.turn_edge(state,key,"end")
    unit=checks.actor(state,key)
    for e in list(unit.get("effects",[])):
        if e.get("end_turns"):
            e["end_turns"]-=1
            if not e["end_turns"]:remove(state,key,lambda effect:effect is e)
        if "suspended_left" not in e and e.get("repeat_dc") and e.get("repeat_ability"):
            if "repeat_beyond" in e and attacks.distance(state,key,e["caster_id"])<=e["repeat_beyond"]:continue
            ability=e["repeat_ability"]
            against={"against_ailment":e.get("recuperation_id") or e["name"]} if e.get("ailment") in ("disease","poison") or e["name"]=="中毒" else {}
            if e["name"]=="中毒":against["against_condition"]="中毒"
            if e["name"] in {"魅惑","恐慌","附身"}:
                against.update(against_condition=e["name"],origin=e.get("caster_id"))
            source=e.get("source") or e["name"]
            if source in {"人类定身术","怪物定身术"} and e.get("caster_id") in all_units(state):
                against["spell_caster"]=e["caster_id"]
            reason=f"{unit['name']}在回合末对{source}的{ABILITY_NAMES[ability]}豁免"
            passed,_=checks.d20(state,out,reason,checks.save_bonus(state,key,ability),e["repeat_dc"],actor_key=key,save_ability=ability,context=against)
            if not passed and (component:=e.get("failed_save_damage")):
                from engine import damage
                damage.harm(state,key,attacks.damage_roll(state,component[0],out,source),out,e["caster_id"],damage_type=component[1],spell=True)
            if passed:
                remove(state,key,lambda effect:effect is e)
                out.append(f"{unit['name']}挣脱了{source}的影响。")


def before_turn_start(state,key):
    rules_tactical_cantrips.start_turn(state,key)
    checks.actor(state,key).pop("dodging",None)
    rules_spell_hits.turn_edge(state,key,"start")
    if any(e.get("next_turn_start") for e in checks.actor(state,key).get("effects",[])):
        remove(state,key,lambda e:e.get("next_turn_start"))


def break_invisibility(state,key):
    unit=checks.actor(state,key)
    ended=[e for e in unit.get("effects",[]) if e.get("source")=="隐形术"]
    if not ended:return
    remove(state,key,lambda e:e.get("source")=="隐形术")
    for e in ended:
        owner=e.get("caster_id")
        if owner and checks.actor(state,owner).get("concentration")=="隐形术" and not any(
                fx.get("source")=="隐形术" and fx.get("caster_id")==owner for c in all_units(state).values() for fx in c.get("effects",[])):
            stop_concentration(state,owner,[])


def roll_adjustments(state,actor_key,target_key,attack,save_ability,advantage,one_shot,ability,disadvantage,context=None,*,helped=False,reckless=False):
    adjustments=[]
    if not actor_key:return advantage,adjustments
    unit=checks.actor(state,actor_key);names=effect_names(unit)
    flags={advantage}
    if "恶心" in names or "奥图迷舞" in names and (attack or save_ability=="dex"):flags.add(-1)
    if attack and target_key and "奥图迷舞" in effect_names(checks.actor(state,target_key)):flags.add(1)
    from engine.high_magic import auras
    if save_ability and any(actor_key in aura["members"] for _,aura in auras(state,"圣洁灵光",actor_key)):flags.add(1)
    if attack and target_key and any(target_key in aura["members"] for _,aura in auras(state,"圣洁灵光",target_key)):flags.add(-1)
    if "预警术" in names:flags.add(1)
    if attack and target_key and "预警术" in effect_names(checks.actor(state,target_key)):flags.add(-1)
    traits=unit.get("stat_traits",{})
    if save_ability and "魔法抗性" in traits and ((context or {}).get("spell_caster") or (context or {}).get("magical") or casting._casting_magic.get()):flags.add(1)
    if attack and "集群战术" in traits:
        positions=state.get("combat",{}).get("positions",{})
        if target_key in positions and any(other not in (actor_key,target_key) and rules_feat_support.friendly(state,other)==rules_feat_support.friendly(state,actor_key)
                and rules_feat_support.awake(checks.actor(state,other)) and attacks.distance(state,other,target_key)<=5 for other in positions):flags.add(1)
    if barbarian_instinct.danger(state,actor_key,save_ability,context):flags.add(1)
    if helped or reckless:flags.add(1)
    if (save_ability in {"int","wis","cha"} and "侏儒狡黠" in unit.get("traits",[])
            and (context or {}).get("spell_caster") in all_units(state) and (context or {}).get("op")!="check"):
        flags.add(1)
    if rules_beasts.help_attack(state,actor_key,target_key,attack,save_ability,(context or {}).get("skill")):flags.add(1)
    sense_key=rules_familiar.sensory_actor(state,actor_key,context) if not attack and not save_ability and context and context.get("via_familiar") else actor_key
    if rules_beasts.trait_advantage(state,sense_key,target_key,attack,save_ability,context or {}):flags.add(1)
    if attack and adventure_hooks.for_campaign(state).pack_advantage(state,actor_key,target_key):flags.add(1)
    if rules_inspiration.use_for_roll(unit,attack,save_ability,ability,target_key,context):
        flags.add(1)
        adjustments.append(("使用激励获得优势",0))
    context=context or {}
    if (save_ability and context.get("op")!="check" and context.get("spell_caster") in all_units(state)
            and rules_dmg_options.has(unit,"法术抗性")):
        flags.add(1)
        adjustments.append(("法术抗性",0))
    condition=context.get("against_condition")
    origin=context.get("origin") or context.get("spell_caster")
    if (save_ability and condition in ("魅惑","恐慌","附身") and origin in all_units(state)
            and any(e["caster_id"]==origin for e in rules_conditions.origins(unit,condition))
            and rules_conditions.ward_against(state,actor_key,origin)):
        flags.add(1)
        adjustments.append(("防护善恶：对抗已有"+condition,0))
    check=not attack and not save_ability
    combat=state.get("combat",{})
    if (check and ability=="dex" and context.get("skill") in {"隐匿","潜行"} and not context.get("passive")
            and context.get("supreme_sneak") is not False and rules_mobility.second_story(unit)
            and unit["class_levels"]["游荡者"]>=9 and combat.get("active") and combat["order"][combat["index"]]==actor_key):
        budget=combat["budgets"][actor_key]
        if "distance_moved" in budget and budget["distance_moved"]<=speed(unit)//2:
            flags.add(1)
            budget["supreme_sneak"]=True
            adjustments.append(("极效潜行",0))
    if (save_ability=="str" or check and ability=="str") and rules_rage.benefits(unit):
        flags.add(1)
        adjustments.append(("狂暴赋予力量优势",0))
    if check and rules_charm.advantages(state,actor_key,target_key or context.get("social_npc"),ability,context):flags.add(1)
    if check and rules_hex.disadvantage(state,actor_key,ability):flags.add(-1)
    if check and rules_web.obscured(state,actor_key,target_key,context):flags.add(-1)
    if check and rules_exploration_magic.dancing.sight(state,sense_key,target_key,context):flags.add(-1)
    if not attack:
        good,bad=rules_feats.check_flags(unit,context,ability or save_ability,save_ability)
        if good:flags.add(1)
        if bad:flags.add(-1)
    caster=context.get("spell_caster")
    if save_ability and caster and "巫师杀手" in unit.get("feats",[]) and state["combat"].get("active") and attacks.distance(state,actor_key,caster)<=5:flags.add(1)
    fatigue=rules_conditions.fatigue(unit)
    if fatigue>=3 or (check and fatigue>=1):flags.add(-1)
    if not save_ability and ("中毒" in names or any(rules_conditions.fears(state,actor_key,context.get("unseen_origins",[])))):flags.add(-1)
    if check and target_key and context.get("social") and any(e["caster_id"]==actor_key for e in rules_conditions.origins(checks.actor(state,target_key),"魅惑")):flags.add(1)
    if disadvantage:flags.add(-1)
    if (attack or save_ability=="dex") and rules_conditions.squeezing(state,actor_key):flags.add(-1)
    if attack and target_key and rules_conditions.squeezing(state,target_key):flags.add(1)
    if (save_ability or ability) in {"str","dex"} and rules_build.armor_penalty(unit):flags.add(-1)
    if attack and "恶言相加" in names:flags.add(-1)
    if attack and target_key:
        if rules_mage_hand.advantage(state,actor_key,target_key):flags.add(1);adjustments.append(("万能诡术",0))
        if rules_tactical_cantrips.advantage(state,actor_key,target_key):
            flags.add(1);adjustments.append((rules_tactical_cantrips.STRIKE,0))
        flags.update(rules_maneuvers.attack_flags(state,actor_key,target_key,context))
        if not context.get("nonvisual") and rules_dmg_options.shadowed(state,target_key):flags.add(-1)
        other=effect_names(checks.actor(state,target_key))
        defender=checks.actor(state,target_key)
        if (defender.get("dodging") and rules_feat_support.awake(defender) and speed(defender)>0
                and rules_conditions.sees_unit(state,target_key,actor_key,attacks.distance(state,actor_key,target_key))
                and not rules_hiding.hidden_from(state,actor_key,target_key)
                and not rules_exploration_magic.dancing.naturally_unseen(state,target_key,actor_key)):
            flags.add(-1)
        mount=rules_feat_support.active_mount(state,unit)
        if mount and "骑乘战斗" in unit.get("feats",[]) and context.get("ranged_attack") is False and not defender.get("mounted_on"):
            if rules_feat_support.size(mount)>rules_feat_support.size(defender):flags.add(1)
        if "曳光弹" in other:flags.add(1)
        if any(e["name"]=="冻寒之触（亡灵）" and e.get("caster_id")==target_key for e in unit.get("effects",[])):flags.add(-1)
        if context.get("metal_advantage") and rules_spell_hits.metal_armor(checks.actor(state,target_key)):flags.add(1)
        if context.get("ranged_attack") and rules_spell_hits.near_enemy(state,actor_key):flags.add(-1)
        distance=attacks.distance(state,actor_key,target_key)
        unseen=not rules_conditions.sees_unit(state,target_key,actor_key,distance)
        target_unseen=not rules_conditions.sees_unit(state,actor_key,target_key,distance)
        alert="警觉" in defender.get("feats",[])
        if state.get("hiding"):
            unseen=unseen or rules_hiding.hidden_from(state,actor_key,target_key)
            target_unseen=target_unseen or rules_hiding.hidden_from(state,target_key,actor_key)
        if unseen or rules_exploration_magic.dancing.naturally_unseen(state,target_key,actor_key):
            if alert:adjustments.append(("警觉：未见攻击者不提供优势",0))
            else:flags.add(1)
        if target_unseen or rules_exploration_magic.dancing.naturally_unseen(state,actor_key,target_key):flags.add(-1)
        if other&{"麻痹","束缚","震慑","昏迷","石化"} or "妖火" in other and not target_unseen:flags.add(1)
        if "擒抱者" in unit.get("feats",[]) and any(f["caster_id"]==actor_key for f in rules_conditions.origins(checks.actor(state,target_key),"擒抱")):flags.add(1)
        if "倒地" in other:flags.add(1 if attacks.distance(state,actor_key,target_key)<=5 else -1)
        if "倒地" in names:flags.add(-1)
        if names&{"束缚","中毒"}:flags.add(-1)
        if (1 in flags and defender.get("class_levels",{}).get("游荡者",0)>=18
                and "失能" not in rules_conditions.all_names(defender)):
            flags.discard(1)
            adjustments.append(("飘忽不定取消攻击优势",0))
    if save_ability=="dex" and "加速术" in names: flags.add(1)
    if save_ability=="dex" and "束缚" in names:flags.add(-1)
    if save_ability:
        if rules_restoration.protects_poison_save(unit,context):flags.add(1)
        if rules_recuperation.save_advantage(unit,context,state["minutes"]):flags.add(1)
        if save_ability=="dex" and unit.get("dodging") and rules_feat_support.awake(unit) and speed(unit)>0:flags.add(1)
        if save_ability=="dex" and context.get("single_target") and (shield:=rules_feat_support.shield_value(unit)):
            adjustments.append(("盾牌大师",shield))
        from engine.item_actions import magic_bonus
        bonus=magic_bonus(unit,"save")
        if bonus:adjustments.append(("已穿戴魔法物品",bonus))
    if attack or save_ability:
        for spell,direction in (("祝福术",1),("灾祸术",-1)):
            if spell in names and not (spell=="祝福术" and context.get("decline_bless")):adjustments.append((spell,direction*checks.dice(4)))
    one_shot_name="提升抗性" if save_ability else "神导术"
    if one_shot is True and not attack and one_shot_name in names and not context.get("passive"):
        adjustments.append(rules_d4.consume(state,actor_key,one_shot_name))
    return int(1 in flags)-int(-1 in flags),adjustments


def attach(state,op,out,key,spell,level,rank,dc,meta):
    if spell in rules_d4.REF:
        rules_d4.eligible(state,op,key,spell,rank)
        return rules_d4.attach(state,op,out,key,spell,rank,dc)
    ids=op.get("targets") or ([op["target"]] if op.get("target") else [])
    checks.require(isinstance(ids,list) and ids and len(set(ids))==len(ids),"需要列出不同的实际法术目标")
    limit=TARGETS[spell]+(rank-level if spell=="隐形术" else 0)
    checks.require(len(ids)<=limit,"法术目标数量超过本次环阶")
    data=re.match(r"(\d+)\s*尺",meta.get("distance",""))
    reach=int(data[1]) if data else 5
    for t in ids:
        c=checks.actor(state,t)
        checks.require(attacks.distance(state,rules_familiar.origin(key,op),t)<=reach,"目标在法术距离外")
        before=effect_names(c)
        c.setdefault("effects",[]).append({"name":spell,"source":spell,"until":checks.actor(state,key)["concentration_until"],
                                           "caster_id":key,"concentration":True})
        if spell=="加速术" and spell not in before and t in state["combat"].get("budgets",{}):
            budget=state["combat"]["budgets"][t]
            budget["haste"]=1
            budget["feet"]+=speed(c)//2
        refresh(c)
        out.append(f"{c['name']}受到{spell}。")


def try_shield(state,key,out):
    if key not in state["party"]: return
    c=checks.actor(state,key)
    if "护盾术" in effect_names(c) or not c.get("shield_policy"):return
    op={"actor":key,"spell":"护盾术"}
    # A reaction promised earlier can become unavailable before its trigger.
    try:casting.cast(copy.deepcopy(state),op,[],shield_trigger=True)
    except ValueError:return
    casting.cast(state,op,out,shield_trigger=True)
    c["shield_policy"]=False


def bind_rule_extensions(
    *, attacks_provider, book_actions_provider, casting_provider, rules_aid_provider,
    rules_beasts_provider, rules_charm_provider, rules_d4_provider, rules_dmg_options_provider,
    rules_familiar_provider, rules_feat_support_provider, rules_feats_provider,
    rules_hex_provider, rules_hiding_provider, rules_mage_hand_provider, rules_maneuvers_provider,
    rules_mobility_provider, rules_planar_provider, rules_rage_provider,
    rules_recuperation_provider, rules_restoration_provider, rules_tactical_cantrips_provider,
    rules_thoughts_provider, rules_web_provider, rules_wild_shape_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, book_actions, casting, rules_aid, rules_beasts, rules_charm, rules_d4
    global rules_dmg_options, rules_familiar, rules_feat_support, rules_feats, rules_hex
    global rules_hiding, rules_mage_hand, rules_maneuvers, rules_mobility, rules_planar
    global rules_rage, rules_recuperation, rules_restoration, rules_tactical_cantrips
    global rules_thoughts, rules_web, rules_wild_shape
    attacks = attacks_provider
    book_actions = book_actions_provider
    casting = casting_provider
    rules_aid = rules_aid_provider
    rules_beasts = rules_beasts_provider
    rules_charm = rules_charm_provider
    rules_d4 = rules_d4_provider
    rules_dmg_options = rules_dmg_options_provider
    rules_familiar = rules_familiar_provider
    rules_feat_support = rules_feat_support_provider
    rules_feats = rules_feats_provider
    rules_hex = rules_hex_provider
    rules_hiding = rules_hiding_provider
    rules_mage_hand = rules_mage_hand_provider
    rules_maneuvers = rules_maneuvers_provider
    rules_mobility = rules_mobility_provider
    rules_planar = rules_planar_provider
    rules_rage = rules_rage_provider
    rules_recuperation = rules_recuperation_provider
    rules_restoration = rules_restoration_provider
    rules_tactical_cantrips = rules_tactical_cantrips_provider
    rules_thoughts = rules_thoughts_provider
    rules_web = rules_web_provider
    rules_wild_shape = rules_wild_shape_provider
