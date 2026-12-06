"""PHB 66–69. Druid Wild Shape and the Circle of the Moon."""
from engine import attacks
from engine import characters
from engine import checks
from engine import damage
from engine import initiative
from engine import rules_build
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_feat_support
from engine import rules_goodberry
from copy import deepcopy
from fractions import Fraction
import re

from engine import rules_forms as forms


NAME="荒野形态"
ELEMENTS={"气元素","土元素","火元素","水元素"}
SCHEMA="""
wild_shape: actor，模式mode=observe/assume/revert/renew/heal。观察曾亲见的野兽传target:已在场生物ID；若无实体，需form及来自已发生、主持已记述的亲眼目击quote。
变身传form（已观察的野兽）或target（在场、可辨认的野兽），默认动作，月亮结社可传action:bonus。gear:{真实物品名:meld/drop/wear}，默认融入；wear须传fit:{物品名:结合身体/体型如何着装的实际理由}。
revert用附赠动作。renew安排到本期届满时消耗另一次使用延长原形态，保留当前生命。月亮结社heal用附赠动作，rank为消耗的法术位。10级可用两次变为四种元素。
野兽形态身体可用的原有特性仍可用；若进行需说话/手的行动标requires_speech/requires_hands。只能依实际生理条件与装备行动。
"""


def _level(c):return c.get("class_levels",{}).get("德鲁伊",0)


def _moon(c):return c.get("subclasses",{}).get("德鲁伊")=="月亮结社"


def _hands(p):
    return p["name"] in {"猿","巨猿","土元素"} or any(w in p.get("traits",[]) for w in ("使用工具","灵活双手"))


def _can_speak(p):
    return bool(p.get("form_languages"))


def _observe(state,key,op,ctx,previous):
    c=checks.actor(state,key);target=op.get("target")
    if target:
        checks.require(target in previous and target in state["enemies"],"须是先前已在场、实际见到的生物")
        unit=state["enemies"][target];loc=state.get("scene_location","")
        checks.require(unit.get("location",loc)==loc and unit["status"]!="escaped","已离场，无法在这里观察")
        checks.require(not unit.get("concealed") and "目盲" not in rules_effects.effect_names(c) and not rules_exploration_magic.dark_line(state,key,target),"看不清这只生物")
        tags=rules_effects.effect_names(unit)
        checks.require(not tags&{"隐形","隐形术","高等隐形术"} or "妖火" in tags or "识破隐形" in rules_effects.effect_names(c),"未看见隐形生物")
        p=forms.profile(unit["species"]);name=p["name"]
        if "form" in op:checks.require(forms.profile(checks.string(op["form"],"形态名称"))["name"]==name,"所见生物与所选形态不同")
        detail={"target":unit["id"],"place":loc,"minute":state["minutes"],"source":p["ref"]}
    else:
        p=forms.profile(checks.string(op.get("form"),"形态名称"));name=p["name"]
        q=checks.string(op.get("quote"),"已经发生的目击原话",330)
        past=[(ctx or {}).get("last_scene",""),*(x.get("text","") for x in (ctx or {}).get("routes",[]))]
        checks.require(any(q in passage for passage in past) and name in q and
                  re.search(r"亲眼|目睹|看见|看到|映入眼帘|出现在.{0,8}眼前",q) and
                  not re.search(r"并未|没有|没能|没见|未曾|如果|假如|也许|听说|传闻|想象|画像|插画|幻象|图鉴",q),"须引用主持记录中实际亲眼见到该野兽的原话")
        if key!="hero":checks.require(c["name"] in q,"目击记录未指明这位队员")
        detail={"quote":q,"place":state.get("scene_location",""),"minute":state["minutes"],"source":p["ref"]}
    c.setdefault("observed_beasts",{}).setdefault(name,detail)
    return name


def observe_combat(state,ids):
    for key in state["party"]:
        c=state["party"][key]
        if key not in ids or not _level(c) or c["status"]!="alive" or key in state["combat"].get("surprised",[]):continue
        for t in set(ids)&state["enemies"].keys():
            try:_observe(state,key,{"target":t},None,{t})
            except ValueError:continue


def _cost(c,amount):
    if _level(c)>=20:return
    resource=c.get("resources",{}).get(NAME,{})
    checks.require(resource.get("remaining",0)>=amount,f"荒野形态剩余次数不足，需要 {amount} 次")
    resource["remaining"]-=amount


def _gear(state,key,c,p,op):
    choice=op.get("gear",{});fit=op.get("fit",{})
    checks.require(isinstance(choice,dict) and isinstance(fit,dict),"gear与fit须按物品填写")
    inv=c["inventory"];armor=c.get("armor");hands=c.get("hands",{});worn=c.get("worn_magic",{})
    checks.require(all(inv.get(k,0)>0 and v in ("drop","meld","wear") for k,v in choice.items()),"须指定真实持有的物品及drop、meld或wear")
    keep=set()
    for item,mode in choice.items():
        if mode=="wear":
            checks.string(fit.get(item),"此物件可适配新形体的理由",200)
            checks.require(item in {*worn,*hands.values(),armor} or "背带" in item or "鞍" in item,"须已着装或持握，或确是适形携带器具")
            if item==armor:checks.require(p["size"]==c.get("size") and (_hands(p) or "坐骑" in item or "兽铠" in item),"普通护甲尺寸或身形不适合新形态")
            if item in hands.values():checks.require(_hands(p),"该形态没有能使用这件手持装备的手")
            keep.add(item)
        elif mode=="drop":
            ground={"item":item,"quantity":inv.pop(item),"location":state.get("scene_location",""),
                    "position":rules_exploration_magic.pos(state,key),"owner":c["name"]}
            if item==rules_goodberry.ITEM:
                for lot in rules_goodberry.take(c,ground["quantity"]):
                    state.setdefault("ground_items",[]).append({**ground,"quantity":lot["quantity"],"goodberry_batches":[lot]})
            else:state.setdefault("ground_items",[]).append(ground)
            rules_exploration_magic.dropped(state,key,item,ground)
            if c.get("armor")==item:c["armor"]=""
            for slot,old in list(hands.items()):
                if old==item:
                    hands[slot]=""
                    if characters.enchanted(item,{"盾牌","木盾"})[0]:c["shield"]=False
            worn.pop(item,None)
    available={i:inv[i] for i in keep}
    return {"inventory":available,"hands":{k:v if v in keep else "" for k,v in hands.items()},
            "armor":c["armor"] if c.get("armor") in keep else "",
            "shield":bool(c.get("shield") and hands.get("off") in keep),
            "worn_magic":{i:v for i,v in worn.items() if i in keep}}


def reconcile_gear(c,layer):
    inv=layer["before"]["inventory"]
    initial=layer.get("visible_inventory",{})
    for item in set(c["inventory"])|set(initial):
        qty=inv.get(item,0)+c["inventory"].get(item,0)-initial.get(item,0)
        if qty:inv[item]=qty
        else:inv.pop(item,None)
    before=layer["before"]
    if "worn_magic" in before:
        for item in initial:before["worn_magic"].pop(item,None)
        before["worn_magic"].update(c.get("worn_magic",{}))
    for slot,old in list(before["hands"].items()):
        new=c["hands"].get(slot,"")
        if old in initial or not old:before["hands"][slot]=new
    if before.get("armor") in initial or not before.get("armor"):before["armor"]=c.get("armor","")
    if not before.get("shield") or any(characters.enchanted(item,{"盾牌","木盾"})[0] for item in initial):
        before["shield"]=bool(c.get("shield"))


def _wild_values(c,p,gear):
    scores={**p["abilities"],**{a:c["abilities"][a] for a in ("int","wis","cha")}}
    original_pb=2+(c["level"]-1)//4
    def bonuses(old,published,expert,skill):
        result={}
        for name in set(old)|published.keys():
            a=rules_catalog.SKILL[name] if skill else name
            stat=(scores[a]-10)//2
            own=stat+original_pb*(1+int(name in expert)) if name in old else -100
            animal=published[name]+stat-(p["abilities"][a]-10)//2 if name in published else -100
            result[name]=max(own,animal)
        return result
    p["skill_bonus"]=bonuses(c["skills"],p["skill_bonus"],c.get("expertise",[]),True)
    p["save_bonus"]=bonuses(c["saves"],p["save_bonus"],[],False)
    p["pb"]=original_pb
    maximum=p["hp"]//2 if rules_conditions.fatigue(c)>=4 else p["hp"]
    dice=p["hit_count"];sides=p["hit_die"]
    values={**gear,"hp":maximum,"max_hp":maximum,"unexhausted_max_hp":p["hp"],"ac":p["ac"],"base_ac":p["ac"],
            "abilities":scores,"skills":list(p["skill_bonus"]),"saves":list(p["save_bonus"]),"size":p["size"],"speed":p["speed"],
            "traits":list(dict.fromkeys([*c.get("traits",[]),*p["traits"]])),"species":p["name"],"source":p["source"],
            "attacks":deepcopy(p["attacks"]),"hit_die":sides,"hit_dice":dice,"hit_pool":{str(sides):{"max":dice,"remaining":dice}},
            "magic_weapons":bool(_moon(c) and _level(c)>=6 and p["type"]=="野兽"),
            "resistances":list(dict.fromkeys([*c.get("resistances",[]),*p["resistances"]])),
            "immunities":list(dict.fromkeys([*c.get("immunities",[]),*p["immunities"]]))}
    for key,label in (("darkvision","黑暗视觉"),("blindsight","盲视"),("truesight","真实视觉")):
        f=re.search(label+r"\s*(\d+)",p["senses"])
        values[key]=max(int(f[1]),c.get(key,0)) if f else 0
    return values


def apply(state,op,out,context,previous):
    key=op.get("actor","hero");c=checks.actor(state,key);lv=_level(c)
    mode=op.get("mode","assume")
    checks.require(key in state["party"] and lv>=1,"须有德鲁伊职业")
    if op.get("name") in {"战斗荒野形态","元素荒野形态"}:
        checks.require(_moon(c),"此能力只属于月亮结社")
    if op.get("name")=="元素荒野形态":
        checks.require(lv>=10 and op.get("form") in ELEMENTS,"元素荒野形态须是10级月亮结社及四种指定元素")
    checks.require(rules_feat_support.awake(c),"失能时不能主动观察或使用荒野形态")
    if mode=="observe":
        name=_observe(state,key,op,context,previous);out.append(f"{c['name']}已记录亲眼见过的{name}。");return
    checks.require(lv>=2,"德鲁伊2级取得荒野形态")
    if mode in {"revert","renew","heal"}:
        checks.require(forms.wild(c),"当前须处于荒野形态")
        if mode=="revert":
            initiative.spend(state,key,"bonus");forms.lose_layer(state,key,out)
            out.append(f"{c['name']}恢复原形，生命 {c['hp']}/{c['max_hp']}。")
        elif mode=="renew":
            fx=next(e for e in c["effects"] if e.get("form_token")==c["form_state"]["layers"][-1]["token"])
            fx["renew_once"]=True
            out.append(f"{c['name']}将在本段变形届满时尝试使用荒野形态延续一次。")
        else:
            checks.require(_moon(c),"只有月亮结社能用法术位治疗形态")
            rank=checks.integer(op.get("rank"),1,9,"消耗的法术位")
            initiative.spend(state,key,"bonus");rules_build.spend_slot(c,rank,{**op,"rank":rank})
            damage.heal(c,attacks.damage_roll(state,f"{rank}d8",out,"战斗荒野形态"),out)
        return
    checks.require(mode=="assume","未知荒野形态模式")
    name=_observe(state,key,op,context,previous) if op.get("target") else checks.string(op.get("form"),"形态名称")
    p=deepcopy(forms.profile(name,elemental=lv>=10 and _moon(c)))
    name=p["name"];element=name in ELEMENTS
    if not element:
        if name not in c.get("observed_beasts",{}) and op.get("quote"):_observe(state,key,op,context,previous)
        checks.require(name in c.get("observed_beasts",{}),"尚无亲眼见过这种野兽的记录")
        cap=(max(1,lv//3) if lv>=6 else 1) if _moon(c) else 1 if lv>=8 else Fraction(1,2) if lv>=4 else Fraction(1,4)
        checks.require(Fraction(p["cr"])<=cap,f"超过该德鲁伊的野兽挑战等级上限 {cap}")
        checks.require(lv>=8 or "飞行" not in p["movement"],"8级前不能选择有飞行速度的野兽")
        checks.require(lv>=4 or "游泳" not in p["movement"],"4级前不能选择有游泳速度的野兽")
    action=op.get("action","bonus" if _moon(c) else "action")
    checks.require(action=="action" or action=="bonus" and _moon(c),"通常须用动作；月亮结社也可用附赠动作")
    initiative.spend(state,key,action);_cost(c,2 if element else 1)
    if forms.wild(c):forms.lose_layer(state,key,out)
    gear=_gear(state,key,c,p,op)
    if c.get("goodberry_batches"):gear["goodberry_batches"]=[]
    values=_wild_values(c,p,gear)
    period=(lv//2)*60
    forms.enter(state,key,p,values,source=NAME,caster=key,until=state["minutes"]+period,concentration=False,
                extra={"gear":dict(op.get("gear",{})),"visible_inventory":deepcopy(gear["inventory"]),"cost":2 if element else 1,"period":period})
    out.append(f"{c['name']}以荒野形态变为{name}，HP {c['hp']}，保留心智属性，至多 {lv//2} 小时。")
    if op.get("gear"):
        labels={"drop":"掉落原地","meld":"融入形态","wear":"继续着装"}
        out.append("、".join(i+"："+labels[mode] for i,mode in op["gear"].items())+"。")


def tick(state):
    for key,c in state["party"].items():
        data=c.get("form_state")
        if not data:continue
        layers={l["token"]:l for l in data["layers"] if l.get("kind")==NAME}
        for fx in list(c.get("effects",[])):
            token=fx.get("form_token")
            if token not in layers:continue
            if c["status"] in {"dead","dying","stable"} or "昏迷" in rules_effects.effect_names(c):
                rules_effects.remove(state,key,lambda e:e is fx)
            elif fx.get("renew_once") and fx["until"]<=state["minutes"]+1e-8:
                fx.pop("renew_once")
                if not forms.wild(c):continue
                cost=layers[token]["cost"]
                if _level(c)>=20 or c["resources"][NAME]["remaining"]>=cost:
                    _cost(c,cost);fx["until"]+=layers[token]["period"]


def guard(c,op):
    kind=op.get("op");p=forms.active(c)
    if kind=="pearl_of_power" or op.get("requires_speech"):checks.require(_can_speak(p),"当前形态不能说话")
    if op.get("requires_hands"):checks.require(_hands(p),"当前形态无法执行需要手的动作")
    if kind in {"scribe","trade","equip","pickup","light_object","attune","wear_magic","recover","stabilize"}:
        checks.require(_hands(p),"当前形态无法用手操作装备")
    if kind=="level":raise ValueError("先恢复原形再进行角色升级")


def sources(text):
    if not re.search(r"荒野形态|荒野变身|野性变身|动物形态|野兽形态|野兽施法|大德鲁伊|月亮结社|千面相|我变(?:成|作|为)",text):return []
    from books import library
    ids=["phb:r66-1618"]
    if re.search("月亮|结社|元素|原初|法术位|附赠|治疗",text):ids+=["phb:r69-569","phb:r69-696","phb:r69-844","phb:r69-917"]
    if re.search("施法|大德鲁伊|千面相",text):ids+=["phb:r67-1021","phb:r67-1113","phb:r69-989"]
    return [library.read(s) for s in ids]


def components(c,owner,comp,priced,expend):
    lv=_level(c);wild=forms.wild(c)
    druid=owner in {"德鲁伊","千面相","大地结社","月亮结社"}
    if wild:
        checks.require(druid and lv>=18,"野兽施法须为18级以上德鲁伊的德鲁伊法术")
        checks.require("M" not in comp.upper() or lv>=20 and not priced and not expend,"野兽形态不能提供该法术的材料成分")
        return ""
    if druid and lv>=20:
        return re.sub(r"(?<![A-Za-z])[VS](?![A-Za-z])","",comp) if priced or expend else ""
    return comp
