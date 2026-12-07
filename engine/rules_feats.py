"""PHB feat choices used by attacks, cover and voluntary movement."""
from engine import scene_coordinates as geo
from engine import characters
from engine import checks
from engine import initiative
from engine import rules_beasts
from engine import rules_build
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_effects
from engine import rules_feat_support
import copy
import re

from books.catalog import spell_details


SCHEMA = """
场景有掩护时 attack/cast 可传 cover:none/half/three_quarters/total，也可按目标给字典。
start_combat.surprised 是遭遇中被突袭的参战者编号。引擎处理清醒警觉免疫，其他人在首个回合结束前不能移动或执行动作、附赠动作或反应。
attack 的 action:bonus 须在自己回合满足已触发的依据，bonus_source 为 巨武器大师/强弩专家/双武器战斗/武艺/长柄武器大师/冲锋手。凶蛮打手重掷实体近战武器伤害可用 savage:true。
opportunity: actor,target（敌人编号，可省略），weapon 或 spell/rank（战地施法者），预定下一次移动触发的反应。enabled:false 取消。主动离开触及才触发，长柄武器大师可迎击进入者。只在玩家授权后登记反应。use 的撤离和疾走更新本回合行动记录。
feature 防御式决斗预定下一次能挡开的近战命中。check 可用 impersonating/secret_door/trap/dim_light 标明有事实依据的环境。passive:true 表示持续重复或秘密评估的被动属性检定；观察力专长的额外加值只适用于感知（察觉）及智力（调查）。fast_pace:true 表示实际快速旅行。ruling.trap:true 表示本次伤害确来自陷阱。
有真实触发后，紧接上一条敌人攻击/施法，可用 attack(action:reaction,reaction_source:哨兵/巫师杀手,target:该敌)，必须处于5尺内。
"""
POLE_END={"长柄刀","戟","长棍","矛"}
MELEE_SPELLS={"电爪","致伤术","荆棘之鞭"}
ATTACK_SPELLS={"电爪","致伤术","荆棘之鞭","火焰箭","冷冻射线","冻寒之触","魔能爆","曳光弹","致病射线","灼热射线","繁彩球","巫术箭","燃火术"}


def cover_bonus(state, actor, target, ctx):
    cover=ctx.get("cover","none")
    if isinstance(cover,dict):
        cover=cover.get(target,"none")
    values={"none":0,"half":2,"three_quarters":5,"total":None,"无":0,"半身":2,"四分之三":5,"全身":None}
    checks.require(isinstance(cover,str) and cover in values,"使用 none、half、three_quarters、total 指定掩护")
    checks.require(values[cover] is not None,"全身掩护不能被直接指定为攻击目标")
    c=checks.actor(state,actor)
    ignores="法术射手" if ctx.get("op")=="cast" else "神射手"
    return 0 if ctx.get("ranged_attack") and ignores in c.get("feats",[]) else values[cover]


def defend(state,key,roll,dc,critical,context,out):
    c=checks.actor(state,key)
    if not c.get("duelist_policy") or critical or not context or context.get("ranged_attack") is not False:return 0
    bonus=checks.proficiency(c)
    wielded=[characters.weapon_data(w) for w in c.get("hands",{}).values()]
    if "防御式决斗" not in c.get("feats",[]) or roll>=dc+bonus or not any(
        "灵巧" in w.get("traits","") and attacks.weapon_proficient(c,w["base"],w["category"]) for w in wielded):
        return 0
    try:initiative.spend(state,key,"reaction")
    except ValueError:return 0
    c.pop("duelist_policy",None);out.append(f"防御式决斗仅对本次近战攻击使 AC 增加{bonus}。")
    return bonus


def check_flags(c,ctx,ability,save):
    skill=rules_catalog.SKILL_ALIAS.get(ctx.get("skill"),ctx.get("skill"));feats=c.get("feats",[])
    good=bool(save and ctx.get("trap") and "地城探索者" in feats)
    bad=False
    if not save:
        if ctx.get("impersonating") and (ability,skill) in {("cha","欺瞒"),("cha","表演")} and "演员" in feats:good=True
        if ctx.get("secret_door") and (ability,skill) in {("wis","察觉"),("int","调查")} and "地城探索者" in feats:good=True
        if ability=="dex" and skill=="隐匿":
            from engine.rules_armor import disadvantage
            bad=disadvantage(c,c.get("armor"))
        if ability=="wis" and skill=="察觉" and ctx.get("sense") in {"视觉","sight"} and ctx.get("dim_light") and "隐伏者" not in feats:bad=True
    return good,bad


def _weapon(c,weapon):
    return characters.weapon_data(weapon) or {}


def monk_weapon(name):
    w=characters.weapon_data(name) or {}
    return name=="徒手" or w.get("base")=="短剑" or (
        w.get("category")=="简易近战" and not any(t in w.get("traits","") for t in ("双手","重型")))


def martial_arts(card):
    return (card.get("class_levels",{}).get("武僧",0)>0 and not card["armor"] and not card["shield"]
            and all(monk_weapon(name) for name in card["hands"].values() if name))


def martial_die(card):
    level=card["class_levels"]["武僧"]
    return 4+2*sum(level>=threshold for threshold in (5,11,17))

def counter_attack(state,key,target,op):
    feats=checks.actor(state,key).get("feats",[]);event=state["combat"].get("reaction_event",{})
    source=op.get("reaction_source")
    if not state["combat"].get("active") or event.get("actor")!=target or key==target or attacks.distance(state,key,target)>5:return False
    if source not in feats:return False
    if source=="巫师杀手":return event.get("kind")=="cast"
    if source=="哨兵" and event.get("kind")=="attack" and event.get("target")!=key:
        return "哨兵" not in checks.actor(state,event["target"]).get("feats",[])
    return False

def bonus_attack(state,key,weapon,op):
    c=checks.actor(state,key);b=initiative.turn_budget(state,key)
    checks.require(b,"附赠攻击需要正在进行的回合")
    history=b.get("attack_weapons",[])
    w=_weapon(c,weapon);main=c.get("hands",{}).get("main");off=c.get("hands",{}).get("off")
    feats=c.get("feats",[])
    melee="近战" in w.get("category","") and not op.get("thrown")
    one=lambda data:"双手" not in data.get("traits","") and bool(data)
    source=op.get("bonus_source")
    modes=[]
    if melee and b.get("great_weapon") and "巨武器大师" in feats:modes.append("巨武器大师")
    if "强弩专家" in feats and w.get("base")=="手弩" and any(one(_weapon(c,p)) for p in history):modes.append("强弩专家")
    if melee and "长柄武器大师" in feats and history and all(_weapon(c,p).get("base") in POLE_END for p in history) and weapon in history:modes.append("长柄武器大师")
    if melee and "冲锋手" in feats and b.get("dashed"):modes.append("冲锋手")
    if weapon=="徒手" and martial_arts(c) and any(monk_weapon(p) for p in history):
        modes.append("武艺")
    for first,other in ((main,off),(off,main)):
        if first and other and first in history and other==weapon and melee:
            first_w=_weapon(c,first)
            if "近战" in first_w.get("category","") and one(w) and one(first_w) and (
                 "双持客" in feats or all("轻型" in data.get("traits","") for data in (w,first_w))):
                modes.append("双武器战斗")
    checks.require(source in modes if source else bool(modes),"尚未取得本次附赠攻击；需要攻击动作、命中触发或相应专长")
    return source or modes[0]


def after_attack(state,key,target,weapon,action,melee,critical,dropped,out):
    c=checks.actor(state,key);b=initiative.turn_budget(state,key)
    if not b or state["combat"]["order"][state["combat"]["index"]]!=key:return
    if action=="action" or action=="haste":b.setdefault("attack_weapons",[]).append(weapon)
    if melee and "灵活移动" in c.get("feats",[]):
        if target not in b.setdefault("mobile_targets",[]):b["mobile_targets"].append(target)
    if melee and weapon!="徒手" and (critical or dropped) and "巨武器大师" in c.get("feats",[]) and b["bonus"]:
        b["great_weapon"]=True
        out.append("巨武器大师触发，本回合可用附赠动作再进行一次近战武器攻击。")


def register(state,key,op,out):
    combat=state["combat"]
    checks.require(combat.get("active") and key in combat["budgets"],"借机反应需在战斗中预设")
    policies=combat.setdefault("opportunity",{})
    if op.get("enabled") is False:
        if rules_beasts.owner_of(state,key):checks.actor(state,key)["declines_opportunity"]=True
        policies.pop(key,None);out.append("已取消预定借机反应。");return
    c=checks.actor(state,key);target=op.get("target");spell=op.get("spell")
    checks.require(not target or target in combat["budgets"] and rules_feat_support.friendly(state,key)!=rules_feat_support.friendly(state,target),"需指定参战敌对生物")
    if spell:
        spell=characters.SPELL_ALIAS.get(spell,spell)
        checks.require("战地施法者" in c.get("feats",[]),"以法术替代借机攻击需要战地施法者")
        rules_build.spell_context(c,op,spell)
        time=spell_details().get(spell,{}).get("time","")
        checks.require(re.fullmatch(r"1\s*动作",time),"借机施法只可施放施法时间为1动作的法术")
        # These spells can actually be directed solely at one creature. Area
        # and self-targeted spells cannot become single-target by omitting IDs.
        single=ATTACK_SPELLS-{"燃火术"}|{"圣火术","不谐低语","恶言相加","毒气喷溅","酸液飞溅","枯萎术","死亡一指","解离术","魔法飞弹","人类定身术","怪物定身术","魅惑人类","化兽为友"}
        checks.require(spell in single,"此反应需可指定该生物为唯一目标的法术；其他法术需根据原文裁定")
    weapon=op.get("weapon") or c.get("hands",{}).get("main") or "徒手"
    if key in state["party"] and not spell:
        checks.require(weapon=="徒手" or weapon in c["hands"].values() and "近战" in _weapon(c,weapon).get("category",""),"只能使用已持握的近战武器借机")
    elif key in state["enemies"] or rules_beasts.owner_of(state,key):
        available=[v["name"] for v in c.get("attacks",[]) if "远程" not in (_weapon(c,v["name"]).get("category","")+v.get("text",""))]
        weapon=op.get("weapon") or next(iter(available),None)
        checks.require(weapon in available,"该怪物需要可以用于借机的近战动作")
    c.pop("declines_opportunity",None)
    policies[key]={k:op[k] for k in ("rank","spell_class","pact","innate","item") if k in op}
    policies[key].update(target=target,spell=spell,weapon=weapon)
    out.append(f"{c['name']}已预定下一次符合条件的借机反应。")


def interrupt_move(state,key,start,end,out):
    """Resolve each preauthorized reaction at the boundary, before the mover passes it."""
    combat=state["combat"];positions=combat["positions"];moving=checks.actor(state,key);b=initiative.turn_budget(state,key)
    if start==end:return end
    events=[]
    for owner,policy in combat.get("opportunity",{}).items():
        if owner not in positions or policy.get("target") not in (None,key):continue
        c=checks.actor(state,owner);feats=c.get("feats",[]);cb=initiative.turn_budget(state,owner)
        if rules_feat_support.friendly(state,owner)==rules_feat_support.friendly(state,key):continue
        if not cb.get("reaction") or c["status"]!="alive" or rules_effects.effect_names(c)&(rules_conditions.INCAPACITATED|{"目盲","电爪"}):continue
        if rules_effects.effect_names(moving)&{"隐形","隐形术","高等隐形术"} and "妖火" not in rules_effects.effect_names(moving):continue
        if b.get("disengaged") and "哨兵" not in feats or owner in b.get("mobile_targets",[]):continue
        weapon=policy["weapon"];w=_weapon(c,weapon);reach=10 if "触及" in w.get("traits","") else 5
        if owner in state["party"] and weapon!="徒手" and weapon not in c.get("hands",{}).values():continue
        from engine.rules_exploration_magic import segment_sphere
        crossing=segment_sphere(start,end,positions[owner],reach)
        if crossing is None:continue
        entry,leave=crossing
        if entry>0 and "长柄武器大师" in feats and w.get("base") in POLE_END|{"长矛"}:
            edge=geo.lerp(start,end,entry)
        elif leave<1:
            if moving.get("moving_by") in {"fly","飞行"} and "飞掠" in moving.get("traits",[]):continue
            edge=geo.lerp(start,end,leave)
        else:continue
        events.append((geo.distance(edge,start),owner,edge))
    for _,owner,edge in sorted(events):
        trial=copy.deepcopy(state);trial["combat"]["positions"][key]=edge
        policy=trial["combat"]["opportunity"][owner]
        extra={k:v for k,v in policy.items() if k not in {"spell","weapon","target"}}
        op={**extra,"actor":owner,"target":key}
        log=[]
        try:
            if spell:=policy.get("spell"):
                casting.cast(trial,{**op,"op":"cast","spell":spell},log,opportunity=True)
                hit=False
            else:
                hit=attacks.attack(trial,{**op,"op":"attack","weapon":policy["weapon"],"action":"reaction"},log,opportunity=True)
        except ValueError as exc:
            out.append(f"预定借机反应未执行：{exc}。")
            continue
        trial["combat"]["opportunity"].pop(owner)
        state.clear();state.update(trial);out.extend(log)
        mover=checks.actor(state,key)
        if hit and "哨兵" in checks.actor(state,owner).get("feats",[]):
            initiative.turn_budget(state,key)["feet"]=0
            initiative.turn_budget(state,key)["sentinel_stop"]=True
            out.append("哨兵命中，本回合剩余速度降为零。");return edge
        if mover["status"]!="alive" or rules_effects.speed(mover)==0:return edge
    return end


def bind_rule_extensions(
    *, attacks_provider, casting_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, casting
    attacks = attacks_provider
    casting = casting_provider
