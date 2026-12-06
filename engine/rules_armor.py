"""PHB 144–146. Equip owned items and settle the printed dressing time."""
from engine import characters
from engine import checks
from engine import initiative
from engine import rules_beasts
from engine import rules_build
from engine import rules_conditions
from engine import rules_effects
from engine import rules_mobility
from engine import transactions
import re

from books import library


TIMES={"轻甲":(1,1),"中甲":(5,1),"重甲":(10,5)}
STRENGTH={"链甲":13,"板条甲":15,"板甲":15}
NOISY={"布甲","鳞甲","半身板甲","环甲","链甲","板条甲","板甲"}
SHIELDS={"盾牌","木盾"}


def shield(name):
    return bool(characters.enchanted(name,SHIELDS)[0])


def disadvantage(card,name):
    base=characters.enchanted(name,characters.ARMOR)[0]
    return base in NOISY and not (rules_build.armor_category(base)=="中甲" and "中甲大师" in card.get("feats",[]))


def profile(card,name):
    base,bonus=characters.enchanted(name,characters.ARMOR,card)
    category="盾牌" if shield(name) else rules_build.armor_category(base)
    if not category:return None
    skilled=category in (card["armor_training"] if "armor_training" in card else rules_build.armor_types(card))
    if category=="盾牌":
        _,bonus=characters.enchanted(name,SHIELDS)
        detail=f"单手持用 · AC +{2+bonus} · 同时只从一面盾受益"
        timing="着装 1 动作 · 卸除 1 动作"
    else:
        ac,cap=characters.ARMOR[base]
        dex=(" + 敏捷调整值" if category=="轻甲" else
             " + 敏捷调整值（上限 "+str(2+int("中甲大师" in card.get("feats",[])))+"）" if category=="中甲" else "")
        detail=f"{category} · AC {ac+bonus}{dex}"
        timing=f"着装 {TIMES[category][0]} 分钟 · 卸除 {TIMES[category][1]} 分钟（有人协助卸甲减半）"
    notes=["已熟练" if skilled else "未熟练，着装时不能施法；力量或敏捷的攻击、检定及豁免有劣势"]
    if strength:=STRENGTH.get(base):
        meets=card.get("abilities",{}).get("str",0)>=strength
        if meets:impact="已达到"
        elif "矮人" in card.get("race",""):impact="矮人速度不受重甲影响"
        elif rules_mobility.striding_boots(card):impact="穿戴并同调跳跑之靴，速度不受重甲影响"
        else:impact="穿着时速度降低 10 尺"
        notes.append(f"力量 {strength}："+impact)
    if disadvantage(card,name):notes.append("着装时敏捷（隐匿）检定劣势")
    elif base in NOISY and category=="中甲" and "中甲大师" in card.get("feats",[]):
        notes.append("中甲大师免除这套护甲的隐匿劣势")
    if category=="重甲" and "重甲大师" in card.get("feats",[]):
        notes.append("穿着时重甲大师可抵减非魔法武器造成的钝击、穿刺或挥砍伤害，每次最多 3 点")
    return {"detail":detail,"properties":timing+" · "+" · ".join(notes),"armor_rules":True,"is_shield":category=="盾牌"}


def available(state,key):
    actor=checks.actor(state,key)
    return actor.get("status")=="alive" and not rules_conditions.all_names(actor)&(rules_effects.INCAPACITATED|{"加速倦怠"})


def helpers(state,key,op,request):
    helper=op.get("helped_by")
    if not helper:return False
    from engine import witnesses as party_witnesses
    checks.require(helper!=key and helper in state["party"] and available(state,helper),"协助者必须是能够行动的另一位队员")
    card=state["party"][helper];who="同伴" if helper=="companion" else "主角"
    aliases=[who,card["name"]]+(["我"] if helper=="hero" else [])
    wearer=state["party"][key]
    patient=[wearer["name"],"我" if key=="hero" else "同伴","主角" if key=="hero" else "同伴"]
    authorization=("(?:"+"|".join(map(re.escape,aliases))+r")(?:在旁|从旁)?(?:帮|协助)(?:"
                   +"|".join(map(re.escape,patient))+r")?(?:把|将)?(?:身上的|这件|那件|我的)?"
                   +r"(?:脱下|卸下|卸甲|脱甲|脱掉|"+re.escape(wearer.get("armor",""))+r"(?:卸下|脱下))")
    clauses=re.split(r"[。，,；;！!？?\n]",request or "")
    negative=r"不(?:用|要|让|会|需要|想|必)|别让|没有|拒绝|如果|假如|要是"
    checks.require(any(re.search(authorization,part) and not re.search(negative,part) for part in clauses),
              "协助卸甲须由玩家明确安排实际队员帮忙")
    place=wearer.get("travel_location") or state.get("scene_location","")
    checks.require(party_witnesses.present(card,place) and not (wearer.get("travel_separated") and not card.get("travel_location")),
              "协助者与着甲者须在同一地点")
    checks.require(not state["combat"].get("active"),"战斗中多人配合卸甲需逐回合安排各自的行动")
    return True


def wear(state,key,op,out,request):
    c=checks.actor(state,key);inv=c["inventory"];old=c.get("armor","")
    armor=op.get("armor",old);combat=state["combat"].get("active")
    checks.require(available(state,key),"当前状态无法主动换装")
    checks.require(not armor or characters.enchanted(armor,characters.ARMOR)[0] and inv.get(armor,0)>0,"行囊中没有这件护甲")
    if op.get("helped_by"):checks.require(old and armor!=old,"只有实际卸甲能获得协助")
    if op.get("cancel_dressing"):
        checks.require(c.pop("armor_progress",None),"当前没有进行中的穿脱甲")
        out.append(c["name"]+"停止了穿脱甲。当前 AC "+str(c["ac"])+"。");return
    if "hands" not in c:
        old_shield=next((n for n,q in inv.items() if q and shield(n)),"") if c.get("shield") else ""
        c["hands"]={"main":"","off":old_shield}
    if armor!=old:
        helped=helpers(state,key,op,request)
        checks.require(not helped or old,"有人协助只会缩短卸甲时间")
        phases=[(False,old),(True,armor)]
        start=state["minutes"]
        for don,name in phases:
            if not name:continue
            duration=TIMES[rules_build.armor_category(name)][0 if don else 1]/(2 if not don and helped else 1)
            word="穿上" if don else "脱下"
            if combat:
                checks.require(not any(f in op for f in ("main","off","shield")),"战斗中请逐项声明穿脱甲与手持变更")
                initiative.spend(state,key,"action")
                last=c.get("armor_progress",{});round_=state["combat"]["round"]
                same=(last.get("name")==name and last.get("don")==don
                      and state["minutes"]<=last.get("at",state["minutes"])+0.101)
                checks.require(not same or last["round"]!=round_,"本轮已经进行过穿脱甲")
                completed=(last["rounds"] if same and last["round"]+1==round_ else 0)+1
                required=int(duration*10)
                if completed<required:
                    c["armor_progress"]={"name":name,"don":don,"round":round_,"rounds":completed,"required":required,"at":state["minutes"]}
                    out.append(f"{c['name']}继续{word}{name}（第 {completed}/{required} 轮），当前 AC {c['ac']}。")
                    return
            else:
                unfinished=c.get("armor_progress",{})
                if (unfinished.get("name")==name and unfinished.get("don")==don
                        and state["minutes"]<=unfinished.get("at",state["minutes"])+0.101):
                    duration=max(0,duration-unfinished["rounds"]/10)
                initiative.clock(state,duration)
                if not available(state,key):
                    c.pop("armor_progress",None)
                    out.append(f"{c['name']}的穿脱甲被打断，当前 AC {c['ac']}。");return
                if not don and helped and not available(state,op["helped_by"]):
                    c.pop("armor_progress",None)
                    out.append(f"卸甲期间协助者已无法行动。{c['name']}的{name}仍然穿在身上。");return
            c.pop("armor_progress",None);c["armor"]=name if don else ""
            if don:rules_effects.remove(state,key,lambda fx:fx["name"]=="法师护甲")
            characters.recalc_ac(c);out.append(f"{c['name']}已{word}{name}。")
            if combat:break
        if not combat:out.append(f"穿脱用时 {state['minutes']-start:g} 分钟。")
    current=c["hands"];old_off=current["off"]
    if "shield" in op:checks.require(type(op["shield"]) is bool,"盾牌字段须为布尔值")
    off=op.get("off",("盾牌" if op["shield"] else "") if "shield" in op else old_off)
    if off=="盾牌" and not inv.get(off):off=next((n for n,q in inv.items() if q and shield(n)),off)
    if "shield" in op and "off" in op:checks.require(op["shield"]==shield(off),"盾牌与副手持物互相矛盾")
    main=op.get("main",current["main"])
    changes=int(shield(old_off))+int(shield(off)) if old_off!=off else 0
    for _ in range(changes):initiative.spend(state,key,"action")
    budget=initiative.turn_budget(state,key)
    if budget:
        checks.require(rules_beasts.on_turn(state,key),"只能在自己回合更换持握")
        changed=[(a,b) for a,b in [(current["main"],main),(old_off,off)] if a!=b]
        stowed=[a for a,_ in changed if a and not shield(a)]
        drawn=[b for _,b in changed if b and not shield(b)]
        interactions=0
        for name in stowed[:]:
            if name in drawn:  # Transfer one existing item to the other hand.
                stowed.remove(name)
                drawn.remove(name)
                interactions+=1
        for group in (stowed,drawn):
            weapons=[characters.weapon_data(name) for name in group]
            paired=len(group)==2 and "双持客" in c.get("feats",[]) and all(
                w and "双手" not in w.get("traits","") for w in weapons)
            interactions+=1 if paired else len(group)
        if interactions:
            free=int(not budget.get("drawn"))
            extra=interactions-free
            for _ in range(extra):initiative.spend(state,key,"action")
            budget["drawn"]=True
            out.append(f"取放手持物使用 {free} 次免费物品互动、{extra} 个动作。")
    rules_build.equip_hands(c,{"main":main,"off":off})
    if changes:
        out.append(f"盾牌穿脱使用 {changes} 个动作。")
        if not combat:initiative.clock(state,changes/10)
    out.append(f"{c['name']}装备后 AC {c['ac']}。")


def evidence(armor=True):
    h=library.read("phb:p146" if armor else "phb:r190-519")
    lines=h["text"].splitlines()
    quote="\n".join(lines[:12]) if armor else next((s for s in lines if "拔出" in s or "剑鞘" in s),lines[0])
    return h,{"id":h["id"],"title":h["title"],"quote":quote}


def checkpoint(text,state,world):
    # Attached buttons produce the same editable text as a typed instruction.
    text=text.strip().rstrip("。！!").strip()
    for key,c in state.get("party",{}).items():
        label="主角" if key=="hero" else "同伴"
        subject=rf"(?:让)?{label}(?:「{re.escape(c['name'])}」)?"
        if key=="hero":subject="(?:"+subject+"|我)"
        other="companion" if key=="hero" else "hero"
        support="同伴" if other=="companion" else "主角"
        cancel=re.fullmatch(subject+r"停止穿脱甲",text)
        pair=re.fullmatch(subject+r"(?:同时|一起)?(?P<verb>拔出|收起)(?:两把(?P<same>.+)|(?P<first>.+?)(?:和|与)(?P<second>.+))",text)
        slot_match=re.fullmatch(subject+r"将(?P<item>.{1,25})换至(?P<slot>主手|副手)",text)
        from_slot=re.fullmatch(subject+r"收起(?P<slot>主手|副手)的(?P<item>.{1,25})",text)
        pattern=rf"(?P<help>{support}(?:在旁|从旁)?(?:帮我|协助我)[，,]?)?(?:{subject})?(?:要|继续)?(?P<action>卸下|穿上|脱下|装备|戴上|取下|收起|拿起)(?P<name>.{{1,35}})"
        m=re.fullmatch(pattern,text)
        if not (pair or cancel or slot_match or from_slot or m) or key=="companion" and label not in text:continue
        hand_choice=slot_match or from_slot
        name=(pair["same"] or pair["first"]) if pair else "" if cancel else hand_choice["item"] if hand_choice else m["name"]
        off=m and m["action"] in {"卸下","脱下","取下","收起"}
        op={"op":"equip","actor":key}
        current=c.get("hands",{"main":"","off":"盾牌" if c.get("shield") else ""})
        if pair:
            second=pair["same"] or pair["second"]
            if not all(characters.weapon_data(w) for w in (name,second)):continue
            if pair["verb"]=="收起":
                if sorted(current.values())!=sorted((name,second)):continue
                op.update(main="",off="")
            else:
                if any(current.values()):continue
                op.update(main=name,off=second)
        elif cancel:op["cancel_dressing"]=True
        elif hand_choice:
            hand="main" if hand_choice["slot"]=="主手" else "off"
            if not characters.weapon_data(name) and name not in characters.CASTING_GEAR and not (hand=="off" and shield(name)):continue
            if from_slot and current.get(hand)!=name:continue
            op[hand]="" if from_slot else name
        elif shield(name):
            if m["help"]:continue
            if off and current.get("off")!=name:continue
            if not off and current.get("off") and current["off"]!=name:continue
            op["off"]="" if off else name
        elif characters.enchanted(name,characters.ARMOR,c)[0]:
            if off and c.get("armor")!=name:continue
            if m["help"]:
                if not off:continue
                op["helped_by"]=other
            op["armor"]="" if off else name
        elif characters.weapon_data(name) or name in characters.CASTING_GEAR:
            if m["help"]:continue
            held=[k for k in ("main","off") if current.get(k)==name]
            if off and len(held)!=1 or not off and current.get("main") and current["main"]!=name:continue
            op[held[0] if off else "main"]="" if off else name
        else:continue
        if pair and "双持客" in c.get("feats",[]):
            h=library.read("phb:r165-1681")
            proof={"id":h["id"],"title":h["title"],"quote":h["text"].split("•")[-1].split("165")[0].strip()}
        elif name in characters.CASTING_GEAR:
            h=library.read("phb:r203-385")
            proof={"id":h["id"],"title":h["title"],"quote":h["text"].split("\n",2)[2].strip()}
        else:h,proof=evidence(not characters.weapon_data(name))
        started=state["minutes"]
        try:lines=transactions.apply(state,[op],[h],user_request=text)
        except ValueError as error:
            return {"sources":[h],"evidence":[proof],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":str(error)+"。"}
        scene={"observations":"\n".join(lines),"location":world["location"],"canonical_scene":True,"minutes":round(state["minutes"]-started,2),"memories":[]}
        return {"sources":[h],"state":state,"recall":"","plan":{"ops":[op],"intrinsic_time_only":True,"citations":[h["id"]],"verified":[proof],"road_scene":scene},"outcomes":lines,"rolls":[]}
    return None
