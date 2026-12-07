from books.identity_index import HEADER, excerpt, records, reference, scoped, under
"""Read-only identity lists from a particular character and their printed rules."""
from collections import Counter
from contextlib import closing
from functools import lru_cache
import re
import sqlite3
import unicodedata

from dm import build_facts
from dm import feature_rules
from books import library, supplements
from engine import rules_build
from engine import rules_dmg_options as dmg
from books.catalog import BG_VARIANTS, RACE, SUBCLASS
from engine.rules_paths import PATHS, PATH_LEVELS


SUB=r"(?:子职业|子职|子职业分支|职业分支)"
TOPICS={
    "background":r"(?:背景特[性征](?:现在|目前)?(?:是什么|有哪些|有什么|是哪些)?|背景(?:现在|目前)?(?:有|提供|赋予)(?:什么|哪些)特[性征]|(?:有|拥有)(?:什么|哪些)背景特[性征])",
    "race":r"(?:种族特[质性](?:现在|目前)?(?:有哪些|有什么|是什么|是哪些)?|种族(?:现在|目前)?(?:有|提供|赋予)(?:什么|哪些)特[质性]|(?:有|拥有)(?:什么|哪些)种族特[质性])",
    "subclass":rf"(?:{SUB}(?:特性|能力)(?:现在|目前)?(?:有哪些|有什么|是什么|是哪些)?|{SUB}(?:现在|目前|当前)?(?:有|已获得|已解锁|解锁了|获得了)(?:哪些|什么)(?:特性|能力)|(?:有|已经解锁|已解锁|获得了)(?:哪些|什么){SUB}(?:特性|能力))",
}
PREFIX=r"(?:查规则[：:]\s*)?(?:请问|请列出|列出|查看|看看)?(?:一下)?(?P<who>我的同伴|同伴|主角|我)(?:的角色卡上|角色卡上|角色卡的|的)?(?:现在|目前|当前)?"
SUFFIX=r"(?:呢|呀)?[？?。]?\s*"
RACE_PAGES={"丘陵矮人":(20,),"山地矮人":(20,),"木精灵":(24,23),"高等精灵":(24,23),"卓尔":(24,23),
            "轻足半身人":(28,),"敦实半身人":(28,),"人类":(31,),"变体人类":(31,),"龙裔":(34,),
            "森林侏儒":(37,),"岩侏儒":(37,),"半精灵":(39,),"半兽人":(41,),"提夫林":(43,)}
ABILITY_SECTIONS={"丘陵矮人":((20,0),(20,1)),"山地矮人":((20,0),(20,2)),
                 "高等精灵":((23,0),(24,0)),"木精灵":((23,0),(24,1)),"卓尔":((23,0),(24,0)),
                 "轻足半身人":((28,0),(28,1)),"敦实半身人":((28,0),(28,2)),"人类":((31,0),),"变体人类":((31,1),),
                 "龙裔":((34,0),),"森林侏儒":((36,0),(37,0)),"岩侏儒":((36,0),(37,1)),
                 "半精灵":((39,0),),"半兽人":((41,0),),"提夫林":((43,0),),"雅灵":((23,0),)}
ALIASES={"天生幻术":"自然幻术师","与小型野兽交谈":"小型野兽交谈","龙族先祖":"龙族血统","自选技能":"技能","矮人工艺":"工具熟练项"}
ATTR=dict(zip(("str","dex","con","int","wis","cha"),"力量 敏捷 体质 智力 感知 魅力".split()))












def background(card):
    bg=card.get("background","")
    custom=card.get("custom_background",{})
    origin=custom.get("feature_from") or BG_VARIANTS.get(bg,bg)
    feature=card.get("background_feature") or ({"骑士":"家仆","海盗":"恶名"}.get(bg) if not custom else None) or rules_build.BG_FEATURE.get(origin)
    if not feature:return f"{card['name']}的角色卡尚未记录背景特性。",[]
    hits=scoped(feature,BG_VARIANTS.get(origin,origin))
    if len(hits)!=1:return f"{card['name']}的{bg}背景记录了「{feature}」。现有资料尚未定位到相应条文。",[]
    hit=hits[0]
    body=hit["text"].splitlines()[2:]
    while body and not re.search(r"[\u3400-\u9fff]",body[0]):body=body[1:]
    quote=excerpt(body)
    sentences=re.findall(r"[^。！？]+[。！？]","".join(quote.splitlines()))
    if feature in {"恶名","家仆"} and len(sentences)>1:sentences=sentences[1:]
    description="".join(sentences[:2])
    origin_label=f"（取自{origin}）" if custom and origin!=bg else ""
    return f"{card['name']}的{bg}背景特性是「{feature}」{origin_label}。{description} [1]",[reference(hit,quote)]


SUBRACIAL={"丘陵矮人":{"矮人刚毅"},"山地矮人":{"矮人护甲训练"},
           "木精灵":{"精灵武器训练","轻捷步伐","野性面具"},"高等精灵":{"精灵武器训练","戏法","额外语言"},
           "卓尔":{"增强黑暗视觉","日照敏感","卓尔魔法","卓尔武器训练"},"轻足半身人":{"天生善匿"},
           "敦实半身人":{"敦实体魄"},"森林侏儒":{"天生幻术","与小型野兽交谈"},"岩侏儒":{"工匠学识","修补匠"}}
NATIVE={"矮人":"矮人语","精灵":"精灵语","雅灵":"精灵语","半精灵":"精灵语","半身人":"半身人语","侏儒":"侏儒语",
        "龙裔":"龙语","半兽人":"兽人语","提夫林":"炼狱语","阿斯莫":"天界语"}


@lru_cache(maxsize=200)
def _trait_source(signature,race,name):
    label=ALIASES.get(name,name)
    if race in {"人类","变体人类"} and label=="额外语言":label="语言"
    pages=RACE_PAGES.get(race,())
    if race=="雅灵" and name in {"黑暗视觉","敏锐感官","精类血统","出神","语言","速度","体型"}:pages=(23,24)
    for page in pages:
        hit=library.read(f"phb:p{page}")
        occ=1 if (race=="木精灵" and label=="精灵武器训练") or label=="龙族血统" else 0
        ref=under(hit,label,occ)
        if not ref and label=="语言":
            lines=hit["text"].splitlines()
            start=next((i for i,line in enumerate(lines) if re.match(r"^语言(?: language。|。你能够)",line)),None)
            if start is not None:ref=reference(hit,excerpt(lines[start:]))
        if ref:return ref
    if race in dmg.RACES:
        hit=library.read(dmg.ANCHORS[race][0])
        return under(hit,label) or reference(hit,excerpt(hit["text"].splitlines()[1:]))


def racial_profile(card):
    race=card.get("race","")
    allowed=(rules_build.TRAITS.get(race) or dmg.TRAITS.get(race,"")).split()
    if card.get("race_source"):
        hit=library.read(card["race_source"])
        if hit:
            lines=hit["text"].splitlines()
            def source(name):
                line=next((v for v in lines if name in v and v.strip()),None)
                return reference(hit,line) if line else None
            return {"race":race,"traits":[{"name":n,"origin":race,"source":source(n)} for n in card["traits"]],
                    "native_languages":["通用语",*(["半身人语"] if race=="鬼智半身人" else [])],"languages":card.get("languages",[]),
                    "ability_bonuses":[f"{ATTR[k]} +{v}" for k,v in card["ability_generation"]["racial"].items() if v]}
    if not allowed:return {}
    library.prepare()
    base=feature_rules.RACE_GROUPS.get(race,race)
    names=[n for n in card.get("traits",allowed) if n in allowed]
    if base=="矮人" and names:names.append("矮人工艺")
    rows=[{"name":n,"origin":race if n in SUBRACIAL.get(race,()) or race=="变体人类" else base,
           "source":_trait_source(library._ready,race,n)} for n in names]
    choices=card.get("choices",{})
    chosen={"矮人工艺":choices.get("矮人工艺"),"自选技能":choices.get("种族技能"),
            "多才多艺":choices.get("种族技能"),"龙族先祖":choices.get("龙族先祖"),
            "专长":card.get("feats",[])[:1]}
    if race=="高等精灵":chosen["戏法"]=list(card.get("racial_spells",{}))
    for row in rows:
        value=chosen.get(row["name"])
        if value:row["selection"]="、".join(value) if isinstance(value,list) else value
    languages=card.get("languages",[])
    native=[n for n in ("通用语",NATIVE.get(base)) if n and n in languages]
    result={"race":race,"traits":rows,"native_languages":native,"languages":list(languages),
            "language_source":_trait_source(library._ready,race,"语言")}
    if data:=card.get("creation_languages"):
        result["language_selection"]={"selected":[v for v in data["selected"] if v in languages],
                                     "racial_count":data["racial_count"],"background_count":data["background_count"],
                                     "background":card.get("background","")}
    if lineage:=choices.get("种族属性加值"):
        result["ability_choices"]=[ATTR[k]+" +1" for k in lineage if k in ATTR]
    bonuses=Counter((dmg.RACES[race] if race in dmg.RACES and not card.get("race_source") else RACE.get(race,"")).split()+list(choices.get("种族属性加值",[])))
    result["ability_bonuses"]=[f"{ATTR[k]} +{v}" for k,v in bonuses.items() if k in ATTR]
    return result


def ability_references(race):
    refs=[]
    for page,pos in ABILITY_SECTIONS.get(race,()):
        label="属性值提升" if race=="卓尔" and page==24 else "属性值加成"
        refs.append(under(library.read(f"phb:p{page}"),label,pos))
    if race in dmg.RACES:
        refs.append(under(library.read(dmg.ANCHORS[race][0]),"属性值加成"))
    return refs


def racial(card):
    race=card.get("race","")
    profile=racial_profile(card)
    refs=[];rows=[]
    for trait in profile.get("traits",[]):
        ref=trait["source"]
        if ref:refs.append(ref)
        rows.append(trait["name"]+(f" [{len(refs)}]" if ref else "（角色卡记录）"))
    choices=card.get("choices",{})
    detail=[]
    bonuses=Counter((dmg.RACES[race] if race in dmg.RACES and not card.get("race_source") else RACE.get(race,"")).split()+list(choices.get("种族属性加值",[])))
    if bonuses:
        pointers=[]
        if card.get("race_source"):
            bonuses=Counter({k:v for k,v in card["ability_generation"]["racial"].items() if v})
            hit=library.read(card["race_source"])
            line=next((s for s in hit["text"].splitlines() if "**属性值:" in s),None)
            references=[reference(hit,line)] if line else []
        else:references=ability_references(race)
        for ref in references:
            if ref:
                refs.append(ref)
                pointers.append(f"[{len(refs)}]")
        detail.append("种族属性加值为"+"、".join(f"{ATTR[k]} +{v}" for k,v in bonuses.items() if k in ATTR)+" "+" ".join(pointers))
    for field in ("种族技能","矮人工艺","龙族先祖"):
        value=choices.get(field)
        if value:detail.append(field+"选了"+("、".join(value) if isinstance(value,list) else value))
    if race=="变体人类" and card.get("feats"):detail.append("首级专长为"+card["feats"][0])
    if card.get("racial_spells"):detail.append("目前已获得的种族法术为"+"、".join(card["racial_spells"]))
    if profile.get("native_languages"):
        pointer=""
        if ref:=profile.get("language_source"):
            refs.append(ref);pointer=f" [{len(refs)}]"
        detail.append("种族固定语言为"+"、".join(profile["native_languages"])+pointer)
    answer=f"{card['name']}的种族是{race}。"+("当前种族特质有"+"、".join(rows)+"。" if rows else "角色卡尚未登记种族特质。")
    if detail:answer+="\n\n"+"。".join(detail)+"。"
    return answer,refs


def subclass_ref(branch,feature):
    if sid:=supplements.SOURCES.get(("subclass",branch)):
        hit=library.read(sid)
        line=next((s for s in hit["text"].splitlines() if s.startswith("***等级 ") and feature in s),None)
        if line:return reference(hit,line)
    if branch in dmg.SUBCLASSES:
        sid=dmg.FEATURE_REF.get(feature)
        hit=library.read(sid) if sid else None
        if not hit:return None
        return under(hit,feature) or reference(hit,excerpt(hit["text"].splitlines()[2:]))
    hits=scoped(feature,branch)
    # Two identically headed entries can be a feature and its roll/table. The
    # actual feature starts with the level at which the character gains it.
    if len(hits)>1:
        hits=[h for h in hits if re.search(r"第\s*1\s*级",re.sub(r"\n","",h["text"])[:125])]
    if len(hits)==1:
        quote=excerpt(hits[0]["text"].splitlines()[2:])
        if quote:return reference(hits[0],quote)
    if branch in {"奉献之誓","古贤之誓","复仇之誓"}:
        for hit in scoped("引导神力",branch):
            ref=under(hit,feature)
            if ref:return ref
    if feature=="神圣打击" and branch in {"风暴领域","战争领域"}:
        return under(library.read("phb:p"+("62" if branch=="风暴领域" else "63")),feature,1)
    return None


def subclasses(card):
    levels=card.get("class_levels") or {card["class"]:card["level"]}
    branches=card.get("subclasses",{})
    refs=[];rows=[]
    for job,level in levels.items():
        branch=branches.get(job,card.get("subclass","") if job==card.get("class") else "")
        if not branch:
            if job in SUBCLASS:
                granted=SUBCLASS[job][0]
                found=(build_facts.answer(job+"几级选择子职业？") or ("",[]))[1]
                refs.extend(found)
                rows.append(f"{job} {level} 级，角色卡尚未选定子职。该职业在 {granted} 级选择分支。 [{len(refs)}]")
            continue
        levels_and_names=dmg.PATHS.get(branch)
        if branch in supplements.FEATURES:
            levels_and_names={}
            for n,name in supplements.FEATURES[branch]:
                levels_and_names.setdefault(n,[]).append(name)
        if levels_and_names is None:
            levels_and_names={n:v.split() for n,v in zip(PATH_LEVELS.get(job,()),PATHS.get(branch,"").split("|"))}
        stored=card.get("subclass_features",{}).get(job)
        items=[]
        for n,names in levels_and_names.items():
            if n>level:continue
            for name in names:
                if stored is not None and name not in stored:continue
                ref=subclass_ref(branch,name)
                if ref:refs.append(ref)
                annotation=f" [{len(refs)}]" if ref else "（角色卡记录）"
                picks=card.get("choices",{}).get(name)
                selection="（"+"、".join(picks)+"）" if isinstance(picks,list) and picks else ""
                items.append(f"{n} 级 {name}{selection}{annotation}")
        rows.append(f"{job} {level} 级 · {branch}\n"+("、".join(items) if items else "当前等级尚未登记分支特性。"))
    return f"{card['name']}当前的子职特性\n\n"+"\n\n".join(rows),refs


OATH_TABLE={"奉献之誓":"phb:r86-339","古贤之誓":"phb:r87-250","复仇之誓":"phb:r88-387","破誓者":"dmg:r74-1854"}


def oath_spell_row(branch,level):
    hit=library.read(OATH_TABLE[branch])
    row=re.search(rf"^{level}(?:rd|th) [^\n]+(?:\n(?!\d+(?:rd|th) )[^\n]+)*",hit["text"],re.M)
    if row:
        names=re.findall(r"[\u3400-\u9fff]+",unicodedata.normalize("NFKC",row[0]))
        return "、".join(names),reference(hit,row[0])


def sheet_answer(text,state):
    if not isinstance(text,str) or len(text)>55:return None
    spells=re.fullmatch(r"(奉献之誓|古贤之誓|复仇之誓|破誓者)(?:在|到)?第?(3|5|9|13|17)级(?:有哪些|获得哪些|获得什么)(?:圣誓|誓言)法术[？?。]?",text.strip())
    if spells and (found:=oath_spell_row(spells[1],int(spells[2]))):
        names,ref=found
        return f"{spells[1]}在圣武士 {spells[2]} 级获得的誓言法术是{names} [1]。",[ref]
    styles=re.fullmatch(PREFIX+r"(?:战斗风格(?:有哪些|是什么)|有哪些战斗风格)"+SUFFIX,text.strip())
    if styles:
        role="companion" if "同伴" in styles["who"] else "hero"
        card=state.get("party",{}).get(role)
        if not card:return "这个角色位置尚未建卡。",[]
        known=rules_build.fighting_styles(card)
        if not known:return f"{card['name']}当前没有登记战斗风格。",[]
        entries=rules_build.FIGHTER_STYLE_REFS
        lines=[];refs=[]
        for name in known:
            if name not in entries:return None
            hit=library.read(entries[name])
            if not hit:return None
            proof=reference(hit,excerpt(hit["text"].splitlines()[2:]))
            refs.append(proof)
            lines.append(f"{name} [{len(refs)}]："+proof["quote"].replace("\n",""))
        return f"{card['name']}目前掌握的战斗风格\n"+"\n".join(lines),refs
    preview=re.fullmatch(r"(?:请问)?([\u3400-\u9fff]+?)(?:在|到)?第?(\d{1,2})级(?:能获得|获得|解锁)(?:什么|哪些)(?:能力|特性)[？?。]?",text.strip())
    if preview:
        branch,level=preview[1],int(preview[2])
        if branch in dmg.PATHS:
            features=dmg.PATHS[branch].get(level,())
        else:
            job=next((job for job,(_,names) in SUBCLASS.items() if branch in names.split()),None)
            if not job:return None
            features=dict(zip(PATH_LEVELS[job],PATHS[branch].split("|"))).get(level,"").split()
        if features:
            refs=[subclass_ref(branch,name) for name in features]
            if all(refs):
                items=[f"{name} [{i}]" for i,name in enumerate(features,1)]
                if branch in OATH_TABLE and level==3:
                    names,table=oath_spell_row(branch,level)
                    refs.append(table)
                    spell_item=f"誓言法术（{names}） [{len(refs)}]"
                    if features[0]=="圣誓法术":items[0]=f"圣誓法术 [{1}]（{names} [{len(refs)}]）"
                    else:items.append(spell_item)
                    channel=library.read(refs[len(features)-1]["id"])
                    intro=channel["text"].splitlines()[2:]
                    quote="\n".join(intro).split("。",1)[0]+"。"
                    if "第 3 级" in quote:
                        refs.append(reference(channel,quote))
                        return f"{branch}在圣武士 3 级获得"+"、".join(items)+f"。两种引导神力选项均在此级解锁 [{len(refs)}]。",refs
                return f"{branch}在职业等级 {level} 级获得的分支特性有"+"、".join(items)+"。",refs
    vision=re.fullmatch(r"(?:请问)?(?:建卡时)?([\u3400-\u9fff]+?)(?:天生有黑暗视觉吗|有黑暗视觉吗|的黑暗视觉(?:有多远|是多少尺|能看多远)|在黑暗(?:中|里)能(?:看见|分辨)颜色吗)[？?。]?",text.strip())
    if vision and (vision[1] in RACE or vision[1] in dmg.RACES):
        race=vision[1]
        library.prepare()
        base=_trait_source(library._ready,race,"黑暗视觉")
        if base and base["quote"].startswith("黑暗视觉 "):
            refs=[base]
            if race=="卓尔":refs.append(_trait_source(library._ready,race,"增强黑暗视觉"))
            distance=re.search(r"(\d+)\s*尺",refs[-1]["quote"]) if refs[-1] else None
            if distance and "无法在黑暗中分辨颜色" in base["quote"].replace("\n",""):
                return (f"{race}的黑暗视觉范围是 {distance[1]} 尺 [{len(refs)}]。在这个范围内，微光视为明亮，黑暗视为微光。在黑暗中只能看见灰度，无法分辨颜色 [1]。",refs)
        traits={"人类":["phb:r31-1860"],"变体人类":["phb:r31-1860","phb:r31-2220"],"龙裔":["phb:r34-459"],
                "轻足半身人":["phb:r28-0","phb:r28-622"],"敦实半身人":["phb:r28-0","phb:r28-569"]}
        if race in traits:
            hits=[library.read(sid) for sid in traits[race]]
            refs=[reference(hit,excerpt(hit["text"].splitlines()[2:])) for hit in hits]
            return race+"的建卡种族特质没有赋予黑暗视觉。"+" ".join(f"[{i}]" for i in range(1,len(refs)+1)),refs
    speed=re.fullmatch(r"(?:请问)?(?:建卡时)?([\u3400-\u9fff]+?)(?:的)?(?:基础|初始)?(?:步行|移动)?速度(?:是多少|多少尺|是几尺)[？?。]?",text.strip())
    armor=re.fullmatch(r"(?:请问)?(丘陵矮人|山地矮人|矮人)穿(?:上|着)?重甲(?:会减速吗|会变慢吗|会降低速度吗)[？?。]?",text.strip())
    size=re.fullmatch(r"(?:请问)?(?:建卡时)?([\u3400-\u9fff]+?)(?:的体型是什么|的体型是多大|是什么体型|属于什么体型|是(?:小型|中型|大型)(?:生物|体型)?吗)[？?。]?",text.strip())
    parent_size={"矮人":"丘陵矮人","半身人":"轻足半身人","侏儒":"森林侏儒","精灵":"高等精灵"}
    movement_or_size=armor or speed or size
    if movement_or_size:
        race=movement_or_size[1]
        source_race=parent_size.get(race,race) if size or armor else race
    if movement_or_size and (source_race in RACE or source_race in dmg.RACES):
        library.prepare()
        label="体型" if size else "轻捷步伐" if race=="木精灵" else "速度"
        ref=_trait_source(library._ready,source_race,label)
        if ref and ref["quote"].startswith(label+" "):
            grant=ref["quote"].replace("\n","").split("。",1)[1].strip()
            return race+"："+grant+" [1]",[ref]
    languages=re.fullmatch(r"(?:请问)?(?:建卡时)?([\u3400-\u9fff]+?)(?:在建卡时|建卡时|天生|初始)?(?:会说哪些语言|会哪些语言|掌握哪些语言|能自选几门语言|的种族语言有哪些)[？?。]?",text.strip())
    if languages and (languages[1] in RACE or languages[1] in dmg.RACES):
        race=languages[1]
        library.prepare()
        refs=[_trait_source(library._ready,race,"语言")]
        if race=="高等精灵":refs.append(_trait_source(library._ready,race,"额外语言"))
        if all(refs):
            grants=[r["quote"].replace("\n","").split("。")[1] for r in refs]
            lines=[sentence+f" [{i}]。" for i,sentence in enumerate(grants,1)]
            if not any("自选" in sentence for sentence in grants):lines.append("该种族没有额外的自选语言名额。")
            return race+"的建卡种族语言如下。\n"+"\n".join(lines),refs
    bonus=re.fullmatch(r"(?:请问)?(?:建卡时)?([\u3400-\u9fff]+?)(?:的)?(?:种族)?属性(?:值)?(?:加值|加成)(?:是(?:什么|多少)|有哪些)?[？?。]?",text.strip())
    if bonus and (bonus[1] in RACE or bonus[1] in dmg.RACES):
        race=bonus[1]
        refs=ability_references(race)
        if refs and all(refs):
            lines=[]
            for i,ref in enumerate(refs,1):
                quote=ref["quote"].replace("\n","").split("Increase。",1)[-1].split("年龄。",1)[0]
                lines.append(quote.rstrip("。")+f" [{i}]。")
            return race+"的建卡属性加值如下。\n"+"\n".join(lines),refs
    for topic,pattern in TOPICS.items():
        m=re.fullmatch(PREFIX+pattern+SUFFIX,text.strip())
        if not m:continue
        who="companion" if "同伴" in m["who"] else "hero"
        card=state.get("party",{}).get(who)
        if not card:return ("还没有"+("同伴" if who=="companion" else "主角")+"角色卡可以查询。",[])
        return {"background":background,"race":racial,"subclass":subclasses}[topic](card)
    return None
