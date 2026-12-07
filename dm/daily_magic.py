"""Handle explicit daily spell lists when the caster and scene are unambiguous."""
from engine import characters
from engine import rules_build
from engine import transactions
import re

from books.catalog import spell_details
from dm.simple_cast import quiet_scene


PREPARERS="|".join(map(re.escape,rules_build.PREPARATION_SOURCES))
REQUEST=re.compile(
    r"(?:长休(?:刚刚|刚)?结束(?:后)?[，,]?)?(?:我)?"
    r"(?:(?:研读(?:我|自己)?的?法术书|祈祷(?:和|与)冥想)[，,]?)?"
    rf"(?:(?:把|将)(?:我|今天|今日|当天)?的?(?:(?P<job>{PREPARERS})的?)?(?:准备法术(?:清单|列表)?|法术准备清单)(?:改成|改为|换成|换为|定为)"
    rf"|(?:今天|今日)(?:我)?(?:以(?P<as_job>{PREPARERS})(?:身份)?)?只?准备)"
    r"(?P<list>[^。！？？?，,]+?)(?:[，,]只准备这[一二两三四五六七八九十\d]+个)?[。！]?"
)


def spell_names(text):
    catalog=sorted(spell_details().keys() | characters.SPELL_ALIAS.keys(),key=len,reverse=True)
    names=[]
    rest=text.strip()
    while rest:
        name=next((s for s in catalog
                   if rest.startswith((s,"《"+s+"》","「"+s+"」"))),None)
        if name is None:return None
        width=len(name)+(2 if rest.startswith(("《","「")) else 0)
        names.append(characters.SPELL_ALIAS.get(name,name))
        rest=rest[width:].lstrip()
        if not rest:return names
        separator=re.match(r"(?:以及|、|和|与)\s*",rest)
        if not separator:return None
        rest=rest[separator.end():]
    return None


def unfinished_spell_list(state,world):
    return {"state":state,"world":world,"sources":[],"evidence":[],"plan":{},"outcomes":[],
            "open_hero_builder":True,"fixed_reply":"主角卡尚未保存。完成建卡后即可查看实际登记的法术和准备清单。"}


def spellbook_list(text,state,world):
    ritual=re.fullmatch(r"(?:请问)?(?:我(?:的)?法术书(?:里|中)[，,]?)?哪些法术(?:没准备也|不准备也|无需准备就)(?:能|可以)(?:用|以)仪式(?:施放|施展)[？?。]*",text.strip())
    unprepared=re.fullmatch(r"(?:请问)?(?:我(?:的)?)?法术书(?:里|中)(?:面)?(?:的)?(?:还有|有)?哪些法术(?:今天|今日|现在)?(?:还没|没有|没|未)准备[？?。]*",text.strip())
    if not ritual and not unprepared and not re.fullmatch(r"(?:请问|看看|查看|翻看)?(?:我(?:的)?)?(?:法师的?)?法术书"
                        r"(?:(?:里|中|上)(?:面)?)?(?:都)?(?:有|记录了|记载了|抄了|抄录了)哪些法术[？?。！!]*",text.strip()):
        return None
    card=state["party"].get("hero")
    if not card:return unfinished_spell_list(state,world)
    from books import library
    source=library.read("phb:r114-1908" if ritual else rules_build.PREPARATION_SOURCES["法师"] if unprepared else "phb:r114-1164")
    book=card.get("spellbooks",{}).get("法师")
    if book is None:
        reply=f"{card['name']}的角色卡尚未登记法师法术书。"
    elif ritual:
        from dm import player_catalog
        lines=[]
        for row in player_catalog.spellbook(card):
            scopes=row["scopes_by_origin"].get("法师",[])
            if "book" not in scopes or "仪式" not in row["school"]:continue
            status="可用仪式" if "ritual" in scopes else "；".join(row["ritual_blockers"]["法师"])
            lines.append(f"{row['name']}（{status}）")
        reply="书中带仪式标签的法术无需准备："+ "、".join(lines)+"。" if lines else "你的法师法术书里尚未记录带仪式标签的法术。"
    else:
        pool=characters.spells_for(rules_build.book_view(card,"法师"))
        entries=sorted(((pool[name],name) for name in book["spells"] if pool.get(name,0)>0),key=lambda row:row[0])
        lines=[f"{card['name']}的法术书共记录 {len(entries)} 个法术。"]
        if unprepared:
            entries=[(rank,name) for rank,name in entries if name not in book["prepared"]]
            lines=[f"{card['name']}的法术书中有 {len(entries)} 个法术今天尚未准备。"]
        for rank in sorted({rank for rank,_ in entries}):
            spells=[name+("（已准备）" if name in book["prepared"] else "（未准备）")
                    for level,name in entries if level==rank]
            lines.append(f"{rank} 环："+ "、".join(spells)+"。")
        reply="\n".join(lines)
    proof={"id":source["id"],"title":source["title"],"quote":source["text"].split("\n",2)[2].strip()}
    return {"state":state,"world":world,"sources":[source],"evidence":[proof],"outcomes":[],
            "plan":{"citations":[source["id"]]},"fixed_reply":reply}


def prepared_list(text,state,world):
    match=re.fullmatch(r"(?:请问|看看|查看)?我?(?:的)?(?:今天|今日|现在|当前)?(?:的)?"
                       rf"(?:({PREPARERS})(?:的|职业的)?)?"
                       r"(?:准备了哪些法术|有哪些已准备的法术|准备法术清单|准备法术列表)[？?。！!]*",text.strip())
    card=state["party"].get("hero")
    if not match:return None
    if not card:return unfinished_spell_list(state,world)
    requested=match[1]
    lines=[]
    sources=[]
    proofs=[]
    for job,book in card.get("spellbooks",{}).items():
        if job not in rules_build.PREPARATION_SOURCES or requested and requested!=job:continue
        limit=rules_build.preparation_limit(rules_build.book_view(card,job))
        if not limit:continue
        automatic=book.get("domain_spells",{})
        chosen=[name for name in book["prepared"] if name not in automatic]
        line=f"{job}今日自选 {len(chosen)}/{limit} 项："+("、".join(chosen) or "无")+"。"
        if automatic:line+="始终准备："+ "、".join(automatic)+"。"
        lines.append(line)
        source,proof=rules_build.preparation_source(card,{"class":job})
        sources.append(source)
        proofs.append(proof)
    return {"state":state,"world":world,"sources":sources,"evidence":proofs,"outcomes":[],
            "plan":{"citations":[s["id"] for s in sources]},
            "fixed_reply":"\n".join(lines) or f"{card['name']}目前没有{requested or ''}每日准备法术清单。"}


def checkpoint(text,state,world,recent):
    match=REQUEST.fullmatch(text.strip())
    choice=re.fullmatch(rf"(?:用|选|选择|以)?({PREPARERS})(?:的|身份)?[。！!]?",text.strip()) if not match else None
    card=state["party"].get("hero")
    if not (match or choice) or not card or not quiet_scene(state,world,recent):return None
    jobs=[job for job in card.get("class_levels",{card["class"]:card["level"]}) if job in rules_build.PREPARATION_SOURCES]
    prompt=f"{card['name']}这次要更换哪个职业的准备清单？可以回复「"+"」或「".join(jobs)+"」。"
    if choice:
        if (len(recent)<2 or recent[-1].get("role")!="assistant" or recent[-1].get("text")!=prompt
                or recent[-2].get("role")!="user" or choice[1] not in jobs):return None
        text=recent[-2]["text"]
        match=REQUEST.fullmatch(text.strip())
        if not match:return None
    job=choice[1] if choice else match["job"] or match["as_job"]
    requested=match["list"]
    chosen=spell_names(requested)
    if not job:
        if len(jobs)>1 and chosen:
            return {"state":state,"world":world,"sources":[],"recall":"","evidence":[],"outcomes":[],"plan":{},"fixed_reply":prompt}
        if len(jobs)!=1:return None
        job=jobs[0]
    if job not in jobs:
        return {"state":state,"world":world,"sources":[],"recall":"","evidence":[],"outcomes":[],"plan":{},
                "fixed_reply":f"{card['name']}的角色卡没有{job}职业等级，无法更换该职业的准备法术。"}
    if requested=="领域法术" and job=="牧师" and card["spellbooks"][job]["domain_spells"] and "只准备领域法术" in text:
        chosen=[]
    elif not chosen:return None
    op={"op":"prepare","actor":"hero","class":job,"prepared":chosen}
    source,citation=rules_build.preparation_source(card,op)
    base={"state":state,"sources":[source],"recall":"","evidence":[citation]}
    try:out=transactions.apply(state,[op],[source],user_request=text)
    except ValueError as error:
        return {**base,"world":world,"outcomes":[],"plan":{},"fixed_reply":str(error)}
    view=state["party"]["hero"]["spellbooks"][job]
    note="\n".join(out)+" 今日自选准备法术："+("、".join(view["prepared"]) or "无")+"。"
    pool=characters.spells_for(rules_build.book_view(state["party"]["hero"],job))
    cantrips=[s for s in view["spells"] if pool.get(s)==0]
    if cantrips:note+=" 你仍会的戏法："+ "、".join(cantrips)+"。"
    if view["domain_spells"]:note+=" 始终准备的法术："+ "、".join(view["domain_spells"])+"。"
    scene={"observations":note,"location":world["location"],"minutes":0,"canonical_scene":True,
           "trail_witnesses":{"hero":card["id"]},"memories":[]}
    return {**base,"plan":{"ops":[op],"verified":[citation],"citations":[source["id"]],"road_scene":scene},
            "outcomes":out,"rolls":[]}
