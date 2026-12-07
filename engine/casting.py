from contextvars import ContextVar
from collections import Counter
from engine import rules_aid as aid
from engine import rules_alarm as alarm
from engine import rules_beasts as beasts
from engine import rules_build as build
from engine import rules_conditions as conditions
from engine import rules_divination as divination
from engine import rules_dmg_options as dmg_options
from engine import rules_effects as effects
from engine import rules_exploration_magic as exploration_magic
from engine import rules_familiar as familiars
from engine import rules_feats as feat_rules
from engine import rules_feat_support as feat_support
from engine import rules_forms as forms
from engine import rules_goodberry as goodberry
from engine import rules_hex as hexes
from engine import rules_hiding as hiding
from engine import rules_images as images
from engine import rules_mage_armor as mage_armor
from engine import rules_mage_hand as mage_hand
from engine import rules_maneuvers as maneuvers
from engine import rules_mending as mending
from engine import rules_message as message_spell
from engine import rules_minor_magic as minor_magic
from engine import rules_materials as mixed_materials
from engine import rules_mobility as mobility
from engine import rules_planar as planar
from engine import rules_rage as rage
import re
from engine import rules_restoration as restoration
from engine import rules_shillelagh as shillelagh
from engine import rules_silence as silence
from engine import rules_sleep as sleep_magic
from engine import rules_charm as social_magic
from engine import rules_d4 as spell_d4
from engine import rules_spell_hits as spell_hits
from engine import spell_material_story
from engine import rules_stabilizing as stabilization
from books.catalog import tables
from engine import rules_tactical_cantrips as tactical_cantrips
from engine import rules_thoughts as thoughts
from engine import rules_vigor as vigor
from engine import rules_web as web
from engine import rules_wild_shape as wild_shape
from engine import attacks
from engine import characters
from engine import checks
from engine import damage as damage_rules
from engine import initiative
from engine import recovery


def duration_minutes(s):
    from engine.rules_mobility import number
    match=re.search(r"(\d+|半|[零一二两三四五六七八九十]+)\s*(?:个)?(轮|分钟|小时|天|日)",s or "")
    if not match:return 0
    count=0.5 if match[1]=="半" else number(match[1])
    return count*{"轮":0.1,"分钟":1,"小时":60,"天":1440,"日":1440}[match[2]]


def casting_minutes(timing,ritual):
    base=duration_minutes(timing)
    if ritual:return 10+(base or (.1 if "动作" in timing else 0))
    return base


def material(card, name, cost):
    checks.require(isinstance(name,str) and card["inventory"].get(name,0)>0,"缺少所需材料")
    checks.require(mixed_materials.worth_at_least(name,cost),f"材料须已入账并注明价值至少 {cost} gp")


def spend_subtle(c):
    pool=c.get("resources",{}).get("术法点",{})
    checks.require(pool.get("remaining",0)>=1,"精妙法术需要1术法点。")
    pool["remaining"]-=1


def check_spell_components(c,owner,meta,item, racial=False, *, consume=False,spell=None,materials=None,subtle=False):
    if owner=="精通次级幻影":owner,racial="法师",False
    if c["armor"]:
        training=build.armor_category(c["armor"])
        checks.require(training in c["armor_training"],"穿戴无熟练项护甲不能施法")
    checks.require(not c["shield"] or "盾牌" in c["armor_training"],"使用无熟练项盾牌不能施法")
    comp=meta.get("components","")
    priced=re.search(r"(\d[\d,]*)\s*(?:gp|金币)",comp,re.I)
    expend=any(s in comp for s in ("耗材","消耗","烧尽"))
    comp=wild_shape.components(c,owner,comp,priced,expend)
    if subtle:
        checks.require("精妙法术" in c.get("choices",{}).get("超魔法",[]),"施法者尚未习得精妙法术。")
        comp=re.sub(r"[VS]", "", comp, flags=re.I)
    checks.require("V" not in comp.upper() or "沉默" not in conditions.all_names(c),"沉默中无法提供这个法术的言语成分。")
    main,off=c["hands"]["main"],c["hands"]["off"]
    if spell==restoration.GREATER:
        powders=[name for name,count in c["inventory"].items() if count>0 and "钻石" in name and "粉" in name and mixed_materials.worth_at_least(name,100)]
        if item is None and len(powders)==1:item=powders[0]
        checks.require(item in powders,"请在 cast.item 指定背包中价值至少100gp的钻石粉名称")
    if owner=="仪式施法者":
        checks.require(c["inventory"].get("仪式书",0)>0,"仪式施法者须持书施法")
        if "仪式书" not in (main,off):
            checks.require(not main or not off,"手上没有空位持仪式书；请先腾出一只手")
            if not main:main="仪式书"
            else:off="仪式书"
        # The feat grants ritual casting, without waiving material components.
        racial=False
    allowed_focus=characters.CLASS_FOCI.get(owner,set())
    if owner=="奇械师":
        allowed_focus=(set(c.get("tools",())) & (set(build.ARTISAN)|{"盗贼工具"})) | set(c.get("infused_items",{}))
        held=next((v for v in (main,off) if v in allowed_focus),None)
        if not held and (not main or not off):
            held=next((v for v in c["inventory"] if v in allowed_focus and c["inventory"][v]>0),None)
        checks.require(held,"奇械师施法须有可持握的熟练工具或注法物品")
        comp+=" M"
    if spell==shillelagh.NAME and owner=="书之魔契":
        allowed_focus=characters.ARCANE_FOCI
    if main and off:
        symbol="圣徽" in allowed_focus and c["shield"] and c["inventory"].get("圣徽",0)
        has_material="M" in comp.upper()
        held_material=has_material and item in (main,off) and item in c["inventory"] and (
            priced or expend or item in comp or spell==message_spell.NAME and item in message_spell.WIRES
            or any(re.fullmatch(spell_material_story.material_pattern(n),item) for n in spell_material_story.ingredients(comp)))
        focus_in_hand=not priced and not expend and (symbol or "材料包" in (main,off) or main in allowed_focus or off in allowed_focus)
        if has_material and (not racial or spell in {exploration_magic.dancing.NAME,message_spell.NAME}):
            checks.require(held_material or focus_in_hand,"手上没有空位取用施法材料；请先收起手中物品或持握可用法器")
        if "S" in comp.upper() and "战地施法者" not in c["feats"]:
            checks.require(has_material and (held_material or focus_in_hand),"手上没有空位完成法术姿势；先收起武器")
    if "M" in comp.upper() and spell==shillelagh.NAME:
        if consume and not materials:
            item=spell_material_story.actual(c,spell,"M（槲寄生、三叶草叶子）",item,allowed_focus)
        shillelagh.materials(c,owner,item,allowed_focus,materials)
    elif "M" in comp.upper() and not priced and expend:
        checks.require(isinstance(item,str) and c["inventory"].get(item,0)>0 and any(v in item and v in comp for v in ("圣水","粉末")),"此材料会消耗，请指定实际持有的圣水或银铁粉末")
        if consume:mixed_materials.spend(c,spell,item,1)
    elif "M" in comp.upper() and not priced and (not racial or spell in {exploration_magic.dancing.NAME,message_spell.NAME}):
        focus={"材料包"}|allowed_focus
        if spell==exploration_magic.dancing.NAME and not item:
            item=next((n for n in ("磷","光榆木","萤火虫") if c["inventory"].get(n,0)>0),None)
        if consume:
            item=spell_material_story.actual(c,spell,comp,item,allowed_focus)
        if item and (item in comp or any(re.fullmatch(spell_material_story.material_pattern(n),item) for n in spell_material_story.ingredients(comp))): focus.add(item)
        checks.require(any(c["inventory"].get(it,0)>0 for it in focus),"缺少法术材料或施法法器")
    if spell==divination.IDENTIFY:
        divination.identify_material(c,item,materials,allowed_focus)
    elif spell in mixed_materials.MIXED:
        mixed_materials.apply(c,spell,materials,consume)
    elif spell==restoration.GREATER:
        if consume:mixed_materials.spend(c,spell,item,1)
    elif priced:
        material(c,item,int(priced[1].replace(",","")))
        checks.require(any(v in comp and v in item for v in ("钻石","水晶","宝石","玛瑙","翡翠","锆石","珍珠","眼珠","金粉","银","香","镜","圣水","号角","雕像","塑像","杖","碗","袍","瓶","玉环","油","骨","龙鳞","草药","圣物箱","墨水","箱","模型","剑","短棒","金属","软膏","眼药膏","戒指","祭品","象征物")),"材料种类与条文不符")
        if consume and expend:mixed_materials.spend(c,spell,item,1)
    return item


def alter_self_option(c,key,op,out):
    option=op.get("option")
    checks.require(option in ("改变外貌","水生适应","天生武器"),"请选择改变外貌、水生适应或天生武器。")
    fx={"name":option,"source":"变身术","caster_id":key,"concentration":True,"until":c["concentration_until"]}
    if option=="改变外貌":
        update_appearance(c,fx,op,out)
    elif option=="天生武器":
        damage_type=op.get("damage_type")
        checks.require(damage_type in ("钝击","穿刺","挥砍"),"请选择天生武器的伤害类型。")
        fx["damage_type"]=damage_type
        fx["description"]=f"魔法徒手攻击，1d6 {damage_type}，攻击与伤害掷骰各 +1。"
        out.append(f"{c['name']}获得天生武器。{fx['description']}〔phb:r211-2515〕")
    else:
        out.append(f"{c['name']}可以在水下呼吸，游泳速度等于步行速度。〔phb:r211-2515〕")
    c["effects"]=[e for e in c.get("effects",[]) if not (e.get("source")=="变身术" and e.get("caster_id")==key)]
    c["effects"].append(fx)


def update_appearance(c,fx,op,out):
    appearance=op.get("appearance")
    checks.require(isinstance(appearance,dict) and appearance and set(appearance)<=set(forms.APPEARANCE_FIELDS)
            and all(isinstance(v,str) and re.fullmatch(r"[一-鿿]{1,12}",v) for v in appearance.values()),
            "请选择外貌细节："+"、".join(forms.APPEARANCE_FIELDS))
    fx.setdefault("appearance",{}).update(appearance)
    fx["description"]="、".join(f"{field}为{value}" for field,value in fx["appearance"].items())
    out.append(f"{c['name']}改变外貌，{fx['description']}。〔phb:r211-2515〕")


def casting_restriction(card):
    if "弱智术" in effects.effect_names(card):return "弱智术阻止施法。"
    if rage.active(card):return "狂暴持续期间无法施展法术。"
    if forms.active(card) and not forms.wild(card) and not forms.shapechanged(card):return "变形术形态无法施法"
    return ""


_casting_magic=ContextVar("casting_magic",default=False)


def cast(state,op,out,**kwargs):
    token=_casting_magic.set(True)
    maximized=checks.maximized_spell_damage.set(False)
    try:return _cast(state,op,out,**kwargs)
    finally:
        checks.maximized_spell_damage.reset(maximized)
        _casting_magic.reset(token)


def _cast(state,op,out,*,shield_trigger=False,opportunity=False,completed_prayer=False):
    from books.catalog import spell_details
    from engine import rules_spells
    key=op.get("actor","hero"); c=checks.actor(state,key)
    from engine.rules_statblocks import antimagic
    from engine.high_magic import auras
    checks.require(not any(auras(state,"反魔法力场",key)),"施法者处于反魔法力场")
    checks.require(not antimagic(state,key),"施法者处于反魔法锥域")
    if restriction:=casting_restriction(c):raise ValueError(restriction)
    npc=key in state["enemies"]
    checks.require(not npc or op.get("spell") in c.get("monster_spells",{}),"怪物仅能施放数据块列出的法术")
    s=characters.SPELL_ALIAS.get(op.get("spell"),op.get("spell"))
    casting_spell=s
    duplicate=op.get("duplicate_spell")
    if duplicate is not None:
        checks.require(s=="祈愿术" and isinstance(duplicate,str),"duplicate_spell仅用于祈愿术")
        s=characters.SPELL_ALIAS.get(duplicate,duplicate)
        ranks=[table[s] for table in tables()[0].values() if s in table]
        checks.require(ranks and min(ranks)<=8,"duplicate_spell须指定八环或以下的法术")
        copy_rank=min(ranks)
        checks.require(not op.get("ritual"),"祈愿术复制使用一个动作")
    for target in op.get("targets") or ([op["target"]] if op.get("target") else []):
        cover=op.get("cover")
        if isinstance(cover,dict):cover=cover.get(target)
        if isinstance(target,str) and target in effects.all_units(state) and target!=key and s not in {"火球术","粉碎音波","蛛网术","群体疗伤术","沉默术","剑刃护壁"}:
            origin=familiars.origin(key,op)
            spell_d4.clear_path(state,op,origin,target,divination.where(state,origin),divination.where(state,target))
            checks.require(cover!="全掩护","全身掩护阻挡直接指定目标的法术")
    if s=="变身术":
        checks.require(op.get("target") in (None,key) and op.get("targets",[]) in ([],[key]),
                "变身术的施法距离是自身，只能改变施法者的形态。")
    if s==shillelagh.NAME:op=shillelagh.normalize(c,key,op)
    if s in {aid.NAME,"人类定身术","怪物定身术"}:spell_d4.targets(op)
    op=divination.normalize(state,exploration_magic.normalize(state,op,key,s),key,s)
    if s==thoughts.NAME:
        checks.require(not op.get("targets") and not opportunity,"侦测思想施放在自身上，只能集中注意于一个生物或搜索附近的思想。")
        if op.get("target") not in (None,key):op={**op,"mind_target":op.get("mind_target") or op["target"],"target":key}
    if op.get("ritual") and not op.get("spell_class") and not op.get("innate"):
        books=c.get("spellbooks",{})
        wizard=c.get("inventory",{}).get("法术书") and s in books.get("法师",{}).get("spells",[])
        other=next((j for j,b in books.items() if j in {"吟游诗人","牧师","德鲁伊"}
                    and (s in b.get("prepared",[]) or s in b.get("domain_spells",{}) or j=="吟游诗人" and s in b.get("spells",[]))),None)
        if wizard:op={**op,"spell_class":"法师"}
        elif other:op={**op,"spell_class":other}
        elif build.ritual_entry(c,s) or c.get("gift_spells",{}).get(s,{}).get("source")=="链之魔契":op={**op,"innate":True}
    device=book_actions.casting_item(c,op,casting_spell)
    if device:
        checks.require(not op.get("ritual"),"物品施法不能仪式施放")
        level,ability,owner,book,gift=device["level"],device["ability"],op["item"],None,None
    elif npc:
        level=c["monster_spells"][casting_spell]
        if not level and casting_spell in c.get("innate_uses",{}):
            level=next((pool[casting_spell] for pool in build.tables()[0].values() if casting_spell in pool),level)
        ability,owner,book,gift=c["casting_ability"],"数据块",None,None
    else:level,ability,owner,book,gift=build.spell_context(c,op,casting_spell)
    if s=="护盾术" and not shield_trigger and not device:
        c["shield_policy"]=True
        out.append(f"{c['name']}将在下一次被攻击命中或成为魔法飞弹目标时尝试以反应施放护盾术。")
        return
    meta=spell_details().get(s,{})
    if s=="雷鸣波":
        affected,corner=rules_spells.thunderwave_targets(state,key,op)
        op={**op,"targets":affected,"cube_min":corner}
        op.pop("target",None)
    if s in {"流星爆","欧提路克冰封法球","阳炎爆"} and ("points" in op or "point" in op):
        cap,reach,radius={"流星爆":(4,5280,40),"欧提路克冰封法球":(1,300,60),"阳炎爆":(1,150,60)}[s]
        points=op.get("points") or [op.get("point")]
        checks.require(isinstance(points,list) and 1<=len(points)<=cap,"cast.points的爆心数量不符")
        points=[exploration_magic.location_point(p) for p in points]
        here=divination.where(state,key)
        checks.require(here is not None and all(exploration_magic.separation(here,p)<=reach for p in points),"爆心超过施法距离")
        targets=[uid for uid in effects.all_units(state) if (pos:=divination.where(state,uid)) is not None and any(exploration_magic.separation(pos,p)<=radius for p in points)]
        op={**op,"targets":targets,"points":points}
        op.pop("target",None)
    if s=="火球术" and "point" in op:
        point=exploration_magic.location_point(op["point"])
        origin=divination.where(state,key)
        checks.require(origin is not None and exploration_magic.separation(origin,point)<=150,"火球术的爆心必须在施法者150尺内。")
        op=dict(op)
        op.pop("target",None)
        op["targets"]=[t for t in effects.all_units(state) if (p:=divination.where(state,t)) is not None
                       and exploration_magic.separation(p,point)<=20]
    if op.get("sculpt_targets"):
        checks.require(images.has(c,"法术塑形") and "塑能" in meta.get("school","") and s in rules_spells.SAVE_DAMAGE,
                "法术塑形需要对应学派特性与可结算的塑能系豁免伤害法术。")
    if op.get("via_familiar"):op=dict(op)
    targets=op.get("targets") or ([op["target"]] if op.get("target") else [])
    if s=="魔法飞弹":
        checks.require(isinstance(targets,list) and targets and all(isinstance(t,str) and t for t in targets),"每枚飞弹需有目标")
        here=divination.where(state,key)
        for t in dict.fromkeys(targets):
            checks.require(checks.actor(state,t).get("status") not in {"dead","escaped"} and web.place_of(state,t)==web.place_of(state,key),"飞弹目标必须仍在施法者所在的场景")
            spell_d4.clear_path(state,op,key,t,here,divination.where(state,t))
    if s=="防护善恶":
        recipient,=spell_d4.eligible(state,op,key,s,level)
        checks.require(web.place_of(state,recipient)==web.place_of(state,key),"受护目标必须在施法者所在的场景")
        op={**op,"target":recipient}
    if s in {"治愈真言","疗伤术"}:
        checks.require(isinstance(targets,list) and len(targets)==1 and isinstance(targets[0],str)
                and op.get("target",targets[0])==targets[0],s+"需要一个明确的目标")
        target=targets[0]
        op={**op,"target":target}
    if s in {"治愈真言","群体治愈真言","治疗祷言"}:
        checks.require(isinstance(targets,list) and 1<=len(targets)<=6 and all(isinstance(t,str) for t in targets)
                and len(set(targets))==len(targets),"治疗需要一至六个不同的目标")
        here=exploration_magic.pos(state,key)
        for t in targets:
            checks.require(checks.actor(state,t).get("status")!="escaped" and web.place_of(state,t)==web.place_of(state,key),
                    "受治疗的目标必须仍在施法者所在的场景")
            spell_d4.clear_path(state,op,key,t,here,exploration_magic.pos(state,t))
    if s in {"圣火术","恶言相加","毒气喷溅","不谐低语","解离术"} or s=="枯萎术" and "plant" not in op:
        checks.require(isinstance(targets,list) and len(targets)==1 and isinstance(targets[0],str) and op.get("target",targets[0])==targets[0],s+"需要一个明确的目标")
        op={**op,"target":targets[0]}
        here,there=divination.where(state,key),divination.where(state,targets[0])
        if s in {"毒气喷溅","枯萎术","不谐低语","解离术"}:
            checks.require(here is not None and there is not None,"需要先确认施法者与目标的位置")
            reach=int(meta["distance"].split("尺")[0])
            checks.require(exploration_magic.separation(here,there)<=reach,f"超出{s}的{reach}尺施法距离")
        spell_d4.clear_path(state,op,key,targets[0],here,there)
    if s=="动物信使":
        checks.require(isinstance(targets,list) and len(targets)==1 and isinstance(targets[0],str)
                and op.get("target",targets[0])==targets[0],"动物信使需要一个明确的目标")
        target=targets[0]
        creature=checks.actor(state,target)
        checks.require(creature.get("status")=="alive" and spell_hits.current_creature_type(creature)=="野兽"
                and feat_support.size(creature)==feat_support.SIZE.index("微型"),"动物信使须指定活着的微型野兽")
        here,there=divination.where(state,key),divination.where(state,target)
        dist=exploration_magic.known_distance(here,there)
        checks.require(dist is not None and dist<=30,"动物信使须在现场且距离不超过30尺")
        spell_d4.clear_path(state,op,key,target,here,there)
    if s=="酸液飞溅":
        checks.require(isinstance(targets,list) and 1<=len(targets)<=2 and len(set(targets))==len(targets),"酸液飞溅需要一个或两个不同的目标")
        here=divination.where(state,key)
        points=[divination.where(state,t) for t in targets]
        checks.require(here is not None and all(p is not None for p in points),"需要先确认施法者与目标的位置")
        checks.require(len(points)==1 or exploration_magic.separation(*points)<=5,"酸液飞溅的两个目标必须相距不超过5尺")
        for t,point in zip(targets,points):
            checks.require(exploration_magic.separation(here,point)<=60,"超出施法距离")
            spell_d4.clear_path(state,op,key,t,here,point)
    if s in {*rules_spells.SAVE_DAMAGE,*rules_spells.ROLL_ATTACK,*rules_spells.SAVE_CONDITIONS,"灾祸术","魔法飞弹","火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","曳光弹","致伤术","致病射线","圣火术"} or op.get("harmful"):conditions.check_hostility(state,key,targets)
    if s in {*rules_spells.SAVE_DAMAGE,*rules_spells.ROLL_ATTACK,"魔法飞弹","火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","曳光弹","致伤术","致病射线","圣火术"} or op.get("harmful"):social_magic.harmed(state,key,targets,out)
    if s in {"人类定身术","怪物定身术"} and targets:
        here=divination.where(state,key)
        points=[divination.where(state,t) for t in targets]
        checks.require(here is not None and all(p is not None for p in points),"需要先确认定身术目标的位置")
        checks.require(all(exploration_magic.separation(p,q)<=30 for i,p in enumerate(points) for q in points[:i]),
                "定身术的目标彼此不能超过30尺")
        for t,p in zip(targets,points):
            dist=exploration_magic.separation(here,p)
            checks.require(dist<=int(meta["distance"].split("尺")[0]),"超出定身术施法距离")
            if s=="人类定身术":checks.require(social_magic._humanoid(state,t),"人类定身术只能指定类人生物")
            spell_d4.clear_path(state,op,key,t,here,p)
    if (s in {"放逐术","动物信使","治愈真言","群体治愈真言","治疗祷言","变形术","圣火术","恶言相加","毒气喷溅","酸液飞溅","繁彩球","加速术","灾祸术","人类定身术","怪物定身术","魔法飞弹","枯萎术","解离术"} or op.get("requires_sight")) and targets:
        checks.require(all(conditions.sees_unit(state,key,t,attacks.distance(state,key,t))
                    and not hiding.hidden_from(state,t,key)
                    and not exploration_magic.dancing.naturally_unseen(state,key,t)
                    for t in targets),"此法术需要看见目标")
    ritual=op.get("ritual",False)
    if ritual:
        checks.require("仪式" in meta.get("school","") and (owner in {"奇械师","法师","吟游诗人","德鲁伊","牧师","仪式施法者"} or s==familiars.NAME and owner=="链之魔契"),"无法仪式施法")
        if owner=="法师":checks.require(c["inventory"].get("法术书",0)>0,"法师仪式施法需要自己的法术书（PHB 第114页）。")
    racial=gift is not None and not (s==familiars.NAME and owner=="链之魔契")
    timing="1 动作" if duplicate else meta.get("time","1 动作")
    subtle=op.get("metamagic")=="精妙法术"
    if subtle:
        checks.require("精妙法术" in c.get("choices",{}).get("超魔法",[]),"施法者尚未习得精妙法术。")
    action="reaction" if "反应" in timing else "bonus" if "附赠" in timing else "action"
    if device and not device.get("scroll"):action="action"
    if opportunity:
        checks.require(s!=silence.NAME,"沉默术选择区域，不能作为战地施法者的单体借机反应。")
        checks.require(s!=web.NAME,"蛛网术以一片区域为目标，不能用于战地施法者的单体借机反应。")
        checks.require("战地施法者" in c["feats"] and action=="action" and len(set(targets))==1,"战地施法者反应只可指定引发借机的生物")
        action="reaction"
    if not duplicate and s==alarm.NAME and (state["combat"].get("active") or c.get("long_cast",{}).get("spell")==s):
        checks.require(not opportunity,"警报术的施法时间不能用于借机反应。")
        return alarm.long_start(state,key,op,out,owner,racial,meta,level)
    if s==silence.NAME and ritual and state["combat"].get("active"):
        return long_cast.start_silence(state,key,op,out,owner,racial,meta)
    if s==silence.NAME and ritual and c.get("long_cast",{}).get("spell")==s:
        checks.require(silence.center(state,op,key)==c["long_cast"]["target"],"持续仪式需要保持原来选择的源点。")
        return long_cast.advance(state,key,out)
    if not duplicate and s in long_cast.SUPPORTED and not completed_prayer and (state["combat"].get("active") or c.get("long_cast") and c["long_cast"]["spell"]==s):
        checks.require(not opportunity,"长时间施法不能作为借机反应。")
        if state["combat"].get("active"):return long_cast.start(state,key,op,out,duration_minutes(timing))
        checks.require(long_cast.identity(state,op,key)==c["long_cast"]["target"],"如要改换目标，请先结束先前施法的专注。")
        return long_cast.advance(state,key,out)
    checks.require(completed_prayer or not state["combat"].get("active") or (not ritual and not duration_minutes(timing)),"此法术需要较长施法时间，请在战斗外完成")
    item=op.get("item")
    if not duplicate and s==message_spell.NAME:item=message_spell.material(c,item,owner)
    if not duplicate and s==mending.NAME:
        item=mending.materials(c,item)
    used_item=None if device or npc else check_spell_components(c,owner,spell_details()[casting_spell] if duplicate else meta,item,racial,consume=True,spell=casting_spell,materials=op.get("materials"),subtle=subtle)
    if subtle and not completed_prayer:spend_subtle(c)
    if not completed_prayer:initiative.spend(state,key,action)
    shillelagh.turn_spell(state,key,s,level,action)
    rank=level
    if device:
        rank=device["rank"]
        if device.get("scroll"):
            operations.process(state,{"op":"item","actor":key,"item":item,"quantity":-1,"reason":"诵读法术卷轴"},out,[])
            if level>max([i for i,v in enumerate(c.get("slot_max",[]),1) if v]+[0]):
                if not checks.d20(state,out,"卷轴施法检定",checks.mod(c,ability),10+level,actor_key=key,ability=ability)[0]:return
        else:book_actions.update_charges(state,{"actor":key,"amount":device["cost"],"source":device["source"]},c,item,device["body"],out)
    elif npc and casting_spell in c.get("innate_uses",{}):
        rank=level
        cap=c["innate_uses"][casting_spell]
        if cap is not None:
            usage=c.setdefault("innate_daily",{});day=int(state["minutes"]//1440)
            spent=usage.get(casting_spell,[day,0]);count=spent[1] if spent[0]==day else 0
            checks.require(count<cap,"该法术的每日次数已用尽");usage[casting_spell]=[day,count+1]
    elif npc and level:
        rank=checks.integer(op.get("rank",level),level,9,"怪物法术位")
        slots=c["monster_slots"];checks.require(slots.get(str(rank),0)>0,"数据块法术位用尽");slots[str(rank)]-=1
    elif level and not ritual and not racial:
        rank=build.spend_slot(c,level,op)
    elif gift and gift["source"] in {"精类之触","影界之触","奇械学徒","心灵感应"} and level and (
            op.get("use_slot") or not c["resources"].get(gift.get("resource"),{}).get("remaining")):
        rank=build.spend_slot(c,level,op)
    elif gift:
        rank=gift["cast_rank"]
        if gift["resource"]:
            res=c["resources"][gift["resource"]]
            cost=gift.get("cost",1)
            checks.require(res["remaining"]>=cost,"此法术的特性次数或所需资源不足")
            res["remaining"]-=cost
    elif not level: checks.require(op.get("rank",0)==0,"戏法不使用有环法术位")
    if duplicate:
        level=rank=copy_rank
        out.append(f"祈愿术复制{s}，无需该法术的材料。")
    if targets and all(isinstance(t,str) and t in effects.all_units(state) for t in targets):
        wards=[]
        for target_id in targets:
            ward=antimagic(state,target_id) or any(auras(state,"反魔法力场",target_id))
            for center,zone in auras(state,"法术无效结界",target_id):
                if attacks.distance(state,key,center)>zone["aura_radius"] and level<=zone["rank"]-1:ward=True
            if ward:wards.append(target_id)
        if wards:
            out.append("目标受反魔法区域保护，此次法术对其无效。")
            targets=[t for t in targets if t not in wards]
            if not targets:return
            op={**op,"targets":targets}
            op.pop("target",None)
    if op.get("overchannel"):
        checks.require(owner=="法师" and images.has(c,"超限导能") and 1<=rank<=5,"超限导能需要已解锁特性及一至五环法师伤害法术")
        checks.require(s in (rules_spells.SAVE_DAMAGE.keys() | rules_spells.ROLL_ATTACK.keys() | {"魔法飞弹","马友夫强酸箭"}),"该法术没有可极效化的伤害骰")
        times=c.get("overchannel_uses",0)
        c["overchannel_uses"]=times+1
        if times:
            harm=attacks.damage_roll(state,f"{(times+1)*rank}d12",out,"超限导能反噬")
            damage_rules.harm(state,key,harm,out,key,damage_type="黯蚀",unmitigated=True)
        checks.maximized_spell_damage.set(True)
    if s in spell_d4.REF:spell_d4.eligible(state,op,key,s,rank)
    effects.break_invisibility(state,key)
    if completed_prayer:pass
    elif ritual or duration_minutes(timing):
        effects.stop_concentration(state,key,out)
        initiative.clock(state,casting_minutes(timing,ritual))
        checks.require(c["status"]=="alive" and not conditions.all_names(c)&conditions.INCAPACITATED,"持续施法受到了中断")
    elif not state["combat"].get("active") and action=="action" and s!=stabilization.NAME: initiative.clock(state,0.1)
    duration=meta.get("duration","")
    uses_concentration=images.concentrated(s,rank) if s in images.SPELLS else "专注" in duration or not meta and op.get("concentration")
    if uses_concentration:
        effects.stop_concentration(state,key,out)
        c["concentration"]=s; c["concentration_until"]=state["minutes"]+(duration_minutes(duration) or 1)
    out.append(f"{c['name']}施放{s}（{'仪式' if ritual else str(rank)+'环' if rank else '戏法'}）。"+(f" 依据 {meta['source']}。" if meta.get("source") else f" PHB 第{meta['page']}页。" if meta else ""))
    delivery=familiars.delivery(state,key,op,meta,out)
    if s=="疗伤术":
        recipient=op["target"]
        checks.require(checks.actor(state,recipient).get("status")!="escaped" and web.place_of(state,recipient)==web.place_of(state,key),
                "受治疗的目标必须仍在施法者所在的场景")
        spell_d4.clear_path(state,op,delivery,recipient,exploration_magic.pos(state,delivery),exploration_magic.pos(state,recipient))
        if delivery==key:divination.touch_path(state,key,recipient,checks.actor(state,recipient)["name"],op)
    if op.get("death_touch"):
        checks.require(delivery==key,"死亡之触需要牧师本人以近战攻击命中；魔宠代为传递的接触法术无法触发。")
    target=op.get("target")
    share=beasts.share_target(state,op,s)
    modifier=checks.mod(c,ability); bonus=device["dc"]-8 if device and device.get("dc") else c["casting_dc"]-8 if npc else checks.proficiency(c)+modifier
    from engine import rules_spells
    affinity=rules_spells.elemental_affinity(state,op,out,c,s)
    evocation=0
    if owner=="法师" and "塑能" in meta.get("school","") and images.has(c,"强效塑能") and op.get("empowered_evocation",True):
        evocation=max(0,checks.mod(c,"int"))
    if "evocation_ray" in op:
        checks.require(s=="灼热射线" and evocation>0,"指定射线需要可用的强效塑能加值。")
    distance_factor=2 if "法术射手" in c["feats"] and s in feat_rules.ATTACK_SPELLS else 1
    centered=s in {"流星爆","欧提路克冰封法球","阳炎爆"} and "points" in op or s=="群体疗伤术" or s in {"粉碎音波","火球术"} and "point" in op
    if target and s!=message_spell.NAME and not centered:
        dst=checks.actor(state,target)
        reach=re.match(r"(\d+)\s*尺",meta.get("distance",""))
        maximum=int(reach[1]) if reach else 5 if "触及" in meta.get("distance","") else None
        checks.require(maximum is None or attacks.distance(state,delivery,target)<=maximum*(distance_factor if reach else 1),"超出施法距离")
    if op.get("targets") and s!=message_spell.NAME and not centered:
        ranged=re.match(r"(\d+)\s*尺",meta.get("distance",""))
        if ranged:checks.require(all(attacks.distance(state,key,t)<=int(ranged[1])*distance_factor for t in op["targets"]),"法术超过最大目标距离")
    if s in tactical_cantrips.REF:
        tactical_cantrips.cast(state,op,out,key,s,share)
    elif s==message_spell.NAME:
        message_spell.cast(state,op,out,key,used_item)
    elif s==stabilization.NAME:
        elapsed=.1 if not state["combat"].get("active") and action=="action" else 0
        stabilization.cast(state,op,out,delivery,elapsed)
        if elapsed:initiative.clock(state,elapsed,out)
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
        checks.require(place and origin is not None,"剑刃护壁需要已定位的施法者。")
        point=exploration_magic.coords(op.get("point"))
        checks.require(exploration_magic.separation(origin,point)<=90,"刃墙起点或环心须在90尺内。")
        shape=op.get("shape")
        checks.require(shape in ("直墙","环形墙"),"请指定直墙或环形墙。")
        wall={"place":place,"point":point,"shape":shape,"dc":8+bonus,"source":"phb:r218-1505",
              "height":checks.integer(op.get("height",20),1,20,"墙高"),
              "thickness":checks.integer(op.get("thickness",5),1,5,"墙厚")}
        if shape=="直墙":
            end=exploration_magic.coords(op.get("end"))
            checks.require(end[2]==point[2] and 0<exploration_magic.separation(point,end)<=100,"直墙两端底部须同高，长度至多100尺。")
            wall["end"]=end
        else:
            wall["diameter"]=checks.integer(op.get("diameter"),1,60,"环形墙直径")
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
        checks.require(target in (None,key) and all(t==key for t in targets),"虚假生命只以施法者自身为目标")
        amount=attacks.damage_roll(state,f"1d4+{4+5*(rank-1)}",out,s)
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
        checks.require(target,"治疗法术需要 target")
        sides=4 if s=="治愈真言" else 8
        amount=rules_spells.healing_amount(state,c,s,rank,rank,sides,modifier,out)
        recipients=[dst,checks.actor(state,share)] if share else [dst]
        rules_spells.heal_targets(c,recipients,amount,rank,op,out)
    elif s=="魔法飞弹":
        targets=op.get("targets",[target]*(rank+2))
        checks.require(isinstance(targets,list) and len(targets)==rank+2,"每枚飞弹需有目标")
        dmg=attacks.damage_roll(state,"1d4+1",out,s,evocation=evocation)
        for t,num in Counter(targets).items():
            checks.require(attacks.distance(state,key,t)<=120,"超出飞弹射程")
            effects.try_shield(state,t,out)
            name=checks.actor(state,t)["name"]
            if "护盾术" in effects.effect_names(checks.actor(state,t)):
                out.append(f"{name}的护盾术挡下了 {num} 枚魔法飞弹。")
            else:
                out.append(f"{num} 枚魔法飞弹命中{name}。")
                damage_rules.harm(state,t,num*dmg,out,key,damage_type="力场",spell=True)
    elif s in {"火焰箭","冷冻射线","电爪","冻寒之触","魔能爆","曳光弹","致伤术","致病射线"}:
        checks.require(target or op.get("targets"),"攻击法术需要实际的目标")
        sides={"火焰箭":10,"冷冻射线":8,"电爪":8,"冻寒之触":8,"魔能爆":10,"曳光弹":6,"致伤术":10,"致病射线":8}[s]
        tier=1+sum(c["level"]>=n for n in (5,11,17))
        count=({"曳光弹":3,"致伤术":2,"致病射线":1}[s]+rank) if level else tier if s!="魔能爆" else 1
        aimed=dmg_options.attack_targets(state,op,s,rank,owner,target,tier if s=="魔能爆" else 1)
        origin=divination.where(state,delivery)
        for recipient in dict.fromkeys(aimed):
            spell_d4.clear_path(state,op,delivery,recipient,origin,divination.where(state,recipient))
        for beam,target in enumerate(aimed):
            dst=checks.actor(state,target)
            target=feat_support.redirect(state,key,target,out);dst=checks.actor(state,target)
            checks.require(s not in {"致伤术","电爪"} or attacks.distance(state,delivery,target)<=5,"该法术须触及目标。")
            hit,face=checks.d20(state,out,s,bonus,dst["ac"],op.get("advantage",0),attack=True,actor_key=delivery,target_key=target,context={**op,"reckless":op.get("reckless",False) if beam==0 else False,"ranged_attack":s not in {"电爪","致伤术"},"metal_advantage":s=="电爪"})
            if not hit and s in {"电爪","致伤术"}:maneuvers.prepared_riposte(state,delivery,target,out)
            if hit:
                frost=vigor.frost(dst) if s in {"致伤术","电爪"} else 0
                critical=face==20 or conditions.critical_near(state,delivery,target)
                element={"火焰箭":"火焰","冷冻射线":"冷冻","电爪":"闪电","冻寒之触":"黯蚀","魔能爆":"力场","曳光弹":"光耀","致伤术":"黯蚀","致病射线":"毒素"}[s]
                damage=attacks.damage_roll(state,f"{count}d{sides}",out,s,critical,caster=key,element=element,affinity=affinity,evocation=evocation)
                evocation=0
                affinity=0
                if s=="魔能爆" and "苦痛魔爆" in c.get("choices",{}).get("魔能祈唤",[]):damage=max(0,damage+checks.mod(c,"cha"))
                damage_rules.harm(state,target,damage,out,key,critical,damage_type=element,spell=True,attack_hit=delivery==key,melee_hit=s in {"电爪","致伤术"},delivery=delivery,bypass_resistance=element=="黯蚀" and owner in {"牧师","收割者"} and dmg_options.has(c,"命定毁伤"))
                if s in {"电爪","致伤术"} and op.get("death_touch"):dmg_options.after_weapon_hit(state,{**op,"target":target},True,"徒手",critical,out)
                spell_hits.after_hit(state,op,out,key,target,s,8+bonus)
                vigor.retaliate(state,delivery,target,frost,out)
    elif s=="圣火术":
        passed,_=checks.d20(state,out,f"{dst['name']}对圣火术的敏捷豁免",checks.save_bonus(state,target,"dex"),8+bonus,actor_key=target,save_ability="dex",context={"spell_caster":key,"single_target":True})
        evoker=images.has(c,"强力戏法")
        if not passed or evoker:
            dice_count=1+sum(c["level"]>=n for n in (5,11,17))
            potent=owner=="牧师" and "强力施法" in c.get("subclass_features",{}).get("牧师",[])
            wisdom=max(0,checks.mod(c,"wis")) if potent else 0
            expr=f"{dice_count}d8"+(f"+{wisdom}" if wisdom else "")
            reason=s+"（强力施法）" if wisdom else s
            amount=attacks.damage_roll(state,expr,out,reason)
            if evoker:
                if passed:out.append(f"{dst['name']}豁免成功，强力戏法使伤害减半。")
                amount=feat_support.half_damage(state,target,passed,amount,out)
            damage_rules.harm(state,target,amount,out,key,damage_type="光耀",spell=True)
    elif s=="树肤术":
        recipient=target or next(iter(op.get("targets") or []),key)
        checks.require(not op.get("targets") or op["targets"]==[recipient],"树肤术每次触及一个自愿生物。")
        subject=checks.actor(state,recipient)
        checks.require(subject["status"]=="alive" and op.get("willing") is not False and
                (recipient==key or recipient in checks.names(op.get("willing_targets",[]),"自愿目标")),"请确认树肤术的自愿受术者。")
        if recipient!=delivery:
            origin,end=divination.where(state,delivery),divination.where(state,recipient)
            checks.require(origin is not None and end is not None and exploration_magic.separation(origin,end)<=5,"树肤术需要实际触及目标。")
            spell_d4.clear_path(state,op,delivery,recipient,origin,end)
        subject.setdefault("effects",[]).append({"name":s,"source":s,"caster_id":key,"concentration":True,"until":c["concentration_until"]})
        effects.refresh(subject)
        out.append(f"{subject['name']}的皮肤呈树皮状，当前 AC {subject['ac']}。〔phb:r217-409〕")
    elif s=="法师护甲":
        mage_armor.protection(state,key,op,out,share)
    elif s=="防护善恶":
        ward=op.get("ward_type")
        checks.require(ward in ("异怪","天界生物","元素生物","精类生物","邪魔","不死生物"),"防护善恶须明确选择一种防护的生物类型（ward_type）。")
        checks.require(target and (target==key or target in checks.names(op.get("willing_targets",[]),"自愿目标")),"请确认一个自愿受术者。")
        dst.setdefault("effects",[]).append({"name":s,"source":s,"ref":"phb:r270-635","ward_type":ward,"caster_id":key,
                                            "concentration":True,"until":c["concentration_until"]})
        out.append(f"{dst['name']}获得针对{ward}的防护。")
    elif s=="护盾术":
        recovery.grant_shield(state,c)
    else:
        rules_spells.effect(state,op,out,key,s,level,rank,bonus,affinity,evocation)
    if s=="动物信使":
        hours=24+48*(rank-2)
        history=c.setdefault("animal_messengers",[])
        if previous:=c.pop("last_animal_messenger",None):history.append(previous)
        messenger=checks.actor(state,targets[0])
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


def bind_rule_extensions(
    *, book_actions_provider, long_cast_provider, operations_provider,
):
    """Install domain providers during engine initialization."""
    global book_actions, long_cast, operations
    book_actions = book_actions_provider
    long_cast = long_cast_provider
    operations = operations_provider
