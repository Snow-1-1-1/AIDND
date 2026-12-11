"""Narrow natural-language entry points for Detect Thoughts. Mixed actions use the DM."""
from engine import rules_effects
from engine import transactions
import re

from books import library
from dm import interaction_protocol as proto
from dm import text_match
from engine import rules_thoughts as minds

_READ_VERBS = ("读出", "读取", "读透", "窥探", "深入", "探入")
_MIND_NOUNS = ("思想", "心念", "脑海", "内心", "心思", "读心")


def evidence(mode):
    h=library.read(minds.SOURCE)
    spans={"ready":("你在法术持续时间内","你最初了解"),"surface":("你最初了解","如果你继续深入"),
           "deep":("如果你继续深入","向目标提问"),"search":("你还能用此法术","以该方式"),
           "end":("持续时间：","231"),"question":("向目标提问","你还能用此法术")}
    start,end=spans[mode];text=h["text"];a=text.index(start)
    return {"id":h["id"],"title":h["title"],"quote":text[a:text.index(end,a)].strip()}


def parse(text,state):
    line=text.strip().rstrip("。！!")
    party=state.get("party",{})
    if not party:return None
    key="hero"
    prefix=re.match(r"(?:请|我)?(?:让|叫|由)(同伴|队友|"+re.escape(party.get("companion",{}).get("name","（无）"))+r")[，, ]?",line)
    if prefix:key="companion";line=line[prefix.end():]
    line=re.sub(r"^(?:我(?:想要|想|要)?|请)","",line)
    line=line.replace("「侦测思想」","侦测思想")
    session=minds.active(state,key)
    if not session and minds.NAME not in line:return None
    cast=re.fullmatch(r"(?:施放|施展|使用)侦测思想(?:[，,]\s*(.+))?",line)
    if cast:line=cast[1] or ""
    else:
        aimed=re.fullmatch(r"(?:对|向)([^，。？,]{1,45})(?:施放|施展)侦测思想(?:[，,](?:先)?(?:读取?|了解|感知)(?:他|她|它|对方)?的?表层(?:念头|思想|想法))?",line)
        if aimed:return {"op":"cast","spell":minds.NAME,"actor":key,"mode":"surface","mind_target":aimed[1]}
        if not session:return None
    base={"op":"cast","spell":minds.NAME,"actor":key} if cast else {"op":"thought","actor":key}
    if not line and cast:return {**base,"mode":"ready"}
    if re.fullmatch(r"(?:先|再|继续)?(?:搜寻|寻找|搜索|感应|侦测)(?:周围|附近|周边|三十尺内|30尺内|三十尺范围内)?(?:的)?(?:其他)?(?:思维生物|有思维的生物|有思想的生物|生物的思想|思想|念头|心念)",line):
        return {**base,"mode":"search"}
    if not cast and re.fullmatch(r"(?:主动)?(?:结束|停止|解除|取消)(?:对)?侦测思想(?:的专注|专注)?",line):return {**base,"mode":"end"}
    asked=re.fullmatch(r"(?:开口)?问([^「“，。？,]{1,25})[：:]?[「“]([^」”]{1,100})[」”][，,]?(?:并|同时)(?:留意|读取|观察|感知)(?:他|她|对方)的表层(?:念头|思想|想法)",line)
    if asked and session and not cast:return {**base,"mode":"surface","mind_target":asked[1].rstrip("：:"),"question":asked[2]}
    if not cast and re.fullmatch(r"(?:试着|尝试|继续|用动作)?深入(?:读取|探查|窥探)?(?:当前目标|他|她|它|对方|这个生物|该生物)的?(?:思想|内心|念头)",line):
        return {**base,"mode":"deep"}
    focus=re.fullmatch(r"(?:先)?(?:用动作)?(?:读取|感知|窥看|观察)([^，。？,]{1,40})的表层(?:念头|思想|想法)",line)
    if not focus:
        focus=re.fullmatch(r"(?:将|把)?(?:读心目标|注意力|读心的目标)(?:转到|转向|转移到)([^，。？,]{1,40})",line)
    if focus:return {**base,"mode":"surface","mind_target":focus[1]}
    return None


def checkpoint(text,state,world):
    op=parse(text,state)
    if not op:return None
    h=library.read(minds.SOURCE);ref=evidence("question" if op.get("question") else op["mode"])
    plan={"ops":[op],"citations":[h["id"]],"verified":[ref],"intrinsic_time_only":True}
    ck={"sources":[h],"recall":"","state":state,"world":world,"plan":plan,"outcomes":[],"evidence":[ref]}
    start=len(state["rolls"])
    try:
        # Known concrete actors and established mental facts come from the save.
        # An unregistered NPC needs the ordinary DM to establish the scene first.
        target=op.get("mind_target")
        roster={**rules_effects.all_units(state),**minds.locals_here(state,world.get("people",{}))}
        if target and not re.fullmatch(r"心念\d+",target) and not any(target in {k,c["name"]} for k,c in roster.items()):return None
        public=transactions.apply(state,[op],[h],user_request=text,travel_context={"thought_people":world.get("people",{}),"origin":world["location"]})
    except ValueError as exc:
        ck.update(plan={},fixed_reply=str(exc))
    else:ck.update(outcomes=public,rolls=state["rolls"][start:])
    return ck


def scene(ctx,plan,lines,state):
    reads=[op for op in plan.get("ops",[]) if op.get("op")=="thought" or op.get("op")=="cast" and op.get("spell")==minds.NAME]
    if not reads:
        text=ctx.get("输入","")
        if plan.get("ops") or not text_match.has_any(text,_READ_VERBS) or not text_match.has_any(text,_MIND_NOUNS):return None
        if not (minds.NAME in text or any(minds.active(state,k) for k in state["party"])):return None
        return proto.make_road_scene(
            "你还没有从这次探查中读到心念。先选定眼前的生物读取表层，或搜索三十尺内的思想。",
            ctx.get("当前地点",state.get("scene_location","")), memories=[],
        )
    receiver=reads[0].get("caster",reads[0].get("actor","hero"))
    unit=state["party"].get(receiver)
    text="\n".join(lines) if unit else "现场有生物施展或抵抗了读心法术。"
    return {"observations":text,"minutes":0,"location":ctx.get("当前地点",state.get("scene_location","")),
            "canonical_scene":True,"personal_observer":receiver,"trail_witnesses":{receiver:unit["id"]} if unit else {},
            "memories":[{"kind":"event","audience":"hero","topic":"侦测思想所得","text":text,"witness":text,"source":"现场"}] if unit else []}


SPEC = proto.InteractionSpec(
    name="thoughts", category="spell", checkpoint=checkpoint, uses_history=False,
    scene_override=lambda ctx, plan, public, rolls, state: scene(ctx, plan, public, state),
    scene_phase="post_world",
)
