from engine import characters
from engine import checks
from books import catalog as rules_catalog
from contextlib import closing
from functools import lru_cache
import re
import sqlite3
from books import library
from books.catalog import BACKGROUND, BACKGROUND_ALIAS, BG_VARIANTS, CLASS, RACE
from books.catalog import spell_details


QUICK_SPELLS = {
    "吟游诗人": "舞光术 恶言相加 魅惑人类 侦测魔法 治愈真言 雷鸣波",
    "术士": "光亮术 魔法伎俩 冷冻射线 电爪 护盾术 魔法飞弹",
    "邪术师": "魔能爆 冻寒之触 魅惑人类 巫术箭",
    "法师": "光亮术 法师之手 冷冻射线 燃烧之手 魅惑人类 羽落术 法师护甲 魔法飞弹 睡眠术",
}

DWARF_TOOLS=["铁匠工具","酿酒工具","泥瓦匠工具"]

FEAT_PARAMETERS={"巨人打击":{"strike":1},"金属龙赋礼":{"ability":1},"符文塑形者":{"ability":1},"元素导师":{"element":1},"语言学家":{"languages":3},"武器大师":{"weapons":4},
                 "熟习":{"proficiencies":3},"魔法学徒":{"spell_class":1,"cantrips":2,"spell":1},
                 "仪式施法者":{"spell_class":1,"rituals":2},"法术射手":{"spell_class":1,"cantrips":1},
                 "战技专家":{"maneuvers":2}}

@lru_cache(maxsize=64)
def casting_score(race,job):
    preview=checks.initial()
    characters.create(preview,{"name":"目录","race":race,"class":job,"background":"士兵"},[])
    card=preview["party"]["hero"]
    return card["abilities"][rules_catalog.CASTER[job]]

def default_prepared(race,job,scores=None):
    casting=casting_score(race,job)
    if scores:casting+=scores[rules_catalog.CASTER[job]]-15
    return max(1,int(job!="奇械师")+(casting-10)//2)

def equipment_groups(job):
    return ["+".join(characters.GEAR_DEFAULT.get(t,t) for t in group.split("|")[0].split("+")) for group in rules_catalog.START[job].split(",")]

@lru_cache(maxsize=2)
def _sources(signature):
    from engine.rules_paths import LAND,OATH
    result={}
    races={"变体人类特质":"变体人类","黑暗精灵":"卓尔"}
    subclasses={name for _,names in rules_catalog.SUBCLASS.values() for name in names.split()}
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT id,name,start,trail FROM records WHERE kind='phb' AND start BETWEEN 17 AND 143 ORDER BY rowid")
        for sid,title,page,trail in rows:
            bare=re.split(r"[A-Za-z]",title,maxsplit=1)[0].strip()
            if 17<=page<=44 and bare.endswith("特质") and bare[:-2] in RACE:
                result["race",bare[:-2]]=sid
            elif 17<=page<=44 and races.get(bare,bare) in RACE:
                result.setdefault(("race",races.get(bare,bare)),sid)
            elif 45<=page<=121 and bare in subclasses:
                result["subclass",bare]=sid
            elif bare.endswith("领域法术") and bare[:-2] in characters.DOMAIN:
                result["domain_spells",bare[:-2]]=sid
            elif page==68 and bare in LAND:
                result["domain_spells",bare]=sid
            elif bare.endswith("圣誓法术") and bare[:-4]+"之誓" in OATH:
                result["domain_spells",bare[:-4]+"之誓"]=sid
            elif 45<=page<=121 and bare=="快速建卡":
                job=next((j for j in CLASS if any(re.split(r"[A-Za-z]",t,maxsplit=1)[0].strip()==j for t in trail.split(" › "))),None)
                if job:result["class",job]=sid
            elif 124<=page<=143:
                label=bare.split("：")[-1] if bare.startswith("变体") else bare
                label=BACKGROUND_ALIAS.get(label,label)
                if label in {*BACKGROUND,*BG_VARIANTS,*BACKGROUND_ALIAS}:result["background",label]=sid
    result.update(rules_catalog.supplements.SOURCES)
    return result

def creation_source(category,name):
    library.prepare()
    from books.supplements import SOURCES
    if sid:=SOURCES.get((category,name)):return library.read(sid)
    if category=="race" and name in ("敦实半身人","半兽人"):
        return library.read("phb:p28" if name=="敦实半身人" else "phb:p41")
    return library.read(_sources(library._ready)[category,name])

STARTING_EQUIPMENT_REFS={
    "野蛮人":"phb:r48-0","吟游诗人":"phb:r52-1006","牧师":"phb:r57-1346",
    "德鲁伊":"phb:r66-0","战士":"phb:r72-0","武僧":"phb:r77-1389",
    "圣武士":"phb:r84-214","游侠":"phb:r90-1281","游荡者":"phb:r96-0",
    "术士":"phb:r101-0","邪术师":"phb:r107-77","法师":"phb:r114-0",
}

CLASS_PROFICIENCY_REFS={
    "野蛮人":"phb:r47-986","吟游诗人":"phb:r52-933","牧师":"phb:r57-1270",
    "德鲁伊":"phb:r65-1588","战士":"phb:r71-1028","武僧":"phb:r77-1302",
    "圣武士":"phb:r84-131","游侠":"phb:r90-1190","游荡者":"phb:r95-1073",
    "术士":"phb:r100-1714","邪术师":"phb:r107-0","法师":"phb:r113-1582",
}

PARENTS={
    "丘陵矮人":"矮人","山地矮人":"矮人","高等精灵":"精灵","木精灵":"精灵","卓尔":"精灵",
    "轻足半身人":"半身人","敦实半身人":"半身人","变体人类":"人类","森林侏儒":"侏儒","岩侏儒":"侏儒",
}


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
