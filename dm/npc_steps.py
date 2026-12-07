from dm import help_review
from dm import npc_turns
from engine import barbarian_instinct
from engine import checks
from engine import rules_conditions
from engine import rules_effects
from engine import rules_help
from engine import rules_hiding
from engine import rules_parry
from engine import transactions
from adventures import hooks as adventure_hooks

from dm import deepseek
from dm import party_witnesses
from dm import worldbook


def npc_step(ctx, ck, recent=()):
    """Settle exactly one independent initiative slot before checkpointing."""
    state = ck["state"]
    if rules_parry.pending_type(state):return False
    c = state.get("combat", {})
    if not c.get("active"):
        return False
    key = c["order"][c["index"]]
    party_lives = any(state["party"][k]["status"] in ("alive","dying") for k in c["actors"] if k in state["party"])
    hostile_lives = any(state["enemies"][k]["status"]=="alive" and not state["enemies"][k].get("allied_mount") for k in c["actors"] if k in state["enemies"])
    if worldbook.is_lost(state) and adventure_hooks.for_campaign(state).adventure_road.defeat(state,ck["outcomes"],settling=True):return False
    if not party_lives or not hostile_lives:
        ck["outcomes"].extend(transactions.apply(state,[{"op":"end_combat"}],ck["sources"]))
        return False
    surprised=key in c.get("surprised",[])
    may_rage=surprised and barbarian_instinct.can_open(state,key)
    if (key=="hero" and (not surprised or may_rage)) or ck.get("npc_steps",0)>=2*len(c["order"]):
        return False
    ctx={**ctx,"本单位亲历":party_witnesses.dialogue(recent,state,key)}
    feedback = ""
    start = len(state["rolls"])
    for attempt in range(3):
        try:
            if ck.get("plan",{}).get("road_scene"):ctx["road_scene"]=True
            turned=rules_conditions.origins(checks.actor(state,key),"驱散")
            if turned and not surprised:
                direction=1 if c["positions"][key]>=c["positions"].get(turned[0]["caster_id"],0) else -1
                speed=rules_effects.speed(checks.actor(state,key))
                ops=[{"op":"use","actor":key,"name":"疾走"},{"op":"move","actor":key,"feet":direction*(c["budgets"][key]["feet"]+speed)}] if speed and attempt==0 else [{"op":"use","actor":key,"name":"回避"}]
            else:
                ops = npc_turns.npc_actions(ctx,state,key,feedback) if attempt<2 and (not surprised or may_rage) else []
            if state.get("hiding"):ops=rules_hiding.npc_actions(state,key,ops)
            outcomes = transactions.apply(state,ops+[{"op":"turn"}],ck["sources"],travel_context={
                "help_decisions":help_review.review(state,ops,ctx),"group_witnesses":ctx.get("团体行动的在场见证",[])})
            rules_help.cite(ops,state["rolls"][start:],ck.setdefault("plan",{}),ck["sources"])
            if surprised and not any(o.get("op")=="feature" and o.get("name")=="狂暴" for o in ops):
                outcomes.insert(0,checks.actor(state,key)["name"]+"受突袭，直到本次回合结束才恢复反应。")
            if key in state["enemies"] and not rules_parry.pending_type(state):state["enemies"][key].pop("mount_orders",None)
            break
        except ValueError as exc:
            feedback = str(exc)
    else:
        raise deepseek.ModelError("先攻行动需要重试："+feedback)
    ck["npc_steps"] = ck.get("npc_steps",0)+1
    ck["outcomes"].extend(outcomes)
    ck["rolls"].extend(state["rolls"][start:])
    return True
