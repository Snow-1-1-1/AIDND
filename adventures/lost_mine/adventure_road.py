"""Play the first road encounter from the locally supplied adventure."""
from engine import scene_coordinates as geo
from engine import checks
from engine import initiative
from engine import rules_conditions
from engine import rules_downtime
from engine import rules_effects
from engine import rules_travel
from engine import transactions
from functools import lru_cache
import re

from books import library
from adventures import hosting
from books.adventure_index import outline


FORMATION_PROMPT="货车还在出发地。启程前，你想让其余同行者坐车、在旁随行，还是走在队伍前后？"
SITE="三猪小径 · 弯道"
BACK="三猪小径 · 弯道前的来路"
ROAD="地精箭矢"
AMBUSH="地精伏击"
KEY="triboar-road-bend"
IDS=tuple(f"road_goblin_{i}" for i in range(1,5))
NAMES=("路北的地精甲","路南的地精乙","路北的地精丙","路南的地精丁")
ROAD_DISTANCE=60  # This table's two normal travel days and half a day on the trail.
VISTA="五十尺外，两匹马倒在弯道上，身上插着黑羽箭。两旁的树丛一直逼到路肩，看不清深处。"
WAGON_NOUN=r"(?:四轮货车|货车|牛车)"
COMMISSION_WAGON=(r"(?:(?:这辆|那辆|这架|原来|刚铎|已经|先前|原先|受托|托付给我|托付|委托|"
                  r"交给我|交由我|照看|的|装有补给的|装着补给的)*)"+WAGON_NOUN)
REINS=(r"(?:握住|握紧|握起|抓住|接过|拿起|拉起|执起)(?:了)?"
       rf"(?:(?:{COMMISSION_WAGON}(?:上)?的)|车上的|手里的)?缰绳")
AGREED_ROUTE=(r"(?:按照|依照|照着|遵循|沿着|按|照|循)(?:原先|原来|先前|事先|当初|之前|与刚铎|和刚铎)*"
              r"(?:约定|约好|说好|商定|谈定|原定|委托)(?:好)?(?:的)?(?:护送|送货)?(?:路线|线路|路径|道路|路走|路)")
DRIVE=rf"(?:亲自|亲手|自己)?(?:来)?(?:{REINS}|执缰|驾车|赶车)"


@lru_cache(maxsize=2)
def _sources(path,stamp):
    sections={title:ref for title,chapter,ref,depth in outline(path,stamp)
              if chapter==ROAD and title in (ROAD,AMBUSH)}
    hits=[library.read(sections[k]) for k in (ROAD,AMBUSH) if k in sections]
    if len(hits)!=2:return ()
    body=hits[1]["text"]
    # Activate this adapter only for the matching edition of the local module.
    if not all(s in body for s in ("三猪小径上行进了约半天","两匹死马","五十尺","四只","隐匿技能调整值：+6","最后一个地精会试图逃往")):return ()
    if not all(s in hits[0]["text"] for s in ("大公路向南","东方的三猪小径","还有半天路程","两头牛拉动货车","如果没有人握住缰绳","采矿补给品和食物")):return ()
    return tuple(hits)


def sources():
    path=library._files()["campaign"]
    return _sources(path,path.stat().st_mtime_ns)


@lru_cache(maxsize=2)
def _hook(path,stamp):
    return next((ref for title,_,ref,_ in outline(path,stamp) if title=="在凡达林见我"),"")


def has_hook(trail):
    if not trail:return False
    path=library._files()["campaign"];hook=_hook(path,path.stat().st_mtime_ns)
    return bool(hook and any(r.get("id","").removesuffix(":1")==hook.removesuffix(":1") for r in trail))


def _accepted(line):
    if re.search(r"尚未|还没|没有|拒绝|未接受|未答应|没有答应|如果|假如|打听|听说|传闻|想招募|尚待|待决定|是否|要不要|[？?]",line):return False
    return bool(re.search(r"(?:接下|接到|接过|承接|接受|答应|应下).{0,14}(?:护送|托付|委托|货车|差事)|(?:当面|已经|正式)接受|"
                         r"(?:刚铎|雇主|货主).{0,20}(?:托付|委托|交给你|交由你|交车)|(?:把|将).{0,15}货车.{0,12}(?:交给你|交还给你|交由你)",line))


def _other_cart_or_question(text):
    return bool(re.search(r"另一[辆台]|另.{0,3}(?:辆|台)车|[别他旁]人(?:的|那辆)|(?:商[贩人]|其他车夫|路人|陌生人|店主|邻居)(?:那辆|的).{0,6}(?:货车|牛车|马车)|"
                          r"问问|打听|请问|询问|问路|我问|是否|听说|猜测|看见|有没|有没有|要不要|前提是|假如|如果|如何|怎么|怎样|[?？]",text))


def alternate_route(text):
    if re.search(r"改道|绕行|绕开|离开.{0,4}大道|走水路|抄近路|另选.{0,4}路线|不走|(?:大公路|大路)(?:一路)?(?:[向往][东西北]|[东西北]行|北上)|三猪小径(?:一路)?(?:[向往][南西北]|[南西北]行|北上)",text):return True
    return bool(re.search(r"三猪小径.{0,12}(?:再|转|拐).{0,8}(?:大公路|大路)",text))


def _toward_commission(text):
    return "凡达林" in text or (re.search(AGREED_ROUTE,text) and re.search(r"受托|刚铎|护送委托",text))


def _departure(world):
    """The accepted hook's actual handover site. A player's new claim cannot move it."""
    from adventures.lost_mine import adventure_opening as opening
    for row in reversed(world.get("story",[])):
        if not has_hook([row]):continue
        place=row.get("location","")
        if place==opening.PLACE:
            # Both the parked cart and the original commission were witnessed on this character's turn.
            witnessed={m.get("text") for m in world.get("memories",[]) if row.get("turn") and m.get("action")==row["turn"]
                       and m.get("visible") and m.get("epoch")==world.get("epoch",0)}
            if {opening.INTRO,opening.JOB}<=witnessed:return row
        elif (re.fullmatch(r"无冬城(?:[ ·・/的]*[\u4e00-\u9fff]{0,8}(?:货栈|仓库|仓栈|车行|车棚|驿站|货场))?",place)
              and not re.search(r"附近|城外|城郊|旁|以[东南西北]|里处",place)):
            epoch=world.get("epoch",0)
            cause=row.get("cause","")
            witnessed=[m for m in world.get("memories",[]) if m.get("visible") and m.get("epoch",0)==epoch]
            if _accepted(cause) and (epoch==0 or any(
                m.get("text")==cause or row.get("turn") and m.get("action")==row["turn"] and _accepted(m.get("text",""))
                for m in witnessed
            )):return row
            if not row.get("turn"):
                accepted=re.sub(r"尚未出城|(?:也)?没有预领报酬","",cause)
                if _accepted(accepted) and "货车" in cause and any(
                    m.get("topic")=="已接受的护送委托" and m.get("text")==cause
                    and "在凡达林见我" in m.get("source","") for m in witnessed
                ):return row


def _at_departure(origin,anchor=""):
    return origin==anchor if anchor else origin in {"无冬城","冒险启程前"}


def _left_origin(world):
    """Legacy saves may predate the site and wagon ledgers; require a witnessed event at its real endpoint."""
    from adventures.lost_mine import adventure_delivery
    for event in world.get("story",[]):
        here=event.get("location","");line=event.get("cause","")
        if (here not in (SITE,BACK) and not adventure_delivery.shop_location(here)) or not line:continue
        if re.search(r"假如|如果|听说|传闻|打听|问起|可能|尚未|还没|没有|是否|不曾|[？?]",line):continue
        if here in (SITE,BACK) and re.search(r"(?:抵达|到达|来到|行至|到过|走到|驶到|驶至|停在|亲眼见到|看见).{0,15}(?:弯道|马尸|倒下的马|两匹死马)",line):
            refs=sources()
            if refs and event.get("id","").removesuffix(":1")==refs[1]["id"]:return True
        if adventure_delivery.shop_location(here) and re.search(r"刚铎|原委托|受托",line) and re.search(r"已签收|已收货|已交货|(?:签收|收下|交付|接收|验收).{0,24}(?:货车|补给|货物)",line):return True
    return False


def _ready_depot(state,world):
    """Only the actual handover site, or its witnessed adjacent neighbour, with an available wagon."""
    from adventures.lost_mine import adventure_delivery
    if state.get("combat",{}).get("active") or not state.get("party",{}).get("hero") or any(
            c["status"]!="alive" or c.get("travel_separated") for c in state["party"].values()):return False
    anchor=_departure(world)
    if not anchor or not wagon_offered(world) or state.get("road_journey") or state.get("travel",{}).get("hero_last"):
        return False
    here=world["location"];origin=anchor["location"]
    if origin=="无冬城" or not re.search(r"接下|接受|答应|承接|受托|托付|交给|交由|接过",anchor.get("cause","")):
        return False
    if state.get("scene_location") not in (None,"",here):return False
    if record(state) or adventure_delivery.ledger(state):return False
    # A named part of town can also occur inside a distant waypoint label.
    # Require both a neighbouring location and a prior visit in this character's view.
    visible=[m for m in world.get("memories",[]) if m.get("visible") and m.get("epoch",0)==world.get("epoch",0)]
    witnessed=[m for m in visible if m.get("source","").endswith(" · "+here)]
    if here!=origin:
        if (not re.match(re.escape(origin)+r"(?:正?旁边?|隔壁|对面|门口|边上|一侧)",here) or
                re.search(r"里处|英里|城外|城郊|远郊|以[东南西北]|通往|往.+途中",here) or
                not witnessed):return False
    # A disabled or missing vehicle, blocked exit or unfinished confrontation
    # requires a new scene with the DM. The original handover is insufficient.
    trouble=r"(?:货车|牛车|车轮|车轴|车况|拉车的牛|缰绳|车上.{0,3}补给|货物).{0,10}(?:坏|损|断|不见|丢失|失踪|走失|不明|不清楚|不能确定|被.{0,3}(?:偷|扣|劫|封|卸|取走)|少了|无法|不能|尚未)|(?:扣押|偷走|劫走|卸下|弄坏).{0,8}(?:货车|车轮|补给|货物)|(?:城门|货栈.{0,2}门|巷口).{0,6}(?:封锁|被堵|关闭)"
    records=[(r.get("time",0),r.get("cause","")) for r in world.get("story",[])]
    records.extend((m.get("time",0),m.get("text","")) for m in visible)
    broken=set()
    for _,line in sorted(records,key=lambda entry:entry[0]):
        for clause in _wagon_statements(line):
            # A completed repair clears only the named component of the entrusted wagon.
            fixed=re.search(r"(?:受托(?:的)?(?:货车|牛车)|原车)(?:的)?(车轮|车轴)(?:已经|已|终于)?(?:修好|修复|换好)",clause)
            if fixed:broken.discard(fixed[1])
            issue=re.search(trouble,clause)
            if issue:
                damage=re.search(r"(车轮|车轴)(?:已经|又|也|再次|已)?(?:受损|损|坏|断)",issue[0])
                if not damage:return False
                broken.add(damage[1])
    if broken:return False
    if any(re.search(r"拦(?:住|下)你|不许你(?:走|离开)|挡住(?:你|去路)|把你(?:扣下|铐住)|围住了你|堵住了?巷口",m["text"]) for m in witnessed[-3:]):return False
    if any(e.get("status")=="alive" and e.get("location") in (here,origin) and not e.get("allied_mount") for e in state.get("enemies",{}).values()):return False
    if any(c.get("travel_location") not in (None,"",here) or
           rules_effects.effect_names(c)&(rules_conditions.INCAPACITATED|{"受擒","擒抱","束缚","石化"}) for c in state["party"].values()):return False
    return origin,here,witnessed


def _return_to_wagon(text,state,world):
    """Recognise only a witnessed, walkable return and an unqualified road journey."""
    if not (_toward_commission(text) and re.search(r"停|略过|快进|跳过|带过",text) and re.search(r"货车|牛车|驾车|赶车|缰",text)):return False
    if alternate_route(text) or not (ready:=_ready_depot(state,world)):return False
    origin,here,witnessed=ready
    short=origin.removeprefix("无冬城").strip(" ·・/的")
    depot=rf"(?:{re.escape(origin)}|{re.escape(short)})"
    wagon=COMMISSION_WAGON
    names=[re.escape(m["topic"]) for m in witnessed if m.get("kind")=="npc" and m.get("topic") in world.get("people",{})]
    host="(?:"+"|".join(["铺主","店主","掌柜","老板","店家",*names])+")"
    # Consume each clause in order. An additional action, different cart or special
    # itinerary remains the player's normal conversation with the DM.
    patterns=(
        ("farewell",rf"(?:向|跟|和){host}(?:道别|告辞)|告别{host}|告辞|道别"),
        ("return",rf"(?:沿(?:着)?原路|步行|走路)?(?:返回|回到|回|折返(?:到)?|走回|回去){depot}(?:取车|领车|牵车)?"),
        ("resume",r"(?:接下|接受|接着|继续|重拾|接回|重回|回归|重新接起|回到)(?:当初|原先|之前|先前|此前|那个|那份|原|已|经|经我|答应|接受|接下|的|刚铎|给我|原来)*(?:护送(?:委托|任务)?|主线(?:委托)?|委托)"),
        ("board",rf"(?:坐上|登上|爬上){wagon}"),
        ("drive",DRIVE),
        ("drive",rf"(?:亲自)?(?:驾驶|驾着|驾|赶着|赶|护送|押送){wagon}|把{wagon}(?:驾|赶)(?=出城|上路)"),
        ("route",AGREED_ROUTE),
        ("road",r"(?:再|然后)?(?:沿着?|循着?|顺着?|(?:向东|往东|东)?转(?:入|上|进|向)?|拐(?:入|上|进)|走)(?:东边的|向东的)?(?:大公路|大路|三猪小径)(?:一路)?(?:向南|向东|往南|往东|南下|东行|南行|东去)?|(?:驶往|开往|驶向|奔向?|前往|赶往)凡达林"),
        ("skip",r"(?:赶路|路上|途中)?(?:平静无事|平静|无事发生|无事|平安无事|没有事情)(?:的)?(?:路程|旅程|日子|时段|几天|途中)?(?:可以|直接|就)?(?:略过|跳过|快进|带过)|(?:略过|跳过|快进|带过)(?:平静无事|平静|无事)(?:的)?(?:路程|旅程|日子|时段|几天)"),
        ("stop",r"(?:遇到|碰到|到了)(?:下(?:一个|一处)?|第一个)?(?:需要|要|得)(?:我|我们|玩家)(?:做出|作出|作|做|来)?(?:决定|选择|决策)(?:的)?(?:情况|事情|地点|地方|时候|位置|路段|事|处)?(?:时)?(?:再|就|便)?(?:停下来|停下|停车|停步|停)"),
        ("road",r"出城|上路|出发|(?:沿|走)(?:着)?(?:大公路|大路)(?:南下)?|(?:向|往|前往|去|驶向|送往|送去|开往|赶往)凡达林(?:去)?"),
        ("stop",r"(?:一路上|路上|途中|沿途)?(?:等到|直到|走到|行至|遇到|碰到|到了|到)?(?:下一(?:个|处)?|第一(?:个|处)|首次|第一次)(?:需要|要|得)(?:由)?(?:我们|我|玩家)?(?:作出|做出|作|做|来)?(?:选择|决定|决策)(?:的)?(?:情况|事情|地点|地方|位置|时候|场面|点|时)?(?:再|就|便)?(?:停下来|停下|停车|停步|停)(?:等我决定)?"),
        ("pay",r"(?:暂时|暂|先)?(?:不|不用|不要)(?:提前|预先|先|预)?(?:领(?:取)?|收(?:取)?|拿)(?:任何)?(?:报酬|酬金|赏金|工钱)"),
    )
    parts=re.sub(r"[\s，。；、,;！!]","",text)
    seen=[]
    while parts:
        parts=re.sub(r"^(?:(?:现在|这就|此刻|我(?:现在)?(?:决定|要|想)?|然后|接下来|随后|接着再|再|先|并|就))+", "", parts)
        found=next(((kind,m) for kind,pattern in patterns if (m:=re.match(pattern,parts))),None)
        if not found:return False
        kind,m=found;seen.append(kind);parts=parts[m.end():]
    if not {"drive","road"}.issubset(seen) or not {"stop","skip"}.intersection(seen):return False
    if here!=origin and ("return" not in seen or seen.index("return")>seen.index("drive")):return False
    return bool(sources())


def wants_reins(text):
    """Doing the driving personally differs from an escort walking beside the wagon."""
    if _other_cart_or_question(text) or re.search(r"(?:不|别|尚未|打算以后|之后才).{0,5}(?:驾车|赶车|执缰|握缰)|让.{0,10}(?:握缰|执缰|驾车|赶车)|留在原地|徒步|步行|弃车",text):return False
    if re.search(rf"(?:不(?:想|愿意?|打算|要|再|肯)?|别|拒绝|尚未)(?:亲自|亲手)?{REINS}",text):return False
    return bool(re.search(rf"{DRIVE}|驾驶.{{0,12}}{WAGON_NOUN}|(?:驾着|赶着).{{0,12}}{WAGON_NOUN}|"
                          rf"{WAGON_NOUN}(?:驶|赶|驾)(?:向|往|去)|(?:掌|握|攥|抓)(?:着|稳|紧).{{0,15}}缰绳",text))


def preparing_commission(state,world,text):
    if not world or not _toward_commission(text):return False
    if not wants_reins(text) or alternate_route(text) or re.search(
            r"另选|另外一条|换条路|换一路|暂缓|暂时不去|以后再|考虑|四处|闲逛|转一圈|先不出发|不急着|先办|找人|去找|想找|找一位|寻访|拜访|赴约|"
            r"前提是|要是|假设|想象|幻想|设想|假装|原地|参观|过会儿|明天再|顺路|别.{0,3}出发|(?:我|先|暂)(?:还)?不.{0,5}(?:出发|动身|走|开车|驾车|赶车|送货)|"
            r"观察|检查|察看|打量|研究|探路|改道|绕路|树林里|离开大路|采集|觅食|采购|施法|调查|侦察|引开|伪装|交涉",text):return False
    ready=_ready_depot(state,world)
    return bool(ready and ready[0]==ready[1] and sources())


def planned_departure(state,ops,ctx):
    """A grounded travel proposal supplies the vehicle, destination and actual decision to depart."""
    ctx.pop("本段受托货车行程",None)
    if not isinstance(ops,list) or len(ops)!=1 or not isinstance(ops[0],dict):return False
    op=ops[0]
    if (op.get("op")!="travel" or op.get("transport") not in {"货车","四轮货车","牛车"} or op.get("destination")!="凡达林"
            or op.get("mode","walk")!="walk" or op.get("actor","hero")!="hero" or op.get("road") is False or
            ("party" in op and (not isinstance(op["party"],list) or any(not isinstance(k,str) for k in op["party"])
                                 or set(op["party"])!=set(state["party"])))):return False
    # The operations specify both the real vehicle and its commissioned destination.
    # A side trip in the preceding turn, or the classifier's inherited route hint,
    # cannot turn this leg into a different road with a different encounter.
    ctx["本段受托货车行程"]=True
    text=ctx["输入"]
    decision=re.search(r"(?:决定|决策|选择|拿主意|做主|作主|抉择).{0,18}(?:停|喊我|叫我|告诉我|提醒我|再说)|"
                       r"(?:停|略过|跳过|快进|带过).{0,18}(?:决定|选择|无事|平静)",text)
    if not decision:return False
    if re.search(r"小时|分钟|英里|里路|里地|[半零一二两三四五六七八九十百\d]+\s*(?:里|尺|天|日)|一会|强行军|慢速|快速|侦察|潜行|领车探|侦查",text):return False
    return op.get("pace","正常")=="正常" and not any(op.get(k) for k in ("forage","stealth","tracking","difficult","push_on","route_miles","route_quote"))


def has_route_wagon(state,ctx):
    from adventures.lost_mine import adventure_delivery
    origin=ctx.get("origin","");progress=state.get("road_journey",{})
    if adventure_delivery.ledger(state):return adventure_delivery.wagon_here(state,origin)
    if progress:return bool(progress.get("wagon") and progress.get("at")==origin)
    return bool(ctx.get("road_hook") and _at_departure(origin,ctx.get("road_origin")))


def _wagon_statements(line):
    narration=re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"',"",line)
    for sentence in re.findall(r"[^。！？!?；;\n]+[。！？!?；;]?",narration):
        if sentence.endswith(("？","?")) or re.search(r"如果|假如|要是|万一|是否|会不会|据说|听说",sentence):continue
        for clause in re.split(r"[，,]",sentence):
            if not re.search(r"记得|回忆|提起|当初|当年|曾经|打算|准备|尚未|还没|并未|没有|并非|并没|未曾",clause):
                yield clause


def wagon_offered(world):
    if not _departure(world) or _left_origin(world):return False
    events=[(r.get("time",0),r.get("cause","")) for r in world.get("story",[])]
    events.extend((m.get("time",0),m.get("text","")) for m in world.get("memories",[]) if m.get("visible"))
    available=True
    for _,line in sorted(events,key=lambda e:e[0]):
        for clause in _wagon_statements(line):
            if re.search(r"(?:拒绝|撤销|取消|解散|终止).{0,7}(?:受托|委托|差事|护送)|(?:带走|收回|取回).{0,8}(?:货车|牛车)|(?:货车|牛车).{0,8}(?:被抢|失窃|被夺走|被带走)",clause):
                available=False
            elif not available and re.search(r"(?:把|将).{0,10}(?:货车|牛车).{0,8}(?:交还(?:给)?你|交给你|交由你)|(?:货车|牛车).{0,8}(?:已交还给你|重新交由你)",clause):
                available=True
    return available


def record(state):
    return state.get("adventure_sites",{}).get(KEY,{})


def entrusted_wagon(item,text,state,world):
    from adventures.lost_mine import adventure_delivery
    if _other_cart_or_question(text+" "+item):return False
    if (adventure_delivery.shop_location(world.get("location","")) and
            re.fullmatch(r"(?:受托的?|刚铎托付的)?(?:四轮货车|货车|牛车)(?:及其补给品?|及货物|和补给)?|受托的补给品?",item) and
            re.search(r"交货|签收|交接|交付|验货|交给|送交",text)):
        return adventure_delivery.wagon_here(state,world["location"])
    if not re.search(r"货车|牛车",item) or not (wants_reins(text) or re.search(r"护送|押车|驾.{0,5}(?:车|牛)|赶.{0,4}车|拉住缰绳|停.{0,3}车",text)):return False
    if re.search(r"卖|出售|分给|取走|拿走|买下|送给|劫|抢|掉包|打开|分赃",text):return False
    site=record(state)
    if site.get("robbed"):return False
    origin=world.get("location","")
    if adventure_delivery.ledger(state):return adventure_delivery.wagon_here(state,origin)
    if site:return bool(site.get("wagon",True) and origin in {SITE,BACK})
    progress=state.get("road_journey",{})
    if progress:return bool(progress.get("wagon") and progress["at"]==origin)
    return _at_departure(origin,(_departure(world) or {}).get("location")) and wagon_offered(world)


def changed_ambush(entry):
    # Old saves also logged replies about marching order as site changes.
    formation=r"(?:队形|阵型|走在|在前|在后|跟在|殿后|领头|并排|紧随)"
    changed=r"(?:马尸|死马|地精|敌人|灌木|陷阱|攻击|战斗|离开|搬开|移开)"
    return any(not re.search(formation,line) or re.search(changed,line)
               for line in entry.get("changed_scene",[]))


def local_intent(text,state,world):
    if not state.get("party",{}).get("hero") or state.get("combat",{}).get("active"):return None
    if any(c["status"]!="alive" or c.get("travel_separated") for c in state["party"].values()):return None
    if _other_cart_or_question(text):return None
    if len(text)<=200 and _return_to_wagon(text,state,world):return "resume"
    if len(text)>200 or re.search(r"[？?]|假如|假设|如果我|要是|能不能|规则|是不是|吗$|施法|施放|法术|交涉|攻击|射击|伏击他们|摸过去|悄悄|潜行|隐身|下令|同伴先|让.{0,5}同伴|引开|搜刮|拍卖|追踪|绕到|搜寻踪迹|不想|没打算|不打算|不观察|别.{0,2}(?:走近|观察|后撤)|一边|与此同时|顺便",text):return None
    # Compound or unconventional tactics belong to the ordinary DM planner.
    clauses=[s for s in re.split(r"[，。；！？、,;]",text.strip()) if s]
    here=world["location"]
    entry=record(state)
    if (anchor:=_departure(world)) and here==anchor["location"] and here!="无冬城":
        # A specific parked vehicle relies on the fuller checks above, including cargo
        # custody, other creatures, roadblocks, party positions, and any requested detour.
        return None
    if re.search(r"同伴|队友|车夫先|[半一两几数\d]+.{0,1}步|[零一二三四五六七八九十百两半\d]+\s*(?:英里|里路|里地|里|尺|米|码|分钟|小时)|岔路|路口|路标|驿站|城门",text):return None
    if any(c.get("name") and c["name"] in text for k,c in state["party"].items() if k!="hero"):return None
    clear=text.replace("不靠近","").replace("不要靠近","")
    if re.search(r"不|别|避免|拒绝|放弃|假装|佯装|才考虑|该不该|差点|本来想|原本想|原打算",clear):return None
    if not entry and _at_departure(here,(_departure(world) or {}).get("location")):
        from adventures.lost_mine import adventure_delivery
        if adventure_delivery.ledger(state):return None
        if state.get("road_journey") or state.get("travel",{}).get("hero_last"):return None
        skip=re.search(r"(?:略过|跳过|快进|略去|快转|带过).{0,12}(?:平静|无事|路程|旅程|赶路|旅途|途中|日子|几天)|(?:无事|平静|平淡).{0,12}(?:略过|跳过|快进|带过)",text)
        depart=re.search(r"护送|押车|驾驶货车|带上货车|赶着.{0,4}车|赶车",text)
        if not (skip and depart and re.search(r"凡达林|三猪小径|按.{0,5}(?:模组|战役书|委托)",text)):return None
        if re.search(r"先不|暂不|别快进|不要快进|不(?:接|走|出发|动身|押车|护送)|支线|途经.{1,15}(?:拜访|调查)|采集|觅食|寻找|搜索|钓鱼|采购|等.{0,4}人|强行军|小时|慢速|快步|慢步|绕路|休息|一人|只有我|单独",text):return None
        if any(not re.search(r"护送|货车|赶车|押车|赶路|大公路|凡达林|三猪小径|无冬城|略过|略去|跳过|快进|快转|带过|停|出发|动身|上路|委托|行进|没事|平静",s) for s in clauses):return None
        if world.get("route")=="支线" and not re.search(r"重拾|重接|回到|回归|接回|重回|返回主线",text):return None
        refs=sources()
        if not refs:return None
        if not wagon_offered(world) and not (here=="冒险启程前" and re.search(r"战役书|模组",text)):return None
        return "journey"
    if not entry or not sources():return None
    if changed_ambush(entry) and here==SITE and not re.search(r"沿原路退|退回|后撤",text):return None
    if re.search("然后|随后|接下来|先.{1,16}再|接着|之后.{1,12}(?:找|拿|问|看|走|喊)|[？?]",text):return None
    if here==BACK and re.search(r"回到|折返|走回|返回|再去|转回",text) and re.search(r"弯道|死马|那两匹马|路障",text):
        if all(re.search(r"回到|折返|走回|返回|再去|转回|弯道|停车|停步|远处停|不靠近|保持距离",s) for s in clauses):return "return"
    if here!=SITE:return None
    if re.search(r"退回|后撤|退到|退开|原路退|往回走|退后",text) and re.search(r"原路|来路|弯道前|弯道外",text) and all(re.search(r"退|来路|不靠近|保持距离|退到|停车|停下",s) for s in clauses):
        return "withdraw"
    if re.search(r"观察|察看|查看|细看|仔细看|张望|留意|扫视|警戒|盯着|侦察|辨认",text) and re.search(r"路旁|树林|林缘|灌木|林子|道路两侧|路边|两侧",text):
        if not re.search(r"走近|走进|进入|翻找|靠近.{0,5}(?:树林|草丛)|扔|大喊|绕开|爬上|探路|让.{0,4}先|同时|听|退回",text) and all(re.search(r"观察|察看|查看|细看|仔细看|张望|留意|扫视|警戒|盯着|侦察|辨认|远处|保持距离|不靠近|原地|停住|停车|是否有人",s) for s in clauses):
            return "watch"
    if re.search(r"走近|走到|靠近|上前|走上前",text) and re.search(r"死马|马尸|马匹|那两匹马",text):
        if not re.search(r"不|别|拒绝|远处|以前|之前|试图诱|假装|佯装|先.{0,5}(?:看|查)林",text) and all(re.search(r"走近|走到|靠近|上前|死马|马尸|马匹|马鞍|鞍囊|停下",s) for s in clauses):return "approach"
    return None


def interpret_transition(text,state,world,recent,phase):
    party={k:{"name":c["name"],"id":c["id"]} for k,c in state["party"].items() if c.get("status")=="alive" and not c.get("travel_separated")}
    data=hosting.host.ask("将本轮玩家实际选择转成JSON，不编写叙事。phase=ambush时，靠近或翻查路障、马尸、鞍袋，"
        "实际进入灌木检查或攻击、沿该路段继续前进返回intent=contact；保持距离观察、撤退、绕道或其他做法返回other。"
        "phase=origin时只有明确接受并现在执行原货车护送才返回depart，否则other。"
        "phase=formation时，回复队形返回depart，撤销或改做其他事情返回cancel，仅询问或未分配完返回clarify。"
        "depart附positions对象，键为实际角色位hero/companion，值仅driver/front/rear/beside/riding，"
        "只按玩家已决定的安排填写，不猜测。字段reply可问一个缺失选择。",
        {"phase":phase,"input":text,"party":party,"location":world["location"],"recent":recent[-3:],
         "pending":state.get("pending_departure")},stage="护送行动意图",temperature=0,max_tokens=250)
    intent=data.get("intent")
    if phase=="ambush":
        return "approach" if intent=="contact" else None
    pending=state.get("pending_departure")
    if phase=="formation" and (not pending or intent=="cancel"):
        state.pop("pending_departure",None)
        return None
    if intent!="depart" and phase!="formation":return None
    positions=data.get("positions")
    order=dict((pending or {}).get("positions",{}))
    if isinstance(positions,dict):
        order.update({k:v for k,v in positions.items() if k in party and isinstance(v,str) and v in ("driver","front","rear","beside","riding")})
    if len(party)==1:order.setdefault("hero","driver")
    if set(order)==set(party) and list(order.values()).count("driver")==1 and intent=="depart":
        state["pending_departure"]={**(pending or {}),"positions":order,"origin":world["location"]}
        return "formed"
    state["pending_departure"]={"positions":order,"origin":world["location"],"request":(pending or {}).get("request",text),
                                "members":{k:c["id"] for k,c in party.items()}}
    return "await_formation"


def checkpoint(choice,state,world,request=None):
    start=len(state["rolls"])
    draft,outcomes=execute(choice,state,world)
    if request and choice in {"journey","resume"} and state.get("pending_departure"):
        state["pending_departure"]["request"]=request
    hits=list(sources());verified=[]
    if choice in {"resume","journey","formed"}:
        from books.handbook import exact_clause
        for i,quote in ((rules_travel.PACE,"正常 300 尺 3 里 24 里"),(rules_travel.MARCH,"乘坐客车，货车，或其他陆上载具的角色可以自选旅行步调")):
            hit=library.read(i);hits.append(hit);verified.append(exact_clause(hit,quote))
        if draft["location"]==SITE:
            outcomes.append("行程依据：战役书写大公路上数日、三猪小径上约半天；本桌将前段按正常步调两天计，两段共60里。")
    return {"sources":hits,"recall":"","state":state,"plan":{"ops":[],"road_scene":draft,"verified":verified,"citations":[e["id"] for e in verified]},
            "outcomes":outcomes,"rolls":state["rolls"][start:]}


def _place(state,place,*,arrival=False,party=None):
    state["scene_location"]=place
    party=party or [k for k,c in state["party"].items() if not c.get("travel_separated")]
    for k in party:state["party"][k]["travel_location"]=place
    travel=state.get("travel",{})
    if arrival:
        for key in ("last","hero_last"):
            if travel.get(key) and "hero" in travel[key]["party"]:travel[key]["location"]=place
    group=",".join(sorted(state["party"][k]["id"] for k in party))
    if group in travel.get("routes",{}):travel["routes"][group]["location"]=place


def _journey(state,world,refs,resume=False):
    pace=rules_travel
    travel_refs=[library.read(ref) for ref in (pace.PACE,pace.MARCH)]
    old=world["location"]
    origin=_departure(world)["location"] if resume else "无冬城" if old=="冒险启程前" else old
    prefix=""
    nearby=resume and old!=origin
    cutoff=rules_downtime.nutrition_cutoff(state)
    if nearby and cutoff is not None and cutoff<=state["minutes"]+1:
        return "这一天的食水已经到了需要决定的时刻。你准备怎样分配随身食水，再动身返回货栈？",old
    if nearby:
        # One table minute for the short walk between witnessed adjoining places.
        initiative.clock(state,1)
        _place(state,origin)
        prefix=f"你沿来路步行回到{origin}。"
    pending=state.get("pending_departure",{})
    order=pending.get("positions",{})
    if len(state["party"])>1 and (set(order)!=set(state["party"]) or list(order.values()).count("driver")!=1):
        state["pending_departure"]={"origin":origin,"members":{k:c["id"] for k,c in state["party"].items()},
                                    "positions":{},"request":"护送受托货车去凡达林"}
        return prefix+FORMATION_PROMPT,origin
    if cutoff is not None and cutoff<=state["minutes"]+480:
        return prefix+"出发前，队伍记下的饮食结算已到期或将在今天这段路上到期。你准备怎样分配自己的食水？",origin
    progress={"at":origin,"origin":origin,"miles":0,"wagon":True,"departure_minute":state["minutes"],
              "source":refs[0]["id"],"pace_source":pace.PACE,"time_source":pace.MARCH}
    anchor=_departure(world)
    if anchor:progress["handover_source"]=anchor["id"]
    driver=next((k for k,v in order.items() if v=="driver"),"hero")
    progress.update(driver=state["party"][driver]["id"],formation=order or {"hero":"driver"})
    state.pop("pending_departure",None)
    if nearby:progress["return_walk"]={"from":old,"to":origin,"minutes":1}
    state["road_journey"]=progress
    # The source says several days south and half a day east. This table uses two
    # normal days for the first leg. The travel engine clips at the actual waypoint.
    duration={"days":1 if cutoff is not None else 3}
    transactions.apply(state,[{"op":"travel","road":True,"destination":"凡达林","pace":"正常","transport":"货车",**duration}],
                travel_refs,travel_context={"origin":origin,"road_route":"主线","road_hook":True,"request":"驾驶受托的货车前往凡达林"})
    leg=state["travel"]["hero_last"]
    if leg.get("adventure_waypoint")==KEY:
        return prefix+state["party"][driver]["name"]+"驾着货车沿大公路南下，两天后转向东边的三猪小径。又走了半天，你收住缰绳。"+VISTA+"牛车停了下来。",SITE
    reason=leg["stopped"]
    if cutoff is not None and reason in ("", pace.MARCH_LIMIT_NOTICE):
        reason=(reason or "今天的行程告一段落")+"。过夜前，你打算怎样安排随身食物和饮水？"
    elif not reason:
        reason="按队伍目前的速度，还没走到弯道。"
    return prefix+f"从{origin}沿大公路向南，本段实际行进{leg['distance_miles']:g}里。"+reason,leg["location"]


def enter(state,refs,*,wagon=True):
    if record(state):return
    party=state["travel"]["hero_last"]["party"]
    _place(state,SITE,arrival=True,party=party)
    state.setdefault("adventure_sites",{})[KEY]={"source":refs[1]["id"],"roster":list(IDS),"spotted_by":[],
            "visits":1,"active_ambush":True,"calendar_days_before_turnoff":2,"wagon":wagon}
    from adventures.lost_mine import adventure_delivery
    adventure_delivery.register(state,party,SITE,wagon)
    transactions.apply(state,[{"op":"spawn","id":key,"monster":"地精","name":name,"hidden":True} for key,name in zip(IDS,NAMES)])
    for key in IDS:state["enemies"][key]["adventure_site"]=KEY


def remaining(state,route,party,ctx):
    if not ctx or "hero" not in party or record(state) or route.get("lost") or route.get("arrived"):return None
    if route.get("destination")!="凡达林" or ctx.get("road_route")!="主线":return None
    if alternate_route(ctx.get("request","")):return None
    progress=state.get("road_journey")
    if progress:
        if ctx.get("origin")!=progress["at"]:return None
    elif not (ctx.get("road_hook") and _at_departure(ctx.get("origin",""),ctx.get("road_origin")) and
              (ctx.get("commission_leg") or re.search(r"护送|押车|赶车|带.{0,3}货车|驾.{0,3}车|沿.{0,4}大公路",ctx.get("request","")))):return None
    if not sources():return None
    if route.get("total") is not None:
        # The text places this bend half a normal day short of town.
        if route["total"]<ROAD_DISTANCE+12:
            raise ValueError("这段仍是模组的原护送路线：大公路数日、三猪小径约半天到弯道，距镇另有半天。请按已采用的分段里程结算。")
        return max(0,route["total"]-route["miles"]-12)
    return max(0,ROAD_DISTANCE-(progress or {}).get("miles",0))


def travel_context(ctx):
    trail=ctx.get("主线与人物",{})
    hint=ctx.get("玩家选择的路线","沿用")
    route=hint if hint in {"支线","主线"} else trail.get("当前路线","主线")
    evidence=trail.get("最近主线锚点",[])
    committed=any("在凡达林见我" in h.get("title","") and any(h.get("id","").removesuffix(":1")==s.get("id","").removesuffix(":1") for s in evidence)
                 for h in ctx.get("资料摘录",[]))
    known_origin=ctx.get("已见证的原货车出发地")
    if known_origin and ctx.get("受托货车仍可用"):committed=True
    if not committed and evidence and "无冬城" in ctx.get("当前地点","") and "凡达林" in ctx.get("输入",""):
        committed=has_hook(evidence)
    request=ctx.get("输入","")
    if ctx.get("本段受托货车行程"):route="主线"
    if (hint!="支线" and known_origin==ctx.get("当前地点") and committed and wants_reins(request)
            and re.search(r"继续|重拾|重接|接回|接下|返回|回到",request) and re.search(r"刚铎|护送委托|主线",request)
            and re.search(r"凡达林|三猪小径",request)):
        route="主线"
    return {"road_route":route,"road_hook":committed and ctx.get("受托货车仍可用",True),"commission_leg":bool(ctx.get("本段受托货车行程")),
            "road_origin":(known_origin or (_departure({"story":evidence}) or {}).get("location")) if committed else None}


def advance_waypoint(state,leg,remaining_miles,ctx,transport):
    request=ctx.get("request","");origin=ctx.get("origin","")
    carried=record_wagon_leg(state,leg,ctx,transport)
    progress=state.setdefault("road_journey",{"miles":0})
    progress.setdefault("origin",origin)
    progress.setdefault("source",sources()[0]["id"])
    progress.setdefault("departure_minute",state["minutes"]-leg["elapsed"])
    if ctx.get("road_hook") and not progress.get("handover_source"):
        path=library._files()["campaign"];progress["handover_source"]=_hook(path,path.stat().st_mtime_ns)
    progress["wagon"]=bool(carried)
    if progress["wagon"] and (wants_reins(request) or len(leg["party"])==1):
        progress["driver"]=state["party"]["hero"]["id"]
    if not progress["wagon"]:progress.pop("driver",None)
    # When using an independently established route total, the turnoff lies
    # twelve normal miles before the bend, itself twelve miles short of town.
    before=progress["miles"]
    turnoff=before+remaining_miles-12
    progress.update(miles=round(progress["miles"]+leg["distance_miles"],8),at=leg["location"])
    section="大公路" if progress["miles"]<turnoff else "三猪小径"
    progress.update(section=section,turnoff_miles=round(turnoff,8))
    for which in ("last","hero_last"):
        state["travel"][which]["road_section"]=section
        if ctx.get("commission_leg"):state["travel"][which]["commission_leg"]=True
    if leg["distance_miles"]+.000001<remaining_miles:return
    for which in ("last","hero_last"):
        state["travel"][which].update(location=SITE,stopped="在路上遇到阻碍",adventure_waypoint=KEY)
    progress["at"]=SITE
    if carried:carried["location"]=SITE
    enter(state,sources(),wagon=progress["wagon"])


def record_wagon_leg(state,leg,ctx,transport):
    """Keep custody on a player's own route too, without creating a main-route waypoint."""
    from adventures.lost_mine import adventure_delivery
    if record(state) or "hero" not in leg["party"] or not has_route_wagon(state,ctx):return
    origin=ctx.get("origin","")
    shipment=adventure_delivery.ledger(state)
    carrying=transport in {"牛车","四轮货车","货车"} and not _other_cart_or_question(ctx.get("request",""))
    if not shipment:
        shipment=adventure_delivery.register(state,leg["party"],origin,True,at_bend=False)
    if carrying:
        shipment["location"]=leg["location"]
        return shipment
    adventure_delivery.park(state,origin)


def validate_journey(draft,ctx,state):
    if not state:return
    leg=state.get("travel",{}).get("hero_last",{})
    previous=ctx.get("权威角色与战局",{}).get("travel",{}).get("sequence",0)
    moved=leg.get("sequence",0)>previous
    if moved:
        if leg.get("road_section")!="大公路":return
    elif state.get("road_journey") and state["road_journey"].get("at")==ctx.get("当前地点"):
        pass
    elif not (ctx.get("已见证的原货车出发地")==ctx.get("当前地点") and ctx.get("受托货车仍可用") and wants_reins(ctx.get("输入",""))):
        return
    fields=[draft.get("observations",""),draft.get("location",""),(draft.get("storyline") or {}).get("cause","")]
    fields.extend(str(m.get(k,"")) for m in draft.get("memories",[]) if isinstance(m,dict) for k in ("topic","text"))
    for field in fields:
        for clause in re.split(r"[。！？；，,\n]",field):
            if re.search(r"将要|准备|打算|打听|听说|传闻|若是|如果|才能|才会|才(?:转入|拐进|抵达)|还需|还得|还要|还没|尚未|没有|未到|想起|之后要|接下来要|届时|提醒|路牌上|指向|通往",clause):continue
            if leg.get("road_section","大公路")=="大公路" and re.search(r"(?:转入|拐入|拐进|转进|驶入|驶上|进入|拐上|转上|抵达|来到|走上|踏上|行至|正在|已经在|已在|沿着?).{0,9}三猪小径|三猪小径(?:已在眼前|就在眼前|上|的碎石|的弯道)|(?:距离?|离|距)凡达林.{0,10}(?:半天|半日)|(?:到了|就在|已到|行至|眼前|在一处).{0,8}(?:三猪小径入口|岔口分出向东的小径)",clause):
                raise ValueError("本桌本段仍在大公路；转入东向三猪小径、离镇半日等事实须到实际里程后才能写入场景和记事。")
            if not moved and re.search(r"(?:驾车|赶车|货车|牛车|车轮|驾驶).{0,12}(?:离开无冬城|出城|出了南门|驶出|沿大公路南下)",clause):
                raise ValueError("本轮没有实际行车里程，请停在已经核实的地点。")
    return leg["distance_miles"] if moved else 0


def waypoint_scene(state,ctx):
    leg=state.get("travel",{}).get("hero_last",{})
    previous=ctx.get("权威角色与战局",{}).get("travel",{}).get("sequence",0)
    if leg.get("sequence",0)<=previous:return None
    if leg.get("adventure_waypoint")!=KEY:
        if not leg.get("distance_miles") or not leg.get("commission_leg") or not leg.get("road_section"):return None
        location=leg["location"]
        reason=leg.get("stopped") or "你可以在这里决定是否继续赶路。"
        scene=f"你驾着受托的货车沿{leg['road_section']}行驶，本段行进了{leg['distance_miles']:g}里。{reason}"
        return {"observations":scene,"minutes":0,"location":location,"canonical_scene":True,
                "memories":[{"kind":"event","topic":"护送货车的路程","text":scene,"witness":scene,"source":"现场","audience":"hero"}],
                "storyline":{"route":"主线","id":sources()[0]["id"],"cause":scene}}
    scene="你沿着三猪小径转过弯。"+VISTA+"你还有距离可以决定怎么做。"
    return {"observations":scene,"location":SITE,"minutes":0,"canonical_scene":True,
            "memories":[{"kind":"event","topic":"路上的见闻","text":scene,"witness":scene,"source":"现场","audience":"hero"}],
            "storyline":{"route":"主线","id":record(state)["source"],"cause":"在护送途中抵达有路障的弯道。"}}


def _stealth(state,entry):
    if "stealth" not in entry:
        face=checks.dice(20)
        entry["stealth"]=face+6
        checks.record(state,[],"伏击者的一次集体隐匿检定",[face],True,total=face+6,source=entry["source"])
    return entry["stealth"]


def _spot(state,key,entry,passive):
    if state["party"][key]["id"] in entry["spotted_by"]:return True
    target=_stealth(state,entry)
    transactions.apply(state,[{"op":"check","actor":key,"ability":"wis","skill":"察觉","dc":target,"hidden":True,
                        "passive":passive,"reason":"辨认伪装中的活动"}])
    # rules.apply commits a new object graph. Re-acquire the persisted record.
    entry=record(state)
    receipt=next(r for r in reversed(state["rolls"]) if "success" in r)
    if receipt["success"]:entry["spotted_by"].append(state["party"][key]["id"])
    return receipt["success"]


def _foes(state):
    return [key for key in record(state).get("roster",[]) if state["enemies"].get(key,{}).get("status")=="alive" and not state["enemies"][key].get("withheld")]


def _approach(state,out):
    foes=_foes(state)
    if not record(state)["active_ambush"] or not foes:
        return "你走到两匹马旁边。鞍囊已经空了，附近还有一个空皮地图匣。"
    roster=[k for k,c in state["party"].items() if not c.get("travel_separated")]
    surprised=[k for k in roster if not _spot(state,k,record(state),True)]
    for k in foes:state["enemies"][k].pop("concealed",None)
    record(state)["active_ambush"]=False
    flanks=dict(zip(IDS,([5,5,0],[5,-5,0],[25,15,0],[25,-15,0])))
    landmarks=[{"name":name,"coords":point} for name,point in (("死马",[5,0,0]),("路北灌木",[25,15,0]),("路南树丛",[25,-15,0]))]
    if record(state).get("wagon"):landmarks.append({"name":"货车","coords":[0,0,0]})
    out.extend(transactions.apply(state,[{"op":"start_combat","landmarks":landmarks,"actors":[*roster,*foes],"surprised":surprised,
                       "positions":{**{k:[0,0,0] for k in roster},**{k:flanks[k] for k in foes}}}]))
    return "你走向倒下的马匹。两侧灌木突然摇动，有身影冲上路面，后面还有弓手。"


def execute(choice,state,world):
    refs=sources()
    out=[];here=world["location"];start=state["minutes"]
    departing=choice in {"journey","resume","formed","await_formation"}
    if choice=="await_formation":
        scene="货车停在原地。请告诉我谁驾车，以及其他同行者在什么位置。"
    elif departing:
        scene,here=_journey(state,world,refs,resume=choice=="resume")
    elif choice=="watch":
        entry=record(state)
        if not entry["active_ambush"] or not _foes(state):scene="你从原地打量路旁。林缘仍有茂密的遮蔽，眼下没有新的动静。"
        else:
            hero=state["party"]["hero"]["id"]
            if hero not in entry.setdefault("watched_by",[]):
                spotted=_spot(state,"hero",entry,False)
                record(state)["watched_by"].append(hero)
            else:spotted=hero in entry["spotted_by"]
            scene=("你留在原地，终于分辨出灌木里的轮廓：有人埋伏在路边。对方还没有冲出来。" if spotted else
                   "你停在原地看了片刻。箭羽和马尸清晰可见，两边的枝叶遮住了后面的景象。")
    elif choice=="withdraw":
        here=BACK;scene="你沿来路退到弯道外，在刚才走过的路边停下。转弯处的树遮住了刚才那一段道路。";_place(state,here)
    elif choice=="return":
        here=SITE;record(state)["visits"]+=1;_place(state,here)
        scene="你折回原先停车的位置。"+("你再次看到先前经过的弯道。" if record(state).get("changed_scene") else "两匹倒下的马还在同一个弯道，树林紧贴着两边的路肩。")
    else:
        scene=_approach(state,out)
    src=refs[0 if departing and here!=SITE else 1]["id"]
    return {"observations":scene,"location":here,"minutes":round(state["minutes"]-start,2),"canonical_scene":True,
            "memories":[{"kind":"event","topic":"路上的见闻","text":scene,"witness":scene,"source":"现场","audience":"hero"}],
            "storyline":{"route":"主线" if departing else world.get("route","主线"),
                         **({"id":src,"cause":scene} if departing or choice=="approach" else {})}},out


def guard_spawns(state,ops,ctx):
    site=record(state)
    if not site or state.get("scene_location")!=SITE:return
    testimony=[m.get("text","") for m in ctx.get("近期对话",[]) if m.get("role")=="assistant"]
    testimony.extend(m.get("text","") for m in ctx.get("世界档案",[]) if m.get("kind") in {"event","clue"})
    for op in ops:
        if op.get("op")!="spawn" or op.get("monster")!="地精" or op.get("id") in site["roster"]:continue
        arrival=op.get("arrival_witness")
        if (isinstance(arrival,str) and len(arrival)>=6 and re.search(r"地精|增援|援兵|援军",arrival)
                and re.search(r"来|抵达|现身|进入|赶到|出现",arrival) and any(arrival in t for t in testimony)):continue
        raise ValueError("原伏击者已有固定编号和伤亡记录。另来此地的地精请用 arrival_witness 引用确有援兵抵达的既有场景原话。")


def context(state,location):
    if not record(state) or location not in (SITE,BACK):return None
    site=record(state)
    return {"冒险原文":site["source"],"地点":location,"到场次数":site["visits"],
            **({} if _foes(state) else {"现场":"原伏击成员均已清除或撤离，现场无存活地精。"}),
            "原伏击仍在等待":bool(_foes(state)) and site["active_ambush"],"已辨认埋伏者的角色":site["spotted_by"],
            "原有成员":{key:{"状态":state["enemies"][key]["status"],"生命":state["enemies"][key]["hp"]} for key in site["roster"]},
            "后来实际发生的事":site.get("changed_scene",[]),"失物记录":site.get("robbed"),
            "货车随行":site.get("wagon",True) and not bool(site.get("robbed")),
            "护送队伍":"沿用实际同行的队员和车辆。只有旧记录或当场相遇可以确立另有车夫或护卫。",
            "裁定":"保留玩家自选的路线和方法。原有成员沿用编号，旁白仅写本角色可见的迹象。重复访问不会重建敌人、物品或已离场者。"}


def track_scene(state,ctx,plan,draft):
    # A reference cited while still in town cannot move the actual escort forward.
    story=draft.get("storyline") or {}
    if (story.get("id") and not plan.get("road_scene") and not record(state) and not state.get("road_journey")
            and ctx.get("已见证的原货车出发地") and draft.get("location")==ctx["已见证的原货车出发地"]
            and any(h["id"]==story["id"].removesuffix(":1") for h in sources())):
        draft["storyline"]={"route":story.get("route","主线")}
    site=record(state)
    if not site or ctx.get("当前地点") not in (SITE,BACK) or plan.get("road_scene"):return
    combat=state.get("combat",{})
    if set(combat.get("actors",[]))&set(site["roster"]) or any(state["enemies"][k]["status"]!="alive" for k in site["roster"]):
        site["active_ambush"]=False
    if (not plan.get("ops") and re.search(r"阵型|队形|行军顺序|谁走前面|谁在前面",ctx.get("输入",""))
            and draft.get("location") in (None,"",ctx.get("当前地点"))):
        return
    updates=site.setdefault("changed_scene",[])
    line=draft.get("observations","").strip()
    if line and (not updates or updates[-1]!=line):
        updates.append(line[:750])
        del updates[:-6]


def last_raider_turn(state,key):
    site=record(state)
    if key not in site.get("roster",[]) or state.get("scene_location")!=SITE or _foes(state)!=[key]:return None
    actors=state.get("combat",{}).get("actors",[])
    if not any(k in actors and not state["enemies"][k].get("withheld") and state["enemies"][k]["status"]!="alive" for k in site["roster"]):return None
    unit=state["enemies"][key]
    if rules_effects.effect_names(unit)&(rules_conditions.INCAPACITATED|{"受擒","擒抱","束缚","麻痹","石化"}):return None
    return [{"op":"escape","actor":key}]


def opening_tactics(state,key,ctx):
    combat=state["combat"]
    if (key not in record(state).get("roster",[]) or state.get("scene_location")!=SITE
            or changed_ambush(record(state)) or not ctx.get("road_scene")):return None
    targets=[k for k in combat["actors"] if k in state["party"] and state["party"][k]["status"]=="alive"]
    if not targets:return []
    positions=combat["positions"]
    target=min(targets,key=lambda k:geo.distance(positions[k],positions[key]))
    distance=geo.distance(positions[key],positions[target])
    melee=key in IDS[:2]
    approach=[]
    if melee and distance>5:
        if distance>10:return None
        approach=[{"op":"move","actor":key,"toward":target,"feet":5}]
    if not melee and not 5<distance<=80:return None
    return approach+[{"op":"attack","actor":key,"target":target,"weapon":"弯刀" if melee else "短弓",
             **({"nonlethal":True} if melee and len(targets)==1 else {})}]


def defeat(state,out,*,settling=False):
    """Apply the module's robbery when the party is actually down and stable."""
    site=record(state)
    combat=state["combat"]
    if (not site or site.get("robbed") or state.get("scene_location")!=SITE or not combat.get("active")
            or not set(combat["actors"])&set(site["roster"])):return False
    group=[k for k in combat["actors"] if k in state["party"]]
    statuses={state["party"][k]["status"] for k in group}
    down={"stable","dying"} if settling else {"stable"}
    if not statuses & down or statuses-down-{"dead"}:return False
    surviving=_foes(state)
    if not surviving or any(k not in site["roster"] for k in combat["actors"] if k in state["enemies"] and not state["enemies"][k].get("allied_mount")):return False
    from engine.trade import COINS
    loot={};actions=[]
    for k in group:
        c=state["party"][k]
        if c["status"]=="dying":
            from engine.rules_stabilizing import mark_stable
            mark_stable(state,c)
        purse={coin:c["inventory"][coin] for coin in COINS if c["inventory"].get(coin,0)>0}
        loot[c["id"]]=purse
        actions.extend({"op":"item","actor":k,"item":coin,"quantity":-n,"reason":"在路上战败后钱袋被夺走"} for coin,n in purse.items())
    actions.extend({"op":"escape","actor":k} for k in surviving)
    actions.append({"op":"end_combat"})
    out.extend(transactions.apply(state,actions))
    now=state["minutes"]
    wake=min(state["party"][k]["wakes_at"] for k in group if state["party"][k]["status"]=="stable")
    initiative.clock(state,max(0,wake-now))
    from adventures.lost_mine import adventure_delivery
    shipment=adventure_delivery.ledger(state)
    wagon=adventure_delivery.wagon_here(state,SITE) if shipment else site.get("wagon",True)
    if wagon and shipment:shipment.update(custody="stolen",cargo="missing",location="")
    if wagon:
        from engine import entourage
        entourage.release_matching(state,"货车",reason="在路上战败被劫走")
    record(state).update(robbed={"coins":loot,"wagon":"被带离弯道" if wagon else "未随行","at":now},active_ambush=False)
    note="路上再度安静下来。醒来时，"+("货车不见了。" if wagon else "路上已没人影。")+("身上的钱袋也被搜走了。" if any(loot.values()) else "")
    out.append(note)
    return True

def sync_campsite(state,ctx,plan,draft):
    from adventures.lost_mine import adventure_delivery
    progress=state.get("road_journey",{})
    old=ctx["当前地点"]
    place=draft.get("location") or old
    if record(state) or old==SITE or place==old or progress.get("at")!=old:return
    actions={op.get("op") for op in plan.get("ops",())}
    if actions & {"move","travel","escape"}:return
    sublocation=place.startswith(old+" · ")
    if not sublocation and ("rest" not in actions or any(name in place for name in ("无冬城","凡达林",SITE))):return
    from adventures.lost_mine import adventure_trail
    if place==adventure_trail.ENTRANCE or place.startswith(adventure_trail.PATH):return
    shipment=adventure_delivery.ledger(state)
    if not progress.get("wagon") or shipment and shipment["custody"]!="escorting":
        return
    progress["at"]=place
    if shipment:shipment["location"]=place
    _place(state,place,arrival=True)
