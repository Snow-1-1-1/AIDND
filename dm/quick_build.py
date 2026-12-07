from engine.languages import STANDARD_LANGUAGES
"""Build a single PHB character from the player's explicit, complete selections."""
from engine import ability_generation
from engine import characters
from engine import checks
from engine import rules_build
from books import catalog as rules_catalog
from engine import transactions
from contextlib import closing
from functools import lru_cache
import re
import sqlite3

from books import library
from dm import handbook_service as handbook
from dm.heritage_facts import PARENTS
from engine import custom_background
from books.catalog import BACKGROUND, BACKGROUND_ALIAS, BG_VARIANTS, CLASS, RACE, RACE_ALIAS


def choices(options):
    return "(?:"+"|".join(re.escape(n) for n in sorted(options,key=len,reverse=True))+")"


REQUEST=re.compile(
    r"\s*(?:请)?为(?P<role>主角|同伴)(?:(?P<corner>「)|“)(?P<name>[^「」“”\r\n]{1,60})(?(corner)」|”)建卡[：:]\s*"
    r"种族(?:为|是)?\s*(?P<race>"+choices({*RACE,*RACE_ALIAS})+r")\s*[，,]\s*"
    r"职业(?:为|是)?\s*(?P<job>"+choices(CLASS)+r")\s*[，,]\s*"
    r"背景(?:为|是)?\s*(?P<bg>"+choices([*BACKGROUND,*BG_VARIANTS,*BACKGROUND_ALIAS])+r")\s*[。，,；;]\s*"
    r"(?:(?P<picks>(?:「[^「」\n]{1,250}」|[^「」。！？?！\n])+(?:。(?:「[^「」\n]{1,250}」|[^「」。！？?！\n])+)*)。(?:(?P<exact>保留以上自选)[，,])?)?"
    r"其余按(?:《玩家手册》|手册)快速建卡[。！!]?\s*"
)
NAME=re.compile(r"[\w\u3400-\u9fff·•．. '’\-]{1,60}")
QUICK_SPELLS = {
    "吟游诗人": "舞光术 恶言相加 魅惑人类 侦测魔法 治愈真言 雷鸣波",
    "术士": "光亮术 魔法伎俩 冷冻射线 电爪 护盾术 魔法飞弹",
    "邪术师": "魔能爆 冻寒之触 魅惑人类 巫术箭",
    "法师": "光亮术 法师之手 冷冻射线 燃烧之手 魅惑人类 羽落术 法师护甲 魔法飞弹 睡眠术",
}

PICK_LABELS = {"知识祝福技能":"knowledge_skills","知识祝福语言":"knowledge_languages","职业技能":"skills", "职业戏法":"cantrips", "已知一环法术":"known","背景起始工具":"background_gear",
               "法术书一环法术":"book", "今日准备":"prepared", "子职":"subclass",
               "标准数组属性":"array", "27点购点属性":"point_buy", "起始装备":"equipment", "额外语言":"languages",
               "种族体型":"size","种族加值":"race_abilities","种族技能":"race_skills","种族戏法":"racial_spell","龙族先祖":"ancestry",
               "矮人工艺":"dwarf_tool","首级专长":"feat","专长属性":"feat_ability","专长元素":"feat_element",
               "专长施法职业":"feat_spell_class","专长戏法":"feat_cantrips","专长仪式":"feat_rituals",
               "专长一环法术":"feat_spell","专长语言":"feat_languages","专长熟练项":"feat_proficiencies",
               "巨人打击类型":"feat_strike","专长武器":"feat_weapons","专长战技":"feat_maneuvers"}
ABILITY_KEYS=dict(zip("力量 敏捷 体质 智力 感知 魅力".split(),rules_catalog.ABILITIES))
PICK_LABELS["掷骰属性"]="rolled"
BACKGROUND_ITEM_FIELDS = {
    "游戏用具": ("game_set", "士兵"),
    "祈祷用品": ("prayer_item", "侍僧"),
    "行骗道具": ("scam_prop", "骗子"),
}
PICK_LABELS.update({label: field for label, (field, _) in BACKGROUND_ITEM_FIELDS.items()})
PICK_LABELS["巨龙先祖"]="dragon_ancestor"
PICK_LABELS["公会商人熟练项"]="merchant_training"
PICK_LABELS["起装方式"]="wealth_mode"
PICK_LABELS["职业工具"]="class_tools"
PICK_LABELS["赌具熟练"]="gaming_set"
PICK_LABELS["士兵战利品"]="soldier_trophy"
PICK_LABELS["倾慕者信物"]="admirer_token"
PICK_LABELS["水手护身符"]="sailor_charm"
PICK_LABELS["建卡饰品"]="roll_trinket"
PICK_LABELS["战斗风格"]="style"
PICK_LABELS.update(custom_background.LABELS)
SPELL_FIELDS=("cantrips","book","known","prepared","racial_spell","feat_spell","feat_cantrips","feat_rituals")
RANGER_FIELDS={"偏好地形":"ranger_terrain","宿敌":"ranger_enemy","宿敌语言":"ranger_language"}
PICK_LABELS.update(RANGER_FIELDS)
DWARF_TOOLS=["铁匠工具","酿酒工具","泥瓦匠工具"]
FEAT_PARAMETERS={"巨人打击":{"strike":1},"金属龙赋礼":{"ability":1},"符文塑形者":{"ability":1},"元素导师":{"element":1},"语言学家":{"languages":3},"武器大师":{"weapons":4},
                 "熟习":{"proficiencies":3},"魔法学徒":{"spell_class":1,"cantrips":2,"spell":1},
                 "仪式施法者":{"spell_class":1,"rituals":2},"法术射手":{"spell_class":1,"cantrips":1},
                 "战技专家":{"maneuvers":2}}


def selections(text):
    result={}
    for group in re.split(r"。(?![^「」]*」)",text):
        label,sep,raw=group.partition("选")
        field=PICK_LABELS.get("职业戏法" if label.strip()=="戏法" else label.strip())
        raw=raw.removeprefix("择").strip()
        names=re.split(r"、(?![^「」]*」)",raw)
        if not sep or not field or field in result:return None
        if field in SPELL_FIELDS and not (field=="prepared" and names==["无"]):
            from dm.daily_magic import spell_names
            names=spell_names(raw)
            if not names:return None
        token=r"[\u3400-\u9fff/·]+"
        if field in ("custom_traits","custom_ideal","custom_bond","custom_flaw") and all(s.startswith("「") and s.endswith("」") for s in names):
            names=[s[1:-1] for s in names]
            token=r"[^「」\n]{1,250}"
        elif field in ("custom_traits","custom_ideal","custom_bond","custom_flaw","custom_name"):
            token=r"[\w\u3400-\u9fff· ，,‘’“”—-]{1,180}"
        elif field in ("array","point_buy","rolled"):
            token=r"(?:力量|敏捷|体质|智力|感知|魅力)"+(r"(?:[3-9]|1[0-8])" if field=="rolled" else r"(?:[89]|1[0-5])")
        elif field=="equipment":
            token=r"[\u3400-\u9fff]+(?:×[1-9][0-9]*)?(?:和[\u3400-\u9fff]+(?:×[1-9][0-9]*)?)*"
        if any(not re.fullmatch(token,s) for s in names):
            return None
        if (field!="equipment" and len(names)!=len(set(names))) or (field=="subclass" and len(names)!=1):
            return None
        result[field]=[] if field=="prepared" and names==["无"] else names
    return result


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


def prepared_for(op):
    job,race=op["class"],op["race"]
    attr=rules_catalog.CASTER[job]
    score=casting_score(race,job)+(op.get("abilities") or {attr:15})[attr]-15
    if "race_abilities" in op:
        priority=CLASS[job][1].split()
        default=[k for k in priority if race=="变体人类" or k!="cha"][:2]
        if race in rules_catalog.supplements.RACES:
            picks=op["race_abilities"]
            score+=int(attr in picks)+int(len(picks)==2 and picks[0]==attr)-int(attr in priority[:2])-int(priority[0]==attr)
        else:score+=int(attr in op["race_abilities"])-int(attr in default)
    options=rules_build.FEAT_ABILITY.get(op.get("feat"),"").split()
    if options and op.get("feat_choices",{}).get("ability",options[0])==attr:score+=1
    return max(1,int(job!="奇械师")+(score-10)//2)


def racial_selections(op,picks,approved_languages=()):
    race=op["race"]
    if "size" in picks:
        sizes=rules_catalog.supplements.RACES.get(race,{}).get("sizes",[])
        if len(picks["size"])!=1 or picks["size"][0] not in sizes:return False
        op["size"]=picks["size"][0]
    if "race_abilities" in picks:
        names=picks["race_abilities"]
        allowed=(2,3) if race in rules_catalog.supplements.RACES and not RACE[race] else (2,) if race in ("变体人类","半精灵") else ()
        if len(names) not in allowed or len(set(names))!=len(names) or not set(names)<=ABILITY_KEYS.keys():return False
        if race=="半精灵" and "魅力" in names:return False
        op["race_abilities"]=[ABILITY_KEYS[n] for n in names]
    if "race_skills" in picks:
        names=[rules_catalog.SKILL_ALIAS.get(n,n) for n in picks["race_skills"]]
        if len(set(names))!=len(names):return False
        if race=="变体人类" and len(names)==1:op["racial_skill"]=names[0]
        elif race=="半精灵" and len(names)==2:op["race_skills"]=names
        else:return False
        if not set(names)<=rules_catalog.SKILL.keys():return False
    for field,allowed,options in (("racial_spell",{"高等精灵"},{n for n,v in rules_catalog.tables()[0]["法师"].items() if v==0}),
                                  ("ancestry",{"龙裔",*rules_catalog.supplements.ANCESTRIES},rules_catalog.supplements.ANCESTRIES.get(race,rules_build.DRAGONS)),
                                  ("dwarf_tool",{"丘陵矮人","山地矮人"},DWARF_TOOLS)):
        if field not in picks:continue
        names=picks[field]
        if field=="racial_spell":names=[characters.SPELL_ALIAS.get(n,n) for n in names]
        if len(names)==1 and field=="dwarf_tool" and names[0]=="石匠工具":names=["泥瓦匠工具"]
        if race not in allowed or len(names)!=1 or names[0] not in options:return False
        if field=="dwarf_tool":op["tools"]={"矮人工艺":names}
        else:op[field]=names[0]
    feat=picks.get("feat")
    if feat:
        if race!="变体人类" or len(feat)!=1 or feat[0] not in rules_build.FEATS:return False
        op["feat"]=feat[0]
    fields=dict(FEAT_PARAMETERS.get(op.get("feat"),{}))
    if op.get("feat") in rules_build.FEAT_ABILITY:fields["ability"]=1
    for name,values in picks.items():
        if not name.startswith("feat_"):continue
        key=name[5:]
        if key not in fields or len(values)!=fields[key]:return False
        if key=="languages" and not set(values)<=STANDARD_LANGUAGES.union(approved_languages):return False
        if key=="ability" and values[0] not in ABILITY_KEYS:return False
        value=ABILITY_KEYS[values[0]] if key=="ability" else values[0] if key in ("element","spell","spell_class","strike") else values
        op.setdefault("feat_choices",{})[key]=value
    return True


def equipment_groups(job):
    return ["+".join(characters.GEAR_DEFAULT.get(t,t) for t in group.split("|")[0].split("+")) for group in rules_catalog.START[job].split(",")]


def parse(text):
    m=REQUEST.fullmatch(text) if isinstance(text,str) else None
    if not m:return None
    name=m["name"].strip()
    if not NAME.fullmatch(name) or not any(ch.isalpha() for ch in name) or re.search(r"待定|未定|未命名|没想好|还没想好|随便起|你来取|由你决定|暂不确定",name):return None
    op={"op":"create","actor":"hero" if m["role"]=="主角" else "companion","name":name,"race":RACE_ALIAS.get(m["race"],m["race"]),"class":m["job"],"background":BACKGROUND_ALIAS.get(m["bg"],m["bg"])}
    if m["picks"]:
        chosen=selections(m["picks"])
        if not chosen:return None
        op["selection"]=chosen
        if not m["exact"]:op["complete_choices"]=True
    return op


def guidance_only(text):
    """Reached after a local build was declined, or by the guided catalog button."""
    if not isinstance(text,str):return False
    match=REQUEST.fullmatch(text)
    if match and (not match["picks"] or all(g.partition("选")[0] in PICK_LABELS for g in match["picks"].split("。"))):return True
    field=r"(?:"+ "|".join(map(re.escape,[*PICK_LABELS,"名字","种族","职业","背景","属性（种族加值前）","生成属性方式","法术","专长"]))+r")选[^。！？\n]+。"
    body=r"(?:身高与体重按手册掷骰。|身高\d+(?:\.\d+)?厘米，体重\d+(?:\.\d+)?公斤。)?"
    return bool(re.fullmatch(r"我想为(?:主角|同伴)建卡。(?:"+field+r")*请保留这些选择，按手册带我完成剩余步骤。"+body,text))


def guided_checkpoint(text,state,world):
    match=REQUEST.fullmatch(text)
    fields=dict(re.findall(r"(?:^|。)(名字|种族|职业|背景)选([^。]+)",text))
    if match:
        fields.update(名字=match["name"],种族=match["race"],职业=match["job"],背景=match["bg"])
    missing=next((label for label in ("名字","种族","职业","背景") if not fields.get(label)),None)
    refs=[]
    evidence=[]
    for label,key in (("种族","race"),("职业","class"),("背景","background")):
        name=fields.get(label)
        if not name:
            continue
        if key=="race":
            name=RACE_ALIAS.get(name,name)
        elif key=="background":
            name=BACKGROUND_ALIAS.get(name,name)
        if ((key=="race" and name not in RACE) or (key=="class" and name not in CLASS)
                or (key=="background" and name not in BACKGROUND and name not in BG_VARIANTS)):
            continue
        source=creation_source(key,name)
        refs.append(source)
        for proof in creation_evidence(key,name,source):
            evidence.append(proof)
            if proof["id"]!=source["id"]:
                refs.append(library.read(proof["id"]))
    if missing:
        question=f"接下来想为这个角色选什么{missing}？"
    elif match:
        question="这组选项尚未通过建卡校验。你想先核对哪项自选内容？"
    else:
        question="你想先确认职业技能、起始装备，还是按手册推荐补齐其余选项？"
    picks=(match["picks"] or "") if match else text
    if fields.get("职业") in CLASS and re.search(r"(?:^|。)(?:起装方式|背景装备方式)选职业起始财富。",picks):
        from dm import build_facts
        wealth,proofs=build_facts.answer(fields["职业"]+"的起始财富怎么掷？")
        evidence.extend(proofs)
        refs.extend(library.read(proof["id"]) for proof in proofs)
        if not missing and not match:
            question="接下来想确认职业技能，还是继续讨论其他建卡选项？"
        question="你已选职业起始财富。"+wealth+" 确认建卡时再掷骰。\n"+question
    sub=re.search(r"(?:^|。)子职选([^。]+)(?:。|$)",picks)
    if sub:
        name=sub[1]
        owner=next((job for job,(_,names) in rules_catalog.SUBCLASS.items() if name in names.split()),None)
        if owner:
            from dm import build_facts
            hit=creation_source("subclass",name)
            level,_,table=build_facts._class_fact(library._ready,owner)
            refs.extend((hit,library.read(table["id"])))
            evidence.extend((subclass_evidence(hit),table))
            note=f"{name}是{owner}在本职业第 {level} 级可选的子职。"
            if owner=="牧师" and fields.get("职业")==owner:
                table,proof=first_domain_spells(name)
                rule=library.read("phb:r58-1087")
                refs.extend((table,rule))
                evidence.extend((proof,{"id":rule["id"],"title":rule["title"],"quote":rule["text"].split("\n",2)[2].strip()}))
                spells="、".join(characters.DOMAIN[name].split()[:2])
                note+=f"一级建卡后，{spells}始终准备，不占每日准备名额。"
            elif owner=="邪术师" and fields.get("职业")==owner:
                from engine.rules_paths import PATRON
                hit,proof=first_patron_spells(name)
                refs.append(hit)
                evidence.append(proof)
                spells="、".join(PATRON[name].split()[:2])
                note+=f"你的一级已知法术可从扩展列表中选{spells}。每选一个，占用 {characters.KNOWN[owner][0]} 个起始已知法术名额中的一个。"
            if fields.get("职业") and fields["职业"]!=owner:
                note+=f"当前职业选的是{fields['职业']}，需要重新确认职业或子职。"
            question=note+"\n"+question
    feat=re.search(r"(?:^|。)(?:首级专长|专长)选([^。]+)(?:。|$)",picks)
    if feat:
        from dm import build_facts
        trait=creation_source("race","变体人类")
        grant=next(line for line in trait["text"].splitlines() if line.startswith("专长 Feat"))
        evidence.append({"id":trait["id"],"title":trait["title"],"quote":grant})
        if not any(ref["id"]==trait["id"] for ref in refs):
            refs.append(trait)
        name=feat[1]
        note="本战役的一级建卡允许变体人类自选一项专长。"
        if fields.get("种族") and RACE_ALIAS.get(fields["种族"],fields["种族"])!="变体人类":
            note+="当前所选种族没有这项起始专长。"
        feat_row=build_facts._feats(library._ready).get(name)
        if feat_row:
            prerequisite,_,proof=feat_row
            evidence.append(proof)
            refs.append(library.read(proof["id"]))
            note+=f"「{name}」的先决条件为{prerequisite.rstrip('。')}。" if prerequisite else f"「{name}」的条文未列先决条件。"
        else:
            note+=f"手册专长目录中找不到「{name}」，请核对名称。"
        question=note+"\n"+question
    spell_notes=draft_class_spells(picks,fields.get("职业"),sub[1] if sub else "",refs,evidence)
    if spell_notes:
        question="\n".join([*spell_notes,question])
    summary="，".join(fields[k] for k in ("名字","种族","职业","背景") if k in fields)
    reply="当前是建卡草稿，尚未保存角色卡。"+(f"已选：{summary}。" if summary else "")+"\n\n"+question+"\n\n确认选择后，请在角色卡面板点击「创建角色（其余按手册推荐）」。"
    return {"state":state,"world":world,"plan":{"citations":[s["id"] for s in refs]},"sources":refs,
            "outcomes":[],"evidence":evidence,"fixed_reply":reply}


def draft_class_spells(picks,job,subclass,refs,evidence):
    from dm.daily_magic import spell_names
    groups=re.findall(r"(?:^|(?<=。))(法术|职业戏法|已知一环法术|法术书一环法术|今日准备)选([^。]+)",picks)
    if not groups:return []
    library.prepare()
    ids=handbook._spell_index(library._ready)
    pools=rules_catalog.tables()[0]
    ranks={name:rank for spells in pools.values() for name,rank in spells.items()}
    eligible=set(pools.get(job,{}))
    options_by_spell={}
    if job in ("邪术师","牧师"):
        from engine.rules_paths import PATRON
        special=PATRON if job=="邪术师" else characters.DOMAIN
        paths=[subclass] if subclass in special else special
        for path in paths:
            for spell in special[path].split()[:2]:
                eligible.add(spell)
                options_by_spell.setdefault(spell,[]).append(path)
    notes=[]
    cited=set()
    book=[]
    prepared=[]
    for label,raw in groups:
        if label=="今日准备" and raw=="无":continue
        for token in raw.split("、"):
            names=spell_names(token)
            if not names:
                notes.append(f"法术目录中未能识别「{token}」，请核对名称。")
            for name in names or []:
                if name in ids and name not in cited:
                    hit=library.read(ids[name])
                    refs.append(hit)
                    evidence.append({"id":hit["id"],"title":hit["title"],"quote":"\n".join(hit["text"].splitlines()[1:4])})
                    cited.add(name)
                rank=ranks.get(name)
                if rank is None:continue
                if job=="法师" and rank==1 and name in eligible:
                    if label in ("法术","法术书一环法术"):
                        book.append(name)
                    elif label=="今日准备":
                        prepared.append(name)
                if rank>1:
                    notes.append(f"「{name}」是 {rank} 环法术，超过一级角色的起始法术环级。")
                elif job in CLASS and (job not in characters.CANTRIPS or name not in eligible):
                    notes.append(f"「{name}」不在{job}一级可选的职业法术中。")
                elif label=="职业戏法" and rank!=0:
                    notes.append(f"「{name}」是一环法术，请从戏法中选择这个位置。")
                elif label not in ("法术","职业戏法") and rank==0:
                    notes.append(f"「{name}」是戏法，请将它放入戏法选项。")
                elif not subclass and name in options_by_spell and name not in pools.get(job,{}):
                    paths="、".join(options_by_spell[name])
                    notes.append(f"一级{job}需要选择{paths}才能通过该子职取得「{name}」的法术选项。")
    if prepared:
        hit=library.read("phb:r114-1250")
        quote=hit["text"].split("你可以准备",1)[1].split("例如，",1)[0].strip()
        refs.append(hit)
        evidence.append({"id":hit["id"],"title":hit["title"],"quote":"你可以准备"+quote})
        explicit_book=any(label=="法术书一环法术" for label,_ in groups)
        if not book and not explicit_book:
            book=[s for s in QUICK_SPELLS["法师"].split() if ranks.get(s)==1]
        for name in dict.fromkeys(prepared):
            if name not in book:
                notes.append(f"要准备「{name}」，请先把它列入起始法术书，或从书中另选今日准备法术。")
    return list(dict.fromkeys(notes))


def apply_selections(op, selected, fill=False, approved_languages=()):
    """Keep player-controlled spell groups distinct from explicitly delegated ones."""
    job=op["class"]
    if "class_tools" in selected:op["class_tools"]=selected["class_tools"]
    if "roll_trinket" in selected:
        if selected["roll_trinket"]!=["按饰品表掷骰"]:return False
        op["roll_trinket"]=True
    if "sailor_charm" in selected:
        if len(selected["sailor_charm"])!=1:return False
        op["sailor_charm"]=selected["sailor_charm"][0]
    if "admirer_token" in selected:
        if len(selected["admirer_token"])!=1:return False
        op["admirer_token"]=selected["admirer_token"][0]
    if "soldier_trophy" in selected:
        if len(selected["soldier_trophy"])!=1:return False
        op["soldier_trophy"]=selected["soldier_trophy"][0]
    if "wealth_mode" in selected:
        if selected["wealth_mode"]!=["职业起始财富"]:return False
        op["starting_wealth"]=True
    if "merchant_training" in selected:
        if len(selected["merchant_training"])!=1:return False
        op["merchant_training"]=selected["merchant_training"][0]
    for label,key in RANGER_FIELDS.items():
        if key in selected:
            if job!="游侠":return False
            op.setdefault("choices",{})[label]=selected[key]
    if "background_gear" in selected:
        if len(selected["background_gear"])!=1:return False
        op["background_gear"]=selected["background_gear"][0]
    for field, background in BACKGROUND_ITEM_FIELDS.values():
        if field in selected:
            if op["background"]!=background or "background_gear" in op or len(selected[field])!=1:return False
            op["background_gear"]=selected[field][0]
    if not racial_selections(op,selected,approved_languages):return False
    if "gaming_set" in selected:
        bg=BG_VARIANTS.get(op["background"],op["background"])
        if "游戏" not in rules_build.BG_TOOL.get(bg,"").split() or "custom_name" in selected:return False
        if len(selected["gaming_set"])!=1 or selected["gaming_set"][0] not in rules_build.GAMES:return False
        op.setdefault("tools",{})["游戏"]=selected["gaming_set"]
    if len(set(selected)&set(ability_generation.METHODS))>1:return False
    for method in ability_generation.METHODS:
        if method not in selected:continue
        scores={ABILITY_KEYS[s[:2]]:int(s[2:]) for s in selected[method]}
        if len(selected[method])!=6 or set(scores)!=set(rules_catalog.ABILITIES):return False
        if method=="array" and sorted(scores.values())!=[8,10,12,13,14,15]:return False
        if method=="point_buy" and sum(ability_generation.COST[v-8] for v in scores.values())>27:return False
        op["abilities"]=scores
        op["score_method"]=method
    if "equipment" in selected:
        gear=[group.replace("和","+").replace("×","*") for group in selected["equipment"]]
        if len(gear)!=len(rules_catalog.START[job].split(",")):return False
        if any(item in characters.GEAR_DEFAULT for group in gear for item in group.split("+")):return False
        op["equipment"]=gear
    if "languages" in selected:
        if not set(selected["languages"])<=STANDARD_LANGUAGES:return False
        op["languages"]=selected["languages"]
    if "skills" in selected:
        if op["race"]=="半兽人" and "威吓" in selected["skills"]:return False
        op["skills"]=selected["skills"]
    if not custom_background.selections(op,selected,STANDARD_LANGUAGES):return False
    if "style" in selected:
        styles=selected["style"]
        if job!="战士" or len(styles)!=1 or styles[0] not in rules_build.FIGHTER_STYLE_REFS:return False
        op["style"]=styles[0]
    level,subclasses=rules_catalog.SUBCLASS[job]
    subclass=selected.get("subclass",[subclasses.split()[0] if level==1 else ""])[0]
    if "subclass" in selected:
        if level!=1 or subclass not in subclasses.split():return False
        op["subclass"]=subclass
    if "dragon_ancestor" in selected:
        ancestors=selected["dragon_ancestor"]
        if subclass!="龙族血脉" or len(ancestors)!=1 or ancestors[0] not in rules_build.DRAGONS:return False
        op.setdefault("choices",{})["巨龙先祖"]=ancestors
    for field,key in (("knowledge_skills","知识祝福"),("knowledge_languages","知识祝福语言")):
        if field in selected:
            if subclass!="知识领域" or job!="牧师" or len(selected[field])!=2:return False
            if field=="knowledge_languages" and not set(selected[field])<=STANDARD_LANGUAGES:return False
            op.setdefault("choices",{})[key]=selected[field]
    mode="book" if job=="法师" else "prepared" if job in ("牧师","德鲁伊","奇械师") else "known"
    pool=characters.spells_for({"class":job,"subclass":subclass})
    if ("book" in selected and mode!="book") or ("known" in selected and mode!="known"):
        return False
    if "prepared" in selected:
        if mode=="known":return False
        if job=="牧师":
            automatic=characters.DOMAIN.get(subclass,"").split()[:2]
            selected={**selected,"prepared":[s for s in selected["prepared"] if s not in automatic]}
        op["prepared"]=selected["prepared"]
    spell_list=[]
    recommended=QUICK_SPELLS.get(job,"").split()
    if job=="牧师" and "prepared" not in selected:
        domain=characters.DOMAIN.get(subclass,"").split()[:2]
        candidates=dict.fromkeys([*characters.SPELL_DEFAULT[job].split(),*pool])
        recommended=[s for s in candidates if pool.get(s)==1 and s not in domain][:prepared_for(op)]
    for field,rank in (("cantrips",0),(mode,1)):
        group=selected.get(field,[s for s in recommended if pool.get(s)==rank])
        if fill and field=="known" and field in selected and job in QUICK_SPELLS:
            limit=characters.KNOWN[job][0]
            if len(group)>limit:return False
            defaults=[s for s in recommended if pool.get(s)==rank]
            group=list(dict.fromkeys([*group,*defaults]))[:limit]
        if fill and field=="book" and ("book" in selected or "prepared" in selected):
            named=list(dict.fromkeys([*selected.get("book",[]),*selected.get("prepared",[])]))
            defaults=[s for s in recommended if pool.get(s)==1]
            if len(named)>len(defaults):return False
            group=list(dict.fromkeys([*named,*defaults]))[:len(defaults)]
            if "prepared" in selected:
                preferred=selected["prepared"]
                if len(preferred)>prepared_for(op):return False
                op["prepared"]=preferred
        if any(pool.get(s)!=rank for s in group):return False
        spell_list.extend(group)
    if spell_list:op["spells"]=spell_list
    return True


def retained(card,selected,fill=False):
    pool=characters.spells_for(card)
    for group,rank in (("cantrips",0),("known",1),("book",1),("prepared",1)):
        if group not in selected:continue
        actual=card["prepared"] if group=="prepared" else [s for s in card["spells"] if pool.get(s)==rank]
        chosen=selected[group]
        if group=="prepared":
            chosen=[name for name in chosen if name not in card.get("domain_spells",{})]
        if (actual[:len(chosen)] if fill and group!="prepared" else actual)!=chosen:return False
        if group=="prepared" and len(actual)>rules_build.preparation_limit(rules_build.book_view(card,card["class"])):
            return False
    return True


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


def legacy_scam_prop(text,state,world):
    match=re.fullmatch(r"(?:我(?:的)?)?(?:补选行骗道具为?|行骗道具选)([^，。！？!?、]{1,24})[。！!]?",text.strip())
    card=state["party"].get("hero")
    if not match or not card or card.get("custom_background",{}).get("base",card["background"])!="骗子":
        return None
    choice=match[1]
    source=creation_source("background","骗子")
    equipment=re.search(r"(?m)^装备[：:].*(?:\n(?!\s*$|〔PDF|\S+[：:]).+)*",source["text"])
    evidence=[{"id":source["id"],"title":source["title"],"quote":equipment[0].strip()}] if equipment else []
    if card.get("choices",{}).get("行骗道具") or not card["inventory"].get("骗术道具"):
        reply="这张角色卡没有待补选的行骗道具。"
    elif choice not in rules_build.SCAM_PROPS:
        reply="可补选的行骗道具有"+"、".join(rules_build.SCAM_PROPS)+"。"
    else:
        rules_build.choose_background_kit(card,choice)
        reply=f"已补选{choice}，背包中现有 {card['inventory'][choice]}。"
    return {"state":state,"world":world,"sources":[],"evidence":evidence,"plan":{},"outcomes":[],"fixed_reply":reply}


def subclass_evidence(source):
    text=source["text"].split("\n",2)
    description=text[2].strip() if len(text)>2 else ""
    sentence=re.match(r"[^。]{1,420}。",description)
    return {"id":source["id"],"title":source["title"],"quote":sentence[0] if sentence else text[1]}


def first_domain_spells(domain):
    table=creation_source("domain_spells",domain)
    row=re.search(r"(?ms)^1st .*?(?=\n3rd )",table["text"])
    return table,{"id":table["id"],"title":table["title"],"quote":row[0]}


def first_patron_spells(patron):
    from engine.rules_paths import PATRON_TABLES
    table=library.read(PATRON_TABLES[patron])
    row=re.search(r"(?ms)^1 环 .*?(?=\n2 环 )",table["text"])
    return table,{"id":table["id"],"title":table["title"],"quote":row[0]}


def creation_evidence(key,base,source):
    refs=[]
    lines=source["text"].splitlines()
    fallback=next((line.strip() for line in lines if line.strip() and not line.startswith("#")),source["text"].strip())
    if source["id"].partition(":")[0] in library.OPTIONAL:
        quote=fallback
        return [{"id":source["id"],"title":source["title"],"quote":quote}]
    if key=="class":
        quote=source["text"].partition("\n")[2].strip()
    elif key=="race":
        start=next((i for i,s in enumerate(lines) if s.startswith(("属性值加成","属性值提升"))
                   and (base!="敦实半身人" or "体质" in s)),None)
        if start is None:return [{"id":source["id"],"title":source["title"],"quote":fallback}]
        end=start
        while end+1<len(lines) and (not lines[end].endswith("。") or end==start and lines[start].endswith("Increase。")):
            end+=1
        quote="\n".join(lines[start:end+1])
    else:
        quote=next((s for s in lines if s.startswith("技能熟练项")),fallback)
    refs.append({"id":source["id"],"title":source["title"],"quote":quote})
    if key=="race":
        inherited={"矮人":"phb:r20-979","精灵":"phb:r23-1169","半身人":"phb:r28-0","侏儒":"phb:r36-1723"}
        if sid:=inherited.get(PARENTS.get(base)):
            parent=library.read(sid)
            bonus=next(line for line in parent["text"].splitlines() if line.startswith("属性值加成"))
            refs.append({"id":sid,"title":parent["title"],"quote":bonus})
    return refs


def evidence(op, selected=None):
    library.prepare();index=_sources(library._ready);refs=[]
    if op["class"]=="牧师" and op.get("subclass",rules_catalog.SUBCLASS["牧师"][1].split()[0])=="知识领域":
        from engine import knowledge_domain
        refs.append(knowledge_domain.evidence(knowledge_domain.BLESSING_REF)[0][1])
    for key in ("race","class","background"):
        base=op.get("custom_background",{}).get("base",op[key]) if key=="background" else op[key]
        source=creation_source(key,base)
        refs.extend(creation_evidence(key,base,source))
        if key=="background" and base=="公会商人" and "merchant_training" in op:
            clause=re.search(r"你可以用领航工具[^。]*。",source["text"])
            if clause:refs.append({"id":source["id"],"title":source["title"],"quote":clause[0]})
        if key=="background" and selected and ("admirer_token" in selected or "sailor_charm" in selected):
            kit_source=creation_source("background","水手" if "sailor_charm" in selected else "艺人")
            quote=kit_source["text"].split("装备：",1)[1].strip()
            refs.append({"id":kit_source["id"],"title":kit_source["title"],"quote":quote})
        if key=="background" and selected and ("background_gear" in selected or "soldier_trophy" in selected or any(field in selected for field,_ in BACKGROUND_ITEM_FIELDS.values())):
            kit=re.search(r"(?m)^装备[：:].*(?:\n(?!\s*$|〔PDF|\S+[：:]).+)*",source["text"])
            if kit:
                refs.append({"id":source["id"],"title":source["title"],"quote":kit[0].strip()})
            elif base=="公会商人" and op.get("background_gear") in ("骡子","二轮货车"):
                clause=re.search(r"还可以用一头骡子[^。]*。",source["text"])
                if clause:
                    refs.append({"id":source["id"],"title":source["title"],"quote":clause[0]})
            elif base=="角斗士" and op.get("background_gear") in ("三叉戟","捕网"):
                clause=re.search(r"你可以将装备选择中的[^。]*。",source["text"])
                if clause:
                    refs.append({"id":source["id"],"title":source["title"],"quote":clause[0]})
    source=library.read("phb:p13")
    score_line="随机产生你角色的六项属性值" if op.get("score_method")=="rolled" else "27 点可花费" if selected and "point_buy" in selected else "15、14、13、12、10、8"
    quote=next(s for s in source["text"].splitlines() if score_line in s)
    refs.append({"id":source["id"],"title":source["title"],"quote":quote})
    if op["class"]=="牧师":
        domain=op.get("subclass",rules_catalog.SUBCLASS["牧师"][1].split()[0])
        if ("domain_spells",domain) in index:
            _,proof=first_domain_spells(domain)
            refs.append(proof)
    if not selected:return refs
    if index["class",op["class"]].startswith("phb:"):
        with closing(sqlite3.connect(library.DB)) as db:
            page=db.execute("SELECT start FROM records WHERE id=?",(index["class",op["class"]],)).fetchone()[0]
            entries=db.execute("SELECT id,name,text FROM records WHERE kind='phb' AND start BETWEEN ? AND ? ORDER BY rowid",(page,page+3))
            for sid,title,body in entries:
                quote=""
                if title.startswith("熟练项") and "skills" in selected:
                    match=re.search(r"技能[：:].*?(?:项|$)",body,re.S)
                    if match:quote=match[0].strip()
                elif title.startswith("装备Equipment") and "equipment" in selected:
                    quote="\n".join(body.splitlines()[1:]).strip()
                elif ((title.startswith("戏法Cantrips") and "cantrips" in selected)
                      or (title.startswith("法术书Spellbook") and "book" in selected)
                      or ("Preparing and Casting" in title and "prepared" in selected)
                      or (title.startswith("已知法术") and "known" in selected)):
                    paras=body.splitlines()[2:]
                    if "Preparing and Casting" in title:
                        start=next((i for i,s in enumerate(paras) if "你" in s and "准备" in s),0)
                        paras=paras[start:]
                    quote="\n".join(paras[:6]).strip()
                if quote:
                    hit=library.read(sid)
                    refs.append({"id":sid,"title":hit["title"],"quote":quote})
    elif any(field in selected for field in ("cantrips","prepared")):
        hit=creation_source("class_feature","施法")
        for field,marker in (("cantrips","***戏法"),("prepared","***法术的准备")):
            if field in selected:
                quote=next(line for line in hit["text"].splitlines() if line.startswith(marker))
                refs.append({"id":hit["id"],"title":hit["title"],"quote":quote})
    if selected.get("subclass"):
        hit=creation_source("subclass",op["subclass"])
        refs.append(subclass_evidence(hit))
    if selected.get("style"):
        hit=library.read(rules_build.FIGHTER_STYLE_REFS[op["style"]])
        refs.append({"id":hit["id"],"title":hit["title"],"quote":"\n".join(hit["text"].splitlines()[2:]).strip()})
    if op["class"]=="邪术师" and selected.get("known"):
        from engine.rules_paths import PATRON
        patron=op.get("subclass",rules_catalog.SUBCLASS["邪术师"][1].split()[0])
        if set(selected["known"]).intersection(PATRON.get(patron,"").split()[:2]):
            _,proof=first_patron_spells(patron)
            refs.append(proof)
    spell_ids=handbook._spell_index(library._ready)
    picked_spells=dict.fromkeys(s for k in SPELL_FIELDS for s in selected.get(k,[]))
    for spell in picked_spells:
        hit=library.read(spell_ids[spell])
        header=hit["text"].splitlines()
        refs.append({"id":hit["id"],"title":hit["title"],"quote":"\n".join(header[1:4])})
    if "languages" in selected:
        hit=library.read("phb:p123")
        lines=hit["text"].splitlines()
        i=next(i for i,s in enumerate(lines) if "从表格“标准语言”" in s)
        refs.append({"id":hit["id"],"title":hit["title"],"quote":"\n".join(lines[i:i+5])})
    race_fields={"race_abilities","race_skills","racial_spell","ancestry","dwarf_tool","feat"}
    if race_fields.intersection(selected) and op["race"] not in rules_catalog.supplements.RACES:
        page,markers={
            "变体人类":(31,[("属性值加成 Ability Score Increase。自选",3)]),
            "半精灵":(39,[("属性值加成 Ability Score Increase。你的魅力",2),("多才多艺 Skill Versatility",1)]),
            "高等精灵":(24,[("戏法 Cantrip",4)]),"龙裔":(34,[("龙族血统 Draconic Ancestry",5),(op.get("ancestry","龙")[:-1]+" ",1)]),
            "丘陵矮人":(20,[("工具熟练项 Tool Proficiency",3)]),"山地矮人":(20,[("工具熟练项 Tool Proficiency",3)])
        }[op["race"]]
        hit=library.read(f"phb:p{page}")
        lines=hit["text"].splitlines()
        for marker,length in markers:
            needle="".join(marker.split())
            i=next((i for i,line in enumerate(lines) if "".join(line.split()).startswith(needle)),None)
            if i is None:
                raise ValueError(f"第{page}页未定位到{marker}，请检查本地规则书版本。")
            refs.append({"id":hit["id"],"title":hit["title"],"quote":"\n".join(lines[i:i+length])})
    if "feat" in selected:
        from dm import build_facts
        refs.append(build_facts._feats(library._ready)[op["feat"]][2])
    if set(selected)&set(RANGER_FIELDS.values()):
        from engine import rules_ranger
        for sid in (rules_ranger.ENEMY,rules_ranger.EXPLORER):
            hit=library.read(sid)
            refs.append({"id":sid,"title":hit["title"],"quote":"\n".join(hit["text"].splitlines()[2:5])})
    if custom:=op.get("custom_background"):
        for bg,key in ((custom["skill_base"],"技能熟练项"),(custom["base"],"装备")):
            hit=library.read(index["background",rules_catalog.BG_VARIANTS.get(bg,bg)])
            quote=next((line for line in hit["text"].splitlines() if line.startswith(key)),"")
            if quote:refs.append({"id":hit["id"],"title":hit["title"],"quote":quote})
        refs.extend(custom_background.evidence(custom))
    return refs


SUBCLASS_REQUEST=re.compile(
    r"(?:我想|帮我|请)?(?:开个|创建一个)(?:叫|名叫)(?P<name>[^的，。！？]{1,30})的"
    r"(?P<race>"+choices({*RACE,*RACE_ALIAS})+r")(?P<job>"+choices(CLASS)+r")当(?P<role>主角|同伴)[，,]"
    r"背景(?:是|为)?(?P<bg>"+choices([*BACKGROUND,*BG_VARIANTS,*BACKGROUND_ALIAS])+r")[，,]"
    r"子职(?:我选择|我选|选择|选)(?P<subclass>[一-鿿]{1,24})[，,]"
    r"(?:其他|其余)(?:都)?按(?:玩家)?手册(?:帮我)?建好[。！!]?"
)


def resume_background_item(text,state,world,recent):
    draft=state.get("pending_background_item")
    if not draft or not recent or recent[-1].get("text")!=draft["prompt"]:return
    answer=re.fullmatch(r"(?:那就|那我|那|我)?(?:改选|改成|选择|选)?([一-鿿]+)[。！!]?",text.strip())
    if not answer or answer[1] not in draft["options"]:return
    label=draft["label"]
    amended=re.sub(r"(?<=。)"+re.escape(label)+r"选[^。]+(?=。)",label+"选"+answer[1],draft["request"],count=1)
    if amended==draft["request"]:return
    result=checkpoint(amended,state,world)
    if result and result.get("outcomes"):state.pop("pending_background_item",None)
    return result


def resume_subclass(text,state,world,recent):
    draft=state.get("pending_subclass_build")
    if not draft or not recent or recent[-1].get("text")!=draft["prompt"]:return
    match=re.fullmatch(r"(?:那就|那我|那|我)?(?:改选|改成|选择|选)([一-鿿]+)[。！!]?",text.strip())
    defer=re.fullmatch(r"(?:那就|那我|那|我)?(?:先建卡|先建一级角色|先不选子职)[。！!]?",text.strip())
    if not (match or defer):return
    fields=draft["fields"]
    choices={"subclass":[match[1]]} if match else {}
    result=commit_creation(text,state,world,dict(op="create",actor="hero" if fields["role"]=="主角" else "companion",
        name=fields["name"],race=fields["race"],background=fields["bg"],selection=choices,
        complete_choices=True,**{"class":fields["job"]}))
    if result is None:
        return {"sources":[],"evidence":[],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":draft["prompt"]}
    if result.get("outcomes"):state.pop("pending_subclass_build",None)
    return result


def resume_patron_spell(text,state,world,recent):
    draft=state.get("pending_patron_spell")
    if not draft:return
    direct=bool(recent and recent[-1].get("role")=="assistant" and recent[-1].get("text")==draft["prompt"])
    change=re.fullmatch(r"(?:那就|那我|我)?(?:把|将)?([一-鿿]+?)(?:换成|改成|换为)([一-鿿]+)[。！!]?",text.strip())
    if change and change[1] in draft["invalid"]:
        old,new=change.groups()
    elif direct and len(draft["invalid"])==1 and (answer:=re.fullmatch(r"(?:那就|那我|我)?(?:改选|改成|选)([一-鿿]+)[。！!]?",text.strip())):
        old,new=draft["invalid"][0],answer[1]
    else:return
    spells=[new if name==old else name for name in draft["known"]]
    if len(set(spells))!=len(spells) or new not in draft["options"]:
        return {"sources":[],"evidence":draft["evidence"],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":draft["prompt"]}
    return checkpoint(draft["request"],state,world,known_override=spells)


def setup_dialogue(text,state,world,recent):
    """Interpret free text once; only a validated creation operation can change the party."""
    from dm import deepseek
    decision=deepseek.ask(
        "你是D&D建卡解释器。JSON mode=discuss/create/premature_action。讨论返回reply和下一步问题；"
        "未建卡的冒险行动返回premature_action。只有玩家明确授权创建或代为补齐其余选项才能create。"
        '创建严格返回 {"mode":"create","operation":{"op":"create","name":"…","class":"…","race":"…","background":"…"}}。'
        "只填玩家指定的可选字段：subclass，龙裔种族用ancestry，术士龙族血脉用dragon_ancestor，"
        "两者均为如红龙的名称。若同时选龙裔术士红龙血统，把两项都写明。"
        "法术用字符串数组cantrips、known（已知）、book（法师法术书）、prepared（明确准备）。"
        "种族体型size、弹性加值race_abilities（中文属性名数组）、技能skills、种族戏法racial_spell、矮人工艺dwarf_tool、战斗风格style等可选。"
        "未指定的字段省略，不擅自选择，缺姓名等身份信息先询问。不能输出剧情。",
        {"本轮":text,"最近对话":recent[-6:],"未完成角色":{k:v for k,v in state.get("unfinished_hero",{}).items()
         if k in ("name","race","class","background")},"职业":list(CLASS),"种族":list(RACE),"背景":list(BACKGROUND)},
        stage="建卡意图",temperature=0,max_tokens=650)
    mode=decision.get("mode")
    if mode=="premature_action":return None
    ck={"sources":[],"state":state,"world":world,"plan":{},"outcomes":[],"creation_discussion":True}
    if mode=="discuss":
        return {**ck,"fixed_reply":str(decision.get("reply") or "你想创建怎样的角色？")}
    raw=decision.get("operation")
    if mode!="create" or not isinstance(raw,dict) or raw.get("op")!="create":
        return {**ck,"fixed_reply":"我还需要确认你的建卡选择。你希望保留哪些设定？"}
    raw={k:v for k,v in raw.items() if v not in (None,"",[])}
    for key,aliases in (("race",RACE_ALIAS),("background",BACKGROUND_ALIAS),("class",rules_catalog.supplements.ALIASES),("subclass",rules_catalog.supplements.ALIASES)):
        if isinstance(raw.get(key),str):raw[key]=aliases.get(raw[key],raw[key])
    fields=("name","class","race","background")
    allowed={"op","actor",*fields,"cantrips","known","book","prepared","spells","subclass","dragon_ancestor",
             "ancestry","skills","racial_spell","dwarf_tool","style","languages","feat","race_skills","race_abilities","size"}
    if (set(raw)-allowed or raw.get("actor","hero")!="hero" or not all(isinstance(raw.get(k),str) and raw[k].strip() for k in fields)
            or raw["class"] not in CLASS or raw["race"] not in RACE or raw["background"] not in {*BACKGROUND,*BG_VARIANTS}):
        return {**ck,"fixed_reply":"请确认角色姓名、具体种族、职业和背景，再保存角色卡。"}
    op={k:raw[k] for k in fields}
    choices_text=" ".join([*(m["text"] for m in recent if m["role"]=="user"),text])
    for ancestry in rules_catalog.supplements.ANCESTRIES.get(op["race"],{}):
        if ancestry.removesuffix("龙") in choices_text.replace("紫晶","紫水晶"):choices_text+=" "+ancestry
    for alias,canonical in rules_catalog.supplements.ALIASES.items():
        if alias in choices_text:choices_text+=" "+canonical
    if op["name"] not in choices_text and op["name"]!=state.get("unfinished_hero",{}).get("name"):
        return {**ck,"fixed_reply":"你想给这位角色起什么名字？"}
    unlock,options=rules_catalog.SUBCLASS[op["class"]]
    named=[name for name in options.split() if name in text]
    if unlock==1 and len(named)==1:raw["subclass"]=named[0]
    for alias,name in characters.SPELL_ALIAS.items():
        if alias in choices_text:choices_text+=" "+name
    selections={}
    for key,value in raw.items():
        if key in (*fields,"op","actor"):continue
        values=value if isinstance(value,list) else [value]
        if not values or not all(isinstance(v,str) and v.strip() for v in values):
            return {**ck,"fixed_reply":"有一项建卡选择格式不对，请把所选内容逐项告诉我。"}
        if key=="ancestry" and op["race"] in rules_catalog.supplements.ANCESTRIES:
            values=[v.replace("紫晶","紫水晶").removesuffix("龙")+"龙" for v in values]
            if any(v not in rules_catalog.supplements.ANCESTRIES[op["race"]] for v in values):
                return {**ck,"fixed_reply":op["race"]+"可选血统："+"、".join(rules_catalog.supplements.ANCESTRIES[op["race"]])+"。"}
        values=[v for v in values if v in choices_text or (key=="subclass" and v=="龙族血脉" and raw.get("dragon_ancestor") in rules_build.DRAGONS)]
        if not values:continue
        if key in ("spells","book","known","prepared","cantrips"):
            values=[characters.SPELL_ALIAS.get(v,v) for v in values]
        if key=="spells":
            pool=characters.spells_for({"class":op["class"],"subclass":raw.get("subclass","")})
            group="book" if op["class"]=="法师" else "prepared" if op["class"] in ("牧师","德鲁伊","奇械师") else "known"
            for v in values:selections.setdefault("cantrips" if pool.get(v)==0 else group,[]).append(v)
        else:selections[key]=values
    op.update(op="create",actor="hero",selection=selections,complete_choices=True)
    result=commit_creation(text,state,world,op)
    return result or {**ck,"fixed_reply":"这组建卡选择未通过手册校验，请确认子职和所选法术。没有扣除资源或推进剧情。"}


def delegated_focus(text,state,world):
    """Preserve explicit character choices and delegate remaining choices to the rules engine."""
    if state.get("pending_abilities") or re.search(r"[?？]",text):return
    if guidance_only(text):return
    match=SUBCLASS_REQUEST.fullmatch(text.strip())
    if match:
        f=match.groupdict()
        level,options=rules_catalog.SUBCLASS[f["job"]]
        if level==1 and f["subclass"] in options.split():
            return commit_creation(text,state,world,dict(op="create",actor="hero" if f["role"]=="主角" else "companion",name=f["name"],race=f["race"],background=f["bg"],selection={"subclass":[f["subclass"]]},complete_choices=True,**{"class":f["job"]}))
        from dm import build_facts
        job,sub=f["job"],f["subclass"]
        from engine import rules_dmg_options as dmg
        if dmg.ALIASES.get(sub,sub) in dmg.SUBCLASSES:return
        owner=next((j for j,(_,names) in rules_catalog.SUBCLASS.items() if sub in names.split()),None)
        library.prepare()
        unlock,_,proof=build_facts._class_fact(library._ready,job)
        refs=[proof]
        if owner and owner!=job:
            refs.append(build_facts._class_fact(library._ready,owner)[2])
        reply=f"{sub}属于{owner}。" if owner else f"《玩家手册》的子职目录里没有找到「{sub}」。"
        reply+=f"{job}在本职业第 {unlock} 级选择子职。"
        if unlock==1:reply+="你可以选"+"、".join(options.split())+"。"
        else:reply+="可以先建立一级角色，到达该等级时再选子职。"
        state["pending_subclass_build"]={"fields":f,"prompt":reply}
        return {"sources":[library.read(ref["id"]) for ref in refs],"evidence":refs,"recall":"",
                "state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":reply}
    jobs=[job for job in CLASS if job in text]
    if len(jobs)!=1:return
    job=jobs[0]
    groups=rules_catalog.START[job].split(",")
    picks=[(i,n) for i,g in enumerate(groups) for n in characters.starting_focus_options(g) if n in text]
    from books.catalog import spell_details
    named_spells=set(re.findall(choices(spell_details()),text))
    level,options=rules_catalog.SUBCLASS[job]
    subclasses=[n for n in options.split() if n in text]
    ancestors=[n for n in rules_build.DRAGONS if n in text]
    if subclasses and (level!=1 or len(subclasses)!=1):return
    if ancestors and (subclasses!=["龙族血脉"] or len(ancestors)!=1 or "龙裔" in text):return
    if len(picks)>1 or not (picks or named_spells or subclasses):return
    rows=[]
    item=""
    if picks:
        slot,item=picks[0]
        page=library.read("phb:p150")
        rows=[v.strip() for v in page["text"].splitlines() if item in v]
        if not rows:return
    from dm import deepseek
    fields=deepseek.ask("判断玩家是否明确要求现在建卡、选择提到的子职、巨龙先祖、法术或法器，并授权其余全部按手册代选。"
        "只返回 JSON，confirmed 为布尔值，name、race、background 必须摘录玩家原文，role 为主角或同伴。"
        "subclass、dragon_ancestor 分别抄录玩家选择的子职和术士巨龙先祖，未选可省略。spell_groups 是对象，仅包括玩家指定的非空列表，键限定为职业戏法、已知一环法术、法术书一环法术、今日准备。"
        "法术名须逐字抄录，可同时收入法术书与今日准备。若有否定、询问、歧义、其他自选或额外行动，confirmed 填 false。",
        {"原话":text,"职业":job,"法器":item,"提及子职":subclasses,"提及先祖":ancestors,"提及法术":sorted(named_spells),"手册装备行":rows},
        stage="建卡自选项",temperature=0,max_tokens=180)
    if fields.get("confirmed") is not True:return
    name,race,bg,role=(fields.get(k) for k in ("name","race","background","role"))
    if not all(isinstance(v,str) and v and v in text for v in (name,race,bg)):return
    if role!="主角" or "同伴" in text:
        if not isinstance(role,str) or role not in text:return
    if not NAME.fullmatch(name) or race not in {*RACE,*RACE_ALIAS} or bg not in {*BACKGROUND,*BG_VARIANTS,*BACKGROUND_ALIAS} or role not in ("主角","同伴"):return
    spells=fields.get("spell_groups",{})
    if not isinstance(spells,dict):return
    selected={}
    for key,label,mentioned in (("subclass","子职",subclasses),("dragon_ancestor","巨龙先祖",ancestors)):
        value=fields.get(key)
        if mentioned:
            if value!=mentioned[0]:return
            selected[key]=[value]
        elif value:return
    copied=set()
    for label,names in spells.items():
        if label not in ("职业戏法","已知一环法术","法术书一环法术","今日准备"):return
        if not isinstance(names,list) or not names or not all(isinstance(n,str) and n in named_spells for n in names):return
        copied.update(names)
        selected[PICK_LABELS[label]]=names
    if copied!=named_spells:return
    if picks:
        gear=equipment_groups(job)
        gear[slot]=item
        gear_text="、".join(gear).replace("+","和").replace("*","×")
        selected["equipment"]=gear_text.split("、")
    result=commit_creation(text,state,world,dict(op="create",actor="hero" if role=="主角" else "companion",name=name,
        race=race,background=bg,selection=selected,complete_choices=True,**{"class":job}))
    if picks and result and result.get("outcomes"):
        result["sources"].append(page)
        result["evidence"].append({"id":page["id"],"title":page["title"],"quote":rows[0]})
    return result


def delegated_roll(text,state,world):
    """Use one short interpretation for a player who delegates the rest of a rolled build."""
    from dm import deepseek
    if not state.get("pending_abilities") or not re.search(r"建卡|建好|创建角色|完成角色卡",text):return
    if not re.search(r"(?:其余|其他|剩下|剩余|余下|其馀).{0,30}(?:交给你|帮我|替我|代选|代为|决定|优先|推荐|补齐|安排)",text):return
    if REQUEST.fullmatch(text) or "？" in text or "?" in text:return
    sources=ability_generation.refs("rolled")
    draft_roles=[role for role in ("hero","companion") if ability_generation.pending(state,role)]
    mentioned=lambda options:[n for n in options if n in text]
    candidates={"race":mentioned([*RACE,*RACE_ALIAS]),"job":mentioned(CLASS),"background":mentioned([*BACKGROUND,*BG_VARIANTS,*BACKGROUND_ALIAS])}
    if not all(candidates.values()):return
    result=deepseek.ask(
        "把玩家的建卡委托抄入 JSON，字段为 role,name,race,job,background,other。role 使用给出的角色位；若只有一位则用它。"
        "name 抄玩家用的角色名字，race、job、background 从相应候选中选出玩家明确要用的一项，缺失或有歧义就填空字符串。"
        "other 是尚须单独处理的要求列表，包括未授权代选，或新的属性指定、技能、法术、装备、人格登记、额外行动。"
        '例如“保留我挑的分数，其他按职业推荐，都帮我办妥”对应 "other":[]；“另外想学冰刃”对应 "other":["另外想学冰刃"]。'
        "额外要求必须逐字引用玩家原话中的独立要求。",
        {"玩家原话":text,"候选":candidates,"待分配角色位":draft_roles,"已选属性":{k:ability_generation.pending(state,k)["assigned"] for k in draft_roles},
         "属性规则":sources[0]["quote"]},stage="掷骰建卡委托",temperature=0,max_tokens=240)
    if result.get("role") not in draft_roles or not isinstance(result.get("other"),list):return
    fields=[result.get(k) for k in ("name","race","job","background")]
    if not all(isinstance(v,str) and v and v in text for v in fields):return
    name,race,job,background=fields
    if not NAME.fullmatch(name) or race not in {*RACE,*RACE_ALIAS} or job not in CLASS or background not in {*BACKGROUND,*BG_VARIANTS,*BACKGROUND_ALIAS}:return
    role=result["role"]
    assigned=ability_generation.pending(state,role)["assigned"]
    def already_handled(clause):
        if len(clause)>50:return False
        if re.fullmatch(r"(?:请|现在|替我|帮我|为我|把|这张|这个)*(?:角色卡|人物卡)(?:建好|完成|建完|创建好)",clause):return True
        if re.fullmatch(r"(?:把|将)?(?:剩下|剩余|余下|其余|其他)?(?:的)?(?:建卡|开卡)(?:选择|选项)?(?:也|都|全部|请)*(?:授权代选|交给你|由你代选|让你补齐|委托补齐|按手册补齐)",clause):return True
        if re.fullmatch(r"(?:其余|其他|剩余|剩下|余下)(?:的)?(?:五|[1-6一二三四五六])?(?:个|项)?(?:属性|分数|数值)?按(?:照)?"+re.escape(job)+r"(?:的)?(?:优先顺序|优先级|推荐|优先)(?:来)?(?:分配|安排)",clause):return True
        for key,value in assigned.items():
            if re.fullmatch(ability_generation.NAMES[key]+r"(?:沿用|保留)(?:我|刚才|已选|手动|亲手|挑的|选的|分配的|的)*(?:(最高|最低)(?:分|值)?)?("+str(value)+r")?",clause):
                values=ability_generation.pending(state,role)["pool"]
                if ("最高" not in clause or max(values)==value) and ("最低" not in clause or min(values)==value):return True
        return False
    for extra in result["other"]:
        if not isinstance(extra,str) or not extra.strip():return
        clauses=[c.strip() for c in re.split(r"[。，,；;！!]",extra) if c.strip()]
        if not clauses or not all(already_handled(c) for c in clauses):return
    base=ability_generation.scores_for(state,{"actor":role,"score_method":"rolled"},CLASS[job][1])["base"]
    return commit_creation(text,state,world,dict(op="create",actor=role,name=name,race=race,background=background,
        selection={"rolled":[n+str(base[k]) for n,k in ABILITY_KEYS.items()]},complete_choices=True,**{"class":job}))


def checkpoint(text,state,world,*,known_override=None):
    from engine import rules_physique
    base,physique=rules_physique.creation(text)
    op=parse(base)
    if not op:return None
    return commit_creation(text,state,world,op,physique,known_override)


def commit_creation(text,state,world,op,physique=None,known_override=None):
    from engine import rules_physique
    role=op["actor"];label="主角" if role=="hero" else "同伴"
    current=state["party"].get(role)
    ck={"sources":[],"evidence":[],"recall":"","state":state,"world":world,"plan":{},"outcomes":[]}
    if current and current["status"]!="dead":
        ck["fixed_reply"]=f"{label}位置已有{current['name']}。可以打开队伍面板继续使用这张角色卡。"
        return ck
    selected=op.pop("selection",{})
    if (selected.get("style") or op.get("style")) and op["class"] in ("圣武士","游侠"):
        return {**ck,"fixed_reply":op["class"]+"在 2 级才选择战斗风格，1 级建卡无需选择。"}
    if selected.get("ancestry"):
        options=rules_catalog.supplements.ANCESTRIES.get(op["race"],rules_build.DRAGONS)
        raw=selected["ancestry"][0].removesuffix("龙")
        canonical={"紫晶":"紫水晶"}.get(raw,raw)+"龙"
        if canonical not in options:
            return {**ck,"fixed_reply":op["race"]+"可选血统："+"、".join(options)+"。"}
        selected["ancestry"]=[canonical]
    if known_override is not None:selected["known"]=known_override
    for item_label,(field,background) in BACKGROUND_ITEM_FIELDS.items():
        if field not in selected:
            continue
        if background!=op["background"]:
            ck["fixed_reply"]=f"你选择了{op['background']}背景。「{item_label}」是{background}背景的建卡选项，请调整选择后再建卡。"
            return ck
        options = rules_build.SCAM_PROPS if field=="scam_prop" else rules_build.background_kit_options(background)
        values = selected[field]
        if len(values)!=1 or values[0] not in options:
            source = creation_source("background",background)
            kit = re.search(r"(?m)^装备[：:].*(?:\n(?!\s*$|〔PDF|\S+[：:]).+)*",source["text"])
            if kit:
                ck["evidence"].append({"id":source["id"],"title":source["title"],"quote":kit[0].strip()})
            ck["fixed_reply"]=f"{background}的{item_label}可以任选一项：{'、'.join(options)}。请告诉我你选哪一项。"
            state["pending_background_item"]={"request":text,"label":item_label,"options":list(options),"prompt":ck["fixed_reply"]}
            return ck
    draft=ability_generation.pending(state,role)
    if draft and not set(selected)&set(ability_generation.METHODS):
        if len(draft["assigned"])!=6:return None
        selected["rolled"]=[n+str(draft["assigned"][a]) for n,a in ABILITY_KEYS.items()]
    if "rolled" in selected:
        requested=[int(v[2:]) for v in selected["rolled"]]
        if not draft or sorted(requested)!=sorted(draft["pool"]):
            ck.update(fixed_reply="请逐一分配这个角色位实际掷出的六个分数。"+(ability_generation.format_draft(draft) if draft else "可以先掷六组初始属性。"),evidence=ability_generation.refs("rolled"))
            return ck
    fill=op.pop("complete_choices",False)
    if op["class"]=="邪术师" and selected.get("known") and selected.get("subclass"):
        from engine.rules_paths import PATRON,PATRON_TABLES
        patron=selected["subclass"][0]
        if patron in PATRON:
            pool=characters.spells_for({"class":"邪术师","subclass":patron})
            other=[s for s in selected["known"] if s not in pool and any(s in group.split()[:2] for group in PATRON.values())]
            if other:
                hit=library.read(PATRON_TABLES[patron])
                ck["evidence"]=[{"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("2 环")[0].strip()}]
                ck["fixed_reply"]=f"「{'、'.join(other)}」不在{patron}邪术师的一级建卡法术选项中。这个宗主的一环扩展选项是{'、'.join(PATRON[patron].split()[:2])}。请在角色卡中调整已知法术。"
                options=[s for s,rank in pool.items() if rank==1 and s not in selected["known"]]
                if not options:return ck
                ck["fixed_reply"]+=f"也可以直接回复「把{other[0]}换成{options[0]}」。"
                state["pending_patron_spell"]={"request":text,"known":selected["known"],"invalid":other,
                    "options":options,"prompt":ck["fixed_reply"],"evidence":ck["evidence"]}
                return ck
    from dm import player_languages
    identity={k:op[k] for k in ("name","race","class","background")}
    approved=player_languages.approved_linguist_languages(state,role,identity)
    unapproved=[name for name in selected.get("feat_languages",[]) if name in rules_build.LANGUAGES
                and name not in STANDARD_LANGUAGES and name not in approved]
    if selected.get("feat")==["语言学家"] and unapproved:
        ck["fixed_reply"]="这张角色卡尚未获准用语言学家选择"+"、".join(unapproved)+"。可在建卡面板改选标准语言，或与 DM 商定专长语言后再保存。"
        ck["evidence"]=player_languages.evidence(player_languages.RULE,player_languages.EXOTIC)
        ck["open_hero_builder"]=role=="hero"
        return ck
    if not apply_selections(op,selected,fill,approved):return None
    score_refs=(ability_generation.refs(op["score_method"])
                if set(selected)&set(ability_generation.METHODS) else [])
    # rules.apply atomically replaces the input mapping. Keep its proposed
    # projection separate until even automatically filled spell counts match.
    proposed=state.copy()
    ops=[op]
    if op.get("score_method")=="rolled" and draft and any(op["abilities"][k]!=v for k,v in draft["assigned"].items()):
        ops.insert(0,{"op":"assign_abilities","actor":role,"abilities":op["abilities"]})
    try:out=transactions.apply(proposed,ops,user_request=text)
    except rules_physique.PhysiqueError as err:
        ck.update(fixed_reply=f"建卡草稿暂未保存。{err}",evidence=rules_physique.evidence([rules_physique.HEIGHT,rules_physique.TABLE]))
        return ck
    except ValueError:
        return None
    if not retained(proposed["party"][role],selected,fill):return None
    refs=evidence(op,selected)
    refs.extend(row["table_evidence"] for row in proposed["rolls"][len(state["rolls"]):] if "table_evidence" in row)
    if op.get("starting_wealth"):
        refs.append(rules_build.wealth_rule(op["class"])[2])
    refs.extend(score_refs)
    state.clear()
    state.update(proposed)
    state.pop("pending_patron_spell",None)
    c=state["party"][role]
    reply=f"{label}{c['name']}的角色卡已建好。{c['race']}，1 级{c['class']}，{c['background']}背景。生命值 {c['hp']}/{c['max_hp']}，护甲等级 {c['ac']}。"
    if c["subclass"]=="龙族血脉":
        ancestor=c["choices"]["巨龙先祖"][0]
        source=library.read("phb:r102-1563")
        quote=next(line for line in source["text"].splitlines() if line.startswith(ancestor[:-1]+" "))
        refs.append({"id":source["id"],"title":source["title"],"quote":quote})
        origin="你选定的" if "dragon_ancestor" in selected else "快速建卡代选的"
        reply+=f"\n\n{origin}术士巨龙先祖是{ancestor}，对应{quote.split()[-1]}伤害。"
    if physique and c.get("physique"):
        refs.extend(rules_physique.evidence(list(dict.fromkeys([rules_physique.HEIGHT,rules_physique.TABLE,c["physique"]["source"]]))))
        reply+="\n\n"+rules_physique.measurement(c)+"。"
    shown={"dragon_ancestor"}
    prep_refs={"牧师":["phb:r58-157"],"德鲁伊":["phb:r66-416"],"法师":["phb:r114-1164","phb:r114-1250"]}
    if c["class"] in prep_refs:
        shown.add("prepared")
        if c["class"]=="法师":
            shown.add("book")
            pool=characters.spells_for(c)
            book=[name for name in c["spells"] if pool.get(name)==1]
            reply+="\n\n法术书已收录 "+str(len(book))+" 个一环法术："+ "、".join(book)+"。"
        fixed=c.get("domain_spells",{})
        daily=[name for name in c["prepared"] if name not in fixed]
        reply+=f"\n今日已准备 {len(daily)}/{rules_build.preparation_limit(c)}："+("、".join(daily) or "无")+"。"
        if fixed:
            reply+="\n领域法术始终准备，无需占用上述名额："+"、".join(fixed)+"。"
            prep_refs[c["class"]].append("phb:r58-1087")
        for sid in prep_refs[c["class"]]:
            h=library.read(sid)
            body=h["text"].split("\n",2)[-1]
            quote=body.split("例如，",1)[0].strip()
            refs.append({"id":sid,"title":h["title"],"quote":quote})
    picks=[label+"选了"+("、".join(selected[field]) or "无") for label,field in PICK_LABELS.items() if field in selected and field not in shown]
    if picks:reply+="\n\n"+"；".join(picks)+"。"
    if fill and "cantrips" in selected:
        pool=characters.spells_for(c)
        added=[n for n in c["spells"] if pool.get(n)==0 and n not in selected["cantrips"]]
        if added:reply+="按职业名额补齐的戏法是"+"、".join(added)+"。"
    if fill and "known" in selected:
        pool=characters.spells_for(c)
        added=[n for n in c["spells"] if pool.get(n)==1 and n not in selected["known"]]
        if added:reply+="按职业名额补齐的一环法术是"+"、".join(added)+"。"
    if role=="hero" and current:
        world["epoch"]+=1
    if not state["party"].get("hero"):
        reply+="\n\n可以接着创建主角。"
    elif world["location"]=="冒险启程前":
        reply+="\n\n"+"准备好了就告诉我何时出发。"
    ck.update(evidence=refs,outcomes=out,fixed_reply=reply,plan={"ops":ops})
    return ck
