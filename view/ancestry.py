from books.identity_index import excerpt, reference, under
from collections import Counter
from functools import lru_cache
import re
from books import library
from engine import rules_build
from engine import rules_dmg_options as dmg
from books.catalog import RACE


RACE_PAGES={"丘陵矮人":(20,),"山地矮人":(20,),"木精灵":(24,23),"高等精灵":(24,23),"卓尔":(24,23),
            "轻足半身人":(28,),"敦实半身人":(28,),"人类":(31,),"变体人类":(31,),"龙裔":(34,),
            "森林侏儒":(37,),"岩侏儒":(37,),"半精灵":(39,),"半兽人":(41,),"提夫林":(43,)}

ALIASES={"天生幻术":"自然幻术师","与小型野兽交谈":"小型野兽交谈","龙族先祖":"龙族血统","自选技能":"技能","矮人工艺":"工具熟练项"}

ATTR=dict(zip(("str","dex","con","int","wis","cha"),"力量 敏捷 体质 智力 感知 魅力".split()))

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
    from engine.feature_catalog import RACE_GROUPS
    base=RACE_GROUPS.get(race,race)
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
