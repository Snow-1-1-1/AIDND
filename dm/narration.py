"""Scene narration orchestrator delegating prompts, guards, and review to submodules."""
import re

from adventures import hooks as adventure_hooks
from books import library
from dm import (
    check_request,
    interactions,
    narration_guards,
    narration_prompts,
    narration_review,
    retrieval,
    scene_doors,
    scene_position,
    text_match,
    worldbook,
)
from engine import (
    checks,
    custody as custody_state,
    entourage,
    rules_alarm,
    rules_conditions,
    rules_divination,
    rules_downtime,
    rules_effects,
    rules_exploration_magic,
    rules_goodberry,
    rules_help,
    rules_hex,
    rules_images,
    rules_inspiration,
    rules_message,
    rules_minor_magic,
    rules_mobility,
    rules_ranger,
    rules_silence,
    rules_sleep,
    rules_stabilizing,
    rules_web,
    spell_material_story,
    trade as library_trade,
    world_clock,
)
from llm import deepseek

# Backwards-compatible public & test re-exports
MEMORY_SCHEMA = narration_prompts.MEMORY_SCHEMA
recall_terms = narration_prompts.recall_terms
observe_intent = narration_prompts.observe_intent
public_scene = narration_prompts.public_scene
play_scene = narration_prompts.play_scene
wager_scene = narration_prompts.wager_scene
_plain_prose_fallback = narration_prompts._plain_prose_fallback
narrate = narration_prompts.narrate

scene_paragraphs = narration_guards.scene_paragraphs
_norm_sentence = narration_guards._norm_sentence
_bigram_jaccard = narration_guards._bigram_jaccard
_detect_repetition = narration_guards._detect_repetition
align_witnesses = narration_guards.align_witnesses
clean_scene_labels = narration_guards.clean_scene_labels
return_time = narration_guards.return_time
attach_clues = narration_guards.attach_clues
_validate_scene = narration_guards._validate_scene
mechanical_request = narration_guards.mechanical_request
starts_adventure = narration_guards.starts_adventure
_soft_check = narration_guards._soft_check

_needs_review = narration_review._needs_review
_review_scene = narration_review._review_scene
remember = narration_review.remember

_DOWNTIME_CHAT_TERMS = ("并问", "顺便", "说起", "套话", "打听", "暗中", "观察", "讨论", "探听", "约定", "留意", "谈谈")
_WAKE_CHAT_TERMS = ("问", "打听", "交谈", "聊天", "告诉", "我说", "顺便", "观察", "检查")
_THUNDER_TERMS = ("雷鸣", "巨响", "响声", "雷声", "听见", "听到")
_REVISIT_TERMS = ("回访", "赴约", "上次", "昨天", "同一家")
_TIME_ACTION_TERMS = ("等待", "等到", "前往", "赶路", "旅行", "行军", "休息", "分钟后", "小时后", "直到")
_CUSTODY_PROMISE_TERMS = ("保管", "留在", "留置", "不碰", "不动", "不交", "原处", "原位", "代管")
_OFFER_QUERY_TERMS = ("买", "卖", "收购", "报价", "多少钱", "价钱", "价码", "还价", "议价", "出价")

_COMBAT_ACTIONS = {
    "monster_action", "cast", "attack", "move", "stand", "pickup", "turn", "start_combat",
    "end_combat", "effect", "use", "resource", "feature", "ruling", "end_concentration",
    "death_save", "stabilize", "charges", "scene_object", "tactic",
    "light_object", "dismiss_light", "dancing_lights", "read_magic", "wake_sleep",
    "berry", "jump", "step_wind",
}
_SHEET_FIELDS = (
    "name", "class", "race", "level", "subclass", "background", "hp", "max_hp", "temp_hp",
    "status", "conditions", "concentration", "slots", "slot_max", "spells", "prepared", "xp",
    "inventory", "roleplay", "inspiration", "hands", "armor", "shield",
)


class InvalidScene(deepseek.ModelError):
    """All scene drafts failed validation."""


def _narrator_card(c):
    row = {f: c.get(f) for f in _SHEET_FIELDS if c.get(f) not in (None, "", []) or f in ("name", "hp", "max_hp", "status")}
    active_fx = list(dict.fromkeys(e["name"] for e in c.get("effects", []) if isinstance(e, dict) and e.get("name")))
    if active_fx:
        row["active_effects"] = active_fx
    return row


def _build_scene_request(ctx, plan, public, rolls, state):
    """Assemble the structured narrator request payload and return (request, recognition, material_uses, early_return, anchored_time)."""
    lens = (
        retrieval.survey_context(ctx)
        if ctx.get("此处原模组与实际变化") and retrieval.ordinary_survey(ctx.get("输入", ""), state)
        and all(o.get("op") == "check" for o in plan.get("ops", []))
        else ctx
    )
    request = {k: v for k, v in lens.items() if k not in ("权威角色与战局", "资料摘录", "_prior_secrets", "_registered_story", "_engine_settled")}
    before_min = ctx.get("累计游戏分钟", 0)
    after_min = max(before_min, state.get("minutes", 0))
    request["当前世界时间"] = world_clock.summary(after_min)
    if after_min > before_min:
        request["本轮开始世界时间"] = world_clock.summary(before_min)
    if (leg := state.get("travel", {}).get("hero_last", {})).get("arrived") and any(op.get("op") == "travel" for op in plan.get("ops", [])):
        request["抵达现场"] = "已到达" + leg["location"] + "。演出角色看见的场所及可互动对象。"
    if route := state.get("road_journey"):
        request["已结算护送路程"] = {"当前路段": route.get("section"), "累计里程": route.get("miles", 0), "距转入小径里数": max(0, route.get("turnoff_miles", 0) - route.get("miles", 0))}
    if not any(op.get("op") == "cast" for op in plan.get("ops", ())):
        request["施法边界"] = "本轮未执行新施法。不得把玩家意图演成法术喷发、命中或伤害；既有效果仅按已结算结果描写。"
    if hero := state["party"].get("hero"):
        request["第二人称视角"] = f"本轮的「你」就是{hero['name']}。"
        if hero.get("status") == "stable":
            request["危急状态推进"] = (
                f"{hero['name']}当前伤势已稳定但仍处于昏迷（生命 0/{hero.get('max_hp')}，状态栏：{hero.get('conditions') or '无'}）。"
                "严禁重复上一轮的开头句式或比喻（例如反复用同一句写黑暗裹身）；也不要搬出“按规则”“擒抱”“失能”等桌面术语，用日常白话描写浑身使不上劲即可。"
                "若附近仍有敌人逗留，须在 1 至 2 回合内果断推动它们的去留或处置（搜身、离去、呼喊同伴等），不要原地停顿 0 分钟打转；"
                "一旦直接危险退去且眼下无人施救，在正文末尾自然告知玩家流血已止但一时醒不过来，可以选择「静躺等待苏醒」熬过昏迷，或继续留意周围动静。"
            )
        elif hero.get("status") == "dying" or hero.get("hp", 1) <= 2:
            request["危急状态推进"] = (
                f"{hero['name']}当前状态为 {hero.get('status')}（生命 {hero.get('hp')}/{hero.get('max_hp')}，状态栏：{hero.get('conditions') or '无'}）。"
                "严禁与上一轮逐字复读相同描写；若角色已恢复至 1 点以上生命且状态为 alive，说明意识已恢复、可重新开口或挣扎行动；"
                "若仍濒死/重伤，每轮须让同伴急救、敌人逼近/喊话或伤势变化推动局势向前。"
            )
    if shared := ctx.get("权威角色与战局", {}).get("仅当前交谈对象亲历的双方私语"):
        request["当前交谈对象可以回忆的双方私语"] = shared
        if acoustic := ctx["权威角色与战局"].get("沉默术对本轮对白的影响"):
            request["已按现场位置结算的声音传播"] = acoustic
        request["现场交谈"] = {
            "地点": ctx["当前地点"], "双方": ctx["权威角色与战局"].get("这次交谈的双方", []),
            "旁听者": "当面复述只表示向提问者开口。描述第三者的目光、反应或听闻前，核对当前地点已有的现场记录。担心泄密可以由说话者自己表达。",
        }
        if (distance := scene_position.speaker_distance(ctx, state)) is not None:
            request["现场交谈"]["结算后双方相距（尺）"] = distance
        request["私语与本轮交谈"] = "记录中发送者和接收者的方向必须保留。玩家当面提问时使用现场对白；只有本轮明确发动并成功结算了能力才能描述新的心灵传话。对方愿意复述时引用亲历原话，拒绝或转移话题时用可观察的言行表现。"
    if (authorized := adventure_hooks.for_campaign(ctx).observation_permissions(ctx)) is not None:
        request["受托货车旁的玩家选择"] = {"已明确选择": sorted(authorized), "本轮边界": "照实描述玩家察看的牛、车和缰绳。亲自握缰、登车及驾车离开分别由玩家选择。"}
    secrets = [m["topic"] for m in ctx.get("世界档案", []) if m["kind"] == "secret"]
    if secrets:
        request["可复用的伏笔"] = {"已有秘密名称": secrets, "登记": "发现新迹象时，clue.anchor 逐字取对应秘密名称。尚不清楚关系的现场发现可以记为 event。"}
    request["资料摘录"] = [h for h in ctx["资料摘录"] if h["kind"] == "campaign" and h in lens["资料摘录"] or h["id"] in plan.get("citations", [])]
    here = state.get("scene_location") or ctx.get("当前地点", "")
    request.update(
        规则意图=plan, 公开结果=public, 本次全部骰子=rolls,
        结算后队伍={k: _narrator_card(c) for k, c in state["party"].items()},
        结算后战局=state.get("combat"),
        现场探索法术=rules_exploration_magic.context(state, ctx.get("当前地点", state.get("scene_location", ""))),
    )
    if ground := retrieval.visible_ground(state, here):
        request["结算后现场地面物件"] = ground
    if pending_tx := custody_state.active_pending(state, here, state.get("minutes", 0)):
        request["待交接实物（尚未入账）"] = pending_tx
    if escrowed := custody_state.active_escrow(state):
        request["当前抵押托管在外（不在背包）"] = escrowed
    if ent_view := entourage.projection(state, here):
        request.update(ent_view)
        request["随行载具与人员规则"] = "status 为 following 的载具与随行NPC正随队伍一起在当前地点同行，status 为 parked/waiting 的留在各自标注地点；叙述现场与行程时必须严格保持一致，严禁让随行载具或车夫/随行NPC无故消失或突然闪现。"
    if ff := check_request.fail_forward_context(state, here):
        request.update(ff)
    ops = plan.get("ops", [])
    affected = [o.get("merchant") for o in ops if o.get("op") == "trade"]
    affected.extend(o.get("npc") for o in ops if o.get("op") == "social_request")
    ctx["本轮利益交锋对象"] = [name for name in affected if isinstance(name, str) and name]
    if ctx["本轮利益交锋对象"]:
        request["本轮利益交锋对象"] = ctx["本轮利益交锋对象"]
    stunned = [c["name"] for c in state["party"].values() if "震慑" in rules_conditions.all_names(c)]
    if stunned:
        request["受震慑的队员"] = {
            "队员": stunned, "状态原文": library.read("phb:r292-295")["text"],
            "交谈记录": "按实际发生的方向分别写明谁说了原话、谁尝试回应、回应是否成句；事件标题与见证正文须描述同一结果。",
        }
    if state.get("combat", {}).get("active"):
        request.update(retrieval.combat_observations(state))
        unseen = set(state.get("enemies", {})).intersection(state["combat"].get("positions", {})).difference(request["可见敌人的武器记录"])
        if unseen:
            request["规则意图"] = {"citations": plan.get("citations", [])}
            request["当前感知边界"] = "至少有一名敌人当前不可见。只有列入可见敌人记录的对手才可描写身体、动作或兵器。等待时可以写主角自身的动作和现场环境，停在当前回合，敌人的新动作须有行动回执。"
            if any(o.get("op") == "use" and o.get("name") in {"闪避", "回避"} for o in ops):
                request["回避生效条件"] = library.read("phb:r192-1526")["text"]
    if state.get("combat", {}).get("active") or any(o.get("op") == "equip" for o in ops):
        request["装备描写"] = "按结算后队伍的 hands 和 armor 描写当前手持及穿戴。敌方武器以武器记录和已见场景为据。手持物未确认时，直接描写脚步、身体接触、姿态或表情，略去手中物件。"
    if text_match.has_any(ctx.get("输入", ""), _THUNDER_TERMS):
        witnesses = [
            {"角色": c["name"], **c["thunder_witness"]}
            for k, c in rules_effects.all_units(state).items()
            if c.get("thunder_witness") and rules_divination.where(state, k) is not None
        ]
        if witnesses:
            request["最近雷鸣的个人听闻"] = witnesses
            request["回答听闻问题"] = "听见者亲历的是一声雷霆巨响。方位、具体成因、施法者身份、其他人的感受各须另有见闻才可说出；角色可以就自己没有把握的细节坦言不清楚。"
    recognition = None
    if any(o.get("op") == "check" and o.get("skill") == "历史" for o in ops):
        refs = [h["text"] for h in request["资料摘录"] if h.get("kind") == "campaign" and "历史" in h["text"]]
        if refs:
            recognition = {"现场原文": refs, "已见事实": [m["text"] for m in ctx.get("世界档案", []) if m.get("visible") and m.get("place") == ctx.get("当前地点")]}
            request["历史检定叙事"] = "依实际骰据讲述角色凭记忆想起的知识。本轮新揭示的内容限于检定对应的原文。实际物证及现场变化的成因只沿用已经确立的事实。"
    material_uses = plan.get(spell_material_story.FIELD, [])
    if rules_help.request_ops(ops) or any(isinstance(row, dict) and row.get("assisted_by") for row in rolls):
        request["合作的实际结果"] = "区分谁帮忙和谁做了检定，只描写公开结果支持的配合与成败。单独一次协助尚未完成那项任务。"
        request["调查所得"] = "可见的纹路、当事人的原话等可记作 event 并逐字摘取现场见证。若要把所得写成真实剧情线索，须同时提供它指向的既有秘密、模组原文，或有行动者、动机及两条调查途径的新秘密。"
    if any(o.get("op") == "jump" for o in ops):
        request["跳跃回执"] = {o.get("actor", "hero"): checks.actor(state, o.get("actor", "hero")).get("last_jump") for o in ops if o.get("op") == "jump"}
        request["跳跃场景"] = "按回执描述实际的助跑与腾跃尺数。已在场的队员可说话、开玩笑或做手势回应。队员若也完成跳跃或跨越障碍，须有他们自己的跳跃回执。"
    if material_uses:
        request["施法描写依据"] = "规则意图中的实际施法用物来自施法时的行囊和选择。描写该实物；若使用法器替代，则以法器和法术效果来呈现施法。"
    if any(r.get("group_check") for r in rolls if isinstance(r, dict)):
        request["团体结果"] = "以实际总通过人数裁定全队共同面对的事。单个成员骰低仍能受益于他人。先攻中尚未完成的任务等待下一位。玩家只做了观察或选路时，让他们自己决定是否出发。暗掷只讲实际可觉察的后果。"
    if text_match.has_any(ctx.get("输入", ""), _REVISIT_TERMS) or re.search(r"按.{0,8}约定", ctx.get("输入", "")):
        commitments = [
            (name, f["fact"]) for name, p in ctx.get("主线与人物", {}).get("相关人物档案", {}).items()
            for f in p.get("当前事实", []) if f.get("field") == "承诺" and f.get("fact")
            and (f.get("place") == ctx.get("当前地点") or name in ctx["输入"])
        ]
        if commitments:
            request["回访时仍须核对的承诺"] = commitments
            request["回访现场"] = "逐项核对承诺中物品的位置、保管人和可做的操作。人物在约定范围内展示见闻；若已发生违约或转移，须有具体事件依据。保留现场物件最近一次可确认的位置。"
    request["本地幻象"] = rules_images.context(state, ctx.get("当前地点", state.get("scene_location", "")), public=True)
    minor = rules_minor_magic.context(state, state.get("scene_location", ""))
    if any(minor.values()):
        request["当前地点的戏法后果"] = minor
    if state.get("silence_areas"):
        request["声音传播"] = rules_silence.context(state, ctx.get("当前地点", state.get("scene_location", "")))
        request["已确认整体在球内且免疫雷鸣的物件"] = rules_silence.covered_objects(state, state.get("scene_location", ""))
        request["现场听觉"] = "请按声源及听者当时位置叙述；区域中无法发声、声音无法传入。手势、字迹、脚印和视线仍可用于行动。位置不明不可擅自断言对方听到。"
    if (any(o.get("op") == "wake_sleep" or o.get("spell") == rules_sleep.NAME for o in ops)
            or any(rules_sleep.sleeping(c) for c in rules_effects.all_units(ctx.get("权威角色与战局", {})).values())):
        request["睡眠术结算后可见状态"] = {
            c["name"]: sorted(rules_conditions.all_names(c)) for c in rules_effects.all_units(state).values()
            if not c.get("concealed") and rules_sleep.present(state, c)
        }
        request["唤醒后续"] = "仍倒地者可睁眼或说话。站立、捡拾或重新装备先前掉落的武器各按真实行动结算；别提前替他们进行这些动作。"
    if request["本地幻象"] or any(o.get("op") == "image_interact" for o in ops):
        request["幻象叙事依据"] = "本轮施法只产生影像。只有 image_interact 实际执行过，才叙述这次接触或调查。别提前代人穿触，不公开NPC未说出口的判断。"
        request["本次全部骰子"] = [roll for roll in rolls if not isinstance(roll, dict) or not roll.get("hidden")]
    if state["party"] and (ref := library.read(rules_inspiration.GAIN)):
        request["扮演激励"] = {"依据": ref["text"][:550], "裁定": "若本轮人物的实际行动体现特点、牵绊或缺点，可酌情给出 inspiration_awards 数组，每项为 actor、reason、witness（场景连续原句）。仅提出索要激励、填写设定或转述以往事迹不会获得奖励。"}
    if any(o.get("op") == "arcane_observe" or o.get("spell") in rules_divination.SPELLS for o in ops):
        elapsed = max(0, state["minutes"] - ctx["权威角色与战局"]["minutes"])
        if all(o.get("op") in {"arcane_observe", "arcane_clue", "equip"} or o.get("op") == "cast" and o.get("spell") in rules_divination.SPELLS for o in ops):
            return request, recognition, material_uses, {"observations": "\n".join(public), "minutes": elapsed, "location": ctx["当前地点"], "memories": [], "canonical_scene": True, "arcane_only": True}, None
        request["侦察所得"] = [v for v in state.get("arcane_history", []) if v["at"] >= ctx["权威角色与战局"]["minutes"]][-8:]
        request["侦察叙事"] = "仅呈现本轮公开结果给出的存在、位置、灵光或物件使用属性；保留幕后身份、隐藏物品、诅咒、阵营及动机。未给出学派时不推测。鉴定不等于同调或取得物品。"
    if any(o.get("op") == "travel" for o in ops):
        request["权威行程"] = state.get("travel", {}).get("last", {})
        request["行程叙事"] = "按结算的地点、时间和里程叙述。目的地未抵达时，停在途中供玩家选择；不能宣布获得未入账的物品。"
        if section := request["权威行程"].get("road_section"):
            request["本段实际道路"] = section + "。大公路向南，转入三猪小径后才向东；按当前位置写作，途中可见的细节与下一处决策留给现场。"
    early_opening, anchored_time = adventure_hooks.for_campaign(ctx).opening_create_frame(request, ctx, ops, public, starts_adventure(ctx.get("输入", "")))
    if early_opening is not None:
        return request, recognition, material_uses, early_opening, anchored_time
    combat_actions = set(_COMBAT_ACTIONS)
    if any(o.get("op") in {"cast", "revive"} for o in ops):
        combat_actions.update({"equip", "book_binding", "book_progress", "revive"})
    if plan.get("intrinsic_time_only") or ops and all(o.get("op") in combat_actions for o in ops) and not text_match.has_any(ctx.get("输入", ""), _TIME_ACTION_TERMS):
        anchored_time = max(0, state.get("minutes", 0) - ctx.get("权威角色与战局", {}).get("minutes", 0))
        request["本轮引擎时长"] = f"{anchored_time}分钟。停在行动刚刚结算的时刻，保留仍在持续的效果。"
    return request, recognition, material_uses, None, anchored_time


def resolve(ctx, plan, public, rolls, state, *, people=None, observation=None):
    if plan.get("unrolled") and not plan.get("ops"):
        return {"observations": plan["unrolled"], "location": ctx["当前地点"], "minutes": 0, "memories": [], "canonical_scene": True}
    if facts := observation:
        return {"observations": play_scene(facts)["scene"], "location": facts["地点"], "minutes": 0, "canonical_scene": True}
    if wager := next((o for o in plan.get("ops", []) if o.get("op") == "wager"), None):
        return wager_scene(ctx, wager, public, state, people)
    if (plan.get("stationary_dodge") and plan.get("ops") == [{"op": "use", "name": "回避"}]
            and state["party"]["hero"].get("dodging") and state["combat"].get("active")
            and state["combat"]["order"][state["combat"]["index"]] == "hero" and not rolls):
        observations = retrieval.combat_observations(state)
        enemies_present = state["enemies"].keys() & state["combat"]["positions"].keys()
        if enemies_present and not observations["可见敌人的武器记录"] and not observations["听声辨位所得战线位置（尺）"]:
            return {"observations": "你留在原地，调整站姿准备闪避。眼下看不见对手的动作。你的动作已用，回合仍在继续。",
                    "minutes": 0, "location": ctx["当前地点"], "memories": [], "canonical_scene": True, "limited_perception": True}
    if whisper := rules_message.private_scene(ctx, plan, state):
        return whisper
    pre_scene, ctx = interactions.resolve_scene_override(ctx, plan, public, rolls, state, phase="pre_world")
    if pre_scene is not None:
        return pre_scene
    if bridge_turn := adventure_hooks.for_campaign(ctx).turn_override_scene(ctx, state, plan, public):
        return bridge_turn
    from dm import stonework_scene
    if stone_scene := stonework_scene.resolve(ctx, plan, public, rolls, state, people, resolve):
        return stone_scene
    post_scene, ctx = interactions.resolve_scene_override(ctx, plan, public, rolls, state, phase="post_world")
    if post_scene is not None:
        return post_scene
    if vigil := rules_sleep.wait_scene(ctx, plan, state):
        return vigil
    if berries := rules_goodberry.wait_scene(ctx, plan, state):
        return berries
    if web_scene := rules_web.scene(ctx, plan, public, state):
        return web_scene
    if hex_scene := rules_hex.scene(ctx, plan, public, state):
        return hex_scene
    if plan.get("seeking_research"):
        ctx = {**ctx, "世界档案": retrieval.witnessed_memories(ctx),
               "_prior_secrets": {}, "资料摘录": [h for h in ctx.get("资料摘录", []) if h.get("kind") != "campaign" or h.get("id") == ctx.get("此处原模组与实际变化", {}).get("冒险原文")]}
    if result := rules_downtime.research.resolved_scene(ctx, plan, public, state):
        further = [o for o in plan["ops"] if not (o.get("op") == "downtime" and o.get("mode") == "research")]
        conversation = re.search(r"并问|顺便问|再问|并对.{1,9}说|然后.{0,8}(?:道谢|谈谈|聊聊|询问)", ctx.get("输入", ""))
        if not further and not conversation:
            return result
        clean = {**ctx, "世界档案": retrieval.witnessed_memories(ctx),
                 "_prior_secrets": {}, "资料摘录": [h for h in ctx.get("资料摘录", []) if h["kind"] != "campaign"]}
        clean.pop("此处原模组与实际变化", None)
        rest = {k: plan[k] for k in ("verified", "citations", "intrinsic_time_only", "road_scene", "requested_check_results") if k in plan}
        rest.update(ops=further, guidance="调查已有公开收据。继续处理玩家本轮另行选择的行动。")
        extra = resolve(clean, rest, public, rolls, state, people=people)
        if result["observations"] not in extra["observations"]:
            extra["observations"] = result["observations"] + "\n\n" + extra["observations"]
        extra["memories"] = [*result["memories"], *extra.get("memories", [])]
        return extra
    if (plan.get("ops") and all(o.get("op") in {"downtime", "recuperate"} or plan.get("booked_lesson") and o.get("op") == "advance" for o in plan["ops"]) and public
            and not text_match.has_any(ctx.get("输入", ""), _DOWNTIME_CHAT_TERMS)):
        line = "\n".join(public)
        return {"observations": line, "location": ctx["当前地点"], "minutes": state["minutes"] - ctx["权威角色与战局"]["minutes"],
                "canonical_scene": True, "memories": [{"kind": "event", "topic": "休整期间的进度", "text": line, "witness": line, "source": "现场", "audience": "hero"}]}
    if waypoint := adventure_hooks.for_campaign(ctx).travel_waypoint_scene(state, ctx, plan):
        return waypoint
    if traced := rules_ranger.trace_scene(ctx, plan, state, public):
        return traced
    if lore := rules_ranger.ordinary_lore(ctx, plan, state):
        return lore
    if road_draft := adventure_hooks.for_campaign(ctx).road_scene_draft(plan, public):
        return road_draft
    if plan.get("declined_spell") and not plan.get("ops"):
        return {"observations": plan["declined_spell"], "minutes": 0, "location": ctx["当前地点"], "memories": [], "canonical_scene": True}
    if (len(plan.get("ops", [])) == 1 and plan["ops"][0].get("op") == "wake_sleep" and public
            and not text_match.has_any(ctx.get("输入", ""), _WAKE_CHAT_TERMS)):
        elapsed = state["minutes"] - ctx["权威角色与战局"]["minutes"]
        return {"observations": "\n".join(public), "minutes": elapsed, "location": ctx["当前地点"], "memories": [], "canonical_scene": True}
    if plan.get("recap") and not plan.get("ops") and (result := recall_terms(ctx)):
        return result

    ops = plan.get("ops", [])
    request, recognition, material_uses, early_return, anchored_time = _build_scene_request(ctx, plan, public, rolls, state)
    if early_return is not None:
        return early_return
    minimum = return_time(ctx)
    if minimum:
        request["经过时间下限"] = f"此刻已赴次日的约，包含中间等待，合计至少 {minimum:g} 分钟。"
    from dm import town_visit
    if town_visit.fits(ctx):
        request["拜访现场"] = "玩家已经说出口的问题，请在本轮演出店主的实际回应。若不愿透露姓名或修理活，也让玩家听到或看到对方的反应。"
    for attempt in range(3):
        work_guide = rules_downtime.OFFER_SCHEMA if ("downtime" in ctx.get("protocol_intents", ()) or rules_downtime.INTEREST.search(ctx.get("输入", ""))) else ""
        if ctx.get("本桌组织往来"):
            from dm import renown
            work_guide += "\n" + renown.GUIDE
        if ctx.get("已见门扇") or "门" in ctx.get("输入", ""):
            work_guide += "\n" + scene_doors.GUIDE
        draft = deepseek.ask(retrieval.PRINCIPLES + "\n" + MEMORY_SCHEMA + worldbook.SCHEMA + work_guide, deepseek.ordered_payload(request), stage="场景与记忆", max_tokens=3400)
        try:
            if anchored_time is not None:
                draft["minutes"] = anchored_time
            if minimum and isinstance(draft.get("minutes", 0), (int, float)):
                draft["minutes"] = max(draft["minutes"], minimum)
            clean_scene_labels(draft)
            align_witnesses(draft, allow_fallback=attempt == 2)
            attach_clues(draft, ctx, allow_observation=attempt == 2, settled_spell_die=bool(attempt and plan.get("settled_spell_die")),
                         settled_assistance=attempt == 2 and any(row.get("assisted_by") and not row.get("hidden") for row in rolls))
            journey_miles = _validate_scene(draft, ctx, state, last_attempt=attempt == 2)
            if attempt < 2 and not plan.get("recap"):
                _detect_repetition(draft, ctx)
            _soft_check(attempt, spell_material_story.validate, draft, material_uses)
            _soft_check(attempt, rules_mobility.verify_scene, draft, state, ops)
            _soft_check(attempt, rules_stabilizing.verify_scene, draft, state, ops)
            try:
                scene_doors.validate(draft, ctx)
            except ValueError:
                if attempt < 2:
                    raise
                draft.pop("door_notes", None)
            _soft_check(attempt, rules_alarm.check_scene, state, draft, public)
            from dm import memory_topics
            try:
                memory_topics.validate_scene(draft, ctx.get("输入", ""), max(draft.get("minutes", 0), state.get("minutes", 0) - ctx.get("权威角色与战局", {}).get("minutes", 0)), ops)
            except ValueError:
                if attempt < 2:
                    raise
                draft["memories"] = [m for m in draft.get("memories", []) if isinstance(m, dict) and m.get("kind") == "secret"]
            _soft_check(attempt, check_request.verify_scene, draft, plan)
            from engine import rules_contests, rules_group_checks
            _soft_check(attempt, rules_contests.verify_scene, draft, rolls)
            _soft_check(attempt, rules_group_checks.verify_scene, draft, rolls)
            adventure_hooks.for_campaign(ctx).validate_scene_post(ctx, draft, state, ops, rolls)
            _soft_check(attempt, rules_images.check_scene, draft, state, ops, ctx.get("输入", ""))
            try:
                rules_inspiration.validate_awards(draft, state, ctx.get("输入", ""))
            except ValueError:
                if attempt < 2:
                    raise
                draft["inspiration_awards"] = []
            try:
                worldbook.validate(draft, ctx, last_attempt=attempt == 2)
            except ValueError:
                if attempt < 2:
                    raise
                draft["npc_updates"] = []
                draft["storyline"] = {"route": ctx.get("主线与人物", {}).get("当前路线", "主线")}
            if people is not None and draft.get("npc_updates"):
                if attempt == 2:
                    cleaned_updates = []
                    for row in draft["npc_updates"]:
                        try:
                            cleaned_updates.extend(worldbook.canonical_people(people, [row], place=draft.get("location") or ctx["当前地点"], scene=draft["observations"]))
                        except ValueError:
                            continue
                    draft["npc_updates"] = cleaned_updates
                else:
                    draft["npc_updates"] = worldbook.canonical_people(people, draft["npc_updates"], place=draft.get("location") or ctx["当前地点"], scene=draft["observations"])
            try:
                worldbook.apply_route(draft, ctx)
            except ValueError:
                if attempt < 2:
                    raise
                draft["storyline"] = {"route": ctx.get("主线与人物", {}).get("当前路线", "主线")}
            custody = [row for row in request.get("回访时仍须核对的承诺", []) if text_match.has_any(row[1], _CUSTODY_PROMISE_TERMS)]
            hearing = request.get("最近雷鸣的个人听闻")
            if hearing or recognition or custody or ctx.get("权威角色与战局", {}).get("沉默术对本轮对白的影响") or _needs_review(ctx, plan, public, state, draft):
                _review_scene(ctx, plan, public, state, draft, custody=custody, recognition=recognition, hearing=hearing, journey_miles=journey_miles)
            if not draft.get("offers") and not any(o.get("op") == "trade" for o in plan.get("ops", [])):
                if library_trade._prices(draft["observations"]) and text_match.has_any(ctx["输入"], _OFFER_QUERY_TERMS):
                    parsed = deepseek.ask(
                        "从店主的实际发言中登记仍待玩家接受的具体报价。只采信本轮店主提出的金额。"
                        "没有确定报价则返回 JSON {\"offers\":[]}。否则返回 offers 数组，单项含 actor(hero/companion)、"
                        "side(buy表示主角买,sell表示主角卖)、merchant、item(手册中的物品名)、lots(份数)、"
                        "amount_cp(总铜币价)、witness(逐字复制场景中含金额的连续原句)。"
                        "买卖标的可以由玩家本轮提问确定。不得用玩家声称的价格作依据。",
                        {"场景": draft["observations"], "玩家提问": ctx["输入"]}, temperature=0,
                    )
                    draft["offers"] = parsed.get("offers", [])
            accepted = dict(state)
            try:
                library_trade.record_offers(accepted, draft, ctx)
            except ValueError:
                if attempt < 2:
                    raise
                draft["offers"] = []
            try:
                custody_state.record_pending(accepted, draft, ctx)
            except ValueError:
                if attempt < 2:
                    raise
                draft["transfers"] = []
            if work_guide or state.get("downtime_offers"):
                try:
                    rules_downtime.record_offers(accepted, draft, ctx)
                except ValueError:
                    if attempt < 2:
                        raise
                    draft["work_offers"] = []
            for key in ("market_offers", "downtime_offers", "pending_transfers"):
                if key in accepted:
                    state[key] = accepted[key]
            for field in ("trail_witnesses", "personal_observer"):
                draft.pop(field, None)
            draft["canonical_scene"] = True
            if "当前感知边界" in request:
                draft["limited_perception"] = True
            return draft
        except ValueError as exc:
            request["修正要求"] = str(exc)
            request["刚才的草稿"] = draft
    from engine import ability_sources
    if len(ops) == 1 and ops[0].get("op") == "contest" and re.search(ability_sources.VOICE_MIMIC, ctx["输入"]):
        from engine import rules_contests
        pairs = list(rules_contests.pairs(rolls))
        if len(pairs) == 1:
            left, right = pairs[0]
            skills = [side.get("skill") for side in (ops[0], ops[0].get("opponent", {}))]
            if set(skills) == {"洞悉", "欺瞒"}:
                listener = (left, right)[skills.index("洞悉")]
                line = rules_contests.voice_verdict(listener) + "。"
                return {"observations": line, "location": ctx["当前地点"], "minutes": 0, "memories": [], "canonical_scene": True}
    if len(ops) == 1 and ops[0].get("op") == "rest" and public:
        elapsed = max(0, state.get("minutes", 0) - ctx.get("权威角色与战局", {}).get("minutes", 0))
        return {"observations": f"你们在{ctx['当前地点']}完成了这次休息。" + " ".join(public),
                "minutes": elapsed, "location": ctx["当前地点"], "memories": [], "canonical_scene": True}
    if public or rolls or (ops and ctx.get("_engine_settled")):
        lines = [line.strip() for line in public if isinstance(line, str) and line.strip()]
        guidance = plan.get("guidance") or ""
        lines.sort(key=lambda line: line not in guidance)
        if not lines and isinstance(guidance, str):
            witnessed = [m.get("text", "") for m in retrieval.witnessed_memories(ctx)]
            lines = [line for line in witnessed if line and line in guidance]
        summary = _plain_prose_fallback(lines, state, ctx["当前地点"])
        return {"observations": summary, "minutes": 0, "location": ctx["当前地点"], "memories": [], "canonical_scene": True}
    raise InvalidScene("场景与记录未能对齐，请重试本回合或换种说法。")
