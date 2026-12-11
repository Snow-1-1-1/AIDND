"""Shared declarative interaction protocol and transaction helpers for rule-backed chat handlers."""
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Callable

from engine import transactions


@dataclass(frozen=True)
class InteractionSpec:
    """Declarative registration entry for a rule-backed chat interaction."""

    name: str
    category: str
    checkpoint: Callable | None = None
    uses_history: bool = True
    phase: str = "main"
    triggers: tuple[str, ...] = ()
    recall: Callable | None = None
    scene_override: Callable | None = None
    scene_phase: str = "post_world"
    context_adapter: Callable | None = None
    plan_guard: Callable | None = None


def checkpoint_base(state, world, sources=(), evidence=(), *, plan=None, extra=None):
    """Build the standard checkpoint envelope shared by all interaction handlers."""
    payload = {
        "state": state,
        "world": world,
        "sources": list(sources),
        "evidence": list(evidence),
        "recall": "",
        "outcomes": [],
        "rolls": [],
        "plan": {} if plan is None else dict(plan),
    }
    if extra:
        payload.update(extra)
    return payload


def make_road_scene(
    observations,
    location,
    *,
    minutes=0,
    topic=None,
    witnesses=None,
    memories=None,
):
    """Construct a canonical deterministic road_scene draft."""
    if memories is None:
        if topic:
            memories = [{
                "kind": "event",
                "topic": topic,
                "text": observations,
                "witness": observations,
                "source": "现场",
                "audience": "hero",
            }]
        else:
            memories = []
    scene = {
        "observations": observations,
        "location": location,
        "minutes": minutes,
        "canonical_scene": True,
        "memories": memories,
    }
    if witnesses is not None:
        scene["trail_witnesses"] = witnesses
    return scene


def apply_checkpoint(
    state,
    world,
    ops,
    sources,
    evidence,
    *,
    user_request="",
    travel_context=None,
    deep_copy=False,
    set_scene_location=False,
    topic=None,
    witnesses=None,
    memories=None,
    joiner="\n",
    include_minutes=False,
    extra=None,
    error_plan=None,
):
    """Execute ops atomically and return either a fixed_reply error or road_scene checkpoint."""
    target_state = deepcopy(state) if deep_copy else state
    if set_scene_location:
        target_state["scene_location"] = world["location"]
    base = checkpoint_base(
        state, world, sources, evidence, plan={} if error_plan is None else error_plan, extra=extra
    )
    start_rolls = len(target_state.get("rolls", []))
    start_minutes = target_state.get("minutes", 0)
    try:
        kwargs: dict[str, Any] = {"user_request": user_request}
        if travel_context is not None:
            kwargs["travel_context"] = travel_context
        out = transactions.apply(target_state, ops, list(sources), **kwargs)
    except ValueError as exc:
        return {**base, "fixed_reply": str(exc)}
    text = joiner.join(out)
    elapsed = round(target_state.get("minutes", start_minutes) - start_minutes, 2) if include_minutes else 0
    scene = make_road_scene(
        text,
        world["location"],
        minutes=elapsed,
        topic=topic,
        witnesses=witnesses,
        memories=memories,
    )
    plan = {
        "ops": list(ops),
        "verified": list(evidence),
        "citations": [h["id"] for h in sources],
        "intrinsic_time_only": True,
        "road_scene": scene,
    }
    return {
        **base,
        "state": target_state,
        "outcomes": out,
        "rolls": target_state.get("rolls", [])[start_rolls:],
        "plan": plan,
    }
