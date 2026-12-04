"""Open-language follow-up choices are proposed by the same DM and applied only by the level engine."""
import re
from copy import deepcopy
from functools import lru_cache

import deepseek
import rules
import player_catalog

FIELDS={"subclass","choices","feat_choices","spells","skills","expertise","style","instruments",
        "learn_spell","unrestricted_spell","secret_spells"}
WORDS={"str":"力量","dex":"敏捷","con":"体质","int":"智力","wis":"感知","cha":"魅力"}


def feat_parameters(name):
    from quick_build import FEAT_PARAMETERS
    params=dict(FEAT_PARAMETERS.get(name,{}))
    if len(rules.build.FEAT_ABILITY.get(name,"").split())>1:params["ability"]=1
    return params


def feat_needs(name,chosen,card=None):
    labels={"element":"伤害类型","languages":"语言","weapons":"武器熟练","proficiencies":"技能或工具熟练",
            "spell_class":"施法职业","cantrips":"戏法","spell":"一环法术","rituals":"仪式法术","maneuvers":"战技"}
    needs=[]
    for key,count in feat_parameters(name).items():
        value=chosen.get(key)
        missing=count-(len(value) if isinstance(value,list) else int(value is not None))
        if missing<=0:continue
        if key=="ability":
            needs.append("选择一项属性（"+"、".join(WORDS[a] for a in rules.build.FEAT_ABILITY[name].split())+"）")
        elif key=="element" and card is not None:
            needs.append("选择一种伤害类型（"+"、".join(rules.build.available_adept_elements(card))+"）")
        elif key=="spell_class":
            needs.append("选择施法职业（"+"、".join(rules.build.feat_spell_classes(name))+"）")
        else:needs.append(f"{labels[key]} {missing} 项")
    return needs


def leaves(value):
    if isinstance(value,dict):
        return [n for child in value.values() for n in leaves(child)]
    if isinstance(value,list):
        return [n for child in value for n in leaves(child)]
    if isinstance(value,str) and 0<len(value)<=60:return [value]
    raise ValueError("升级补选需要具体的选项名称。")


def named_in(text,names):
    remaining=text
    for name in sorted(set(WORDS.get(n,n) for n in names),key=len,reverse=True):
        if name not in remaining:return False
        remaining=remaining.replace(name,"",1)
    return True


def describe_choices(options):
    return "、".join(dict.fromkeys(WORDS.get(value,value) for value in leaves(options)))


@lru_cache(maxsize=2)
def named_options(signature):
    import rules_catalog
    import rules_paths
    subclasses={name for _,items in rules.SUBCLASS.values() for name in items.split()}
    vocab={*rules_catalog.spell_details(),*rules.build.TOOLS,*rules.build.LANGUAGES,*rules_paths.MANEUVERS,*rules.SKILL,*subclasses}
    return re.compile("|".join(map(re.escape,sorted(vocab,key=lambda k:(-len(k),k)))))


def merge(before,answer):
    after=deepcopy(before)
    for key,value in answer.items():
        if isinstance(value,dict):
            if key in after and not isinstance(after[key],dict):raise ValueError("选项结构不一致。")
            after[key]=merge(after.get(key,{}),value)
        elif isinstance(value,list):
            if key in after and not isinstance(after[key],list):raise ValueError("选项结构不一致。")
            if len(value)!=len(set(value)):raise ValueError("同一组选项不能重复。")
            after[key]=list(dict.fromkeys(after.get(key,[])+value))
        elif key in after and after[key]!=value:raise ValueError("这与已确认的单项选择冲突。如需重选，可先取消这次升级。")
        else:after[key]=value
    return after


def parse(text,p):
    job=p["class"];name=p["choice"]
    if job in {"游荡者","吟游诗人"}:
        match=re.fullmatch(r"(?:我的?)?专精(?:选择|选|取)([^。！？?]+)[。！!]?",text.strip())
        if match:
            words=[w.strip() for w in re.split(r"[、，,和及与]",match[1])]
            picks=[rules.SKILL_ALIAS.get(w,w) for w in words]
            if all(w in rules.SKILL or w=="盗贼工具" for w in picks):return {"expertise":picks}
    if p["kind"]=="feat" and "spell_class" in feat_parameters(name):
        match=re.fullmatch(r"(?:"+re.escape(name)+r"的)?(?:专长)?(?:施法职业)?(?:我)?(?:先|再)?(?:选择|选)("+"|".join(rules.CLASS)+r")[。！!]?",text.strip())
        if match:return {"feat_choices":{"spell_class":match[1]}}
        if name=="魔法学徒":
            match=re.fullmatch(r"一环法术(?:先|再)?(?:选择|选)([^。！？?]+)[。！!]?",text.strip())
            if match and match[1] in rules.build.spell_details():
                return {"feat_choices":{"spell":match[1]}}
        match=re.fullmatch(r"(仪式法术|仪式|戏法)(?:先|再)?(?:选择|选)([^。！？?]+)[。！!]?",text.strip())
        if match:
            field="cantrips" if match[1]=="戏法" else "rituals"
            picks=[v.strip() for v in re.split(r"[、，,和及与]",match[2])]
            if field in feat_parameters(name) and all(v in rules.build.spell_details() for v in picks):
                return {"feat_choices":{field:picks}}
    if p["kind"]=="feat" and name=="元素导师":
        match=re.fullmatch(r"(?:伤害类型|元素|我)?(?:先|再)?(?:选择|选)(强酸|冷冻|寒冷|火焰|闪电|雷鸣)(?:伤害)?[。！!]?",text.strip())
        if match:
            return {"feat_choices":{"element":"冷冻" if match[1]=="寒冷" else match[1]}}
    if p["kind"]=="feat" and name in ("武器大师","语言学家","熟习","战技专家"):
        if name=="战技专家":
            from rules_paths import MANEUVERS
            subject,field,pool="战技","maneuvers",MANEUVERS
        elif name=="熟习":
            subject,field,pool="技能|工具|熟练项","proficiencies",[*rules.SKILL,*rules.build.TOOLS]
        elif name=="语言学家":
            subject,field,pool="语言","languages",rules.build.LANGUAGES
        else:
            subject,field,pool="武器(?:熟练)?","weapons",rules.tables()[1]
        match=re.fullmatch(r"(?:"+subject+r"|我)?(?:先|再)?(?:选择|选)([^。！？?]+)[。！!]?",text.strip())
        if match:
            picks=[word.strip() for word in re.split(r"[、，,和及与]",match[1])]
            if name=="熟习":picks=[rules.SKILL_ALIAS.get(word,word) for word in picks]
            if all(word in pool for word in picks):
                return {"feat_choices":{field:picks}}
    if p["kind"]=="feat" and "ability" in feat_parameters(name):
        choice=re.fullmatch(r"(?:这个专长|专长属性|属性)?(?:我)?(?:选择|选)(力量|敏捷|体质|智力|感知|魅力)[。！!]?",text.strip())
        if choice:
            attr=next(k for k,v in WORDS.items() if v==choice[1])
            return {"feat_choices":{"ability":attr}}
    instructions=("你是本桌DM。把本句话中明确选定的升级附加选项转换成JSON。"
        '纯补选回复用 {"options":{...}}。问题、备选、否定、另有游戏行动或语义不清时只回 {"refer":true}。'
        "逐个照录玩家自己说出的选项，不填默认值；不返回角色、等级、升级类型或已锚定的职业/子职/专长。"
        "options支持spells:[法术中文名，包括戏法]、skills、expertise、instruments、style。职业特性选择用choices:{条目名:[选定值]}。"
        "首次兼职且需子职时可用subclass。专长附加项统一用feat_choices。其spell_class为职业字符串，cantrips/rituals为数组，spell为一个法术字符串，ability用str/dex/con/int/wis/cha。")
    payload={"玩家":text,"已确定":{"职业":job,"类别":p["kind"],"选择":name},"已确认补选":p["options"],"待选":p["needs"]}
    parameters={}
    if p["kind"]=="feat":
        parameters=feat_parameters(name)
        payload["JSON格式，仅填写玩家明确给出的字段"]={"options":{"feat_choices":{
            k:["玩家说出的名称"]*n if k in {"cantrips","rituals","languages","weapons","proficiencies","maneuvers"} else "具体名称" for k,n in parameters.items()}}}
    proposal=deepseek.ask(instructions,payload,stage="升级补选",temperature=0,max_tokens=580)
    if not isinstance(proposal,dict) or proposal.get("refer"):return None
    supplied=proposal.get("options")
    if not isinstance(supplied,dict) or not supplied:return {}
    supplied=dict(supplied)
    for k,v in anchor("",p).items():
        if k not in ("op","actor") and supplied.get(k)==v:supplied.pop(k)
    for k in list(supplied):
        if k in parameters:
            nested=supplied.setdefault("feat_choices",{})
            if not isinstance(nested,dict) or k in nested and nested[k]!=supplied[k]:raise ValueError("专长选项相互矛盾。")
            nested[k]=supplied.pop(k)
    if not set(supplied)<=FIELDS:raise ValueError("请只补充这次升级的附加选项。")
    if "subclass" in supplied and p["kind"]!="multiclass":raise ValueError("已确定的子职不能通过补选替换。")
    if "feat_choices" in supplied and p["kind"]!="feat":raise ValueError("本次选择不包含这一项专长。")
    if not named_in(text,leaves(supplied)):raise ValueError("部分拟填写的选项没有在你的话中出现，请直接说明想选的名称。")
    import library
    library.prepare()
    explicit=set(named_options(library._ready).findall(text.replace(p["choice"],"")))
    if dropped:=explicit-set(leaves(supplied))-set(leaves(p["options"])):
        raise ValueError("还没有完整识别这些已点名的选项："+"、".join(sorted(dropped))+"。")
    return supplied


def added(old,new):
    def recorded(value):
        if isinstance(value,dict):value=list(value.values())
        if isinstance(value,list):return {v for child in value for v in recorded(child)}
        return {value} if isinstance(value,str) else set()
    return recorded(new)-recorded(old)


def applied_choices(before,after,p,options):
    """Require all defaultable acquisitions to match actual player-confirmed values."""
    original=set(leaves(options));actual=set();job=p["class"]
    if (sub:=after["subclasses"].get(job)) and sub!=before["subclasses"].get(job) and p["kind"]!="subclass":actual.add(sub)
    for key,items in after.get("choices",{}).items():
        prior=before.get("choices",{}).get(key,{})
        if items!=prior:actual.update(added(prior,items))
    if after["subclasses"].get(job)=="四象宗":actual.discard("元素同调")
    if p["kind"]=="feat" and len(fixed:=rules.build.FEAT_ABILITY.get(p["choice"],"").split())==1:
        actual.discard(fixed[0])
    for field in ("styles","skills","expertise","tools","languages"):
        actual.update(set(after.get(field,[]))-set(before.get(field,[])))
    if p["kind"]=="multiclass" and job=="游荡者":actual.discard("盗贼工具")
    new=after.get("spellbooks",{}).get(job,{});old=before.get("spellbooks",{}).get(job,{})
    actual.update(set(new.get("spells",[]))-set(old.get("spells",[]))-set(new.get("domain_spells",{})))
    # The unrestricted spell identifies one of the already selected wizard spells.
    missing=actual-original
    unused=original-actual-set(old.get("spells",[]))
    return missing,unused


def guarded(state,actor,op,p):
    expected=anchor(actor,p)
    rules.require(all(op.get(k)==v for k,v in expected.items() if k not in {"actor","op"}),
                  "本次升级必须保留玩家已指定的职业、子职或专长。")
    rules.require(p.get("_checking") is True and all(op.get(k)==v for k,v in p["options"].items()),
                  "本次升级仍在等待玩家明确补选；请保留角色等级和当前选择。")


def anchor(actor,p):
    op={"op":"level","actor":actor,"class":p["class"]}
    if "hp_method" in p:op["hp_method"]=p["hp_method"]
    if p["kind"] in {"feat","subclass"}:op[p["kind"]]=p["choice"]
    return op


def incomplete_feat(p,options):
    if p["kind"]!="feat":return False
    spec=feat_parameters(p["choice"])
    chosen=options.get("feat_choices",{})
    if not isinstance(chosen,dict) or set(chosen)-spec.keys():raise ValueError("附加选项不属于这个专长。")
    if "ability" in chosen:
        allowed=rules.build.FEAT_ABILITY[p["choice"]].split()
        if chosen["ability"] not in allowed:
            raise ValueError(f"「{p['choice']}」可选属性为"+"、".join(WORDS[a] for a in allowed)+"。")
    if "spell_class" in chosen and chosen["spell_class"] not in rules.build.FEAT_SPELL_CLASSES:
        raise ValueError("专长施法职业可选："+"、".join(rules.build.FEAT_SPELL_CLASSES)+"。")
    if p["choice"]=="法术射手" and (selected:=chosen.get("spell_class")):
        available=rules.build.feat_spell_classes("法术射手")
        if selected not in available:
            raise ValueError(f"《玩家手册》的{selected}法术表中没有需要攻击检定的戏法，可从"+"、".join(available)+"中选择。")
    jobs=[chosen["spell_class"]] if "spell_class" in chosen else rules.build.FEAT_SPELL_CLASSES
    if "spell" in chosen:
        tables=rules.tables()[0]
        jobs=[job for job in jobs if tables[job].get(chosen["spell"])==1]
        if not jobs:
            label=chosen.get("spell_class","魔法学徒可选职业")
            raise ValueError(f"「{chosen['spell']}」不在{label}的一环法术表中。")
    spells=chosen.get("rituals") or chosen.get("cantrips")
    if spells:
        pools={job:rules.build.feat_spell_options(p["choice"],job) for job in jobs}
        if not any(all(s in allowed for s in spells) for allowed in pools.values()):
            if job:=chosen.get("spell_class"):
                raise ValueError(f"{job}的「{p['choice']}」可选法术为："+"、".join(pools[job])+"。")
            raise ValueError(f"「{p['choice']}」要求这些法术来自同一职业法术表。请核对本次选择的法术和环阶。")
    remaining=False
    for key,count in spec.items():
        val=chosen.get(key)
        if val is None:remaining=True;continue
        if key in {"cantrips","rituals","languages","weapons","proficiencies","maneuvers"}:
            if not isinstance(val,list) or len(val)>count:raise ValueError(f"{key} 应选择 {count} 项。")
            remaining|=len(val)<count
        elif not isinstance(val,str):raise ValueError("这里应是一项明确的选择。")
    return remaining


def checkpoint(s,w,text,actor,p):
    import growth_drafts
    import growth_pending
    raw=re.sub(r"\s+","",text).strip("。！!")
    ck={"state":s,"world":w,"plan":{},"sources":[],"evidence":growth_drafts.evidence(p["choice"],p["kind"]=="multiclass"),"recall":"","outcomes":[]}
    card=s["party"][actor];name=p["choice"]
    if re.fullmatch(r"(?:我)?(?:先)?(?:取消|放弃)(?:这次|之前的|待选的)?(?:「?"+re.escape(name)+r"」?)?(?:的)?(?:升级|升职|补选)",raw):
        growth_pending.remove(s,actor);return {**ck,"fixed_reply":card["name"]+"已取消待选升级，原等级与经验保留。"}
    saved=describe_choices(p["options"]) or "尚无"
    if re.fullmatch(r"(?:我)?(?:继续|接着)(?:上次的|之前的|待选的)?(?:「?"+re.escape(name)+r"」?)?(?:的)?(?:升级|升职|补选)",raw):
        needs=p["needs"]
        if p["kind"]=="feat":
            original=set(feat_needs(name,{}))|set(feat_needs(name,{},card))|{"该专长附带的选择","专长选项 · "+name}
            needs=[note for note in needs if note not in original]+feat_needs(name,p["options"].get("feat_choices",{}),card)
        return {**ck,"fixed_reply":f"{card['name']}待选「{name}」，已确认：{saved}。还需："+"、".join(needs)+"。"}
    if re.search(r"[？?]|能不能|能否|假如|如果|先不|先别|不要|不选|能选吗|然后去|顺便|同时去",raw):return None
    if not re.search(r"选|我要学|我学|决定学|我取|补上|我想学|就要|就学|想学",raw):
        import library
        library.prepare()
        tokens=named_options(library._ready)
        if not tokens.search(raw) or not re.fullmatch(r"(?:戏法|一环法术|法术|专精|工具|语言|技能|分别|两项|两种|第一项|最后|我的|是|为|和|及|与|[、,，；;：:「」])*",tokens.sub("",raw)):
            return None
    eligible=player_catalog.advancement_choices(card)
    if not eligible:return {**ck,"fixed_reply":"这名角色目前不满足升级条件，已确认的选择保留。"}
    try:
        reply=parse(text,p)
        if reply is None:return None
        if not reply:return {**ck,"fixed_reply":f"「{name}」仍待补选。请说明具体的选项名称。"}
        selections=merge(p["options"],reply)
        if p["kind"]=="feat" and name=="元素导师":
            element=selections.get("feat_choices",{}).get("element")
            allowed=rules.build.available_adept_elements(card)
            if element is not None and element not in allowed:
                raise ValueError("本次可选的伤害类型为："+"、".join(allowed)+"。")
        if p["kind"]=="feat" and name=="战技专家":
            from rules_paths import MANEUVERS
            known=card.get("choices",{}).get("战技",[])
            allowed=[v for v in MANEUVERS if v not in known]
            if any(v not in allowed for v in selections.get("feat_choices",{}).get("maneuvers",[])):
                raise ValueError("本次可选的战技为："+"、".join(allowed)+"。")
        if p["kind"]=="feat" and name=="熟习":
            picks=selections.get("feat_choices",{}).get("proficiencies",[])
            known=set(card["skills"]+card["tools"])
            allowed=[v for v in (*rules.SKILL,*rules.build.TOOLS) if v not in known]
            if any(v not in allowed for v in picks):
                raise ValueError("本次可选的技能或工具熟练为："+"、".join(allowed)+"。")
        if p["kind"]=="feat" and name=="语言学家":
            langs=selections.get("feat_choices",{}).get("languages",[])
            allowed=[lang for lang in rules.build.LANGUAGES if lang not in card["languages"]]
            if any(lang not in allowed for lang in langs):
                raise ValueError("本次可选的新语言为："+"、".join(allowed)+"。")
        if p["kind"]=="feat" and name=="武器大师":
            weapons=selections.get("feat_choices",{}).get("weapons",[])
            allowed=rules.build.weapon_master_choices(card)
            if any(w not in allowed for w in weapons):
                raise ValueError("本次可选的武器熟练为："+"、".join(allowed)+"。")
        if "subclass" in selections:
            if selections["subclass"] not in rules.SUBCLASS[p["class"]][1].split() or rules.SUBCLASS[p["class"]][0]!=1:
                raise ValueError("该子职不属于这个职业的本级选择。")
            p["options"]["subclass"]=selections["subclass"]
        if incomplete_feat(p,selections):
            p["options"]=selections
            remaining=feat_needs(name,selections.get("feat_choices",{}))
            return {**ck,"fixed_reply":f"{card['name']}仍待取得「{name}」，还需："+"、".join(remaining)+"。"}
    except (TypeError,ValueError) as err:return {**ck,"fixed_reply":str(err)}
    candidate=deepcopy(s);future=candidate[growth_pending.KEY][actor];future.update(options=selections,_checking=True)
    op={**anchor(actor,p),**selections}
    try:
        out=rules.apply(candidate,[op],user_request=text)
        missing,unused=applied_choices(card,candidate["party"][actor],p,selections)
        if unused:raise ValueError("这次升级没有授予下列选项："+"、".join(sorted(unused))+"。请核对名称和类别。")
    except ValueError as err:return {**ck,"fixed_reply":f"{card['name']}尚未升级。{err}"}
    if missing:
        p["options"]=selections
        chosen="、".join(dict.fromkeys(leaves(selections)))
        return {**ck,"fixed_reply":f"{card['name']}保留「{name}」及已确认的选择：{chosen}。还有必选项待补充："+"、".join(p["needs"])+"。"}
    s.clear();s.update(candidate);c=s["party"][actor]
    ck["evidence"].append(growth_drafts.hp_evidence(p["class"]))
    return {**ck,"outcomes":out,"plan":{"ops":[op]},"fixed_reply":f"{c['name']}现在是角色 {c['level']} 级，{p['class']} {c['class_levels'][p['class']]} 级。已登记「{name}」及选择："+describe_choices(selections)+"。"+growth_drafts.health_receipt(out,card["max_hp"],c["max_hp"])}
