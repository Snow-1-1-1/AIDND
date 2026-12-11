"""Join an onstage self-introduction to its previously witnessed, unnamed speaker."""
import re
from dm import text_match


ROLE=re.compile(r"(?:铺主|店主|掌柜|老板娘?|手艺人|匠人|工匠|[铁木皮灯]匠|师傅|学徒|伙计|佣工|雇工|店员|向导|马夫|驭手|守卫|哨兵|老妇人|老妪|老者|老人|老太太|中年人|年轻人|侍者|船夫|商贩|摊主)")
_DESCRIPTORS = ("老妇人", "老妪", "老者", "老太太", "中年人", "年轻人")
_DISTINCT_TERMS = ("另一位", "另一名", "另一个", "另外一位", "另外一名", "另外一个", "新来的", "来应聘", "前来应征", "新招来的", "刚招来的", "并非先前", "并不是刚才", "同名的另")
_INTRO_EXCLUDES = ("转述", "复述", "模仿", "学着", "念着", "念道", "读道", "信上", "信里", "纸条", "招牌", "回忆", "曾经说", "如果", "假设", "玩笑", "跟着念")
_ROLE_NAME_EXCLUDES = ("〔", "（", "·", "「", "」", "名叫", "人称")


def direct_quote(name):
    label=re.escape(name)
    return re.compile(r"[“「](?:嗯[，,。]|你好[，,。]|哦[，,。]|好[，,。])?\s*(?:我(?:的名字是|名叫|(?:也|同样)?叫|是)|(?:你(?:们)?(?:可以)?|大家(?:都)?|人们(?:都)?)?叫我)\s*"
                      +label+r"(?=就(?:行|好)|便是|好了|[。！？，、,；”」\s]|$)")


def introduced(scene,name):
    """Find the narrator's attribution of a first-person introduction in the same paragraph."""
    for quote in direct_quote(name).finditer(scene):
        left=re.split(r"[\n”」“「]",scene[:quote.start()])[-1].strip(" \t：:，,。；！")
        clauses=re.split(r"[。！？；]",left)
        start=len(clauses)-1
        pronoun=""
        while start>0 and clauses[start].startswith(("他","她")):
            if pronoun and clauses[start][0]!=pronoun:break
            pronoun=clauses[start][0]
            start-=1
        speaker="。".join(clauses[start:])
        if text_match.has_any(speaker,_INTRO_EXCLUDES) or re.search(r"替.{0,5}(?:回答|传话)|(?:问|指着|让|请).{0,10}(?:说|开口|回答)",speaker):continue
        if re.search(r"(?:问|转向|示意)\s*(?:另一|身边的|旁边的|学徒|伙计|客人|新人)",speaker):continue
        if speaker.startswith(("你","我","玩家")):continue
        if speaker:return speaker
    return ""


def role_label(name):
    """A descriptive handle ends with a role; named people are never consumed as anonymous."""
    return bool((m:=list(ROLE.finditer(name))) and m[-1].end()==len(name) and
                not text_match.has_any(name,_ROLE_NAME_EXCLUDES))


def public_at(memories,place):
    return [m for m in memories if m.get("visible") and m.get("source")=="本次亲历 · "+place and m.get("kind") in {"npc","event"}]


def earlier_speaker(name,person,place,intro_action,at,visible):
    facts=[f for f in person.get("history",[]) if f.get("source")=="现场" and f.get("field")=="身份" and
           f.get("place")==place and f.get("turn")!=intro_action and f.get("time",0)<=at]
    if not facts:return set()
    terms={name}
    roles=ROLE.findall(name)
    if roles:terms.add(roles[-1])
    for f in facts:
        fact=f.get("fact","")
        if fact.startswith(name):
            identity=re.split(r"[，；。]|(?:还|并|曾)?(?:聘请|雇用|收下|教导|带着|指着|身旁|身边)",fact,maxsplit=1)[0]
            terms.update(d for d in _DESCRIPTORS if d in identity)
        for m in visible:
            if m.get("action")==f.get("turn") and m.get("kind")=="npc" and (
                    m.get("topic","").replace("的","") in {name.replace("的",""),*(a.replace("的","") for a in person.get("aliases",[]))}):
                description=re.split(r"[。；]|(?:指导|教导|带着|指着|身边)",m.get("text","").split("：",1)[0],maxsplit=1)[0]
                terms.update(d for d in _DESCRIPTORS if d in description)
    return terms


def anonymous(people,place,speaker,action,time,visible):
    if not speaker or text_match.has_any(speaker,_DISTINCT_TERMS):return None
    found=[]
    for name,p in people.items():
        if not role_label(name):continue
        if any(term in speaker for term in earlier_speaker(name,p,place,action,time,visible)):
            found.append(name)
    return found[0] if len(found)==1 else None


def combine(people,old,new):
    if old==new:return people
    merged={**people}
    src=merged.pop(old);dest=merged.get(new,{})
    history=sorted([*src.get("history",[]),*dest.get("history",[])],key=lambda r:r.get("time",0))
    distinct=[]
    for fact in history:
        if fact not in distinct:distinct.append(fact)
    aliases=dict.fromkeys([*src.get("aliases",[]),old,*dest.get("aliases",[])])
    aliases.pop(new,None)
    merged[new]={**src,**dest,"history":distinct,"aliases":list(aliases),
                 "facts":{r["field"]+" "+r["subject"]:r for r in distinct}}
    return merged


def reconcile(people,memories,place,mentioned,updates=(),scene="",action=None):
    """Immutable projection, also usable during recall before any new turn is committed."""
    if not any(role_label(n) for n in people):return people
    visible=public_at(memories,place)
    by_name={}
    for row in updates:
        name=row.get("name")
        if name and row.get("source")=="现场" and not role_label(name):
            speaker=introduced(scene,name)
            if speaker:by_name[name]=(speaker,action,float("inf"))
    role_mentioned=any(role_label(n) and n in mentioned and any(f.get("place")==place for f in p.get("history",[]))
                       for n,p in people.items())
    for name,p in people.items():
        if role_label(name) or not (role_mentioned or name in mentioned or any(a in mentioned for a in p.get("aliases",[]))):continue
        for f in p.get("history",[]):
            if f.get("source")!="现场" or f.get("place")!=place:continue
            for m in visible:
                if m.get("action")!=f.get("turn"):continue
                topic=m.get("topic","");text=m.get("text","")
                speaker=introduced(text,name) if topic==name else ""
                if not speaker and m.get("kind")=="npc" and direct_quote(name).match("“"+text.strip().lstrip("“「")):
                    old_labels=[a for a in p.get("aliases",[]) if a in people and role_label(a) and topic in (a,a+name,name+"（"+a+"）")]
                    if len(old_labels)==1:speaker=old_labels[0]
                if speaker:by_name[name]=(speaker,f.get("turn"),f.get("time",0));break
            if name in by_name:break
    for name,(who,act,when) in by_name.items():
        old=anonymous(people,place,who,act,when,visible)
        if not old:continue
        known=people.get(name,{})
        # A dossier already belonging to another person must not be annexed just because the name is identical.
        if any(f.get("turn")!=act for f in known.get("history",[])):
            witnessed=any(f.get("turn")==act and f.get("field")=="身份" for f in known.get("history",[]))
            if not witnessed or any(f.get("time",0)<when for f in known["history"]):
                if action and act==action:
                    other=f"{name}（{old}）"
                    if other not in people:
                        people=combine(people,old,other)
                        people[other]["aliases"].append(name)
                continue
        people=combine(people,old,name)
    return people


def recall_people(world,query):
    people=world.get("people",{})
    places={world["location"]}
    for name,p in people.items():
        if name in query or any(a in query for a in p.get("aliases",[])):
            places.update(f["place"] for f in p.get("history",[]) if f.get("place"))
    for place in sorted(places):
        people=reconcile(people,world.get("memories",[]),place,query)
    return people


def disambiguate(people,label,aliases,place,scene):
    """Keep explicitly separate new arrivals and homonyms as distinct dossiers."""
    exact={n for n,p in people.items() if n==label or label in p.get("aliases",[])}
    if not exact:return None
    speaker=introduced(scene,label)
    if speaker and text_match.has_any(speaker,_DISTINCT_TERMS):
        role=next(iter(reversed(ROLE.findall(speaker))),"新来者")
        base=f"{label}（{role}，{place}）"
        if base not in people or any(a in people[base].get("aliases",[]) for a in aliases if a!=label):return base
        raise ValueError(f"已有一位称为「{base}」的人，新来者请用现场可以分辨的称呼。")
    if len(exact)<2:return None
    hints=[n for n in exact if n in aliases or set(people[n].get("aliases",[]))&set(aliases)-{label}]
    if len(hints)==1:return hints[0]
    here=[n for n in exact if people[n].get("history") and people[n]["history"][-1].get("place")==place]
    if len(here)==1:return here[0]
    if speaker:
        onstage=[n for n in here if any(a in speaker for a in people[n].get("aliases",[]) if role_label(a))]
        if len(onstage)==1:return onstage[0]
    if place:raise ValueError(f"在此不能确定同名的「{label}」指谁，请用已见称呼或人物身份区分。")
    return None
