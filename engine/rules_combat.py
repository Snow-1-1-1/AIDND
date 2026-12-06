"""Class and feat riders for ordinary weapon attacks."""
from engine import attacks
from engine import characters
from engine import checks
from engine import damage
from engine import rules_effects
from engine import rules_spell_hits
from engine import rules_build as build
from books.catalog import tables


def adjustments(state,op,weapon,adv):
    key=op.get("actor","hero");c=checks.actor(state,key)
    if key not in state["party"]:return 0,0
    w=characters.weapon_data(weapon)
    if op.get("power_attack"):
        melee=not op.get("thrown") and "近战" in w.get("category","") and "重型" in w.get("traits","") and "巨武器大师" in c["feats"]
        ranged="远程" in w.get("category","") and "神射手" in c["feats"]
        checks.require((melee or ranged) and attacks.weapon_proficient(c,w["base"],w["category"]),"强攻需要相应专长和熟练武器")
        return -5,10
    return 0,0


def once(state,key,feature):
    combat=state["combat"]
    if not combat.get("active"):return True
    marker=f"{combat['round']}-{combat['index']}"
    log=combat.setdefault("used_per_turn",{});tag=key+":"+feature
    if log.get(tag)==marker:return False
    log[tag]=marker
    return True


def physical_riders(state,op,weapon,adv,critical,out):
    key=op.get("actor","hero");t=op["target"];c=checks.actor(state,key);v=checks.actor(state,t)
    if key not in state["party"]:return 0
    levels=c["class_levels"];w=characters.weapon_data(weapon)
    feat=levels.get("游荡者",0)
    assist=state["combat"].get("active") and any(k!=key and k in state["combat"].get("actors",[]) and a["status"]=="alive" and not rules_effects.effect_names(a)&rules_effects.INCAPACITATED and attacks.distance(state,k,t)<=5 for k,a in state["party"].items())
    dmg=0
    if feat and op.get("sneak",True) and adv>=0 and (adv>0 or assist) and ("灵巧" in w.get("traits","") or "远程" in w.get("category","")) and once(state,key,"偷袭"):
        dmg=attacks.damage_roll(state,f"{(feat+1)//2}d6",out,"偷袭",critical)
    if "巨像屠夫" in c["choices"].get("猎物",[]) and v["hp"]<v["max_hp"] and once(state,key,"巨像屠夫"):
        dmg+=attacks.damage_roll(state,"1d8",out,"巨像屠夫",critical)
    return dmg


def radiant_rider(state,op,weapon,out,critical):
    key=op.get("actor","hero");t=op["target"];c=checks.actor(state,key)
    if key not in state["party"]:return
    paladin=c["class_levels"].get("圣武士",0);w=characters.weapon_data(weapon)
    level=op.get("smite_rank")
    if not level and paladin<11:return
    if "近战" not in w.get("category","") or op.get("thrown"):
        checks.require(not level,"至圣斩需要近战武器命中")
        return
    ndice=int(paladin>=11)
    if level:
        checks.require(paladin>=2,"尚未取得至圣斩")
        rank=build.spend_slot(c,1,{"rank":level,"pact":op.get("pact",False)})
        ndice+=min(rank+1,5)+int(rules_spell_hits.current_creature_type(checks.actor(state,t)) in {"亡灵","不死生物","邪魔","undead","fiend"})
    if ndice:
        amount=attacks.damage_roll(state,f"{ndice}d8",out,"至圣斩",critical)
        damage.harm(state,t,amount,out,key,critical,damage_type="光耀")

