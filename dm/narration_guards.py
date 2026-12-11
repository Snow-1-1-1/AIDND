"""Scene draft validation, witness alignment, repetition guard, and time/mechanical checks."""
import re

from adventures import hooks as adventure_hooks
from dm import check_request, scene_position, text_match, worldbook
from engine import (
    rules_divination,
    rules_downtime,
    rules_gnomes,
    rules_goodberry,
    rules_hex,
    rules_inspiration,
    rules_recuperation,
    rules_sleep,
    rules_social,
    rules_supplies,
)


_PROMISE_SAME_TIME = ("同一时", "这个时候", "这个时辰", "此时")
_PROMISE_NEXT_DAY = ("明天", "次日", "翌日", "第二天")
_MECH_HEX_TERMS = ("诅咒", "转咒", "标记")
_MECH_HEX_BLOCKS = ("？", "?", "如果", "如何", "能否", "可不可以", "能不能", "规则")
_MECH_BERRY_VERBS = ("施放", "施展", "施法", "吃", "咽", "摘", "送", "给", "丢", "放下", "捡", "拾")
_MECH_THOUGHT_TERMS = ("表层想法", "表层思想", "表层念头", "转移读心", "抵抗读心", "搜寻思想")
_MECH_CORE_TERMS = (
    "买", "卖", "购", "收购", "付款", "交钱", "成交", "交易", "金币",
    "施放", "施展", "施法", "释放", "攻击", "射击", "掷骰", "休息", "长休", "短休",
    "升级", "装备", "建卡", "创建", "治疗", "领取", "捡", "拾", "接过", "收下",
    "收起来", "拿起", "装进包", "装进背包", "放进背包", "消耗", "售出",
)


def scene_paragraphs(scene):
    paragraphs = re.split(r"\n\s*\n", scene.strip())
    if len(paragraphs) == 1:
        paragraphs = [line.strip() for line in scene.splitlines() if line.strip()]
    return paragraphs


def _norm_sentence(text):
    return re.sub(r"[\s，,。！？!?；;：:、\"'“”‘’「」『』（）()—\-·…]+", "", str(text or ""))


def _bigram_jaccard(a, b):
    if not a or not b:
        return 0.0
    sa = {a[i:i + 2] for i in range(len(a) - 1)} if len(a) >= 2 else {a}
    sb = {b[i:i + 2] for i in range(len(b) - 1)} if len(b) >= 2 else {b}
    union = sa | sb
    return len(sa & sb) / len(union) if union else 0.0


def _detect_repetition(draft, ctx):
    obs = str(draft.get("observations") or "").strip()
    if not obs:
        return
    prev = next(
        (m.get("text", "").strip() for m in reversed(ctx.get("近期对话", []))
         if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("text"), str) and m.get("text").strip()),
        "",
    )
    if not prev:
        return
    cur_sents = [_norm_sentence(s) for s in text_match.split_sentences(obs)]
    cur_sents = [s for s in cur_sents if len(s) >= 10]
    prev_sents = [_norm_sentence(s) for s in text_match.split_sentences(prev)]
    prev_sents = [s for s in prev_sents if len(s) >= 10]
    if not cur_sents or not prev_sents:
        return
    cur_tail, prev_tail = cur_sents[-1], prev_sents[-1]
    if len(cur_tail) >= 12 and (cur_tail == prev_tail or _bigram_jaccard(cur_tail, prev_tail) >= 0.82):
        raise ValueError("本轮叙述结尾与上一轮收尾句高度重复。请换一种表达并实质推进局势变化（给出新线索、替代路径或明确局势后果），不要复读上一轮结尾。")
    if len(cur_sents) >= 2:
        repeated = sum(1 for s in cur_sents if len(s) >= 14 and any(s == p or _bigram_jaccard(s, p) >= 0.85 for p in prev_sents))
        if repeated / len(cur_sents) >= 0.6:
            raise ValueError("本轮叙述与上一轮大段内容重复。请精简重述并推进新的现场变化或抉择。")


def align_witnesses(draft, *, allow_fallback=False):
    """Recover a literal span, keeping factual words, names and negations intact."""
    scene = draft.get("observations")
    if not isinstance(scene, str) or not isinstance(draft.get("memories"), list):
        return
    def significant(char):
        return char not in "，。！？、；：‘’“’,.!?;:的了" and not char.isspace()
    paragraphs = scene_paragraphs(scene)
    for row in draft["memories"][:]:
        if not isinstance(row, dict) or row.get("audience") != "hero" or row.get("kind") == "secret":
            continue
        quote = row.get("witness")
        if isinstance(quote, str) and re.fullmatch(r"P[1-9]\d?", quote):
            idx = int(quote[1:]) - 1
            if idx < len(paragraphs):
                row["witness"] = paragraphs[idx].strip()
                continue
        if not isinstance(quote, str) or quote in scene:
            continue
        needle = "".join(c for c in quote if significant(c))
        if len(needle) >= 4 and not any(c.isdigit() for c in needle):
            matches = []
            for paragraph in paragraphs:
                indices = [i for i, c in enumerate(paragraph) if significant(c)]
                normalized = "".join(paragraph[i] for i in indices)
                start = normalized.find(needle)
                if start >= 0:
                    if normalized.find(needle, start + 1) >= 0:
                        break
                    matches.append(paragraph[indices[start]:indices[start + len(needle) - 1] + 1])
            else:
                if len(matches) == 1:
                    row["witness"] = matches[0]
                    continue
        if allow_fallback:
            terms = {needle[i:i + 2] for i in range(max(0, len(needle) - 1))}
            scored = [(sum(1 for t in terms if t in p), p) for p in paragraphs if len(p.strip()) >= 4]
            best = max(scored, key=lambda x: x[0], default=(0, ""))
            if best[0] >= 2:
                row["witness"] = best[1].strip()
                if row.get("kind") == "clue":
                    row["kind"] = "event"
                    row.pop("anchor", None)
            else:
                draft["memories"].remove(row)


def clean_scene_labels(draft):
    scene = draft.get("observations")
    if not isinstance(scene, str):
        return
    scene = re.sub(r"(?:\n\s*P[1-9]\d?[ \t]*)+\s*\Z", "", scene)
    draft["observations"] = scene
    markers = list(re.finditer(r"(?m)^[ \t]*P(\d{1,2})[ \t.:：、]+", scene))
    if len(markers) < 2 or [int(m[1]) for m in markers] != list(range(1, len(markers) + 1)):
        return
    paragraphs = [scene[m.end():markers[i + 1].start() if i + 1 < len(markers) else len(scene)].strip() for i, m in enumerate(markers)]
    if not all(paragraphs):
        return
    draft["observations"] = "\n\n".join(([scene[:markers[0].start()].strip()] if scene[:markers[0].start()].strip() else []) + paragraphs)
    for row in draft.get("memories", []) if isinstance(draft.get("memories", []), list) else []:
        if isinstance(row, dict) and isinstance(row.get("witness"), str):
            row["witness"] = re.sub(r"^P\d{1,2}[ \t.:：、]+", "", row["witness"]).strip()


def return_time(ctx):
    text = ctx.get("输入", "")
    time_skip = ctx.get("time_skip")
    if time_skip == "none":
        return 0
    if time_skip != "next_day_return":
        if not re.search(r"(?:第二天|次日|翌日|隔天|明天).{0,14}(?:回到|回来|回访|重返|来访|拜访|赴约|登门)|(?:等到|一直等到)(?:第二天|次日|翌日|明天)", text):
            return 0
        if re.search(r"如果|假如|(?:约好|约定他|让他|让她|请他|请她|告诉他|答应他|打算|计划).{0,8}(?:明天|次日|第二天)|问.{0,9}(?:明天|第二天).{0,6}(?:能否|是否|会不会)", text):
            return 0
    now = ctx.get("累计游戏分钟", 0)
    facts = [
        f for name, p in ctx.get("主线与人物", {}).get("相关人物档案", {}).items() for f in p.get("当前事实", [])
        if f.get("place") == ctx.get("当前地点") or name in text or any(a in text for a in p.get("别名", []))
    ]
    fixed = [
        r for r in facts if r.get("field") == "承诺"
        and text_match.has_any(r.get("fact", ""), _PROMISE_SAME_TIME)
        and text_match.has_any(r.get("fact", ""), _PROMISE_NEXT_DAY)
    ]
    if fixed:
        return max(0, max(r.get("time", now) for r in fixed) + 1440 - now)
    if text_match.has_any(text, ("午夜", "凌晨", "跨零点")) or re.search(r"\d+\s*(?:小时|分钟)后", text):
        return 0
    return 1440 - (now % 1440)


def attach_clues(draft, ctx, allow_observation=False, settled_spell_die=False, settled_assistance=False):
    rows = draft.get("memories", [])
    if not isinstance(rows, list):
        return
    sources = [m["id"] for m in ctx["资料摘录"] if m["kind"] == "campaign"]
    known = {m["topic"] for m in ctx["世界档案"] if m["kind"] == "secret"}
    known.update(ctx.get("_prior_secrets", {}))
    new_topics = {m["topic"] for m in rows if isinstance(m, dict) and m.get("kind") == "secret" and isinstance(m.get("topic"), str)}
    known.update(new_topics)
    for m in rows[:]:
        if not isinstance(m, dict) or m.get("kind") != "clue":
            continue
        value = m.get("anchor")
        if not isinstance(value, str):
            value = ""
        if value in known or value in sources:
            continue
        equivalent = next((s for s in sources if s.removesuffix(":1") == value.removesuffix(":1")), None)
        if equivalent:
            m["anchor"] = equivalent
        elif m.get("topic") in new_topics:
            m["anchor"] = m["topic"]
        elif settled_spell_die or settled_assistance and not (known or sources):
            quote = m.get("witness")
            scene = draft.get("observations", "")
            if isinstance(quote, str) and re.fullmatch(r"P[1-9]\d?", quote):
                index = int(quote[1:]) - 1
                paragraphs = scene_paragraphs(scene)
                quote = paragraphs[index] if index < len(paragraphs) else ""
            if m.get("audience") == "hero" and isinstance(quote, str) and len(quote.strip()) >= 4 and quote in scene:
                m.clear()
                m.update(kind="event", topic="检定时的亲历", text=quote, witness=quote, source="现场", audience="hero")
            else:
                rows.remove(m)
        elif allow_observation and m.get("audience") == "hero":
            m["kind"] = "event"
            m.pop("anchor", None)


def _validate_scene(draft, ctx, state=None, *, last_attempt=False):
    scene = draft.get("observations")
    if not isinstance(scene, str) or not scene.strip():
        raise ValueError("请写出最终可见的完整场景")
    from dm import renown
    if not last_attempt:
        renown.validate_scene(scene)
    journey_miles = adventure_hooks.for_campaign(ctx).validate_scene_pre(draft, ctx, state)
    from dm import player_languages
    player_languages.validate(draft, ctx)
    scene_position.validate(draft, ctx, state, last_attempt=last_attempt)
    rows = draft.get("memories", [])
    if not isinstance(rows, list) or len(rows) > 24:
        if last_attempt:
            rows = draft["memories"] = rows[:24] if isinstance(rows, list) else []
        else:
            raise ValueError("每轮须提供最多24条新增记录")
    anchors = {m["topic"] for m in ctx["世界档案"] if m["kind"] == "secret"}
    established = {m["topic"]: m for m in ctx["世界档案"] if m["kind"] == "secret"}
    established.update(ctx.get("_prior_secrets", {}))
    anchors.update(m["id"] for m in ctx["资料摘录"] if m["kind"] == "campaign")
    kept = []
    for m in list(rows):
        if not isinstance(m, dict) or not all(isinstance(m.get(k), str) and m[k].strip() for k in ("kind", "topic", "text", "source")):
            if last_attempt:
                continue
            raise ValueError("每条记录都需要类别、主题、事实和来源")
        if m["kind"] == "secret":
            previous = established.get(m["topic"])
            if previous and any(previous.get(k) is not None and previous[k] != m.get(k) for k in ("text", "actor", "motive", "evidence")):
                if last_attempt:
                    continue
                raise ValueError(f"已有伏笔「{m['topic']}」的幕后事实已经发生，请沿用其原始行动者和原因；本次新线索引用原主题即可。已登记事实：" + str(previous.get("text", ""))[:290])
            if not all(isinstance(m.get(k), str) and m.get(k).strip() for k in ("actor", "motive")):
                if last_attempt:
                    continue
                raise ValueError("原创秘密缺少幕后行动者或动机")
            paths = m.get("evidence")
            if not isinstance(paths, list) or len(paths) < 2 or not all(isinstance(s, str) and s.strip() for s in paths) or len(set(paths)) < 2:
                if last_attempt:
                    continue
                raise ValueError("秘密须给出两个具体可调查的独立证据")
            anchors.add(m["topic"])
            established[m["topic"]] = m
        elif m.get("audience") == "hero":
            quote = m.get("witness")
            if isinstance(quote, str) and re.fullmatch(r"P[1-9]\d?", quote):
                paragraphs = scene_paragraphs(scene)
                idx = int(quote[1:]) - 1
                if idx < len(paragraphs):
                    quote = m["witness"] = paragraphs[idx].strip()
            if not isinstance(quote, str) or len(quote.strip()) < 4 or quote.strip() not in scene:
                if last_attempt:
                    continue
                raise ValueError("公开记录的witness须从最终场景逐字引用，请核对或删除未发生的记录")
        kept.append(m)
    final_rows = []
    for m in kept:
        if m["kind"] == "clue" and m.get("anchor") not in anchors and m.get("anchor") not in established:
            if last_attempt:
                if m.get("audience") == "hero" and isinstance(m.get("witness"), str) and m["witness"].strip() in scene:
                    m["kind"] = "event"
                    m.pop("anchor", None)
                    final_rows.append(m)
                continue
            raise ValueError("线索必须指向已有秘密、新建的完整秘密或本轮实际查到的模组资料id。请在 anchor 逐字使用对应主题或资料id。现有：" + "、".join(sorted(anchors)[:32]))
        final_rows.append(m)
    if last_attempt:
        draft["memories"] = final_rows
    duration = draft.get("minutes", 0)
    if isinstance(duration, bool) or not isinstance(duration, (float, int)) or not 0 <= duration <= 525600:
        if last_attempt:
            try:
                coerced = float(duration) if isinstance(duration, str) else 0
            except ValueError:
                coerced = 0
            draft["minutes"] = coerced if 0 <= coerced <= 525600 else 0
        else:
            raise ValueError("请按实际经过填写非负分钟数")
    return journey_miles


def mechanical_request(text):
    if any(term in text for term in ("押注", "赌", "下注", "加注", "彩头")):
        return True
    if rules_gnomes.requested(text):
        return True
    if re.search(r"(?:使用|施展|发动|运用|用).{0,12}岁月知识|知识祝福.{0,3}语言(?:选|定为)", text):
        return True
    if re.search(r"(?:命令|召回|解散|借用|通过|让|唤回|施放|施展|使用).{0,14}魔宠|魔宠.{0,7}(?:传递|用反应|感官)", text):
        return True
    if rules_hex.MOVE.search(text) and text_match.has_any(text, _MECH_HEX_TERMS) and not text_match.has_any(text, _MECH_HEX_BLOCKS):
        return True
    if rules_goodberry.related(text) and text_match.has_any(text, _MECH_BERRY_VERBS):
        return True
    if text_match.has_any(text, _MECH_THOUGHT_TERMS) or re.search(r"深入.{0,5}(?:思想|思维|读心)", text):
        return True
    if rules_sleep.WAKE.search(text):
        return True
    if rules_recuperation.INTEREST.search(text):
        return True
    roll_mode = check_request.intent(text)
    if roll_mode == "current":
        return True
    if roll_mode == "reference":
        text = re.sub(r"掷骰(?:子)?|投骰(?:子)?", "", text)
    if rules_downtime.INTEREST.search(text) or rules_downtime.research.INTEREST.search(text):
        return True
    if re.search(r"(?:调查|打量|识破|触碰|伸手|穿过|移动|操控|挪动|解除|指挥).{0,16}幻[影像象]|幻[影像象].{0,12}(?:移动|说话|改形)", text):
        return True
    if rules_social.relevant(text):
        return True
    if any(rules_inspiration.authorized(text, {"mode": m}) for m in ("use", "give", "cancel")):
        return True
    if re.search(r"(?:填|写下|记下|设为|登记|设定|改成|改为).{0,12}(?:理想|牵绊|个性|缺点)|(?:理想|牵绊|个性|缺点).{0,4}(?:是|改成|改为)", text):
        return True
    from engine import rules_travel
    if rules_divination.INTEREST.search(text):
        return True
    if rules_travel.relevant(text) or rules_supplies.REQUEST.search(text):
        return True
    from engine import oath_atonement
    if oath_atonement.action_request(text):
        return True
    from engine import protocols
    if protocols.is_hostile_declaration(text):
        return True
    return text_match.has_any(text, _MECH_CORE_TERMS)


def starts_adventure(text):
    if worldbook.opening_request(text):
        return True
    positive = re.sub(r"(?:等我|等到|准备好后再|别|不要|暂不|先不|不用|等会再|稍后再).{0,7}(?:出发|启程|开始冒险|开场|进剧情|动身)", "", text)
    return bool(re.search(r"出发|启程|开始冒险|开始战役|进入战役|进入剧情|开始剧情|(?:模组|战役书|战役).{0,3}开场|开场.{0,3}(?:委托|场景)", positive))


def _soft_check(attempt, fn, *args, **kwargs):
    """Enforce secondary prose guards strictly on attempts 0–1; soften on final attempt 2."""
    try:
        fn(*args, **kwargs)
    except ValueError:
        if attempt < 2:
            raise
