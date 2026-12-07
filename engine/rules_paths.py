"""PHB paths, optional feature choices, and field-level mechanical grants."""
from engine import attacks
from engine import characters
from engine import checks
from engine import damage
from engine import initiative
from engine import rules_build
from engine import rules_conditions
from engine import rules_d4
from engine import rules_divination
from engine import rules_dmg_options
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_images
from engine import rules_message
from engine import rules_rage
from engine import rules_silence
from engine import rules_spell_hits
from engine import rules_weapon_bond
import re
from functools import lru_cache
from books.library import page
from engine import rules_combat
from engine import rules_build as build
from books.catalog import CASTER, SKILL, tables, spell_details


# Entries follow the levels in PATH_LEVELS (e.g. wizard 2/6/10/14).
PATHS={
"狂战士道途":"狂怒|无我狂暴|威慑之姿|报偿","图腾武者道途":"精魄寻者 图腾精魄|兽之形|精魄行者|图腾同调",
"逸闻学院":"附赠熟练项 语出惊人|额外魔法奥秘|超凡技艺","勇气学院":"附赠熟练项 战斗激励|额外攻击|战斗魔法",
"知识领域":"知识祝福|岁月知识|读心|强力施法|透视过去","生命领域":"附赠熟练项 生命门徒|维持生命|神佑医者|神圣打击|极效治疗","光明领域":"附赠戏法 守御闪光|黎明曙光|精通闪光|强力施法|光冕","自然领域":"自然侍僧 附赠熟练项|魅惑动植物|抑制元素|神圣打击|自然大师","风暴领域":"附赠熟练项 风暴狂怒|毁灭狂怒|雷鸣打击|神圣打击|风暴降生","诡术领域":"诡术祝福|召唤分身|幽影斗篷|神圣打击|精通分身","战争领域":"额外熟练项 战争祭司|导引打击|战神祝福|神圣打击|战斗化身",
"大地结社":"附赠戏法 自然恢复|大地行者|自然之护|自然庇护所","月亮结社":"战斗荒野形态 结社形态|原初打击|元素荒野形态|千面相",
"勇士":"精通重击|运动健将|额外战斗风格|高效重击|生还者","战斗大师":"卓越战技 战争学徒|知己知彼|精通卓越战技|坚韧|精通卓越战技","奥法骑士":"施法 武器联结|战争魔法|秘法打击|秘法冲锋|精通战争魔法",
"散打宗":"散打技巧|混元体|宁神境|渗透劲","暗影宗":"暗影技艺|暗影步|幽影斗篷|灵机一斩","四象宗":"四象门徒|四象门徒|四象门徒|四象门徒",
"奉献之誓":"圣誓法术 神圣武器 驱散不洁|奉献灵光|纯净之魂|至圣光轮","古贤之誓":"圣誓法术 自然之怒 驱散无信者|守御灵光|不灭哨卫|上古斗士","复仇之誓":"圣誓法术 破胆斥喝 仇敌誓言|坚韧复仇|复仇之魂|复仇天使",
"猎人":"猎物|防守战术|多重攻击|高效猎人防术","驯兽师":"游侠伴侣|特殊训练|兽性狂怒|法术共享",
"盗贼":"快手 梁上君子|极效潜行|使用魔法装置|窃盗本能","刺客":"附赠熟练项 暗杀|专业渗透|冒充者|致命一击","诡术师":"施法 法师之手诈术|诡术伏击|万能诡术|法术窃贼",
"龙族血脉":"巨龙先祖 龙族体魄|元素亲和|龙翼|真龙姿态","狂野魔法":"狂野魔法浪涌 混乱之潮|扭曲幸运|操控混沌|法术轰击",
"至高妖精":"扩展法术列表 妖精仪态|雾遁|斗转星移|幻影黑幕","邪魔":"扩展法术列表 黑暗赐福|黑暗强运|邪魔体魄|直坠噩梦","旧日支配者":"扩展法术列表 唤醒心灵|熵光结界|思维之盾|创造奴仆",
"防护学派":"防护学者 奥术守御|投射守御|精通防护|法术抗性","咒法学派":"咒法学者 次级咒术|王车易位|咒法专注|强韧召唤","预言学派":"预言学者 预兆|预言专家|天眼通|高等预兆","附魔学派":"附魔学者 催眠凝视|直觉魅惑|分裂附魔|编演记忆","塑能学派":"塑能学者 法术塑形|强力戏法|强效塑能|超限导能","幻术学派":"幻术学者 精通次级幻影|易变幻象|幻影化形|亦真亦幻","死灵学派":"死灵学者 惧怖收割|不死奴仆|不死适应|命令亡灵","变化学派":"变化学者 次级炼金|变化师之石|变形生物|变化宗师"}
PATH_LEVELS={"野蛮人":[3,6,10,14],"吟游诗人":[3,6,14],"牧师":[1,2,6,8,17],"德鲁伊":[2,6,10,14],"战士":[3,7,10,15,18],"武僧":[3,6,11,17],"圣武士":[3,7,15,20],"游侠":[3,7,11,15],"游荡者":[3,9,13,17],"术士":[1,6,14,18],"邪术师":[1,6,10,14],"法师":[2,6,10,14]}
OATH={"奉献之誓":"防护善恶 庇护术 次级复原术 诚实之域 希望信标 解除魔法 行动自如 信仰守卫 通神术 焰击术","古贤之誓":"诱捕打击 动物交谈 月华之光 迷踪步 植物滋长 防护能量伤害 冰风暴 石肤术 问道自然 树跃术","复仇之誓":"灾祸术 猎人印记 人类定身术 迷踪步 加速术 防护能量伤害 放逐术 任意门 怪物定身术 探知"}
PATRON={"至高妖精":"妖火 睡眠术 安定心神 魅影之力 闪现术 植物滋长 支配野兽 高等隐形术 支配人类 伪装术","邪魔":"燃烧之手 命令术 目盲/耳聋术 灼热射线 火球术 臭云术 火焰护盾 火墙术 焰击术 圣居","旧日支配者":"不谐低语 塔莎狂笑术 侦测思想 魅影之力 鹰眼术 短讯术 支配野兽 艾伐黑触手 支配人类 心灵遥控"}
LAND={"极地":"人类定身术 荆棘丛生 雪雨暴 缓慢术 行动自如 冰风暴 问道自然 寒冰锥","海岸":"镜影术 迷踪步 水下呼吸 水上行走 操控水体 行动自如 召唤元素生物 探知","荒漠":"朦胧术 沉默术 造粮术 防护能量伤害 枯萎术 幻景 疫病虫群 石墙术","森林":"树肤术 蛛行术 召雷术 植物滋长 预言术 行动自如 问道自然 树跃术","草原":"隐形术 行动无踪 昼明术 加速术 预言术 行动自如 托梦术 疫病虫群","山地":"蛛行术 荆棘丛生 闪电束 融身入石 塑石术 石肤术 穿墙术 石墙术","沼泽":"黑暗术 马友夫强酸箭 水上行走 臭云术 行动自如 生物定位术 疫病虫群 探知","幽暗地域":"蛛行术 蛛网术 气化形体 臭云术 高等隐形术 塑石术 死云术 疫病虫群"}
MANEUVERS="指挥官奇袭 缴械攻击 扰乱打击 灵巧步法 诡诈攻击 挑衅攻击 突刺攻击 灵动攻击 恐吓攻击 格挡 精准攻击 推撞攻击 鼓舞 反击 横扫攻击 摔绊攻击".split()
META="谨慎法术 远程法术 强效法术 延效法术 升阶法术 瞬发法术 精妙法术 孪生法术".split()
HUNTER={3:"巨像屠夫 巨人杀手 灭族者",7:"冲出重围 多重防御 钢铁意志",11:"箭雨 剑刃风暴",15:"反射闪避 逆流而上 直觉闪避"}


@lru_cache
def invocations():
    data=(page("phb",110)+"\n"+page("phb",111)).split("魔能祈唤 Eldritch Invocations")[-1]
    result={}
    for m in re.finditer(r"^([\u3400-\u9fff]{2,10}) [A-Z][A-Za-z’ ':-]+\n(?:先决条件[：:]([^\n]+))?",data,re.M):
        result[m[1]]=m[2] or ""
    return result


def pick(c,op,name,count,options):
    chosen=c["choices"].get(name,[])
    picks=build.select(op.get("choices",{}).get(name),count,options,name,chosen)
    c["choices"][name]=chosen+picks
    return picks


def refresh(c,job,op,start=False):
    n=c["class_levels"][job];sub=c["subclasses"].get(job,"")
    if not start: c.setdefault("subclass_features",{})
    c.setdefault("subclass_features",{})[job]=[s for lv,labels in zip(PATH_LEVELS.get(job,()),PATHS.get(sub,"").split("|")) if n>=lv for s in labels.split()]
    from books.supplements import FEATURES
    if sub in FEATURES:c["subclass_features"][job]=[name for level,name in FEATURES[sub] if level<=n]
    if sub in rules_dmg_options.SUBCLASSES:rules_dmg_options.reached(c,job,op)
    if job=="游侠":
        from engine import rules_ranger
        rules_ranger.grant(c,n,op)
    if sub=="猎人" and n in HUNTER: pick(c,op,PATHS[sub].split("|")[[3,7,11,15].index(n)],1,HUNTER[n].split())
    if sub=="龙族血脉" and n==1:
        pick(c,op,"巨龙先祖",1,build.DRAGONS)
        build.grant_draconic_language(c)
    if sub=="图腾武者道途" and n in {3,6,14}: pick(c,op,"图腾"+str(n),1,["熊","鹰","狼"])
    if sub=="战斗大师" and n in {3,7,10,15}:
        pick(c,op,"战技",3 if n==3 else 2,MANEUVERS)
        if n==3 and "战争学徒" in op.get("choices",{}) and not c["choices"].get("战争学徒"):
            artisan=build.select(op["choices"]["战争学徒"],1,build.ARTISAN,"战争学徒工匠工具",c.get("tools",[]))
            c["choices"]["战争学徒"]=artisan;c["tools"].extend(artisan)
        cap=4+int(n>=7)+int(n>=15);old=c["resources"].get("卓越骰",{})
        c["resources"]["卓越骰"]={"max":cap,"remaining":cap-old.get("max",0)+old.get("remaining",0),"rest":"short"}
    if job=="术士" and n in {3,10,17}: pick(c,op,"超魔法",2 if n==3 else 1,META)
    if job=="邪术师":
        if n==3:
            pact=pick(c,op,"魔契恩泽",1,["刃之魔契","链之魔契","书之魔契"])[0]
            if pact=="书之魔契":
                c["inventory"]["影之书"]=1
                for s in pick(c,op,"魔契戏法",3,list(dict.fromkeys(s for pool in tables()[0].values() for s,k in pool.items() if not k))):
                    build.innate(c,s,0,"cha","书之魔契")
            if pact=="链之魔契": build.innate(c,"获得魔宠",1,"cha","链之魔契")
        if n in {2,5,7,9,12,15,18}:
            pool=[]
            for label,req in invocations().items():
                lvl=re.search(r"第\s*(\d+)\s*级",req)
                if lvl and int(lvl[1])>n or "魔能爆" in req and "魔能爆" not in c["spells"]: continue
                if "魔契" in req and not any(x in req for x in c["choices"].get("魔契恩泽",[])): continue
                pool.append(label)
            for choice in pick(c,op,"魔能祈唤",2 if n==2 else 1,pool):
                free={"幽影护甲":"法师护甲","野兽之语":"动物交谈","魔能视界":"侦测魔法","邪魔活力":"虚假生命","千面之脸":"易容术","万形之主":"变身术","迷雾幻影":"无声幻影","超凡跳跃":"跳跃术","星移步法":"浮空术","坟墓低语":"死者交谈"}
                if choice in free: build.innate(c,free[choice],next((v[free[choice]] for v in tables()[0].values() if free[choice] in v),1),"cha",choice)
                if choice=="诱导话术": c["skills"]=list(dict.fromkeys(c["skills"]+["欺瞒","游说"]))
        if n in {11,13,15,17}:
            rank=(n+1)//2
            s=pick(c,op,"玄奥秘法"+str(rank),1,[s for s,k in tables()[0]["邪术师"].items() if k==rank])[0]
            build.innate(c,s,rank,"cha","玄奥秘法","玄奥秘法·"+s)
    if sub=="大地结社" and n==2: pick(c,op,"大地结社",1,LAND)
    if sub=="知识领域" and n==1:
        from engine import knowledge_domain
        reserved=op.get("feat_choices",{}).get("languages",[]) if op.get("feat")=="语言学家" else []
        knowledge_domain.choose_languages(c,op.get("choices",{}).get(knowledge_domain.LANGUAGE_CHOICE),reserved=reserved)
        extra=pick(c,op,"知识祝福",2,knowledge_domain.BLESSING_SKILLS)
        c["skills"]=list(dict.fromkeys(c["skills"]+extra));c["expertise"]=list(dict.fromkeys(c.get("expertise",[])+extra))
    if sub in {"光明领域","自然领域","大地结社"} and n==(2 if sub=="大地结社" else 1):
        pool=["光亮术"] if sub=="光明领域" else [s for s,k in tables()[0]["德鲁伊"].items() if k==0 and s not in c["spells"]]
        spell=pick(c,op,"附赠戏法",1,pool)[0];build.innate(c,spell,0,"wis",sub)
    if sub in OATH or sub=="大地结社":
        land=c["choices"].get("大地结社",["极地"])[0]
        names=OATH[sub].split() if sub in OATH else LAND[land].split()
        unlock=[3,5,9,13,17] if sub in OATH else [3,5,7,9]
        view=build.book_view(c,job)
        view["domain_spells"]={s:i//2+(1 if sub in OATH else 2) for i,s in enumerate(names) if n>=unlock[i//2]}
        build.store_book(c,job,view)
    if sub=="逸闻学院" and n==3:
        c["skills"]+=build.select(op.get("choices",{}).get("学识技能"),3,SKILL,"附赠技能",c["skills"])
    if sub=="刺客" and n==3:
        c["tools"]=list(dict.fromkeys(c["tools"]+["易容工具","毒药工具"]))


def feature(state,op,out):
    key=op.get("actor","hero");c=checks.actor(state,key);name=op.get("name")
    checks.require(name!="不屈","不屈须在豁免失败后选择重掷。")
    if name in {"狂暴","结束狂暴"}:return rules_rage.feature(state,op,out)
    if rules_dmg_options.class_feature(state,op,out):return
    from engine import feature_catalog as feature_rules
    allowed=feature_rules.owned(c)
    checks.require(name in allowed,"该角色尚未获得此能力："+str(name))
    if name==rules_message.MIND:return rules_message.awakened_mind(state,op,out,key)
    if name=="心如止水":
        choices=rules_conditions.all_names(c)&{"魅惑","恐慌"}
        cure=op.get("condition") or (next(iter(choices)) if len(choices)==1 else None)
        checks.require(cure in choices and feature_rules.monk_level(c)>=7,"请选择自身正在承受的魅惑或恐慌")
        initiative.spend(state,key,"action")
        rules_conditions.clear(state,key,cure,{},out)
        return
    if name=="龙翼":
        mode=op.get("mode","extend")
        checks.require(mode in {"extend","dismiss"},"龙翼请选择展开或收起。")
        extending=mode=="extend"
        checks.require(extending!=bool(c.get("dragon_wings")),"龙翼已经处于该状态。")
        if extending:
            checks.require(not c.get("armor") or c["armor"] in c.get("wing_fitted_armor",[]),"须卸下护甲或穿着已记录为龙翼特制的护甲。")
        initiative.spend(state,key,"bonus")
        if extending:
            c["dragon_wings"]=True
            out.append(f"{c['name']}展开龙翼，当前飞行速度为 {rules_effects.speed(c)} 尺。")
        else:
            c.pop("dragon_wings",None)
            out.append(f"{c['name']}收起了龙翼。")
        return
    if name=="武器联结":return rules_weapon_bond.action(state,op,out)
    if name in {"岁月知识","知识祝福"}:
        from engine import knowledge_domain
        return knowledge_domain.apply(state,op,out)
    def consume(resource,n=1):
        res=c["resources"].get(resource)
        checks.require(res and res["remaining"]>=n,f"{resource}不足，需要{n}")
        res["remaining"]-=n
    if name=="净化之触":
        target=op.get("target",key)
        recipient=checks.actor(state,target)
        source=op.get("spell")
        checks.require(c.get("class_levels",{}).get("圣武士",0)>=14,"净化之触需要14级圣武士")
        checks.require(target==key or op.get("willing") is True and attacks.distance(state,key,target)<=5,"目标须自愿且在触及范围")
        checks.require(source in spell_details() and any(e.get("source")==source for e in recipient["effects"]),"feature.spell须指定目标身上的一个法术")
        cap=max(1,checks.mod(c,"cha"))
        c["resources"].setdefault(name,{"max":cap,"remaining":cap,"rest":"long"})
        consume(name)
        initiative.spend(state,key,"action")
        rules_effects.remove(state,target,lambda fx:fx.get("source")==source)
        out.append(f"{recipient['name']}身上的{source}被解除。")
        return
    if name in {"颤栗掌","渗透劲"}:
        target=op.get("target")
        victim=checks.actor(state,target)
        mark=next((e for e in victim["effects"] if e.get("vibrations")==key),None)
        if op.get("mode")=="release":
            checks.require(mark and victim.get("plane")==c.get("plane"),"目标须在同一位面且带有震劲")
            initiative.spend(state,key,"action")
            victim["effects"].remove(mark)
            dc=8+checks.proficiency(c)+checks.mod(c,"wis")
            passed=checks.d20(state,out,"震劲体质豁免",checks.save_bonus(state,target,"con"),dc,actor_key=target,save_ability="con")[0]
            if passed:damage.harm(state,target,attacks.damage_roll(state,"10d10",out,name),out,key,damage_type="黯蚀")
            else:damage.harm(state,target,victim["hp"]+victim.get("temp_hp",0),out,key)
        else:
            last=state["combat"].get("last_weapon_attack",{})
            checks.require(last.get("hit") and (last.get("actor"),last.get("target"),last.get("weapon"),last.get("at"))==(key,target,"徒手",state["minutes"]) and not last.get("vibrations"),"需要刚以徒手攻击命中该目标")
            consume("气",3)
            last["vibrations"]=True
            for card in rules_effects.all_units(state).values():
                card["effects"]=[e for e in card.get("effects",[]) if e.get("vibrations")!=key]
            victim["effects"].append({"name":name,"vibrations":key,"until":state["minutes"]+1440*feature_rules.monk_level(c)})
        return
    if name=="空灵体":
        checks.require(feature_rules.monk_level(c)>=18,"空灵体需要18级武僧")
        consume("气",4)
        initiative.spend(state,key,"action")
        rules_effects.remove(state,key,lambda fx:fx.get("source")==name)
        c["effects"].append({"source":name,"name":"隐形","until":state["minutes"]+1})
        out.append(c["name"]+"进入空灵体，一分钟内隐形并获得除力场外的伤害抗性。")
        return
    if name=="维持生命":
        import math
        from engine.rules_spells import life_domain_level
        level=life_domain_level(c)
        checks.require(level>=2,"维持生命需要二级生命领域牧师。")
        checks.require(any(c["inventory"].get(item,0)>0 for item in characters.HOLY_FOCI),"展示圣徽需要持有圣徽。")
        allocations=op.get("allocations")
        checks.require(isinstance(allocations,dict) and allocations,"请为每个目标指定要恢复的生命值。")
        site,origin=rules_silence.location(state,key)
        total=0
        for target,amount in allocations.items():
            unit=checks.actor(state,target)
            place,point=rules_silence.location(state,target)
            if key!=target:
                checks.require(place==site and point is not None and origin is not None and
                          math.dist(rules_silence.coordinates(point),rules_silence.coordinates(origin))<=30,"目标须在同场30尺内。")
            creature=rules_spell_hits.monster_traits(unit.get("source",""))[0] if not rules_forms.active(unit) else "野兽"
            checks.require(unit["status"] not in {"dead","escaped"} and creature not in {"不死生物","不死","亡灵","构装","构装体","构装生物"},"维持生命无法选择该目标。")
            checks.require(type(amount) is int and amount>0 and unit["hp"]+amount<=unit["max_hp"]//2,"分配量须为正整数，治疗后不能超过生命值上限的一半。")
            total+=amount
        checks.require(total<=5*level,f"此次最多分配 {5*level} 点生命值。")
        consume("引导神力")
        initiative.spend(state,key,"action")
        out.append(f"{c['name']}展示圣徽，使用维持生命分配 {total} 点治疗（PHB 第60页）。")
        for target,amount in allocations.items():damage.heal(checks.actor(state,target),amount,out)
        return
    if name=="神圣感知":
        mode=op.get("mode","activate")
        if mode=="activate":
            initiative.spend(state,key,"action");consume(name)
            c["effects"]=[e for e in c["effects"] if e["name"]!=name]
            c["effects"].append({"name":name,"source":"phb:r84-343","until":state["minutes"]+.1,"end_turns":2})
        else:
            checks.require(mode=="sense" and name in rules_effects.effect_names(c),"神圣感知尚未启动或已经结束。")
        out.append(name+"："+rules_divination.read(state,key,name,"sense",op))
        return
    elif name=="魔能掌控":
        checks.require(c["class_levels"].get("邪术师",0)>=20,"需要邪术师 20 级")
        checks.require(not state["combat"].get("active"),"先攻中须按回合完成一分钟祈求。")
        checks.require(c["status"]=="alive" and "失能" not in rules_conditions.all_names(c),"目前无法祈求宗主。")
        pact=c["pact"]
        checks.require(pact["remaining"]<pact["max"],"契约位已满。")
        consume(name)
        initiative.clock(state,1,out)
        checks.require(c["status"]=="alive" and "失能" not in rules_conditions.all_names(c),"祈求未完成。")
        pact["remaining"]=pact["max"]
        c["slots"]=c["slot_max"][:]
        c.pop("pearl_converted",None)
        out.append(f"{c['name']}花一分钟祈求宗主，契约位恢复至 {pact['max']} 个 {pact['rank']} 环位。")
    elif name in {"奥术回想","自然恢复"}:
        checks.require(c.get("short_rest_at")==state["minutes"],"须在短休完成时使用")
        job="法师" if name=="奥术回想" else "德鲁伊"
        consume(name);slots=op.get("ranks")
        checks.require(isinstance(slots,list) and slots and all(type(v) is int and 1<=v<=min(len(c["slots"]),5) for v in slots) and sum(slots)<=(c["class_levels"][job]+1)//2,"回复总环数不能超过职业等级的一半（向上取整），每个不超过5环")
        for rank in slots:
            checks.require(rank<=len(c["slot_max"]) and c["slots"][rank-1]-rules_build.flexible_slots(c,rank)<c["slot_max"][rank-1],"这级法术位已满");c["slots"][rank-1]+=1
    elif name=="灵活施法" or name=="术法点":
        rank=checks.integer(op.get("rank"),1,5 if op.get("mode")=="create" else 9,"环阶")
        if op.get("mode")=="create":
            consume("术法点",[2,3,5,6,7][rank-1]);initiative.spend(state,key,"bonus")
            extra=c.setdefault("flexible_slots",{})
            extra[str(rank)]=extra.get(str(rank),0)+1
            while len(c["slots"])<rank:c["slots"].append(0)
            c["slots"][rank-1]+=1
            out.append(f"{c['name']}生成一个 {rank} 环法术位，剩余 {c['resources']['术法点']['remaining']} 术法点。")
        elif op.get("mode")=="convert":
            res=c["resources"]["术法点"];checks.require(res["remaining"]<res["max"],"术法点已满")
            if not op.get("pact"):
                checks.require(rank<=len(c["slots"]) and c["slots"][rank-1]>0,"缺少该环阶的普通法术位；使用契约位须指定契约位。")
            initiative.spend(state,key,"bonus")
            rules_build.spend_slot(c,rank,op)
            gained=min(rank,res["max"]-res["remaining"])
            res["remaining"]+=gained
            out.append(f"{c['name']}消耗一个 {rank} 环位，恢复 {gained} 术法点，现有 {res['remaining']}/{res['max']}。")
        else: raise ValueError("灵活施法 mode 应为create/convert")
    elif name=="圣疗":
        cures=op.get("cures",[])
        checks.require(isinstance(cures,list) and len(cures)<=20,"请列出本次圣疗要祛除的每种疾病或毒素。")
        t=op.get("target",key);target=checks.actor(state,t)
        if t!=key:
            here,there=(rules_divination.where(state,k) for k in (key,t))
            checks.require(here is not None and there is not None,"圣疗需要触及目标，请先确认双方在现场的位置。")
            checks.require(rules_exploration_magic.separation(here,there)<=5,"圣疗需要触及目标，请先靠近到 5 尺内。")
            rules_d4.clear_path(state,op,key,t,here,there)
        qty=checks.integer(op.get("amount",0 if cures else 1),0,100,"恢复的生命值")
        cost=qty+5*len(cures)
        checks.require(cost>0,"请指定治疗量或要祛除的疾病、毒素。")
        consume(name,cost);initiative.spend(state,key,"action")
        creature=rules_spell_hits.current_creature_type(target)
        if creature in {"不死生物","不死","亡灵","构装","构装体","构装生物"}:
            out.append("这次圣疗未产生可见的治疗效果。")
        else:
            if cures:
                rules_conditions.remove_ailments(state,t,cures)
                out.append(f"{target['name']}身上已指定的 {len(cures)} 种疾病或毒素已祛除。")
            if qty:damage.heal(target,qty,out)
    elif name=="回气":
        consume(name);initiative.spend(state,key,"bonus");damage.heal(c,attacks.damage_roll(state,f"1d10+{c['class_levels']['战士']}",out,name),out)
    elif name=="动作如潮":
        b=initiative.turn_budget(state,key)
        checks.require(b and state["combat"]["order"][state["combat"]["index"]]==key,"动作如潮只能在自己的回合使用。")
        checks.require(not b.get("action_surge") and c["status"]=="alive" and not rules_effects.effect_names(c)&rules_effects.INCAPACITATED and key not in state["combat"].get("surprised",[]),"本回合无法再次使用动作如潮。")
        consume(name);b["action_surge"]=True;b["action"]+=1
    elif name=="混元体":
        consume(name);initiative.spend(state,key,"action");damage.heal(c,c["class_levels"]["武僧"]*3,out)
    else:
        # Unsupported named features need the actual matching PHB passage and
        # explicit consequence ops; authorization is separate from HP/resources.
        from books.library import page
        source=op.get("page")
        hits=feature_rules.sources(c,name)
        if hits:
            checks.require(type(source) is int and any(h["start"]<=source<=h["end"] and op.get("source",h["id"])==h["id"] for h in hits),
                      "这项能力需要当前角色所属职业或分支的实际原文。")
            from engine import feature_checks as feature_case
            matched=next(h for h in hits if h["start"]<=source<=h["end"] and op.get("source",h["id"])==h["id"])
            body=matched.get("feature_text",matched["text"])
            feature_case.recipient_ready(state,key,op,matched)
            if feature_case.hit_trigger(body):
                checks.require(feature_case.confirmed_weapon_hit(state,key,op.get("target"),name),"需要本回合已结算且尚未用于此能力的武器命中。")
                if re.search(r"每个自己回合.{0,6}一次|每回合.{0,4}一次","".join(body.split())):
                    battle=state["combat"]
                    checks.require(not battle.get("active") or battle["order"][battle["index"]]==key and rules_combat.once(state,key,name),"本能力限自己回合一次。")
                state["combat"]["last_weapon_attack"].setdefault("spent",[]).append(name)
        else:
            checks.require(type(source) is int and 1<=source<=313 and name in "".join(page("phb",source).split()),"此能力需其玩家手册页码与实际条文")
        if name in c["resources"]: consume(name)
        if op.get("action"):initiative.spend(state,key,op["action"])
    out.append(f"{c['name']}使用{name}。")


def choose_secrets(c,v,op):
    if v["class"]!="吟游诗人": return []
    n=v["level"]; lore=v["subclass"]=="逸闻学院" and n==6
    if n not in {10,14,18} and not lore: return []
    catalog={s:k for p in tables()[0].values() for s,k in p.items() if k<=len(characters.slot_max(v))}
    options=[s for s in catalog if s not in v["spells"]]
    chosen=pick(c,op,"魔法奥秘",2,options)
    c.setdefault("secret_spells",{}).update({s:catalog[s] for s in chosen})
    v["secret_spells"]=c["secret_spells"]
    return chosen

DISCIPLINES={
"寒冬之息":(17,"寒冰锥",6),"北风之握":(6,"人类定身术",3),"苍山庇佑":(17,"石肤术",5),"火蛇利牙":(3,None,1),"四雷拳":(3,"雷鸣波",2),"凝气刚拳":(3,None,2),"凤凰烈焰":(11,"火球术",4),"狮吼功":(6,"粉碎音波",3),"云雾势":(11,"气化形体",4),"攀云步":(11,"飞行术",4),"噬焰流":(17,"火墙术",5),"风灵突进":(3,"造风术",2),"身化长流":(3,None,1),"飞炎击":(3,"燃烧之手",2),"清流鞭":(3,None,2),"滚石流":(17,"石墙术",6)}

def special_grants(c,job,n,op):
    sub=c["subclasses"].get(job,"")
    if sub=="幻术学派" and n==2:rules_images.grant(c,op)
    if sub=="月亮结社" and n>=14:build.innate(c,"变身术",2,"wis","千面相")
    if sub=="四象宗" and n in {3,6,11,17}:
        if n==3:c["choices"]["四象法门"]=["元素同调"]
        chosen=pick(c,op,"四象法门",1,[k for k,v in DISCIPLINES.items() if n>=v[0]])
        for k in chosen:
            _,spell,cost=DISCIPLINES[k]
            if spell:
                rank=next(p[spell] for p in tables()[0].values() if spell in p)
                build.innate(c,spell,rank,"wis",k);c["gift_spells"][spell].update(resource="气",cost=cost)
    if sub=="暗影宗" and n==3:
        for s in ["黑暗术","黑暗视觉","行动无踪","沉默术"]:
            if s in spell_details():
                build.innate(c,s,2,"wis","暗影技艺");c["gift_spells"][s].update(resource="气",cost=2)
        build.innate(c,"次级幻影",0,"wis","暗影技艺")
    if sub=="大地结社" and n==2:c["resources"]["自然恢复"]={"max":1,"remaining":1,"rest":"long"}
    if sub=="散打宗" and n==6:c["resources"]["混元体"]={"max":1,"remaining":1,"rest":"long"}
    if sub=="狂野魔法" and n==1:c["resources"]["混乱之潮"]={"max":1,"remaining":1,"rest":"long"}
    if sub=="邪魔" and n==6:c["resources"]["黑暗强运"]={"max":1,"remaining":1,"rest":"short"}
    if sub=="勇士" and n==10:
        existing=build.fighting_styles(c)
        new=pick(c,op,"额外战斗风格",1,[v for v in "箭术 防御 对决 巨武器战斗 守护 双武器战斗".split() if v not in existing])
        c["styles"]=existing+new
    if job=="法师" and n in {18,20}:
        v=build.book_view(c,job);pool=characters.spells_for(v)
        for rank in ([1,2] if n==18 else [3]):
            name="法术精通"+str(rank) if n==18 else "招牌法术"
            options=[s for s in v["spells"] if pool[s]==rank]
            if len(options)<(1 if n==18 else 2):continue
            for s in pick(c,op,name,1 if n==18 else 2,options):
                build.innate(c,s,rank,"int",name)
                if n==20:
                    c["resources"]["招牌·"+s]={"max":1,"remaining":1,"rest":"short"};c["gift_spells"][s]["resource"]="招牌·"+s
    if job=="武僧" and n>=14:c["saves"]=list(build.ABILITIES)
    if job=="战士" and n>=9:
        count=1+int(n>=13)+int(n>=17);old=c["resources"].get("不屈",{})
        c["resources"]["不屈"]={"max":count,"remaining":count-old.get("max",0)+old.get("remaining",0),"rest":"long"}
    if sub=="预言学派" and n in {2,14}: c["portents"]=[checks.dice(20) for _ in range(2+int(n>=14))]

PATRON_TABLES={"至高妖精":"phb:r108-2084","邪魔":"phb:r109-1125","旧日支配者":"phb:r110-72"}
