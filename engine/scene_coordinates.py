import math
import re


def to_xyz(point):
    if isinstance(point, dict) and "x" in point:
        values = [point.get("x"), point.get("y", 0), point.get("z", 0)]
    else:
        values = list(point) if isinstance(point,(tuple,list)) else [point,0,0]
    if len(values)==2:
        values.append(0)
    if len(values)!=3 or any(type(n) not in (int,float) or not math.isfinite(n) or abs(n)>10000 for n in values):
        raise ValueError("位置需要 -10000 至 10000 范围内的有限坐标。")
    return values


def pack_point(x,y,z,*,prefer_3d=False):
    point=to_xyz([x,y,z])
    point=[int(n) if isinstance(n,float) and n.is_integer() else n for n in point]
    return point if prefer_3d or y or z else point[0]


def normalize(point):
    return pack_point(*to_xyz(point),prefer_3d=isinstance(point,(list,tuple)))


def delta(start,end):
    return [b-a for a,b in zip(to_xyz(start),to_xyz(end))]


def distance(start,end):
    return math.dist(to_xyz(start),to_xyz(end))


def format_feet(value):
    rounded=round(float(value),1)
    return str(int(rounded)) if rounded.is_integer() else f"{rounded:g}"


def lerp(start,end,t):
    return pack_point(*(a+t*d for a,d in zip(to_xyz(start),delta(start,end))),
                      prefer_3d=any(isinstance(p,(tuple,list)) for p in (start,end)))


def shift(point,dx,dy=0,dz=0):
    x,y,z=to_xyz(point)
    return pack_point(x+dx,y+dy,z+dz,prefer_3d=isinstance(point,(tuple,list)))


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def destination(start,op,positions,*,max_feet=None):
    relative=[k for k in ("toward","away_from") if k in op]
    increment=any(k in op for k in ("dx","dy","dz"))
    if relative and not isinstance(op[relative[0]],str):
        raise ValueError("相对移动需要目标槽位与 feet")
    if relative and "feet" not in op and relative[0]!="toward":
        raise ValueError("相对移动需要目标槽位与 feet")
    if sum(("to" in op,increment,len(relative), "feet" in op and not relative))!=1:
        raise ValueError("移动须选择一种方式：to、dx/dy/dz、feet 或相对目标加 feet。")
    if "to" in op:
        return normalize(op["to"])
    if increment:
        return shift(start,*to_xyz([op.get(k,0) for k in ("dx","dy","dz")]))
    if relative and relative[0]=="toward":
        target=positions.get(op["toward"])
        if target is None:
            raise ValueError("相对移动需要在场目标及非负尺数")
        reach=op.get("reach")
        if reach is not None:
            if type(reach) not in (int,float) or not math.isfinite(reach) or reach<0:
                raise ValueError("reach 需要非负尺数")
        elif "feet" not in op:
            reach=5
        length=distance(start,target)
        if not length:
            return start
        needed=max(0.0,length-reach) if reach is not None else length
        if "feet" in op:
            feet=to_xyz(op.get("feet"))[0] if type(op.get("feet")) in (int,float) else None
            if feet is None or feet<0:
                raise ValueError("相对移动需要在场目标及非负尺数")
            step=min(feet,needed)
        else:
            step=min(needed,max_feet) if max_feet is not None else needed
        if step<=1e-9:
            return start
        return lerp(start,target,min(1.0,step/length))
    feet=to_xyz(op.get("feet"))[0] if type(op.get("feet")) in (int,float) else None
    if feet is None:
        raise ValueError("需要有限的位移尺数")
    if not relative:
        return shift(start,feet)
    target=positions.get(op[relative[0]])
    if target is None or feet<0:
        raise ValueError("相对移动需要在场目标及非负尺数")
    length=distance(start,target)
    if not length:
        if feet==0:return start
        raise ValueError("同位时须指定离开方向")
    return lerp(start,target,-feet/length)


_QUOTED=re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|"[^"]*"|‘[^’]*’')

def _position(state):
    hero=state.get("party",{}).get("hero",{})
    combat=state.get("combat",{})
    pos=combat.get("positions",{}).get("hero") if combat.get("active") else None
    return hero.get("travel_location") or state.get("scene_location"),pos


def _moved(ctx,after):
    if not after:return False
    before=ctx.get("权威角色与战局",{})
    a,b=_position(before);c,d=_position(after)
    if a and c and a!=c or b is not None and d is not None and b!=d:return True
    prior=before.get("travel",{}).get("hero_last",{})
    leg=after.get("travel",{}).get("hero_last",{})
    return bool("hero" in leg.get("party",[]) and leg.get("sequence",0)>prior.get("sequence",0) and leg.get("distance_miles",0)>0)
