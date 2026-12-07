from engine import rules_conditions
from engine import character_data
"""Persistent PHB build choices, including subclass/feat and multiclass records."""
from engine import characters
from engine import checks
from books import catalog as rules_catalog
from collections import Counter
from functools import lru_cache
import re
from books.catalog import SPELL_NAMES, ABILITIES, CLASS, CASTER, RACE, BACKGROUND, BG_VARIANTS, SKILL, SLOTS, START, tables, spell_details

from books import supplements
FEATS = "警觉 运动员 演员 冲锋手 强弩专家 防御式决斗 双持客 地城探索者 耐性 元素导师 擒抱者 巨武器大师 医疗师 重甲运用 重甲大师 领袖之证 敏锐心灵 轻甲运用 语言学家 幸运 巫师杀手 魔法学徒 战技专家 中甲大师 灵活移动 中甲运用 骑乘战斗 观察力 长柄武器大师 强健身心 仪式施法者 凶蛮打手 哨兵 神射手 盾牌大师 熟习 隐伏者 法术射手 斗殴高手 健壮 战地施法者 武器大师".split()
PHB_FEATS=tuple(FEATS)
FEATS+=list(supplements.FEATS)
FEAT_ABILITY={"运动员":"str dex","演员":"cha","耐性":"con","重甲运用":"str","重甲大师":"str","敏锐心灵":"int","轻甲运用":"str dex","语言学家":"int","中甲运用":"str dex","观察力":"int wis","强健身心":"str dex con int wis cha","斗殴高手":"str con","武器大师":"str dex"}
FEAT_STAT={"防御式决斗":"dex","擒抱者":"str","领袖之证":"cha","隐伏者":"dex"}
FEAT_ARMOR={"中甲运用":"轻甲","中甲大师":"中甲","重甲运用":"中甲","重甲大师":"重甲"}
LANGUAGES="通用语 矮人语 精灵语 巨人语 侏儒语 地精语 半身人语 兽人语 深渊语 天界语 龙语 深潜语 炼狱语 原初语 木族语 地底通用语".split()
ARTISAN="炼金工具 酿酒工具 书法工具 木匠工具 制图工具 鞋匠工具 厨师工具 玻璃匠工具 珠宝匠工具 皮匠工具 泥瓦匠工具 画家工具 陶匠工具 铁匠工具 修理工具 织布工具 木雕工具".split()
GAMES="骰子 龙棋 扑克牌 三龙牌".split()
TOOLS=ARTISAN+GAMES+character_data.INSTRUMENTS+"易容工具 文书伪造工具 草药工具 领航工具 毒药工具 盗贼工具 陆运载具 水运载具".split()
from books.catalog import DRAGON_ELEMENTS as DRAGONS
TRAITS={
"丘陵矮人":"黑暗视觉 矮人体魄 矮人战斗训练 石中精妙 矮人刚毅","山地矮人":"黑暗视觉 矮人体魄 矮人战斗训练 石中精妙 矮人护甲训练",
"高等精灵":"黑暗视觉 敏锐感官 精类血统 出神 精灵武器训练 戏法 额外语言","木精灵":"黑暗视觉 敏锐感官 精类血统 出神 精灵武器训练 轻捷步伐 野性面具",
"卓尔":"增强黑暗视觉 敏锐感官 精类血统 出神 日照敏感 卓尔魔法 卓尔武器训练","轻足半身人":"幸运 勇气 半身人灵巧 天生善匿","敦实半身人":"幸运 勇气 半身人灵巧 敦实体魄",
"龙裔":"龙族先祖 吐息武器 伤害抗性","森林侏儒":"黑暗视觉 侏儒狡黠 天生幻术 与小型野兽交谈","岩侏儒":"黑暗视觉 侏儒狡黠 工匠学识 修补匠",
"半精灵":"黑暗视觉 精类血统 多才多艺","半兽人":"黑暗视觉 凶恶 坚韧不屈 凶蛮攻击","提夫林":"黑暗视觉 炎狱抗性 地狱遗赠","人类":"额外语言","变体人类":"额外语言 自选技能 专长"}
BG_TOOL={"骗子":"易容工具 文书伪造工具","罪犯":"盗贼工具 游戏","艺人":"易容工具 乐器","平民英雄":"工艺 陆运载具","公会工匠":"工艺","隐士":"草药工具","水手":"领航工具 水运载具","士兵":"游戏 陆运载具","流浪儿":"易容工具 盗贼工具","贵族":"游戏"}
BG_LANG={"侍僧":2,"公会工匠":1,"隐士":1,"贵族":1,"化外之民":1,"智者":2}
CLASS_ARMOR={"野蛮人":"轻甲 中甲 盾牌","吟游诗人":"轻甲","牧师":"轻甲 中甲 盾牌","德鲁伊":"轻甲 中甲 盾牌","战士":"轻甲 中甲 重甲 盾牌","武僧":"","圣武士":"轻甲 中甲 重甲 盾牌","游侠":"轻甲 中甲 盾牌","游荡者":"轻甲","术士":"","邪术师":"轻甲","法师":""}
CLASS_ARMOR['奇械师']='轻甲 中甲 盾牌'
for name,body in supplements.FEATS.items():
    boost=re.search(r"^- .*?(提升 1，至多提升至 20)",body,re.M)
    if boost:
        options=[code for code,label in zip(ABILITIES,"力量 敏捷 体质 智力 感知 魅力".split()) if label in boost[0]]
        FEAT_ABILITY[name]=" ".join(options or ABILITIES)
MULTI_REQ={'奇械师':('int',),"野蛮人":("str",),"吟游诗人":("cha",),"牧师":("wis",),"德鲁伊":("wis",),"战士":("str|dex",),"武僧":("dex","wis"),"圣武士":("str","cha"),"游侠":("dex","wis"),"游荡者":("dex",),"术士":("cha",),"邪术师":("cha",),"法师":("int",)}
BG_FEATURE={"侍僧":"信仰庇护","骗子":"假身份","罪犯":"罪犯接头人","艺人":"人见人爱","平民英雄":"好客乡民","公会工匠":"公会成员","隐士":"研究发现","贵族":"特权地位","化外之民":"漂泊者","智者":"研究员","水手":"船家路子","士兵":"军衔","流浪儿":"城中秘密"}

def select(value, count, allowed, label, taken=()):
    available=[v for v in dict.fromkeys(allowed) if v not in taken]
    chosen=checks.names(value if value is not None else available[:count],label)
    checks.require(len(chosen)==count and set(chosen)<=set(available),f"{label}须选{count}项，可选："+"/".join(available))
    return chosen


def book_view(c,job):
    return {**c, "class":job,"level":c["class_levels"][job],"subclass":c["subclasses"].get(job,""),
            **c["spellbooks"].get(job,{"spells":[],"prepared":[],"domain_spells":{}})}


def store_book(c,job,view):
    if job in characters.PREPARED and view["domain_spells"]:
        view["prepared"]=[s for s in view["prepared"] if s not in view["domain_spells"]]
        if job!="法师":view["spells"]=[s for s in view["spells"] if s not in view["domain_spells"]]
    c["spellbooks"][job]={k:view[k] for k in ("spells","prepared","domain_spells")}
    books=list(c["spellbooks"].values())
    for key in ("spells","prepared"):
        c[key]=list(dict.fromkeys(s for b in books for s in b[key]))
    c["domain_spells"]={s:rank for b in books for s,rank in b["domain_spells"].items()}


def armor_types(c):
    known=set()
    for job in c.get("class_levels",{c["class"]:c["level"]}):
        options=CLASS_ARMOR[job].split()
        if job==c["class"]: known.update(options)
        elif job=="野蛮人": known.add("盾牌")
        else: known.update(x for x in options if x!="重甲")
    if c["race"]=="山地矮人": known.update(["轻甲","中甲"])
    if c.get("subclasses",{}).get("吟游诗人")=="勇气学院":known.update(["中甲","盾牌"])
    if set(c.get("subclasses",{}).values())&{"战争领域","风暴领域","自然领域","生命领域"}: known.add("重甲")
    for feat,add in {"轻甲运用":["轻甲"],"中甲运用":["中甲","盾牌"],"重甲运用":["重甲"]}.items():
        if feat in c.get("feats",[]): known.update(add)
    return sorted(known)


ADEPT_ELEMENTS=("强酸","冷冻","火焰","闪电","雷鸣")
FEAT_SPELL_CLASSES=tuple(job for job in CASTER if job not in {"奇械师","圣武士","游侠"})


def available_adept_elements(card):
    return [element for element in ADEPT_ELEMENTS if element not in card.get("adept_elements",[])]


def has_spell(c):
    return bool(c.get("spells") or c.get("racial_spells") or c.get("gift_spells"))


def innate(c, name, rank, ability, origin, recharge=None, cast_rank=None):
    gifts=c.setdefault("gift_spells",{})
    grant={"rank":rank,"ability":ability,"source":origin,"resource":recharge,"cast_rank":cast_rank or rank}
    previous=gifts.get(name)
    if previous and previous["source"]=="仪式施法者":
        c.setdefault("ritual_book_entries",{})[name]=previous
    if origin=="仪式施法者":
        c.setdefault("ritual_book_entries",{})[name]=grant
    if not previous or previous["source"]=="仪式施法者" or origin!="仪式施法者":
        gifts[name]=grant
    if recharge:
        c["resources"].setdefault(recharge,{"max":1,"remaining":1,"rest":"long"})


def ritual_entry(c,name):
    entry=c.get("ritual_book_entries",{}).get(name) or c.get("gift_spells",{}).get(name)
    return entry if entry and entry["source"]=="仪式施法者" else None


def restore_ritual_book(c):
    feat=c.get("choices",{}).get("专长·仪式施法者",{})
    job=feat.get("spell_class")
    if job not in FEAT_SPELL_CLASSES or "ritual_book_entries" in c:return
    names=list(feat.get("spells",[]))
    names.extend(record["spell"] for record in c.get("transcriptions",[])
                 if record.get("book")=="仪式书" and record.get("success") is True)
    names.extend(name for name,gift in c.get("gift_spells",{}).items() if gift["source"]=="仪式施法者")
    pool=tables()[0][job]
    for name in dict.fromkeys(SPELL_NAMES.get(n,n) for n in names):
        if name in pool:
            innate(c,name,pool[name],CASTER[job],"仪式施法者")


def feat_prerequisites(c,name):
    checks.require(name in FEATS and (name not in c["feats"] or name=="元素导师"),"未知或重复的 PHB 专长："+str(name))
    if name in supplements.STRIKE_REQUIREMENTS:
        checks.require(c["level"]>=4 and c.get("choices",{}).get("专长·巨人打击",{}).get("strike")==supplements.STRIKE_REQUIREMENTS[name],"需要4级及对应的巨人打击")
    if name=="巨人打击":
        checks.require(c["background"]=="巨人养子" or any(attacks.weapon_proficient(c,w,v["category"]) for w,v in tables()[1].items() if "军用" in v["category"]),"需要军用武器熟练或巨人养子背景")
    if name=="符文塑形者":checks.require(has_spell(c) or c["background"]=="符文雕刻者","需要施法能力或符文雕刻者背景")
    if name in FEAT_STAT: checks.require(c["abilities"][FEAT_STAT[name]]>=13,"不满足专长最低属性13的先决条件")
    if name in FEAT_ARMOR: checks.require(FEAT_ARMOR[name] in armor_types(c),"缺少所需护甲熟练")
    if name in {"元素导师","法术射手","战地施法者"}: checks.require(has_spell(c),"须已能施展法术")
    if name=="仪式施法者": checks.require(max(c["abilities"][a] for a in ("int","wis"))>=13,"智力或感知须至少13")


def weapon_master_choices(c):
    weapons=tables()[1]
    return [w for w,v in weapons.items() if not attacks.weapon_proficient(c,w,v["category"])] or list(weapons)


def feat_spell_options(name,job):
    pool=tables()[0][job]
    if name=="仪式施法者":
        meta=spell_details()
        return [s for s,n in pool.items() if n==1 and "仪式" in meta.get(s,{}).get("school","")]
    attack_cantrips={"火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","燃火术","荆棘之鞭"}
    return [s for s,n in pool.items() if n==0 and (name!="法术射手" or s in attack_cantrips)]


def feat_spell_classes(name):
    if name!="法术射手":return FEAT_SPELL_CLASSES
    return tuple(job for job in FEAT_SPELL_CLASSES if feat_spell_options(name,job))


def take_feat(c,name,choices):
    feat_prerequisites(c,name)
    data={}
    if name=="巨人打击":
        strike=choices.get("strike","火焰打击")
        checks.require(strike in supplements.STRIKE_REQUIREMENTS.values(),"请选择一种巨人打击")
        data["strike"]=strike
    if name in FEAT_ABILITY:
        options=FEAT_ABILITY[name].split()
        attr=choices.get("ability",options[0])
        checks.require(attr in options,"专长属性不合法")
        if c["abilities"][attr]<20:c["abilities"][attr]+=1
        data["ability"]=attr
        if name=="强健身心" and attr not in c["saves"]: c["saves"].append(attr)
    if name=="元素导师":
        dmg=choices.get("element","火焰"); checks.require(dmg in ADEPT_ELEMENTS and dmg not in c.setdefault("adept_elements",[]),"必须选择不同的合法元素")
        c["adept_elements"].append(dmg);data["element"]=dmg
    if name=="语言学家":
        picks=select(choices.get("languages"),3,LANGUAGES,"额外语言",c["languages"]);c["languages"]+=picks;data["languages"]=picks
    if name=="武器大师":
        picks=select(choices.get("weapons"),4,weapon_master_choices(c),"武器熟练");c.setdefault("weapon_training",[]).extend(picks);data["weapons"]=picks
    if name=="熟习":
        picks=select(choices.get("proficiencies"),3,list(SKILL)+TOOLS,"专长熟练",c["skills"]+c["tools"])
        for v in picks: c["skills" if v in SKILL else "tools"].append(v)
        data["proficiencies"]=picks
    if name in {"魔法学徒","仪式施法者","法术射手"}:
        job=choices.get("spell_class","法师"); checks.require(job in FEAT_SPELL_CLASSES,"专长施法职业可选："+"、".join(FEAT_SPELL_CLASSES))
        pool=tables()[0][job]
        options=feat_spell_options(name,job)
        picks=select(choices.get("cantrips" if name!="仪式施法者" else "rituals"),1 if name=="法术射手" else 2,options,name)
        for s in picks: innate(c,s,pool[s],CASTER[job],name)
        if name=="仪式施法者": c["inventory"]["仪式书"]=1
        if name=="魔法学徒":
            leveled=select([choices["spell"]] if "spell" in choices else None,1,[s for s,n in pool.items() if n==1],"一环法术")[0]
            innate(c,leveled,1,CASTER[job],name,name+"·"+leveled); picks.append(leveled)
        data.update(spell_class=job,spells=picks)
    if name in {"魔能导师","超魔导师"}:checks.require(has_spell(c),"需要施法或契约魔法特性")
    if name=="枪手":
        c.setdefault("weapon_training",[]).append("枪械")
    if name=="战斗学徒":
        checks.require(any(attacks.weapon_proficient(c,w,v["category"]) for w,v in tables()[1].items()
                           if "军用" in v["category"]),"需要至少一种军用武器熟练")
        style=select([choices["style"]] if choices.get("style") else None,1,list(FIGHTER_STYLE_REFS),"战斗风格",fighting_styles(c))[0]
        c.setdefault("styles",fighting_styles(c)).append(style)
        data["style"]=style
    if name=="超魔导师":
        from engine.rules_paths import META
        options=select(choices.get("metamagic"),2,META,"超魔法",c["choices"].get("超魔法",[]))
        c["choices"].setdefault("超魔法",[]).extend(options)
        c["resources"]["超魔专用术法点"]={"max":2,"remaining":2,"rest":"long"}
        data["metamagic"]=options
    if name=="魔能导师":
        from engine.rules_paths import invocations
        pool=[label for label,requirement in invocations().items() if not requirement]
        chosen=select(choices.get("invocations"),1,pool,"魔能祈唤",c["choices"].get("魔能祈唤",[]))
        c["choices"].setdefault("魔能祈唤",[]).extend(chosen)
        data["invocations"]=chosen
    if name in {"大厨","毒师"}:
        tool={"大厨":"厨师工具","毒师":"毒药工具"}[name]
        if tool not in c["tools"]:c["tools"].append(tool)
    if name=="技艺专家":
        skill=select(choices.get("skills"),1,list(SKILL),"技能",c["skills"])[0]
        c["skills"].append(skill)
        expert=select(choices.get("expertise"),1,c["skills"],"专精",c.setdefault("expertise",[]))[0]
        c["expertise"].append(expert)
        data.update(skill=skill,expertise=expert)
    if name in {"精类之触","影界之触"}:
        from books.catalog import spell_details
        schools,fixed,default=(("预言","惑控","附魔"),"迷踪步","侦测魔法") if name=="精类之触" else (("幻术","死灵"),"隐形术","无声幻影")
        learned=choices.get("spell",default)
        options={s for pool in tables()[0].values() for s,rank in pool.items() if rank==1}
        checks.require(learned in options and any(school in spell_details().get(learned,{}).get("school","") for school in schools),"所选一环法术的学派不符")
        for spell,rank in ((fixed,2),(learned,1)):innate(c,spell,rank,data["ability"],name,name+"·"+spell)
        data["spells"]=[fixed,learned]
    if name in {"念动力","心灵感应"}:
        spell,rank=("法师之手",0) if name=="念动力" else ("侦测思想",2)
        innate(c,spell,rank,data["ability"],name,name if rank else None)
    if name in {"金属龙赋礼","符文塑形者"}:
        ability=choices.get("ability","int")
        checks.require(ability in ("int","wis","cha"),"请选择智力、感知或魅力作为施法属性")
        spell="疗伤术" if name=="金属龙赋礼" else "通晓语言"
        innate(c,spell,1,ability,name,name+"·"+spell)
        data.update(ability=ability,spells=[spell])
    if name=="奇械学徒":
        pool=tables()[0]["奇械师"]
        for field,rank in (("cantrip",0),("spell",1)):
            spell=choices.get(field,next(s for s,n in pool.items() if n==rank))
            checks.require(pool.get(spell)==rank,"所选法术须在奇械师法术表中")
            innate(c,spell,rank,"int",name,name if rank else None)
        c["tools"]+=select(choices.get("tools"),1,ARTISAN,"工匠工具",c["tools"])
    if name=="健壮": c["max_hp"]+=2*c["level"];c["hp"]+=2*c["level"] if c["status"]=="alive" else 0
    if name=="幸运": c["resources"]["幸运点"]={"max":3,"remaining":3,"rest":"long"}
    if name=="战技专家":
        from engine.rules_paths import MANEUVERS
        data["maneuvers"]=select(choices.get("maneuvers"),2,MANEUVERS,"战技",c["choices"].get("战技",[]))
        c["resources"]["专长卓越骰d6"]={"max":1,"remaining":1,"rest":"short"}
    c["feats"].append(name); c["choices"]["专长·"+name]=data
    c["armor_training"]=armor_types(c)


def racial_dimensions(race):
    if race in supplements.RACES:
        info=supplements.RACES[race]
        return {"speed":info["speed"],"darkvision":info["darkvision"],"size":info["sizes"][-1],**info["movement"]}
    small=any(group in race for group in ("半身人","侏儒"))
    traits=TRAITS[race] if race in TRAITS else rules_dmg_options.TRAITS[race]
    return {"size":"小型" if small else "中型",
            "speed":35 if race=="木精灵" else 25 if small or "矮人" in race else 30,
            "darkvision":120 if race=="卓尔" else 60 if "黑暗视觉" in traits.split() else 0}


FIGHTER_STYLE_REFS={name:f"phb:r72-{offset}" for name,offset in
                    (("箭术",224),("防御",259),("对决",292),("巨武器战斗",350),("守护",466),("双武器战斗",543))}


def fighting_styles(card):
    styles=list(card.get("styles") or [])
    legacy=card.get("style")
    if legacy and legacy not in styles:styles.append(legacy)
    return styles


def species(c,op):
    race=c["race"];custom=c.get("custom_background");bg=custom["base"] if custom else BG_VARIANTS.get(c["background"],c["background"])
    from engine import custom_background as background_rules
    legacy=race in c.get("dmg_options",{})
    info=None if legacy else supplements.RACES.get(race)
    c["traits"]=info["traits"][:] if info else (TRAITS[race] if race in TRAITS else rules_dmg_options.TRAITS[race]).split()
    c["background_feature"]=background_rules.feature(custom["feature_from"] if custom else c["background"])
    if legacy:
        c.update(size="中型",speed=30,darkvision=60 if "黑暗视觉" in c["traits"] else 0)
    else:c.update(racial_dimensions(race))
    if info:
        c["size"]=op.get("size",c["size"])
        checks.require(c["size"] in info["sizes"],"体型不符合该种族条文")
        c["race_source"]=supplements.SOURCES["race",race]
    lang=next((v for k,v in {"矮人":"矮人语","精灵":"精灵语","卓尔":"精灵语","半身人":"半身人语","龙裔":"龙语","侏儒":"侏儒语","半兽人":"兽人语","提夫林":"炼狱语"}.items() if k in race),None)
    lang=rules_dmg_options.RACIAL_LANGUAGE.get(race,lang)
    if info and not info.get("fixed"):lang=None
    c["languages"]=["通用语"]+([lang] if lang else [])
    grant_draconic_language(c)
    if custom:
        checks.require(not set(custom["languages"])&set(c["languages"]),"背景语言应选种族和职业已授予的语言以外的语言。")
        c["languages"].extend(custom["languages"])
    training=op.get("merchant_training","工匠工具")
    if "merchant_training" in op:
        checks.require(not custom and c["background"]=="公会商人" and training in ("工匠工具","领航工具","额外语言"),"公会商人熟练项须选工匠工具、领航工具或额外语言。")
        c["choices"]["公会商人熟练项"]=training
    background_languages=(0 if custom else BG_LANG.get(bg,0))+int(training=="额外语言")
    choices=background_languages+int(bool(info and not info.get("fixed")) or race in {"高等精灵","人类","变体人类","半精灵"})
    feat=op.get("feat") if race=="变体人类" else None
    parameters=op.get("feat_choices",{})
    reserved_languages=checks.names(parameters.get("languages",[]),"语言学家") if feat=="语言学家" else []
    if c.get("subclass")=="知识领域":
        reserved_languages=reserved_languages+checks.names(op.get("choices",{}).get("知识祝福语言",[]),"知识祝福语言")
    reserved_proficiencies=checks.names(parameters.get("proficiencies",[]),"熟习专长") if feat=="熟习" else []
    language_taken=c["languages"]+(reserved_languages if "languages" not in op else [])
    selected_languages=select(op.get("languages"),choices,LANGUAGES,"额外语言",language_taken)
    if choices:
        c["creation_languages"]={"selected":selected_languages,"racial_count":int(bool(info and not info.get("fixed")) or race in {"高等精灵","人类","变体人类","半精灵"}),
                                 "background_count":background_languages}
    c["languages"]+=selected_languages
    c["tools"]=[];pick=op.get("tools",{})
    checks.require(isinstance(pick,dict),"tools需要按类别传选择")
    options=custom["tools"][:] if custom else BG_TOOL.get(bg,"").split()
    if training!="工匠工具":
        options.remove("工艺")
        if training=="领航工具":options.append(training)
    if race in {"丘陵矮人","山地矮人"}: options+=["矮人工艺"]
    if race=="岩侏儒": options+=["修理工具"]
    class_category={"吟游诗人":"乐器","武僧":"乐器或工艺"}.get(c["class"])
    class_slots=3 if c["class"]=="吟游诗人" else 1
    if "class_tools" in op:
        checks.require(class_category,"这个职业没有自选职业工具熟练项")
        allowed=character_data.INSTRUMENTS if class_category=="乐器" else character_data.INSTRUMENTS+ARTISAN
        chosen=checks.names(op["class_tools"],"职业工具")
        checks.require(0<len(chosen)<=class_slots and set(chosen)<=set(allowed),"职业工具的数量或类别不符")
        c["tools"].extend(chosen)
        c["choices"]["职业工具"]=chosen.copy()
        class_slots-=len(chosen)
    if class_category:options += [class_category]*class_slots
    if c["class"]=="奇械师": options+=["盗贼工具","修理工具","工艺"]
    if c["class"]=="游荡者": options+=["盗贼工具"]; c["languages"].append("盗贼黑话")
    if c["class"]=="德鲁伊": c["languages"].append("德鲁伊语");options+=["草药工具"]
    categories={"工艺":ARTISAN,"矮人工艺":["铁匠工具","泥瓦匠工具","酿酒工具"],"乐器":character_data.INSTRUMENTS,"乐器或工艺":character_data.INSTRUMENTS+ARTISAN,"游戏":GAMES}
    for category,count in Counter(options).items():
        if category in categories:
            taken=c["tools"]+(reserved_proficiencies if category not in pick else [])
            if category!="矮人工艺" and category not in pick and "矮人工艺" in options:
                taken=taken+checks.names(pick.get("矮人工艺",[]),"矮人工艺")
            selected=select(pick.get(category),count,categories[category],category,taken)
            c["tools"]+=selected
            if category==class_category and class_slots:
                c["choices"].setdefault("职业工具",[]).extend(selected[-class_slots:])
            if category=="矮人工艺":c["choices"]["矮人工艺"]=selected
        elif category not in c["tools"]: c["tools"].append(category)
    if race=="半兽人" and "威吓" not in c["skills"]: c["skills"].append("威吓")
    if race=="变体人类":
        explicit="racial_skill" in op
        selected=select([op["racial_skill"]] if explicit else None,1,SKILL,"种族技能",c["skills"]+([] if explicit else reserved_proficiencies))
        c["skills"]+=selected
        c["choices"]["种族技能"]=selected
    c["resistances"]=info["resistances"][:] if info else []
    if not info and race=="阿斯莫":c["resistances"]+=["黯蚀","光耀"]
    if not info and ("矮人" in race or race=="敦实半身人"): c["resistances"].append("毒素")
    if race=="提夫林": c["resistances"].append("火焰")
    if race=="龙裔":
        ancestry=op.get("ancestry","红龙");checks.require(ancestry in DRAGONS,"未知龙族先祖")
        c["choices"]["龙族先祖"]=ancestry;c["resistances"].append(DRAGONS[ancestry])
        c["resources"]["吐息武器"]={"max":1,"remaining":1,"rest":"short"}
    if ancestors:=supplements.ANCESTRIES.get(race):
        name=op.get("ancestry",next(iter(ancestors)))
        checks.require(name in ancestors,"请选择本族血统："+"/".join(ancestors))
        c["choices"]["龙族先祖"]=name
        c["resistances"].append(ancestors[name].replace("暗蚀","黯蚀"))
    if race=="半兽人": c["resources"]["坚韧不屈"]={"max":1,"remaining":1,"rest":"long"}
    for s,rank in c.get("racial_spells",{}).items(): innate(c,s,rank,"int" if race in {"高等精灵","森林侏儒"} else "cha",race)
    refresh_race(c)


def refresh_race(c):
    if c["race"] in supplements.ANCESTRIES:
        maximum=checks.proficiency(c)
        resource=c["resources"].setdefault("吐息武器",{"max":0,"remaining":0,"rest":"long"})
        resource["remaining"]+=maximum-resource["max"]
        resource["max"]=maximum
    if c.get("race_source","").startswith("mpmm:"):return
    if c["race"] in rules_dmg_options.RACES:
        rules_dmg_options.racial_grants(c);return
    if c["race"] not in {"卓尔","提夫林"}: return
    names=("妖火","黑暗术") if c["race"]=="卓尔" else ("炼狱叱喝","黑暗术")
    for i,(n,s) in enumerate(zip((3,5),names)):
        if c["level"]>=n: innate(c,s,i+1,"cha",c["race"],c["race"]+"·"+s,2 if c["race"]=="提夫林" else i+1)


SCAM_PROPS = {"彩色液体塞口瓶":10,"作弊骰子":1,"暗号纸牌":1,"伪造的公爵玺戒":1}


def background_kit_options(background):
    if background=="士兵":return ["骨骰","纸牌"]
    if background=="侍僧":return ["祷告经书","经轮"]
    if background=="艺人":return list(character_data.INSTRUMENTS)
    if background=="角斗士":return [*character_data.INSTRUMENTS,"三叉戟","捕网"]
    if background not in ("平民英雄","公会工匠","公会商人"):return []
    return ARTISAN+(["骡子","二轮货车"] if background=="公会商人" else [])


def choose_background_kit(card,choice=None):
    inv=card["inventory"]
    if inv.get("骗术道具"):
        if choice is None:choice="作弊骰子"
        checks.require(choice in SCAM_PROPS,"请选择骗子背景列出的行骗道具。")
        inv["骗术道具"]-=1
        if not inv["骗术道具"]:del inv["骗术道具"]
        inv[choice]=inv.get(choice,0)+SCAM_PROPS[choice]
        card.setdefault("choices",{})["行骗道具"]=choice
        for item,n in (("骗术道具",-1),(choice,SCAM_PROPS[choice])):
            card.setdefault("inventory_history",[]).append({"item":item,"quantity":n,"source":"骗子背景起始装备"})
        return
    origin=card.get("custom_background",{}).get("base",card["background"])
    if origin in ("侍僧","士兵"):
        options=background_kit_options(origin)
        default=options[0]
        if inv.get(default):
            chosen=choice or default
            checks.require(chosen in options,"请选择"+"或".join(options)+"。")
            label="祈祷用品" if origin=="侍僧" else "游戏用具"
            card.setdefault("choices",{})[label]=chosen
            if chosen!=default:
                inv[default]-=1
                if not inv[default]:del inv[default]
                inv[chosen]=inv.get(chosen,0)+1
                for item,n in ((default,-1),(chosen,1)):
                    card.setdefault("inventory_history",[]).append({"item":item,"quantity":n,"source":origin+"背景起始装备"})
            return
    generic="乐器" if origin in ("艺人","角斗士") else "工匠工具"
    if not inv.get(generic):
        checks.require(choice is None,"该装备包没有待选的背景起始工具。")
        return
    options=background_kit_options(origin)
    recommended=character_data.INSTRUMENTS if generic=="乐器" else ARTISAN
    chosen=choice or next((t for t in card.get("tools",[]) if t in recommended),recommended[0])
    checks.require(chosen in options,"请选择手册允许的背景起始工具或相应变体装备。")
    inv[generic]-=1
    if not inv[generic]:del inv[generic]
    inv[chosen]=inv.get(chosen,0)+1
    card.setdefault("choices",{})["背景起始工具"]=chosen
    for item,n in ((generic,-1),(chosen,1)):
        card.setdefault("inventory_history",[]).append({"item":item,"quantity":n,"source":"从背景起始装备中选择具体物品"})


def diamond_soul(card):
    levels=card.get("class_levels")
    return (levels.get("武僧",0) if levels is not None else card.get("level",0) if card.get("class")=="武僧" else 0)>=14


def grant_save_proficiencies(c):
    levels=c.get("class_levels",{c["class"]:c["level"]})
    if levels.get("武僧",0)>=14:
        c["saves"][:]=ABILITIES
    elif levels.get("游荡者",0)>=15 and "wis" not in c["saves"]:
        c["saves"].append("wis")


def grant_draconic_language(c):
    if "龙族血脉" in (c.get("subclass"), *c.get("subclasses",{}).values()):
        languages=c.setdefault("languages",[])
        if "龙语" not in languages:languages.append("龙语")


def grant_class_languages(c):
    grant_draconic_language(c)
    for job,language in (("德鲁伊","德鲁伊语"),("游荡者","盗贼黑话")):
        if c["class_levels"].get(job,0)>0 and language not in c.setdefault("languages",[]):
            c["languages"].append(language)


def init_card(c,op=None):
    grant_save_proficiencies(c)
    sense=c.get("resources",{}).get("神圣感知")
    if sense and sense["max"]==1 and checks.mod(c,"cha")<0:
        sense.update(max=0,remaining=0)
    if c.get("class_levels",{c["class"]:c["level"]}).get("邪术师",0)>=20:
        c["resources"].setdefault("魔能掌控",{"max":1,"remaining":1,"rest":"long"})
    if "class_levels" in c:rules_images.grant(c,op)
    if c.get("class_levels",{c["class"]:c["level"]}).get("野蛮人")==20:
        c["resources"]["狂暴"]={"max":0,"remaining":0,"rest":"long","unlimited":True}
    if c.get("spell_naming")!=1:
        for entry in [c,*c.get("spellbooks",{}).values()]:
            for key in ("spells","prepared"):
                if key in entry:entry[key]=list(dict.fromkeys(SPELL_NAMES.get(n,n) for n in entry[key]))
            for key in ("domain_spells","gift_spells","secret_spells"):
                if key in entry:entry[key]={SPELL_NAMES.get(n,n):val for n,val in entry[key].items()}
        c["spell_naming"]=1
    if not c.get("domain_table_corrected"):
        domain=c.get("subclasses",{}).get("牧师",c.get("subclass") if c.get("class")=="牧师" else None)
        corrections={"生命领域":{"死亡防护":"防死结界","生命灵光":"信仰守卫"},"自然领域":{"藤蔓缠绕":"擒抱藤","疫病术":"疫病虫群"},"风暴领域":{"毁灭波":"湮灭波"}}.get(domain,{})
        if corrections:
            cleric=c.get("spellbooks",{}).get("牧师",c)
            cleric["domain_spells"]={corrections.get(s,s):rank for s,rank in cleric.get("domain_spells",{}).items()}
            if c.get("spellbooks"):c["domain_spells"]={s:rank for book in c["spellbooks"].values() for s,rank in book.get("domain_spells",{}).items()}
        if c.get("subclasses",{}).get("吟游诗人")=="勇气学院":c["armor_training"]=armor_types(c)
        c["domain_table_corrected"]=True
    if "class_levels" in c:
        restore_ritual_book(c)
        grant_class_languages(c)
        return
    migrating=op is None
    prior_languages=c.get("languages")
    prior_language_choices=c.get("creation_languages")
    op=op or {}; job=c["class"]
    c["class_levels"]={job:c["level"]}; c["subclasses"]={job:c["subclass"]}
    c["spellbooks"]={job:{k:c[k].copy() for k in ("spells","prepared","domain_spells")}}
    c["choices"]={};c["feats"]=[];c["gift_spells"]={}; c["unarmored_class"]=job if job in {"武僧","野蛮人"} else ""
    c["hands"]={"main":next((w for w,q in c["inventory"].items() if q>0 and characters.weapon_data(w) and (not c["shield"] or "双手" not in characters.weapon_data(w)["traits"])),""),"off":"盾牌" if c["shield"] else ""}
    c["hit_pool"]={str(c["hit_die"]):{"max":c["level"],"remaining":c["hit_dice"]}}
    c["armor_training"]=armor_types(c)
    species(c,op)
    if migrating:
        # Older sheets may store the actual languages without the newer choice ledger.
        # For a blank sheet retain only fixed grants, not the first default in the menu.
        generated=set(c.get("creation_languages",{}).get("selected",[]))
        recorded_languages=prior_languages if prior_languages is not None else [n for n in c["languages"] if n not in generated]
    c["styles"]=[c["style"]] if c.get("style") else []
    from engine import rules_paths
    rules_paths.refresh(c,job,op,start=True)
    rules_paths.special_grants(c,job,c["level"],op)
    if c["race"]=="变体人类":
        old=checks.mod(c,"con")
        take_feat(c,op.get("feat","警觉"),op.get("feat_choices",{}))
        diff=(checks.mod(c,"con")-old)*c["level"];c["max_hp"]+=diff;c["hp"]+=diff
    if op.get("main") or op.get("off"): equip_hands(c,op)
    if migrating:
        c["languages"]=list(dict.fromkeys(recorded_languages))
        if prior_language_choices:c["creation_languages"]=prior_language_choices
        else:c.pop("creation_languages",None)
    grant_class_languages(c)
    characters.recalc_ac(c)


def equip_hands(c,op):
    old=c["hands"]; main=op.get("main",old["main"]);off=op.get("off","盾牌" if op.get("shield") else "" if op.get("shield")==False else old["off"])
    inv=c["inventory"]
    if off=="盾牌" and not inv.get(off):off=next((n for n,q in inv.items() if q and characters.enchanted(n,{"木盾","盾牌"})[0]),off)
    checks.require(not characters.enchanted(main,{"盾牌","木盾"})[0],"盾牌请放在副手")
    for name,num in Counter(v for v in (main,off) if v).items():
        qty=inv.get(name,0)
        checks.require(qty>=num,f"未持有足够的{name}")
    c["hands"]={"main":main,"off":off};c["shield"]=bool(characters.enchanted(off,{"木盾","盾牌"})[0])
    rules_shillelagh.regrip(c,old)
    characters.recalc_ac(c)


def qualify(c,job):
    return all(any(c["abilities"][a]>=13 for a in alternatives.split("|")) for alternatives in MULTI_REQ[job])


def allows_asi(job,level):
    return level in ({4,8,12,16,19}|{"战士":{6,14},"游荡者":{10}}.get(job,set()))


def combined_slots(c):
    casters=[book_view(c,j) for j in c["class_levels"] if j!="邪术师" and characters.slot_max(book_view(c,j))]
    if len(casters)==1: return characters.slot_max(casters[0])
    caster_level=sum((v["level"]+1)//2 if v["class"]=="奇械师" else v["level"]//(2 if v["class"] in {"圣武士","游侠"} else 3 if v["subclass"] in {"奥法骑士","诡术师"} else 1) for v in casters)
    return SLOTS[caster_level-1][:] if caster_level else []


def class_grants(c,job,op):
    n=c["class_levels"][job]
    if job=="奇械师" and n>=2:
        known=c.setdefault("infusions_known",[])
        if "infusions_known" in op:
            selected=checks.names(op["infusions_known"],"已知注法")
            limit=4+2*sum(n>=level for level in (6,10,14,18))
            checks.require(len(selected)<=limit and len(set(known)-set(selected))<=1,"已知注法超过上限或一次替换超过一项")
            c["infusions_known"]=selected
            c["infused_items"]={item:infusion for item,infusion in c.get("infused_items",{}).items() if infusion in selected}
    if n==1 and len(c["class_levels"])>1 and job in {"游侠","游荡者","吟游诗人"}:
        pool=list(SKILL) if job=="吟游诗人" else CLASS[job][4].split()
        c["skills"]+=select(op.get("skills"),1,pool,"兼职技能",c["skills"])
        if job=="吟游诗人": c["tools"]+=select(op.get("instruments"),1,character_data.INSTRUMENTS,"乐器",c["tools"])
        if job=="游荡者" and "盗贼工具" not in c["tools"]: c["tools"].append("盗贼工具")
    if job=="游荡者" and n in {1,6} or job=="吟游诗人" and n in {3,10}:
        eligible=c["skills"]+(["盗贼工具"] if job=="游荡者" else [])
        picks=op.get("expertise")
        if picks is not None:picks=[rules_catalog.SKILL_ALIAS.get(s,s) for s in checks.names(picks,"专精")]
        c.setdefault("expertise",[]).extend(select(picks,2,eligible,"专精",c.get("expertise",[])))
    if job in {"圣武士","游侠"} and n==2 or job=="战士" and n==1:
        pool="防御 对决 巨武器战斗 守护".split() if job=="圣武士" else "箭术 防御 对决 双武器战斗".split() if job=="游侠" else "箭术 防御 对决 巨武器战斗 守护 双武器战斗".split()
        existing=fighting_styles(c)
        style=select([op["style"]] if "style" in op else None,1,pool,"战斗风格",existing)[0]
        c["styles"]=[*existing,style];c["style"]=style
    if not c["unarmored_class"] and job in {"武僧","野蛮人"}: c["unarmored_class"]=job


def level_up(state,op,out):
    from books.library import xp_thresholds, class_rows
    from engine import advancement as growth_pending
    c=checks.actor(state,op.get("actor","hero"));init_card(c);total=c["level"]
    checks.require(total<20 and c["xp"]>=xp_thresholds()[total],"尚未达到下一级经验阈值")
    growth_pending.guard(state,op.get("actor","hero"),op)
    job=supplements.ALIASES.get(op.get("class"),op.get("class",c["class"]))
    checks.require(job in CLASS,"指定升级职业")
    if job not in c["class_levels"]:
        checks.require(all(qualify(c,j) for j in [*c["class_levels"],job]),"兼职需同时满足原职业与新职业的属性先决条件（PHB 163）")
    oldslots=c["slots"][:];oldmax=c["slot_max"][:]
    pure_pact=len(c["class_levels"])==1 and c["class"]=="邪术师"
    pact=c.get("pact",{})
    oldpact=oldmax[-1]-oldslots[-1] if pure_pact and oldmax else pact.get("max",0)-pact.get("remaining",0)
    pearl_converted=pact.get("pearl_converted",0)
    pearl_slots=pact.get("pearl_slots",0)
    if pure_pact and c.get("pearl_converted"):
        pearl_converted=sum(c.pop("pearl_converted").values())
        pearl_slots=oldslots[2]
    if pure_pact: oldslots=[];oldmax=[]
    old_con=checks.mod(c,"con")
    c["level"]=total+1
    n=c["class_levels"][job]=c["class_levels"].get(job,0)+1
    grant_save_proficiencies(c)
    rules_dmg_options.accept_on_card(c,op)
    view=book_view(c,job); view["subclass"]=characters.choose_subclass(view,op)
    c["subclasses"][job]=view["subclass"]; c["subclass"]=c["subclasses"][c["class"]]
    has_tough="健壮" in c["feats"]
    if allows_asi(job,n):
        if op.get("feat"):
            checks.require(not op.get("asi"),"专长和属性提升二选一")
            take_feat(c,op["feat"],op.get("feat_choices",{}))
        else:
            attrs=op.get("asi")
            checks.require(isinstance(attrs,list) and len(attrs)==2 and all(a in ABILITIES for a in attrs),"选择两点属性提升 asi 或一个 feat")
            for a in attrs:
                checks.require(c["abilities"][a]<20,"属性提升不得超过20");c["abilities"][a]+=1
    else: checks.require(not op.get("feat"),"本职业等级没有专长选择")
    if job=="野蛮人" and n==20:
        rules_primal.grant_champion(c,out)
    die=CLASS[job][0]
    method=op.get("hp_method","fixed")
    checks.require(method in ("fixed","rolled"),"升级生命值请选择职业固定值或由系统掷骰")
    base=die//2+1
    if method=="rolled":
        base=checks.dice(die)
        checks.record(state,out,f"{job}升级生命骰：1d{die} [{base}]，体质调整值 {checks.mod(c,'con'):+}。",[base])
    hp=max(1,base+checks.mod(c,"con"))+int(c["race"]=="丘陵矮人")+int(view["subclass"]=="龙族血脉")+2*has_tough+(checks.mod(c,"con")-old_con)*total
    c["max_hp"]+=hp;c["hp"]+=hp if c["status"]=="alive" else 0
    pool=c["hit_pool"].setdefault(str(die),{"max":0,"remaining":0});pool["max"]+=1;pool["remaining"]+=1;c["hit_dice"]+=1
    from engine import rules_paths
    new_secrets=rules_paths.choose_secrets(c,view,op)
    spell_op=dict(op)
    if new_secrets: spell_op["spells"]=list(dict.fromkeys(op.get("spells",[])+new_secrets))
    selected=checks.names(op["prepared"],"准备法术") if job in characters.PREPARED and "prepared" in op else None
    if job in characters.PREPARED-{"法师"} and "spells" in op:
        spell_pool=characters.spells_for(view)
        names=[characters.SPELL_ALIAS.get(s,s) for s in checks.names(op["spells"],"法术")]
        ranked=[s for s in names if spell_pool.get(s,0)>0 or s in view["domain_spells"]]
        if ranked:
            if selected is not None:checks.require(set(ranked)==set(selected),"本次指定了两份不同的准备清单。")
            selected=ranked
        spell_op["spells"]=[s for s in names if s not in ranked]
    daily=list(view["prepared"]) if job in characters.PREPARED else None
    old_spells=view["spells"]
    if view["subclass"]=="奥法骑士":
        from engine import knight_spells
        spell_op=knight_spells.prepare(view,spell_op,old_spells)
    elif c.get("subclasses",{}).get("战士")=="奥法骑士" and "replace_spell" in op:
        checks.require(False,"替换奥法骑士已知法术需要提升战士职业等级。")
    characters.set_magic(view,spell_op,old_spells,daily=daily)
    if view["subclass"]=="奥法骑士":knight_spells.remember(c,view,spell_op,old_spells)
    if job in characters.PREPARED and n==(2 if job=="圣武士" else 1):
        c.setdefault("initial_preparation",[]).append(job)
    store_book(c,job,view)
    class_grants(c,job,op)
    # Shared class resources follow the largest allowance, never a sum of grants.
    resources={}
    for j in c["class_levels"]:
        cv=book_view(c,j);cv["resources"]={};characters.class_features(cv)
        for key,v in cv["resources"].items():
            if key not in resources or v["max"]>resources[key]["max"]: resources[key]=v
    for name,v in resources.items():
        old=c["resources"].get(name,{"max":0,"remaining":0})
        v["remaining"]=max(0,v["max"]-(old["max"]-old["remaining"])); c["resources"][name]=v
    if "邪术师" in c["class_levels"]:
        pm=characters.slot_max(book_view(c,"邪术师"))
        c["pact"]={"rank":len(pm),"max":sum(pm),"remaining":max(0,sum(pm)-oldpact)}
    if list(c["class_levels"])==["邪术师"]:
        p=c["pact"];c["slot_max"]=[0]*(p["rank"]-1)+[p["max"]];c["slots"]=[0]*(p["rank"]-1)+[p["remaining"]]
        if pearl_converted:
            c["pearl_converted"]={str(p["rank"]):pearl_converted}
            c["slots"][2]=pearl_slots
    else:
        new=combined_slots(c)
        c["slots"]=[max(0,num+(oldslots[i] if i<len(oldslots) else 0)-(oldmax[i] if i<len(oldmax) else 0)) for i,num in enumerate(new)]
        c["slots"].extend(oldslots[len(new):])
        c["slot_max"]=new
        if pearl_converted:
            c["pact"].update(pearl_converted=pearl_converted,pearl_slots=pearl_slots)
    c["features"]=[row if len(c["class_levels"])==1 else j+" · "+row for j,lv in c["class_levels"].items() for row in class_rows(j)[:lv]]
    from engine import rules_paths
    rules_paths.refresh(c,job,op)
    rules_paths.special_grants(c,job,n,op)
    grant_class_languages(c)
    if selected is not None:
        prepare(state,{"actor":op.get("actor","hero"),"class":job,"prepared":selected},out,"",state["minutes"])
    refresh_race(c);c["armor_training"]=armor_types(c);characters.recalc_ac(c)
    growth_pending.remove(state,op.get("actor","hero"))


def spell_context(c,op,s):
    gift=c.get("gift_spells",{}).get(s)
    if (op.get("ritual") and op.get("innate") and (not gift or gift["source"]!="链之魔契" or op.get("gift_source")=="仪式施法者")
            and (entry:=ritual_entry(c,s))):
        gift=entry
    matches=[j for j,b in c.get("spellbooks",{}).items() if s in b["spells"] or s in b["domain_spells"]]
    job=op.get("spell_class")
    if job: checks.require(job in matches,"此职业尚未学习或准备该法术")
    elif matches:
        job=next((j for j in matches if s in c["spellbooks"][j]["prepared"] or s in c["spellbooks"][j]["domain_spells"]),matches[0])
    if gift and (not job or op.get("innate") or (gift["source"].startswith("法术精通") or gift["source"]=="招牌法术") and op.get("rank",gift["rank"])==gift["rank"] and (not gift["resource"] or c["resources"][gift["resource"]]["remaining"])):
        if gift["source"].startswith("法术精通"): checks.require(s in c["spellbooks"]["法师"]["prepared"],"法术精通仍需准备")
        if gift["source"]=="书之魔契": checks.require(c["inventory"].get("影之书"),"需要随身携带影之书")
        if gift["source"]=="仪式施法者": checks.require(op.get("ritual") and c["inventory"].get("仪式书"),"仪式书法术须持书仪式施放")
        return gift["rank"],gift["ability"],gift["source"],None,gift
    checks.require(job,"没有可用的这个法术")
    v=book_view(c,job); rank=v["domain_spells"].get(s,characters.spells_for(v).get(s))
    checks.require(rank is not None,"找不到法术环阶")
    checks.require(not rank or s in v["prepared"] or s in v["domain_spells"] or job=="法师" and op.get("ritual"),"尚未准备法术")
    return rank,CASTER.get(job,"int"),job,v,None


def pact_slot_display(c):
    pact=c.get("pact",{})
    if not pact or not pact.get("max"):return {}
    standalone=list(c.get("class_levels",{}))==["邪术师"]
    pearl=(c["slots"][2] if standalone and pact["rank"]>3 and len(c.get("slots",[]))>=3
           else pact.get("pearl_slots",0))
    return {**pact,"pearl_slots":pearl,"standalone":standalone}


def flexible_slots(c,rank):
    return c.get("flexible_slots",{}).get(str(rank),0)


def spend_slot(c,level,op):
    regular={i+1:n for i,n in enumerate(c["slots"]) if n and i+1>=level}
    pact=c.get("pact",{})
    standalone=list(c["class_levels"])==["邪术师"]
    pr=pact.get("rank",0) if pact.get("remaining",0)>0 and not standalone else 0
    options=set(regular)
    if pr>=level:options.add(pr)
    pearl=pact.get("pearl_slots",0)>0 and level<=3
    if pearl:options.add(3)
    if not options:raise checks.ActionUnavailable("法术位用尽或缺少所需环阶",op.get("actor","hero"))
    rank=op.get("rank",(3 if pearl else pr) if op.get("pact") and (pearl or pr) else min(options))
    if rank not in options:raise checks.ActionUnavailable("缺少该环阶法术位",op.get("actor","hero"))
    if pearl and rank==3 and (op.get("pact") or rank not in regular):
        pact["pearl_slots"]-=1
    elif (op.get("pact") or rank not in regular) and not standalone:
        checks.require(rank==pr,"契约位环阶不符");pact["remaining"]-=1
    else:
        if flexible_slots(c,rank):
            c["flexible_slots"][str(rank)]-=1
        c["slots"][rank-1]-=1
        if standalone and pact:pact["remaining"]=c["slots"][pact["rank"]-1]
    return rank


PREPARATION_SOURCES={"法师":"phb:r114-1250","牧师":"phb:r58-157","德鲁伊":"phb:r66-638","圣武士":"phb:r84-1408"}

if sid:=supplements.SOURCES.get(("class_feature","施法")):
    PREPARATION_SOURCES["奇械师"]=sid


def preparation_source(card,op):
    from books import library
    job=op.get("class",card.get("class"))
    sid=PREPARATION_SOURCES.get(job)
    if not sid:return None
    hit=library.read(sid)
    text=hit["text"]
    quote=text[text.index("你可以在完成长休后"):].strip()
    if hit["kind"]=="tce":quote=quote.splitlines()[0]
    return hit,{"id":sid,"title":hit["title"],"quote":quote}


def prepare(state,op,out,request,group_start):
    key=op.get("actor","hero")
    c=checks.actor(state,key)
    job=op.get("class",c["class"])
    checks.require(job in c["class_levels"] and job in characters.PREPARED,"该职业没有更换每日准备法术能力")
    view=book_view(c,job)
    pool=characters.spells_for(view)
    cantrips=[s for s in view["spells"] if pool.get(s)==0]
    if "prepared" in op:
        chosen=checks.names(op["prepared"],"准备法术")
    else:
        checks.require(job!="法师" and "spells" in op,"请指定更换后的准备法术清单。")
        all_names=checks.names(op["spells"],"职业法术")
        checks.require({s for s in all_names if pool.get(s)==0}==set(cantrips),"准备法术不可更换戏法")
        chosen=[s for s in all_names if s not in cantrips]
    chosen=[characters.SPELL_ALIAS.get(s,s) for s in chosen]
    chosen=[s for s in chosen if s not in view["domain_spells"]]
    max_rank=len(characters.slot_max(view))
    cap=preparation_limit(view)
    checks.require(max_rank and len(set(chosen))==len(chosen) and len(chosen)<=cap and all(pool.get(s,0)>0 for s in chosen),"准备清单超出该职业的数量或法术表。")
    above_limit=[f"{name}（{pool[name]}环）" for name in chosen if pool[name]>max_rank]
    checks.require(not above_limit,f"{job} {view['level']} 级目前只能准备至 {max_rank} 环。超出环阶："+"、".join(above_limit)+"。")
    if job=="法师":
        missing=[name for name in chosen if name not in view["spells"]]
        checks.require(not missing,"准备的法术必须已记入你的法术书。尚未收录："+"、".join(missing)+"。")
    if set(chosen)==set(view["prepared"]):
        out.append(f"{c['name']}沿用现有{job}准备清单。")
        return
    now=state["minutes"];rest=c.get("prepared_at")
    window=state.get("daily_preparation",{})
    continuing=rest is not None and window.get("rest")==rest and window.get("through")==now
    first=job in c.get("initial_preparation",[])
    resting=rest is not None and (rest==now or continuing)
    checks.require(first or resting,"只可在长休结束时更换准备法术")
    checks.require(not state["combat"].get("active") and c.get("status")=="alive" and not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"角色须能在休整后行动并专心准备。")
    if job=="法师":
        checks.require(c["inventory"].get("法术书",0)>0 and "目盲" not in rules_conditions.all_names(c),"更换法师准备清单需要能够研读自己携带的法术书。")
    if not continuing:window={"rest":rest,"through":now,"finished":{}}
    finished=window["finished"].setdefault(key,{})
    checks.require(job not in finished,"本次长休后已经更换过这个职业的准备清单。")
    duration=sum(pool[s] for s in chosen)
    together=bool(re.search("同时|一起|一同",request or "")) and not re.search("然后|先后|依次|轮流",request or "")
    start=max([group_start,*finished.values()]) if together else now
    end=start+duration
    initiative.clock(state,max(0,end-now))
    finished[job]=end
    window["through"]=state["minutes"]
    if resting:state["daily_preparation"]=window
    if first:
        c["initial_preparation"].remove(job)
        if not c["initial_preparation"]:c.pop("initial_preparation")
    view["prepared"]=chosen
    if job!="法师":view["spells"]=cantrips+chosen
    store_book(c,job,view)
    out.append(f"{c['name']}花了 {duration} 分钟{'研读法术书' if job=='法师' else '祈祷和冥想'}，已更新{job}准备法术。")


def preparation_limit(view):
    if view["class"] not in characters.PREPARED or not characters.slot_max(view):return 0
    return max(1,preparation_levels(view)+checks.mod(view,rules_catalog.CASTER[view["class"]]))


def preparation_levels(view):
    return view["level"]//2 if view["class"] in {"奇械师","圣武士"} else view["level"]


def scribe_terms(c,op):
    name=op.get("spell")
    ritual=op.get("ritual",False)
    if ritual:
        feat=c["choices"].get("专长·仪式施法者")
        checks.require(feat and c["inventory"].get("仪式书"),"缺少仪式施法者专长和仪式书")
        job=feat["spell_class"];maxrank=(c["level"]+1)//2
        checks.require(not ritual_entry(c,name) and "仪式" in spell_details().get(name,{}).get("school",""),"只能抄录新仪式法术")
    else:
        job="法师";checks.require(job in c["spellbooks"] and c["inventory"].get("法术书"),"须为带有法术书的法师")
        maxrank=len(characters.slot_max(book_view(c,job)))
        checks.require(name not in c["spellbooks"][job]["spells"],"法术书已记录")
    rank=tables()[0][job].get(name)
    checks.require(rank and 0<rank<=maxrank,"该环阶或职业无法抄录")
    school=c["subclasses"].get(job,"")[:2]
    discount=not ritual and bool(school) and school in spell_details()[name]["school"]
    fee=(25 if discount else 50)*rank
    minutes=60*rank*(1 if discount else 2)
    return job,rank,fee,minutes


def scribe(state,c,op,out,request=None):
    from engine.trade import _pay
    from books import written_spells as spell_copy
    name=op.get("spell");item=op.get("item")
    checks.require(not state["combat"].get("active"),"战斗中无法抄录")
    checks.require(c.get("status")=="alive" and not rules_conditions.all_names(c)&(rules_conditions.INCAPACITATED|{"目盲"}),"抄录者需要能够行动并读到原本的符号。")
    kind,contents=spell_copy.written_spells(item)
    checks.require(name in contents and c["inventory"].get(item,0)>0,"背包内须有确实记载此法术的具名法术卷轴或法术书。")
    ritual=op.get("ritual",False)
    job,rank,fee,minutes=scribe_terms(c,op)
    from engine.scribe_budget import respect_budget
    respect_budget(request,fee,minutes)
    _pay(c["inventory"],fee*100)
    initiative.clock(state,minutes)
    success=True
    if kind=="scroll":
        success=checks.resolve_check(state,{"actor":op.get("actor","hero"),"reason":"从法术卷轴抄录"+name+"（智力·奥秘）",
                                      "ability":"int","skill":"奥秘","dc":10+rank},out)
        c["inventory"][item]-=1
    dest="仪式书" if ritual else "法术书"
    c.setdefault("transcriptions",[]).append({"spell":name,"item":item,"scroll":kind=="scroll","book":dest,
                                             "success":success,"fee":fee,"minutes":minutes,"finished":state["minutes"]})
    cost=f"耗时 {minutes} 分钟，花费 {fee} 金币。"
    if kind=="scroll":cost+="这张卷轴已被摧毁。"
    if not success:
        out.append(f"{c['name']}没能从{item}抄成{name}。{cost}")
        return False
    if ritual: innate(c,name,rank,CASTER[job],"仪式施法者")
    else:
        book=book_view(c,job);book["spells"]=book["spells"]+[name];store_book(c,job,book)
        c.setdefault("scribed",[]).append(name)
    out.append(f"{c['name']}已将{name}抄入{dest}。{cost}")
    return True


def roll_abilities(state,role,out):
    from engine import ability_generation
    ability_generation.roll(state,role,out)


def wealth_rule(job):
    from books.library import read
    source=read("phb:r143-523")
    match=re.search(r"^"+re.escape(job)+r" (\d)d4(?:[×x](10))? gp",source["text"],re.M)
    checks.require(match,"未找到职业起始财富表")
    evidence={"id":source["id"],"title":source["title"],"quote":match[0]}
    return int(match[1]),int(match[2] or 1),evidence


def starting_wealth(state,job,op,out):
    from books.library import item
    from engine.trade import _pay
    checks.require(not op.get("equipment"),"购买起装与职业预设装备二选一")
    count,multiplier,source=wealth_rule(job)
    faces=[checks.dice(4) for _ in range(count)]
    amount=sum(faces)*multiplier
    checks.record(state,out,f"起始财富（PHB 143）{faces} × {multiplier} = {amount} 金币",faces,total=amount,source=source["id"])
    inv={"金币":amount}
    shopping=op.get("shopping",[])
    checks.require(isinstance(shopping,list) and len(shopping)<=64,"shopping 应是购买清单")
    for entry in shopping:
        checks.require(isinstance(entry,dict) and isinstance(entry.get("item"),str),"装备需要手册名称")
        rec=item(entry["item"]);checks.require(rec,"起始购买须采用装备价目表")
        lots=checks.integer(entry.get("lots",1),1,1000,"购买份数");_pay(inv,lots*rec["price_cp"])
        name=rec["name"];inv[name]=inv.get(name,0)+lots*rec["lot_size"]
    return inv


def custom_background(op):
    data=op.get("custom_background")
    if data is None:return None
    from engine.custom_background import normalize
    return normalize(op,data)


def armor_penalty(c):
    if "armor" not in c:return False
    category=armor_category(c["armor"])
    return (category and category not in c.get("armor_training",armor_types(c))) or (c.get("shield",False) and "盾牌" not in c.get("armor_training",armor_types(c)))


def armor_category(name):
    name=characters.enchanted(name,characters.ARMOR)[0]
    if not name:return ""
    return "轻甲" if name in {"布甲","皮甲","镶钉皮甲"} else "中甲" if characters.ARMOR.get(name,(0,0))[1]==2 else "重甲"


def walk_speed(c):
    base=c.get("speed",30)
    if "race" not in c:return base
    job=c.get("class_levels",{c["class"]:c["level"]})
    base+=10*int("灵活移动" in c.get("feats",[]))
    if job.get("野蛮人",0)>=5 and armor_category(c.get("armor"))!="重甲":base+=10
    monk=job.get("武僧",0)
    if monk>=2 and not c.get("armor") and not c.get("shield"):
        base+=10+5*sum(monk>=n for n in (6,10,14,18))
    if rules_mobility.striding_boots(c):return max(30,base)
    if c["abilities"]["str"]<{"链甲":13,"板条甲":15,"板甲":15}.get(characters.enchanted(c.get("armor"),characters.ARMOR)[0],0) and "矮人" not in c["race"]:base-=10
    return max(0,base)


def bind_rule_extensions(
    *, attacks_provider, initiative_provider, rules_dmg_options_provider, rules_images_provider,
    rules_mobility_provider, rules_primal_provider, rules_shillelagh_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, initiative, rules_dmg_options, rules_images, rules_mobility, rules_primal
    global rules_shillelagh
    attacks = attacks_provider
    initiative = initiative_provider
    rules_dmg_options = rules_dmg_options_provider
    rules_images = rules_images_provider
    rules_mobility = rules_mobility_provider
    rules_primal = rules_primal_provider
    rules_shillelagh = rules_shillelagh_provider
