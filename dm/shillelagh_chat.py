"""Recognize direct declarations without preempting an open-ended scene."""
from engine import rules_hiding
from engine import transactions
import re

from books import library
from engine.rules_shillelagh import ABILITIES,HANDS,NAME,REF,current


def operation(line,state,key):
    card=state["party"][key]
    weapons=set(card.get("hands",{}).values())|{"短棒","长棍","木棒"}
    names="|".join(re.escape(w) for w in sorted(weapons-{""},key=len,reverse=True))
    noun=rf"(?:(?P<hand>主手|副手)(?:里|中)?(?:的)?|(?:我)?(?:手中|手上|手里)(?:的)?)?(?P<weapon>{names})"
    cast=re.fullmatch(r"(?:用(?:一个)?附赠动作)?(?:对|给)"+noun+r"(?:施展|施放|使用)橡棍术",line)
    plain=line in {"施放橡棍术","施展橡棍术","用附赠动作施放橡棍术"}
    fx=current(card)
    drop=re.fullmatch(r"(?:松开|放下|丢下)"+noun+r"(?:，?让橡棍术结束)?",line) if fx else None
    strike=None
    if fx and state["combat"].get("active"):
        strike=re.fullmatch(r"(?:用|以)(?P<ability>力量|感知|智力|魅力|施法关键属性)(?:挥动|挥|使用|用)"+noun+r"(?:进行近战攻击|近战攻击|攻击)(?P<who>[^，。？！；、]{1,30})",line)
    action=cast or drop or strike
    if not plain and not action:return
    op={"actor":key}
    if action:
        op["weapon"]="短棒" if action["weapon"]=="木棒" else action["weapon"]
        if h:=action["hand"]:op["weapon_hand"]=next(k for k,v in HANDS.items() if v==h)
    if plain or cast:return dict(op,op="cast",spell=NAME)
    if drop:return dict(op,op="release_shillelagh")
    matches=[i for i,v in state["enemies"].items() if v.get("name")==strike["who"] and not v.get("hidden") and
             i in state["combat"].get("actors",[]) and not rules_hiding.hidden_from(state,i,key)]
    if len(matches)==1:
        ability=next((k for k,v in ABILITIES.items() if v==strike["ability"]),fx["ability"])
        return dict(op,op="attack",target=matches[0],shillelagh_ability=ability)


def checkpoint(text,state,world,recent):
    if not state["party"] or "?" in text or "？" in text:return
    line=text.strip().rstrip("。！!");key="companion" if line.startswith(("同伴","让同伴")) else "hero"
    card=state["party"].get(key)
    if not card or card.get("travel_separated") or not (NAME in line or current(card)):return
    line=re.sub(r"^(?:让同伴|同伴|我|主角)","",line)
    op=operation(line,state,key)
    if not op:return
    if not state["combat"].get("active"):
        from dm import simple_cast
        if not simple_cast.quiet_scene(state,world,recent):return
    h=library.read(REF)
    quote=h["text"].split("持续时间：",1)[1].split("\n",1)[1].strip()
    proof=[{"id":REF,"title":h["title"],"quote":quote}]
    base={"state":state,"world":world,"sources":[h],"evidence":proof,"recall":"","outcomes":[],"rolls":[],"plan":{}}
    start=len(state["rolls"])
    try:out=transactions.apply(state,[op],[h],user_request=text)
    except ValueError as e:return {**base,"fixed_reply":str(e)}
    shown="\n".join(out);base.update(outcomes=out,rolls=state["rolls"][start:])
    base["plan"]={"ops":[op],"verified":proof,"citations":[REF],"intrinsic_time_only":True,
                 "road_scene":{"observations":shown,"location":world["location"],"minutes":0,"canonical_scene":True,
                               "trail_witnesses":{key:card["id"]},"memories":[]}}
    return base
