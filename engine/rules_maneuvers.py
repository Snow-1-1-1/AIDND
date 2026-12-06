"""Martial maneuvers use the weapon attack, position, sensory and initiative records."""
from engine import attacks
from engine import characters
from engine import checks
from engine import damage
from engine import initiative
from engine import rules_beasts
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_feat_support
from engine import rules_parry
from engine import rules_shillelagh
from engine import rules_spell_hits
from engine import rules_weapon_bond
import copy
import re

from engine import rules_precision as precision

DISARM="缴械攻击"
DISTRACT="扰乱打击"
GOAD="挑衅攻击"
LUNGE="突刺攻击"
MENACE="恐吓攻击"
PUSH="推撞攻击"
SWEEP="横扫攻击"
TRIP="摔绊攻击"
RALLY="鼓舞"
RIPOSTE="反击"
FOOTWORK="灵巧步法"
COMMAND="指挥官奇袭"
MANEUVERING="灵动攻击"
FEINT="诡诈攻击"
PARRY="格挡"
STRIKES={DISARM,DISTRACT,GOAD,LUNGE,MENACE,PUSH,SWEEP,TRIP,RIPOSTE,MANEUVERING}
SUPPORTED=STRIKES|{RALLY,FOOTWORK,COMMAND,FEINT,PARRY}
SAVE={DISARM:"str",GOAD:"wis",MENACE:"wis",PUSH:"str",TRIP:"str"}
SCHEMA="""战技使用实际已学选项。武器attack.maneuver支持缴械攻击(item为敌方已持物)、扰乱打击、挑衅攻击、突刺攻击、灵动攻击(ally盟友)、恐吓攻击、推撞攻击(push_feet最多15)、横扫攻击(secondary另一生物)、摔绊攻击、反击(action:reaction)。命中才花骰的战技可随攻击预先声明；突刺/反击在掷攻击骰前花。move.maneuver=灵巧步法仅移动期间加AC。maneuver(name:鼓舞/指挥官奇袭,target:盟友)。指挥官放弃一次攻击并用附赠动作；灵动或指挥给盟友一次立即反应选项，下一步maneuver_response(actor:盟友,use:true/false,feet:有符号尺数 或 target与weapon)。由受益者选择。通用maneuver_pool:class/feat、dc_ability:str/dex。每击只用一技；不得再另扣资源、加伤害或施加同一状态。"""
SCHEMA+="诡诈攻击用maneuver(name:诡诈攻击,target:5尺内生物)，先用附赠动作，下一击另行attack或以攻击检定施法。"
SCHEMA+="反击也可提前以maneuver(name:反击,mode:reserve,target:指定攻击者,weapon:已持近战武器)预定，mode:cancel可撤回；只在该攻击者近战失手时触发。"


def guard(state,ops,request):
    for op in ops:
        if op.get("op")=="maneuver_response" and request is not None:
            who=op.get("actor","hero")
            checks.require(who=="hero" or checks.actor(state,who)["name"] in request,"请由实际受邀的盟友决定是否使用反应。")
            if op.get("use"):checks.require(bool(re.search("接受|响应|同意|使用反应|用反应",request)),"盟友使用反应需要明确同意。")
        name=op.get("maneuver") or (op.get("name") if op.get("op")=="maneuver" else None)
        if op.get("op") in ("feature","effect","ruling","book_binding") and op.get("name") in SUPPORTED:
            raise ValueError("此战技必须通过实际攻击、移动或鼓舞操作结算。")
        if not name or name==precision.NAME:continue
        kind=op.get("op")
        checks.require(isinstance(name,str) and name in SUPPORTED,"该战技尚需依据原文按现场条件裁定。")
        checks.require(not op.get("precision") and not op.get("maneuvers"),"每次攻击只能应用一种战技。")
        checks.require(kind=="attack" and name in STRIKES or kind=="move" and name==FOOTWORK or kind=="maneuver" and name in {RALLY,COMMAND,FEINT,RIPOSTE,PARRY},"战技与本次行动触发不符。")
        checks.require(not any(o.get("op")=="resource" and o.get("name") in (precision.CLASS_POOL,precision.FEAT_POOL) for o in ops),"该战技在触发时自动消耗卓越骰。")
        for other in ops:
            if other is op or other.get("op") not in ("check","ruling","effect","book_binding","feature"):continue
            redundant=other.get("name") in {name,"战技专家","卓越战技"} or name in str(other.get("reason",""))
            source=other.get("source","")
            if isinstance(source,str) and source.startswith(("phb:p74","phb:p73-s4","phb:p168-s2")):redundant=True
            if op.get("target") and other.get("target")==op["target"] and name in {MENACE,TRIP} and other.get("name")==("恐慌" if name==MENACE else "倒地"):redundant=True
            checks.require(not redundant,"战技的豁免、伤害与后果由同一次实际攻击结算，请勿另记。")
        if request is not None and op.get("actor","hero") in state["party"]:
            checks.require(name in request and not re.search(r"(?:不用|不使用|不要|不发动|不施展).{0,4}"+name,request),"使用战技需要玩家主动选择。")
            if chosen:=precision.named_pool(request):checks.require(op.get("maneuver_pool")==chosen,"请使用玩家指定的卓越骰来源。")
            elif op.get("maneuver_pool") and len(precision.available(checks.actor(state,op.get("actor","hero")),name))>1:
                raise ValueError("请由玩家选择本次卓越骰来源。")
    if any(op.get("maneuvers") for op in ops):raise ValueError("请在对应攻击上指定一项战技。")


def stock(s,op,spend=False):
    c=checks.actor(s,op.get("actor","hero"))
    name=op.get("maneuver") or op["name"]
    resource,size=precision.pool(c,op.get("maneuver_pool"),name)
    if spend:c["resources"][resource]["remaining"]-=1
    return size


def real_positions(s,*keys):
    combat=s["combat"]
    checks.require(combat.get("active") and all(k in combat["budgets"] and k in combat["positions"] for k in keys),"战技需要实际先攻、参战者和位置。")
    return combat["positions"]


def disarmable(card,item):
    if not item:return False
    if item in card.get("hands",{}).values():
        return card["inventory"].get(item,0)>0 and not (card.get("shield") and characters.enchanted(item,{"盾牌","木盾"})[0])
    return bool(card.get("species") and item==card.get("last_held_weapon") and characters.weapon_data(item) and
                (item not in card.get("disarmed_weapons",[]) or card.get("inventory",{}).get(item,0)>0))


def disarm(s,key,item,out):
    c=checks.actor(s,key)
    if not disarmable(c,item):return  # A knockout can already have dropped it.
    if rules_weapon_bond.protected(s,key,item):
        out.append(f"{c['name']}的武器联结使{item}仍握在手中。")
        return
    slot=next((k for k,v in c.get("hands",{}).items() if v==item),None)
    linked=rules_weapon_bond.grips(s,c).get(slot) if s.get("bond_weapons") else None
    inventory=c.setdefault("inventory",{})
    if inventory.get(item):
        inventory[item]-=1
        if not inventory[item]:inventory.pop(item)
    if item in c.get("hands",{}).values():
        slot=next(k for k,v in c["hands"].items() if v==item)
        c["hands"][slot]=""
        rules_shillelagh.sync(c)
        characters.recalc_ac(c)
    else:
        disarmed=c.setdefault("disarmed_weapons",[])
        if item not in disarmed:disarmed.append(item)
        c.pop("last_held_weapon",None)
    loc=s.get("scene_location","")
    row={"item":item,"quantity":1,"location":loc,"position":s["combat"]["positions"][key],"owner":c["name"]}
    s.setdefault("ground_items",[]).append(row)
    if linked:rules_weapon_bond.dropped(s,c,row,[linked])
    rules_exploration_magic.dropped(s,key,item,row)
    rules_divination.transfer(s,c["id"],loc,item)
    out.append(f"{c['name']}失手，{item}落在脚边。")


def prepare(s,op,melee,reach,out):
    """Returns extra reach on this single strike. Pre-roll maneuvers pay here."""
    name=op.get("maneuver")
    if name not in STRIKES:return 0
    a,b=op.get("actor","hero"),op["target"]
    pos=real_positions(s,a,b)
    checks.require(a!=b,"须指定另一生物。")
    stock(s,op)
    if name==MANEUVERING:eligible_ally(s,a,op.get("ally"))
    if name in SAVE:checks.require(op.get("dc_ability") in (None,"str","dex"),"战技DC只能使用力量或敏捷。")
    if name==DISARM:checks.require(disarmable(checks.actor(s,b),op.get("item")),"须指定对方实际持握的一件可丢弃物品。")
    if name==PUSH:
        feet=checks.integer(op.get("push_feet",15),0,15,"推离尺数")
        checks.require(not feet or pos[a]!=pos[b],"同一坐标无法确定远离的方向。")
    if name==SWEEP:
        other=op.get("secondary")
        real_positions(s,other)
        checks.require(melee and other not in (a,b) and attacks.distance(s,b,other)<=5 and attacks.distance(s,a,other)<=reach and
                  checks.actor(s,other)["status"] not in ("escaped","dead"),"横扫需要不同且在武器触及内、距原目标至多5尺的生物。")
        rules_conditions.check_hostility(s,a,[other])
    if name==LUNGE:
        checks.require(melee and rules_beasts.on_turn(s,a),"突刺只适用于本人回合的一次近战武器攻击。")
        op["_spent_size"]=stock(s,op,True)
        out.append("突刺攻击消耗一枚卓越骰，本次触及增加5尺。")
        return 5
    if name==RIPOSTE:
        checks.require(melee and op.get("action")=="reaction" and riposte_trigger(s,a,b),"反击须有对方刚刚未命中的近战攻击，并使用自己的反应。")
        op["_spent_size"]=stock(s,op,True)
        out.append("反击消耗一枚卓越骰。")
    return 0


def riposte_trigger(s,a,b):
    if s["combat"].get("melee_miss")==[b,a]:return True
    event=s["combat"].get("reaction_event",{})
    return event.get("kind")=="attack" and event.get("melee") and event.get("hit") is False and event.get("actor")==b and event.get("target")==a


def on_hit(s,op,critical,out,has_damage=True):
    name=op.get("maneuver")
    if name not in STRIKES:return 0
    # The attack local stores the die size of pre-paid maneuvers even if it was the last die.
    size=op.get("_spent_size") if name in (LUNGE,RIPOSTE) else stock(s,op,True)
    if name==SWEEP:
        op["_sweep_size"]=size
        return 0
    return attacks.damage_roll(s,f"1d{size}",out,name+"卓越骰",critical) if has_damage else 0


def apply_hit(s,op,roll,face,critical_at,dmg_type,magical,out):
    name=op.get("maneuver")
    if name not in STRIKES:return
    a,b=op.get("actor","hero"),op["target"]
    hero,unit=checks.actor(s,a),checks.actor(s,b)
    if name==MANEUVERING:
        offer(s,a,op["ally"],name,out,enemy=b)
        return
    if name==SWEEP:
        t=op["secondary"];other=checks.actor(s,t)
        checks.require(roll and "total" in roll,"横扫必须沿用此次实际武器攻击的骰据。")
        if face>=critical_at or face!=1 and roll["total"]>=other["ac"]:
            amount=attacks.damage_roll(s,f"1d{op['_sweep_size']}",out,name+"卓越骰")
            damage.harm(s,t,amount,out,a,damage_type=dmg_type,nonmagical_weapon=not magical,weapon_attack=True)
        else:out.append(f"原攻击总值{roll['total']}未能命中{other['name']}。")
        return
    if unit["status"] in ("dead","escaped"):return
    if name==DISTRACT:
        rules_spell_hits.add(s,a,b,name,a,"start",out)
        return
    if name not in SAVE:return
    if name in (PUSH,TRIP) and rules_feat_support.size(unit)>rules_feat_support.SIZE.index("大型"):
        out.append(f"{unit['name']}的体型超过大型，未受{name}的位移或击倒效果。")
        return
    ability=SAVE[name]
    dc_stat=op.get("dc_ability") or max(("str","dex"),key=lambda stat:checks.mod(hero,stat))
    dc=8+checks.proficiency(hero)+checks.mod(hero,dc_stat)
    bonus=checks.save_bonus(s,b,ability)
    passed,_=checks.d20(s,out,f"{unit['name']}抵抗{name}的{'力量' if ability=='str' else '感知'}豁免",bonus,dc,actor_key=b,save_ability=ability)
    if passed:return
    if name==PUSH:
        pos=s["combat"]["positions"]
        rules_conditions.move(s,b,{"feet":(1 if pos[b]>pos[a] else -1)*op.get("push_feet",15)},out,forced=True)
    elif name==TRIP:
        rules_conditions.apply_condition(s,b,"倒地",{"origin":a,"source":name},out)
        if "倒地" in rules_conditions.all_names(unit):out.append(f"{unit['name']}被击倒在地。")
    elif name==DISARM:disarm(s,b,op["item"],out)
    elif name==GOAD:rules_spell_hits.add(s,a,b,name,a,"end",out)
    elif name==MENACE:
        if rules_spell_hits.immunity(unit,"恐慌"):out.append(f"{unit['name']}免疫恐慌。")
        else:rules_spell_hits.add(s,a,b,"恐慌",a,"end",out)


def attack_flags(s,a,b,context):
    flags=set()
    unit=checks.actor(s,a);target=checks.actor(s,b)
    combat=s["combat"]
    combat.pop("feint_roll",None)
    feint=next((fx for fx in unit.get("effects",[]) if fx["name"]==FEINT and fx.get("target")==b),None)
    if feint:
        checks.require(not context.get("maneuver") and not context.get("precision") and not context.get("_commanded"),"每次攻击只能应用一种战技。")
        flags.add(1)
        combat["feint_roll"]={"actor":a,"target":b,"size":feint["size"]}
        rules_effects.remove(s,a,lambda fx:fx is feint)
    distraction=[fx for fx in target.get("effects",[]) if fx["name"]==DISTRACT and fx.get("caster_id")!=a]
    if distraction:
        flags.add(1)
        rules_effects.remove(s,b,lambda fx:fx in distraction)
    if any(fx["name"]==GOAD and fx.get("caster_id")!=b for fx in unit.get("effects",[])):flags.add(-1)
    return flags


def eligible_ally(s,a,b):
    real_positions(s,a,b)
    c,target=checks.actor(s,a),checks.actor(s,b)
    checks.require(a!=b and rules_feat_support.friendly(s,a)==rules_feat_support.friendly(s,b) and target["status"]!="dead","须选择另一名仍在场的盟友。")
    names=rules_effects.effect_names(target)
    sees=not bool(names&{"目盲","昏迷"}) and not rules_exploration_magic.dark_line(s,b,a) and not (rules_effects.effect_names(c)&{"隐形术","高等隐形术","隐形"} and "妖火" not in rules_effects.effect_names(c))
    hears=not bool(names&{"耳聋","昏迷","沉默术"}) and "沉默术" not in rules_effects.effect_names(c)
    checks.require(sees or hears,"目标需要能够看见你或听见你的声音。")
    return target


def offer(s,a,ally,name,out,**fields):
    combat=s["combat"]
    if not rules_feat_support.awake(checks.actor(s,ally)) or not initiative.turn_budget(s,ally)["reaction"]:
        out.append(f"{checks.actor(s,ally)['name']}当前无法执行反应。")
        return
    combat["maneuver_offer"]={"name":name,"actor":ally,"from":a,**fields}
    action="立即移动至多半速" if name==MANEUVERING else "立即以武器攻击"
    out.append(f"{checks.actor(s,ally)['name']}可用反应{action}，也可以放弃。")


def operate(s,op,out):
    if op.get("name")==PARRY:return rules_parry.reserve(s,op,out)
    checks.require(op.get("name") in (RALLY,FEINT,COMMAND,RIPOSTE),"请选择本次实际发动的战技。")
    a,b=op.get("actor","hero"),op.get("target")
    c=checks.actor(s,a)
    if op["name"]==RIPOSTE:
        policies=s["combat"].setdefault("riposte_reserves",{})
        if op.get("mode")=="cancel":
            checks.require(a in policies,"没有已预定的反击。");policies.pop(a)
            out.append(f"{c['name']}取消预定反击。");return
        checks.require(op.get("mode")=="reserve","请选择预定或取消反击。")
        real_positions(s,a,b);checks.require(a!=b,"请指定其他生物。")
        stock(s,op)
        weapon=op.get("weapon") or c.get("hands",{}).get("main") or "徒手"
        checks.require(weapon=="徒手" or weapon in c.get("hands",{}).values() and "近战" in characters.weapon_data(weapon).get("category",""),"请指定当前持握的近战武器。")
        policies[a]={"target":b,"weapon":weapon,"pool":op.get("maneuver_pool")}
        out.append(f"{c['name']}预定在{checks.actor(s,b)['name']}下次近战攻击自己未命中时反击。")
        return
    if op["name"]==FEINT:
        real_positions(s,a,b)
        checks.require(a!=b and checks.actor(s,b)["status"] not in ("escaped","dead") and attacks.distance(s,a,b)<=5,"诡诈攻击须指定5尺内另一生物。")
        rules_conditions.check_hostility(s,a,[b])
        initiative.spend(s,a,"bonus");size=stock(s,op,True)
        rules_spell_hits.add(s,a,a,FEINT,a,"end",out)
        c["effects"][-1].update(target=b,size=size,skip_edge=0)
        out.append(f"本回合对{checks.actor(s,b)['name']}的下一次攻击检定具有优势。")
        return
    target=eligible_ally(s,a,b)
    if op["name"]==COMMAND:
        checks.require(rules_beasts.on_turn(s,a),"须在本人回合放弃攻击并指挥。")
        attacks.spend_attack(s,a,{"op":"attack"},sacrifice=True)
        initiative.spend(s,a,"bonus")
        size=stock(s,op,True)
        out.append(f"{c['name']}放弃一次攻击并使用附赠动作指挥。")
        offer(s,a,b,COMMAND,out,size=size)
        return
    initiative.spend(s,a,"bonus");size=stock(s,op,True)
    amount=max(0,attacks.damage_roll(s,f"1d{size}",out,RALLY+"卓越骰")+checks.mod(c,"cha"))
    rules_effects.grant_temp_hp(s,b,amount,RALLY,op.get("temp_hp_choice"))
    out.append(f"{target['name']}目前有{target.get('temp_hp',0)}点临时生命值。")


def respond(s,op,out):
    combat=s["combat"];a=op.get("actor","hero")
    event=combat.get("maneuver_offer")
    checks.require(event and a==event["actor"] and type(op.get("use")) is bool,"没有该角色可立即响应的战技。")
    combat.pop("maneuver_offer")
    if not op["use"]:
        out.append(f"{checks.actor(s,a)['name']}放弃这次战技反应。")
        return
    if event["name"]==COMMAND:
        t=op.get("target");real_positions(s,a,t)
        checks.require(a!=t,"请指定另一名现场目标。")
        strike={"op":"attack","actor":a,"target":t,"weapon":op.get("weapon"),"action":"reaction"}
        attacks.attack(s,strike,out,command_die=event["size"])
        return
    feet=checks.integer(op.get("feet"),-10000,10000,"反应位移")
    checks.require(feet,"须给出有方向的位移。")
    initiative.spend(s,a,"reaction")
    b=initiative.turn_budget(s,a);prior={k:b.get(k) for k in ("feet","last_move","disengaged","mobile_targets","dashed")}
    b.update(feet=rules_effects.speed(checks.actor(s,a))//2,disengaged=False,dashed=False,mobile_targets=[event["enemy"]])
    try:rules_conditions.move(s,a,{"feet":feet,"difficult":bool(op.get("difficult"))},out,reaction=True)
    finally:
        budget=initiative.turn_budget(s,a)
        for k,v in prior.items():
            if v is None:budget.pop(k,None)
            else:budget[k]=v


def move(s,op,out):
    a=op.get("actor","hero");real_positions(s,a)
    checks.require(op.get("feet") and rules_beasts.on_turn(s,a),"灵巧步法须在本人实际移动时使用。")
    amount=attacks.damage_roll(s,f"1d{stock(s,op,True)}",out,FOOTWORK+"卓越骰")
    s["combat"]["footwork"]={"actor":a,"ac":amount}
    try:rules_conditions.move(s,a,op,out)
    finally:
        s["combat"].pop("footwork",None)
    out.append("本次移动结束，灵巧步法的护甲加值到期。")


def feint_damage(s,a,b,critical,out):
    event=s["combat"].get("feint_roll")
    if not event or event["actor"]!=a or event["target"]!=b:return 0
    s["combat"].pop("feint_roll")
    return attacks.damage_roll(s,f"1d{event['size']}",out,FEINT+"卓越骰",critical)


def prepared_riposte(s,attacker,target,out):
    """The defender authorized this reaction before the NPC started its turn."""
    policy=s["combat"].get("riposte_reserves",{}).get(target)
    if not policy or policy["target"]!=attacker or not riposte_trigger(s,target,attacker):return
    trial=copy.deepcopy(s);trial["combat"]["riposte_reserves"].pop(target)
    op={"op":"attack","actor":target,"target":attacker,"action":"reaction","maneuver":RIPOSTE,
        "weapon":policy["weapon"],"maneuver_pool":policy["pool"]}
    log=[]
    try:attacks.attack(trial,op,log)
    except ValueError as exc:
        s["combat"]["riposte_reserves"].pop(target)
        out.append(f"本次反击未能执行：{exc}。");return
    s.clear();s.update(trial);out.extend(log)


def evidence(card,name):
    from books import library
    from engine.rules_paths import MANEUVERS
    page=library.read("phb:p74")
    body=page["text"]
    start=body.index(name+" ")
    end=min((i for other in [*MANEUVERS,"奥法骑士"] if (i:=body.find(other+" ",start+len(name)))>start),default=len(body))
    refs=[page,library.read(precision.CLASS_SOURCE)]
    if "战技专家" in card.get("feats",[]):refs.append(library.read(precision.FEAT_SOURCE))
    proof=[{"id":h["id"],"title":h["title"],"quote":(body[start:end].strip() if h is page else h["text"][:350])} for h in refs]
    return refs,proof


def checkpoint(text,state,world):
    """Execute a single unambiguous, explicitly named battle action; leave compound requests to the DM."""
    if not state["combat"].get("active") or not (hero:=state["party"].get("hero")):return None
    if pending:=state.get("parry_pending"):
        key=pending["question"]["defender"];choose=rules_parry.answer(text)
        if choose is None:
            refs,proof=evidence(checks.actor(state,key),PARRY)
            return {"state":state,"world":world,"recall":"","sources":refs,"evidence":proof,"plan":{"ops":[]},"rolls":[],"outcomes":[],"fixed_reply":rules_parry.prompt(state,pending)}
        return receipt(state,world,text,{"op":"parry_decision","actor":key,"use":choose},PARRY,checks.actor(state,key))
    event=state["combat"].get("maneuver_offer")
    if event and (event["actor"]=="hero" or checks.actor(state,event["actor"])["name"] in text) and re.search(r"接受|响应|同意|使用反应|用反应|放弃(?:这次|此次|本次)?反应",text):
        allowed=not bool(re.search(r"放弃|不接受|不响应|不同意|不用反应",text))
        op={"op":"maneuver_response","actor":event["actor"],"use":allowed}
        if allowed and event["name"]==COMMAND:
            targets=[k for k in state["combat"]["actors"] if k!=event["actor"] and checks.actor(state,k)["name"] in text and not checks.actor(state,k).get("concealed")]
            if len(targets)!=1:return None
            op["target"]=targets[0]
            weapons=[w for w in rules_catalog.tables()[1] if w in text]
            if len(weapons)>1:return None
            if weapons:op["weapon"]=weapons[0]
        elif allowed:
            delta=re.search(r"(向前|向后|前进|后退|往前|往后)(?:移动|走|跑)?\s*(\d+)\s*尺",text)
            if not delta:return None
            op["feet"]=(-1 if "后" in delta[1] else 1)*int(delta[2])
        return receipt(state,world,text,op,event["name"],checks.actor(state,event["from"]))
    names=[m for m in SUPPORTED if m in text]
    if len(names)!=1:return None
    name=names[0]
    if name==PARRY:
        if not re.search("格挡.{0,15}(?:决定|询问)|(?:预定|预留|自动|下次|下一次|事先|先看|取消|撤回).{0,38}格挡",text) or re.search(r"不用格挡|不要格挡|不使用格挡|如何|请问|能否|[?？]",text):return None
        op={"op":"maneuver","name":name,"mode":"cancel" if re.search("取消|撤回",text) else "ask" if re.search("询问|先看|再决定|先问|选择|先告诉",text) else "auto"}
        named=[k for k in state["combat"]["actors"] if k!="hero" and not checks.actor(state,k).get("concealed") and checks.actor(state,k)["name"] in text]
        if len(named)>1:return None
        if named:op["target"]=named[0]
        if choice:=precision.named_pool(text):op["maneuver_pool"]=choice
        return receipt(state,world,text,op,PARRY,hero)
    if name==RIPOSTE and re.search("取消|撤回",text):
        return receipt(state,world,text,{"op":"maneuver","name":name,"mode":"cancel"},name,hero)
    if re.search(r"请问|怎么用|如何|能不能|能否|什么时候|[?？]|规则|假设|下回合|然后|如果我|不(?:想|用|要|使用)|(?:优势|劣势|偷袭|非致命|借机|蓄力)|还是|先看|再决定",text):return None
    if name in (RALLY,RIPOSTE) and not re.search(r"(?:我|现在|发动|使用|用|施展|打出|进行)",text):return None
    if name in (RALLY,RIPOSTE) and not re.search(r"卓越骰|战技|职业骰|专长骰",text):
        choices=hero.get("choices",{})
        if name not in [*choices.get("战技",[]),*choices.get("专长·战技专家",{}).get("maneuvers",[])]:return None
    units=rules_effects.all_units(state)
    named=[k for k in state["combat"]["actors"] if k!="hero" and not units[k].get("concealed") and units[k]["name"] in text]
    if name==FOOTWORK:
        step=re.search(r"(向前|向后|前进|后退|往前|往后)(?:移动|走|跑)?\s*(\d+)\s*尺",text)
        if not step or named:return None
        op={"op":"move","maneuver":name,"feet":(-1 if "后" in step[1] else 1)*int(step[2])}
    elif name in (RALLY,COMMAND,FEINT):
        if len(named)!=1:return None
        op={"op":"maneuver","name":name,"target":named[0]}
    else:
        if len(named)!=(2 if name in (SWEEP,MANEUVERING) else 1):return None
        named.sort(key=lambda k:text.index(units[k]["name"]))
        op={"op":"attack","target":named[0],"maneuver":name}
        if name==SWEEP:op["secondary"]=named[1]
        if name==MANEUVERING:
            allies=[k for k in named if rules_feat_support.friendly(state,k)]
            if len(allies)!=1:return None
            op.update(ally=allies[0],target=next(k for k in named if k!=allies[0]))
        if name==RIPOSTE:op["action"]="reaction"
        if name==PUSH and (step:=re.search(r"(?:推开|推离|推远|推走|推动|推后|推它|推他)(?:最多|至多)?\s*(\d+)\s*尺",text)):op["push_feet"]=int(step[1])
        choices=set(filter(None,hero.get("hands",{}).values()))
        if "徒手" in text:choices.add("徒手")
        declared=[w for w in rules_catalog.tables()[1] if w in text]
        if name==DISARM:
            target=units[named[0]]
            held=set(filter(None,[*target.get("hands",{}).values(),target.get("last_held_weapon")]))
            chosen=[it for it in held if it in text]
            if len(chosen)!=1:return None
            op["item"]=chosen[0]
            declared=[w for w in declared if w!=chosen[0] or "用"+w in text]
        if len(declared)>1 or declared and declared[0] not in choices:return None
        if declared:op["weapon"]=declared[0]
        if "徒手" in text:op["weapon"]="徒手"
        if name==RIPOSTE and re.search(r"预定|预留|下一次|下次",text):
            op.pop("action");op.pop("maneuver");op.update(op="maneuver",name=name,mode="reserve")
    if choice:=precision.named_pool(text):op["maneuver_pool"]=choice
    if re.search(r"(?:用|选|以)力量(?:算|计算|决定|作为|确定)?(?:战技)?(?:DC|难度|豁免)",text,re.I):op["dc_ability"]="str"
    if re.search(r"(?:用|选|以)敏捷(?:算|计算|决定|作为|确定)?(?:战技)?(?:DC|难度|豁免)",text,re.I):op["dc_ability"]="dex"
    return receipt(state,world,text,op,name,hero)


def receipt(state,world,text,op,name,source_card):
    refs,proof=evidence(source_card,name)
    base={"state":state,"world":world,"sources":refs,"evidence":proof,"recall":"","outcomes":[],"rolls":[],"plan":{"ops":[]}}
    n=len(state["rolls"])
    try:out=transactions.apply(state,[op],refs,user_request=text)
    except ValueError as e:return {**base,"fixed_reply":str(e)}
    msg="\n".join(out)
    plan={"ops":[op],"citations":[h["id"] for h in refs],"verified":proof,"intrinsic_time_only":True,
          "road_scene":{"observations":msg,"location":world["location"],"minutes":0,"canonical_scene":True,
                        "trail_witnesses":{"hero":state["party"]["hero"]["id"]},"memories":[{"kind":"event","topic":name,"text":msg,
                         "witness":msg,"source":"现场","audience":"hero"}]}}
    return {**base,"plan":plan,"outcomes":out,"rolls":state["rolls"][n:]}


def bind_rule_extensions(
    *, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global transactions
    transactions = transactions_provider
