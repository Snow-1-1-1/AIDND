"""Spatial effects which temporarily remove or relocate creatures."""
from engine import attacks
from engine import checks
from engine import damage
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_feat_support
from engine import rules_statblocks

SPELLS={"任意门","放逐术","迷宫术"}
CONTRACTS = {
    '迷宫术': '迷宫术用target指定60尺内可见生物；目标可用escape_maze动作进行DC20智力检定。',
    '任意门': '任意门用 point 指定500尺内落点。携带一名自愿同行者时传 targets:[同行角色ID] 和 willing_targets:[同行角色ID]。',
    '放逐术': '放逐术用 target 指定单个目标，或用 targets 列出目标ID；四环一个目标，每升一环可多选一个。',
}
SCHEMA = "".join(CONTRACTS.values())

def positions(state):
    battle=state["combat"]
    if battle.get("active"):return battle["positions"]
    return state.setdefault("scene_positions",{}).setdefault(state.get("scene_location",""),{})

def cast(state,key,spell,op,rank,dc,out):
    pos=positions(state)
    here=rules_divination.where(state,key)
    checks.require(here is not None,"需要已知施法位置")
    if spell=="任意门":
        dest=rules_exploration_magic.location_point(op.get("point",op.get("destination")))
        checks.require(rules_exploration_magic.separation(here,dest)<=500,"任意门最远500尺")
        members=op.get("targets",([op["target"]] if op.get("target") else []))
        riders=[t for t in members if t!=key]
        checks.require(len(riders)<=1,"只能携带一名生物")
        for t in riders:
            checks.require(t in op.get("willing_targets",[]),"自愿同行者的角色ID须列入 willing_targets")
            checks.require(rules_feat_support.size(checks.actor(state,t))<=rules_feat_support.size(checks.actor(state,key)),"同行者体型不能大于施法者")
            p=rules_divination.where(state,t)
            checks.require(p is not None and rules_exploration_magic.separation(here,p)<=5,"乘客须在5尺内")
        if dest in [p for t,p in pos.items() if t not in [key,*riders]]:
            for t in [key,*riders]:damage.harm(state,t,attacks.damage_roll(state,"4d6",out,spell),out,key,damage_type="力场")
            out.append("落点被占据，传送失败。");return
        for t in [key,*riders]:pos[t]=dest
        out.append(f"任意门将施法者与同行者传送至{dest}尺处。")
        return
    if spell=="迷宫术":
        target=checks.string(op.get("target"),"cast.target")
        card=checks.actor(state,target)
        point=rules_divination.where(state,target)
        checks.require(point is not None and rules_exploration_magic.separation(here,point)<=60 and rules_conditions.sees_unit(state,key,target,attacks.distance(state,key,target)),"迷宫术目标须在60尺内可见")
        card["effects"].append({"name":spell,"source":spell,"caster_id":key,"concentration":True,"until":state["minutes"]+10,"return_point":point,"place":state.get("scene_location","")})
        card["in_maze"]=True
        pos.pop(target,None)
        out.append(card["name"]+"进入半位面迷宫。")
        return
    targets=op.get("targets") or [op.get("target")]
    checks.require(1<=len(targets)<=rank-3 and len(set(targets))==len(targets),"放逐目标数量与环阶不符")
    for t in targets:
        c=checks.actor(state,t);p=rules_divination.where(state,t)
        checks.require(p is not None and rules_exploration_magic.separation(here,p)<=60 and rules_conditions.sees_unit(state,key,t,attacks.distance(state,key,t)),"放逐目标须可见且在60尺内")
        if checks.d20(state,out,f"{c['name']} 放逐术魅力豁免",checks.save_bonus(state,t,"cha"),dc,actor_key=t,save_ability="cha",context={"spell":True})[0]:
            out.append(f"{c['name']}豁免成功，未被放逐。")
            continue
        rules_effects.stop_concentration(state,t,out)
        c.setdefault("effects",[]).append({"name":"失能","source":spell,"caster_id":key,"concentration":True,"until":state["minutes"]+1,"return_point":p,"place":state.get("scene_location","")})
        c["banished"]=True
        pos.pop(t,None)
        out.append(c["name"]+"被放逐，暂离战场。")

def restore(state,key,removed):
    for fx in removed:
        if "return_point" not in fx:continue
        c=checks.actor(state,key);c.pop("banished",None);c.pop("in_maze",None)
        pos=positions(state) if fx["place"]==state.get("scene_location","") else state.setdefault("scene_positions",{}).setdefault(fx["place"],{})
        point=fx["return_point"]
        if point in pos.values():
            if isinstance(point,list):
                x,y,z=point
                while [x,y,z] in pos.values():x+=5
                point=[x,y,z]
            else:point=rules_statblocks.nearest(point,[p for p in pos.values() if isinstance(p,(int,float))])
        pos[key]=point
