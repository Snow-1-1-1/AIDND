"""Match a character's granted ability to its own printed PHB text."""
from contextlib import closing
from functools import lru_cache
import re
import sqlite3

import library
from rules_catalog import SUBCLASS

KI_TECHNIQUES={"疾风连击":"phb:r78-791","坚强防御":"phb:r78-856","飞檐走壁":"phb:r78-923"}


def monk_level(card):
    return card.get("class_levels",{}).get("武僧",card.get("level",0) if card.get("class")=="武僧" else 0)


def ki_summary(card):
    import rules
    pool=card.get("resources",{}).get("气")
    if monk_level(card)>=2 and pool is not None:
        return {"remaining":pool["remaining"],"max":pool["max"],
                "dc":8+rules.proficiency(card)+rules.mod(card,"wis"),
                "recovery":"短休或长休期间冥想至少30分钟，恢复全部气。","source":"phb:r78-541"}

def owned(card):
    names={*card.get("traits",[]),*card.get("feats",[]),*card.get("resources",{})}
    if card.get("class_levels",{}).get("牧师",card.get("level",0) if card.get("class")=="牧师" else 0)>=2:
        names.add("驱散不死生物")
    if card.get("class_levels",{}).get("术士",0)>=2:names.add("灵活施法")
    if monk_level(card)>=7:names.add("心如止水")
    if monk_level(card)>=2:names.update(KI_TECHNIQUES)
    names.update(n for group in card.get("subclass_features",{}).values() for n in group)
    names.update(n for row in card.get("features",[]) for n in re.findall(r"[\u3400-\u9fff]{2,}",row))
    options={"魔能祈唤","战技","超魔法","四象法门","猎物","防守战术","多重攻击","高效猎人防术"}
    names.update(n for k,group in card.get("choices",{}).items() if k in options and isinstance(group,list) for n in group)
    return names


def heading(value):
    return re.split(r"[A-Za-z]",value,1)[0].strip().replace(" ","")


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
    if name in KI_TECHNIQUES and monk_level(card)>=2:return [library.read(KI_TECHNIQUES[name])]
    library.prepare()
    registry=index(library._ready)
    from rules_dmg_options import ANCHORS, RACES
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


def wanted(state,op):
    if op.get("op")=="check":
        import rules_stonecunning
        card=state.get("party",{}).get(op.get("actor","hero"),{})
        if rules_stonecunning.applies(card,op):return [library.read(rules_stonecunning.REF)]
    if op.get("op") in {"feature","beast"} and (op.get("op")=="beast" or op.get("name") in {"野兽伙伴","野兽伴侣"}):
        from rules_beasts import SOURCE
        return [library.read(SOURCE)]
    if op.get("op")=="bardic":
        from rules_bardic import SOURCE
        return [library.read(SOURCE)]
    card=state.get("party",{}).get(op.get("actor","hero"),{})
    if op.get("op") in {"feature","resource"} and isinstance(op.get("name"),str):
        return sources(card,op["name"])
    if op.get("op")=="inspiration":
        import rules_inspiration
        return [library.read(rules_inspiration.USE)]
    if op.get("op")=="wild_shape":
        sid="phb:r66-1618"
        if op.get("mode")=="heal":sid="phb:r69-569"
        if op.get("form") in {"气元素","土元素","火元素","水元素"}:sid="phb:r69-917"
        return [library.read(sid)]
    return []


def sheet_answer(text,state):
    ki_question=re.fullmatch(r"(?:请问|看看|查看)?(?P<who>我|主角|同伴)?(?:的|现在|目前)?"
                             r"(?:会哪些基础气招式|掌握了哪些基础气能力|有哪些基础气招式|还剩多少(?:点)?气|气还剩多少|气怎么恢复|气豁免\s*(?:DC|难度)\s*(?:是)?多少)"
                             r"[？?。]?",text.strip(),re.I)
    if ki_question:
        card=state["party"].get("companion" if ki_question["who"]=="同伴" else "hero")
        if not card:return None
        import rules
        refs=[rules.primal.evidence("phb:r78-541")]
        if monk_level(card)<2:return f"{card['name']}要到武僧 2 级才掌握气和三项基础气能力。",refs
        ki=ki_summary(card)
        if not ki:return None
        lines=[f"{card['name']}目前剩余 {ki['remaining']} 点气，上限 {ki['max']}。"]
        if "恢复" in text:lines.append(ki["recovery"])
        if "豁免" in text:lines.append(f"气豁免 DC 为 {ki['dc']}（8＋熟练加值＋感知调整值）。")
        if "哪些" in text:
            for name,ref in KI_TECHNIQUES.items():
                entry=rules.primal.evidence(ref)
                refs.append(entry)
                lines.append(f"{name}（见[{len(refs)}]）　"+entry["quote"].replace("\n",""))
        return "\n".join(lines),refs
    if re.fullmatch(r"(?:请问|请帮我看看|看看|查看)?(?:我|主角|同伴)?的?维持生命(?:现在|这次|目前)?(?:能怎么分|还能用几次|能分配多少(?:点)?|能分多少(?:点)?|还剩多少次)[？?。]?",text.strip()):
        import math
        import rules as r
        from rules_spells import life_domain_level
        key="companion" if "同伴" in text else "hero"
        card=state["party"].get(key)
        if not card:return None
        proof=r.primal.evidence("phb:r60-1543")
        level=life_domain_level(card)
        if level<2:return f"{card['name']}尚未取得维持生命，需要至少 2 级生命领域牧师。",[proof]
        remaining=card["resources"].get("引导神力",{}).get("remaining",0)
        lines=[f"{card['name']}的引导神力剩余 {remaining} 次。维持生命每次最多分配 {5*level} 点，须展示圣徽并用一个动作。"]
        site,origin=r.silence.location(state,key)
        for actor,unit in state["party"].items():
            if unit["status"] in {"dead","escaped"}:continue
            place,point=r.silence.location(state,actor)
            if actor!=key:
                if place!=site:continue
                if point is None or origin is None:
                    lines.append(f"{unit['name']}的位置尚待确认。")
                    continue
                if math.dist(r.silence.coordinates(point),r.silence.coordinates(origin))>30:continue
            cap=min(5*level,max(0,unit["max_hp"]//2-unit["hp"])) if remaining else 0
            lines.append(f"{unit['name']}当前 {unit['hp']}/{unit['max_hp']} HP，至多可分配 {cap} 点。")
        return "\n".join(lines),[proof]
    m=re.fullmatch(r"(?:请问|请解释|解释一下|看看|查看)?(?:我的|主角的|同伴的)?(?:职业特性|种族特质|子职特性|专长|能力)?[「『]?([\u3400-\u9fff]{2,12}?)[」』]?(?:怎么用|有什么用|怎样使用|有什么效果|是什么|的原文是什么|的?距离(?:是)?多少(?:尺)?|最远(?:能传|能用|能到)多远|需要(?:懂得|懂|使用)?(?:对方的语言|共同语言)吗|需要(?:看见|看到)目标吗)[？?。]?",text.strip())
    if not m:return None
    card=state["party"].get("companion" if "同伴的" in text else "hero",{})
    name=m[1]
    if not any(label in text for label in ("我的","主角的","同伴的")) and name not in owned(card):return None
    if name in {"石工知识","石工学识","石中精妙"}:
        import identity_facts
        import rules_stonecunning as stone
        ref=identity_facts.under(library.read(stone.REF),stone.NAME)
        if ref:
            if not stone.owned(card):
                return ("这张角色卡目前没有可用的「石中精妙」。",[ref])
            import rules
            bonus=2*rules.proficiency(card)
            return (f"{card['name']}的「石中精妙」用于辨认石制品的起源。作智力（历史）检定时视为熟练，这次熟练加值为 +{bonus}（通常熟练加值的两倍）。[1]",[ref])
    hits=sources(card,name)
    if len(hits)!=1:return None
    hit=hits[0]
    body=hit["text"].splitlines()
    quote=hit.get("feature_text") or "\n".join(body[2:]).strip()
    if not quote or len(quote)>2500:return None
    return (f"{card['name']}的{m[1]}（《{library.LABELS[hit['kind']]}》第 {hit['start']} 页）\n\n"+re.sub(r"(?<=[\u3400-\u9fff，；])\n(?=[\u3400-\u9fff])","",quote),
            [{"id":hit["id"],"title":hit["title"],"quote":quote[:600]}])
