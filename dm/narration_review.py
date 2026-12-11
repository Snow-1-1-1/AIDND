"""Post-draft scene settlement review and world memory/people persistence."""
import re

from dm import narration_guards, scene_doors, scene_position, text_match, worldbook
from engine import custody as custody_state
from engine import entourage, world_clock
from llm import deepseek


_HEARING_SOUND_WORDS = ("声", "响", "磕", "碰")
_HEARING_UNCERTAIN = ("好像", "也许", "可能", "不确定", "不清楚", "说不准", "没感觉", "没有感觉")
_PURSE_PREFIXES = ("钱袋", "荷包", "腰包", "背包", "行囊", "随身")
_PURSE_SIGNAL_TERMS = ("答应", "约定", "承诺", "委托", "欠", "押", "赎", "偷", "抢", "给", "付", "收", "买", "卖", "线索", "发现", "密", "伤", "死")


def _is_low_signal_purse_echo(text):
    """Filter trivial purse-count echoes without dropping plot events, deals, or clues."""
    clean = str(text or "").strip(" 。！!；;，,")
    if not clean or len(clean) > 24:
        return False
    if text_match.has_any(clean, _PURSE_SIGNAL_TERMS):
        return False
    return (
        text_match.has_any(clean, _PURSE_PREFIXES)
        and text_match.has_any(clean, ("金币", "银币", "铜币", "铂金币", "银金币"))
        and text_match.has_any(clean, ("里有", "里是", "装有", "装着", "共有", "还有", "剩下", "只剩"))
    )


def sync_structured_people(world, state, draft, action_id):
    """Ensure active on-screen entourage, custody counterparties, and contacts enter world['people']."""
    if not isinstance(state, dict):
        return
    obs = str(draft.get("observations") or "")
    if not obs.strip():
        return
    party_names = {
        c.get("name") for c in (state.get("party") or {}).values()
        if isinstance(c, dict) and c.get("name")
    }
    people = world.get("people") or {}
    place = world.get("location", "")
    existing_updates = {
        row.get("name") for row in draft.get("npc_updates", [])
        if isinstance(row, dict) and row.get("name")
    }
    candidates = []
    for row in state.get("entourage") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name or name in party_names or name not in obs:
            continue
        role = str(row.get("role") or "随行人员").strip()
        status_label = {"following": "同行", "waiting": "在原地等候", "parked": "留守"}.get(row.get("status"), "同行")
        loc = str(row.get("location") or place).strip() or place
        candidates.append((name, "身份", role, f"{name}（{role}）目前在{loc}{status_label}。", "随行状态同步"))
    for row in (*custody_state.active_pending(state, place, state.get("minutes", 0)), *custody_state.active_escrow(state)):
        if not isinstance(row, dict):
            continue
        name = str(row.get("counterparty") or "").strip()
        if not name or name in party_names or name not in obs:
            continue
        item = str(row.get("item") or "财物").strip()
        reason = str(row.get("reason") or "实物交接").strip()
        candidates.append((name, "关系", "实物交接", f"{name}涉及「{item}」的交接或托管事宜（{reason}）。", "托管账本同步"))
    for contact in (state.get("social_contacts") or {}).values():
        if not isinstance(contact, dict):
            continue
        name = str(contact.get("name") or "").strip()
        if not name or name in party_names or name not in obs:
            continue
        if (contact.get("session") or {}).get("location") == place:
            candidates.append((name, "所在", place, f"{name}在{place}与主角交谈。", "现场交谈同步"))
    synthetic = []
    seen = set()
    for name, field, subject, fact, cause in candidates:
        if name in seen or name in existing_updates:
            continue
        seen.add(name)
        dossier = people.get(name)
        already_recorded_here = bool(
            dossier and any(h.get("turn") == action_id for h in dossier.get("history", []))
        )
        if already_recorded_here:
            continue
        synthetic.append({
            "name": name,
            "aliases": [],
            "field": field,
            "subject": subject,
            "fact": fact,
            "cause": cause,
            "source": "现场",
        })
    if synthetic:
        worldbook.record(world, {"npc_updates": synthetic}, action_id)


def _needs_review(ctx, plan, public, state=None, draft=None):
    if public or plan.get("ops"):
        return True
    if ctx.get("protocol_intents"):
        return True
    if ctx.get("time_skip") == "next_day_return":
        return True
    if state and custody_state.active_pending(state, ctx.get("当前地点", ""), state.get("minutes", 0)):
        return True
    if draft and draft.get("transfers"):
        return True
    return narration_guards.mechanical_request(ctx.get("输入", "")) or bool(
        re.search(r"(?:[两一二三四五六七八九十半\d]+\s*(?:天|日|夜|晚|周|月|小时))", ctx.get("输入", ""))
    )


def _review_scene(ctx, plan, public, state, draft, *, custody=(), recognition=None, hearing=None, journey_miles=None):
    before = ctx.get("权威角色与战局", {})
    if hearing:
        observations = " ".join(str(m.get("text", "")) for m in ctx.get("世界档案", []) if m.get("visible"))
        for quote in re.findall(r"[“「]([^”」]+)[”」]", draft.get("observations", "")):
            if re.search(r"听(?:见|到)的(?:是|却是)(?:别的|另一个|另一种)", quote) and not any(
                phrase.strip() in observations for phrase in re.split(r"[，。！？；——]", quote)
                if len(phrase.strip()) >= 4 and text_match.has_any(phrase, _HEARING_SOUND_WORDS)
            ):
                raise ValueError("听闻记录仅涉及那次雷声。没有依据的另一种声音不能作为已听见的新线索。")
            for clause in text_match.split_clauses(quote):
                if text_match.has_any(clause, _HEARING_UNCERTAIN):
                    continue
                detail = re.search(r"(?:脚下|地面|地板|石板).{0,4}(?:一震|震了|震动|颤了)|(?:头顶|脚底|背后|墙后).{0,3}(?:炸开|炸响|传来)|闷得胸口发紧", clause)
                if detail and detail[0] not in observations:
                    raise ValueError("个人听闻只确认各人是否听见雷声。删去缺少现场依据的方位或震感：" + detail[0])
    elapsed = max(0, state.get("minutes", 0) - before.get("minutes", 0))
    guide = """你核对游戏的最终叙述和记账。仅返回 JSON {"ok":true,"issues":""} 或 {"ok":false,"issues":"直接指出具体矛盾，以及应按何种已发生的事实修订"}。
引擎结算具有权威。「已发生的权威结算」既含玩家动作，也含先攻决出后敌方或同伴在非玩家回合中已实际执行的移动、攻击、施法与伤害——凡已出现在「已发生的权威结算」里的行动与伤害，正文必须如实描写，不得仅因「执行的动作」里只有 start_combat 而误判矛盾。若玩家先攻落后于敌方而被抢先行动或击倒，允许描写玩家起势、抬手准备或动作被打断（只要明确未完成施法、未产生法术效果或伤害即可），不要对此类起势描写判矛盾。只有在「已发生的权威结算」里确实未发生任何攻击或敌对施法时，才不得宣告命中、法术喷发、伤害或击倒、应停在双方就位。本轮没有trade、item或custody操作时，本轮场景不得叙述钱货已交付、物品或钱袋已经被主角收进怀里/到手/清点为更高数额，也不得叙述主角把随身物品实际交出或被NPC拿走收起；没有cast等相应操作时不能叙述本轮实际施法。若「待交接实物（尚未入账）」中仍有未结清项，正文须停留在物品摆在原处或柜台上等待交接的状态；「当前抵押托管在外（不在背包）」中的物品已不在主角行囊中。核对文本中声称的主角持有数量，不得超出「结算后行囊」实际总数（例如行囊共60枚金币时，单独清点其中50枚赎金袋属于合理子集，不算矛盾；但行囊只有10枚时不得写成拥有或清点出50枚）。provisions 是实物装载与饮食，travel.forage 仅发现当地食水；按实际扣除与分配区分现场存量、容器内水量和每人已摄入量。检查物品名称与数量、成交价（1金币=10银币=100铜币）、是否已完成、法术/生命/休息/死亡状态、行动与检定成败。已入账的成交不能叙成还在还价或让玩家再决定；不得把失败写成成功、把未花费写成已经花费。不需要在正文逐项重复引擎的数值。
检查实际经过的时间。赴约最低分钟若为正，表示玩家明确从上次现场等到次日，本轮合计包含两次会面之间的整段时间。传入的引擎耗时是本轮最低耗时，minutes是场景本轮合计；最终用两者较大值。如果行动用了更长的剧情时间，minutes必须充分包括整段。明确在旅店住了两晚后到了第三天，不可能只过去8小时；住若干晚需要跨相邻夜晚。不把过去传闻、未来期限或尚未做的计划算在本轮内。若等待被事件提前打断，则只计实际经过的时间。若「场景本轮合计分钟」达到360分钟以上（超过6小时或跨夜），正文必须明确描写这段时间的流逝或昼夜交替，不得在只写了数分钟当面交谈的场景里悄然推进数小时。同时核对正文的天色、日照、早晚与昼夜描写是否与「本轮开始世界时间」「本轮结束世界时间」相符，不得把清晨写成日落或把白昼写成深夜。
逐项核对保管承诺，逐句查正文、对白及对昨夜的追述。人物自称“一夜没动”不能抵消随后描述的触摸或重新收放。承诺不碰的物件不能凭手感获得新线索；留在原处和不触碰是两个独立条件。玩家回访问变化时，若承诺物品留在原处，场景却取出、转交或挪动，须指出原句并要求改写；允许观察、打开容器或玩家明确授权的移动。隔柜听声和看见朝外表面的痕迹都可直接发生，不能仅因观察距离近就推断曾触碰。
若传入辨认依据，核对正文及拟写入的记忆。成功可以凭知识认出原文指定的对象；新增可复查的身份证据（例如铭文、家徽、署名）须在现场原文或此前已见事实中有依据。检定只揭示身份或传说；不能顺带确认原文没有的可调查痕迹，或替既有现象补设成因（如地基被暗中撬动），除非此前事实已记载该变化。失败时保留未辨认的信息。氛围描写和人物感想不需要逐字对应。
若提供沉默术的声音传播结算，逐人检查。交谈双方可以传声时，可以选择不答，但不能把沉默区域写成说话者失声或提问者听不到的原因。旁听者可能独自在沉默区域内。
若有个人听闻记录，检查每位角色对那次巨响的陈述与待记事实。听见巨响本身仅支持听觉，不足以确认地面震动、看见声源、声音来自某个方向或其他人也听见。若另有已发生的现场见闻可支持这些陈述，则可保留；角色表达猜测或不知道也合理。继续处理玩家同时提出的动作。
不要对创作偏好、文字风格或不必重复的细节报错。未经查证的NPC消息可以作为传闻。只判定真正矛盾。"""
    start_min = ctx.get("累计游戏分钟", before.get("minutes", 0))
    end_min = start_min + max(elapsed, draft.get("minutes", 0) if isinstance(draft.get("minutes", 0), (int, float)) else 0)
    ret_min = narration_guards.return_time(ctx)
    payload = {
        "用户本轮行动": ctx.get("输入", ""), "执行的动作": plan.get("ops", []), "已发生的权威结算": public,
        "本轮玩家明确请求的已结算检定": plan.get("requested_check_results", []),
        "本轮开始世界时间": world_clock.summary(start_min), "本轮结束世界时间": world_clock.summary(end_min),
        "引擎本轮已耗分钟": elapsed, "场景本轮合计分钟": draft.get("minutes", 0),
        "赴约含跨日等待的最低分钟": ret_min,
        "本轮开始时的持续规则": [(v.get("name"), v.get("subject")) for v in before.get("book_bindings", {}).values()],
        "本轮结算后仍在的持续规则": [(v.get("name"), v.get("subject")) for v in state.get("book_bindings", {}).values()],
        "结算后行囊": {k: v.get("inventory", {}) for k, v in state.get("party", {}).items()},
        **({"待交接实物（尚未入账）": custody_state.active_pending(state, ctx.get("当前地点", ""), state.get("minutes", 0))}
           if custody_state.active_pending(state, ctx.get("当前地点", ""), state.get("minutes", 0)) else {}),
        **({"当前抵押托管在外（不在背包）": custody_state.active_escrow(state)} if custody_state.active_escrow(state) else {}),
        **entourage.projection(state, state.get("scene_location") or ctx.get("当前地点", "")),
        **({"个人听闻记录": hearing, "已有现场见闻": [m.get("text") for m in ctx.get("世界档案", []) if m.get("visible")][-8:],
            "听闻回合待记事实": draft.get("memories", [])} if hearing else {}),
        **({"辨认依据": recognition, "待记事实": draft.get("memories", [])} if recognition else {}),
        **({"沉默术的声音传播结算": before["沉默术对本轮对白的影响"], "交谈双方": before["这次交谈的双方"]}
           if before.get("沉默术对本轮对白的影响") else {}),
        "仍有效的保管承诺": custody, "实际呈现场景": draft["observations"],
    }
    if (hearing and not custody and not recognition and not elapsed and not ret_min
            and not before.get("沉默术对本轮对白的影响") and not _needs_review(ctx, plan, public)
            and not narration_guards.mechanical_request(draft["observations"])):
        guide = '复核每个人对巨响的亲历和待记事实。仅听见雷声不能证明声源、震动或其他声响。允许猜测、拒答和现场表情。核对玩家的其他要求，若捏造已完成的行动或新增线索，指出原句。返回 JSON {"ok":true,"issues":""} 或给出 ok:false 和具体修正。'
        payload = {k: payload[k] for k in ("用户本轮行动", "个人听闻记录", "已有现场见闻", "听闻回合待记事实", "实际呈现场景", "场景本轮合计分钟")}
    if journey_miles == 0 and any(op.get("op") == "rest" for op in plan.get("ops", ())):
        payload["本轮实际行车里程"] = 0
        guide += "\n原地休整可以经过时间。若正文或记忆称本轮又赶了一段路，须按零里程指出矛盾。允许回顾此前的行程。"
        payload["本轮待记事实"] = draft.get("memories", [])
    verdict = deepseek.ask(guide, payload, temperature=0, stage="结算复核", max_tokens=480)
    if verdict.get("ok") is not True:
        issue = verdict.get("issues")
        raise ValueError("依据已保存的权威结算修正叙述和日志，保留实际用于行动的时间：" +
                         (str(issue)[:700] if issue else "未确认本轮叙述与结算相符"))


def remember(world, draft, engine_minutes, action_id, *, outcomes=None, state=None):
    obs = draft.get("observations")
    if not isinstance(obs, str) or not obs.strip():
        raise ValueError("缺少可呈现的场景")
    elapsed = max(engine_minutes, min(max(0, draft.get("minutes", 0)), 525600))
    world["elapsed"] = round(world["elapsed"] + elapsed, 2)
    scene_doors.record(world, draft, world.get("location", ""), action_id)
    early = scene_position.earlier_updates(world, draft)
    if early:
        worldbook.record(world, {"npc_updates": early}, action_id)
        draft = {**draft, "npc_updates": [r for r in draft.get("npc_updates", []) if r not in early]}
    loc = draft.get("location")
    if isinstance(loc, str) and loc.strip():
        world["location"] = loc[:100]
    known = {m["topic"] for m in world["memories"] if m["kind"] == "secret"}
    rests = None if outcomes is None else {kind for kind, line in (("short", "队伍完成1小时短休。"), ("long", "队伍完成8小时长休。")) if line in outcomes}
    known_people = set((world.get("people") or {}).keys())
    known_people.update(row.get("name") for row in draft.get("npc_updates", []) if isinstance(row, dict) and row.get("name"))
    new_entries = []
    for m in draft.get("memories", [])[:24]:
        if not isinstance(m, dict) or not all(isinstance(m.get(k), str) and m[k].strip() for k in ("kind", "topic", "text", "source")):
            continue
        kind, topic = m["kind"], m["topic"][:100]
        if kind not in ("event", "npc", "thread", "secret", "clue", "ruling") or kind == "secret" and topic in known:
            continue
        visible = kind != "secret" and m.get("audience") == "hero"
        text, source = m["text"][:1000], m["source"][:250]
        if visible and draft.get("canonical_scene"):
            text = m["witness"].strip()
            if kind == "event" and _is_low_signal_purse_echo(text) and not any(name and name in text for name in known_people):
                continue
            from dm import memory_topics
            topic = m["topic"] = memory_topics.grounded(topic, text, elapsed, rests)
            departure = draft.get("_departed_scene")
            place = world["location"]
            if departure and text in obs[:departure["split"]] and text not in obs[departure["split"]:]:
                place = departure["place"]
            source = "本次亲历 · " + place
        entry = {
            "kind": kind, "topic": topic, "text": text, "source": source, "visible": visible,
            "epoch": world["epoch"], "time": world["elapsed"], "action": action_id,
        }
        if kind == "secret":
            known.add(topic)
            if m.get("actor") and m.get("motive") and m.get("evidence"):
                entry.update(actor=m["actor"], motive=m["motive"], evidence=m["evidence"])
        if m.get("witness_ids"):
            entry["witness_ids"] = m["witness_ids"]
        if kind == "clue" and m.get("anchor"):
            entry["anchor"] = m["anchor"]
        new_entries.append(entry)
    from dm import memory_topics
    world["memories"].extend(memory_topics.unique_witnessed_events(new_entries))
    worldbook.record(world, draft, action_id)
    if state is not None:
        sync_structured_people(world, state, draft, action_id)
