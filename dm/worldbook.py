"""DM-private module anchors and persistent NPC dossiers."""
from functools import lru_cache
import re

from books import library
from books import adventure_index
from adventures import hooks as adventure_hooks
from dm import npc_identity, text_match

_RECALL_VERBS = ("核实", "重述", "复述", "重温", "回忆", "确认", "提醒我", "再说一遍")
_RECALL_TOPICS = ("报酬", "委托人", "交货地点", "雇主", "约定的条件")
_RECALL_PAST = ("当初", "最早", "原先", "之前", "先前", "原本", "原来", "早先", "已谈妥", "已约定")
_RECALL_BLOCKS = (
    "然后", "随后", "接着", "并且", "接下", "交给", "我要去", "领钱", "领赏", "支付",
    "成交", "讨价", "说服", "威吓", "试探", "看穿", "调查", "查证真伪", "跟踪", "潜入",
    "攻击", "战斗", "施放", "施法", "休息", "动身", "出发", "伪造", "索取", "骗", "掷骰",
)
_EARLIEST_TERMS = ("最早", "开场时", "开局时", "第一份", "第一个委托")
_PRIOR_TERMS = ("委托", "约定", "旧事", "当初", "那次", "重返", "回归", "回到")
_PAST_TIME_TERMS = ("以前", "之前", "当时", "那时", "曾经", "先前", "原先")
_PLACE_QUERY_TERMS = ("在哪", "去过", "去向", "位置", "离开", "站在", "待在", "到过", "哪里", "哪儿")
_EXIT_DENY_TERMS = ("没有", "并未", "尚未", "还没", "打算", "准备", "计划", "即将", "可能", "据说", "是否")
_SOURCE_PREFIXES = ("phb:", "dmg:", "campaign:", "monster:", "xge:", "tce:", "ftd:", "bgg:", "mpmm:", "scag:", "sac:")


from books.adventure_index import outline as _outline


def manuscript_rows(world):
    from books.adventure_registry import PART
    path=library._files()["campaign"]
    rows=adventure_index.catalog(path,path.stat().st_mtime_ns)
    if world.get("campaign_id")==PART:
        start=next(r.line for r in rows if r.chapter.startswith("第5章"))
        return [r for r in rows if r.line>=start]
    return rows


def opening(world):
    from books import adventure_registry
    book=adventure_registry.registry(library.BOOKS)[world["campaign_id"]]
    rows=manuscript_rows(world)
    start=next((r for r in rows if r.title==book["anchor"]),rows[0])
    chapter=[r for r in rows if r.chapter==start.chapter and r.line>=start.line]
    for row in chapter:
        hit=library.read(row.ref)
        quotes=[line[2:].strip() for line in hit["text"].splitlines() if line.startswith(">>") and line[2:].strip()]
        if quotes:break
    else:
        row=start
        quotes=[f"你来到{book['place']}。本次冒险从「{start.title}」开始。"]
    world["location"]=book["place"]
    world["story"]=[{"id":row.ref,"location":world["location"],"cause":start.title,"time":world["elapsed"]}]
    return "\n\n".join(quotes)


def anchors(query, world, route=None):
    rows=manuscript_rows(world)
    trail=world.get("story",[])
    follow_module=(route or route_for(query,world,"沿用"))!="支线"
    refs=[]
    hooks=adventure_hooks.for_campaign(world)
    if hooks.opening_title and world["location"]=="冒险启程前" and follow_module:
        refs.extend(r.ref for r in rows if r.title==hooks.opening_title)
    if follow_module and recalling_terms(query,trail):
        refs.append(prior_anchor(query,trail)["id"])
    refs.extend(r.ref for r in adventure_index.sections_for(query,world["location"],trail,world.get("people",{}),rows,follow_module))
    limit=4
    if follow_module and trail and not hooks.module_opening:
        current=":".join(trail[-1]["id"].split(":")[:2])
        for index,row in enumerate(rows):
            if row.ref==current:
                refs=[row.ref,*refs[:4],*(r.ref for r in rows[index+1:index+3])]
                limit=7
                break
    result={}
    for ref in refs:
        hit=library.read(ref)
        if hit:result[hit["id"]]=hit
    return list(result.values())[:limit]


def matches_scene(hit, anchors, world):
    """Scope optional global-search room matches to the DM's actual scene."""
    rows=manuscript_rows(world)
    def section(ref):
        normal=ref.split(":",2)
        return next((r for r in rows if r.ref==":".join(normal[:2])),None)
    row=section(hit["id"])
    if not row:return True
    duplicate=sum(other.title==row.title for other in rows)>1
    nearby=[r for h in anchors if (r:=section(h["id"]))]
    if row.title in {r.site for r in rows if r.room}:
        return any(r.site==row.title for r in nearby)
    if not row.room and not duplicate:return True
    return any(r.site==row.site and r.scene==row.scene and r.room==row.room for r in nearby)


def route_for(text, world, proposal):
    current=world.get("route","主线")
    if "另走支线" in text or re.search(r"(?:搁下|放下|暂缓|暂且不接|暂不推进).{0,10}(?:主线|委托|护送)|(?:主线|委托|护送).{0,10}(?:搁下|放一放)",text):
        return "支线"
    if re.search(r"(?:重返|回到|接回|回归|返回|继续推进|重新接起|重拾|重回).{0,12}(?:主线|护送委托|模组委托|旧路)",text):
        return "主线"
    if current=="支线" and (text_match.has_any(text,("回访","赴约","同一家")) or re.search(r"按.{0,10}约定|上次.{0,10}(?:答应|约好)",text)):
        return "支线"
    return proposal if proposal in ("主线","支线") else current


def recalling_terms(text,story):
    if not story or len(text)>170:return False
    text=re.sub(r"(?:先不|暂不|不要|别替我|还不)(?:动身|出发|领取|收钱|交货|接任务)","",text)
    if not text_match.has_any(text,_RECALL_VERBS):return False
    if not (text_match.has_any(text,_RECALL_TOPICS) or re.search(r"委托.{0,4}内容",text)):return False
    if not text_match.has_any(text,_RECALL_PAST):return False
    return not (text_match.has_any(text,_RECALL_BLOCKS) or re.search(r"查验.{0,4}身份",text))


def prior_anchor(text,trail):
    if not trail:return None
    if text_match.has_any(text,_EARLIEST_TERMS):return trail[0]
    if not text_match.has_any(text,_PRIOR_TERMS):return trail[-1]
    tokens={w for w in library._terms(text) if len(w)>1 and w not in {"当初","委托","地点","回到","之前","约定"}}
    def matching(pair):
        i,row=pair
        saved=row.get("cause","")+" "+row.get("location","")
        return sum(min(len(w),5) for w in tokens if w in saved),i
    return max(enumerate(trail),key=matching)[1]


def apply_route(draft,ctx):
    current=ctx.get("主线与人物",{}).get("当前路线","主线")
    story=draft.get("storyline") or {}
    hint=ctx.get("玩家选择的路线","沿用")
    route=route_for(ctx.get("输入",""),{"route":current},hint)
    trail=ctx.get("主线与人物",{}).get("最近主线锚点",[])
    # Looking up the already agreed terms does not advance the adventure twice.
    candidates=trail+([ctx["对照的旧委托"]] if ctx.get("对照的旧委托") else [])
    revisit=bool(any((story.get("id") or "").removesuffix(":1")==r["id"].removesuffix(":1") for r in candidates) and
                 re.search(r"核实|复述|回忆|重温|再问.{0,5}(?:报酬|约定)|确认.{0,10}(?:当初|报酬)",ctx.get("输入","")) and
                 not re.search(r"(?:然后|随后|接着|并且|同时).{0,8}(?:动身|出发|接下|交付|交货)",ctx.get("输入","")))
    draft["storyline"]={"route":route} if route=="支线" or revisit else {**story,"route":route}


def recall(world, query):
    npcs=npc_identity.recall_people(world,query)
    tokens=set(library._terms(query))
    earliest=text_match.has_any(query,("最早","最初","一开始"))
    previous=text_match.has_any(query,("上一次","上次"))
    departure=re.search(r"(?:上一?次|最早|最初)离开(?:了)?([^，,。？！?]{1,30}?)(?:时|后|，|,|去了哪|去的哪)",query)
    past_location=(earliest or previous or text_match.has_any(query,_PAST_TIME_TERMS)) and text_match.has_any(query,_PLACE_QUERY_TERMS)
    def relevance(row):
        value=" ".join(row.get(k,"") for k in ("subject","fact","cause"))
        return sum(t in value for t in tokens)
    latest=sorted(npcs,key=lambda n:(n in query or any(a in query for a in npcs[n].get("aliases",[])),
        max((relevance(row) for row in npcs[n].get("facts",{}).values()),default=0),
        npcs[n]["history"][-1]["place"]==world["location"],npcs[n]["history"][-1]["time"]),reverse=True)[:7]
    result={}
    for name in latest:
        p=npcs[name]
        location=next((row for row in reversed(p["history"]) if row.get("field")=="所在"),None)
        current=(row for row in p.get("facts",{}).values()
                 if row.get("field")!="所在" or location is None or row==location)
        facts=sorted(current,key=lambda row:(relevance(row),row.get("field")=="承诺",row.get("time",0)),reverse=True)
        def project(row):
            return {k:v for k,v in row.items() if k!="turn" and v!=""}
        known=facts[:12]
        recent=[row for row in p["history"][-3:] if row not in known and row!=p["history"][0]]
        result[name]={"初见地点":p["history"][0]["place"],"当前事实":[project(r) for r in known],"别名":p.get("aliases",[])}
        if p.get("interest"):result[name]["利害档案"]=p["interest"]
        if location:result[name]["最近位置记录"]=project(location)
        if p["history"][0] not in known:result[name]["首次相遇"]=project(p["history"][0])
        if recent:result[name]["最近经历"]=[project(r) for r in recent]
        if past_location and (name in query or any(alias in query for alias in p.get("aliases",[]))):
            positions=[row for row in p["history"] if row.get("field")=="所在"]
            if departure:
                place=departure[1]
                exits=[row for row in positions if (f"离开{place}" in row["fact"] or f"离开了{place}" in row["fact"])
                       and not text_match.has_any(row["fact"],_EXIT_DENY_TERMS)]
                matches=exits[:1] if earliest else exits[-1:]
                if not matches:result[name]["过往位置记录"]=[]
            elif earliest:matches=positions[:1]
            elif previous:matches=positions[-2:-1]
            else:matches=sorted(reversed(positions[:-1]),key=relevance,reverse=True)[:3]
            if matches:result[name]["过往位置记录"]=[project(row) for row in matches]
    return {"最近主线锚点":[{k:v for k,v in row.items() if k!="turn"} for row in world.get("story",[])[-3:]],"当前路线":world.get("route","主线"),
            "相关人物档案":result}


def keep_threat(world,key,threat,turn):
    # The private entry and the public clues are stored independently.
    topic="隐蔽现场·"+key
    if not any(m.get("topic")==topic and m.get("kind")=="secret" for m in world["memories"]):
        world["memories"].append({"kind":"secret","topic":topic,"text":threat["truth"],"source":"主持现场",
            "actor":threat.get("owner","现场"),"motive":threat.get("motive","隐蔽"),
            "evidence":[threat["sign"],threat["inference"]],"visible":False,"sealed":True,
            "dc":threat["dc"],"epoch":world["epoch"],"action":turn,"time":world["elapsed"]})


PROFILE_FIELDS=("性格","底线","作风","态度","利害关系")


def interest_step(prior,event):
    profile={**(prior or {})}
    proposed=event.get("profile") or {}
    if not isinstance(proposed,dict):raise ValueError("人物画像应包含性格、底线和处世作风")
    for field in PROFILE_FIELDS:
        if not profile.get(field):
            value=proposed.get(field)
            if not isinstance(value,str) or not value.strip():raise ValueError("首次利益交锋须明确人物的"+field)
            profile[field]=value.strip()[:180]
    style=profile.get("手段",proposed.get("手段"))
    if style not in ("守信","止损","灰色"):raise ValueError("人物手段须为守信、止损或灰色")
    profile["手段"]=style
    previous=profile.get("阶段",0)
    change=event.get("impact")
    if change not in ("受损","施压","缓和","中性","获益"):raise ValueError("请明确本轮实际利害")
    if change in ("受损","施压"):
        stage=min(previous+1,2) if previous<2 else 3 if event.get("ignored") is True and profile.get("劝退原话") else previous
    elif change in ("缓和","获益"):stage=max(0,previous-1)
    else:stage=previous
    profile["阶段"]=stage
    if stage<2:profile.pop("劝退原话",None)
    if stage==2 and isinstance(event.get("warning"),str) and event["warning"].strip():
        profile["劝退原话"]=event["warning"].strip()[:240]
    if isinstance(event.get("relation"),str) and event["relation"].strip():profile["利害关系"]=event["relation"].strip()[:180]
    attitude=event.get("attitude")
    if isinstance(attitude,str) and attitude.strip():profile["态度"]=attitude.strip()[:180]
    return profile


SCHEMA = """
若起始地点是“冒险启程前”，建卡时先留在建卡阶段。角色备妥并同意出发时，从本轮冒险引子原文给出的起点、委托人、委托目标和初始状况开场；
玩家尚未旅行时不能跳转到目的地或事后。若玩家明确另选开场，则记下实际选择，并保留原模组势力动机。
另返回 npc_updates 与 storyline。只记录此次场景真正新增或改变的事，保留未出场NPC的立场和知识。
npc_updates 为数组，每项 {"name":"唯一人物名","aliases":[],"field":"身份|性格|目标|所在|关系|知识|承诺|变化","subject":"例如具体约定、与谁的关系、知道的对象","fact":"带主体的事实","cause":"原文给出的初始信息，或世界中导致变化的具体事件","source":"资料id或现场"}。
实质利益或冲突互动（交易、压价、探秘、比赛、求援等）另在对应的一条 npc_updates 上填 interest：
{"profile":{"性格":"个性","底线":"实际利益","作风":"一贯手法","手段":"守信/止损/灰色三选一","态度":"对主角态度","利害关系":"与主角有何利害"},"impact":"受损/施压/缓和/中性/获益五选一","attitude":"这回合实际态度","ignored":false}。
首次确立画像，之后沿用旧档；每人每回合只给一次。利益关系实际变化时填relation。第二级的warning必须逐字摘录正文里留退路的原话；第三级盘外招标underhanded=true。受损先戒备，再明确限度并给退路；只有已经劝退、玩家仍坚持时ignored=true。守信者依约而行，灰色人物才可使盘外招。获益和缓和也会影响援手、价格、消息等后续行为。
已具名人物首次实质互动时至少记下一项。性格/身份已确定后，改变必须有具体事件。NPC只有获知途径才能拥有新知识。承诺应当可回访；秘密不进玩家界面。
现场已认识的人亲口报出称呼时，在身份更新中记下原称呼和实际说话者；初见者、学徒及后来到场的同名者按各自身份登记。
storyline={"route":"主线或支线","id":"真正据以推进的本轮campaign资料id，支线或主线未变填空","cause":"哪项已发生事件使模组局势改变"}。
主线沿战役书的初始事实、因果、地点及人物动机推进。玩家可跳过遭遇、解散势力或离开主线；只在行为改变局势后登记新的主线锚点。支线保留上个锚点。NPC给线索、机会或有期限的邀请，让玩家决定是否行动。"""


from adventures.opening import opening_request


def _prior_interest(ctx, name, aliases=()):
    profiles = ctx.get("主线与人物", {}).get("相关人物档案", {})
    if name in profiles:
        return profiles[name].get("利害档案")
    wanted = {name, *(a for a in (aliases or ()) if isinstance(a, str) and a)}
    for canon, entry in profiles.items():
        known = {canon, *(entry.get("别名") or ())}
        if wanted & known:
            return entry.get("利害档案")
    return None


def validate(draft,ctx,*,last_attempt=False):
    updates=draft.get("npc_updates",[])
    if not isinstance(updates,list) or len(updates)>18:
        if last_attempt:
            updates=draft["npc_updates"]=updates[:18] if isinstance(updates,list) else []
        else:
            raise ValueError("人物变更须少于19项")
    ids={h["id"] for h in ctx["资料摘录"]}
    interests=set()
    kept_updates=[]
    for row in list(updates):
        if not isinstance(row,dict) or any(not isinstance(row.get(k),str) or not row[k].strip() for k in ("name","field","fact","cause")):
            if last_attempt:continue
            raise ValueError("人物变更缺少人物名、事实或原因")
        if row["field"] not in ("身份","性格","目标","所在","关系","知识","承诺","变化"):
            if last_attempt:continue
            raise ValueError("人物变更类别无效")
        src=row.get("source","现场")
        if src in ("当面交谈","现场对话","本次亲历","现场交谈","当面听闻","本轮现场","亲历","现场见证","现场目击","亲眼所见","对话","交谈","传闻","打听","镇民传闻","酒馆传闻","NPC陈述"):
            row["source"]="现场"
        elif src not in ids|{"现场"}:
            if last_attempt or (isinstance(src,str) and not src.startswith(_SOURCE_PREFIXES)):
                row["source"]="现场"
            else:
                raise ValueError("人物来源须为现场或本轮资料id")
        if event:=row.get("interest"):
            try:
                if not isinstance(event,dict) or row["name"] in interests:raise ValueError("每人每轮只记录一次利害变化")
                prior=_prior_interest(ctx,row["name"],row.get("aliases"))
                profile=interest_step(prior,event)
                if profile["阶段"]==2 and not (isinstance(profile.get("劝退原话"),str) and (profile["劝退原话"] in draft.get("observations","") or prior and prior.get("劝退原话")==profile["劝退原话"])):
                    raise ValueError("请在正文里给出实际劝退或限度，并在interest.warning摘录原话")
                if event.get("underhanded"):
                    secrets=[m for m in draft.get("memories",[]) if m.get("kind")=="secret" and m.get("actor")==row["name"]]
                    if profile["阶段"]!=3 or profile["手段"]!="灰色" or not any(
                            len(set(m.get("evidence",[])))>=2 and len({c.get("witness") for c in draft.get("memories",[])
                            if c.get("kind")=="clue" and c.get("anchor")==m.get("topic") and c.get("witness")})>=2 for m in secrets):
                        raise ValueError("盘外招需要已经劝退、作风相符，并登记秘密及两条可查的不同线索")
                interests.add(row["name"])
            except ValueError:
                if last_attempt:
                    row.pop("interest",None)
                else:
                    raise
        kept_updates.append(row)
    if last_attempt:
        draft["npc_updates"]=kept_updates
    if not last_attempt:
        for name in ctx.get("本轮利益交锋对象",()):
            if not any(r.get("interest") and (r["name"]==name or name in r.get("aliases",[])) for r in kept_updates):
                raise ValueError(f"请为本轮实质互动的{name}保存性格、底线、作风、态度及利害变化")
    story=draft.get("storyline") or {}
    if not isinstance(story,dict) or story.get("route","主线") not in ("主线","支线"):
        if last_attempt:
            draft["storyline"]={"route":ctx.get("主线与人物",{}).get("当前路线","主线")}
            return
        raise ValueError("路线无效")
    anchor=story.get("id")
    if not anchor:return
    available={sid for sid in ids if sid.startswith("campaign:")}
    def section(sid):
        return re.sub(r"^(campaign:L\d+):\d+$",r"\1",sid) if isinstance(sid,str) else None
    registered=ctx.get("_registered_story",ctx.get("主线与人物",{}).get("最近主线锚点",[]))
    if isinstance(anchor,str) and any(section(anchor)==section(row.get("id")) for row in registered):
        story["id"]=""
        return
    matches=[sid for sid in available if section(sid)==section(anchor)]
    if isinstance(anchor,str) and anchor in available:story["id"]=anchor
    elif len(matches)==1:story["id"]=matches[0]
    elif last_attempt:
        story["id"]=""
        return
    else:
        raise ValueError('本轮未查到该 campaign 资料，若主线锚点未切换至新章节请将 storyline.id 置为空串 ""，或仅填写本轮资料摘录中的 campaign id：'+("、".join(sorted(available)) or "无"))
    if not isinstance(story.get("cause"),str) or not story["cause"].strip():
        if last_attempt:
            story["id"]=""
            return
        raise ValueError("主线变化须关联已发生的原因")


def canonical_people(people,updates,*,place="",scene=""):
    if not updates:return []
    names=set(people)
    aliases={}
    for name,person in people.items():
        for alias in person.get("aliases",[]):aliases.setdefault(alias,set()).add(name)
    resolved=[]
    for row in updates:
        label=row["name"][:80]
        matches=aliases.get(label,set())
        row_aliases=row.get("aliases",[])
        row_aliases=[a for a in row_aliases if isinstance(a,str) and 1<len(a)<60] if isinstance(row_aliases,list) else []
        choice=npc_identity.disambiguate(people,label,row_aliases,place,scene) if place else None
        if choice:
            name=choice
            if name!=label and label not in row_aliases:row_aliases.append(label)
        elif label in names or not matches:
            name=label
        elif len(matches)==1:
            name=next(iter(matches))
        else:
            hints=set(row_aliases)&matches
            for a in row_aliases:hints.update(matches & aliases.get(a,set()) if a!=label else ())
            if len(hints)!=1:
                raise ValueError(f"多名人物被称作「{label}」，请用可核对的身份或姓名登记这条变更：{'、'.join(sorted(matches))}。")
            name=next(iter(hints))
        names.add(name)
        for a in row_aliases:aliases.setdefault(a,set()).add(name)
        resolved.append({**row,"name":name,"aliases":row_aliases})
    return resolved


def record(world,draft,action_id):
    people=world.setdefault("people",{})
    scene=draft.get("observations","")
    updates=draft.get("npc_updates",[])
    people=npc_identity.reconcile(people,world.get("memories",[]),world["location"],scene,updates,scene,action_id)
    world["people"]=people
    for row in canonical_people(people,updates,place=world["location"],scene=scene):
        name=row["name"]
        p=people.setdefault(name,{"aliases":[],"facts":{},"history":[]})
        for alias in row.get("aliases",[]) if isinstance(row.get("aliases",[]),list) else []:
            if isinstance(alias,str) and 1<len(alias)<60 and alias not in p["aliases"]:
                p["aliases"].append(alias)
        if event:=row.get("interest"):
            if p.get("interest_turn")!=action_id:
                p["interest"]=interest_step(p.get("interest"),event)
                p["interest_turn"]=action_id
        f={k:str(row.get(k,""))[:500] for k in ("field","subject","fact","cause","source")}
        f.update(turn=action_id,time=world["elapsed"],place=world["location"])
        key=f["field"]+" "+f["subject"]
        previous=p["facts"].get(key) or {}
        if f["field"]=="所在":
            previous=next((entry for entry in reversed(p["history"]) if entry.get("field")=="所在"),{})
        if previous.get("fact")!=f["fact"] or f["field"]=="所在" and (previous.get("time"),previous.get("place"),previous.get("subject"))!=(f["time"],f["place"],f["subject"]):
            p["history"].append(f);p["facts"][key]=f
    if updates and scene:
        world["people"]=npc_identity.reconcile(people,world.get("memories",[]),world["location"],scene)
    story=draft.get("storyline") or {}
    world["route"]=story.get("route",world.get("route","主线"))
    if world["route"]=="主线" and story.get("id"):
        trail=world.setdefault("story",[])
        trail.append({"id":story["id"],"cause":str(story["cause"])[:450],"time":world["elapsed"],
                      "location":world["location"],"turn":action_id})

