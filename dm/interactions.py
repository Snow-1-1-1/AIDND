"""Unified declarative registry for all 15 rule-backed chat interactions."""
from dm import (
    alarm_chat,
    charm_chat,
    dancing_lights_chat,
    familiar_chat,
    gnome_chat,
    goodberry_chat,
    help_chat,
    mage_hand_chat,
    mending_chat,
    message_chat,
    minor_magic_chat,
    mobility_chat,
    shillelagh_chat,
    thoughts_chat,
    weapon_bond_chat,
)
from dm.interaction_protocol import InteractionSpec


SPECS: tuple[InteractionSpec, ...] = (
    gnome_chat.SPEC,
    goodberry_chat.SPEC,
    message_chat.SPEC,
    help_chat.SPEC,
    mobility_chat.SPEC,
    alarm_chat.SPEC,
    minor_magic_chat.SPEC,
    mage_hand_chat.SPEC,
    mending_chat.SPEC,
    dancing_lights_chat.SPEC,
    shillelagh_chat.SPEC,
    familiar_chat.SPEC,
    weapon_bond_chat.SPEC,
    charm_chat.SPEC,
    thoughts_chat.SPEC,
)

SPEC_BY_NAME: dict[str, InteractionSpec] = {spec.name: spec for spec in SPECS}


def list_specs(category: str | None = None) -> tuple[InteractionSpec, ...]:
    """Return registered interaction specs, optionally filtered by category."""
    if category is None:
        return SPECS
    return tuple(spec for spec in SPECS if spec.category == category)


def entry(name: str):
    """Return a (checkpoint_fn, uses_history) pair for ordered handler tables."""
    spec = SPEC_BY_NAME[name]
    return (spec.checkpoint, spec.uses_history)


def run_checkpoint(name: str, text, state, world, recent=()):
    """Execute a single registered interaction checkpoint by declarative name."""
    spec = SPEC_BY_NAME[name]
    if spec.checkpoint is None:
        return None
    if spec.triggers and not any(t in text for t in spec.triggers):
        return None
    return spec.checkpoint(text, state, world, recent) if spec.uses_history else spec.checkpoint(text, state, world)


def run_recalls(text, state, world):
    """Run all registered read-only interaction recall handlers."""
    for spec in SPECS:
        if spec.recall is None:
            continue
        result = spec.recall(text, state, world)
        if result is not None:
            return result
    return None


def resolve_scene_override(ctx, plan, public, rolls, state, *, phase: str = "post_world"):
    """Run registered scene overrides and context adapters in declarative order.

    Returns ``(draft_or_None, updated_ctx)`` so narration can replace ad-hoc
    per-spell branches with one protocol dispatch.
    """
    current_ctx = ctx
    for spec in SPECS:
        if spec.scene_phase != phase:
            continue
        if spec.scene_override is not None:
            draft = spec.scene_override(current_ctx, plan, public, rolls, state)
            if draft is not None:
                return draft, current_ctx
        if spec.context_adapter is not None:
            current_ctx = spec.context_adapter(current_ctx, plan, state)
    return None, current_ctx
