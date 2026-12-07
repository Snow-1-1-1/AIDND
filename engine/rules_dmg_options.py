"""Optional character examples from the local 2014 DMG (PDF pp.74–75, 213)."""
from engine import attacks
from engine import checks
from engine import damage
from engine import initiative
from engine import rules_conditions
from engine import rules_effects
from engine import rules_spell_hits
from functools import lru_cache
import re
import unicodedata

from books import library


RACES={"雅灵":"dex dex int","阿斯莫":"wis cha cha"}
RACIAL_LANGUAGE={"雅灵":"精灵语","阿斯莫":"天界语"}
SUBCLASSES={"死亡领域":("牧师",1),"破誓者":("圣武士",3)}
ALIASES={"艾拉德林":"雅灵","埃拉德林":"雅灵","天裔":"阿斯莫","阿萨玛":"阿斯莫","eladrin":"雅灵","aasimar":"阿斯莫",
         "oathbreaker":"破誓者","death domain":"死亡领域"}
OPTIONS={**RACES,**SUBCLASSES}
ANCHORS={"雅灵":("dmg:r213-186",),"阿斯莫":("dmg:r213-865",),
         "死亡领域":("dmg:r74-556","dmg:r74-366","dmg:r74-851","dmg:r74-1149"),
         "破誓者":("dmg:r74-1716","dmg:r74-366","dmg:r74-1854","dmg:r75-0")}
TRAITS={"雅灵":"黑暗视觉 敏锐感官 精类血统 出神 精灵武器训练 妖精步伐","阿斯莫":"黑暗视觉 天界抗性 天界遗赠"}
PATHS={"死亡领域":{1:("军用武器熟练","收割者"),2:("死亡之触",),6:("命定毁伤",),8:("神圣打击",),17:("精通收割者",)},
       "破誓者":{3:("控制亡灵","恐怖显现"),7:("憎恨灵光",),15:("超然抗性",),20:("恐惧之王",)}}
FEATURE_REF={"军用武器熟练":"dmg:r74-1097","收割者":"dmg:r74-1149","死亡之触":"dmg:r74-1254","命定毁伤":"dmg:r74-1379",
             "神圣打击":"dmg:r74-1468","精通收割者":"dmg:r74-1583","控制亡灵":"dmg:r75-0","恐怖显现":"dmg:r75-0",
             "憎恨灵光":"dmg:r75-417","超然抗性":"dmg:r75-560","恐惧之王":"dmg:r75-626","妖精步伐":"dmg:r213-186","天界遗赠":"dmg:r213-865"}
ALIGNMENTS=("守序善良","中立善良","混乱善良","守序中立","绝对中立","中立","混乱中立","守序邪恶","中立邪恶","混乱邪恶","邪恶")
SCHEMA="""可选《城主指南》PDF第213页：雅灵（精灵亚种）和阿斯莫（种族）。第74–75页：死亡领域（邪恶牧师1级）、破誓者（邪恶圣武士职业等级至少3级，为追求黑暗野心或效力邪恶力量已打破神圣誓言，须给出具体背誓事实 oath_event）。只在玩家明确选用且 DM 同意时使用；create/level/multiclass/oathbreak 提交 dm_approved:true，并先查该选项原文。可传 alignment（如中立邪恶）、choices.收割者:[死灵戏法]。已宣誓的圣武士可用 oathbreak(actor,subclass:"破誓者",oath_event,alignment,dm_approved:true) 以破誓者特性替换原誓言。攻击命中时的死亡之触传 attack.death_touch:true；神圣打击传 attack.divine_strike:true。"""
DETAILS={"雅灵":"精灵敏捷 +2，智力 +1。具备精灵基础特质与武器训练，可在每次短休或长休间以妖精步伐施展一次迷踪步。",
         "阿斯莫":"感知 +1，魅力 +2。黑暗视觉 60 尺，抗黯蚀与光耀伤害。天界遗赠以魅力施法：1级知晓光亮术，3级可施展次级复原术，5级可施展3环昼明术。后两者各有一次独立使用次数，完成长休后恢复。",
         "死亡领域":"邪恶牧师从1级起可选。获得军用武器熟练、一个死灵戏法和随等级解锁的领域法术。须经 DM 同意。",
         "破誓者":"职业等级至少3级的邪恶圣武士，为黑暗野心或邪恶力量背弃神圣誓言后可选。替换原誓言法术和特性。须经 DM 同意。"}


def canonical(name):
    return ALIASES.get(str(name).casefold(),name)


def mentions(text):
    text=str(text).casefold()
    return {name for name in OPTIONS if name in text}|{name for alias,name in ALIASES.items() if alias in text}


def references(text):
    ids=[sid for name in OPTIONS if name in mentions(text) for sid in ANCHORS[name]]
    if re.search("赎罪|救赎|悔改|恢复圣誓|重立誓言",str(text)):ids.append("dmg:r75-958")
    ids.extend(sid for name,sid in FEATURE_REF.items() if name in str(text))
    return [src for sid in dict.fromkeys(ids) if (src:=library.read(sid))]


def approval(state,op,sources,user_request):
    """Called on a transactional state copy, before selecting optional builds."""
    op=op.copy()
    op.pop("_dmg_selected",None);op.pop("_selected_alignment",None)
    kind=op.get("op")
    if kind not in {"create","level","multiclass","oathbreak"}:return op
    c={} if kind=="create" else state["party"].get(op.get("actor","hero"),{})
    requested=set()
    for key,choices in (("race",RACES),("subclass",SUBCLASSES)):
        if key not in op:continue
        op[key]=canonical(op[key])
        if key=="race" and op[key] in RACES and not (op.get("dm_approved") or op.get("race_book")=="dmg"
                or state.get("book_options",{}).get(op[key]) or any(h.get("id") in ANCHORS[op[key]] for h in sources)):
            from books.supplements import RACES as expanded
            if op[key] in expanded:continue
        if op[key] in choices and (key=="race" or op[key] not in c.get("subclasses",{}).values()):requested.add(op[key])
    if not requested:return op
    ids={h["id"] for h in sources}
    for choice in requested:
        setting=state.get("book_options",{}).get(choice,{})
        enabled=bool(setting.get("enabled") and setting.get("source") in ANCHORS[choice])
        if user_request is not None:
            checks.require(choice in mentions(user_request),f"请玩家明确选用《城主指南》的{choice}，或确认刚讨论的这项选择。")
            denied=re.search(fr"(?:不要|别用|不选|不使用|不采用|不想选)(?:这个|这个选项|种族|子职)?\s*{re.escape(choice)}",user_request)
            checks.require(not denied,"该可选条目已被玩家排除。")
        checks.require(op.get("dm_approved") is True or enabled,"该可选条目须有 DM 的明确同意。")
        checks.require(ANCHORS[choice][0] in ids or enabled,"请先查阅城主指南中"+choice+"的原书条目。")
    prior=c.get("alignment","")
    align=op.get("alignment",prior)
    if requested & SUBCLASSES.keys():
        checks.require(align in ALIGNMENTS and align.endswith("邪恶"),"仅邪恶阵营可以选择该反派子职，须明确角色阵营。")
        if user_request is not None and align!=prior:
            checks.require("邪恶" in user_request or re.search(r"\b(?:evil|[lcn]e)\b",user_request,re.I),"邪恶阵营须由玩家明确选择或来自已记录的角色卡。")
    if "破誓者" in requested:
        story=op.get("oath_event")
        checks.require(isinstance(story,str) and 4<=len(story.strip())<=400,"请说明角色为黑暗野心或邪恶势力背弃哪项誓言。")
        if user_request is not None:
            checks.require(re.search(r"背弃|违背|背叛|打破.{0,10}誓|破坏.{0,8}誓|背誓|违誓|弃誓|背约",user_request),
                      "破誓者需要玩家确认已发生的背誓经历。")
    op["_dmg_selected"]={name:{"source":ANCHORS[name][0],"dm_approved":True} for name in sorted(requested)}
    if requested & SUBCLASSES.keys():op["_selected_alignment"]=align
    return op


def accept_on_card(card,op):
    if op.get("_dmg_selected"):
        card.setdefault("dmg_options",{}).update(op["_dmg_selected"])
    if op.get("_selected_alignment"):
        card["alignment"]=op["_selected_alignment"]
    if "破誓者" in op.get("_dmg_selected",{}):
        card["oath_event"]=op["oath_event"].strip()


def request_with_confirmation(ctx):
    current=ctx.get("输入","")
    if re.search(r"取消|不用|别用|不选",current):return current
    # A short explicit acceptance can refer to the immediately preceding
    # proposal, including a prior question requesting the character's alignment.
    if re.search(r"同意|确认|就按|是的|就选|采用|没错|继续建卡|我选|邪恶|背弃|违背",current):
        history=ctx.get("近期对话",[])[-4:]
        current="\n".join([*(m.get("text","") for m in history),current])
    return current


@lru_cache(maxsize=4)
def grant_spells(sub):
    from books.catalog import spell_details
    source=library.read(ANCHORS[sub][2])
    body=unicodedata.normalize("NFKC",source["text"]).replace("⺫","目")
    rows=re.findall(r"(?ms)^(\d+)(?:st|rd|th)\s+(.*?)(?=^\d+(?:st|rd|th)\s+|\Z)",body)
    grants=[]
    for threshold,text in rows:
        names=re.findall(r"[\u3400-\u9fff]+(?:/[\u3400-\u9fff]+)*",text)
        if len(names)!=2 or any(n not in spell_details() for n in names):
            raise ValueError("无法核对可选子职的法术表，请查原页。")
        grants.append((int(threshold),tuple(names)))
    if len(grants)!=5:raise ValueError("可选子职法术表缺行。")
    return grants


def reached(card,job,op):
    from engine import rules_build as build
    from engine import rules_paths as paths
    from books.catalog import tables, spell_details
    sub=card["subclasses"].get(job)
    if sub not in SUBCLASSES:return
    level=card["class_levels"][job]
    card["subclass_features"][job]=[s for lv,feats in PATHS[sub].items() if level>=lv for s in feats]
    card.setdefault("feature_sources",{}).update({s:FEATURE_REF[s] for s in card["subclass_features"][job]})
    if sub=="死亡领域" and level==1 and "收割者" not in card["choices"]:
        pool={spell for spells in tables()[0].values() for spell,rank in spells.items() if rank==0 and "死灵" in spell_details()[spell]["school"] and spell not in card["spells"]}
        choice=paths.pick(card,op,"收割者",1,sorted(pool))[0]
        build.innate(card,choice,0,"wis","收割者")
    view=build.book_view(card,job)
    view["domain_spells"]={name:rank for rank,(lv,names) in enumerate(grant_spells(sub),1) if level>=lv for name in names}
    build.store_book(card,job,view)
    if sub=="破誓者" and level>=20:
        card["resources"].setdefault("恐惧之王",{"max":1,"remaining":1,"rest":"long"})


def racial_grants(c):
    from engine import rules_build as build
    if c["race"]=="雅灵":
        build.innate(c,"迷踪步",2,"int","妖精步伐","妖精步伐")
        c["resources"]["妖精步伐"]["rest"]="short"
    if c["race"]=="阿斯莫":
        build.innate(c,"光亮术",0,"cha","天界遗赠")
        for lv,spell,rank in ((3,"次级复原术",2),(5,"昼明术",3)):
            if c["level"]>=lv:build.innate(c,spell,rank,"cha","天界遗赠","天界遗赠·"+spell)


def oathbreak(state,op,out):
    c=checks.actor(state,op.get("actor","hero"))
    lv=c.get("class_levels",{}).get("圣武士",0)
    old=c.get("subclasses",{}).get("圣武士")
    checks.require(lv>=3 and old and old!="破誓者","已有圣誓且圣武士职业等级至少3级才能转为破誓者。")
    checks.require("破誓者" in op.get("_dmg_selected",{}),"需明确选择并经 DM 同意。")
    accept_on_card(c,op)
    c["oath_history"]=[*c.get("oath_history",[]),{"previous":old,"deity":c.get("deity",""),"event":c["oath_event"],"minutes":state["minutes"]}]
    if c.get("oath_atonement",{}).get("stage")=="restored":
        c["oath_atonement"].update(stage="forfeited",second_breach=c["oath_event"],forfeited_at=state["minutes"])
    c["subclasses"]["圣武士"]="破誓者"
    if c["class"]=="圣武士":c["subclass"]="破誓者"
    reached(c,"圣武士",op)
    out.append(f"{c['name']}背弃{old}，经 DM 同意采用破誓者，原誓言法术与特性已替换（城主指南 PDF 74–75）。")


def has(card,name):
    return any(name in feats for feats in card.get("subclass_features",{}).values())


def attack_targets(state,op,spell,rank,owner,first,count):
    c=checks.actor(state,op.get("actor","hero"))
    ids=op.get("targets") or [first]
    reaper=(spell=="冻寒之触" and has(c,"收割者") or spell in {"致伤术","致病射线"} and rank<=5 and has(c,"精通收割者"))
    if len(ids)>1 and reaper:
        checks.require(len(ids)==2 and len(set(ids))==2 and (not first or first in ids),"收割者须指定两个不同生物。")
        positions=state["combat"].get("positions",{})
        checks.require(all(t in positions for t in ids) and attacks.distance(state,*ids)<=5,"须核实两个收割目标实际彼此相距5尺以内。")
        return ids
    if spell=="魔能爆" and len(ids)>1:
        checks.require(len(ids)==count,"魔能爆每道射线须有目标。")
        return ids
    checks.require(len(ids)==1,"此法术本次只能指定一个生物。")
    return [ids[0]]*count


def after_weapon_hit(state,op,melee,weapon,critical,out):
    from engine import rules_combat
    key=op.get("actor","hero");target=op["target"];c=checks.actor(state,key)
    if not op.get("death_touch") and not op.get("divine_strike"):return
    lv=c.get("class_levels",{}).get("牧师",0)
    if op.get("death_touch"):
        checks.require(has(c,"死亡之触") and melee,"死亡之触需要已解锁的死亡领域和命中的近战攻击。")
        res=c["resources"]["引导神力"]
        checks.require(res["remaining"]>0,"引导神力次数已用完。")
        res["remaining"]-=1
        damage.harm(state,target,5+2*lv,out,key,damage_type="黯蚀",bypass_resistance=has(c,"命定毁伤"))
        out.append("死亡之触消耗一次引导神力。")
    if op.get("divine_strike"):
        checks.require(has(c,"神圣打击") and weapon!="徒手","死亡领域的神圣打击须用武器命中。")
        combat=state["combat"]
        checks.require(not combat.get("active") or combat["order"][combat["index"]]==key,"神圣打击只能在自己的回合触发。")
        checks.require(rules_combat.once(state,key,"死亡领域·神圣打击"),"每个自己的回合只能触发一次神圣打击。")
        amount=attacks.damage_roll(state,"2d8" if lv>=14 else "1d8",out,"死亡领域·神圣打击",critical)
        damage.harm(state,target,amount,out,key,damage_type="黯蚀")


def activity_source(unit):
    return rules_spell_hits.current_creature_type(unit)


def hate_bonus(state,key,melee):
    if not melee:return 0
    actor=checks.actor(state,key)
    values=[]
    for paladin,c in state["party"].items():
        if not has(c,"憎恨灵光") or c["status"]!="alive":continue
        if key==paladin or activity_source(actor) in {"不死生物","亡灵","邪魔"}:
            radius=30 if c["class_levels"]["圣武士"]>=18 else 10
            pos=state["combat"].get("positions",{})
            if key==paladin or key in pos and paladin in pos and attacks.distance(state,key,paladin)<=radius:
                values.append(max(1,checks.mod(c,"cha")))
    return max(values,default=0)


def class_feature(state,op,out):
    """Active oath powers validate the actual target, resource, distance and save."""
    from fractions import Fraction
    key=op.get("actor","hero");c=checks.actor(state,key);name=op.get("name")
    if not has(c,name):return False
    if name not in {"控制亡灵","恐怖显现","恐惧之王"}:
        return False
    lv=c["class_levels"]["圣武士"];dc=8+checks.proficiency(c)+checks.mod(c,"cha")
    targets=op.get("targets") or ([op["target"]] if op.get("target") else [])
    checks.require(isinstance(targets,list) and len(set(targets))==len(targets),"目标须为不重复的生物列表。")
    if name=="恐惧之王":
        if op.get("mode")=="strike":
            checks.require(name in rules_effects.effect_names(c) and len(targets)==1 and attacks.distance(state,key,targets[0])<=30,"幽影突袭须有仍在持续的灵光和30尺内的一个目标。")
            initiative.spend(state,key,"bonus");t=targets[0]
            hit,face=checks.d20(state,out,"幽影近战法术攻击",dc-8,checks.actor(state,t)["ac"],op.get("advantage",0),
                           attack=True,actor_key=key,target_key=t)
            if hit:
                critical=face==20 or rules_conditions.critical_near(state,key,t)
                damage.harm(state,t,attacks.damage_roll(state,f"3d10{checks.mod(c,'cha'):+}",out,"恐惧之王",critical),out,key,critical,damage_type="黯蚀",attack_hit=True)
        else:
            res=c["resources"][name]
            checks.require(res["remaining"]>0,"恐惧之王需要完成一次长休才能再次激活。")
            checks.require(all(attacks.distance(state,key,t)<=30 for t in targets),"只能指定灵光范围内的生物。")
            initiative.spend(state,key,"action");res["remaining"]-=1
            c["effects"].append({"name":name,"caster_id":key,"until":state["minutes"]+1,"source":"dmg:r75-626","protected":[key,*targets]})
            out.append("恐惧之王持续1分钟，30尺内明亮光照降为微光。")
        return True
    checks.require(targets and all(attacks.distance(state,key,t)<=30 for t in targets),"引导神力须指定30尺内的生物。")
    if name=="控制亡灵":
        checks.require(len(targets)==1,"只能控制一个不死生物。")
        unit=checks.actor(state,targets[0])
        checks.require(activity_source(unit) in {"不死生物","亡灵"},"目标数据块不属于不死生物。")
        line=re.search(r"第\s*(\d+)\s*行",unit.get("source",""))
        src=library.entry(f"monster:L{line[1]}:1") if line else None
        cr=re.search(r"\*\*CR\*\*\s*(\d+(?:/\d+)?)",(src or {}).get("text",""))
        checks.require(cr,"需核实目标数据块中的挑战等级。")
        immune=Fraction(cr[1])>=lv
        checks.require(rules_conditions.sees_unit(state,key,targets[0],attacks.distance(state,key,targets[0])),"控制亡灵须看见目标。")
    res=c["resources"]["引导神力"]
    checks.require(res["remaining"]>0,"引导神力次数已用完。")
    initiative.spend(state,key,"action");res["remaining"]-=1
    if name=="控制亡灵":
        for ident,unit in rules_effects.all_units(state).items():
            if any(e.get("source")==name and e.get("caster_id")==key for e in unit.get("effects",[])):
                rules_effects.remove(state,ident,lambda e:e.get("source")==name and e.get("caster_id")==key)
        if immune:
            out.append(f"{checks.actor(state,targets[0])['name']}免疫本次控制亡灵。")
            return True
    for t in targets:
        u=checks.actor(state,t)
        if name=="恐怖显现" and (not rules_conditions.sees_unit(state,t,key,attacks.distance(state,t,key)) or rules_spell_hits.immunity(u,"恐慌")):continue
        passed,_=checks.d20(state,out,u["name"]+" 感知豁免",checks.save_bonus(state,t,"wis"),dc,
                       actor_key=t,save_ability="wis")
        if passed:continue
        fx={"caster_id":key,"source":name,"name":name if name=="控制亡灵" else "恐慌","until":state["minutes"]+(1440 if name=="控制亡灵" else 1)}
        if name=="恐怖显现":fx.update(repeat_dc=dc,repeat_ability="wis",repeat_beyond=30)
        u.setdefault("effects",[]).append(fx);out.append(f"{u['name']}受到{name}。")
    return True


def dread_auras(state):
    for key,c in state["party"].items():
        for fx in c.get("effects",[]):
            if fx.get("name")=="恐惧之王" and fx.get("until",0)>state["minutes"]:yield key,fx


def dread_start(state,key,out):
    unit=checks.actor(state,key)
    for owner,_ in dread_auras(state):
        if key not in state["enemies"] or attacks.distance(state,owner,key)>30:continue
        if any(e.get("caster_id")==owner for e in rules_conditions.origins(unit,"恐慌")):
            damage.harm(state,key,attacks.damage_roll(state,"4d10",out,"恐惧之王"),out,owner,damage_type="心灵")


def shadowed(state,target):
    return any(target in fx["protected"] and attacks.distance(state,owner,target)<=30 for owner,fx in dread_auras(state))
