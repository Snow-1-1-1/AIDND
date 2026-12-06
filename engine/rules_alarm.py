"""Alarm, PHB 211. Fixed wards and the signals actually received by creatures."""
from engine import checks
from engine import initiative
from engine import rules_build
from engine import rules_conditions
from engine import rules_effects
from engine import rules_feat_support
from engine import rules_minor_magic
from engine import rules_silence
from engine import rules_web
import math
import copy
import re
from uuid import uuid4


NAME = "警报术"
REF = "phb:r211-2198"
SCHEMA = """警报术 cast.alarm={mode:mental/audible,kind:cube/opening,side:1至20尺,point:立方体近侧面中心/已见门窗的位置,direction:1/-1,name:确切门窗名,exempt:[施法时逐一指定的实际生物编号]}。默认立方体从源点向正向展开；门窗需要现场见闻及定位。1分钟或仪式11分钟，8小时。不要填写触发名单、目标生物、触发结果或另加时间。战斗位移和既有真实行动自动检测；alarm_action.mode 可为 walk(有符号feet)、touch(已登记门窗name)、sleep/watch/wake；这些仅代表当事队员自己实际做的事。警报不会透露触碰者身份、方向或人数。"""


def living(s,key):
    c=rules_effects.all_units(s).get(key)
    if not c or c.get("status") not in ("alive","stable","dying") or c.get("presence","present")!="present":
        return None
    try:rules_feat_support.size(c)
    except ValueError:return None
    return c


def loc(s,key):
    place,point=rules_silence.location(s,key)
    return place,rules_silence.coordinates(point) if point is not None else None


def active(s):
    return [a for a in s.get("alarms",[]) if s["minutes"]+1e-8<a["until"]]


def known(s):
    uid=s.get("party",{}).get("hero",{}).get("id")
    return [{k:a[k] for k in ("place","name","mode","until")} for a in active(s) if a["owner_id"]==uid]


def service(s):
    if "alarms" in s:s["alarms"]=active(s)
    if "alarm_bells" in s:
        s["alarm_bells"]=[b for b in s["alarm_bells"] if b["until"]>s["minutes"]+1e-8]


def materials(c,op):
    inventory=c.get("inventory",{})
    bell=next((n for n in ("小铃铛","铃铛") if inventory.get(n,0)>0),None)
    silver=any(inventory.get(n,0)>0 for n in ("一小段银线","小段银线","银线"))
    # Without the full named pair, the common component checker must find a pouch or an allowed focus.
    return bell if bell and silver else None


def opening_point(s,key,place,name,ctx):
    checks.require(isinstance(name,str) and 1<len(name)<=40 and re.search(r"[门窗]$",name),"请指明现场可辨认的一扇门或窗。")
    points=set()
    for obj in s.get("light_objects",{}).values():
        if obj.get("name")==name and not obj.get("holder") and not obj.get("minor_custody"):
            where,point=rules_minor_magic.object_location(s,obj)
            if where==place and point is not None:points.add(tuple(rules_silence.coordinates(point)))
    if ctx.get("origin")==place:
        for fact in ctx.get("web_terrain",[]):
            for line in re.split(r"[。；;！!？?\n]",fact):
                if name not in line or re.search(r"传闻|据说|如果|也许|可能|仿佛|没有|并非|不在",line):continue
                direct=re.search(re.escape(name)+r"(?:就在|位于|在)(?:战线|坐标|标尺)\s*(-?\d+)\s*尺",line)
                if direct:points.add((int(direct[1]),0,0))
    checks.require(len(points)==1,"先查明这扇门窗在本地的位置和距离，才能布置警报。")
    return list(points.pop())


def prepare(s,op,ctx=None,request=None):
    key=op.get("actor","hero"); card=checks.actor(s,key);a=op.get("alarm")
    checks.require(isinstance(a,dict) and a.get("kind") in ("cube","opening") and a.get("mode") in ("mental","audible"),
              "请选择要守护的门窗或立方区域，并选精神警报或声音警报。")
    checks.require(not any(op.get(k) for k in ("target","targets","via_familiar")) and op.get("clear_path",True) is True,
              "警报术需要通往门窗或区域的施法路径。")
    where,origin=loc(s,key)
    checks.require(where and where==s.get("scene_location"),"先确定施法者所在地点。")
    if origin is None and key=="hero" and not s["combat"].get("active"):
        s.setdefault("scene_positions",{}).setdefault(where,{})[key]=0; origin=[0,0,0]
    checks.require(origin is not None,"施法者的位置尚未确定。")
    name=a.get("name",""); side=0;direction=1
    if a["kind"]=="opening":
        point=opening_point(s,key,where,name,ctx or {})
        if "point" in a:checks.require(rules_silence.coordinates(a["point"])==point,"门窗的实测位置与所选位置不一致。")
    else:
        side=a.get("side")
        checks.require(type(side) in (int,float) and math.isfinite(side) and 0<side<=20,"警戒立方体的边长必须大于0且不超过20尺。")
        direction=a.get("direction",1)
        checks.require(type(direction) is int and direction in (-1,1),"请选定立方区域延伸的方向。")
        point=rules_silence.coordinates(a.get("point",origin))
        name=f"{side}尺立方区域"
    checks.require(math.dist(origin,point)<=30,"门窗或所选区域源点超出30尺。")
    exempt=a.get("exempt",[])
    checks.require(isinstance(exempt,list) and all(isinstance(k,str) and living(s,k) for k in exempt),"豁免名单须逐一指定可以辨认的真实生物。")
    checks.require(all(k in s["party"] or not checks.actor(s,k).get("concealed") and loc(s,k)[0]==where for k in exempt),"豁免名单含此处尚不能辨认的生物。")
    if request:
        from engine.alarm_intent import exemptions,number,NUMBER
        ritual=bool(re.search(r"仪式",request)) and not re.search(r"(?:不用|不采用|不使用|不以|不要|不作|不做)(?:作|为)?仪式",request)
        checks.require(bool(op.get("ritual"))==ritual,"施法方式须与玩家选择一致：平时耗用法术位；明确选择仪式才额外花十分钟。")
        rank=re.search(r"([一二三四五六七八九1-9])环(?:法术位)",request)
        if rank and not ritual:
            checks.require(op.get("rank",1)==number(rank[1]),"须使用玩家点明的法术位环阶。")
        size=re.search(r"("+NUMBER+r")\s*(?:英)?尺(?:的)?(?:立方(?:体|区域)?|正方体)",request)
        if size:checks.require(a["kind"]=="cube" and number(size[1])==side,"警戒形状和边长须与玩家明示的区域相符。")
        if a["kind"]=="opening":checks.require(name in request or re.search(r"这扇|那扇|这个窗户|这个门口",request),"门窗须是玩家选定的那一处。")
        checks.require(set(exemptions(request,s,key))==set(exempt),"警报的豁免名单应与施法者亲自指定的生物一致。")
        wanted=[v for v,pat in (("mental","精神|心灵|意念"),("audible","声音|有声|摇铃")) if re.search(pat,request)]
        checks.require(wanted==[a["mode"]],"请明确选择精神警报还是声音警报。")
    return {**op,"item":materials(card,op),"_alarm":{"owner":key,"owner_id":card["id"],"place":where,"point":point,
            "mode":a["mode"],"kind":a["kind"],"name":name,"side":side,"direction":direction,
            "exempt":list(dict.fromkeys(checks.actor(s,k)["id"] for k in exempt))}}


def cast(s,op,out):
    a=op["_alarm"]
    s.setdefault("alarms",[]).append({**a,"id":str(uuid4()),"since":s["minutes"],"until":s["minutes"]+480})
    out.append(f"{a['place']}的{a['name']}布置了{'精神' if a['mode']=='mental' else '声音'}警报，持续8小时。")


def bounds(a):
    x,y,z=a["point"];d=a["side"];end=x+d*a["direction"]
    return (min(x,end),y-d/2,z-d/2),(max(x,end),y+d/2,z+d/2)


def distance(a,p):
    lo,hi=bounds(a)
    return math.sqrt(sum(max(l-v,0,v-h)**2 for v,l,h in zip(p,lo,hi)))


def listener_distance(s,key,a):
    """An actual walking route supplies an upper bound even beyond the tactical map."""
    where,p=loc(s,key)
    if where==a["place"] and p is not None:return distance(a,p)
    bound=a.get("listener_walk",{})
    if where==bound.get("place") and bound.get("owner_id")==checks.actor(s,key)["id"]:
        return bound["upper_feet"]
    return math.inf


def departure(s):
    initial={}
    for a in active(s):
        c=s["party"].get(a["owner"],{})
        if a["mode"]=="mental" and c.get("id")==a["owner_id"]:
            initial[a["id"]]=listener_distance(s,a["owner"],a)
    return s.get("travel",{}).get("sequence",0),initial


def arrival(s,previous):
    sequence,initial=previous
    leg=s.get("travel",{}).get("last",{})
    if leg.get("sequence",0)<=sequence or leg.get("mode") not in ("walk","recover"):return
    for a in active(s):
        if a["id"] not in initial or a["owner"] not in leg["party"]:continue
        old=initial[a["id"]]
        a.pop("listener_walk",None)
        if math.isfinite(old) and leg.get("distance_miles",0)>0:
            a["listener_walk"]={"place":leg["location"],"owner_id":a["owner_id"],
                                "upper_feet":old+5280*leg["distance_miles"]}


def scene_changed(s,world_place):
    for a in active(s):
        bound=a.get("listener_walk")
        if not bound:continue
        c=s["party"].get(a["owner"],{})
        here=c.get("travel_location") if c.get("travel_separated") else world_place
        if bound["place"]!=here:a.pop("listener_walk",None)


def enters(a,p,q):
    if p==q or distance(a,p)==0:return False
    low,high=bounds(a); t0,t1=0.,1.
    for x,y,l,h in zip(p,q,low,high):
        if x==y:
            if not l<=x<=h:return False
            continue
        a0,a1=sorted(((l-x)/(y-x),(h-x)/(y-x)))
        t0=max(t0,a0);t1=min(t1,a1)
        if t0>t1:return False
    return True


def notify(s,a,uid,out,point=None):
    if uid in a["exempt"]:return
    mental=a["mode"]=="mental"
    if not mental:
        point=point or a["point"]
        if rules_silence.contains(s,a["place"],point):return
        bell={k:a[k] for k in ("place","point","side","direction")}
        bell.update(until=s["minutes"]+10/60,ward=a["id"],heard=[],origin=point)
        s.setdefault("alarm_bells",[]).append(bell)
        hear_bell(s,bell,out)
        return
    for k,c in rules_effects.all_units(s).items():
        if c.get("id")!=a["owner_id"] or c.get("status")!="alive":continue
        if listener_distance(s,k,a)>5280:continue
        names=rules_conditions.all_names(c)
        # A magical coma has its own waking conditions. The camp flag distinguishes ordinary sleep.
        if names&{"石化","昏迷"}:continue
        asleep=c.get("alarm_watch")=="sleep"
        line="你在意念里听到警报术的一声“乒”。"
        if asleep:
            c.pop("alarm_watch",None);line+="你从睡梦中惊醒。"
        receipt(s,k,c,line,out)


def receipt(s,key,c,line,out):
    if key in s["party"]:
        s.setdefault("alarm_receipts",[]).append({"viewer":c["id"],"minute":s["minutes"],"text":line})
        if key=="hero":out.append(line)


def hear_bell(s,bell,out):
    if bell["until"]<=s["minutes"]+1e-8 or rules_silence.contains(s,bell["place"],bell["origin"]):return
    for k,c in rules_effects.all_units(s).items():
        if c.get("id") in bell["heard"] or c.get("status")!="alive" or c.get("presence","present")!="present":continue
        where,p=loc(s,k)
        if p is None or where!=bell["place"] or distance(bell,p)>60:continue
        if rules_conditions.all_names(c)&{"石化","昏迷","耳聋"} or c.get("alarm_watch")=="sleep" or rules_silence.contains(s,where,p):continue
        bell["heard"].append(c["id"])
        remaining=min(10.,(bell["until"]-s["minutes"])*60)
        line="你听见警报术的摇铃声，铃声持续10秒。" if remaining>9.99 else "你听见还在回响的警报术摇铃声。"
        receipt(s,k,c,line,out)


def passage(s,a,p,q):
    """First boundary touched along a measured segment."""
    low,high=bounds(a)
    times=[min((l-x)/(y-x),(h-x)/(y-x)) for x,y,l,h in zip(p,q,low,high) if x!=y]
    t=max([0.,*times])
    return [x+(y-x)*t for x,y in zip(p,q)]


def movement(s,key,place,p,q,out):
    if not active(s) or not (c:=living(s,key)):return
    p=rules_silence.coordinates(p);q=rules_silence.coordinates(q)
    for a in active(s):
        if a["place"]==place and a["kind"]=="cube" and enters(a,p,q):
            notify(s,a,c["id"],out,passage(s,a,p,q))


def before_move(s,op):
    if not (s.get("alarms") or s.get("alarm_bells")) or op.get("op") not in {"move","jump","web","silence_walk","alarm_action","mount","feature","attack","shove","familiar","turn"}:return {}
    return {k:(c["id"],loc(s,k)) for k,c in rules_effects.all_units(s).items() if living(s,k)}


def after_move(s,before,out):
    for k,(uid,(place,p)) in before.items():
        if not p or not (c:=living(s,k)) or c["id"]!=uid:continue
        here,end=loc(s,k)
        if end is not None and place==here and p!=end:
            for a in active(s):
                bound=a.get("listener_walk")
                if bound and bound["owner_id"]==uid and bound["place"]==place:bound["upper_feet"]+=math.dist(p,end)
            movement(s,k,place,p,end,out)
    for bell in s.get("alarm_bells",[]):hear_bell(s,bell,out)


def operate(s,op,out,request):
    key=op.get("actor","hero");mode=op.get("mode")
    c=checks.actor(s,key);here,pos=loc(s,key)
    checks.require(key in s["party"] and c.get("status")=="alive" and pos is not None and any(a["place"]==here for a in active(s)),
              "需要当前地点已定位的队员和仍生效的警戒区域。")
    checks.require(mode in ("walk","touch","sleep","watch","wake"),"没有这种警戒动作。")
    if request is not None:
        from engine.alarm_intent import action
        checks.require(action(request,s)==op,"警报只能由队员亲自或已结算的生物行动触发。")
    checks.require(not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"该队员现在无法行动。")
    if mode in ("sleep","watch","wake"):
        checks.require(not s["combat"].get("active"),"先攻期间不能开始扎营值夜。")
        c["alarm_watch"]=mode if mode!="wake" else "awake"
        out.append(c["name"]+{"sleep":"在此睡下。","watch":"在此开始守夜。","wake":"醒来。"}[mode]);return
    c.pop("alarm_watch",None)
    if mode=="walk":
        checks.require(not s["combat"].get("active"),"先攻中使用实际移动动作。")
        feet=checks.integer(op["feet"],-10000,10000,"移动尺数")
        checks.require(not rules_feat_support.active_mount(s,c) and abs(feet)*(1+int("倒地" in rules_conditions.all_names(c)))<=rules_effects.speed(c),
                  "本次行走超出队员实际可用的移动距离。")
        if rules_web.areas(s,key):return rules_web.operate(s,{"op":"web","actor":key,"mode":"cross","feet":feet},out)
        next_pos=[pos[0]+feet,*pos[1:]]
        s["scene_positions"][here][key]=next_pos[0] if not any(next_pos[1:]) else next_pos
        initiative.clock(s,.1);out.append(f"{c['name']}沿现场标尺移动了{abs(feet)}尺。");return
    rows=[a for a in active(s) if a["place"]==here and a["kind"]=="opening" and a["name"]==op.get("name")]
    checks.require(rows and len({tuple(a["point"]) for a in rows})==1 and math.dist(pos,rows[0]["point"])<=5,"需要在这扇已知门窗伸手可及处。")
    initiative.spend(s,key,"action")
    out.append(f"{c['name']}伸手触碰了{rows[0]['name']}。")
    for a in rows:notify(s,a,c["id"],out)




def check_scene(s,draft,public):
    if not (s.get("alarms") or s.get("alarm_receipts")):return
    line=draft.get("observations","")
    for clause in re.split(r"[。？！；\n]",line):
        if not re.search(r"(?:警报术|精神警报|心灵警报|声音警报).{0,12}(?:被触发|触发了|响起|响了|惊醒)|意念里.{0,13}[乒叮]",clause):continue
        if re.search(r"没有|并未|未曾|并不|是否|如果|不会|尚未|可能|假如|一旦|听说|不曾",clause):continue
        if not any("意念里听到警报术" in x or "听见警报术的摇铃声" in x for x in public):
            raise ValueError("本轮没有主角实际收到的警报信号。只写真实行动和其可观察的结果。")


def guard(ops):
    for op in ops:
        if op.get("op") in ("effect","ruling","book_binding","book_progress") and (op.get("source") in (NAME,REF) or op.get("name")==NAME):
            raise ValueError("警报的布置和触发须由真实施法和行动结算。")


def active_participants(s,op):
    if op.get("op")=="travel":return s.get("travel",{}).get("last",{}).get("party",[])
    if op.get("op") in {"move","jump","cast","attack","equip","pickup","feature","familiar","web","silence_walk"}:
        return [op.get("actor","hero")]
    return []


def check_long(s,key,row):
    from books.catalog import spell_details
    op=row["op"];c=checks.actor(s,key);a=op["_alarm"]
    where,p=loc(s,key)
    checks.require(where==a["place"] and p is not None and math.dist(p,a["point"])<=30,"警戒的固定目标已离开施法距离。")
    checks.require(c["status"]=="alive" and not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"施法者无法继续施法。")
    if op.get("ritual") and row["owner"]=="法师":checks.require(c["inventory"].get("法术书",0)>0,"仪式需持有自己的法术书。")
    casting.check_spell_components(c,row["owner"],spell_details()[NAME],materials(c,op),row["racial"],spell=NAME,
                             subtle=op.get("metamagic")=="精妙法术")


def pay(c,op):
    if op.get("ritual"):return
    level,_,_,_,gift=rules_build.spell_context(c,op,NAME)
    if not gift:
        rules_build.spend_slot(c,level,op)
    elif gift.get("resource"):
        res=c["resources"][gift["resource"]];cost=gift.get("cost",1)
        checks.require(res["remaining"]>=cost,"缺少施法所需特性次数。");res["remaining"]-=cost


def long_start(s,key,op,out,owner,racial,meta,level):
    c=checks.actor(s,key);a=op["_alarm"];current=c.get("long_cast")
    if current and current["spell"]==NAME:
        checks.require(current["target"]==a and bool(current["op"].get("ritual"))==bool(op.get("ritual")),"如要改换施法目标或方式，先结束现有施法。")
        return rules_long_cast.advance(s,key,out)
    required=110 if op.get("ritual") else 10
    row={"spell":NAME,"target":a,"op":copy.deepcopy(op),"owner":owner,"racial":racial,
         "actions":1,"required":required,"started":s["minutes"],"last_round":s["combat"]["round"]}
    check_long(s,key,row);pay(copy.deepcopy(c),op)
    initiative.spend(s,key,"action")
    if op.get("metamagic")=="精妙法术":casting.spend_subtle(c)
    rules_effects.stop_concentration(s,key,out);rules_effects.break_invisibility(s,key)
    c["long_cast"]=row;c["concentration"]=NAME
    out.append(f"{c['name']}开始施展警报术，投入第1/{required}个动作。")


def finish_long(s,key,row,out):
    c=checks.actor(s,key)
    try:
        check_long(s,key,row);pay(c,row["op"])
    except ValueError as exc:
        rules_effects.stop_concentration(s,key,out);out.append(f"警报术未完成：{exc}");return
    c.pop("long_cast")
    rules_effects.stop_concentration(s,key,[])
    cast(s,row["op"],out)


def bind_rule_extensions(
    *, casting_provider, rules_long_cast_provider,
):
    """Install domain providers during engine initialization."""
    global casting, rules_long_cast
    casting = casting_provider
    rules_long_cast = rules_long_cast_provider
