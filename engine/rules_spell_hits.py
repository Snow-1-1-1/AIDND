"""PHB spell attacks whose next-turn effects depend on who cast or was hit."""
from engine import characters
from engine import checks
from engine import rules_forms
from functools import lru_cache
import re



METAL={"链甲衫","鳞甲","胸甲","半身板甲","环甲","链甲","板条甲","板甲","锁子甲"}
SUMMARY={
    "冷冻射线":"速度减少 10 尺，至施法者下一回合开始。",
    "电爪":"无法执行反应，至受击者下一回合开始。",
    "冻寒之触":"无法恢复生命值，至施法者下一回合开始。",
    "冻寒之触（亡灵）":"对该施法者的攻击具有劣势，至施法者下回合结束。",
    "曳光弹":"下一次以其为目标的攻击检定有优势，至施法者下回合结束。",
}


@lru_cache(maxsize=512)
def monster_traits(source):
    from books.library import read, statblock_id
    ref=statblock_id(source)
    if not ref:return "",False,()
    row=read(ref) or {}
    text=re.sub(r"<[^>]+>","",row.get("text",""))
    creature=re.search(r"^>\*[^*\n]*?(?:型)\s*([^,，(*\s]+)",text,re.M)
    armor=re.search(r"\*\*护甲等级\*\*([^\n]+)",text)
    immune=re.findall(r"\*\*(?:免疫|伤害免疫|状态免疫)\*\*\s*([^\n]+)",text)
    imm=tuple(i.strip(' *.。') for group in immune for clause in re.split(r"[;；]",group)
              if "非魔法" not in clause for i in re.split(r"[,，、]",clause))
    return creature[1] if creature else "",bool(armor and any(m in armor[1] for m in METAL)),imm


def current_creature_type(unit):
    form=rules_forms.active(unit)
    return form["type"] if form else unit.get("creature_type") or monster_traits(unit.get("source",""))[0]


def purity_of_body(unit,item):
    return item in {"中毒","疾病","毒素"} and unit.get("class_levels",{}).get("武僧",0)>=10


def immunity(unit,item):
    if item in {"心灵","魅惑"} and any(f.get("source")=="心灵屏障" for f in unit.get("effects",[])):return True
    if item=="恐慌" and any(fx.get("heroism") for fx in unit.get("effects",[])):return True
    levels=unit.get("class_levels",{})
    if purity_of_body(unit,item):return True
    protected=levels.get("德鲁伊",0)>=10 and unit.get("subclasses",{}).get("德鲁伊")=="大地结社"
    if protected and item in {"中毒","疾病"}:return True
    if levels.get("圣武士",0)>=3 and item=="疾病":return True
    names={item,"受擒"} if item=="擒抱" else {item}
    if names.intersection(unit.get("immunities",[])) or names.intersection(unit.get("condition_immunities",[])):return True
    return bool(unit.get("species") and names.intersection(monster_traits(unit.get("source",""))[2]))


def metal_armor(unit):
    if unit.get("species"):return monster_traits(unit.get("source",""))[1]
    return characters.enchanted(unit.get("armor"),characters.ARMOR)[0] in METAL


def add(state,caster,target,name,anchor,when,out,*,source=None):
    unit=checks.actor(state,target)
    combat=state["combat"]
    before=rules_effects.speed(unit)
    current=combat["order"][combat["index"]] if combat.get("active") else None
    unit.setdefault("effects",[]).append({"name":name,"source":source or ("冻寒之触" if "冻寒之触" in name else "致病射线" if name=="中毒" else name),
                                         "caster_id":caster,"until":round(state["minutes"]+0.1,2),
                                         "anchor":anchor,"edge":when,"skip_edge":int(current==anchor and when=="end")})
    budget=combat.get("budgets",{}).get(target)
    if budget:budget["feet"]=max(0,budget["feet"]+rules_effects.speed(unit)-before)
    out.append(f"{unit['name']}受到{name}的影响。")


def turn_edge(state,key,when):
    for target,unit in rules_effects.all_units(state).items():
        expired=[]
        for fx in unit.get("effects",[]):
            if fx.get("anchor")!=key or fx.get("edge")!=when or "suspended_left" in fx:continue
            if fx.get("skip_edge"):fx["skip_edge"]-=1
            else:expired.append(fx)
        if expired:rules_effects.remove(state,target,lambda fx:fx in expired)


def after_hit(state,op,out,key,t,spell,dc):
    unit=checks.actor(state,t)
    if unit["status"]=="dead":return
    if spell=="致病射线":
        if immunity(unit,"中毒") or "石化" in rules_effects.effect_names(unit):return
        passed,_=checks.d20(state,out,unit["name"]+" 对致病射线豁免",checks.save_bonus(state,t,"con"),dc,op.get("save_advantage",0),actor_key=t,save_ability="con",context={"spell_caster":key,"against_condition":"中毒"})
        if not passed:add(state,key,t,"中毒",key,"end",out)
    elif spell=="电爪":add(state,key,t,spell,t,"start",out)
    elif spell=="曳光弹":add(state,key,t,spell,key,"end",out)
    elif spell in {"冷冻射线","冻寒之触"}:
        add(state,key,t,spell,key,"start",out)
        if spell=="冻寒之触" and monster_traits(unit.get("source",""))[0] in {"亡灵","不死生物"}:
            add(state,key,t,"冻寒之触（亡灵）",key,"end",out)


def near_enemy(state,key):
    positions=state["combat"].get("positions",{})
    if not state["combat"].get("active") or key not in positions:return False
    attacker=checks.actor(state,key)
    if {"强弩专家","枪手"}.intersection(attacker.get("feats",[])):return False
    allies=rules_feat_support.friendly(state,key)
    for other,c in rules_effects.all_units(state).items():
        if other not in positions or rules_feat_support.friendly(state,other)==allies:continue
        distance=attacks.distance(state,other,key)
        if distance>5 or c["status"]!="alive" or "失能" in rules_conditions.all_names(c):continue
        if rules_conditions.sees_unit(state,other,key,distance):return True
    return False


def bind_rule_extensions(
    *, attacks_provider, rules_conditions_provider, rules_effects_provider,
    rules_feat_support_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, rules_conditions, rules_effects, rules_feat_support
    attacks = attacks_provider
    rules_conditions = rules_conditions_provider
    rules_effects = rules_effects_provider
    rules_feat_support = rules_feat_support_provider
