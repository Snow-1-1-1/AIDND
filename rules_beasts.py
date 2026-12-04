"""PHB 93 Beast Master. The beast shares initiative, not the ranger's HP or identity."""
from copy import deepcopy
from fractions import Fraction
import re
import uuid

import library
import rules_forms as forms


SOURCE="phb:r93-1280"
TRAIN="phb:r93-1977"
FURY="phb:r93-2112"
SHARE="phb:r93-2208"
NAMES={"游侠伴侣","野兽伙伴","野兽伴侣","兽性狂怒","特殊训练"}
ALIASES={"黑豹":"Panther","猎鹰":"Hawk"}
SCHEMA="""驯兽师（PHB 93）的野兽有独立编号 hero_beast/companion_beast。feature(name=游侠伴侣) 或 beast：actor=游侠，mode=bond，species=单只野兽，可给pet_name。首次选择在3级；原兽死亡后替换需已有非敌对活兽，target指定个体，quote摘录本场主持原句，耗时8小时。mode=command，command=移动/起立/攻击/疾走/撤离/协助/回避，target=对手，weapon=数据块动作，feet为有方向的尺数，movement可取walk/fly/swim/climb/burrow。11级可传attacks=[{target,weapon},...]或multiattack:true。协助指定ally及target或skill。7级可用action:bonus发非攻击指令；有额外攻击时指挥攻击后可自己attack一次。伙伴随游侠先攻。常规检定直接指定野兽编号，凭灵敏感官时check.sense=嗅觉/听觉/视觉。短休用rest.hit_dice:{hero_beast:1}。15级对自己施加增益，30尺内的伙伴同时获益；未实现的特殊法术引用法术和法术共享裁定实效。"""


def pet_key(owner):return owner+"_beast"


def units(state):
    return {pet_key(k):c["beast_companion"] for k,c in state.get("party",{}).items() if c.get("beast_companion")}


def owner_of(state,key):
    if not isinstance(key,str) or not key.endswith("_beast"):return None
    k=key[:-6]
    return k if state.get("party",{}).get(k,{}).get("beast_companion") else None


def on_turn(state,key):
    battle=state["combat"]
    current=battle["order"][battle["index"]]
    return current==key or owner_of(state,key)==current


def eligible(species):
    import rules as r
    r.require(isinstance(species,str),"请指定书中的野兽种类。")
    p=forms.profile(ALIASES.get(species,species))
    r.require(p["size"] in {"微型","小型","中型"} and Fraction(p["cr"])<=Fraction(1,4),"游侠伴侣至多中型且 CR 不超过 1/4。")
    return p


def _damage(expr,bonus):
    if expr=="—":return expr
    m=re.fullmatch(r"(\d+d\d+)([+-]\d+)?",expr.replace(" ",""),re.I)
    if m:
        n=int(m[2] or 0)+bonus
        return m[1]+(f"{n:+}" if n else "")
    if expr.strip().isdigit():return str(int(expr)+bonus)
    raise ValueError("野兽攻击的印刷伤害骰式无法核实。")


def sync(owner):
    import rules as r
    pet=owner.get("beast_companion")
    if not pet:return
    lv=owner["class_levels"]["游侠"]
    pb=r.proficiency(owner)
    if pet.get("owner_stats")==[lv,pb]:return
    p=eligible(pet["species"])
    maximum=max(p["hp"],4*lv)+pet.get("aid_bonus",0)
    gain=maximum-pet.get("max_hp",maximum)
    hp=min(maximum,max(0,pet["hp"]+gain)) if pet["status"]=="alive" else pet["hp"]
    pet.update(max_hp=maximum,hp=hp,ac=p["ac"]+pb,base_ac=p["ac"]+pb,magic_weapons=lv>=7,owner_stats=[lv,pb],
               skill_bonus={k:v+pb for k,v in p["skill_bonus"].items()},
               save_bonus={k:v+pb for k,v in p["save_bonus"].items()},
               attacks=[{**a,"attack_bonus":a["attack_bonus"]+pb,"damage":_damage(a["damage"],pb)} for a in p["attacks"]])
    r.effects.refresh(pet)


def _witness(state,target,pet,op,context):
    import rules as r
    location=state.get("scene_location","");context=context or {}
    if target:
        r.require(target.get("location",location)==location and target["status"]=="alive" and not target.get("concealed"),"这只野兽必须仍在场且存活。")
        contact=state.get("social_contacts",{}).get(op.get("target"),{})
        session=contact.get("session",{})
        attitude=session.get("current") if session.get("location")==location else contact.get("baseline")
        if attitude in ("友善","冷漠"):return "已登记态度："+attitude
        if attitude=="敌对":raise ValueError("这只野兽目前仍然敌对。")
    quote=r.string(op.get("quote"),"此前主持描述的非敌对野兽原句",350)
    last=context.get("last_scene","")
    r.require(context.get("witness_location",location)==location,"先前目击的地点和当前所在地点不同。")
    known={pet["name"],op.get("species"),target.get("name"),target.get("species")}-{None,""}
    r.require(quote in last and any(n in quote for n in known),"接替须有同一现场、同一野兽的已发生叙事。")
    r.require(re.search("非敌对|不具敌意|没有敌意|温顺|驯服|亲近|友善|友好|信任|愿意跟随|蹭|亲昵",quote)
              and not re.search("如果|也许|假如|听说|不愿|并?不(?:愿|温顺|亲近|友善|友好|信任)|并非(?:友好|温顺)|假装",quote),"需有当前野兽非敌对的实际依据。")
    if not target:
        r.require(not any(v.get("witness")==quote and v.get("bond_location")==location for c in state["party"].values()
                         for v in [c.get("beast_companion") or {},*c.get("beast_history",[])]),"此前出现的同一个体已与游侠联结。")
    return quote


def _bond(state,key,c,op,out,context,prior_enemies):
    import rules as r
    r.require(not state["combat"].get("active"),"建立伴侣联结需在战斗外完成。")
    r.require(r.feat_support.awake(c),"只有清醒在场的游侠才能建立联结。")
    old=c.get("beast_companion")
    r.require(not old or old["status"]=="dead","只能在先前的伴侣死亡后建立新联结。")
    source_key=op.get("target")
    source=state["enemies"].get(source_key,{}) if source_key else {}
    if source_key:r.require(source_key in prior_enemies and source and source["status"]=="alive" and not source.get("allied_mount"),"请选择先前已在场、仍存活且未受他人控制的野兽。")
    name=r.string(op.get("species") or source.get("species"),"野兽种类")
    p=eligible(name)
    if source:
        actual=eligible(source["species"])
        r.require(p["name"] in {actual["name"],forms.block(actual["name"])[0].get("base")},"所指定的个体和野兽数据块种类不同。")
        p=actual
    elif forms.block(p["name"])[0].get("base"):raise ValueError("具名冒险个体须先实际遇见并以其现场编号建立联结。")
    witness=_witness(state,source,p,op,context) if old or source else ""
    nickname=r.string(op.get("pet_name") or (op.get("name") if op.get("op")=="beast" else None) or source.get("name") or p["name"],"伙伴名字",60)
    if old:
        c.setdefault("beast_history",[]).append({k:old.get(k) for k in ("bond_id","name","species","source","bonded_at","died_at","witness","bond_location")})
        r.clock(state,480)
    pet={"id":pet_key(key),"owner":key,"bond_id":str(uuid.uuid4()),"bonded_at":state["minutes"],"bond_location":state.get("scene_location",""),"witness":witness,
         "name":nickname,"species":p["name"],"source":p["source"],"ref":p["ref"],"size":p["size"],"cr":p["cr"],
         "abilities":deepcopy(p["abilities"]),"speed":p["speed"],"movement":p["movement"],"senses":p["senses"],
         "traits":p["traits"][:],"darkvision":p["darkvision"],"immunities":p["immunities"][:],"resistances":p["resistances"][:],
         "conditions":[],"effects":[],"status":"alive","hp":max(p["hp"],4*c["class_levels"]["游侠"]),
         "hit_dice":p["hit_count"],"hit_dice_max":p["hit_count"],"hit_die":p["hit_die"],"resources":{},"saves":list(p["save_bonus"]),
         "skills":list(p["skill_bonus"]),"feats":[],"class_levels":{},"subclasses":{},"choices":{},"xp":0}
    c["beast_companion"]=pet
    sync(c)
    if source:
        pet["hp"]=max(1,pet["max_hp"]-max(0,source["max_hp"]-source["hp"]))
        pet["effects"]=deepcopy(source.get("effects",[]));pet["conditions"]=source.get("conditions",[])[:]
        pet["former_id"]=source_key;r.effects.refresh(pet)
        del state["enemies"][source_key]
    out.append(f"{c['name']}与{nickname}（{p['name']}，CR {p['cr']}）建立联结。伙伴 HP {pet['hp']}/{pet['max_hp']}，AC {pet['ac']}。")


def attach(state,positions):
    import rules as r
    b=state["combat"]
    for key,pet in units(state).items():
        owner=pet["owner"]
        if owner not in b["actors"] and key not in b["actors"] or pet["status"]!="alive":continue
        if key not in b["actors"]:b["actors"].append(key)
        default=b["positions"].get(key,b["positions"].get(owner,0))
        b["positions"][key]=r.integer(positions.get(key,default),-10000,10000,"野兽位置")
        b["budgets"][key]=r.budget_for(pet)
        pet["dodging"]=True
        ready_reaction(state,key)


def ready_reaction(state,key):
    import rules as r
    pet=r.actor(state,key)
    melee=next((a for a in pet["attacks"] if "远程" not in a.get("text","")),None)
    if melee and not pet.get("declines_opportunity"):
        state["combat"].setdefault("opportunity",{}).setdefault(key,{"weapon":melee["name"]})


def end_turn(state,owner,out):
    import rules as r
    key=pet_key(owner);b=state["combat"]
    if key not in b.get("budgets",{}):return
    autonomous(state,owner,out)
    r.effects.before_turn_end(state,key,out)
    if key in b.get("surprised",[]):
        b["surprised"].remove(key)
        b["budgets"][key]["reaction"]=1


def begin_turn(state,owner):
    import rules as r
    b=state["combat"];key=pet_key(owner)
    if key not in b.get("budgets",{}):return
    p=r.actor(state,key)
    r.effects.before_turn_start(state,key)
    p["speed"]=eligible(p["species"])["speed"]
    b["budgets"][key]=r.budget_for(p)
    p.pop("beast_help",None)
    p["dodging"]=p["status"]=="alive"
    if key in b.get("surprised",[]):b["budgets"][key].update(action=0,bonus=0,reaction=0,feet=0,haste=0)
    ready_reaction(state,key)


def trait_advantage(state,key,target,attack,save,context):
    import rules as r
    if not owner_of(state,key) and not r.familiars.own(state,key):return False
    p=r.actor(state,key)
    if attack and target and "集群战术" in p["traits"]:
        actors=state["combat"].get("actors",[])
        return any(k!=key and k!=target and r.feat_support.friendly(state,k)
                   and r.feat_support.awake(r.actor(state,k)) and r.distance(state,k,target)<=5 for k in actors)
    sense=context.get("sense")
    if not attack and not save and context.get("skill")=="察觉" and sense in ("嗅觉","听觉","视觉"):
        blocked={"听觉":"耳聋","视觉":"目盲"}.get(sense)
        return blocked not in r.effects.effect_names(p) and any("敏锐" in t and sense[0] in t for t in p["traits"])
    return False


def help_attack(state,actor,target,attack,save,skill):
    from rules_familiar import units as familiar_units
    helped=False
    for p in (*units(state).values(),*familiar_units(state).values()):
        aid=p.get("beast_help")
        if (aid and p["status"]=="alive" and aid["ally"]==actor and not save and
                ((attack and target and aid.get("target")==target) or
                 (not attack and not aid.get("target") and skill and aid.get("skill")==skill))):
            p.pop("beast_help");helped=True
    return helped


def _sequence(pet,op,level):
    import rules as r
    if op.get("multiattack"):
        raw=forms.block(pet["species"])[-1]
        line=next((s for s in raw.splitlines() if re.match(r"^>\*\*\*多重攻击",s)),"")
        attacks=[{"weapon":a["name"],"target":op.get("target")} for a in pet["attacks"] if "一次"+a["name"] in line]
        r.require(level>=11 and len(attacks)>=2,"多重攻击需要11级并按数据块列出的实际攻击组合。")
        return attacks
    seq=op.get("attacks")
    if seq is None:seq=[{"target":op.get("target"),"weapon":op.get("weapon")}]
    r.require(isinstance(seq,list) and 1<=len(seq)<=(2 if level>=11 else 1) and all(isinstance(a,dict) and isinstance(a.get("target"),str) for a in seq),"本次指挥须指定有效目标，并遵守相应等级的野兽攻击次数。")
    return seq


def command(state,owner,op,out,*,independent=False):
    import rules as r
    c=r.actor(state,owner);p=c.get("beast_companion");key=pet_key(owner)
    r.require(p and p["status"]=="alive","没有能够行动的在世野兽伴侣。")
    battle=state["combat"];r.require(battle.get("active") and key in battle["budgets"] and on_turn(state,key),"只能在游侠的先攻回合指挥参战伙伴。")
    r.require(not r.effects.effect_names(p)&r.conditions.INCAPACITATED,"野兽当前失能。")
    if not independent:
        r.require(owner in battle["budgets"] and owner not in battle.get("surprised",[]) and c["status"]=="alive" and not r.effects.effect_names(c)&(r.conditions.INCAPACITATED|{"沉默"}) and "耳聋" not in r.effects.effect_names(p)
                  and not r.forms.active(c),"游侠须能在场发出伙伴听得见的声音指令。")
    cmd=op.get("command");lv=c["class_levels"]["游侠"];budget=battle["budgets"][key]
    r.require(key not in battle.get("surprised",[]),"受突袭的野兽尚不能行动。")
    if cmd=="起立":
        r.conditions.stand(state,key,out);return
    if op.get("feet") is not None or cmd=="移动":
        r.forms.movement(state,key,op.get("movement"))
        r.conditions.move(state,key,{"feet":op.get("feet"),"difficult":op.get("difficult",False)},out)
        if cmd=="移动":return
        battle=state["combat"];budget=battle["budgets"][key];p=r.actor(state,key);c=r.actor(state,owner)
        r.require(r.feat_support.awake(p),"野兽在移动过程中失去了行动能力。")
    r.require(cmd in {"攻击","疾走","撤离","协助","回避"},"请选择野兽能够执行的指令。")
    if cmd=="回避":
        r.require(budget["action"] and not budget.get("commanded"),"野兽本回合已执行了其他动作。")
        p["dodging"]=True;out.append(f"{p['name']}保持回避。");return
    r.require(not budget.get("commanded") and budget["action"]>0,"野兽本回合的动作已用。")
    action=op.get("action","action")
    r.require(action=="action" or action=="bonus" and lv>=7 and cmd in {"疾走","撤离","协助"} and not budget.get("attacked"),
              "仅7级特殊训练可以用附赠动作下达非攻击指令。")
    if not independent:r.spend(state,owner,action)
    p["dodging"]=False;budget["commanded"]=True
    if cmd=="攻击":
        seq=_sequence(p,op,lv)
        budget["attacked"]=True
        for i,a in enumerate(seq):
            if i:budget["attacks"]+=1
            r.attack(state,{"actor":key,"target":a["target"],"weapon":a.get("weapon")},out)
        extra=any(c["class_levels"].get(job,0)>=5 for job in ("战士","野蛮人","武僧","游侠","圣武士")) or c.get("subclasses",{}).get("吟游诗人")=="勇气学院" and c.get("class_levels",{}).get("吟游诗人",0)>=6
        if extra and not independent:battle["budgets"][owner]["attacks"]+=1
    else:
        r.spend(state,key,"action")
        if cmd=="疾走":budget["feet"]+=r.effects.speed(p);budget["dashed"]=True
        elif cmd=="撤离":budget["disengaged"]=True
        else:
            ally=op.get("ally",owner);r.require(ally in battle["actors"] and r.feat_support.friendly(state,ally) and ally!=key,"请选择参战盟友协助。")
            if op.get("skill"):
                r.require(op["skill"] in r.SKILL,"协助须指明实际技能。")
                p["beast_help"]={"ally":ally,"skill":op["skill"]}
            else:
                target=op.get("target")
                r.require(target in state["enemies"] and target in battle["actors"] and r.distance(state,key,target)<=5,"攻击协助需要在敌人5尺内。")
                p["beast_help"]={"ally":ally,"target":target}
        out.append(f"{p['name']}执行{cmd}。")


def autonomous(state,owner,out):
    import rules as r
    b=state["combat"];key=pet_key(owner)
    if key not in b.get("budgets",{}):return
    c=r.actor(state,owner);p=r.actor(state,key)
    if owner in b["budgets"] and r.feat_support.awake(c):return
    if key in b.get("surprised",[]) or not r.feat_support.awake(p) or b["budgets"][key].get("commanded"):return
    hit=b.get("last_weapon_attack",{});enemy=hit.get("actor")
    if (enemy in state["enemies"] and hit.get("target") in {owner,key} and r.actor(state,enemy)["status"]=="alive"
            and p["attacks"] and r.distance(state,key,enemy)<=p["attacks"][0].get("reach",5)):
        command(state,owner,{"command":"攻击","target":enemy},out,independent=True)


def apply(state,op,out,context,prior_enemies):
    import rules as r
    key=op.get("actor","hero");c=r.actor(state,key)
    r.require(key in state["party"] and c.get("subclasses",{}).get("游侠")=="驯兽师" and c.get("class_levels",{}).get("游侠",0)>=3,"角色须为至少3级的驯兽师游侠。")
    mode=op.get("mode") or ("command" if op.get("command") else "bond")
    if op.get("op")=="feature" and op.get("name") in {"特殊训练","兽性狂怒"}:
        required=7 if op["name"]=="特殊训练" else 11
        r.require(mode=="command" and c["class_levels"]["游侠"]>=required,f"{op['name']}需要{required}级及实际的指挥动作。")
    if mode=="bond":_bond(state,key,c,op,out,context,prior_enemies)
    elif mode=="command":command(state,key,op,out)
    else:raise ValueError("兽伴支持 bond / command。")


def rest(state,op,out,participants):
    import rules as r
    for key,p in participants:
        if p["status"]!="alive":continue
        if op["kind"]=="long":
            p["last_long_rest"]=state["minutes"]
            p.pop("temp_hp",None);p.pop("temp_hp_source",None)
            p["hp"]=p["max_hp"];p["hit_dice"]=min(p["hit_dice_max"],p["hit_dice"]+max(1,p["hit_dice_max"]//2))
        else:
            count=r.integer(op.get("hit_dice",{}).get(key,0),0,p["hit_dice"],"野兽使用的生命骰数")
            for _ in range(count):
                p["hit_dice"]-=1
                result=r.damage_roll(state,f"1d{p['hit_die']}{r.mod(p,'con'):+}",out,p["name"]+"生命骰")
                r.heal(p,result+r.song_recovery(state,p,out),out)


def sheet(card):
    p=card.get("beast_companion")
    if not p:return {}
    data={k:deepcopy(p[k]) for k in ("id","name","species","size","cr","hp","max_hp","ac","hit_die","hit_dice","hit_dice_max","status","speed","movement","senses","traits","conditions","ref","skill_bonus","save_bonus","attacks","magic_weapons")}
    data.update(temp_hp=p.get("temp_hp",0),effects=[{"name":e["name"],"until":e["until"]} for e in p.get("effects",[]) if "until" in e])
    return {"beast_companion":data}


def share_target(state,op,spell):
    import rules as r
    owner=op.get("actor","hero");c=r.actor(state,owner);pet=c.get("beast_companion")
    targets=op.get("targets") or ([op["target"]] if op.get("target") else [])
    self_only=set(targets)=={owner} or not targets and spell in {"虚假生命","护盾术","法师护甲",*r.exploration_magic.SPEECH}
    if pet and not targets and not self_only:
        from rules_catalog import spell_details
        self_only=spell_details().get(spell,{}).get("distance","").strip()=="自身"
    allowed=bool(pet and pet["status"]=="alive" and c.get("class_levels",{}).get("游侠",0)>=15 and
                 c.get("subclasses",{}).get("游侠")=="驯兽师" and self_only and r.distance(state,owner,pet["id"])<=30
                 and (not state["combat"].get("active") or pet["id"] in state["combat"]["budgets"]))
    if op.get("share") is True:
        r.require(allowed,"法术共享需要15级驯兽师，施法目标仅为自身且在世伴侣在30尺内。")
    return pet["id"] if allowed else None


def share_effect(state,owner,target,spell,out):
    import rules as r
    if not target or spell in {"虚假生命","疗伤术","治愈真言",*r.vigor.REF,*r.restoration.REF}:return
    if spell not in (set(r.effects.TARGETS)-{"灾祸术"})|{"护盾术","法师护甲",*r.exploration_magic.SPEECH}:
        out.append(f"法术共享适用于{r.actor(state,target)['name']}。{spell}对伙伴的具体效果须按该法术原文裁定。〔{SHARE}〕")
        return
    c=r.actor(state,owner);pet=r.actor(state,target)
    fx=next((f for f in reversed(c.get("effects",[])) if f.get("name")==spell),None)
    if not fx:return
    pet["effects"]=[e for e in pet["effects"] if not(e.get("name")==spell and e.get("caster_id")==fx.get("caster_id"))]
    pet["effects"].append(deepcopy(fx));r.effects.refresh(pet)
    if spell=="加速术" and target in state["combat"].get("budgets",{}):
        budget=state["combat"]["budgets"][target]
        budget["haste"]=1;budget["feet"]+=r.effects.speed(pet)//2
    out.append(f"法术共享使{pet['name']}也受到{spell}。")
