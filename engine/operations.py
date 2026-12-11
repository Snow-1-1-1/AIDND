from engine import campaign_hooks as adventure_hooks
from books.catalog import ABILITIES
from books.library import AMMO_ALIASES
from engine import ability_generation
from engine import rules_beasts as beasts
from engine import rules_build as build
from engine import rules_conditions as conditions
from engine import rules_divination as divination
from engine import rules_dmg_options as dmg_options
from engine import rules_dragonborn as dragonborn
from engine import rules_effects as effects
from engine import rules_exploration_magic as exploration_magic
from engine import rules_familiar as familiars
from engine import rules_feats as feat_rules
from engine import rules_feat_support as feat_support
from engine import rules_forms as forms
from engine import rules_goodberry as goodberry
from engine import rules_inspiration as inspiration
from books.adventure_registry import is_lost
from engine import rules_mage_armor as mage_armor
from engine import rules_minor_magic as minor_magic
from engine import rules_rage as rage
from engine import rules_scene_objects as scene_objects
from engine import rules_tactics as tactics
import re
from engine import rules_shillelagh as shillelagh
from engine import rules_stabilizing as stabilization
from engine import rules_tactical_cantrips as tactical_cantrips
from engine import rules_thoughts as thoughts
from engine import rules_weapon_bond as weapon_bond
from engine import rules_web as web
from engine import rules_wild_shape as wild_shape
from engine import rules_xp
from engine import attacks
from engine import casting
from engine import characters
from engine import checks
from engine import damage
from engine import initiative
from engine import recovery


def process(state,op,out,sources,*,ki_movement=False):
    if op.get("op") in {"bridge_notice","kennel","barthen_delivery"}:
        checks.require(is_lost(state),"此动作只属于失落矿坑")
    if op.get("op")=="release_shillelagh":return shillelagh.drop(state,op,out)
    if op.get("op")=="weapon_bond":return weapon_bond.action(state,op,out)
    if op.get("op")=="bridge_notice":

        return adventure_hooks.for_campaign(state).signal(state,op,out)
    if op.get("op")=="thought":return thoughts.follow(state,op,out)
    if op.get("op")=="kennel":

        return adventure_hooks.for_campaign(state).handle_encounter_action(state,op,out)
    if op.get("op") in {"character_detail","inspiration"}:return inspiration.operate(state,op,out)
    from engine import item_actions as book_actions
    if op["op"] in book_actions.OPS: return book_actions.apply(state,op,out,sources)
    kind=op["op"]; key=op.get("actor","hero")
    if kind in {"light_object","dismiss_light","read_magic"}:return exploration_magic.operate(state,op,out)
    if kind=="scene_lighting":
        checks.require(type(op.get("direct_sunlight")) is bool,"须明确当前地点是否阳光直射")
        state.setdefault("scene_lighting",{})[state.get("scene_location","")]={"direct_sunlight":op["direct_sunlight"]}
        return
    if kind=="scene_object":return scene_objects.apply(state,op,out)
    if kind=="tactic":return tactics.apply(state,op,out)
    if kind=="monster_action":return attacks.monster_action(state,op,out)
    if kind=="fall":return damage.fall(state,op.get("target",key),op.get("feet"),out)
    if kind=="feature" and op.get("name") in ("驱散不死生物","摧毁不死生物"):return damage.turn_undead(state,key,out)
    if kind=="roll_abilities": build.roll_abilities(state,key,out)
    elif kind=="assign_abilities":ability_generation.assign(state,key,op.get("abilities"),out)
    elif kind=="oathbreak":dmg_options.oathbreak(state,op,out)
    elif kind=="spawn":
        from books.library import monster, resolve_monster, monster_suggestions
        sid=checks.string(op.get("id"),"敌人编号")
        checks.require(sid not in {"hero","companion","hero_beast","companion_beast","hero_familiar","companion_familiar"},"编号已存在，沿用原有敌人")
        raw_aliases=[a.strip() for a in (op.get("aliases") or ()) if isinstance(a,str) and a.strip()]
        existing=state["enemies"].get(sid)
        if existing is not None:
            same_place=(not state.get("scene_location") or not existing.get("location") or existing.get("location")==state.get("scene_location"))
            if existing.get("status")=="alive" and same_place:
                if raw_aliases:
                    merged=list(dict.fromkeys([*(existing.get("aliases") or ()),*raw_aliases]))
                    existing["aliases"]=merged
                if "hostile" in op:
                    existing["hostile"]=bool(op["hostile"])
                return
            checks.require(False,"编号已存在，沿用原有敌人")
        raw_monster=checks.string(op.get("monster"),"怪物名称")
        m=resolve_monster(raw_monster)
        if m is None:
            near=monster_suggestions(raw_monster,5)
            hint=("；相近条目："+"、".join(near)) if near else ""
            if "平民" not in near:
                hint+="；人类NPC可用模板：平民、警卫、匪徒、斥候、暴徒、贵族、老兵、骑士、魔法师、祭司"
            checks.require(False,"无法匹配怪物手册数据块"+hint)
        if op.get("name") and op["name"]!=m["name"]:
            variant=monster(op["name"])
            if variant and variant.get("base")==m["name"]: m=variant
        c={**m,"max_hp":m["hp"],"id":sid,"name":op.get("name") or m["name"],"species":m["name"],"status":"alive",
           "abilities":{a:m.get(a,10) for a in ABILITIES},"conditions":[],"effects":[],"awarded":False}
        if raw_aliases:c["aliases"]=list(dict.fromkeys(raw_aliases))
        if "hostile" in op:c["hostile"]=bool(op["hostile"])
        if c.get("monster_spells"):c.update(feats=[],inventory={},hands={"main":"","off":""},class_levels={},choices={})
        stabilization.death_policy(c,op,sources)
        c["statblock_actions_v2"]=True
        c["printed_actions_version"]=1
        if c.get("legendary_max"):c["legendary_remaining"]=c["legendary_max"]
        state["enemies"][sid]=c
        if state.get("scene_location"):c["location"]=state["scene_location"]
        if op.get("hidden"):c["concealed"]=True
        out.append(f"{c['name']}加入场景。")
    elif kind=="familiar":familiars.apply(state,op,out)
    elif kind=="start_combat":
        initiative.start_combat(state,op,out)
        if is_lost(state) and state.get("adventure_sites"):

            adventure_hooks.for_campaign(state).prepare_terrain(state)

            adventure_hooks.for_campaign(state).mark_combatants(state)
            scene_objects.hydrate_combat(state)
        wild_shape.observe_combat(state,state["combat"]["actors"])
    elif kind=="turn": initiative.next_turn(state,out,op.get("legendary"))
    elif kind=="recover_ammo":
        checks.require(not state["combat"].get("active"),"战斗结束后才能搜寻战场。")
        card=checks.actor(state,key)
        checks.require(key in state["party"] and feat_support.awake(card) and not card.get("travel_separated"),"搜寻者须在现场且能行动。")
        site=state.get("battlefield_ammo",{}).get(state.get("scene_location",""),{})
        remaining=site.get(card["id"],{})
        requested=op.get("items")
        if requested is None and op.get("item"):requested=[op["item"]]
        stock={item:n for item,n in remaining.items() if requested is None or item in requested}
        checks.require(stock,"这里没有该角色尚待搜寻的相应弹药记录。")
        for item in stock:del remaining[item]
        if not remaining:site.pop(card["id"])
        initiative.clock(state,1)
        for item,count in stock.items():
            if count:
                card["inventory"][item]=card["inventory"].get(item,0)+count
                card.setdefault("inventory_history",[]).append({"item":item,"quantity":count,"source":"战后搜寻"})
        found="、".join(f"{item} × {n}" for item,n in stock.items() if n)
        out.append(f"{card['name']}花一分钟搜寻战场，"+("回收了"+found if found else "未找到可回收的弹药")+"。")
    elif kind=="end_combat":initiative.end_combat(state,out)
    elif kind=="move":
        forms.movement(state,key,op.get("mode") or ("walk" if familiars.own(state,key) else None))
        conditions.move(state,key,op,out)
    elif kind=="opportunity":feat_rules.register(state,key,op,out)
    elif kind=="mount":feat_support.mount(state,key,op,out,sources)
    elif kind=="stand":conditions.stand(state,key,out)
    elif kind=="pickup":conditions.pickup(state,key,op,out)
    elif kind=="attack": attacks.attack(state,op,out)
    elif kind=="escape":
        c=checks.actor(state,key); checks.require(c["status"]=="alive" and key in state["enemies"],"目标须为尚在场的敌人")
        c["status"]="escaped";out.append(f"{c['name']}退出战斗，无击杀经验。")
    elif kind=="switch_animal_shapes":
        checks.require(checks.actor(state,key).get("concentration")=="动物形态","当前未维持动物形态")
        initiative.spend(state,key,"action")
        forms.animal_shapes(state,op,out,key,switch=True)
        if not state["combat"].get("active"):initiative.clock(state,0.1,out)
    elif kind=="switch_alter_self":
        c=checks.actor(state,key)
        checks.require(c.get("concentration")=="变身术","当前未维持变身术。")
        initiative.spend(state,key,"action")
        casting.alter_self_option(c,key,op,out)
        if not state["combat"].get("active"):initiative.clock(state,0.1,out)
    elif kind=="adjust_appearance":
        c=checks.actor(state,key)
        fx=next((e for e in c.get("effects",[]) if e.get("source")=="变身术" and e["name"]=="改变外貌" and e.get("caster_id")==key),None)
        checks.require(c.get("concentration")=="变身术" and fx is not None,"当前未维持变身术的改变外貌效果。")
        initiative.spend(state,key,"action")
        casting.update_appearance(c,fx,op,out)
        if not state["combat"].get("active"):initiative.clock(state,0.1,out)
    elif kind=="end_concentration":effects.stop_concentration(state,key,out)
    elif kind=="cancel_shield":
        checks.actor(state,key)["shield_policy"]=False
        out.append("已取消护盾术反应安排。")
    elif kind=="cast":
        checks.require(op.get("spell") not in {"回生术","死者复活","复生术","完全复生术"},"复活法术使用 revive 操作")
        casting.cast(state,op,out)
    elif kind=="rest": recovery.rest(state,op,out)
    elif kind=="advance":
        minutes=checks.integer(op.get("minutes"),0,525600,"经过分钟"); initiative.clock(state,minutes,out)
        out.append(f"经过{minutes}分钟。")
    elif kind=="level": recovery.level_up(state,op,out)
    elif kind=="award_xp": rules_xp.apply_op(state,op,out,sources)
    elif kind=="death_save":
        checks.require(not state["combat"].get("active"),"战斗中在回合开始时由引擎自动执行死亡豁免")
        unit=checks.actor(state,key)
        checks.require(unit["status"]=="dying","只有濒死角色进行死亡豁免")
        initiative.clock(state,max(0,unit.get("death_due",round(state["minutes"]+.1,2))-state["minutes"]),out)
        initiative.death_roll(state,key,out)
    elif kind=="stabilize":
        return stabilization.first_aid(state,key,op,out)
    elif kind=="revive":
        target=op.get("target");dst=checks.actor(state,target)
        s=op.get("spell")
        checks.require(dst["status"]=="dead" and s in {"回生术","死者复活","复生术","完全复生术"},"需要合适的复活法术及死者")
        checks.require(not dst.get("disintegrated") or s=="完全复生术","解离后的生物仅能由完全复生术或祈愿术复活。")
        new_body=dst.get("disintegrated",False)
        if new_body:
            checks.require(op.get("spoken_name")==dst["name"],"重造身体须呼唤死者的姓名。")
            point=exploration_magic.location_point(op.get("point"))
            space=exploration_magic.location_point(op.get("space"))
            checks.require(exploration_magic.separation(point,space)<=10,"新身体须出现在指定点周围10尺内。")
            for other,unit in effects.all_units(state).items():
                if other==target or not dragonborn.present(state,other,unit):continue
                pos=divination.where(state,other)
                checks.require(pos is not None and exploration_magic.separation(pos,space)>0,"需要确认新身体出现的位置未被占据。")
        limit={"回生术":1,"死者复活":14400,"复生术":52560000,"完全复生术":105120000}[s]
        checks.require(state["minutes"]-dst.get("died_at",0)<=limit,"死去时间超过法术范围")
        cost={"回生术":300,"死者复活":500,"复生术":1000,"完全复生术":25000}[s]
        inv=checks.actor(state,key)["inventory"]; item=op.get("item")
        casting.material(checks.actor(state,key),item,cost)
        checks.require("钻石" in item,"需要钻石")
        qty=inv[item]; casting.cast(state,{**op,"target":key} if new_body else op,out)
        if inv[item]==qty: inv[item]-=1
        if conditions.fatigue(dst):conditions.change_fatigue(state,target,-1,out)
        initiative.end_attunement_on_death(dst)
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
        checks.require(dst and dst["status"]=="alive","领取遗物者须为在场的生者")
        dead=next((v for v in [*state["fallen"],*state["party"].values()] if v["id"]==op.get("from_id") and v["status"]=="dead"),None)
        checks.require(dead,"找不到持有这些遗物的逝者档案")
        name=checks.string(op.get("item"),"遗物名称")
        qty=checks.integer(op.get("quantity",1),1,dead["inventory"].get(name,0),"遗物可取数量")
        reason=checks.string(op.get("reason"),"到达遗物所在地的依据",250)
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

        scene,receipts=adventure_hooks.for_campaign(state).delivery_payment(state,state.get("scene_location",""))
        out.extend([scene,*receipts])
    elif kind=="trade":
        from engine.trade import trade
        out.extend(trade(state,op,sources))
        minor_magic.trade(state,op)
    elif kind=="item":
        c=checks.actor(state,key); name=checks.string(op.get("item"),"物品"); change=checks.integer(op.get("quantity"),-1000000,1000000,"数量")
        name=AMMO_ALIASES.get(name,name)
        reason=checks.string(op.get("reason"),"取得或消耗的依据",250)
        qty=c["inventory"].get(name,0)+change
        checks.require(qty>=0 and change,"物品不足或数量无变化")
        checks.require(not re.search(r"购买|购入|售出|卖给",reason),"买卖必须使用 trade，按手册价格结算")
        c["inventory"][name]=qty
        c.setdefault("inventory_history",[]).append({"item":name,"quantity":change,"source":reason})
        from engine import custody
        custody.consume_matching_pending(state,key,name,change)
        if change<0 and qty==1 and all(c.get("hands",{}).get(slot)==name for slot in ("main","off")):
            build.equip_hands(c,{"off":""})
        if not qty:
            minor_magic.consumed(state,key,name,reason)
            c.get("worn_magic",{}).pop(name,None)
            for slot,v in c.get("hands",{}).items():
                if v==name:c["hands"][slot]=""
            if name==c["armor"]: c["armor"]=""
            if characters.enchanted(name,{"木盾","盾牌"})[0]: c["shield"]=bool(characters.enchanted(c.get("hands",{}).get("off"),{"盾牌","木盾"})[0])
            characters.recalc_ac(c)
        out.append(f"{c['name']}：{name} {change:+}（{reason}），现有{qty}。")
    elif kind=="resource":
        checks.require(op.get("name")!="荒野形态","荒野形态由 wild_shape 激活并结算次数")
        c=checks.actor(state,key); name=op.get("name"); r=c["resources"].get(name)
        checks.require(r,"该角色没有这项可消耗的职业资源")
        checks.require(name!="不屈","不屈须在豁免失败后选择重掷。")
        checks.require(name!="坚韧不屈","坚韧不屈须在生命值降至零时选择。")
        if name=="狂暴":
            checks.require(type(op.get("amount",1)) is int and op.get("amount",1)==1,"一次狂暴消耗一次使用机会。")
            return rage.feature(state,op,out)
        if name in ("动作如潮","圣疗","神圣感知","回气","魔能掌控"):
            from engine import rules_paths
            checks.require(name=="圣疗" or op.get("amount",1)==1,"该职业特性一次消耗一次使用机会。")
            return rules_paths.feature(state,op,out)
        n=checks.integer(op.get("amount",1),1,r["remaining"],"消耗资源");r["remaining"]-=n
        out.append(f"{name}消耗 {n}，剩余 {r['remaining']}。")
    elif kind=="feature" and op.get("name")=="震慑拳":
        attacks.stunning_strike(state,key,op.get("target"),out)
    elif kind in {"feature","use"} and op.get("name")=="坚强防御":
        c=checks.actor(state,key)
        level=c.get("class_levels",{}).get("武僧",c.get("level",0) if c.get("class")=="武僧" else 0)
        checks.require(level>=2 and initiative.turn_budget(state,key) is not None,"坚强防御需要至少2级武僧，并在自己的战斗回合使用")
        ki=c.get("resources",{}).get("气",{})
        checks.require(ki.get("remaining",0)>=1,"坚强防御需要1点气")
        initiative.spend(state,key,"bonus")
        ki["remaining"]-=1
        c["dodging"]=True
        out.append(f"{c['name']}使用坚强防御回避，剩余 {ki['remaining']} 气。")
    elif kind=="feature":
        from engine import rules_paths
        if op.get("name")=="防御式决斗":
            c=checks.actor(state,key);checks.require("防御式决斗" in c.get("feats",[]),"未获得防御式决斗专长")
            c["duelist_policy"]=bool(op.get("enabled",True));out.append("已更新防御式决斗反应安排。")
        elif op.get("name") in {"医疗师","领袖之证","骑乘战斗","盾牌大师","冲锋手"}:feat_support.feature(state,key,op,out)
        else:rules_paths.feature(state,op,out)
    elif kind=="use":
        c=checks.actor(state,key);name=checks.string(op.get("name"),"行动名")
        checks.require(not feat_support.rider_of(state,key) or name in {"疾走","疾行","撤离","撤退","闪避","回避"},"受控坐骑的动作只可疾走、撤离或闪避")
        if name in {"防御","举盾防御"}:name="回避"
        if name in {"点亮武器","熄灭武器"}:
            weapon=op.get("item") or c["hands"]["main"]
            spec=book_actions.equipment(weapon)
            checks.require(spec.get("lit_only") and weapon in c["hands"].values() and (not spec["need"] or weapon in c.get("attuned",[])),"当前没有可用命令点亮的武器")
            initiative.spend(state,key,"action")
            if name=="点亮武器":c["lit_weapon"]=weapon
            else:c.pop("lit_weapon",None)
            out.append(c["name"]+name+"："+weapon);return
        if name in {"起立","起身","站起来"}:return conditions.stand(state,key,out)
        kind_action=op.get("action","action")
        if name in {"回避","闪避"}:
            checks.require(kind_action=="action","普通回避消耗动作。" + ("武僧可用坚强防御花费1点气。" if c.get("class_levels",{}).get("武僧") else "请使用标准动作。"))
        if kind_action=="bonus" and not ki_movement and name in {"疾走","疾行","撤离","撤退"}:
            checks.require(c.get("class_levels",{}).get("游荡者",0)>=2 or name in {"撤离","撤退"} and "迅捷逃逸" in c.get("stat_traits",{}),"灵巧动作需要至少2级游荡者")
        if kind_action=="haste":checks.require(name in {"疾走","疾行","撤离","撤退","躲藏","躲避藏身","使用物件","使用物品"},"加速额外动作只可攻击一次、疾行、撤离、躲藏或使用物件")
        initiative.spend(state,key,kind_action)
        if state["combat"].get("active"):
            b=initiative.turn_budget(state,key)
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
        checks.require(hit is not None and hit.get("kind") in {"phb","dmg","campaign","monster"},"特殊裁定须引用当前检索到的规则或遭遇条目 id")
        reason=checks.string(op.get("reason"),"该规则如何适用于此处",350)
        t=op.get("target",key); dst=checks.actor(state,t)
        public_source=hit.get("title") if hit.get("kind") in {"phb","dmg"} else "主持裁定"
        out.append(f"{reason}〔{public_source}〕")
        if t!=key and (op.get("kind") in {"damage","condition","displacement"} or op.get("harmful")):conditions.check_hostility(state,key,[t])
        if kind=="effect":
            checks.require("minutes" in op,"效果需要持续时间")
            conditions.apply_condition(state,t,checks.string(op.get("name"),"效果"),op,out)
        elif op.get("kind")=="displacement":conditions.move(state,t,op,out,forced=True)
        elif op.get("kind") in {"damage","heal"}:
            amount=attacks.damage_roll(state,op.get("dice"),out,reason)
            if op["kind"]=="damage": damage.harm(state,t,amount,out,key,damage_type=op.get("damage_type",""),trap=op.get("trap",False))
            else: damage.heal(dst,amount,out)
        else:
            name=checks.string(op.get("name"),"状态")
            if op.get("kind")=="clear":conditions.clear(state,t,name,op,out)
            elif op.get("kind")=="condition":conditions.apply_condition(state,t,name,op,out)
            else: raise ValueError("不支持的特殊裁定类型")
    else: raise ValueError("未知操作："+str(kind))
