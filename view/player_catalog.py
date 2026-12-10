"""Read-only player handbook navigation and derived character-sheet data."""
from view.creation_catalog import STARTING_EQUIPMENT_REFS, CLASS_PROFICIENCY_REFS
from engine import casting as casting_module
from engine import characters
from engine import checks
from engine import oath_atonement
from engine import rules_aid
from engine import rules_beasts
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_dmg_options
from engine import rules_dragonborn
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_familiar
from engine import rules_feats
from engine import rules_forms
from engine import rules_mage_armor
from engine import rules_mage_hand
from engine import rules_mending
from engine import rules_restoration
from engine import rules_shillelagh
from engine import rules_spell_hits
from collections import Counter, defaultdict
from functools import lru_cache
import re
from copy import deepcopy

from books import library
from engine.custom_background import feature as background_feature
from engine import rules_build as build
from engine.trade import COINS, balance
from engine.item_actions import POTION_TABLE, healing_potion_row
from books.catalog import (BACKGROUND, BG_VARIANTS, CLASS, RACE, SKILL,
                           SUBCLASS, ABILITY_NAMES, spell_details, tables)


def citation(section, page=None):
    return f"《玩家手册》· 第 {page} 页" if page else f"《玩家手册》· {section}"


@lru_cache(maxsize=1)
def headings():
    found = defaultdict(list)
    for page in range(17,171):
        for line in library.page("phb",page).splitlines():
            match = re.fullmatch(r"([\u3400-\u9fff·（）]{2,20})\s+[A-Z][A-Za-z ’'(),:&/–-]+", line.strip())
            if match:
                found[match[1]].append(page)
    return found


def source(name, chapter, start, end):
    return citation(chapter,next((p for p in headings().get(name,[]) if start<=p<=end),None))


def option(name, detail, ref, **extra):
    return {"name": name, "detail": detail, "source": ref, **extra}


def first_level_magic(job):
    if job not in characters.CANTRIPS:return None
    from view.creation_catalog import QUICK_SPELLS, casting_score, default_prepared
    from engine.rules_paths import PATRON, PATRON_TABLES
    mode="book" if job=="法师" else "prepared" if job in ("牧师","德鲁伊","奇械师") else "known"
    limits={}
    if mode in ("book","prepared"):
        # Ask the creation engine for its actual racial bonuses and level-one
        # spell allowance. A preview never touches the campaign or its dice.
        limits={race:default_prepared(race,job) for race in RACE}
    expanded={k:v.split()[:2] for k,v in PATRON.items()} if job=="邪术师" else {}
    domain={k:v.split()[:2] for k,v in (characters.DOMAIN | rules_catalog.supplements.DOMAIN_SPELLS).items()} if job=="牧师" else {}
    return {"mode":mode,"expanded_sources":PATRON_TABLES if job=="邪术师" else {},"cantrips":characters.CANTRIPS[job],"known":6 if mode=="book" else characters.KNOWN[job][0] if mode=="known" else 0,
            "prepared_limits":limits,"casting_ability":rules_catalog.CASTER[job],"racial_bonus":{r:casting_score(r,job)-15 for r in limits},
            "recommended":QUICK_SPELLS.get(job,"").split(),"expanded":expanded,"domain":domain,
            "default_subclass":SUBCLASS[job][1].split()[0] if SUBCLASS[job][0]==1 else ""}


@lru_cache(maxsize=512)
def _spell_effect_text(source_id):
    """Extract clean, novice-readable Chinese effect summary and full body from local handbook."""
    if not source_id:
        return "", ""
    rec = library.read(source_id)
    if not rec:
        return "", ""
    text = rec.get("text", "")
    m = re.search(r"持续时间\s*[：:；;][^\n]*\n", text)
    body = text[m.end():] if m else text
    lines = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line or re.fullmatch(r"\d{1,3}", line) or re.fullmatch(r"〔PDF\s*p\d+〕", line):
            continue
        lines.append(line)
    paras = []
    cur = ""
    for line in lines:
        if not cur:
            cur = line
        elif re.match(r"^(?:升环施法效应|在更高环阶|高环施法|你到达\s*\d+\s*级时)", line):
            paras.append(cur)
            cur = line
        elif cur[-1] in "。！？" and len(cur) >= 48 and not line.startswith(("（", "）", "”", "」", "。")) and not re.match(r"^\d+级", line):
            paras.append(cur)
            cur = line
        else:
            cur += line
    if cur:
        paras.append(cur)
    full = re.sub(r"([。！？])\s*\d{2,3}$", r"\1", "\n".join(paras)).strip()
    if not full:
        return "", ""
    first_para = paras[0]
    first_para = re.sub(r"([。！？])\s*\d{2,3}$", r"\1", first_para).strip()
    if len(first_para) <= 180:
        summary = first_para
    else:
        sents = re.findall(r"[^。！？]+[。！？]?", first_para)
        summary = ""
        for s in sents:
            if not summary:
                summary = s
            elif len(summary) + len(s) <= 175:
                summary += s
            else:
                break
        if len(summary) > 180:
            summary = summary[:179] + "…"
    return summary, full


@lru_cache(maxsize=1)
def catalog():
    from view.creation_catalog import DWARF_TOOLS, FEAT_PARAMETERS, equipment_groups, creation_source
    from engine.rules_paths import MANEUVERS
    from engine import knowledge_domain
    groups = defaultdict(list)
    for name,bonuses in RACE.items():
        attrs = "、".join(f"{ABILITY_NAMES[k]} +{n}" for k,n in Counter(bonuses.split()).items() if k in ABILITY_NAMES)
        if name=="变体人类": attrs="两项不同属性各 +1，另选一项技能和一项专长"
        expanded=rules_catalog.supplements.RACES.get(name)
        if expanded and not bonuses:attrs="两项不同属性 +2、+1，或三项不同属性各 +1"
        traits = " ".join(expanded["traits"]) if expanded else build.TRAITS.get(name, "")
        if traits: attrs += " · " + "、".join(traits.split())
        if name=="半精灵": attrs += "，另选两项非魅力属性各 +1"
        choices=int(bool(expanded and not bonuses) or name in {"人类","变体人类","半精灵","高等精灵"})
        preview=checks.initial()
        characters.create(preview,{"name":"目录","race":name,"class":"战士","background":"士兵"},[])
        languages=preview["party"]["hero"]["languages"]
        skills=["察觉"] if name in {"木精灵","高等精灵","卓尔"} else ["威吓"] if name=="半兽人" else []
        selectable=[v for k,v in ABILITY_NAMES.items() if expanded and not bonuses or name=="变体人类" or name=="半精灵" and k!="cha"]
        entry=creation_source("race",name)
        groups["race"].append(option(name,attrs,entry["title"],source_id=entry["id"],extra_languages=choices,
                                     **build.racial_dimensions(name),size_choices=expanded["sizes"] if expanded else [],
                                     native_languages=languages[:-choices] if choices else languages,skills=skills,
                                     ability_choices=selectable,skill_count={"变体人类":1,"半精灵":2}.get(name,0),
                                     innate_class="法师" if name=="高等精灵" else "",
                                     tool_choices=DWARF_TOOLS if name in ("丘陵矮人","山地矮人") else []))
    weapon_table = tables()[1]
    for name,sid in build.FIGHTER_STYLE_REFS.items():
        hit=library.read(sid)
        groups["style"].append(option(name,"".join(hit["text"].splitlines()[2:]),hit["title"],source_id=sid))
    for name,(hd,priority,saves,n,skills) in CLASS.items():
        allowed = list(SKILL) if skills=="*" else skills.split()
        save_names = "、".join(ABILITY_NAMES[k] for k in saves.split())
        guide=creation_source("class",name)
        wealth=None
        if name!="奇械师":count,multiplier,wealth_source=build.wealth_rule(name)
        if name!="奇械师":wealth={"formula":wealth_source["quote"].split()[1],"min_gp":count*multiplier,
                "max_gp":4*count*multiplier,"source":wealth_source["id"]}
        groups["class"].append(option(name,f"生命骰 d{hd} · {save_names}豁免熟练 · 任选 {n} 项职业技能",guide["title"],source_id=guide["id"],
                                      skills=allowed,skill_count=n,skill_source=CLASS_PROFICIENCY_REFS.get(name,guide["id"]),priority=priority.split(),gear=characters.starting_gear_groups(name),gear_defaults=equipment_groups(name),gear_source=STARTING_EQUIPMENT_REFS.get(name,guide["id"]),starting_wealth=wealth,magic=first_level_magic(name)))
        level,subclasses = SUBCLASS[name]
        for sub in subclasses.split():
            section=creation_source("subclass",sub)
            entry=option(sub,f"{name}达到第 {level} 级可选",section["title"],owner=name,level=level,source_id=section["id"])
            if sub=="知识领域":
                entry.update(blessing_skills=list(knowledge_domain.BLESSING_SKILLS),blessing_source=knowledge_domain.BLESSING_REF)
            groups["subclass"].append(entry)
    for name,base in [(name,name) for name in BACKGROUND]+list(BG_VARIANTS.items()):
        entry=creation_source("background",name)
        groups["background"].append(option(name,"技能熟练 · "+"、".join(BACKGROUND[base].split()),
                                           entry["title"],source_id=entry["id"],skills=BACKGROUND[base].split(),kit_options=build.background_kit_options(name),
                                           gaming_choices=build.GAMES if "游戏" in build.BG_TOOL.get(base,"").split() else [],
                                           feature=background_feature(name),is_base=name in BACKGROUND,extra_languages=build.BG_LANG.get(base,0)))
    for name,ability in SKILL.items():
        groups["skill"].append(option(name,ABILITY_NAMES[ability]+"检定",citation("第7章 属性值应用")))
    from books import handbook
    library.prepare()
    feat_ids=handbook._feat_index(library._ready)
    for name in build.FEATS:
        record=library.read(feat_ids[name])
        lines=record["text"].splitlines()
        heading=next(i for i,line in enumerate(lines) if line.lstrip("# ").startswith(name+" "))
        body=lines[heading+1:]
        prereq=body.pop(0) if body and body[0].startswith("先决条件") else "可用专长选择机会习得"
        desc="".join(line.strip() for line in body)
        if len(desc)>95:desc=desc[:95]+"…"
        groups["feat"].append(option(name,prereq+" · "+desc if desc else prereq,record["title"] if record["kind"]!="phb" else citation("专长",record["start"]),
                                     source_id=record["id"]))
    details = spell_details()
    spell_ids=handbook._spell_index(library._ready)
    aliases=defaultdict(list)
    for label,ref in spell_ids.items():
        aliases[ref].append(label)
    for label,name in characters.SPELL_ALIAS.items():
        if name in spell_ids and label not in aliases[spell_ids[name]]:
            aliases[spell_ids[name]].append(label)
    owners = defaultdict(list)
    levels = {}
    for job,pool in tables()[0].items():
        for name,rank in pool.items():
            owners[name].append(job)
            levels[name] = rank
    for name in sorted(owners,key=lambda s:(levels[s],s)):
        meta = details.get(name,{})
        heading=meta.get("school") or ("戏法" if not levels[name] else f"{levels[name]} 环法术")
        heading=re.sub(r"^\d+\s*[级环换]",f"{levels[name]} 环",heading)
        summary, _ = _spell_effect_text(spell_ids[name])
        groups["spell"].append(option(name,heading,
                                      (library.LABELS[meta["source"].split(":")[0]] if meta.get("source") else citation("第11章 法术",meta.get("page"))),owners=owners[name],rank=levels[name],source_id=spell_ids[name],
                                      aliases=[s for s in aliases[spell_ids[name]] if s!=name],
                                      summary=summary,
                                      time=meta.get("time",""),distance=meta.get("distance",""),components=meta.get("components",""),
                                      duration=meta.get("duration","")))
    for name,info in weapon_table.items():
        groups["weapon"].append(option(name,info["category"]+" · "+info["dice"]+" · "+info["traits"],citation("武器",149),category=info["category"]))
    for name,dmg in build.DRAGONS.items():
        breath=rules_dragonborn.ancestry(name)
        save="体质" if breath["save"]=="con" else "敏捷"
        groups["ancestry"].append(option(name,f"{breath['area']} · {save}豁免 · {dmg}伤害与抗性",citation("第2章 龙裔",34)))
        groups["dragonAncestor"].append(option(name,dmg+"伤害",citation("第3章 术士·巨龙先祖",102)))
    for race,ancestors in rules_catalog.supplements.ANCESTRIES.items():
        sid=rules_catalog.supplements.SOURCES["race",race]
        for name,damage in ancestors.items():
            groups["ancestry"].append(option(name,damage+"伤害与抗性",library.LABELS["ftd"],owner=race,source_id=sid))
    for feat in groups["feat"]:
        name=feat["name"]
        feat["parameters"]=dict(FEAT_PARAMETERS.get(name,{}))
        if "spell_class" in feat["parameters"]:
            feat["spell_classes"]=list(build.feat_spell_classes(name))
            feat["spell_choices"]={job:build.feat_spell_options(name,job) for job in feat["spell_classes"]}
        feat["attributes"]=[ABILITY_NAMES[a] for a in build.FEAT_ABILITY.get(name,"").split()]
        if name=="巨人打击":feat["strikes"]=list(rules_catalog.supplements.STRIKE_REQUIREMENTS.values())
        if name in ("符文塑形者","金属龙赋礼"):feat["casting_attributes"]=["智力","感知","魅力"]
        if feat["attributes"]:feat["parameters"]["ability"]=1
    groups["feat_tools"]=[option(name,"工具熟练",citation("第5章 装备")) for name in build.TOOLS]
    groups["maneuver"]=[option(name,"战技",citation("第3章 战士")) for name in MANEUVERS]
    from view import languages as player_languages
    for lang in player_languages.table().values():
        standard=lang["ref"]==player_languages.STANDARD
        label=lang["category"]+("" if standard else "，需 DM 准许")
        script=lang["script"]+"文字" if lang["script"]!="—" else "表中未列文字"
        groups["language"].append(option(lang["name"],label+" · "+script+" · "+lang["speakers"],citation("第4章 语言",123),
                                         standard=standard,source_id=lang["ref"]))
    groups["instrument"]=[option(n,"乐器",citation("第5章 装备")) for n in characters.INSTRUMENTS]
    groups["artisan_tools"]=list(build.ARTISAN)
    from engine import rules_dmg_options as dmg
    for name in dmg.RACES:
        groups["dmg_race"].append(option(name,dmg.DETAILS[name],"《城主指南》· PDF 第 213 页 · 可选范例",
            **build.racial_dimensions(name),
            optional=True,source_id=dmg.ANCHORS[name][0],extra_languages=0,native_languages=["通用语",dmg.RACIAL_LANGUAGE[name]],
            skills=["察觉"] if name=="雅灵" else []))
    for name,(job,level) in dmg.SUBCLASSES.items():
        groups["dmg_subclass"].append(option(name,dmg.DETAILS[name],"《城主指南》· PDF 第 74–75 页 · 反派选项",
            optional=True,source_id=dmg.ANCHORS[name][0],owner=job,level=level))
    return {"groups":dict(groups)}


def spellbook(card):
    """Each acquisition uses its actual class book or feature and remaining pool."""
    from books import handbook
    details = spell_details()
    library.prepare()
    spell_ids = handbook._spell_index(library._ready)
    rows = {}
    inv = card["inventory"]
    can_act=card.get("status","alive")=="alive" and not rules_effects.effect_names(card)&(rules_effects.INCAPACITATED|{"加速倦怠"})
    restriction=casting_module.casting_restriction(card)
    can_ritual=can_act and not restriction
    def add(name,rank,owner,tag,regular,ritual=False,resource=None,innate=False,ability=None,spell_list=None):
        row = rows.setdefault(name,{"name":name,"rank":rank,"origins":[],"labels":[],"methods":[],"blocked":[],"ritual":False,"casting":[]})
        for key,val in (("origins",owner),("labels",tag)):
            if val not in row[key]: row[key].append(val)
        labels=row.setdefault("labels_by_origin",{}).setdefault(owner,[])
        if tag not in labels:labels.append(tag)
        if ability and owner!="妖精步伐":
            bonus = checks.mod(card,ability) + checks.proficiency(card)
            casting={"origin":owner,"ability":ABILITY_NAMES[ability],"attack":bonus,"dc":8+bonus}
            if spell_list:casting["spell_list"]=spell_list
            row["casting"].append(casting)
        if resource and resource in card.get("resources",{}):
            pool=card["resources"][resource]
            row.setdefault("feature_uses",[]).append({"origin":owner,"resource":resource,
                "remaining":pool["remaining"],"max":pool["max"],"rest":pool.get("rest")})
        meta = details.get(name,{})
        reason = ""
        if card.get("status","alive")!="alive": reason = "角色失能"
        elif not can_act:reason="状态限制行动"
        elif restriction:reason=restriction
        elif rank is None: reason = "查阅原文确认环阶"
        elif tag=="仪式书" and not ritual:reason="仪式施法须持仪式书"
        elif not regular: reason = "尚未准备" if tag!="仪式书" else "仅限仪式"
        elif resource and card["resources"].get(resource,{}).get("remaining",0)<=0: reason = "特性次数已用完"
        elif rank>0 and not innate:
            pact = card.get("pact") or {}
            has_pact = pact.get("rank",0)>=rank and pact.get("remaining",0)>0
            has_pact = has_pact or (rank<=3 and pact.get("pearl_slots",0)>0)
            if not has_pact and not any(n>0 for n in card["slots"][rank-1:]): reason = "法术位不足"
        material = ""
        try:
            casting_module.check_spell_components(card,owner,meta,None,innate,spell=name)
        except ValueError as exc:
            material = str(exc)
            if "M" in meta.get("components","").upper():
                for item,quantity in inv.items():
                    if quantity<=0:continue
                    try:
                        casting_module.check_spell_components(card,owner,meta,item,innate,spell=name)
                    except ValueError:
                        continue
                    material=""
                    row.setdefault("usable_materials",{}).setdefault(owner,item)
                    row.setdefault("material_choices",{}).setdefault(owner,[]).append(item)
        if reason=="仅限仪式" and material:reason=material
        else:reason=reason or material
        if reason: row["blocked"].append(reason)
        else: row["methods"].append(owner)
        origin_scopes=row.setdefault("scopes_by_origin",{}).setdefault(owner,["listed"])
        scopes=[]
        if tag in {"已习得","特性赋予","戏法","仪式书"} or owner=="法师" and tag!="戏法":scopes.append("known")
        if owner=="法师" and rank and name in card["spellbooks"][owner]["spells"]:scopes.append("book")
        if tag in {"已准备","始终准备"}:scopes.append("prepared")
        if not reason or ritual and not material and can_ritual:scopes.append("available")
        if ritual and not material and can_ritual:scopes.append("ritual")
        if ritual and (material or not can_ritual):
            blockers=[]
            if not can_act:blockers.append("角色失能" if card.get("status","alive")!="alive" else "状态限制行动")
            if restriction:blockers.append(restriction)
            if material:blockers.append(material.rstrip("。"))
            row.setdefault("ritual_blockers",{})[owner]=blockers
        origin_scopes.extend(scope for scope in scopes if scope not in origin_scopes)
        row["ritual"] |= ritual and not material and can_ritual
        sid = spell_ids.get(name)
        summary, effect_text = _spell_effect_text(sid)
        row.update(source=(library.LABELS[meta["source"].split(":")[0]] if meta.get("source") else citation("第11章 法术",meta.get("page"))),source_id=sid,summary=summary,effect=effect_text,**{k:meta.get(k,"") for k in ("time","distance","duration","components","school")})

    for job,book in card["spellbooks"].items():
        char = build.book_view(card,job)
        pool = characters.spells_for(char)
        from engine.rules_paths import PATRON,PATRON_TABLES
        patron=char["subclass"]
        expanded=PATRON.get(patron,"").split() if job=="邪术师" else ()
        grant=None
        if book["domain_spells"]:
            from view.creation_catalog import _sources
            origin=char["subclass"]
            if origin=="大地结社":
                origin=next(iter(card.get("choices",{}).get("大地结社",[])),"极地")
            if origin in rules_dmg_options.SUBCLASSES:
                sid=rules_dmg_options.ANCHORS[origin][2]
            else:
                sid=_sources(library._ready).get(("domain_spells",origin))
            if sid:grant={"name":origin+"法术表","id":sid}
        for name in dict.fromkeys([*book["spells"],*book["domain_spells"]]):
            domain = name in book["domain_spells"]
            rank = book["domain_spells"].get(name,pool.get(name))
            prep = name in book["prepared"] or domain or rank==0
            tag = "始终准备" if domain else "戏法" if rank==0 else ("已准备" if prep else "尚未准备") if job in characters.PREPARED else "已习得"
            ritual = "仪式" in details.get(name,{}).get("school","") and (job=="法师" or prep and job in {"德鲁伊","牧师","吟游诗人","奇械师"})
            missing_book=ritual and job=="法师" and not inv.get("法术书",0)
            add(name,rank,job,tag,prep,ritual and not missing_book,ability=rules_catalog.CASTER.get(job,"int"))
            if domain and grant:
                rows[name].setdefault("grant_sources",[]).append(grant)
            if name in expanded:
                rows[name].setdefault("grant_sources",[]).append({"name":patron+"扩展法术表","id":PATRON_TABLES[patron]})
            if job=="法师" and rank and name in book["spells"] and "法术书已收录" not in rows[name]["labels"]:
                rows[name]["labels"].append("法术书已收录")
                rows[name]["labels_by_origin"][job].append("法术书已收录")
            if missing_book:
                rows[name].setdefault("ritual_blockers",{})[job]=["当前缺少法术书"]
                rows[name]["labels"].append("法师仪式须持法术书")
                rows[name]["labels_by_origin"][job].append("法师仪式须持法术书")
                rows[name]["missing_ritual_books"]=["法术书"]
    grants=list(card["gift_spells"].items())
    grants.extend((name,entry) for name,entry in card.get("ritual_book_entries",{}).items()
                  if card["gift_spells"].get(name)!=entry)
    for name,gift in grants:
        only_ritual = gift["source"]=="仪式施法者"
        pact_ritual=gift["source"]=="链之魔契" and name==rules_familiar.NAME and rules_familiar.chain(card)
        add(name,gift["rank"],gift["source"],"仪式书" if only_ritual else "特性赋予",not only_ritual,
            only_ritual and bool(inv.get("仪式书")) or pact_ritual,gift.get("resource"),not pact_ritual,gift["ability"],
            card.get("choices",{}).get("专长·"+gift["source"],{}).get("spell_class"))
        if only_ritual and not inv.get("仪式书"):rows[name].setdefault("missing_ritual_books",[]).append("仪式书")
    grant_refs={"提夫林":("地狱遗赠","phb:r43-1351"),"卓尔":("卓尔魔法","phb:r24-675"),
                "森林侏儒":("自然幻术师","phb:r37-538"),"高等精灵":("高等精灵戏法","phb:r23-2248"),
                "魔法学徒":("魔法学徒","phb:r168-172"),"仪式施法者":("仪式施法者","phb:r169-0"),
                "法术射手":("法术射手","phb:r170-619")}
    for row in rows.values():
        row.setdefault("grant_sources",[]).extend({"name":origin,"id":rules_dmg_options.FEATURE_REF[origin]}
                              for origin in row["origins"] if origin in rules_dmg_options.FEATURE_REF)
        for origin in row["origins"]:
            if origin in grant_refs:
                label,sid=grant_refs[origin]
                row["grant_sources"].append({"name":label,"id":sid})
        if row["ritual"]:row.pop("missing_ritual_books",None)
        if row["ritual"] or row.get("ritual_blockers") or row.get("missing_ritual_books"):
            row["ritual_minutes"]=casting_module.casting_minutes(row["time"],True)
        row["available"]=bool(row["methods"])
        row["readiness"]=("随意施放" if row["rank"]==0 else "可施放") if row["available"] else "可用仪式" if row["ritual"] else " / ".join(dict.fromkeys(row["blocked"]))
    return sorted(rows.values(),key=lambda row:(row["rank"] if row["rank"] is not None else 10,row["name"]))


def advancement_choices(card):
    """Public next-level choices, indexed by the class taking the new level."""
    if (card.get("status")!="alive" or card.get("form_state",{}).get("layers") or
        card["level"]>=20 or not card.get("xp") or card["xp"]<library.xp_thresholds()[card["level"]]):
        return {}
    levels=card["class_levels"];subclasses={};feat_jobs=[]
    for job,current in levels.items():
        unlock,names=SUBCLASS[job]
        if (current+1==unlock and not card.get("subclasses",{}).get(job) and
            not (job=="圣武士" and card.get("oath_atonement",{}).get("stage") in oath_atonement.PENDING)):
            subclasses[job]=names.split()
        if build.allows_asi(job,current+1):feat_jobs.append(job)
    feats=[]
    if feat_jobs:
        for name in build.FEATS:
            try:build.feat_prerequisites(card,name)
            except ValueError:continue
            if name=="元素导师" and not build.available_adept_elements(card):continue
            feats.append(name)
    multiclass=[]
    if all(build.qualify(card,job) for job in levels):
        multiclass=[job for job in CLASS if job not in levels and build.qualify(card,job)]
    return {"subclasses":subclasses,"feat_jobs":feat_jobs,"feats":sorted(feats),"multiclass":multiclass}


def equipment_slots(card):
    equipped = card.get("hands") or {}
    inventory = card.get("inventory") or {}
    offhand = equipped.get("off","") or ("木盾" if card.get("shield") and inventory.get("木盾") else "盾牌" if card.get("shield") else "")
    if offhand=="盾牌" and not inventory.get("盾牌") and inventory.get("木盾"): offhand="木盾"
    return {"主手":equipped.get("main",""),"副手":offhand,"身体":card.get("armor","")}


def equipment_query(text,state,world):
    question="".join(text.split())
    if not re.fullmatch(r"我(?:的|现在|目前)*(?:(?:护甲等级|AC)(?:(?:是|为)?多少|是怎么算(?:出来)?的)|穿着什么护甲(?:[，,、]手里拿着什么)?|手里拿着什么|装备了什么)[？?。]*",question,re.I):return None
    card=state["party"].get("hero")
    if not card:
        return {"state":state,"world":world,"sources":[],"evidence":[],"outcomes":[],"plan":{},
                "fixed_reply":"主角卡尚未保存。完成建卡后，可以查看穿戴的护甲、手持装备和据此计算的护甲等级。",
                "open_hero_builder":True}
    slots=equipment_slots(card)
    parts=characters.ac_components(card)
    breakdown="、".join(f"{name} {value:+d}" for name,value in parts)
    reply=f"身穿：{slots['身体'] or '无甲'}。主手：{slots['主手'] or '空手'}。副手：{slots['副手'] or '空手'}。\n护甲等级 AC {sum(v for _,v in parts)}（{breakdown}）。"
    source=library.read("phb:r14-1381")
    sources=[source]
    evidence=[{"id":source["id"],"title":source["title"],"quote":source["text"].split("\n",2)[2].partition("你的角色需要")[0].strip()}]
    bases={name for name,_ in parts}
    if "防御" in build.fighting_styles(card) and not rules_forms.active(card):
        style_ref={"圣武士":"phb:r84-1036","游侠":"phb:r91-893"}.get(card["class"],build.FIGHTER_STYLE_REFS["防御"])
        style=library.read(style_ref)
        sources.append(style)
        evidence.append({"id":style_ref,"title":style["title"],"quote":style["text"].split("\n",2)[2].strip()})
        if not slots["身体"]:
            reply+=" 防御战斗风格需要穿着护甲，当前没有获得这项 +1 加值。"
    if "树肤术" in rules_effects.effect_names(card):
        spell=library.read("phb:r217-409")
        sources.append(spell)
        quote=spell["text"][spell["text"].index("期间目标"):].strip()
        evidence.append({"id":spell["id"],"title":spell["title"],"quote":quote})
        adjustment=dict(parts).get("树肤术下限",0)
        if adjustment:reply+=f" 树肤术把原本的 AC {16-adjustment} 提高到 16。"
        else:reply+=" 当前 AC 已达到树肤术的下限 16。"
    for effect,sid in (("护盾术","phb:r275-955"),("加速术","phb:r250-0"),("虔诚护盾","phb:r275-1115")):
        if effect in bases:
            spell=library.read(sid)
            quote=re.search(r"[^。]*AC[^。]*。",spell["text"].split("持续时间：",1)[1])
            sources.append(spell)
            evidence.append({"id":sid,"title":spell["title"],"quote":quote[0].strip()})
    dragon="龙族血脉" in [card.get("subclass"),*(card.get("subclasses") or {}).values()]
    same_formula="法师护甲" in bases and dragon and not rules_forms.active(card)
    if "龙族体魄" in bases or same_formula:
        trait=library.read("phb:r102-1756")
        sources.append(trait)
        quote=trait["text"][trait["text"].index("未着装护甲时"):].partition("。")[0]+"。"
        evidence.append({"id":trait["id"],"title":trait["title"],"quote":quote})
    if "法师护甲" in bases:
        spell=library.read(rules_mage_armor.REF)
        sources.append(spell)
        quote=spell["text"][spell["text"].index("目标的基础 AC"):].partition("。")[0]+"。"
        evidence.append({"id":spell["id"],"title":spell["title"],"quote":quote})
    if same_formula:reply+=" 龙族体魄和法师护甲都给出 13＋敏捷调整值，基础 AC 只计算一次。"
    unarmored=card.get("unarmored_class",card.get("class"))
    shield_blocks_monk=(unarmored=="武僧" and card.get("shield") and not slots["身体"] and not rules_forms.active(card))
    if shield_blocks_monk or any("无甲防御" in name for name,_ in parts):
        trait=library.read({"武僧":"phb:r78-0","野蛮人":"phb:r48-482"}[unarmored])
        sources.append(trait)
        evidence.append({"id":trait["id"],"title":trait["title"],"quote":trait["text"].split("\n",2)[2].strip()})
        if shield_blocks_monk:reply+=" 当前持盾，武僧的无甲防御未生效。"
    armor,_=characters.enchanted(slots["身体"],characters.ARMOR)
    if armor and build.armor_category(armor)=="中甲" and "中甲大师" in card.get("feats",[]):
        feat=library.read("phb:r168-609")
        sources.append(feat)
        evidence.append({"id":feat["id"],"title":feat["title"],"quote":feat["text"].split("•",1)[1].strip()})
        reply+=" 中甲大师使中甲的敏捷加值上限为 +3，并免除这套中甲带来的隐匿劣势。"
    if armor or card.get("shield"):
        table=library.read("phb:r145-624")
        sources.append(table)
        for line in table["text"].splitlines():
            if (armor and line.startswith(armor+" ")) or (card.get("shield") and line.startswith("盾牌 shield ")):
                evidence.append({"id":table["id"],"title":table["title"],"quote":line})
    return {"state":state,"world":world,"sources":sources,"plan":{"citations":[s["id"] for s in sources]},"evidence":evidence,"outcomes":[],"fixed_reply":reply}


def recent_inventory_changes(card):
    fields=("item","quantity","lots","lot_size","source","merchant","cash_change_cp","coin_changes")
    rows=[]
    for entry in reversed(card.get("inventory_history",[])[-20:]):
        row={key:entry[key] for key in fields if key in entry}
        if row.get("item") in COINS and type(row.get("quantity")) is int:
            row.setdefault("cash_change_cp",row["quantity"]*COINS[row["item"]])
        rows.append(row)
    return rows


def effect_turn_limit(effect,combat):
    if not effect.get("edge"):return ""
    if combat is not None and (not combat.get("active") or effect.get("anchor") not in combat.get("order",[])):
        return ""
    anchor="施法者"
    if effect.get("source")=="电爪":anchor="受击者"
    if effect.get("name")=="震慑" and effect.get("source") in {"震慑","震慑拳"}:anchor="武僧"
    current=(combat and combat["order"][combat["index"]]==effect.get("anchor"))
    turn="本回合" if current and effect["edge"]=="end" and not effect.get("skip_edge") else "下一回合"
    return "至"+anchor+turn+("开始" if effect["edge"]=="start" else "结束")


def view(card,*,combat=None):
    item_conditions=rules_mending.sheet(card)
    if not card: return {}
    card = deepcopy(card)
    build.init_card(card)
    inventory = card.get("inventory") or {}
    equipped_slots=equipment_slots(card)
    equipment = []
    from books import handbook_equipment
    library.prepare()
    supply_rows=handbook_equipment.supplies(library._ready)
    gear_rows=handbook_equipment.tables(library._ready)
    potion_table=None
    for name,qty in inventory.items():
        if not qty: continue
        worn = [slot for slot,item in equipped_slots.items() if item==name]
        if not worn and name in card.get("worn_magic",{}):worn.append("已佩戴")
        weapon=characters.weapon_data(name)
        if weapon: category = "武器"
        elif armor_base:=characters.enchanted(name,{*characters.ARMOR,"木盾","盾牌"})[0]: category = "防具"
        elif name in COINS: category = "钱币"
        else: category = "随身物品"
        equipment.append({"name":name,"quantity":qty,"category":category,"equipped":worn,
                          "detail":weapon["category"]+" · "+weapon["dice"]+(f"+{weapon['bonus']}" if weapon["bonus"] else "")+" "+weapon.get("type","") if weapon else ""})
        if weapon and worn:
            equipment[-1].update(weapon_base=weapon["base"],weapon_traits=weapon.get("traits",""))
            if rules_feats.martial_arts(card) and rules_feats.monk_weapon(name):
                equipment[-1]["martial_arts_die"]=f"1d{rules_feats.martial_die(card)}"
        pack=card.get("hand_packs",{}).get(name,{})
        if pack.get("container") or "contents" in pack or rules_mage_hand.CONTAINER.search(name) and pack:
            if pack.get("locked") is True:
                equipment[-1]["container_status"]="已上锁"
            elif pack.get("opened") is False:
                equipment[-1]["container_status"]="已合上"
            elif pack.get("opened") is True or re.search("筐|篮|背包|布袋|小袋|囊",name):
                equipment[-1]["container_status"]="已打开"
                if "contents" in pack:
                    equipment[-1]["visible_contents"]=[{"name":row["item"],"quantity":row.get("quantity",1)}
                        for row in pack["contents"] if row.get("item") and row.get("quantity",1)>0]
                if "liquid" in pack:
                    equipment[-1]["visible_liquid"]=pack["liquid"]
        spec=card.get("worn_magic",{}).get(name,{})
        attuned=name in card.get("attuned",[])
        if spec.get("requires_attunement") or attuned:
            equipment[-1]["attunement"]="已同调" if attuned else "尚未同调"
        if spec:
            bonuses=[f"{label} +{spec[key]}" for key,label in (("AC","AC"),("save","豁免")) if spec.get(key)]
            if bonuses:
                status="已生效" if attuned or not spec["requires_attunement"] else "同调后生效"
                equipment[-1]["wear_bonus"]="、".join(bonuses)+"（"+status+"）"
            if spec.get("source"):equipment[-1]["wear_source"]=spec["source"]
        if name in library.CAMPAIGN_ITEM_NAMES and not spec.get("source"):
            canonical=library.CAMPAIGN_ITEM_NAMES[name]
            matches=library.lookup(canonical,["dmg"],1)
            if matches and canonical in matches[0]["title"]:
                equipment[-1]["item_source"]=matches[0]["id"]
        if name.endswith("治疗药水"):
            if potion_table is None:potion_table=library.read(POTION_TABLE) or {}
            if formula:=healing_potion_row(potion_table.get("text",""),name):
                equipment[-1].update(detail=f"恢复 {formula[1]} 点生命值",potion_source=POTION_TABLE)
        if name in characters.CASTING_GEAR:equipment[-1]["casting_gear"]=True
        if category in ("武器","防具"):
            base=weapon["base"] if weapon else armor_base
            printed=gear_rows.get("盾牌" if base=="木盾" else base)
            if printed:
                if weapon:equipment[-1].update(weapon_source=printed[1],weapon_quote=printed[3])
                else:equipment[-1].update(armor_source=printed[1],armor_quote=printed[3])
        elif category=="随身物品" and (printed:=supply_rows.get(name)):
            equipment[-1].update(supply_source=printed[1],supply_quote=printed[3])
        if weapon:
            properties=re.sub(r"^(?:[\d/]+\s*磅|—)\s*","",weapon.get("traits","")).strip("－— ")
            other=equipped_slots["副手"] if "主手" in worn else equipped_slots["主手"] if "副手" in worn else None
            if "双手" in properties:
                properties=properties.replace("双手","攻击时须双手持握")
                if other:properties+=f"；须先腾出持{other}的手"
            elif grip:=re.search(r"两用[（(](\d+d\d+)[）)]",properties):
                damage=grip[1]+(f"+{weapon['bonus']}" if weapon["bonus"] else "")
                properties=properties.replace(grip[0],f"两用（双手近战伤害 {damage} {weapon['type']}）")
                if other:properties+=f"；持{other}时使用单手伤害"
            if properties:equipment[-1]["properties"]=properties
            if enchantment:=rules_shillelagh.sheet(card,name):
                equipment[-1]["properties"]=" · ".join(filter(None,(properties,enchantment)))
                equipment[-1]["shillelagh_source"]=rules_shillelagh.REF
        if category=="防具":
            from engine.rules_armor import profile
            equipment[-1].update(profile(card,name) or {})
        if name in card.get("water_containers",{}):equipment[-1]["detail"]=f"实装水量 {card['water_containers'][name]/128:g} 加仑"
    parts = characters.ac_components(card)
    from view import ancestry as identity_facts
    extra = {k:card[k] for k in ("class_levels","subclasses","feats","traits","choices","hands","tools","languages","pact","hit_pool","size","darkvision","resistances","background_feature","armor_training","style") if k in card}
    if wards:=rules_restoration.resistances(card):
        extra["resistances"]=list(dict.fromkeys([*card.get("resistances",[]),*sorted(wards)]))
    extra["styles"]=build.fighting_styles(card)
    if card.get("feats"):
        from books import handbook
        library.prepare()
        feat_ids=handbook._feat_index(library._ready)
        extra["feat_sources"]={name:feat_ids[name] for name in card["feats"] if name in feat_ids}
    if card.get("pact"):extra["pact"]=build.pact_slot_display(card)
    from engine import rules_physique
    extra["physical_profile"]={"description":rules_physique.measurement(card),"weight_lb":rules_physique.body_weight(card),
                               "editable":not card.get("physique") and not rules_physique.physical_form(card)}
    extra["carrying"]=rules_physique.carried(card)
    extra["advancement_choices"]=advancement_choices(card)
    extra["preparation_limits"]=[]
    for job,book in card.get("spellbooks",{}).items():
        if job not in characters.PREPARED:continue
        view=build.book_view(card,job)
        attr=rules_catalog.CASTER[job]
        extra["preparation_limits"].append({"class":job,"limit":build.preparation_limit(view),
            "class_level":view["level"],"counted_levels":build.preparation_levels(view),"max_rank":len(characters.slot_max(view)),
            "ability":ABILITY_NAMES[attr],"modifier":checks.mod(view,attr),"source":build.PREPARATION_SOURCES[job],
            "selected":len(set(book["prepared"])-set(book["domain_spells"])),
            "automatic":len(book["domain_spells"]),"first":job in card.get("initial_preparation",[])})
    if racial:=identity_facts.racial_profile(card):extra["racial_profile"]=racial
    from view import languages as player_languages
    extra["language_profile"]=player_languages.profile(card,racial)
    if card.get("subclasses",{}).get("牧师")=="知识领域" and not card.get("choices",{}).get("知识祝福语言"):
        extra["blessing_language_choices"]=[r["name"] for r in player_languages.table().values()
                                             if r["ref"]==player_languages.STANDARD and r["name"] not in card.get("languages",[])]
    if breath:=rules_dragonborn.profile(card):extra["dragon_breath"]=breath
    if custom:=card.get("custom_background"):
        extra["custom_background"]={key:custom[key] for key in ("base","skill_base","skills","feature_from","tools","languages","replacements","equipment_mode") if key in custom}
    strongest_aid=rules_aid.winner(card)
    active_effects = [{"name":e["name"],"until":e.get("until"),"suspended":"suspended_left" in e,
                       "turn_limit":effect_turn_limit(e,combat),
                       "summary":(rules_exploration_magic.SPEECH[e["name"]][2] if e["name"] in rules_exploration_magic.SPEECH else rules_spell_hits.SUMMARY.get(e["name"],rules_effects.DESCRIPTIONS.get(e["name"],""))),
                       "repeat_save":bool(e.get("repeat_dc")),"next_turn_start":bool(e.get("next_turn_start")),
                       "end_turns":e.get("end_turns")} for e in card.get("effects",[])]
    for fx,row in zip(card.get("effects",[]),active_effects):
        if fx["name"]=="震慑" and fx.get("anchor") and fx.get("source") in {"震慑","震慑拳"}:
            row.update(summary="震慑拳使角色失能，无法移动或清晰连贯地说话。力量和敏捷豁免自动失败，针对该角色的攻击检定具有优势。",
                       rule_source="phb:r292-295")
        if fx["name"]==rules_shillelagh.NAME and fx.get("weapon"):
            row["summary"]=rules_shillelagh.sheet(card,fx["weapon"])
        if fx.get("source")=="变身术":
            if fx["name"] in ("改变外貌","天生武器"):
                row["summary"]=fx.get("description","")
            elif fx["name"]=="水生适应":
                row["summary"]="可以在水下呼吸，游泳速度等于步行速度。"
        if "aid_amount" in fx:
            active=fx is strongest_aid
            row.update(active=active,summary=f"{fx['rank']}环，生命值上限与当前值 +{fx['aid_amount']}。"+
                       ("此效应生效。" if active else "与更强或更新的同名效应重叠，暂未生效。"))
    names=rules_conditions.all_names(card)
    if names&{"隐形术","高等隐形术"} and "妖火" not in names:names.add("隐形")
    fatigue=rules_conditions.fatigue(card)
    if fatigue>=4 and "unexhausted_max_hp" in card:
        extra["unexhausted_max_hp"]=card["unexhausted_max_hp"]
    statuses=[{"name":n,"page":p} for n,p in rules_conditions.PAGES.items() if n in names and n!="力竭"]
    from view import character_traits as feature_rules
    if ki:=feature_rules.ki_summary(card):extra["ki_view"]=ki
    return {**extra,**rules_beasts.sheet(card),"item_condition_rows":item_conditions,"effective_conditions":statuses,"other_conditions":[n for n in card.get("conditions",[]) if n not in rules_conditions.PAGES and not n.startswith("力竭")],"exhaustion":fatigue,"exhaustion_effects":rules_conditions.EXHAUSTION[:fatigue],
            "active_effects":active_effects,"effective_speed":rules_effects.speed(card),"shield_policy":bool(card.get("shield_policy")),"ac":sum(v for _,v in parts),"ac_explanation":[{"name":k,"value":v} for k,v in parts],
            "equipment_view":{"slots":equipped_slots,"items":equipment,"wallet_cp":balance(card["inventory"]),
                              "history":recent_inventory_changes(card),
                              "dressing":card.get("armor_progress"),"speed":rules_effects.speed(card)},"spellbook":spellbook(card)}
