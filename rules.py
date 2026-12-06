"""Transactional, server-rolled 2014 rules for one player and one companion."""
import copy
from contextvars import ContextVar
import re
from library import AMMO_ALIASES
import library_trade
import secrets
import uuid
import rules_dmg_options as dmg_options
import oath_atonement
import rules_travel
import rules_ranger
import rules_downtime
import rules_supplies
import rules_divination as divination
import rules_images as images
import rules_thoughts as thoughts
import rules_familiar as familiars
import rules_mage_armor as mage_armor
import rules_mending as mending
import rules_precision as precision
import rules_weapon_bond as weapon_bond
import rules_hiding as hiding
import rules_maneuvers as maneuvers
import rules_parry as parry
import rules_d4 as spell_d4
import rules_tactical_cantrips as tactical_cantrips
import rules_mage_hand as mage_hand
import rules_long_cast as long_cast
import rules_vigor as vigor
import rules_aid as aid
import spell_material_story
import rules_planar as planar
import rules_statblocks as statblocks
import rules_restoration as restoration
import rules_sleep as sleep_magic
import rules_alarm as alarm
import rules_goodberry as goodberry
import rules_dragonborn as dragonborn
import rules_recuperation as recuperation
import book_actions
import rules_forms as forms
import rules_web as web
import rules_silence as silence
import rules_minor_magic as minor_magic
import rules_hex as hexes
import rules_shillelagh as shillelagh
import rules_social as social
import rules_charm as social_magic
import rules_ram_ring as ram_ring
import rules_wild_shape as wild_shape
import rules_inspiration as inspiration
import rules_gnomes as gnomes
import rules_mobility as mobility
import rules_stabilizing as stabilization
import rules_message as message_spell
import rules_help as cooperation
import rules_rage as rage
import ability_generation
import barbarian_instinct
import rules_barbarian_attack as barbarian_attacks
import rules_primal as primal
from collections import Counter

from rules_catalog import (SPELL_NAMES, ABILITIES, BACKGROUND, BACKGROUND_GEAR, BACKGROUND_ALIAS, BG_VARIANTS, CASTER,
                           CLASS, RACE, RACE_ALIAS, SKILL, SKILL_ALIAS, SLOTS, START,
                           SUBCLASS, tables)


from adventure_registry import is_lost


def initial():
    return {"party": {}, "enemies": {}, "combat": {}, "fallen": [], "rolls": [], "minutes": 0}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, low, high, label):
    require(type(value) is int and low <= value <= high, f"{label}须为 {low} 至 {high} 的整数")
    return value


def string(value, label, length=100):
    require(isinstance(value, str) and 0 < len(value.strip()) <= length, f"{label}为空或过长")
    return value.strip()


def names(value, label):
    require(isinstance(value, list) and all(isinstance(v,str) and v for v in value), f"{label}须为名称数组")
    require(len(value)==len(set(value)), f"{label}有重复选择")
    return value


def mod(card, ability):
    return (card["abilities"][ability]-10)//2


def proficiency(card):
    if profile:=forms.active(card):return profile["pb"]
    return 2+(card.get("level",1)-1)//4


def actor(state, key):
    unit = state["party"].get(key) or state["enemies"].get(key) or beasts.units(state).get(key) or familiars.units(state).get(key)
    require(unit is not None, f"角色编号不存在：{key}")
    return unit


def dice(sides):
    return parry.entropy(sides,lambda:bardic.entropy(sides,secrets.randbelow))


def aura_bonus(state,key):
    if key not in state["party"] and key not in beasts.units(state) and key not in familiars.units(state) and not state["enemies"].get(key,{}).get("allied_mount"):return 0
    best=0
    for owner,pal in state["party"].items():
        level=pal.get("class_levels",{}).get("圣武士",0)
        if level<6 or pal.get("status")!="alive" or conditions.all_names(pal)&conditions.INCAPACITATED:continue
        if key!=owner:
            a,b=divination.where(state,key),divination.where(state,owner)
            if a is None or b is None or exploration_magic.separation(a,b)>(30 if level>=18 else 10):continue
        best=max(best,1,mod(pal,"cha"))
    return best

def save_bonus(state,key,ability):
    return _base_save_bonus(state,key,ability)+aura_bonus(state,key)

def _base_save_bonus(state,key,ability):
    card=actor(state,key)
    bonus=mod(card,ability)+proficiency(card)*(ability in card.get("saves",[]))
    # d20 applies the ranger companion and Wild Shape adjustments once.
    if beasts.owner_of(state,key) or forms.wild(card):return bonus
    if form:=forms.active(card):return form["save_bonus"].get(ability,bonus)
    if key in state["enemies"] and (block:=forms.block(card.get("species",""))):
        return forms.printed_bonuses(block[-1])[1].get(ability,bonus)
    return bonus


def roll_expr(expr, critical=False):
    expr=str(expr).replace(" ","").lower()
    if expr.isdecimal():
        return integer(int(expr),0,1000,"常数"), []
    match=re.fullmatch(r"(\d{1,2})d(\d+)([+-]\d+)?",expr)
    require(match, "骰式示例 2d6+3")
    count,sides,bonus=int(match[1]),int(match[2]),int(match[3] or 0)
    require(1<=count<=40 and sides in {2,3,4,6,8,10,12,20,100} and abs(bonus)<=100, "骰式超出范围")
    faces=[dice(sides) for _ in range(count*(2 if critical else 1))]
    return max(0,sum(faces)+bonus),faces


def record(state, out, text, faces, hidden=False, **details):
    state["rolls"].append({"text":text,"faces":faces,"hidden":bool(hidden),**details})
    if not hidden: out.append(text)


def d20(state, out, reason, bonus, dc, advantage=0, hidden=False, attack=False, critical_at=20, *, actor_key=None, target_key=None, save_ability=None, one_shot=False, ability=None, disadvantage=False,context=None,superiority=None,proficient_check=None,strength_melee=False):
    reckless=[]
    if attack:
        barbarian_attacks.first_attack(state,actor_key,context,out)
        reckless=barbarian_attacks.advantages(state,actor_key,target_key,strength_melee)
        rage.attack_attempt(state,actor_key,target_key)
    if attack and state.get("hiding") and hiding.guessed_wrong(state,actor_key,target_key,context):
        effects.break_invisibility(state,actor_key)
        hiding.reveal(state,actor_key)
        record(state,out,"这次攻击没有命中。",[],hidden,success=False)
        return False,0
    if save_ability and beasts.owner_of(state,actor_key):
        pet=actor(state,actor_key)
        if save_ability in pet["save_bonus"]:
            bonus+=pet["save_bonus"][save_ability]-mod(pet,save_ability)-proficiency(pet)
    if save_ability and actor_key and forms.wild(unit:=actor(state,actor_key)):
        prof=forms.active(unit)["save_bonus"]
        if save_ability in prof:
            bonus+=prof[save_ability]-mod(unit,save_ability)-proficiency(unit)*int(save_ability in unit["saves"])
    advantage=integer(advantage,-1,1,"优势标志")
    if attack and target_key and (step:=state.get("combat",{}).get("footwork")) and step["actor"]==target_key:
        dc+=step["ac"]
    save_cover=(context or {}).get("save_cover_bonus",0) if save_ability=="dex" else 0
    if is_lost(state) and state.get("combat",{}).get("lookout") and actor_key and target_key:
        import adventure_lookout
        if attack:context=adventure_lookout.attack_context(state,actor_key,target_key,context)
        if save_ability=="dex":
            save_cover=max(save_cover,{"none":0,"half":2,"three_quarters":5}[adventure_lookout.cover(state,target_key,actor_key)])
    if attack and actor_key and target_key and blade_wall_cover(state,actor_key,target_key):
        old=(context or {}).get("cover","none")
        if isinstance(old,dict):old=old.get(target_key,"none")
        if old in ("none","无","half","半身"):
            context={**(context or {}),"cover":"three_quarters"}
    if save_ability=="dex" and actor_key:
        origin=target_key or (context or {}).get("cover_origin")
        if origin and blade_wall_cover(state,origin,actor_key):save_cover=max(save_cover,5)
        cover=(context or {}).get("cover","none")
        if isinstance(cover,dict):cover=cover.get(actor_key,"none")
        bonus+=max(save_cover,{"half":2,"半身":2,"three_quarters":5,"四分之三":5}.get(cover,0))
    if attack and actor_key and target_key and context and "cover" in context:
        dc+=feat_rules.cover_bonus(state,actor_key,target_key,context)
    automatic=""
    if actor_key:
        disadvantage=disadvantage or any(f.get("legendary_disadvantage") for f in actor(state,actor_key).get("effects",[]))
        if save_ability in {"str","dex"} and effects.effect_names(actor(state,actor_key))&{"麻痹","震慑","石化","昏迷"}:
            automatic="当前状态使力量和敏捷豁免自动失败"
        elif not attack and not save_ability:automatic=conditions.check_context(state,actor_key,target_key,context or {})
    if automatic:
        if save_ability and statblocks.resistance(state["enemies"].get(actor_key,{}),state["minutes"]):
            record(state,out,reason+"：消耗一次传奇抗性，自动失败的豁免改为成功。",[],False,success=True,dc=dc)
            return True,0
        record(state,out,f"{reason}：{automatic}。",[],hidden,success=False,dc=dc,automatic=True)
        return False,0
    assistance=cooperation.consume(state,actor_key,target_key,attack,save_ability,ability,context)
    if attack and actor_key and target_key:
        disadvantage=disadvantage or conditions.ward_against(state,target_key,actor_key)
    environment=state.get("scene_lighting",{}).get(state.get("scene_location",""),state.get("environment",{}))
    info=context or {}
    if actor_key and actor(state,actor_key).get("race")=="卓尔" and (
            attack or not save_ability and info.get("skill")=="察觉" and info.get("sense") in ("sight","视觉")):
        disadvantage=disadvantage or any(value is True for value in
            (environment.get("direct_sunlight"),info.get("direct_sunlight"),actor(state,actor_key).get("direct_sunlight"),
             target_key and actor(state,target_key).get("direct_sunlight")))
    if save_ability and actor_key and book_actions.save_advantage(actor(state,actor_key),save_ability,context):
        disadvantage=disadvantage or advantage<0
        advantage=1
    advantage,extra=effects.roll_adjustments(state,actor_key,target_key,attack,save_ability,advantage,one_shot,ability,disadvantage,context,helped=bool(assistance),reckless=bool(reckless))
    receipt={"assisted_by":assistance} if assistance else {}
    if reckless:
        receipt["reckless_source"]=barbarian_attacks.R_REF
        reason+="（"+"、".join(reckless)+"）"
    if barbarian_instinct.danger(state,actor_key,save_ability,context):
        reason+="（险境感知）"
        receipt["instinct_ref"]=barbarian_instinct.DANGER
    if assistance:reason+="（"+"、".join(v["name"] for v in assistance)+"协助）"
    if context and context.get("passive"):
        require(actor_key and not attack and not save_ability and dc is not None,"被动检定须为有难度的属性检定")
        feats=actor(state,actor_key).get("feats",[])
        skill=SKILL_ALIAS.get(context.get("skill"),context.get("skill"))
        if "观察力" in feats and (ability,skill) in {("wis","察觉"),("int","调查")}:extra.append(("观察力",5))
        if context.get("fast_pace") and skill=="察觉" and "地城探索者" not in feats:extra.append(("快速步调",-5))
        total=10+bonus+5*advantage+sum(v for _,v in extra)
        total,source=primal.resolve_total(state,actor_key,ability,attack,save_ability,total,reason,hidden,receipt)
        record(state,out,f"{reason}：被动值 {total}{source}，目标 {dc}，{'成功' if total>=dc else '失败'}。",[],hidden,total=total,dc=dc,extra=extra,success=total>=dc,advantage=advantage,**receipt)
        return total>=dc,0
    faces=[dice(20) for _ in range(1+int(bool(advantage)))]
    face=min(faces) if advantage<0 else max(faces)
    roller=state.get("party",{}).get(actor_key,{})
    if "半身人" in roller.get("race","") and 1 in faces:
        index=faces.index(1)
        faces[index]=dice(20)
        reason+=f"（半身人幸运：1 重掷为 {faces[index]}）"
        receipt["halfling_luck"]={"original":1,"index":index,"replacement":faces[index]}
        face=min(faces) if advantage<0 else max(faces)
    lucky_users=[]
    for owner in dict.fromkeys([actor_key,target_key] if attack else [actor_key]):
        pool=state.get("party",{}).get(owner,{}).get("resources",{}).get("幸运点",{})
        if pool.get("remaining") and not hidden and parry.can_prompt():
            if parry.optional(owner,"幸运点",f"{reason}，d20 {faces}。花1点幸运点加掷一颗？"):
                pool["remaining"]-=1
                lucky_users.append(owner)
    if len(lucky_users)==1:
        owner=lucky_users[0]
        additional=dice(20)
        if parry.optional(owner,"选择骰面",f"原骰 {faces}，额外骰 {additional}。采用额外骰？"):
            face=additional
        elif len(set(faces))>1:
            alternate=next(n for n in faces if n!=face)
            if parry.optional(owner,"选择原骰",f"按优劣势原取 {face}，改选另一枚 {alternate}？"):
                face=alternate
        faces=[*faces,additional]
        reason+=f"（幸运点：采用 {face}）"
    elif lucky_users:
        reason+="（双方幸运点相互抵消）"
    if (face<10 and ability and not attack and not save_ability and roller.get("class_levels",{}).get("游荡者",0)>=11
            and (context or {}).get("use_reliable_talent") is not False):
        if proficient_check is None:
            from knowledge_domain import check_bonus
            skill=(context or {}).get("skill")
            proficient_check=check_bonus(roller,ability,SKILL_ALIAS.get(skill,skill),(context or {}).get("tool"),False)>=proficiency(roller)
        if proficient_check:
            receipt["reliable_talent"]={"source":"phb:r96-1326","rolled":face,"used":10}
            reason+="（可靠才能：骰面 "+str(face)+" 视为 10）"
            face=10
    if not any(name in spell_d4.SINGLE for name,_ in extra):
        extra.extend(spell_d4.after_die(state,actor_key,attack,save_ability,context,faces,face))
    if superiority:extra.extend(precision.adjustment(state,actor_key,superiority,faces,face))
    extra.extend(bardic.extra(state,actor_key,attack,save_ability,ability,target_key,faces,face))
    total=face+bonus+sum(v for _,v in extra)
    added="".join("（克敌机先提供优势）" if n==tactical_cantrips.STRIKE else f" {v:+}（{n}）" for n,v in extra)
    total,source=primal.resolve_total(state,actor_key,ability,attack,save_ability,total,reason,hidden,receipt)
    added+=source
    if dc is None:
        require(not attack and not save_ability,"对抗双方分别作属性检定。")
        record(state,out,f"{reason}：d20 {faces} {bonus:+}{added} = {total}",faces,hidden,
               total=total,modifier=bonus,extra=extra,advantage=advantage,**receipt)
        return None,face
    if attack and target_key and (face>=critical_at or face!=1 and total>=dc):
        dc+=feat_rules.defend(state,target_key,total,dc,face>=critical_at,context,out)
        previous_ac=actor(state,target_key)["ac"]
        if face>=critical_at or total>=dc: effects.try_shield(state,target_key,out)
        dc+=actor(state,target_key)["ac"]-previous_ac
    def save_passes(face,total):
        if save_ability=="death" and face in (1,20):return face==20
        return total>=dc
    success=save_passes(face,total) if not attack else (face>=critical_at or face!=1 and total>=dc)
    if save_ability and not success and statblocks.resistance(state["enemies"].get(actor_key,{}),state["minutes"]):
        success=True
        out.append(reason+"：消耗一次传奇抗性，豁免改为成功。")
    saver=state["party"].get(actor_key) if save_ability and not success else None
    if saver and build.diamond_soul(saver) and saver.get("resources",{}).get("气",{}).get("remaining",0)>0 and parry.can_prompt():
        if parry.decide({"type":"diamond","actor":actor_key,"reason":reason,"total":total,"dc":dc},
                        public_faces=None if hidden else faces):
            saver["resources"]["气"]["remaining"]-=1
            receipt["diamond_soul"]={"source":"phb:r79-578","original_faces":faces,"original_total":total}
            faces=[dice(20) for _ in range(1+int(bool(advantage)))]
            face=min(faces) if advantage<0 else max(faces)
            total=face+bonus+sum(v for _,v in extra)
            success=save_passes(face,total)
            reason+="（金刚魂消耗 1 点气重掷）"
        elif not hidden:
            receipt["previewed_save"]=True
    fighter_pool=(saver or {}).get("resources",{}).get("不屈",{})
    if not success and fighter_pool.get("remaining",0)>0 and parry.can_prompt():
        question={"type":"fighter_save","actor":actor_key,"reason":reason,"faces":faces,"total":total,"dc":dc,"hidden":hidden}
        if parry.decide(question):
            receipt.pop("previewed_save",None)
            fighter_pool["remaining"]-=1
            receipt["fighter_save"]={"source":"phb:r72-1203","original_faces":faces,"original_total":total}
            faces=[dice(20) for _ in faces]
            face=min(faces) if advantage<0 else max(faces)
            total=face+bonus+sum(v for _,v in extra)
            success=save_passes(face,total)
            reason+="（不屈重掷）"
        elif not hidden:
            receipt["previewed_save"]=True
    if attack and state.get("combat",{}).get("active"):
        state["combat"].pop("melee_miss",None)
        if not success and context and context.get("ranged_attack") is False:state["combat"]["melee_miss"]=[actor_key,target_key]
    text=f"{reason}：d20 {faces} {bonus:+}{added} = {total}，目标 {dc}，{'成功' if success else '失败'}"
    if attack and critical_at<20 and face>=critical_at:
        text+=f"（勇士武器重击，骰面 {critical_at}–20）"
    record(state,out,text,faces,hidden,total=total,modifier=bonus,extra=extra,dc=dc,success=success,advantage=advantage,**receipt)
    if attack and target_key and "曳光弹" in effects.effect_names(actor(state,target_key)):effects.remove(state,target_key,lambda fx:fx["name"]=="曳光弹")
    if attack and actor_key and "恶言相加" in effects.effect_names(actor(state,actor_key)):effects.remove(state,actor_key,lambda fx:fx["name"]=="恶言相加")
    if attack and actor_key:
        effects.break_invisibility(state,actor_key)
        if state.get("hiding"):hiding.reveal(state,actor_key)
    return success,face


ARMOR={"布甲":(11,9),"皮甲":(11,9),"镶钉皮甲":(12,9),"兽皮甲":(12,2),"链甲衫":(13,2),"鳞甲":(14,2),"胸甲":(14,2),"半身板甲":(15,2),"环甲":(14,0),"链甲":(16,0),"板条甲":(17,0),"板甲":(18,0)}
GEAR_DEFAULT={"军用":"长剑","军用近战":"长剑","简易":"长棍","简易近战":"长棍","乐器":"鲁特琴"}
INSTRUMENTS="风笛 鼓 扬琴 长笛 鲁特琴 里拉琴 角号 排箫 芦笛 提琴".split()
# Older saves can still carry a focus under its original catalog label.
BARD_FOCI=INSTRUMENTS+["芦笛古角","肖姆管","维奥尔琴"]
# PHB 150. Qualify general item names so mundane gems and jewelry stay distinct.
ARCANE_FOCI={"奥术法器",*(f"{name}（奥术法器）" for name in ("水晶","法球","权杖","法杖","魔杖"))}
HOLY_FOCI={"圣徽",*(f"{name}（圣徽）" for name in ("护符","徽章","圣物匣"))}
DRUID_FOCI={"德鲁伊法器","槲寄生枝条","图腾","木质法杖","紫衫魔杖"}
CLASS_FOCI={"法师":ARCANE_FOCI,"邪术师":ARCANE_FOCI,"术士":ARCANE_FOCI,
            "牧师":HOLY_FOCI,"圣武士":HOLY_FOCI,"德鲁伊":DRUID_FOCI,"吟游诗人":set(BARD_FOCI)}
CASTING_GEAR={"材料包"}.union(*CLASS_FOCI.values())
SPELL_ALIAS={**SPELL_NAMES,"地狱叱喝":"炼狱叱喝","火焰弹":"火焰箭","火焰矢":"火焰箭","冰冻射线":"冷冻射线","寒冰射线":"冷冻射线","治疗轻伤":"疗伤术","治疗真言":"治愈真言","寻找魔宠":"获得魔宠","魔法小伎俩":"魔法伎俩","神导术":"神导术"}
PREPARED={"法师","德鲁伊","牧师","圣武士"}
CANTRIPS={"法师":3,"吟游诗人":2,"术士":4,"邪术师":2,"德鲁伊":2,"牧师":3}
KNOWN={"吟游诗人":[4,5,6,7,8,9,10,11,12,14,15,15,16,18,19,19,20,22,22,22],"术士":[2,3,4,5,6,7,8,9,10,11,12,12,13,13,14,14,15,15,15,15],"邪术师":[2,3,4,5,6,7,8,9,10,10,11,11,12,12,13,13,14,14,15,15],"游侠":[0,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11]}
SPELL_DEFAULT={"法师":"火焰箭 法师之手 魔法伎俩 魔法飞弹 护盾术 法师护甲 侦测魔法 睡眠术 获得魔宠","牧师":"圣火术 神导术 光亮术 疗伤术 曳光弹 祝福术 治愈真言","德鲁伊":"燃火术 神导术 疗伤术 妖火 纠缠术 神莓术","吟游诗人":"恶言相加 法师之手 治愈真言 魅惑人类 侦测魔法 不谐低语","邪术师":"魔能爆 次级幻影 脆弱诅咒 阿迦瑟斯之铠","术士":"火焰箭 冷冻射线 法师之手 魔法伎俩 魔法飞弹 护盾术"}
DOMAIN={"生命领域":"祝福术 疗伤术 次级复原术 灵体武器 希望信标 回生术 防死结界 信仰守卫 群体疗伤术 死者复活","知识领域":"命令术 鉴定术 卜筮术 暗示术 回避侦测 死者交谈 秘法眼 困惑术 通晓传奇 探知","光明领域":"燃烧之手 妖火 炽焰法球 灼热射线 昼明术 火球术 信仰守卫 火墙术 焰击术 探知","自然领域":"化兽为友 动物交谈 树肤术 荆棘丛生 植物滋长 风墙术 支配野兽 擒抱藤 疫病虫群 树跃术","风暴领域":"云雾术 雷鸣波 造风术 粉碎音波 召雷术 雪雨暴 操控水体 冰风暴 湮灭波 疫病虫群","诡术领域":"魅惑人类 易容术 镜影术 行踪无迹 闪现术 解除魔法 任意门 变形术 支配人类 篡改记忆","战争领域":"神恩 虔诚护盾 魔化武器 灵体武器 十字军披风 灵体卫士 行动自如 石肤术 焰击术 怪物定身术"}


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
    if job in {"游侠","圣武士"}:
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
        if any(e["name"]=="法师护甲" for e in card.get("effects",[])) and 13+mod(card,"dex")>profile["ac"]:
            parts=[("法师护甲",13),("敏捷",mod(card,"dex"))]
        from rules_effects import ac_bonus
        return parts+ac_bonus(card)
    dex = mod(card,"dex")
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
            parts.append(("体质 · 无甲防御",mod(card,"con")))
        if unarmored == "武僧" and not shield:
            parts.append(("感知 · 无甲防御",mod(card,"wis")))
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
    from book_actions import magic_bonus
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
    require(choices is None or isinstance(choices,list) and len(choices)==len(groups),
            "equipment 须按装备组选齐："+START[job])
    result=Counter()
    for i,group in enumerate(groups):
        default=group.split("|")[0].split("+")
        require(not choices or isinstance(choices[i],str),"装备组应为字符串")
        selected=choices[i].split("+") if choices else [GEAR_DEFAULT.get(t,t) for t in default]
        focus_options=starting_focus_options(group)
        if len(selected)==1 and (selected[0] in focus_options or selected[0] in focus_options.values()):
            result[focus_options.get(selected[0],selected[0])]+=1
            continue
        def matches(want,have):
            if want==have: return True
            if want=="乐器" and have in INSTRUMENTS: return True
            return want in GEAR_DEFAULT and have in weapon and weapon[have]["category"].startswith(want)
        require(any(len(selected)==len(option.split("+")) and all(matches(w,h) for w,h in zip(option.split("+"),selected)) for option in group.split("|")),f"第{i+1}装备组合法选项：{group}")
        for item in selected: add_token(result,item)
    from rules_catalog import PACKS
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
        from rules_paths import PATRON
        extra=PATRON.get(card["subclass"],"").split()
        return {**pool,**{s:i//2+1 for i,s in enumerate(extra)}}
    return pool


def spell_counts(card):
    job,level=card["class"],card["level"]
    half=job in {"游侠","圣武士"}
    magic=card["subclass"] in {"奥法骑士","诡术师"}
    if magic: return (3 if card["subclass"]=="诡术师" else 2)+int(level>=10),[3,4,4,4,5,6,6,7,8,8,9,10,10,11,11,11,12,13][level-3]
    cantrips=CANTRIPS.get(job,0)
    cantrips+=int(cantrips>0)*(int(level>=4)+int(level>=10))
    if job=="法师": known=6+2*(level-1)+len(card.get("scribed",[]))
    elif job in KNOWN: known=KNOWN[job][level-1]
    elif job in PREPARED: known=max(1,(level//2 if half else level)+mod(card,CASTER[job])) if slot_max(card) else 0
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
    domain=[SPELL_NAMES.get(s,s) for s in DOMAIN.get(card["subclass"],"").split()[:min(rank,5)*2]]
    divine=card["class"] in PREPARED-{"法师"}
    if divine and daily is None and "prepared" in op:
        daily=[SPELL_ALIAS.get(s,s) for s in names(op["prepared"],"准备法术")]
        require(len([s for s in daily if s not in domain])<=known,"准备法术数量超过本职业上限")
    if divine and daily is not None:
        daily=[s for s in daily if s not in domain]
        require(all(0<pool.get(s,0)<=rank for s in daily),"准备清单含不在职业表或环阶不符的法术")
    if daily is not None and card["class"] in PREPARED-{"法师"}:
        known=len(daily)
    by_rank=sorted(pool,key=lambda s:pool[s],reverse=True) if old else list(pool)
    preferred=list(dict.fromkeys((old or [])+list(card.get("secret_spells",{}))+([] if old else SPELL_DEFAULT.get(card["class"],"").split())+by_rank))
    if divine:preferred=[s for s in preferred if s not in domain]
    schools={"诡术师":("幻术","附魔"),"奥法骑士":("防护","塑能")}.get(card["subclass"])
    if schools:
        from rules_catalog import spell_details
        restricted=lambda s: not any(v in spell_details()[s]["school"] for v in schools) and pool[s]>0
        preferred=[s for s in preferred if s in pool and not restricted(s)]+[s for s in preferred if s in pool and restricted(s)]
        if card["subclass"]=="奥法骑士" and old:
            omitted=(op.get("replace_spell") or {}).get("from")
            preferred=[s for s in dict.fromkeys([*old,*preferred]) if s!=omitted]
        if card["subclass"]=="诡术师": preferred=["法师之手"]+[s for s in preferred if s!="法师之手"]
    default=[s for s in preferred if pool.get(s)==0][:cantrips]+[s for s in preferred if 0<pool.get(s,99)<=rank][:known]
    chosen=[SPELL_ALIAS.get(s,s) for s in names(op.get("spells",default),"法术")]
    if divine:chosen=[s for s in chosen if s not in domain]
    if daily is not None and card["class"] in PREPARED-{"法师"}:
        chosen=[s for s in chosen if s not in pool or pool[s]==0]+daily
    require(all(s in pool and pool[s]<=rank for s in chosen),"法术不在职业表或环阶过高："+str([s for s in chosen if s not in pool or pool[s]>rank]))
    for is_cantrip,limit in ((True,cantrips),(False,known)):
        remaining=limit-sum((pool[s]==0)==is_cantrip for s in chosen)
        require(remaining>=0,"职业法术数量超出上限")
        chosen.extend([s for s in preferred if s not in chosen and pool.get(s,99)<=rank and (pool[s]==0)==is_cantrip][:remaining])
    require(sum(pool[s]==0 for s in chosen)==cantrips and sum(pool[s]>0 for s in chosen)==known,f"法术选择应为 {cantrips} 个戏法与 {known} 个有环法术")
    if schools:
        require(sum(restricted(s) for s in chosen)<=1+sum(card["level"]>=n for n in (8,14,20)),"该等级允许的跨学派法术数量已满")
        require(card["subclass"]!="诡术师" or "法师之手" in chosen,"诡术师必须选择法师之手")
    if old:
        require({s for s in old if pool.get(s)==0}<=set(chosen),"升级时不能替换已知戏法")
        if card["class"] in KNOWN: require(len(set(old)-set(chosen))<=1,"升级时至多替换一个已知法术")
    if old and card["class"]=="法师":
        require(set(old).issubset(chosen),"升级保留法术书已有法术")
    card["spells"]=chosen
    leveled=[s for s in chosen if pool[s]>0]
    if card["class"]=="法师":
        cap=max(1,card["level"]+mod(card,"int"))
        prepared=names(daily if daily is not None else op.get("prepared",leveled[:cap]),"准备法术")
        require(set(prepared)<=set(leveled) and len(prepared)<=cap,"法师准备清单超额或不在法术书内")
        card["prepared"]=prepared
    else: card["prepared"]=leveled
    card["domain_spells"]={s:i//2+1 for i,s in enumerate(domain)}


def choose_subclass(card,op):
    level,choices=SUBCLASS[card["class"]]
    if card["class"]=="圣武士" and card.get("oath_atonement",{}).get("stage") in oath_atonement.PENDING:
        require(not op.get("subclass"),"赎罪试炼完成前，升级不会恢复或更换圣誓。")
        return ""
    if card["level"]<level:
        require(not op.get("subclass"),f"{level}级才能选择子职")
        return ""
    prior=card.get("subclass")
    sub=op.get("subclass",prior or choices.split()[0])
    require(not prior or prior==sub,"已确定的子职不可在升级时更换")
    optional=dmg_options.SUBCLASSES.get(sub)
    if optional:
        require(optional==(card["class"],level),"此可选子职与职业不相符。")
        require(sub in card.get("dmg_options",{}),"该可选子职尚未获准。")
    else:require(sub in choices.split(),f"子职应选：{choices}")
    return sub


def roll_trinket(state,out,reason):
    import book_tables
    source="phb:t-dice-160-0-2"
    table=book_tables.local_tables()[source]
    face=dice(table.die)
    for label,item in table.rows:
        low,high=book_tables.bounds(label,table.die)
        if low<=face<=high:
            evidence={"id":source,"title":table.hit([(label,item)])["title"],"quote":f"{label} ｜ {item}"}
            record(state,out,f"{reason} d100 [{face}]：{item}。",[face],total=face,source=source,table_evidence=evidence)
            return item
    raise ValueError("饰品表中缺少本次骰面的条目")


def create(state,op,out):
    role=op.get("actor","hero")
    require(role in {"hero","companion"},"actor 应为 hero 或 companion")
    old=state["party"].get(role)
    require(not old or old["status"]=="dead","该角色位已有在世角色")
    job={"盗贼":"游荡者","圣骑士":"圣武士","吟游诗人（诗人）":"吟游诗人","术师":"术士"}.get(op.get("class"),op.get("class")); race=RACE_ALIAS.get(op.get("race"),op.get("race"))
    bg={**BACKGROUND_ALIAS,"贤者":"智者","侍祭":"侍僧","浪人":"化外之民","民间英雄":"平民英雄","街童":"流浪儿","工会工匠":"公会工匠","江湖骗子":"骗子","孤儿":"流浪儿"}.get(op.get("background"),op.get("background"))
    if "racial_skill" in op:
        skill=string(op["racial_skill"],"种族技能")
        op={**op,"racial_skill":SKILL_ALIAS.get(skill,skill)}
    if "race_skills" in op:
        racial=[SKILL_ALIAS.get(s,s) for s in names(op["race_skills"],"种族技能")]
        op={**op,"race_skills":names(racial,"种族技能")}
        require(race in {"半精灵","变体人类"},"该种族没有自选种族技能。")
        if race=="变体人类":
            require(len(racial)==1 and op.get("racial_skill",racial[0])==racial[0],"变体人类须选择一项种族技能。")
            op={**op,"racial_skill":racial[0]}
    require("racial_skill" not in op or race=="变体人类","只有变体人类使用单项种族技能选择。")
    custom=build.custom_background({**op,"race":race,"class":job})
    require(type(op.get("starting_wealth",False)) is bool,"请明确选择职业起始财富或范例装备。")
    if op.get("shopping"):require(op.get("starting_wealth"),"自购起装须选择职业起始财富。")
    if op.get("starting_wealth"):
        require(op.get("background_gear") is None,"职业起始财富与背景装备包二选一。")
    origin=custom["base"] if custom else bg
    trophy=op.get("soldier_trophy")
    if trophy is not None:
        require(origin=="士兵" and not op.get("starting_wealth") and trophy in ("匕首","毁坏的武器","军旗碎片"),"士兵装备包的战利品可选匕首、毁坏的武器或军旗碎片。")
    base_bg=BG_VARIANTS.get(origin,origin)
    charm=op.get("sailor_charm")
    if charm is not None:
        require(base_bg=="水手" and not op.get("starting_wealth") and charm in ("兔脚","穿孔小石头","按饰品表掷骰"),"水手装备包的护身符可选兔脚、穿孔小石头或按饰品表掷骰。")
    token=op.get("admirer_token")
    if token is not None:
        require(base_bg=="艺人" and not op.get("starting_wealth") and token in ("情书","一缕头发","饰品"),"艺人装备包的倾慕者信物可选情书、一缕头发或饰品。")
    if custom:bg=string(bg or "自定义背景","自定义背景名称")
    require(job in CLASS,f"职业 {job} 不在 PHB，可选："+"/".join(CLASS))
    require(race in RACE or race in dmg_options.RACES and race in op.get("_dmg_selected",{}),
            f"种族 {race} 需指定合法亚种，可选："+"/".join(RACE))
    require(base_bg in BACKGROUND,f"背景 {bg} 不在 PHB，可选："+"/".join(BACKGROUND))
    hit,priority,saves,count,allowed=CLASS[job]
    generation=ability_generation.scores_for(state,op,priority)
    scores=dict(generation["base"])
    bonuses=(RACE.get(race) if race in RACE else dmg_options.RACES[race]).split()
    require("race_abilities" not in op or race in {"半精灵","变体人类"},"该种族按手册使用固定属性加值。")
    if race in {"半精灵","变体人类"}:
        picks=names(op.get("race_abilities",[a for a in priority.split() if race=="变体人类" or a!="cha"][:2]),race+"属性加值")
        allowed_scores=set(ABILITIES) if race=="变体人类" else set(ABILITIES)-{"cha"}
        require(len(picks)==2 and set(picks)<=allowed_scores,race+"须选择两项不同的"+("非魅力属性" if race=="半精灵" else "属性"))
        bonuses+=picks
    for a in bonuses: scores[a]+=1
    generation["racial"]={a:scores[a]-generation["base"][a] for a in ABILITIES}
    skills=custom["skills"][:] if custom else BACKGROUND[base_bg].split()
    if race in {"高等精灵","木精灵","卓尔","雅灵"} and "察觉" not in skills: skills.append("察觉")
    allowed=list(SKILL) if allowed=="*" else allowed.split()
    reserved=op.get("race_skills",[]) if race=="半精灵" else [op["racial_skill"]] if race=="变体人类" and "racial_skill" in op else []
    require(isinstance(reserved,list),"种族技能须是名称列表")
    if race=="变体人类" and op.get("feat")=="熟习":
        require(isinstance(op.get("feat_choices",{}),dict),"专长选项须为对象")
        reserved=reserved+names(op.get("feat_choices",{}).get("proficiencies",[]),"熟习专长")
    selected=[SKILL_ALIAS.get(s,s) for s in names(op.get("skills",[s for s in allowed if s not in skills and s not in reserved][:count]),"职业技能")]
    require(len(selected)==count and len(set(selected))==count and set(selected)<=set(allowed) and not set(selected)&set(skills),"职业技能数量、职业限制或重复熟练不符："+str(allowed))
    skills+=selected
    if race=="半精灵":
        more=names(op.get("race_skills",[s for s in SKILL if s not in skills][:2]),"半精灵技能")
        require(len(more)==2 and set(more)<=set(SKILL)-set(skills),"半精灵须任选两项额外技能")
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
    require(type(op.get("roll_trinket",False)) is bool,"请明确是否掷建卡饰品。")
    if op.get("roll_trinket"):
        trinket=roll_trinket(state,out,"建卡饰品")
        inv[trinket]=inv.get(trinket,0)+1
    card={"id":uuid.uuid4().hex,"name":string(op.get("name"),"角色名",60),"race":race,"class":job,"background":bg,
          "abilities":scores,"ability_generation":generation,"skills":skills,"saves":saves.split(),"inventory":inv,"level":1,"xp":0,"conditions":[],
          "status":"alive","hit_die":hit,"hit_dice":1,"death_success":0,"death_fail":0,"concentration":"","resources":{},
          "armor":next((k for k in inv if k in ARMOR),""),"shield":bool(inv.get("盾牌") or inv.get("木盾")),
          "last_long_rest":-1440,"effects":[]}
    if op.get("alignment"):
        require(op["alignment"] in dmg_options.ALIGNMENTS,"阵营须是规则中的阵营。")
        card["alignment"]=op["alignment"]
    if job=="圣武士" and op.get("deity"):card["deity"]=string(op["deity"],"守护神",80)
    dmg_options.accept_on_card(card,op)
    if custom:card["custom_background"]=custom
    card["subclass"]=choose_subclass(card,op)
    if job=="游荡者":
        expertise=names([SKILL_ALIAS.get(s,s) for s in names(op.get("expertise",skills[:2]),"专精")],"专精")
        require(len(expertise)==2 and set(expertise)<=set(skills)|{"盗贼工具"},"专精须选两项已有技能或盗贼工具")
        card["expertise"]=expertise
    if job=="战士":
        style=op.get("style","防御")
        require(style in "箭术 防御 对决 巨武器战斗 守护 双武器战斗".split(),"战斗风格无效")
        card["style"]=style
    if job=="牧师":
        require(not inv.get("链甲") or card["subclass"] in {"生命领域","战争领域","风暴领域","自然领域"},"此领域没有重甲熟练")
        require(not inv.get("战锤") or "矮人" in race or card["subclass"] in {"战争领域","风暴领域","死亡领域"},"战锤缺少熟练")
    card["hp"]=card["max_hp"]=hit+mod(card,"con")+int(race=="丘陵矮人")+int(card["subclass"]=="龙族血脉")
    recalc_ac(card)
    card["slots"]=card["slot_max"]=slot_max(card)
    card["slots"]=card["slots"][:]
    feat_attr=build.FEAT_ABILITY.get(op.get("feat"),"").split() if race=="变体人类" else []
    feat_choice=op.get("feat_choices",{})
    require(isinstance(feat_choice,dict),"专长选项须为对象")
    if race=="变体人类" and op.get("feat")=="语言学家" and "languages" in feat_choice:
        import player_languages
        identity={"name":card["name"],"race":race,"class":job,"background":bg}
        approved=player_languages.approved_linguist_languages(state,role,identity)
        catalog=player_languages.table()
        for language in names(feat_choice["languages"],"专长语言"):
            if catalog.get(language,{}).get("ref")==player_languages.EXOTIC:
                require(language in approved,"这张角色卡尚未获准用语言学家选择"+language+"。")
    defer_magic=bool(feat_attr and job in PREPARED and CASTER.get(job)==feat_choice.get("ability",feat_attr[0]))
    set_magic(card,{} if defer_magic else op)
    gear_source="职业起始财富与自购物品，玩家手册第143页" if op.get("starting_wealth") else f"{job}与{origin}起始装备，玩家手册第3至5章"
    card["inventory_history"]=[{"item":name,"quantity":num,"source":gear_source} for name,num in inv.items()]
    card["racial_spells"]={}
    require("racial_spell" not in op or race=="高等精灵","只有高等精灵可以在建卡时自选一个法师种族戏法。")
    if race=="高等精灵":
        pick=op.get("racial_spell","法师之手")
        require(isinstance(pick,str),"高等精灵须选一个法师戏法")
        pick=SPELL_ALIAS.get(pick,pick)
        require(tables()[0]["法师"].get(pick)==0,"高等精灵须选一个法师戏法")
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
    if race in {"半精灵","变体人类"}:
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
    out.append(f"{card['name']} 成为{'主角' if role=='hero' else '同伴'}，1级{job}，HP {card['hp']}，AC {card['ac']}。")


def schema():
    import book_actions
    from rules_contests import SCHEMA as contest_schema
    from rules_group_checks import SCHEMA as group_schema
    core_features=mage_armor.SCHEMA+barbarian_attacks.SCHEMA+" 动作如潮仅限自己回合每回合一次。圣疗通过 feature,name:圣疗,target,amount:恢复HP数（可为0）,cures:[疾病或毒素名]；同名不同来源可在 cures 中用 {name,source或origin} 指定，每种额外消耗五点。"
    core_features+=" 升级保留各职业当日的自选准备清单。法师升级新学的两项法术填 level.spells，只记入书中。须调整已有准备清单时，在实际长休结束后用 prepare 指定完整名单并核算时间；首次获得准备施法的职业可主动拟定第一份清单。"
    core_features+=" 群体疗伤术用 point 指定60尺内的源点，targets 指定其30尺半径内至多六个生物。"
    core_features+=" 任意门以point指定目的地，以targets及willing_targets指定自愿同行者；放逐术用targets，高等复原术用cure选择效果、item指定钻石粉。心如止水用feature及condition选择自身的魅惑或恐慌。"
    core_features+=" 完全复生术为已解离者重造身体时，revive传spoken_name（呼唤的死者姓名）、point（指定点）与space（其10尺内空位）。"
    core_features+=" fall(target,feet)结算坠落；feature(name:驱散不死生物)；场景明确进入直射阳光或离开时，用 scene_lighting(direct_sunlight:true/false) 更新当前地点；单个目标在阳光下传direct_sunlight:true，视觉察觉用sense:sight；contest的contest_kind填grapple或shove。"
    core_features+=' 维持生命使用 feature,name:维持生命,allocations（目标id到治疗点数），只扣一次引导神力；分配不明确时询问玩家。'
    core_features+=" 生命领域牧师治疗他人时自动结算神佑医者；玩家要放弃此次自身治疗时传 blessed_healer:false。"
    core_features+=" "+contest_schema+" "+group_schema+" "+mage_hand.SCHEMA
    core_features+=" 场景已有德鲁伊语隐藏留言且角色能观察载体时，发现留言用check,druidic_mark:true；已懂该语言自动发现，否则由引擎作DC15感知（察觉）检定。玩家单纯猜测暗记存在不能用此字段确立留言。"
    core_features+=" 龙翼用feature,name:龙翼,mode:extend或dismiss，自动消耗本回合附赠动作。"
    core_features+=" 玩家明确要求巨武器战斗重掷全部低点时，attack.great_weapon_reroll:true；要先看骰再逐枚决定则传字符串ask。若为两用武器同时指定two_handed:true。只重掷武器伤害骰的1和2，每枚最多一次。"
    core_features+=" 荆棘之鞭按玩家选择用pull_feet指定拉近0至10尺，命中大型或更小的目标时生效。"
    core_features+=" 雷鸣波可用cube_min:[x,y,z]指定与坐标轴对齐的15尺立方体最小坐标，源点在面上；也可用目标指示方向，引擎纳入范围内已定位的所有生物。"
    core_features+=" 不谐低语失败后的反应撤离由引擎结算；撤离路径上已有火堆、陷坑等明显危险时，用safe_feet填到危险前可安全移动的距离。"
    core_features+=" 枯萎术对现场已登记的活植物用plant指定唯一名称，魔法植物按现场已有生命值与体质豁免结算，对植物怪物用target指定生物。"
    core_features+=" 灼热射线可用affinity_ray指定哪一束使用元素亲和，从1计数；该束未命中就不加。"
    core_features+=" 强效塑能默认对法师的塑能法术一次伤害掷骰加正智力调整值，可用empowered_evocation:false放弃；灼热射线可用evocation_ray指定束序。"
    core_features+=" 对引擎结算的塑能系豁免伤害法术，玩家选择法术塑形时传sculpt_targets列出保护对象，仍将他们计入实际受影响目标。"
    core_features+=" 火球术爆心位置已知时传point（战线尺数或三维坐标），引擎按150尺射程和20尺球形半径结算。"
    core_features+=" 元素亲和按PHB103在匹配龙种的cast中结算，一次伤害掷骰默认加入正魅力调整值，affinity_bonus:false可放弃；玩家选择花1术法点取得一小时抗性时传affinity_resistance:true。"
    core_features+=" 自定义背景按PHB125，background写玩家自定背景名；custom_background.base为装备范例，skill_base是给出两项技能的同一范例，feature_from是现有特性所属背景，tools与languages合计两项。replacements可将有其他实际来源的重复技能或工具换为同类未得的一项（原项:新项）。如想自创机械特性，先与玩家商议。玩家的人物特点（至多两项）、理想、牵绊、缺点写入roleplay。"
    core_features+="其他按书裁定的能力用feature指定本人的来源source、对象及所需action；同名资源一次自动扣除。在其后按原文安排check、ruling、effect或book_binding（实际定时填minutes，受影响人用角色位）。后果若取决于豁免则带when；即时纯叙事说明可观察的结果。"
    core_features+=rules_ranger.SCHEMA+gnomes.SCHEMA+stabilization.SCHEMA+message_spell.SCHEMA
    core_features+=mending.SCHEMA+long_cast.SCHEMA+alarm.SCHEMA+rage.SCHEMA
    core_features+=precision.SCHEMA+spell_d4.SCHEMA+maneuvers.SCHEMA+parry.SCHEMA+social_magic.SCHEMA+weapon_bond.SCHEMA+hiding.SCHEMA
    core_features+=beasts.SCHEMA+bardic.SCHEMA+images.SCHEMA+vigor.SCHEMA+aid.SCHEMA+restoration.SCHEMA+sleep_magic.SCHEMA+goodberry.SCHEMA+dragonborn.SCHEMA
    return hexes.SCHEMA+web.SCHEMA+divination.SCHEMA+rules_supplies.SCHEMA+exploration_magic.SCHEMA+mixed_materials.SCHEMA+conditions.SCHEMA+"""roll_abilities(actor)为下一角色一次掷出六项属性，create.score_method:rolled分配；create.starting_wealth:true采用职业起始财富，shopping:[{item,lots}]，与职业装备二选一。自定义背景custom_background:{base,skill_base,feature_from,languages,tools}，语言与工具共2项。建卡可用变体人类、feat/feat_choices、languages（额外语言数组）、tools（类别到选项列表）、ancestry。level.class 选择提升哪种职业，兼职需满足PHB163属性前置；发生属性提升时可传 feat 代替 asi，feat_choices 内选 ability/languages/spell_class 等。equip.main/off 明确持握武器或盾，空串为空手。scribe: actor,spell,item(实际持有的具名法术卷轴或法术书),ritual可选；自动按PHB消耗抄录时间与金钱。cast.spell_class 指定施法职业，pact:true 选择契约位，innate:true 使用种族或专长来源。feature: actor,name,角色必须拥有；奥术回想传 ranks 数组、圣疗传 amount/target、吐息传 target 或 direction、灵活施法/术法点传 mode:create/convert,rank。其他能力传实际PHB页码page。level/create的 choices 字典可选如 {"超魔法":["瞬发法术","强效法术"],"魔能祈唤":["魔能视界","幽影护甲"]}，按解锁等级选择。
ops 是按先后顺序排列的对象，使用 op 字段。角色位 hero/companion，敌人使用 spawn 指定的唯一 id。没有相关事由时传 []。
cast 剑刃护壁按玩家选定的位置传 point（底部起点或环心）、shape（直墙或环形墙）；直墙传另一端 end，环形墙传 diameter，height、thickness 以尺计。缺少位置或方向时先询问。战斗移动、回合开始、困难地形和掩护由引擎处理，不重复掷骰或添加伤害。
虚假生命只以施法者为目标。由虚假生命或领袖之证取得临时生命时，可在 cast 或鼓舞操作中传 temp_hp_choice:"keep"保留已有值或"replace"采用新值，省略默认采用较高值，相同时优先较久的来源。
create: actor,name,race,class,background 必填。任选 abilities（六项种族加值前购点，str dex con int wis cha），skills（仅职业技能），spells（全部职业戏法及已知/准备的有环法术），prepared（法师当日准备），subclass（1级牧师/术士/邪术师），equipment（各装备组选定的组合）；省略选项按规则快速建卡，玩家要求的选项应保留。替换角色仅限已死亡。
持续法术如祝福术、灾祸术、加速术、隐形术等必须传target或targets。end_concentration: actor 自愿结束专注。护盾术为反应，玩家明确授权后cast护盾术登记下一次触发，命中或魔法飞弹触发时才扣法术位；cancel_shield 取消预设。加速额外武器攻击可用 action:haste；use 的 action:haste 只支持疾行、撤离、躲藏和使用物件。神导术用于检定时传use_effect:true。
check: actor,ability,dc,reason，可选skill、save:true、advantage:-1/0/1、hidden:true。结果由后端决定；不要接着无条件执行依赖成功的操作。其他操作可带 when:'success'/'failure'，仅按本批最近 check 结果执行。
spawn: id（首次遇到该敌人的稳定id，不可重复生成）、monster（手册准确名称）、name（可选别名）。start_combat: actors 数组含实际参战的所有敌我单位，可选 positions（id:沿战线距离尺数，默认敌我相邻）。turn: 结束当前单位回合至下一单位；轮到NPC时需要独立规划其攻击、移动或撤退。end_combat: 战斗结束。move: actor,feet（有正负的位移）。attack: actor,target,weapon（角色必须持有；敌方默认数据块首项），可选 advantage、nonlethal、two_handed、power_attack（神射手或巨武器大师）、smite_rank（圣武士命中后消耗指定环位使用至圣斩），符合条件的偷袭自动结算。escape: actor 逃离/投降，无经验。
动物信使确认目的地曾造访且确定口信后，cast 可传 message 与 recipient，分别逐字摘录玩家本轮交代的口信及收信人描述，最多二十五个词。登记只表示托付，送达要有现场依据。
cast: actor,spell，可选 rank（实际法术位，不填用最低可用位）；常见攻击治疗法术附 target 自动产生效果，魔法飞弹可传 targets 按每发指定，其他效果须结合规则处理。concentration:true 表示专注，ritual:true 表示按仪式。prepare: actor,spells（完整法术与戏法列表，法师保留法术书），prepared（法师当日准备）。rest: kind:'short'或'long', 可传 hit_dice:{hero:1,companion:1}。level: actor，hp_method 默认 fixed 取职业固定生命值，玩家选择掷升级生命骰时传 rolled，由引擎掷新职业的生命骰。达到阈值后升级，需选择时提供 subclass、asi（两个属性名可重复）以及 spells/prepared。
death_save: actor；stabilize: actor,target（急救者、濒死者）。advance: minutes（探索和经营耗时，休息由rest自动计时）。item: actor,item,quantity（有正负，增加时须来自真实战利品/交易/已发生事件），reason。equip: actor,armor（已持有的护甲名或空串卸甲）,main/off（各手持物名或空串）,shield（布尔）。穿卸护甲按PHB 146由引擎计时；只有玩家明确安排同地队员协助卸甲才传helped_by:hero/companion；不另外advance。战斗中身体护甲逐轮用动作；中断用cancel_dressing:true。effect: actor,name,minutes,reason,source（当批规则来源id）；use: actor,name,action（action/bonus/reaction）,reason。resource: actor,name,amount（正整数；消耗角色卡已有职业资源）。recover: actor,from_id（已死亡的角色卡id）,item,quantity,reason（如何找到并实际接触遗物）；领取数量从死者库存扣除。trade: actor,side:buy/sell,item,lots（购买/售出几组）,merchant（场景中的交易对象）；普通买卖使用trade。revive: actor（施法者）,target,spell,item（消耗的实际材料，名称标明钻石价值）；死者复活依规。
特殊条文或环境才用 ruling: actor(发起者),target,source(本批规则来源id),reason,kind:damage/heal/condition/clear，dice(如2d6+1)/name(状态名)；优先已支持的 attack/cast。禁止用 ruling 或 item 捏造条件、赋予XP或改变等级。所有数值结算服务器完成，依角色卡验算后叙述。
可用种族："""+"/".join(RACE)+"。职业："+"/".join(CLASS)+"。背景："+"/".join(BACKGROUND)+"。"+core_features+inspiration.SCHEMA+rules_travel.SCHEMA+book_actions.SCHEMA+dmg_options.SCHEMA+oath_atonement.SCHEMA+feat_rules.SCHEMA+feat_support.SCHEMA+forms.SCHEMA+wild_shape.SCHEMA+social.SCHEMA+ram_ring.SCHEMA


def dragon_interaction_bonus(card,state,target,ability,bonus):
    if ability!="cha" or "龙族血脉" not in (card.get("subclass"), *card.get("subclasses",{}).values()):
        return bonus
    creature=state["enemies"].get(target) or state["party"].get(target) or {}
    species=creature.get("species")
    if species and bonus==proficiency(card) and rules_ranger.subject(species)[0]=="龙类":
        return 2*bonus
    return bonus


def resolve_check(updated,op,out,ranger_context=None,*,opposed=False):
    import knowledge_domain
    card=actor(updated,op.get("actor","hero"))
    if op.get("druidic_mark") is True:
        require(not opposed and not op.get("save") and not op.get("tool"),"发现德鲁伊语暗记使用察觉检定。")
        if "德鲁伊语" in card.get("languages",[]):
            if not op.get("hidden"):out.append(f"{card['name']}懂得德鲁伊语，自动注意到暗记。")
            return True
        op={**op,"ability":"wis","skill":"察觉","dc":15,"reason":"发现德鲁伊语暗记"}
    ability=op.get("ability","wis"); skill=SKILL_ALIAS.get(op.get("skill"),op.get("skill"))
    require(ability in ABILITIES and (not skill or skill in SKILL),"属性或技能无效")
    tool=knowledge_domain.check_tool(updated,card,op,ranger_context)
    training,training_source=knowledge_domain.check_training(card,ability,skill,tool,op.get("save"))
    if not op.get("save"):
        training=dragon_interaction_bonus(card,updated,op.get("target"),ability,training)
    bonus=mod(card,ability)+training
    if (op.get("actor","hero") in updated["enemies"] and card.get("species") and not forms.active(card)
            and not beasts.owner_of(updated,op.get("actor")) and not familiars.own(updated,op.get("actor"))):
        block=forms.block(card["species"])
        if block:
            skills,saves=forms.printed_bonuses(block[-1])
            if op.get("save"):bonus=saves.get(ability,bonus)
            elif skill in skills:bonus=skills[skill]+mod(card,ability)-mod(card,SKILL[skill])
    if (beasts.owner_of(updated,op.get("actor")) or familiars.own(updated,op.get("actor"))) and not op.get("save") and skill in card["skill_bonus"]:
        bonus=card["skill_bonus"][skill]+mod(card,ability)-mod(card,SKILL[skill])
    if profile:=forms.active(card):
        if op.get("save") and not forms.wild(card):bonus=profile["save_bonus"].get(ability,bonus)
        elif not op.get("save") and skill in profile["skill_bonus"]:bonus=profile["skill_bonus"][skill]+mod(card,ability)-mod(card,SKILL[skill])
    enemy,related=rules_ranger.check(card,updated,op,ranger_context,skill,ability)
    borrowed=knowledge_domain.current(card)
    trained_terrain=related and skill and (skill in card.get("skills",[]) or (borrowed or {}).get("subject")==skill)
    if trained_terrain:
        bonus=max(bonus,mod(card,ability)+2*proficiency(card))
    if op.get("save"):bonus+=aura_bonus(updated,op.get("actor","hero"))
    base=op.get("advantage",0)
    import rules_stonecunning
    stone=rules_stonecunning.applies(card,op)
    if stone:bonus=max(bonus,mod(card,ability)+2*proficiency(card))
    lore=gnomes.lore(card,ability,skill,op,ranger_context)
    if lore:bonus=max(bonus,mod(card,ability)+2*proficiency(card))
    if base==1 and not enemy and (op.get("ranger_enemy") or
            "宿敌" in (op.get("reason") or "")+" "+(ranger_context or {}).get("request","")):base=0
    start=len(updated["rolls"])
    reason=string(op.get("reason") or skill or tool or "属性检定","检定")
    if training_source=="专精（双倍熟练加值）" and bonus==mod(card,ability)+2*proficiency(card):
        reason+=f"（专精：双倍熟练加值 +{2*proficiency(card)}）"
    if stone:reason+="（石中精妙）"
    if lore:reason+="（工匠学识）"
    uses_knowledge=bool(borrowed and borrowed["subject"] in (skill,tool) and not op.get("save"))
    if uses_knowledge:
        reason+="（岁月知识·"+borrowed["subject"]+"）"
    dc=None if opposed else integer(op.get("dc"),1,40,"DC")
    last,_=d20(updated,out,card["name"]+" "+reason,bonus,dc,1 if enemy else base,op.get("hidden",False),actor_key=op.get("actor","hero"),target_key=op.get("target"),save_ability=ability if op.get("save") else None,one_shot=op.get("use_effect",False),ability=ability,disadvantage=enemy and base<0,context=op,proficient_check=bonus-mod(card,ability)>=proficiency(card))
    if updated["rolls"][start:]:
        updated["rolls"][-1].update(check_actor=op.get("actor","hero"),check_reason=op.get("reason") or skill or "属性检定")
        if op.get("druidic_mark") is True:updated["rolls"][-1]["druidic_mark"]=True
        if stone:
            row=updated["rolls"][-1];row["stonecunning"]=True
            import stonework_scene
            stonework_scene.neutral_roll(row,out,card["name"],op.get("reason"))
        if uses_knowledge:
            updated["rolls"][-1]["knowledge_proficiency"]=borrowed["kind"]
            if tool in knowledge_domain.VEHICLE_REFS:updated["rolls"][-1]["vehicle_source"]=knowledge_domain.VEHICLE_REFS[tool]
        if enemy:updated["rolls"][-1]["ranger_enemy_source"]=rules_ranger.ENEMY
        if trained_terrain:updated["rolls"][-1]["ranger_terrain_source"]=rules_ranger.EXPLORER
    return updated["rolls"][-1] if opposed else last


def open_threat(state,spec):
    key=string(spec.get("key"),"隐蔽事件",120)
    store=state.setdefault("concealed_threats",{})
    if key in store:return key,store[key]
    row={field:string(spec.get(field),field,500) for field in
         ("place","object","sign","inference","truth","surface","consequence")}
    row.update(owner=spec.get("owner","现场"),motive=spec.get("motive","隐蔽"))
    if type(spec.get("dc")) is int:
        row["dc"]=integer(spec["dc"],1,40,"现场难度")
    else:
        skill=spec.get("skill","隐匿")
        require(skill in ("隐匿","巧手"),"隐蔽行动需使用隐匿或巧手")
        unit=spec.get("unit")
        if unit in effects.all_units(state):
            resolve_check(state,{"actor":unit,"ability":"dex","skill":skill,"reason":"隐蔽行动","hidden":True},[],opposed=True)
            row["dc"]=state["rolls"][-1]["total"]
        else:
            face=dice(20)
            row["dc"]=face+integer(spec.get("modifier",0),-5,20,"敏捷技能调整值")
            record(state,[],"隐蔽行动",[face],True,total=row["dc"])
    row["advantage"]=integer(spec.get("advantage",0),-1,1,"感知环境")
    store[key]=row
    return key,row


def notice_concealed(state,threat,method,out):
    """Keep all unsuccessful dice on the DM side, including across reloads."""
    hero=actor(state,"hero")
    viewer=hero["id"]
    skill={"passive":"察觉","perceive":"察觉","insight":"洞悉","investigate":"调查"}.get(method)
    if method=="physical":
        threat["exposed"]=True
        return threat["truth"]
    require(skill is not None,"未知观察方式")
    ability="int" if skill=="调查" else "wis"
    seen=threat.setdefault("noticed",{}).setdefault(viewer,[])
    if method in seen:return threat["inference"] if skill=="调查" else threat["sign"]
    attempted=threat.setdefault("attempts",{}).setdefault(viewer,{})
    # The opportunity changes when the obstacle, the observer's condition or the scene changes.
    advantage=threat.get("advantage",0)
    circumstance=[threat.get("revision",0),advantage,hero["abilities"][ability],sorted(conditions.all_names(hero)),
                  hero.get("level"),skill in hero.get("skills",[]),sorted(hero.get("feats",[]))]
    if attempted.get(method)==circumstance:return None
    attempted[method]=circumstance
    check={"actor":"hero","skill":skill,"ability":ability,"passive":True,"dc":10,"hidden":True,
           "advantage":advantage,"reason":"观察现场"}
    resolve_check(state,check,[])
    floor=state["rolls"][-1]["total"]
    faces=[]
    total=floor
    if method!="passive":
        resolve_check(state,{**check,"passive":False},[],opposed=True)
        rolled=state["rolls"][-1]
        total=max(floor,rolled["total"]);faces=rolled["faces"]
    dc=threat["dc"]
    if total<dc:return None
    seen.append(method)
    label="被动察觉" if method=="passive" else skill
    record(state,out,f"{label} {total} ≥ {dc}，发现异常。",faces,total=total,dc=dc,success=True)
    return threat["inference"] if skill=="调查" else threat["sign"]


class WagerUnavailable(ValueError):
    """A proposed match cannot start with the money actually available."""


def settle_wager(state,op,out):
    """An even-stakes match. Both sides must cover a loss before either die is rolled."""
    import library_trade as money
    stake=op.get("stake_cp")
    require(type(stake) is int and stake>0,"请确认双方同意的正整数铜币赌注（1金币=100铜币）。")
    who=op.get("actor","hero")
    card=actor(state,who)
    require(who in state["party"] and card["status"]=="alive" and not card.get("travel_separated") and not state["combat"].get("active"),"参赛者须在场并能行动")
    name=string(op.get("opponent"),"对手名称",60)
    require(name not in {c["name"] for c in state["party"].values()},"队内不使用外部奖金。")
    if money.balance(card["inventory"])<stake:raise WagerUnavailable("你没有足够本金，双方都没有下注。")
    book=state.setdefault("wagers",{"unallocated_cp":2000,"purses":{},"rounds":[]})
    purses=book["purses"]
    if name not in purses:
        funds=min(1000,book["unallocated_cp"])
        purses[name]=funds
        book["unallocated_cp"]-=funds
    if purses[name]<stake:raise WagerUnavailable("对方无法匹配这笔赌注，双方都没有下注。")
    ability=op.get("ability")
    require(ability is None or ability in ABILITIES,"按运气比骰不填属性；能力比赛须用合法属性。")
    opposition=next((unit for unit in state.get("enemies",{}).values() if unit["name"]==name),None)
    faces=[dice(20),dice(20)]
    totals=[faces[0]+(mod(card,ability) if ability else 0),faces[1]+(mod(opposition,ability) if ability and opposition else 0)]
    delta=stake*((totals[0]>totals[1])-(totals[0]<totals[1]))
    if delta>0:money._credit(card["inventory"],delta)
    if delta<0:money._pay(card["inventory"],-delta)
    purses[name]-=delta
    book["rounds"].append({"opponent":name,"actor":card["id"],"stake_cp":stake,"delta_cp":delta,"balance_cp":money.balance(card["inventory"])})
    line=f"{card['name']}与{name}比试：{totals[0]} 对 {totals[1]}，"+(f"赢得{delta}铜币" if delta>0 else f"付出{-delta}铜币" if delta<0 else "平局，各自收回本金")+"。"
    record(state,out,line,faces)
    return "success" if delta>0 else "failure" if delta<0 else "tie"


def apply(state, ops, sources=(), *, user_request=None, oath_witnesses=None, travel_context=None):
    return parry.run(_apply,state,ops,sources,{"user_request":user_request,"oath_witnesses":oath_witnesses,"travel_context":travel_context})


def _apply(state, ops, sources=(), *, user_request=None, oath_witnesses=None, travel_context=None):
    require(isinstance(ops,list) and len(ops)<=64,"操作列表格式错误")
    require(all(isinstance(o,dict) for o in ops),"操作需为对象")
    if any(o.get("op")=="wager" for o in ops):
        require(sum(o.get("op")=="wager" for o in ops)==1 and all("when" not in o for o in ops if o.get("op")=="wager") and not any(o.get("op") in {"check","contest","item","trade"} for o in ops),"每回合对赌仅结算一次，双方骰子和钱款由 wager 一起处理。")
    if any(o.get("op")=="check" for o in ops):
        import stonework_scene
        ops=stonework_scene.ground_request(state,ops,user_request or "")
        stonework_scene.guard_plan(state,ops,user_request or "")
    if state.get("spell_die_pending"):require(len(ops)==1 and ops[0].get("op")=="spell_die_decision","先决定是否使用已掷检定的法术 d4")
    ops=spell_d4.guard(state,ops,user_request)
    images.guard(ops)
    rage.guard(ops)
    barbarian_attacks.guard(ops,user_request)
    mending.guard(ops)
    mage_hand.guard(ops)
    precision.guard(state,ops,user_request)
    maneuvers.guard(state,ops,user_request)
    long_cast.guard(state,ops,user_request)
    from knowledge_domain import guard as guard_knowledge
    guard_knowledge(ops)
    hexes.guard(ops)
    earlier_hex=hexes.ready(state)
    require(not any(o.get("op") in {"effect","ruling","book_binding","check","book_progress"} and
                    (o.get("source")==web.REF or web.NAME in str(o.get("reason","")) and any(x.get("spell")==web.NAME or x.get("op")=="web" for x in ops))
                    for o in ops),"蛛网的效果、豁免和挣脱由实际施法或蛛网行动结算。")
    sleep_magic.guard(ops)
    require(not any(op.get("op") in {"effect","ruling","book_binding","book_progress","revive"} and
                    (op.get("source") in {stabilization.SPELL,stabilization.STABLE} or stabilization.NAME in
                     (str(op.get("name",""))+str(op.get("reason","")))) for op in ops),
            "维生术及急救的伤势变化由实际施法或急救结算。")
    alarm.guard(ops)
    require(not any(o.get("op") in {"book_binding","effect","book_progress","ruling","item","resource"} and
                    (o.get("source")==exploration_magic.dancing.REF or o.get("name")==exploration_magic.dancing.NAME)
                    and not (o.get("op")=="book_binding" and o.get("mode")=="end") for o in ops),
            "舞光术的微光与移动由实际施法结算。")
    dragonborn.guard(ops)
    gnomes.guard(ops)
    goodberry.guard(ops)
    require(not any(op.get("op") in {"effect","ruling","book_binding","book_progress","item","resource"} and
                    (op.get("source")==shillelagh.REF or op.get("name")==shillelagh.NAME) for op in ops),
            "橡棍术只由真实施法和在手武器结算。")
    aid.guard(ops)
    tactical_cantrips.guard(ops)
    thoughts.guard(ops,user_request)
    message_spell.guard(ops,user_request)
    recuperation.guard(ops,user_request)
    require(not any(op.get("source") in restoration.ALL_REF.values() and op.get("op") in {"ruling","effect","book_binding","book_progress"}
                    and not (op.get("op")=="book_binding" and op.get("mode")=="end") for op in ops),"复原与防护法术须通过实际施法和目标状态结算。")
    require(not any(op.get("source") in vigor.REF.values() and op.get("op") in {"ruling","effect","book_binding","book_progress","item"}
                    and not (op.get("op")=="book_binding" and op.get("mode")=="end") for op in ops),"临时生命防护法术须通过施法、实际攻击和回合时钟结算。")
    if state.get("bardic_pending") or any(o.get("op")=="bardic" or o.get("source")==bardic.SOURCE or o.get("name")==bardic.NAME for o in ops):
        ops=copy.deepcopy(ops)
        bardic.batch(state,ops)
    ram_ring.validate_batch(ops)
    updated=copy.deepcopy(state)
    for unit in updated.get("enemies",{}).values():
        if unit.get("species") and ("stat_traits" not in unit or not unit.get("statblock_actions_v2")):
            from library import monster
            printed=monster(unit["species"]) or {}
            unit["statblock_actions_v2"]=True
            for field in ("save_actions","legendary_max","legendary_resistance","legendary_actions","charge_options","stat_traits","charged_actions","innate_uses","casting_dc","casting_ability","monster_slots","monster_spells","size","creature_type","condition_immunities","damage_immunities","resistances","vulnerabilities"):
                if field in printed:unit.setdefault(field,printed[field])
            unit.setdefault("stat_traits",{})
            if unit.get("monster_spells"):
                for field,default in (("feats",[]),("inventory",{}),("hands",{"main":"","off":""}),("class_levels",{}),("choices",{})):unit.setdefault(field,default)
    if user_request and any(op.get("op")=="trade" for op in ops):
        from library_trade import check_purchase_handoff
        check_purchase_handoff(user_request,ops,updated)
    ops=social_magic.grounded(updated,ops,travel_context)
    social_magic.guard(updated,ops,user_request)
    weapon_bond.guard(updated,ops,travel_context or {},user_request)
    hiding.guard(ops,user_request,updated)
    if updated.get("hiding"):hiding.refresh(updated,(travel_context or {}).get("hide_witnesses"))
    if any(o.get("op")=="thought" or o.get("op")=="cast" and o.get("spell")==thoughts.NAME for o in ops):
        updated["_thought_people"]=(travel_context or {}).get("thought_people",{})
        updated["_thought_locals"]=thoughts.locals_here(updated,updated["_thought_people"])
    for key,val in initial().items(): updated.setdefault(key,val)
    for c in updated["party"].values(): build.init_card(c)
    exploration_magic.migrate(updated)
    goodberry.service(updated)
    out=[]
    quiet_cantrips=tactical_cantrips.quiet_actions(updated,ops)
    import downtime_parallel
    study_request=(travel_context or {}).get("request",user_request)
    concurrent_study=downtime_parallel.training_session(updated,ops,study_request)
    shared_budget=(rules_downtime._budget(study_request) if sum(op.get("op")=="downtime" for op in ops)>1
                   and not re.search(r"每人|每个学员|各自(?:至多|最多|只)",study_request or "") else None)
    spent_on_work=0
    last=None
    interrupted_by_road=False
    preparation_start=None
    sheet_cast=re.match(r"^让(主角|同伴)「([^」]+)」(?:使用([^「」，]+)来源)?(?P<ritual>以仪式)?施放「(?P<spell>[^」]+)」(?:[，,]使用材料「(?P<material>[^」]+)」)?",(user_request or "").strip())
    for op_index,op in enumerate(ops):
        if len(ops)==1:op=shillelagh.declared_attack(updated,op,user_request)
        updated["combat"].pop("feint_roll",None)
        require(isinstance(op,dict),"操作需为对象")
        require(not interrupted_by_road,"行程在弯道遇到了新情况，先停在本段旅行结算处，后续选择留给玩家。")
        cond=op.get("when")
        if cond is not None:
            require(cond in {"success","failure","tie"} and last is not None,"条件操作缺少前置检定")
            require(cond!="tie" or isinstance(last,str),"平局条件需要前置对抗检定。")
            result=last if isinstance(last,str) else "success" if last else "failure"
            if cond!=result:continue
        kind=op.get("op")
        if kind not in {"turn","advance","end_combat","end_concentration"}:
            units=effects.all_units(updated)
            subjects=[op.get("actor","hero"),op.get("target")]
            if isinstance(op.get("targets"),list):subjects.extend(op["targets"])
            require(not any(isinstance(k,str) and units.get(k,{}).get("banished") for k in subjects),"放逐期间不能与原场景交互")
        if kind=="contest" and not op.get("contest_kind") and op_index+1<len(ops):
            follow=ops[op_index+1]
            if follow.get("when")=="success" and follow.get("target")==(op["opponent"].get("actor") if isinstance(op.get("opponent"),dict) else None) and follow.get("op")=="ruling":
                if follow.get("kind")=="condition" and follow.get("name") in ("擒抱","倒地"):
                    op={**op,"contest_kind":"grapple" if follow["name"]=="擒抱" else "shove"}
                elif follow.get("kind")=="displacement":op={**op,"contest_kind":"shove"}
        who=op.get("actor","hero")
        if who in effects.all_units(updated) and "驱散" in effects.effect_names(actor(updated,who)) and kind in {"attack","cast","contest","feature","use"}:
            require(kind=="use" and op.get("name") in {"疾走","疾行","回避","闪避","尝试挣脱擒抱"},"被驱散时只能逃离、尝试脱身或在无路可逃时回避")
        if kind=="cast" and op.get("spell")=="动物信使" and ("message" in op or "recipient" in op):
            for field,label in (("message","口信"),("recipient","收信人描述")):
                value=string(op.get(field),label,500)
                require(value in (user_request or ""),"请按玩家原话登记"+label+"。")
            import message_words
            words=message_words.count(op["message"])
            require(1<=words<=25,f"这段口信计为 {words} 词，动物信使需要 1 至 25 个词。")
        if kind=="cast" and op.get("spell")==divination.IDENTIFY and user_request:
            materials=divination.chosen_identify_materials(user_request)
            if materials:op={**op,"item":materials[0],"materials":materials}
        if kind=="cast" and sheet_cast:
            choice=sheet_cast
            sheet_cast=None
            require(SPELL_ALIAS.get(choice["spell"],choice["spell"])==SPELL_ALIAS.get(op.get("spell"),op.get("spell")),"施放的法术与角色页的选择不一致。")
            role="hero" if choice[1]=="主角" else "companion"
            caster=actor(updated,role)
            require(op.get("actor","hero")==role and caster["name"]==choice[2],"施法者与角色页的选择不一致。")
            tail=user_request.strip()[choice.end():]
            if choice["spell"]==restoration.ENERGY and (energy:=re.match(r"[，,]抵抗(强酸|冷冻|火焰|闪电|雷鸣)(?=[，,。]|$)",tail)):
                op={**op,"element":energy[1]}
                tail=tail[energy.end():]
            target_choice=re.fullmatch(r"[，,](?:防护(?:异怪|天界生物|元素生物|精类生物|邪魔|不死生物)[，,])?(?:目标是|对|给)(自己|主角|同伴)(?:「([^」]+)」)?[。！!\s]*",tail)
            if target_choice:
                selected={"自己":role,"主角":"hero","同伴":"companion"}[target_choice[1]]
                recipient=actor(updated,selected)
                require(not target_choice[2] or recipient["name"]==target_choice[2],"施法目标与当前角色姓名不一致。")
                require(op.get("target",selected)==selected and all(t==selected for t in (op.get("targets") or [])),
                        "施法目标与角色页的选择不一致。")
                op={**op,"target":selected}
            source=choice[3]
            if choice["ritual"]:op={**op,"ritual":True}
            if choice["spell"]=="防护善恶" and (ward:=re.match(r"[，,]防护(异怪|天界生物|元素生物|精类生物|邪魔|不死生物)[，,。]",user_request.strip()[choice.end():])):
                op={**op,"ward_type":ward[1]}
            if choice["material"]:
                require(caster["inventory"].get(choice["material"],0)>0,"角色已没有草稿中指定的施法材料。")
                op={**op,"item":choice["material"]}
            if source in caster.get("spellbooks",{}):
                op={**op,"spell_class":source,"innate":False}
            elif source:
                gift=caster.get("gift_spells",{}).get(SPELL_ALIAS.get(choice["spell"],choice["spell"]),{})
                if source=="仪式施法者" and choice["ritual"]:
                    gift=build.ritual_entry(caster,choice["spell"]) or {}
                require(gift.get("source")==source,"该角色没有所选的法术来源。")
                op={**op,"spell_class":None,"innate":True,"gift_source":source}
        if kind=="cast" and op.get("spell")=="荆棘之鞭" and user_request:
            from rules_spells import bind_thorn_pull
            op=bind_thorn_pull(op,user_request)
        if kind=="cast" and op.get("spell")=="灼热射线" and user_request:
            from rules_spells import bind_ray_choices
            op=bind_ray_choices(op,user_request)
        if kind=="cast" and op.get("spell")=="火球术" and user_request:
            from rules_spells import bind_fireball_sculpt
            op=bind_fireball_sculpt(updated,op,user_request)
        if kind=="cast" and user_request and SPELL_ALIAS.get(op.get("spell"),op.get("spell")) in {"疗伤术","治愈真言","群体疗伤术","群体治愈真言","治疗祷言"}:
            from rules_spells import bind_self_healing
            op=bind_self_healing(op,user_request)
        barbarian_instinct.guard_first(updated,op)
        if kind=="cast" and op.get("spell")==message_spell.NAME:
            op=message_spell.bind(updated,op,user_request,travel_context)
        if kind in {"message_reply","message_decline"}:
            message_spell.respond(updated,op,out,user_request,travel_context)
            continue
        cooperation.interrupt(updated,op)
        if kind!="attack" or op.get("action","action") not in {"action","haste","flurry"}:
            updated["combat"].get("budgets",{}).get(op.get("actor","hero"),{}).pop("flurry_ready",None)
        using_charge=(kind=="feature" and op.get("name")=="冲锋手" or
                      kind=="attack" and op.get("action")=="bonus")
        if kind!="move" and not using_charge:
            updated["combat"].get("budgets",{}).get(op.get("actor","hero"),{}).pop("last_move",None)
        if kind not in {"move","jump"}:
            updated["combat"].get("budgets",{}).get(op.get("actor","hero"),{}).pop("jump_approach",None)
        if kind in {"book_binding","effect","ruling","book_progress"} and (op.get("source") in mobility.REF.values() or op.get("name") in mobility.REF):
            raise ValueError("跳跃术与大步奔行的速度、时限和目标由真实施法结算。")
        alarm_positions=alarm.before_move(updated,op)
        alarm_route=alarm.departure(updated) if kind=="travel" and updated.get("alarms") else None
        if kind=="cast" and op.get("spell")==alarm.NAME:op=alarm.prepare(updated,op,travel_context,user_request)
        if kind=="advance" and updated["combat"].get("active") and any(c.get("bond_ritual") for c in updated["party"].values()):
            raise ValueError("先攻中的武器联结仪式随实际回合计时。")
        if kind=="advance" and updated["combat"].get("active") and any(c.get("long_cast") for c in updated["party"].values()):
            raise ValueError("处于先攻中，长时间施法的时钟按实际回合推进。")
        if kind!="prepare":preparation_start=None
        if kind=="cast" and op.get("spell")==goodberry.NAME:goodberry.verify_quantity(op,user_request)
        if kind=="cast" and op.get("spell")==sleep_magic.NAME:
            sleep_magic.protect_allies(user_request,updated,op)
        if kind=="ruling" and op.get("kind")=="clear" and op.get("name")=="昏迷":
            card=effects.all_units(updated).get(op.get("target","hero"),{})
            require(not any(sleep_magic.is_sleep(fx) and (not op.get("origin") or fx.get("caster_id")==op["origin"]) for fx in card.get("effects",[])),
                    "睡眠术造成的昏迷需要实际伤害、到期或由他人花动作唤醒。")
        if kind=="cast" and op.get("spell")==hexes.NAME:hexes.verify_choice(user_request,op)
        if kind=="feature" and op.get("name")=="诗人激励" and op.get("target") and updated.get("silence_areas"):
            require(silence.sound_reaches(updated,op.get("actor","hero"),op["target"]),"沉默术阻断了诗人激励的声音。")
        if kind=="cast" and op.get("metamagic")=="精妙法术" and user_request is not None:
            require("精妙" in user_request,"使用术法点需由玩家声明精妙法术。")
        if kind=="cast" and op.get("affinity_resistance") and user_request is not None:
            require(any(word in user_request for word in ("抗性","抵抗","抗伤")),"请先声明花术法点获得元素亲和抗性。")
        if kind in {"effect","ruling","book_binding"} and (op.get("name")==silence.NAME or op.get("source") in {silence.REF,silence.NAME}):
            raise ValueError("沉默术的区域、雷鸣免疫和听觉由实际施法、位置与专注结算。")
        if kind=="cast" and op.get("spell")==web.NAME:op=web.prepare(updated,op,travel_context)
        if kind=="dancing_lights" or kind=="cast" and op.get("spell")==exploration_magic.dancing.NAME:
            exploration_magic.dancing.direction(updated,op,user_request)
        if kind=="cast" and op.get("spell") in minor_magic.REF:
            op=minor_magic.observed(updated,op,op.get("actor","hero"),travel_context)
        if kind in {"effect","ruling","book_binding","book_progress","item"} and op.get("source") in minor_magic.REF.values():
            raise ValueError("这三种戏法的实际效果由施法或解散动作写入。")
        if kind=="dismiss_mage_armor" and user_request is not None:
            require(re.search(r"解散|解除|撤.{0,3}(?:掉|去|下)|结束",user_request) and mage_armor.NAME in user_request,"请先明确要解散哪一次法师护甲。")
        if kind in {"effect","ruling","book_binding"} and (op.get("name")==mage_armor.NAME or op.get("source")==mage_armor.REF):
            require(False,"法师护甲须用施法、穿甲或原施法者的解散动作结算。")
        if (kind=="staff_mage_armor" or kind=="cast" and op.get("spell")==mage_armor.NAME) and user_request is not None:
            mage_armor.verify(updated,op,user_request,travel_context)
        if kind=="cast" and op.get("spell") in restoration.ALL_REF:
            restoration.verify(updated,op,user_request,travel_context)
        if kind=="cast" and op.get("spell")=="树肤术" and user_request is not None:
            mage_armor.verify(updated,op,user_request,travel_context,"树肤术")
        if kind=="cast" and op.get("spell") in spell_d4.SINGLE and user_request is not None:
            vigor.verify_willing(updated,op,user_request,travel_context,op["spell"])
        if kind=="cast" and op.get("spell")==vigor.HERO and user_request is not None:
            vigor.verify_willing(updated,op,user_request,travel_context)
        if kind=="bardic" and user_request is not None:
            require(bardic.authorized(user_request,op.get("mode","reserve")),"由受益者主动决定是否使用诗人激励骰。")
            if op.get("mode")=="decide":
                require(bardic.answer_text(user_request.splitlines()[-1]) is op.get("use"),"须按受益者实际选择使用或保留。")
        if kind in ("item","pickup") and user_request is not None:
            import inventory_claims
            inventory_claims.check(updated,op,user_request,travel_context)
        if user_request is not None and kind=="inspiration":
            require(inspiration.authorized(user_request,op),"使用或赠予激励需要玩家自己决定。")
        if user_request is not None and kind in ("create","character_detail") and "roleplay" in op:
            require(inspiration.authored(user_request,op["roleplay"]),"请按玩家写下的特点、理想、牵绊和缺点原意登记，自拟人设需要明确委托。")
        forms.guard(effects.all_units(updated).get(op.get("actor","hero"),{}),op)
        if not (kind=="attack" and op.get("action")=="reaction" and op.get("maneuver")==maneuvers.RIPOSTE):
            updated["combat"].pop("melee_miss",None)
        if not (kind=="attack" and op.get("action")=="reaction" and (op.get("reaction_source") or op.get("maneuver")==maneuvers.RIPOSTE)):
            updated["combat"].pop("reaction_event",None)
        if kind in {"create","level","multiclass","oathbreak"}:
            op=dmg_options.approval(updated,op,sources,user_request)
        if kind=="item" and op.get("item")==ram_ring.ITEM and isinstance(op.get("quantity"),int) and op["quantity"]>0:
            ram_ring.inventory_receipt(updated,op,travel_context)
        familiars.guard(updated,op,user_request)
        if kind=="familiar":familiars.record_planes(updated,travel_context or {})
        if beasts.owner_of(updated,op.get("actor")) and kind not in {"check","effect","ruling","death_save","opportunity","bardic"}:
            raise ValueError("野兽须由游侠在自己的先攻下通过 beast 指挥。")
        if kind!="maneuver_response":updated["combat"].pop("maneuver_offer",None)
        if kind=="help" or kind=="use" and op.get("name") in {"协助","帮助"}:
            last=cooperation.register(updated,op,out,travel_context)
        elif kind=="abandon_help":
            require(not updated["combat"].get("active"),"已经实行的战斗协助持续到帮助者下一回合开始。")
            out.append("已停止这项合作。")
        elif kind=="jump":
            last=mobility.jump(updated,op,out,sources,travel_context)
        elif kind=="step_wind" or kind=="feature" and op.get("name")==mobility.WIND:
            mobility.step_wind(updated,op,out)
        elif kind=="inspect_damage":
            mending.inspect(updated,op,out)
        elif kind=="maneuver":
            maneuvers.operate(updated,op,out)
        elif kind=="maneuver_response":
            maneuvers.respond(updated,op,out)
        elif kind=="move" and op.get("maneuver")==maneuvers.FOOTWORK:
            maneuvers.move(updated,op,out)
        elif kind=="spell_die_decision":
            spell_d4.decide(updated,op,out,sources)
        elif kind=="spell_die_reserve":
            spell_d4.reserve(updated,op,out)
        elif kind=="check" and op.get("d4")=="after":
            spell_d4.preview(updated,op,out,sources)
        elif kind=="precision_decision":
            precision.decide(updated,op,out,sources)
        elif kind=="attack" and op.get("precision")=="after":
            precision.preview(updated,op,out,sources)
        elif kind=="continue_cast":
            long_cast.advance(updated,op.get("actor","hero"),out)
        elif kind=="beast" or kind=="feature" and op.get("name") in beasts.NAMES:
            beasts.apply(updated,op,out,travel_context,state.get("enemies",{}))
        elif kind=="tinker":
            gnomes.action(updated,op,out,travel_context)
        elif kind=="gnome_speech":
            gnomes.speak(updated,op,out,travel_context)
        elif kind=="feature" and op.get("name")==dragonborn.NAME:
            dragonborn.use(updated,op,out,user_request,travel_context)
        elif kind=="bardic":
            bardic.operate(updated,op,out,sources)
        elif kind=="arcane_clue":
            divination.register(updated,op,sources,travel_context)
        elif kind=="arcane_observe":
            divination.observe(updated,op,out)
        elif kind=="image_interact":
            last=images.interact(updated,op,out)
        elif kind=="alarm_action":
            alarm.operate(updated,op,out,user_request)
        elif kind=="dancing_lights":
            exploration_magic.dancing.move(updated,op,out)
        elif kind=="wake_sleep":
            sleep_magic.wake(updated,op,out)
        elif kind=="berry":
            goodberry.operate(updated,op,out)
        elif kind=="recuperate":
            recuperation.apply(updated,op,out,sources,study_request)
        elif kind=="downtime":
            payer=op.get("actor","hero")
            wallet=updated["party"].get(payer,{}).get("inventory",{})
            before=library_trade.balance(wallet) if shared_budget is not None else 0
            if concurrent_study:
                concurrent_study.settle(updated,op,out,sources,travel_context or {},study_request)
            else:
                rules_downtime.apply(updated,op,out,sources,travel_context or {},study_request)
            if shared_budget is not None:
                spent_on_work+=before-library_trade.balance(wallet)
                require(spent_on_work<=shared_budget,"这些课程或手作的合计开支会超出玩家给出的总预算。")
        elif kind=="provisions":
            rules_supplies.handle(updated,op,out,sources,travel_context)
        elif kind=="rest":
            if op.get("kind")=="long":rules_supplies.prepare_rest(updated,op,out,sources,travel_context)
            rest(updated,op,out)
        elif kind=="equip":
            import rules_armor
            rules_armor.wear(updated,op.get("actor","hero"),op,out,user_request)
        elif kind=="prepare":
            if preparation_start is None:preparation_start=updated["minutes"]
            build.prepare(updated,op,out,user_request,preparation_start)
        elif kind=="travel":
            leg=rules_travel.apply(updated,op,out,sources,travel_context)
            interrupted_by_road=bool(leg.get("adventure_waypoint"))
            if "hero" in leg["party"]:travel_context={**(travel_context or {}),"origin":leg["location"]}
        elif kind=="oath_atone":
            oath_atonement.apply(updated,op,out,sources,user_request,oath_witnesses)
        elif kind=="create":
            dragonborn.creation(op,user_request)
            create(updated,op,out)
            import rules_physique
            base,physique=rules_physique.creation(user_request)
            if physique:
                role=op.get("actor","hero")
                mentioned=set(re.findall(r"(?:为|给)(主角|同伴)",base))
                if mentioned==({"主角"} if role=="hero" else {"同伴"}):
                    out.append(rules_physique.register(updated,role,physique,out))
        elif kind=="social_request":
            last=social.request(updated,op,out)
        elif kind=="wild_shape" or kind=="feature" and op.get("name") in {"荒野形态","战斗荒野形态","元素荒野形态"}:
            wild_shape.apply(updated,op,out,travel_context,state.get("enemies",{}))
        elif kind=="hex_transfer":hexes.transfer(updated,op,out,earlier_hex)
        elif kind=="web":web.operate(updated,op,out,travel_context)
        elif kind=="silence_walk":silence.walk(updated,op,out)
        elif kind=="minor_dismiss":minor_magic.dismiss(updated,op,out)
        elif kind=="ram_ring":
            last=ram_ring.activate(updated,op,out,sources,travel_context)
        elif kind=="end_conversation":
            social.end(updated,op,out)
        elif kind=="scribe":
            last=build.scribe(updated,actor(updated,op.get("actor","hero")),op,out,user_request)
        elif kind=="hiding" or kind=="use" and op.get("name") in {"躲藏","躲避藏身"}:
            hiding.apply(updated,op,out,travel_context)
        elif kind=="mage_hand":
            mage_hand.control(updated,op,out,travel_context)
        elif kind=="check":
            if user_request and "不用极效潜行" in user_request:
                op={**op,"supreme_sneak":False}
            if user_request and op.get("actor","hero")=="hero" and re.search(r"我(?:这次)?(?:不用|不使用|放弃)可靠才能",user_request):
                op={**op,"use_reliable_talent":False}
            last=resolve_check(updated,op,out,travel_context)
        elif kind=="wager":
            last=settle_wager(updated,op,out)
        elif kind=="contest":
            import rules_contests
            last=rules_contests.apply(updated,op,out,travel_context)
        elif kind in {"group_check","group_join"}:
            import rules_group_checks
            last=rules_group_checks.apply(updated,op,out,travel_context)
        elif kind=="ranger_choice":
            rules_ranger.finish_choice(actor(updated,op.get("actor","hero")),op,user_request)
            out.append("游侠已依原有宿敌名额补记选择。")
        else:
            if op.get("hidden") and kind in {"ruling","effect","spawn"}:
                secret=[]; start=len(updated["rolls"])
                process(updated,op,secret,sources)
                for row in updated["rolls"][start:]: row["hidden"]=True
                if secret: record(updated,out," / ".join(secret),[],True)
            else: process(updated,op,out,sources)
        if kind=="start_combat":dragonborn.remember_field(updated,travel_context)
        if alarm_positions:alarm.after_move(updated,alarm_positions,out)
        if alarm_route:alarm.arrival(updated,alarm_route)
        if any(c.get("alarm_watch") for c in updated["party"].values()):
            for k in alarm.active_participants(updated,op):updated["party"].get(k,{}).pop("alarm_watch",None)
        if updated.get("social_reprisals"):social_magic.reactions(updated,out)
        if updated.get("bond_weapons"):weapon_bond.settle(updated,out)
        if updated.get("hiding"):hiding.refresh(updated)
        for card in updated["party"].values():
            shillelagh.sync(card)
            rules_supplies.clamp_water(card)
            if card.get("beast_companion") and not forms.active(card):beasts.sync(card)
        book_actions.service_attunement(updated)
        conditions.release_grapples(updated)
        rage.service(updated,out)
        forms.on_death(updated,out)
        for uid,p in familiars.units(updated).items():
            if p["presence"]=="present" and p["hp"]<=0:familiars.vanish(updated,uid,out)
        wild_shape.tick(updated)
        mage_hand.service(updated,out)
        exploration_magic.service(updated,out)
        silence.service(updated)
        minor_magic.service(updated)
        images.service(updated)
        divination.refresh(updated,out)
    for receipt in updated["rolls"][len(state.get("rolls",[])):]:
        if receipt.get("source")==rules_supplies.DIET and receipt["text"] not in out:out.append(receipt["text"])
    updated.pop("_thought_people",None)
    updated.pop("_thought_locals",None)
    updated["combat"].pop("feint_roll",None)
    tactical_cantrips.finish_quiet(updated,quiet_cantrips,out)
    state.clear(); state.update(updated)
    return out


def award_xp(state, enemy, out, killer):
    if enemy.get("awarded") or enemy.get("allied_mount"): return
    enemy["awarded"]=True
    active=state["combat"].get("active") and enemy["id"] in state["combat"]["actors"]
    participants=state["combat"]["actors"] if active else [killer]
    recipients=[role for role in participants if role in state["party"]]
    if not recipients: return
    amount=enemy["xp"]/len(recipients)
    for role in recipients:
        card=state["party"][role]
        card["xp"]+=amount
        if card["xp"]==int(card["xp"]): card["xp"]=int(card["xp"])
    out.append(f"击杀{enemy['name']}，参战者各得 {amount:g} EXP。")


def mitigated_damage(state,unit,amount,out,killer,damage_type,nonmagical_weapon=False,spell=False,bypass_resistance=False,trap=False,weapon_name="",weapon_attack=False):
    if damage_type=="毒素" and spell_hits.purity_of_body(unit,damage_type):
        out.append(f"{unit['name']}因百病不侵免疫毒素伤害（玩家手册第79页）。")
        return 0
    if damage_type=="雷鸣" and state.get("silence_areas"):
        key=next((k for k,v in effects.all_units(state).items() if v is unit),None)
        if key and "沉默术·雷鸣免疫" in silence.projected(state,key,unit):
            out.append(f"{unit['name']}完全在沉默术内，免疫此次雷鸣伤害。")
            return 0
    if nonmagical_weapon and damage_type in {"钝击","穿刺","挥砍"} and "重甲大师" in unit.get("feats",[]) and build.armor_category(unit.get("armor",""))=="重甲":
        remaining=max(0,amount-3)
        out.append(f"重甲大师抵减 {amount-remaining} 点非魔法武器伤害：{amount} 点{damage_type}减至 {remaining} 点。")
        amount=remaining
    resisted=set(unit.get("resistances",[]))|restoration.resistances(unit)|{d for spec in book_actions.active_worn(unit) for d in spec.get("resists",[])}
    spell_resistant=spell and dmg_options.has(unit,"法术抗性")
    from rules_spells import active_affinity
    if affinity:=active_affinity(unit,state["minutes"]):resisted.add(affinity["element"])
    if tactical_cantrips.ward_resistance(unit,damage_type,weapon_attack):
        resisted.add(damage_type)
        out.append("剑刃防护适用于这次武器攻击。")
    damage_names={"冷冻","寒冷"} if damage_type in {"冷冻","寒冷"} else {"黯蚀","死灵"} if damage_type in {"黯蚀","死灵"} else {damage_type} if damage_type else set()
    vulnerable=bool(damage_names.intersection(unit.get("vulnerabilities",[])))
    immune=bool(damage_names.intersection(unit.get("damage_immunities",[])))
    if unit.get("species") and damage_type:
        for mode,types,needs_nonmagic,exception in forms.damage_traits(unit["species"]):
            if damage_names.intersection(types) and (not needs_nonmagic or nonmagical_weapon and not (exception and exception in weapon_name)):
                if mode=="immune":immune=True
                elif mode=="vulnerable":vulnerable=True
                else:resisted.add(damage_type)
    if nonmagical_weapon and dmg_options.has(unit,"超然抗性"):resisted.update(("穿刺","挥砍","钝击"))
    adept=bool(spell and killer and damage_names.intersection(actor(state,killer).get("adept_elements",[])))
    if rage.benefits(unit):
        resisted.update(["穿刺","挥砍","钝击"])
    if immune or any(spell_hits.immunity(unit,dtype) for dtype in damage_names) or damage_type=="毒素" and "石化" in effects.effect_names(unit):
        if amount:out.append(f"{unit['name']}免疫{damage_type}伤害，{amount} 点降至 0 点。")
        amount=0
    elif not (adept or bypass_resistance) and (spell_resistant or "石化" in effects.effect_names(unit) or damage_names.intersection(resisted) or trap and "地城探索者" in unit.get("feats",[])):
        source="法术抗性" if spell_resistant else damage_type+"抗性"
        out.append(f"{unit['name']}的{source}将伤害减半：{amount} 点降至 {amount//2} 点。")
        amount//=2
    if vulnerable and amount:
        out.append(f"{unit['name']}对{damage_type}易伤，伤害加倍：{amount} 点增至 {amount*2} 点。")
        amount*=2
    return amount


_weapon_hit=ContextVar("weapon_hit",default=None)


def optional_reaction(state,key,name,prompt):
    unit=actor(state,key)
    if not parry.can_prompt() or unit["status"]!="alive":return False
    if effects.effect_names(unit)&(effects.INCAPACITATED|{"加速倦怠","驱散","电爪"}):return False
    budget=turn_budget(state,key)
    if budget is not None and (not budget.get("reaction") or key in state["combat"].get("surprised",[])):return False
    if not parry.optional(key,name,prompt):return False
    spend(state,key,"reaction")
    return True


def land(state,target,amount,out,*,trap=False):
    if harm(state,target,amount,out,damage_type="钝击",trap=trap):
        conditions.apply_condition(state,target,"倒地",{},out)


def fall(state,target,feet,out,*,trap=False,reason="坠落",authorized=False):
    count=min(integer(feet,0,1000000,"坠落高度")//10,20)
    if not count:return
    raw=damage_roll(state,f"{count}d6",out,reason)
    level=actor(state,target).get("class_levels",{}).get("武僧",0)
    if level>=4:
        if trap:
            try:spend(copy.deepcopy(state),target,"reaction")
            except ValueError:authorized=False
            else:
                if not authorized:
                    state["trail_fall_choice"]={"actor":target,"damage":raw,"reduction":5*level}
                    return
                spend(state,target,"reaction")
        else:
            authorized=optional_reaction(state,target,"轻身坠",f"坠落伤害 {raw} 点，用轻身坠减免至多 {5*level} 点？")
        if authorized:
            prevented=min(raw,5*level)
            raw-=prevented
            out.append(f"轻身坠减免 {prevented} 点坠落伤害。")
    land(state,target,raw,out,trap=trap)


def turn_undead(state,key,out):
    from fractions import Fraction
    cleric=actor(state,key)
    level=cleric.get("class_levels",{}).get("牧师",0)
    pool=cleric.get("resources",{}).get("引导神力",{})
    require(level>=2 and pool.get("remaining",0)>0,"需要牧师的引导神力次数")
    spend(state,key,"action")
    pool["remaining"]-=1
    dc=8+proficiency(cleric)+mod(cleric,"wis")
    limit=next((cr for threshold,cr in ((17,4),(14,3),(11,2),(8,1),(5,.5)) if level>=threshold),-1)
    positions=state["combat"].get("positions",{}) if state["combat"].get("active") else state.get("scene_positions",{}).get(state.get("scene_location",""),{} if state.get("scene_location") else state["combat"].get("positions",{}))
    for target in positions:
        victim=actor(state,target)
        if target==key or victim["status"]!="alive" or distance(state,key,target)>30:continue
        if spell_hits.current_creature_type(victim) not in ("亡灵","不死生物","undead"):continue
        if ("耳聋" in conditions.all_names(victim) or not silence.sound_reaches(state,key,target)) and not conditions.sees_unit(state,target,key,distance(state,key,target)):continue
        if d20(state,out,victim["name"]+"对抗驱散",save_bonus(state,target,"wis"),dc,actor_key=target,save_ability="wis")[0]:continue
        block=forms.block(victim.get("species",""))
        cr=victim.get("cr",block[3] if block else None)
        if cr is not None and Fraction(str(cr))<=limit:
            victim.update(hp=0,status="dead",died_at=state["minutes"])
            effects.stop_concentration(state,target,out)
            conditions.drop_held(state,target,out)
            end_attunement_on_death(victim)
            if target in state["enemies"]:award_xp(state,victim,out,key)
            out.append(victim["name"]+"被摧毁。")
        else:
            victim.setdefault("effects",[]).append({"name":"驱散","source":"驱散不死生物","caster_id":key,"until":state["minutes"]+1})
            out.append(victim["name"]+"被驱散，持续一分钟或直到受到伤害。")


def harm(state,target,amount,out,killer=None,critical=False,nonlethal=False,damage_type="",*,nonmagical_weapon=False,spell=False,bypass_resistance=False,trap=False,weapon_name="",attack_hit=False,melee_hit=False,delivery=None,weapon_attack=False,attack_roll_start=None,disintegrate=False):
    unit=actor(state,target)
    if unit["status"]=="dead": return 0
    if attack_hit and damage_type:amount+=maneuvers.feint_damage(state,killer,target,critical,out)
    extra=hexes.rider(state,killer,target,out,critical) if attack_hit else 0
    poison=0
    if attack_hit and weapon_name=="蜘蛛法杖" and weapon_name in actor(state,killer).get("attuned",[]):
        poison=damage_roll(state,"1d6",out,"蜘蛛法杖·毒素",critical)
    if extra and damage_type in {"黯蚀","死灵"} and not bypass_resistance:
        same_mitigation=True
        if not spell and dmg_options.has(unit,"法术抗性"):
            # Compare an even amount before deciding whether to round the hit together.
            primary=mitigated_damage(state,unit,2,[],killer,damage_type,nonmagical_weapon,trap=trap,weapon_name=weapon_name,weapon_attack=weapon_attack)
            rider=mitigated_damage(state,unit,2,[],killer,"黯蚀",spell=True)
            same_mitigation=primary==rider
        if same_mitigation:
            amount+=extra;extra=0
    levels=unit.get("class_levels",{})
    if attack_hit and amount and weapon_attack and not melee_hit and levels.get("武僧",0)>=3 and optional_reaction(state,target,"拨挡飞弹",f"远程武器命中，伤害 {amount} 点。使用拨挡飞弹？"):
        reduction=dice(10)+mod(unit,"dex")+levels["武僧"]
        amount=max(0,amount-reduction)
        out.append(f"拨挡飞弹减免至多 {reduction} 点。")
    if melee_hit and target in state["combat"].get("parry_reserves",{}):
        primary=mitigated_damage(state,unit,amount,[],killer,damage_type,nonmagical_weapon,spell,bypass_resistance,trap,weapon_name,weapon_attack)
        rider=mitigated_damage(state,unit,extra,[],killer,"黯蚀",spell=True) if extra else 0
        venom=mitigated_damage(state,unit,poison,[],killer,"毒素") if poison else 0
        blocked=parry.reduction(state,delivery or killer,target,amount+extra+poison,primary+rider+venom,out,attack_roll_start)
        first=min(amount,blocked) if primary else 0
        second=min(extra,blocked-first) if rider else 0
        amount-=first;extra-=second;poison=max(0,poison-(blocked-first-second))
    amount=mitigated_damage(state,unit,amount,out,killer,damage_type,nonmagical_weapon,spell,bypass_resistance,trap,weapon_name,weapon_attack)
    if extra:amount+=mitigated_damage(state,unit,extra,out,killer,"黯蚀",spell=True)
    if poison:amount+=mitigated_damage(state,unit,poison,out,killer,"毒素")
    if attack_hit and amount and killer and levels.get("游荡者",0)>=5 and conditions.sees_unit(state,target,delivery or killer,distance(state,target,delivery or killer)) and optional_reaction(state,target,"直觉闪避",f"这次攻击将造成 {amount} 点伤害。使用直觉闪避？"):
        packet=_weapon_hit.get()
        if packet is not None:packet["dodged"]=True
        else:amount//=2
        out.append("直觉闪避使本次命中的伤害减半。")
    packet=_weapon_hit.get()
    if packet and packet.get("dodged") and (killer,target)==packet["actors"]:
        accumulated=amount+packet["remainder"]
        amount,packet["remainder"]=divmod(accumulated,2)
    if amount and "驱散" in effects.effect_names(unit):effects.remove(state,target,lambda fx:fx["name"]=="驱散")
    was=unit["hp"]
    suffered=amount
    if suffered>0:rage.note(state,target,"damaged")
    if suffered and killer:social_magic.harmed(state,killer,[target],out,damage=True)
    if suffered>0:familiars.awaken(state,target,out)
    if suffered>0:sleep_magic.remove(state,target,out)
    absorbed=min(amount,unit.get("temp_hp",0))
    if absorbed:
        unit["temp_hp"]-=absorbed;amount-=absorbed
        source=unit.get("temp_hp_source")
        origin=f"（{source}）" if source else ""
        out.append(f"{unit['name']}的临时 HP{origin}吸收 {absorbed} 点伤害，由 {unit['temp_hp']+absorbed} 点降至 {unit['temp_hp']} 点。")
    if unit.get("form_state") and amount>=was:
        amount=forms.spill(state,target,amount,out)
        was=unit["hp"]
    unit["hp"]=max(0,was-amount)
    if was and not unit["hp"] and "不死坚韧" in unit.get("stat_traits",{}) and not critical and damage_type!="光耀":
        if d20(state,out,"不死坚韧",save_bonus(state,target,"con"),5+suffered,actor_key=target,save_ability="con")[0]:unit["hp"]=1
    rage.resist_zero(state,target,was,amount,out)
    endurance=unit.get("resources",{}).get("坚韧不屈",{})
    if was and not unit["hp"] and amount-was<unit["max_hp"] and endurance.get("remaining",0):
        if target in state["party"] and parry.can_prompt() and parry.decide(
            {"type":"endurance","actor":target,"previous_hp":was,"damage":amount}
        ):
            endurance["remaining"]-=1
            unit["hp"]=1
            out.append("坚韧不屈使生命值保持在1点。")
    hp_result=f"剩余 HP {unit['hp']}"
    if absorbed:
        hp_result=f"生命值保持在 {was} 点" if was==unit["hp"] else f"生命值由 {was} 点变为 {unit['hp']} 点"
    out.append(f"{unit['name']} 受到 {suffered} 点伤害，{hp_result}。")
    if suffered and unit.get("concentration"):
        from rules_catalog import spell_details
        slayer=killer and "巫师杀手" in actor(state,killer).get("feats",[])
        focused=dmg_options.has(unit,"咒法专注") and "咒法" in spell_details().get(unit["concentration"],{}).get("school","")
        if unit["hp"] and focused:
            out.append(f"{unit['name']}凭咒法专注继续维持{unit['concentration']}。")
        elif not unit["hp"] or not d20(state,out,"维持专注",save_bonus(state,target,"con"),max(10,suffered//2),int("战地施法者" in unit.get("feats",[])),actor_key=target,save_ability="con",disadvantage=bool(slayer))[0]:
            effects.stop_concentration(state,target,out)
    if unit["hp"] or suffered<=0: return suffered
    if familiars.vanish(state,target,out):return suffered
    if was:hexes.reached_zero(state,target)
    if disintegrate and was:
        unit["status"]="dead"
    elif nonlethal and was:
        stabilization.mark_stable(state,unit)
    elif (target in state["enemies"] or beasts.owner_of(state,target)) and was and not unit.get("uses_death_saves"):
        unit["status"]="dead"
    elif amount-was>=unit["max_hp"]:
        unit["status"]="dead"
        out.append(f"降至 0 HP 后余下 {amount-was} 点伤害，达到生命值上限 {unit['max_hp']}，触发立即死亡。")
    elif was==0:
        if unit["status"]=="stable": unit["death_fail"]=unit["death_success"]=0
        failures=2 if critical else 1
        unit["death_fail"]+=failures
        cause="重击" if critical else "伤害"
        out.append(f"在 0 HP 时受到{cause}，死亡豁免增加 {failures} 次失败，累计失败 {unit['death_fail']} 次。")
        unit["status"]="dead" if unit["death_fail"]>=3 else "dying"
    else:
        unit["status"]="dying"; unit["death_fail"]=unit["death_success"]=0
    if rage.active(unit):rage.finish(state,target,out,"陷入昏迷或死亡")
    if unit["status"]!="stable":unit.pop("wakes_at",None)
    if unit["status"]=="dying":unit.setdefault("death_due",round(state["minutes"]+.1,2))
    else:unit.pop("death_due",None)
    if unit["status"]=="dead":
        unit["died_at"]=state["minutes"]
        credited=beasts.owner_of(state,killer) or familiars.own(state,killer) or killer
        if target in state["enemies"] and credited in state["party"]:award_xp(state,unit,out,credited)
    if was and disintegrate:
        import rules_spells
        rules_spells.disintegrate_gear(state,target,out)
    elif was:conditions.drop_held(state,target,out)
    if unit["status"]=="dead":end_attunement_on_death(unit)
    out.append(f"{unit['name']}：{ {'dead':'死亡','dying':'濒死','stable':'昏迷但伤势稳定'}[unit['status']]}。")
    return suffered


def heal(unit,amount,out):
    require(unit["status"]!="dead","死者需要复活")
    if "冻寒之触" in effects.effect_names(unit):
        out.append(f"{unit['name']}受冻寒之触影响，无法恢复生命值。");return
    previous=unit["hp"]
    was_dying=unit["status"]=="dying"
    was_stable=unit["status"]=="stable"
    unit["hp"]=min(unit["max_hp"],previous+amount)
    if unit["hp"]>0:
        unit.update(status="alive",death_success=0,death_fail=0)
        unit.pop("wakes_at",None)
        unit.pop("death_due",None)
    gained=unit["hp"]-previous
    receipt=f"{unit['name']}实际恢复 {gained} 点生命值，当前 HP {unit['hp']}/{unit['max_hp']}。"
    if amount>gained:receipt+=f"超过上限的 {amount-gained} 点治疗未计入。"
    if previous==0 and gained>0:
        if was_dying:receipt+=" 已脱离濒死，死亡豁免的成功与失败次数均已清零。"
        elif was_stable:receipt+=" 已从伤势稳定的 0 HP 状态恢复。"
    out.append(receipt)


def survivor_start(card,out):
    if not (0<card["hp"] and 2*card["hp"]<card["max_hp"] and card["status"]=="alive"):return
    if not mobility.champion(card):return
    fighter=card.get("class_levels",{}).get("战士",card.get("level",0) if card.get("class")=="战士" else 0)
    if fighter<18:return
    amount=max(0,5+mod(card,"con"))
    out.append(f"{card['name']}的生还者在回合开始时触发（5 + 体质调整值，合计 {amount}）。")
    heal(card,amount,out)


def turn_budget(state,key):
    combat=state["combat"]
    if not combat.get("active"): return None
    require(key in combat["budgets"],"该单位未参战")
    return combat["budgets"][key]


def spend(state,key,kind):
    unit=actor(state,key)
    if kind=="reaction":require(not any(f.get("no_reaction") for f in unit.get("effects",[])),"当前效果禁止反应")
    if kind=="reaction":require("驱散" not in effects.effect_names(unit),"受驱散时无法使用反应")
    if kind=="reaction":require("电爪" not in effects.effect_names(unit),"电爪使其本回合无法执行反应")
    require(unit["status"]=="alive" and not effects.effect_names(unit)&(effects.INCAPACITATED|{"加速倦怠"}),"失能或加速倦怠时不能主动行动")
    budget=turn_budget(state,key)
    if budget is None: return
    require(key not in state["combat"].get("surprised",[]),"受突袭者首回合结束前不能执行动作、附赠动作或反应")
    require(kind in {"action","bonus","reaction","haste"},"行动类型无效")
    combat=state["combat"]
    require(kind=="reaction" or beasts.on_turn(state,key),"还未轮到该角色")
    require(budget.get(kind,0)>0,"本回合该类行动已用")
    budget[kind]-=1


def budget_for(card):
    return {"action":1,"bonus":1,"reaction":1,"feet":effects.speed(card),"distance_moved":0,"attacks":0,"haste":int("加速术" in effects.effect_names(card))}


def clock(state,minutes,out=None):
    finish=round(state["minutes"]+minutes,2)
    if out is None:out=[]
    if minutes>0.1:
        # Apply Aid's HP loss at its actual expiry, before later recovery from
        # zero HP or the end of a long rest passed by a single clock advance.
        limits={e["until"] for card in effects.all_units(state).values() for e in card.get("effects",[])
                if "aid_amount" in e and state["minutes"]<e["until"]<finish}
        for limit in sorted(limits):
            stabilization.time_until(state,limit,out)
    stabilization.time_until(state,finish,out)


def _clock_step(state,minutes,out):
    if minutes>0:long_cast.out_of_combat_time(state)
    for c in effects.all_units(state).values():conditions.sync_ailments(c,state["minutes"])
    start=state["minutes"]
    state["minutes"]=round(start+minutes,2)
    book_actions.service_attunement(state)
    book_actions.recharge_items(state,start,out)
    alarm.service(state)
    gnomes.service(state)
    familiars.tick(state)
    rage.service(state,[])
    effects.tick(state)
    for card in effects.all_units(state).values():
        if (card["status"]=="stable" and card.get("wakes_at",float("inf"))<=state["minutes"]
                and "冻寒之触" not in effects.effect_names(card)):
            heal(card,1,out)
    goodberry.service(state)
    vigor.outside_rounds(state)
    web.service(state,[])
    silence.service(state)
    minor_magic.service(state)
    mage_hand.service(state,[])
    exploration_magic.service(state,[])
    images.service(state)
    book_actions.expire_bindings(state)
    rules_supplies.service(state,[])


def end_attunement_on_death(card):
    if card.get("attuned"):
        card["attuned"].clear()
        if "hands" in card:recalc_ac(card)


def death_roll(state,key,out):
    unit=actor(state,key)
    require(unit["status"]=="dying","只有濒死角色进行死亡豁免")
    soul=build.diamond_soul(unit)
    passed,face=d20(state,out,unit["name"]+" 死亡豁免"+("（金刚魂）" if soul else ""),(proficiency(unit) if soul else 0)+aura_bonus(state,key),10,actor_key=key,save_ability="death")
    unit["death_due"]=round(state["minutes"]+.1,2)
    if face==20:
        healing=[]
        heal(unit,1,healing)
        outcome="死亡豁免掷出自然 20，尝试恢复 1 点生命值。"+"".join(healing)
    else:
        if passed: unit["death_success"]+=1
        else: unit["death_fail"]+=2 if face==1 else 1
        outcome=f"累计成功 {unit['death_success']} 次，失败 {unit['death_fail']} 次。"
        if face==1:outcome="死亡豁免掷出自然 1，计为两次失败。"+outcome
        if unit["death_success"]>=3:
            stabilization.mark_stable(state,unit)
            outcome+=stabilization.receipt(unit)
        elif unit["death_fail"]>=3:
            unit.update(status="dead",died_at=state["minutes"])
            end_attunement_on_death(unit)
            unit.pop("death_due",None)
            outcome+=f"{unit['name']}死亡。"
    roll=state["rolls"][-1]
    roll["text"]+="。"+outcome
    out[-1]=roll["text"]


def in_blade_wall(wall,point):
    x,y,z=exploration_magic.coords(point)
    a,b,base=wall["point"]
    if not base<=z<=base+wall["height"]:return False
    dx,dy=x-a,y-b
    if wall["shape"]=="环形墙":
        radius=wall["diameter"]/2
        return max(0,radius-wall["thickness"])<=(dx*dx+dy*dy)**0.5<=radius
    ex,ey,_=wall["end"]
    vx,vy=ex-a,ey-b
    length2=vx*vx+vy*vy
    return (0<=dx*vx+dy*vy<=length2 and
            (dx*vy-dy*vx)**2<=length2*(wall["thickness"]/2)**2)


def blade_wall_parameters(wall,start,end):
    """Segment parameters at the wall faces, including its top and base."""
    x,y,h=exploration_magic.coords(start)
    xx,yy,hh=exploration_magic.coords(end)
    dx,dy,dh=xx-x,yy-y,hh-h
    a,b,z=wall["point"]
    u,v=x-a,y-b
    cuts=[0,1]
    if dh:cuts.extend(((z-h)/dh,(z+wall["height"]-h)/dh))
    if wall["shape"]=="环形墙":
        outer=wall["diameter"]/2
        length2=dx*dx+dy*dy
        dot=u*dx+v*dy
        for radius in (outer,max(0,outer-wall["thickness"])):
            disc=dot*dot-length2*(u*u+v*v-radius*radius)
            if length2 and disc>=0:
                cuts.extend(((-dot-disc**0.5)/length2,(-dot+disc**0.5)/length2))
    else:
        ex,ey,_=wall["end"]
        vx,vy=ex-a,ey-b
        length2=vx*vx+vy*vy
        along=dx*vx+dy*vy
        if along:cuts.extend((edge-u*vx-v*vy)/along for edge in (0,length2))
        width=length2**0.5*wall["thickness"]/2
        across=dx*vy-dy*vx
        if across:cuts.extend((edge-u*vy+v*vx)/across for edge in (-width,width))
    return sorted({t for t in cuts if 0<=t<=1})


def blade_wall_cuts(wall,start,end):
    return [start+t*(end-start) for t in blade_wall_parameters(wall,start,end)]


def blade_wall_terrain(state,key,start,end):
    for caster in effects.all_units(state).values():
        wall=caster.get("blade_barrier")
        if not wall or caster.get("concentration")!="剑刃护壁" or wall["place"]!=web.place_of(state,key):continue
        cuts=blade_wall_cuts(wall,min(start,end),max(start,end))
        for a,b in zip(cuts,cuts[1:]):
            if in_blade_wall(wall,(a+b)/2):yield a,b


def blade_wall_entry(wall,start,end):
    cuts=blade_wall_cuts(wall,start,end)
    inside=in_blade_wall(wall,start)
    for left,right in zip(cuts,cuts[1:]):
        for x in ((left+right)/2,right):
            now=in_blade_wall(wall,x)
            if now and not inside:return right if x==right else left
            inside=now
    return None


def blade_wall_entered(wall,start,end):
    return blade_wall_entry(wall,start,end) is not None


def walk_past_blades(state,key,start,end,out,cost):
    stops={end}
    for c in effects.all_units(state).values():
        wall=c.get("blade_barrier")
        if wall and c.get("concentration")=="剑刃护壁" and wall["place"]==web.place_of(state,key):
            entry=blade_wall_entry(wall,start,end)
            if entry is not None:stops.add(entry)
    current=start
    spent=0
    for stop in sorted(stops,reverse=end<start):
        reached=web.walk(state,key,current,stop,out)
        spent+=cost(reached,current)
        state["combat"]["positions"][key]=reached
        blade_wall_trigger(state,key,out,travel=(current,reached))
        if reached!=stop or actor(state,key)["status"]!="alive" or effects.speed(actor(state,key))<=0:return reached,spent
        current=reached
    return end,spent


def blade_wall_cover(state,source,target):
    if not any(c.get("blade_barrier") for c in effects.all_units(state).values()):return False
    a,b=divination.where(state,source),divination.where(state,target)
    if a is None or b is None:return False
    a,b=exploration_magic.coords(a),exploration_magic.coords(b)
    if a==b:return False
    for c in effects.all_units(state).values():
        wall=c.get("blade_barrier")
        if not wall or c.get("concentration")!="剑刃护壁" or wall["place"]!=web.place_of(state,target):continue
        cuts=blade_wall_parameters(wall,a,b)
        for left,right in zip(cuts,cuts[1:]):
            mid=(left+right)/2
            if in_blade_wall(wall,[x+(y-x)*mid for x,y in zip(a,b)]):return True
    return False


def blade_wall_trigger(state,key,out,*,travel=None):
    target=actor(state,key)
    point=divination.where(state,key)
    if point is None or target["status"] in {"dead","escaped"}:return
    candidates=[]
    for owner,c in effects.all_units(state).items():
        wall=c.get("blade_barrier")
        if (wall and c.get("concentration")=="剑刃护壁" and wall["place"]==web.place_of(state,key)
                and (blade_wall_entered(wall,*travel) if travel else in_blade_wall(wall,point))):
            if travel:
                entries=state["combat"].setdefault("blade_wall_entries",{})
                stamp=[state["combat"]["round"],state["combat"]["index"]]
                if entries.get(owner,{}).get(key)==stamp:continue
                entries.setdefault(owner,{})[key]=stamp
            candidates.append((wall["dc"],owner))
    if not candidates:return
    dc,owner=max(candidates)
    passed,_=d20(state,out,target["name"]+" 剑刃护壁敏捷豁免",save_bonus(state,key,"dex"),dc,
                 actor_key=key,save_ability="dex",context={"spell_caster":owner,**barbarian_instinct.native(state,key,"剑刃护壁")})
    amount=damage_roll(state,"6d10",out,"剑刃护壁")
    harm(state,key,feat_support.half_damage(state,key,passed,amount,out,area=True),out,owner,damage_type="挥砍",spell=True)


def next_turn(state,out,legendary_choices=None):
    c=state["combat"]; require(c.get("active"),"当前未进入战斗")
    order=c["order"]
    for _ in order:
        previous=order[c["index"]]
        gnomes.toy_step(state,previous,out)
        rage.turn_end(state,previous,out)
        minor_magic.turn_end(state,previous)
        long_cast.end_turn(state,previous,out)
        pet_owner=beasts.owner_of(state,previous)
        beasts.end_turn(state,pet_owner or previous,out)
        for fx in list(actor(state,previous).get("effects",[])):
            if retry:=fx.get("monster_repeat_save"):
                stat,dc=retry
                if d20(state,out,"回合末再次豁免",save_bonus(state,previous,stat),dc,actor_key=previous,save_ability=stat)[0]:
                    effects.remove(state,previous,lambda e:e is fx)
        if not pet_owner:effects.before_turn_end(state,previous,out)
        if previous in c.get("surprised",[]):
            c["surprised"].remove(previous);c["budgets"][previous]["reaction"]=1
        statblocks.boundary(state,previous,"end",out)
        statblocks.legendary_end(state,previous,out,legendary_choices or {})
        while True:
            c["index"]=(c["index"]+1)%len(order)
            if c["index"]==0:
                c["round"]+=1; clock(state,0.1)
            if c.get("mount_turn_used",{}).pop(order[c["index"]],None)!=c["round"]:break
        key=order[c["index"]]; card=actor(state,key)
        if card.get("banished"):continue
        statblocks.boundary(state,key,"start",out)
        barbarian_attacks.begin_turn(state,key)
        rage.turn_start(state,key,out)
        message_spell.turn(state,key)
        if is_lost(state) and c.get("cragmaw_bridge"):
            import adventure_bridge
            adventure_bridge.tick(state,out,initiative=key)
            if not c.get("active"):return
        cooperation.begin_turn(state,key)
        familiars.tick(state,key)
        if familiars.own(state,key):card.pop("beast_help",None);card.pop("dodging",None)
        pet_owner=beasts.owner_of(state,key)
        beasts.begin_turn(state,pet_owner or key)
        hexes.turn(state)
        web.turn_start(state,key,out)
        blade_wall_trigger(state,key,out)
        if pet_owner:continue
        effects.before_turn_start(state,key)
        survivor_start(card,out)
        long_cast.start_turn(state,key,out)
        vigor.turn_start(state,key)
        dmg_options.dread_start(state,key,out)
        if card["status"]=="dying": death_roll(state,key,out)
        if card["status"]=="alive":
            for name in list(card.get("spent_actions",[])):
                spec=card["charged_actions"][name]
                face=dice(6)
                record(state,out,f"{name}充能：d6 [{face}]",[face])
                if spec["low"]<=face<=spec["high"]:card["spent_actions"].remove(name)
            c["budgets"][key]=budget_for(card)
            web.mark_turn_budget(state,key)
            if key in c.get("surprised",[]):c["budgets"][key].update(action=0,bonus=0,reaction=0,feet=0,haste=0)
            out.append(f"第 {c['round']} 轮，轮到{card['name']}。")
            if key=="hero" and barbarian_instinct.can_open(state,key):out.append(barbarian_instinct.CHOICE)
            return
    c["active"]=False


def weapon_proficient(card, weapon, category):
    job=card["class"]
    if weapon in card.get("weapon_training",[]): return True
    if any(j in card.get("class_levels",{}) for j in {"战士","野蛮人","圣武士","游侠"}): return True
    if job in {"战士","野蛮人","圣武士","游侠"}: return True
    if "矮人" in card["race"] and weapon in {"战斧","手斧","轻锤","战锤"}: return True
    if card["race"] in {"木精灵","高等精灵","雅灵"} and weapon in {"长剑","短剑","短弓","长弓"}: return True
    if (card.get("subclasses",{}).get("牧师") in {"死亡领域","风暴领域","战争领域"} or card.get("subclasses",{}).get("吟游诗人")=="勇气学院") and "军用" in category:return True
    if card["race"]=="卓尔" and weapon in {"刺剑","短剑","手弩"}: return True
    if job in {"法师","术士"}: return weapon in {"匕首","飞镖","投石索","长棍","轻弩"}
    if job=="德鲁伊": return weapon in {"短棒","匕首","飞镖","标枪","硬头锤","长棍","弯刀","镰刀","投石索","矛"}
    if card["subclass"] in {"风暴领域","战争领域","勇气学院"}: return True
    if category.startswith("简易"): return True
    return (job in {"吟游诗人","游荡者"} and weapon in {"手弩","长剑","刺剑","短剑"}) or (job=="武僧" and weapon=="短剑")


def distance(state,a,b):
    battle=state["combat"]
    location=state.get("scene_location","")
    if battle.get("active"):
        pos=battle["positions"]
    else:
        local=state.get("scene_positions",{})
        pos=local.get(location,{} if location else battle.get("positions",{}))
    origin=pos.get(a,0 if a=="hero" else None)
    target=pos.get(b,0 if b=="hero" else None)
    return exploration_magic.separation(origin,target) if origin is not None and target is not None else 0


def damage_roll(state,expr,out,reason,critical=False,*,caster=None,element=None,affinity=0,evocation=0,reroll_low=False,weapon_actor=None):
    amount,faces=roll_expr(expr,critical)
    if reroll_low and any(face<=2 for face in faces):
        match=re.fullmatch(r"\d+d(\d+)([+-]\d+)?",expr)
        old=faces
        faces=old.copy()
        changed=False
        for index,face in enumerate(old):
            if face>2:continue
            if reroll_low=="ask" and not parry.decide({"type":"weapon_die","actor":weapon_actor,"weapon":reason,"faces":old,"index":index}):continue
            faces[index]=dice(int(match[1]))
            changed=True
        amount=max(0,sum(faces)+int(match[2] or 0))
        if changed:reason+=f"（巨武器战斗，原骰 {old}，采用重掷结果）"
    if affinity:
        amount+=affinity
        reason+=f"（元素亲和 {affinity:+}）"
    if evocation:
        amount+=evocation
        reason+=f"（强效塑能 {evocation:+}）"
    if caster and element in actor(state,caster).get("adept_elements",[]) and 1 in faces:
        amount+=faces.count(1);reason+="（元素导师将伤害骰的1视作2）"
    record(state,out,f"{reason}：{expr}{'（重击加倍骰数）' if critical else ''} {faces} = {amount}",faces,total=amount)
    return amount


def spend_attack(state,a,op,*,sacrifice=False):
    me=actor(state,a);budget=turn_budget(state,a)
    if budget and not budget["action"] and not budget["attacks"] and not sacrifice and budget.get("haste") and op.get("action","action")=="action":
        op={**op,"action":"haste"}
    if budget and budget["attacks"] and op.get("action","action")=="action":
        require(beasts.on_turn(state,a),"还未轮到该角色")
        budget["attacks"]-=1
    else:
        spend(state,a,op.get("action","action"))
        if budget and op.get("action","action")=="action":budget.pop("loading_action",None)
        levels=me.get("class_levels",{})
        extra_attack=any(levels.get(job,0)>=5 for job in ("战士","圣武士","武僧","野蛮人","游侠"))
        valor=levels.get("吟游诗人",0)>=6 and me.get("subclasses",{}).get("吟游诗人")=="勇气学院"
        if budget and op.get("action","action")=="action" and (extra_attack or valor):
            fighter=me["class_levels"].get("战士",0);budget["attacks"]=1+int(fighter>=11)+int(fighter>=20)
    return op


def stunning_strike(state,key,target,out):
    card=actor(state,key)
    battle=state["combat"]
    event=battle.get("last_weapon_attack",{})
    require(card.get("class_levels",{}).get("武僧",0)>=5,"震慑拳需要5级武僧")
    require(battle.get("active") and event.get("actor")==key and event.get("target")==target
            and event.get("hit") and event.get("melee_weapon") and event.get("round")==battle["round"]
            and event.get("index")==battle["index"] and not event.get("stunning_spent"),
            "震慑拳需要本次尚未用于震慑的近战武器命中")
    enemy=actor(state,target)
    require(enemy["status"] not in {"dead","escaped"},"震慑拳需要仍在场的目标")
    ki=card["resources"].get("气",{})
    require(ki.get("remaining",0)>0,"震慑拳需要1点气")
    ki["remaining"]-=1
    event["stunning_spent"]=True
    out.append(f"{card['name']}发动震慑拳，剩余 {ki['remaining']} 气。")
    dc=8+proficiency(card)+mod(card,"wis")
    passed,_=d20(state,out,enemy["name"]+"对震慑拳的体质豁免",save_bonus(state,target,"con"),dc,
                 actor_key=target,save_ability="con",context={"against_condition":"震慑"})
    if not passed:
        if spell_hits.immunity(enemy,"震慑"):
            out.append(enemy["name"]+"免疫震慑。")
        else:
            spell_hits.add(state,key,target,"震慑",key,"end",out,source="震慑拳")
            effects.stop_concentration(state,target,out)
            conditions.release_grapples(state)


def attack(state,op,out,*,opportunity=False,familiar_strike=False,command_die=None,legendary=False):
    attack_roll_start=len(state["rolls"])
    a=op.get("actor","hero"); b=op.get("target")
    require(not familiars.own(state,a) or familiar_strike,"普通魔宠不能攻击。")
    b=feat_support.redirect(state,a,b,out)
    op={**op,"target":b}
    if command_die:op["_commanded"]=True
    if is_lost(state) and state["combat"].get("kennel"):
        import adventure_kennel
        adventure_kennel.combat_attack(state,a,b)
    me,foe=actor(state,a),actor(state,b)
    if op.get("weapon")=="徒手打击" and not any(row["name"]=="徒手打击" for row in me.get("attacks",[])):
        op={**op,"weapon":"徒手"}
    if is_lost(state) and me.get("adventure_site")=="cragmaw-overpass" and op.get("weapon")=="标枪" and op.get("thrown"):
        require(me.get("inventory",{}).get("标枪",0)>0,"哨兵目前没有已登记可投掷的标枪。")
        me["inventory"]["标枪"]-=1
    if op.get("precision"):precision.available(me)
    require(not feat_support.rider_of(state,a),"受控坐骑只能疾走、撤离或闪避，不能发动攻击")
    require(not effects.effect_names(me)&(effects.INCAPACITATED|{"加速倦怠"}),"当前不能发动攻击")
    require(me["status"]=="alive" and foe["status"] not in {"dead","escaped"},"攻击者或目标无效")
    conditions.check_hostility(state,a,[b])
    if state["combat"].get("social_reprisals",{}).get(a)==b:state["combat"]["social_reprisals"].pop(a)
    if not hiding.guessed_wrong(state,a,b,op):social_magic.harmed(state,a,[b],out)
    adv=integer(op.get("advantage",0),-1,1,"优势")
    budget=turn_budget(state,a)
    require(not budget or b in state["combat"]["budgets"],"目标未加入本次战斗")
    using=op.get("action","action")
    require(using!="reaction" or opportunity or familiar_strike or command_die or op.get("maneuver")==maneuvers.RIPOSTE and maneuvers.riposte_trigger(state,a,b) or feat_rules.counter_attack(state,a,b,op),"反应攻击须有移动、邻近攻击或施法的真实触发")
    bonus_mode=""
    if using=="bonus" and a in state["party"]:
        bonus_mode=feat_rules.bonus_attack(state,a,op.get("weapon") or me["hands"]["main"] or "徒手",op)
    if using=="flurry":
        require(budget and beasts.on_turn(state,a) and me.get("class_levels",{}).get("武僧",0)>=2,
                "疾风连击需要至少2级武僧并在本人回合使用")
        require(op.get("weapon","徒手")=="徒手" and not op.get("thrown"),"疾风连击只能发动徒手打击")
        op={**op,"weapon":"徒手"}
        if not budget.pop("flurry_second",False):
            require(budget.pop("flurry_ready",False),"疾风连击须紧接本回合的攻击动作")
            ki=me.get("resources",{}).get("气",{})
            require(ki.get("remaining",0)>0,"疾风连击需要1点气")
            spend(state,a,"bonus")
            ki["remaining"]-=1
            budget["attacks"]=0
            budget["flurry_second"]=True
            out.append(f"{me['name']}使用疾风连击，剩余 {ki['remaining']} 气。")
    elif not legendary:
        op=spend_attack(state,a,op)
    reach=5; long_range=5; dmg_type=""; use_strength=False; magical=False; enchanted_ability=None
    weapon=op.get("weapon")
    can_reroll_low=False
    traits=""
    natural=bool(forms.active(me) and not (forms.wild(me) and weapon and weapon in me.get("hands",{}).values()))
    if a in state["enemies"] or beasts.owner_of(state,a) or familiar_strike or natural:
        actions=[act for act in me.get("attacks",[]) if act["name"] not in me.get("disarmed_weapons",[]) or me.get("inventory",{}).get(act["name"],0)>0]
        choice=next((v for v in actions if not weapon or weapon==v["name"]),None)
        require(choice is not None,"请查阅怪物动作，特殊动作使用有来源的 ruling")
        bonus,expr=choice["attack_bonus"],choice["damage"]
        weapon=choice["name"];traits=choice.get("text") or me.get("stat_traits",{}).get(weapon) or forms.attack_detail(me.get("species"),weapon)
        printed_type=re.search(statblocks.DAMAGE+r"(?:伤害|damage)",traits or "")
        dmg_type=printed_type[1] if printed_type else next((t for t in ("钝击","挥砍","穿刺","火焰","寒冷","闪电","强酸","雷鸣","力场") if t in traits),weapon_data(weapon).get("type",""))
        magical="魔法武器" in traits or bool(me.get("magic_weapons"))
        tag=re.search(r"射程\s*(\d+)\s*/\s*(\d+)",traits)
        printed=re.search(r"触及\s*(\d+)",traits)
        if printed and (not tag or not op.get("thrown") and distance(state,a,b)<=int(printed[1])):
            reach=long_range=int(printed[1])
        elif tag: reach,long_range=map(int,tag.groups())
        elif ranged_limit:=re.search(r"射程\s*(\d+)(?:英)?尺",traits):reach=long_range=int(ranged_limit[1])
        elif any(s in weapon for s in ("弓","弩","标枪","飞镖")): reach,long_range=(30,120) if "标枪" in weapon else (80,320)
        else: reach=long_range=choice.get("reach",5)
    else:
        weapons=tables()[1]
        held=me.get("hands",{})
        weapon=weapon or held.get("main") or "徒手"
        altered=None
        if weapon=="天生武器":
            altered=next((e for e in me.get("effects",[]) if e.get("source")=="变身术" and e["name"]=="天生武器"),None)
            require(altered is not None,"当前没有变身术赋予的天生武器。")
            weapon="徒手"
        if weapon!="徒手" and weapon not in held.values():
            budget=turn_budget(state,a)
            require(not budget or not budget.get("drawn"),"本回合已进行过物品交互")
            require(not budget or not held.get("main"),"战斗中请先用 equip 更换持握武器")
            build.equip_hands(me,{"main":weapon})
            held=me["hands"]
            if budget: budget["drawn"]=True
        if weapon=="徒手":
            expr="1d4" if "斗殴高手" in me.get("feats",[]) else "1"; dmg_type="钝击";stat=mod(me,"str");use_strength=True; bonus=stat+proficiency(me)
            magical=me["class_levels"].get("武僧",0)>=6
            if feat_rules.martial_arts(me):
                if op.get("martial_die") is not False:expr=f"1d{feat_rules.martial_die(me)}"
                use_strength=barbarian_attacks.select_ability(me,op,("str","dex"))=="str"
                stat=mod(me,"str" if use_strength else "dex"); bonus=stat+proficiency(me)
            if altered:
                expr="1d6" if expr in {"1","1d4"} else expr
                dmg_type=altered["damage_type"]
                bonus+=1
                stat+=1
                magical=True
        else:
            w=weapon_data(weapon,me);require(w and me["inventory"].get(weapon,0)>0,"没有可用的该武器")
            magical=bool(w["bonus"] or w.get("magical"))
            dmg_type=w.get("type",""); traits=w["traits"]; expr=w["dice"]; ranged="远程" in w["category"]
            martial=feat_rules.martial_arts(me) and feat_rules.monk_weapon(weapon)
            choices=("str","dex") if "灵巧" in traits or martial else ("dex",) if ranged else ("str",)
            attack_stat=barbarian_attacks.select_ability(me,op,choices)
            stat=mod(me,attack_stat)
            use_strength=attack_stat=="str"
            enchanted_ability=shillelagh.for_attack(me,weapon,op,bonus_mode=="双武器战斗")
            if enchanted_ability:
                stat=mod(me,enchanted_ability);use_strength=enchanted_ability=="str";magical=True
            bonus=w["bonus"]+stat+proficiency(me)*int(weapon_proficient(me,w["base"],w["category"]))
            styles=build.fighting_styles(me)
            if bonus_mode=="双武器战斗" and "双武器战斗" not in styles:stat=min(0,stat)
            stat+=w["bonus"]
            if "箭术" in styles and ranged: bonus+=2
            other=held.get("off") if held.get("main")==weapon else held.get("main")
            both_hands="双手" in traits or bool(op.get("two_handed"))
            if both_hands:
                require(not other,"用这把武器双手攻击前需要腾出另一只手。")
                if "双手" not in traits:
                    versatile=re.search(r"两用[（(](\d+d\d+)",traits)
                    require(versatile and not ranged and not op.get("thrown"),"两用武器的双手伤害骰适用于近战攻击。")
                    expr=versatile[1]
            if enchanted_ability:expr="1d8"
            if martial and op.get("martial_die") is not False:
                sides=feat_rules.martial_die(me)
                if op.get("martial_die") is True or (re.fullmatch(r"1d\d+",expr) and sides>int(expr[2:])):
                    expr=f"1d{sides}"
            can_reroll_low=both_hands and not ranged and not op.get("thrown") and "巨武器战斗" in styles and ("双手" in traits or "两用" in traits)
            if "对决" in styles and not ranged and not both_hands and not weapon_data(other): stat+=2
            if "触及" in traits: reach=long_range=10
            if ranged or op.get("thrown"):
                tag=re.search(r"射程\s*(\d+)\s*/\s*(\d+)",traits)
                require(tag,"这把武器没有投掷射程")
                reach,long_range=map(int,tag.groups())
                if "弹药" in traits and "双手" not in traits:
                    require(not all(held.values()),"为单手弹药武器装入弹药需要空闲的另一只手")
                if budget and "装填" in traits:
                    load_key="loading_"+op.get("action","action")
                    expert="强弩专家" in me["feats"] and "弩" in w["base"] and weapon_proficient(me,w["base"],w["category"])
                    require(expert or weapon not in budget.get(load_key,[]),"具有装填属性的武器在同一动作中只能射击一次")
                    budget.setdefault(load_key,[]).append(weapon)
                ammo=({"吹箭筒":"吹矢","投石索":"投石索弹丸"}.get(w["base"]) or ("弩矢" if "弩" in w["base"] else "箭")) if "弹药" in traits else weapon
                require(me["inventory"].get(ammo,0)>0,"所需弹药已用尽")
                if ammo==weapon:
                    hand="off" if held.get("main")!=weapon or (bonus_mode=="双武器战斗" and held.get("off")==weapon) else "main"
                    bond=weapon_bond.grips(state,me).get(hand) if state.get("bond_weapons") else None
                    loc=state.get("scene_location","")
                    row={"item":weapon,"quantity":1,"location":loc,"position":state["combat"].get("positions",{}).get(b),"owner":me["name"]}
                    state.setdefault("ground_items",[]).append(row)
                    exploration_magic.dropped(state,a,weapon,row)
                    if bond:weapon_bond.dropped(state,me,row,[bond])
                    divination.transfer(state,me["id"],loc,weapon)
                    build.equip_hands(me,{hand:""})
                me["inventory"][ammo]-=1
                if "弹药" in traits and state["combat"].get("active") and a in state["party"]:
                    spent=state["combat"].setdefault("spent_ammo",{}).setdefault(me["id"],{})
                    spent[ammo]=spent.get(ammo,0)+1
                    site=state.setdefault("battlefield_ammo",{}).setdefault(state.get("scene_location",""),{})
                    stock=site.setdefault(me["id"],{})
                    stock[ammo]=stock.get(ammo,0)+int(spent[ammo]%2==0)
                source=f"{weapon}射击消耗" if "弹药" in traits else "投掷武器"
                me.setdefault("inventory_history",[]).append({"item":ammo,"quantity":-1,"source":source})
        if bonus_mode=="长柄武器大师":expr="1d4";dmg_type="钝击"
        if bonus_mode=="冲锋手" and abs((budget or {}).get("last_move",0))>=10:stat+=5
        if long_range<=10 and use_strength and rage.benefits(me):
            stat+=rage.damage_bonus(me)
        if re.fullmatch(r"\d+",expr): expr=str(max(0,int(expr)+stat))
        else: expr+=f"{stat:+}"
    reroll_low=op.get("great_weapon_reroll",False)
    require((isinstance(reroll_low,bool) or reroll_low=="ask") and (not reroll_low or can_reroll_low),"巨武器战斗重掷须有该风格，并双手持用双手或两用近战武器。")
    dist=hiding.attack_distance(state,a,b,op)
    bonus_reach=maneuvers.prepare(state,op,long_range<=10,reach,out)
    require(dist<=long_range+bonus_reach,f"目标在{dist}尺外，超过{weapon}范围")
    if using=="reaction" and not command_die:require(long_range<=10,"此反应只可进行近战攻击")
    require(not op.get("nonlethal") or long_range<=10,"只有近战攻击可令目标昏迷")
    fighter=me.get("class_levels",{}).get("战士",0);critical_at=(18 if fighter>=15 else 19) if me.get("subclasses",{}).get("战士")=="勇士" else 20
    import rules_combat
    to_hit,power=rules_combat.adjustments(state,op,weapon,adv);bonus+=to_hit
    before=foe["hp"];critical=False
    start_roll=len(state["rolls"])
    if natural:use_strength=barbarian_attacks.printed_ability(me,expr,traits,long_range==reach)=="str"
    hit,face=d20(state,out,f"{me['name']}以{weapon}攻击{foe['name']}",bonus,foe["ac"],adv,attack=True,critical_at=critical_at,actor_key=a,target_key=b,strength_melee=use_strength and long_range<=10,ability=enchanted_ability or ("str" if use_strength else "dex"),disadvantage=dist>reach+bonus_reach and "神射手" not in me.get("feats",[]),context={**op,"ranged_attack":long_range>10},superiority=op if op.get("precision") else None)
    attack_roll=state["rolls"][-1] if op.get("maneuver")==maneuvers.SWEEP and len(state["rolls"])>start_roll else None
    if me.get("species") and weapon_data(weapon):
        if op.get("thrown") or long_range>10 and "投掷" in weapon_data(weapon)["traits"]:me.pop("last_held_weapon",None)
        else:me["last_held_weapon"]=weapon
    if hit:
        melee=long_range<=10
        if a in state["enemies"] or beasts.owner_of(state,a) or familiar_strike or natural:
            melee=bool(printed and reach==long_range and "近战" in traits) if traits else long_range<=10
        frost=vigor.frost(foe) if melee else 0
        actual_adv=next((row["advantage"] for row in reversed(state["rolls"]) if "advantage" in row),adv)
        critical=face>=critical_at or conditions.critical_near(state,a,b)
        if expr=="—":
            foe.setdefault("conditions",[]).append("束缚")
            require(op.get("maneuver")!=maneuvers.SWEEP,"这次攻击没有可传递给横扫目标的伤害类型。")
            maneuvers.on_hit(state,op,critical,out,has_damage=False)
            maneuvers.apply_hit(state,op,attack_roll,face,critical_at,dmg_type,magical,out)
            if hexes.effective(state,b)==a:harm(state,b,0,out,a,critical,attack_hit=True)
        else:
            damage_label=f"天生武器（{dmg_type}）" if op.get("weapon")=="天生武器" and weapon=="徒手" else weapon
            melee_weapon=melee and "法术攻击" not in traits
            amount=barbarian_attacks.weapon_damage(state,me,op,expr,out,damage_label,critical,melee_weapon)
            spec=book_actions.equipment(weapon) if a in state["party"] and weapon not in tables()[1] else {}
            if spec and (not spec["need"] or weapon in me.get("attuned",[])):
                creature=spell_hits.current_creature_type(foe)
                if creature=="亡灵":creature="不死生物"
                if creature==spec["maximum"]:
                    die=re.fullmatch(r"(\d+)d(\d+)([+-]\d+)?",expr)
                    if die:amount=int(die[1])*int(die[2])*(2 if critical else 1)+int(die[3] or 0)
                if spec["extra"] and creature==spec["extra"][0] and (not spec["lit_only"] or me.get("lit_weapon")==weapon):
                    _,dice_expr,kind=spec["extra"]
                    harm(state,b,damage_roll(state,dice_expr,out,weapon,critical),out,a,damage_type=kind)
            amount+=maneuvers.on_hit(state,op,critical,out)
            if command_die:amount+=damage_roll(state,f"1d{command_die}",out,"指挥官奇袭卓越骰",critical)
            amount+=power+rules_combat.physical_riders(state,op,weapon,actual_adv,critical,out)
            amount+=dmg_options.hate_bonus(state,a,long_range<=10 and weapon!="徒手")
            is_weapon_attack=not (a in state["enemies"] or natural or beasts.owner_of(state,a) or familiar_strike) or "法术攻击" not in traits
            hit_token=_weapon_hit.set({"actors":(a,b),"remainder":0})
            try:
                rider=me.get("stat_traits",{}).get(weapon,"")
                if re.search(r"专注(?:状态)?.{0,5}(?:打破|中断)",rider):effects.stop_concentration(state,b,out)
                harm(state,b,amount,out,a,critical,op.get("nonlethal",False),damage_type=dmg_type,nonmagical_weapon=not magical and is_weapon_attack,weapon_name=weapon,attack_hit=True,melee_hit=melee,weapon_attack=is_weapon_attack,attack_roll_start=attack_roll_start)
                maneuvers.apply_hit(state,op,attack_roll,face,critical_at,dmg_type,magical,out)
                if a in state["enemies"] and weapon in me.get("stat_traits",{}):
                    monster_rider(state,a,b,me["stat_traits"][weapon],critical,out)
                elif natural and forms.active(me) or beasts.owner_of(state,a):forms.after_natural_hit(state,a,b,choice,out)
                if familiar_strike:familiars.after_strike(state,a,b,choice,out)
                dmg_options.after_weapon_hit(state,op,long_range<=10,weapon,critical,out)
                rules_combat.radiant_rider(state,op,weapon,out,critical)
            finally:
                _weapon_hit.reset(hit_token)
        vigor.retaliate(state,a,b,frost,out)
    feat_rules.after_attack(state,a,b,weapon,op.get("action","action"),long_range<=10,critical,before>0 and foe["hp"]==0,out)
    if budget and me.get("class_levels",{}).get("武僧",0)>=2 and op.get("action","action") in {"action","haste"}:
        budget["flurry_ready"]=True
    if budget:state["combat"]["reaction_event"]={"kind":"attack","actor":a,"target":b,"hit":hit,"melee":long_range<=10}
    state["combat"]["last_weapon_attack"]={"actor":a,"target":b,"hit":hit,"critical":critical,"weapon":weapon,
                                        "melee_weapon":bool(hit and melee and "法术攻击" not in traits),
                                        "round":state["combat"].get("round"),"index":state["combat"].get("index"),"at":state["minutes"]}
    if hit and op.get("stunning_strike") is True and foe["status"] not in {"dead","escaped"}:
        stunning_strike(state,a,b,out)
    if budget and beasts.owner_of(state,a) and beasts.on_turn(state,a):budget["attacked"]=True
    if not hit and long_range<=10:maneuvers.prepared_riposte(state,a,b,out)
    return hit


def monster_rider(state,key,target,text,critical,out):
    victim=actor(state,target)
    if victim["status"]=="dead":return
    extra=re.search(r"(?:加上|外加)(?:\d+点?\()?\s*(\d+d\d+)\)?点?(\w{2})(?:伤害|damage)",re.sub(r"\s+","",text))
    if extra:harm(state,target,damage_roll(state,extra[1],out,extra[2],critical),out,key,damage_type=extra[2])
    check=re.search(r"DC\s*(\d+)的(力量|敏捷|体质|感知)豁免",text)
    if not check or not any(word in text for word in ("击倒地","击倒在地","麻痹状态","震慑状态","中毒状态","豁免失败则受到")):return
    if "不是精灵" in text and victim.get("race") in {"木精灵","高等精灵","卓尔","精灵"}:return
    if "不是不死生物" in text and spell_hits.current_creature_type(victim) in {"亡灵","不死生物"}:return
    dc=int(check[1]);stat={"体质":"con","力量":"str","敏捷":"dex","感知":"wis"}[check[2]]
    passed=d20(state,out,"抵抗附带效果",save_bonus(state,target,stat),dc,actor_key=target,save_ability=stat)[0]
    damage=re.search(r"豁免失败则受到\d+\((\d+d\d+)\)点(\w{2})伤害",text)
    if damage:
        amount=damage_roll(state,damage[1],out,damage[2])
        harm(state,target,amount if not passed else amount//2 if "伤害减半" in text else 0,out,key,damage_type=damage[2])
    elif not passed and "倒地" in text:conditions.apply_condition(state,target,"倒地",{},out)
    elif not passed and (m:=re.search(r"陷入(\d+)分钟的(麻痹|震慑|中毒)状态",text)):
        before=len(victim["effects"])
        conditions.apply_condition(state,target,m[2],{"minutes":int(m[1]),"origin":key},out)
        if len(victim["effects"])>before and "回合结束时再次" in text:victim["effects"][-1]["monster_repeat_save"]=[stat,dc]


def multiattack_combo(unit,option=1):
    return statblocks.combo(unit,integer(option,1,9,"组合编号"))


def monster_action(state,op,out):
    key=op.get("actor");unit=actor(state,key);name=op.get("name");target=op.get("target")
    require(key in state["enemies"] and state["combat"].get("active"),"需由参战怪物使用数据块动作")
    if name=="多重攻击":
        combo=multiattack_combo(unit,op.get("option",1))
        require(combo,"数据块未明确此组合")
        targets=op.get("targets",[target]*len(combo))
        require(isinstance(targets,list) and len(targets)==len(combo),"须为组合中的每次攻击指定目标")
        spend(state,key,"action")
        budget=turn_budget(state,key)
        for index,(weapon,target) in enumerate(zip(combo,targets)):
            if actor(state,target)["status"]=="dead":continue
            budget["attacks"]=1
            penalty=index==1 and "第二次攻击具有劣势" in unit["stat_traits"]["多重攻击"]
            attack(state,{"actor":key,"target":target,"weapon":weapon,"advantage":-int(penalty)},out)
        return
    spec=unit.get("charged_actions",{}).get(name)
    if spec is None:
        body=unit.get("stat_traits",{}).get(name,"")
        require(name in unit.get("save_actions",{}) and statblocks.save_profile(body),"没有此豁免动作")
        spend(state,key,"action")
        statblocks.resolve_save_action(state,key,name,body,op,out)
        return
    require(name not in unit.get("spent_actions",[]),"该动作尚未充能")
    pos=state["combat"]["positions"]
    target=target or next(iter(op.get("targets") or []),None)
    require(target in pos and target!=key,"须指定参战目标")
    body=spec["text"];spend(state,key,"action");unit.setdefault("spent_actions",[]).append(name)
    if "选择以下选项之一" in body:
        choices=unit.get("charge_options",{}).get(name,{})
        selection=op.get("option") or next(iter(choices),None)
        require(selection in choices,"请选择充能动作中的一项")
        body=choices[selection]
    if statblocks.resolve_save_action(state,key,name,body,op,out):return
    shot=re.search(r"命中\s*([+-]\d+).*?射程\s*(\d+)/(\d+)",body)
    require(shot and "束缚" in body and distance(state,key,target)<=int(shot[3]),"无法按数据块结算此动作")
    if d20(state,out,name,int(shot[1]),actor(state,target)["ac"],attack=True,actor_key=key,target_key=target,disadvantage=distance(state,key,target)>int(shot[2]))[0]:
        conditions.apply_condition(state,target,"束缚",{"source":unit["source"],"origin":key},out)


def start_combat(state,op,out):
    ids=names(op.get("actors"),"参战者")
    ids=list(ids)
    for uid,pet in familiars.units(state).items():
        pet.pop("orders",None)
        if pet["owner"] in ids and uid not in ids and pet["presence"]=="present" and pet.get("location")==state.get("scene_location","") and familiars.point(state,uid) is not None:ids.append(uid)
    for key in ids[:]:
        if owner:=beasts.owner_of(state,key):
            if owner in ids:ids.remove(key)
    controlled_mounts={}
    for key in ids[:]:
        rider=actor(state,key);mount=feat_support.active_mount(state,rider)
        if mount:
            controlled_mounts[rider["mounted_on"]]=key
            if rider["mounted_on"] not in ids:ids.append(rider["mounted_on"])
    require(not state["combat"].get("active"),"战斗已开始")
    require(any(k in state["party"] for k in ids) and any(k in state["enemies"] and not actor(state,k).get("allied_mount") for k in ids),"须有敌我双方")
    pos=op.get("positions",{})
    require(isinstance(pos,dict),"positions 应为对象")
    order=[]
    for key in ids:
        unit=actor(state,key); require(unit["status"]=="alive","参战者已失能")
        if key in controlled_mounts:continue
        initiative_key=beasts.owner_of(state,key) or key
        card=actor(state,initiative_key)
        feral=barbarian_instinct.level(card)>=7
        adv,extra=effects.roll_adjustments(state,initiative_key,None,False,None,int(feral),False,"dex",False,op)
        faces=[dice(20) for _ in range(1+int(bool(adv)))]
        value=min(faces) if adv<0 else max(faces)
        from knowledge_domain import check_bonus
        training=check_bonus(card,"dex",None,None,False)
        bonus=mod(card,"dex")+training+5*int("警觉" in card.get("feats",[]))+sum(v for _,v in extra)
        label="（野性直觉）" if feral else ""
        if conditions.fatigue(card)>=1:
            label+="（力竭使先攻检定具有劣势"+("，与优势抵消" if adv==0 else "")+"）"
        if "警觉" in card.get("feats",[]):label+="（警觉 +5）"
        if mobility.champion(card):label+=f"（含运动健将 +{training}）"
        companion=unit.get("beast_companion")
        if unit.get("mounted_on") in controlled_mounts:
            label+=f"（坐骑{actor(state,unit['mounted_on'])['name']}共用骑手先攻）"
        if companion and companion["status"]=="alive":
            label+=f"（{companion['name']}随行，共用此次先攻）"
        record(state,out,f"{unit['name']} 先攻：{faces} {bonus:+} = {value+bonus}{label}",faces,total=value+bonus,advantage=adv,
               **({"instinct_ref":barbarian_instinct.FERAL} if feral else {}))
        precision.initiative(unit,out)
        for job,resource,amount,feature,source,field in (
                ("吟游诗人","诗人激励",1,"先发激励",bardic.SUPERIOR_SOURCE,"superior_inspiration_source"),
                ("武僧","气",4,"超凡入圣","phb:r79-879","perfect_self_source")):
            pool=unit.get("resources",{}).get(resource)
            if unit.get("class_levels",{}).get(job,0)>=20 and pool and pool["remaining"]==0:
                pool["remaining"]=amount
                state["rolls"][-1][field]=source
                out.append(f"{unit['name']}的{feature}恢复 {amount} {'点' if resource=='气' else '次'}{resource}。")
        order.append((value+bonus,card["abilities"]["dex"],key))
    initiatives={k:total for total,_,k in order}
    order=[v[2] for v in sorted(order,reverse=True)]
    for mount,rider in controlled_mounts.items():
        initiatives[mount]=initiatives[rider]
        order.insert(order.index(rider)+1,mount)
    scene_positions=state.get("scene_positions",{}).get(state.get("scene_location",""),{})
    positions={}
    for key in ids:
        point=pos.get(key,scene_positions.get(key,0 if key in state["party"] else 5))
        if isinstance(point,(list,tuple)):
            point=exploration_magic.location_point(point)
            require(not isinstance(point,list),f"{actor(state,key)['name']}偏离当前战线，请依据现场明确开战位置（沿战线的尺数）。")
        positions[key]=integer(point,-10000,10000,"位置")
    state["combat"]={"active":True,"round":1,"actors":ids,"order":order,"index":0,
          "positions":positions,
          "budgets":{k:budget_for(actor(state,k)) for k in ids}}
    beasts.attach(state,pos)
    for key,pet in beasts.units(state).items():
        if key in state["combat"]["actors"] and pet["owner"] in initiatives:
            initiatives[key]=initiatives[pet["owner"]]
    state["combat"]["initiative_totals"]=initiatives
    surprised=op.get("surprised",[])
    positions=state["combat"]["positions"]
    for mount,rider in controlled_mounts.items():
        if rider in pos and mount in pos:
            require(positions[rider]==positions[mount],"骑乘中的骑手与坐骑应在同一位置")
        use_mount=rider not in pos and (mount in pos or rider not in scene_positions and mount in scene_positions)
        positions[mount]=positions[rider]=positions[mount if use_mount else rider]
    require(isinstance(surprised,list) and all(k in ids for k in surprised),"突袭对象须为本次参战生物")
    for k in dict.fromkeys(surprised):
        card=actor(state,k)
        if "警觉" in card.get("feats",[]) and "昏迷" not in effects.effect_names(card):
            out.append(f"{card['name']}因警觉而免于突袭。");continue
        state["combat"].setdefault("surprised",[]).append(k)
        state["combat"]["budgets"][k].update(action=0,bonus=0,reaction=0,feet=0,haste=0)
    out.append(f"轮到{actor(state,order[0])['name']}。")
    if order[0]=="hero" and barbarian_instinct.can_open(state,order[0]):out.append(barbarian_instinct.CHOICE)
    familiars.tick(state,order[0])
    hexes.turn(state)
    web.turn_start(state,order[0],out)
    blade_wall_trigger(state,order[0],out)
    tactical_cantrips.start_turn(state,order[0])
    survivor_start(actor(state,order[0]),out)
    if not beasts.owner_of(state,order[0]):vigor.turn_start(state,order[0])
    if beasts.owner_of(state,order[0]):next_turn(state,out)



def class_features(card):
    from library import class_rows
    rows=class_rows(card["class"])
    card["features"]=rows[:card["level"]]
    job,n=card["class"],card["level"]
    r={}
    if job=="战士": r["回气"]=(1,"short")
    if job=="战士" and n>=2: r["动作如潮"]=(1+int(n>=17),"short")
    if job=="牧师" and n>=2: r["引导神力"]=(1+int(n>=6)+int(n>=18),"short")
    if job=="德鲁伊" and n>=2: r["荒野形态"]=(2,"short")
    if job=="法师": r["奥术回想"]=(1,"long")
    if job=="邪术师" and n>=20:r["魔能掌控"]=(1,"long")
    if job=="圣武士":
        r["圣疗"]=(5*n,"long"); r["神圣感知"]=(max(0,1+mod(card,"cha")),"long")
        if n>=3: r["引导神力"]=(1,"short")
    if job=="武僧" and n>=2: r["气"]=(n,"short")
    if job=="术士" and n>=2: r["术法点"]=(n,"long")
    if job=="野蛮人": r["狂暴"]=(2+int(n>=3)+int(n>=6)+int(n>=12)+int(n>=17) if n<20 else 0,"long")
    if job=="吟游诗人": r["诗人激励"]=(max(1,mod(card,"cha")),"long" if n<5 else "short")
    for name,(cap,rest) in r.items():
        previous=card["resources"].get(name,{})
        used=previous.get("max",0)-previous.get("remaining",0)
        card["resources"][name]={"max":cap,"remaining":max(0,cap-used),"rest":rest}
        if name=="狂暴" and n==20:card["resources"][name]["unlimited"]=True


def duration_minutes(s):
    m=re.search(r"(\d+)\s*(轮|分钟|小时|天)",s or "")
    return float(m[1])*{"轮":0.1,"分钟":1,"小时":60,"天":1440}[m[2]] if m else 0


def casting_minutes(timing,ritual):
    base=duration_minutes(timing)
    if ritual:return 10+(base or (.1 if "动作" in timing else 0))
    return base


def material(card, name, cost):
    require(isinstance(name,str) and card["inventory"].get(name,0)>0,"缺少所需材料")
    require(mixed_materials.worth_at_least(name,cost),f"材料须已入账并注明价值至少 {cost} gp")


def spend_subtle(c):
    pool=c.get("resources",{}).get("术法点",{})
    require(pool.get("remaining",0)>=1,"精妙法术需要1术法点。")
    pool["remaining"]-=1


def check_spell_components(c,owner,meta,item, racial=False, *, consume=False,spell=None,materials=None,subtle=False):
    if owner=="精通次级幻影":owner,racial="法师",False
    if c["armor"]:
        training=build.armor_category(c["armor"])
        require(training in c["armor_training"],"穿戴无熟练项护甲不能施法")
    require(not c["shield"] or "盾牌" in c["armor_training"],"使用无熟练项盾牌不能施法")
    comp=meta.get("components","")
    priced=re.search(r"(\d[\d,]*)\s*(?:gp|金币)",comp,re.I)
    expend=any(s in comp for s in ("耗材","消耗","烧尽"))
    comp=wild_shape.components(c,owner,comp,priced,expend)
    if subtle:
        require("精妙法术" in c.get("choices",{}).get("超魔法",[]),"施法者尚未习得精妙法术。")
        comp=re.sub(r"[VS]", "", comp, flags=re.I)
    require("V" not in comp.upper() or "沉默" not in conditions.all_names(c),"沉默中无法提供这个法术的言语成分。")
    main,off=c["hands"]["main"],c["hands"]["off"]
    if spell==restoration.GREATER:
        powders=[name for name,count in c["inventory"].items() if count>0 and "钻石" in name and "粉" in name and mixed_materials.worth_at_least(name,100)]
        if item is None and len(powders)==1:item=powders[0]
        require(item in powders,"请在 cast.item 指定背包中价值至少100gp的钻石粉名称")
    if owner=="仪式施法者":
        require(c["inventory"].get("仪式书",0)>0,"仪式施法者须持书施法")
        if "仪式书" not in (main,off):
            require(not main or not off,"手上没有空位持仪式书；请先腾出一只手")
            if not main:main="仪式书"
            else:off="仪式书"
        # The feat grants ritual casting, without waiving material components.
        racial=False
    allowed_focus=CLASS_FOCI.get(owner,set())
    if spell==shillelagh.NAME and owner=="书之魔契":
        allowed_focus=ARCANE_FOCI
    if main and off:
        symbol="圣徽" in allowed_focus and c["shield"] and c["inventory"].get("圣徽",0)
        has_material="M" in comp.upper()
        held_material=has_material and item in (main,off) and item in c["inventory"] and (
            priced or expend or item in comp or spell==message_spell.NAME and item in message_spell.WIRES
            or any(re.fullmatch(spell_material_story.material_pattern(n),item) for n in spell_material_story.ingredients(comp)))
        focus_in_hand=not priced and not expend and (symbol or "材料包" in (main,off) or main in allowed_focus or off in allowed_focus)
        if has_material and (not racial or spell in {exploration_magic.dancing.NAME,message_spell.NAME}):
            require(held_material or focus_in_hand,"手上没有空位取用施法材料；请先收起手中物品或持握可用法器")
        if "S" in comp.upper() and "战地施法者" not in c["feats"]:
            require(has_material and (held_material or focus_in_hand),"手上没有空位完成法术姿势；先收起武器")
    if "M" in comp.upper() and spell==shillelagh.NAME:
        if consume and not materials:
            item=spell_material_story.actual(c,spell,"M（槲寄生、三叶草叶子）",item,allowed_focus)
        shillelagh.materials(c,owner,item,allowed_focus,materials)
    elif "M" in comp.upper() and not priced and expend:
        require(isinstance(item,str) and c["inventory"].get(item,0)>0 and any(v in item and v in comp for v in ("圣水","粉末")),"此材料会消耗，请指定实际持有的圣水或银铁粉末")
        if consume:mixed_materials.spend(c,spell,item,1)
    elif "M" in comp.upper() and not priced and (not racial or spell in {exploration_magic.dancing.NAME,message_spell.NAME}):
        focus={"材料包"}|allowed_focus
        if spell==exploration_magic.dancing.NAME and not item:
            item=next((n for n in ("磷","光榆木","萤火虫") if c["inventory"].get(n,0)>0),None)
        if consume:
            item=spell_material_story.actual(c,spell,comp,item,allowed_focus)
        if item and (item in comp or any(re.fullmatch(spell_material_story.material_pattern(n),item) for n in spell_material_story.ingredients(comp))): focus.add(item)
        require(any(c["inventory"].get(it,0)>0 for it in focus),"缺少法术材料或施法法器")
    if spell==divination.IDENTIFY:
        divination.identify_material(c,item,materials,allowed_focus)
    elif spell in mixed_materials.MIXED:
        mixed_materials.apply(c,spell,materials,consume)
    elif spell==restoration.GREATER:
        if consume:mixed_materials.spend(c,spell,item,1)
    elif priced:
        material(c,item,int(priced[1].replace(",","")))
        require(any(v in comp and v in item for v in ("钻石","水晶","宝石","玛瑙","翡翠","锆石","珍珠","眼珠","金粉","银","香","镜","圣水","号角","雕像","塑像","杖","碗","袍","瓶","玉环","油","骨","龙鳞","草药","圣物箱","墨水","箱","模型","剑","短棒","金属","软膏","眼药膏","戒指","祭品","象征物")),"材料种类与条文不符")
        if consume and expend:mixed_materials.spend(c,spell,item,1)
    return item


def alter_self_option(c,key,op,out):
    option=op.get("option")
    require(option in ("改变外貌","水生适应","天生武器"),"请选择改变外貌、水生适应或天生武器。")
    fx={"name":option,"source":"变身术","caster_id":key,"concentration":True,"until":c["concentration_until"]}
    if option=="改变外貌":
        update_appearance(c,fx,op,out)
    elif option=="天生武器":
        damage_type=op.get("damage_type")
        require(damage_type in ("钝击","穿刺","挥砍"),"请选择天生武器的伤害类型。")
        fx["damage_type"]=damage_type
        fx["description"]=f"魔法徒手攻击，1d6 {damage_type}，攻击与伤害掷骰各 +1。"
        out.append(f"{c['name']}获得天生武器。{fx['description']}〔phb:r211-2515〕")
    else:
        out.append(f"{c['name']}可以在水下呼吸，游泳速度等于步行速度。〔phb:r211-2515〕")
    c["effects"]=[e for e in c.get("effects",[]) if not (e.get("source")=="变身术" and e.get("caster_id")==key)]
    c["effects"].append(fx)


def update_appearance(c,fx,op,out):
    appearance=op.get("appearance")
    require(isinstance(appearance,dict) and appearance and set(appearance)<=set(forms.APPEARANCE_FIELDS)
            and all(isinstance(v,str) and re.fullmatch(r"[一-鿿]{1,12}",v) for v in appearance.values()),
            "请选择外貌细节："+"、".join(forms.APPEARANCE_FIELDS))
    fx.setdefault("appearance",{}).update(appearance)
    fx["description"]="、".join(f"{field}为{value}" for field,value in fx["appearance"].items())
    out.append(f"{c['name']}改变外貌，{fx['description']}。〔phb:r211-2515〕")


def casting_restriction(card):
    if rage.active(card):return "狂暴持续期间无法施展法术。"
    if forms.active(card) and not forms.wild(card):return "变形术形态无法施法"
    return ""


_casting_magic=ContextVar("casting_magic",default=False)


def cast(state,op,out,**kwargs):
    token=_casting_magic.set(True)
    try:return _cast(state,op,out,**kwargs)
    finally:_casting_magic.reset(token)


def _cast(state,op,out,*,shield_trigger=False,opportunity=False,completed_prayer=False):
    from rules_catalog import spell_details
    import rules_spells
    key=op.get("actor","hero"); c=actor(state,key)
    if restriction:=casting_restriction(c):raise ValueError(restriction)
    npc=key in state["enemies"]
    require(not npc or op.get("spell") in c.get("monster_spells",{}),"怪物仅能施放数据块列出的法术")
    s=SPELL_ALIAS.get(op.get("spell"),op.get("spell"))
    for target in op.get("targets") or ([op["target"]] if op.get("target") else []):
        cover=op.get("cover")
        if isinstance(cover,dict):cover=cover.get(target)
        if isinstance(target,str) and target in effects.all_units(state) and target!=key and s not in {"火球术","粉碎音波","蛛网术","群体疗伤术","沉默术","剑刃护壁"}:
            origin=familiars.origin(key,op)
            spell_d4.clear_path(state,op,origin,target,divination.where(state,origin),divination.where(state,target))
            require(cover!="全掩护","全身掩护阻挡直接指定目标的法术")
    if s=="变身术":
        require(op.get("target") in (None,key) and op.get("targets",[]) in ([],[key]),
                "变身术的施法距离是自身，只能改变施法者的形态。")
    if s==shillelagh.NAME:op=shillelagh.normalize(c,key,op)
    if s in {aid.NAME,"人类定身术","怪物定身术"}:spell_d4.targets(op)
    op=divination.normalize(state,exploration_magic.normalize(state,op,key,s),key,s)
    if s==thoughts.NAME:
        require(not op.get("targets") and not opportunity,"侦测思想施放在自身上，只能集中注意于一个生物或搜索附近的思想。")
        if op.get("target") not in (None,key):op={**op,"mind_target":op.get("mind_target") or op["target"],"target":key}
    if op.get("ritual") and not op.get("spell_class") and not op.get("innate"):
        books=c.get("spellbooks",{})
        wizard=c.get("inventory",{}).get("法术书") and s in books.get("法师",{}).get("spells",[])
        other=next((j for j,b in books.items() if j in {"吟游诗人","牧师","德鲁伊"}
                    and (s in b.get("prepared",[]) or s in b.get("domain_spells",{}) or j=="吟游诗人" and s in b.get("spells",[]))),None)
        if wizard:op={**op,"spell_class":"法师"}
        elif other:op={**op,"spell_class":other}
        elif build.ritual_entry(c,s) or c.get("gift_spells",{}).get(s,{}).get("source")=="链之魔契":op={**op,"innate":True}
    device=book_actions.casting_item(c,op,s)
    if device:
        require(not op.get("ritual"),"物品施法不能仪式施放")
        level,ability,owner,book,gift=device["level"],device["ability"],op["item"],None,None
    elif npc:level,ability,owner,book,gift=c["monster_spells"][s],c["casting_ability"],"数据块",None,None
    else:level,ability,owner,book,gift=build.spell_context(c,op,s)
    if s=="护盾术" and not shield_trigger and not device:
        c["shield_policy"]=True
        out.append(f"{c['name']}将在下一次被攻击命中或成为魔法飞弹目标时尝试以反应施放护盾术。")
        return
    meta=spell_details().get(s,{})
    if s=="雷鸣波":
        affected,corner=rules_spells.thunderwave_targets(state,key,op)
        op={**op,"targets":affected,"cube_min":corner}
        op.pop("target",None)
    if s=="火球术" and "point" in op:
        point=exploration_magic.location_point(op["point"])
        origin=divination.where(state,key)
        require(origin is not None and exploration_magic.separation(origin,point)<=150,"火球术的爆心必须在施法者150尺内。")
        op=dict(op)
        op.pop("target",None)
        op["targets"]=[t for t in effects.all_units(state) if (p:=divination.where(state,t)) is not None
                       and exploration_magic.separation(p,point)<=20]
    if op.get("sculpt_targets"):
        require(images.has(c,"法术塑形") and "塑能" in meta.get("school","") and s in rules_spells.SAVE_DAMAGE,
                "法术塑形需要对应学派特性与可结算的塑能系豁免伤害法术。")
    if op.get("via_familiar"):op=dict(op)
    targets=op.get("targets") or ([op["target"]] if op.get("target") else [])
    if s=="魔法飞弹":
        require(isinstance(targets,list) and targets and all(isinstance(t,str) and t for t in targets),"每枚飞弹需有目标")
        here=divination.where(state,key)
        for t in dict.fromkeys(targets):
            require(actor(state,t).get("status") not in {"dead","escaped"} and web.place_of(state,t)==web.place_of(state,key),"飞弹目标必须仍在施法者所在的场景")
            spell_d4.clear_path(state,op,key,t,here,divination.where(state,t))
    if s=="防护善恶":
        recipient,=spell_d4.eligible(state,op,key,s,level)
        require(web.place_of(state,recipient)==web.place_of(state,key),"受护目标必须在施法者所在的场景")
        op={**op,"target":recipient}
    if s in {"治愈真言","疗伤术"}:
        require(isinstance(targets,list) and len(targets)==1 and isinstance(targets[0],str)
                and op.get("target",targets[0])==targets[0],s+"需要一个明确的目标")
        target=targets[0]
        op={**op,"target":target}
    if s in {"治愈真言","群体治愈真言","治疗祷言"}:
        require(isinstance(targets,list) and 1<=len(targets)<=6 and all(isinstance(t,str) for t in targets)
                and len(set(targets))==len(targets),"治疗需要一至六个不同的目标")
        here=exploration_magic.pos(state,key)
        for t in targets:
            require(actor(state,t).get("status")!="escaped" and web.place_of(state,t)==web.place_of(state,key),
                    "受治疗的目标必须仍在施法者所在的场景")
            spell_d4.clear_path(state,op,key,t,here,exploration_magic.pos(state,t))
    if s in {"圣火术","恶言相加","毒气喷溅","不谐低语","解离术"} or s=="枯萎术" and "plant" not in op:
        require(isinstance(targets,list) and len(targets)==1 and isinstance(targets[0],str) and op.get("target",targets[0])==targets[0],s+"需要一个明确的目标")
        op={**op,"target":targets[0]}
        here,there=divination.where(state,key),divination.where(state,targets[0])
        if s in {"毒气喷溅","枯萎术","不谐低语","解离术"}:
            require(here is not None and there is not None,"需要先确认施法者与目标的位置")
            reach=int(meta["distance"].split("尺")[0])
            require(exploration_magic.separation(here,there)<=reach,f"超出{s}的{reach}尺施法距离")
        spell_d4.clear_path(state,op,key,targets[0],here,there)
    if s=="动物信使":
        require(isinstance(targets,list) and len(targets)==1 and isinstance(targets[0],str)
                and op.get("target",targets[0])==targets[0],"动物信使需要一个明确的目标")
        target=targets[0]
        creature=actor(state,target)
        require(creature.get("status")=="alive" and spell_hits.current_creature_type(creature)=="野兽"
                and feat_support.size(creature)==feat_support.SIZE.index("微型"),"动物信使须指定活着的微型野兽")
        here,there=divination.where(state,key),divination.where(state,target)
        dist=exploration_magic.known_distance(here,there)
        require(dist is not None and dist<=30,"动物信使须在现场且距离不超过30尺")
        spell_d4.clear_path(state,op,key,target,here,there)
    if s=="酸液飞溅":
        require(isinstance(targets,list) and 1<=len(targets)<=2 and len(set(targets))==len(targets),"酸液飞溅需要一个或两个不同的目标")
        here=divination.where(state,key)
        points=[divination.where(state,t) for t in targets]
        require(here is not None and all(p is not None for p in points),"需要先确认施法者与目标的位置")
        require(len(points)==1 or exploration_magic.separation(*points)<=5,"酸液飞溅的两个目标必须相距不超过5尺")
        for t,point in zip(targets,points):
            require(exploration_magic.separation(here,point)<=60,"超出施法距离")
            spell_d4.clear_path(state,op,key,t,here,point)
    if s in {*rules_spells.SAVE_DAMAGE,*rules_spells.ROLL_ATTACK,*rules_spells.SAVE_CONDITIONS,"灾祸术","魔法飞弹","火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","曳光弹","致伤术","致病射线","圣火术"} or op.get("harmful"):conditions.check_hostility(state,key,targets)
    if s in {*rules_spells.SAVE_DAMAGE,*rules_spells.ROLL_ATTACK,"魔法飞弹","火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","曳光弹","致伤术","致病射线","圣火术"} or op.get("harmful"):social_magic.harmed(state,key,targets,out)
    if s in {"人类定身术","怪物定身术"} and targets:
        here=divination.where(state,key)
        points=[divination.where(state,t) for t in targets]
        require(here is not None and all(p is not None for p in points),"需要先确认定身术目标的位置")
        require(all(exploration_magic.separation(p,q)<=30 for i,p in enumerate(points) for q in points[:i]),
                "定身术的目标彼此不能超过30尺")
        for t,p in zip(targets,points):
            dist=exploration_magic.separation(here,p)
            require(dist<=int(meta["distance"].split("尺")[0]),"超出定身术施法距离")
            if s=="人类定身术":require(social_magic._humanoid(state,t),"人类定身术只能指定类人生物")
            spell_d4.clear_path(state,op,key,t,here,p)
    if (s in {"放逐术","动物信使","治愈真言","群体治愈真言","治疗祷言","变形术","圣火术","恶言相加","毒气喷溅","酸液飞溅","繁彩球","加速术","灾祸术","人类定身术","怪物定身术","魔法飞弹","枯萎术","解离术"} or op.get("requires_sight")) and targets:
        require(all(conditions.sees_unit(state,key,t,distance(state,key,t))
                    and not hiding.hidden_from(state,t,key)
                    and not exploration_magic.dancing.naturally_unseen(state,key,t)
                    for t in targets),"此法术需要看见目标")
    ritual=op.get("ritual",False)
    if ritual:
        require("仪式" in meta.get("school","") and (owner in {"法师","吟游诗人","德鲁伊","牧师","仪式施法者"} or s==familiars.NAME and owner=="链之魔契"),"无法仪式施法")
        if owner=="法师":require(c["inventory"].get("法术书",0)>0,"法师仪式施法需要自己的法术书（PHB 第114页）。")
    racial=gift is not None and not (s==familiars.NAME and owner=="链之魔契")
    timing=meta.get("time","1 动作")
    subtle=op.get("metamagic")=="精妙法术"
    if subtle:
        require("精妙法术" in c.get("choices",{}).get("超魔法",[]),"施法者尚未习得精妙法术。")
    action="reaction" if "反应" in timing else "bonus" if "附赠" in timing else "action"
    if device and not device.get("scroll"):action="action"
    if opportunity:
        require(s!=silence.NAME,"沉默术选择区域，不能作为战地施法者的单体借机反应。")
        require(s!=web.NAME,"蛛网术以一片区域为目标，不能用于战地施法者的单体借机反应。")
        require("战地施法者" in c["feats"] and action=="action" and len(set(targets))==1,"战地施法者反应只可指定引发借机的生物")
        action="reaction"
    if s==alarm.NAME and (state["combat"].get("active") or c.get("long_cast",{}).get("spell")==s):
        require(not opportunity,"警报术的施法时间不能用于借机反应。")
        return alarm.long_start(state,key,op,out,owner,racial,meta,level)
    if s==silence.NAME and ritual and state["combat"].get("active"):
        return long_cast.start_silence(state,key,op,out,owner,racial,meta)
    if s==silence.NAME and ritual and c.get("long_cast",{}).get("spell")==s:
        require(silence.center(state,op,key)==c["long_cast"]["target"],"持续仪式需要保持原来选择的源点。")
        return long_cast.advance(state,key,out)
    if s in long_cast.SUPPORTED and not completed_prayer and (state["combat"].get("active") or c.get("long_cast") and c["long_cast"]["spell"]==s):
        require(not opportunity,"长时间施法不能作为借机反应。")
        if state["combat"].get("active"):return long_cast.start(state,key,op,out,duration_minutes(timing))
        require(long_cast.identity(state,op,key)==c["long_cast"]["target"],"如要改换目标，请先结束先前施法的专注。")
        return long_cast.advance(state,key,out)
    require(completed_prayer or not state["combat"].get("active") or (not ritual and not duration_minutes(timing)),"此法术需要较长施法时间，请在战斗外完成")
    item=op.get("item")
    if s==message_spell.NAME:item=message_spell.material(c,item,owner)
    if s==mending.NAME:
        item=mending.materials(c,item)
    used_item=None if device or npc else check_spell_components(c,owner,meta,item,racial,consume=True,spell=s,materials=op.get("materials"),subtle=subtle)
    if subtle and not completed_prayer:spend_subtle(c)
    if not completed_prayer:spend(state,key,action)
    shillelagh.turn_spell(state,key,s,level,action)
    rank=level
    if device:
        rank=device["rank"]
        if device.get("scroll"):
            process(state,{"op":"item","actor":key,"item":item,"quantity":-1,"reason":"诵读法术卷轴"},out,[])
            if level>max([i for i,v in enumerate(c.get("slot_max",[]),1) if v]+[0]):
                if not d20(state,out,"卷轴施法检定",mod(c,ability),10+level,actor_key=key,ability=ability)[0]:return
        else:book_actions.update_charges(state,{"actor":key,"amount":device["cost"],"source":device["source"]},c,item,device["body"],out)
    elif npc and s in c.get("innate_uses",{}):
        rank=next((pool[s] for pool in tables()[0].values() if s in pool),level)
        cap=c["innate_uses"][s]
        if cap is not None:
            usage=c.setdefault("innate_daily",{});day=int(state["minutes"]//1440)
            spent=usage.get(s,[day,0]);count=spent[1] if spent[0]==day else 0
            require(count<cap,"该法术的每日次数已用尽");usage[s]=[day,count+1]
    elif npc and level:
        rank=integer(op.get("rank",level),level,9,"怪物法术位")
        slots=c["monster_slots"];require(slots.get(str(rank),0)>0,"数据块法术位用尽");slots[str(rank)]-=1
    elif level and not ritual and not racial:
        rank=build.spend_slot(c,level,op)
    elif gift:
        rank=gift["cast_rank"]
        if gift["resource"]:
            res=c["resources"][gift["resource"]]
            cost=gift.get("cost",1)
            require(res["remaining"]>=cost,"此法术的特性次数或所需资源不足")
            res["remaining"]-=cost
    elif not level: require(op.get("rank",0)==0,"戏法不使用有环法术位")
    if s in spell_d4.REF:spell_d4.eligible(state,op,key,s,rank)
    effects.break_invisibility(state,key)
    if completed_prayer:pass
    elif ritual or duration_minutes(timing):
        effects.stop_concentration(state,key,out)
        clock(state,casting_minutes(timing,ritual))
        require(c["status"]=="alive" and not conditions.all_names(c)&conditions.INCAPACITATED,"持续施法受到了中断")
    elif not state["combat"].get("active") and action=="action" and s!=stabilization.NAME: clock(state,0.1)
    duration=meta.get("duration","")
    uses_concentration=images.concentrated(s,rank) if s in images.SPELLS else "专注" in duration or not meta and op.get("concentration")
    if uses_concentration:
        effects.stop_concentration(state,key,out)
        c["concentration"]=s; c["concentration_until"]=state["minutes"]+(duration_minutes(duration) or 1)
    out.append(f"{c['name']}施放{s}（{'仪式' if ritual else str(rank)+'环' if rank else '戏法'}）。"+(f" PHB 第{meta['page']}页。" if meta else ""))
    delivery=familiars.delivery(state,key,op,meta,out)
    if s=="疗伤术":
        recipient=op["target"]
        require(actor(state,recipient).get("status")!="escaped" and web.place_of(state,recipient)==web.place_of(state,key),
                "受治疗的目标必须仍在施法者所在的场景")
        spell_d4.clear_path(state,op,delivery,recipient,exploration_magic.pos(state,delivery),exploration_magic.pos(state,recipient))
        if delivery==key:divination.touch_path(state,key,recipient,actor(state,recipient)["name"],op)
    if op.get("death_touch"):
        require(delivery==key,"死亡之触需要牧师本人以近战攻击命中；魔宠代为传递的接触法术无法触发。")
    target=op.get("target")
    share=beasts.share_target(state,op,s)
    modifier=mod(c,ability); bonus=device["dc"]-8 if device and device.get("dc") else c["casting_dc"]-8 if npc else proficiency(c)+modifier
    import rules_spells
    affinity=rules_spells.elemental_affinity(state,op,out,c,s)
    evocation=0
    if owner=="法师" and "塑能" in meta.get("school","") and images.has(c,"强效塑能") and op.get("empowered_evocation",True):
        evocation=max(0,mod(c,"int"))
    if "evocation_ray" in op:
        require(s=="灼热射线" and evocation>0,"指定射线需要可用的强效塑能加值。")
    distance_factor=2 if "法术射手" in c["feats"] and s in feat_rules.ATTACK_SPELLS else 1
    centered=s=="群体疗伤术" or s in {"粉碎音波","火球术"} and "point" in op
    if target and s!=message_spell.NAME and not centered:
        dst=actor(state,target)
        reach=re.match(r"(\d+)\s*尺",meta.get("distance",""))
        maximum=int(reach[1]) if reach else 5 if "触及" in meta.get("distance","") else None
        require(maximum is None or distance(state,delivery,target)<=maximum*(distance_factor if reach else 1),"超出施法距离")
    if op.get("targets") and s!=message_spell.NAME and not centered:
        ranged=re.match(r"(\d+)\s*尺",meta.get("distance",""))
        if ranged:require(all(distance(state,key,t)<=int(ranged[1])*distance_factor for t in op["targets"]),"法术超过最大目标距离")
    if s in tactical_cantrips.REF:
        tactical_cantrips.cast(state,op,out,key,s,share)
    elif s==message_spell.NAME:
        message_spell.cast(state,op,out,key,used_item)
    elif s==stabilization.NAME:
        elapsed=.1 if not state["combat"].get("active") and action=="action" else 0
        stabilization.cast(state,op,out,delivery,elapsed)
        if elapsed:clock(state,elapsed,out)
    elif s in mobility.REF:
        mobility.cast(state,op,out,key,s,rank,delivery,share)
    elif s==mending.NAME:
        mending.cast(state,op,out,delivery)
    elif s==mage_hand.NAME:mage_hand.cast(state,key,op,out)
    elif s==shillelagh.NAME:shillelagh.cast(state,key,op,ability,out)
    elif s==alarm.NAME:
        alarm.cast(state,op,out)
    elif s==goodberry.NAME:
        goodberry.cast(state,op,out,key)
    elif s==sleep_magic.NAME:
        sleep_magic.cast(state,op,out,key,rank)
    elif s==hexes.NAME:hexes.cast(state,key,op,out,rank)
    elif s==hexes.REMOVE and hexes.owners(state,target):hexes.remove(state,target,key,out)
    elif s=="剑刃护壁":
        place=state.get("scene_location")
        origin=divination.where(state,key)
        require(place and origin is not None,"剑刃护壁需要已定位的施法者。")
        point=exploration_magic.coords(op.get("point"))
        require(exploration_magic.separation(origin,point)<=90,"刃墙起点或环心须在90尺内。")
        shape=op.get("shape")
        require(shape in ("直墙","环形墙"),"请指定直墙或环形墙。")
        wall={"place":place,"point":point,"shape":shape,"dc":8+bonus,"source":"phb:r218-1505",
              "height":integer(op.get("height",20),1,20,"墙高"),
              "thickness":integer(op.get("thickness",5),1,5,"墙厚")}
        if shape=="直墙":
            end=exploration_magic.coords(op.get("end"))
            require(end[2]==point[2] and 0<exploration_magic.separation(point,end)<=100,"直墙两端底部须同高，长度至多100尺。")
            wall["end"]=end
        else:
            wall["diameter"]=integer(op.get("diameter"),1,60,"环形墙直径")
        c["blade_barrier"]=wall
        span=f"直径{wall['diameter']}尺" if shape=="环形墙" else f"延伸至{wall['end']}"
        out.append(f"{c['name']}在{place}的 {point} 处立起{shape}，{span}，高{wall['height']}尺、厚{wall['thickness']}尺。"
                   "生物在一个回合内首次进入墙体，或在墙体内开始自己的回合时，进行敏捷豁免；失败受6d10挥砍伤害，成功减半。")
    elif s==web.NAME:web.cast(state,op,out,key,8+bonus)
    elif s==silence.NAME:silence.cast(state,op,out,key)
    elif s in minor_magic.REF:minor_magic.cast(state,op,out,key,s)
    elif s==familiars.NAME:familiars.cast(state,key,op,out)
    elif s in social_magic.REF:
        social_magic.cast(state,op,out,key,s,rank,8+bonus)
    elif s==thoughts.NAME:
        thoughts.cast(state,key,op,out,8+bonus)
    elif s in planar.SPELLS:planar.cast(state,key,s,op,rank,8+bonus,out)
    elif s in restoration.ALL_REF:
        restoration.cast(state,op,out,key,s,share)
    elif s==aid.NAME:
        aid.cast(state,op,out,key,rank,share)
    elif s in vigor.REF:
        vigor.cast(state,op,out,key,s,rank,modifier,share)
    elif s in images.SPELLS:
        images.cast(state,op,out,key,s,rank,8+bonus)
    elif s==images.DISPEL and op.get("illusion_id"):
        images.dispel(state,op,out,key,rank,ability)
    elif s in divination.SPELLS:
        divination.cast(state,op,out,key,s)
    elif s in exploration_magic.SPELLS:
        exploration_magic.cast(state,op,out,key,s,rank,8+bonus)
    elif s=="变身术" and op.get("option"):
        alter_self_option(c,key,op,out)
    elif s=="虚假生命":
        require(target in (None,key) and all(t==key for t in targets),"虚假生命只以施法者自身为目标")
        amount=damage_roll(state,f"1d4+{4+5*(rank-1)}",out,s)
        effects.grant_temp_hp(state,key,amount,s,op.get("temp_hp_choice"),state["minutes"]+60)
        if share:effects.grant_temp_hp(state,share,amount,s,op.get("beast_temp_hp_choice"),state["minutes"]+60)
        out.append(f"{c['name']}当前有 {c['temp_hp']} 点临时生命。")
    elif s=="动物形态":
        forms.animal_shapes(state,op,out,key)
    elif s==forms.SPELL:
        forms.cast(state,op,out,key,8+bonus)
    elif s in spell_d4.REF:
        spell_d4.attach(state,op,out,key,s,rank,8+bonus)
    elif s in effects.TARGETS:
        effects.attach(state,op,out,key,s,level,rank,8+bonus,meta)
    elif s in {"治愈真言","疗伤术"}:
        require(target,"治疗法术需要 target")
        sides=4 if s=="治愈真言" else 8
        amount=rules_spells.healing_amount(state,c,s,rank,rank,sides,modifier,out)
        recipients=[dst,actor(state,share)] if share else [dst]
        rules_spells.heal_targets(c,recipients,amount,rank,op,out)
    elif s=="魔法飞弹":
        targets=op.get("targets",[target]*(rank+2))
        require(isinstance(targets,list) and len(targets)==rank+2,"每枚飞弹需有目标")
        dmg=damage_roll(state,"1d4+1",out,s,evocation=evocation)
        for t,num in Counter(targets).items():
            require(distance(state,key,t)<=120,"超出飞弹射程")
            effects.try_shield(state,t,out)
            name=actor(state,t)["name"]
            if "护盾术" in effects.effect_names(actor(state,t)):
                out.append(f"{name}的护盾术挡下了 {num} 枚魔法飞弹。")
            else:
                out.append(f"{num} 枚魔法飞弹命中{name}。")
                harm(state,t,num*dmg,out,key,damage_type="力场",spell=True)
    elif s in {"火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","曳光弹","致伤术","致病射线"}:
        require(target or op.get("targets"),"攻击法术需要实际的目标")
        sides={"火焰箭":10,"冷冻射线":8,"电爪":8,"冻寒之触":8,"魔能爆":10,"曳光弹":6,"致伤术":10,"致病射线":8}[s]
        tier=1+sum(c["level"]>=n for n in (5,11,17))
        count=({"曳光弹":3,"致伤术":2,"致病射线":1}[s]+rank) if level else tier if s!="魔能爆" else 1
        aimed=dmg_options.attack_targets(state,op,s,rank,owner,target,tier if s=="魔能爆" else 1)
        origin=divination.where(state,delivery)
        for recipient in dict.fromkeys(aimed):
            spell_d4.clear_path(state,op,delivery,recipient,origin,divination.where(state,recipient))
        for beam,target in enumerate(aimed):
            dst=actor(state,target)
            target=feat_support.redirect(state,key,target,out);dst=actor(state,target)
            require(s not in {"致伤术","电爪"} or distance(state,delivery,target)<=5,"该法术须触及目标。")
            hit,face=d20(state,out,s,bonus,dst["ac"],op.get("advantage",0),attack=True,actor_key=delivery,target_key=target,context={**op,"reckless":op.get("reckless",False) if beam==0 else False,"ranged_attack":s not in {"电爪","致伤术"},"metal_advantage":s=="电爪"})
            if not hit and s in {"电爪","致伤术"}:maneuvers.prepared_riposte(state,delivery,target,out)
            if hit:
                frost=vigor.frost(dst) if s in {"致伤术","电爪"} else 0
                critical=face==20 or conditions.critical_near(state,delivery,target)
                element={"火焰箭":"火焰","冷冻射线":"冷冻","电爪":"闪电","冻寒之触":"黯蚀","魔能爆":"力场","曳光弹":"光耀","致伤术":"黯蚀","致病射线":"毒素"}[s]
                damage=damage_roll(state,f"{count}d{sides}",out,s,critical,caster=key,element=element,affinity=affinity,evocation=evocation)
                evocation=0
                affinity=0
                if s=="魔能爆" and "苦痛魔爆" in c.get("choices",{}).get("魔能祈唤",[]):damage=max(0,damage+mod(c,"cha"))
                harm(state,target,damage,out,key,critical,damage_type=element,spell=True,attack_hit=delivery==key,melee_hit=s in {"电爪","致伤术"},delivery=delivery,bypass_resistance=element=="黯蚀" and owner in {"牧师","收割者"} and dmg_options.has(c,"命定毁伤"))
                if s in {"电爪","致伤术"} and op.get("death_touch"):dmg_options.after_weapon_hit(state,{**op,"target":target},True,"徒手",critical,out)
                spell_hits.after_hit(state,op,out,key,target,s,8+bonus)
                vigor.retaliate(state,delivery,target,frost,out)
    elif s=="圣火术":
        passed,_=d20(state,out,f"{dst['name']}对圣火术的敏捷豁免",save_bonus(state,target,"dex"),8+bonus,actor_key=target,save_ability="dex",context={"spell_caster":key,"single_target":True})
        evoker=images.has(c,"强力戏法")
        if not passed or evoker:
            dice_count=1+sum(c["level"]>=n for n in (5,11,17))
            potent=owner=="牧师" and "强力施法" in c.get("subclass_features",{}).get("牧师",[])
            wisdom=max(0,mod(c,"wis")) if potent else 0
            expr=f"{dice_count}d8"+(f"+{wisdom}" if wisdom else "")
            reason=s+"（强力施法）" if wisdom else s
            amount=damage_roll(state,expr,out,reason)
            if evoker:
                if passed:out.append(f"{dst['name']}豁免成功，强力戏法使伤害减半。")
                amount=feat_support.half_damage(state,target,passed,amount,out)
            harm(state,target,amount,out,key,damage_type="光耀",spell=True)
    elif s=="树肤术":
        recipient=target or next(iter(op.get("targets") or []),key)
        require(not op.get("targets") or op["targets"]==[recipient],"树肤术每次触及一个自愿生物。")
        subject=actor(state,recipient)
        require(subject["status"]=="alive" and op.get("willing") is not False and
                (recipient==key or recipient in names(op.get("willing_targets",[]),"自愿目标")),"请确认树肤术的自愿受术者。")
        if recipient!=delivery:
            origin,end=divination.where(state,delivery),divination.where(state,recipient)
            require(origin is not None and end is not None and exploration_magic.separation(origin,end)<=5,"树肤术需要实际触及目标。")
            spell_d4.clear_path(state,op,delivery,recipient,origin,end)
        subject.setdefault("effects",[]).append({"name":s,"source":s,"caster_id":key,"concentration":True,"until":c["concentration_until"]})
        effects.refresh(subject)
        out.append(f"{subject['name']}的皮肤呈树皮状，当前 AC {subject['ac']}。〔phb:r217-409〕")
    elif s=="法师护甲":
        mage_armor.protection(state,key,op,out,share)
    elif s=="防护善恶":
        ward=op.get("ward_type")
        require(ward in ("异怪","天界生物","元素生物","精类生物","邪魔","不死生物"),"防护善恶须明确选择一种防护的生物类型（ward_type）。")
        require(target and (target==key or target in names(op.get("willing_targets",[]),"自愿目标")),"请确认一个自愿受术者。")
        dst.setdefault("effects",[]).append({"name":s,"source":s,"ref":"phb:r270-635","ward_type":ward,"caster_id":key,
                                            "concentration":True,"until":c["concentration_until"]})
        out.append(f"{dst['name']}获得针对{ward}的防护。")
    elif s=="护盾术":
        grant_shield(state,c)
    else:
        rules_spells.effect(state,op,out,key,s,level,rank,bonus,affinity,evocation)
    if s=="动物信使":
        hours=24+48*(rank-2)
        history=c.setdefault("animal_messengers",[])
        if previous:=c.pop("last_animal_messenger",None):history.append(previous)
        messenger=actor(state,targets[0])
        record={"name":messenger["name"],"rank":rank,"origin":web.place_of(state,key),"until":state["minutes"]+hours*60}
        if "message" in op and "recipient" in op:
            record.update(message=op["message"].strip(),recipient=op["recipient"].strip())
        form=forms.active(messenger)
        block=forms.block(messenger.get("species","")) if not form else None
        movement=form["movement"] if form else forms._line(block[-1],"速度") if block else ""
        if movement:
            daily=50 if re.search(r"飞行\s*[1-9]\d*\s*尺",movement) else 25
            record["miles_per_day"]=daily
            out.append(f"{messenger['name']}每 24 小时可移动 {daily} 里，本次法术期限内最多 {daily*hours//24} 里。")
        history.append(record)
        out.append(f"本次动物信使的法术期限为 {hours} 小时。")
    if s not in (mage_armor.NAME,aid.NAME,tactical_cantrips.WARD):beasts.share_effect(state,key,share,s,out)
    if state["combat"].get("active"):state["combat"]["reaction_event"]={"kind":"cast","actor":key}
    return s


def grant_shield(state,card):
    card["effects"].append({"name":"护盾术","until":state["minutes"]+0.1,"source":"PHB 275","next_turn_start":True})
    recalc_ac(card)


def spend_hit_die(state,card,die,out):
    pool=card["hit_pool"][die]
    require(pool["remaining"]>0,"这种生命骰已用尽。")
    constitution=mod(card,"con")
    amount=damage_roll(state,f"1d{die}{constitution:+}",out,"生命骰")
    recovery=max(amount,2,2*constitution) if "耐性" in card.get("feats",[]) else amount
    if recovery>amount:
        out.append(f"耐性：这粒 d{die} 的回复从 {amount} 提高到 {recovery}（《玩家手册》第166页）。")
    recovery+=song_recovery(state,card,out)
    heal(card,recuperation.hit_die_recovery(card,recovery),out)
    pool["remaining"]-=1
    card["hit_dice"]=sum(v["remaining"] for v in card["hit_pool"].values())


def song_recovery(state,card,out):
    song=card.pop("rest_song",None)
    if song and song["minute"]==state["minutes"]:
        return damage_roll(state,f"1d{song['die']}",out,"休憩曲额外恢复")
    return 0


def rest(state,op,out):
    kind=op.get("kind"); require(kind in {"short","long"},"休息类型须为short/long")
    require(not state["combat"].get("active"),"战斗中不能休息")
    hours=1 if kind=="short" else 8
    resting=[(k,c) for k,c in state["party"].items() if c["status"]=="alive" and (kind!="long" or c["hp"]>0)]
    require(resting,"队伍无人可以开始休息")
    resting_beasts=[(k,p) for k,p in beasts.units(state).items() if p["status"]=="alive" and (kind!="long" or p["hp"]>0)]
    if kind=="long":
        end=state["minutes"]+hours*60
        def eligible(participant):
            key,card=participant
            if end-card.get("last_long_rest",-1440)>=1440:
                return True
            out.append(f"{card['name']}距上次长休不足24小时，本次无法受益。")
            return False
        resting=list(filter(eligible,resting))
        resting_beasts=list(filter(eligible,resting_beasts))
        require(resting or resting_beasts,"每24小时可受益于一次长休")
    listeners={}
    meditation=op.get("meditation_minutes",{})
    require(isinstance(meditation,dict) and set(meditation)<=set(state["party"]),"冥想时间须按实际队员填写")
    for minutes in meditation.values():integer(minutes,0,hours*60,"休息内的冥想分钟数")
    performer=op.get("song_of_rest")
    if performer is not None:
        bard=actor(state,performer)
        level=bard.get("class_levels",{}).get("吟游诗人",0)
        require(kind=="short" and level>=2 and bard["status"]=="alive" and "失能" not in conditions.all_names(bard),"休憩曲需要能表演的至少 2 级吟游诗人在短休中演奏或讲述。")
        die=6+2*sum(level>=n for n in (9,13,17))
        for key,card in [*resting,*resting_beasts]:
            if card["status"]=="alive" and not conditions.all_names(card)&{"耳聋","昏迷","石化"} and silence.sound_reaches(state,performer,key):
                listeners[key]=die
    clock(state,hours*60,out)
    for key,card in [*resting,*beasts.units(state).items()]:
        card.pop("rest_song",None)
        if key in listeners and card["status"]=="alive":
            card["rest_song"]={"minute":state["minutes"],"die":listeners[key]}
    for key,c in resting:
        if c["status"]!="alive":
            out.append(f"{c['name']}在休息结束时无法完成休息，未结算恢复。")
            continue
        c.pop("alarm_watch",None)
        c.pop("healer_treated",None);c.pop("leader_inspired",None)
        c.pop("relentless_dc",None)
        if kind=="long":
            c.pop("temp_hp",None)
            c.pop("temp_hp_source",None)
            conditions.rest_meal(state,key,op,out)
            if "portents" in c:c["portents"]=[dice(20) for _ in c["portents"]]
            if recuperation.long_rest_block(c):out.append(f"{c['name']}受下水道瘟疫影响，这次长休无法恢复生命值。")
            else:c["hp"]=c["max_hp"]
            c["last_long_rest"]=state["minutes"]; c["prepared_at"]=state["minutes"]
            c.pop("initial_preparation",None)
            recuperation.plague_after_rest(state,key,out)
            restore=max(1,c["level"]//2)
            for die,v in sorted(c["hit_pool"].items(),key=lambda item:-int(item[0])):
                count=min(restore,v["max"]-v["remaining"]); v["remaining"]+=count;restore-=count
        else:
            c["short_rest_at"]=c["last_short_rest_at"]=state["minutes"]
            selected=op.get("hit_dice",{}).get(key,0)
            if isinstance(selected,int):
                left=integer(selected,0,c["hit_dice"],"使用生命骰数");selected={}
                for die,v in sorted(c["hit_pool"].items(),key=lambda item:-int(item[0])):
                    count=min(left,v["remaining"]);selected[die]=count;left-=count
            require(isinstance(selected,dict) and set(selected)<=set(c["hit_pool"]),"按骰面指定生命骰，如 {10:1}")
            for die,request in selected.items():
                v=c["hit_pool"][die];count=integer(request,0,v["remaining"],"使用生命骰数")
                for _ in range(count):
                    spend_hit_die(state,c,die,out)
        c["hit_dice"]=sum(v["remaining"] for v in c["hit_pool"].values())
        if kind=="long" or list(c["class_levels"])==["邪术师"]:
            c["slots"]=c["slot_max"][:]
            c.pop("pearl_converted",None)
            c.pop("flexible_slots",None)
        if c.get("pact"):
            c["pact"]["remaining"]=c["pact"]["max"]
            c["pact"].pop("pearl_slots",None)
            c["pact"].pop("pearl_converted",None)
        for resource_name,r in c["resources"].items():
            if resource_name=="气" and r["remaining"]<r["max"]:
                if meditation.get(key,0)<30:
                    out.append(f"{c['name']}本次休息登记的冥想不足30分钟，气仍为 {r['remaining']}/{r['max']}。")
                    continue
                out.append(f"{c['name']}在休息中冥想{meditation[key]}分钟，气恢复至 {r['max']}/{r['max']}。")
            if kind=="long" or r["rest"]=="short": r["remaining"]=r["max"]
        if kind=="short" and c["class_levels"].get("术士",0)>=20 and key not in op.get("skip_sorcerous_restoration",[]):
            points=c["resources"]["术法点"]
            recovered=min(4,points["max"]-points["remaining"])
            if recovered>0:
                points["remaining"]+=recovered
                out.append(f"{c['name']}以术法复苏恢复 {recovered} 术法点，现有 {points['remaining']}/{points['max']}。")
        recalc_ac(c)
    beasts.rest(state,op,out,resting_beasts)
    out.append(f"队伍完成{hours}小时{'长休' if kind=='long' else '短休'}。")


def level_up(state,op,out):
    c=actor(state,op.get("actor","hero"))
    fatigued=conditions.fatigue(c)>=4
    if fatigued:c["max_hp"]=c.get("unexhausted_max_hp",c["max_hp"]*2)
    build.level_up(state,op,out)
    if fatigued:
        c["unexhausted_max_hp"]=c["max_hp"];c["max_hp"]//=2;c["hp"]=min(c["hp"],c["max_hp"])
    job=op.get("class",c["class"])
    out.append(f"{c['name']}达到角色{c['level']}级，其中{job}{c['class_levels'][job]}级，生命上限{c['max_hp']}。")
    if fatigued:
        out.append(f"力竭使生命上限减半。未受力竭影响时的上限为 {c['unexhausted_max_hp']}。")


def process(state,op,out,sources):
    if op.get("op") in {"bridge_notice","kennel","barthen_delivery"}:
        require(is_lost(state),"此动作只属于失落矿坑")
    if op.get("op")=="release_shillelagh":return shillelagh.drop(state,op,out)
    if op.get("op")=="weapon_bond":return weapon_bond.action(state,op,out)
    if op.get("op")=="bridge_notice":
        import adventure_bridge
        return adventure_bridge.signal(state,op,out)
    if op.get("op")=="thought":return thoughts.follow(state,op,out)
    if op.get("op")=="kennel":
        import adventure_kennel
        return adventure_kennel.operation(state,op,out)
    if op.get("op") in {"character_detail","inspiration"}:return inspiration.operate(state,op,out)
    import book_actions
    if op["op"] in book_actions.OPS: return book_actions.apply(state,op,out,sources)
    kind=op["op"]; key=op.get("actor","hero")
    if kind in {"light_object","dismiss_light","read_magic"}:return exploration_magic.operate(state,op,out)
    if kind=="scene_lighting":
        require(type(op.get("direct_sunlight")) is bool,"须明确当前地点是否阳光直射")
        state.setdefault("scene_lighting",{})[state.get("scene_location","")]={"direct_sunlight":op["direct_sunlight"]}
        return
    if kind=="monster_action":return monster_action(state,op,out)
    if kind=="fall":return fall(state,op.get("target",key),op.get("feet"),out)
    if kind=="feature" and op.get("name") in ("驱散不死生物","摧毁不死生物"):return turn_undead(state,key,out)
    if kind=="roll_abilities": build.roll_abilities(state,key,out)
    elif kind=="assign_abilities":ability_generation.assign(state,key,op.get("abilities"),out)
    elif kind=="oathbreak":dmg_options.oathbreak(state,op,out)
    elif kind=="spawn":
        from library import monster
        sid=string(op.get("id"),"敌人编号")
        require(sid not in {*state["enemies"],"hero","companion","hero_beast","companion_beast","hero_familiar","companion_familiar"},"编号已存在，沿用原有敌人")
        m=monster(string(op.get("monster"),"怪物名称"))
        require(m is not None,"无法匹配怪物手册数据块")
        if op.get("name") and op["name"]!=m["name"]:
            variant=monster(op["name"])
            if variant and variant.get("base")==m["name"]: m=variant
        c={**m,"max_hp":m["hp"],"id":sid,"name":op.get("name") or m["name"],"species":m["name"],"status":"alive",
           "abilities":{a:m.get(a,10) for a in ABILITIES},"conditions":[],"effects":[],"awarded":False}
        if c.get("monster_spells"):c.update(feats=[],inventory={},hands={"main":"","off":""},class_levels={},choices={})
        stabilization.death_policy(c,op,sources)
        c["statblock_actions_v2"]=True
        if c.get("legendary_max"):c["legendary_remaining"]=c["legendary_max"]
        state["enemies"][sid]=c
        if state.get("scene_location"):c["location"]=state["scene_location"]
        if op.get("hidden"):c["concealed"]=True
        out.append(f"{c['name']}加入场景。")
    elif kind=="familiar":familiars.apply(state,op,out)
    elif kind=="start_combat":
        start_combat(state,op,out)
        if is_lost(state) and state.get("adventure_sites"):
            import adventure_lookout
            adventure_lookout.init_field(state)
            import adventure_kennel
            adventure_kennel.mark_field(state)
        wild_shape.observe_combat(state,state["combat"]["actors"])
    elif kind=="turn": next_turn(state,out,op.get("legendary"))
    elif kind=="recover_ammo":
        require(not state["combat"].get("active"),"战斗结束后才能搜寻战场。")
        card=actor(state,key)
        require(key in state["party"] and feat_support.awake(card) and not card.get("travel_separated"),"搜寻者须在现场且能行动。")
        site=state.get("battlefield_ammo",{}).get(state.get("scene_location",""),{})
        remaining=site.get(card["id"],{})
        requested=op.get("items")
        if requested is None and op.get("item"):requested=[op["item"]]
        stock={item:n for item,n in remaining.items() if requested is None or item in requested}
        require(stock,"这里没有该角色尚待搜寻的相应弹药记录。")
        for item in stock:del remaining[item]
        if not remaining:site.pop(card["id"])
        clock(state,1)
        for item,count in stock.items():
            if count:
                card["inventory"][item]=card["inventory"].get(item,0)+count
                card.setdefault("inventory_history",[]).append({"item":item,"quantity":count,"source":"战后搜寻"})
        found="、".join(f"{item} × {n}" for item,n in stock.items() if n)
        out.append(f"{card['name']}花一分钟搜寻战场，"+("回收了"+found if found else "未找到可回收的弹药")+"。")
    elif kind=="end_combat":
        for card in state["party"].values():card.pop("mage_distraction",None)
        require(state["combat"].get("active"),"当前没有战斗")
        location=state.get("scene_location","")
        if location or location in state.get("scene_positions",{}):
            state.setdefault("scene_positions",{}).setdefault(location,{}).update(state["combat"]["positions"])
        state["combat"]["active"]=False
        rage.leave_combat(state)
        tactical_cantrips.leave_combat(state,out)
        state["combat"].pop("group_checks",None)
        for card in state["party"].values():
            if card.get("long_cast"):card["long_cast"]["last_round"]=None
        for c in effects.all_units(state).values():
            c.pop("dodging",None);c.pop("mount_orders",None);c.pop("beast_help",None)
        for pet in familiars.units(state).values():pet.pop("orders",None)
        for c in beasts.units(state).values():c["speed"]=beasts.eligible(c["species"])["speed"]
        out.append("战斗结束。")
    elif kind=="move":
        forms.movement(state,key,op.get("mode") or ("walk" if familiars.own(state,key) else None))
        conditions.move(state,key,op,out)
    elif kind=="opportunity":feat_rules.register(state,key,op,out)
    elif kind=="mount":feat_support.mount(state,key,op,out,sources)
    elif kind=="stand":conditions.stand(state,key,out)
    elif kind=="pickup":conditions.pickup(state,key,op,out)
    elif kind=="attack": attack(state,op,out)
    elif kind=="escape":
        c=actor(state,key); require(c["status"]=="alive" and key in state["enemies"],"目标须为尚在场的敌人")
        c["status"]="escaped";out.append(f"{c['name']}退出战斗，无击杀经验。")
    elif kind=="switch_animal_shapes":
        require(actor(state,key).get("concentration")=="动物形态","当前未维持动物形态")
        spend(state,key,"action")
        forms.animal_shapes(state,op,out,key,switch=True)
        if not state["combat"].get("active"):clock(state,0.1,out)
    elif kind=="switch_alter_self":
        c=actor(state,key)
        require(c.get("concentration")=="变身术","当前未维持变身术。")
        spend(state,key,"action")
        alter_self_option(c,key,op,out)
        if not state["combat"].get("active"):clock(state,0.1,out)
    elif kind=="adjust_appearance":
        c=actor(state,key)
        fx=next((e for e in c.get("effects",[]) if e.get("source")=="变身术" and e["name"]=="改变外貌" and e.get("caster_id")==key),None)
        require(c.get("concentration")=="变身术" and fx is not None,"当前未维持变身术的改变外貌效果。")
        spend(state,key,"action")
        update_appearance(c,fx,op,out)
        if not state["combat"].get("active"):clock(state,0.1,out)
    elif kind=="end_concentration":effects.stop_concentration(state,key,out)
    elif kind=="cancel_shield":
        actor(state,key)["shield_policy"]=False
        out.append("已取消护盾术反应安排。")
    elif kind=="cast":
        require(op.get("spell") not in {"回生术","死者复活","复生术","完全复生术"},"复活法术使用 revive 操作")
        cast(state,op,out)
    elif kind=="rest": rest(state,op,out)
    elif kind=="advance":
        minutes=integer(op.get("minutes"),0,525600,"经过分钟"); clock(state,minutes,out)
        out.append(f"经过{minutes}分钟。")
    elif kind=="level": level_up(state,op,out)
    elif kind=="death_save":
        require(not state["combat"].get("active"),"战斗中在回合开始时由引擎自动执行死亡豁免")
        unit=actor(state,key)
        require(unit["status"]=="dying","只有濒死角色进行死亡豁免")
        clock(state,max(0,unit.get("death_due",round(state["minutes"]+.1,2))-state["minutes"]),out)
        death_roll(state,key,out)
    elif kind=="stabilize":
        return stabilization.first_aid(state,key,op,out)
    elif kind=="revive":
        target=op.get("target");dst=actor(state,target)
        s=op.get("spell")
        require(dst["status"]=="dead" and s in {"回生术","死者复活","复生术","完全复生术"},"需要合适的复活法术及死者")
        require(not dst.get("disintegrated") or s=="完全复生术","解离后的生物仅能由完全复生术或祈愿术复活。")
        new_body=dst.get("disintegrated",False)
        if new_body:
            require(op.get("spoken_name")==dst["name"],"重造身体须呼唤死者的姓名。")
            point=exploration_magic.location_point(op.get("point"))
            space=exploration_magic.location_point(op.get("space"))
            require(exploration_magic.separation(point,space)<=10,"新身体须出现在指定点周围10尺内。")
            for other,unit in effects.all_units(state).items():
                if other==target or not dragonborn.present(state,other,unit):continue
                pos=divination.where(state,other)
                require(pos is not None and exploration_magic.separation(pos,space)>0,"需要确认新身体出现的位置未被占据。")
        limit={"回生术":1,"死者复活":14400,"复生术":52560000,"完全复生术":105120000}[s]
        require(state["minutes"]-dst.get("died_at",0)<=limit,"死去时间超过法术范围")
        cost={"回生术":300,"死者复活":500,"复生术":1000,"完全复生术":25000}[s]
        inv=actor(state,key)["inventory"]; item=op.get("item")
        material(actor(state,key),item,cost)
        require("钻石" in item,"需要钻石")
        qty=inv[item]; cast(state,{**op,"target":key} if new_body else op,out)
        if inv[item]==qty: inv[item]-=1
        if conditions.fatigue(dst):conditions.change_fatigue(state,target,-1,out)
        end_attunement_on_death(dst)
        dst.update(status="alive",hp=1 if s in {"回生术","死者复活"} else dst["max_hp"],death_success=0,death_fail=0)
        dst.pop("disintegrated",None)
        if new_body:
            place=web.place_of(state,key)
            state.setdefault("scene_positions",{}).setdefault(place,{})[target]=space
            if state["combat"].get("active"):state["combat"]["positions"][target]=space
            if target in state["party"]:
                dst.pop("travel_separated",None)
                dst.pop("travel_location",None)
            else:dst["location"]=place
            out.append(f"{dst['name']}在空位 {space} 获得新的身体。")
        out.append(f"{dst['name']}恢复生命。")
    elif kind=="recover":
        dst=state["party"].get(key)
        require(dst and dst["status"]=="alive","领取遗物者须为在场的生者")
        dead=next((v for v in [*state["fallen"],*state["party"].values()] if v["id"]==op.get("from_id") and v["status"]=="dead"),None)
        require(dead,"找不到持有这些遗物的逝者档案")
        name=string(op.get("item"),"遗物名称")
        qty=integer(op.get("quantity",1),1,dead["inventory"].get(name,0),"遗物可取数量")
        reason=string(op.get("reason"),"到达遗物所在地的依据",250)
        if name==goodberry.ITEM:goodberry.put(dst,goodberry.take(dead,qty))
        dead["inventory"][name]-=qty
        dst["inventory"][name]=dst["inventory"].get(name,0)+qty
        divination.transfer(state,dead["id"],dst["id"],name)
        for card,change in [(dead,-qty),(dst,qty)]:
            card.setdefault("inventory_history",[]).append({"item":name,"quantity":change,"source":f"{dead['name']}的遗物 · {reason}"})
        out.append(f"{dst['name']}从{dead['name']}的遗物中取回{name} ×{qty}。")
    elif kind=="dismiss_mage_armor":
        mage_armor.dismiss(state,op,out)
    elif kind=="barthen_delivery":
        import adventure_delivery
        scene,receipts=adventure_delivery.payment(state,state.get("scene_location",""))
        out.extend([scene,*receipts])
    elif kind=="trade":
        from library_trade import trade
        out.extend(trade(state,op,sources))
        minor_magic.trade(state,op)
    elif kind=="item":
        c=actor(state,key); name=string(op.get("item"),"物品"); change=integer(op.get("quantity"),-1000000,1000000,"数量")
        name=AMMO_ALIASES.get(name,name)
        reason=string(op.get("reason"),"取得或消耗的依据",250)
        qty=c["inventory"].get(name,0)+change
        require(qty>=0 and change,"物品不足或数量无变化")
        require(not re.search(r"购买|购入|售出|卖给",reason),"买卖必须使用 trade，按手册价格结算")
        c["inventory"][name]=qty
        c.setdefault("inventory_history",[]).append({"item":name,"quantity":change,"source":reason})
        if change<0 and qty==1 and all(c.get("hands",{}).get(slot)==name for slot in ("main","off")):
            build.equip_hands(c,{"off":""})
        if not qty:
            minor_magic.consumed(state,key,name,reason)
            c.get("worn_magic",{}).pop(name,None)
            for slot,v in c.get("hands",{}).items():
                if v==name:c["hands"][slot]=""
            if name==c["armor"]: c["armor"]=""
            if enchanted(name,{"木盾","盾牌"})[0]: c["shield"]=bool(enchanted(c.get("hands",{}).get("off"),{"盾牌","木盾"})[0])
            recalc_ac(c)
        out.append(f"{c['name']}：{name} {change:+}（{reason}），现有{qty}。")
    elif kind=="resource":
        require(op.get("name")!="荒野形态","荒野形态由 wild_shape 激活并结算次数")
        c=actor(state,key); name=op.get("name"); r=c["resources"].get(name)
        require(r,"该角色没有这项可消耗的职业资源")
        require(name!="不屈","不屈须在豁免失败后选择重掷。")
        require(name!="坚韧不屈","坚韧不屈须在生命值降至零时选择。")
        if name=="狂暴":
            require(type(op.get("amount",1)) is int and op.get("amount",1)==1,"一次狂暴消耗一次使用机会。")
            return rage.feature(state,op,out)
        if name in ("动作如潮","圣疗","神圣感知","回气","魔能掌控"):
            import rules_paths
            require(name=="圣疗" or op.get("amount",1)==1,"该职业特性一次消耗一次使用机会。")
            return rules_paths.feature(state,op,out)
        n=integer(op.get("amount",1),1,r["remaining"],"消耗资源");r["remaining"]-=n
        out.append(f"{name}消耗 {n}，剩余 {r['remaining']}。")
    elif kind=="feature" and op.get("name")=="震慑拳":
        stunning_strike(state,key,op.get("target"),out)
    elif kind in {"feature","use"} and op.get("name")=="坚强防御":
        c=actor(state,key)
        level=c.get("class_levels",{}).get("武僧",c.get("level",0) if c.get("class")=="武僧" else 0)
        require(level>=2 and turn_budget(state,key) is not None,"坚强防御需要至少2级武僧，并在自己的战斗回合使用")
        ki=c.get("resources",{}).get("气",{})
        require(ki.get("remaining",0)>=1,"坚强防御需要1点气")
        spend(state,key,"bonus")
        ki["remaining"]-=1
        c["dodging"]=True
        out.append(f"{c['name']}使用坚强防御回避，剩余 {ki['remaining']} 气。")
    elif kind=="feature":
        import rules_paths
        if op.get("name")=="防御式决斗":
            c=actor(state,key);require("防御式决斗" in c.get("feats",[]),"未获得防御式决斗专长")
            c["duelist_policy"]=bool(op.get("enabled",True));out.append("已更新防御式决斗反应安排。")
        elif op.get("name") in {"医疗师","领袖之证","骑乘战斗","盾牌大师","冲锋手"}:feat_support.feature(state,key,op,out)
        else:rules_paths.feature(state,op,out)
    elif kind=="use":
        c=actor(state,key);name=string(op.get("name"),"行动名")
        require(not feat_support.rider_of(state,key) or name in {"疾走","疾行","撤离","撤退","闪避","回避"},"受控坐骑的动作只可疾走、撤离或闪避")
        if name in {"点亮武器","熄灭武器"}:
            weapon=op.get("item") or c["hands"]["main"]
            spec=book_actions.equipment(weapon)
            require(spec.get("lit_only") and weapon in c["hands"].values() and (not spec["need"] or weapon in c.get("attuned",[])),"当前没有可用命令点亮的武器")
            spend(state,key,"action")
            if name=="点亮武器":c["lit_weapon"]=weapon
            else:c.pop("lit_weapon",None)
            out.append(c["name"]+name+"："+weapon);return
        if name in {"起立","起身","站起来"}:return conditions.stand(state,key,out)
        kind_action=op.get("action","action")
        if name in {"回避","闪避"}:
            require(kind_action=="action","普通回避消耗动作；武僧用附赠动作回避请使用坚强防御并花费1点气")
        if kind_action=="bonus" and name in {"疾走","疾行","撤离","撤退"}:
            require(c.get("class_levels",{}).get("游荡者",0)>=2 or name in {"撤离","撤退"} and "迅捷逃逸" in c.get("stat_traits",{}),"灵巧动作需要至少2级游荡者")
        if kind_action=="haste":require(name in {"疾走","疾行","撤离","撤退","躲藏","躲避藏身","使用物件","使用物品"},"加速额外动作只可攻击一次、疾行、撤离、躲藏或使用物件")
        spend(state,key,kind_action)
        if state["combat"].get("active"):
            b=turn_budget(state,key)
            if name in {"疾走","疾行"}:
                b["dash_count"]=b.get("dash_count",int(bool(b.get("dashed"))))+1
                b["dashed"]=True
                if not b.get("sentinel_stop"):b["feet"]+=effects.speed(c)
            if name in {"撤离","撤退"}:b["disengaged"]=True
            if name in {"闪避","回避"}:c["dodging"]=True
        out.append(f"{c['name']}使用{name}。")
    elif kind in {"ruling","effect"}:
        cite=op.get("source")
        hit=next((v for v in sources if isinstance(v,dict) and v.get("id")==cite),None)
        require(hit is not None and hit.get("kind") in {"phb","dmg","campaign","monster"},"特殊裁定须引用当前检索到的规则或遭遇条目 id")
        reason=string(op.get("reason"),"该规则如何适用于此处",350)
        t=op.get("target",key); dst=actor(state,t)
        public_source=hit.get("title") if hit.get("kind") in {"phb","dmg"} else "主持裁定"
        out.append(f"{reason}〔{public_source}〕")
        if t!=key and (op.get("kind") in {"damage","condition","displacement"} or op.get("harmful")):conditions.check_hostility(state,key,[t])
        if kind=="effect":
            require("minutes" in op,"效果需要持续时间")
            conditions.apply_condition(state,t,string(op.get("name"),"效果"),op,out)
        elif op.get("kind")=="displacement":conditions.move(state,t,op,out,forced=True)
        elif op.get("kind") in {"damage","heal"}:
            amount=damage_roll(state,op.get("dice"),out,reason)
            if op["kind"]=="damage": harm(state,t,amount,out,key,damage_type=op.get("damage_type",""),trap=op.get("trap",False))
            else: heal(dst,amount,out)
        else:
            name=string(op.get("name"),"状态")
            if op.get("kind")=="clear":conditions.clear(state,t,name,op,out)
            elif op.get("kind")=="condition":conditions.apply_condition(state,t,name,op,out)
            else: raise ValueError("不支持的特殊裁定类型")
    else: raise ValueError("未知操作："+str(kind))


import rules_build as build
import rules_bardic as bardic
import rules_beasts as beasts
import rules_effects as effects
import rules_conditions as conditions
import rules_spell_hits as spell_hits
import rules_feats as feat_rules
import rules_feat_support as feat_support
import rules_materials as mixed_materials
import rules_exploration_magic as exploration_magic
