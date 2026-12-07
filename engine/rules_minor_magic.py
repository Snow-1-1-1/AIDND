"""Druidcraft, Prestidigitation and Thaumaturgy. Consequences attach to actual scene objects."""
from engine import scene_coordinates as geo
from engine import checks
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_silence
import re
import uuid

from books import library

DRUID="德鲁伊伎俩"
PREST="魔法伎俩"
THAUM="奇术"
REF={DRUID:"phb:r236-526",PREST:"phb:r267-383",THAUM:"phb:r282-962"}
WEATHER="dmg:r83-450"
MODES={DRUID:set("forecast bloom germinate bud sensory ignite extinguish".split()),
       PREST:set("sensory ignite extinguish clean soil chill warm flavor mark trinket image".split()),
       THAUM:set("voice flame tremor sound open close eyes".split())}
PERSIST=set("chill warm flavor mark trinket image voice flame tremor eyes forecast".split())
SUBJECT=set("bloom germinate bud ignite extinguish clean soil chill warm flavor mark flame open close".split())
PLANTS={"bloom":("花","绽放"),"germinate":("种子","破壳"),"bud":("叶蕾","发芽")}
CONTRACTS = {
    name: (f"{name}用cast.utility={{mode,point,subject,holder,detail,channel}}。可选mode：" + "、".join(sorted(modes)) +
           "。point为现场绝对尺数，subject为有现场依据的物品名或id，holder为持有人。channel为sound/sight/smell/touch，detail描述所求细节。"
           + ("多项持续效果超限时让玩家选择，minor_dismiss(effect_id)用动作解除。" if name in (PREST,THAUM) else ""))
    for name,modes in MODES.items()
}
SCHEMA = "\n".join(CONTRACTS.values())

def label(raw):
    value=checks.string(raw,"效应细节",70)
    checks.require(not re.search(r"免疫|获得.+(?:经验|金币|等级)|永久变|强迫|受到.+伤害|直接杀死|自动成功",value),"此戏法只产生原文列出的效果。")
    return value


def actor_point(s,key):
    here,pos=rules_silence.location(s,key)
    if pos is None and key=="hero" and here==s.get("scene_location"):pos=0
    checks.require(here and pos is not None,"需要确定施法者或持有者在场景中的实际位置。")
    return here,pos


def legacy(s,key,spell):
    for tag,b in s.get("book_bindings",{}).items():
        if (b.get("source")==REF[spell] and b.get("name")==spell and b.get("actor")==key and
                b.get("until") is not None and b["until"]>s["minutes"]):
            yield tag,b


def object_location(s,obj):
    if obj.get("minor_custody"):return None,None
    if holder:=obj.get("holder"):
        c=rules_effects.all_units(s).get(holder)
        if not c or c.get("id")!=obj.get("holder_uid") or c.get("inventory",{}).get(obj["name"],0)<1:return None,None
        here,pos=rules_silence.location(s,holder)
        return here,0 if pos is None and holder=="hero" else pos
    return obj.get("place"),obj.get("point")


def trade(s,op):
    """Only explicit item identity or sale of the whole stack identifies a marked copy."""
    key=op.get("actor","hero");card=checks.actor(s,key);receipt=card["inventory_history"][-1]
    name=receipt["item"];merchant=receipt["merchant"];place=s.get("scene_location")
    quantity=card["inventory"].get(name,0)
    objects=s.get("light_objects",{})
    selected=op.get("object_id")
    if op.get("side")=="buy" and selected:
        obj=objects.get(selected,{})
        checks.require(obj.get("name")==name and obj.get("minor_custody")=={"merchant":merchant,"place":place},"无法确认买回的是先前交给该商人的同一件实物。")
        obj.pop("minor_custody");obj.update(holder=key,holder_uid=card["id"]);return
    if op.get("side")!="sell":return
    attached=[obj for obj in objects.values() if obj.get("holder")==key and obj.get("holder_uid")==card["id"] and obj["name"]==name]
    if selected:
        checks.require(any(obj["id"]==selected for obj in attached),"所选实物不在出售者的这批物件中。")
    if not attached:return
    count=-receipt["quantity"];previous=quantity+count
    if op.get("plain") is True:
        checks.require(not selected and count<=previous-len(attached),"出售数量超过这摞中可确认的普通物件数量。")
        sold=[]
    elif not quantity:sold=attached
    elif selected:
        sold=[obj for obj in attached if obj["id"]==selected]
        checks.require(len(sold)==1 and count-1<=previous-len(attached),"所选实物不在出售者的这批物件中。")
    else:
        raise ValueError("同名物品含有持续标记，请说明出售有标记的哪件，或选择普通那件。")
    for obj in sold:
        obj.update(holder=None,holder_uid=None,minor_custody={"merchant":merchant,"place":place})


def consumed(s,key,name,reason):
    """An actual final use ends effects on this instance; buying the same type cannot restore it."""
    if re.search(r"未|没有|并非|以免|防止|如果|假如",reason):return
    if not re.search(r"耗尽|已用完|彻底(?:耗用|消耗|销毁|烧毁)|完全(?:消耗|烧毁)|烧成灰|化为灰烬|已吃完|已饮尽",reason):return
    c=checks.actor(s,key)
    for obj in s.get("light_objects",{}).values():
        if obj.get("holder")!=key or obj.get("holder_uid")!=c["id"] or obj["name"]!=name:continue
        for light in list(s.get("light_sources",[])):
            if light.get("object_id")==obj["id"]:rules_exploration_magic.finish(s,light,"附着的实物已消耗")
        for row in list(s.get("minor_effects",[])):
            if row.get("object_id")==obj["id"]:clear(s,row)
        obj.update(holder=None,holder_uid=None,minor_custody={"state":"已消耗","last_place":s.get("scene_location")})


def observed(s,op,key,ctx):
    """Bind a new subject to evidence from the current place before spending the action."""
    spec=op.get("utility")
    checks.require(isinstance(spec,dict),"请按条文选择这次戏法的具体效果。")
    mode=spec.get("mode")
    checks.require(mode in MODES[op["spell"]],"这个法术没有所选效果。")
    checks.require(not op.get("targets") and not op.get("target") and not op.get("via_familiar"),"请指定戏法的现场位置或真实物件。")
    spec={k:v for k,v in spec.items() if v is not None}
    if isinstance(spec.get("point"),str):
        match=re.fullmatch(r"\s*(?:(?:战线|坐标)\s*)?(-?\d+)\s*(?:尺处|英尺|尺)?\s*",spec["point"])
        if match:spec["point"]=int(match[1])
    if mode=="forecast":
        spec["weather_facts"]=(ctx or {}).get("web_terrain",[]) if (ctx or {}).get("origin")==s.get("scene_location") else []
        spec["weather_reports"]=(ctx or {}).get("weather_reports",[]) if (ctx or {}).get("origin")==s.get("scene_location") else []
    if mode not in SUBJECT:return {**op,"utility":spec}
    raw=checks.string(spec.get("subject"),"作用的物件",90)
    here,own=actor_point(s,key)
    objects=s.get("light_objects",{})
    if raw in objects:
        obj=objects[raw];name=obj["name"];holder=obj.get("holder")
        checks.require(not obj.get("minor_custody"),"需要先核实这件实物现由谁持有。")
    else:
        name=raw;holder=spec.get("holder");obj=None
        if holder is None and checks.actor(s,key).get("inventory",{}).get(name,0)>0 and "point" not in spec:holder=key
    facts=(ctx or {}).get("web_terrain",[]) if (ctx or {}).get("origin")==here else []
    evidence=[clause for line in facts for clause in re.split(r"[。！？；，,\n]",re.sub(r"((?:战线|坐标|标尺)\s*-?\d+\s*尺处)[，,](?=\s*(?:有|是|立着|放着|摆着))",r"\1",line))
              if name in clause and not re.search(r"假如|如果|并没有|不存在",clause)]
    if holder:
        place,p=actor_point(s,holder)
        checks.require(place==here and checks.actor(s,holder).get("inventory",{}).get(name,0)>0,"找不到所指持有人实际携带的物件。")
    else:
        if not obj:
            candidates=[v for v in objects.values() if v["name"]==name and not v.get("minor_custody") and v.get("holder") is None and v["place"]==here and
                        ("point" not in spec or spec["point"]==v["point"])]
            checks.require(len(candidates)<=1,"同名物件不止一个，请选择具体位置或物件编号。")
            obj=next(iter(candidates),None)
        if obj:
            checks.require(obj["place"]==here,"这个物件在另一地点。");p=obj["point"]
        else:
            ground=[v for v in s.get("ground_items",[]) if v["item"]==name and v["location"]==here and v.get("quantity",0)>0 and v.get("position") is not None]
            points={tuple(geo.to_xyz(v["position"])) for v in ground}
            for clue in evidence:
                points.update((int(m[1]),0,0) for m in re.finditer(r"(?:战线|坐标|标尺)\s*(-?\d+)\s*尺",clue))
                if re.search(r"(?:脚下|手边|面前|伸手可及)",clue):points.add(tuple(geo.to_xyz(own)))
            if "point" in spec:points.intersection_update({tuple(geo.to_xyz(spec["point"]))})
            checks.require(len(points)==1,"先核实这件物品在现场的位置，才能确定是否在施法距离内。")
            p=geo.pack_point(*points.pop())
            aliases=[v for v in objects.values() if not v.get("holder") and not v.get("minor_custody") and v["place"]==here and v["point"]==p and
                     (v["name"].endswith(name) or name.endswith(v["name"])) and any(v["name"] in clue for clue in evidence)]
            checks.require(len(aliases)<=1,"这个简称可能指同处的多件物品，请说明指哪件。")
            if aliases:obj=aliases[0];name=obj["name"]
    checks.require("point" not in spec or spec["point"]==p,"给定位置与实物不符。")
    spec.update(subject=name,holder=holder,point=p)
    if not obj:obj=rules_exploration_magic.source_object(s,key,{"name":name,"holder":holder},p)
    props=obj.setdefault("minor_facts",{})
    # Only established observations or printed item identities provide prerequisites.
    for clue in evidence:
        placed=re.findall(r"(?:战线|坐标|标尺)\s*(-?\d+)\s*尺",clue)
        if placed and p not in map(int,placed):continue
        lock=r"未上锁|未锁|还没上锁|没有上锁|没有锁住|没上锁|没锁|锁得严严实实|锁着|牢牢锁住|上锁|锁住"
        target=re.escape(raw if raw not in objects else name)
        claim=re.search(target+r"(?:现在|目前|依然|仍然|已经|已|重新|被|还|是|又|牢牢)*("+lock+r")|("+lock+r")(?:的)?"+target,clue)
        if claim:
            status=claim[1] or claim[2]
            props["locked"]=not bool(re.search("未|没",status))
    if any(re.search(r"不(?:大于|超过)|小于|不到|至多",v) and re.search(r"[一1]\s*立方尺",v) for v in evidence):props["small_volume"]=True
    if any(re.search(r"(?:超过|大于)\s*[一1]\s*立方尺",v) and not re.search(r"不(?:超过|大于)",v) for v in evidence):props["small_volume"]=False
    if any(re.search(r"正燃烧|火焰正|正在燃烧|已经点燃|燃着|烧着",v) for v in evidence):props.setdefault("lit",True)
    if any(re.search(r"已熄灭|未点燃|还没点燃",v) for v in evidence):props.setdefault("lit",False)
    if name in {"点燃的火把","点燃的蜡烛"}:props["lit"]=True
    if any(re.search(r"活着的|活体|仍在生长|正在生长",v) for v in evidence):props["living"]=True
    spec["object_id"]=obj["id"]
    return {**op,"utility":spec}


def clear(s,row):
    if row["mode"]=="trinket":
        item=row["temporary_item"]
        for c in rules_effects.all_units(s).values():
            c.get("inventory",{}).pop(item,None)
            for hand,name in c.get("hands",{}).items():
                if name==item:c["hands"][hand]=""
        s["ground_items"]=[v for v in s.get("ground_items",[]) if v["item"]!=item]
    s["minor_effects"].remove(row)


def service(s):
    for row in list(s.get("minor_effects",[])):
        if row.get("end_after_turn") and s.get("combat",{}).get("active"):continue
        if s["minutes"]+1e-8>=row["until"]:clear(s,row)
    for obj in s.get("light_objects",{}).values():
        props=obj.get("minor_facts",{})
        if obj.get("holder") and "minor_facts" in obj and not obj.get("minor_custody") and object_location(s,obj)[0] is None:
            obj.update(holder=None,holder_uid=None,minor_custody={"last_place":s.get("scene_location"),"state":"去向待核"})
        if props.get("fuel_until",float("inf"))<=s["minutes"]+1e-8:
            props["lit"]=False;props.pop("fuel_until");props["fuel_left"]=0
            if obj.get("holder") and obj["name"] in {"点燃的蜡烛","点燃的火把"}:
                c=rules_effects.all_units(s).get(obj["holder"],{})
                if c.get("id")==obj.get("holder_uid"):
                    inv=c.get("inventory",{});inv[obj["name"]]=max(0,inv.get(obj["name"],0)-1)
                    hand=props.get("hand")
                    if c.get("hands",{}).get(hand)==obj["name"]:c["hands"][hand]=""
        if props.get("lit") and props.get("fuel_until") and obj["name"] in {"点燃的蜡烛","点燃的火把"}:
            for k,c in rules_effects.all_units(s).items():
                fx=next((e for e in c.get("effects",[]) if e.get("minor_object")==obj["id"]),None)
                owns=(k==obj.get("holder") and c["id"]==obj.get("holder_uid") and obj["name"] in c.get("hands",{}).values())
                if fx and not owns:c["effects"].remove(fx)
                elif not fx and owns:
                    hand=next(k for k,v in c["hands"].items() if v==obj["name"]);props["hand"]=hand
                    c["effects"].append({"name":obj["name"],"source":"PHB 153","until":props["fuel_until"],"torch_hand":hand,"minor_object":obj["id"]})


def turn_end(s,key):
    for row in list(s.get("minor_effects",[])):
        if row.get("end_after_turn") and row["owner"]==key and s["combat"]["round"]>=row["end_after_turn"]:clear(s,row)


def dismiss(s,op,out):
    key=op.get("actor","hero")
    effect=op.get("effect_id")
    for spell in (PREST,THAUM):
        for tag,b in legacy(s,key,spell):
            if effect=="legacy:"+tag:
                initiative.spend(s,key,"action")
                book_actions.finish_binding(s,tag,"施法者以动作解散")
                if not s["combat"].get("active"):initiative.clock(s,.1)
                out.append("你解散了"+b["subject"]+"上的"+spell+"效果。");return
    row=next((v for v in s.get("minor_effects",[]) if v["id"]==effect),None)
    checks.require(row and row["owner_id"]==checks.actor(s,key)["id"] and row["spell"] in {PREST,THAUM},"只能解散自己仍然存在的一个魔法伎俩或奇术效果。")
    initiative.spend(s,key,"action")
    clear(s,row)
    if not s["combat"].get("active"):initiative.clock(s,.1)
    out.append("你解散了"+row["text"]+"。")


def weather_reports(memories,here,epoch):
    return [m for m in memories if m.get("kind")=="event" and m.get("visible") and m.get("epoch")==epoch
            and m.get("source")=="本次亲历 · "+here and type(m.get("time")) in (int,float)
            and m.get("topic") not in REF and "预兆持续一轮" not in m.get("text","")]


def forecast(s,here,facts,reports):
    """The DMG weather table establishes as-yet-undetermined weather once per local game day."""
    ref=library.read(WEATHER)
    checks.require(ref and all(x in ref["text"] for x in ("1~14","1~12","强风","小雨或小雪")),"未读到本地城主指南天气表。")
    days=s.setdefault("minor_forecasts",{}).setdefault(here,{})
    start=s["minutes"];stop=start+1440;boundary=(int(start//1440)+1)*1440
    stated=[]
    for report in reports:
        m=re.search(r"(?:未来|接下来)(?:24|二十四)小时(?:的天气)?(?:都|将|为|是|以|预计|：|:|，|会|保持)*([^。！？；\n]{1,54})",report["text"])
        if m and re.search(r"晴|雨|雪|无风|大风|寒冷|炎热",m[1]) and report["time"]<=start<report["time"]+1440:
            stated.append((report["time"],report["time"]+1440,m[1]))
    edges=sorted({start,stop,*([boundary] if start<boundary<stop else []),*(end for _,end,_ in stated if start<end<stop)})
    spans=[]
    for left in edges[:-1]:
        fixed=next((text for begin,end,text in reversed(sorted(stated)) if begin<=left<end),None)
        if fixed:
            if not spans or fixed!=spans[-1]:spans.append(fixed)
            continue
        k=str(int(left//1440))
        if k not in days:
            temp,wind,rain=(checks.dice(20) for _ in range(3))
            thermal="当季正常气温" if temp<=14 else f"比当季{'低' if temp<=17 else '高'}{checks.dice(4)*10}华氏度"
            season=" ".join(facts)
            snowy=bool(re.search("严冬|冰封|冰原|隆冬|冻原",season))
            precipitation="无降水" if rain<=12 else ("小" if rain<=17 else "大")+("雪" if snowy else "雨")
            days[k]={"text":"、".join((thermal,"无风" if wind<=12 else "微风" if wind<=17 else "强风",precipitation)),"source":WEATHER}
        if not spans or spans[-1]!=days[k]["text"]:spans.append(days[k]["text"])
    return "未来24小时："+("，随后".join(spans))


def fire(s,obj,mode,key,out):
    name=obj["name"];props=obj["minor_facts"]
    checks.require(any(w in name for w in ("蜡烛","火把","小篝火","小型营火","小营火","小型篝火")),"可点燃或熄灭一支蜡烛、一支火把或一小处营火。")
    holder=obj.get("holder");lit=props.get("lit",False)
    if holder and name in {"火把","点燃的火把","蜡烛","点燃的蜡烛"}:
        c=checks.actor(s,holder);burning="点燃的火把" if "火把" in name else "点燃的蜡烛"
        inv=c["inventory"];hands=c["hands"]
        if mode=="ignite":
            checks.require(not lit and inv.get(name,0)>0,"这件物品已经燃着或没有剩余。")
            checks.require(holder==key or name in hands.values(),"需先核实目标火源已取出暴露在外。")
            hand=next((k for k,v in hands.items() if v==name),None) or next((k for k,v in hands.items() if not v),None)
            checks.require(hand is not None,"手已占满；可以先放下或摆放物件。")
            inv[name]-=1;inv[burning]=inv.get(burning,0)+1;hands[hand]=burning
            duration=props.get("fuel_left",60);checks.require(duration>0,"这支火源已燃尽。");until=s["minutes"]+duration
            c["effects"].append({"name":burning,"source":"PHB 153","until":until,"torch_hand":hand,"minor_object":obj["id"]})
            obj["name"]=burning;props.update(fuel_until=until,hand=hand)
        else:
            checks.require(lit and inv.get(burning,0)>0,"目标目前没有燃烧。")
            raw="火把" if "火把" in name else "蜡烛";inv[burning]-=1;inv[raw]=inv.get(raw,0)+1
            fx=next((e for e in c["effects"] if e["name"]==burning and e.get("minor_object",obj["id"])==obj["id"]),None)
            if fx:
                props["fuel_left"]=max(0,fx["until"]-s["minutes"]);c["effects"].remove(fx)
                if hands.get(fx.get("torch_hand"))==burning:hands[fx["torch_hand"]]=raw
                if not fx.get("minor_object"):c.pop("web_torch_until",None)
            props.pop("fuel_until",None);obj["name"]=raw
    else:
        checks.require(mode=="ignite" and not lit or mode=="extinguish" and lit,"所选动作与火源当前状态不符。")
        if mode=="ignite" and any(w in name for w in ("蜡烛","火把")):props["fuel_until"]=s["minutes"]+props.get("fuel_left",60)
        elif mode=="extinguish" and "fuel_until" in props:props["fuel_left"]=max(0,props.pop("fuel_until")-s["minutes"])
    props["lit"]=mode=="ignite"
    out.append(name+("已点燃。" if props["lit"] else "的火焰熄灭。"))


def cast(s,op,out,key,spell):
    spec=op["utility"];mode=spec["mode"];here,origin=actor_point(s,key)
    p=geo.normalize(spec.get("point",origin))
    checks.require(geo.distance(p,origin)<=(10 if spell==PREST else 30) and spec.get("clear_path",True) is True,
              "戏法作用点超出距离，或施法者与目标之间有完全掩护。")
    checks.require(mode not in {"voice","eyes","forecast"} or p==origin,"本效果改变施法者本身或预报施法者所在地。")
    card=checks.actor(s,key);obj=s.get("light_objects",{}).get(spec.get("object_id"));name=obj["name"] if obj else ""
    props=obj["minor_facts"] if obj else {}
    if mode in PERSIST and spell in {PREST,THAUM}:
        count=sum(row["owner_id"]==card["id"] and row["spell"]==spell for row in s.get("minor_effects",[]))+sum(1 for _ in legacy(s,key,spell))
        checks.require(count<3,"已同时维持三个效果，请先选择以动作解散其中一个。")
    if mode in {"ignite","extinguish"}:
        fire(s,obj,mode,key,out);return
    elif mode in {"open","close"}:
        checks.require(re.search("门|窗",name) and props.get("locked") is False,"奇术需要一扇已确认未上锁的门或窗。")
        props["open"]=mode=="open";text=name+("猛地打开" if props["open"] else "猛地合上")
    elif mode in PLANTS:
        noun,result=PLANTS[mode]
        checks.require(noun in name or noun in props.get("plant_kind",""),"生长效果需要对应的花、种子或叶蕾。")
        props["growth"]=result;text=name+result
    elif mode in {"clean","soil","warm","chill","flavor"}:
        checks.require(props.get("small_volume") is True,"需要核实物件体积不超过一立方尺。")
        if mode in {"clean","soil"}:
            props["clean"]=mode=="clean";text=name+("变得清洁" if props["clean"] else "沾上一层污垢")
        else:
            checks.require(not props.get("living") and not re.search(r"活体|幼苗|叶蕾|活物|幼兽|心脏正在",name),"温度或调味只能作用于非活体物质。")
            text=name+({"warm":"变得温暖","chill":"变得冰凉"}.get(mode) or ("带上"+label(spec.get("detail"))+"的味道"))
    elif mode=="mark":text=name+"上浮现"+label(spec.get("detail"))
    elif mode in {"trinket","image"}:
        checks.require(spec.get("palm_sized",True) is True and spec.get("valuable") is not True,"只能创造手掌大小的临时小玩意或虚像。")
        detail=label(spec.get("detail"));text=("一个手掌大小的非魔法小玩意" if mode=="trinket" else "一个手掌大小的虚像")+"「"+detail+"」"
    elif mode=="forecast":text=forecast(s,here,spec.get("weather_facts",[]),spec.get("weather_reports",[]))+"。预兆持续一轮"
    elif mode=="voice":text=card["name"]+"的声音比平时更响（按本书译文，比常人响两倍）"
    elif mode=="eyes":text=card["name"]+"的眼睛变成"+label(spec.get("detail"))
    elif mode=="tremor":text=f"战线{p}尺处的地面发生无害震动"
    elif mode=="flame":
        checks.require(props.get("lit") is True,"奇术改变火焰需要已点燃的真实火源。")
        text=name+"的火焰"+label(spec.get("detail"))
    else:
        channel="sound" if mode=="sound" else spec.get("channel")
        checks.require(channel in {"sight","sound","smell","touch"},"请指定感官效应影响的感官。")
        if spell==DRUID:checks.require(0<checks.integer(spec.get("extent",5),1,5,"感官效应的最大边长"),"感官效应在五尺立方内。")
        detail=label(spec.get("detail"))
        text=(f"战线{p}尺处的声音被沉默术阻断" if channel=="sound" and rules_silence.contains(s,here,p) else
              f"战线{p}尺处出现短暂、无害的"+{"sight":"景象","sound":"声响","smell":"气味","touch":"触感"}[channel]+"「"+detail+"」")
    if mode in PERSIST:
        duration=60 if spell==PREST else .1 if mode=="forecast" else 1
        if mode in {"trinket","image"}:duration=.1
        row={"id":uuid.uuid4().hex[:12],"spell":spell,"source":REF[spell],"mode":mode,"place":here,
             "point":p,"owner":key,"owner_id":card["id"],"text":text,"until":round(s["minutes"]+duration,2)}
        if obj:row["object_id"]=obj["id"]
        if mode in {"trinket","image"} and s["combat"].get("active"):row["end_after_turn"]=s["combat"]["round"]+1
        if mode=="trinket":
            item=f"临时小玩意·{detail}·{row['id']}";row["temporary_item"]=item
            s.setdefault("ground_items",[]).append({"item":item,"quantity":1,"position":p,"location":here,"magical":False})
        s.setdefault("minor_effects",[]).append(row)
    out.append(text+"。")


def light(s,place,point):
    best=0
    for obj in s.get("light_objects",{}).values():
        props=obj.get("minor_facts",{})
        if not props.get("lit") or obj.get("covered"):continue
        if obj.get("holder"):
            c=rules_effects.all_units(s).get(obj["holder"],{})
            if c.get("id")!=obj.get("holder_uid") or obj["name"] not in c.get("hands",{}).values():continue
        loc,p=object_location(s,obj)
        if loc!=place or p is None:continue
        radius=20 if "火把" in obj["name"] else 5 if "蜡烛" in obj["name"] else 0
        distance=rules_exploration_magic.known_distance(point,p)
        if radius and distance is not None:best=max(best,2 if distance<=radius else 1 if distance<=2*radius else 0)
    return best


def context(s,place):
    effects=[]
    for row in s.get("minor_effects",[]):
        if row.get("object_id"):
            loc,p=object_location(s,s.get("light_objects",{}).get(row["object_id"],{}))
        elif row["mode"] in {"voice","eyes"}:
            if row["owner"] not in rules_effects.all_units(s) or checks.actor(s,row["owner"])["id"]!=row["owner_id"]:continue
            loc,p=rules_silence.location(s,row["owner"])
        else:loc,p=row["place"],row["point"]
        if loc==place:effects.append({"id":row["id"],"位置":p,"现象":row["text"],"来源":row["source"]})
    for key in s.get("party",{}):
        for name in (PREST,THAUM):
            effects.extend({"id":"legacy:"+tag,"现象":b["consequence"],"来源":REF[name]} for tag,b in legacy(s,key,name) if b.get("place")==place)
    objects=[]
    for obj in s.get("light_objects",{}).values():
        if not obj.get("minor_facts"):continue
        loc,p=object_location(s,obj)
        if loc==place:objects.append({"id":obj["id"],"物件":obj["name"],"位置":p,**obj["minor_facts"]})
    return {"当前现象":effects,"实物状况":objects}


def bind_rule_extensions(
    *, book_actions_provider, initiative_provider,
):
    """Install domain providers during engine initialization."""
    global book_actions, initiative
    book_actions = book_actions_provider
    initiative = initiative_provider
