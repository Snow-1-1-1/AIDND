"""PHB 151, 167, 197–198 and 277. Stability, first aid and Spare the Dying."""
import re

import library


NAME = "维生术"
SPELL = "phb:r277-425"
STABLE = "phb:r197-1625"
DEATH = "phb:r197-1167"
MONSTERS = "phb:r198-0"
KIT = "phb:p151"
HEALER = "phb:r167-337"
SCHEMA = ("维生术用cast,target；死亡领域收割者选择两个目标时用targets，两者均须可触及且彼此相距不超过5尺。徒手急救用stabilize,target；使用实际医疗包时加kit:true。"
          "触及必须有现场位置，濒死和稳定都为0 HP，稳定时仍昏迷。"
          "新登场的特殊模组NPC如由DM决定沿用死亡豁免，先查phb:r198-0和该角色的模组条文，再在spawn登记death_rule:'saves'；默认怪物降至0即死亡。")


def death_policy(card, op, sources):
    import rules as r
    if "death_rule" not in op:
        return
    r.require(op["death_rule"] in {"saves","ordinary"}, "须在该角色首次登场时确定死亡规则。")
    if op["death_rule"] == "ordinary":
        return
    module_ref = re.match(r"凡戴尔的失落矿坑.*?第\s*(\d+)\s*行", card.get("source",""))
    refs = {row.get("id") for row in sources if isinstance(row,dict)}
    canonical = library.read("campaign:L"+module_ref[1]) if module_ref else None
    r.require(canonical and MONSTERS in refs and canonical["id"] in refs,
              "特殊NPC的死亡豁免须在其登场前由DM决定，并核对该角色的模组出处与 PHB 第198页。")
    card["uses_death_saves"] = True


def mark_stable(state, card, action_minutes=0):
    import rules as r
    if card.get("status") != "stable" or "wakes_at" not in card:
        card["wakes_at"] = round(state["minutes"] + action_minutes + 60*r.dice(4), 3)
    card.update(status="stable", death_success=0, death_fail=0)
    card.pop("death_due",None)


def time_until(state, finish, out):
    """Outside initiative, give emergency actions at a round boundary their normal turn."""
    import rules as r
    while not state["combat"].get("active"):
        due = {key:card.setdefault("death_due",round(state["minutes"]+.1,2))
               for key,card in r.effects.all_units(state).items() if card["status"]=="dying"}
        earliest = min(due.values(),default=finish)
        if earliest >= finish:
            break
        if earliest > state["minutes"]:
            r._clock_step(state,round(earliest-state["minutes"],2),out)
        for key,when in due.items():
            if when == earliest and r.actor(state,key)["status"]=="dying":
                r.death_roll(state,key,out)
    r._clock_step(state,round(finish-state["minutes"],2),out)


def touch(state, origin, target, op):
    import rules as r
    unit = r.actor(state, target)
    r.require(unit["status"] != "dead", "目标已死亡，稳定伤势无法使死者复活。")
    r.require(all(r.dragonborn.present(state, key, r.actor(state,key)) for key in (origin,target)),
              "施术者与目标须在同一现场。")
    if target != origin:
        positions = (state["combat"].get("positions", {}) if state["combat"].get("active") else
                     state.get("scene_positions", {}).get(state.get("scene_location",""), {}))
        here, there = positions.get(origin), positions.get(target)
        r.require(here is not None and there is not None and r.distance(state, origin, target) <= 5,
                  "需要已确认的位置以实际触及目标，请先靠近。")
        r.spell_d4.clear_path(state, op, origin, target, here, there)
    return unit


def receipt(card):
    return f"{card['name']}的伤势稳定，生命值仍为0，继续昏迷；暂时无需死亡豁免。"


def cast(state, op, out, origin, action_minutes=0):
    import rules as r
    ids = r.spell_d4.targets(op)
    if len(ids)!=1:
        caster=r.actor(state,op.get("actor","hero"))
        r.require(len(ids)==2 and r.dmg_options.has(caster,"收割者"),"维生术只能触碰一个生物，除非具有收割者。")
        positions=(state["combat"]["positions"] if state["combat"].get("active") else
                   state.get("scene_positions",{}).get(state.get("scene_location",""),{}))
        r.require(all(t in positions for t in ids) and r.distance(state,*ids)<=5,
                  "两个收割目标必须彼此相距5尺以内。")
    for target in ids:
        stabilize_target(state,op,out,origin,target,action_minutes)


def stabilize_target(state,op,out,origin,target,action_minutes):
    import rules as r
    patient = touch(state, origin, target, op)
    r.require(patient["hp"] == 0 and patient["status"] in {"dying", "stable"}, "维生术的目标必须是生命值为0的活体。")
    if r.forms.active(patient):
        # Both supported transformation families use a registered beast profile.
        creature = "野兽"
    elif target in state["party"]:
        creature = "类人生物"
    else:
        creature = r.spell_hits.monster_traits(patient.get("source",""))[0]
        if r.familiars.own(state, target):
            creature = r.actor(state, target).get("creature_type") or creature
    r.require(creature, "请先核实该生物的数据块及其生物类型。")
    if re.search(r"亡灵|不死|构装|构造", creature):
        out.append(f"{patient['name']}属于{creature}，维生术对其无效。")
        return
    mark_stable(state, patient,action_minutes)
    out.append(receipt(patient))


def first_aid(state, key, op, out):
    import rules as r
    if op.get("kit"):
        return r.feat_support.medical(state, key, {**op, "mode":"stabilize"}, out)
    patient = touch(state, key, op.get("target"), op)
    r.require(patient["hp"] == 0 and patient["status"] == "dying", "急救稳定伤势需要一名濒死的昏迷目标。")
    r.spend(state, key, "action")
    success = r.resolve_check(state, {"actor":key, "target":op["target"], "ability":"wis", "skill":"医药",
                                      "dc":10, "reason":"急救"}, out)
    if success:
        mark_stable(state, patient,0 if state["combat"].get("active") else .1)
        out.append(receipt(patient))
    else:
        out.append(f"{patient['name']}仍在濒死，生命值为0。")
    if not state["combat"].get("active"):
        r.clock(state,.1,out)


def verify_scene(draft, state, ops):
    """Keep a narrator's descriptions of the patient consistent with the saved outcome."""
    import rules as r
    targets = set()
    for op in ops:
        if op.get("op") == "stabilize" or op.get("op") == "cast" and op.get("spell") == NAME:
            targets.update(op.get("targets") or ([op["target"]] if op.get("target") else []))
    if not targets:
        return
    narration = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"', "", draft.get("observations",""))
    for key in targets:
        patient = r.actor(state,key)
        if patient["status"] not in {"dying","stable","dead"}:
            continue
        aliases = [patient["name"]]
        if key == "companion":aliases.append("同伴")
        if key == "hero":aliases.append("你")
        subject = "(?:"+"|".join(re.escape(n) for n in aliases)+")"
        # Only positive statements of completed changes with an explicit patient.
        verb = r"(?:睁开(?:了)?(?:双眼|眼睛|眼)|苏醒(?:了|过来)|醒(?:了|来|过来)|恢复(?:了)?意识|坐起身|站起身|恢复(?:了)?[一二三四五六七八九十\d]+\s*(?:点生命值|点HP))"
        if re.search(subject+r"(?:也|就|已经|随即|随后|终于|慢慢|缓缓|立刻|重新|顿时|逐渐)*"+verb,narration):
            raise ValueError(f"{patient['name']}当前{patient['hp']} HP。叙述须与实际意识及生命值一致。")


def evidence(sid):
    row = library.read(sid)
    body = row["text"]
    if sid == KIT:
        quote = re.search(r"医疗包\s*Healer[’']s Kit。.*?检定。", body, re.S)[0]
    else:
        quote = "\n".join(body.splitlines()[2:]).strip()
    return row, {"id":sid, "title":row["title"], "quote":quote[:500]}


def checkpoint(text, state, world, recent):
    import rules as r
    import simple_cast
    party = state.get("party", {})
    if "hero" not in party or not re.search("维生术|急救|稳定|濒死|苏醒", text):
        return
    if state.get("bardic_pending") or state.get("spell_die_pending"):
        return
    names = {"自己":"hero", "我自己":"hero"}
    if "companion" in party:
        names["同伴"] = "companion"
    for key, card in party.items():
        name = card["name"]
        names[name] = key if name not in names or names[name] == key else None
    who = "(?P<who>" + "|".join(re.escape(n) for n in sorted(names,key=len,reverse=True)) + ")"
    q = text.strip().strip("。？！!?").replace(" ","")
    q = re.sub(r"^我(?:现在|马上|想要|要|想)?(?=给|为|向|对|用|使用|触碰|接触)", "", q)
    status = re.fullmatch(who + r"(?:的伤势|的情况)?(?:现在|目前|已经)?(?:稳定了吗|稳定了么|稳定吗|还在濒死吗|是否稳定|苏醒了吗)", q)
    spell = (re.fullmatch(r"(?:给|为|对|向)" + who + r"(?:用|施放|施展|施法使用|释放)维生术", q)
             or re.fullmatch(r"(?:触碰|接触)" + who + r"[，,](?:我)?(?:用|施放|施展|释放)维生术", q))
    aid = re.fullmatch(r"(?:给|为|对)" + who + r"(?:做|实施|进行)?(?:一次)?(?P<kit>医疗包)?急救", q)
    if not aid:
        aid = re.fullmatch(r"(?:(?:使用|用)(?P<kit>医疗包)|徒手)(?:给|为|对)" + who + r"(?:做|进行)?(?:急救|稳定伤势)", q)
    match = status or spell or aid
    if not match or not (target := names[match["who"]]):
        return
    if not status and not state["combat"].get("active") and not simple_cast.quiet_scene(state,world,recent):
        return
    op = {"op":"cast", "spell":NAME, "target":target} if spell else {"op":"stabilize", "target":target}
    ids = [SPELL,STABLE] if spell else [STABLE,DEATH] if status else [STABLE]
    if aid and aid["kit"]:
        op["kit"] = True
        ids.append(KIT)
        if "医疗师" in party["hero"].get("feats",[]):
            ids.append(HEALER)
    rows = [evidence(sid) for sid in ids]
    base = {"sources":[src for src,_ in rows], "evidence":[proof for _,proof in rows],
            "state":state, "world":world, "plan":{}, "outcomes":[], "recall":""}
    if status:
        patient = party[target]
        if patient.get("travel_separated") or patient.get("location",world["location"]) != world["location"]:
            return {**base,"fixed_reply":"对方在别处，你眼下无法确认其伤势。"}
        condition = {"dead":"已死亡","stable":"伤势已稳定，仍昏迷","dying":"仍在濒死，尚未稳定",
                     "alive":"已脱离濒死状态"}.get(patient.get("status"), "当前伤势待确认")
        return {**base,"fixed_reply":f"{patient['name']}{condition}，角色卡记录为 {patient['hp']}/{patient['max_hp']} HP。"}
    start = state["minutes"]
    old_rolls = len(state["rolls"])
    try:
        out = r.apply(state,[op],base["sources"],user_request=text)
    except ValueError as err:
        return {**base,"fixed_reply":str(err)}
    line = "\n".join(out)
    draft = {"observations":line,"location":world["location"],"minutes":round(state["minutes"]-start,3),
             "canonical_scene":True,"memories":[{"kind":"event","audience":"hero","topic":NAME if spell else "急救",
             "text":line,"source":"现场","witness":line}]}
    return {**base,"outcomes":out,"rolls":state["rolls"][old_rolls:],"plan":{"ops":[op],"verified":base["evidence"],
            "citations":ids,"intrinsic_time_only":True,"road_scene":draft}}
