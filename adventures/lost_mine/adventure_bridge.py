"""Cragmaw Hideout, the stream below the overpass (areas 4, 5 and the dams in 7)."""
from engine import scene_coordinates as geo
from engine import attacks
from engine import barbarian_instinct
from engine import checks
from engine import damage
from engine import initiative as initiative_module
from engine import operations
from engine import rules_conditions
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_feat_support
from engine import rules_silence
from engine import transactions
from functools import lru_cache
import re

from adventures.lost_mine import adventure_kennel as kennel
from adventures.lost_mine import adventure_lookout as lookout
from adventures.lost_mine import adventure_ledge as ledge
from books import library

KEY="cragmaw-overpass"
HALL=kennel.HALL
FORK="克拉摩窝点 · 溪边岔口"
WEST="克拉摩窝点 · 西岔坡脚"
UNDER="克拉摩窝点 · 天桥下方"
TOP="克拉摩窝点 · 天桥桥面"
POOL="克拉摩窝点 · 双子池"
STAIR="克拉摩窝点 · 瀑声前的石阶"
PLACES={HALL,FORK,WEST,UNDER,TOP,STAIR}|ledge.PLACES
GUARD="cragmaw-overpass-guard"
CREW=tuple("cragmaw-dam-"+n for n in ("a","b","c"))
AMBIENT,SLOPE,LEDGE,POST,BRIDGE,WAVE,POOLS,DAMS=(
    "campaign:L251","campaign:L325","campaign:L341","campaign:L347",
    "campaign:L363","campaign:L369","campaign:L433","campaign:L442")
MOUTH=lookout.MOUTH
REFS=(AMBIENT,SLOPE,LEDGE,POST,BRIDGE,WAVE,POOLS,DAMS,"monster:L11413","phb:p149:layout")


@lru_cache(maxsize=2)
def _sources(stamp):
    rows=[library.read(k) for k in REFS]
    required=("DC 15","隐匿","100磅","标枪","DC 15","DC 15","三只","石坝","地精","标枪")
    return tuple(rows) if all(row and word in row["text"] for row,word in zip(rows,required)) else ()


def sources():
    files=library._files()
    return _sources(tuple(files[k].stat().st_mtime_ns for k in ("campaign","monster","phb")))


def references(here):
    """Only offer nearby room text for free-form scene narration."""
    if here==POOL:return tuple(row for row in sources() if row["id"] in {AMBIENT,POOLS,DAMS})
    if here not in PLACES:return ()
    ids={AMBIENT,SLOPE}
    if here in ledge.PLACES|{FORK}:ids.add(LEDGE)
    if here in {TOP,UNDER}:ids.update({POST,BRIDGE})
    if here==STAIR:ids.add(POOLS)
    return tuple(row for row in sources() if row["id"] in ids)


def site(s):
    return s.get("adventure_sites",{}).get(KEY,{})


def prepare(s,here):
    if here not in PLACES or not s["party"].get("hero"):return
    if site(s):
        if GUARD in s["enemies"] and not site(s).get("legacy") and not site(s).get("javelin_accounted"):
            guard=s["enemies"][GUARD]
            used=any("以标枪攻击" in row.get("text","") and row["text"].startswith(guard["name"]) for row in s["rolls"])
            guard.setdefault("inventory",{}).setdefault("标枪",0 if used else 1)
            site(s)["javelin_accounted"]=True
        return
    if not sources():return
    collisions=any(k in s["enemies"] for k in (GUARD,*CREW)) or any(
        c.get("location") in {UNDER,TOP,POOL} and c.get("species")=="地精" for c in s["enemies"].values())
    if collisions:
        s.setdefault("adventure_sites",{})[KEY]={"legacy":True}
        return
    # The three at the dams never enter melee merely because the guard sent a signal.
    transactions.apply(s,[{"op":"spawn","id":k,"monster":"地精","name":"桥上的身影" if k==GUARD else "深处的守卫","hidden":True} for k in (GUARD,*CREW)])
    for k in (GUARD,*CREW):s["enemies"][k].update(adventure_site=KEY,location=TOP if k==GUARD else POOL,concealed=True)
    guard=s["enemies"][GUARD]
    guard.setdefault("inventory",{})["标枪"]=1
    guard["attacks"].append({"name":"标枪","damage":"1d6-1","attack_bonus":1,"text":"触及5或射程30/120，穿刺，投掷。"})
    s.setdefault("adventure_sites",{})[KEY]={"source":POST,"pools":[True,True],"spotted":{},"attempts":{},"visits":{},"javelin_accounted":True,
                                            "warned":False,"signal_count":0}


def _awake(s,k):
    unit=s["enemies"].get(k,{})
    return unit.get("status")=="alive" and rules_feat_support.awake(unit)


def _sentinel(s):
    return _awake(s,GUARD) and s["enemies"][GUARD].get("location")==TOP


def _light(s,here,party):
    state=_illumination(s,here)
    if state=="魔法黑暗":return False
    if state in {"微光","明亮"}:return True
    return any(e.get("name") in {"点燃的火把","点亮的提灯"} and (e.get("until") is None or e["until"]>s["minutes"])
               for k in party for e in s["party"][k].get("effects",[]))


def _sees(s,here,k):
    if "目盲" in rules_conditions.all_names(s["party"][k]) or _illumination(s,here)=="魔法黑暗":return False
    return bool(s["party"][k].get("darkvision") or _light(s,here,lookout.present(s,here)))


def _illumination(s,here):
    lights=[]
    for light in s.get("light_sources",[]):
        carrier=s.get("light_objects",{}).get(light.get("object_id"),{}).get("holder")
        if carrier in s["party"] and s["party"][carrier].get("travel_location",here)!=here:continue
        lights.append(light)
    return rules_exploration_magic.illumination({**s,"light_sources":lights},0,here)


def _skill(s,k,ability,reason,out,*,skill=None,dc=None,hidden=True,**options):
    op={"actor":k,"ability":ability,"reason":reason,"hidden":hidden,**options}
    if skill:op["skill"]=skill
    if dc is not None:op["dc"]=dc
    checks.resolve_check(s,op,out,opposed=dc is None)
    return s["rolls"][-1]


def _spot(s,k,here,out):
    data=site(s);identity=s["party"][k]["id"]
    if not _sentinel(s) or not _sees(s,here,k):return False
    if identity in data["spotted"]:return True
    if "hide_total" not in data:data["hide_total"]=_skill(s,GUARD,"dex","岗哨藏身",out,skill="隐匿")["total"]
    light=_light(s,here,lookout.present(s,here));key=f"{identity}|{here}|{light}|{data['hide_total']}"
    if key not in data["attempts"]:
        roll=_skill(s,k,"wis","辨认桥上隐匿的身影",out,skill="察觉",dc=data["hide_total"]+1,sense="sight",advantage=0 if light else -1)
        data["attempts"][key]=roll["success"]
        if roll["success"]:data["spotted"][identity]=True
    return identity in data["spotted"]


def _listen(s,k,here,out):
    if "耳聋" in rules_conditions.all_names(s["party"][k]) or not rules_silence.sound_reaches(s,k,k):return "水声也听不见。"
    if here==UNDER:return "头顶横道前方，溪声转弯处还传来更沉的瀑布声。"
    key=f"听|{s['party'][k]['id']}|{here}|{site(s)['signal_count']}"
    attempts=site(s)["attempts"]
    if key not in attempts:attempts[key]=_skill(s,k,"wis","越过流水声细听邻近通道",out,skill="察觉",dc=15,sense="hearing")["success"]
    return "你从流水近处的声响中辨出更高处断续的水声。声源还在弯道外。" if attempts[key] else "你静下来听，流水盖住了更远处的动静。"


def _move(s,here,dest,party):
    lookout._move(s,here,dest,party)
    for k in party:
        seen=site(s)["visits"].setdefault(s["party"][k]["id"],{})
        seen[dest]=seen.get(dest,0)+1


def _avoid_notice(s,here,party,quiet,out):
    if not _sentinel(s):return True
    if _light(s,here,party) or not quiet:return False
    passive=_skill(s,GUARD,"wis","岗哨被动察觉",out,skill="察觉",dc=10,passive=True)["total"]
    return all([_skill(s,k,"dex","无光潜行接近天桥",out,skill="隐匿",dc=passive+1)["success"] for k in party])


def _alarm(s,key,out):
    e=site(s)
    if e.get("pending") or not any(e["pools"]) or not _awake(s,GUARD):return
    receivers=[k for k in CREW if _awake(s,k) and s["enemies"][k].get("location")==POOL
               and "耳聋" not in rules_effects.effect_names(s["enemies"][k]) and rules_silence.sound_reaches(s,GUARD,k)]
    if not receivers:return
    if key=="second" and (e["pools"][0] or not _sentinel(s) or "目盲" in rules_effects.effect_names(s["enemies"][GUARD]) or not any(
            c.get("travel_location") in {UNDER,FORK} and c["id"] in e.get("intruders",[]) and c["status"]=="alive"
            and "隐形" not in rules_effects.effect_names(c) and _illumination(s,c["travel_location"])!="魔法黑暗" for c in s["party"].values())):return
    e["warned"]=True;e["signal_count"]+=1
    # The same kind of goblins use the sentry's initiative slot for the remote crew.
    e["pending"]={"round":s["combat"]["round"],"at":s["minutes"],"phase":"ordered"}
    for k in receivers:s["enemies"][k]["bridge_alarm"]=True


def _flood(s,out):
    e=site(s);e.pop("pending",None)
    if not any(_awake(s,k) and s["enemies"][k].get("location")==POOL and s["enemies"][k].get("bridge_alarm") for k in CREW):return
    e["pools"][e["pools"].index(True)]=False
    places={k:c.get("travel_location",s.get("scene_location")) for k,c in s["party"].items()}
    places.update({k:c["location"] for k,c in s["enemies"].items() if c.get("location") in {FORK,HALL,UNDER,STAIR}})
    if places.get("hero") in PLACES:
        e["wave_receipt"]="急水从上游扑来，沿主通道直奔洞口。"
        out.append(e["wave_receipt"])
    swept=[];refuges={}
    for k,loc in places.items():
        if loc not in {FORK,UNDER,HALL,STAIR} or checks.actor(s,k)["status"] in {"dead","escaped"}:continue
        receipts=out if places.get("hero")==loc else []
        visible=k in s["party"] and _sees(s,loc,k)
        if loc in {FORK,HALL} and _skill(s,k,"dex","就近躲入侧道或石阶",receipts,dc=10,save=True,hidden=receipts is not out,**barbarian_instinct.witnessed(visible))["success"]:
            refuges[k]=WEST if loc==FORK else kennel.STEPS
            continue
        if _skill(s,k,"str","在洪流中抓紧固定物",receipts,dc=15,save=True,hidden=receipts is not out)["success"]:continue
        damage.harm(s,k,attacks.damage_roll(s,"1d6",receipts,"水流撞击"),receipts,damage_type="钝击")
        rules_conditions.apply_condition(s,k,"倒地",{},receipts);swept.append(k)
    destinations={**refuges,**dict.fromkeys(swept,MOUTH)}
    for k,dest in destinations.items():
        if k in s["party"]:s["party"][k]["travel_location"]=dest
        else:s["enemies"][k]["location"]=dest
    if "hero" in destinations:
        dest=destinations["hero"]
        _move(s,places["hero"],dest,[k for k,c in s["party"].items() if c.get("travel_location")==dest])
        e["wave_receipt"]+=("你被冲到洞口，倒在溪水里。" if "hero" in swept else "你闪进了"+dest.split(" · ")[-1]+"。")
    for k,c in s["party"].items():
        if k!="hero" and (k in destinations or "hero" in destinations):c["travel_separated"]=c.get("travel_location")!=s["scene_location"]
    visible=[k for k in swept if places[k]==places.get("hero")]
    if visible:out.append("、".join(checks.actor(s,k)["name"] for k in visible)+"被冲到洞口，倒在溪水里。")
    battle=s["combat"]
    if (battle.get("active") and battle.get("cragmaw_bridge") and not any(
            s["party"][k].get("travel_location") in {FORK,UNDER,TOP,STAIR} for k in battle["actors"] if k in s["party"])):
        operations.process(s,{"op":"end_combat"},out,())


def tick(s,out,initiative=None):
    e=site(s);pending=e.get("pending")
    if not pending:return
    c=s["combat"]
    if c.get("active"):
        if not c.get("cragmaw_bridge") or initiative!=GUARD:return
        elapsed=c["round"]-pending["round"]
    else:
        # Once initiative ends, the clock still runs for the warned crew.
        elapsed=int(round((s["minutes"]-pending["at"])*10,5))
    if elapsed>=1:pending["phase"]="pulling"
    if elapsed>=2:_flood(s,out)


def tactics(s,key):
    if key!=GUARD or not s["combat"].get("cragmaw_bridge"):return None
    e=site(s)
    if not _awake(s,GUARD):return []
    notify=[{"op":"bridge_notice","actor":GUARD}] if _sentinel(s) and (
        not e["warned"] or e["pools"]==[False,True] and not e.get("pending")) else []
    if e.get("alert_route")=="east" and notify:return notify
    if not _sentinel(s):return []
    t=next((k for k in s["combat"]["actors"] if k in s["party"] and s["party"][k]["status"]=="alive"
            and s["party"][k].get("travel_location")==UNDER),None)
    javelin=s["enemies"][GUARD].get("inventory",{}).get("标枪",0)
    return notify+([{"op":"attack","actor":GUARD,"target":t,"weapon":"标枪","thrown":True}] if t and javelin else [])


def signal(s,op,out):
    c=s["combat"];e=site(s)
    checks.require(c.get("active") and c.get("cragmaw_bridge") and op.get("actor")==GUARD and
              c["order"][c["index"]]==GUARD and _sentinel(s),"只有仍在岗的哨兵能在自己的回合传讯。")
    route=e.get("alert_route")
    if route=="east" and not e["warned"]:
        checks.require(rules_effects.speed(s["enemies"][GUARD])>0 and not rules_conditions.all_names(s["enemies"][GUARD])&{"擒抱","束缚"},"哨兵目前无法沿高道东行。")
        initiative_module.spend(s,GUARD,"action");s["enemies"][GUARD]["location"]=POOL
    elif e["pools"][0] and e["warned"]:return
    _alarm(s,"first" if e["pools"][0] else "second",out)


def _noticed(s,party,under,out):
    e=site(s);e["alert_route"]="bridge" if under else "east"
    e["intruders"]=list(dict.fromkeys([*e.get("intruders",[]),*(s["party"][k]["id"] for k in party)]))
    if not under:
        hide=_skill(s,GUARD,"dex","悄悄向东传讯",out,skill="隐匿")["total"]
        for k in party:
            if _sees(s,s["scene_location"],k):
                seen=_skill(s,k,"wis","留意高道上的移动",out,skill="察觉",dc=hide,passive=True,sense="sight")
                if seen["success"]:e["spotted"][s["party"][k]["id"]]=True
    known=bool(e["spotted"].get(s["party"]["hero"]["id"]))
    if not known:s["enemies"][GUARD]["name"]="未辨明的动静"
    rolls=[]
    atop=s["scene_location"]==TOP
    initiative_module.start_combat(s,{"actors":[*party,GUARD],"positions":{**{k:[0,0,20 if atop else 0] for k in party},GUARD:[5 if atop else 0,0,20]},"landmarks":[{"name":"石桥高台","coords":[0,0,20]}]},rolls)
    s["combat"]["cragmaw_bridge"]=True
    out.extend(v for v in rolls if not ("预备" in v or "未辨明的动静" in v))
    return ("桥面上有个身影向东一闪。" if known and not under else "上面有个身影注意到了你。" if known else
            "水声盖住了高处的动静。眼前仍是溪道和遮住视线的岩壁。")
MOVE=r"(?:走到|走向|走进|改走|回到|返回|退到|退回|撤回|折返|折回|赶到|沿着?|前往|靠近|潜行|绕到|绕过|登上|爬上|攀上|上到|再去|前进|过去|涉过)"
STILL=r"不(?:靠近|前进|动身|上桥|过桥|涉水)|留在|站在原处|原地|只观察|只听"
COMPLEX=r"如果|假如|要是|等到|待到|先.{0,18}(?:再|然后)|然后|接着|随后|同时|顺便|以便|假装|假扮|用.{0,16}(?:试|测|引|敲|探)|施放|施展|施法|变形|幻象|隐形|说服|谈判|购买|偷袭|攻击|俘虏|牵绳|系绳|借助|听说|据说|请问|该不该|[？?]|(?:派|让|叫)同伴"


def local_intent(text,s,w):
    here=w["location"];e=site(s)
    if action:=ledge.intent(text,s,w):return action
    if here not in PLACES or not e or e.get("legacy") or len(text)>95 or COMPLEX_RE.search(text):return
    if "hero" not in lookout.present(s,here) or not rules_feat_support.awake(s["party"]["hero"]):return
    moving=bool(re.search(MOVE,text)) and not re.search(STILL,text)
    solo=bool(re.search("我独自|我单独|我自己|独自|一个人|同伴留",text))
    quiet=bool(re.search("潜行|悄悄|放轻脚步|蹑手蹑脚|蹑手蹑足|偷偷|无声",text)
               and not re.search(r"(?:不再|不打算|放弃|不用|没有|不)(?:潜行|放轻脚步|隐藏|躲藏)",text))
    mode=None
    if moving and re.search("回|折返|退|撤",text):
        if here in {FORK,WEST} and re.search("下段|斜坡脚下|犬舍旁|主通道下段",text):mode="back_hall"
        elif here in {WEST,UNDER} and re.search("岔口|岔路口|岔道口",text):mode="back_fork"
        elif here==STAIR and re.search("桥下|天桥下方|溪道下方",text):mode="back_under"
        elif here==TOP and re.search("桥下|下方|岩壁",text):mode="down"
    if not mode and moving:
        if here==HALL and re.search("上坡|上行|向上|往上|逆流|岔口|岔路口|陡坡|陡峭的通道",text):mode="fork"
        elif here==FORK:
            choice=re.sub(r"(?:绕开|避开|避过|不再走|不再去|不走|不去|不靠近|不从)(?:已经塌掉的|塌了的|坍塌的|那条|那座|那段|这条)?(?:西侧岔道|西边岔道|西岔(?:道|路)?|木桥下|天桥下|桥下|木桥|天桥)","",text)
            west=bool(re.search("西侧|西边|西岔|向西|往西",choice));bridge=bool(re.search("桥下|木桥|绳桥|天桥|桥底|桥洞",choice))
            if west!=bridge:mode="west" if west else "approach"
        elif here==UNDER and re.search("向东|东边|往东|石级|上游.{0,6}石阶|瀑声|瀑布声",text):mode="east"
        elif here==UNDER and re.search("岩壁|桥面|上桥|高道",text) and re.search("爬|攀|登",text):mode="climb"
    if not mode and here==STAIR and re.search("观察|望向|看看|打量|看清",text) and re.search("洞室|水|洞窟",text):mode="pools"
    if not mode and here not in ledge.PLACES|{HALL} and re.search("侧耳|细听|听一听|仔细听|静听|倾听|听听",text):mode="hear"
    if not mode and here in {FORK,UNDER,TOP} and re.search("远望|远看|仰望|抬头|望向|观察|看清|看看|查看|察看|辨认|打量",text) and re.search("桥|高处|上方|北边|天花板",text):mode="watch"
    if s["combat"].get("active") and (not s["combat"].get("cragmaw_bridge") or mode not in {"back_fork","back_hall","climb","down"}):return
    return {"mode":mode,"solo":solo,"quiet":quiet} if mode else None


COMPLEX_RE=re.compile(COMPLEX)


def _withdraw(s,here,dest,party,out):
    c=s["combat"]
    if c.get("active"):
        if c["order"][c["index"]]!="hero":return here,"还没有轮到你行动。"
        party=["hero"]
        # These landmarks mark one 20-foot segment of play at this table.
        pos=c["positions"]["hero"]
        try:out.extend(transactions.apply(s,[{"op":"move","actor":"hero","feet":-20}]))
        except ValueError as exc:return here,str(exc)
        if geo.to_xyz(s["combat"]["positions"]["hero"])[0]>geo.to_xyz(pos)[0]-20:return here,"你还没走回上一个转折。"
    _move(s,here,dest,party)
    if c.get("active") and dest==HALL and not any(
            s["party"][k].get("travel_location") in {UNDER,TOP,FORK} for k in c["actors"] if k in s["party"]):
        out.extend(transactions.apply(s,[{"op":"end_combat"}]))
    return dest,"你沿来路退到"+dest.split(" · ")[-1]+"。"


def execute(op,s,w):
    if op["mode"]=="ledge":return ledge.execute(op,s,w)
    here=w["location"];mode=op["mode"];out=[];start=s["minutes"];e=site(s)
    was_fighting=s["combat"].get("active")
    party=["hero"] if op["solo"] else kennel._party(s,here);group=party;ref=SLOPE
    if mode=="fork":
        _move(s,here,FORK,party);here=FORK
        scene="溪水贴着陡坡向洞口流。"+("溪对面有一条西岔道，主道继续往高处去。" if _sees(s,here,"hero") else "黑暗遮住远处，你只能摸到脚边倾斜的岩面。")
    elif mode=="west":
        if not _sees(s,here,"hero") and WEST not in e["visits"].get(s["party"]["hero"]["id"],{}):
            scene="黑暗中还没有辨清溪对面支路的入口。"
        else:
            _move(s,here,WEST,party);here=WEST;ref=LEDGE
            scene="你涉过冰凉的浅溪，停在西岔坡脚。脚下是难行的碎石。"
            if _sees(s,here,"hero"):
                scene+=("上方陡坡之间留着岩架塌落后的缺口。" if e.get("western_ledge",{}).get("collapsed") else "上方陡坡间露出一截岩架。")
    elif mode.startswith("back_"):
        here,scene=_withdraw(s,here,{"back_fork":FORK,"back_under":UNDER,"back_hall":HALL}[mode],party,out)
    elif mode=="hear":scene=_listen(s,"hero",here,out);group=["hero"];ref=AMBIENT
    elif mode=="watch":
        group=["hero"]
        if not _sees(s,here,"hero"):scene="你抬头望去，黑暗里辨不出木桥或桥上的事物。"
        else:
            scene="溪流上方约二十尺有一道摇晃的木绳桥，连着两侧高道。"
            if _spot(s,"hero",here,out):scene+="桥沿后有一个矮小的身影伏着。"
    elif mode=="approach":
        visible=_sees(s,here,"hero")
        if _avoid_notice(s,here,party,op["quiet"],out):
            _move(s,here,UNDER,party);here=UNDER;ref=POST
            scene=("你走到横道下方，头顶的桥面离溪水约二十尺。" if visible else "你贴着溪道走到高处通道下方，头顶仍一片漆黑。")+"前面是向东转去的石级和瀑声。"
        else:
            scene=_noticed(s,party,False,out)+"你停在岔口与高处横道之间。"
    elif mode in {"east","pools"}:
        ref=POOLS
        if mode=="east" and not _avoid_notice(s,here,party,op["quiet"],out):
            scene=_noticed(s,party,True,out)+"你还在桥下的溪边。"
        else:
            if mode=="east":_move(s,here,STAIR,party);here=STAIR
            count=sum(e["pools"])
            scene="你在转向东边的石阶顶端停住，面前洞室的瀑布声震耳。"
            if _sees(s,here,"hero"):
                scene+="一股细瀑从东壁高处倾下，两道低石坝拦在下方。"+(
                    "两边的池里都积着水。" if count==2 else "一边水池几乎排空，另一边仍蓄着水。" if count else "两个池里都只剩很浅的积水。")
            group=["hero"] if mode=="pools" else party
    elif mode in {"climb","down"}:
        group=["hero"];ref=BRIDGE
        if s["combat"].get("active"):
            if s["combat"]["order"][s["combat"]["index"]]!="hero":return _draft(w,here,"还没有轮到你行动。",group,s,ref,start),out
            # Climbing costs two feet of movement per foot unless a climb speed applies.
            if s["combat"]["budgets"]["hero"].get("feet",0)<40:return _draft(w,here,"整段湿壁要花四十尺移动。可以先疾走取得足够移动，或另选办法。",group,s,ref,start),out
        ok=_skill(s,"hero","str","攀过二十尺湿滑岩壁",out,skill="运动",dc=15,hidden=False)["success"]
        if ok:
            if s["combat"].get("active"):s["combat"]["budgets"]["hero"]["feet"]-=40
            dest=TOP if mode=="climb" else UNDER;_move(s,here,dest,group);here=dest
            scene="你抓住湿滑岩壁，爬到"+("桥面。" if here==TOP else "下方溪边。")
            if _sentinel(s) and not s["combat"].get("active"):scene+=_noticed(s,group,True,out)
        else:scene="湿石上没有抓牢，未能攀过这段岩壁。"
    else:raise ValueError("未知的溪道行动。")
    if here!=w["location"] and not was_fighting and not s["combat"].get("active"):
        initiative_module.clock(s,.2 if WEST in {here,w["location"]} else .1);tick(s,out)
    if mode in {"fork","west","approach","east","pools"} and _sees(s,here,"hero"):
        group=[k for k in group if _sees(s,here,k)]
    return _draft(w,s.get("scene_location",here),scene,group,s,ref,start),out


def _draft(w,here,scene,party,s,ref,start):
    return {"observations":scene,"location":here,"minutes":max(0,s["minutes"]-start),"canonical_scene":True,
            "trail_witnesses":{k:s["party"][k]["id"] for k in party},
            "memories":[{"kind":"event","topic":"溪道勘探","text":scene,"witness":scene,"source":"现场","audience":"hero"}],
            "storyline":{"route":w.get("route","主线"),"id":ref,"cause":scene}}


def context(s,here):
    if here==POOL and site(s) and not site(s).get("legacy"):
        return {"当前洞室":POOL,"仍蓄水的池数":sum(site(s)["pools"]),"已到场守池者":[k for k in CREW if _awake(s,k) and s["enemies"][k].get("location")==POOL],
                "裁定":"沿用实际守卫、守池者的警戒和水位。由玩家决定交谈、撤退、交战或继续。"}
    if here not in PLACES or not site(s) or site(s).get("legacy"):return {}
    e=site(s);hero=s["party"]["hero"]
    return {"所在":here,**ledge.context(s,here),"本人能看见":_sees(s,here,"hero"),"本人亲眼见过桥哨":bool(e["spotted"].get(hero["id"])),
            "已走过":list(e["visits"].get(hero["id"],{})),
            **({"所见水池仍蓄水数":sum(e["pools"])} if here==STAIR and _sees(s,here,"hero") else {}),
            "现场约束":"按眼前地点和已见的事实主持自由做法。四区可望见桥的外形，辨人须对抗岗哨实际隐匿；水声盖住邻室，听音不是看见布局。角色可以记起亲眼见过的事，不能由此知道幕后命令或下一轮的事件。西岔负重未知时先核对。原地勘察、引诱、放弃都可选；接近桥哨时检查实际灯光和每人隐匿。城镇的发言不能作为此刻洞内的见闻。"}


HIDDEN_ORDERS=re.compile(r"水坝|石坝|水池|双子池|放.{0,4}水|开闸|洪水|第二.{0,6}水|发出信号|通知|传令|报警|警报|下令|已警觉|已获警告|拆.{0,5}支撑|守坝")


def public_risk(ctx,s,risk):
    if not risk or ctx.get("当前地点") not in PLACES or not site(s):return risk
    # Risk text is separately prefixed when the final public message is saved.
    # It cannot identify a remote signal or predict the crew's next turn.
    return "。".join(x for part in re.split(r"[。；;！？\n]",risk)
                    if (x:=part.strip(" ，,")) and not HIDDEN_ORDERS.search(x))


def turn_scene(ctx,s,plan,public):
    here=ctx.get("当前地点");ops=plan.get("ops",[])
    if (here not in PLACES or not s["combat"].get("cragmaw_bridge") or not ops
            or any(o.get("op")!="turn" for o in ops) or not re.search(r"结束.{0,8}回合|让过.{0,5}回合",ctx.get("输入",""))):return
    strikes=[line for line in public if "以标枪攻击" in line]
    phrases=[]
    if notice:=site(s).get("wave_receipt"):phrases.append(notice)
    for line in strikes:
        if s["party"]["hero"]["name"] in line:
            phrases.append("上方投下的标枪击中了你。" if "成功" in line else "一支标枪从桥上掷下，没能击中你。")
    if s["party"]["hero"]["status"]!="alive":phrases.append("你已经无法保持清醒。")
    elif (s["scene_location"] in {FORK,UNDER,TOP} and _sentinel(s) and _sees(s,s["scene_location"],"hero")
          and site(s)["spotted"].get(s["party"]["hero"]["id"])):
        phrases.append("先前看见的矮小身影仍在高处桥沿。")
    if not phrases:phrases.append("你留意着眼前的溪道，暂时没有看清新的变化。")
    text="".join(phrases)
    return {"observations":text,"location":s["scene_location"],"minutes":0,"canonical_scene":True,
            "memories":[{"kind":"event","topic":"溪道交锋","text":text,"witness":text,"source":"现场","audience":"hero"}]}


def validate(ctx,draft,s,ops=(),rolls=()):
    draft.pop("bridge_entry_party",None)
    here=ctx.get("当前地点")
    if here not in PLACES or not site(s) or site(s).get("legacy") or draft.get("canonical_scene"):return
    ledge.validate(s,here,draft)
    scene=draft.get("observations","");text=ctx.get("输入","");dest=draft.get("location",here)
    if here==STAIR and dest in {"双子池","双子池洞室","双子池洞窟",POOL}:
        dest=draft["location"]=POOL
        willing=re.search(r"进入|走进|步入|踏进|潜入|进去|走到池边|过去.{0,6}(?:交谈|看看)",text) and not re.search(r"先不|暂不|不进|如果|假如|留在|站在原地",text)
        party=["hero"] if re.search(r"独自|单独|一个人|我自己",text) else kennel._party(s,here)
        guards=[k for k in CREW if _awake(s,k) and s["enemies"][k].get("location")==POOL]
        battle=s["combat"]
        resolved=battle.get("active") and set(guards+party).issubset(battle["actors"])
        quiet={row.get("check_actor") for row in rolls if row.get("success") and row.get("faces") and
               re.search("隐匿|潜行",row.get("check_reason","")) and (row.get("dc") or 0)>=9}
        allowed=all(any(v.get("accepted") and v.get("actor")==s["party"][k]["id"] and
                        re.search("进入|通行|进去|放行",v.get("request",""))
                        for v in s.get("social_contacts",{}).get(g,{}).get("requests",[])) for g in guards for k in party)
        if willing and (not guards or resolved or set(party)<=quiet or allowed):
            draft["bridge_entry_party"]=party
        elif s["party"]["hero"].get("travel_location")!=POOL:
            raise ValueError("门前仍有实际在岗的守卫。按玩家办法处理其反应、已获得的许可、潜行检定或先攻；也可停在石阶先交谈。")
    if _sentinel(s) and re.search(r"(?:身影|地精|哨兵|守卫).{0,15}(?:离开了桥|不在桥面|跑进东面|沿东边隧道离开)|(?:身影|地精).{0,10}已(?:经)?不在桥",scene):
        raise ValueError("守桥者仍在桥上。被桥沿挡住视线时，只能写暂时看不清。")
    if re.search(STILL,text) and dest!=here:raise ValueError("玩家选择留在原地，只描述从这里得到的结果。")
    if here!=STAIR:
        visited=site(s)["visits"].get(s["party"]["hero"]["id"],{})
        for line in re.split(r"[。！？\n]",scene):
            if STAIR in visited and re.search(r"之前|先前|此前|刚才见过|想起|记得|刚见过",line) and not re.search("发信|传令|通知|放水|下令",line):continue
            if re.search(r"水池|池中的地精|池边.{0,8}地精|石坝|水坝|拔掉支撑|双子池|三(?:名|只|个)地精|(?:发信|下令|通知|传令).{0,15}(?:水|守卫)|放第二.{0,5}水",line):
                raise ValueError("弯道和岩层遮住了上游洞室，从此处只写亲历的水声、动静和痕迹。")
    if not site(s)["spotted"].get(s["party"]["hero"]["id"]) and re.search(r"(?:看见|发现|辨出|看到|认出|伏着|蹲着|躲着).{0,8}(?:地精|哨兵|守卫)",scene):
        raise ValueError("桥哨仍然隐匿，不能仅靠叙述发现它。")
    if dest in {TOP,UNDER,POOL,STAIR} and dest!=here and not draft.get("bridge_entry_party") and s["party"]["hero"].get("travel_location")!=dest:
        raise ValueError("按玩家实际选择先处理接近、攀爬或越过转弯，不能直接写到新地点。")
    if any(place in dest for place in ("无冬城","凡达林镇","石丘旅馆")) and not re.search("回城|返回凡达林|出洞.{0,12}(?:回到|前往)",text):
        raise ValueError("角色仍在克拉摩洞穴，本轮未动身进城。")


def guard_plan(s,ops,ctx):
    here=ctx.get("当前地点")
    if here not in PLACES|{POOL} or not site(s) or site(s).get("legacy"):return
    ledge.guard(ops,here)
    for op in ops:
        if op.get("op")=="spawn" and op.get("monster") in {"地精","Goblin"}:raise ValueError("岗哨与上游守卫已有实际编号，不能重生一组。")
        if op.get("target") in CREW and here not in {POOL,STAIR} and op.get("op")!="end_conversation":raise ValueError("上游守卫处于岩壁与转弯后，不能在下方直接对它行动。")
        if op.get("op")=="start_combat" and set(op.get("actors",()))&set(CREW) and here not in {POOL,STAIR}:
            raise ValueError("弯道外守池者不能隔着岩壁加入近处的先攻。")
        if op.get("target")==GUARD and not site(s)["spotted"].get(s["party"]["hero"]["id"]) and not s["combat"].get("cragmaw_bridge"):
            raise ValueError("尚未定位桥上的目标，应先按视线找出其位置。")

def reconcile(s,draft,out):
    e=site(s)
    if not e or e.get("legacy"):return
    ledge.reconcile(s,draft,out)
    entry_party=draft.pop("bridge_entry_party",None)
    if entry_party and s.get("scene_location")==STAIR and draft.get("location")==POOL:
        _move(s,STAIR,POOL,entry_party)
    if e.get("pending") and not s["combat"].get("active"):
        tick(s,out)
        if e.get("pending") and draft.get("minutes",0)>0:
            remaining=round(max(0,e["pending"]["at"]+.2-s["minutes"]),2)
            if remaining and draft["minutes"]>=remaining:
                initiative_module.clock(s,remaining);tick(s,out);draft["minutes"]=remaining
    if notice:=e.pop("wave_receipt",None):
        if not re.search(r"(?:急流|水浪|洪流|洪水|急水).{0,18}(?:冲|扑|奔|涌|灌)|你被冲到洞口",draft["observations"]):
            draft["observations"]+="\n"+notice
        draft["location"]=s["scene_location"]
        draft.setdefault("memories",[]).append({"kind":"event","topic":"溪道急水","witness":notice,"text":notice,"source":"现场","audience":"hero"})
