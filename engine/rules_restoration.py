"""PHB pp.255/270. Touch-based restoration and damage resistance."""
from engine import checks
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_hex
from engine import rules_vigor
import re
LESSER="次级复原术"
POISON="防护毒素"
ENERGY="防护能量伤害"
GREATER="高等复原术"
REF={LESSER:"phb:r255-379",POISON:"phb:r270-916",ENERGY:"phb:r270-501"}
ALL_REF={**REF,GREATER:"phb:r246-1398"}
CURABLE=("目盲","耳聋","麻痹","中毒")
ELEMENTS=("强酸","冷冻","火焰","闪电","雷鸣")
SUMMARY={
    GREATER:"消耗至少100金币的钻石粉，移除一项魅惑、石化、诅咒、属性或生命上限减损，或降低一级力竭。",
    LESSER:"接触一个生物，立即结束其一项现有疾病或目盲、耳聋、麻痹、中毒中的一种。",
    POISON:"接触一名生物；中毒时只中和一种毒素，多毒选择已知的一种或随机。之后一小时对抗中毒的豁免有优势，毒素伤害减半。",
    ENERGY:"接触一个自愿生物，选择强酸、冷冻、火焰、闪电、雷鸣之一；所选伤害抗性最多一小时，随专注中断解除。",
}
CONTRACTS = {
    '次级复原术': '次级复原术 cast.target=角色ID，cure=目盲/耳聋/麻痹/中毒 或 disease=实际病名，二选一；有多个选项交还玩家。',
    '高等复原术': '高等复原术以 cast.target 指定目标，cast.cure 指定要解除的一项现有效果（如石化）或力竭。cast.item 填背包中价值至少100gp的钻石粉名称；仅有一种合格材料时可省略。',
    '防护毒素': '防护毒素 cast.target=角色ID；多毒默认引擎随机，只可用 poison 指明角色亲历已知的一种。',
    '防护能量伤害': '防护能量伤害 cast.target=一个自愿生物，element=强酸/冷冻/火焰/闪电/雷鸣之一；除本人外 willing_targets=[该角色ID]。',
}
CONTRACTS = {name: guide + "这些法术统一由cast施加和维护，不另写ruling、effect、book_binding。针对中毒状况的豁免用 check.save:true,against_condition:'中毒'。" for name, guide in CONTRACTS.items()}
SCHEMA = "".join(CONTRACTS.values())


def _sources(card,kind):
    """Keep recorded diseases or poisons separate, including anonymous legacy instances."""
    label="疾病" if kind=="disease" else "中毒"
    groups={}
    for field in ("conditions","condition_sources","effects"):
        for i,item in enumerate(card.get(field,())):
            row={"name":item} if isinstance(item,str) else item
            if "suspended_left" in row or row.get("ailment")!=kind and row["name"]!=label:continue
            source=row.get("source");origin=row.get("caster_id")
            # Two different diseases can cite the same page and carrier.
            key=(row["name"],source,origin) if source or origin else (field,i)
            groups.setdefault(key,[]).append((field,i,row))
    return list(groups.values())


def _clear_source(state,target,group):
    card=checks.actor(state,target)
    for field in ("conditions","condition_sources","effects"):
        indices={i for f,i,_ in group if field==f}
        if not indices:continue
        if field=="effects":
            chosen={id(card[field][i]) for i in indices}
            rules_effects.remove(state,target,lambda row:id(row) in chosen)
        else:card[field]=[v for i,v in enumerate(card[field]) if i not in indices]
    rules_conditions.sync_ailments(card,state["minutes"])


def _matches(group,choice):
    if isinstance(choice,str):
        return any(choice in (row["name"],row.get("source")) for _,_,row in group)
    if not isinstance(choice,dict) or not choice or set(choice)-{"name","source","origin"}:return False
    return any(all(v==row.get("caster_id" if k=="origin" else k) for k,v in choice.items()) for _,_,row in group)


def _select(groups,choice):
    matches=[group for group in groups if _matches(group,choice)]
    checks.require(len(matches)==1,"请指明现有的一种病症或毒素；同名时需给出实际来源。")
    return matches[0]


def _restore(state,target,op,out):
    card=checks.actor(state,target)
    names=rules_conditions.all_names(card)
    present=set(CURABLE)&names
    diseases=_sources(card,"disease") if "石化" not in names else []
    choice,disease=op.get("cure"),op.get("disease")
    checks.require(not(choice and disease),"次级复原术一次只结束一种状态或一种疾病。")
    if choice is not None:
        checks.require(isinstance(choice,str) and choice in CURABLE and choice in present,"请指定目标身上实际存在的目盲、耳聋、麻痹或中毒。")
    if disease is not None:
        picked=_select(diseases,disease)
    elif choice is None:
        checks.require(len(present)+len(diseases)<=1,"目标有多项可治疗的状况，请选择本次要处理的一项。")
        if not present and not diseases:
            out.append(f"{card['name']}当前没有该法术可解除的状态或疾病。");return
        if present:choice=next(iter(present))
        else:picked=diseases[0]
    if choice:
        rules_conditions.clear(state,target,choice,{},out)
        out.append(f"{card['name']}的{choice}状态结束。")
    else:
        _clear_source(state,target,picked)
        out.append(f"{card['name']}所患的一项疾病结束。")


def greater_restore(state,target,op,out):
    c=checks.actor(state,target)
    choices=set(rules_conditions.all_names(c))&{"石化","魅惑"}
    if rules_conditions.fatigue(c):choices.add("力竭")
    curses=rules_hex.owners(state,target)
    effects={e["name"]:e for e in c.get("effects",[]) if e.get("curse") or e.get("ability_reduction") or e.get("max_hp_reduction")}
    choices.update(effects)
    if curses:choices.add("脆弱诅咒")
    cure=op.get("cure") or (next(iter(choices)) if len(choices)==1 else None)
    checks.require(cure in choices,"请选择目标现有的一项可复原效果")
    if cure=="脆弱诅咒":
        owner=op.get("origin") or (curses[0] if len(curses)==1 else None)
        checks.require(owner in curses,"请指定要结束的诅咒来源")
        rules_effects.stop_concentration(state,owner,out)
    elif cure in effects:
        fx=effects[cure]
        for stat,loss in fx.get("ability_reduction",{}).items():c["abilities"][stat]+=loss
        c["max_hp"]+=fx.get("max_hp_reduction",0)
        rules_effects.remove(state,target,lambda e:e is fx)
    else:rules_conditions.clear(state,target,cure,{},out)
    out.append(c["name"]+"的"+cure+"得到复原。")

def resistances(card):
    latest={}
    for fx in card.get("effects",()):
        if fx.get("ref") in (REF[POISON],REF[ENERGY]) and "ward_element" in fx:
            latest[fx["name"]]=fx["ward_element"]
    return set(latest.values())


def protects_poison_save(card,context):
    return context.get("against_condition")=="中毒" and any(fx.get("ref")==REF[POISON] for fx in card.get("effects",()))


def verify(state,op,request,scene):
    """Verify information held by the caster before allowing a specific choice among poisons."""
    if op.get("spell")==ENERGY and request is not None:
        rules_vigor.verify_willing(state,op,request,scene,spell=ENERGY)
    if op.get("spell")!=POISON or not op.get("poison"):return
    target=op.get("target")
    if not target:return
    card=checks.actor(state,target);groups=_sources(card,"poison")
    if len(groups)<=1:return
    chosen=_select(groups,op["poison"])
    distinct={value for _,_,row in chosen for value in (row.get("source"),row["name"]) if value and value!="中毒"}
    # Source identifiers from the rule engine alone are not player knowledge.
    public=[(scene or {}).get("last_scene",""),*(scene or {}).get("witnessed_transfers",[])]
    statements=[line for text in public for line in re.split(r"[。；！？\n]",text) if
                (card["name"] in line or target==op.get("actor","hero") and "你" in line)
                and not re.search(r"没有|未中|没中|不含|并非|不是|尚未|是否|可能|疑似|怀疑|猜测|据说|难道",line)]
    checks.require(any(word in line and re.search(r"辨认|鉴别|确认|查出|中(?:的|了|过|着)|身上.{0,5}(?:有|残留)|所受",line)
                  for line in statements for word in distinct),"未见施法者了解这项毒素的公开依据；可让法术随机中和一种。")


def cast(state,op,out,caster,spell,shared=None):
    target=op.get("target")
    checks.require(isinstance(target,str) and target and "targets" not in op,"此法术须触碰一个具体生物。")
    checks.require(not set(op)&{"damage","heal","condition","resistance","immunity","duration","minutes","amount","temp_hp"},
              "法术效果须按书中的对象、类型与时限结算。")
    choices=set(op)&{"element","poison","disease","cure"}
    checks.require(choices<={GREATER:{"cure"},ENERGY:{"element"},POISON:{"poison"},LESSER:{"disease","cure"}}[spell],
              "该选项不属于这项法术。")
    subject=checks.actor(state,target)
    checks.require(subject.get("status") not in ("dead","escaped"),"须为在场的生物。")
    if caster!=target:
        a,b=rules_divination.where(state,rules_familiar.origin(caster,op)),rules_divination.where(state,target)
        checks.require(a is not None and b is not None and rules_exploration_magic.separation(a,b)<=5,"须确认目标与施法者在同一地点且接触可及。")
    recipients=[target]+([shared] if shared and op.get("share") is True else [])
    for who in recipients:
        card=checks.actor(state,who)
        if spell==GREATER:
            greater_restore(state,who,op,out);continue
        if spell==LESSER:
            _restore(state,who,op,out);continue
        source=checks.actor(state,caster)
        if spell==ENERGY:
            element=op.get("element")
            checks.require(isinstance(element,str) and element in ELEMENTS,"请选择强酸、冷冻、火焰、闪电、雷鸣中的一种。")
            willing=checks.names(op.get("willing_targets",[]),"自愿目标")
            checks.require(set(willing)<=set(recipients) and op.get("willing") is not False and (who==caster or who in willing)
                      and "昏迷" not in rules_conditions.all_names(card),"这一生物须自愿接受防护能量伤害。")
            fx={"concentration":True,"until":source["concentration_until"]}
        else:
            element="毒素"
            groups=_sources(card,"poison")
            if "中毒" in rules_conditions.all_names(card) and groups:
                if op.get("poison"):picked=_select(groups,op["poison"])
                else:picked=groups[0] if len(groups)==1 else groups[checks.dice(len(groups))-1]
                _clear_source(state,who,picked)
                out.append(f"中和了{card['name']}身上的一种毒素。")
            fx={"until":state["minutes"]+60}
        card.setdefault("effects",[]).append({**fx,"name":spell,"source":spell,"ref":REF[spell],"caster_id":caster,"ward_element":element})
        out.append(f"{card['name']}获得{element}伤害抗性，"+("并对抗中毒的豁免具有优势（一小时）。" if spell==POISON else "最多一小时，须维持专注。"))


def bind_rule_extensions(
    *, rules_familiar_provider,
):
    """Install domain providers during engine initialization."""
    global rules_familiar
    rules_familiar = rules_familiar_provider
