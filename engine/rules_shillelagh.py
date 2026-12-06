"""PHB 275. The enchantment belongs to one weapon while its caster holds it."""
from engine import rules_weapon_bond
from engine import characters
from engine import checks
from engine import rules_conditions
from engine import rules_divination
from engine import rules_exploration_magic
import re


NAME="橡棍术"
REF="phb:r275-1264"
SCHEMA=("橡棍术 cast(actor,spell:橡棍术,weapon:实际所持短棒或长棍的行囊名,weapon_hand:main/off)。"
        "对他人或未持握物品不能施法。随后普通近战 attack 可带 weapon_hand 和 shillelagh_ability:str或施法来源的真实属性。"
        "普通冒险行动中松手把已施术武器放到地上用 release_shillelagh(actor,weapon,weapon_hand)，收起/更换用 equip。")
HANDS={"main":"主手","off":"副手"}
ABILITIES={"str":"力量","dex":"敏捷","con":"体质","int":"智力","wis":"感知","cha":"魅力"}
MIST={"槲寄生","槲寄生枝","槲寄生枝条","一枝槲寄生"}
CLOVER={"三叶草叶","三叶草叶子","一片三叶草叶子"}
DRUID_FOCI={"槲寄生枝条","图腾","木质法杖","紫衫魔杖"}


def held(card,name):
    return (card.get("inventory",{}).get(name,0)>0 and
            characters.weapon_data(name).get("base") in {"短棒","长棍"})


def normalize(card,key,op):
    hands=card.get("hands",{})
    target=op.get("target")
    checks.require(not op.get("via_familiar") and not op.get("share") and not op.get("targets") and
              (target in (None,key) or target in hands.values()),"橡棍术只能施加在施法者手中实际持握的一根短棒或长棍上。")
    name=op.get("weapon") or (target if target!=key else None)
    subject=op.get("scene_subject")
    if subject:
        stated=re.sub(r"^(?:我(?:的)?|自己(?:的)?|手中(?:的)?|手上(?:的)?|手里(?:的)?)+","",str(subject))
        if stated=="木棒":stated="短棒"
        checks.require(stated in hands.values() and name in (None,stated),"指定物件不是施法者正在持握的那根目标武器。")
        name=stated
    hand=op.get("weapon_hand");checks.require(hand in (None,*HANDS),"请选择主手或副手。")
    choices=[(slot,item) for slot,item in hands.items() if held(card,item) and
             hand in (None,slot) and name in (None,item)]
    checks.require(len(choices)==1,"请指定手中一根实际持握的短棒或长棍；两手各持一根时请点明主手或副手。")
    hand,name=choices[0]
    return {**op,"target":None,"weapon_hand":hand,"weapon":name}


def materials(card,owner,item,focuses,declared=None):
    inv=card.get("inventory",{});hands=card["hands"]
    available={n for n in inv if inv[n]>0}
    eligible=set(focuses)
    if owner=="德鲁伊":eligible.update(DRUID_FOCI)
    if owner=="书之魔契":eligible.add("奥术法器")
    if declared:
        names=list(declared) if isinstance(declared,(list,dict)) else []
        checks.require(names and all(isinstance(n,str) and n in available for n in names),"明确指定的法术材料必须实际持有。")
        plants=set(names)-{n for n in names if held(card,n)}
        if plants and plants<=MIST|CLOVER:
            checks.require(bool(plants&MIST and plants&CLOVER) and "" in hands.values(),"使用原材料需同时拿得到槲寄生和三叶草叶。")
            return
        checks.require(len(plants)==1 and plants<=eligible|{"材料包"},"请指定书中的两种植物，或实际可用的材料包/法器。")
        item=next(iter(plants))
    checks.require(not item or item in available,"指定的施法用物不在行囊中。")
    if item and item not in eligible|{"材料包"} and item not in hands.values() and item not in MIST|CLOVER:
        raise ValueError("指定用物不是本次法术的材料或可用法器。")
    if item in MIST|CLOVER and item not in eligible:
        eligible.clear();available=available-{"材料包"}
    free="" in hands.values()
    if item in eligible|{"材料包"}:candidates={item}&available
    else:candidates=(eligible|{"材料包"})&available
    if any(free or n in hands.values() for n in candidates):return
    if free and available&MIST and available&CLOVER:return
    raise ValueError("需可持用的材料包、对应法器，或同时备有槲寄生和三叶草叶；目标武器必须仍握在手中。")


def current(card):
    return next((e for e in card.get("effects",[]) if e.get("name")==NAME and e.get("weapon") and
                 e.get("hand") in HANDS and e.get("ability") in ABILITIES),None)


def sync(card):
    fx=current(card)
    if fx and (card.get("hands",{}).get(fx["hand"])!=fx["weapon"] or not held(card,fx["weapon"])):
        card["effects"].remove(fx)


def regrip(card,old):
    fx=current(card)
    if not fx:return
    new=card["hands"];name=fx["weapon"]
    if card["inventory"].get(name)==1 and list(old.values()).count(name)==1 and list(new.values()).count(name)==1 and new.get(fx["hand"])!=name:
        fx["hand"]=next(slot for slot,n in new.items() if n==name)
    sync(card)


def cast(state,key,op,ability,out):
    c=checks.actor(state,key)
    c["effects"]=[e for e in c["effects"] if e.get("name")!=NAME]
    c["effects"].append(dict(name=NAME,source=REF,caster_id=key,weapon=op["weapon"],hand=op["weapon_hand"],
                            ability=ability,until=round(state["minutes"]+1,8)))
    out.append(f"{c['name']}使{HANDS[op['weapon_hand']]}的{op['weapon']}成为魔法武器，近战伤害骰为1d8，攻击和伤害可用{ABILITIES[ability]}或力量。一分钟后、再施放本术或松开这根武器时结束。")


def turn_spell(state,key,spell,level,action):
    """PHB 202: on the turn of the bonus-action spell only other action cantrips qualify."""
    fight=state["combat"]
    if not fight.get("active"):return
    card=checks.actor(state,key)
    if spell!=NAME and NAME not in card.get("spells",[]) and NAME not in card.get("gift_spells",{}):return
    spent=fight.setdefault("shillelagh_casting",{})
    stamp=[fight["round"],fight["index"]]
    prior=spent.get(key,{})
    if prior.get("turn")!=stamp:prior={"turn":stamp}
    restricted=level>0 or action!="action"
    if spell==NAME:
        checks.require(not prior.get("restricted"),"本回合先前的施法不符合「施法时间为1动作的戏法」条件，无法再以附赠动作施展橡棍术。")
        prior["shillelagh"]=True
    else:
        checks.require(not (prior.get("shillelagh") and restricted),"施放橡棍术的同一回合，其余法术只可选施法时间为1动作的戏法。")
        if restricted:prior["restricted"]=True
    spent[key]=prior


def for_attack(card,weapon,op,offhand=False):
    fx=current(card)
    if not fx or fx["weapon"]!=weapon or op.get("thrown") or not held(card,weapon):return None
    hand=op.get("weapon_hand") or ("off" if offhand else next((k for k in HANDS if card["hands"].get(k)==weapon),None))
    if hand!=fx["hand"] or card["hands"].get(hand)!=weapon:return None
    better=fx["ability"] if checks.mod(card,fx["ability"])>checks.mod(card,"str") else "str"
    ability=op.get("shillelagh_ability",better)
    checks.require(ability in ("str",fx["ability"]),"橡棍术的近战攻击只能选择力量或本次实际施法关键属性。")
    return ability


def declared_attack(state,op,text):
    """Retain a player's literal ability choice even when the general DM plans the attack."""
    if not text or op.get("op")!="attack":return op
    card=state["party"].get(op.get("actor","hero"),{})
    fx=current(card)
    if not fx or op.get("weapon",card.get("hands",{}).get("main"))!=fx["weapon"]:return op
    chosen=re.findall(r"(?:采用|改用|使用|用|以)(力量|感知|智力|魅力|施法关键属性)(?:来|进行|挥|劈|敲|砸|攻|作|替|掷|[，。\s]|$)",text)
    if len(set(chosen))!=1:return op
    ability=next((k for k,v in ABILITIES.items() if v==chosen[0]),fx["ability"])
    return {**op,"shillelagh_ability":ability}


def sheet(card,name):
    fx=current(card)
    if not fx or fx["weapon"]!=name or card["hands"].get(fx["hand"])!=name:return ""
    weapon=characters.weapon_data(name)
    prof=checks.proficiency(card)*int(attacks.weapon_proficient(card,weapon["base"],weapon["category"]))
    vals=[]
    for ability in dict.fromkeys((fx["ability"],"str")):
        mod=checks.mod(card,ability)+weapon["bonus"]
        vals.append(f"{ABILITIES[ability]}：命中{mod+prof:+}，伤害1d8{mod:+}")
    return f"橡棍术（{HANDS[fx['hand']]}）· 魔法近战 · "+ "；".join(vals)+"。上列为武器基础数值；战斗风格与现场调整另计。"


def drop(state,op,out):
    key=op.get("actor","hero");c=checks.actor(state,key);fx=current(c)
    checks.require(fx and fx["weapon"]==op.get("weapon") and fx["hand"]==op.get("weapon_hand",fx["hand"]),"请指定仍在手中且带有橡棍术的那一根武器。")
    checks.require(c.get("status")=="alive" and not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"当前无法主动放下武器。")
    if state["combat"].get("active"):
        checks.require(state["combat"]["order"][state["combat"]["index"]]==key,"请在本人的回合松手。")
    name=fx["weapon"];hand=fx["hand"]
    # Use the normal ground, bond, light and ownership handover paths.
    linked=rules_weapon_bond.grips(state,c).get(hand) if state.get("bond_weapons") else None
    c["hands"][hand]="";c["inventory"][name]-=1
    if not c["inventory"][name]:del c["inventory"][name]
    loc=state.get("scene_location","")
    row={"item":name,"quantity":1,"location":loc,"position":state["combat"].get("positions",{}).get(key),"owner":c["name"]}
    state.setdefault("ground_items",[]).append(row)
    rules_exploration_magic.dropped(state,key,name,row)
    if linked:rules_weapon_bond.dropped(state,c,row,[linked])
    rules_divination.transfer(state,c["id"],loc,name);sync(c);characters.recalc_ac(c)
    out.append(f"{c['name']}松手，将{name}放在脚边；橡棍术随即结束。")


def bind_rule_extensions(
    *, attacks_provider,
):
    """Install domain providers during engine initialization."""
    global attacks
    attacks = attacks_provider
