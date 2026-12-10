"""Structured UI/protocol command checkpoints isolated from turns._run()."""
import re

from books import handbook, library
from builder import quick_build
from dm import action_plans, daily_magic, local_actions, player_languages
from engine import (
    characters,
    rules_build,
    rules_divination,
    rules_long_cast,
    trade as library_trade,
    transactions,
)
from view import player_catalog


def checkpoint(text, state, world, recent):
    """Handle deterministic character-sheet / UI-button protocol commands before LLM routing."""
    if inventory := (
        library_trade.inventory_query(text, state, world)
        or library_trade.uncertain_purchase(text, state, world)
        or player_catalog.equipment_query(text, state, world)
    ):
        return inventory

    if prepared := (daily_magic.prepared_list(text, state, world) or daily_magic.spellbook_list(text, state, world)):
        return prepared

    if ruling := player_languages.creation_ruling(text, state, world):
        return ruling

    if reading := handbook.named_reading(text, recent):
        reply, evidence = reading
        return {"sources": [], "evidence": evidence, "state": state, "world": world, "plan": {}, "outcomes": [], "fixed_reply": reply}

    if "鉴定术" in text and (materials := rules_divination.chosen_identify_materials(text)):
        hero = state["party"].get("hero")
        if hero and handbook.explicit_action(text):
            try:
                rules_divination.identify_material(hero, materials[0], materials, set().union(*characters.CLASS_FOCI.values()))
            except ValueError as exc:
                hit = library.read(rules_divination.REF["鉴定术"])
                quote = next(line for line in hit["text"].splitlines() if "珍珠" in line)
                return {
                    "sources": [hit],
                    "state": state,
                    "world": world,
                    "plan": {},
                    "outcomes": [],
                    "evidence": [{"id": hit["id"], "title": hit["title"], "quote": quote}],
                    "fixed_reply": str(exc),
                }

    if activation := local_actions.fighter_activation(text, state, world):
        return activation

    if spell := state["party"].get("hero", {}).get("concentration"):
        name = re.escape(spell)
        end = r"(?:主动)?(?:结束|解除|停止|放弃)专注"
        stop = rf"(?:停止|中止|放弃)(?:施展|施放|施法|维持)?[「《]?{name}[」》]?"
        if re.fullmatch(rf"我?(?:{end}(?:[，,]\s*{stop})?|{stop})[。！!]*", text.strip()):
            outcome = transactions.apply(state, [{"op": "end_concentration", "actor": "hero"}])
            return {
                "state": state,
                "world": world,
                "sources": [],
                "plan": {},
                "outcomes": outcome,
                "fixed_reply": f"你结束了对「{spell}」的专注。",
            }
        if (
            spell == rules_long_cast.PRAYER
            and state["party"]["hero"].get("long_cast", {}).get("spell") == spell
            and re.fullmatch(
                r"我?(?:继续|接着)(?:祷告|祈祷|(?:施展|维持|吟唱)治疗祷言)(?:[，,]用这[一个]*回合的动作维持治疗祷言)?[。！!]*",
                text.strip(),
            )
        ):
            try:
                started = state["minutes"]
                outcome = transactions.apply(state, [{"op": "continue_cast", "actor": "hero"}], user_request=text)
                reply = "\n".join(outcome)
                world["elapsed"] = round(world["elapsed"] + state["minutes"] - started, 2)
            except ValueError as exc:
                outcome = []
                reply = str(exc)
            return {"state": state, "world": world, "sources": [], "plan": {}, "outcomes": outcome, "fixed_reply": reply}

    if container := local_actions.carried_container(text, state, world):
        return container

    if prop := quick_build.legacy_scam_prop(text, state, world):
        return prop

    slot = action_plans.EXPLICIT_SLOT.fullmatch(text.strip()) if state["party"].get("hero") else None
    if slot and (problem := action_plans.cast_identity_problem(slot, state["party"]["hero"])):
        hit = library.read("phb:r164-917")
        quote = hit["text"].split("你每一个已知法术", 1)[1].split("。", 1)[0]
        return {
            "state": state,
            "world": world,
            "plan": {},
            "outcomes": [],
            "sources": [hit],
            "evidence": [{"id": hit["id"], "title": hit["title"], "quote": "你每一个已知法术" + quote + "。"}],
            "fixed_reply": problem,
        }
    if slot and slot["pool"] != "法术位":
        from engine.trade import _number
        rank = _number(slot["rank"])
        card = state["party"]["hero"]
        slots = card.get("slots", [])
        pact = rules_build.pact_slot_display(card)
        contractual = slot["pool"].startswith("契约")
        if contractual:
            available = (pact.get("rank") == rank and pact.get("remaining", 0) > 0) or (rank == 3 and pact.get("pearl_slots", 0) > 0)
        else:
            available = not pact.get("standalone") and len(slots) >= rank and slots[rank - 1] > 0
        if not available:
            hit = library.read("phb:p107-s6:1" if contractual else "phb:p201-s5:1")
            return {
                "state": state,
                "world": world,
                "plan": {},
                "outcomes": [],
                "sources": [hit],
                "evidence": [{"id": hit["id"], "title": hit["title"], "quote": hit["text"].split("。", 1)[0] + "。"}],
                "fixed_reply": f"你的 {rank} 环{slot['pool']}剩余 0 格，这次施法没有开始。",
            }
    return None
