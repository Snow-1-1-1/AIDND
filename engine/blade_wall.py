from engine import scene_coordinates as geo
from engine import barbarian_instinct
from engine import rules_divination as divination
from engine import rules_effects as effects
from engine import rules_exploration_magic as exploration_magic
from engine import rules_feat_support as feat_support
from engine import rules_web as web
from engine import attacks
from engine import checks
from engine import damage


def in_blade_wall(wall,point):
    x,y,z=exploration_magic.coords(point)
    a,b,base=wall["point"]
    if not base<=z<=base+wall["height"]:return False
    dx,dy=x-a,y-b
    if wall["shape"]=="环形墙":
        radius=wall["diameter"]/2
        return max(0,radius-wall["thickness"])<=(dx*dx+dy*dy)**0.5<=radius
    ex,ey,_=wall["end"]
    vx,vy=ex-a,ey-b
    length2=vx*vx+vy*vy
    return (0<=dx*vx+dy*vy<=length2 and
            (dx*vy-dy*vx)**2<=length2*(wall["thickness"]/2)**2)


def blade_wall_parameters(wall,start,end):
    """Segment parameters at the wall faces, including its top and base."""
    x,y,h=exploration_magic.coords(start)
    xx,yy,hh=exploration_magic.coords(end)
    dx,dy,dh=xx-x,yy-y,hh-h
    a,b,z=wall["point"]
    u,v=x-a,y-b
    cuts=[0,1]
    if dh:cuts.extend(((z-h)/dh,(z+wall["height"]-h)/dh))
    if wall["shape"]=="环形墙":
        outer=wall["diameter"]/2
        length2=dx*dx+dy*dy
        dot=u*dx+v*dy
        for radius in (outer,max(0,outer-wall["thickness"])):
            disc=dot*dot-length2*(u*u+v*v-radius*radius)
            if length2 and disc>=0:
                cuts.extend(((-dot-disc**0.5)/length2,(-dot+disc**0.5)/length2))
    else:
        ex,ey,_=wall["end"]
        vx,vy=ex-a,ey-b
        length2=vx*vx+vy*vy
        along=dx*vx+dy*vy
        if along:cuts.extend((edge-u*vx-v*vy)/along for edge in (0,length2))
        width=length2**0.5*wall["thickness"]/2
        across=dx*vy-dy*vx
        if across:cuts.extend((edge-u*vy+v*vx)/across for edge in (-width,width))
    return sorted({t for t in cuts if 0<=t<=1})


def blade_wall_cuts(wall,start,end):
    return [start+t*(end-start) for t in blade_wall_parameters(wall,start,end)]


def blade_wall_terrain(state,key,start,end):
    for caster in effects.all_units(state).values():
        wall=caster.get("blade_barrier")
        if not wall or caster.get("concentration")!="剑刃护壁" or wall["place"]!=web.place_of(state,key):continue
        cuts=blade_wall_cuts(wall,min(start,end),max(start,end))
        for a,b in zip(cuts,cuts[1:]):
            if in_blade_wall(wall,(a+b)/2):yield a,b


def blade_wall_entry(wall,start,end):
    cuts=blade_wall_parameters(wall,start,end)
    inside=in_blade_wall(wall,start)
    for left,right in zip(cuts,cuts[1:]):
        for x in ((left+right)/2,right):
            now=in_blade_wall(wall,geo.lerp(start,end,x))
            if now and not inside:return geo.lerp(start,end,right if x==right else left)
            inside=now
    return None


def blade_wall_entered(wall,start,end):
    return blade_wall_entry(wall,start,end) is not None


def walk_past_blades(state,key,start,end,out,cost):
    stops={end}
    for c in effects.all_units(state).values():
        wall=c.get("blade_barrier")
        if wall and c.get("concentration")=="剑刃护壁" and wall["place"]==web.place_of(state,key):
            entry=blade_wall_entry(wall,start,end)
            if entry is not None:stops.add(entry)
    current=start
    spent=0
    for stop in sorted(stops,reverse=end<start):
        reached=web.walk(state,key,current,stop,out)
        spent+=cost(reached,current)
        state["combat"]["positions"][key]=reached
        blade_wall_trigger(state,key,out,travel=(current,reached))
        if reached!=stop or checks.actor(state,key)["status"]!="alive" or effects.speed(checks.actor(state,key))<=0:return reached,spent
        current=reached
    return end,spent


def blade_wall_cover(state,source,target):
    if not any(c.get("blade_barrier") for c in effects.all_units(state).values()):return False
    a,b=divination.where(state,source),divination.where(state,target)
    if a is None or b is None:return False
    a,b=exploration_magic.coords(a),exploration_magic.coords(b)
    if a==b:return False
    for c in effects.all_units(state).values():
        wall=c.get("blade_barrier")
        if not wall or c.get("concentration")!="剑刃护壁" or wall["place"]!=web.place_of(state,target):continue
        cuts=blade_wall_parameters(wall,a,b)
        for left,right in zip(cuts,cuts[1:]):
            mid=(left+right)/2
            if in_blade_wall(wall,[x+(y-x)*mid for x,y in zip(a,b)]):return True
    return False


def blade_wall_trigger(state,key,out,*,travel=None):
    target=checks.actor(state,key)
    point=divination.where(state,key)
    if point is None or target["status"] in {"dead","escaped"}:return
    candidates=[]
    for owner,c in effects.all_units(state).items():
        wall=c.get("blade_barrier")
        if (wall and c.get("concentration")=="剑刃护壁" and wall["place"]==web.place_of(state,key)
                and (blade_wall_entered(wall,*travel) if travel else in_blade_wall(wall,point))):
            if travel:
                entries=state["combat"].setdefault("blade_wall_entries",{})
                stamp=[state["combat"]["round"],state["combat"]["index"]]
                if entries.get(owner,{}).get(key)==stamp:continue
                entries.setdefault(owner,{})[key]=stamp
            candidates.append((wall["dc"],owner))
    if not candidates:return
    dc,owner=max(candidates)
    passed,_=checks.d20(state,out,target["name"]+" 剑刃护壁敏捷豁免",checks.save_bonus(state,key,"dex"),dc,
                 actor_key=key,save_ability="dex",context={"spell_caster":owner,**barbarian_instinct.native(state,key,"剑刃护壁")})
    amount=attacks.damage_roll(state,"6d10",out,"剑刃护壁")
    damage.harm(state,key,feat_support.half_damage(state,key,passed,amount,out,area=True),out,owner,damage_type="挥砍",spell=True)
