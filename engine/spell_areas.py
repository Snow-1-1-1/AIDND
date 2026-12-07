"""Turn events for spell areas on the shared tactical distance axis."""
from engine import scene_coordinates as geo
from engine import attacks, checks, damage, rules_conditions, rules_divination, rules_effects

# radius, range, first save, first damage, damage type, half on success
AREAS = {
    "焚云术": (20, 150, "dex", "10d8", "火焰", True),
    "地震术": (100, 500, "dex", "", "", False),
    "复仇风暴": (360, None, "con", "2d6", "雷鸣", False),
    "海啸术": (25, None, "str", "6d10", "钝击", True),
    "冰墙术": (5, 120, "dex", "10d6", "冷冻", True),
    "棘墙术": (3, 120, "dex", "7d8", "穿刺", True),
    "延迟爆裂火球": (20, 150, "dex", "", "火焰", True),
}
CONTRACTS = {name: name+"用point指定战线中心；direction可取1或-1，复仇风暴用lightning_targets指定第三轮的至多六个目标。"
             for name in AREAS}


def inside(state, area):
    for key, card in rules_effects.all_units(state).items():
        point = rules_divination.where(state,key)
        if card.get("status") not in {"dead","escaped"} and point is not None and geo.distance(point,area["point"])<=area["radius"]:
            yield key


def hit(state, area, targets, stat, expr, element, half, out, condition=None):
    amount=attacks.damage_roll(state,expr,out,area["spell"]) if expr else 0
    for target in targets:
        card=checks.actor(state,target)
        if card.get("status")=="dead":continue
        passed=stat and checks.d20(state,out,card["name"]+"对抗"+area["spell"],checks.save_bonus(state,target,stat),
                                   area["dc"],actor_key=target,save_ability=stat,context={"spell_caster":area["owner"]})[0]
        if amount:
            damage.harm(state,target,amount//2 if passed and half else 0 if passed else amount,out,
                        area["owner"],damage_type=element,spell=True)
        if condition and not passed:
            name, duration=condition
            rules_conditions.apply_condition(state,target,name,{"minutes":duration} if duration else {},out)


def cast(state,op,out,key,spell,rank,dc):
    radius,reach,stat,expr,element,half=AREAS[spell]
    point=geo.normalize(op.get("point"))
    origin=rules_divination.where(state,key)
    checks.require(origin is not None and (reach is None or geo.distance(point,origin)<=reach),"区域中心超出施法距离")
    direction=op.get("direction",1 if geo.to_xyz(point)[0]>=geo.to_xyz(origin)[0] else -1)
    checks.require(direction in (-1,1),"direction须为1或-1")
    area={"spell":spell,"point":point,"owner":key,"dc":dc,"radius":radius,"direction":direction,
          "round":1,"rank":rank,"lightning_targets":op.get("lightning_targets",[])}
    state.setdefault("spell_areas",{})[key]=area
    if spell=="冰墙术":expr=f"{10+2*(rank-6)}d6"
    if spell=="棘墙术":expr=f"{7+rank-6}d8"
    condition=("耳聋",5) if spell=="复仇风暴" else ("倒地",None) if spell=="地震术" else None
    if spell!="延迟爆裂火球":hit(state,area,list(inside(state,area)),stat,expr,element,half,out,condition)
    out.append(f"{spell}出现在{point}尺处。")


def end(state,owner,out):
    area=state.get("spell_areas",{}).pop(owner,None)
    if area and area["spell"]=="延迟爆裂火球":
        count=12+area["rank"]-7+area.get("charges",0)
        hit(state,area,list(inside(state,area)),"dex",f"{count}d6","火焰",True,out)


def boundary(state,key,phase,out):
    for area in list(state.get("spell_areas",{}).values()):
        name=area["spell"]
        if name=="焚云术" and phase=="end" and key in inside(state,area):
            hit(state,area,[key],"dex","10d8","火焰",True,out)
        if area["owner"]!=key:continue
        if phase=="end":
            if name=="延迟爆裂火球":area["charges"]=area.get("charges",0)+1
            if name=="地震术":hit(state,area,list(inside(state,area)),"dex","","",False,out,("倒地",None))
            continue
        area["round"]+=1
        turn=area["round"]
        if name=="焚云术":area["point"]=geo.shift(area["point"],10*area["direction"])
        if name=="复仇风暴":
            targets=list(inside(state,area))
            if turn==3:
                targets=[t for t in dict.fromkeys(area["lightning_targets"]) if t in targets][:6]
            stat,expr,element,half={2:(None,"1d6","强酸",False),3:("dex","10d6","闪电",True),
                                    4:(None,"2d6","钝击",False)}.get(turn,(None,"1d6","冷冻",False))
            hit(state,area,targets,stat,expr,element,half,out)
        if name=="海啸术" and turn<=6:
            old=list(inside(state,area))
            step=50*area["direction"]
            for t in old:
                if t in state["combat"].get("positions",{}):rules_conditions.move(state,t,{"feet":step},out,forced=True)
            area["point"]=geo.shift(area["point"],step)
            hit(state,area,list(inside(state,area)),"str",f"{7-turn}d10","钝击",False,out)


def enter(state,key,start,finish,out):
    for area in list(state.get("spell_areas",{}).values()):
        radius=area["radius"]
        center=area["point"]
        from engine.rules_exploration_magic import segment_sphere
        if geo.distance(start,center)<=radius or segment_sphere(start,finish,center,radius) is None:continue
        name=area["spell"]
        if name not in {"焚云术","棘墙术"}:continue
        battle=state["combat"]
        stamp=[battle.get("round"),battle.get("index")]
        if area.setdefault("entries",{}).get(key)==stamp:continue
        area["entries"][key]=stamp
        if name=="焚云术":hit(state,area,[key],"dex","10d8","火焰",True,out)
        else:hit(state,area,[key],"dex",f"{7+area['rank']-6}d8","挥砍",True,out)
