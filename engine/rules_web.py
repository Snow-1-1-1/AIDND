"""Web (PHB 287–288) on the tabletop's measured combat axis."""
from engine import rules_feats
from engine import barbarian_instinct
from engine import checks
from engine import initiative
from engine import rules_beasts
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_spell_hits
import re
from uuid import uuid4

NAME="蛛网术"
REF="phb:r287-1861"
SCHEMA="""蛛网术 cast.spell=蛛网术，point 是当前战线坐标尺数（也可给已定位的target），direction:1/-1 从源点朝该方向铺20尺；anchor 选 floor/wall/ceiling/pair/free。固定时须有当前已亲历场景含地板/墙/天花板，或两面支撑，能引用 anchor_quote；不能把玩家假设或引文中的示例当成现场。free 是悬空，施法者下回合开始坍塌。进入/回合开始由引擎自动敏捷豁免、束缚。web(mode:escape,actor)，用动作力量检定。web(mode:ignite,actor,point)，用已点燃的真火把触及5尺格；或 fire_quote 引用此处已见的着火物接触此格的正文及位置。web(mode:light_torch,actor)从自己背包取火把与火绒盒，用动作点燃。web(mode:cross,actor,feet)在非先攻中按已登记的当前位置穿行并结算本回合。重叠多张可选 web_id。法术不能额外提交同源ruling、effect、book_binding、豁免或自定DC。"""
SURFACE={"floor":r"地板|石板地|铺石地面|岩石地面|石质地面|石地|泥地|木地面|地面|洞底","wall":r"墙|石壁|岩壁|洞壁","ceiling":r"天花板|顶棚|穹顶|洞顶"}
PAIR=re.compile(r"两(?:侧|旁|边|面|棵|根|堵|座|株|块|端).{0,12}(?:墙|树|柱|岩壁|石壁|岩石|巨石|立柱)|(?:墙|树|柱|岩壁|石壁|巨石).{0,12}(?:和|与|至|之间).{0,12}(?:墙|树|柱|岩壁|石壁|巨石)")
FLAME=re.compile(r"(?:燃烧|燃着|点燃|燃起|着火|明火|火焰|火苗)")


SCHEMA+=" 蛛网源点point也接受[横向,纵向,高度]三维尺数；网格的row和height都是相对该源点的格数。"


def local_facts(ctx,place):
    return [m["text"] for m in ctx.get("世界档案",[]) if m.get("kind")=="event" and m.get("visible")
            and m.get("source")=="本次亲历 · "+place and m.get("epoch")==ctx.get("当前主角视角编号")]


def prepare(state,op,context):
    mode=op.get("anchor","free")
    checks.require(mode in {*SURFACE,"pair","free"},"蛛网固定方式须为 floor/wall/ceiling/pair/free。")
    terrain=(context or {}).get("web_terrain",[]) if (context or {}).get("origin")==state.get("scene_location","") else []
    if mode=="free":return {**op,"web_evidence":""}
    matcher=PAIR if mode=="pair" else re.compile(SURFACE[mode])
    quote=op.get("anchor_quote","")
    checks.require(isinstance(quote,str),"固定依据应引用现场描述。")
    quote=quote.strip().strip("“”").strip()
    rows=[row for row in terrain if not quote or quote in row]
    facts=[clause for row in rows for clause in re.split(r"[。！？；\n]",quote or row)]
    for clause in facts:
        if matcher.search(clause) and not re.search(r"没有|不存在|并无|如果|假如|没见到|并非|不见",clause):
            return {**op,"web_evidence":clause[:280]}
    raise ValueError("缺少此处已经观察到的固定面或两个固体支撑。请核对现场，或按未固定悬空施法。")


def rows(s):
    return s.get("web_areas",[])


def position(s,key):
    combat=s["combat"]
    battle=combat.get("positions",{}) if combat.get("active") else {}
    if key in battle:return battle[key]
    if key not in rules_effects.all_units(s):return None
    return s.get("scene_positions",{}).get(place_of(s,key),{}).get(key)


def place_of(s,key):
    c=checks.actor(s,key);here=s.get("scene_location","")
    if key in s["party"]:return c.get("travel_location",here) if c.get("travel_separated") else here
    return c.get("location",here)


def areas(s,key):
    return [w for w in rows(s) if w["place"]==place_of(s,key)]


def cast(s,op,out,key,dc):
    own=checks.actor(s,key);here=s.get("scene_location","")
    checks.require(here and place_of(s,key)==here,"先确定施法者实际所在地点。")
    checks.require(not op.get("targets"),"蛛网术选择区域源点。")
    positions=s.setdefault("scene_positions",{}).setdefault(here,{})
    if not s["combat"].get("active"):positions.setdefault(key,0)
    source=position(s,key);target=op.get("target")
    checks.require(source is not None and (not target or position(s,target) is not None and place_of(s,target)==here),"需要已确定的施法者和目标位置。")
    origin=rules_exploration_magic.location_point(op.get("point",position(s,target) if target else source))
    point,y,z=rules_exploration_magic.coords(origin)
    checks.require(not target or rules_exploration_magic.separation(origin,position(s,target))==0,"蛛网的目标地点与实际源点不一致。")
    checks.require(rules_exploration_magic.separation(source,origin)<=60,"蛛网源点超出60尺。")
    direction=op.get("direction",1);checks.require(type(direction) is int and direction in (-1,1),"蛛网延伸方向须为 1 或 -1。")
    mode=op.get("anchor","free");checks.require(mode=="free" or op.get("web_evidence"),"固定蛛网需核实实际支撑。")
    w={"id":uuid4().hex[:12],"owner":key,"caster":own["id"],"place":here,"point":point,"direction":direction,"anchor":mode,"evidence":op.get("web_evidence",""),
       "source":REF,"dc":dc,"until":own["concentration_until"],"created":s["minutes"],"burning":{},"burned":[]}
    s.setdefault("web_areas",[]).append(w)
    if y or z:w.update(y=y,z=z)
    label={"floor":"地面","wall":"墙面","ceiling":"顶面","pair":"两侧支撑","free":"悬空"}[mode]
    out.append(f"{own['name']}在坐标 {origin} 尺处向{'正' if direction==1 else '负'}方向铺开20尺蛛网，{label}，造成困难地形和轻度遮蔽。"+("未固定，将在施法者下一回合开始时坍塌。" if mode=="free" else "贴面厚5尺。" if mode in SURFACE else ""))


def column(w,p):
    if p is None:return None
    n=((p-w["point"])*w["direction"])//5
    return str(int(n)) if 0<=n<4 else None


def cell(w,p):
    if p is None:return None
    x,y,z=rules_exploration_magic.coords(p)
    row,height=int((y-w.get("y",0))//5),int((z-w.get("z",0))//5)
    if not 0<=row<(1 if w["anchor"]=="wall" else 4):return None
    if not 0<=height<(1 if w["anchor"] in {"floor","ceiling"} else 4):return None
    sq=square(w,x,row,height)
    return sq if sq not in w["burned"] else None


def square(w,p,row=0,height=0):
    n=column(w,p)
    if n is None:return None
    width=1 if w["anchor"]=="wall" else 4
    depth=1 if w["anchor"] in {"floor","ceiling"} else 4
    checks.require(type(row) is int and type(height) is int and 0<=row<width and 0<=height<depth,"所选5尺格超出该蛛网覆盖。")
    return n if row==height==0 else f"{n},{row},{height}"


def mark_turn_budget(s,key):
    c=checks.actor(s,key)
    if any(e.get("web_id") for e in c.get("effects",[])):
        s["combat"]["budgets"][key]["web_stopped_at_start"]=True


def ignite_fireball(s,key,point,out):
    center=rules_exploration_magic.coords(point)
    for w in areas(s,key):
        count=0
        for col in range(4):
            x=w["point"]+5*col*w["direction"]
            for row in range(1 if w["anchor"]=="wall" else 4):
                for height in range(1 if w["anchor"] in {"floor","ceiling"} else 4):
                    midpoint=(x+2.5*w["direction"],w.get("y",0)+5*row+2.5,w.get("z",0)+5*height+2.5)
                    if rules_exploration_magic.separation(center,midpoint)>20:continue
                    sq=square(w,x,row,height)
                    if sq in w["burning"] or sq in w["burned"]:continue
                    w["burning"][sq]={"actor":key,"at":s["minutes"]}
                    count+=1
        if count:out.append(f"火球点燃了 {count} 格蛛网，将在一轮内烧尽。")


def cleanse(s,w,key):
    c=checks.actor(s,key)
    if not any(e.get("web_id")==w["id"] for e in c.get("effects",[])):return
    c["effects"]=[e for e in c.get("effects",[]) if e.get("web_id")!=w["id"]]
    combat=s["combat"];budget=combat.get("budgets",{}).get(key,{})
    if combat.get("active") and budget.get("web_stopped_at_start") and rules_effects.speed(c)>0:
        budget.pop("web_stopped_at_start",None)
        if not budget.get("sentinel_stop") and key not in combat.get("surprised",[]):
            budget["feet"]=rules_effects.speed(c)*(1+int(bool(budget.get("dashed"))))


def service(s,out):
    battle=s["combat"].get("active");now=s["minutes"]
    for c in s["party"].values():
        if c.get("web_torch_until",float("inf"))<=now:
            c.pop("web_torch_until",None)
            others={e.get("torch_hand") for e in c.get("effects",[]) if e.get("minor_object") and e["name"]=="点燃的火把"}
            for h,i in c.get("hands",{}).items():
                if i=="点燃的火把" and h not in others:c["hands"][h]="";break
            inv=c.get("inventory",{})
            if inv.get("点燃的火把",0)>1:inv["点燃的火把"]-=1
            else:inv.pop("点燃的火把",None)
    for w in list(rows(s)):
        if w not in rows(s):continue
        owner=rules_effects.all_units(s).get(w["owner"],{})
        if owner.get("id")!=w["caster"] or owner.get("concentration")!=NAME or now>=w["until"]-1e-7:
            for k in rules_effects.all_units(s):cleanse(s,w,k)
            s["web_areas"].remove(w);continue
        if not battle:
            if w["anchor"]=="free" and now>=w["created"]+.09999:
                rules_effects.stop_concentration(s,w["owner"],out);continue
            for sq,b in list(w["burning"].items()):
                if now>=b["at"]+.09999:burn_out(s,w,sq,out)
        for k,c in rules_effects.all_units(s).items():
            if any(e.get("web_id")==w["id"] for e in c.get("effects",[])) and (place_of(s,k)!=w["place"] or cell(w,position(s,k)) is None):cleanse(s,w,k)


def burn_out(s,w,sq,out):
    w["burning"].pop(sq,None);w["burned"].append(sq)
    out.append("一格5尺蛛网烧尽。")
    for k in rules_effects.all_units(s):
        if place_of(s,k)==w["place"] and cell(w,position(s,k)) is None:cleanse(s,w,k)


def save(s,w,key,out):
    c=checks.actor(s,key)
    ok,_=checks.d20(s,out,c["name"]+" 蛛网术敏捷豁免",checks.save_bonus(s,key,"dex"),w["dc"],actor_key=key,save_ability="dex",context={"spell_caster":w["owner"],**barbarian_instinct.native(s,key,NAME)})
    if ok or rules_spell_hits.immunity(c,"束缚"):return
    if not any(e.get("web_id")==w["id"] for e in c.get("effects",[])):
        c.setdefault("effects",[]).append({"name":"束缚","source":NAME,"caster_id":w["owner"],"concentration":True,"web_id":w["id"],"until":w["until"]})
        out.append(c["name"]+"被蛛网束缚。")


def turn_start(s,key,out):
    for w in list(rows(s)):
        if w["anchor"]=="free" and w["owner"]==key:
            out.append("悬空蛛网坍塌。");rules_effects.stop_concentration(s,key,out);continue
        for sq,b in list(w["burning"].items()):
            if b["actor"]==key:burn_out(s,w,sq,out)
        if place_of(s,key)!=w["place"] or checks.actor(s,key)["status"] in {"dead","escaped"}:continue
        n=cell(w,position(s,key))
        if n is None:continue
        if n in w["burning"]:
            damage=attacks.damage_roll(s,"2d4",out,"燃烧的蛛网")
            damage_module.harm(s,key,damage,out,w["owner"],damage_type="火焰",spell=True)
        if w in rows(s) and checks.actor(s,key)["status"]!="dead":save(s,w,key,out)


def difficult(s,key,start,end,other=(),*,y=0,z=0):
    segments=list(other)
    for w in areas(s,key):
        for n in range(4):
            if cell(w,[w["point"]+(n+0.5)*5*w["direction"],y,z]) is None:continue
            a=w["point"]+5*n*w["direction"];b=a+5*w["direction"]
            a,b=max(min(a,b),min(start,end)),min(max(a,b),max(start,end))
            if a<b:segments.append((a,b))
    total=0;last=-float("inf")
    for a,b in sorted(segments):
        total+=max(0,b-max(a,last));last=max(last,b)
    return total


def obscured(s,key,target,ctx):
    if ctx.get("sense") not in {"sight","视觉"} or ctx.get("skill")!="察觉":return False
    point=position(s,target) if target else ctx.get("point",position(s,key))
    return point is not None and any(cell(w,point) is not None for w in areas(s,key))


def walk(s,key,start,end,out,forced=False,*,y=0,z=0):
    battle=s["combat"].get("active");webs=areas(s,key)
    interrupt=lambda a,b:rules_feats.interrupt_move(s,key,a,b,out) if battle and not forced else b
    if not webs or start==end:return interrupt(start,end)
    # A previous obstacle can split a move at a fractional foot. Check web
    # boundaries and the endpoint even when the remaining move is under a foot.
    points={end}
    for w in webs:
        for n in range(5):
            edge=w["point"]+5*n*w["direction"]
            for p in (edge,edge-w["direction"]):
                if min(start,end)<p<max(start,end):points.add(p)
    prev=start
    old={w["id"] for w in webs if cell(w,[start,y,z]) is not None}
    for p in sorted(points,reverse=end<start):
        new={w["id"] for w in webs if cell(w,[p,y,z]) is not None}
        if old==new:continue
        actual=interrupt(prev,p)
        if actual!=p:return actual
        for w in areas(s,key):
            if w["id"] in old-new:cleanse(s,w,key)
            if w["id"] in new-old and (not battle or rules_beasts.on_turn(s,key)):save(s,w,key,out)
        if not forced and any(e.get("web_id") for e in checks.actor(s,key).get("effects",[])):return p
        prev=p
        old=new
    return interrupt(prev,end)


def operate(s,op,out,ctx=None):
    key=op.get("actor","hero");c=checks.actor(s,key);mode=op.get("mode");here=s.get("scene_location","")
    checks.require(place_of(s,key)==here,"行动者不在此处。")
    if mode=="light_torch":
        inventory=c.get("inventory",{});checks.require(inventory.get("火把",0)>=1 and inventory.get("火绒盒",0)>=1,"点火需要一支真实火把和火绒盒。")
        checks.require(not any(e["name"]=="点燃的火把" for e in c.get("effects",[])),"已点燃一支火把。")
        hand=next((h for h in ("main","off") if not c.get("hands",{}).get(h)),None)
        checks.require(hand,"需要一只空手持火把。");initiative.spend(s,key,"action");inventory["火把"]-=1
        if not s["combat"].get("active"):initiative.clock(s,.1)
        c["hands"][hand]="点燃的火把"
        inventory["点燃的火把"]=inventory.get("点燃的火把",0)+1
        c["web_torch_until"]=s["minutes"]+60
        c["effects"].append({"name":"点燃的火把","source":"PHB 153","until":s["minutes"]+60,"torch_hand":hand})
        out.append(c["name"]+"点燃一支火把，可燃烧一小时。");return
    webs=areas(s,key)
    if op.get("web_id"):webs=[w for w in webs if w["id"]==op["web_id"]]
    if mode=="cross":
        checks.require(not s["combat"].get("active") and webs,"非战斗穿网需有当前场景的蛛网。")
        p=position(s,key);checks.require(p is not None,"穿行者需要有记录的位置。")
        x,y,z=rules_exploration_magic.coords(p)
        feet=checks.integer(op.get("feet"),-10000,10000,"穿行距离");speed=rules_effects.speed(c)
        checks.require(abs(feet)+difficult(s,key,x,x+feet,y=y,z=z)<=speed,"本回合移动不足。")
        turn_start(s,key,out)
        if rules_effects.speed(c)>0:
            end=walk(s,key,x,x+feet,out,y=y,z=z)
            s["scene_positions"][here][key]=[end,y,z] if isinstance(p,(list,tuple)) else end
        out.append(f"{c['name']}从战线 {p} 尺处出发，本回合停在 {position(s,key)} 尺处。")
        initiative.clock(s,.1);return
    if mode=="escape":webs=[w for w in webs if any(e.get("web_id")==w["id"] for e in c.get("effects",[]))]
    elif mode=="ignite":webs=[w for w in webs if column(w,op.get("point")) is not None] if type(op.get("point")) is int else []
    else:raise ValueError("蛛网行动应为 escape/cross/ignite/light_torch。")
    checks.require(len(webs)==1,"需指定一片在场、仍束缚本人或可触及的真实蛛网。")
    w=webs[0]
    if mode=="escape":
        initiative.spend(s,key,"action")
        ok=checks.resolve_check(s,{"actor":key,"ability":"str","dc":w["dc"],"reason":"挣脱蛛网力量检定"},out)
        if ok:cleanse(s,w,key);out.append(c["name"]+"挣脱该片蛛网。")
        if not s["combat"].get("active"):initiative.clock(s,.1)
    else:
        p=op["point"];sq=square(w,p,op.get("row",0),op.get("height",0));checks.require(sq not in w["burning"] and sq not in w["burned"],"此格已经点燃或烧尽。")
        contact=[p,w.get("y",0)+5*op.get("row",0),w.get("z",0)+5*op.get("height",0)]
        reach=rules_exploration_magic.known_distance(position(s,key),contact)
        checks.require(reach is not None and reach<=5,"明火必须实际触及这一格。")
        lit=any(e["name"]=="点燃的火把" and e["until"]>s["minutes"] and "点燃的火把" in c.get("hands",{}).values() for e in c.get("effects",[]))
        quote=op.get("fire_quote","")
        fire=(ctx or {}).get("web_terrain",[]) if (ctx or {}).get("origin")==here else []
        if not lit:
            checks.require(isinstance(quote,str) and FLAME.search(quote) and re.search(r"(?:坐标|战线)\s*"+str(p)+r"\s*尺",quote) and any(quote in a for a in fire)
                      and not re.search("没有|熄灭|幻象|魔法光|不灭明焰",quote),"缺少真实的明火触及该格。")
        initiative.spend(s,key,"action");
        if not s["combat"].get("active"):initiative.clock(s,.1)
        checks.require(w in rows(s),"着火前蛛网已经消散。")
        w["burning"][sq]={"actor":key,"at":s["minutes"]}
        out.append("这一个5尺立方的蛛网开始燃烧，将在一轮内烧尽。")


def scene(ctx,plan,public,state):
    ops=plan.get("ops",[])
    if not ops or not public:return None
    initial=ctx.get("权威角色与战局",{})
    previous=[w for w in initial.get("web_areas",[]) if w["place"]==ctx.get("当前地点")]
    if not all(o.get("op")=="cast" and o.get("spell")==NAME or o.get("op")=="web" or
               o.get("op")=="end_concentration" and any(w["owner"]==o.get("actor","hero") for w in previous) for o in ops):return None
    if re.search(r"顺便|然后.{0,16}(?:问|看|观察|告诉|搜索|调查)|再.{0,6}(?:打量|交谈)",ctx.get("输入","")):return None
    line="\n".join(public);place=ctx["当前地点"]
    return {"observations":line,"minutes":max(0,state["minutes"]-initial.get("minutes",state["minutes"])),
            "location":place,"canonical_scene":True,"memories":[{"kind":"event","topic":"蛛网术的现场变化","source":"现场","text":line,"witness":line,"audience":"hero"}]}


def bind_rule_extensions(
    *, attacks_provider, damage_module_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, damage_module
    attacks = attacks_provider
    damage_module = damage_module_provider
