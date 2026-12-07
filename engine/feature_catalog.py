from books.identity_index import heading
from books.catalog import SUBCLASS
from contextlib import closing
from books import library
from functools import lru_cache
import re
import sqlite3


KI_TECHNIQUES={"疾风连击":"phb:r78-791","坚强防御":"phb:r78-856","飞檐走壁":"phb:r78-923"}


def monk_level(card):
    return card.get("class_levels",{}).get("武僧",card.get("level",0) if card.get("class")=="武僧" else 0)


def owned(card):
    names={*card.get("traits",[]),*card.get("feats",[]),*card.get("resources",{})}
    if card.get("class_levels",{}).get("牧师",card.get("level",0) if card.get("class")=="牧师" else 0)>=2:
        names.add("驱散不死生物")
    if card.get("class_levels",{}).get("术士",0)>=2:names.add("灵活施法")
    if card.get("class_levels",{}).get("圣武士",0)>=14:names.add("净化之触")
    if monk_level(card)>=17 and card.get("subclasses",{}).get("武僧",card.get("subclass"))=="散打宗":names.update({"渗透劲","颤栗掌"})
    if monk_level(card)>=18:names.add("空灵体")
    if monk_level(card)>=7:names.add("心如止水")
    if monk_level(card)>=2:names.update(KI_TECHNIQUES)
    names.update(n for group in card.get("subclass_features",{}).values() for n in group)
    names.update(n for row in card.get("features",[]) for n in re.findall(r"[\u3400-\u9fff]{2,}",row))
    options={"魔能祈唤","战技","超魔法","四象法门","猎物","防守战术","多重攻击","高效猎人防术"}
    names.update(n for k,group in card.get("choices",{}).items() if k in options and isinstance(group,list) for n in group)
    return names




RACE_GROUPS={"变体人类":"人类","丘陵矮人":"矮人","山地矮人":"矮人","木精灵":"精灵","高等精灵":"精灵","卓尔":"精灵",
             "轻足半身人":"半身人","敦实半身人":"半身人","森林侏儒":"侏儒","岩侏儒":"侏儒"}


TRAIT_HEADINGS={"天生幻术":"自然幻术师","与小型野兽交谈":"小型野兽交谈","额外语言":"语言","自选技能":"技能","龙族先祖":"龙族血统"}


def inline_text(name,text):
    pattern=r"^"+re.escape(TRAIT_HEADINGS.get(name,name))+r" +[A-Za-z][A-Za-z ’'\-\n]+?。.+?(?=^[\u3400-\u9fff]{2,12} +[A-Z][A-Za-z ’'\-]+?。|\Z)"
    match=re.search(pattern,text,re.M|re.S)
    return match[0].strip() if match else None


def racial_sources(card,name,registry):
    if name not in card.get("traits",[]):return []
    race=card.get("race","")
    labels={race,{"卓尔":"黑暗精灵"}.get(race,race),race+"特质",RACE_GROUPS.get(race,race)+"特质"}
    parents=[]
    for label in dict.fromkeys((race,{"卓尔":"黑暗精灵"}.get(race,race),*sorted(labels))):
        for sid,trail,_ in registry.get(label,[]):
            rec=library.read(sid)
            if rec["start"]>43:continue
            section=inline_text(name,rec["text"])
            if section:return [{**rec,"feature_text":section}]
            if label.endswith("特质"):parents.append(rec)
    # A sidebar bookmark can interrupt the race section while its printed
    # traits continue in the other column on the very same physical page.
    for rec in parents:
        page=library.read(f"phb:p{rec['start']}")
        marker=rec["text"].splitlines()[1]
        _,found,body=page["text"].partition(marker)
        section=inline_text(name,body) if found else None
        if section:return [{**page,"feature_text":section}]
        if found:
            following=library.read(f"phb:p{rec['start']+1}")
            if following:
                # A continued base-race list ends before the first subrace.
                first=following["text"].split("亚种 Subrace")[0]
                if len(first)<len(following["text"]):
                    section=inline_text(name,first)
                    if section:return [{**following,"feature_text":section}]
    return []


@lru_cache(maxsize=2)
def index(signature):
    by_name={}
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT id,name,trail,start FROM records WHERE kind='phb' AND (start BETWEEN 17 AND 121 OR start BETWEEN 165 AND 170)").fetchall()
        def position(row):
            return (row[3],int(row[0].rsplit("-",1)[-1]))
        job=None
        for row in sorted(rows,key=position):
            sid,name,trail,page=row
            label=heading(name).split("：")[-1]
            if label in SUBCLASS and "第3章" in trail:
                job=label
            if len(label)>=2:by_name.setdefault(label,[]).append((sid,trail,job if "第3章" in trail else None))
    return by_name


def sources(card,name):
    if name not in owned(card):return []
    from books import supplements
    if sid:=supplements.SOURCES.get(("feat",name)):
        return [library.read(sid)]
    for owner in (card.get("race"),*card.get("subclasses",{}).values()):
        if sid:=supplements.OPTION_FEATURES.get((owner,name)):
            hit=library.read(sid)
            return [hit] if hit else []
    if name in KI_TECHNIQUES and monk_level(card)>=2:return [library.read(KI_TECHNIQUES[name])]
    library.prepare()
    registry=index(library._ready)
    from engine.rules_dmg_options import ANCHORS, RACES
    variant=card.get("feature_sources",{}).get(name)
    if not variant and card.get("race") in RACES and name in card.get("traits",[]):
        variant=ANCHORS[card["race"]][0]
    if variant:
        hit=library.read(variant)
        if hit:
            part=inline_text(name,hit["text"])
            if part:return [{**hit,"feature_text":part}]
            if name in card.get("feature_sources",{}):return [hit]
        if card.get("race")=="雅灵":
            inherited=racial_sources({**card,"race":"精灵"},name,registry)
            if inherited:return inherited
    racial=racial_sources(card,name,registry)
    if racial:return racial
    entries=registry.get(name,[])
    subclasses={s for _,items in SUBCLASS.values() for s in items.split()}
    own_subs=set(card.get("subclasses",{}).values())
    own_jobs=set(card.get("class_levels",{}))
    eligible=[]
    for sid,trail,chapter_job in entries:
        if chapter_job and chapter_job not in own_jobs:continue
        ancestors={heading(v) for v in trail.split(" › ")[:-1]}
        if (ancestors & subclasses)-own_subs:continue
        if (ancestors & set(SUBCLASS))-own_jobs:continue
        eligible.append((bool(own_subs & ancestors),sid))
    if not eligible:
        # Maneuvers and other chosen powers often share an enclosing bookmark.
        selected=any(isinstance(values,list) and name in values for values in card.get("choices",{}).values())
        if selected:
            with closing(sqlite3.connect(library.DB)) as db:
                matches=db.execute("SELECT id FROM records WHERE kind='phb' AND start BETWEEN 46 AND 121 AND text LIKE ?",("%"+name+" %",))
                possible={sid for (sid,) in matches}
            result=[]
            for group in registry.values():
                for sid,trail,job in group:
                    if sid not in possible or job not in own_jobs:continue
                    ancestors={heading(v) for v in trail.split(" › ")[:-1]}
                    if (ancestors & subclasses)-own_subs:continue
                    hit=library.read(sid)
                    if part:=inline_text(name,hit["text"]):result.append({**hit,"feature_text":part})
            return result
        return []
    best=max(v for v,_ in eligible)
    return [library.read(sid) for score,sid in eligible if score==best]
