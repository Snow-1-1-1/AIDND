"""Heroism and Armor of Agathys, PHB 250/215. Temporary HP retain their source."""
from engine import checks
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
import math
import re

HERO="英雄气概"
ARMOR="艾嘉西斯之铠"
REF={HERO:"phb:r250-1529",ARMOR:"phb:r215-422"}
SUMMARY={HERO:"自愿接触目标免疫恐慌，每回合开始按施法调整值补充临时生命；升环增加目标，专注终止时收回本来源余值。",
         ARMOR:"自身每环五点临时生命；仍持有本来源临时生命时，近战命中者受相同基准冷冻伤害；持续一小时。"}
SCHEMA="英雄气概 cast 必填 target 或 targets，触及且自愿；除自己外逐人传 willing_targets:[实际已同意的角色ID]，每环可选一名。英雄气概在目标回合开始才补临时生命。艾嘉西斯之铠只以自己为目标，近战命中时自动反伤。均可传 temp_hp_choice:keep/replace，英雄气概也支持 temp_hp_choices:{ID:keep/replace} 指定各人取舍。\n"


def empowered(card):
    return [fx for fx in card.get("effects",[]) if fx.get("heroism")]


def verify_willing(s,op,request,scene,spell=HERO):
    """An NPC's consent is a witnessed decision, not an assertion in the cast."""
    for who in checks.names(op.get("willing_targets",[]),"自愿目标"):
        card=checks.actor(s,who);name=card["name"]
        denial=r"拒绝|不愿(?:意)?|不同意|不肯"
        assent=r"同意|愿意|答应|点头(?:应允|答应|同意)|主动(?:伸出|递出)"
        denies=re.escape(name)+r"[^。；！？]{0,14}(?:"+denial+r")"
        checks.require(not re.search(denies,request.splitlines()[-1]),f"{name}已拒绝，无法成为自愿目标。")
        if who not in s.get("enemies",{}):continue
        history=[row["text"] for row in (scene or {}).get("routes",[]) if isinstance(row.get("text"),str)]
        history.append((scene or {}).get("last_scene",""))
        spell_words=re.escape(spell)+(r"|勇气法术|接受.{0,6}施法" if spell==HERO else "")
        statements=[line for scene_text in history for line in re.split(r"[。！？；\n]",scene_text) if name in line and
                    re.search(spell_words,line) and re.search(assent+"|"+denial,line)]
        checks.require(statements and not re.search(denial,statements[-1]),f"请先取得{name}确实愿意接受这次{spell}的现场回应。")


def cast(s,op,out,key,name,rank,modifier,share):
    c=checks.actor(s,key)
    target=op.get("target");targets=op.get("targets")
    checks.require(target is None or targets is None,"请用一个目标或一份目标清单。")
    ids=checks.names(targets,"法术目标") if targets is not None else [target] if target else []
    checks.require(not any(k in op for k in ("damage","heal","condition","duration","minutes","amount","temp_hp","immunity")),"具体效果由法术与实际角色确定。")
    choice=op.get("temp_hp_choice")
    checks.require(choice in (None,"keep","replace"),"临时生命取舍应为 keep 或 replace。")
    if name==ARMOR:
        checks.require(ids in ([],[key]),"艾嘉西斯之铠只能以自身为目标。")
        for who,pick in [(key,choice)]+([(share,op.get("beast_temp_hp_choice"))] if share else []):
            card=checks.actor(s,who)
            if rules_effects.grant_temp_hp(s,who,5*rank,name,pick,s["minutes"]+60):
                fx=next(e for e in card["effects"] if e.get("grants_temp_hp"))
                fx.update(frost_damage=5*rank,caster_id=key,ref=REF[name])
            out.append(f"{card['name']}现有 {card.get('temp_hp',0)} 点临时生命（{card.get('temp_hp_source','无')}）。")
        return
    checks.require(1<=len(ids)<=rank,"英雄气概至少指定一名目标，每环至多一名。")
    agreed=op.get("willing_targets",[])
    checks.names(agreed,"自愿目标")
    checks.require(set(agreed)<=set(ids)|({share} if share else set()),"自愿目标须在本次目标清单内。")
    picks=op.get("temp_hp_choices",{})
    checks.require(isinstance(picks,dict) and set(picks)<=set(ids)|({share} if share else set()) and all(v in ("keep","replace") for v in picks.values()),"各目标取舍须对应本次目标。")
    share_with=share if share and (op.get("share") is True or share in agreed) else None
    for who in ids+([share_with] if share_with else []):
        card=checks.actor(s,who)
        checks.require(card["status"]=="alive" and (who==key or (who in agreed or who==share_with) and "昏迷" not in rules_conditions.all_names(card)) and op.get("willing") is not False,"英雄气概需要自愿的活生物。")
        if who not in (key,share_with):
            a,b=rules_divination.where(s,rules_familiar.origin(key,op)),rules_divination.where(s,who)
            checks.require(a is not None and b is not None and rules_exploration_magic.separation(a,b)<=5,"需要确认目标在同一地点、接触距离内。")
        card.setdefault("effects",[]).append({"name":name,"source":name,"ref":REF[HERO],"until":c["concentration_until"],"caster_id":key,
                    "concentration":True,"heroism":True,"amount":max(0,modifier),"choice":picks.get(who,choice),"pulse_at":s["minutes"]+0.1})
        out.append(f"{card['name']}免疫恐慌，从其下个回合开始获得 {max(0,modifier)} 点临时生命。")


def start(s,key):
    card=checks.actor(s,key);active=empowered(card)
    if not active or card.get("status")=="dead":return
    strongest=max(active,key=lambda fx:(fx["amount"],fx["until"]))
    if strongest["amount"] and rules_effects.grant_temp_hp(s,key,strongest["amount"],HERO,strongest["choice"],strongest["until"]):
        grant=next(e for e in card["effects"] if e.get("grants_temp_hp"))
        grant.update(caster_id=strongest["caster_id"],concentration=True,ref=REF[HERO])
    for fx in active:fx["pulse_at"]=s["minutes"]+0.1


def turn_start(s,key):
    start(s,key)
    pet=rules_beasts.pet_key(key)
    if pet in s["combat"]["budgets"]:start(s,pet)


def outside_rounds(s):
    if s["combat"].get("active"):return
    for key,card in rules_effects.all_units(s).items():
        due=[fx["pulse_at"] for fx in empowered(card) if fx["pulse_at"]<=s["minutes"]+1e-8]
        if due:
            start(s,key)
            deadline=min(due)
            next_pulse=deadline+(math.floor((s["minutes"]-deadline+1e-8)*10)+1)/10
            for fx in empowered(card):fx["pulse_at"]=next_pulse


def frost(card):
    if card.get("temp_hp_source")!=ARMOR or not card.get("temp_hp"):return 0
    return next((fx.get("frost_damage",0) for fx in card.get("effects",[]) if fx.get("grants_temp_hp") and fx["source"]==ARMOR),0)


def retaliate(s,attacker,wearer,amount,out):
    if not amount:return
    out.append(f"{ARMOR}在近战命中时反击，对{checks.actor(s,attacker)['name']}造成 {amount} 点冷冻伤害，按其抗性结算。")
    damage.harm(s,attacker,amount,out,wearer,damage_type="冷冻",spell=True)


def bind_rule_extensions(
    *, damage_provider, rules_beasts_provider, rules_familiar_provider,
):
    """Install domain providers during engine initialization."""
    global damage, rules_beasts, rules_familiar
    damage = damage_provider
    rules_beasts = rules_beasts_provider
    rules_familiar = rules_familiar_provider
