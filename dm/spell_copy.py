from engine.scribe_budget import NUMBER, TIME_CAP, respect_budget
from books.written_spells import BOOK
from books.written_spells import (spell_names, written_spells)
"""Ground copying a written spell in its identified source and the actual book."""
from engine import rules_build
from engine import transactions
from functools import lru_cache
import re

from books import library
from books.catalog import spell_details
from dm import text_match


SCROLL = "dmg:r148-980"
RITUAL = "phb:r169-0"
COPY_VERB = r"(?:抄写|抄录|誊写|誊抄|抄)"
_COPY_VERBS = ("抄写", "抄录", "誊写", "誊抄", "抄")
_BOOK_TERMS = ("法术书", "卷轴", "仪式书")
_EXTRA_ACTIVITY_TERMS = ("等待", "等候", "等上", "等一", "等两", "等半", "休息", "停留", "赶路", "旅行", "读信", "用餐", "吃饭")
COIN_CAP=re.compile(r"(?:最多(?:花|用|付)?|至多(?:花|用|付)?|不超过|只花|只付|预算(?:为|是)?)\s*"
                    r"(?:\d+|[零一二两三四五六七八九十百千]+)\s*(?:枚|个)?\s*(?:铂金|银金|金|银|铜)币")
DEST = r"(?:到|入|进)(?:我(?:自己)?的|自己的|我的那本)?(?P<dest>法术书|仪式书)(?:中|里|上)?"
SOURCE_ITEM = r"[\w·《》「」（）()、：:]{1,100}?"
WRITE = re.compile(r"(?:我(?:想|要|打算)?|请帮我)?(?:把|将)(?P<item>"+SOURCE_ITEM+r")(?:上的|中的|里的)(?P<spell>[\u3400-\u9fff·]{2,15})"+COPY_VERB+DEST)
WHOLE = re.compile(r"(?:我(?:想|要|打算)?|请帮我)?(?:把|将)(?P<item>"+SOURCE_ITEM+r")"+COPY_VERB+DEST)
FROM = re.compile(r"(?:我(?:想|要|打算)?)?(?:从|照着)(?P<item>"+SOURCE_ITEM+r")(?:上|中|里)?(?:把|将)(?P<spell>[\u3400-\u9fff·]{2,15})"+COPY_VERB+DEST)
PRICE_TERM=r"(?:要花|需要|要|得|会花|花费|耗时|花)?(?:多久|多长时间|多少(?:钱|金币|分钟|小时|时间))"
FUNDS_QUESTION=re.compile(r"[，,]?(?:(?:我(?:的|身上|现在)?|这些|这点)?钱|预算)(?:够不够|够吗|够用吗)[？?]?$")
PRICE_QUESTION=re.compile(r"[，,]?"+PRICE_TERM+r"(?:(?:[、，,]|和|以及)(?:还)?"+PRICE_TERM+r")?"
                          r"(?:呢|吗)?[？?]?(?:[，,]?(?:如果)?失败(?:了|的话)?(?:会怎样|怎么办|卷轴还在吗|还能再试吗)[？?]?)?$")






def parse(text):
    phrase=text.strip().rstrip("。！!")
    clauses=re.split(r"([，,])",phrase)
    def is_cap(clause):
        value=clause.strip().removeprefix("我")
        return TIME_CAP.fullmatch(value) or COIN_CAP.fullmatch(value)
    while len(clauses)>1 and is_cap(clauses[0]):del clauses[:2]
    while len(clauses)>1 and is_cap(clauses[-1]):del clauses[-2:]
    phrase="".join(clauses).strip()
    m=WRITE.fullmatch(phrase) or WHOLE.fullmatch(phrase) or FROM.fullmatch(phrase)
    if not m:return None
    item=m["item"]
    kind,names=written_spells(item)
    name=m.groupdict().get("spell") or (names[0] if len(names)==1 else "")
    if not kind or name not in names:return None
    return {"op":"scribe","actor":"hero","item":item,"spell":name,"ritual":m["dest"]=="仪式书"}


def references(text):
    if not text_match.has_any(text,_COPY_VERBS) or not text_match.has_any(text,_BOOK_TERMS):return []
    refs=[RITUAL if "仪式书" in text else BOOK]
    if "卷轴" in text:refs.append(SCROLL)
    return [h for ref in refs if (h:=library.read(ref))]




def reconcile(plan,request):
    pending=[o for o in plan["ops"] if o.get("op")=="scribe"]
    if not pending:return
    if len(pending)==len(plan["ops"]):plan["intrinsic_time_only"]=True
    items={o.get("item") for o in pending if isinstance(o.get("item"),str)}
    from engine.trade import COINS
    for o in plan["ops"]:
        kind=o.get("op")
        if kind=="check" and o.get("skill")=="奥秘" and (
            text_match.has_any(str(o.get("reason","")),(*_COPY_VERBS,"解读卷轴")) or parse(request)):
            raise ValueError("卷轴抄录动作本身包含智力（奥秘）检定，不重复掷骰。")
        if kind=="item" and o.get("quantity",0)<0 and o.get("item") in items|COINS.keys() and (
            o.get("item") in items or text_match.has_any(str(o.get("reason","")),(*_COPY_VERBS,"墨水")) or parse(request)):
            raise ValueError("抄录会实际扣除价款并处理卷轴，不另行扣费或销毁原本。")
        if kind=="advance":
            extra=o.get("additional_for")
            separate=(isinstance(extra,str) and len(extra.strip())>=3 and extra in request
                      and (text_match.has_any(extra,_EXTRA_ACTIVITY_TERMS) or bool(re.search(r"等\d",extra)))
                      and not text_match.has_any(extra,_COPY_VERBS))
            if not separate:raise ValueError("抄录本身包含工时。另有等候或旅行时，用 additional_for 引用玩家安排的额外活动。")


def proof(op,card):
    from books import handbook
    library.prepare()
    kind,_=written_spells(op.get("item"))
    if op.get("spell") not in spell_names():raise ValueError("请先指明可以从原本核实的法术名称。")
    cites=[(RITUAL,"当你获得了一份书写形式",None)] if op.get("ritual") else [(BOOK,"将法术抄入法术书","替换法术书")]
    if kind=="scroll":cites.append((SCROLL,"法术可以如同抄录",None))
    school=card.get("subclasses",{}).get("法师","")
    if not op.get("ritual") and school.endswith("学派") and school[:2] in spell_details()[op["spell"]]["school"]:
        key=school[:2]+"学者"
        row=next((v for v in library.lookup(key,["phb"],3) if v["text"].splitlines()[1].startswith(key)),None)
        if row:cites.append((row["id"],"从第",None))
    rows=[]
    for sid,left,right in cites:
        hit=library.read(sid)
        begin=hit["text"].find(left)
        if begin<0:begin=hit["text"].index("\n")+1
        end=hit["text"].find(right,begin) if right else -1
        quote=hit["text"][begin:end if end!=-1 else None].strip()
        rows.append({"id":sid,"title":hit["title"],"quote":quote})
    hit=library.read(handbook._spell_index(library._ready)[op["spell"]])
    rows.append({"id":hit["id"],"title":hit["title"],"quote":"\n".join(hit["text"].splitlines()[1:4])})
    return rows


def checkpoint(text,state,world,recent):
    from engine import wizard_book_limit
    if blocked:=wizard_book_limit.checkpoint(text,state,world):return blocked
    from dm.simple_cast import quiet_scene
    text=text.strip().rstrip("。")
    funds=FUNDS_QUESTION.search(text)
    query=funds or PRICE_QUESTION.search(text)
    op=parse(text[:query.start()].removeprefix("如果").removeprefix("假如") if query else text)
    card=state["party"].get("hero")
    if not op or not card:return None
    if not query and not quiet_scene(state,world,recent):return None
    evidence=proof(op,card)
    start=len(state["rolls"])
    plan={"ops":[op],"verified":evidence,"citations":[e["id"] for e in evidence],"intrinsic_time_only":True}
    base={"sources":[library.read(sid) for sid in plan["citations"]],"recall":"","state":state,"plan":plan}
    if query:
        try:
            _,rank,fee,minutes=rules_build.scribe_terms(card,op)
            explanation=f"按{card['name']}的角色卡，抄录{op['spell']}需 {minutes} 分钟、{fee} 金币。"
            if funds:
                from engine.trade import balance
                from engine.rules_downtime import _budget
                wallet=balance(card["inventory"])
                limit=_budget(text)
                for label,available in (("钱袋",wallet),("预算",limit)):
                    if available is None:continue
                    shortage=fee*100-available
                    if shortage>0:
                        difference=f"{shortage//100} 金币" if shortage%100==0 else f"{shortage} 铜币"
                        explanation+=f"{label}还差 {difference}。"
                    else:explanation+=f"{label}够支付这笔费用。"
            if written_spells(op["item"])[0]=="scroll":
                explanation+=f"抄卷轴时作 DC {10+rank} 的智力（奥秘）检定。无论是否抄成，这张卷轴都会被摧毁。"
            else:explanation+="抄其他法师的法术书能保留原本。"
        except ValueError as exc:explanation=str(exc)
        return {**base,"world":world,"plan":{},"evidence":evidence,"outcomes":[],"fixed_reply":explanation}
    try:out=transactions.apply(state,[op],base["sources"],user_request=text)
    except ValueError as exc:
        return {**base,"world":world,"plan":{},"evidence":evidence,"outcomes":[],"fixed_reply":str(exc)}
    note="\n".join(out)
    plan["road_scene"]={"observations":note,"location":world["location"],"minutes":0,"canonical_scene":True,
                        "trail_witnesses":{"hero":card["id"]},"memories":[{"kind":"event","topic":"抄录"+op["spell"],
                        "text":note,"witness":note,"source":"现场","audience":"hero"}]}
    return {**base,"outcomes":out,"rolls":state["rolls"][start:]}
