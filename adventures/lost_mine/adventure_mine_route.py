"""A witnessed map reading and the published approach from Phandalin to Wave Echo Cave."""
from dm import narration
from engine import checks as checks_module
from engine import initiative
from engine import rules_conditions
from engine import transactions
from functools import lru_cache
import re

from dm import deepseek
from books import library
from engine import rules_travel as travel
from books.book_tables import integer


GOAL="回声洞入口"
DWARF="刚铎·寻岩者"
NAME=r"回声洞(?:窟|穴)?"
DEST=rf"(?:{NAME}|隐藏入口)"
MOVE=re.compile(r"(?:去|到达|前往|抵达|赶往|走到|走向|动身去|往|向|到)(?:那(?:个|处)?|传说中的|那座)?"+DEST+"|"+DEST+r"(?:的方向)?(?:徒步|行进|赶路|前进)")
DECLINE=re.compile(r"(?:暂不|先不|现在不|不想|不必|不要|放弃|不去|不打算|今天不|明天再|暂缓|搁下|无意).{0,8}(?:出发|动身|上路|前往|去回声洞|走去|去矿井)|(?:不去|不前往|不走去)回声洞|只打听|只想知道|怎么去|如何前往|该怎么")
MAP=re.compile(r"地图|矿图|原图|那张图|在图上|沿图|看图|指图")
MAP_REQUEST=re.compile(r"看一眼|给我看|给我们看|能否.{0,8}看|可[否以].{0,8}看|给我指|指给|请.{0,15}(?:指|展)|让.{0,5}看|借阅")
HOLDING=re.compile(r"(?:刚铎|矮人|他).{0,18}(?:带着|收好|收起|取回|拿回|保管|持有|携带|拿着).{0,24}(?:地图|矿图|原图)|(?:地图|矿图|原图).{0,15}(?:还给|交还|归还).{0,5}刚铎")
GONE=re.compile(r"被夺|被盗|丢失|交给别人|已毁|销毁|遗失|没有带|未带|没带|不在他身上")
SPECIAL=re.compile(r"施法|施放|施展|追踪|找向导|买|躲避|绕道|绕行|捷径|困难地形|崎岖|攀爬|过河|游泳|侦察|调查|谋划|偷|抢|夺取|潜行|隐匿|觅食|搜索山|自行搜|自找|自己找|逐.{0,3}搜索|魔宠|传送|骑|乘车|强行军|入洞后|进入洞后|分头|等到")
DISTANCE=re.compile(r"(?:凡达林.{0,8}(?:以东|向东|东边|东面|东方)|从凡达林向东).{0,8}(?:十五|15)\s*(?:英里|里)")
NUMBER=r"(\d+(?:\.\d+)?|[零一二三四五六七八九十两半]+)"
LIMIT=re.compile(NUMBER+r"(?:个)?(小时|分钟|英里|里)")
GATE=re.compile(r"凡达林(?:镇)?(?:[\s·，—]*(?:东|东侧|东边)?(?:镇口|城门|东门))?")
ORIGINAL_MAPS={"刚铎通往回声洞的地图","刚铎的回声洞地图","刚铎的矿图","回声洞入口地图"}


@lru_cache(maxsize=2)
def _sources(path,stamp):
    refs={n:library.read("campaign:L"+str(n)) for n in (1907,1929,1938,2012,1210,1218,1229)}
    geography=next((s.strip() for s in refs[1938]["text"].split("。") if "凡达林以东十五英里" in s),"")
    approach=next((s for s in refs[2012]["text"].splitlines() if "狭窄的隧道" in s and "隐藏在" in s),"")
    if not geography or not approach or "刚铎通往回声洞的地图" not in refs[1907]["text"]:
        raise ValueError("请核对当前模组版本的刚铎地图、地区方位和入口原文。")
    return refs,geography.splitlines()[-1],approach


def sources():
    book=library._files()["campaign"]
    return _sources(book,book.stat().st_mtime_ns)


def _facts(world,hero):
    return [m for m in world.get("memories",[]) if m.get("visible") and m.get("epoch")==world.get("epoch")
            and m.get("kind") in {"event","clue","npc"} and (not m.get("witness_ids") or hero.get("id") in str(m["witness_ids"]))]


def known(hero,world):
    if row:=hero.get("known_routes",{}).get(GOAL):
        return row
    # Older saves can carry the actual disclosure in a witnessed event.
    for m in reversed(_facts(world,hero)):
        s=m.get("text","")
        uncertain=re.search(r"假如|如果|猜测|据说|可能|传闻|未确认|并不知道|谎称|自称|你声称|你告诉|你假装|愿意|答应|会带|准备告诉|没(?:有)?告诉|拒绝|未曾",s)
        person=re.search(r"阿加莎|雷多斯|哈蒙·科斯特|科斯特|刚铎",s)
        gave=re.search(r"(?:向你|为你|给你|告诉你|指给你|指明了|指点了).{0,25}(?:通往|去往|前往|到达|找到)?回声洞(?:的入口)?(?:的)?(?:路线|路径|走法|位置|方向|所在)|(?:去往|通往)回声洞(?:的入口)?的(?:路线|路径|走法).{0,9}(?:指给你|告诉了你|画给了你)",s)
        if (not uncertain and person and gave and str(m.get("source","")).startswith(("本次亲历","campaign:"))
                and not re.search(r"你(?:问|请|想|希望).{0,20}(?:告诉|给你|指给|指明)",s)):
            return {"witness":s,"source":m.get("source"),"giver":person[0],"actor":hero.get("id")}
        if re.search(r"本次亲历.*回声洞(?:入口|内|\s*·)",m.get("source","")) and re.search(r"你(?:们)?(?:抵达|站在|停在|已经到达|来到).{0,15}(?:洞口|窄隧道|坑道)",s):
            return {"witness":s,"source":m.get("source"),"actor":hero.get("id")}
        if (DISTANCE.search(s) and re.search(r"洞口|入口|回声洞",s) and re.search(r"图上|沿图|指点|指给|告诉你|指引|带你|指出",s)
                and re.search(r"刚铎|雷多斯|阿加莎|科斯特|在.{0,6}地图上|你展开.{0,16}矿图",s)
                and not uncertain):
            return {"witness":s,"source":m.get("source"),"actor":hero.get("id")}
    return None


def map_owner(world):
    person=world.get("people",{}).get(DWARF) or world.get("people",{}).get("刚铎")
    if not person:return None
    here=world.get("location")
    history=person.get("history",[])
    whereabouts=next((r for r in reversed(history) if r.get("field")=="所在"),None)
    if not whereabouts or whereabouts.get("place")!=here or re.search(r"已经离开|不在这里|下落不明|听说|据说|传闻",whereabouts.get("fact","")):return None
    for r in reversed(history):
        fact=r.get("fact","")
        if MAP.search(fact) and (GONE.search(fact) or re.search(r"(?:交给|交还给|送给|留给)(?!刚铎|自己|他本人)",fact)):return None
        if HOLDING.search(fact) and str(r.get("source","")).startswith(("campaign:L19","现场")):return person
    return None


def _direction_request(text):
    return bool(MOVE.search(text) and not DECLINE.search(text))


def guidance(ctx,world):
    q=ctx["输入"];hero=ctx["权威角色与战局"].get("party",{}).get("hero",{})
    if not hero or not re.search(NAME,q) or "回声洞" in world["location"] and "往回声洞" not in world["location"]:return ctx
    refs,geo,entry=sources()
    has=known(hero,world)
    directions={"私下核对的地理":geo+"。","私下核对的最初接近":entry,"此角色已获得的路线":has or "尚无亲历的路线记录",
                "裁定":"区分主持的地图与角色知识。未获指引时可以勘探、问路或寻找地图；不凭地名到达。"
                       "地图和当地向导的真实展示或说出路线才可能让角色知晓。由实际旅程决定是否到达。洞口外看不到地下房间与人物的命运。"}
    # The regional fact is private for a DM adjudicating an alternate acquisition,
    # and not material for a narrator resolving an attempt to travel blind.
    named_contact=any(n in q or n in world["location"] for n in ("雷多斯","阿加莎","科斯特","刚铎"))
    actor_has_map=bool(set(k for k,v in hero.get("inventory",{}).items() if v>0)&ORIGINAL_MAPS)
    contact=bool(named_contact and re.search(r"问|请教|指路|请求|交涉",q) and any(
        p.get("history") and p["history"][-1].get("place")==world["location"] for n,p in world.get("people",{}).items()
        if n in q or any(a in q or a in world["location"] for a in (n,*p.get("aliases",[])))))
    directions["在场可核实的指引来源"]=bool(contact or actor_has_map)
    if not has and not (contact or actor_has_map):
        directions.pop("私下核对的地理");directions.pop("私下核对的最初接近")
    hits=[h for h in ctx["资料摘录"] if h.get("kind")!="campaign" or h.get("start",0)<1938]
    return {**ctx,"终章入口的情报":directions,"资料摘录":hits}


def validate(draft,ctx,state):
    details=ctx.get("终章入口的情报")
    if not details:return
    scene=draft.get("observations","");q=ctx.get("输入","")
    if (details.get("此角色已获得的路线")=="尚无亲历的路线记录" and not details.get("在场可核实的指引来源")
            and not SPECIAL.search(q) and DISTANCE.search(scene)):
        raise ValueError("这个角色还没有实际取得入口路线，不能直接公开主持地图的具体方位与里数。先演出他选择的找线索行动。")
    if not state or not _direction_request(q) or SPECIAL.search(q):return
    where=draft.get("location","")
    if not where.startswith("回声洞") or ctx.get("当前地点","").startswith("回声洞"):return
    leg=state.get("travel",{}).get("hero_last",{})
    if not leg.get("arrived") or "回声洞" not in leg.get("destination",""):
        raise ValueError("到达隐藏入口前须先结算实际行程。请保留这段旅行已到的位置和停点，不能凭地名直接抵达。")

def _result(state,world,turn,text,source,start,out=(),record=True,update=None,arrival=None,additional_sources=()):
    here=world["location"] if arrival is None else arrival
    state["scene_location"]=here
    draft={"canonical_scene":True,"observations":text,"minutes":state["minutes"]-start,"location":here,
           "memories":[{"kind":"event","topic":"回声洞的路线","text":text,"witness":text,"source":source,"audience":"hero"}] if record else [],
           "storyline":{"route":world.get("route","主线")}}
    if update:
        draft.update(update)
    narration.remember(world,draft,state["minutes"]-start,turn,outcomes=out)
    return {"state":state,"world":world,"sources":[h for ref in dict.fromkeys((source,*additional_sources)) if (h:=library.read(ref))],
            "recall":"","plan":{},"outcomes":list(out),"draft":draft}


def _show_map(text,state,world,turn,owner):
    refs,geo,entry=sources();hero=state["party"]["hero"]
    decision=deepseek.ask("主持这次当面询问。原书中获救的刚铎主动请救援者去矿井找兄弟。依这个动机和真实前史决定是否当面指路；"
             "若有已发生的危险、信任破裂或不愿示图的具体理由，保留他的选择。返回 JSON，decision 为 出示、暂缓、拒绝。"
             "reply 是人物对此请求的一句简短回应，若暂缓或拒绝请说明眼前的具体顾虑。路线由本地原图另行展示。不要代玩家承诺、交接地图、增加报酬或讲述地图内容。",
             {"玩家的请求":text,"人物":DWARF,"已发生的事实":[r["fact"] for r in owner.get("history",[])[-3:]],
              "刚才的公开经历":[m["text"] for m in _facts(world,hero)[-3:]],
              "模组条件":next(line for line in refs[1929]["text"].splitlines() if "如果" in line and "幸存" in line).split("他知道")[0]},
             stage="地图持有人的回应",max_tokens=160)
    choice=decision.get("decision")
    if choice not in {"出示","暂缓","拒绝"}:raise deepseek.ModelError("未能确定持图人对请求的答复，请续办本次交谈。")
    start=state["minutes"];initiative.clock(state,2)
    reply=str(decision.get("reply","")).strip(" “”。")
    if len(reply)>54 or re.search(r"英里|[东西南北]|地标|矿井|溪|荆棘|洞内|洞口|黑蜘蛛|金币|地图给你",reply):
        reply=""
    if choice!="出示":
        scene="刚铎收着自己的图筒。"+("“"+reply+"。”" if reply else "他示意现在不便展开。")
        return _result(state,world,turn,scene,refs[1929]["id"],start)
    scene=("刚铎在你面前摊开原图。"+("“"+reply+"。”" if reply else "")+
           "他从凡达林镇口沿图上的线指向东方：“回声洞在凡达林以东十五英里，藏在宝剑山脉一处深谷里。"
           "认准我标的那条山麓窄隧道；那就是入口。”你看清了他的指点。他把图卷起来收回自己的图筒。")
    hero.setdefault("known_routes",{})[GOAL]={"actor":hero["id"],"giver":DWARF,"source":refs[1929]["id"],"geography":refs[1938]["id"],
        "approach":refs[2012]["id"],"witness":scene,"turn":turn,"location":world["location"]}
    milestone={"route":"主线","id":refs[1929]["id"],"cause":f"{hero['name']}看过刚铎亲手指示的矿图，获知去回声洞的路线。"}
    npc={"name":DWARF,"field":"知识","subject":"给冒险者的指引","fact":f"刚铎已把通往回声洞的路线当面指给{hero['name']}，原图由他本人收回。",
         "cause":"亲自展开并指示原图。","source":refs[1929]["id"]}
    return _result(state,world,turn,scene,refs[1929]["id"],start,update={"npc_updates":[npc],"storyline":milestone},
                   additional_sources=[refs[k]["id"] for k in (1907,1938,2012)])


def _read_own_map(text,state,world,turn):
    card=state["party"]["hero"]
    item=next((n for n in ORIGINAL_MAPS if card.get("inventory",{}).get(n,0)>0),None)
    if not item or not re.search(r"展开|阅读|查看|研读|细看|对照|打开",text) or not MAP.search(text) or not re.search(NAME+"|刚铎",text):
        return None
    if re.search(r"如果|偷|不(?:想|要|去)?(?:看|打开)|请他|给我看|然后|接着|随即",text):return None
    refs,geo,_=sources()
    scene=f"你展开随身的{item}，从镇口顺着图上的标记读到宝剑山脉。{geo}。图上所示的入口是山麓间一条隐藏的窄隧道。"
    start=state["minutes"];initiative.clock(state,2)
    card.setdefault("known_routes",{})[GOAL]={"actor":card["id"],"item":item,"source":refs[1907]["id"],"geography":refs[1938]["id"],
        "approach":refs[2012]["id"],"witness":scene,"turn":turn,"location":world["location"]}
    return _result(state,world,turn,scene,refs[1907]["id"],start,update={"storyline":{"route":"主线","id":refs[1907]["id"],"cause":"亲自读过随身的矿图。"}},
                   additional_sources=[refs[1938]["id"],refs[2012]["id"]])


def _day_table(state,world):
    # Use a witnessed time of day where available. The default scene starts at
    # dawn on game day one; half-day checks also survive a save/reload.
    half=int(state["minutes"]//720)
    latest=" ".join(m.get("text","") for m in world.get("memories",[])[-3:] if m.get("visible") and int(m.get("time",0)//720)==half)
    night=bool(re.search(r"此刻是夜晚|夜幕已降临|已入夜|深夜启程",latest)) or state["minutes"]%1440>=720
    return ("夜晚",1229) if night else ("白天",1218)


def _encounter(state,world,refs,out):
    label,table=_day_table(state,world);key=f"{int(state['minutes']//1440)}-{label}"
    road=state.setdefault("mine_approach",{})
    checks=road.setdefault("checks",{})
    if key in checks:return None
    face=checks_module.dice(20);checks[key]={"d20":face,"source":refs[1210]["id"]}
    checks_module.record(state,out,"野外遭遇检定",[face],hidden=True,mine_encounter=True)
    if face<17:return None
    row=checks_module.dice(12)
    for lo,hi,creature,roll in re.findall(r"\|\s*(\d+)(?:-(\d+))?\s*\|\s*\*\*(.*?)\*\*\s*\(([^)]+)\)",refs[table]["text"]):
        if int(lo)<=row<=int(hi or lo):
            count,faces=checks_module.roll_expr(roll.replace(" ",""))
            checks_module.record(state,out,"野外遭遇种类及数量",[row,*faces],hidden=True,mine_encounter=True)
            event={"name":creature.removesuffix("们"),"count":count,"source":refs[table]["id"]}
            checks[key].update(d12=row,**event)
            return event
    raise ValueError("请核对本地野外遭遇表。")


def _unresolved(state,world):
    encounter=state.get("mine_approach",{}).get("pending",{})
    if not encounter or encounter["place"]!=world["location"]:return False
    units=[state["enemies"][k] for k in encounter.get("units",[]) if k in state.get("enemies",{})]
    if units and not any(u.get("hp",0)>0 and u.get("location")==encounter["place"] for u in units):return False
    for m in reversed(world.get("memories",[])):
        if m.get("action")==encounter.get("turn"):break
        text=m.get("text","")
        if m.get("visible") and encounter["name"] in text and re.search(r"让开了.{0,6}路|已经摆脱|成功绕过|退入林中|撤离了|转身逃走|离开了小径",text):
            return False
    return True


def _leg(text,state,world,turn):
    refs,geo,entry=sources();here=world["location"];hero=state["party"]["hero"]
    last=state.get("travel",{}).get("hero_last",{})
    continuing=last.get("location")==here and last.get("destination")==GOAL and not last.get("arrived")
    if not continuing and not GATE.fullmatch(here):return None
    if len([c for c in state["party"].values() if c.get("status")!="dead" and not c.get("travel_separated")])!=1:return None
    if re.search(r"偷袭|搜寻|侦察|扎营|狩猎|如果.{0,20}(?:发现|看见).{0,10}(?:就攻击|就搜查)|购买|途经|先去|先绕",text):return None
    if any(re.search(r"道路封闭|路被封住|路被堵住|山洪阻断|塌方阻断|桥已断|前路不通",m.get("text",""))
           and ("回声洞" in m.get("text","") or here in m.get("source","")) for m in _facts(world,hero)[-5:]):return None
    if _unresolved(state,world):
        pending=state["mine_approach"]["pending"]
        return _result(state,world,turn,f"途中遇见的{pending['name']}仍在面前。你想观察、绕开、与它们打交道，还是采取别的行动？",
                       pending["source"],state["minutes"],record=False)
    limits=list(LIMIT.finditer(text))
    if len(limits)>1:return None
    pace=next((p for p in ("快速","慢速","正常") if p in text),"正常")
    left=15-last.get("route_miles",0) if continuing else 15
    if left<=0:return None
    op={"op":"travel","destination":GOAL,"pace":pace,"terrain":"山地"}
    if limits:
        n,u=limits[0].groups()
        val=float(n) if n[0].isdigit() else .5 if n=="半" else integer(n)
        op[{"小时":"hours","分钟":"minutes","英里":"miles","里":"miles"}[u]]=val
    else:op["miles"]=left
    start=state["minutes"];out=[]
    origin=here if not continuing else next(v["origin"] for v in state["travel"]["routes"].values() if v.get("location")==here and v["destination"]==GOAL)
    route_name="图示路线" if re.search("图",known(hero,world)["witness"]) else "获知的路线"
    quote=f"从{origin}按{route_name}到{GOAL}，本桌按十五英里结算。"
    if not continuing:op.update(route_miles=15,route_quote=quote)
    rate=travel.pace_rows(library._ready)[pace][1]
    if rules_conditions.fatigue(hero)>=2:rate/=2
    measure=next(k for k in ("minutes","hours","miles") if k in op)
    requested_minutes=op[measure]*{"minutes":1,"hours":60,"miles":60/rate}[measure]
    until_check=720-start%720
    boundary=min(requested_minutes,left*60/rate)>until_check
    if boundary:
        op.pop(measure);op["hours"]=until_check/60
    event=_encounter(state,world,refs,out)
    # The book gives encounter odds, not an exact encounter mile. When the
    # first check triggers, put the contact on this leg before its endpoint.
    if event:
        f=next(k for k in ("minutes","hours","miles") if k in op)
        dist=op[f] if f=="miles" else op[f]*rate/(60 if f=="minutes" else 1)
        op.pop(f);op["miles"]=min(1,dist,left/2)
    required=[library.read(ref) for ref in (travel.PACE,travel.MARCH)]
    out.extend(transactions.apply(state,[op],required,travel_context={"origin":here,"request":text,
               "routes":[{"id":refs[1938]["id"],"title":"回声洞行程的本桌换算","text":quote}]}))
    leg=state["travel"]["hero_last"];actual=leg["location"];state["scene_location"]=actual
    line=(quote+"原书给的是方位和距离，实际绕行或困难地形另计。\n\n" if not continuing else "")
    line+=f"你沿{route_name}徒步。"+out[-1]
    sid=refs[1938]["id"]
    if event and leg["distance_miles"]>0:
        keys=[f"mine_way_{leg['sequence']}_{i+1}" for i in range(event["count"])]
        transactions.apply(state,[{"op":"spawn","monster":event["name"],"id":key} for key in keys])
        for key in keys:state["enemies"][key]["location"]=actual
        state["mine_approach"]["pending"]={**event,"place":actual,"units":keys,"turn":turn}
        line+=f"前方出现了{event['count']}只{event['name']}。你可以决定如何应对。"
    elif leg["arrived"]:
        sid=refs[2012]["id"];line+="山麓石壁间，一条窄隧道的开口从先前的角度几乎看不出来。你来到洞口外，还没有走进去。"
    else:
        line+=f"当前已沿这条路线行走{travel.show(leg['route_miles'])}英里。"
        if boundary and leg["elapsed"]>=until_check:line+="昼夜时段交替，你可以决定接着赶路还是停下整顿。"
    return _result(state,world,turn,line,sid,start,out,arrival=actual,update={"storyline":{"route":"主线","id":sid,"cause":line[-120:]}},
                   additional_sources=[travel.PACE,travel.MARCH,refs[1210]["id"]]+([event["source"]] if event else []))


def checkpoint(text,state,world,turn):
    hero=state.get("party",{}).get("hero",{})
    if hero.get("status")!="alive" or state.get("combat",{}).get("active") or not hero.get("id") or rules_conditions.all_names(hero)&(rules_conditions.INCAPACITATED|{"目盲"}):return None
    if SPECIAL.search(text):return None
    if re.search(r"看(?:完|过)(?:图|地图).{0,12}(?:出发|前往)|(?:然后|随即|接着).{0,6}(?:前往|赶往|出发去)",text):return None
    if "刚铎" in text and MAP_REQUEST.search(text) and MAP.search(text) and not re.search(r"不(?:想|再|打算)?(?:看图|问路|请他|看地图)|如果.*给.{0,5}就|拿走.{0,5}地图",text):
        if owner:=map_owner(world):return _show_map(text,state,world,turn,owner)
    if read:=_read_own_map(text,state,world,turn):return read
    prior=state.get("travel",{}).get("hero_last",{})
    resume=(prior.get("destination")==GOAL and prior.get("location")==world["location"] and not prior.get("arrived")
            and re.fullmatch(r"(?:我(?:们)?|现在|按(?:之前|原先)的路线|沿(?:原路|刚才的路线)|以?(?:正常|慢速|快速)步调|继续|再|往前|向前|步行|徒步|走|赶路|前进|到入口|就停|先停下|[，。！\s]|[一二三四五六七八九十两半\d]+(?:个)?(?:小时|分钟|英里|里))+",text)
            and re.search(r"继续|往前|向前|再走",text))
    if not (_direction_request(text) or resume):return None
    if world["location"].startswith("回声洞"):return None
    known_route=known(hero,world)
    if not known_route:
        if re.search(r"怎么去|如何前往|能否找到|从哪.{0,4}去|哪里能.{0,5}问|哪里.{0,3}问路",text):return None
        if re.search(r"找.{0,5}(?:问|带路)|请.{0,12}指路|跟随|地图|向导|勘探|打听|求助|问路|搜索",text) and not re.search(r"没有.{0,25}(?:线索|路线).{0,12}(?:留在|不走|停下)|先不找人|不问路",text):return None
        return _result(state,world,turn,"你知道这座失落矿井的名字，手头还没有能定位隐藏入口的路线。你仍在"+world["location"]+"。你想向在场的人问路，找一张确有出处的地图，还是自行选择区域勘探？",
                       "campaign:L1929",state["minutes"],record=False)
    if re.search(r"告诉|说明|问他|你能|可否|怎么去|该怎么|是否|能不能|只问|规则",text):return None
    return _leg(text,state,world,turn)
