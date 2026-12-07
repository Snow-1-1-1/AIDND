import re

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
