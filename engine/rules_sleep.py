"""Sleep, PHB p276. Resolve one pool against every eligible creature in the area."""
from engine import rules_effects
from engine import checks
from engine import rules_conditions
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_spell_hits
from functools import lru_cache
from itertools import groupby
import re

from books import library


NAME="睡眠术"
REF="phb:r276-1177"
SUMMARY="90尺内选点，20尺内按当前HP升序分配5d8（每升一环+2d8）。一分内昏迷，可被伤害或他人花动作摇醒。"
SCHEMA="""睡眠术使用 cast.spell:'睡眠术' 并选 point（实际场景坐标，单位尺），或 center（以已定位生物的当前位置为落点，如 hero）。不填写 target/targets、任何排除名单、HP或骰值。生物名单含同伴、自身、旁观者，由引擎依当时位置与卡片计算。玩家坚持保全某人时，先确认可行落点。没有明确落点时询问玩家；不替其移动位置或虚设旁观者。摇醒或拍醒睡眠术造成的昏迷用 {op:'wake_sleep',actor:'hero',target:'companion'}，需要另一个能行动的人在触及范围内花一个动作，不另填伤害、advance、effect 或 ruling。"""
SCHEMA+=" 现用尺坐标是一维的。若现场有多层空间、实墙或完全掩护且会改变作用区域，先依现场原文确认；无法用已登记的位置表达时先说明并请玩家选择可核实的落点。"
WAKE=re.compile(r"摇醒|拍醒|打醒|推醒|唤醒|摇[^，。！？]{0,8}(?:叫醒|弄醒)|摇晃.{0,8}(?:叫醒|唤醒)")


def guard(ops):
    for op in ops:
        if op.get("op") in {"effect","book_binding","book_progress","ruling"}:
            checks.require(op.get("source") not in (NAME,REF),"睡眠术须按实际区域施法，或由他人花动作唤醒。")


def is_sleep(fx):
    return fx.get("name")=="昏迷" and fx.get("ref")==REF


def sleeping(card):
    return any(is_sleep(fx) for fx in card.get("effects",[]))


def wake_request(state,text):
    return bool(WAKE.search(text)) and any(sleeping(c) for c in rules_effects.all_units(state).values())


def wait_scene(ctx,plan,state):
    """Narrate a simple one-minute vigil. An additional action or uncertainty stays with the DM."""
    before=ctx.get("权威角色与战局",{})
    if before.get("combat",{}).get("active"):return None
    if any(op.get("op")!="advance" or op.get("minutes")!=1 for op in plan.get("ops",[])):return None
    here=ctx.get("当前地点",state.get("scene_location",""))
    sleepers={k:c for k,c in rules_effects.all_units(before).items() if sleeping(c) and not c.get("concealed") and present(before,c)}
    if not sleepers:return None
    names="|".join([*(re.escape(c["name"]) for c in sleepers.values()),"他","她","它","他们","她们","它们","大家","同伴"])
    watch=rf"(?:(?:我|我们)?(?:就|先|只)?(?:在原地|原地)?(?:安静地?|静静地?|耐心地?)?(?:等待|等候|等|待)(?:上|满|足|整整)?(?:一|1)分钟)[，,。\s]*(?:(?:等|等到|直到|看着)(?:{names})(?:自然|自己|自行)?(?:醒来|苏醒))?[。！!\s]*"
    if not re.fullmatch(watch,ctx.get("输入","").strip()):return None
    until=before.get("minutes",0)+1
    lines=["你在原地等了一分钟。"]
    for c in sleepers.values():
        if all(fx["until"]<=until+1e-8 for fx in c["effects"] if is_sleep(fx)):
            other="昏迷" in c.get("conditions",[]) or any(f.get("name")=="昏迷" and not is_sleep(f) and f.get("until",float("inf"))>until for f in [*c.get("effects",[]),*c.get("condition_sources",[])])
            line=f"{c['name']}身上的睡眠术到期。"
            if not other and c.get("status")=="alive":
                line+=f"{c['name']}睁开眼睛"+("，仍倒在原地。" if "倒地" in c.get("conditions",[]) else "。")
            lines.append(line)
    return {"observations":"".join(lines),"minutes":1,"location":here,"memories":[],"canonical_scene":True}


def references(state,text):
    if NAME not in text and not wake_request(state,text):return []
    refs=[REF]
    if NAME in text:
        feats={"无我狂暴":"phb:r49-1135","奉献灵光":"phb:r86-1500","斗转星移":"phb:r109-312"}
        for c in state.get("party",{}).values():
            if "精类血统" in c.get("traits",[]):
                refs.append("phb:p39" if c.get("race")=="半精灵" else "phb:r23-1169")
            refs.extend(feats[f] for fs in c.get("subclass_features",{}).values() for f in fs if f in feats)
    return [h for sid in dict.fromkeys(refs) if (h:=library.read(sid))]


def present(state,c):
    here=state.get("scene_location","")
    return (c.get("status") not in {"dead","escaped"} and
            not (c.get("travel_separated") and c.get("travel_location")!=here) and
            c.get("location",here)==here)


def position(state,key):
    c=checks.actor(state,key)
    if not present(state,c):return None
    local=state.get("scene_positions",{}).get(state.get("scene_location",""),{})
    combat=state.get("combat") or {}
    if combat.get("active") and key in combat.get("positions",{}):return combat["positions"][key]
    return local.get(key,0 if key=="hero" else None)


@lru_cache(maxsize=512)
def sleep_trait(source):
    ref=library.statblock_id(source)
    if not ref:return False
    h=library.read(ref) or {}
    return bool(re.search(r"魔法(?:效应)?(?:也)?(?:无法|不能)[^。\n]{0,24}(?:入睡|睡眠)|不会因魔法[^。\n]{0,22}(?:入睡|睡眠)",h.get("text","")))


def exempt(card):
    if "昏迷" in rules_conditions.all_names(card):return True
    if {"精类血统","妖精血统"}.intersection(card.get("traits",[])):return True
    if rules_spell_hits.immunity(card,"魅惑") or rules_spell_hits.immunity(card,"昏迷"):return True
    if not rules_forms.active(card) or rules_forms.wild(card):
        features={f for fs in card.get("subclass_features",{}).values() for f in fs}
        if "斗转星移" in features or "无我狂暴" in features and "狂暴" in rules_conditions.all_names(card):return True
    if rules_spell_hits.current_creature_type(card) in {"不死生物","不死","亡灵"}:return True
    return bool(card.get("species") and sleep_trait(card.get("source","")))


def devotion(state,target):
    if not rules_feat_support.friendly(state,target):return False
    for key,c in state["party"].items():
        if "奉献灵光" not in c.get("subclass_features",{}).get("圣武士",[]):continue
        if rules_forms.active(c) and not rules_forms.wild(c):continue
        if not present(state,c) or "昏迷" in rules_conditions.all_names(c):continue
        if key==target:return True
        a,b=position(state,key),position(state,target)
        checks.require(a is not None and b is not None,"需要确认奉献灵光与友方生物的位置，才能判断魅惑免疫。")
        if rules_exploration_magic.separation(a,b)<=(30 if c.get("class_levels",{}).get("圣武士",0)>=18 else 10):return True
    return False


def protect_allies(text,state,op):
    """Honor a player's explicit condition that casting must spare a particular ally."""
    if not text:return
    protected=[]
    for k,card in state.get("party",{}).items():
        names=[re.escape(card["name"])]
        if k!=op.get("actor","hero"):names+=["同伴","队友","伙伴","友军"]
        target="(?:"+"|".join(names)+")"
        if re.search(r"(?:不(?:能|要|得|可)|绝不|避免|务必避开).{0,4}(?:影响|误伤|波及|伤及|弄睡|催眠)?"+target+
                     "|"+target+r".{0,4}(?:必须|务必|一定要)保持清醒",text):protected.append(k)
    if not protected:return
    center=position(state,op["center"]) if "center" in op else op.get("point")
    for k in protected:
        u=checks.actor(state,k)
        if not present(state,u) or exempt(u) or devotion(state,k):continue
        p=position(state,k)
        checks.require(center is not None and p is not None and rules_exploration_magic.separation(p,center)>20,
                  "按指定落点，无法保证同伴不被催眠。请先换一个能避开同伴的落点，或确认接受波及的风险。")


def cast(state,op,out,key,rank):
    checks.require(not ({"targets","target","exclude","excluded","include","immune","pool","faces","roll","except","safe_targets"} & op.keys()),
              "睡眠术只能选落点，不能指定受影响者、排除同伴或自行填写骰值。")
    checks.require(("center" in op)!=("point" in op),"请指明睡眠术的一个落点或已定位的中心生物。")
    origin=position(state,key)
    center=position(state,op["center"]) if "center" in op else rules_exploration_magic.location_point(op["point"])
    checks.require(origin is not None and center is not None,"施法者和睡眠术落点都需要已确认的位置。")
    checks.require(rules_exploration_magic.separation(origin,center)<=90,"睡眠术的落点超出了90尺施法距离。")
    available=[]
    for target,card in rules_effects.all_units(state).items():
        if not present(state,card) or exempt(card):continue
        p=position(state,target)
        checks.require(p is not None,"此处仍有生物的位置未确认，需要先确定它是否在落点20尺以内。")
        if rules_exploration_magic.separation(center,p)<=20 and not devotion(state,target):available.append((card["hp"],target))
    expr=f"{5+2*(rank-1)}d8"
    remaining,faces=checks.roll_expr(expr)
    checks.record(state,out,f"睡眠术生命值池：{expr} {faces} = {remaining}。",faces,
             spell_sleep_pool=True,rank=rank,total=remaining)
    touched=False
    for hp,group in groupby(sorted(available),key=lambda x:x[0]):
        if hp>remaining:break
        tied=[target for _,target in group]
        count=len(tied) if hp==0 else min(len(tied),remaining//hp)
        draw_lots=count<len(tied)
        for _ in range(count):
            # The text gives no order for equal HP. Draw lots only when the tie changes the outcome.
            index=checks.dice(len(tied))-1 if draw_lots and len(tied)>1 else 0
            target=tied.pop(index)
            card=checks.actor(state,target)
            visible=not card.get("concealed")
            rules_conditions.apply_condition(state,target,"昏迷",{"source":NAME,"origin":key,"minutes":1},out if visible else [])
            effect=next(fx for fx in reversed(card["effects"]) if fx.get("name")=="昏迷" and fx.get("source")==NAME and fx.get("caster_id")==key)
            effect["ref"]=REF
            if visible:
                out.append(f"{card['name']}因睡眠术陷入昏迷，至多持续1分钟。")
                touched=True
            remaining-=hp
    if not touched:out.append("未见生物受睡眠术影响而睡去。")


def remove(state,target,out):
    card=checks.actor(state,target)
    if sleeping(card):
        rules_effects.remove(state,target,is_sleep)
        if not card.get("concealed"):out.append(f"{card['name']}身上的睡眠术解除。")


def wake(state,op,out):
    key=op.get("actor","hero");target=op.get("target")
    checks.require(key!=target,"无法自己把自己摇醒。")
    checks.require(sleeping(checks.actor(state,target)),"该生物没有睡眠术造成的昏迷。")
    a,b=position(state,key),position(state,target)
    checks.require(a is not None and b is not None and rules_exploration_magic.separation(a,b)<=5,"摇醒睡眠者需要在场并伸手可及（5尺）。")
    initiative.spend(state,key,"action")
    remove(state,target,out)
    card=checks.actor(state,target)
    if not card.get("concealed"):
        other="昏迷" in rules_conditions.all_names(card)
        out.append(f"{checks.actor(state,key)['name']}轻摇了{card['name']}的肩膀。"+("另一重昏迷仍在持续。" if other else
                   f"{card['name']}睁开眼睛"+("，仍倒在原地。" if "倒地" in rules_conditions.all_names(card) else "。")))
    if not state["combat"].get("active"):initiative.clock(state,0.1)


def bind_rule_extensions(
    *, initiative_provider, rules_feat_support_provider,
):
    """Install domain providers during engine initialization."""
    global initiative, rules_feat_support
    initiative = initiative_provider
    rules_feat_support = rules_feat_support_provider
