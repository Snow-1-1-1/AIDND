from engine.alarm_intent import NUMBER, NUMBERS, QUESTION, action, actor_prefix, exemptions, number
"""Single, explicit Alarm actions for a quiet table; compound requests stay with the DM."""
from engine import checks
from engine import rules_conditions
from engine import rules_effects
from engine import rules_web
from engine import transactions
import copy
import re

from books import library
from engine import rules_alarm as alarm
from dm import spell_case
from books import spell_clauses












def cast_op(text,s,world):
    if alarm.NAME not in text or len(text)>230 or QUESTION.search(text) or not re.search(r"施展|施放|施术|布置|设置|布下|(?:用|以)仪式",text):return None
    if re.search(r"(?:，|,|。|；|;|并|同时|也)(?:我|我们|同伴|他)?(?:去|回|走|攻击|调查|搜|躺|睡|休息|守夜|试试|试着|询问|抓|抢|购买|学习|准备法术|打开|关上|等待|偷|离开)",text):return None
    key,_=actor_prefix(text,s)
    modes=[mode for mode,pattern in (("mental","精神|心灵|意念"),("audible","声音|有声|摇铃")) if re.search(pattern,text)]
    if len(modes)!=1:return None
    ex=exemptions(text,s,key)
    spec={"mode":modes[0],"exempt":ex}
    n=re.search(r"(?:边长(?:为|是|约)?\s*)?("+NUMBER+r")\s*(?:英)?尺(?:的)?(?:立方(?:体|区域)?|正方体)",text)
    if n:
        if not re.search(r"脚下|跟前|我(?:的)?面前|从我这里|标尺|坐标|战线",text):return None
        # The near face begins at the selected point. A request for a center or different orientation needs adjudication.
        if any(t in text for t in ("中心","上方","下方","斜向","朝上","朝下","向左","向右","往左","往右")):return None
        spec.update(kind="cube",side=number(n[1]),direction=-1 if re.search(r"向后|往后|身后",text) else 1)
        point=re.search(r"(?:战线|坐标|标尺)\s*(-?\d+)\s*尺",text)
        if point:spec["point"]=int(point[1])
    else:
        names={name for name in world.get("doors",{}).get(world["location"],{}) if name in text}
        names.update(o["name"] for o in s.get("light_objects",{}).values() if o.get("place")==world["location"] and
                     o["name"] in text and re.search(r"[门窗]$",o["name"]))
        quoted=re.findall(r"[「“]([^」”]{2,25}[门窗])[」”]",text)
        names.update(quoted)
        if len(names)!=1:return None
        spec.update(kind="opening",name=names.pop())
    rank=re.search(r"([一二三四五六七八九1-9])环(?:法术位)?",text)
    return {"op":"cast","spell":alarm.NAME,"actor":key,"alarm":spec,"ritual":"仪式" in text,**({"rank":number(rank[1])} if rank else {})}


def context(s,world):
    here=world["location"]
    facts=[m["text"] for m in world.get("memories",[]) if m.get("visible") and m.get("kind")=="event"
           and m.get("source")=="本次亲历 · "+here and m.get("epoch")==world.get("epoch",0)]
    facts.extend(e["seen"][str(world.get("epoch",0))]["witness"] for e in world.get("doors",{}).get(here,{}).values()
                 if str(world.get("epoch",0)) in e.get("seen",{}))
    return {"origin":here,"web_terrain":facts}


def checkpoint(text,s,world,recent):
    if not s.get("party",{}).get("hero"):return None
    query=re.fullmatch(r"(?:(?:(?:我听说|据说|有人说)?[^，。；？?]{1,24}(?:闯入|闯进|进了)[^，。；？?]{0,12})[，。； ]+)?(?:我的|我布下的|我施放的)?警报术(?:现在|刚才|目前)?(?:有动静吗|响过吗|响了吗|触发了吗|还剩多久|还剩多少时间|还有多久|还在吗)[？?。]?",text)
    op=action(text,s)
    if not query and not op and alarm.NAME not in text:return None
    ref=library.read(alarm.REF)
    proofs=[spell_case.exact_clause(ref,part["quote"]) for row in spell_clauses.clauses_for(alarm.NAME) for part in row["parts"]
            if any(w in "".join(part["quote"].split()) for w in ("不速之客","微型","一里","1里","10秒","惊醒"))]
    base={"sources":[ref],"recall":"","state":s,"world":world,"plan":{"ops":[]},"outcomes":[],"evidence":proofs}
    if query:
        uid=s["party"]["hero"]["id"]
        active=[f"{a['place']}的{a['name']}还剩{max(0,a['until']-s['minutes']):g}分钟。" for a in alarm.active(s) if a["owner_id"]==uid]
        receipts=[e for e in s.get("alarm_receipts",[]) if e["viewer"]==uid]
        heard=f"你最近一次收到的信号是在第{receipts[-1]['minute']:g}分钟。{receipts[-1]['text']}" if receipts else "你还没有收到过警报信号。"
        return {**base,"fixed_reply":"".join(active or ["你现有的警报术已无生效记录。"])+heard}
    try:
        if not op:
            op=cast_op(text,s,world)
            if op and not s["combat"].get("active"):
                from dm import simple_cast
                prior=[{**m,"text":re.sub(r"布置了(?:声音|精神)警报，持续8小时","完成了八小时的布防",m.get("text",""))} for m in recent]
                if not simple_cast.quiet_scene(s,world,prior):return None
        if not op:return None
        if op.get("actor")=="companion" and s["party"]["companion"].get("travel_separated"):return None
        new=copy.deepcopy(s);new["scene_location"]=world["location"]
        out=transactions.apply(new,[op],[ref],user_request=text,travel_context=context(s,world))
    except ValueError as exc:return {**base,"fixed_reply":str(exc)}
    hero=s["party"]["hero"]
    if op.get("actor")!="hero" and (hero.get("alarm_watch")=="sleep" or rules_conditions.all_names(hero)&{"目盲","昏迷","石化"}):
        out=[line for line in out if line.startswith("你")]
    observations="".join(out) or "你没有察觉到新的警报信号。"
    # This player's declared action and their own sensory receipt are safe to publish.
    view={"observations":observations,"minutes":0,"location":world["location"],"canonical_scene":True,
          "memories":[{"kind":"event","topic":alarm.NAME,"text":observations,"witness":observations,"source":"现场","audience":"hero"}]}
    return {**base,"state":new,"plan":{"ops":[op],"verified":proofs,"citations":[alarm.REF],"intrinsic_time_only":True,
                                       "road_scene":view},"outcomes":out,"rolls":[]}
