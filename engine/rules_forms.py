"""Temporary game statistics and reversion for PHB 266 Polymorph."""
from engine import checks
from books import catalog as rules_catalog
from engine import rules_divination
from engine import rules_exploration_magic
from copy import deepcopy
from fractions import Fraction
from functools import lru_cache
import re
import unicodedata
import uuid

from books import library


SPELL = "变形术"
APPEARANCE_FIELDS = ('发色','肤色','声线','头发长短','面部细节','外观种族','独特外貌特征')
CONTRACTS = {
    '变身术': '变身术改变发色、肤色、声线、头发长短、面部细节、外观种族或独特外貌特征用 option:改变外貌 和 appearance，例如 {发色:银白色}。体型、基础身体轮廓与数值维持原状。维持该选项期间再次调整用 adjust_appearance，appearance 只列修改项，耗一个动作。维持变身术时可用 switch_alter_self 在水生适应、改变外貌和天生武器之间切换（天生武器须选钝击、穿刺或挥砍），消耗一个动作，保留原截止时间。\n变身术选天生武器用 option:天生武器、damage_type:钝击/挥砍/穿刺；攻击时用 attack.weapon:天生武器。\ncast 变身术选择水生适应时用 option:水生适应，长出鳃并可在水下呼吸，游泳按步行速度，用 move.mode:swim。',
    '动物形态': 'cast 动物形态用 targets 指定其他自愿生物，willing_targets 列出已确认自愿者，forms 将各目标编号映射到单只野兽真名。持续期间由同一施法者用 switch_animal_shapes（targets、forms）花一个动作更换仍受术者的野兽形态。\n替换形态、属性、生命与溢出由程序结算。新形态不能施法、说话、用手或装备，动作仅限其能力。\n自然攻击使用 attack.weapon 指定数据块动作；其他野兽特性须查该数据块，按实际触发条件裁定。\n行动包含缠绕、毒素等附加条文时，请依对应数据块补完标明待裁定的部分。变形后移动可用move.mode:walk/climb/swim/fly/burrow。',
    '变形术': 'cast 变形术须指定一个可见 target 与 form（怪物手册中单只野兽的真名），willing 表明目标自愿与否。\n替换形态、属性、生命与溢出由程序结算。新形态不能施法、说话、用手或装备，动作仅限其能力。\n自然攻击使用 attack.weapon 指定数据块动作；其他野兽特性须查该数据块，按实际触发条件裁定。\n行动包含缠绕、毒素等附加条文时，请依对应数据块补完标明待裁定的部分。变形后移动可用move.mode:walk/climb/swim/fly/burrow。',
}
SCHEMA = "\n".join(CONTRACTS.values())
_ATTR = dict(zip("力量 敏捷 体质 智力 感知 魅力".split(), "str dex con int wis cha".split()))
_SIMPLE_ACTIONS = set("疾走 疾行 撤离 撤退 闪避 回避 躲藏 躲避藏身 起立 起身 站起来 搜索 协助 预备".split())
_BLOCKED = set("cast prepare scribe revive equip pickup recover trade item resource feature level multiclass attune unattune wear_magic charges pearl_of_power stabilize oathbreak oath_atone light_object".split())
_EMPTY = {
    **dict.fromkeys("class subclass race unarmored_class style armor background_feature".split(),""),
    **{k:[] for k in "skills saves expertise feats traits styles features tools languages armor_training attuned spells prepared racial_spells slots slot_max resistances immunities adept_elements portents".split()},
    **{k:{} for k in "class_levels subclasses subclass_features choices spellbooks gift_spells inventory resources pact hit_pool domain_spells worn_magic".split()},
    "goodberry_batches":[],"hands":{"main":"","off":""},"shield":False,"shield_policy":False,"darkvision":0,
    "hit_dice":0,"hit_die":0,"magic_weapons":False,"truesight":0,"blindsight":0,
}


def _line(body, label):
    m=re.search(r"\*\*"+label+r"\*\*\s*([^\n]+)",body)
    return m[1].strip() if m else ""


@lru_cache(maxsize=512)
def damage_traits(species):
    parsed=block(species)
    if not parsed:return ()
    body=parsed[-1];rows=[]
    for label,mode in (("免疫","immune"),("伤害免疫","immune"),("抗性","resist"),("伤害抗性","resist"),("易伤","vulnerable"),("伤害易伤","vulnerable"),("易损","vulnerable"),("伤害易损","vulnerable")):
        for clause in re.split(r"[;；]",_line(body,label)):
            if not clause:continue
            types=tuple(t for t in ("钝击","穿刺","挥砍","闪电","雷鸣","强酸","火焰","冷冻","寒冷","力场","死灵","黯蚀","光耀","心灵","毒素") if t in clause)
            rows.append((mode,types,"非魔法" in clause,"银" if "银" in clause else "精金" if "精金" in clause else ""))
    return tuple(rows)


@lru_cache(maxsize=512)
def block(name):
    m=library.monster(name)
    if not m:return None
    source=library.statblock_id(m.get("source",""))
    if not source and m.get("base"):return block(m["base"])
    if not source:return None
    entry=library.read(source)
    if not entry:return None
    body=entry["text"]
    header=re.search(r"^>\*([^*\n]+)\*",body,re.M)
    cr=re.match(r"(\d+(?:/\d+)?)\b",_line(body,"CR"))
    if not header or not cr:return None
    return m,source,header[1],cr[1],body


@lru_cache(maxsize=1024)
def attack_detail(species,name):
    parsed=block(species) if species else None
    if not parsed:return ""
    line=re.search(r"^>\*\*\*"+re.escape(name)+r"[.。]?\*\*\*[^\n]*",parsed[4],re.M)
    if line:return line[0]
    for row in parsed[4].splitlines():
        heading=re.match(r"^>\*\*\*([^*]+?)\*\*\*",row)
        if heading and unicodedata.normalize("NFKC",heading[1]).rstrip(".。")==unicodedata.normalize("NFKC",name):return row
    return ""


@lru_cache(maxsize=160)
def printed_bonuses(body):
    def values(label):
        line=unicodedata.normalize("NFKC",_line(body,label)).replace("−","-")
        return {k:int(v.replace(" ","")) for k,v in re.findall(r"([\u4e00-\u9fffA-Za-z]+)\s*([+\-]\s*\d+)",line)}
    abilities={**_ATTR,**{key:key for key in _ATTR.values()}}
    skills={rules_catalog.SKILL_ALIAS.get(k,k):v for k,v in values("技能").items()}
    return skills,{abilities[k.lower()]:v for k,v in values("豁免").items() if k.lower() in abilities}


@lru_cache(maxsize=160)
def profile(name,*,elemental=False,pact=False,any_creature=False):
    parsed=block(name)
    checks.require(parsed,"没有查到该形态的完整数据块")
    m,ref,header,cr,body=parsed
    size=re.match(r"(超巨型|巨型|大型|中型|小型|微型)\s*(野兽|元素生物|元素|邪魔|龙|妖精)(?:\s|[,，;(（]|$)",header)
    if any_creature:size=re.match(r"(超巨型|巨型|大型|中型|小型|微型)\s*([^\s,，;(（]+)",header)
    allowed=size and (any_creature or size[2]=="野兽" or elemental and m["name"] in {"气元素","土元素","火元素","水元素"} or pact and m.get("english") in {"Imp","Pseudodragon","Quasit","Sprite"})
    checks.require(allowed and not any(v in header+m["name"]+m.get("english","").lower() for v in ("集群","群集","虫群","swarm")),"须选单只合法野兽；月亮结社的元素形态只允许书列四种元素")
    checks.require(all(a in m for a in _ATTR.values()),"该野兽缺少六项属性资料")
    skills,saves=printed_bonuses(body)
    actions=[]
    for attack in m.get("attacks",[]):
        detail=attack_detail(name,attack.get("qualifier",attack["name"]))
        reach=re.search(r"触及\s*(\d+)",detail)
        data={**attack,"text":detail,"reach":int(reach[1]) if reach else 5}
        hit=unicodedata.normalize("NFKC",detail).partition("*命中:*")[2].strip()
        physical=re.match(r"(\d+)\s*(?:\((\d+\s*d\s*\d+(?:\s*[+\-]\s*\d+)?)\))?\s*点?\s*(?:穿刺|挥砍|钝击)伤害",hit,re.I)
        if physical:
            data["damage"]=(physical[2] or physical[1]).replace(" ","")
            data["additional"]=hit[physical.end():].strip(" 。.")
        actions.append(data)
    pb=re.search(r"[+]?(\d+)",_line(body,"熟练加值"))
    senses=_line(body,"感官")
    dark=re.search(r"黑暗视觉\s*(\d+)",senses)
    traits=re.findall(r"^>\*\*\*([^*\n]+?)[.。]?\*\*\*",body,re.M)
    hd=re.search(r"[（(](\d+)d(\d+)",_line(body,"生命值"),re.I)
    return {"name":m["name"],"cr":cr,"ref":ref,"source":m["source"],"hp":m["hp"],"ac":m["ac"],
            "type":size[2],"hit_count":int(hd[1]) if hd else 0,"hit_die":int(hd[2]) if hd else 0,
            "pb":int(pb[1]) if pb else max(2,2+max(0,int(Fraction(cr))-1)//4),
            "size":size[1],"speed":m.get("speed",0),"movement":_line(body,"速度"),"senses":senses,
            "darkvision":int(dark[1]) if dark else 0,"abilities":{a:m[a] for a in _ATTR.values()},
            "form_languages":_line(body,"语言").strip("—- －") if not _line(body,"语言").startswith(("能理解","能够理解","理解")) else "",
            "skill_bonus":skills,"save_bonus":saves,"attacks":actions,"traits":traits,
            "immunities":list(rules_spell_hits.monster_traits(m["source"])[2]),
            "resistances":[v.strip() for v in re.split(r"[,，、]",_line(body,"伤害抗性")) if v.strip()]}


def active(card):
    layers=card.get("form_state",{}).get("layers")
    return layers[-1]["profile"] if layers else None


def shapechanged(card):
    return bool(active(card) and card["form_state"]["layers"][-1]["kind"]=="形体变化")


def wild(card):
    return bool(active(card) and card["form_state"]["layers"][-1].get("kind")=="荒野形态")


def overlay(card,p,hp):
    values={k:deepcopy(v) for k,v in _EMPTY.items() if k in card}
    maximum=p["hp"]//2 if rules_conditions.fatigue(card)>=4 else p["hp"]
    values.update(hp=min(hp,maximum),max_hp=maximum,ac=p["ac"],base_ac=p["ac"],size=p["size"],speed=p["speed"],
                  traits=p["traits"],darkvision=p["darkvision"],skills=list(p["skill_bonus"]),saves=list(p["save_bonus"]),
                  abilities=p["abilities"],species=p["name"],attacks=p["attacks"],source=p["source"],
                  resistances=p["resistances"],immunities=p["immunities"])
    values["unexhausted_max_hp"]=p["hp"]
    for field,label in (("blindsight","盲视"),("truesight","真实视觉")):
        value=re.search(label+r"\s*(\d+)",p["senses"])
        if value:values[field]=int(value[1])
    # Monster cards also expose the six scores directly alongside abilities.
    values.update({a:v for a,v in p["abilities"].items() if a in card})
    return deepcopy(values)


def _snapshot(card,values):
    return {"before":{k:deepcopy(card[k]) for k in values if k in card},"added":[k for k in values if k not in card]}


def _migrate(card):
    data=card.get("form_state")
    if not data or not data["layers"] or "before" in data["layers"][0]:return
    working=dict(card)
    for k in data.get("added",[]):working.pop(k,None)
    working.update(data["normal"])
    for layer in data["layers"]:
        values=overlay(working,layer["profile"],layer["hp"])
        layer.update(_snapshot(working,values))
        working.update(values)


def enter(state,key,p,values,*,source,caster,until,concentration,extra=None):
    c=checks.actor(state,key);before_speed=rules_effects.speed(c)
    rules_aid.enter_form(c,values)
    saved=_snapshot(c,values)
    if active(c):
        _migrate(c)
        c["form_state"]["layers"][-1]["hp"]=c["hp"]
    else:
        # The sheet needs only the original identity and HP. Per-layer snapshots
        # restore just the fields that particular transformation replaced.
        c["form_state"]={"normal":{k:c[k] for k in ("hp","max_hp","class","race") if k in c},"layers":[]}
    token=uuid.uuid4().hex
    c["form_state"]["layers"].append({**saved,**(extra or {}),"kind":source,"profile":deepcopy(p),"hp":values["hp"],"token":token,"caster":caster})
    c.setdefault("effects",[]).append({"name":source,"source":source,"caster_id":caster,"form_token":token,
                                      "until":until,"concentration":concentration})
    c.update(values);rules_effects.refresh(c)
    budget=state["combat"].get("budgets",{}).get(key)
    if budget:
        budget["attacks"]=0
        budget["feet"]+=(rules_effects.speed(c)-before_speed)*(1+int(budget.get("dashed",False)))


def sync(card):
    """Unwind expired layers in reverse order. A suppressed form may expire first."""
    data=card.get("form_state")
    if not data:return
    live={e.get("form_token") for e in card.get("effects",[])}
    if data["layers"][-1]["token"] in live:return
    _migrate(card)
    while data["layers"] and data["layers"][-1]["token"] not in live:
        layer=data["layers"].pop()
        rules_goodberry.restore_form(card,layer)
        if layer.get("kind")=="荒野形态":
            from engine.rules_wild_shape import reconcile_gear
            reconcile_gear(card,layer)
        for k in layer["added"]:card.pop(k,None)
        card.update(deepcopy(layer["before"]))
    normal_max=card.get("unexhausted_max_hp",card["max_hp"])
    if rules_conditions.fatigue(card)>=4:
        card["unexhausted_max_hp"]=normal_max
        card["max_hp"]=normal_max//2
        card["hp"]=min(card["hp"],card["max_hp"])
    else:
        card["max_hp"]=normal_max
        card.pop("unexhausted_max_hp",None)
    if not data["layers"]:del card["form_state"]
    if card["status"]=="dead":card["hp"]=0


def sheet(card):
    p=active(card)
    known={"observed_beasts":sorted(card["observed_beasts"])} if card.get("observed_beasts") else {}
    if not p:return known
    base=card["form_state"]["normal"]
    layer=card["form_state"]["layers"][-1]
    return {**known,"form":{"kind":layer.get("kind",SPELL),"gear":layer.get("gear",{}),"name":p["name"],"cr":p["cr"],"source":p["ref"],"normal_hp":base["hp"],
                    "normal_max_hp":base["max_hp"],"movement":p["movement"],"senses":p["senses"],
                    "attacks":[a["name"] for a in p["attacks"]],"normal_class":base.get("class",""),
                    "normal_race":base.get("race","")}}


def animal_shapes(state,op,out,caster,*,switch=False):
    ids=op.get("targets")
    forms=op.get("forms")
    checks.require(isinstance(ids,list) and ids and all(isinstance(k,str) for k in ids)
              and len(set(ids))==len(ids) and caster not in ids,"动物形态须指定其他不同的生物")
    checks.require(isinstance(forms,dict) and set(forms)==set(ids),"每个目标须分别指定野兽形态")
    willing=checks.names(op.get("willing_targets",[]),"自愿目标")
    origin=rules_divination.where(state,caster)
    for key in ids:
        card=checks.actor(state,key)
        if switch:
            layers=card.get("form_state",{}).get("layers",[])
            checks.require(layers and layers[-1]["kind"]=="动物形态" and layers[-1]["caster"]==caster,
                      "只能更换当前仍受本次动物形态影响的目标")
            checks.require(forms[key]!=layers[-1]["profile"]["name"],"请指定另一种野兽形态")
            lose_layer(state,key,out)
        else:
            point=rules_divination.where(state,key)
            dist=rules_exploration_magic.known_distance(origin,point)
            checks.require(key in willing and card.get("hp",0)>0 and card["status"]=="alive","需要存活的自愿目标")
            checks.require(dist is not None and dist<=30,"动物形态目标须在现场30尺内")
            rules_d4.clear_path(state,op,caster,key,origin,point)
        p=deepcopy(profile(checks.string(forms[key],"野兽形态")))
        checks.require(Fraction(p["cr"])<=4 and p["size"] not in ("巨型","超巨型"),"动物形态要求大型或更小、挑战等级不超过4的野兽")
        for ability in ("int","wis","cha"):
            delta=checks.mod(card,ability)-(p["abilities"][ability]-10)//2
            p["abilities"][ability]=card["abilities"][ability]
            for skill in p["skill_bonus"]:
                if rules_catalog.SKILL.get(skill)==ability:p["skill_bonus"][skill]+=delta
            if ability in p["save_bonus"]:p["save_bonus"][ability]+=delta
        enter(state,key,p,overlay(card,p,p["hp"]),source="动物形态",caster=caster,
              until=checks.actor(state,caster)["concentration_until"],concentration=True)
        out.append(f"{card['name']}变为{p['name']}，保留原有智力、感知和魅力。")


def cast(state,op,out,caster,dc):
    ids=op.get("targets") or ([op["target"]] if op.get("target") else [])
    checks.require(isinstance(ids,list) and len(ids)==1 and op.get("target",ids[0])==ids[0],"变形术需要单一目标")
    key=ids[0];c=checks.actor(state,key);source=checks.actor(state,caster)
    willing=op.get("willing",rules_feat_support.friendly(state,key))
    checks.require(type(willing) is bool,"willing 须为布尔值")
    p=profile(checks.string(op.get("form"),"野兽形态"))
    orig=block(c.get("species","")) if c.get("species") else None
    if not c["hp"] or c["status"]=="dead" or orig and re.search(r"变形生物|变形者|shapechanger",orig[2],re.I):
        out.append(f"{c['name']}不受变形术影响。")
        rules_effects.stop_concentration(state,caster,out)
        return
    if key in state["party"] and not active(c):cap=Fraction(c["level"])
    else:
        checks.require(orig,"目标缺少可核验的挑战等级")
        cap=Fraction(orig[3])
    checks.require(Fraction(p["cr"])<=cap,f"该野兽挑战等级超过目标上限 {cap}")
    if not willing:
        rules_conditions.check_hostility(state,caster,[key])
        bonus=checks.save_bonus(state,key,"wis")
        if checks.d20(state,out,c["name"]+" 抵抗变形术的感知豁免",bonus,dc,actor_key=key,save_ability="wis",context={"spell_caster":caster})[0]:
            rules_effects.stop_concentration(state,caster,out)
            return
    values=overlay(c,p,p["hp"])
    enter(state,key,p,values,source=SPELL,caster=caster,until=source["concentration_until"],concentration=True)
    out.append(f"{c['name']}变为{p['name']}（CR {p['cr']}），HP {c['hp']}，AC {c['ac']}；阵营和个性保留，装备融入形体。")


def lose_layer(state,key,out):
    c=checks.actor(state,key);layer=c["form_state"]["layers"][-1]
    rules_effects.remove(state,key,lambda e:e.get("form_token")==layer["token"])
    if layer.get("kind",SPELL)==SPELL and checks.actor(state,layer["caster"]).get("concentration")==SPELL:
        rules_effects.stop_concentration(state,layer["caster"],out)


def spill(state,key,damage,out):
    c=checks.actor(state,key)
    while active(c) and damage>=c["hp"]:
        damage-=c["hp"];name=active(c)["name"]
        lose_layer(state,key,out)
        out.append(f"{c['name']}的{name}形态解除，余下 {damage} 点伤害转入先前形态。")
    return damage


def on_death(state,out):
    for key,c in rules_effects.all_units(state).items():
        if c.get("form_state") and c["status"]=="dead":
            while active(c):lose_layer(state,key,out)
            c["hp"]=0


def movement(state,key,mode):
    c=checks.actor(state,key);p=active(c)
    if mode is not None and not p and (rules_beasts.owner_of(state,key) or rules_familiar.own(state,key)):p=profile(c["species"],pact=bool(rules_familiar.own(state,key)))
    if not p or mode is None:return
    labels={"walk":"步行","climb":"攀爬","swim":"游泳","fly":"飞行","burrow":"掘穴"}
    label=labels.get(mode,mode)
    checks.require(label in labels.values(),"移动方式无效")
    cells={k:int(v) for k,v in re.findall(r"(攀爬|游泳|飞行|掘穴|掘地|挖掘)\s*(\d+)\s*尺",p["movement"])}
    base=p["speed"]
    speeds={"步行":base,"攀爬":base//2,"游泳":base//2,**cells}
    if label=="掘穴":speeds[label]=max(speeds.get(k,0) for k in ("掘穴","挖掘","掘地"))
    checks.require(speeds.get(label,0)>0,f"{p['name']}没有这种移动方式")
    before=rules_effects.speed(c);c["speed"]=speeds[label]
    budget=state["combat"].get("budgets",{}).get(key)
    if budget:budget["feet"]+=(rules_effects.speed(c)-before)*(1+int(budget.get("dashed",False)))


def after_natural_hit(state,key,target,attack,out):
    extra=attack.get("additional")
    if not extra:return
    c=checks.actor(state,target)
    if c["status"]=="dead":return
    prone=re.search(r"DC\s*(\d+)的力量豁免.*击倒地",extra)
    if prone:
        passed,_=checks.d20(state,out,c["name"]+" 抵抗击倒",checks.mod(c,"str")+checks.proficiency(c)*("str" in c.get("saves",[])),
                       int(prone[1]),actor_key=target,save_ability="str")
        if not passed:rules_conditions.apply_condition(state,target,"倒地",{},out)
    else:
        unit=checks.actor(state,key);p=active(unit) or profile(unit["species"])
        out.append(f"{p['name']}的{attack['name']}已结算基础伤害。附加条文待裁定：{extra}。〔{p['source']}〕")


def guard(card,op):
    if not active(card):return
    if shapechanged(card):return
    if wild(card):
        from engine.rules_wild_shape import guard
        return guard(card,op)
    kind=op.get("op")
    checks.require(kind not in _BLOCKED and (kind!="use" or op.get("name") in _SIMPLE_ACTIONS),"变形术形态不能施法、使用装备、职业能力或执行需要说话或用手的动作")
    if kind=="check" and (op.get("requires_speech") or op.get("requires_hands")):
        raise ValueError("该检定需要说话或用手，野兽形态无法执行")


def bind_rule_extensions(
    *, rules_aid_provider, rules_beasts_provider, rules_conditions_provider, rules_d4_provider,
    rules_effects_provider, rules_familiar_provider, rules_feat_support_provider,
    rules_goodberry_provider, rules_spell_hits_provider,
):
    """Install domain providers during engine initialization."""
    global rules_aid, rules_beasts, rules_conditions, rules_d4, rules_effects, rules_familiar
    global rules_feat_support, rules_goodberry, rules_spell_hits
    rules_aid = rules_aid_provider
    rules_beasts = rules_beasts_provider
    rules_conditions = rules_conditions_provider
    rules_d4 = rules_d4_provider
    rules_effects = rules_effects_provider
    rules_familiar = rules_familiar_provider
    rules_feat_support = rules_feat_support_provider
    rules_goodberry = rules_goodberry_provider
    rules_spell_hits = rules_spell_hits_provider
