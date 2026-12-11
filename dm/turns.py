"""Turn state-machine loop coordinating new, retrieved, initiative, rolled, and resolved stages."""
import json
import re

from adventures import hooks as adventure_hooks
from books import library
from builder import quick_build
from dm import (
    action_plans,
    check_request,
    handbook_service as handbook,
    interactions,
    local_actions,
    local_handlers,
    narration,
    npc_steps,
    party_witnesses,
    protocol_commands,
    research_review,
    retrieval,
    spell_case,
    turn_stages,
    worldbook,
)
from engine import (
    checks,
    custody as custody_state,
    rules_bardic,
    rules_d4,
    rules_downtime,
    rules_dragonborn,
    rules_hex,
    rules_hiding,
    rules_maneuvers,
    rules_parry,
    rules_precision,
    rules_primal,
    rules_travel,
    transactions,
)
from llm import deepseek
from storage import persistence
from view import projection


_PENDING_PROOF_IDS = {
    "primal_pending": rules_primal.MIGHT,
    "endurance_pending": "phb:r41-815",
    "fighter_save_pending": "phb:r72-1203",
    "diamond_pending": "phb:r79-578",
    "weapon_die_pending": "phb:r72-350",
}


def _pending_source_id(pending_key):
    if pending_key == "relentless_pending":
        from engine import rules_rage
        return rules_rage.RELENTLESS
    return _PENDING_PROOF_IDS[pending_key]


def run(action_id, text):
    def save_usage(event):
        with persistence.connection() as db:
            db.execute("INSERT INTO api_calls VALUES(?,?,?,?,?,?,?)", (action_id, *[event[k] for k in ("stage", "ms", "input", "output", "cached", "ok")]))
    with deepseek.observe(save_usage):
        return _run(action_id, text)


def _run_new_stage(action_id, text, state, world, recent, hooks):
    """Process all deterministic stage=='new' shortcuts or advance to retrieval."""
    if (hooks.module_opening and world["location"] == "冒险启程前" and not world.get("story")
            and worldbook.opening_request(text)):
        if opening := hooks.opening_checkpoint(text, state, world):
            return "initiative", opening
    if not hooks.module_opening and not world.get("story"):
        reply = {"state": state, "world": world, "plan": {}, "sources": [], "outcomes": [], "fixed_reply": worldbook.opening(world)}
        state["scene_location"] = world["location"]
        return "resolved", reply
    if not state["combat"].get("active"):
        if inspected := local_actions.inspect_scene(text, state, world, action_id, recent):
            return inspected
        if choice := hooks.road_choice(text, state, world, recent):
            return "initiative", local_actions.road_checkpoint(choice, state, world)
    if state.get("trail_fall_choice") and (fall := hooks.resolve_fall(text, state, world)):
        return "resolved", fall
    if cmd := protocol_commands.checkpoint(text, state, world, recent):
        return "resolved", cmd
    if handled := local_handlers.checkpoint(text, state, world, recent, local_handlers.PREPARATION_AND_INVENTORY):
        return "resolved", handled
    from dm import scene_doors
    if remembered := scene_doors.recall(text, state, world):
        return "resolved", {"sources": [], "evidence": [scene_doors.evidence()], "state": state, "world": world, "plan": {}, "outcomes": [], "fixed_reply": remembered}
    if state.get("party"):
        from dm import personal_recall
        query = personal_recall.followup(text, recent) or (text if personal_recall.wants(text) else None)
        if query:
            specific = (
                interactions.run_recalls(text, state, world)
                or (hooks.opening_checkpoint(text, state, world, persistence.witnessed_turn) if world["location"] != "冒险启程前" else None)
                or local_actions.known_answer(text, state, world, recent, consult_book=False)
            )
            if specific is not None:
                return "resolved", specific
            with persistence.connection() as db:
                history = persistence.messages(db, world["epoch"])
            sites = []
            reply = personal_recall.lookup(query, state, world, history, sites)
            answer = {"sources": [], "evidence": [], "state": state, "world": world, "plan": {}, "outcomes": [], "fixed_reply": reply}
            if sites:
                answer["personal_recall_menu"] = {"question": query, "sites": sites}
            elif personal_recall.VISIT_ORDER.search(query):
                answer["personal_recall_question"] = query
            return "resolved", answer
    hooks.prepare_location(state, world["location"])
    if ended := local_actions.natural_end_turn(text, state, world):
        return ("resolved" if ended.get("fixed_reply") else "initiative"), ended
    if waited := local_actions.stable_recovery_wait(text, state, world):
        return "initiative", waited
    if gnome := interactions.run_checkpoint("gnome", text, state, world, recent):
        return ("resolved" if gnome.get("fixed_reply") else "initiative"), gnome
    if hide := rules_hiding.checkpoint(text, state, world, recent):
        return ("resolved" if hide.get("fixed_reply") else "initiative"), hide
    if rules_hex.question(text, state):
        return "resolved", {"sources": [], "state": state, "world": world, "plan": {}, "outcomes": [], "fixed_reply": rules_hex.ASK}
    if primal_answer := rules_primal.checkpoint(text, state, world):
        return "resolved", primal_answer
    if pending_roll := state.get("bardic_pending"):
        use = rules_bardic.answer_text(text)
        if use is None:
            outcome = ["刚才采用的 d20 骰面是 " + str(pending_roll["face"]) + "。请回复“使用激励骰”或“保留”。"]
        else:
            roll_start = len(state.get("rolls", []))
            outcome = transactions.apply(state, [{"op": "bardic", "mode": "decide", "actor": pending_roll["actor"], "use": use}], user_request=text)
            if scene := pending_roll.get("scene"):
                restored = [h for sid in scene["sources"] if (h := library.read(sid))]
                plan = {**scene["plan"], "ops": [pending_roll["action_op"]]}
                plan["激励骰决定"] = "受益者已经" + ("使用" if use else "保留") + "这枚骰子。按同一检定已给出的结果继续原行动。"
                return "initiative", {
                    "sources": restored, "recall": scene.get("recall", ""), "route_hint": scene.get("route_hint", "沿用"),
                    "bardic_original": scene["input"], "state": state, "plan": plan, "outcomes": outcome,
                    "rolls": state["rolls"][roll_start:],
                }
        h, e = rules_bardic.use_evidence()
        return "resolved", {
            "sources": [h], "evidence": [e], "recall": "", "state": state, "world": world, "plan": {},
            "outcomes": outcome, "fixed_reply": "\n".join(outcome) or "该检定已经结算，主持保管暗骰结果。",
        }
    if dice_spell := rules_d4.checkpoint(text, state, world, recent):
        return ("resolved" if dice_spell.get("fixed_reply") else "initiative"), dice_spell
    if maneuver := rules_precision.checkpoint(text, state, world) or rules_maneuvers.checkpoint(text, state, world):
        return ("resolved" if maneuver.get("fixed_reply") else "initiative"), maneuver
    if breath := rules_dragonborn.checkpoint(text, state, world, recent):
        return ("resolved" if breath.get("fixed_reply") else "initiative"), breath
    from engine import rules_armor
    if worn := rules_armor.checkpoint(text, state, world):
        return ("resolved" if worn.get("fixed_reply") else "initiative"), worn
    if fruit := interactions.run_checkpoint("goodberry", text, state, world, recent):
        return ("resolved" if fruit.get("fixed_reply") else "initiative"), fruit
    from dm import renown
    if reputation := renown.checkpoint(text, state, world, recent, action_id):
        return "resolved", reputation
    if (delivery := hooks.delivery_checkpoint(text, state, world, action_id)) is not None:
        return "resolved", delivery
    if handled := local_handlers.checkpoint(text, state, world, recent):
        return ("resolved" if handled.get("fixed_reply") else "initiative"), handled
    if (lesson := rules_downtime.booked_lesson(text, state, world)) is not None:
        return ("resolved" if lesson.get("fixed_reply") else "initiative"), lesson
    investigation = rules_downtime.research.report(text, state, world) or research_review.continuation(text, state, world, recent)
    if investigation is not None:
        return ("resolved" if investigation.get("fixed_reply") else "initiative"), investigation
    if answer := local_actions.known_answer(text, state, world, recent):
        return "resolved", answer
    if account := party_witnesses.report(text, state, world, recent, lambda role, ident: persistence.last_observation(world["epoch"], role, ident)):
        if "draft" in account:
            account["witness_receipt"] = party_witnesses.settle(state, {}, account["draft"], text)
            narration.remember(world, account["draft"], 0, action_id)
        return "resolved", account
    if encounter := hooks.encounter_checkpoint(text, state, world, recent, action_id, persistence.witnessed_turn, local_actions.road_checkpoint):
        return encounter
    if receipt := (
        rules_bardic.jack_question(text, state, world)
        or local_actions.hit_die_reply(text, state, world)
        or local_actions.potion_reply(text, state, world)
        or local_actions.pearl_reply(text, state, world)
        or local_actions.staff_armor_reply(text, state, world)
        or local_actions.flexible_casting_reply(text, state, world)
        or local_actions.dragon_wings_reply(text, state, world)
        or local_actions.affinity_duration_reply(text, state, world)
        or local_actions.dragon_ancestor_reply(text, state, world)
        or local_actions.draconic_resilience_reply(text, state, world)
    ):
        return "resolved", receipt
    if local_actions.plain_short_rest(text) and state["party"] and not state["combat"].get("active") and any(c["status"] == "alive" for c in state["party"].values()):
        hit = library.read("phb:r186-1215")
        quote = "。".join(hit["text"].split("\n", 2)[2].strip().split("。", 2)[:2]) + "。"
        proof = {"id": hit["id"], "title": hit["title"], "quote": quote}
        op = {"op": "rest", "kind": "short"}
        roll_start = len(state["rolls"])
        sources, proofs = [hit], [proof]
        if any(c.get("class_levels", {}).get("术士", 0) >= 20 for c in state["party"].values()):
            trait = library.read("phb:r102-1136")
            sources.append(trait)
            proofs.append({"id": trait["id"], "title": trait["title"], "quote": trait["text"].split("\n", 2)[2].strip()})
        outcomes = transactions.apply(state, [op], sources, user_request=text)
        plan = {
            "ops": [op], "verified": proofs, "citations": [h["id"] for h in sources],
            "guidance": "在当前地点描写一小时休整。地点、目的地和路线信息沿用已见证的事实；休息结束后由玩家决定下一步。",
        }
        return "initiative", {"state": state, "sources": sources, "recall": "", "plan": plan, "outcomes": outcomes, "rolls": state["rolls"][roll_start:]}

    sources, recall, missing, required = retrieval.look_up(text, recent, state, world)
    mode = recall.get("mode", "行动") if isinstance(recall, dict) else "行动"
    if mode != "结束回合" and (handbook.explicit_action(text) or check_request.intent(text) == "current"):
        mode = "行动"
    if mode == "结束回合" and (ended := local_actions.execute_end_turn(text, state, world, check_unused_action=bool(re.search(r"[？?]|是不是|吗$|该谁|轮到谁", text.strip())))):
        return ("resolved" if ended.get("fixed_reply") else "initiative"), ended
    topic = recall.get("topic", "") if isinstance(recall, dict) else recall
    data = {
        "sources": sources, "recall": topic, "missing": missing, "mode": mode, "ground": isinstance(recall, dict),
        "time_skip": recall.get("time_skip", "none") if isinstance(recall, dict) else "none",
        "position_limit": recall.get("position_limit") if isinstance(recall, dict) else None,
        "travel_push_on": recall.get("travel_push_on", "none") if isinstance(recall, dict) else "none",
        "operation_choices": recall.get("operation_choices", []) if isinstance(recall, dict) else [],
        "protocol_intents": recall.get("protocol_intents", []) if isinstance(recall, dict) else [],
        "route_hint": recall.get("route_hint", "沿用") if isinstance(recall, dict) else "沿用",
    }
    if isinstance(recall, dict) and isinstance(recall.get("wager"), dict):
        data.update(mode="行动", wager=recall["wager"])
        mode = "行动"
    if mode == "查规则":
        reply, evidence = handbook.answer(text, state, recent)
        data.update(state=state, world=world, plan={}, outcomes=[], fixed_reply=reply, evidence=evidence)
        return "resolved", data
    if missing and required:
        note = "你翻了翻随身物品，里面没有" + "、".join(missing) + "。你打算从哪里弄到它，还是换个办法？"
        data.update(state=state, world=world, plan={}, outcomes=[], draft={"observations": note}, fixed_reply=note)
        return "resolved", data
    return "retrieved", data


def _run(action_id, text):
    persistence.start(action_id, text)
    while True:
        with persistence.connection() as db:
            row = db.execute("SELECT * FROM turns WHERE id=?", (action_id,)).fetchone()
            if not row:
                raise persistence.Conflict("行动已撤回。")
            state, world = persistence.game(db)
            recent = persistence.messages(db, world["epoch"], limit=9)
        hooks = adventure_hooks.for_campaign(world)
        text = rules_hex.followup(text, recent)
        text = action_plans.cast_identity_followup(text, recent, state["party"].get("hero") or {})
        stage, ck = row["stage"], json.loads(row["checkpoint"])
        if isinstance(ck.get("state"), dict):
            persistence.recover_unfinished_hero(ck["state"])
        if stage == "new" and (setting := local_actions.difficulty_setting(text, state)):
            persistence.advance(action_id, stage, "resolved", {"state": state, "world": world, "before_adventure": not state["party"].get("hero"), "plan": {}, "sources": [], "outcomes": [], "fixed_reply": setting})
            continue
        if stage == "done":
            return projection.snapshot()
        if not ck.get("state", state)["party"].get("hero") and not (stage == "resolved" and ck.get("before_adventure")):
            reply = turn_stages.handle_before_hero(text, state, world, recent, stage)
            persistence.advance(action_id, stage, "resolved", reply)
            continue
        if stage == "new":
            next_stage, payload = _run_new_stage(action_id, text, state, world, recent, hooks)
            persistence.advance(action_id, stage, next_stage, payload)
            continue
        if stage == "retrieved":
            hooks.prepare_location(state, world["location"])
            if ck.get("mode") == "行动" and not ck.get("missing"):
                if (road := hooks.road_intent(text, state, world)) in {"resume", "journey"}:
                    persistence.advance(action_id, stage, "initiative", local_actions.road_checkpoint(road, state, world, request=text))
                    continue
                if rules_travel.relevant(text) or ck.get("travel_push_on") == "push" or rules_travel.march_limit_pending(state):
                    present = {hit["id"] for hit in ck["sources"]}
                    travel_hits = rules_travel.references(text, state)
                    if not travel_hits and (ck.get("travel_push_on") == "push" or rules_travel.march_limit_pending(state)):
                        travel_hits = [h for sid in (rules_travel.PACE, rules_travel.MARCH) if (h := library.read(sid))]
                    ck["sources"].extend(hit for hit in travel_hits if hit["id"] not in present)
        ctx = turn_stages.build_turn_context(text, recent, state, world, stage, ck)
        if stage == "retrieved":
            ctx["先查书"] = ck.get("ground", False)
            if quick_build.guidance_only(text):
                persistence.advance(action_id, stage, "resolved", quick_build.guided_checkpoint(text, state, world))
                continue
            if (not ck.get("wager") and check_request.intent(text) != "current" and not rules_downtime.research.undertaking(text)
                    and world.get("epoch", 0) == 0 and worldbook.recalling_terms(text, world.get("story"))
                    and not state.get("combat", {}).get("active") and not ck.get("missing")):
                plan, new_state, outcomes, rolls = {"ops": [], "recap": True, "guidance": "复述已经约定的事实，保留玩家决定是否动身、接取或交付的权利。"}, state, [], []
            elif (ck.get("mode") == "交谈" and not narration.mechanical_request(text)
                  and "custody" not in ctx.get("protocol_intents", ())
                  and "entourage" not in ctx.get("protocol_intents", ())
                  and ck.get("travel_push_on") != "push"
                  and not rules_travel.march_limit_pending(state)
                  and not custody_state.active_pending(state, world["location"], state.get("minutes", 0))
                  and not spell_case.requested_spell(ctx, state)
                  and not state.get("combat", {}).get("active") and not ck.get("missing")):
                plan, new_state, outcomes, rolls = {"ops": [], "guidance": "仅叙述对话或普通观察。若需要检定、支出或选择，停在其前。"}, state, [], []
            else:
                plan, new_state, outcomes, rolls = action_plans.apply_plan(ctx, state, ck["sources"], world=world)
            ck.update(plan=plan, state=new_state, outcomes=outcomes, rolls=rolls)
            if new_state.get("precision_pending") or rules_parry.pending_type(new_state):
                if rules_parry.pending_type(new_state) in ("primal_pending", "relentless_pending", "weapon_die_pending", "endurance_pending", "fighter_save_pending", "diamond_pending"):
                    proof = rules_primal.evidence(_pending_source_id(rules_parry.pending_type(new_state)))
                    if not any(ref["id"] == proof["id"] for ref in plan.setdefault("verified", [])):
                        plan["verified"].append(proof)
                ck.update(evidence=plan.get("verified", []), world=world, fixed_reply="\n".join(outcomes))
                persistence.advance(action_id, stage, "resolved", ck)
                continue
            if plan.get("unrolled"):
                ck.update(world=world, fixed_reply=plan["unrolled"])
                if plan.get("reply_options"):
                    ck["reply_options"] = plan["reply_options"]
                persistence.advance(action_id, stage, "resolved", ck)
                continue
            if pending_choice := new_state.get("bardic_pending") or new_state.get("spell_die_pending"):
                pending_choice["scene"] = {
                    "input": text, "recall": ck.get("recall", ""), "route_hint": ck.get("route_hint", "沿用"),
                    "sources": [h["id"] for h in ck["sources"]],
                    "plan": {k: v for k, v in plan.items() if k in ("risk", "guidance", "verified", "citations")},
                }
                ck.update(evidence=plan.get("verified", []), world=world, fixed_reply="\n".join(outcomes))
                persistence.advance(action_id, stage, "resolved", ck)
                continue
            persistence.advance(action_id, stage, "initiative", ck)
        elif stage.startswith("initiative"):
            more = npc_steps.npc_step(ctx, ck, recent)
            if pending_key := rules_parry.pending_type(ck["state"]):
                pending = ck["state"][pending_key]
                if pending_key == "optional_pending":
                    refs, proof = [], []
                elif pending_key == "parry_pending":
                    refs, proof = rules_maneuvers.evidence(checks.actor(ck["state"], pending["question"]["defender"]), rules_parry.NAME)
                else:
                    sid = _pending_source_id(pending_key)
                    refs, proof = [library.read(sid)], [rules_primal.evidence(sid)]
                for hit in refs:
                    if not any(h["id"] == hit["id"] for h in ck["sources"]):
                        ck["sources"].append(hit)
                ck.update(evidence=proof, fixed_reply="\n".join(ck["outcomes"]))
                persistence.advance(action_id, stage, "resolved", ck)
                continue
            persistence.advance(action_id, stage, f"initiative-{ck['npc_steps']}" if more else "rolled", ck)
        elif stage == "rolled":
            updated = turn_stages.handle_rolled(action_id, text, state, world, recent, hooks, ctx, ck)
            persistence.advance(action_id, stage, "resolved", updated)
        elif stage == "resolved":
            return turn_stages.finalize_resolved(action_id, text, state, world, stage, ck)
