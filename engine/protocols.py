"""Assemble planner contracts from character sheets, indexed sources and active mechanics."""
import re
from engine import rules_feat_support, rules_feats, rules_dragonborn, rules_gnomes
from books import library
from engine import rules_conditions
from engine import custody
from engine import entourage
from engine import item_actions, oath_atonement, rules_dmg_options, rules_inspiration
from engine import rules_ram_ring, rules_recuperation, rules_social, rules_supplies, rules_travel
from engine import rules_contests, rules_group_checks, rules_shatter

from engine import rules_hiding, rules_barbarian_attack, rules_precision, rules_parry
from engine import rules_ranger
from engine import rules_scene_objects as scene_objects
from engine import rules_tactics as tactics
from engine import rules_xp
from engine import rules_downtime
from engine import rules_divination as divination
from engine import rules_images as images
from engine import rules_thoughts as thoughts
from engine import rules_familiar as familiars
from engine import rules_mage_armor as mage_armor
from engine import rules_mending as mending
from engine import rules_weapon_bond as weapon_bond
from engine import rules_maneuvers as maneuvers
from engine import rules_d4 as spell_d4
from engine import rules_tactical_cantrips as tactical_cantrips
from engine import rules_mage_hand as mage_hand
from engine import rules_vigor as vigor
from engine import rules_aid as aid
from engine import rules_planar as planar
from engine import rules_restoration as restoration
from engine import rules_sleep as sleep_magic
from engine import rules_alarm as alarm
from engine import rules_goodberry as goodberry
from engine import rules_forms as forms
from engine import rules_web as web
from engine import rules_silence as silence
from engine import rules_minor_magic as minor_magic
from engine import rules_hex as hexes
from engine import rules_shillelagh as shillelagh
from engine import rules_charm as social_magic
from engine import rules_wild_shape as wild_shape
from engine import rules_mobility as mobility
from engine import rules_stabilizing as stabilization
from engine import rules_message as message_spell
from engine import rules_help as cooperation
from engine import rules_rage as rage
from engine import ability_generation
from engine import rules_bardic as bardic
from engine import rules_beasts as beasts
from engine import rules_exploration_magic as exploration_magic

CORE = """顺序ops。actor/target 填槽位键（hero/companion/敌方编号），勿填32位id。move(actor,feet/to/dx,dy,dz或toward,reach)，attack(actor,target,weapon,two_handed,nonlethal)，check(actor,ability,skill,dc,reason,save,hidden)，后续when:success/failure。
地面实物pickup；item(actor,item,quantity,reason)入账或交接，trade(actor,side,item,lots,merchant,quote_id)成交。equip(actor,main,off,armor,shield)，use(actor,name,action)，advance(minutes)，等待仅推进到中断。
cast(actor,spell,target或targets,rank,spell_class,ritual,pact,innate,item)，prepare(actor,spells,prepared)，end_concentration(actor)。持续裁定book_binding/effect填source、target、minutes、reason。能力feature(actor,name,source,target,action)。
rest(kind:short/long,hit_dice:{角色ID:数量})。隐患plan.concealed:{key,place,owner,object,truth,sign,inference,surface,consequence,dc或skill/modifier}，未察觉保密。对赌wager(opponent,stake_cp,place,ignored,profile)，一次结清。"""
BUILD = """roll_abilities(actor)，create(actor,name,race,class,background,abilities,skills,spells,prepared,subclass,equipment,choices,feat_choices)，custom_background:{base,skill_base,feature_from,languages,tools}。level(actor,class,hp_method,asi,feat,spells,subclass)，兼职需满足属性前提。"""
BATTLE = """spawn(id,monster,name,aliases?) 的属性与先攻由引擎读取本地数据块，无需另抄怪物摘要。start_combat(actors,positions,landmarks?)优先[x前,y侧,z高]每格5尺。turn，end_combat。use(name:疾走/撤离/闪避/躲藏)。动作/附赠/反应各一。cover:none/half/three_quarters/total(物体掩护自动算)。monster_action(actor,name,target,targets,option,point)；控物object/mode，位移feet。"""
FEATURES = (
    ("圣武士",14,"净化之触用feature(name:净化之触,target,spell,willing:true)。"),
    ("武僧",18,"空灵体用feature(name:空灵体)花4气获得一分钟隐形及力场以外伤害抗性。"),
    ("法师",18,"法术精通需保持准备；以基础环阶cast免位，升环照常扣位。"),
    ("法师",20,"招牌法术以三环cast，每项短休或长休恢复一次免位使用。"),
    ("邪术师",11,"玄奥秘法用cast(spell,innate:true)，限已选法术，每项长休恢复。"),
    ("邪术师",20,"魔能掌控用feature(name:魔能掌控)恢复契约位。"),
    ("武僧",14,"金刚魂由引擎在失败豁免后询问是否花1气重掷。"),
    ("德鲁伊",20,"大德鲁伊使用既有荒野形态操作，次数不受限制。"),
    ("野蛮人",2,rules_barbarian_attack.SCHEMA),
    ("术士",2,"灵活施法 feature(name:灵活施法,mode:create/convert,rank)。"),
    ("游荡者",2,"灵巧动作 use(name:疾走/撤离/躲藏,action:bonus)。"),
    ("德鲁伊",1,"已见德鲁伊语暗记用check.druidic_mark:true。"),
    ("武僧",2,mobility.STEP_WIND+" 疾风连击 attack(action:flurry,weapon:徒手,target)，坚强防御 feature(name:坚强防御)，疾风步用 feature(name:疾风步,mode:dash/disengage)。短长休冥想用rest.meditation_minutes。"),
    ("武僧",5,"震慑拳用attack.stunning_strike:true或命中后feature(name:震慑拳,target)。"),
    ("武僧",7,"feature(name:'心如止水', condition:'魅惑'或'恐慌')"),
    ("战士",1,"回气 feature(name:回气)"), ("战士",2,"动作如潮 feature(name:动作如潮)"),
    ("吟游诗人",2,"短休演奏休憩曲用rest.song_of_rest填写演奏者角色ID。"),
    ("圣武士",1,"神圣感知用feature(name:神圣感知,mode:sense,cover:{角色ID:掩护程度})。"),
    ("圣武士",1,"圣疗 feature(name:圣疗,target,amount,cures)，治疗池自动结算。"),
    ("圣武士",2,"至圣斩使用attack.smite_rank指定法术位。"),
    ("牧师",2,"驱散不死生物用feature(name:驱散不死生物)。"),
    ("法师",1,"奥术回想用feature(name:奥术回想,ranks)，抄录用scribe(actor,spell,item,ritual)。"),
)
SUBCLASS_FEATURES = (
    ("武僧","散打宗",17,"颤栗掌须在徒手命中后用feature(name:颤栗掌,target)，激发用mode:release。"),
    ("牧师","生命领域",2,"维持生命用feature(name:维持生命,allocations:{角色ID:治疗量})。"),
    ("牧师","生命领域",6,"神佑医者用blessed_healer:false可放弃自己的治疗。"),
    ("法师","塑能学派",2,"法术塑形通过cast.sculpt_targets指定获保护的生物。"),
    ("法师","塑能学派",14,"超限导能用cast.overchannel:true，重复使用自动承受反噬。"),
    ("法师","塑能学派",10,"强效塑能用empowered_evocation:false放弃加值。"),
    ("术士","龙族血脉",6,"元素亲和用affinity_bonus、affinity_resistance与affinity_ray。"),
    ("术士","龙族血脉",14,"龙翼用feature(name:龙翼,mode:extend/dismiss)。"),
)
SPECIAL = {
    "流星爆":"cast.points至多四个爆心，每个40尺半径，重叠只受一次伤害。",
    "欧提路克冰封法球":"cast.point指定60尺半径爆心。",
    "阳炎爆":"cast.point指定60尺半径爆心。",
    "祈愿术":"复制八环或更低法术用cast(spell:祈愿术,duplicate_spell:法术名)并按复制法术填写目标；其他愿望依原文裁定。",
    "治疗祷言":"治疗祷言 cast.targets 至多六人；持续施法十分钟，每回合用 continue_cast。",
    "护盾术":"护盾术由cast预设命中反应，取消用cancel_shield。",
    "加速术":"加速术指定target；额外动作使用action:haste。",
    "剑刃护壁":"剑刃护壁提供point、shape，直墙用end，环形用diameter，另填height、thickness。",
    "完全复生术":"完全复生术用revive(target,spell,item,spoken_name,point,space)。",
    "荆棘之鞭":"荆棘之鞭用pull_feet指定拉近0至10尺。",
    "雷鸣波":"雷鸣波用cube_min指定立方体最小坐标。",
    "不谐低语":"不谐低语用safe_feet标注撤离危险前的距离。",
    "枯萎术":"枯萎术用plant指现场已登记活植物或target指生物。",
    "灼热射线":"灼热射线用affinity_ray或evocation_ray指定束序。",
    "火球术":"火球术用point指定爆心。",
    "虚假生命":"虚假生命用temp_hp_choice:keep/replace。",
    "群体疗伤术":"群体疗伤术用point和targets指定源点与生物。",
    "动物信使":"动物信使使用message与recipient。",
}

def spell_contracts():
    spell_modules=(planar,restoration,divination,aid,alarm,forms,familiars,web,silence,images,
        goodberry,mage_hand,mage_armor,mending,message_spell,mobility,shillelagh,sleep_magic,
        minor_magic,exploration_magic,exploration_magic.dancing,tactical_cantrips,thoughts,vigor,
        social_magic,hexes,spell_d4,stabilization,rules_shatter)
    by_name={}
    by_id={}
    for module in spell_modules:
        names=getattr(module,"ALL_REF",None) or getattr(module,"SPELLS",None) or getattr(module,"REF",None)
        if not isinstance(names,(dict,set,frozenset)):names=[getattr(module,"NAME",getattr(module,"SPELL",""))]
        by_name.update(dict.fromkeys((name for name in names if name),module.SCHEMA))
        refs=getattr(module,"ALL_REF",None) or getattr(module,"REF",None)
        if isinstance(refs,dict):by_id.update({sid:n for n,sid in refs.items() if isinstance(sid,str)})
        elif isinstance(refs,str) and len(names)==1:by_id[refs]=next(iter(names))
        by_name.update(getattr(module,"CONTRACTS",{}))
    from engine.high_magic import CONTRACTS
    by_name.update(CONTRACTS)
    by_name.update(SPECIAL)
    return by_name, by_id


SPELL_CONTRACTS, SPELL_SOURCES = spell_contracts()


# Shared by the intent classifier and planner, so an intent cannot be discarded in transit.
FIELD_OPERATIONS = {
    "escape": ("敌人退出战场", "escape(actor) 登记已成功逃离的敌人。"),
    "opportunity": ("预定借机攻击", "opportunity(actor,weapon,target?,enabled) 预定或取消移动触发的反应。"),
    "fall": ("坠落", "fall(target,feet) 按实际落差结算。"),
    "scene_lighting": ("登记阳光直射", "scene_lighting(direct_sunlight:true/false) 登记已确认的现场日照。"),
    "resource": ("单独消耗职业资源", "resource(actor,name,amount) 消耗角色现有资源，有专用操作时使用专用操作。"),
    "award_xp": ("结算克服敌人或原书里程碑经验", rules_xp.SCHEMA),
    "ruling": ("依原文施加状态或强制位移", rules_conditions.SCHEMA),
    "custody": ("非买卖实物交接、借贷款项、抵押托管或赎回", custody.SCHEMA),
    "entourage": ("随行载具（货车/牛车/马车等）与非队友随行NPC（车夫/向导/雇工）的跟随、停放与离队", entourage.SCHEMA),
}


def field_contracts(state, ctx):
    """Operations enabled by a local scene, an affected unit or a requested action."""
    question = ctx.get("输入", "")
    if cooperation.applicable(state, question):
        yield cooperation.SCHEMA
    if state.get("help_actions") and not state.get("combat", {}).get("active"):
        yield "abandon_help(actor) 停止当前的非战斗合作。"
    if state.get("东侧小室实况", {}).get("结算"):
        yield state["东侧小室实况"]["结算"]
    if state.get("battlefield_ammo", {}).get(state.get("scene_location")):
        yield "recover_ammo(actor,items) 在战后花一分钟搜寻现场用过的弹药。"
    units = [*state.get("party", {}).values(), *state.get("enemies", {}).values()]
    if state.get("fallen") or state.get("遗物保管") or any(c.get("status") == "dead" for c in state.get("party", {}).values()):
        yield "recover(actor,from_id,item,quantity,reason) 在遗物所在地取回死者持有的物品。"
    for unit in units:
        if unit.get("away") or unit.get("status") == "escaped":
            continue
        if unit.get("status") == "dying":
            yield "急救用 stabilize(actor,target,kit)，战斗外濒死者可用 death_save(actor) 进行到期的死亡豁免。"
        if "倒地" in rules_conditions.all_names(unit):
            yield "stand(actor) 以移动力起立。"
        if unit.get("stomach"):
            yield "吞咽者死亡后用 leave_stomach(actor) 花20尺移动爬出。"
        if unit.get("in_maze"):
            yield "escape_maze(actor) 花动作做 DC20 智力检定脱离迷宫。"
    requested = set(ctx.get("protocol_intents", ()))
    requested.update(choice["match"]["op"] for choice in ctx.get("operation_choices", ()) or ()
                     if isinstance(choice, dict) and isinstance(choice.get("match"), dict)
                     and isinstance(choice["match"].get("op"), str))
    for op in FIELD_OPERATIONS:
        if op in requested:
            yield FIELD_OPERATIONS[op][1]



def is_hostile_declaration(question, operation_choices=()):
    """Detect explicit hostile spellcasting or physical attacks in natural Chinese."""
    from engine import rules_spells
    matches=[choice.get("match",{}) for choice in (operation_choices or ()) if isinstance(choice,dict)]
    if any(match.get("op")=="attack" or rules_spells.hostile_cast(match) for match in matches):
        return True
    if not isinstance(question,str) or not question.strip():
        return False
    if re.search(r"如果|假如|能否|能不能|可不可以|要不要|是否|怎么|规则|[？?]",question):
        return False
    cleaned=re.sub(r"打听|打招呼|打开|打算|打量|打扫|打水|打赌|打猎|打趣|打岔|打断|放下|放好|放进|放回|放在","",question)
    hostile_cast=any(name in cleaned for name in rules_spells.HOSTILE_SPELLS) and bool(re.search(r"释放|施展|施放|使用|放|打|射|轰",cleaned))
    if hostile_cast:
        return True
    return bool(re.search(
        r"我攻击|发起攻击|主动攻击|再砍|开打|动手打|先下手|杀了他|杀了她|杀了它|突袭他们|"
        r"(?:拔剑|拔刀|挥剑|举剑|举斧|抡起|挥起|挥动|举起|端起|搭箭|放箭|抬手|一剑|一刀|一斧|一棍|一枪|一箭|一拳|一脚|一棒).{0,10}(?:砍|劈|刺|捅|射|打|砸|揍|敲|拍|抡|轰|杀|撞|放)|"
        r"(?:再朝|朝).{0,8}(?:放一发|打一发|射一发|轰一发|开一箭|来一发)|"
        r"(?:砍|劈|刺|捅|砸|敲|揍|轰|射杀|击杀|打晕|击晕|偷袭|突袭|撞向|扑向|冲上去打)(?:他|她|它|这|那|对方|他们|它们)",cleaned))


def assemble(state=None,world=None,sources=()):
    state=state or {}
    world=world or {}
    party=state.get("party",{})
    parts=[CORE,rules_hiding.SCHEMA,rules_contests.SCHEMA,rules_group_checks.SCHEMA]
    parts.extend(field_contracts(state,world))
    sources=sources or ()
    spells=set()
    relevant=" ".join(str(row.get("title",""))+" "+" ".join(str(row.get("text","")).splitlines()[:2]) for row in sources)
    spells.update(SPELL_SOURCES[row["id"]] for row in sources if row.get("id") in SPELL_SOURCES)
    spells.update(n for n in SPELL_CONTRACTS if n and n in relevant)
    intents=world.get("protocol_intents",[])
    question=world.get("输入","")
    supplies=rules_supplies.REQUEST.search(question)
    wagon=any(world.get(field) for field in ("受托货车仍可用","本段受托货车行程","已见证的原货车出发地"))
    if ("travel" in intents or wagon or supplies or rules_travel.relevant(question)
            or state.get("road_journey") or state.get("travel")
            or world.get("travel_push_on") == "push" or rules_travel.march_limit_pending(state)):
        parts.append(rules_travel.SCHEMA)
    if supplies:
        parts.append(rules_supplies.SCHEMA)
    if world.get("商行规则"):
        parts.append(world["商行规则"])
    for applies,module in ((rules_social.relevant(question),rules_social),
                           (rules_recuperation.INTEREST.search(question),rules_recuperation),
                           (mobility.related(question),mobility),
                           (rules_inspiration.relevant(question),rules_inspiration),
                           (oath_atonement.action_request(question),oath_atonement),
                           (rules_dmg_options.mentions(question),rules_dmg_options)):
        if applies:
            parts.append(module.SCHEMA)
    book_terms=("骰表","随机表","随机遭遇","可选规则","特殊进度")
    if any(":t-" in row.get("id","") or any(term in row.get("title","")+row.get("text","") for term in book_terms)
           for row in sources):
        parts.extend(item_actions.CONTRACTS[key] for key in ("book_table","book_progress","book_option"))
    if any(row.get("kind") in {"campaign","dmg"} and any(t in row.get("title","")+row.get("text","") for t in ("奖励经验值","经验值奖励","点经验值"))
           for row in sources):
        parts.append(rules_xp.SCHEMA)
    building=not party or "build" in intents or any(word in relevant for word in ("建卡","升级","兼职","自定义背景"))
    for card in party.values():
        if card.get("away") or card.get("status") in ("dead","escaped"):continue
        for book in [card,*card.get("spellbooks",{}).values()]:
            for field in ("spells","prepared","domain_spells","gift_spells","racial_spells","known_spells"):
                spells.update(book.get(field,[]))
        levels=card.get("class_levels") or {card.get("class"):card.get("level",1)}
        if levels.get("奇械师",0)>=2:parts.append("奇械师升级可填infusions_known；长休rest.infusions按角色槽位填{背包物品:已知注法}。")
        if levels.get("奇械师",0)>=7:parts.append("检定或豁免可指定flash_of_genius为提供灵光一闪的奇械师槽位。")
        parts.extend(text for job,level,text in FEATURES if levels.get(job,0)>=level)
        for job,level,module in (("野蛮人",1,rage),("吟游诗人",1,bardic),("德鲁伊",2,wild_shape),("游侠",1,rules_ranger)):
            if levels.get(job,0)>=level:parts.append(getattr(module,"NAME",job)+" "+module.SCHEMA)
        subclasses={card.get("subclass"),*card.get("subclasses",{}).values()}
        for sub,module in (("战斗大师",maneuvers),("奥法骑士",weapon_bond),("驯兽师",beasts)):
            if sub in subclasses:parts.append(module.SCHEMA)
        for job,sub,level,guide in SUBCLASS_FEATURES:
            if sub in subclasses and levels.get(job,0)>=level:parts.append(guide)
        if "巨武器战斗" in str(card.get("choices",{})) or "巨武器战斗" in card.get("traits",[]):parts.append("attack.great_weapon_reroll:true或ask，两用武器声明two_handed。")
        feats=card.get("feats",[])
        choices=card.get("choices",{})
        learned=set(choices.get("战技",[])) | set(choices.get("专长·战技专家",{}).get("maneuvers",[]))
        for module in (rules_precision,rules_parry):
            if module.NAME in learned:parts.append(module.SCHEMA)
        if feats:
            parts.append("已选专长："+"/".join(feats))
            parts.extend(line for guide in (rules_feat_support.SCHEMA,rules_feats.SCHEMA)
                         for line in guide.splitlines() if any(feat in line for feat in feats))
        if "龙裔" in card.get("race",""):parts.append(rules_dragonborn.SCHEMA.replace("耗一个动作，短休或长休恢复","替换攻击动作的一次攻击，长休恢复") if card.get("race_source","").startswith("ftd:") else rules_dragonborn.SCHEMA)
        if "侏儒" in card.get("race",""):parts.append(rules_gnomes.SCHEMA)
        for field,module in (("familiar",familiars),("beast_companion",beasts),("downtime",rules_downtime)):
            if card.get(field):parts.append(module.SCHEMA)
        inventory=card.get("inventory",{})
        for item,operation in (("治疗药水","drink_healing_potion"),("高等治疗药水","drink_healing_potion"),
                               ("强效治疗药水","drink_healing_potion"),("极效治疗药水","drink_healing_potion"),
                               ("防护法杖","staff_mage_armor"),("法力再生珍珠","pearl_of_power")):
            if inventory.get(item,0)>0:
                parts.append(item_actions.CONTRACTS[operation])
        if inventory.get("公羊戒指",0)>0:
            parts.append(rules_ram_ring.SCHEMA)
        if card.get("inspiration"):
            parts.append(rules_inspiration.SCHEMA)
        if card.get("oath_atonement",{}).get("stage") in oath_atonement.PENDING:
            parts.append(oath_atonement.SCHEMA)
        magic_items=bool(card.get("attuned") or card.get("item_charges"))
        if not magic_items and inventory:
            library.prepare()
            for item,qty in inventory.items():
                if qty and isinstance(item,str) and (ref:=divination.item_source(item,library._ready)):
                    record=library.read(ref)
                    if record and any(term in record["text"] for term in ("充能","同调")):
                        magic_items=True
                        break
        if magic_items:
            parts.append("attune/unattune(actor,item,source,spend_short_rest)。wear_magic(actor,item,source,worn)。charges(actor,item,source,amount或mode:dawn/dusk)。物品施法使用cast.item指定已持有的确切物品，另给spell、rank、target或targets，按物品条文消耗充能。")
        lv=card.get("level",1)
        if card.get("xp",0) and lv<20:building |= card["xp"]>=library.xp_thresholds()[lv]
    parts.extend(SPELL_CONTRACTS[name] for name in sorted(spells & SPELL_CONTRACTS.keys()))
    for field,module in (("web_areas",web),("silence_areas",silence),("familiars",familiars),("beast_companions",beasts),("downtime_projects",rules_downtime),("help_actions",cooperation),("pending_transfers",custody),("escrow",custody),("vehicles",entourage),("entourage",entourage)):
        if state.get(field):parts.append(module.SCHEMA)
    if "travel" in intents:
        parts.append(entourage.SCHEMA)
    if "mount" in intents or any(c.get("allied_mount") for c in state.get("enemies",{}).values()):
        parts.extend(line for line in rules_feat_support.SCHEMA.splitlines() if "mount" in line)
    if "downtime" in intents:parts.append(rules_downtime.SCHEMA)
    if any(light.get("name")==exploration_magic.dancing.NAME for light in state.get("light_sources",[])):
        parts.append(exploration_magic.dancing.SCHEMA)
    hostile_declared=is_hostile_declaration(question,world.get("operation_choices",()))
    if hostile_declared or "combat" in intents or state.get("combat",{}).get("active") or any(x in relevant for x in ("先攻","突袭","开战")):
        parts.append(BATTLE)
        if state.get("combat",{}).get("active"):
            parts.append(scene_objects.SCHEMA)
            parts.append(tactics.SCHEMA)
        else:
            parts.append("敌未登记按预算spawn。本批只提交spawn/start_combat，己方顺位再行动。")
    if building:parts.extend((BUILD,ability_generation.SCHEMA))
    return "\n".join(dict.fromkeys(parts))
