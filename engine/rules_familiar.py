"""Find Familiar, PHB physical page 240. Bond identity survives a change of form."""
from engine import checks
from engine import initiative
from engine import rules_beasts
from books import catalog as rules_catalog
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_spell_hits
import re
from math import ceil
from uuid import uuid4

from engine import rules_forms as forms

NAME="获得魔宠"
REF="phb:r240-397"
SHAPES=dict(zip("蝙蝠 猫 螃蟹 青蛙 鹰 蜥蜴 章鱼 猫头鹰 毒蛇 鱼 老鼠 渡鸦 海马 蜘蛛 鼬鼠".split(),
                "Bat Cat Crab Frog Hawk Lizard Octopus Owl Poisonous_Snake Quipper Rat Raven Sea_Horse Spider Weasel".split()))
ALIASES={"蟹":"螃蟹","蟾蜍":"青蛙","隼":"鹰","猎鹰":"鹰","食人鱼":"鱼","鼬":"鼬鼠"}
KINDS={"天界":"天界生物","天体":"天界生物","天界生物":"天界生物","精类":"精类生物","精类生物":"精类生物","邪魔":"邪魔"}
CHAIN_REF="phb:r107-1496"
VOICE_REF="phb:r111-1500"
SPECIAL={"小魔鬼":"Imp","伪龙":"Pseudodragon","夸赛魔":"Quasit","小妖精":"Sprite"}
ALIASES.update({"小恶魔":"夸赛魔","小仙灵":"小妖精"})
SCHEMA="""获得魔宠 cast 含 form（PHB240十五种）、spirit（天界生物/精类生物/邪魔）、point（10尺内未占据空间），ritual 按玩家选择；已有魔宠重新施展只改原有精魄形态。familiar:{actor:主人,mode:senses/telepathy/pocket/release/return/order,point:归返30尺内,order:{action:dodge/help/move/dash/disengage/search,feet,mode:fly或walk,target,ally}}。探索移动可用 order.point 指定已量明的三维终点 [横,纵,高]，与 feet 二选一。战斗魔宠独立先攻，指令在自己回合执行。借用感官须先用动作；然后通过魔宠察觉可用 check.actor=主人,via_familiar:true,sense:视觉/听觉，与魔宠自己的检定区分。主角所得只来自该魔宠所处位置与感官；不自动看透阻隔、陷阱、墙后生物或秘密。传递触及法术仍为主人的cast，附via_familiar:true及target。"""
SCHEMA+=" 链之魔契(PHB107)另有四形态；主人自己的攻击动作放弃一次攻击，用familiar.mode=chain_attack,weapon,target，魔宠耗反应。缚主之音(PHB111)同位面远距交流、借感官；已有感官连结时用mode=voice,message传话。跨场景位面必须已有见闻可核实；远距传递触及法术仍限100尺。"


def units(s):
    return {key+"_familiar":c["familiar"] for key,c in s.get("party",{}).items() if c.get("familiar")}


def reagents(inventory):
    from collections import Counter
    from engine.rules_materials import listed_prices_cp
    available={i:q for i,q in inventory.items() if q>0}
    checks.require(any(re.search(r"黄铜(?:火)?盆",i) for i in available),"需要一只可烧材料的黄铜盆。")
    pats=("木炭",r"焚香|熏香|薰香","香草")
    def worth(item):
        return next(listed_prices_cp(item),0)
    for item in available:
        if not re.search("盆",item) and all(re.search(pat,item) for pat in pats) and worth(item)>=1000:return Counter({item:1})
    chosen=Counter()
    for pat in pats:
        item=next((n for n in available if available[n] and re.search(pat,n) and not re.search("盆",n)),None)
        checks.require(item,"须在黄铜盆中烧尽价值至少十金币的木炭、焚香及香草。")
        if not chosen[item]:chosen[item]=1
    total=sum(worth(i)*n for i,n in chosen.items())
    for item in available:
        if total>=1000:break
        if not any(re.search(p,item) for p in pats) or "盆" in item or not (price:=worth(item)):continue
        extra=min(available[item]-chosen[item],ceil((1000-total)/price))
        chosen[item]+=extra;total+=extra*price
    checks.require(total>=1000,"需要核实木炭、焚香和香草的总价值至少为十金币。")
    return chosen


def own(s,key):
    return key[:-9] if isinstance(key,str) and key in units(s) else None


def chain(c):
    return c.get("class_levels",{}).get("邪术师",0)>=3 and "链之魔契" in c.get("choices",{}).get("魔契恩泽",[])


def voice(c):
    return chain(c) and "缚主之音" in c.get("choices",{}).get("魔能祈唤",[])


def plane(s,place):
    # A campaign may explicitly locate multiple scenes on the same named plane.
    return s.get("location_planes",{}).get(place)


def record_planes(s,context,extra_places=()):
    maybe={s.get("scene_location",""),*extra_places}
    for card in s.get("party",{}).values():
        maybe.update((card.get("familiar",{}).get("location",""),card.get("travel_location","")))
    recent=[context.get("last_scene",""),*context.get("witnessed_transfers",[])]
    for line in recent:
        for clause in re.split(r"[。！？\n]",line):
            if re.search("据说|传闻|假如|如果|不在|不属于|以前|曾经|或许|可能|你说|声称",clause):continue
            for name in filter(None,maybe):
                plane_name=re.search(re.escape(name)+r"(?:与[^，。]{1,20})?(?:同|都|均)?(?:位于|处于|属于|处在|在)([\u4e00-\u9fff]{1,12}位面)",clause)
                if plane_name:s.setdefault("location_planes",{})[name]=plane_name[1]


def same_plane(s,c,p):
    if p.get("presence")!="present":return False
    here=c.get("travel_location") if c.get("travel_separated") else s.get("scene_location","")
    if here==p.get("location"):return True
    a,b=plane(s,here),plane(s,p.get("location"))
    return bool(a and a==b)


def can_link(s,key,p):
    return in_range(s,key,p) or voice(s["party"][key]) and same_plane(s,s["party"][key],p)


def station(s):
    return s["combat"]["positions"] if s.get("combat",{}).get("active") else s.setdefault("scene_positions",{}).setdefault(s.get("scene_location",""),{})


def point(s,key):
    return rules_divination.where(s,key)


def vacant(s,key,target,maximum,old=None):
    here=point(s,key)
    checks.require(here is not None,"须先确认施法者在本场景中的位置。")
    # The player may leave the precise empty square to the referee.
    geometry=rules_exploration_magic
    occupied={tuple(geometry.coords(pos)) for uid in rules_effects.all_units(s) if uid!=old and (pos:=point(s,uid)) is not None}
    x,y,z=geometry.coords(here)
    if target is None:
        target=next(((x+d,y,z) for distance in range(5,maximum+1,5) for d in (distance,-distance) if (x+d,y,z) not in occupied),None)
    checks.require(target is not None,"没有找到空位，请指定出现位置。")
    dest=geometry.coords(target)
    checks.require(geometry.separation(here,dest)<=maximum and tuple(dest) not in occupied,"出现位置必须在指定距离内且未被占用。")
    if s["combat"].get("active"):return geometry.axis_point(dest,label="魔宠出现位置")
    return geometry.location_point(dest)


def cast(s,key,op,out):
    c=checks.actor(s,key);old=c.get("familiar",{})
    prior=old.get("presence") not in (None,"released")
    choice=op.get("form") or op.get("species") or (old.get("form") if prior else None)
    checks.require(isinstance(choice,(str,type(None))) and isinstance(op.get("spirit"),(str,type(None))),"请分别选择一种形态与一种精魄类别。")
    form=ALIASES.get(choice,choice)
    available={**SHAPES,**(SPECIAL if chain(c) else {})}
    checks.require(form in available,"请选择魔宠形态："+ "、".join(available)+"。")
    kind=KINDS.get(op.get("spirit"),old.get("creature_type") if prior and not op.get("spirit") else None)
    checks.require(kind and (not prior or kind==old["creature_type"]),"请选择天界生物、精类生物或邪魔。已有精魄重新施法只改变动物形态。")
    uid=key+"_familiar";position=vacant(s,key,op.get("point"),10,uid)
    profile=forms.profile(available[form].replace("_"," "),pact=chain(c))
    raw_languages=forms._line(forms.block(profile["name"])[4],"语言")
    speech=re.sub(r"心灵感应\s*\d+\s*尺","",raw_languages).strip(" —-，,")
    bond=old["bond_id"] if prior else uuid4().hex
    c["familiar"]=p={**{k:profile[k] for k in ("abilities","size","speed","movement","senses","darkvision","skills","immunities",
        "resistances","ref","source","traits","save_bonus","skill_bonus","hit_die","ac") if k in profile},
        "id":old.get("id",bond) if prior else bond,"bond_id":bond,"owner":key,"name":(old.get("name") if prior else None) or "魔宠",
        "form":form,"species":profile["name"],"creature_type":kind,"hp":profile["hp"],"max_hp":profile["hp"],"base_ac":profile["ac"],
        "skills":list(profile["skill_bonus"]),"saves":list(profile["save_bonus"]),"feats":[],"class_levels":{},"effects":[],"conditions":[],
        "languages":[speech] if speech and speech!="无" else [],"attacks":profile["attacks"],
        "status":"alive","presence":"present","location":s.get("scene_location",""),"resources":{}}
    for label,field in (("盲视","blindsight"),("真实视觉","truesight")):
        if radius:=re.search(label+r"\s*(\d+)\s*尺",p["senses"]):p[field]=int(radius[1])
    if prior and old.get("presence")=="present" and old["form"]==form:
        p.update(hp=old["hp"],conditions=old["conditions"],effects=old["effects"])
    station(s)[uid]=position
    out.append(f"{c['name']}的{kind}魔宠以{form}形态出现在 {position} 尺处，HP {p['hp']}/{p['max_hp']}，AC {p['ac']}。")


def reset_senses(card):
    card.pop("familiar_senses",None)


def tick(s,key=None):
    for owner,c in s.get("party",{}).items():
        p=c.get("familiar",{})
        aid=p.get("beast_help",{})
        if aid.get("until",float("inf"))<=s["minutes"] or key==owner+"_familiar":
            p.pop("beast_help",None)
        sight=c.get("familiar_senses")
        if not sight:continue
        if key==owner or sight.get("until",float("inf"))<=s["minutes"] or not can_link(s,owner,p):
            reset_senses(c)


def sensory_actor(s,key,op):
    if not op.get("via_familiar"):return key
    card=s["party"].get(key,{})
    pet=card.get("familiar",{})
    checks.require(card.get("familiar_senses") and can_link(s,key,pet),"须先使用动作借用当前魔宠的感官。")
    checks.require(op.get("sense") in {"视觉","sight","听觉","hearing"} and not op.get("save"),"感官连结只传递魔宠的视觉和听觉。")
    if target:=op.get("target"):
        subject=checks.actor(s,target)
        site=subject.get("travel_location") or subject.get("location") or s.get("scene_location","")
        checks.require(site==pet.get("location"),"魔宠的感官只能观察它自己所在场景中的目标。")
    return key+"_familiar"


def vanish(s,uid,out):
    p=units(s).get(uid)
    if not p:return False
    p.update(presence="vanished",status="dead",hp=0)
    p.pop("beast_help",None)
    p.pop("orders",None)
    reset_senses(s["party"][p["owner"]])
    out.append(f"{p['name']}的形体消失，没有留下遗体；重新施展获得魔宠可使它再现。")
    return True


def in_range(s,owner,p):
    here=point(s,owner);there=point(s,owner+"_familiar")
    return p["presence"]=="present" and p.get("location")==s.get("scene_location","") and here is not None and there is not None and rules_exploration_magic.separation(here,there)<=100


def perform(s,uid,order,out):
    p=checks.actor(s,uid);act=order.get("action")
    checks.require(p["presence"]=="present" and p["status"]=="alive","魔宠没有出现在此处。")
    checks.require(act in ("move","dodge","disengage","dash","help","search","interact","hide"),"请选择非攻击的魔宠行动。")
    battle=s["combat"].get("active")
    if act=="move":
        mode=order.get("mode","walk")
        rules_forms.movement(s,uid,mode)
        if battle:
            checks.require("point" not in order,"先攻战线上请用有方向的 feet 指定移动距离。")
            rules_conditions.move(s,uid,order,out)
        else:
            here=point(s,uid);checks.require(here is not None,"须先核对魔宠当前的位置。")
            geometry=rules_exploration_magic
            checks.require(("point" in order)!=("feet" in order),"请指定目的地 point 或沿横轴移动的 feet。")
            if "point" in order:dest=geometry.location_point(order["point"])
            else:
                x,y,z=geometry.coords(here)
                dest=geometry.location_point([x+checks.integer(order["feet"],-10000,10000,"移动距离"),y,z])
            length=geometry.separation(here,dest)
            checks.require(length<=rules_effects.speed(p),"单次移动超出魔宠在当前移动方式下的速度。")
            station(s)[uid]=dest;out.append(f"{p['name']}移动 {length:g} 尺，目前位于 {dest} 尺处。")
    elif act=="help":
        initiative.spend(s,uid,"action");ally=order.get("ally",p["owner"]);checks.actor(s,ally)
        target=order.get("target");skill=order.get("skill")
        checks.require(bool(target)!=bool(skill),"请选择协助一次攻击或一项技能检定。")
        checks.require(ally!=uid,"魔宠只能协助其他生物。")
        distance=rules_exploration_magic.known_distance(point(s,target or ally),point(s,uid))
        if target:checks.require(distance is not None and distance<=5,"协助攻击需魔宠在目标五尺内。")
        else:checks.require(skill in rules_catalog.SKILL and distance is not None and distance<=5,"请指定魔宠能够在身旁协助的实际技能检定。")
        p["beast_help"]={"ally":ally,"target":target,"skill":skill}
        if not battle:
            # The order itself advances the exploration clock by six seconds.
            p["beast_help"]["until"]=round(s["minutes"]+.2,2)
        out.append(f"{p['name']}协助{checks.actor(s,ally)['name']}。")
    else:
        initiative.spend(s,uid,"action")
        budget=initiative.turn_budget(s,uid)
        if act in {"search","interact","hide"}:
            desc={"search":"搜索周遭","interact":"尝试操作眼前的物件","hide":"寻找遮蔽物并尝试躲藏"}[act]
            out.append(f"{p['name']}用动作{desc}。成功与否依实际场景和检定决定。")
        elif act=="dodge":p["dodging"]=True;out.append(f"{p['name']}执行闪避。")
        elif act=="dash":
            if budget:budget["feet"]+=rules_effects.speed(p);budget["dashed"]=True
            out.append(f"{p['name']}执行疾走。")
        elif act=="disengage":
            if budget:budget["disengaged"]=True
            out.append(f"{p['name']}执行撤离。")


def apply(s,op,out):
    key=op.get("actor","hero")
    if op.get("mode")=="wake":
        target=op.get("target")
        checks.require(target!=key and any(e.get("familiar_sting") for e in checks.actor(s,target).get("effects",[])),"目标没有魔宠毒素造成的昏迷。")
        distance=rules_exploration_magic.known_distance(point(s,key),point(s,target))
        checks.require(distance is not None and distance<=5,"须能实际触及待唤醒的目标。")
        initiative.spend(s,key,"action");awaken(s,target,out)
        if not s["combat"].get("active"):initiative.clock(s,.1)
        return
    if own(s,key):
        checks.require(op.get("mode")=="act","魔宠在自己回合执行其独立动作。")
        perform(s,key,op.get("order",{}),out);return
    c=checks.actor(s,key);p=c.get("familiar");mode=op.get("mode")
    checks.require(p and p["presence"]!="released","该角色没有已建立联结的魔宠。")
    uid=key+"_familiar"
    if mode=="chain_attack":
        checks.require(chain(c) and p["presence"]=="present" and s["combat"].get("active"),"只有链之魔契能用主人的攻击动作换取现身魔宠的反应攻击。")
        checks.require(rules_beasts.on_turn(s,key),"须在主人自己的攻击动作中让出一次攻击。")
        attacks.spend_attack(s,key,{"action":"action"},sacrifice=True)
        attacks.attack(s,{"actor":uid,"target":op.get("target"),"weapon":op.get("weapon"),"action":"reaction"},out,familiar_strike=True)
        return
    if mode=="order":
        checks.require(can_link(s,key,p),"传达命令需在心灵交流范围内。")
        order=op.get("order",{});checks.require(isinstance(order,dict) and order.get("action") in {"move","help","search","dodge","disengage","dash","interact","hide"},"普通魔宠不能攻击；请明确一个可执行的指令。")
        if s["combat"].get("active"):
            p["orders"]=[order];out.append("魔宠收到命令，将在自己的先攻回合行动。");return
        perform(s,uid,order,out)
    elif mode=="telepathy":
        checks.require(can_link(s,key,p),"心灵交流须在一百尺内，或由缚主之音确认处于同一位面。")
        out.append("心灵交流已经传达。");return
    elif mode=="voice":
        checks.require(voice(c) and c.get("familiar_senses") and can_link(s,key,p),"通过魔宠说话需要缚主之音、同一位面及已借用的感官。")
        line=checks.string(op.get("message"),"实际说出的话",300)
        out.append("魔宠用你的声音说：“"+line+"”");return
    elif mode=="senses":
        checks.require(can_link(s,key,p),"通过魔宠感知须在一百尺内，或由缚主之音确认处于同一位面。")
        initiative.spend(s,key,"action")
        c["familiar_senses"]={} if s["combat"].get("active") else {"until":round(s["minutes"]+.2,2)}
        c["familiar_senses"]["bond"]=p["bond_id"]
        out.append(f"你通过{p['form']}的眼睛和耳朵感知。它的感官：{p['senses']}。直到你的下一回合，你的本体等同目盲和耳聋。")
    elif mode in ("pocket","release","return"):
        checks.require(mode!="release" or op.get("permanent") is True,"永久解散须明确选择。")
        if mode=="return":
            checks.require(p["presence"]=="pocket","只有暂时解散到小位面的魔宠能用动作归返；消失的形体需重新施法。")
            position=vacant(s,key,op.get("point"),30,uid)
            initiative.spend(s,key,"action");p.update(status="alive",presence="present",location=s.get("scene_location",""));station(s)[uid]=position
            if s["combat"].get("active") and uid not in s["combat"]["order"]:join(s,uid,out)
            out.append(f"魔宠从小位面归返，出现在 {position} 尺处。")
        else:
            checks.require(mode=="release" or p["presence"]=="present","魔宠当前没有可暂时解散的形体。")
            initiative.spend(s,key,"action");p.update(status="escaped",presence="pocket" if mode=="pocket" else "released")
            p.pop("orders",None);reset_senses(c)
            p.pop("beast_help",None)
            out.append("魔宠已暂时进入小位面等待归返。" if mode=="pocket" else "你永久解散了魔宠，联结结束。")
    else:raise ValueError("不明的魔宠行动。")
    if not s["combat"].get("active"):initiative.clock(s,.1)


def join(s,uid,out):
    """A familiar returning after initiative was rolled enters with its own roll."""
    b=s["combat"];p=units(s)[uid]
    roll=checks.dice(20);total=roll+checks.mod(p,"dex");current=b["order"][b["index"]]
    checks.record(s,out,f"{p['name']}先攻：{roll} {checks.mod(p,'dex'):+} = {total}",[roll],total=total)
    scores=b.get("initiative_totals",{})
    order=b["order"];at=next((i for i,id_ in enumerate(order) if scores.get(id_,-100)<total),len(order))
    order.insert(at,uid);b["actors"].append(uid);b["index"]=order.index(current)
    b.setdefault("initiative_totals",{})[uid]=total;b["budgets"][uid]=initiative.budget_for(p)


def npc_turn(s,key):
    if not own(s,key):return None
    p=units(s)[key]
    if p["presence"]!="present":return []
    queue=p.pop("orders",[])
    return [{"op":"familiar","actor":key,"mode":"act","order":order} for order in (queue or [{"action":"dodge"}])]


def delivery(s,key,op,meta,out):
    if not op.get("via_familiar"):return key
    p=s["party"][key].get("familiar");target=op.get("target")
    checks.require(p and in_range(s,key,p) and "触及" in meta.get("distance",""),"传递需实际在一百尺内的魔宠，且法术距离必须为触及。")
    targets=op.get("targets") or ([target] if target else [])
    uid=key+"_familiar";here=point(s,uid)
    items=[(t,checks.actor(s,t)["name"],point(s,t)) for t in targets]
    if obj:=op.get("object"):
        checks.require(not targets and isinstance(obj,dict),"请传递到一个实际物件或生物。")
        if obj.get("id"):
            held=s.get("light_objects",{}).get(obj["id"]);checks.require(held,"找不到该物件。")
            where,location=rules_exploration_magic.anchor_position(s,{"object_id":held["id"]})
            checks.require(where==s.get("scene_location",""),"物件不在魔宠所在地点。")
            items.append((held["id"],held["name"],location))
        else:
            anchor=rules_divination.anchor(s,obj);items.append((anchor["id"],anchor["name"],anchor["point"]))
        if op["spell"]=="光亮术":op["point"]=items[0][-1]
    checks.require(items and all(at is not None and rules_exploration_magic.separation(at,here)<=5 for _,_,at in items),"须确认每个受术者或物件在魔宠可触及的位置。")
    for ident,name,_ in items:rules_divination.touch_path(s,uid,ident,name,op)
    if not s["combat"].get("active"):
        checks.require(p.get("reaction_after",0)<=s["minutes"],"魔宠尚未恢复传递法术所需的反应。")
        p["reaction_after"]=s["minutes"]+.1
    initiative.spend(s,uid,"reaction")
    out.append(f"{p['form']}魔宠使用反应传递{op['spell']}。")
    return uid


def sheet(s,key):
    p=s["party"][key].get("familiar")
    if not p or p["presence"]=="released":return None
    labels={"move":"移动","dodge":"回避","dash":"疾走","disengage":"撤离","help":"协助",
            "search":"搜索","interact":"操作物件","hide":"躲藏"}
    orders=[labels[o["action"]] for o in p.get("orders",[]) if o.get("action") in labels] if s["combat"].get("active") else []
    help_text=None
    aid=p.get("beast_help")
    if aid and p["presence"]=="present" and p["status"]=="alive" and aid.get("until",float("inf"))>s["minutes"]:
        ally=s["party"].get(aid["ally"],{}).get("name","受协助者")
        task="针对指定目标的首次攻击" if aid.get("target") else aid["skill"]+"检定"
        help_text=f"{ally}的{task}具有优势"
    return {**{k:p[k] for k in ("name","form","creature_type","presence","hp","max_hp","ac","senses","movement")},
            "pending_orders":orders,"active_help":help_text,
            "attacks":[a["name"] for a in p.get("attacks",[])] if chain(s["party"][key]) else [],
            "source":REF,"within_link":can_link(s,key,p),"within_100":in_range(s,key,p),"chain":chain(s["party"][key]),
            "voice":voice(s["party"][key]),"linked_senses":bool(s["party"][key].get("familiar_senses"))}


def origin(key,op):
    return key+"_familiar" if op.get("via_familiar") else key


def after_strike(s,uid,target,weapon,out):
    pet=units(s)[uid];victim=checks.actor(s,target);extra=weapon.get("additional") or ""
    if victim.get("status")=="dead" or not extra:return
    dc=re.search(r"DC\s*(\d+).*?体质豁免",extra)
    if not dc:
        out.append(f"{weapon['name']}的附带条款需按现场裁定：{extra}");return
    dc=int(dc[1]);bonus=checks.mod(victim,"con")+checks.proficiency(victim)*int("con" in victim.get("saves",[]))
    passed,_=checks.d20(s,out,victim["name"]+"抵抗魔宠毒素",bonus,dc,actor_key=target,save_ability="con",context={"against_ailment":"中毒"})
    total=s["rolls"][-1]["total"]
    damage=re.search(r"\((\d+d\d+)\)点?毒素伤害",extra)
    if damage and (not passed or "减半" in extra):
        amount=attacks.damage_roll(s,damage[1],out,"魔宠的毒素")
        damage_module.harm(s,target,amount//2 if passed else amount,out,uid,damage_type="毒素")
    if passed or victim["status"]=="dead" or "中毒" not in extra or rules_spell_hits.immunity(victim,"中毒"):return
    duration=60 if "小时" in extra else 1
    fx={"name":"中毒","until":s["minutes"]+duration,"source":pet["species"]+" · "+weapon["name"],"caster_id":uid}
    if "每个" in extra and "回合结束" in extra:fx.update(repeat_ability="con",repeat_dc=dc)
    victim["effects"].append(fx);out.append(f"{victim['name']}中毒，最长 {duration} 分钟。")
    threshold=dc-5
    if "昏迷" in extra and total<=threshold and not rules_spell_hits.immunity(victim,"昏迷"):
        victim["effects"].append({**fx,"name":"昏迷","familiar_sting":True});rules_effects.stop_concentration(s,target,out)
        out.append(f"{victim['name']}同时昏迷，受伤或被摇醒后结束昏迷。")


def awaken(s,target,out):
    c=checks.actor(s,target)
    if any(e.get("familiar_sting") for e in c.get("effects",[])):
        rules_effects.remove(s,target,lambda e:e.get("familiar_sting"));out.append(c["name"]+"被唤醒了。")


def guard(s,op,request=None):
    kind=op.get("op");uid=op.get("actor")
    if request and kind=="familiar" and op.get("mode")=="release":
        checks.require(re.search("永久|永远|彻底解除联结",request) and not re.search(r"不(?:要|想)?永久|别永久|仅暂时|只暂时",request),"永久解除魔宠联结须由玩家明确选择。")
    if request and kind=="familiar" and op.get("mode")=="chain_attack":
        checks.require(re.search("放弃|让出|代我|替我|代攻|链之魔契",request) and not re.search(r"不(?:要|想)?放弃|不让出",request),"请先明确让出主人攻击动作中的一次攻击。")
    if own(s,uid):
        checks.require(kind in {"familiar","check","move","use","turn"},"魔宠遵从命令且不能自行施法或发动攻击。")
        if kind=="use":checks.require(op.get("name") in {"回避","闪避","撤离","撤退","疾走","疾行"},"请选择魔宠可执行的常规动作。")
        if kind=="check" and not op.get("save") and s["combat"].get("active"):checks.require(rules_beasts.on_turn(s,uid),"魔宠需在自己的回合主动检定。")
    if op.get("source")==REF and kind in {"book_binding","effect","item","ruling","book_progress"}:
        raise ValueError("魔宠通过实际施法获得，之后使用它自己的联结与行动。")
    for target in [uid,op.get("target"),*(op.get("targets") if isinstance(op.get("targets"),list) else [])]:
        if not own(s,target) or kind in {"turn","end_combat"}:continue
        pet=units(s)[target]
        checks.require(pet["presence"]=="present" and point(s,target) is not None,"魔宠尚未在当前场景显形。")


def bind_rule_extensions(
    *, attacks_provider, damage_module_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, damage_module
    attacks = attacks_provider
    damage_module = damage_module_provider
