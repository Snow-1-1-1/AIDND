from engine import rules_aid as aid
from engine import rules_alarm as alarm
from engine import rules_barbarian_attack as barbarian_attacks
from engine import barbarian_instinct
from engine import rules_bardic as bardic
from engine import rules_beasts as beasts
from engine import item_actions as book_actions
from engine import rules_build as build
from engine import rules_conditions as conditions
from engine import rules_help as cooperation
from engine import custody
from engine import entourage
import copy
from engine import rules_divination as divination
from engine import rules_dmg_options as dmg_options
from engine import rules_dragonborn as dragonborn
from engine import rules_effects as effects
from engine import rules_exploration_magic as exploration_magic
from engine import rules_familiar as familiars
from engine import rules_forms as forms
from engine import rules_gnomes as gnomes
from engine import rules_goodberry as goodberry
from engine import rules_hex as hexes
from engine import rules_hiding as hiding
from engine import rules_images as images
from engine import rules_inspiration as inspiration
from engine import trade as library_trade
from engine import rules_long_cast as long_cast
from engine import rules_mage_armor as mage_armor
from engine import rules_mage_hand as mage_hand
from engine import rules_maneuvers as maneuvers
from engine import rules_mending as mending
from engine import rules_message as message_spell
from engine import rules_minor_magic as minor_magic
from engine import rules_mobility as mobility
from engine import oath_atonement
from engine import rules_parry as parry
from engine import rules_precision as precision
from engine import rules_rage as rage
from engine import rules_ram_ring as ram_ring
import re
from engine import rules_recuperation as recuperation
from engine import rules_restoration as restoration
from engine import rules_downtime
from engine import rules_ranger
from engine import rules_supplies
from engine import rules_travel
from engine import rules_shillelagh as shillelagh
from engine import rules_silence as silence
from engine import rules_sleep as sleep_magic
from engine import rules_social as social
from engine import rules_charm as social_magic
from engine import rules_d4 as spell_d4
from engine import rules_stabilizing as stabilization
from engine import rules_tactical_cantrips as tactical_cantrips
from engine import rules_thoughts as thoughts
from engine import rules_vigor as vigor
from engine import rules_weapon_bond as weapon_bond
from engine import rules_web as web
from engine import rules_wild_shape as wild_shape
from engine import characters
from engine import checks
from engine import initiative
from engine import encounters
from engine import operations
from engine import recovery


def apply(state, ops, sources=(), *, user_request=None, oath_witnesses=None, travel_context=None):
    return parry.run(_apply,state,ops,sources,{"user_request":user_request,"oath_witnesses":oath_witnesses,"travel_context":travel_context})


def _apply(state, ops, sources=(), *, user_request=None, oath_witnesses=None, travel_context=None):
    checks.require(isinstance(ops,list) and len(ops)<=64,"操作列表格式错误")
    checks.require(all(isinstance(o,dict) for o in ops),"操作需为对象")
    ops=[checks.normalize_op(state,o) for o in ops]
    if any(o.get("op")=="wager" for o in ops):
        checks.require(sum(o.get("op")=="wager" for o in ops)==1 and all("when" not in o for o in ops if o.get("op")=="wager") and not any(o.get("op") in {"check","contest","item","trade"} for o in ops),"每回合对赌仅结算一次，双方骰子和钱款由 wager 一起处理。")
    if any(o.get("op")=="check" for o in ops):
        from engine import stonework as stonework_scene
        ops=stonework_scene.ground_request(state,ops,user_request or "")
        stonework_scene.guard_plan(state,ops,user_request or "")
    if state.get("spell_die_pending"):checks.require(len(ops)==1 and ops[0].get("op")=="spell_die_decision","先决定是否使用已掷检定的法术 d4")
    ops=spell_d4.guard(state,ops,user_request)
    images.guard(ops)
    rage.guard(ops)
    barbarian_attacks.guard(ops,user_request)
    mending.guard(ops)
    mage_hand.guard(ops)
    precision.guard(state,ops,user_request)
    maneuvers.guard(state,ops,user_request)
    long_cast.guard(state,ops,user_request)
    from engine.knowledge_domain import guard as guard_knowledge
    guard_knowledge(ops)
    hexes.guard(ops)
    earlier_hex=hexes.ready(state)
    checks.require(not any(o.get("op") in {"effect","ruling","book_binding","check","book_progress"} and
                    (o.get("source")==web.REF or web.NAME in str(o.get("reason","")) and any(x.get("spell")==web.NAME or x.get("op")=="web" for x in ops))
                    for o in ops),"蛛网的效果、豁免和挣脱由实际施法或蛛网行动结算。")
    sleep_magic.guard(ops)
    checks.require(not any(op.get("op") in {"effect","ruling","book_binding","book_progress","revive"} and
                    (op.get("source") in {stabilization.SPELL,stabilization.STABLE} or stabilization.NAME in
                     (str(op.get("name",""))+str(op.get("reason","")))) for op in ops),
            "维生术及急救的伤势变化由实际施法或急救结算。")
    alarm.guard(ops)
    checks.require(not any(o.get("op") in {"book_binding","effect","book_progress","ruling","item","resource"} and
                    (o.get("source")==exploration_magic.dancing.REF or o.get("name")==exploration_magic.dancing.NAME)
                    and not (o.get("op")=="book_binding" and o.get("mode")=="end") for o in ops),
            "舞光术的微光与移动由实际施法结算。")
    dragonborn.guard(ops)
    gnomes.guard(ops)
    goodberry.guard(ops)
    checks.require(not any(op.get("op") in {"effect","ruling","book_binding","book_progress","item","resource"} and
                    (op.get("source")==shillelagh.REF or op.get("name")==shillelagh.NAME) for op in ops),
            "橡棍术只由真实施法和在手武器结算。")
    aid.guard(ops)
    tactical_cantrips.guard(ops)
    thoughts.guard(ops,user_request)
    message_spell.guard(ops,user_request)
    recuperation.guard(ops,user_request)
    checks.require(not any(op.get("source") in restoration.ALL_REF.values() and op.get("op") in {"ruling","effect","book_binding","book_progress"}
                    and not (op.get("op")=="book_binding" and op.get("mode")=="end") for op in ops),"复原与防护法术须通过实际施法和目标状态结算。")
    checks.require(not any(op.get("source") in vigor.REF.values() and op.get("op") in {"ruling","effect","book_binding","book_progress","item"}
                    and not (op.get("op")=="book_binding" and op.get("mode")=="end") for op in ops),"临时生命防护法术须通过施法、实际攻击和回合时钟结算。")
    if state.get("bardic_pending") or any(o.get("op")=="bardic" or o.get("source")==bardic.SOURCE or o.get("name")==bardic.NAME for o in ops):
        ops=copy.deepcopy(ops)
        bardic.batch(state,ops)
    ram_ring.validate_batch(ops)
    updated=copy.deepcopy(state)
    for unit in updated.get("enemies",{}).values():
        if unit.get("species") and ("stat_traits" not in unit or not unit.get("statblock_actions_v2")):
            from books.library import monster
            printed=monster(unit["species"]) or {}
            unit["statblock_actions_v2"]=True
            for field in ("bonus_actions","save_actions","legendary_max","legendary_resistance","legendary_actions","charge_options","stat_traits","charged_actions","innate_uses","casting_dc","casting_ability","monster_slots","monster_spells","size","creature_type","condition_immunities","damage_immunities","resistances","vulnerabilities"):
                if field in printed:unit.setdefault(field,printed[field])
            unit.setdefault("stat_traits",{})
            if unit.get("monster_spells"):
                for field,default in (("feats",[]),("inventory",{}),("hands",{"main":"","off":""}),("class_levels",{}),("choices",{})):unit.setdefault(field,default)
    if user_request and any(op.get("op")=="trade" for op in ops):
        from engine.trade import check_purchase_handoff
        check_purchase_handoff(user_request,ops,updated)
    ops=social_magic.grounded(updated,ops,travel_context)
    social_magic.guard(updated,ops,user_request)
    weapon_bond.guard(updated,ops,travel_context or {},user_request)
    hiding.guard(ops,user_request,updated)
    if updated.get("hiding"):hiding.refresh(updated,(travel_context or {}).get("hide_witnesses"))
    if any(o.get("op")=="thought" or o.get("op")=="cast" and o.get("spell")==thoughts.NAME for o in ops):
        updated["_thought_people"]=(travel_context or {}).get("thought_people",{})
        updated["_thought_locals"]=thoughts.locals_here(updated,updated["_thought_people"])
    for key,val in checks.initial().items(): updated.setdefault(key,val)
    for c in updated["party"].values(): build.init_card(c)
    exploration_magic.migrate(updated)
    goodberry.service(updated)
    if updated.get("enemies"):
        from engine.rules_statblocks import upgrade
        for enemy in updated["enemies"].values():upgrade(enemy)
    out=[]
    quiet_cantrips=tactical_cantrips.quiet_actions(updated,ops)
    from engine import downtime_parallel
    study_request=(travel_context or {}).get("request",user_request)
    concurrent_study=downtime_parallel.training_session(updated,ops,study_request)
    shared_budget=(rules_downtime._budget(study_request) if sum(op.get("op")=="downtime" for op in ops)>1
                   and not re.search(r"每人|每个学员|各自(?:至多|最多|只)",study_request or "") else None)
    spent_on_work=0
    last=None
    batch_spawned=[]
    interrupted_by_road=False
    preparation_start=None
    sheet_cast=re.match(r"^让(主角|同伴)「([^」]+)」(?:使用([^「」，]+)来源)?(?P<ritual>以仪式)?施放「(?P<spell>[^」]+)」(?:[，,]使用材料「(?P<material>[^」]+)」)?",(user_request or "").strip())
    for op_index,op in enumerate(ops):
        checks.require(isinstance(op,dict),"操作需为对象")
        op=checks.normalize_op(updated,op)
        if len(ops)==1:op=shillelagh.declared_attack(updated,op,user_request)
        updated["combat"].pop("feint_roll",None)
        checks.require(not interrupted_by_road,"行程在弯道遇到了新情况，先停在本段旅行结算处，后续选择留给玩家。")
        cond=op.get("when")
        if cond is not None:
            checks.require(isinstance(cond,str) and cond in {"success","failure","tie"} and last is not None,
                           "when 只能填字符串 'success'/'failure'/'tie' 并写在后续独立操作上（不能嵌套在 check 内部，纯剧情结果请写进 guidance），且前面须有前置检定。")
            checks.require(cond!="tie" or isinstance(last,str),"平局条件需要前置对抗检定。")
            result=last if isinstance(last,str) else "success" if last else "failure"
            if cond!=result:continue
        kind=op.get("op")
        if kind not in {"turn","advance","end_combat","end_concentration"}:
            units=effects.all_units(updated)
            subjects=[op.get("actor","hero"),op.get("target")]
            if isinstance(op.get("targets"),list):subjects.extend(op["targets"])
            if kind=="change_shape":
                from engine import high_magic
                key=op.get("actor","hero")
                card=checks.actor(updated,key)
                checks.require(forms.shapechanged(card) and card.get("concentration")=="形体变化","需要维持形体变化")
                initiative.spend(updated,key,"action")
                high_magic.transform(updated,key,op,"形体变化",0,out)
                continue
            if kind=="leave_stomach":
                key=op.get("actor","hero")
                card=checks.actor(updated,key)
                owner=card.get("stomach",{}).get("owner")
                checks.require(owner and checks.actor(updated,owner)["status"]=="dead","吞咽者须已死亡")
                budget=initiative.turn_budget(updated,key)
                if budget is not None:
                    checks.require(budget["feet"]>=20,"爬出尸体需20尺移动")
                    budget["feet"]-=20
                card.pop("stomach")
                for status in ("目盲","束缚"):conditions.clear(updated,key,status,{"origin":owner},out)
                conditions.apply_condition(updated,key,"倒地",{},out)
                continue
            if kind in {"break_dance","eyebite"}:
                key=op.get("actor","hero")
                card=checks.actor(updated,key)
                if kind=="break_dance":
                    fx=next((e for e in card["effects"] if e.get("source")=="奥图迷舞"),None)
                    checks.require(fx,"目标当前未受奥图迷舞影响")
                    initiative.spend(updated,key,"action")
                    if checks.d20(updated,out,"结束迷舞",checks.save_bonus(updated,key,"wis"),fx["save_dc"],actor_key=key,save_ability="wis")[0]:
                        effects.remove(updated,key,lambda e:e is fx)
                else:
                    from engine import high_magic
                    checks.require(card.get("concentration")=="摄心目光","需要维持摄心目光")
                    initiative.spend(updated,key,"action")
                    high_magic.control(updated,op,out,key,"摄心目光",6,card["eyebite_dc"])
                continue
            if kind=="escape_maze":
                key=op.get("actor","hero")
                card=checks.actor(updated,key)
                checks.require(card.get("in_maze"),"角色当前未陷入迷宫")
                initiative.spend(updated,key,"action")
                if checks.d20(updated,out,"迷宫脱困智力检定",checks.mod(card,"int"),20,actor_key=key,ability="int")[0]:
                    effects.remove(updated,key,lambda effect:effect.get("source")=="迷宫术")
                continue
            checks.require(not any(isinstance(k,str) and units.get(k,{}).get("in_maze") for k in subjects),"迷宫中的生物与原场景隔离，可用escape_maze尝试脱困")
            checks.require(not any(isinstance(k,str) and units.get(k,{}).get("banished") for k in subjects),"放逐期间不能与原场景交互")
        stopped=updated["combat"].get("stopped_time")
        if stopped and kind not in {"turn","end_combat"}:
            owner=stopped["actor"]
            targets=[op.get("target"),*(op.get("targets") or []),*(op.get("allocations") or {})]
            if any(isinstance(t,str) and t!=owner and t in effects.all_units(updated) for t in targets):
                updated["combat"].pop("stopped_time")
                out.append("其他生物受到影响，时间恢复流动。")
        if kind=="contest" and not op.get("contest_kind") and op_index+1<len(ops):
            follow=ops[op_index+1]
            if follow.get("when")=="success" and follow.get("target")==(op["opponent"].get("actor") if isinstance(op.get("opponent"),dict) else None) and follow.get("op")=="ruling":
                if follow.get("kind")=="condition" and follow.get("name") in ("擒抱","倒地"):
                    op={**op,"contest_kind":"grapple" if follow["name"]=="擒抱" else "shove"}
                elif follow.get("kind")=="displacement":op={**op,"contest_kind":"shove"}
        who=op.get("actor","hero")
        if who in effects.all_units(updated) and "驱散" in effects.effect_names(checks.actor(updated,who)) and kind in {"attack","cast","contest","feature","use"}:
            checks.require(kind=="use" and op.get("name") in {"疾走","疾行","回避","闪避","尝试挣脱擒抱"},"被驱散时只能逃离、尝试脱身或在无路可逃时回避")
        if kind=="cast" and op.get("spell")=="动物信使" and ("message" in op or "recipient" in op):
            for field,label in (("message","口信"),("recipient","收信人描述")):
                value=checks.string(op.get(field),label,500)
                checks.require(value in (user_request or ""),"请按玩家原话登记"+label+"。")
            from engine import message_words
            words=message_words.count(op["message"])
            checks.require(1<=words<=25,f"这段口信计为 {words} 词，动物信使需要 1 至 25 个词。")
        if kind=="cast" and op.get("spell")==divination.IDENTIFY and user_request:
            materials=divination.chosen_identify_materials(user_request)
            if materials:op={**op,"item":materials[0],"materials":materials}
        if kind=="cast" and sheet_cast:
            choice=sheet_cast
            sheet_cast=None
            checks.require(characters.SPELL_ALIAS.get(choice["spell"],choice["spell"])==characters.SPELL_ALIAS.get(op.get("spell"),op.get("spell")),"施放的法术与角色页的选择不一致。")
            role="hero" if choice[1]=="主角" else "companion"
            caster=checks.actor(updated,role)
            checks.require(op.get("actor","hero")==role and caster["name"]==choice[2],"施法者与角色页的选择不一致。")
            tail=user_request.strip()[choice.end():]
            if choice["spell"]==restoration.ENERGY and (energy:=re.match(r"[，,]抵抗(强酸|冷冻|火焰|闪电|雷鸣)(?=[，,。]|$)",tail)):
                op={**op,"element":energy[1]}
                tail=tail[energy.end():]
            target_choice=re.fullmatch(r"[，,](?:防护(?:异怪|天界生物|元素生物|精类生物|邪魔|不死生物)[，,])?(?:目标是|对|给)(自己|主角|同伴)(?:「([^」]+)」)?[。！!\s]*",tail)
            if target_choice:
                selected={"自己":role,"主角":"hero","同伴":"companion"}[target_choice[1]]
                recipient=checks.actor(updated,selected)
                checks.require(not target_choice[2] or recipient["name"]==target_choice[2],"施法目标与当前角色姓名不一致。")
                checks.require(op.get("target",selected)==selected and all(t==selected for t in (op.get("targets") or [])),
                        "施法目标与角色页的选择不一致。")
                op={**op,"target":selected}
            source=choice[3]
            if choice["ritual"]:op={**op,"ritual":True}
            if choice["spell"]=="防护善恶" and (ward:=re.match(r"[，,]防护(异怪|天界生物|元素生物|精类生物|邪魔|不死生物)[，,。]",user_request.strip()[choice.end():])):
                op={**op,"ward_type":ward[1]}
            if choice["material"]:
                checks.require(caster["inventory"].get(choice["material"],0)>0,"角色已没有草稿中指定的施法材料。")
                op={**op,"item":choice["material"]}
            if source in caster.get("spellbooks",{}):
                op={**op,"spell_class":source,"innate":False}
            elif source:
                gift=caster.get("gift_spells",{}).get(characters.SPELL_ALIAS.get(choice["spell"],choice["spell"]),{})
                if source=="仪式施法者" and choice["ritual"]:
                    gift=build.ritual_entry(caster,choice["spell"]) or {}
                checks.require(gift.get("source")==source,"该角色没有所选的法术来源。")
                op={**op,"spell_class":None,"innate":True,"gift_source":source}
        if kind=="cast" and op.get("spell")=="荆棘之鞭" and user_request:
            from engine.rules_spells import bind_thorn_pull
            op=bind_thorn_pull(op,user_request)
        if kind=="cast" and op.get("spell")=="灼热射线" and user_request:
            from engine.rules_spells import bind_ray_choices
            op=bind_ray_choices(op,user_request)
        if kind=="cast" and op.get("spell")=="火球术" and user_request:
            from engine.rules_spells import bind_fireball_sculpt
            op=bind_fireball_sculpt(updated,op,user_request)
        if kind=="cast" and user_request and characters.SPELL_ALIAS.get(op.get("spell"),op.get("spell")) in {"疗伤术","治愈真言","群体疗伤术","群体治愈真言","治疗祷言"}:
            from engine.rules_spells import bind_self_healing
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
            checks.require(not any(sleep_magic.is_sleep(fx) and (not op.get("origin") or fx.get("caster_id")==op["origin"]) for fx in card.get("effects",[])),
                    "睡眠术造成的昏迷需要实际伤害、到期或由他人花动作唤醒。")
        if kind=="cast" and op.get("spell")==hexes.NAME:hexes.verify_choice(user_request,op)
        if kind=="feature" and op.get("name")=="诗人激励" and op.get("target") and updated.get("silence_areas"):
            checks.require(silence.sound_reaches(updated,op.get("actor","hero"),op["target"]),"沉默术阻断了诗人激励的声音。")
        if kind=="cast" and op.get("metamagic")=="精妙法术" and user_request is not None:
            checks.require("精妙" in user_request,"使用术法点需由玩家声明精妙法术。")
        if kind=="cast" and op.get("affinity_resistance") and user_request is not None:
            checks.require(any(word in user_request for word in ("抗性","抵抗","抗伤")),"请先声明花术法点获得元素亲和抗性。")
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
            checks.require(re.search(r"解散|解除|撤.{0,3}(?:掉|去|下)|结束",user_request) and mage_armor.NAME in user_request,"请先明确要解散哪一次法师护甲。")
        if kind in {"effect","ruling","book_binding"} and (op.get("name")==mage_armor.NAME or op.get("source")==mage_armor.REF):
            checks.require(False,"法师护甲须用施法、穿甲或原施法者的解散动作结算。")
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
            checks.require(bardic.authorized(user_request,op.get("mode","reserve")),"由受益者主动决定是否使用诗人激励骰。")
            if op.get("mode")=="decide":
                checks.require(bardic.answer_text(user_request.splitlines()[-1]) is op.get("use"),"须按受益者实际选择使用或保留。")
        if kind in ("item","pickup") and user_request is not None:
            from engine import inventory_claims
            inventory_claims.check(updated,op,user_request,travel_context)
        if user_request is not None and kind=="inspiration":
            checks.require(inspiration.authorized(user_request,op),"使用或赠予激励需要玩家自己决定。")
        if user_request is not None and kind in ("create","character_detail") and "roleplay" in op:
            checks.require(inspiration.authored(user_request,op["roleplay"]),"请按玩家写下的特点、理想、牵绊和缺点原意登记，自拟人设需要明确委托。")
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
            checks.require(not updated["combat"].get("active"),"已经实行的战斗协助持续到帮助者下一回合开始。")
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
                checks.require(spent_on_work<=shared_budget,"这些课程或手作的合计开支会超出玩家给出的总预算。")
        elif kind=="provisions":
            rules_supplies.handle(updated,op,out,sources,travel_context)
        elif kind=="rest":
            if op.get("kind")=="long":rules_supplies.prepare_rest(updated,op,out,sources,travel_context)
            recovery.rest(updated,op,out)
        elif kind=="equip":
            from engine import rules_armor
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
            characters.create(updated,op,out)
            from engine import rules_physique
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
            last=build.scribe(updated,checks.actor(updated,op.get("actor","hero")),op,out,user_request)
        elif kind=="hiding" or kind=="use" and op.get("name") in {"躲藏","躲避藏身"}:
            hiding.apply(updated,op,out,travel_context)
        elif kind=="mage_hand":
            mage_hand.control(updated,op,out,travel_context)
        elif kind=="check":
            if user_request and "不用极效潜行" in user_request:
                op={**op,"supreme_sneak":False}
            if user_request and op.get("actor","hero")=="hero" and re.search(r"我(?:这次)?(?:不用|不使用|放弃)可靠才能",user_request):
                op={**op,"use_reliable_talent":False}
            last=checks.resolve_check(updated,op,out,travel_context)
        elif kind=="wager":
            last=encounters.settle_wager(updated,op,out)
        elif kind=="contest":
            from engine import rules_contests
            last=rules_contests.apply(updated,op,out,travel_context)
        elif kind in {"group_check","group_join"}:
            from engine import rules_group_checks
            last=rules_group_checks.apply(updated,op,out,travel_context)
        elif kind=="ranger_choice":
            rules_ranger.finish_choice(checks.actor(updated,op.get("actor","hero")),op,user_request)
            out.append("游侠已依原有宿敌名额补记选择。")
        elif kind=="custody":
            custody.apply(updated,op,out)
        elif kind=="entourage":
            entourage.apply(updated,op,out)
        else:
            if kind=="start_combat" and batch_spawned:
                op={**op,"_batch_spawned":list(batch_spawned)}
            if op.get("hidden") and kind in {"ruling","effect","spawn"}:
                secret=[]; start=len(updated["rolls"])
                operations.process(updated,op,secret,sources)
                for row in updated["rolls"][start:]: row["hidden"]=True
                if secret: checks.record(updated,out," / ".join(secret),[],True)
            else: operations.process(updated,op,out,sources)
            if kind=="spawn" and isinstance(op.get("id"),str) and op["id"].strip() in updated.get("enemies",{}):
                batch_spawned.append(op["id"].strip())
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
