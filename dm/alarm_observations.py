import math
import re
from engine import rules_effects
from engine.rules_alarm import active, living, loc, notify


def observed_doors(s,world,draft,request,out,plan):
    """Only a finalized, witnessed physical interaction by a real creature can touch an opening."""
    wards=[a for a in active(s) if a["kind"]=="opening"]
    if not wards or plan.get("road_scene") or any(o.get("op")=="alarm_action" for o in plan.get("ops",[])):return
    from dm import scene_doors
    start=world.get("location","")
    movements=list(scene_doors.events(draft,start,world.get("doors",{})))
    if not draft.get("location") or draft["location"]==start:
        for segment in scene_doors.parts(draft.get("observations","")):
            line=segment[0]
            if scene_doors.UNCERTAIN.search(line):continue
            for name in {a["name"] for a in wards if a["place"]==start}:
                if name in line and re.search(r"穿过|跨过|钻过|钻进|翻过|碰到|摸到|触碰",line):
                    movements.append((start,name,None,True,line))
    emitted=set()
    for place,name,_,moved,line in movements:
        if not moved:continue
        latest=max(s["minutes"],world.get("elapsed",0)+max(0,draft.get("minutes",0)))
        matches=[a for a in wards if a["place"]==place==draft.get("location",place) and a["name"]==name and latest<a["until"]]
        if not matches:continue
        for key,c in rules_effects.all_units(s).items():
            if not living(s,key):continue
            if key=="hero":
                if name not in request or not re.search(r"我.{0,8}(?:推开|拉开|打开|关上|带上|关严|穿过|跨过|钻过|钻进|翻过|碰|摸|触碰)",request):continue
                who="你"
            else:
                who=c["name"]
                if who in request or re.search(r"闯入|推开|拉开|打开|关上|穿过|钻进|跨过|翻过",request):continue
            event=re.search(re.escape(who)+r"(?:伸手|随手|亲手|缓缓|轻轻|用力|顺手)?(?:推开|打开|拉开|关上|带上|穿过|跨过|钻过|钻进|翻过|碰到|摸到|触碰)(?:了)?(?:那扇|这扇)?"+re.escape(name),line)
            where,p=loc(s,key)
            if not event or where!=place or p is None:continue
            for a in matches:
                token=(a["id"],c["id"],line)
                if token not in emitted and math.dist(p,a["point"])<=5:
                    emitted.add(token)
                    lines=[];notify(s,a,c["id"],lines)
                    for msg in lines:
                        out.append(msg);draft["observations"]+="\n"+msg
