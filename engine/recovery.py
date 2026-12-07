from engine import rules_beasts as beasts
from engine import rules_build as build
from engine import rules_conditions as conditions
from engine import rules_recuperation as recuperation
from engine import rules_silence as silence
from engine import attacks
from engine import characters
from engine import checks
from engine import damage
from engine import initiative


def grant_shield(state,card):
    card["effects"].append({"name":"护盾术","until":state["minutes"]+0.1,"source":"PHB 275","next_turn_start":True})
    characters.recalc_ac(card)


def spend_hit_die(state,card,die,out):
    pool=card["hit_pool"][die]
    checks.require(pool["remaining"]>0,"这种生命骰已用尽。")
    constitution=checks.mod(card,"con")
    amount=attacks.damage_roll(state,f"1d{die}{constitution:+}",out,"生命骰")
    recovery=max(amount,2,2*constitution) if "耐性" in card.get("feats",[]) else amount
    if recovery>amount:
        out.append(f"耐性：这粒 d{die} 的回复从 {amount} 提高到 {recovery}（《玩家手册》第166页）。")
    recovery+=song_recovery(state,card,out)
    damage.heal(card,recuperation.hit_die_recovery(card,recovery),out)
    pool["remaining"]-=1
    card["hit_dice"]=sum(v["remaining"] for v in card["hit_pool"].values())


def song_recovery(state,card,out):
    song=card.pop("rest_song",None)
    if song and song["minute"]==state["minutes"]:
        return attacks.damage_roll(state,f"1d{song['die']}",out,"休憩曲额外恢复")
    return 0


def rest(state,op,out):
    kind=op.get("kind"); checks.require(kind in {"short","long"},"休息类型须为short/long")
    checks.require(not state["combat"].get("active"),"战斗中不能休息")
    hours=1 if kind=="short" else 8
    resting=[(k,c) for k,c in state["party"].items() if c["status"]=="alive" and (kind!="long" or c["hp"]>0)]
    checks.require(resting,"队伍无人可以开始休息")
    resting_beasts=[(k,p) for k,p in beasts.units(state).items() if p["status"]=="alive" and (kind!="long" or p["hp"]>0)]
    if kind=="long":
        if op.get("overnight") and state.get("travel",{}).get("march"):
            starts=[row["start"] for _,c in resting if (row:=state["travel"]["march"].get(c["id"]))]
            if starts:
                wait=max(0,max(starts)+1440-hours*60-state["minutes"])
                if wait:initiative.clock(state,wait,out)
        end=state["minutes"]+hours*60
        def eligible(participant):
            key,card=participant
            if end-card.get("last_long_rest",-1440)>=1440:
                return True
            out.append(f"{card['name']}距上次长休不足24小时，本次无法受益。")
            return False
        resting=list(filter(eligible,resting))
        resting_beasts=list(filter(eligible,resting_beasts))
        checks.require(resting or resting_beasts,"每24小时可受益于一次长休")
    requested=op.get("infusions",{})
    checks.require(isinstance(requested,dict) and (not requested or kind=="long" and set(requested)<={k for k,_ in resting}),"注法只能由完成长休的奇械师施用")
    listeners={}
    meditation=op.get("meditation_minutes",{})
    checks.require(isinstance(meditation,dict) and set(meditation)<=set(state["party"]),"冥想时间须按实际队员填写")
    for minutes in meditation.values():checks.integer(minutes,0,hours*60,"休息内的冥想分钟数")
    performer=op.get("song_of_rest")
    if performer is not None:
        bard=checks.actor(state,performer)
        level=bard.get("class_levels",{}).get("吟游诗人",0)
        checks.require(kind=="short" and level>=2 and bard["status"]=="alive" and "失能" not in conditions.all_names(bard),"休憩曲需要能表演的至少 2 级吟游诗人在短休中演奏或讲述。")
        die=6+2*sum(level>=n for n in (9,13,17))
        for key,card in [*resting,*resting_beasts]:
            if card["status"]=="alive" and not conditions.all_names(card)&{"耳聋","昏迷","石化"} and silence.sound_reaches(state,performer,key):
                listeners[key]=die
    initiative.clock(state,hours*60,out)
    for key,card in [*resting,*beasts.units(state).items()]:
        card.pop("rest_song",None)
        if key in listeners and card["status"]=="alive":
            card["rest_song"]={"minute":state["minutes"],"die":listeners[key]}
    for key,c in resting:
        if c["status"]!="alive":
            out.append(f"{c['name']}在休息结束时无法完成休息，未结算恢复。")
            continue
        if key in requested:
            pool=c.get("resources",{}).get("物品注法",{})
            selected=requested[key]
            checks.require(pool and isinstance(selected,dict) and len(selected)<=pool["max"],"超出同时注法的物品数量")
            active=c.setdefault("infused_items",{})
            for item,infusion in selected.items():
                checks.require(c["inventory"].get(item,0)>0 and infusion in c.get("infusions_known",()),"注法需要持有物品并习得该注法")
                checks.require(item not in c.get("attuned",[]) and not item.startswith("+"),"注法需要非魔法物品")
                for old in list(active):
                    if old==item or active[old]==infusion:del active[old]
                active[item]=infusion
                if len(active)>pool["max"]:del active[next(iter(active))]
            pool["remaining"]=pool["max"]-len(active)
        c.pop("alarm_watch",None)
        c.pop("healer_treated",None);c.pop("leader_inspired",None)
        c.pop("relentless_dc",None)
        if kind=="long":
            c.pop("overchannel_uses",None)
            for effect in list(c.get("effects",[])):
                if effect.get("until_long_rest") and effect.get("max_hp_reduction"):
                    c["max_hp"]+=effect["max_hp_reduction"]
                    c["effects"].remove(effect)
            c.pop("temp_hp",None)
            c.pop("temp_hp_source",None)
            conditions.rest_meal(state,key,op,out)
            if "portents" in c:c["portents"]=[checks.dice(20) for _ in c["portents"]]
            if recuperation.long_rest_block(c):out.append(f"{c['name']}受下水道瘟疫影响，这次长休无法恢复生命值。")
            else:c["hp"]=c["max_hp"]
            state.get("travel",{}).get("march",{}).pop(c["id"],None)
            c["last_long_rest"]=state["minutes"]; c["prepared_at"]=state["minutes"]
            c.pop("initial_preparation",None)
            recuperation.plague_after_rest(state,key,out)
            restore=max(1,c["level"]//2)
            for die,v in sorted(c["hit_pool"].items(),key=lambda item:-int(item[0])):
                count=min(restore,v["max"]-v["remaining"]); v["remaining"]+=count;restore-=count
        else:
            c["short_rest_at"]=c["last_short_rest_at"]=state["minutes"]
            selected=op.get("hit_dice",{}).get(key,0)
            if isinstance(selected,int):
                left=checks.integer(selected,0,c["hit_dice"],"使用生命骰数");selected={}
                for die,v in sorted(c["hit_pool"].items(),key=lambda item:-int(item[0])):
                    count=min(left,v["remaining"]);selected[die]=count;left-=count
            checks.require(isinstance(selected,dict) and set(selected)<=set(c["hit_pool"]),"按骰面指定生命骰，如 {10:1}")
            for die,request in selected.items():
                v=c["hit_pool"][die];count=checks.integer(request,0,v["remaining"],"使用生命骰数")
                for _ in range(count):
                    spend_hit_die(state,c,die,out)
        c["hit_dice"]=sum(v["remaining"] for v in c["hit_pool"].values())
        if kind=="long" or list(c["class_levels"])==["邪术师"]:
            c["slots"]=c["slot_max"][:]
            c.pop("pearl_converted",None)
            c.pop("flexible_slots",None)
        if c.get("pact"):
            c["pact"]["remaining"]=c["pact"]["max"]
            c["pact"].pop("pearl_slots",None)
            c["pact"].pop("pearl_converted",None)
        for resource_name,r in c["resources"].items():
            if resource_name=="气" and r["remaining"]<r["max"]:
                if meditation.get(key,0)<30:
                    out.append(f"{c['name']}本次休息登记的冥想不足30分钟，气仍为 {r['remaining']}/{r['max']}。")
                    continue
                out.append(f"{c['name']}在休息中冥想{meditation[key]}分钟，气恢复至 {r['max']}/{r['max']}。")
            if r["rest"]!="active" and (kind=="long" or r["rest"]=="short"): r["remaining"]=r["max"]
        if kind=="short" and c["class_levels"].get("术士",0)>=20 and key not in op.get("skip_sorcerous_restoration",[]):
            points=c["resources"]["术法点"]
            recovered=min(4,points["max"]-points["remaining"])
            if recovered>0:
                points["remaining"]+=recovered
                out.append(f"{c['name']}以术法复苏恢复 {recovered} 术法点，现有 {points['remaining']}/{points['max']}。")
        characters.recalc_ac(c)
    beasts.rest(state,op,out,resting_beasts)
    out.append(f"队伍完成{hours}小时{'长休' if kind=='long' else '短休'}。")


def level_up(state,op,out):
    c=checks.actor(state,op.get("actor","hero"))
    fatigued=conditions.fatigue(c)>=4
    if fatigued:c["max_hp"]=c.get("unexhausted_max_hp",c["max_hp"]*2)
    build.level_up(state,op,out)
    if fatigued:
        c["unexhausted_max_hp"]=c["max_hp"];c["max_hp"]//=2;c["hp"]=min(c["hp"],c["max_hp"])
    job=op.get("class",c["class"])
    out.append(f"{c['name']}达到角色{c['level']}级，其中{job}{c['class_levels'][job]}级，生命上限{c['max_hp']}。")
    if fatigued:
        out.append(f"力竭使生命上限减半。未受力竭影响时的上限为 {c['unexhausted_max_hp']}。")
