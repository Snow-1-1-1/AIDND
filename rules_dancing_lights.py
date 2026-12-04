"""PHB p.230. Floating lights share one spell and never act as creatures."""
import re
NAME = "舞光术"
REF = "phb:r230-350"
HUMANOID = "中型类人光影"
SHAPES = {"火把", "灯笼", "光球", HUMANOID}
LIMIT = "每处仅发出半径10尺微光。人形没有实体、感官或攻击能力；光线可供现场观察，看到什么仍取决于观察者的位置和感官。"
SCHEMA = ("舞光术用 cast.lights:{form:火把/灯笼/光球/中型类人光影,points:[现场绝对尺坐标]}。"
          "同一战线用数字；已量明空间坐标可逐盏传[x,y,z]。实际位置离开战线时，仅说‘向前’没有方向，需给出绝对点。"
          "四灯合为中型类人光影时给一个点。各自分开的灯必须各有20尺内的同术邻灯，可成两对。"
          "之后用 dancing_lights:{actor,points:[按当前灯序的新绝对位置]} 或 delta:整体平移尺数；每盏最多移动60尺、耗附赠动作。"
          "可用一个附赠动作将四盏现存光移到同一点，并传 form:中型类人光影 合为一处。"
          "施法或移动至有实际阻碍/全身掩护的路径须传clear_path:false。点是同一场景的位置，不能指定远程房间、跟随目标或让灯侦察回报。"
          + LIMIT)


def owned(state, key):
    who=state["party"].get(key,{})
    return [s for s in state.get("light_sources",[]) if s["name"]==NAME and s.get("caster_uid")==who.get("id")
            and who.get("concentration")==NAME and s["until"]>state["minutes"]+1e-8]


def caster_place(state,key):
    card=state["party"].get(key,{})
    return card.get("travel_location") if card.get("travel_separated") else state.get("scene_location","")


def positions(state,key,data,default):
    import rules as r
    here=state.get("scene_location","")
    r.require(caster_place(state,key)==here and data.get("place",here)==here,"光源位置须在施法者所在的实际场景。")
    r.require(data.get("clear_path",True) is True,"到光源的路径受到阻挡。")
    values=data.get("points",default)
    r.require(isinstance(values,list) and 1<=len(values)<=4,"请给出一至四个光源位置。")
    return [r.exploration_magic.location_point(n) for n in values]


def neighbors(points,shape):
    import rules as r
    if shape==HUMANOID:
        r.require(len(points)==1,"四个光源合成中型类人光影时，只需指定一个位置。")
    else:
        r.require(all(any(i!=j and r.exploration_magic.separation(a,b)<=20 for j,b in enumerate(points)) for i,a in enumerate(points)),
                  "每个分开的光源须在同次施法的另一个光源20尺内；单独一处可选择四灯合成中型类人光影。")


def cast(state,key,op,out):
    import rules as r
    c=r.actor(state,key); origin=r.exploration_magic.pos(state,key)
    r.require(not (op.get("target") or op.get("object") or op.get("targets")),"舞光术指定空中的位置。")
    data=op.get("lights",{})
    r.require(isinstance(data,dict),"请指定舞光术的形态和位置。")
    r.require(op.get("clear_path",True) is True and op.get("place",caster_place(state,key))==caster_place(state,key),
              "光源的位置需要在当前场景且其路径通畅。")
    shape=data.get("form","光球")
    r.require(shape in SHAPES,"光源形态可选火把、灯笼、光球，或四灯合成的中型类人光影。")
    center=op.get("point",origin)
    pts=positions(state,key,data,[center]*(1 if shape==HUMANOID else 4))
    r.require(all(r.exploration_magic.separation(x,origin)<=120 for x in pts),"舞光术的施法距离为120尺。")
    neighbors(pts,shape)
    for i,p in enumerate(pts,1):
        state.setdefault("light_sources",[]).append({"name":NAME,"rank":0,"caster":key,"caster_uid":c["id"],
            "place":caster_place(state,key),"point":p,"until":c["concentration_until"],"form":shape,"lamp":i})
    out.append(f"{c['name']}在当前地点的"+display(pts,shape)+"；每处发出半径10尺微光，专注至多1分钟。")
    r.exploration_magic.service(state,out)


def label(p):
    return "（"+"，".join(map(str,p))+"）" if isinstance(p,(tuple,list)) else str(p)


def display(pts,shape):
    if shape==HUMANOID:return f"{label(pts[0])}尺处形成一个中型类人的模糊光影"
    return "、".join(map(label,pts))+f"尺处悬起{len(pts)}盏{shape}"


def move(state,op,out):
    import rules as r
    key=op.get("actor","hero"); lights=owned(state,key)
    r.require(lights,"当前没有本人正在专注的舞光术。")
    r.require(lights[0]["place"]==caster_place(state,key),"光源仍停在原处，新地点与它的距离尚未量明。")
    r.require(("delta" in op)!=("points" in op),"请指定整体平移的尺数，或依灯序给出新位置。")
    delta=r.integer(op.get("delta",0),-60,60,"附赠动作整体平移尺数")
    defaults=[]
    if "delta" in op:
        r.exploration_magic.axis_point(r.exploration_magic.pos(state,key),label="施法者")
        defaults=[r.exploration_magic.axis_point(s["point"],label="光源")+delta for s in lights]
    pts=positions(state,key,op,defaults)
    r.require(len(pts)==len(lights),"需要为当前每个光源指定位置。")
    origin=r.exploration_magic.pos(state,key)
    r.require(all(r.exploration_magic.separation(x,origin)<=120 for x in pts),"只能将光源移至120尺施法距离内。")
    r.require(all(r.exploration_magic.separation(x,s["point"])<=60 for x,s in zip(pts,lights)),"一个附赠动作每盏最多移动60尺。")
    neighbors(pts,lights[0]["form"])
    combine=op.get("form")==HUMANOID and lights[0]["form"]!=HUMANOID
    if combine:r.require(len(lights)==4 and all(p==pts[0] for p in pts),"要合为中型类人光影，须让四个现存光源移动到同一点。")
    else:r.require(op.get("form",lights[0]["form"])==lights[0]["form"],"需重新施法选择其他灯形。")
    r.spend(state,key,"bonus")
    # A light can pass entirely through Darkness in a single 60 ft move.
    for dark in state.get("light_sources",[]):
        if dark["name"]!="黑暗术" or r.exploration_magic.obscured(state,dark):continue
        where,center=r.exploration_magic.anchor_position(state,dark)
        if where==lights[0]["place"] and any(r.exploration_magic.segment_sphere(s["point"],p,center,25) for s,p in zip(lights,pts)):
            out.append("光源移动途中与黑暗术相交，整次舞光术解除。")
            r.effects.stop_concentration(state,key,out)
            if not state["combat"].get("active"):r.clock(state,.1)
            return
    for s,p in zip(lights,pts):s["point"]=p
    if combine:
        for s in lights[1:]:state["light_sources"].remove(s)
        lights[0]["form"]=HUMANOID;pts=pts[:1]
    out.append("以附赠动作移动舞光术光源，"+display(pts,lights[0]["form"])+"。")
    if not state["combat"].get("active"):r.clock(state,.1)


def out_of_range(state,src):
    import rules as r
    key=src["caster"]
    # Named places are not coordinates. On crossing a scene boundary the lights
    # stay behind; do not infer 121 ft merely because the place name changed.
    if caster_place(state,key)!=src["place"]:return False
    if caster_place(state,key)==state.get("scene_location",""):
        position=r.exploration_magic.pos(state,key)
    else:position=state.get("scene_positions",{}).get(src["place"],{}).get(key)
    d=r.exploration_magic.known_distance(position,src["point"])
    return d is not None and d>120


def sheet(state,key):
    lights=owned(state,key)
    if not lights:return {}
    here=caster_place(state,key)
    return {"dancing_lights":{"shape":lights[0]["form"],"at_scene":here==lights[0]["place"],"place":lights[0]["place"],
                             "points":[v["point"] for v in lights],"until":lights[0]["until"],"source":REF}}


def _cave_light(state,key,target,point=None):
    """Ambient darkness is documented in these mapped interiors (campaign L251)."""
    import rules as r
    place=state.get("scene_location","")
    if not place.startswith("克拉摩窝点"):return
    import adventure_bridge as bridge
    import adventure_kennel as kennel
    if place not in {kennel.ROOM,kennel.HALL,bridge.FORK,bridge.WEST,bridge.UNDER,bridge.TOP}:return
    local_units=[(k,c) for k,c in r.effects.all_units(state).items() if r.hiding._where(state,k)==place]
    glowing={k for k,c in local_units if "妖火" in r.conditions.all_names(c)}
    if r.hiding._where(state,key)!=place or (target and r.hiding._where(state,target)!=place):return
    here=r.exploration_magic.pos(state,key)
    if point is None:point=r.exploration_magic.pos(state,target) if target else here
    card=r.actor(state,key);dist=r.exploration_magic.known_distance(point,here)
    if dist is None:return
    light=r.exploration_magic.illumination(state,point,place)
    if light=="魔法黑暗":return
    for k,c in local_units:
        d=r.exploration_magic.known_distance(r.exploration_magic.pos(state,k),point)
        if d is None:continue
        if k in glowing and d<=10 and light=="环境光":light="微光"
        for e in c.get("effects",[]):
            bright={"点燃的火把":20,"点亮的提灯":30}.get(e["name"])
            if not bright or (e.get("until") is not None and e["until"]<=state["minutes"]):continue
            if d<=bright:return "明亮"
            if d<=2*bright and light=="环境光":light="微光"
    if light=="明亮":return light
    dark=card.get("darkvision",0)
    if "darkvision" not in card and card.get("species") and (block:=r.forms.block(card["species"])):
        match=re.search(r"\*\*感官\*\*[^\n]*?黑暗视觉\s*(\d+)\s*尺",block[-1])
        if match:dark=int(match[1])
    true=r.images.truesight(card)
    blind=r.conditions.blindsight(card,r.conditions.all_names(card))
    if (true and true>=dist) or (blind and blind>=dist):return "明亮"
    if light=="环境光" and dist<=120 and "魔鬼视界" in card.get("choices",{}).get("魔能祈唤",[]):return "明亮"
    if dark and dark>=dist:return "明亮" if light=="微光" else "微光"
    return "微光" if light=="微光" else "黑暗"


def sight(state,key,target,op):
    return (op.get("sense") in {"sight","视觉"} and op.get("skill")=="察觉"
            and _cave_light(state,key,target,op.get("point"))=="微光")


def naturally_unseen(state,key,target):
    return _cave_light(state,key,target)=="黑暗"


def declared(text):
    if NAME not in text or re.search(r"如果|假如|假设|要是|能否|能不能|可不可以|是否|想知道|请问|查规则|查手册|规则咨询|查条文|原文|不(?:要|想|打算)?施|[?？]",text):return False
    return bool(re.search(r"(?:^|[：:，,。；;])\s*(?:我)?(?:现在|此刻|接着|随后|决定|要)?(?:施法让|施放舞光术|施展舞光术)",text))


def direction(state,op,request):
    """A planner may not silently turn an unmeasured 'forward' into east or west."""
    if not request or not re.search(r"(?:前方|后方|面前|身前|向前|往前|朝前|向后|往后|朝后)(?:面|方|平移|移动|挪动|移|挪|约|大约|\s){0,3}[0-9一二三四五六七八九十百两]+尺",request):return
    if re.search(r"[（(\[]\s*-?\d+\s*[,，]\s*-?\d+\s*[,，]\s*-?\d+\s*[）)\]]",request):return
    import rules as r
    r.exploration_magic.axis_point(r.exploration_magic.pos(state,op.get("actor","hero")),label="施法者")
