"""Stage handlers extracted from dm/turns.py for pre-hero, context, rolled, and resolved phases."""
from collections import defaultdict, deque
import time

from adventures import hooks as adventure_hooks
from books import library, table_store
from builder import quick_build
from dm import (
    alarm_observations,
    daily_magic,
    handbook_service as handbook,
    local_actions,
    narration,
    party_witnesses,
    retrieval,
    worldbook,
)
from engine import (
    entourage,
    initiative,
    rules_alarm,
    rules_divination,
    rules_exploration_magic,
    rules_familiar,
    rules_hiding,
    rules_inspiration,
    rules_mage_hand,
    rules_mending,
    rules_parry,
    rules_precision,
    rules_ranger,
    rules_silence,
    rules_travel,
    trade as library_trade,
)
from storage import persistence
from view import projection


def handle_before_hero(text, state, world, recent, stage):
    """Handle turns before a hero sheet has been saved."""
    reply = None
    if stage == "new":
        from dm import player_languages
        reply = (
            local_actions.creation_checkpoint(text, state, world, recent)
            or quick_build.legacy_scam_prop(text, state, world)
            or player_languages.creation_ruling(text, state, world)
            or library_trade.inventory_query(text, state, world)
            or daily_magic.prepared_list(text, state, world)
            or daily_magic.spellbook_list(text, state, world)
        )
        if reply is None and (reading := handbook.named_reading(text, recent)):
            answer, evidence = reading
            reply = {"state": state, "world": world, "sources": [], "evidence": evidence, "plan": {}, "outcomes": [], "fixed_reply": answer}
        if reply is None:
            reply = local_actions.known_answer(text, state, world, recent)
    if reply is None and stage == "new" and not local_actions.departure_before_creation(text, recent):
        reply = quick_build.setup_dialogue(text, state, world, recent)
    reply = reply or local_actions.waiting_for_hero(state, world)
    reply["before_adventure"] = True
    return reply


def build_turn_context(text, recent, state, world, stage, ck):
    """Build the unified context payload for retrieved / initiative / rolled stages."""
    ctx = retrieval.context(
        ck.get("bardic_original", text), recent, state, world,
        ck["sources"], ck.get("recall", ""), position_limit=ck.get("position_limit"),
    ) if stage != "resolved" else {}
    if ck.get("wager"):
        ctx["本轮约定比赛"] = ck["wager"]
    ctx["operation_choices"] = ck.get("operation_choices", [])
    ctx["protocol_intents"] = ck.get("protocol_intents", [])
    ctx["time_skip"] = ck.get("time_skip", "none")
    ctx["position_limit"] = ck.get("position_limit")
    ctx["travel_push_on"] = ck.get("travel_push_on", "none")
    if march_pending := rules_travel.march_limit_pending(state):
        ctx["行军满八小时待确认"] = march_pending
    ctx["mode"] = ck.get("mode", "行动")
    ctx["玩家选择的路线"] = ck.get("route_hint", "沿用")
    if ck.get("missing"):
        ctx["无法执行的部分"] = {"不存在于背包的声称持有物": ck["missing"], "处理": "忽略依赖该物品的动作。明确说明缺少该物。"}
    return ctx


def handle_rolled(action_id, text, state, world, recent, hooks, ctx, ck):
    """Resolve narration, world memories, location sync, and post-scene clock ticks."""
    after = ck["state"]
    if not state["party"].get("hero") and not after["party"].get("hero"):
        return local_actions.waiting_for_hero(state, world)
    thresholds = library.xp_thresholds()
    for key, card in after["party"].items():
        previous = state["party"].get(key, {})
        if card["level"] < 20 and previous.get("xp", 0) < thresholds[card["level"]] <= card["xp"]:
            ck["outcomes"].append(f"{card['name']}已达到 {card['level']+1} 级的累计经验门槛。可以在聊天中选择升级。")
    old_hero = state["party"].get("hero") or {}
    new_hero = after["party"].get("hero") or {}
    changed = old_hero.get("id") and old_hero.get("id") != new_hero.get("id")
    if changed:
        world["epoch"] += 1
        ctx["近期对话"] = []
        ctx["当前主角视角编号"] = world["epoch"]
        ctx["权威角色与战局"] = {k: v for k, v in after.items() if k not in ("concealed_threats", "rolls", "fallen", "message_threads")}
        ctx["新主角入场"] = "世界档案中先前的可见标志只属于前任。当前主角第一次来到这里；只有该主角实际观察到的事，或见证者在本次叙述中真正告诉他的情报，才能成为他的知识。不能替他说话。"
    ctx["_prior_secrets"] = {m["topic"]: m for m in world["memories"] if m["kind"] == "secret" and not m.get("sealed")}
    if ck["plan"].get("risk"):
        ck["plan"]["risk"] = adventure_hooks.for_campaign(world).public_risk(ctx, after, ck["plan"]["risk"])
    ctx["_engine_settled"] = after != state
    ctx["_registered_story"] = world.get("story", [])
    if ck["plan"].get("concealed") and ck["plan"].get("observed_scene"):
        threat = after["concealed_threats"][ck["plan"]["concealed"]["key"]]
        name = threat["owner"]
        profile = world.get("people", {}).get(name, {}).get("interest", {})
        facts = narration.public_scene(text, recent, threat["place"], name, profile)
        facts["可见事实"] = ck["plan"]["observed_scene"]
        facts["已结算"] = ck["outcomes"]
        draft = narration.resolve({}, {}, [], [], {}, observation=facts)
        ck["plan"].pop("risk", None)
    else:
        try:
            draft = narration.resolve(ctx, ck["plan"], ck["outcomes"], ck["rolls"], after, people=world.get("people", {}))
        except narration.InvalidScene:
            if world["location"] != "冒险启程前" or world.get("story") or not new_hero:
                raise
            if opening := adventure_hooks.for_campaign(world).fallback_opening(after):
                ck["plan"].update(opening["plan"])
                ck["sources"].extend(opening["sources"])
                draft = opening["plan"]["road_scene"]
            elif not hooks.module_opening:
                draft = {"observations": worldbook.opening(world), "location": world["location"], "canonical_scene": True, "minutes": 0, "memories": []}
            else:
                raise
    for key, threat in after.get("concealed_threats", {}).items():
        worldbook.keep_threat(world, key, threat, action_id)
    if "_whispers" in draft:
        ck["witness_receipt"] = party_witnesses.settle(after, ck["plan"], draft, text)
        elapsed = max(0, after["minutes"] - state["minutes"])
        world["elapsed"] = round(world["elapsed"] + elapsed, 2)
        ck.update(draft=draft, world=world)
        return ck
    if lore := draft.pop("ranger_lore_evidence", None):
        verified = rules_ranger.ordinary_lore(ctx, ck["plan"], after)
        if verified and verified["ranger_lore_evidence"] == lore:
            ck["evidence"] = [*ck["plan"].get("verified", []), lore]
    if rules_inspiration.award(after, draft, action_id, ck["outcomes"]):
        ref = library.read(rules_inspiration.GAIN)
        quote = ref["text"].split("面对某件事情时", 1)[0].partition("Gaining Inspiration")[2].strip()
        ck["evidence"] = [*ck["plan"].get("verified", []), {"id": ref["id"], "title": ref["title"], "quote": quote}]
    rules_travel.anchor_scene(draft, ctx, after, ck["plan"])
    adventure_hooks.for_campaign(world).reconcile_post_scene(after, ctx, ck["plan"], draft, ck["outcomes"])
    elapsed = max(0, after.get("minutes", 0) - state.get("minutes", 0))
    old_scene_loc = state.get("scene_location")
    draft_loc = draft.get("location")
    if (old_scene_loc and draft_loc and draft_loc != old_scene_loc
            and not any(o.get("op") == "travel" for o in ck["plan"].get("ops", []))):
        for card in after["party"].values():
            if not card.get("travel_separated") and card.get("travel_location") == old_scene_loc:
                card["travel_location"] = draft_loc
    ck["witness_receipt"] = party_witnesses.settle(after, ck["plan"], draft, text)
    if "witnessed_for" in ck["witness_receipt"]:
        draft["_hero_saw_doors"] = "hero" in ck["witness_receipt"]["witnessed_for"]
    if ck["witness_receipt"].get("withheld"):
        ck["outcomes"] = []
        ck["plan"].pop("risk", None)
    if after.get("hiding"):
        rules_hiding.observe_turn(after, text, draft)
    alarm_observations.observed_doors(after, world, draft, text, ck["outcomes"], ck["plan"])
    narration.remember(world, draft, elapsed, action_id, outcomes=ck["outcomes"], state=after)
    rules_mending.distinguish_claim(world, action_id, text)
    if state.get("scene_location") != world["location"]:
        for row in after.get("scene_defects", {}).get(state.get("scene_location"), []):
            if row["anchor"] is None:
                row["reach"] = False
        if old_scene_loc:
            for card in after["party"].values():
                if not card.get("travel_separated") and card.get("travel_location") == old_scene_loc:
                    card["travel_location"] = world["location"]
            entourage.sync_location(after, old_scene_loc, world["location"])
    after["scene_location"] = world["location"]
    rules_mage_hand.service(after, [])
    if state.get("scene_location") != world["location"]:
        after.pop("help_actions", None)
    rules_alarm.scene_changed(after, world["location"])
    for role, card in after["party"].items():
        rules_mending.record_visible(after, (w for w in rules_mending.witnesses(world, role, card) if w["action"] == action_id), role)
    rules_familiar.tick(after)
    rules_exploration_magic.service(after, [])
    rules_silence.service(after)
    for unit in [*after["party"].values(), *after.get("fallen", [])]:
        if unit.get("status") == "dead":
            unit.setdefault("died_location", world["location"])
    for key, unit in after.get("enemies", {}).items():
        if key not in state.get("enemies", {}) and not adventure_hooks.for_campaign(world).manages_site(unit.get("adventure_site")):
            unit["location"] = world["location"]
    hero_before_clock = after["party"].get("hero")
    pre_clock_status = hero_before_clock.get("status") if hero_before_clock else None
    if (hero_before_clock and pre_clock_status == "dying"
            and not after.get("combat", {}).get("active")
            and elapsed == 0
            and world["elapsed"] <= after.get("minutes", 0)):
        due = hero_before_clock.get("death_due", round(after.get("minutes", 0) + 0.1, 2))
        world["elapsed"] = round(max(world["elapsed"] + 0.1, due + 0.01), 2)
    if world["elapsed"] > after.get("minutes", 0):
        clock_out = []
        initiative.clock(after, world["elapsed"] - after.get("minutes", 0), clock_out)
        if clock_out and not ck["witness_receipt"].get("withheld"):
            ck["outcomes"].extend(clock_out)
            post_status = hero_before_clock.get("status") if hero_before_clock else None
            if pre_clock_status == "dying" and post_status == "alive":
                draft["observations"] = (draft.get("observations", "").rstrip()
                    + f"\n\n剧痛中你猛地吸进一口气，意识骤然清醒过来，勉强稳住呼吸（当前生命 {hero_before_clock['hp']}/{hero_before_clock['max_hp']}，仍倒在地上，可以重新开口或挣扎起身）。")
            elif pre_clock_status == "dying" and post_status == "stable":
                draft["observations"] = (draft.get("observations", "").rstrip()
                    + "\n\n流血渐渐缓了下来，你的伤势暂告稳定，但意识仍未完全苏醒。")
            elif pre_clock_status == "dying" and post_status == "dead":
                draft["observations"] = (draft.get("observations", "").rstrip()
                    + "\n\n胸口最后那一点起伏也停了下来，你在失血中失去了生息。")
            elif pre_clock_status == "stable" and post_status == "alive":
                draft["observations"] = (draft.get("observations", "").rstrip()
                    + f"\n\n漫长的沉寂之后，你终于在阵阵钝痛中恢复了意识（当前生命 {hero_before_clock['hp']}/{hero_before_clock['max_hp']}，仍倒在地上）。")
            elif pre_clock_status == "dying" and post_status == "dying":
                ds = hero_before_clock.get("death_success", 0)
                df = hero_before_clock.get("death_fail", 0)
                draft["observations"] = (draft.get("observations", "").rstrip()
                    + f"\n\n又过去几秒，你仍在生死线上挣扎（撑住 {ds}/3，恶化 {df}/3）。")
    from engine import knowledge_domain
    if not ck["witness_receipt"].get("withheld") and (notice := knowledge_domain.expiry_receipt(state, after)):
        ck["outcomes"].append(notice)
        _, cite = knowledge_domain.evidence(knowledge_domain.AGES_REF)[0]
        verified = ck.setdefault("evidence", list(ck["plan"].get("verified", [])))
        if not any(e["id"] == cite["id"] for e in verified):
            verified.append(cite)
    ck.update(draft=draft, world=world)
    return ck


def finalize_resolved(action_id, text, state, world, stage, ck):
    """Build the final assistant message, persist turn + snapshot to SQLite, and return snapshot."""
    if not state["party"].get("hero") and not ck["state"]["party"].get("hero"):
        scene_changed = any(ck["state"].get(field) != state.get(field) for field in ("minutes", "scene_location", "scene_positions", "combat", "enemies", "ground_items"))
        if ck["world"] != world or scene_changed or not ck.get("fixed_reply"):
            ck = local_actions.waiting_for_hero(state, world)
    if ck.get("fixed_reply") and any(op.get("op") == "prepare" for op in ck.get("plan", {}).get("ops", [])):
        spent = ck["state"]["minutes"] - state["minutes"]
        ck["world"]["elapsed"] = max(ck["world"]["elapsed"], round(world["elapsed"] + spent, 2))
    world = ck["world"]
    reply = ck.get("fixed_reply") or narration.narrate(ck["draft"], ck["plan"].get("risk", ""))
    if world.get("campaign_id", "lost_mine") != "lost_mine" and not world.get("story") and ck["state"]["party"].get("hero"):
        reply += "\n\n" + worldbook.opening(world)
        ck["state"]["scene_location"] = world["location"]
    cited = ck["plan"].get("citations", [])
    sources = [h["title"] for h in ck["sources"] if h["kind"] in ("phb", "dmg") and h["id"] in cited]
    evidence = ck.get("evidence", ck.get("plan", {}).get("verified", []))
    if ck.get("draft", {}).get("arcane_only"):
        allowed = {*rules_divination.REF.values(), rules_divination.ID_RULE}
        evidence = [e for e in evidence if e["id"] in allowed]
        sources = [h["title"] for h in ck["sources"] if h["id"] in allowed and h["id"] in cited]
    sources.extend(e["title"] for e in evidence)
    message = {"role": "assistant", "text": reply, "rolls": ck["outcomes"], "sources": list(dict.fromkeys(sources)), "evidence": evidence, "action_id": action_id}
    if ck.get("creation_discussion"):
        message["creation_discussion"] = True
    if ck.get("open_hero_builder"):
        message["open_hero_builder"] = True
    rolls_by_text = defaultdict(deque)
    for roll in ck["state"].get("rolls", [])[len(state.get("rolls", [])):]:
        if not roll.get("hidden"):
            rolls_by_text[roll["text"]].append(roll)
    matched = [rolls_by_text[line].popleft() if rolls_by_text.get(line) else {} for line in ck["outcomes"]]
    faces_by_row = [roll.get("faces") or None for roll in matched]
    repeated = [index for index, roll in enumerate(matched) if roll.get("previewed_save")]
    pending_save = ck["state"].get("fighter_save_pending")
    diamond = ck["state"].get("diamond_pending")
    if diamond and diamond.get("public_faces") and diamond != state.get("diamond_pending"):
        prompt = rules_parry.diamond_prompt(ck["state"], diamond)
        if prompt in ck["outcomes"]:
            faces_by_row[ck["outcomes"].index(prompt)] = diamond["public_faces"]
    if pending_save and pending_save != state.get("fighter_save_pending") and not pending_save["question"].get("hidden"):
        prompt = rules_parry.fighter_save_prompt(ck["state"], pending_save)
        if prompt in ck["outcomes"]:
            faces_by_row[ck["outcomes"].index(prompt)] = pending_save["question"]["faces"]
    pending = ck["state"].get("weapon_die_pending")
    if pending:
        q = pending["question"]
        prompt = rules_parry.weapon_prompt(ck["state"], pending)
        if prompt in ck["outcomes"] and q != state.get("weapon_die_pending", {}).get("question"):
            if all(face > 2 for face in q["faces"][:q["index"]]):
                faces_by_row[ck["outcomes"].index(prompt)] = q["faces"]
    parry_preview = ck["state"].get("parry_pending") or {}
    previous_preview = deque((state.get("parry_pending") or {}).get("public_rolls", []))
    if previous_preview and not parry_preview:
        for index, (line, faces) in enumerate(zip(ck["outcomes"], faces_by_row)):
            if previous_preview[0] == {"text": line, "faces": faces}:
                repeated.append(index)
                previous_preview.popleft()
                if not previous_preview:
                    break
    if repeated:
        message["previewed_roll_rows"] = repeated
    if parry_preview and parry_preview != state.get("parry_pending"):
        preview = parry_preview.get("public_rolls", [])
        message["rolls"] = [*message["rolls"], *(r["text"] for r in preview)]
        faces_by_row.extend(r["faces"] for r in preview)
    if faces_by_row:
        message["faces_by_row"] = faces_by_row
    if ck.get("private_message_query"):
        message["private_spell"] = True
    if ck.get("berry_meal_choice"):
        message["berry_meal_choice"] = ck["berry_meal_choice"]
        message["reply_options"] = ["吃一枚", "先不吃"]
    if ck["state"].get("trail_fall_choice"):
        message["reply_options"] = ["使用轻身坠", "不用轻身坠"]
    elif choice := rules_parry.pending_type(ck["state"]):
        message["reply_options"] = list(rules_parry.REPLY_OPTIONS[choice])
        if choice == "parry_pending" and ck["state"][choice]["question"].get("pools"):
            message["reply_options"] = ["使用职业骰", "使用专长骰", "保留卓越骰"]
    elif ck["state"].get("bardic_pending"):
        message["reply_options"] = ["使用诗人激励骰", "保留诗人激励骰"]
    elif ck["state"].get("precision_pending"):
        message["reply_options"] = rules_precision.reply_options(ck["state"])
    elif pending_die := ck["state"].get("spell_die_pending"):
        spell = pending_die["spell"]
        message["reply_options"] = ["使用" + spell, "保留" + spell]
    elif ck.get("reply_options"):
        message["reply_options"] = list(ck["reply_options"])
    elif (not ck["state"].get("combat", {}).get("active")
          and (ck["state"].get("party", {}).get("hero") or {}).get("status") == "stable"
          and (ck["state"].get("party", {}).get("hero") or {}).get("hp", 1) == 0):
        message["reply_options"] = ["静躺等待苏醒", "留意周围动静"]
    if ck.get("personal_recall_menu"):
        message["personal_recall_menu"] = ck["personal_recall_menu"]
    if ck.get("pickup_quantity_item"):
        message["pickup_quantity_item"] = ck["pickup_quantity_item"]
    if ck.get("release_targets"):
        message["release_targets"] = ck["release_targets"]
    if ck.get("personal_recall_question"):
        message["personal_recall_question"] = ck["personal_recall_question"]
    if not ck.get("fixed_reply") and ck.get("draft", {}).get("observations"):
        from engine import rules_group_checks
        message["scene_place"] = world["location"]
        message["scene_offset"] = len(reply) - len(ck["draft"]["observations"].strip())
        message["scene_moment"] = rules_group_checks.moment(ck["state"])
        if ck["draft"].get("relayed"):
            message["scene_relay"] = True
        message.update(ck.get("witness_receipt") or party_witnesses.settle(ck["state"], ck["plan"], ck["draft"], text))
        if ck.get("kennel_accounts"):
            message.setdefault("individual_accounts", {}).update(ck["kennel_accounts"])
            message["observation"] = True
        from dm import renown
        if not message.get("private_spell") and (notices := renown.settle(state, ck["state"], world, ck, text, action_id, message)):
            message["rolls"] = [*message["rolls"], *notices]
            proof = renown.evidence(renown.SOURCE)
            message["evidence"] = [*message["evidence"], proof]
            message["sources"] = list(dict.fromkeys([*message["sources"], proof["title"]]))
    with persistence.connection() as db:
        table = table_store.current.get()
        if table:
            table_store.attach(db)
        message["stats"] = persistence.call_totals(db, action_id)
        started = db.execute("SELECT started_ms FROM turns WHERE id=?", (action_id,)).fetchone()[0]
        if started is not None:
            message["stats"]["elapsed_ms"] = max(0, time.time_ns() // 1_000_000 - started)
        missing = db.execute("SELECT count(*) FROM api_calls WHERE turn_id=? AND (input IS NULL OR output IS NULL)", (action_id,)).fetchone()[0]
        if missing:
            message["stats"]["unreported_calls"] = missing
        cur = db.execute("UPDATE turns SET stage='done',message=?,epoch=?,checkpoint='{}' WHERE id=? AND stage=?",
                         (persistence.dump(message), world["epoch"], action_id, stage))
        if not cur.rowcount:
            raise persistence.Conflict("回合已由另一请求完成，请刷新。")
        from storage import snapshots
        snapshots.capture(db, action_id, world["epoch"])
        db.execute("UPDATE game SET state=?,world=? WHERE id=1", (persistence.dump(ck["state"]), persistence.dump(world)))
        if table:
            table_store.sync(db, ck["state"]["party"].get("hero"), world, table)
    return projection.snapshot()
