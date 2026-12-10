"""PHB 34, dragonborn ancestry and directional breath on the recorded battlefield."""
from engine import scene_coordinates as geo
from engine import checks
from engine import initiative
from engine import rules_beasts
from engine import rules_conditions
from engine import rules_effects
from engine import rules_familiar
from engine import rules_feat_support
from engine import rules_sleep
import math
import re

from books import library


NAME = "吐息武器"
REF = "phb:p34"
from books.catalog import DRAGON_ELEMENTS as ELEMENTS, DRAGON_LINES as LINES
SCHEMA = """龙裔吐息用 feature,name:吐息武器，只选 target（用于瞄准的实际已定位生物）或 direction:1/-1（沿战线正/反向）。范围内所有生物包括同伴由引擎判定。不可填写伤害、排除或名单；明确要求避开同伴时必须兑现。战线只有纵向坐标，偏离战线时须先核对现场横距。吐息耗一个动作，短休或长休恢复。"""
SCHEMA += "明确选择覆盖源点时传 include_origin:true，源点上所有生物一并结算。"

def creation(op,text):
    if op.get("race")!="龙裔" or not text:return
    if re.search(r"(?:先祖|血统).{0,6}(?:先不选|以后再选|还没(?:选|定)|留待|尚未决定)",text):
        raise ValueError("请先确认龙族先祖，再登记这名龙裔。")
    alternatives="|".join(sorted(ELEMENTS,key=len,reverse=True))
    named=re.findall(r"(?:先祖|血统)(?:我)?(?:选择|选用|选为|定为|想选|是|为|选|用)?[：:\s「“]*("+alternatives+")",text)
    if len(set(named))==1:checks.require(op.get("ancestry")==named[0],"应使用玩家已经选定的龙族先祖："+named[0])
    if not op.get("ancestry") and not re.search(r"快速建卡|默认|其余.{0,8}(?:推荐|选|定)|你.{0,4}(?:挑|选|决定)|代选|随机|都听你的|全听你的|听你的|你说了算|帮我配|帮我选",text):
        raise ValueError("请先选择龙裔先祖，可选"+"、".join(ELEMENTS)+"。")


def ancestry(name):
    damage=ELEMENTS[name]
    line=name in LINES
    return {"element":damage,"shape":"线状" if line else "锥状","length":30 if line else 15,
            "area":"长30尺、宽5尺的直线" if line else "15尺锥形","save":"con" if damage in {"毒素","冷冻"} else "dex"}


def local_scene(recent,place):
    return next((m.get("text","") for m in reversed(recent) if m.get("role")=="assistant" and m.get("scene_place")==place),"")


def guard(ops):
    using=any(op.get("op")=="feature" and op.get("name")==NAME for op in ops if isinstance(op,dict))
    for op in ops:
        if not isinstance(op,dict):continue
        if op.get("op") in {"ruling","check","effect","resource","book_binding","book_progress"} and (
            op.get("source")==NAME or op.get("source")==REF and op.get("kind")=="damage" or using and (
            op.get("source")==REF or NAME in str(op.get("name","")) or "吐息" in str(op.get("reason","")))):
            raise ValueError("吐息的消耗、伤害与豁免在同一动作内结算。")


def profile(card):
    name=card.get("choices",{}).get("龙族先祖")
    from books.supplements import ANCESTRIES
    if name in ANCESTRIES.get(card.get("race"),{}):
        line=card["race"]=="色彩龙裔"
        from books.supplements import OPTION_FEATURES
        return dict(element=ANCESTRIES[card["race"]][name].replace("暗蚀","黯蚀"),shape="线状" if line else "锥状",
                    length=30 if line else 15,area="长30尺、宽5尺的直线" if line else "15尺锥形",save="dex",
                    ancestry=name,dc=8+checks.mod(card,"con")+checks.proficiency(card),save_name="敏捷",
                    dice=f"{1+sum(card['level']>=n for n in (5,11,17))}d10",remaining=card["resources"][NAME]["remaining"],ref=OPTION_FEATURES[card["race"],NAME])
    if name not in ELEMENTS or NAME not in card.get("traits",()):return None
    data=ancestry(name)
    res=card.get("resources",{}).get(NAME,{})
    return {**data,"ancestry":name,"dc":8+checks.mod(card,"con")+checks.proficiency(card),
            "dice":f"{2+sum(card['level']>=n for n in (6,11,16))}d6",
            "save_name":"体质" if data["save"]=="con" else "敏捷","remaining":res.get("remaining",0),"ref":REF}


def contains(origin,aim,point,spec):
    """Project grid centre onto the chosen ray; cone width equals axial distance."""
    vector=geo.delta(origin,aim)
    length=math.hypot(*vector)
    if not length:raise ValueError("瞄准点与吐息者重合，请明确一个方向。")
    offset=geo.delta(origin,point)
    depth=geo.dot(offset,vector)/length
    side=math.sqrt(max(0,geo.dot(offset,offset)-depth*depth))
    return 0<depth<=spec["length"]+1e-9 and side<=(2.5 if spec["shape"]=="线状" else depth/2)+1e-9


def local_layout(state,context):
    """Optional lateral detail comes from the latest local DM observation, never the action payload."""
    if not context or context.get("origin")!=state.get("scene_location",""):return {}
    text=context.get("breath_scene","")
    layout={}
    for key,c in rules_effects.all_units(state).items():
        name=re.escape(c["name"])
        m=re.search(name+r"(?:当前)?(?:位于|站在|在)战线\s*(-?\d+)\s*尺处[，,、]?\s*(?:向|往)?(左|右)(?:偏|侧偏|偏移)\s*(\d+)\s*尺",text)
        if m and rules_sleep.position(state,key)==int(m[1]):
            layout[key]=(-1 if m[2]=="左" else 1)*int(m[3])
        elif m:=re.search(name+r"(?:当前)?(?:位于|站在|在)战线(左|右)侧\s*(\d+)\s*尺",text):
            layout[key]=(-1 if m[1]=="左" else 1)*int(m[2])
        elif re.search(name+r"(?:当前)?(?:位于|站在|留在|停在|在)(?:战线)?(?:左翼|右翼|左侧|右侧|墙后|高台|楼上|半空)",text):
            layout[key]=None
    return layout


def present(state,key,card):
    if card.get("presence","present")!="present":return False
    owner=rules_beasts.owner_of(state,key)
    if owner and not rules_sleep.present(state,checks.actor(state,owner)):return False
    return rules_sleep.present(state,card)


def observed_cover(state,key,target,context):
    """Use only a local observation that names both sides of the obstruction."""
    if not context or context.get("origin")!=state.get("scene_location",""):return None
    a,b=(re.escape(checks.actor(state,k)["name"]) for k in (key,target))
    text=context.get("breath_scene","")
    barrier=rf"(?:{a}(?:与|和){b}|{b}(?:与|和){a})之间(?:隔着|有)(?:一[道堵面])?(?:完整的|不透风的)?(?:实墙|石墙|封闭的石门)"
    if re.search(barrier,text):return "全身"
    m=re.search(b+rf"(?:相对|面对|对){a}(?:有|具有|处于|享有)(半身|四分之三|全身)掩护",text)
    if m:return m[1]
    if re.search(rf"(?:{a}(?:与|和){b}|{b}(?:与|和){a})之间(?:毫无|没有|已无)(?:遮挡|掩护|障碍)",text):return "无"
    return None


def remember_field(state,context):
    combat=state["combat"]
    if not combat.get("active") or not context or not context.get("breath_scene"):return
    if lanes:=local_layout(state,context):combat.setdefault("breath_lanes",{}).update(lanes)
    pos=combat["positions"]
    for key,c in state["party"].items():
        if not profile(c) or key not in pos:continue
        for t in pos:
            if key!=t and (cover:=observed_cover(state,key,t,context)):
                combat.setdefault("breath_cover",{}).setdefault(key,{})[t]=[pos[key],pos[t],cover]


def cover_between(state,key,target,context):
    direct=observed_cover(state,key,target,context)
    if direct:return direct
    combat=state["combat"]
    pair=combat.get("breath_cover",{}).get(key,{}).get(target) if combat.get("active") else None
    if not pair:return "无"
    if pair[2]!="无":
        checks.require(pair[:2]==[combat["positions"].get(key),combat["positions"].get(target)],"生物位置已变化，请先确认原先的掩护是否还挡着吐息。")
    return pair[2]


def targets(state,key,op,request,context,spec):
    checks.require(set(op)<={"op","actor","name","target","direction","include_origin","source","page","when"},
              "吐息只选瞄准方向，波及者、范围和骰值由现场与先祖决定。")
    checks.require(("target" in op)!=("direction" in op),"请指明吐息朝哪个目标或战线方向。")
    include=op.get("include_origin",False)
    checks.require(type(include) is bool,"是否纳入源点应明确选择。")
    if include and request is not None:
        checks.require(re.search(r"(?:包括|纳入|包含|覆盖|波及)(?:我(?:自己)?(?:的)?(?:脚下|位置|所在格)?|源点|起点)",request),"请先明确要让吐息覆盖自己的源点。")
    units=rules_effects.all_units(state)
    side=state["combat"].get("breath_lanes",{}).copy() if state["combat"].get("active") else {}
    side.update(local_layout(state,context))
    xy={}
    for t,c in units.items():
        if not present(state,t,c):continue
        x=rules_sleep.position(state,t)
        checks.require(x is not None,"现场位置尚未确定，请先确认生物与吐息方向的相对位置。")
        checks.require(side.get(t,0) is not None,"横向站位会影响吐息范围，请先确认偏离战线多少尺。")
        xy[t]=geo.to_xyz(x) if isinstance(x,(tuple,list)) else [x,side.get(t,0),0]
    checks.require(key in xy,"吐息者不在当前现场。")
    origin=xy[key];focus=op.get("target")
    if "target" in op:
        checks.require(isinstance(focus,str) and focus in xy and not units[focus].get("concealed"),"请选择已定位、可辨认的目标作为吐息方向。")
        aim=xy[focus]
    else:
        d=op["direction"]
        checks.require(type(d) is int and d in (-1,1),"请选择战线正向或反向。")
        aim=geo.shift(origin,d)
    found={t:cover_between(state,key,t,context) for t,p in xy.items() if (include and p==origin) or contains(origin,aim,p,spec)}
    found={t:cover for t,cover in found.items() if cover!="全身"}
    if focus:
        checks.require(focus in found,"瞄准的生物不在吐息可及范围内。若只要朝这个方向喷吐，请直接选方向。")
    for t in found:
        names=[re.escape(units[t]["name"])]
        if t in state.get("party",{}) or rules_beasts.owner_of(state,t) or rules_familiar.own(state,t):
            names+=["队友","同伴","伙伴","友军"]
        checks.require(not re.search(r"(?:(?:不要|不能|不得|不可|不想|别|不|务必别|避免)(?:误伤|击中|波及|伤到|伤及|命中|打到|打中)|避开)(?:我的|任何|那位)?(?:"+"|".join(names)+")",request or ""),
                  "按这个方向无法避开你指定保护的生物，请调整方向或先调整站位。")
    return found


def use(state,op,out,request=None,context=None):
    key=op.get("actor","hero");c=checks.actor(state,key);spec=profile(c)
    checks.require(spec,"角色需要具有可用的龙裔先祖与吐息武器。")
    named=re.findall(r"(强酸|火焰|冷冻|寒冰|闪电|毒素)吐息",request or "")
    checks.require(all(("冷冻" if n=="寒冰" else n)==spec["element"] for n in named),"这名龙裔的先祖决定了实际可用的吐息伤害类型。")
    checks.require(spec["remaining"]>0,"吐息已经用过，需要完成一次短休或长休。")
    remember_field(state,context)
    affected=targets(state,key,op,request,context,spec)
    rules_conditions.check_hostility(state,key,affected)
    if spec["ref"]==REF:initiative.spend(state,key,"action")
    else:attacks.spend_attack(state,key,op)
    c["resources"][NAME]["remaining"]-=1
    out.append(f"{c['name']}呼出{spec['element']}吐息，覆盖{spec['area']}。")
    amount=attacks.damage_roll(state,spec["dice"],out,NAME)
    for t,cover in affected.items():
        v=checks.actor(state,t);hidden=bool(v.get("concealed"));lines=[] if hidden else out
        start=len(state["rolls"]);ability=spec["save"]
        base=checks.save_bonus(state,t,ability)
        context_flags={"damage_type":spec["element"],"single_target":False}
        if ability=="dex" and cover!="无":
            context_flags["save_cover_bonus"]={"半身":2,"四分之三":5}[cover]
        passed,_=checks.d20(state,lines,v["name"]+"的吐息"+spec["save_name"]+"豁免",base,spec["dc"],hidden=hidden,
                       actor_key=t,target_key=key,save_ability=ability,context=context_flags)
        damage=amount//2 if passed else amount
        if ability=="dex":
            damage=rules_feat_support.half_damage(state,t,passed,amount,lines,area=True)
        damage_module.harm(state,t,damage,lines,key,damage_type=spec["element"])
        if hidden:
            for row in state["rolls"][start:]:row["hidden"]=True
    if not state["combat"].get("active"):initiative.clock(state,0.1)


def checkpoint(text,state,world,recent):
    """Resolve a single, expressly aimed breath. Other intentions stay in the director."""
    spec=profile(state.get("party",{}).get("hero",{}))
    if not spec:return None
    known=[(k,v) for k,v in rules_effects.all_units(state).items() if k!="hero" and not v.get("concealed") and present(state,k,v)]
    aliases={"战线正向":1,"战线反向":-1}
    for _,c in known:aliases[c["name"]]=c["name"]
    aims="|".join(re.escape(x) for x in sorted(aliases,key=len,reverse=True))
    verb=r"(?:使用|发动|喷出|喷射|释放|施展|使出|喷|用)"
    breath=r"(?:我的|龙裔的|我的龙裔)?(?:[强酸火焰冷冻寒冰闪电毒素]+)?吐息(?:武器)?"
    words=text.strip().rstrip("。！!").strip()
    m=re.fullmatch(r"我?(?:站在原地|原地)?(?:朝着?|对着?|向|冲着?)("+aims+r")(?:的方向)?"+verb+breath,words)
    if not m:m=re.fullmatch(r"我?(?:朝着?|对着?|向|冲着?)("+aims+r")(?:的方向)?吐息",words)
    if not m:m=re.fullmatch(r"我?"+verb+breath+r"(?:，|,)?(?:对准|瞄准|朝着?|向着?|喷向)("+aims+r")",words)
    if not m:return None
    chosen=aliases[m[1]]
    ids=[k for k,c in known if c["name"]==chosen]
    if isinstance(chosen,str) and len(ids)!=1:return None
    op={"op":"feature","name":NAME,**({"direction":chosen} if isinstance(chosen,int) else {"target":ids[0]})}
    ref=library.read(spec["ref"])
    row=next((s.strip() for s in ref["text"].splitlines() if re.match(re.escape(spec["ancestry"][:-1])+r"\s+"+spec["element"],s.strip())),None)
    if spec["ref"]!=REF:
        row=next((line for line in ref["text"].splitlines() if line.startswith("***吐息武器.")),None)
    if not row:return None
    evidence=[{"id":ref["id"],"title":ref["title"],"quote":line} for line in
              (row,"豁免成功则伤害减半。","使用吐息后，你必须完成一次长休或短休后才能再次使用。") if line in ref["text"]]
    place=world["location"];before=len(state["rolls"]);minutes=state["minutes"]
    local=local_scene(recent,place)
    try:lines=transactions.apply(state,[op],[ref],user_request=text,travel_context={"origin":place,"breath_scene":local})
    except ValueError as exc:
        return {"state":state,"world":world,"sources":[ref],"evidence":evidence,"plan":{},"outcomes":[],"fixed_reply":str(exc)}
    draft={"observations":"\n".join(lines),"location":place,"minutes":round(state["minutes"]-minutes,2),"memories":[],"canonical_scene":True}
    return {"sources":[ref],"recall":"","state":state,"plan":{"ops":[op],"verified":evidence,"citations":[ref["id"]],"road_scene":draft,"intrinsic_time_only":True},
            "outcomes":lines,"rolls":state["rolls"][before:]}


def bind_rule_extensions(
    *, attacks_provider, damage_module_provider, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, damage_module, transactions
    attacks = attacks_provider
    damage_module = damage_module_provider
    transactions = transactions_provider
