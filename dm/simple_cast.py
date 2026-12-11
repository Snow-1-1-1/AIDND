"""Resolve explicit personal wards using the same book and action transaction as chat."""
from engine import rules_divination
from engine import rules_forms
from engine import rules_mage_armor
from engine import rules_restoration
from engine import rules_vigor
from engine import transactions
import re

from books import library
from dm import spell_case, text_match
from books import spell_clauses

_APPEARANCE_QUESTION_TAILS = ("吗", "么", "行不行", "可不可以", "好不好", "能不能")
_DANGER_SCENE_TERMS = ("追赶", "追击", "巡逻", "守卫正", "正在交涉", "向你发问", "正在施法")
_ALARM_TRIGGER_VERBS = ("触发", "响起", "发出", "惊动")


REF={"树肤术":"phb:r217-409","变身术":"phb:r211-2515",**rules_vigor.REF,**rules_restoration.REF,rules_mage_armor.NAME:rules_mage_armor.REF,"虚假生命":"phb:r239-807","防护善恶":"phb:r270-635"}
SELF_ONLY={"变身术","虚假生命",rules_vigor.ARMOR}
ALTER_PROMPT="这次变身术选择哪种形态？可以回复「水生适应」「改变外貌，把发色改成银色」或「天生武器，造成穿刺伤害」。"
WEAPON_PROMPT="这件天生武器造成哪种伤害？请选择钝击、挥砍或穿刺。"
APPEARANCE_PROMPT="你想怎样改变外貌？可以直接回复「把发色改成银色」。确认细节后再结算法术位。"
WARD_PROMPT="按《玩家手册》第 270 页，这次要防护哪一类生物？可以直接回复异怪、天界生物、元素生物、精类生物、邪魔或不死生物。材料和法术位都还在。"
ENERGY_PROMPT="这次要抵抗哪一种伤害？请选择强酸、冷冻、火焰、闪电或雷鸣。"
RANKS={"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9}
TARGET=r"(?:对|给|向|为)(?:我自己|自己|自身|我本人)"
RANK=r"(?:使用|消耗|用)(?:一个|一枚)?(?P<rank>[1-9一二两三四五六七八九])环(?:法术位)?"
APPEARANCE_CHANGE=re.compile(r"(?:并|再)?(?:把|将)?(?:我的)?("+"|".join(rules_forms.APPEARANCE_FIELDS)+r"|头发长度)(?:改成|变成|改为)([一-鿿]{1,12})")
CAST=re.compile(r"我?(?:现在|立即|要)?(?P<target>"+TARGET+r")?(?:"+RANK+r")?(?P<after>"+TARGET+r")?(?:施放|施展|释放)(?:一记)?[「“]?(?P<spell>"+"|".join(map(re.escape,REF))+r")[」”]?(?P<suffix>.*)")
DISMISS=re.compile(r"我?(?:用(?:一个|一)?动作)?(?:解散|解除|撤掉|撤去|主动结束)(?:我自己|自己|我)?(?:给自己施放的|施放在自己身上的|身上的|施放的)?法师护甲")


def parse_appearance(details):
    if details.endswith(_APPEARANCE_QUESTION_TAILS):return None
    appearance={}
    for clause in re.split(r"[，,、]",details):
        change=APPEARANCE_CHANGE.fullmatch(clause.strip())
        if not change:return None
        field="头发长短" if change[1]=="头发长度" else change[1]
        if field in appearance:return None
        appearance[field]=change[2]
    return appearance


def parse(text,party=None):
    body=re.sub(r"[\s。！!]+$","",text.strip())
    end=re.fullmatch(r"(?:让(主角|同伴)「([^」]+)」|我)?(?:主动)?结束(?:对)?[「“]?防护能量伤害[」”]?的专注",body)
    if end and party:
        actor="companion" if end[1]=="同伴" else "hero"
        card=party.get(actor,{})
        if end[2] and card.get("name")!=end[2]:return None
        if card.get("concentration")==rules_restoration.ENERGY:
            return {"op":"end_concentration","actor":actor,"spell":rules_restoration.ENERGY}
    switch=re.fullmatch(r"我?(?:用一个动作)?(?:把|将)?变身术(?:的选项)?(?:切换到|切换为|改为)(水生适应|(?:改变外貌|天生武器)(?:[，,].+)?)",body)
    if switch:
        selected=parse("我施放变身术，选择"+switch[1])
        if selected:return {**selected,"op":"switch_alter_self"}
        return None
    adjustment=re.fullmatch(r"我?(?:用一个动作)?(?:调整|微调)变身术(?:的)?外貌[，,](.+)",body)
    if adjustment:
        appearance=parse_appearance(adjustment[1])
        if not appearance:return None
        return {"op":"adjust_appearance","spell":"变身术","option":"改变外貌","appearance":appearance}
    alter=re.fullmatch(r"让(主角|同伴)「([^」]+)」施放「变身术」(?:[,，](选择.+)?)?",body)
    if alter and party:
        actor="hero" if alter[1]=="主角" else "companion"
        if party.get(actor,{}).get("name")!=alter[2]:return None
        selected=parse("我施放变身术，"+(alter[3] or ""))
        if selected:return {**selected,"actor":actor,"target":actor}
        return None
    named=re.fullmatch(r"让(主角|同伴)「([^」]+)」(?:使用[^「」，]+来源)?施放「(?P<spell>法师护甲|树肤术|防护能量伤害)」[,，](?:使用材料「(?P<item>[^」]+)」[,，])?(?:抵抗(?P<element>强酸|冷冻|火焰|闪电|雷鸣)[,，])?目标是(?:自己|(?P<role>主角|同伴)「(?P<recipient>[^」]+)」)",body)
    if named and party:
        roles={"主角":"hero","同伴":"companion"}
        caster=roles[named[1]]
        target=roles[named["role"]] if named["role"] else caster
        if party.get(caster,{}).get("name")!=named[2]:return None
        if named["role"] and party.get(target,{}).get("name")!=named["recipient"]:return None
        if named["element"] and named["spell"]!=rules_restoration.ENERGY:return None
        op={"op":"cast","actor":caster,"target":target,"spell":named["spell"]}
        if named["item"]:op["item"]=named["item"]
        if named["element"]:op["element"]=named["element"]
        return op
    sheet=re.fullmatch(r"让(主角|同伴)「([^」]+)」(?:使用[^「」，]+来源)?施放「([^」]+)」[,，](?:使用材料「([^」]+)」[,，])?(?:防护(异怪|天界生物|元素生物|精类生物|邪魔|不死生物)[,，])?(?:目标是自己|对自己|给自己)(?:[。！，,]请现在施放)?",body)
    if sheet and sheet[3] in REF and sheet[3]!="变身术" and (not sheet[5] or sheet[3]=="防护善恶"):
        key="companion" if sheet[1]=="同伴" else "hero"
        if party is not None and party.get(key,{}).get("name")!=sheet[2]:return None
        op={"op":"cast","actor":key,"target":key,"spell":sheet[3]}
        if sheet[4]:op["item"]=sheet[4]
        if sheet[5]:op["ward_type"]=sheet[5]
        return op
    if DISMISS.fullmatch(body):return {"op":"dismiss_mage_armor","actor":"hero","target":"hero"}
    m=CAST.fullmatch(body)
    if not m:return None
    name=m["spell"]
    suffix=m["suffix"].strip("，, ")
    explicit=m["target"] or m["after"]
    if suffix in ("给自己","对自己","保护自己","以自己为目标"):
        explicit=True;suffix=""
    if not explicit and name not in SELF_ONLY:return None
    op={"op":"cast","spell":name,"target":"hero"}
    if m["rank"]:op["rank"]=RANKS.get(m["rank"]) or int(m["rank"])
    if name=="变身术":
        if not suffix:return op
        if re.fullmatch(r"(?:我)?(?:选择|选用|选|采用)?[「“]?水生适应[」”]?",suffix):
            op["option"]="水生适应"
        elif suffix in ("改变外貌","选择改变外貌","选用改变外貌","选改变外貌"):
            op["option"]="改变外貌"
        elif suffix in ("天生武器","选择天生武器","选用天生武器","选天生武器"):
            op["option"]="天生武器"
        elif natural:=re.fullmatch(r"(?:选择|选用|选)?天生武器[，,](?:造成|伤害类型为)(钝击|挥砍|穿刺)(?:伤害)?",suffix):
            op.update(option="天生武器",damage_type=natural[1])
        else:
            choice=re.fullmatch(r"(?:选择|选用|选)?改变外貌[，,](.+)",suffix)
            details=choice[1] if choice else suffix
            appearance=parse_appearance(details)
            if not appearance:return None
            op.update(option="改变外貌",appearance=appearance)
    elif name==rules_restoration.ENERGY:
        if not suffix:return op
        choice=re.fullmatch(r"(?:我)?(?:选择|抵抗|抵御)(强酸|冷冻|寒冷|火焰|闪电|雷鸣)(?:伤害)?(?:[，,]?(?:然后)?保持专注)?",suffix)
        if not choice:return None
        op["element"]="冷冻" if choice[1]=="寒冷" else choice[1]
    elif name==rules_restoration.LESSER and suffix:
        choice=re.fullmatch(r"(?:只)?(?:解除|治疗|清除)(?:我的|身上的|自身的)?(目盲|耳聋|麻痹|中毒)(?:状态)?",suffix)
        if not choice:return None
        op["cure"]=choice[1]
    elif name in SELF_ONLY|{rules_vigor.HERO} and suffix:
        choice=re.fullmatch(r"(保留(?:现有|原有|原来)的?|采用新的?|替换(?:现有|原有)的?)临时生命(?:值)?",suffix)
        if not choice:return None
        op["temp_hp_choice"]="keep" if choice[1].startswith("保留") else "replace"
    elif suffix:return None
    return op


def evidence(name,op):
    hit=library.read(REF[name])
    if not hit or hit["text"].splitlines()[1].split()[0]!=name:return None
    rules_terms={
        "树肤术":("自愿生物","16 以下"),"变身术":("水生适应","水下呼吸"),
        "防护善恶":("指定类型","攻击检定具有劣势","耗材"),
        "法师护甲":("自愿生物","目标着装护甲","基础 AC","基础AC"),
        "虚假生命":("临时生命值",),rules_vigor.ARMOR:("临时生命值",),
        rules_vigor.HERO:("免疫恐慌",),rules_restoration.ENERGY:("抗性",),
        rules_restoration.POISON:("豁免","抗性"),rules_restoration.LESSER:("一种状态","目盲"),
    }
    terms=list(("改变外貌","数值不会改变","基础身体轮廓") if name=="变身术" and op.get("option")=="改变外貌" else rules_terms[name])
    if op.get("option")=="天生武器":terms=["天生武器","徒手打击","魔法武器"]
    if op["op"]=="switch_alter_self":terms.append("选项间切换")
    if op["op"]=="dismiss_mage_armor":terms=["解散"]
    clauses=spell_clauses.clauses_for(name)
    items=[spell_case.exact_clause(hit,p["quote"]) for row in clauses for p in row["parts"]
           if text_match.has_any(p["quote"].replace("\n",""),terms)]
    if not items:return None
    if op.get("rank",1)>1:
        items.extend(spell_case.exact_clause(hit,p["quote"]) for row in clauses for p in row["parts"]
                     if "升环施法" in p["quote"])
    return hit,items[:4]


def _has_scene_danger(text):
    if text_match.has_any(text,_DANGER_SCENE_TERMS):return True
    if "警报" in text and ("警报" in text.replace("警报术","") or any(f"警报术{m}{v}" in text for m in ("","刚刚","突然","正在","已经","被") for v in _ALARM_TRIGGER_VERBS)):
        return True
    return bool(re.search(r"拔.{0,4}(?:剑|刀)",text))


def quiet_scene(state,world,recent):
    if state["combat"].get("active") or state.get("bardic_pending"):return False
    place=world["location"]
    if any(unit.get("status") in ("alive","stable") and unit.get("location",place)==place for unit in state.get("enemies",{}).values()):return False
    if any(entry.get("session",{}).get("location")==place for entry in state.get("social_contacts",{}).values()):return False
    if any(p.get("history") and p["history"][-1].get("place")==place for p in world.get("people",{}).values()):return False
    if any(m.get("kind")=="npc" and m.get("source")=="本次亲历 · "+place for m in world.get("memories",[])):return False
    return not any(_has_scene_danger(m.get("text","")) for m in recent[-2:] if m.get("role")=="assistant")


APPEARANCE_ANSWER="按变身术的「改变外貌」选项，你可以调整外观细节。体型和基础身体轮廓须保持一致，角色数值照旧。确认后可以回复「就这么施放」。"


def appearance_proposal(text,party):
    question=re.fullmatch(r"(.+?)(?:可以吗|行吗|行不行|可不可以|能不能|吗|么)[？?。]*",text.strip())
    if question:
        op=parse(question[1].rstrip("，, "),party)
        if op and op.get("option")=="改变外貌" and op.get("appearance"):return op


def checkpoint(text,state,world,recent):
    party=state.get("party",{})
    if proposal:=appearance_proposal(text,party):
        hit,proof=evidence("变身术",proposal)
        return {"state":state,"world":world,"sources":[hit],"evidence":proof,"plan":{"ops":[]},"outcomes":[],
                "fixed_reply":APPEARANCE_ANSWER}
    if re.fullmatch(r"(?:请问)?变身术的水生适应(?:选项)?(?:有什么效果|有什么用|能否在水下呼吸)[？?。]?",text.strip()):
        hit,proof=evidence("变身术",{"op":"cast"})
        return {"state":state,"world":world,"sources":[hit],"evidence":proof,"recall":"",
                "plan":{"ops":[]},"outcomes":[],
                "fixed_reply":"选择水生适应后，你能在水下呼吸，游泳速度等于步行速度。"}
    op=parse(text,state.get("party",{}))
    if (len(recent)>=2 and recent[-1].get("role")=="assistant" and recent[-1].get("text")==APPEARANCE_ANSWER
            and recent[-2].get("role")=="user"):
        answer=text.strip().rstrip("。！!")
        if answer in ("先不施放","暂时不施法","先不施法","算了","先不改了"):
            return {"state":state,"world":world,"sources":[],"evidence":[],"plan":{"ops":[]},"outcomes":[],
                    "fixed_reply":"好，这次先保留原来的外貌。"}
        if answer in ("就这么施放","就这样施放","确认施放"):
            op=appearance_proposal(recent[-2]["text"],party)
    def with_option(request,answer):
        option=re.sub(r"^(?:我)?(?:选择|选用|选)","",answer.strip())
        return request.rstrip("。，,！! ")+"，选择"+option
    if not op and len(recent)>=2 and recent[-1].get("text")==ALTER_PROMPT and recent[-2].get("role")=="user":
        candidate=parse(with_option(recent[-2]["text"],text),state.get("party",{}))
        if candidate and candidate.get("option"):op=candidate
    if op and op.get("spell")=="变身术" and not op.get("option") and state.get("party",{}).get(op.get("actor","hero")):
        hit=library.read(REF["变身术"])
        quote=hit["text"].split("施法时，",1)[1].split("水生适应",1)[0].strip()
        return {"state":state,"world":world,"sources":[hit],"evidence":[spell_case.exact_clause(hit,quote)],"recall":"",
                "plan":{"ops":[]},"outcomes":[],"fixed_reply":ALTER_PROMPT}
    if not op and len(recent)>=2 and recent[-1].get("role")=="assistant" and recent[-1].get("text") in (APPEARANCE_PROMPT,WEAPON_PROMPT) and recent[-2].get("role")=="user":
        prior=recent[-2]["text"].rstrip("。，,！! ")
        if len(recent)>=4 and recent[-3].get("text")==ALTER_PROMPT and recent[-4].get("role")=="user":
            prior=with_option(recent[-4]["text"],prior)
        detail=text
        if recent[-1]["text"]==WEAPON_PROMPT:
            answer=re.fullmatch(r"(?:我)?(?:选择|选|要)?(钝击|挥砍|穿刺)(?:伤害)?[。！!]?",text.strip())
            if answer:detail="造成"+answer[1]+"伤害"
        candidate=parse(prior+"，"+detail,state.get("party",{}))
        if candidate and (candidate.get("appearance") or candidate.get("damage_type")):op=candidate
    missing_detail = op and ((op.get("option")=="改变外貌" and not op.get("appearance")) or
                             (op.get("option")=="天生武器" and not op.get("damage_type")))
    if missing_detail and state.get("party",{}).get(op.get("actor","hero")):
        hit,proof=evidence("变身术",op)
        return {"state":state,"world":world,"sources":[hit],"evidence":proof,"recall":"",
                "plan":{"ops":[]},"outcomes":[],"fixed_reply":WEAPON_PROMPT if op["option"]=="天生武器" else APPEARANCE_PROMPT}
    if not op and len(recent)>=2 and recent[-1].get("role")=="assistant" and recent[-1].get("text")==WARD_PROMPT and recent[-2].get("role")=="user":
        answer=re.fullmatch(r"(?:我选|选择|防护)?(异怪|天界生物|元素生物|精类生物|邪魔|不死生物)[。！!]?",text.strip())
        if answer:
            text=recent[-2]["text"]
            op=parse(text,state.get("party",{}))
            if not op or op.get("spell")!="防护善恶" or op.get("ward_type"):return None
            op["ward_type"]=answer[1]
    if not op and len(recent)>=2 and recent[-1].get("role")=="assistant" and recent[-1].get("text")==ENERGY_PROMPT and recent[-2].get("role")=="user":
        answer=re.fullmatch(r"(?:我)?(?:选择|选|抵抗)?(强酸|冷冻|寒冷|火焰|闪电|雷鸣)(?:伤害)?[。！!]?",text.strip())
        if answer:
            text=recent[-2]["text"]
            op=parse(text,state.get("party",{}))
            if not op or op.get("spell")!=rules_restoration.ENERGY or op.get("element"):return None
            op["element"]="冷冻" if answer[1]=="寒冷" else answer[1]
    key=(op or {}).get("actor","hero")
    card=state.get("party",{}).get(key)
    if not op or not card or not quiet_scene(state,world,recent):return None
    if card.get("beast_companion") or card.get("travel_separated"):return None
    if key=="companion" and (rules_divination.where(state,key) is None or state["party"]["hero"].get("travel_separated")):return None
    name=op.get("spell",rules_mage_armor.NAME)
    context={"origin":world["location"]}
    if op.get("target",key)!=key:
        last=recent[-1] if recent else {}
        if last.get("role")!="assistant" or last.get("scene_place")!=world["location"] or "scene_offset" not in last:return None
        context["last_scene"]=last["text"][last["scene_offset"]:]
        op["willing_targets"]=[op["target"]]
    if name=="防护善恶" and not op.get("ward_type"):
        hit=library.read("phb:r270-635")
        quote=hit["text"].split("在法术终止前，",1)[1].split("。",1)[0]+"。"
        proof=[spell_case.exact_clause(hit,quote)]
        return {"sources":[hit],"evidence":proof,"state":state,"world":world,"recall":"",
                "plan":{"ops":[]},"outcomes":[],
                "fixed_reply":WARD_PROMPT}
    if op["op"]=="cast" and op.get("rank") and name in card.get("gift_spells",{}):
        return None
    book=evidence(name,op)
    if not book:return None
    hit,proof=book
    if op["op"]=="cast" and name==rules_restoration.ENERGY and not op.get("element") and op.get("target")==key:
        return {"state":state,"world":world,"sources":[hit],"evidence":proof,"recall":"",
                "plan":{"ops":[]},"outcomes":[],"fixed_reply":ENERGY_PROMPT}
    start=len(state["rolls"])
    started_at=state["minutes"]
    plan={"ops":[op],"verified":proof,"citations":[hit["id"]],"intrinsic_time_only":True}
    base={"sources":[hit],"recall":"","state":state,"plan":plan}
    try:
        results=transactions.apply(state,[op],[hit],user_request=text,travel_context=context)
    except ValueError as exc:
        return {**base,"plan":{"ops":[]},"world":world,"fixed_reply":str(exc),"outcomes":[],"evidence":proof}
    line="\n".join(results)
    plan["road_scene"]={"observations":line,"location":world["location"],"minutes":round(state["minutes"]-started_at,2),"canonical_scene":True,
                        "trail_witnesses":{role:state["party"][role]["id"] for role in {"hero",key,op.get("target",key)}},"memories":[{"kind":"event","topic":name,
                        "text":line,"witness":line,"source":"现场","audience":"hero"}]}
    return {**base,"outcomes":results,"rolls":state["rolls"][start:]}
