from engine import ability_generation
from engine.character_data import (ARMOR, GEAR_DEFAULT, INSTRUMENTS, BARD_FOCI, ARCANE_FOCI, HOLY_FOCI, DRUID_FOCI, CLASS_FOCI, CASTING_GEAR, SPELL_ALIAS, PREPARED, CANTRIPS, KNOWN, SPELL_DEFAULT, DOMAIN)
from books.catalog import ABILITIES
from books.catalog import BACKGROUND
from books.catalog import BACKGROUND_ALIAS
from books.catalog import BACKGROUND_GEAR
from books.catalog import BG_VARIANTS
from books.catalog import CASTER
from books import supplements
from books.catalog import CLASS
from collections import Counter
from books.catalog import RACE
from books.catalog import RACE_ALIAS
from books.catalog import SKILL
from books.catalog import SKILL_ALIAS
from books.catalog import SLOTS
from books.catalog import SPELL_NAMES
from books.catalog import START
from books.catalog import SUBCLASS
from engine import rules_inspiration as inspiration
import re
from books.catalog import tables
import uuid
from engine import checks
































def enchanted(name,catalog,card=None):
    """Permanent fixed +1/+2/+3 PHB-base equipment, using the exact inventory key."""
    if not isinstance(name,str):return "",0
    if name in catalog:return name,0
    normalized="".join(name.translate(str.maketrans("＋（）","+()")).split())
    match=re.fullmatch(r"(?:\+([123])(.+)|(.+?)\(?\+([123])\)?)",normalized)
    if match:
        base=match[2] or match[3]
        if base in catalog:return base,int(match[1] or match[4])
    if name and isinstance(catalog,dict):
        spec=book_actions.equipment(name)
        if spec.get("base") in catalog:
            active=not spec["need"] or card and name in card.get("attuned",[])
            return spec["base"],spec["bonus"] if active else 0
    return "",0


def weapon_data(name,card=None):
    weapons=tables()[1]
    if name in ("挽缆栓（短棒）", "挽索钉"):
        return {**weapons["短棒"], "base": "短棒", "bonus": 0}
    if name in ("蜘蛛法杖","防护法杖"):
        weight=6 if name=="蜘蛛法杖" else 3
        staff=weapons["长棍"]
        return {**staff,"base":"长棍","bonus":0,"magical":True,
                "traits":re.sub(r"^\d+\s*磅",f"{weight} 磅",staff["traits"])}
    base,bonus=enchanted(name,weapons,card)
    return {**weapons[base],"base":base,"bonus":bonus} if base else {}


def slot_max(card):
    job,level=card["class"],card["level"]
    if job=="邪术师":
        rank=min(5,(level+1)//2)
        return [0]*(rank-1)+[1 if level==1 else 2 if level<11 else 3 if level<17 else 4]
    if job=="奇械师":level=(level+1)//2
    elif job in {"游侠","圣武士"}:
        level=(level+1)//2 if level>=2 else 0
    elif card.get("subclass") in {"奥法骑士","诡术师"}:
        level=(level+2)//3 if level>=3 else 0
    elif job not in CASTER:
        level=0
    return SLOTS[level-1][:] if level else []


def ac_components(card):
    parts=_ordinary_ac_components(card)
    total=sum(v for _,v in parts)
    if total<16 and "树肤术" in effects.effect_names(card):
        parts.append(("树肤术下限",16-total))
    return parts


def _ordinary_ac_components(card):
    """Signed AC contributions before applying a minimum."""
    if profile:=forms.active(card):
        parts=[(profile["name"],profile["ac"])]
        if forms.wild(card):
            ordinary=ac_components({**card,"form_state":{}})
            if card.get("armor"):return ordinary
            specials=[(n,v) for n,v in ordinary if n in {"盾牌","已穿戴魔法物品","加速术","虔诚护盾","护盾术"} or "盾牌" in n and "魔法加值" in n]
            natural=parts+specials
            return max((natural,ordinary),key=lambda xs:sum(v for _,v in xs))
        if any(e["name"]=="法师护甲" for e in card.get("effects",[])) and 13+checks.mod(card,"dex")>profile["ac"]:
            parts=[("法师护甲",13),("敏捷",checks.mod(card,"dex"))]
        from engine.rules_effects import ac_bonus
        return parts+ac_bonus(card)
    dex = checks.mod(card,"dex")
    armor = card.get("armor","")
    hands = card.get("hands") or {}
    shield = card.get("shield",False)
    feats = card.get("feats") or []
    effects = {effect["name"] for effect in card.get("effects",[])}
    if armor:
        armor_base,enhancement=enchanted(armor,ARMOR,card)
        base,cap = ARMOR[armor_base]
        parts = [(armor_base,base)]
        if enhancement:parts.append((armor+" · 魔法加值",enhancement))
        if cap:
            if cap == 2:
                cap += int("中甲大师" in feats)
                parts.append((f"敏捷（最高 +{cap}）",min(dex,cap)))
            else:
                parts.append(("敏捷",dex))
    else:
        parts = [("无甲",10),("敏捷",dex)]
        unarmored = card.get("unarmored_class",card.get("class"))
        if unarmored == "野蛮人":
            parts.append(("体质 · 无甲防御",checks.mod(card,"con")))
        if unarmored == "武僧" and not shield:
            parts.append(("感知 · 无甲防御",checks.mod(card,"wis")))
        dragon = "龙族血脉" in [card.get("subclass"),*(card.get("subclasses") or {}).values()]
        if ("法师护甲" in effects or dragon) and 13+dex >= sum(v for _,v in parts):
            parts = [("法师护甲" if "法师护甲" in effects else "龙族体魄",13),("敏捷",dex)]
    styles = build.fighting_styles(card)
    if armor and "防御" in styles: parts.append(("防御战斗风格",1))
    if shield:
        parts.append(("盾牌",2))
        label=hands.get("off","");_,enhancement=enchanted(label,{"木盾","盾牌"})
        if enhancement:parts.append((label+" · 魔法加值",enhancement))
    parts.extend((name,v) for name,v in (("护盾术",5),("加速术",2),("虔诚护盾",2)) if name in effects)
    if "双持客" in feats and not shield:
        held=[weapon_data(hands.get(slot)) for slot in ("main","off")]
        if all("近战" in w.get("category","") and "双手" not in w.get("traits","") for w in held):
            parts.append(("双持客",1))
    from engine.item_actions import magic_bonus
    accessory_bonus=magic_bonus(card,"AC")
    if accessory_bonus:parts.append(("已穿戴魔法物品",accessory_bonus))
    if "防护法杖" in hands.values() and "防护法杖" in card.get("attuned",[]):
        parts.append(("防护法杖",1))
    return parts


def recalc_ac(card):
    card["ac"] = sum(v for _,v in ac_components(card))


def starting_focus_options(group):
    categories={"奥术法器":ARCANE_FOCI,"德鲁伊法器":DRUID_FOCI,"圣徽":HOLY_FOCI}
    return {item.split("（",1)[0]:item for category in group.split("|")
            for item in sorted(categories.get(category,set())-{category})}


def starting_gear_groups(job):
    return ["|".join([group,*starting_focus_options(group)]) for group in START[job].split(",")]


def starting_gear(job, background, choices):
    weapon=tables()[1]
    groups=START[job].split(",")
    checks.require(choices is None or isinstance(choices,list) and len(choices)==len(groups),
            "equipment 须按装备组选齐："+START[job])
    result=Counter()
    for i,group in enumerate(groups):
        default=group.split("|")[0].split("+")
        checks.require(not choices or isinstance(choices[i],str),"装备组应为字符串")
        selected=choices[i].split("+") if choices else [GEAR_DEFAULT.get(t,t) for t in default]
        focus_options=starting_focus_options(group)
        if len(selected)==1 and (selected[0] in focus_options or selected[0] in focus_options.values()):
            result[focus_options.get(selected[0],selected[0])]+=1
            continue
        def matches(want,have):
            if want==have: return True
            if want=="乐器" and have in INSTRUMENTS: return True
            return want in GEAR_DEFAULT and have in weapon and weapon[have]["category"].startswith(want)
        checks.require(any(len(selected)==len(option.split("+")) and all(matches(w,h) for w,h in zip(option.split("+"),selected)) for option in group.split("|")),f"第{i+1}装备组合法选项：{group}")
        for item in selected: add_token(result,item)
    from books.catalog import PACKS
    for pack,contents in PACKS.items():
        if result.pop(pack,0):
            for token in contents.split(): add_token(result,token)
    for item in BACKGROUND_GEAR[background].split(): add_token(result,item)
    return dict(result)


def add_token(counter,item):
    name,_,num=item.partition("*")
    counter[name]+=int(num or 1)


def spells_for(card):
    job=card["class"]
    if card["subclass"] in {"奥法骑士","诡术师"}: job="法师"
    pool=tables()[0].get(job,{})
    if job=="吟游诗人": return {**pool,**card.get("secret_spells",{})}
    if job=="邪术师":
        from engine.rules_paths import PATRON
        extra=PATRON.get(card["subclass"],"").split()
        return {**pool,**{s:i//2+1 for i,s in enumerate(extra)}}
    return pool


def spell_counts(card):
    job,level=card["class"],card["level"]
    half=job in {"游侠","圣武士","奇械师"}
    magic=card["subclass"] in {"奥法骑士","诡术师"}
    if magic: return (3 if card["subclass"]=="诡术师" else 2)+int(level>=10),[3,4,4,4,5,6,6,7,8,8,9,10,10,11,11,11,12,13][level-3]
    cantrips=CANTRIPS.get(job,0)
    cantrips+=int(cantrips>0)*(int(level>=4)+int(level>=10))
    if job=="奇械师":cantrips=2+int(level>=10)+int(level>=14)
    if job=="法师": known=6+2*(level-1)+len(card.get("scribed",[]))
    elif job in KNOWN: known=KNOWN[job][level-1]
    elif job in PREPARED: known=max(1,(level//2 if half else level)+checks.mod(card,CASTER[job])) if slot_max(card) else 0
    else: known=0
    if job=="吟游诗人":
        secret_tricks=sum(k==0 for k in card.get("secret_spells",{}).values())
        cantrips+=secret_tricks;known+=2*int(card["subclass"]=="逸闻学院" and level>=6)-secret_tricks
    return cantrips,known


def set_magic(card, op, old=None, *, daily=None):
    pool=spells_for(card)
    if card["class"]=="法师":
        extra=set(card.get("choices",{}).get("精通次级幻影",[]))-set(old or [])
        if extra:pool={s:rank for s,rank in pool.items() if s not in extra}
    rank=len(slot_max(card))
    cantrips,known=spell_counts(card)
    domain=[SPELL_NAMES.get(s,s) for s in supplements.DOMAIN_SPELLS.get(card["subclass"],DOMAIN.get(card["subclass"],"")).split()[:min(rank,5)*2]]
    divine=card["class"] in PREPARED-{"法师"}
    if divine and daily is None and "prepared" in op:
        daily=[SPELL_ALIAS.get(s,s) for s in checks.names(op["prepared"],"准备法术")]
        checks.require(len([s for s in daily if s not in domain])<=known,"准备法术数量超过本职业上限")
    if divine and daily is not None:
        daily=[s for s in daily if s not in domain]
        checks.require(all(0<pool.get(s,0)<=rank for s in daily),"准备清单含不在职业表或环阶不符的法术")
    if daily is not None and card["class"] in PREPARED-{"法师"}:
        known=len(daily)
    by_rank=sorted(pool,key=lambda s:pool[s],reverse=True) if old else list(pool)
    preferred=list(dict.fromkeys((old or [])+list(card.get("secret_spells",{}))+([] if old else SPELL_DEFAULT.get(card["class"],"").split())+by_rank))
    if divine:preferred=[s for s in preferred if s not in domain]
    schools={"诡术师":("幻术","附魔"),"奥法骑士":("防护","塑能")}.get(card["subclass"])
    if schools:
        from books.catalog import spell_details
        restricted=lambda s: not any(v in spell_details()[s]["school"] for v in schools) and pool[s]>0
        preferred=[s for s in preferred if s in pool and not restricted(s)]+[s for s in preferred if s in pool and restricted(s)]
        if card["subclass"]=="奥法骑士" and old:
            omitted=(op.get("replace_spell") or {}).get("from")
            preferred=[s for s in dict.fromkeys([*old,*preferred]) if s!=omitted]
        if card["subclass"]=="诡术师": preferred=["法师之手"]+[s for s in preferred if s!="法师之手"]
    default=[s for s in preferred if pool.get(s)==0][:cantrips]+[s for s in preferred if 0<pool.get(s,99)<=rank][:known]
    chosen=[SPELL_ALIAS.get(s,s) for s in checks.names(op.get("spells",default),"法术")]
    if divine:chosen=[s for s in chosen if s not in domain]
    if daily is not None and card["class"] in PREPARED-{"法师"}:
        chosen=[s for s in chosen if s not in pool or pool[s]==0]+daily
    checks.require(all(s in pool and pool[s]<=rank for s in chosen),"法术不在职业表或环阶过高："+str([s for s in chosen if s not in pool or pool[s]>rank]))
    for is_cantrip,limit in ((True,cantrips),(False,known)):
        remaining=limit-sum((pool[s]==0)==is_cantrip for s in chosen)
        checks.require(remaining>=0,"职业法术数量超出上限")
        chosen.extend([s for s in preferred if s not in chosen and pool.get(s,99)<=rank and (pool[s]==0)==is_cantrip][:remaining])
    checks.require(sum(pool[s]==0 for s in chosen)==cantrips and sum(pool[s]>0 for s in chosen)==known,f"法术选择应为 {cantrips} 个戏法与 {known} 个有环法术")
    if schools:
        checks.require(sum(restricted(s) for s in chosen)<=1+sum(card["level"]>=n for n in (8,14,20)),"该等级允许的跨学派法术数量已满")
        checks.require(card["subclass"]!="诡术师" or "法师之手" in chosen,"诡术师必须选择法师之手")
    if old:
        checks.require({s for s in old if pool.get(s)==0}<=set(chosen),"升级时不能替换已知戏法")
        if card["class"] in KNOWN: checks.require(len(set(old)-set(chosen))<=1,"升级时至多替换一个已知法术")
    if old and card["class"]=="法师":
        checks.require(set(old).issubset(chosen),"升级保留法术书已有法术")
    card["spells"]=chosen
    leveled=[s for s in chosen if pool[s]>0]
    if card["class"]=="法师":
        cap=max(1,card["level"]+checks.mod(card,"int"))
        prepared=checks.names(daily if daily is not None else op.get("prepared",leveled[:cap]),"准备法术")
        checks.require(set(prepared)<=set(leveled) and len(prepared)<=cap,"法师准备清单超额或不在法术书内")
        card["prepared"]=prepared
    else: card["prepared"]=leveled
    card["domain_spells"]={s:i//2+1 for i,s in enumerate(domain)}


def choose_subclass(card,op):
    level,choices=SUBCLASS[card["class"]]
    if card["class"]=="圣武士" and card.get("oath_atonement",{}).get("stage") in oath_atonement.PENDING:
        checks.require(not op.get("subclass"),"赎罪试炼完成前，升级不会恢复或更换圣誓。")
        return ""
    if card["level"]<level:
        checks.require(not op.get("subclass"),f"{level}级才能选择子职")
        return ""
    prior=card.get("subclass")
    sub=op.get("subclass",prior or choices.split()[0])
    sub=supplements.ALIASES.get(sub,sub)
    checks.require(not prior or prior==sub,"已确定的子职不可在升级时更换")
    optional=dmg_options.SUBCLASSES.get(sub)
    if optional:
        checks.require(optional==(card["class"],level),"此可选子职与职业不相符。")
        checks.require(sub in card.get("dmg_options",{}),"该可选子职尚未获准。")
    else:checks.require(sub in choices.split(),f"子职应选：{choices}")
    return sub


def roll_trinket(state,out,reason):
    from books import book_tables
    source="phb:t-dice-160-0-2"
    table=book_tables.local_tables()[source]
    face=checks.dice(table.die)
    for label,item in table.rows:
        low,high=book_tables.bounds(label,table.die)
        if low<=face<=high:
            evidence={"id":source,"title":table.hit([(label,item)])["title"],"quote":f"{label} ｜ {item}"}
            checks.record(state,out,f"{reason} d100 [{face}]：{item}。",[face],total=face,source=source,table_evidence=evidence)
            return item
    raise ValueError("饰品表中缺少本次骰面的条目")


def create(state,op,out):
    role=op.get("actor","hero")
    checks.require(role in {"hero","companion"},"actor 应为 hero 或 companion")
    old=state["party"].get(role)
    checks.require(not old or old["status"]=="dead","该角色位已有在世角色")
    job={"魔契师":"邪术师","盗贼":"游荡者","圣骑士":"圣武士","吟游诗人（诗人）":"吟游诗人","术师":"术士"}.get(op.get("class"),op.get("class")); race=RACE_ALIAS.get(op.get("race"),op.get("race"))
    bg={**BACKGROUND_ALIAS,"贤者":"智者","侍祭":"侍僧","浪人":"化外之民","民间英雄":"平民英雄","街童":"流浪儿","工会工匠":"公会工匠","江湖骗子":"骗子","孤儿":"流浪儿"}.get(op.get("background"),op.get("background"))
    if "racial_skill" in op:
        skill=checks.string(op["racial_skill"],"种族技能")
        op={**op,"racial_skill":SKILL_ALIAS.get(skill,skill)}
    if "race_skills" in op:
        racial=[SKILL_ALIAS.get(s,s) for s in checks.names(op["race_skills"],"种族技能")]
        op={**op,"race_skills":checks.names(racial,"种族技能")}
        checks.require(race in {"半精灵","变体人类"},"该种族没有自选种族技能。")
        if race=="变体人类":
            checks.require(len(racial)==1 and op.get("racial_skill",racial[0])==racial[0],"变体人类须选择一项种族技能。")
            op={**op,"racial_skill":racial[0]}
    checks.require("racial_skill" not in op or race=="变体人类","只有变体人类使用单项种族技能选择。")
    custom=build.custom_background({**op,"race":race,"class":job})
    checks.require(type(op.get("starting_wealth",False)) is bool,"请明确选择职业起始财富或范例装备。")
    if op.get("shopping"):checks.require(op.get("starting_wealth"),"自购起装须选择职业起始财富。")
    if op.get("starting_wealth"):
        checks.require(op.get("background_gear") is None,"职业起始财富与背景装备包二选一。")
    origin=custom["base"] if custom else bg
    trophy=op.get("soldier_trophy")
    if trophy is not None:
        checks.require(origin=="士兵" and not op.get("starting_wealth") and trophy in ("匕首","毁坏的武器","军旗碎片"),"士兵装备包的战利品可选匕首、毁坏的武器或军旗碎片。")
    base_bg=BG_VARIANTS.get(origin,origin)
    charm=op.get("sailor_charm")
    if charm is not None:
        checks.require(base_bg=="水手" and not op.get("starting_wealth") and charm in ("兔脚","穿孔小石头","按饰品表掷骰"),"水手装备包的护身符可选兔脚、穿孔小石头或按饰品表掷骰。")
    token=op.get("admirer_token")
    if token is not None:
        checks.require(base_bg=="艺人" and not op.get("starting_wealth") and token in ("情书","一缕头发","饰品"),"艺人装备包的倾慕者信物可选情书、一缕头发或饰品。")
    if custom:bg=checks.string(bg or "自定义背景","自定义背景名称")
    checks.require(job in CLASS,f"职业 {job} 不在当前书库，可选："+"/".join(CLASS))
    checks.require(race in RACE or race in dmg_options.RACES and race in op.get("_dmg_selected",{}),
            f"种族 {race} 需指定合法亚种，可选："+"/".join(RACE))
    checks.require(base_bg in BACKGROUND,f"背景 {bg} 不在 PHB，可选："+"/".join(BACKGROUND))
    hit,priority,saves,count,allowed=CLASS[job]
    generation=ability_generation.scores_for(state,op,priority)
    scores=dict(generation["base"])
    legacy=race in op.get("_dmg_selected",{})
    flexible=race in supplements.RACES and not RACE[race] and not legacy
    bonuses=(dmg_options.RACES[race] if legacy else RACE[race]).split()
    customize=op.get("custom_origin",False)
    if customize:
        checks.require(type(customize) is bool and bool(supplements.FEATS),"定制出身需要塔莎可选规则")
    if customize and not flexible:
        if race=="半精灵":bonuses+=["str","dex"]
        if race=="变体人类":bonuses=["str","dex"]
        increases=sorted(Counter(bonuses).values(),reverse=True)
        picks=checks.names(op.get("race_abilities",priority.split()[:len(increases)]),"定制出身属性")
        checks.require(len(picks)==len(increases) and set(picks)<=set(ABILITIES),"定制出身须为每份原有加值选不同属性")
        bonuses=[ability for ability,count in zip(picks,increases) for _ in range(count)]
    if flexible:
        picks=checks.names(op.get("race_abilities",priority.split()[:2]),"种族属性")
        checks.require(len(picks) in (2,3) and len(set(picks))==len(picks) and set(picks)<=set(ABILITIES),
                       "请选择两项不同属性（+2/+1）或三项不同属性（各+1）。")
        bonuses=([picks[0]] if len(picks)==2 else [])+picks
    checks.require("race_abilities" not in op or flexible or customize or race in {"半精灵","变体人类"},"该种族按手册使用固定属性加值。")
    if not customize and race in {"半精灵","变体人类"}:
        picks=checks.names(op.get("race_abilities",[a for a in priority.split() if race=="变体人类" or a!="cha"][:2]),race+"属性加值")
        allowed_scores=set(ABILITIES) if race=="变体人类" else set(ABILITIES)-{"cha"}
        checks.require(len(picks)==2 and set(picks)<=allowed_scores,race+"须选择两项不同的"+("非魅力属性" if race=="半精灵" else "属性"))
        bonuses+=picks
    for a in bonuses: scores[a]+=1
    generation["racial"]={a:scores[a]-generation["base"][a] for a in ABILITIES}
    skills=custom["skills"][:] if custom else BACKGROUND[base_bg].split()
    if race in {"高等精灵","木精灵","卓尔","雅灵"} and "察觉" not in skills: skills.append("察觉")
    allowed=list(SKILL) if allowed=="*" else allowed.split()
    reserved=op.get("race_skills",[]) if race=="半精灵" else [op["racial_skill"]] if race=="变体人类" and "racial_skill" in op else []
    checks.require(isinstance(reserved,list),"种族技能须是名称列表")
    if race=="变体人类" and op.get("feat")=="熟习":
        checks.require(isinstance(op.get("feat_choices",{}),dict),"专长选项须为对象")
        reserved=reserved+checks.names(op.get("feat_choices",{}).get("proficiencies",[]),"熟习专长")
    selected=[SKILL_ALIAS.get(s,s) for s in checks.names(op.get("skills",[s for s in allowed if s not in skills and s not in reserved][:count]),"职业技能")]
    checks.require(len(selected)==count and len(set(selected))==count and set(selected)<=set(allowed) and not set(selected)&set(skills),"职业技能数量、职业限制或重复熟练不符："+str(allowed))
    skills+=selected
    if race=="半精灵":
        more=checks.names(op.get("race_skills",[s for s in SKILL if s not in skills][:2]),"半精灵技能")
        checks.require(len(more)==2 and set(more)<=set(SKILL)-set(skills),"半精灵须任选两项额外技能")
        skills+=more
    inv=build.starting_wealth(state,job,op,out) if op.get("starting_wealth") else starting_gear(job,base_bg,op.get("equipment"))
    if trophy is not None:
        inv.pop("战利品")
        inv[trophy]=inv.get(trophy,0)+1
    if token is not None:
        inv.pop("仰慕者信物")
        inv[token]=inv.get(token,0)+1
    if charm is not None:
        if charm=="按饰品表掷骰":
            charm=roll_trinket(state,out,"水手护身符")
        inv.pop("护身符")
        inv[charm]=inv.get(charm,0)+1
    checks.require(type(op.get("roll_trinket",False)) is bool,"请明确是否掷建卡饰品。")
    if op.get("roll_trinket"):
        trinket=roll_trinket(state,out,"建卡饰品")
        inv[trinket]=inv.get(trinket,0)+1
    card={"id":uuid.uuid4().hex,"name":checks.string(op.get("name"),"角色名",60),"race":race,"class":job,"background":bg,
          "abilities":scores,"ability_generation":generation,"skills":skills,"saves":saves.split(),"inventory":inv,"level":1,"xp":0,"conditions":[],
          "status":"alive","hit_die":hit,"hit_dice":1,"death_success":0,"death_fail":0,"concentration":"","resources":{},
          "armor":next((k for k in inv if k in ARMOR),""),"shield":bool(inv.get("盾牌") or inv.get("木盾")),
          "last_long_rest":-1440,"effects":[]}
    if op.get("alignment"):
        checks.require(op["alignment"] in dmg_options.ALIGNMENTS,"阵营须是规则中的阵营。")
        card["alignment"]=op["alignment"]
    if job=="圣武士" and op.get("deity"):card["deity"]=checks.string(op["deity"],"守护神",80)
    dmg_options.accept_on_card(card,op)
    if custom:card["custom_background"]=custom
    card["subclass"]=choose_subclass(card,op)
    if job=="游荡者":
        expertise=checks.names([SKILL_ALIAS.get(s,s) for s in checks.names(op.get("expertise",skills[:2]),"专精")],"专精")
        checks.require(len(expertise)==2 and set(expertise)<=set(skills)|{"盗贼工具"},"专精须选两项已有技能或盗贼工具")
        card["expertise"]=expertise
    if job=="战士":
        style=op.get("style","防御")
        checks.require(style in "箭术 防御 对决 巨武器战斗 守护 双武器战斗".split(),"战斗风格无效")
        card["style"]=style
    if job=="牧师":
        checks.require(not inv.get("链甲") or card["subclass"] in {"生命领域","战争领域","风暴领域","自然领域"},"此领域没有重甲熟练")
        checks.require(not inv.get("战锤") or "矮人" in race or card["subclass"] in {"战争领域","风暴领域","死亡领域"},"战锤缺少熟练")
    card["hp"]=card["max_hp"]=hit+checks.mod(card,"con")+int(race=="丘陵矮人")+int(card["subclass"]=="龙族血脉")
    recalc_ac(card)
    card["slots"]=card["slot_max"]=slot_max(card)
    card["slots"]=card["slots"][:]
    feat_attr=build.FEAT_ABILITY.get(op.get("feat"),"").split() if race=="变体人类" else []
    feat_choice=op.get("feat_choices",{})
    checks.require(isinstance(feat_choice,dict),"专长选项须为对象")
    if race=="变体人类" and op.get("feat")=="语言学家" and "languages" in feat_choice:
        from engine import languages as player_languages
        identity={"name":card["name"],"race":race,"class":job,"background":bg}
        approved=player_languages.approved_linguist_languages(state,role,identity)
        catalog=player_languages.table()
        for language in checks.names(feat_choice["languages"],"专长语言"):
            if catalog.get(language,{}).get("ref")==player_languages.EXOTIC:
                checks.require(language in approved,"这张角色卡尚未获准用语言学家选择"+language+"。")
    defer_magic=bool(feat_attr and job in PREPARED and CASTER.get(job)==feat_choice.get("ability",feat_attr[0]))
    set_magic(card,{} if defer_magic else op)
    gear_source="职业起始财富与自购物品，玩家手册第143页" if op.get("starting_wealth") else f"{job}与{origin}起始装备，玩家手册第3至5章"
    card["inventory_history"]=[{"item":name,"quantity":num,"source":gear_source} for name,num in inv.items()]
    card["racial_spells"]={}
    checks.require("racial_spell" not in op or race=="高等精灵","只有高等精灵可以在建卡时自选一个法师种族戏法。")
    if race=="高等精灵":
        pick=op.get("racial_spell","法师之手")
        checks.require(isinstance(pick,str),"高等精灵须选一个法师戏法")
        pick=SPELL_ALIAS.get(pick,pick)
        checks.require(tables()[0]["法师"].get(pick)==0,"高等精灵须选一个法师戏法")
        card["racial_spells"][pick]=0
    if race=="森林侏儒": card["racial_spells"]["次级幻影"]=0
    if race=="提夫林": card["racial_spells"]["奇术"]=0
    if race=="卓尔": card["racial_spells"]["舞光术"]=0
    class_features(card)
    build.init_card(card,op)
    if trophy is not None:card["choices"]["士兵战利品"]=trophy
    if token is not None:card["choices"]["倾慕者信物"]=token
    if charm is not None:card["choices"]["水手护身符"]=charm
    if not op.get("starting_wealth"):
        build.choose_background_kit(card,op.get("background_gear"))
    if defer_magic:
        set_magic(card,op)
        build.store_book(card,job,card)
    if flexible or customize or race in {"半精灵","变体人类"}:
        card["choices"]["种族属性加值"]=picks
    card["choices"]["职业技能"]=selected
    if race=="半精灵":card["choices"]["种族技能"]=more
    if op.get("roleplay"):inspiration.details(card,op["roleplay"])
    if old: state["fallen"].append(old)
    ability_generation.clear(state,role)
    state["party"][role]=card
    if role=="hero":
        state.pop("unfinished_hero",None)
        state.pop("linguist_ruling",None)
    out.append(f"{card['name']} 成为{'主角' if role=='hero' else '同伴'}，1 级{job}，生命 {card['hp']}，护甲 {card['ac']}。")


def class_features(card):
    from books.library import class_rows
    rows=class_rows(card["class"])
    card["features"]=rows[:card["level"]]
    job,n=card["class"],card["level"]
    r={}
    if job=="战士": r["回气"]=(1,"short")
    if job=="战士" and n>=2: r["动作如潮"]=(1+int(n>=17),"short")
    if job=="牧师" and n>=2: r["引导神力"]=(1+int(n>=6)+int(n>=18),"short")
    if job=="德鲁伊" and n>=2: r["荒野形态"]=(2,"short")
    if job=="法师": r["奥术回想"]=(1,"long")
    if job=="奇械师":
        if n>=2:r["物品注法"]=(2+sum(n>=lv for lv in (6,10,14,18)),"active")
        if n>=7:r["灵光一闪"]=(max(1,checks.mod(card,"int")),"long")
    if job=="邪术师" and n>=20:r["魔能掌控"]=(1,"long")
    if job=="圣武士":
        r["圣疗"]=(5*n,"long"); r["神圣感知"]=(max(0,1+checks.mod(card,"cha")),"long")
        if n>=3: r["引导神力"]=(1,"short")
    if job=="武僧" and n>=2: r["气"]=(n,"short")
    if job=="术士" and n>=2: r["术法点"]=(n,"long")
    if job=="野蛮人": r["狂暴"]=(2+int(n>=3)+int(n>=6)+int(n>=12)+int(n>=17) if n<20 else 0,"long")
    if job=="吟游诗人": r["诗人激励"]=(max(1,checks.mod(card,"cha")),"long" if n<5 else "short")
    for name,(cap,rest) in r.items():
        previous=card["resources"].get(name,{})
        used=previous.get("max",0)-previous.get("remaining",0)
        card["resources"][name]={"max":cap,"remaining":max(0,cap-used),"rest":rest}
        if name=="狂暴" and n==20:card["resources"][name]["unlimited"]=True


def bind_rule_extensions(
    *, book_actions_provider, build_provider, dmg_options_provider, effects_provider,
    forms_provider, oath_atonement_provider,
):
    """Install domain providers during engine initialization."""
    global book_actions, build, dmg_options, effects, forms, oath_atonement
    book_actions = book_actions_provider
    build = build_provider
    dmg_options = dmg_options_provider
    effects = effects_provider
    forms = forms_provider
    oath_atonement = oath_atonement_provider
