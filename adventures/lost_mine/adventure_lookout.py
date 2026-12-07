"""Areas 1–2 of Cragmaw Hideout. Encounters and knowledge follow the same two guards."""
from engine import scene_coordinates as geo
from engine import attacks
from engine import checks as checks_module
from engine import rules_conditions
from engine import rules_effects
from engine import rules_forms
from engine import transactions
import re
from functools import lru_cache

from adventures.lost_mine import adventure_road as road
from adventures.lost_mine import adventure_trail as trail
from books import library

MOUTH=trail.ENTRANCE
BANK="克拉摩窝点 · 溪流东岸"
INSIDE="克拉摩窝点 · 洞门内侧"
PLACES={MOUTH,BANK,INSIDE}
KEY="cragmaw-entrance-lookout"
IDS=("cragmaw-lookout-a","cragmaw-lookout-b")
NAMES=("持弓的地精甲","持弓的地精乙")
ENTRANCE="campaign:L276"
NOISE="campaign:L285"
POST="campaign:L289"
BRIARS="campaign:L300"
GOBLIN="monster:L11413"

@lru_cache(maxsize=2)
def _source_rows(stamp):
    rows=tuple(library.read(i) for i in (ENTRANCE,NOISE,POST,BRIARS,GOBLIN))
    return rows if all(rows) and all(k in h["text"] for h,k in zip(rows,("干燥路径","四分之三掩护","两名","半身掩护","被动察觉 9"))) else ()

def sources():
    paths=library._files()
    return _source_rows(tuple(paths[k].stat().st_mtime_ns for k in ("campaign","monster")))

def entry(s):
    return s.get("adventure_sites",{}).get(KEY,{})

def present(s,place):
    return [k for k,c in s["party"].items() if c["status"]=="alive" and
            (c.get("travel_location")==place or not c.get("travel_separated") and not c.get("travel_location"))]

def prepare(s,place):
    if place not in PLACES or entry(s) or not sources():return
    # Existing databases may already contain a scene resolved by the free-form DM.
    old=[k for k,c in s["enemies"].items() if c.get("location") in PLACES and c.get("species")=="地精" and not c.get("allied_mount")]
    if old:
        s.setdefault("adventure_sites",{})[KEY]={"roster":old,"witnesses":[],"legacy":True,"source":POST}
        return
    if any(k in s["enemies"] for k in IDS):return
    transactions.apply(s,[{"op":"spawn","id":k,"monster":"地精","name":n,"hidden":True} for k,n in zip(IDS,NAMES)])
    s.setdefault("adventure_sites",{})[KEY]={"roster":list(IDS),"witnesses":[],"source":POST}
    for k in IDS:s["enemies"][k].update(adventure_site=KEY,location=BANK)

def _live(s):
    return [k for k in entry(s).get("roster",[]) if s["enemies"].get(k,{}).get("status")=="alive" and
            s["enemies"][k].get("location") in PLACES]

def _on_duty(s,party):
    identities={s["party"][k]["id"] for k in party}
    armed=[]
    for k in _live(s):
        allowed=set()
        for req in s.get("social_contacts",{}).get(k,{}).get("requests",[]):
            phrase=req.get("request","");speaker=req.get("actor")
            if speaker not in identities or not req.get("accepted") or re.search(r"不要|别让|不许",phrase):continue
            if re.search(r"放行(?:我们|我和.{0,6}同伴)|让我们.{0,8}(?:入内|进去|过溪|过去|通行|通过)|允许我们.{0,6}(?:通过|通行|入内)",phrase):allowed.update(identities)
            elif re.search(r"放行我|让我.{0,6}(?:进去|过溪|过去|通过|入内)|允许我.{0,6}(?:通过|通行|入内)",phrase):allowed.add(speaker)
        if allowed!=identities:armed.append(k)
    return armed

def _mark(s,party):
    seen=entry(s)["witnesses"]
    for k in party:
        identity=s["party"][k]["id"]
        if identity not in seen:seen.append(identity)

def _move(s,old,place,party):
    for k,c in s["party"].items():
        if k in party:c.update(travel_location=place,travel_separated=False)
        elif not c.get("travel_separated") and c.get("travel_location",old)==old:c.update(travel_location=old,travel_separated=True)
        elif c.get("travel_separated") and c.get("travel_location")==place:c["travel_separated"]=False
    road._place(s,place,party=party)
    for tag in ("last","hero_last"):
        leg=s.get("travel",{}).get(tag,{})
        if "hero" in party and leg.get("location")==old:leg["location"]=place

def _check(s,key,skill,dc,passive=False):
    transactions.apply(s,[{"op":"check","actor":key,"ability":"dex" if skill=="隐匿" else "wis","skill":skill,"dc":dc,
                    "hidden":True,"passive":passive,"reason":"放轻脚步" if skill=="隐匿" else "辨认灌木中的动静"}])
    return s["rolls"][-1]["success"]

def _spot(s,party,active=False):
    e=entry(s)
    if not _live(s):return []
    if "hide_dc" not in e:
        # Any one visible guard alerts an observer to the threat.
        totals=[]
        for key in _live(s):
            face=checks_module.dice(20);totals.append(face+6)
            checks_module.record(s,[],"守卫隐匿",[face],True,total=face+6,source=GOBLIN,actor=key)
        e["hide_dc"]=min(totals)
    dc=e["hide_dc"]
    for k in party:
        id_=s["party"][k]["id"];e=entry(s)
        if id_ in e["witnesses"] or active and id_ in e.get("searched",[]):continue
        if _check(s,k,"察觉",dc,passive=not active):_mark(s,[k])
        if active:entry(s).setdefault("searched",[]).append(id_)
    return [k for k in party if s["party"][k]["id"] in entry(s)["witnesses"]]

def encounter(s,party,foes,shocked,noise,out):
    for k in foes:s["enemies"][k].pop("concealed",None)
    _mark(s,party);entry(s)["alerted"]=True
    out.extend(transactions.apply(s,[{"op":"start_combat","actors":party+foes,"surprised":shocked,
                               "positions":{**dict.fromkeys(party,0),**dict.fromkeys(foes,25)}}]))
    # This is a local battle-line estimate; area 2 has no printed combat distances.
    s["combat"]["lookout"]={"ambush":noise,"near":15,"far":25}

def _observed(s):
    n=len(_live(s))
    if not n:return "溪流东侧的枝叶后，木板压平的空地上没有正在值守的身影。"
    return "透过溪流东侧的枝叶，你看见木板压平的空地上"+("有两名带弓的地精。" if n==2 else "有一名带弓的地精。" if n==1 else "有地精在值守。")

def local_intent(text,s,w):
    here=w["location"];e=entry(s)
    if here not in PLACES or not e or e.get("legacy") or s["combat"].get("active") or "hero" not in present(s,here):return
    if len(text)>160 or re.search(r"[？?]|如果|假如|施法|施展|变形|隐形|隐身|飞行|飞过|放出|伪装|幻象|幻术|投掷|扔|诱饵|打手势|喊话|说服|交涉|交谈|谈判|试着说|对.{0,6}说|向.{0,7}(?:说|行礼)|万一|除非|等待.{0,6}(?:变|换)|等.{0,8}再|佯装|不想让|想办法",text):return
    if re.search(r"不想|不准备|要是|若是|假定|一旦|就再|发现.{0,10}就|看清.{0,8}再|确认.{0,8}再|在.{0,7}之前|过溪前|进洞前|先.{0,18}再|召唤|取出.{0,8}绳",text):return
    if re.search(r"(?:派|让|叫)(?:同伴|队友|.{1,5})(?:独自|先去|单独|前去)|我(?:留守|留在原地).{0,8}(?:同伴|队友)",text):return
    if re.search(r"(?:不|别|不要|不打算)(?:在.{0,5})?(?:扎营|搭营|搭建营地|吵|叫喊|大声|砍|穿过|穿越)",text):return
    positive=re.sub(r"(?:我)?(?:并不|暂不|先不|不会|不要|不|别)(?:再|去|打算|准备)?(?:涉水过溪|涉水|过河|过溪|渡河|渡溪|进入洞穴|进洞|靠近|穿越|前进|攻击|惊动|出声|喧哗|大喊|砍伐|追赶|移动|绕开|绕行)(?:[^，。；]{0,6}(?=[，。；]))?","",text)
    solo=bool(re.search(r"我(?:独自|一个人|自己|单独)|同伴.{0,6}(?:留|守|等)",text))
    if re.search(r"不(?:打算|准备)?(?:渡|过|涉).{0,3}(?:溪|河|水)",text) and re.search(r"西岸|西侧",positive) and not re.search(r"观察|侦察|侦查|查看",positive):return
    blocked=bool(re.search(r"(?:穿过|穿越|钻过|闯过|穿越|硬闯).{0,12}(?:西岸|西侧)|(?:西岸|西侧|西边).{0,12}(?:穿过|穿越|钻过|穿行|挤过)",positive))
    noisy=bool(re.search(r"大声(?:争辩|争论|吵嚷|叫喊|喊叫)|高声(?:叫喊|争论)|大喊大叫|搭(?:建|起)?营地|扎营|砍(?:伐|倒|开|去).{0,7}(?:荆棘|灌木)|砍(?:伐|倒)树",positive))
    retreat=bool(re.search(r"(?:撤|退|折|返|走)回.{0,9}(?:洞口|洞外|来处|原岸)|退出洞门|退出洞口",positive))
    cross=bool(re.search(r"涉水|涉过|渡(?:溪|河|过)|过(?:溪|河)|趟过|穿过.{0,5}(?:浅溪|溪流)|到(?:达)?东岸|向东岸.{0,3}(?:去|走)|走到.{0,4}东岸",positive))
    inside=bool(re.search(r"进洞|入洞|进入.{0,5}(?:洞穴|山洞|洞门|洞内)|沿.{0,8}(?:干路|窄路|干燥.{0,3}路).{0,8}(?:走|进|绕)",positive))
    watch=bool(re.search(r"观察|察看|查看|细看|打量|侦查|侦察|查探|寻找.{0,6}(?:守卫|埋伏)",positive))
    stay=bool(re.search(r"原地|留在.{0,6}(?:洞口|西岸)|只(?:观察|看看)|不(?:涉水|过溪|靠近|行动|移动)",text))
    sneak=bool(re.search(r"悄悄|偷偷|无声|小心|谨慎|隐匿|潜行|蹑手蹑脚|不惊动|偷偷摸摸|放轻脚步|前方侦[查察]",text))
    near_post=bool(re.search(r"(?:绕开|绕过|避开|溜过|紧贴|穿过).{0,8}(?:岗哨|守卫|地精|木板|空地)",positive))
    if near_post and (here==BANK or inside):inside=True;sneak=True
    ambush=here==BANK and bool(re.fullmatch(r"(?:我|我们)?(?:决定|选择)?(?:从暗处)?(?:发动|发起)?突袭(?:岗哨|地精|守卫)?[。！! ]*",text))
    if inside and not cross and re.search(r"沿水|顺水|逆流|从水|从溪|潜水|水下",positive):return
    if noisy and (cross or inside or watch or retreat):return
    if retreat and here!=MOUTH:mode="retreat"
    elif ambush:mode="ambush"
    elif noisy:mode="noise"
    elif blocked:mode="blocked"
    elif stay and watch and not cross and not inside:mode="watch"
    elif (cross or inside) and not (stay and not re.search(r"只身|不涉水.{0,12}沿",text)):mode="cross" if cross else "enter"
    elif watch and here==MOUTH:mode="watch"
    else:return
    if mode=="enter" and here==INSIDE or mode=="cross" and here!=MOUTH:return
    return {"mode":mode,"sneak":sneak,"solo":solo,"near_post":near_post,"pass":inside and cross and bool(re.search(r"绕|避|溜过",text))}

def execute(op,s,world):
    mode=op["mode"];here=world["location"];party=["hero"] if op.get("solo") else present(s,here)
    if mode=="watch":party=["hero"]
    foes=_on_duty(s,party) if mode in {"enter","cross"} else _live(s);out=[]
    if mode=="ambush":
        if foes:
            ready=not entry(s).get("alerted") and all(s["party"][k]["id"] in entry(s).get("unnoticed",[]) for k in party)
            encounter(s,party,foes,foes if ready else [],False,out)
            scene="你选择从此处发起突袭，双方进入先攻。" if ready else "你准备出手，守卫也已看见你，双方进入先攻。"
        else:scene="这里已经没有要迎战的守卫。"
    elif mode=="retreat":
        leaving={s["party"][k]["id"] for k in party}
        entry(s)["unnoticed"]=[v for v in entry(s).get("unnoticed",[]) if v not in leaving]
        _move(s,here,MOUTH,party);here=MOUTH
        scene="你沿刚才走过的路退回洞外，浅溪旁的小径仍通向来时的林地。"
    elif mode=="blocked":scene="西侧荆棘纠结成密墙，这里没有能让人钻过去的空隙。你仍在原处。"
    elif mode=="watch":
        spotted=_spot(s,["hero"],True)
        scene=("你在溪流东侧的枝叶间辨出一个持弓的轮廓。密密的灌木遮住了后面。" if spotted else "你留在原处观察。右岸的干燥窄路通向洞内，密实的枝叶遮住了后面。")
    elif mode=="noise":
        if foes:
            seen=_spot(s,party)
            encounter(s,party,foes,[k for k in party if k not in seen],True,out)
            scene="响动传开后，东侧荆棘里有弓弦响起，你看见持弓的地精在枝叶后向你瞄准。"
        else:scene="响动在溪畔传开，树丛里没有守卫向你出手。"
    elif mode=="enter" and here!=BANK and not entry(s).get("alerted") and not op.get("near_post"):
        # Quietly following the dry trail is distinct from splashing across the creek.
        _move(s,here,INSIDE,party);here=INSIDE
        scene="你沿右岸的干路进入洞门，在溪旁停下。身后仍能看见外面的亮光。"
    else:
        dest=BANK if mode=="cross" else INSIDE
        concealed=here==BANK and op.get("sneak") and not entry(s).get("alerted") and all(
            s["party"][k]["id"] in entry(s).get("unnoticed",[]) for k in party)
        if op.get("sneak") and foes and not concealed and not entry(s).get("alerted"):
            checks=[_check(s,k,"隐匿",9) for k in party]
            concealed=all(checks)
        if foes and not concealed:dest=BANK
        _move(s,here,dest,party);here=dest
        _mark(s,party)
        scene=_observed(s)
        if foes and not concealed:
            encounter(s,party,foes,[],False,out);scene+="守卫发现了你，双方都来得及反应。"
        elif not foes and _live(s):
            scene+="同意通行的守卫让你过去。"
        elif foes:
            scene+="你避开了它们的目光。"
            entry(s)["unnoticed"]=[s["party"][k]["id"] for k in party]
            if op.get("pass"):
                _move(s,here,INSIDE,party);here=INSIDE;scene+="你绕过空地，在洞门内侧停下。"
    source=NOISE if mode=="noise" else ENTRANCE if mode in {"blocked","retreat","enter"} else POST
    return {"observations":scene,"minutes":0,"location":here,"canonical_scene":True,
            "trail_witnesses":{k:s["party"][k]["id"] for k in party},"memories":[{"kind":"event","topic":"洞口所见","text":scene,"witness":scene,"source":"现场","audience":"hero"}],
            "storyline":{"route":world.get("route","主线"),"id":source,"cause":scene}},out
def context(s,place):
    if place not in PLACES:return {}
    e=entry(s);hero=s["party"].get("hero",{})
    if not e:return {}
    return {"主持私有，尚未目击的信息不可公开":True,"本人辨认过岗哨":hero.get("id") in e["witnesses"],
            "未被发现的前行者":e.get("unnoticed",[]),"守卫已警觉":e.get("alerted",False),
            "原岗哨与持久状态":{k:s["enemies"][k]["status"] for k in e["roster"] if k in s["enemies"]},
            "已在这里的角色":present(s,place),"裁定":"守卫原本分心。安静观察不会引战，西侧密灌木无法直接穿过。绕行、撤离、交涉或新创意依实际条件裁定；普通音量不等于巨大噪音。请求通行以 social_request 提交每名被说服者。涉水时双方互见，成功潜行者可绕行或选择突袭。未显示守卫前不可说出地精、人数或警戒情况。不可由此透露其他房间、俘虏或战利品。"}

def guard_plan(s,ops,ctx):
    place=ctx.get("当前地点",s.get("scene_location",""));e=entry(s)
    if place not in PLACES or not e or e.get("legacy"):return
    active=s["combat"].get("active",False)
    party=present(s,place);foes=_live(s)
    for op in ops:
        tag=op.get("op")
        if tag=="spawn" and (op.get("monster") in ("地精","Goblin") or op.get("id") in e["roster"]):
            receipt=op.get("arrival_witness")
            witnessed=[m.get("text","") for m in ctx.get("近期对话",[]) if m.get("role")=="assistant"]
            if not (isinstance(receipt,str) and len(receipt)>=6 and any(receipt in line for line in witnessed)
                    and re.search(r"增援|援军|援兵|赶来|赶到",receipt)):raise ValueError("岗哨已有固定的守卫及伤亡记录。只有新援实际抵达后才可凭 arrival_witness 登记。")
        if tag=="start_combat" and set(op.get("actors",[])).intersection(e["roster"]):
            if any(k in s["party"] and k not in party for k in op["actors"]):raise ValueError("已分队的角色不在这场先攻中。")
            newcomers=[k for k in foes if k not in op["actors"]]
            if newcomers:raise ValueError("请将仍在此守卫并参与交战的地精列入先攻。")
            unseen=set(e.get("unnoticed",[]))
            op["surprised"]=foes[:] if not e.get("alerted") and all(s["party"][k]["id"] in unseen for k in op["actors"] if k in party) else []
            op.setdefault("positions",{k:25 if k in e["roster"] else 0 for k in op["actors"]})
            e["alerted"]=True;_mark(s,[k for k in party if k in op["actors"]])
            for k in foes:s["enemies"][k].pop("concealed",None)
            active=True
        if tag=="social_request" and op.get("target") in e["roster"]:
            if op["target"] not in _live(s):raise ValueError("原守卫已经不在场或失去行动能力。")
            if s["party"].get(op.get("actor","hero"),{}).get("id") not in e["witnesses"] and not re.search(r"喊|呼唤|叫|向.{0,8}(?:灌木|荆棘|暗处)|对.{0,8}(?:灌木|荆棘|暗处)",ctx.get("输入","")):
                raise ValueError("角色尚未看清可以交谈的对象。按在场信息先叙述喊话或观察。")
            if not op.get("when"):e["unnoticed"]=[];e["alerted"]=True
        if tag=="attack" and op.get("target") in e["roster"] and not active:raise ValueError("向暗哨发动攻击前先结算双方先攻与突袭。")

def tactics(ctx,s,key):
    c=s["combat"]
    if not c.get("lookout") or key not in entry(s).get("roster",[]) or not ctx.get("road_scene") or c.get("round")!=1:return None
    if rules_effects.effect_names(s["enemies"][key]) & (rules_conditions.INCAPACITATED|{"魅惑"}):return None
    targets=[k for k in c["actors"] if k in s["party"] and s["party"][k]["status"]=="alive"]
    if not targets:return []
    target=min(targets,key=lambda t:attacks.distance(s,key,t))
    return [{"op":"attack","actor":key,"target":target,"weapon":"弯刀" if attacks.distance(s,key,target)<=5 else "短弓"}]

def init_field(s):
    c=s["combat"];e=entry(s)
    if e and s.get("scene_location") in PLACES and set(c["actors"]).intersection(e["roster"]):
        c["lookout"]={"ambush":False,"near":15,"far":25}

def cover(s,attacker,defender):
    c=s["combat"];area=c.get("lookout")
    if not c.get("active") or not area:return "none"
    pos=c["positions"]
    if attacker not in pos or defender not in pos:return "none"
    pos={k:geo.to_xyz(pos[k])[0] for k in (attacker,defender)}
    near,far=area["near"],area["far"]
    if max(pos[attacker],pos[defender])<=near or min(pos[attacker],pos[defender])>=far:return "none"
    if pos[attacker]==pos[defender]:return "none"
    if area["ambush"] and defender in entry(s)["roster"] and near<pos[defender]<=far:return "three_quarters"
    return "half"

def attack_context(s,a,t,ctx):
    floor=cover(s,a,t)
    if floor=="none":return ctx
    old=(ctx or {}).get("cover","none")
    if isinstance(old,dict):old=old.get(t,"none")
    if old in {"total","全身","three_quarters","四分之三"} or floor=="half" and old in {"half","半身"}:return ctx
    return {**(ctx or {}),"cover":floor}

def extra_feet(s,key,start,end,mode=None):
    area=s["combat"].get("lookout")
    if not area:return 0
    c=checks_module.actor(s,key)
    if mode in ("fly","飞行"):
        shape=rules_forms.active(c) or {}
        if "飞行" in shape.get("movement","") or rules_effects.effect_names(c)&{"飞行","飞行术"}:return 0
    if c.get("class_levels",{}).get("游侠",0)>=8 or c.get("class_levels",{}).get("德鲁伊",0)>=6 and c.get("subclasses",{}).get("德鲁伊")=="大地结社":return 0
    low,high=sorted((start,end))
    return max(0,min(area["far"],high)-max(area["near"],low))

def observe(s,ctx,draft):
    place=ctx.get("当前地点","");e=entry(s)
    if place not in PLACES or not e or draft.get("canonical_scene") or e.get("legacy"):return
    scene=draft.get("observations","")
    response=r"(?:地精|守卫|哨兵|持弓的身影|持弓的轮廓)[^。！？]{0,32}(?:回答|应声|答道|回话|朝你喊|向你喊|开口说|对你说|转身面对你)"
    lines=re.split(r"[。！？；，]",scene)
    if any(re.search(response,line) and not re.search(r"没|不愿|不曾|未|会不会|似乎|仿佛|会否|也许|可能|是否|不肯|不回答|不应声|不再|一言不",line) for line in lines):
        e["unnoticed"]=[];e["alerted"]=True
        _mark(s,present(s,place))
