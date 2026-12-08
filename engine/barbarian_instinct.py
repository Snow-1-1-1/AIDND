from engine import checks
from engine import rules_conditions
from engine import rules_exploration_magic
from engine import rules_forms
from engine import campaign_hooks as adventure_hooks
"""PHB 48–49. Only a witnessed effect can supply Danger Sense."""

DANGER="phb:r48-710"
FERAL="phb:r49-208"
_SEEN=object()
FLASH={"燃烧之手","火球术","闪电束","炼狱叱喝","连锁闪电","解离术","火焰风暴","妖火"}
CHOICE="受突袭的首回合，你可以先以附赠动作进入狂暴再正常行动，也可以放弃这次机会。"


def level(card):
    if rules_forms.active(card) and not rules_forms.wild(card):return 0
    levels=card.get("class_levels") or {}
    return levels.get("野蛮人",0) if levels else card.get("level",0) if card.get("class")=="野蛮人" else 0


def witnessed(visible):
    return {"_seen_danger":_SEEN} if visible else {}


def native(state,key,spell):
    card=checks.actor(state,key)
    if level(card)<2 or spell not in FLASH|{"酸液飞溅","蛛网术"}:return {}
    if rules_exploration_magic.dark_line(state,key):return {}
    if spell not in FLASH:
        loc=card.get("travel_location") or state.get("scene_location","")
        if key in state["party"] and not adventure_hooks.for_campaign(state).detects_surprise(state,loc,key):return {}
    return witnessed(True)


def danger(state,key,ability,context):
    if ability!="dex" or (context or {}).get("_seen_danger") is not _SEEN or not key:return False
    c=checks.actor(state,key)
    return level(c)>=2 and c.get("status")=="alive" and not ({"目盲","耳聋","失能"}&rules_conditions.all_names(c))


def can_open(state,key):
    fight=state.get("combat",{})
    if (not fight.get("active") or fight.get("round")!=1 or key not in fight.get("surprised",[])
            or fight["order"][fight["index"]]!=key):return False
    c=checks.actor(state,key)
    if level(c)<7 or c["status"]!="alive" or "失能" in rules_conditions.all_names(c):return False
    rage=c.get("resources",{}).get("狂暴",{})
    return bool((rage.get("unlimited") or rage.get("remaining",0)>0) and "狂暴" not in rules_effects.effect_names(c))


def before_rage(state,key):
    if not can_open(state,key):return False
    fight=state["combat"]
    fight["surprised"].remove(key)
    budget=fight["budgets"][key]
    budget.update(initiative.budget_for(checks.actor(state,key)))
    if budget.get("sentinel_stop") or budget.get("web_stopped_at_start"):budget["feet"]=0
    return True


def guard_first(state,op):
    key=op.get("actor","hero")
    if not can_open(state,key):return
    kind=op.get("op")
    if kind=="feature" and op.get("name")=="狂暴":return
    if kind in {"use","attack","move","jump","stand","pickup","drop","equip","cast","feature","help","mount",
                "maneuver","ram_ring","grapple","release","shove","opportunity","wild_shape","hiding","tinker",
                "step_wind","stabilize","silence_walk","mage_hand","dancing_lights","social_request","social_end","scene_object","tactic"}:
        raise ValueError(CHOICE)


def sheet(state,key):
    c=checks.actor(state,key);n=level(c)
    if n<=0:return {}
    blocked=sorted(rules_conditions.all_names(c)&{"目盲","耳聋","失能"})
    if c.get("status")!="alive" and "失能" not in blocked:blocked.append("失能")
    return {"barbarian_instinct":{"level":n,"danger_blocked":blocked,"can_open":can_open(state,key)}}


def cite(rows,plan,sources):
    from engine.knowledge_domain import evidence
    refs=dict.fromkeys(row["instinct_ref"] for row in rows if row.get("instinct_ref") and not row.get("hidden"))
    for hit,citation in evidence(*refs):
        if all(x["id"]!=hit["id"] for x in sources):sources.append(hit)
        if citation["id"] not in plan.setdefault("citations",[]):plan["citations"].append(citation["id"])
        if all(c["id"]!=citation["id"] for c in plan.setdefault("verified",[])):plan["verified"].append(citation)


def bind_rule_extensions(
    *, initiative_provider, rules_effects_provider,
):
    """Install domain providers during engine initialization."""
    global initiative, rules_effects
    initiative = initiative_provider
    rules_effects = rules_effects_provider
