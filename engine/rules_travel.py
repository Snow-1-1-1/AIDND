from engine import checks
from engine import entourage
from engine import initiative
from engine import rules_beasts
from engine import rules_conditions
from engine import rules_effects
from engine import campaign_hooks as adventure_hooks
"""Overland foot travel, navigation and tracking using local PHB/DMG tables."""
from fractions import Fraction
from functools import lru_cache
import math
import re
from engine import rules_ranger as ranger
import unicodedata

from books import library

class VehicleUnavailable(ValueError):
    """The requested vehicle could not be verified at the departure site."""

PACE="phb:r182-202"
MARCH="phb:r181-1244"
DIFFICULT="phb:r182-311"
TASKS="phb:r183-178"
NAV="dmg:r84-1298"
TERRAIN="dmg:r84-1596"
TRACK="dmg:r179-1146"
RANGER="phb:r91-344"
OP="travel"
SCHEMA="""travel 是战斗外的陆上徒步行程。pace=快速/正常/慢速，hours 或 minutes 或 days 或 miles 四选一，使用所选时间栏。mode 默认 walk，迷失后可用 recover 主动花时间寻路，track 独立处理判迹；丢失踪迹后的重新搜索传 mode:retrack。destination 可为空，也可只作目标，途中任何分岔、危险或决定处可结束本段。已知路程可传 route_miles、route_quote（已给出的模组或以往主持已说出口的原句，含起终点及里数），没有依据就保留目的地为未抵达，不能把玩家自称的距离当事实。新目的地或绕行时先阐明路线。party 默认结伴的在世队员。terrain 用书中地名，difficult:true 表示困难地形。沿明确道路/商道/大路/官道/河流，或沿角色此前刚走过并已熟知的原路/小径往返时，必须填 road:true 且无需另派 navigate 或做野外导航检定；仅在无路荒野或陌生密林越野穿行时才派 navigate:角色位；有太阳或星星可见传 sky_visible:true，准确区域地图需用 map_item 填真实持有的物品。超过每日8小时默认就地停步，只有玩家决定强行军才传 push_on:true；若上下文已有「行军满八小时待确认」且 travel_push_on 为 push，表示玩家已确认继续强行军，须直接提交 travel(..., push_on:true) 推进下一段（未指明时长可取 hours:1），不要空动作反复追问。慢步且有遮蔽时可传 stealth:true。tracking={actor,surface:雪地/草地/石地等,days_old,clues,obvious,no_signs,indoors}；可随 travel 分工追踪，单独首次判迹无需虚增时间。二次寻迹在户外花一小时、室内十分钟。旅行自己计时，不用另外 advance；采集通过 forage 记录，装载和饮食通过 provisions 入账。"""
ALIASES={"森林":"森林","丛林":"森林","林地":"森林","密林":"森林","雪原":"极地","沙漠":"荒漠","山脉":"山地","山峦":"山地","田野":"农场","草地":"草原"}
PACE_ALIAS={"快":"快速","快步":"快速","普通":"正常","常速":"正常","慢":"慢速","缓慢":"慢速"}
REQUEST=re.compile(r"(?:继续|接着)赶|驾车去|旅行|远行|行军|赶路|赶往|徒步|步调|启程|上路|沿路|沿途|前往|一路向|出发去|动身去|步行|野外导航|辨认方向|寻路|追踪|循迹|搜寻踪迹|(?:沿|顺着|跟着).{0,12}(?:脚印|血迹|踪迹|走|前进)|(?:继续|接着|往前)(?:走|赶路|前进)|(?:走|跋涉|穿行).{0,6}(?:里|英里|小时|分钟|半天|一天)")


SCHEMA+=" 已实际受托或持有的客车、货车等陆上载具可用 transport 填名称，按 PHB 181–182 旅行步调计时。destination 填实际目的地；遇到途中需要决定的新情况先结束本段。"


def relevant(text):
    return bool(REQUEST.search(str(text)) or re.search(r"(?:驾车|赶车|驾驶.{0,9}车|驾着.{0,7}车|赶着.{0,7}车|握住缰绳|亲自执缰).{0,55}(?:上路|赶路|路程|出城|出发|小径|公路|远行|驶往|驶向|前往|沿路)",str(text)))


def march_limit_pending(state):
    """Return active 8-hour march stop metadata if any active party member is still at the limit."""
    if not isinstance(state, dict):
        return None
    travel = state.get("travel") or {}
    pending = travel.get("pending_march_limit")
    if not isinstance(pending, dict):
        return None
    now = state.get("minutes", 0)
    march = travel.get("march") or {}
    party_ids = {
        c.get("id") for c in state.get("party", {}).values()
        if isinstance(c, dict) and c.get("status") == "alive"
    }
    still_at_limit = any(
        pid in party_ids and isinstance(row, dict)
        and now < row.get("start", 0) + 1440 - 0.00001
        and row.get("minutes", 0) >= 480 - 0.001
        for pid, row in march.items()
    )
    return pending if still_at_limit else None


def accepts_forced_march(ctx, *, at_limit=False):
    """Semantic travel_push_on takes primary authority; phrase check remains only as legacy fallback."""
    if ctx is None:return True
    semantic=ctx.get("travel_push_on")
    if semantic=="push":return True
    if semantic=="stop":return False
    if "request" not in ctx:return True
    from books.book_tables import NUM, integer
    text=ctx["request"]
    if re.search(r"(?:不|别|不要|拒绝)(?:再|想|打算)?(?:强行军|硬撑|冒险|继续走|继续赶路)|(?:走满|最多|满)(?:八|8)小时.{0,8}(?:就停|便停|扎营)|不超过(?:八|8)小时|(?<!不)(?:扎营|宿营|歇脚|过夜|停下来休息|原地休息)",text):return False
    if re.search(r"不扎营|不休息|强行军|强行(?:赶路|继续)|坚持.{0,6}(?:走|前进|赶路)|硬撑|(?:不休息|不停歇|不停下来|不停步|不歇)(?:[，,。\s]*(?:继续|赶路|走|前进))?|连夜赶|咬咬牙.{0,6}(?:走|赶)|(?:冒|承担).{0,6}力竭",text):return True
    times=re.findall(fr"(?:走|行军|赶路|跋涉|步行)(?:够|满|上|上足|足|完|连续)?\s*({NUM})\s*(?:个)?小时",text)
    if any((integer(t) or 0)>8 for t in times):return True
    prompted=at_limit or bool(re.search(r"强行军|已满八小时|走满了?八小时|八个小时|8\s*小时|脚程.{0,6}(?:满|尽)|摸黑赶路|八小时.{0,12}(?:继续|停下)",ctx.get("last_scene","")))
    return bool(prompted and re.search(r"继续|接着(?:走|赶)|再(?:往前|走|赶)|往前(?:赶|走)|赶着车.{0,6}(?:走|赶)|往.{1,10}(?:走|赶)|^\s*(?:好|可以|行|同意|愿意)[。！!\s]*$",text))


def references(text,state=None):
    if not relevant(text) and not re.search("觅食|沿途采集",text):
        lore=ranger.lore_hits(text,state)
        if lore:return lore
        return [library.read(sid) for sid in (ranger.ENEMY,RANGER)] if re.search(r"游侠|宿敌|偏好地形|自然探索者",text) else []
    ids=[PACE,MARCH,DIFFICULT,TASKS]
    if re.search("野外|森林|密林|荒野|平原|沼泽|草原|沙漠|山地|导航|寻路|方向|迷路|越野|地形|游侠|穿过",text):
        ids.extend((NAV,TERRAIN))
    if re.search("追踪|脚印|踪迹|循迹|血迹|追猎",text):ids.append(TRACK)
    if any("游侠" in c.get("class_levels",{}) for c in (state or {}).get("party",{}).values()):ids.extend((RANGER,ranger.ENEMY))
    if "隐匿" in text and any(c.get("beast_companion") for c in (state or {}).get("party",{}).values()):
        from engine.rules_beasts import SOURCE
        ids.append(SOURCE)
    return [h for sid in ids if (h:=library.read(sid))]


def decimal(n,label,*,max_value=100000,zero=False):
    checks.require(type(n) in (int,float) and math.isfinite(n) and (n>=0 if zero else n>0) and n<=max_value,f"{label}须在可计量范围内。")
    return Fraction(str(n))


def show(n):
    return f"{float(n):.3f}".rstrip("0").rstrip(".")


def required(sources,*ids):
    available={s.get("id") for s in sources}
    missing=[sid for sid in ids if sid not in available]
    checks.require(not missing,"请先查旅行条文 "+", ".join(missing))


@lru_cache
def pace_rows(signature):
    text=library.read(PACE)["text"]
    rows={p:tuple(int(v) for v in (ft,mi,day)) for p,ft,mi,day in
          re.findall(r"(快速|正常|慢速)\s+(\d+) 尺\s+(\d+) 里\s+(\d+) 里",text)}
    if len(rows)!=3:raise ValueError("本地旅行步调表的三列无法完整核对。")
    return rows


@lru_cache
def physical_dcs(signature):
    nav={};tracking={}
    body=library.read(TERRAIN)["text"].split("地形 DC",1)[-1]
    for region,dc in re.findall(r"([^\d]+?)\s*(15|10|5)(?:\n|$)",body):
        for name in re.findall(r"森林|丛林|沼泽|山地|极地|荒漠|丘陵|草原|洼地|农场",region):
            nav[ALIASES.get(name,name)]=int(dc)
    for line in library.read(TRACK)["text"].splitlines():
        m=re.match(r"(软基地面|铺满灰尘或草地|光滑的石地).*?\s(10|15|20)$",line)
        if m:tracking[m[1]]=int(m[2])
    if len(nav)<8 or len(tracking)!=3:raise ValueError("野外导航或追踪原表缺列。")
    return nav,tracking


def skill_bonus(c,terrain,ctx=None):
    from engine import knowledge_domain
    bonus=knowledge_domain.check_bonus(c,"wis","求生",None,False)
    if bonus>=checks.proficiency(c) and ranger.ground(c,terrain,ctx):
        bonus=max(bonus,2*checks.proficiency(c))
    return checks.mod(c,"wis")+bonus


def survival(state,key,label,dc,terrain,out,modifier=0,advantage=0,*,ctx=None,disadvantage=False):
    c=checks.actor(state,key)
    return checks.d20(state,out,label,skill_bonus(c,terrain,ctx)+modifier,dc,advantage=advantage,
                 actor_key=key,ability="wis",disadvantage=disadvantage,context={"skill":"求生"})[0]


def natural_explorers(state,party,terrain,duration,ctx=None):
    if duration<60:return set()
    return {k for k in party if terrain and ranger.ground(state["party"][k],terrain,ctx)}


def travel_group(state,op,ctx):
    all_party=state["party"]
    members=op.get("party")
    location=(ctx or {}).get("origin","")
    if members is None:members=[k for k,c in all_party.items() if c["status"]!="dead" and
                               (not c.get("travel_separated") or c.get("travel_location")==location)]
    checks.require(isinstance(members,list) and members and all(isinstance(k,str) and k in all_party for k in members)
              and len(set(members))==len(members),"行进队列须由实际存在、不重复的队员组成。")
    checks.require(all(all_party[k]["status"]=="alive" for k in members),"先决定如何安置或运送无法步行的同行者。")
    if "hero" in members:checks.require(all(not all_party[k].get("travel_separated") or all_party[k].get("travel_location")==location for k in members),"同行者尚未在当前地点会合。")
    return members


def route_proof(state,op,origin,destination,sources,ctx):
    total=decimal(op.get("route_miles"),"路线里程")
    quote=checks.string(op.get("route_quote"),"已记载的路线及里程",500)
    candidates=[h for h in sources if h.get("kind")=="campaign"]+list((ctx or {}).get("routes",[]))
    units=r"(?:英里|里|哩|miles?\b)"
    for hit in candidates:
        text=hit["text"]
        if re.sub(r"\s+","",quote) not in re.sub(r"\s+","",text):continue
        wording=unicodedata.normalize("NFKC",quote).replace(" ","")
        heading=hit.get("title","")
        if not all(place in wording+heading for place in (origin,destination)):continue
        numbers=re.findall(r"([0-9]+(?:\.\d+)?|[一二两三四五六七八九十百]+)"+units,wording,re.I)
        if len(set(numbers))!=1:continue
        for num in numbers:
            if num[0].isdigit():val=Fraction(num)
            else:
                from books.book_tables import integer
                try:val=integer(num)
                except ValueError:continue
            if val==total:return float(total),{"source":hit.get("id","已公开场景"),"quote":quote}
    raise ValueError("这条路线的起点、目的地和里程须有同一段模组或已发生场景支撑；也可先走一段，保留目的地。")


_MILESTONE = re.compile(r"(?:\s*·\s*(?:往[^·]+?|沿途)\s*\d+(?:\.\d+)?里处)+$")
_MILESTONE_SEG = re.compile(r"^(?:(?:往[^·]+?|沿途)\s*\d+(?:\.\d+)?里处|往[^·]+?(?:商道|大道|大路|路))$")


def _clean_road_origin(origin, campaign_id="lost_mine"):
    if not origin or origin.strip() == "冒险启程前":
        return "无冬城" if campaign_id == "lost_mine" else "出发地"
    return origin


def _format_road_location(origin, destination, miles, campaign_id="lost_mine"):
    origin = _clean_road_origin(origin, campaign_id)
    cleaned = _MILESTONE.sub("", origin).strip() or origin
    parts = [p.strip() for p in cleaned.split(" · ") if p.strip()]
    base = ""
    if parts and not _MILESTONE_SEG.match(parts[0]) and parts[0] != "冒险启程前":
        base = parts[0]
    dest = (destination or "").strip()
    if base and dest.startswith(base + " · "):
        dest = dest[len(base) + 3:].strip()
    toward = f"往{dest}" if dest else "沿途"
    miles_val = round(float(miles), 1) if float(miles) >= 1 else round(float(miles), 2)
    miles_txt = show(miles_val)
    if base:
        return f"{base} · {toward} {miles_txt}里处"
    return f"{toward} {miles_txt}里处"


def _format_lost_location(origin, campaign_id="lost_mine"):
    origin = _clean_road_origin(origin, campaign_id)
    cleaned = _MILESTONE.sub("", origin).strip() or origin
    parts = [p.strip() for p in cleaned.split(" · ") if p.strip()]
    base = parts[0] if parts and not _MILESTONE_SEG.match(parts[0]) and parts[0] != "冒险启程前" else "荒野"
    return f"{base}附近 · 偏离原路线"


def _same_corridor(goal, prev_goal):
    if not goal or not prev_goal:
        return False
    if goal == prev_goal:
        return True
    short, long = (goal, prev_goal) if len(goal) <= len(prev_goal) else (prev_goal, goal)
    return len(short) >= 2 and short in long


def itinerary(state,op,party,sources,ctx):
    travel=state.setdefault("travel",{"march":{},"routes":{}})
    group=",".join(sorted(state["party"][k]["id"] for k in party))
    previous=travel["routes"].get(group,{})
    origin=(ctx or {}).get("origin") if "hero" in party else state["party"][party[0]].get("travel_location") or (ctx or {}).get("origin")
    origin=origin or previous.get("location") or checks.string(op.get("origin","出发地"),"起点",100)
    origin=_clean_road_origin(origin,state.get("campaign_id","lost_mine"))
    raw=op.get("destination",previous.get("destination","") if not previous.get("arrived") else "")
    goal=checks.string(raw,"预定目的地",100) if raw else ""
    same=(previous and not previous.get("arrived") and origin==previous.get("location")
          and (goal==previous["destination"] or _same_corridor(goal,previous.get("destination",""))))
    if same and goal and goal!=previous.get("destination") and len(goal)<len(previous.get("destination","")):
        previous["destination"]=goal
    route=previous if same else {"origin":origin,"destination":goal,"miles":0,"total":None,"location":origin,"lost":False}
    if not same and previous.get("lost") and origin==previous["location"]:
        route.update(lost=True,recovery_minutes=previous["recovery_minutes"])
    if not same and previous.get("lost_tracks") and origin==previous["location"]:
        route["lost_tracks"]=previous["lost_tracks"]
    if "route_miles" in op:
        checks.require(goal and goal!=route["origin"],"路线需要不同的起点与目的地。")
        total,proof=route_proof(state,op,route["origin"],goal,sources,ctx)
        checks.require(route["total"] in (None,total) and total>=route["miles"],"该路线已有不同的里程记录。")
        route.update(total=total,source=proof)
    travel["routes"][group]=route
    return route


def track(state,op,party,terrain,out,route,retry=False,ctx=None):
    data=op.get("tracking",{})
    checks.require(isinstance(data,dict),"追踪需要填写地面与线索。")
    key=data.get("actor",party[0]);checks.require(key in party,"追踪人须在队列中。")
    if retry:
        checks.require(route.get("lost_tracks"),"之前没有失去踪迹。")
        # Retrying the same trail uses its recorded surface, age and clues.
        prev=route["lost_tracks"]
        data={**prev,**data}
        initiative.clock(state,10 if prev.get("indoors") else 60)
    info=dict(data)
    species=data.get("species","")
    if not species and ctx:
        species=next((v for entry in ranger.rows(state["party"][key]) for v in entry["group"]
                      if v in ctx.get("request","") and ranger.footprints(v,ctx)),"")
    known=bool(species and ranger.footprints(species,ctx))
    enemy=known and ranger.favored(state["party"][key],species)
    if ctx and ctx.get("request") and (species or ranger.rows(state["party"][key])):
        local=[s for s,_ in ranger.here_lines(ctx)]
        witness=[line for line,_ in ranger.footprints(species,ctx)]
        clear=any(re.search(r"(?:清晰|清楚|明显|完整|连续).{0,12}(?:脚印|足迹|痕迹)|(?:脚印|足迹|痕迹).{0,9}(?:清晰|清楚|明显|完整|连续)",s) for s in witness)
        data={**data,"obvious":clear}
        if data.get("multiple_sets"):
            data["multiple_sets"]=any(re.search(r"(?:两|[二三四五六七八九十]|[2-9]|好几|数|多)(?:组|串|排|道|套).{0,6}(?:脚印|足迹|痕迹)",line) for line in local)
        clues=data.get("clues",[])
        if isinstance(clues,list):
            data["clues"]=[v for v in clues if isinstance(v,str) and any(v in line for line in local)]
        elif type(clues) is int:
            data["clues"]=[word for word in ("断枝","拖痕","血迹","碎布","掉落的羽毛") if any(word in line for line in local)]
        info=dict(data)
    if data.get("no_signs"):success=False;out.append("此处没有可循的踪迹。")
    elif data.get("obvious"):success=True;out.append("痕迹清晰，追踪人可以直接辨认。")
    else:
        surface=data.get("surface","")
        surface={"雪地":"软基地面","泥地":"软基地面","泥滩":"软基地面","软地":"软基地面","软土":"软基地面","草地":"铺满灰尘或草地","灰尘":"铺满灰尘或草地","石地":"光滑的石地","石板":"光滑的石地"}.get(surface,surface)
        _,dcs=physical_dcs(library._ready)
        checks.require(surface in dcs,"请按实际痕迹选择软地、灰尘/草地或光滑石面。")
        age=data.get("days_old",0)
        if type(age) is float and 0<=age<=36500:age=int(age)
        age=checks.integer(age,0,36500,"离开整日数")
        clues=data.get("clues",[])
        checks.require(isinstance(clues,list) and len(clues)<=30 and all(isinstance(v,str) and v.strip() for v in clues) and len(set(clues))==len(clues),"按现场真实、不同的遗留线索分别记录。")
        dc=dcs[surface]+5*age-5*len(clues)
        if dc<=0:
            success=True;out.append("痕迹清晰，追踪人可以直接辨认。")
        else:
            success=survival(state,key,"追踪 · 感知（求生）",dc,terrain,out,
                             ctx=ctx,advantage=int(bool(data.get("multiple_sets") or enemy)),disadvantage=bool(data.get("heavy_traffic")))
            if enemy:state["rolls"][-1]["ranger_enemy_source"]=ranger.ENEMY
            info["surface"]=surface
    route["lost_tracks"]=None if success else info
    return success,species if known else ""


def _corridor_key(origin, destination, campaign_id="lost_mine"):
    a = _clean_road_origin(origin, campaign_id)
    a = (_MILESTONE.sub("", a).strip() or a).split(" · ")[0].strip()
    b = (destination or "").strip().split(" · ")[0].strip()
    if not a or not b or a == b:
        return None
    return tuple(sorted((a, b)))


def _is_known_corridor(state, route):
    key = _corridor_key(route.get("origin", ""), route.get("destination", ""), state.get("campaign_id", "lost_mine"))
    if not key:
        return False
    known = state.get("travel", {}).get("known_corridors", [])
    return list(key) in known or key in known


def _remember_corridor(state, route):
    key = _corridor_key(route.get("origin", ""), route.get("destination", ""), state.get("campaign_id", "lost_mine"))
    if not key:
        return
    corridors = state.setdefault("travel", {}).setdefault("known_corridors", [])
    pair = list(key)
    if pair not in corridors:
        corridors.append(pair)


def navigate(state,op,party,terrain,pace,rangers,out,route,ctx=None):
    key=op.get("navigate")
    if not key:return
    checks.require(key in party,"导航员须为同行者。")
    known_road = bool(op.get("road") or (op.get("road") is not False and not op.get("magical_disorientation") and not op.get("map_item") and _is_known_corridor(state, route)))
    if known_road or rangers and not op.get("magical_disorientation"):
        out.append("沿明确路线前进。" if known_road else "自然探索者带队，在偏好地形中保持方向。")
        return
    dcs,_=physical_dcs(library._ready)
    checks.require(terrain in dcs,"请用野外导航表能确定的实际陆上地形。")
    if op.get("map_item"):
        item=op["map_item"]
        checks.require(isinstance(item,str) and ("图" in item or "map" in item.lower()) and any(state["party"][k]["inventory"].get(item,0)>0 for k in party),"须持有能正确覆盖此区域的地图。")
    success=survival(state,key,"野外导航 · 感知（求生）",dcs[terrain],terrain,out,
                     {"慢速":5,"正常":0,"快速":-5}[pace],int(bool(op.get("sky_visible") or op.get("map_item"))),ctx=ctx)
    if not success:
        face=checks.dice(6)
        route.update(lost=True,recovery_minutes=face*60)
        checks.record(state,out,f"队伍偏离路线。重新寻路需要 {face} 小时。",[face],source=NAV)


def measure(op):
    fields=[name for name in ("hours","minutes","days","miles") if name in op]
    checks.require(len(fields)==1,"请给出一段行程的分钟、小时、旅行日或里程其中一项。")
    unit=fields[0];value=decimal(op[unit],"行程",max_value={"hours":240,"minutes":14400,"days":30,"miles":3000}[unit])
    if unit=="days":checks.require(value.denominator==1,"旅行日对应整日；不足一日请用小时。")
    return unit,value


def march_windows(state,party):
    now=state["minutes"];ledger=state["travel"]["march"];windows={}
    for k in party:
        person=state["party"][k]["id"]
        row=ledger.get(person)
        if row is None or now>=row["start"]+1440-.00001:
            row=ledger[person]={"start":now,"minutes":0}
        windows[k]=row
    return windows


def march_save(state,key,minutes,out):
    i=int(minutes//60)-8
    if i<=0 or abs(minutes-round(minutes/60)*60)>.001:return
    c=state["party"][key];dc=10+i
    bonus=checks.mod(c,"con")+checks.proficiency(c)*int("con" in c.get("saves",[]))
    passed,_=checks.d20(state,out,c["name"]+" 强行军体质豁免",bonus,dc,actor_key=key,save_ability="con",
                   context={"source":MARCH})
    if not passed:rules_conditions.change_fatigue(state,key,1,out)


def fraction(n):
    return Fraction(str(n))


MARCH_LIMIT_NOTICE = "今日正常行军已满八小时，可扎营休息至次日，或决定继续强行军"


def advance_leg(state,op,party,route,unit,value,rangers,out,waypoint=None):
    pace=op["pace"]
    ft,mi,day=pace_rows(library._ready)[pace]
    day_count=int(value) if unit=="days" else 1
    moved=Fraction(0);elapsed=Fraction(0);walking=Fraction(0);stopped=""
    recover=op.get("mode")=="recover"
    requested_distance=value if unit=="miles" else None
    for i in range(day_count):
        # The printed daily column includes breaks. An overnight wait between
        # explicitly requested travel days has no mechanical long-rest benefit.
        if i:initiative.clock(state,960);elapsed+=960
        remaining={"minutes":value,"hours":value*60,"days":Fraction(480),"miles":None}[unit]
        while remaining is None or remaining>0:
            windows=march_windows(state,party)
            worst=max(rules_conditions.fatigue(state["party"][k]) for k in party)
            if worst>=5 or any(state["party"][k]["status"]!="alive" or rules_effects.effect_names(state["party"][k])&
                               (rules_conditions.INCAPACITATED|{"石化","麻痹","受擒","束缚","擒抱"}) for k in party):
                stopped="有同行者不能继续步行";break
            if not op.get("push_on") and any(row["minutes"]>=480-.001 for row in windows.values()):
                stopped=MARCH_LIMIT_NOTICE;break
            # Fractional legs share the same absolute hour boundaries. A
            # half-hour here and another half-hour later produce one save.
            limits=[]
            for row in windows.values():
                walked=fraction(row["minutes"])
                limits.extend(((walked//60+1)*60-walked, fraction(row["start"]+1440-state["minutes"])))
            step=min(limits)
            if remaining is not None:step=min(step,remaining)
            rate=Fraction(ft,5280) if unit=="minutes" else Fraction(day,480) if unit=="days" else Fraction(mi,60)
            if any(row["minutes"]>=480-.001 for row in windows.values()):rate=Fraction(mi,60)
            if op.get("difficult") and not rangers:rate/=2
            if worst>=2:rate/=2
            if requested_distance is not None:step=min(step,(requested_distance-moved)/rate)
            if recover:step=min(step,fraction(route.get("recovery_minutes",0)))
            elif not route.get("lost") and route["total"] is not None:
                step=min(step,max(Fraction(0),fraction(route["total"])-fraction(route["miles"]))/rate)
            if waypoint is not None:step=min(step,max(Fraction(0),fraction(waypoint)-moved)/rate)
            if step<=0:break
            new_miles=step*rate;moved+=new_miles;elapsed+=step;walking+=step
            initiative.clock(state,float(step))
            for key,row in windows.items():
                row["minutes"]=round(row["minutes"]+float(step),6)
                march_save(state,key,row["minutes"],out)
            if remaining is not None:remaining-=step
            if recover:
                route["recovery_minutes"]=max(0,round(route["recovery_minutes"]-float(step),6))
                if not route["recovery_minutes"]:
                    route.update(lost=False)
                    stopped="已经找回方向，停步选择下一段路线";break
            elif not route.get("lost"):
                route["miles"]=round(route["miles"]+float(new_miles),8)
                if route["total"] is not None and route["miles"]>=route["total"]-1e-7:
                    route.update(arrived=True,miles=route["total"]);stopped="抵达目的地";break
            if waypoint is not None and moved>=fraction(waypoint):
                stopped="在路上遇到阻碍";break
            if requested_distance is not None and moved>=requested_distance:break
        if stopped:break
    if moved and not stopped and any(row["minutes"] >= 480-.001 for row in march_windows(state,party).values()):
        stopped=MARCH_LIMIT_NOTICE
    route["last_walk_minutes"]=float(walking)
    return moved,elapsed,stopped


def apply(state,op,out,sources,ctx=None):
    library.prepare()
    mode=op.get("mode","walk")
    checks.require(mode in {"walk","recover","track","retrack"},"旅行方式应为步行、重新寻路或循迹。")
    checks.require(not state.get("combat",{}).get("active"),"先攻轮中请使用战斗移动。")
    required(sources,PACE,MARCH) if mode in {"walk","recover"} else required(sources,TRACK)
    party=travel_group(state,op,ctx)
    pace=PACE_ALIAS.get(op.get("pace"),op.get("pace","正常"));checks.require(pace in pace_rows(library._ready),"请选择快速、正常或慢速步调。")
    terrain=ALIASES.get(op.get("terrain"),op.get("terrain",""))
    if op.get("difficult"):required(sources,DIFFICULT)
    if op.get("navigate"):required(sources,NAV,TERRAIN)
    if "tracking" in op:required(sources,TRACK)
    checks.require("tracking" not in op or isinstance(op["tracking"],dict),"请给出实际踪迹条件。")
    if "tracking" in op and op.get("navigate"):
        checks.require(op["tracking"].get("actor",party[0])!=op["navigate"],"同一角色不能同时负责导航与追踪。")
    if data:=op.get("forage"):
        from engine import rules_supplies as supply
        checks.require(isinstance(data,dict) and mode=="walk" and pace!="快速","沿途觅食需要正常或慢速步调。")
        people=data.get("actors")
        checks.require(isinstance(people,list) and people and all(k in party for k in people),"觅食者须在实际同行的队列中。")
        checks.require(op.get("navigate") not in people and ("tracking" not in op or op["tracking"].get("actor",party[0]) not in people),"觅食者不能同时负责导航或追踪。")
        for k in people:supply.ability(state["party"][k])
        for k in party:
            if not state["party"][k].get("nutrition",{}).get("active"):
                supply.handle(state,{"mode":"begin","actor":k,**({"hot":op["hot"]} if "hot" in op else {})},out,sources,ctx)
            elif "hot" in op:
                supply.handle(state,{"mode":"climate","actor":k,"hot":op["hot"]},out,sources,ctx)

    lost=state.get("campaign_id","lost_mine")=="lost_mine"
    transport_ctx=ctx or {}
    if (lost and mode=="walk" and "hero" in party and adventure_hooks.for_campaign(state).has_transport(state,transport_ctx)
            and adventure_hooks.for_campaign(state).requests_driver(transport_ctx.get("request",""))):
        checks.require(op.get("transport") in {"货车","牛车","四轮货车"},"玩家明确驾驶实际受托的货车。行程须记录 transport 为货车。")
    if op.get("transport") not in (None,"步行","foot"):
        vehicle=op["transport"]
        checks.require(isinstance(vehicle,str) and vehicle in {"客车","货车","四轮货车","马车","牛车"},"此行程适用于徒步或有依据的陆上车辆。")
        known=any(state["party"][k].get("inventory",{}).get(vehicle,0)>0 for k in party) or entourage.has_following_vehicle(state,vehicle,(ctx or {}).get("origin",""))

        if lost and not adventure_hooks.for_campaign(state).route_record(state).get("robbed") and adventure_hooks.for_campaign(state).transport_available(state,(ctx or {}).get("origin","")):
            wording=r"(?:把|将).{0,8}"+vehicle+r".{0,5}(?:交给|借给|托付给)你|(?:你|你们).{0,10}(?:驾着|赶着|驾驶|掌着|拿到了).{0,6}"+vehicle
            known=known or any(re.search(wording,row["text"]) for row in (ctx or {}).get("routes",[]))
            known=known or (adventure_hooks.for_campaign(state).has_transport(state,transport_ctx) and not adventure_hooks.for_campaign(state).other_transport_request(transport_ctx.get("request","")) and vehicle in {"牛车","货车","四轮货车"})
        checks.require(not re.search(r"(?:货车|牛车|马车).{0,8}(?:留在|留下|停在|留给)|弃车|我独自徒步",(ctx or {}).get("request","")),"玩家将车辆留在原处，本段请按其实际行进方式。")
        if not known:
            raise VehicleUnavailable("请先核实现场实际可用的陆上车辆。")
    route=itinerary(state,op,party,sources,ctx)
    town=route["origin"].split(" · ")[0]
    landmark=route["destination"]
    short_landmark=landmark[len(town)+3:] if town and landmark.startswith(town+" · ") else landmark
    same_town_dest=bool(town and landmark and landmark.startswith(town+" · "))
    local_visit=bool(landmark and route["total"] is None
                     and (same_town_dest or (op.get("transport") in (None,"步行","foot")
                                             and any(h.get("kind")=="campaign" and town in h.get("title","")
                                                     and short_landmark in h.get("title","").split(" · ")[-1] for h in sources)))
                     and isinstance(op.get("minutes"),(int,float)) and 0<op["minutes"]<=60 and mode=="walk")
    start=state["minutes"]
    waypoint=None
    ranger_note=""
    town_limit=None
    if mode in {"track","retrack"}:
        checks.require(not any(f in op for f in ("minutes","hours","days","miles")),"判迹时间按实际是否重新搜索结算。")
        checks.require(mode=="retrack" or not route.get("lost_tracks"),"同一段已经丢失的踪迹须先花时间重新搜寻。")
        track(state,op,party,terrain,out,route,retry=mode=="retrack",ctx=ctx)
        moved=Fraction(0);stopped=""
    else:
        unit,value=measure(op)
        at_limit=any(row["minutes"]>=480-.001 for row in march_windows(state,party).values())
        pending_limit=bool(march_limit_pending(state))
        semantic_push=(ctx or {}).get("travel_push_on")=="push"
        push_allowed=accepts_forced_march(ctx,at_limit=at_limit or pending_limit)
        effective_push=(op.get("push_on") is True or (semantic_push and op.get("push_on") is not False and (at_limit or pending_limit))) and push_allowed
        op={**op,"pace":pace,"push_on":effective_push}
        approx={"minutes":value,"hours":value*60,"days":value*480,
                "miles":value*60/pace_rows(library._ready)[pace][1]}[unit]
        old_terrain=route.get("ranger_terrain",{})
        prior=old_terrain.get("minutes",0) if old_terrain.get("terrain")==terrain and old_terrain.get("until")==start else 0
        if route.get("total") is not None:
            distance_left=max(0,route["total"]-route["miles"])
            # Even at the slower difficult/exhausted pace this segment may end before an hour.
            limit=distance_left*60/pace_rows(library._ready)[pace][1]
            if op.get("difficult"):limit*=2
            if any(rules_conditions.fatigue(state["party"][k])>=2 for k in party):limit*=2
            approx=min(approx,limit)
        rangers=natural_explorers(state,party,terrain,approx+prior,ctx)
        if rangers:required(sources,RANGER)
        if op.get("stealth"):
            lone=state["party"][party[0]] if len(party)==1 else {}
            companion=lone.get("beast_companion") or {}
            with_beast=companion.get("status")=="alive" and ranger.ground(lone,terrain,ctx)
            if with_beast and pace=="正常":required(sources,rules_beasts.SOURCE)
            checks.require(pace=="慢速" or len(party)==1 and (rangers or with_beast) and pace=="正常","途中隐匿需要慢速，或游侠只与伴侣在偏好地形以正常步调前进。")
        if mode=="recover":checks.require(route.get("lost"),"当前路线没有需要重新确认的失向记录。")
        elif route.get("lost"):raise ValueError("已偏离这条路线。可花已知的剩余时间寻路，或停下采取其他行动。")
        else:navigate(state,op,party,terrain,pace,rangers,out,route,ctx)
        tracking=None
        if "tracking" in op:
            checks.require(not route.get("lost_tracks"),"需要先花时间重新寻找已丢失的踪迹。")
            tracking=track(state,op,party,terrain,out,route,ctx=ctx)
        forage_origin=(ctx or {}).get("origin") or route["location"]
        if lost and mode=="walk":

            waypoint=adventure_hooks.for_campaign(state).next_waypoint(state,route,party,ctx)
            if waypoint is None:

                town_limit=adventure_hooks.for_campaign(state).destination_limit(state,route,party,ctx)
        moved,_,stopped=advance_leg(state,op,party,route,unit,value,rangers,out,waypoint if waypoint is not None else town_limit)
        if stopped==MARCH_LIMIT_NOTICE:
            state["travel"]["pending_march_limit"]={"at":state["minutes"],"location":route["location"],
                                                    "destination":route.get("destination",""),"party":list(party)}
        elif moved:
            state["travel"].pop("pending_march_limit",None)
        walked=prior+route.get("last_walk_minutes",0)
        if terrain and moved and any(ranger.ground(state["party"][k],terrain,ctx) for k in party):
            route["ranger_terrain"]={"terrain":terrain,"until":state["minutes"],"minutes":walked}
        else:route.pop("ranger_terrain",None)
        if tracking and tracking[0] and moved and walked>=60 and op["tracking"].get("actor",party[0]) in rangers:
            details=ranger.details(tracking[1],ctx,start)
            route["ranger_tracks"]={"source":RANGER,"at":start,"facts":details}
            ranger_note="自然探索者辨认踪迹："+details
            out.append(ranger_note)
        elif tracking and not tracking[0] and op["tracking"].get("actor",party[0]) in rangers:
            ranger_note="你在途中失去了踪迹。若想重新找到同一条线索，可以停下来搜索。"
        if town_limit is not None and moved>=fraction(town_limit):stopped="抵达凡达林"
        if local_visit and moved and not stopped and not route.get("lost"):
            route.update(arrived=True,total=route["miles"])
            stopped="抵达目的地"
        if moved:
            if not route.get("lost") and (op.get("road") or route.get("arrived")):
                _remember_corridor(state, route)
            if route.get("arrived"):route["location"]=route["destination"]
            elif route.get("lost"):route["location"]=_format_lost_location(route["origin"],state.get("campaign_id","lost_mine"))
            else:
                route["location"]=_format_road_location(route["origin"],route["destination"],route["miles"],state.get("campaign_id","lost_mine"))
            for k,c in state["party"].items():
                if k in party:
                    c["travel_location"]=route["location"];c["travel_separated"]="hero" not in party
                elif "hero" in party and not c.get("travel_separated"):
                    c["travel_location"]=(ctx or {}).get("origin") or route["origin"];c["travel_separated"]=True
            if "hero" in party:
                on_foot=op.get("transport") in ("步行","foot") or bool(re.search(r"(?:货车|牛车|马车).{0,8}(?:留在|留下|停在|留给)|弃车|我独自徒步",(ctx or {}).get("request","")))
                entourage.sync_location(state,(ctx or {}).get("origin") or route["origin"],route["location"],move_vehicles=not on_foot)
                if op.get("transport") not in (None,"步行","foot"):
                    entourage.ensure_vehicle(state,op["transport"],location=route["location"])
        tasked={op.get("navigate")}
        if op.get("forage"):
            supply.forage(state,op["forage"],party,pace,terrain,rangers,forage_origin,route["location"],moved,out,sources,ctx)
            tasked.update(op["forage"]["actors"])
        if "tracking" in op:tasked.add(op["tracking"].get("actor",party[0]))
        watchers=[k for k in party if k not in tasked or k in rangers]
        route["watchers"]={k:(-5 if pace=="快速" and "地城探索者" not in state["party"][k].get("feats",[]) else 0) for k in watchers}
        elapsed_min=state['minutes']-start
        if moved or elapsed_min or not stopped:
            out.append(f"按{pace}步调行走{show(moved)}里，经过{show(elapsed_min)}分钟。"
                       +(f"{stopped}。" if stopped else "")+(f"目标是{route['destination']}。" if route['destination'] and not route.get("arrived") else ""))
        else:
            out.append(f"{stopped}，尚未继续迈步。")
    seq=state["travel"]["sequence"]=1+state["travel"].get("sequence",0)
    state["travel"]["last"]={"party":party,"location":route["location"],"destination":route["destination"],"distance_miles":float(moved),
                             "elapsed":round(state["minutes"]-start,2),"arrived":bool(route.get("arrived")),"lost":bool(route.get("lost")),
                             "route_miles":route["miles"],"route_total":route["total"],"sequence":seq,"stopped":stopped,"pace":pace,"mode":mode,
                             "source":TRACK if mode in {"track","retrack"} else PACE}
    if mode in {"walk","recover"}:
        state["travel"]["last"].update(watchers=route["watchers"],stealth_attempted=bool(op.get("stealth")))
        if op.get("transport") not in (None,"步行","foot"):
            state["travel"]["last"]["transport"]=op["transport"]
        elif "hero" in party and op.get("transport") not in ("步行","foot"):
            active_v=entourage.following_vehicles(state)
            if active_v:
                state["travel"]["last"]["transport"]=active_v[0]["name"]
        if "hero" in party:
            if active_v:=entourage.following_vehicles(state):
                state["travel"]["last"]["vehicles"]=[v["name"] for v in active_v]
            if active_e:=entourage.following_entourage(state):
                state["travel"]["last"]["entourage"]=[m["name"] for m in active_e]
    if not moved and state.get("road_journey",{}).get("section"):
        state["travel"]["last"]["road_section"]=state["road_journey"]["section"]
    if ranger_note:state["travel"]["last"]["ranger_trail"]=ranger_note
    if "hero" in party:state["travel"]["hero_last"]=state["travel"]["last"].copy()
    if waypoint is not None and (moved or waypoint==0):
        adventure_hooks.for_campaign(state).reach_waypoint(state,state["travel"]["last"],waypoint,transport_ctx,op.get("transport"))
    elif town_limit is not None and moved:

        adventure_hooks.for_campaign(state).record_arrival_leg(state,state["travel"]["last"],ctx,op.get("transport"))
    elif lost and moved and mode=="walk":
        adventure_hooks.for_campaign(state).record_transport_leg(state,state["travel"]["last"],transport_ctx,op.get("transport"))
    return state["travel"]["last"]


def context(ctx):

    scenes=[{"id":"以往公开场景","title":"","text":m["text"]} for m in ctx.get("近期对话",[]) if m.get("role")=="assistant"]
    scenes.extend({"id":m.get("action","已公开路线"),"title":m.get("topic",""),"text":m["text"]} for m in ctx.get("世界档案",[])
                  if m.get("kind") in {"clue","event","ruling"} and m.get("visible") and isinstance(m.get("text"),str))
    last_scene=next((m["text"] for m in reversed(ctx.get("近期对话",[])) if m.get("role")=="assistant"),"")
    arcane_facts=[{"id":m.get("action") or m.get("id"),"title":m.get("topic",""),"text":m["text"]} for m in ctx.get("世界档案",[]) if m.get("kind") in {"clue","secret","ruling","event"} and isinstance(m.get("text"),str)]
    witnessed=[m["text"] for m in ctx.get("世界档案",[]) if m.get("visible") and m.get("epoch")==ctx.get("当前主角视角编号")
               and m.get("kind")=="event" and isinstance(m.get("text"),str)]
    from engine import rules_research
    from engine import rules_web
    road_context=adventure_hooks.for_campaign(ctx).travel_context(ctx)
    return {"ranger_scene":ranger.scene_context(ctx),"web_terrain":rules_web.local_facts(ctx,ctx.get("当前地点","")),**road_context,**rules_research.context(ctx),"downtime_epoch":ctx.get("当前主角视角编号",0),"arcane_facts":arcane_facts,"witnessed_transfers":witnessed,"origin":ctx.get("当前地点",""),"witness_location":ctx.get("当前地点",""),"routes":scenes,"request":ctx.get("输入",""),"last_scene":last_scene,"travel_push_on":ctx.get("travel_push_on")}


def anchor_scene(draft,ctx,state,plan):
    if not any(o.get("op")=="travel" for o in plan.get("ops",[])):return
    draft["minutes"]=round(state["minutes"]-ctx["权威角色与战局"]["minutes"],2)
    entry=state.get("travel",{}).get("hero_last",{})
    before=ctx["权威角色与战局"].get("travel",{}).get("sequence",0)
    draft["location"]=entry["location"] if entry.get("sequence",0)>before else ctx["当前地点"]


def reject_clock_only(ops,request):
    ranger.guard_tracking(ops,request)
    if not ops or not all(isinstance(o,dict) and o.get("op")=="advance" for o in ops):return
    if re.search(r"等待|等候|等他们|等他|等她|休息|搭车|乘|骑|坐船|飞行|如果|假设",request):return
    activity=r"(?:徒步|步行|赶路|行军|(?:沿|顺着).{1,10}(?:走|前进)|走)"
    span=r"[\d一二两三四五六七八九十半.]+(?:个)?(?:小时|分钟|天|日|里)"
    if re.search(activity+r".{0,8}"+span,request):
        raise ValueError("玩家正在按时长或距离徒步。请用 travel 同时结算步调、位置与时钟。")


def reconcile_time(plan,request):
    """Travel moves the engine clock upfront. Another clock operation needs
    an independently requested activity such as waiting after the journey."""
    plan["intrinsic_time_only"]=True
    enforce_limit(plan["ops"],request)
    separate=re.compile(r"(?:另外|额外|然后|随后|之后|再|先)[^。！？]{0,10}(?:等(?:候|待)?|停留|歇脚|交谈|巡逻|练习|工作|搜查|休整)")
    keep=[]
    for op in plan["ops"]:
        if op.get("op")!="advance":keep.append(op);continue
        quote=op.get("additional_for")
        if isinstance(quote,str) and len(quote.strip())>=2 and quote.strip() in request and re.search("等|停留|歇脚|交谈|巡逻|练习|工作|搜查|休整",quote):
            keep.append(op)
        elif separate.search(request):raise ValueError("旅行已经计时；另有等待等独立活动，请在 advance.additional_for 引用玩家原话。")
    plan["ops"]=keep


def enforce_limit(ops,request):
    from books.book_tables import NUM, integer
    qty=rf"(?P<n>{NUM}|半)(?:个)?(?P<u>小时|分钟|天|日|英里|里路|里)"
    match=re.search(r"(?:只|最多|至多|仅|只打算)(?:再|往前|赶路|行军|前进|步行|徒步|旅行|行走|走|走出|赶|行进|快进|平静路程的|平静的路程|再走|最多|上|\s)*"+qty,request)
    if not match:return
    requested=Fraction(1,2) if match["n"]=="半" else integer(match["n"])
    factors={"小时":60,"分钟":1,"天":480,"日":480,"英里":1,"里":1,"里路":1}
    distance="里" in match["u"]
    total=0
    for op in ops:
        if op.get("op")!="travel" or op.get("mode","walk")!="walk":continue
        field,value=measure(op)
        if (field=="miles")!=distance:raise ValueError("请以玩家限定的时长或里数规划本段，以便核对上限。")
        total+=value*{"minutes":1,"hours":60,"days":480,"miles":1}[field]
    if total>requested*factors[match["u"]]:raise ValueError("整批旅行超过本轮玩家明确限定的时长或里程，请合计所有 travel 并在指定位置停步。")
