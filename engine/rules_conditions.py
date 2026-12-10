from engine import scene_coordinates as geo
from engine import characters
from engine import checks
from engine import rules_divination
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_scene_objects as scene_objects
from engine import rules_silence
from engine import rules_spell_hits
from engine import campaign_hooks as adventure_hooks
"""Player's Handbook Appendix A (local pages 290–292), plus prone movement on p.190."""
import re
from functools import lru_cache
from collections import Counter



PAGES = {**dict.fromkeys("目盲 魅惑 耳聋 恐慌 擒抱 失能".split(),290),
         **dict.fromkeys("隐形 麻痹 石化 力竭".split(),291),
         **dict.fromkeys("中毒 倒地 束缚 震慑 昏迷".split(),292)}
INCAPACITATED = {"失能","麻痹","震慑","石化","昏迷"}
NO_MOVE = {"麻痹","震慑","石化","昏迷","擒抱","束缚","加速倦怠"}
EXHAUSTION = ["属性检定劣势","速度减半","攻击与豁免劣势","生命值上限减半","速度降为 0","死亡"]
SCHEMA = """PHB附录A状态通过有出处的 ruling.kind:condition/clear 或定时 effect 施加；name 用书名，力竭可传 levels（增减量），恐慌/魅惑/擒抱传 origin（实际来源生物id），同源清除传 origin，擒抱可传 reach。中毒或疾病的特殊持续效果用 ailment:poison/disease。基于视觉/听觉的检定传 sense:sight/hearing；与特定目标社交传 target 和 social:true；确实看不见的恐慌源才列入 unseen_origins。cast 如条文明示要看见目标传 requires_sight:true，特殊敌对效果传 harmful:true。倒地的角色 stand 起立，move.difficult 表示困难地形；有依据的强制位移用 ruling.kind:displacement,target,feet。pickup.item 拾取当地的掉落物，quantity 是要拾取的实际件数，默认一件。长休只有确实进食且饮水才用 meals:{hero:{food:'口粮',water:'确已装水的容器',food_lb:1,water_gal:1,hot:false}}。
已从现场确认战线上的狭窄空间时，在move附 passage:{start,end,size}，起止为战线坐标，size为能正常通过的最大体型名；登记后沿用，两端视为通道外。不要把玩家猜测当成现场尺寸。
"""


def rest_meal(state,key,op,out):
    rules_supplies.rest_recovery(state,key,out)


@lru_cache(maxsize=512)
def printed_blindsight(source):
    from books import library
    ref=library.statblock_id(source)
    body=(library.read(ref) or {}).get("text","") if ref else ""
    match=re.search(r"\*\*感官\*\*[^\n]*?盲视\s*(\d+)\s*尺",body)
    return (int(match[1]) if match else 0, "***回声定位." in body)


def blindsight(card,conditions):
    reach=card.get("blindsight")
    echo="回声定位" in card.get("traits",[])
    if reach is None and card.get("species"):
        reach,printed_echo=printed_blindsight(card.get("source",""))
        echo=echo or printed_echo
    return 0 if echo and "耳聋" in conditions else (reach or 0)


def sees_unit(state,observer,target,distance):
    viewer=checks.actor(state,observer)
    unit=checks.actor(state,target)
    vision=all_names(viewer)
    hidden=all_names(unit)
    blind=blindsight(viewer,vision)
    by_sense=any(n and distance<=n for n in (blind,rules_images.truesight(viewer)))
    if not (blind and distance<=blind) and state.get("spell_areas"):
        pos=state["combat"].get("positions",{})
        if observer in pos and target in pos:
            for area in state["spell_areas"].values():
                obscure=area["spell"]=="焚云术" or area["spell"]=="复仇风暴" and area["round"]>=5
                if obscure and rules_exploration_magic.segment_sphere(pos[observer],pos[target],area["point"],area["radius"]) is not None:return False
    unseen=hidden&{"隐形","隐形术","高等隐形术"} and not (by_sense or "妖火" in hidden or vision&{"识破隐形","识破隐形术","真实目光"})
    return bool(not unit.get("concealed") and not unseen and ("目盲" not in vision or blind and distance<=blind)
                and not rules_exploration_magic.dark_line(state,observer,target))


def all_names(c):
    result = set(c.get("conditions",[]))
    if c.get("familiar_senses"):result.update(("目盲","耳聋"))
    result.update(e["name"] for e in c.get("effects",[]) if "suspended_left" not in e)
    result.update(e["name"] for e in c.get("condition_sources",[]))
    if c.get("status") in {"dying","stable"}:result.add("昏迷")
    if "石化" in result: result.discard("中毒")
    if any(fx.get("heroism") for fx in c.get("effects",[])):result.discard("恐慌")
    if result & INCAPACITATED:result.add("失能")
    return result


def fatigue(c):
    explicit=c.get("exhaustion")
    if explicit is not None:return explicit
    for name in c.get("conditions",[]):
        m=re.fullmatch(r"力竭(?:[（( ]?(\d)[级层]?[）) ]?)?",name)
        if m:return min(6,int(m[1] or 1))
    return 0


def change_fatigue(state,key,change,out,killer=None):
    c=checks.actor(state,key);old=fatigue(c)
    if change<0:change=max(change,min(0,c.get("nutrition",{}).get("locked",0)-old))
    old_speed=rules_effects.speed(c)
    c["exhaustion"]=new=max(0,min(6,old+change))
    c["conditions"]=[n for n in c.get("conditions",[]) if not n.startswith("力竭")]
    if new>=4 and old<4:
        c["unexhausted_max_hp"]=c["max_hp"]
        c["max_hp"]//=2;c["hp"]=min(c["hp"],c["max_hp"])
    elif old>=4 and new<4:
        c["max_hp"]=c.pop("unexhausted_max_hp",c["max_hp"]*2)
    if new==6 and c["status"]!="dead":
        c.update(hp=0,status="dead",died_at=state["minutes"])
        drop_held(state,key,out)
        rules_effects.stop_concentration(state,key,out)
        if key in state["enemies"] and killer in state["party"]:damage.award_xp(state,c,out,killer)
    budget=state["combat"].get("budgets",{}).get(key)
    if budget:budget["feet"]=max(0,budget["feet"]+rules_effects.speed(c)-old_speed)
    out.append(f"{c['name']}力竭 {old} → {new} 级。"+("角色死亡。" if new==6 else ""))


def drop_held(state,key,out):
    c=checks.actor(state,key)
    if "倒地" not in c.setdefault("conditions",[]):c["conditions"].append("倒地")
    if "hands" not in c:return
    linked=rules_weapon_bond.grips(state,c) if state.get("bond_weapons") else {}
    bonded={}
    dropped=Counter()
    for slot,name in c["hands"].items():
        if not name or c.get("shield") and characters.enchanted(name,{"盾牌","木盾"})[0]:continue
        if c["inventory"].get(name,0)>0:
            c["inventory"][name]-=1
            if not c["inventory"][name]: del c["inventory"][name]
            dropped[name]+=1
            if slot in linked:bonded.setdefault(name,[]).append(linked[slot])
        c["hands"][slot]=""
    loc=state.get("scene_location","")
    if c.get("travel_separated") and c.get("travel_location"):loc=c["travel_location"]
    elif c.get("location"):loc=c["location"]
    pos=(rules_sleep.position(state,key) if loc==state.get("scene_location","")
         else state.get("scene_positions",{}).get(loc,{}).get(key))
    rules_shillelagh.sync(c)
    for item,n in dropped.items():
        ids=bonded.get(item,[])
        portions=[(1,[i]) for i in ids]+([(n-len(ids),[])] if n>len(ids) else [])
        for count,tag in portions:
            packed=c.get("hand_packs",{}).pop(item,{}) if n==1 and not c["inventory"].get(item) else {}
            row={**packed,"item":item,"quantity":count,"location":loc,"position":pos,"owner":c["name"]}
            state.setdefault("ground_items",[]).append(row);rules_exploration_magic.dropped(state,key,item,row)
            if tag:rules_weapon_bond.dropped(state,c,row,tag)
        rules_divination.transfer(state,c["id"],loc,item)
        c.setdefault("inventory_history",[]).append({"item":item,"quantity":-n,"source":"失手掉落"+(" · "+loc if loc else "")})
        out.append(f"{c['name']}失手，{item} × {n} 落在脚边。")
    characters.recalc_ac(c)


class PickupShortfall(ValueError):
    def __init__(self,item,available):
        self.available=available
        super().__init__(f"没有足够的{item}。当前地点伸手可及的数量为 {available}。")


def pickup(state,key,op,out):
    c=checks.actor(state,key);item=op.get("item");loc=state.get("scene_location","")
    checks.require(c["status"]=="alive" and not all_names(c)&INCAPACITATED,"失能时不能拾取")
    checks.require(rules_sleep.present(state,c),"拾取者需要在物品所在的当前地点")
    combat=state["combat"];pos=rules_sleep.position(state,key)
    wanted=op.get("quantity",1)
    reachable=[]
    for row in state.get("ground_items",[]):
        if row["item"]!=item or row["location"]!=loc or not row["quantity"]:continue
        if op.get("light_object") and op["light_object"]!=row.get("light_object"):continue
        if row.get("position") is not None or item==rules_goodberry.ITEM:
            distance=rules_exploration_magic.known_distance(pos,row.get("position"))
            if distance is None or distance>5:continue
        reachable.append(row)
    available=sum(row["quantity"] for row in reachable)
    if wanted=="all":
        if not available:raise PickupShortfall(item,0)
        wanted=available
    checks.require(type(wanted) is int and wanted>0,"拾取数量须为正整数。")
    if wanted>available:raise PickupShortfall(item,available)
    remaining=wanted
    for row in reachable:
        count=min(row["quantity"],remaining)
        if combat.get("active"):
            checks.require(combat["order"][combat["index"]]==key,"只能在本人回合拾取")
            budget=initiative.turn_budget(state,key)
            for _ in range(count):
                if budget.get("drawn"):initiative.spend(state,key,"action")
                budget["drawn"]=True
        if item==rules_goodberry.ITEM:rules_goodberry.put(c,rules_goodberry.take(row,count))
        row["quantity"]-=count
        c["inventory"][item]=c["inventory"].get(item,0)+count
        if any(field in row for field in ("container","contents","liquid","locked","opened","armed","lock_dc","trap_dc")):
            rules_mage_hand.collected(c,row)
        if row.get("bond_ids"):rules_weapon_bond.picked(state,c,row)
        rules_exploration_magic.collected(state,key,row)
        rules_divination.transfer(state,loc,c["id"],item)
        remaining-=count
        if not remaining:break
    c.setdefault("inventory_history",[]).append({"item":item,"quantity":wanted,"source":"从地面拾回"+(" · "+loc if loc else "")})
    state["ground_items"]=[d for d in state["ground_items"] if d["quantity"]]
    amount=f" × {wanted}" if wanted>1 else ""
    out.append(f"{c['name']}从地面拾回{item}{amount}。")


def origins(c,name):
    if name=="恐慌" and rules_vigor.empowered(c):return []
    return [e for e in [*c.get("condition_sources",[]),*c.get("effects",[])] if e.get("name")==name and e.get("caster_id")]


def ward_against(state,target,origin):
    wards={fx["ward_type"] for fx in checks.actor(state,target).get("effects",[])
           if fx.get("name")=="防护善恶" and fx.get("ward_type")}
    if not wards or not origin:return False
    attacker=checks.actor(state,origin)
    creature=rules_spell_hits.current_creature_type(attacker)
    canonical={"亡灵":"不死生物","异形":"异怪","天界":"天界生物","元素":"元素生物","精类":"精类生物","妖精":"精类生物"}
    return canonical.get(creature,creature) in wards


def apply_condition(state,t,name,op,out):
    c=checks.actor(state,t)
    ailment=op.get("ailment")
    category={"poison":"中毒","disease":"疾病"}.get(ailment)
    if rules_spell_hits.immunity(c,name) or category and rules_spell_hits.immunity(c,category):
        reason="因百病不侵（玩家手册第79页）" if rules_spell_hits.purity_of_body(c,category or name) else ""
        out.append(f"{c['name']}{reason}免疫{name}。");return
    if name=="力竭":
        change_fatigue(state,t,checks.integer(op.get("levels",1),1,6,"力竭等级"),out,op.get("actor","hero"));return
    if "石化" in all_names(c) and (name in {"中毒","疾病"} or op.get("ailment") in {"poison","disease"}):
        out.append(f"{c['name']}处于石化，对新施加的毒素和疾病免疫。");return
    prior=all_names(c)
    origin=op.get("origin") or (op.get("actor","hero") if name in {"擒抱","恐慌","魅惑","附身"} else None)
    if name in {"魅惑","恐慌","附身"} and ward_against(state,t,origin):
        out.append(f"{c['name']}受到防护善恶保护，免受这次{name}。");return
    if "minutes" in op:
        fx={"name":name,"source":op.get("source",""),"until":state["minutes"]+checks.integer(op["minutes"],1,525600,"持续分钟")}
        if origin:checks.actor(state,origin);fx["caster_id"]=origin
        if name=="擒抱":fx["reach"]=checks.integer(op.get("reach",5),0,1000,"擒抱触及")
        if op.get("ailment") in {"poison","disease"}:fx["ailment"]=op["ailment"]
        c.setdefault("effects",[]).append(fx)
    elif origin:
        checks.actor(state,origin)
        entry={"name":name,"caster_id":origin,"source":op.get("source",""),"reach":checks.integer(op.get("reach",5),0,1000,"接触范围")}
        if category:entry["ailment"]=ailment
        if entry not in c.setdefault("condition_sources",[]):c["condition_sources"].append(entry)
    elif category and (op.get("source") or name not in {"中毒","疾病"}):
        entry={"name":name,"source":op.get("source",""),"ailment":ailment}
        if entry not in c.setdefault("condition_sources",[]):c["condition_sources"].append(entry)
    elif name not in c["conditions"]:c["conditions"].append(name)
    if name=="昏迷" and "昏迷" not in prior:drop_held(state,t,out)
    if name in INCAPACITATED:rules_effects.stop_concentration(state,t,out)
    sync_ailments(c,state["minutes"])
    release_grapples(state)


def clear(state,t,name,op,out):
    if name=="力竭":
        change_fatigue(state,t,-checks.integer(op.get("levels",1),1,6,"力竭等级"),out);return
    c=checks.actor(state,t);origin=op.get("origin")
    if not origin:c["conditions"]=[n for n in c.get("conditions",[]) if n!=name]
    match=lambda fx:fx["name"]==name and (not origin or fx.get("caster_id")==origin)
    c["condition_sources"]=[fx for fx in c.get("condition_sources",[]) if not match(fx)]
    if any(match(fx) for fx in c.get("effects",[])):rules_effects.remove(state,t,match)
    sync_ailments(c,state["minutes"])


def remove_ailments(state,target,selections):
    """Remove the specific diseases or poisons paid for by Lay on Hands."""
    c=checks.actor(state,target)
    selected=set()
    for choice in selections:
        choice={"name":choice} if isinstance(choice,str) else choice
        checks.require(isinstance(choice,dict) and isinstance(choice.get("name"),str),"请指明要治愈的毒素或疾病。")
        found=[]
        for field in ("conditions","condition_sources","effects"):
            for i,value in enumerate(c.get(field,[])):
                row={"name":value} if isinstance(value,str) else value
                if row["name"]!=choice["name"]:continue
                if row["name"] not in {"中毒","疾病"} and row.get("ailment") not in {"poison","disease"}:continue
                if any(choice.get(k) and choice[k]!=row.get(mapped) for k,mapped in (("source","source"),("origin","caster_id"))):continue
                found.append((field,i))
        checks.require(len(found)==1,"该病症未登记或有多个来源，请用当前病症名称和来源指定其中一种。")
        checks.require(found[0] not in selected,"一次圣疗不能为同一病症重复付费。")
        selected.add(found[0])
    for field in ("conditions","condition_sources","effects"):
        if field in c:c[field]=[v for i,v in enumerate(c[field]) if (field,i) not in selected]
    sync_ailments(c,state["minutes"])


def sync_ailments(c,now):
    petrified="石化" in all_names(c)
    for fx in c.get("effects",[]):
        if fx["name"] not in {"疾病","中毒"} and fx.get("ailment") not in {"poison","disease"}:continue
        if petrified:fx.setdefault("suspended_left",max(0,fx["until"]-now))
        elif "suspended_left" in fx:fx["until"]=now+fx.pop("suspended_left")


def release_grapples(state):
    units=rules_effects.all_units(state)
    positions=state["combat"].get("positions",{}) if state["combat"].get("active") else {}
    for target,c in units.items():
        for e in origins(c,"擒抱"):
            key=e["caster_id"];owner=units.get(key)
            outside=key in positions and target in positions and attacks.distance(state,key,target)>e.get("reach",5)
            if outside or not owner or owner.get("status")!="alive" or all_names(owner)&INCAPACITATED:
                clear(state,target,"擒抱",{"origin":key},[])


def fears(state,key,hidden):
    c=checks.actor(state,key)
    for fx in origins(c,"恐慌"):
        source=fx["caster_id"]
        if source in hidden or (all_names(c)&{"目盲","石化","昏迷"}):continue
        owner=rules_effects.all_units(state).get(source)
        if owner and not ({"隐形","隐形术","高等隐形术"}&all_names(owner) and "妖火" not in all_names(owner)) and owner.get("status")!="escaped":yield source


def check_context(state,key,target,req):
    if req.get("via_familiar"):key=rules_familiar.sensory_actor(state,key,req)
    c=checks.actor(state,key);ns=all_names(c)
    sense=req.get("sense")
    if sense in {"sight","视觉"} and "目盲" in ns:return "检定必须视物，角色目盲"
    if sense in {"sight","视觉"} and rules_exploration_magic.dark_line(state,key,target,point=None if target else req.get("point")):return "魔法黑暗阻隔了所需视线"
    if sense in {"sight","视觉"} and rules_exploration_magic.dancing._cave_light(state,key,target,req.get("point"))=="黑暗":
        return "所观察的位置没有光照，超出角色能在黑暗中视物的范围"
    if sense in {"hearing","听觉"} and "耳聋" in ns:return "检定必须听音，角色耳聋"
    if sense in {"hearing","听觉"} and not rules_silence.sound_reaches(state,target,key,point=req.get("point")):
        return "听觉检定所需的声音受沉默术阻断"
    if sense and ns&{"石化","昏迷"}:return "角色无法感知周围"
    return ""


def check_hostility(state,key,targets):
    prohibited={e["caster_id"] for e in origins(checks.actor(state,key),"魅惑")}
    checks.require(not prohibited.intersection(targets),"被魅惑者不能攻击魅惑者或将其作为伤害效果的目标")


def critical_near(state,a,b):
    return attacks.distance(state,a,b)<=5 and bool(all_names(checks.actor(state,b))&{"昏迷","麻痹"})


def stand(state,key,out):
    c=checks.actor(state,key)
    checks.require("倒地" in all_names(c),"当前没有倒地")
    speed=rules_effects.speed(c);checks.require(speed>0,"速度为零时不能起立")
    if state["combat"].get("active"):
        b=initiative.turn_budget(state,key)
        checks.require(rules_beasts.on_turn(state,key),"只可在本人回合起立")
        cost=5 if "运动员" in c.get("feats",[]) else speed//2
        checks.require(b["feet"]>=cost,"剩余移动不足以起立");b["feet"]-=cost
    clear(state,key,"倒地",{},out)
    out.append(f"{c['name']}起立。")


def passage_cost(state,key,start,end):
    cost=0
    for passage in state["combat"].get("passages",[]):
        length=min(max(start,end),passage["end"])-max(min(start,end),passage["start"])
        if length<=0:continue
        difference=rules_feat_support.size(checks.actor(state,key))-rules_feat_support.SIZE.index(passage["size"])
        checks.require(difference<=1,"通道比该生物可挤过的空间还小")
        if difference==1:cost+=length
    return cost


def squeezing(state,key):
    combat=state["combat"]
    position=combat.get("positions",{}).get(key)
    return combat.get("active") and position is not None and any(
        p["start"]<geo.to_xyz(position)[0]<p["end"] and rules_feat_support.size(checks.actor(state,key))==rules_feat_support.SIZE.index(p["size"])+1
        for p in combat.get("passages",[]))


def walk_spatial(state,key,start,end,out,step_cost,extra_terrain,*,forced=False,up_to=False):
    """Split the path at terrain boundaries before spending movement or reactions."""
    from engine import rules_feats
    length=geo.distance(start,end)
    if not length:return end,0
    walls=[card["blade_barrier"] for card in rules_effects.all_units(state).values()
           if card.get("concentration")=="剑刃护壁" and card.get("blade_barrier",{}).get("place")==rules_web.place_of(state,key)]
    webs=rules_web.areas(state,key)
    cuts={0,1}
    for wall in walls:cuts.update(blade_wall.blade_wall_parameters(wall,start,end))
    cuts.update(scene_objects.difficult_parameters(state,start,end))
    origin=geo.to_xyz(start)
    vector=geo.delta(start,end)
    for web in webs:
        for axis,base in enumerate((web["point"],web.get("y",0),web.get("z",0))):
            if vector[axis]:
                sign=web["direction"] if axis==0 else 1
                cuts.update(t for n in range(5) if 0<(t:=(base+5*n*sign-origin[axis])/vector[axis])<1)
    available=initiative.turn_budget(state,key)["feet"]
    spent=0
    old={w["id"] for w in webs if rules_web.cell(w,start) is not None}
    previous=start
    last=0
    for stop in sorted(cuts)[1:]:
        point=geo.lerp(start,end,stop)
        middle=geo.lerp(start,end,(last+stop)/2)
        inside={w["id"] for w in webs if rules_web.cell(w,middle) is not None}
        terrain=bool(inside or any(blade_wall.in_blade_wall(w,middle) for w in walls) or scene_objects.difficult_terrain_at(state,middle))
        factor=0 if forced else step_cost+int(terrain and not extra_terrain)
        x1,x2=geo.to_xyz(previous)[0],geo.to_xyz(point)[0]
        segment=length*(stop-last)
        extra=passage_cost(state,key,x1,x2)
        if not forced and x2!=x1:
            rough=adventure_hooks.for_campaign(state).difficult_segments(state,key,x1,x2,None)
            extra+=sum(max(0,b-a) for a,b in rough) if not (terrain or extra_terrain) else 0
            factor+=extra/abs(x2-x1)
        limited=not forced and factor*segment+spent>available+1e-8
        if limited:
            checks.require(up_to,"剩余移动距离不足")
            point=geo.lerp(previous,point,max(0,available-spent)/(factor*segment))
        for w in webs:
            if w["id"] in old-inside:rules_web.cleanse(state,w,key)
            if w["id"] in inside-old and not forced:rules_web.save(state,w,key,out)
        if not forced and rules_effects.speed(checks.actor(state,key))<=0:return previous,spent
        reached=point if forced else rules_feats.interrupt_move(state,key,previous,point,out)
        spent+=geo.distance(previous,reached)*factor
        state["combat"]["positions"][key]=reached
        blade_wall.blade_wall_trigger(state,key,out,travel=(previous,reached))
        if reached!=point or limited or checks.actor(state,key)["status"]!="alive":return reached,spent
        old,previous,last=inside,point,stop
    for w in webs:
        at_end=rules_web.cell(w,end) is not None
        if not at_end and w["id"] in old:rules_web.cleanse(state,w,key)
        if at_end and w["id"] not in old and not forced:rules_web.save(state,w,key,out)
    return end,spent


def move(state,key,op,out,forced=False,*,reaction=False,up_to=False):
    combat=state["combat"];c=checks.actor(state,key)
    if not combat.get("active"):
        raise ValueError("当前不在战棋战斗中，无需提交 move 操作；非战斗下的走动、退回或调整站位请返回空 ops，由叙事直接演出。")
    checks.require(key in combat["positions"],"位移需要有效战场位置")
    budget=initiative.turn_budget(state,key);current=combat["positions"][key]
    max_feet=budget["feet"] if (budget and not forced) else None
    end=geo.destination(current,op,combat["positions"],max_feet=max_feet)
    x,y,z=geo.to_xyz(end)
    x=adventure_hooks.for_campaign(state).movement_endpoint(state,key,x,forced or up_to)
    spatial=isinstance(current,(list,tuple)) or isinstance(end,(list,tuple))
    end=geo.pack_point(x,y,z,prefer_3d=spatial)
    feet=geo.distance(current,end) if spatial else end-current
    if "passage" in op:
        p=op["passage"]
        checks.require(isinstance(p,dict) and p.get("size") in rules_feat_support.SIZE,"请指定通道可容纳的体型")
        start=checks.integer(p.get("start"),-10000,10000,"通道起点")
        end=checks.integer(p.get("end"),start+1,10000,"通道终点")
        passage={"start":start,"end":end,"size":p["size"]}
        known=combat.setdefault("passages",[])
        if passage not in known:
            checks.require(all(start>=other["end"] or end<=other["start"] for other in known),"通道范围和已有记录重叠")
            known.append(passage)
    drag=op.get("drag") if not forced else None
    if drag:
        checks.require(drag in combat["positions"] and any(e["caster_id"]==key for e in origins(checks.actor(state,drag),"擒抱")),"拖行需要正擒抱的目标")
    if not forced:
        for fx in origins(c,"驱散"):
            source=combat["positions"].get(fx["caster_id"])
            if source is not None and rules_exploration_magic.segment_sphere(current,end,source,30) is not None:
                checks.require(geo.dot(geo.delta(source,current),geo.delta(current,end))>=0,"受驱散时不能主动靠近引导神力者")
        if rules_familiar.own(state,key):c["moving_by"]=op.get("mode","walk")
        checks.require(not rules_feat_support.active_mount(state,c),"骑乘时须移动坐骑或先下马")
        checks.require(c["status"]=="alive" and (reaction or rules_beasts.on_turn(state,key)) and rules_effects.speed(c)>0,"当前不能自主移动")
        checks.require(all(geo.dot(geo.delta(current,combat["positions"][s]),geo.delta(current,end))<=0 for s in
                      (fx["caster_id"] for fx in origins(c,"恐慌")) if s in combat["positions"]),"不能主动靠近恐慌的源头")
        checks.require(not budget.get("sentinel_stop"),"哨兵命中使本回合速度为零")
        extra_terrain=bool(op.get("difficult")) and not ("灵活移动" in c.get("feats",[]) and budget.get("dashed"))
        step_cost=1+int("倒地" in all_names(c))+int(extra_terrain)
        movement=c.get("movement") or {}
        native=movement if isinstance(movement,dict) else {}
        flying=c.get("flight_speed") or native.get("flight_speed") or c.get("dragon_wings") or "飞行术" in all_names(c)
        climbing=op.get("mode") in ("climb","攀爬") or (z>geo.to_xyz(current)[2] and not flying)
        if drag and rules_feat_support.size(c)-rules_feat_support.size(checks.actor(state,drag))<2:step_cost*=2
        if climbing and not (c.get("climb_speed") or native.get("climb_speed")) and not rules_forms.active(c):
            free_climb=rules_mobility.second_story(c) or "运动员" in c.get("feats",[]) or "蛛行术" in all_names(c)
            step_cost+=int(not free_climb)
        if op.get("mode") in ("swim","游泳") and key in state["party"] and not rules_forms.active(c):
            step_cost+=int("水生适应" not in all_names(c))
        def cost(end,start=current):
            extra=0
            if not extra_terrain and not ("灵活移动" in c.get("feats",[]) and budget.get("dashed")):

                other=adventure_hooks.for_campaign(state).difficult_segments(state,key,start,end,op.get("mode"))
                other.extend(blade_wall.blade_wall_terrain(state,key,start,end))
                other.extend(scene_objects.difficult_segments(state,start,end))
                extra=rules_web.difficult(state,key,start,end,other)
            return abs(end-start)*step_cost+extra+passage_cost(state,key,start,end)
        if spatial:
            end,spent=walk_spatial(state,key,current,end,out,step_cost,extra_terrain,up_to=up_to)
            feet=geo.distance(current,end)
        else:
            if up_to:
                direction=1 if feet>0 else -1
                for step in range(1,int(abs(feet))+1):
                    try:affordable=cost(current+direction*step)<=budget["feet"]
                    except ValueError:affordable=False
                    if not affordable:
                        feet=direction*(step-1)
                        break
            checks.require(cost(current+feet)<=budget["feet"],"剩余移动距离不足")
            endpoint,spent=blade_wall.walk_past_blades(state,key,current,current+feet,out,cost)
            feet=endpoint-current
            end=endpoint
        budget=initiative.turn_budget(state,key)
        own_turn=combat["order"][combat["index"]]==key
        if own_turn and budget.get("supreme_sneak"):
            checks.require(budget["distance_moved"]+abs(feet)<=rules_effects.speed(c)//2,"本回合已使用极效潜行，总移动距离不能超过速度的一半。")
        if own_turn and "distance_moved" in budget:budget["distance_moved"]+=abs(feet)
        budget["feet"]=max(0,budget["feet"]-spent)
        previous=budget.get("last_move",0)
        budget["last_move"]=previous+feet if previous*feet>0 else feet
        if feet and op.get("mode","walk")=="walk" and "倒地" not in all_names(c):
            prior=budget.get("jump_approach",0)
            budget["jump_approach"]=prior+feet if prior*feet>0 else feet
        else:
            budget.pop("jump_approach",None)
    elif budget:
        budget.pop("last_move",None)
        budget.pop("jump_approach",None)
    if c.get("stomach") and not forced:
        owner=checks.actor(state,c["stomach"]["owner"])
        checks.require(owner["status"]=="dead","须先脱离吞咽才能移动")
    if forced:
        if spatial:walk_spatial(state,key,current,end,out,0,False,forced=True)
        else:
            passage_cost(state,key,current,end)
            rules_web.walk(state,key,current,end,out,True)
    state["combat"]["positions"][key]=end
    scene_objects.clear_stale_cover(state,key)
    scene_objects.enter_hazards(state,key,current,end,out)
    if state.get("spell_areas"):
        from engine import spell_areas
        spell_areas.enter(state,key,current,end,out)
    stopped=combat.get("stopped_time")
    if stopped and stopped["actor"]==key and geo.distance(end,stopped["origin"])>1000:
        combat.pop("stopped_time")
        out.append("施法者离开千尺范围，时间恢复流动。")
    if forced:blade_wall.blade_wall_trigger(state,key,out,travel=(current,end))
    rider=rules_feat_support.rider_of(state,key)
    if rider:
        rider_key=next(k for k,v in state["party"].items() if v is rider)
        if forced:
            ok,_=checks.d20(state,out,"受迫移动坐骑上的骑手",checks.save_bonus(state,rider_key,"dex"),10,actor_key=rider_key,save_ability="dex")
            if not ok:
                rider.pop("mounted_on",None);checks.actor(state,key).pop("mount_rider",None)
                apply_condition(state,rider_key,"倒地",{},out)
        if spatial:walk_spatial(state,rider_key,current,end,out,0,False,forced=True)
        else:rules_web.walk(state,rider_key,current,end,out,True)
        state["combat"]["positions"][rider_key]=end
        blade_wall.blade_wall_trigger(state,rider_key,out,travel=(current,end))
    if drag:
        dest=geo.shift(state["combat"]["positions"][drag],*geo.delta(current,end))
        move(state,drag,{"to":dest},out,forced=True)
    release_grapples(state)
    out.append(f"{c['name']}{'被移动' if forced else '移动'}{geo.format_feet(abs(feet))}尺。")


def bind_rule_extensions(
    *, attacks_provider, blade_wall_provider, damage_provider, initiative_provider,
    rules_beasts_provider, rules_effects_provider, rules_familiar_provider,
    rules_feat_support_provider, rules_goodberry_provider, rules_images_provider,
    rules_mage_hand_provider, rules_mobility_provider, rules_shillelagh_provider,
    rules_sleep_provider, rules_supplies_provider, rules_vigor_provider,
    rules_weapon_bond_provider, rules_web_provider,
):
    """Install domain providers during engine initialization."""
    global attacks, blade_wall, damage, initiative, rules_beasts, rules_effects, rules_familiar
    global rules_feat_support, rules_goodberry, rules_images, rules_mage_hand, rules_mobility
    global rules_shillelagh, rules_sleep, rules_supplies, rules_vigor, rules_weapon_bond
    global rules_web
    attacks = attacks_provider
    blade_wall = blade_wall_provider
    damage = damage_provider
    initiative = initiative_provider
    rules_beasts = rules_beasts_provider
    rules_effects = rules_effects_provider
    rules_familiar = rules_familiar_provider
    rules_feat_support = rules_feat_support_provider
    rules_goodberry = rules_goodberry_provider
    rules_images = rules_images_provider
    rules_mage_hand = rules_mage_hand_provider
    rules_mobility = rules_mobility_provider
    rules_shillelagh = rules_shillelagh_provider
    rules_sleep = rules_sleep_provider
    rules_supplies = rules_supplies_provider
    rules_vigor = rules_vigor_provider
    rules_weapon_bond = rules_weapon_bond_provider
    rules_web = rules_web_provider
