from engine import checks
from engine import rules_aid
from engine import rules_bardic
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_familiar
from engine import rules_forms
from engine import campaign_hooks as adventure_hooks
"""PHB 205, 216, 219, 248 and 272. Four concentration spells which modify d20 rolls."""
import re



BLESS="祝福术"; BANE="灾祸术"; GUIDANCE="神导术"; RESIST="提升抗性"
REF={BLESS:"phb:r219-0",BANE:"phb:r216-1201",GUIDANCE:"phb:r248-1145",RESIST:"phb:r272-0"}
SINGLE={GUIDANCE,RESIST}
SCHEMA="祝福术/灾祸术用 cast.targets 列出唯一实际目标；30尺内，灾祸术必须看见。神导术/提升抗性需触及自愿生物；非自身另给 willing_targets，NPC从已发生的现场对话核实。仅在目标同地、实际站位已确认时结算。祝福术可在目标的检定上用 decline_bless:true 放弃；神导术/提升抗性在真实 check 上可用 use_effect:true 或 d4:'after'（先只看骰面再决定）。不能用 effect/ruling 补设这些效果。"


def active(card,name):
    matches=[fx for fx in card.get("effects",[]) if fx.get("name")==name and "suspended_left" not in fx]
    # All four grant the same die at all ranks. The newest equally potent cast
    # is effective while both last. The insertion order also covers old saves.
    return matches[-1] if matches else None


def targets(op):
    if "targets" in op:
        values=op["targets"]
        checks.require(isinstance(values,list) and all(isinstance(t,str) and t for t in values),"需要列出真实生物")
        checks.require(not op.get("target") or values==[op["target"]],"单一目标与多人名单不一致")
    else:values=[op["target"]] if op.get("target") else []
    checks.require(values and len(values)==len(set(values)),"需要列出不同的实际法术目标")
    return values


def clear_path(state,op,origin,target,here,there):
    cover=op.get("cover","none")
    if isinstance(cover,dict):cover=cover.get(target,"none")
    path=state.get("arcane_paths",{}).get(state.get("scene_location","")+"/"+origin,{}).get(target,{})
    same=path.get("origin")==here and path.get("point")==there
    barrier=any(w.get("inches",0)>0 for w in path.get("path",{}).get("barriers",[])) if same else False

    module_cover=adventure_hooks.for_campaign(state).terrain_cover(state,origin,target)
    checks.require(cover not in ("total","全身") and module_cover not in ("total","全身") and not barrier and not checks.actor(state,target).get("unknown_barrier"),"全身掩护或实有阻隔挡住施法路径")
    return path.get("path",{}) if same else {}


def eligible(state,op,key,spell,rank):
    ids=targets(op);origin=rules_familiar.origin(key,op)
    touch=spell in SINGLE or spell=="防护善恶"
    checks.require(len(ids)<=(1 if touch else rank+2),"法术目标数量超过本次环阶")
    if spell==BANE:rules_conditions.check_hostility(state,key,ids)
    willing=op.get("willing_targets",[])
    checks.require(isinstance(willing,list) and all(t in ids for t in willing),"自愿名单须来自本次实际目标")
    here=rules_divination.where(state,origin)
    for target in ids:
        unit=checks.actor(state,target)
        reach=0
        checks.require(unit.get("status") not in {"dead","escaped"} and unit.get("presence","present")=="present","需要在场的生物")
        if state["combat"].get("active"):
            positions=state["combat"].get("positions",{})
            checks.require(target in positions and origin in positions,"目标与施法者的实际战斗站位尚未确认")
        if target!=origin:
            positions=(state["combat"].get("positions",{}) if state["combat"].get("active") else
                       state.get("scene_positions",{}).get(state.get("scene_location",""),{}))
            there=rules_divination.where(state,target)
            checks.require(here is not None and there is not None and origin in positions and target in positions,
                      "先确认目标所在场景与双方实际站位")
            reach=rules_exploration_magic.separation(here,there)
            checks.require(reach<=(5 if touch else 30),"目标在法术距离外")
            path=clear_path(state,op,origin,target,here,there)
            if spell==BANE:checks.require(path.get("visible",True),"灾祸术要求施法者能看见每一个目标")
        if spell==BANE:
            checks.require(rules_conditions.sees_unit(state,key,target,reach),"灾祸术要求施法者能看见每一个目标")
        if touch and target!=key:checks.require(target in willing,"该触及法术需要目标自愿")
    return ids


def attach(s,op,out,key,spell,rank,dc):
    ids=targets(op)
    for t in ids:
        unit=checks.actor(s,t)
        if spell==BANE:
            bonus=checks.mod(unit,"cha")+checks.proficiency(unit)*("cha" in unit.get("saves",[]))
            resistant="侏儒狡黠" in unit.get("traits",[])
            if t in s.get("enemies",{}):
                block=rules_forms.block(unit.get("species","")) if unit.get("species") else None
                if block:
                    bonus=rules_forms.printed_bonuses(block[-1])[1].get("cha",bonus)
                    resistant=resistant or bool(re.search(r"\*\*\*魔法抗性[.。]",block[-1]))
            adv=op.get("save_advantage",0)
            if isinstance(adv,dict):adv=adv.get(t,0)
            checks.integer(adv,-1,1,"豁免优势")
            saved=checks.d20(s,out,unit["name"]+" 对灾祸术魅力豁免",bonus,dc,1 if resistant else adv,actor_key=t,
                        disadvantage=resistant and adv<0,save_ability="cha",context={"spell_caster":key})[0]
            if saved:continue
        unit.setdefault("effects",[]).append({"name":spell,"source":spell,"caster_id":key,"concentration":True,
                                              "until":checks.actor(s,key)["concentration_until"]})
        out.append(f"{unit['name']}受到{spell}。")


def consume(state,key,name):
    unit=checks.actor(state,key)
    effect=active(unit,name)
    checks.require(effect,"没有该生效中的法术")
    caster=effect.get("caster_id")
    rules_effects.remove(state,key,lambda row:row is effect)
    if caster and caster in rules_effects.all_units(state) and checks.actor(state,caster).get("concentration")==name:
        rules_effects.stop_concentration(state,caster,[])
    return name,checks.dice(4)


def after_die(state,key,attack,save,context,faces,face):
    if not key or attack or (context or {}).get("passive"):return []
    name=RESIST if save else GUIDANCE
    effect=active(checks.actor(state,key),name)
    if not effect:return []
    use=rules_bardic.decision("d4",key,"save" if save else "check",faces,face)
    return [consume(state,key,name)] if use is True or use is None and effect.get("use_next") else []


def preview(state,op,out,sources):
    key=op.get("actor","hero");kind="save" if op.get("save") else "check"
    name=RESIST if op.get("save") else GUIDANCE
    checks.require(active(checks.actor(state,key),name) and not op.get("passive") and not op.get("hidden"),
              "掷后选择须有对应法术和这一次公开检定")
    pending=rules_bardic.capture_roll(state,key,kind,{**op,"d4":None,"use_effect":False},sources,"d4")
    state["spell_die_pending"]={**pending,"spell":name}
    out.append(f"{checks.actor(state,key)['name']}掷出 d20 {pending['faces']}，采用 {pending['face']}。使用{name}的 d4，还是保留？")


def answer(text,name=None):
    val=re.fullmatch(r"(?:我|同伴)?(?:选择)?(使用|用|加上|消耗|保留|不用|不使用)(?:这次的|这枚|这个)?(神导术|提升抗性)?(?:的)?(?:d4|加骰)?[。！!]?",text.strip(),re.I)
    if val and (not val[2] or not name or val[2]==name):return val[1] in {"使用","用","加上","消耗"}


def evidence(name):
    from books import library
    if name in rules_tactical_cantrips.REF:
        source=library.read(rules_tactical_cantrips.REF[name])
        quote=source["text"].partition("1 轮\n")[2]
        quote=re.sub(r"\n\d+\s*$","",quote).strip()
        return source,{"id":source["id"],"title":source["title"],"quote":quote}
    if name==rules_aid.NAME:
        source=library.read(rules_aid.REF)
        return source,{"id":source["id"],"title":source["title"],"quote":source["text"][source["text"].index("你的法术"):]}
    source=library.read(REF[name])
    quote=source["text"].partition("至多 1 分钟")[2].strip()
    return source,{"id":source["id"],"title":source["title"],"quote":quote}


def accurate_risk(text,names):
    """Keep physical risks. Substitute only clauses attributing advantage to a d4 spell."""
    if not isinstance(text,str):return text
    parts=re.split(r"([；;。！？!?\n])",text)
    descriptions={BANE:"受灾祸术影响时，攻击检定与豁免检定各减去 1d4",BLESS:"受祝福术影响时，可为攻击检定或豁免检定加上 1d4",
                  GUIDANCE:"可用神导术为一次属性检定加上 1d4",RESIST:"可用提升抗性为一次豁免检定加上 1d4"}
    for i,part in enumerate(parts):
        for name in names:
            if name not in REF or name not in part:continue
            attribution=(rf"(?:因(?:为)?|由于|受(?:到)?){name}(?:的)?(?:影响)?[^；。]{{0,22}}?"
                         rf"(?:具有|获得|带有?|造成|受到|为|赋予|取得|处于|陷入)(?:了)?(?:优势|劣势)|"
                         rf"{name}(?:将|会|直接)?(?:令|让|使|给予|赋予|造成|带来)[^；。]{{0,18}}?(?:优势|劣势)")
            if not re.search(r"(?:不|没)(?:会|是|具有|获得|造成|带有?|赋予).{0,3}(?:优势|劣势)",part):
                part=re.sub(attribution,descriptions[name],part)
        parts[i]=part
    return "".join(parts)


def cite(rolls,plan,sources,pending=None):
    names={item[0] for row in rolls if not row.get("hidden") for item in row.get("extra",[])
           if isinstance(item,(tuple,list)) and len(item)==2 and isinstance(item[0],str) and (item[0] in REF or item[0]==rules_tactical_cantrips.STRIKE)}
    if pending:names.add(pending["spell"])
    if names and plan.get("risk"):plan["risk"]=accurate_risk(plan["risk"],names)
    for name in sorted(names):
        hit,proof=evidence(name)
        if not any(h["id"]==hit["id"] for h in sources):sources.append(hit)
        if hit["id"] not in plan.setdefault("citations",[]):plan["citations"].append(hit["id"])
        if proof not in plan.setdefault("verified",[]):plan["verified"].append(proof)


def reserve(state,op,out):
    key=op.get("actor","hero");name=op.get("spell")
    checks.require(key in state["party"] and name in SINGLE,"只可预留下个实际属性检定或豁免的一次性法术加骰")
    fx=active(checks.actor(state,key),name)
    checks.require(fx,"受术者当前没有生效中的"+name)
    if op.get("use") is False:fx.pop("use_next",None)
    else:fx["use_next"]=True
    out.append(checks.actor(state,key)["name"]+("已预留" if op.get("use") is not False else "已取消预留")+name+
               ("，用于下一次属性检定。" if name==GUIDANCE else "，用于下一次豁免检定。"))


def decide(state,op,out,sources):
    pending=state.get("spell_die_pending")
    checks.require(pending and type(op.get("use")) is bool,"没有待定的法术加骰或缺少选择")
    state.pop("spell_die_pending")
    rules_bardic.resume_roll(state,pending,op["use"],sources,out)


def guard(state,ops,request):
    rewritten=[]
    for op in ops:
        kind=op.get("op")
        if kind=="end_concentration" and op.get("expected_spell") in REF:
            checks.require(checks.actor(state,op.get("actor","hero")).get("concentration")==op["expected_spell"],
                      "目前没有专注于"+op["expected_spell"])
        if kind=="spell_die_reserve" and request is not None:
            parsed=parse(request,state,[])
            checks.require(parsed and parsed[0]==op,"预留一次性法术加骰须由受术者明确决定")
        if kind=="check" and isinstance(request,str):
            name=RESIST if op.get("save") else GUIDANCE
            if name in request and active(checks.actor(state,op.get("actor","hero")),name):
                if re.search(r"(?:骰面|掷骰|掷完|掷出|d20|投骰|掷完骰).{0,14}(?:再决定|再选|后决定)|先看.{0,8}骰",request,re.I):
                    op={**op,"d4":"after","use_effect":False}
            if BLESS in request and re.search(r"(?:不用|不使用|放弃)(?:这次的|这次)?祝福术",request):
                op={**op,"decline_bless":True}
        if kind in {"ruling","effect","book_binding","book_progress"} and (
                op.get("name") in REF or op.get("source") in REF.values()):
            raise ValueError("这些法术的效果要由真实施法、受术者检定与专注结算")
        if kind=="check" and (op.get("d4")=="after" or op.get("use_effect") is True):
            name=RESIST if op.get("save") else GUIDANCE
            if op.get("d4")=="after":
                checks.require(len(ops)==1 and not op.get("use_effect"),"待决的公开检定请单独结算")
            if request is not None and active(checks.actor(state,op.get("actor","hero")),name):
                checks.require((name in request or "d4" in request.lower()) and not re.search(r"(?:不用|保留|不使用).{0,4}(?:神导术|提升抗性|d4)",request,re.I),
                          "一次性法术加骰由受术者决定")
        rewritten.append(op)
    return rewritten


def aliases(state,recent):
    visible=" ".join(m.get("text","") for m in recent if m.get("role")=="assistant")
    result={}
    for key,card in rules_effects.all_units(state).items():
        if key not in state["party"] and (card.get("concealed") or not (
            key in (state["combat"].get("actors",[]) if state["combat"].get("active") else []) or card["name"] in visible)):continue
        for alias in {card["name"],*(["我","主角"] if key=="hero" else ["同伴"] if key=="companion" else [])}:
            result[alias]=key if alias not in result else None
    return result


def parse(text,state,recent):
    words=text.strip(" 。！!")
    if not words:return None
    known=aliases(state,recent)
    if tactical:=rules_tactical_cantrips.declaration(words,known):return tactical
    noun="(?:"+"|".join(sorted(map(re.escape,known),key=len,reverse=True))+")"
    actor=rf"(?:(?:让)?(?P<actor>{noun})(?:「(?P<label>[^」]+)」)?)?"
    reserved=re.fullmatch(actor+r"(?:在)?(?:下次|下一次)(?P<roll>属性检定|豁免检定|豁免)(?:时)?(?P<use>使用|不用)(?P<name>神导术|提升抗性)(?:的?d4)?",words,re.I)
    if reserved:
        key=known.get(reserved["actor"] or "我");name=reserved["name"]
        if key not in state["party"] or (reserved["label"] and reserved["label"]!=state["party"][key]["name"]):return None
        if (name==GUIDANCE)!=(reserved["roll"]=="属性检定"):return None
        return {"op":"spell_die_reserve","spell":name,"actor":key,"use":reserved["use"]=="使用"},name
    # Only route complete declarations. Creative or conditional clauses stay with the DM.
    names="(?:"+"|".join(REF)+")"
    end=re.fullmatch(actor+rf"(?:主动)?结束(?:对)?[「《]?(?P<name>{names})[」》]?的?专注",words)
    rank=r"(?:用|以)?(?:(?P<rank>[一二三四五六七八九1-9])环(?:法术位)?)?"
    target=rf"(?P<targets>(?:自己|{noun})(?:(?:以及|和|、|与)(?:自己|{noun}))*)"
    cast_names="(?:"+ "|".join((*REF,rules_aid.NAME,*rules_tactical_cantrips.REF)) +")"
    cast=(re.fullmatch(actor+rank+r"(?:给|对|向)"+target+rf"(?:施放|施展|使用)(?P<name>{cast_names})",words) or
          re.fullmatch(actor+rank+rf"(?:施放|施展)(?P<name>{cast_names})[，,]?(?:给|对|指定|目标是)"+target,words))
    m=end or cast
    if not m:return None
    key=known.get(m["actor"] or "我")
    if key not in state["party"] or (m["label"] and m["label"]!=state["party"][key]["name"]):return None
    if end:
        return {"op":"end_concentration","actor":key,"expected_spell":m["name"]},m["name"]
    ids=[key if t=="自己" else known.get(t) for t in re.split(r"以及|和|、|与",m["targets"])]
    if not all(ids):return None
    name=m["name"]
    if name in SINGLE and ids!=[key]:return None
    op={"op":"cast","actor":key,"spell":name,"targets":ids}
    if len(ids)==1:op["target"]=ids[0]
    if val:=m["rank"]:op["rank"]=int(val) if val.isdigit() else 1+"一二三四五六七八九".index(val)
    return op,name


def checkpoint(text,state,world,recent):
    pending=state.get("spell_die_pending")
    if pending:
        name=pending["spell"];use=answer(text,name);op={"op":"spell_die_decision","use":use}
    else:
        if not any(n in text for n in (*REF,rules_aid.NAME,*rules_tactical_cantrips.REF)):return None
        local=[{"role":"assistant","text":m["text"]} for m in world.get("memories",[]) if m.get("visible")
               and m.get("epoch")==world.get("epoch") and m.get("source")=="本次亲历 · "+world["location"]]
        action=parse(text,state,[*local,*recent])
        if not action:return None
        op,name=action
        if (op["op"]=="cast" and name in {BANE,rules_tactical_cantrips.STRIKE} and not state["combat"].get("active")
                and any(t in state["enemies"] for t in targets(op))):return None
    hit,citation=evidence(name);proof=[citation]
    base={"sources":[hit],"state":state,"plan":{},"recall":"","outcomes":[]}
    if name==rules_aid.NAME and any(rules_aid.winner(checks.actor(state,k)) for k in op.get("targets",[])):
        from books import library
        stacking=library.read(rules_aid.STACKING)
        base["sources"].append(stacking)
        proof.append({"id":stacking["id"],"title":stacking["title"],"quote":stacking["text"].split("例如")[0].strip()})
    if pending and use is None:
        return {**base,"world":world,"evidence":proof,"fixed_reply":f"这次 d20 已掷出 {pending['face']}。请回复「使用{name}」或「保留{name}」。"}
    n=len(state["rolls"]);start=state["minutes"]
    try:out=transactions.apply(state,[op],[hit],user_request=text)
    except ValueError as exc:
        return {**base,"world":world,"evidence":proof,"fixed_reply":str(exc)+"。"}
    if pending and pending.get("scene"):
        from books import library
        scene=pending["scene"]
        sources=[h for ref in scene["sources"] if (h:=library.read(ref))]
        plan={**scene["plan"],"ops":[pending["action_op"]]}
        plan["settled_spell_die"]=True
        plan["guidance"]="受术者已经"+("使用" if use else "保留")+pending["spell"]+"的 d4。按已生成的检定总值继续原来行动，说明角色实际获知的结果。"
        plan["requested_check_results"]=[{"success":row["success"],"hidden":False,"reason":row.get("check_reason","")}
                                         for row in state["rolls"][n:] if not row.get("hidden") and isinstance(row.get("success"),bool)]
        cite(state["rolls"][n:],plan,sources,pending)
        return {**base,"sources":sources,"recall":scene.get("recall",""),"route_hint":scene.get("route_hint","沿用"),
                "bardic_original":scene["input"],"plan":plan,"outcomes":out,"rolls":state["rolls"][n:]}
    message="\n".join(out)
    draft={"observations":message,"location":world["location"],"minutes":round(state["minutes"]-start,2),
           "canonical_scene":True,"memories":[]}
    return {**base,"outcomes":out,"rolls":state["rolls"][n:],"plan":{"ops":[op],"road_scene":draft,"intrinsic_time_only":True,"citations":[v["id"] for v in proof],"verified":proof}}


def sheet(state,key):
    c=state["party"][key];active_spell=c.get("concentration")
    benefits=[]
    for name in REF:
        same=[e for e in c.get("effects",[]) if e.get("name")==name]
        if not same:continue
        chosen=active(c,name)
        for fx in same:
            caster=state["party"].get(fx.get("caster_id"),{})
            benefits.append({"spell":name,"caster":caster.get("name","其他施法者"),"applied":fx is chosen,
                             "until":fx.get("until"),"reserved":bool(fx.get("use_next")),"source":REF[name]})
    recipients=[p["name"] for p in state["party"].values() if any(e.get("name")==active_spell and e.get("caster_id")==key
                for e in p.get("effects",[]))] if active_spell in REF else []
    return {"spell_dice":{"benefits":benefits,"party_targets":recipients}} if benefits or recipients else {}


def bind_rule_extensions(
    *, rules_tactical_cantrips_provider, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global rules_tactical_cantrips, transactions
    rules_tactical_cantrips = rules_tactical_cantrips_provider
    transactions = transactions_provider
