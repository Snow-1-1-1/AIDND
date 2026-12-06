"""Explicit social spell casts; persuasion and compound roleplay keep their normal DM route."""
from engine import checks
from engine import rules_effects
from engine import rules_thoughts
from engine import transactions
import re

from books import library
from engine import rules_charm as magic


def parse(text,s,w):
    if not s.get("party") or not any(name in text for name in magic.REF):return None
    roster={**rules_effects.all_units(s),**rules_thoughts.locals_here(s,w.get("people",{}))}
    key="hero";line=text.strip().rstrip("。！!").replace("「","").replace("」","").replace("《","").replace("》","")
    if "companion" in s["party"]:
        leader=re.match(r"(?:请)?(?:让|由)(?:同伴|"+re.escape(s["party"]["companion"]["name"])+r")[，,]?",line)
        if leader:key="companion";line=line[leader.end():]
    if re.fullmatch(r"(?:我|现在|主动|我要)*(?:放下|结束|放弃|停止)(?:对)?交友术(?:的)?专注",line):
        return {"op":"end_concentration","actor":key},magic.FRIENDS
    line=re.sub(r"^(?:请|我(?:想要|要|想)?|现在)+","",line)
    rank=None
    for match in re.finditer(r"(?:以|用|使用)?([一二三四五六七八九1-9])环(?:法术位)?",line):
        if rank is not None:return None
        rank=int(match[1]) if match[1].isdigit() else "一二三四五六七八九".index(match[1])+1
    line=re.sub(r"(?:以|用|使用)?[一二三四五六七八九1-9]环(?:法术位)?","",line)
    name=next((n for n in magic.REF if n in line),None)
    if not name:return None
    cast=r"(?:施放|施展|释放|使用)"+name
    before=re.fullmatch(r"(?:向|对)(.+?)"+cast,line)
    after=re.fullmatch(cast+r"[，,]?(?:选择|选|指定|目标是|目标为|对|向)(.+?)(?:为目标|作为目标)?",line)
    if not (before or after):return None
    others=[n.strip() for n in re.split("以及|、|和|与|及",(before or after)[1])]
    ids=[]
    for n in others:
        matches=[k for k,c in roster.items() if n in (k,c["name"]) and not c.get("concealed")]
        if not matches and n in s.get("social_contacts",{}) and name==magic.FRIENDS:matches=[n]
        if len(matches)!=1:return None
        ids.append(matches[0])
    op={"op":"cast","actor":key,"spell":name,"targets":ids}
    if rank is not None:op["rank"]=rank
    return op,name


def checkpoint(text,s,w):
    result=parse(text,s,w)
    if not result:return None
    op,name=result
    h=library.read(magic.REF[name])
    sources=[h]
    if name==magic.PERSON:sources.append(library.read("phb:p290"))
    proof=[{"id":x["id"],"title":x["title"],"quote":x["text"][:250]} for x in sources]
    base={"state":s,"world":w,"recall":"","sources":sources,"evidence":proof,"outcomes":[],"rolls":[],"plan":{}}
    if op["op"]=="end_concentration" and checks.actor(s,op["actor"]).get("concentration")!=name:
        return {**base,"fixed_reply":f"{checks.actor(s,op['actor'])['name']}当前没有在维持交友术。"}
    n=len(s["rolls"])
    try:out=transactions.apply(s,[op],sources,user_request=text,travel_context={"thought_people":w.get("people",{})})
    except ValueError as e:return {**base,"fixed_reply":str(e)}
    msg="\n".join(out)
    plan={"ops":[op],"verified":proof,"citations":[x["id"] for x in sources],"intrinsic_time_only":True,
          "road_scene":{"observations":msg,"location":w["location"],"minutes":0,"canonical_scene":True,
              "trail_witnesses":{op["actor"]:s["party"][op["actor"]]["id"]},"memories":[]}}
    return {**base,"outcomes":out,"rolls":s["rolls"][n:],"plan":plan}
