"""PHB 47–49. Rage uses its owner's turns, actual hostility and suffered damage."""
from engine import checks
from engine import rules_charm
from engine import rules_conditions
from engine import rules_effects
from engine import rules_feat_support
from engine import rules_forms
from engine import rules_parry
import re

from books import library

NAME = "狂暴"
TABLE = "phb:r47-0"
REF = "phb:r48-109"
PERSISTENT = "phb:r49-590"
RELENTLESS = "phb:r49-420"
SCHEMA = " 狂暴用feature(name:狂暴)，自愿结束用同一feature加mode:end，均耗自己附赠动作。攻击、受伤、抗性、力量检定/豁免和时限自动结算，不另扣资源或附加effect。"


def level(card):
    return card.get("class_levels", {}).get("野蛮人", card.get("level", 0) if card.get("class")=="野蛮人" else 0)


def active(card):
    return next((e for e in card.get("effects", []) if e.get("name")==NAME and "suspended_left" not in e), None)


def benefits(card):
    from engine import rules_build
    return bool(active(card) and rules_build.armor_category(card.get("armor"))!="重甲")


def damage_bonus(card):
    n = level(card)
    return 2 + int(n>=9) + int(n>=16) if n else 0


def may_ask(state,ops):
    # A single batch can start a rage and damage the same character.
    eligible={key for key,card in state.get("party",{}).items() if level(card)>=11}
    return any(active(state["party"][k]) for k in eligible) or isinstance(ops,list) and any(
        isinstance(o,dict) and o.get("actor","hero") in eligible and o.get("name")==NAME and
        o.get("op") in {"resource","feature"} for o in ops)


def answer(text):
    line=re.sub(r"[。！!,，\s]","",text or "")
    if line in {"好","好的","是","是的","用","发动","试试","我试试","掷吧","掷骰吧"}:return True
    if line in {"不","否","算了","这次算了","不了"}:return False
    if re.fullmatch(r"(?:我|这次|选择|决定)*(?:不使用|不用|放弃|不进行|不掷)(?:这次)?(?:坚韧狂暴|体质豁免)?",line):return False
    if re.fullmatch(r"(?:我|这次|选择|决定)*(?:发动|使用|用|进行|接受|尝试|掷)?(?:坚韧狂暴|这次体质豁免)(?:的体质豁免)?",line):return True
    return None


def prompt(state,pending):
    card=state["party"][pending["question"]["actor"]]
    return f"{card['name']}狂暴时将降至0 HP，此次伤害不会立即致死。是否使用坚韧狂暴，进行 DC {pending['question']['dc']} 体质豁免，成功则改为1 HP？"


def resist_zero(state,key,before,damage,out):
    card=state.get("party",{}).get(key)
    if not card or level(card)<11 or not active(card) or not before or card["hp"] or damage-before>=card["max_hp"]:return
    dc=card.get("relentless_dc",10)
    if not rules_parry.decide({"type":"relentless","actor":key,"dc":dc,"previous_hp":before,"damage":damage}):
        out.append(f"{card['name']}放弃这次坚韧狂暴，豁免 DC 保持 {dc}。")
        return
    bonus=checks.mod(card,"con")+checks.proficiency(card)*int("con" in card.get("saves",[]))
    ok,_=checks.d20(state,out,"坚韧狂暴体质豁免",bonus,dc,actor_key=key,save_ability="con")
    card["relentless_dc"]=dc+5
    if ok:card["hp"]=1
    out.append(f"坚韧狂暴{'使生命值改为1' if ok else '豁免未过，生命值降至0'}。下次 DC {dc+5}，完成短休或长休后重置为10。")


def finish(state, key, out, reason):
    card = checks.actor(state,key)
    if active(card):
        rules_effects.remove(state,key,lambda fx: fx.get("name")==NAME)
        out.append(f"{card['name']}的狂暴结束（{reason}）。")


def feature(state, op, out):
    key=op.get("actor","hero"); card=checks.actor(state,key)
    checks.require(level(card)>0 and (not rules_forms.active(card) or rules_forms.wild(card)), "该形态或职业没有狂暴能力。")
    mode=op.get("mode","end" if op.get("name")=="结束狂暴" else "start")
    checks.require(mode in {"start","end"},"狂暴模式应为 start 或 end。")
    if mode=="end":
        checks.require(active(card),"目前没有狂暴可结束。")
        initiative.spend(state,key,"bonus")
        finish(state,key,out,"主动以附赠动作结束")
        return
    checks.require(not active(card),"已经处于狂暴之中。")
    pool=card.get("resources",{}).get(NAME,{})
    unlimited=level(card)>=20
    checks.require(unlimited or pool.get("remaining",0)>0,"狂暴不足，须完成长休恢复次数。")
    if key in state["combat"].get("surprised",[]):
        from engine import barbarian_instinct
        if barbarian_instinct.before_rage(state,key):out.append("野性直觉使其在受突袭的首回合恢复正常行动。")
    initiative.spend(state,key,"bonus")
    if not unlimited:pool["remaining"]-=1
    rules_effects.stop_concentration(state,key,out)
    now=state["minutes"]
    card["effects"].append({"name":NAME,"source":REF,"until":round(now+1,2),"anchor":key,"quiet_edge":round(now+.1,2)})
    left="不限次数" if unlimited else f"余 {pool['remaining']}/{pool['max']} 次，长休恢复"
    out.append(f"{card['name']}以附赠动作进入狂暴，最多持续1分钟（{left}）。")
    if not benefits(card):out.append("身着重甲，狂暴的力量优势、近战伤害加值及三类伤害抗性均未生效。")


def guard(ops):
    keys=[op.get("actor","hero") for op in ops if op.get("name")==NAME and op.get("op")=="resource"]
    checks.require(not any(op.get("op")=="feature" and op.get("name") in {NAME,"结束狂暴"} and op.get("actor","hero") in keys for op in ops),
              "狂暴由 feature 一次结算次数及行动。")
    checks.require(not any(op.get("op") in {"effect","ruling","book_binding","book_progress"} and
                      (op.get("name")==NAME or op.get("source") in {REF,PERSISTENT}) for op in ops),"狂暴须以真实职业能力发动，效果自动结算。")


def note(state,key,kind):
    card=state.get("party",{}).get(key)
    if not card or not level(card):return
    if state["combat"].get("active") and key in state["combat"].get("actors",[]):
        state["combat"].setdefault("rage_activity",{}).setdefault(key,{})[kind]=True
    else:
        card["rage_quiet_activity"]=state["minutes"]


def attack_attempt(state,key,target):
    card=state.get("party",{}).get(key)
    if not card or not level(card) or not target or key==target:return
    if target not in rules_effects.all_units(state) or rules_feat_support.friendly(state,target):return
    attitude=rules_charm.current(state,key,target)
    if attitude=="敌对" or (not attitude and target in state.get("enemies",{})):
        note(state,key,"attacked")


def turn_end(state,key,out):
    card=state.get("party",{}).get(key)
    if not card or not level(card):return
    moved=state["combat"].get("rage_activity",{}).pop(key,None)
    if active(card) and level(card)<15 and not moved:
        finish(state,key,out,"自上个自己回合后既未攻击敌对生物也未受到伤害")


def turn_start(state,key,out):
    card=state.get("party",{}).get(key)
    fx=active(card or {})
    if fx and fx.get("until",float("inf"))<=state["minutes"]+1e-8:
        finish(state,key,out,"1分钟已满")


def leave_combat(state):
    for key,card in state["party"].items():
        if fx:=active(card):
            fx["quiet_edge"]=round(state["minutes"]+.1,2)
            if state["combat"].get("rage_activity",{}).get(key):card["rage_quiet_activity"]=state["minutes"]


def service(state,out):
    now=state["minutes"]
    for key,card in state.get("party",{}).items():
        fx=active(card)
        if not fx:continue
        if "昏迷" in rules_conditions.all_names(card) or card.get("status")=="dead":
            finish(state,key,out,"陷入昏迷或死亡")
            continue
        if state["combat"].get("active") and key in state["combat"].get("actors",[]):continue
        if fx.get("until",float("inf"))<=now:
            finish(state,key,out,"1分钟已满")
        elif level(card)<15:
            edge=fx.setdefault("quiet_edge",round(min(now,fx.get("until",now+1)-1)+.1,2))
            if now+1e-8>=edge:
                if card.get("rage_quiet_activity",-1)>=round(edge-.1,2) and now+1e-8<round(edge+.1,2):
                    fx["quiet_edge"]=round(edge+.1,2)
                    card.pop("rage_quiet_activity",None)
                else:finish(state,key,out,"一个回合内未攻击敌对生物，也未受到伤害")


def checkpoint(text,state,world,recent):
    match=re.fullmatch(r"(我|主角|同伴|让同伴)?(?:现在|先)?(?:用|以)?(?:一个)?(?:附赠动作)?[，, ]*(进入|发动|开启|开始|退出|解除|平息|结束)(?:我的|自身的|这次)?狂暴(?:状态)?[。！! ]*",text.strip())
    if not match:return
    key="companion" if match[1] in {"同伴","让同伴"} else "hero"
    card=state["party"].get(key)
    if not card or card.get("travel_separated"):return
    ending=match[2] in {"退出","解除","平息","结束"}
    op={"op":"feature","actor":key,"name":NAME,"mode":"end" if ending else "start"}
    sources=[library.read(REF),library.read(TABLE)]
    if level(card)>=15:sources.append(library.read(PERSISTENT))
    if not ending and key in state["combat"].get("surprised",[]):
        from engine import barbarian_instinct
        if barbarian_instinct.can_open(state,key):sources.append(library.read(barbarian_instinct.FERAL))
    proof=[{"id":s["id"],"title":s["title"],"quote":s["text"][:150]} for s in sources]
    base={"state":state,"world":world,"sources":sources,"evidence":proof,"recall":"","outcomes":[],"rolls":[],"plan":{}}
    try:out=transactions.apply(state,[op],sources,user_request=text)
    except ValueError as error:return {**base,"fixed_reply":str(error)}
    base.update(outcomes=out,plan={"ops":[op],"citations":[s["id"] for s in sources],"verified":proof,"intrinsic_time_only":True,
                "road_scene":{"observations":"\n".join(out),"location":world["location"],"minutes":0,"canonical_scene":True,"trail_witnesses":{key:card["id"]},"memories":[]}})
    return base


def bind_rule_extensions(
    *, initiative_provider, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global initiative, transactions
    initiative = initiative_provider
    transactions = transactions_provider
