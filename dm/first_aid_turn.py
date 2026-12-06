import re
from engine import transactions
from engine.rules_stabilizing import DEATH, HEALER, KIT, NAME, SPELL, STABLE, evidence


def checkpoint(text, state, world, recent):
    from dm import simple_cast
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
        out = transactions.apply(state,[op],base["sources"],user_request=text)
    except ValueError as err:
        return {**base,"fixed_reply":str(err)}
    line = "\n".join(out)
    draft = {"observations":line,"location":world["location"],"minutes":round(state["minutes"]-start,3),
             "canonical_scene":True,"memories":[{"kind":"event","audience":"hero","topic":NAME if spell else "急救",
             "text":line,"source":"现场","witness":line}]}
    return {**base,"outcomes":out,"rolls":state["rolls"][old_rolls:],"plan":{"ops":[op],"verified":base["evidence"],
            "citations":ids,"intrinsic_time_only":True,"road_scene":draft}}
