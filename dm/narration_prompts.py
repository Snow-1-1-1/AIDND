"""Prompt templates, specialized scene builders, and plain-prose fallback for narration."""
import re

from books import handbook, library
from dm import retrieval, worldbook
from engine import checks, encounters
from llm import deepseek


MEMORY_SCHEMA = """你在桌边直接主持。先写当前主角实际读到的完整场景，再从这段原文记下本轮信息。返回 JSON：
{"observations":"最终呈现给玩家的自然中文。通常1至3段。交代已发生的动作、能察觉的结果，停在玩家的下一个选择。NPC可说话。只陈述主角知道什么，不替主角作答、猜测内心或决定下一步。",
 "location":"本轮结束地点（保持简明 1 至 3 层，例如「凡达林南道 · 货车旁」，勿把历次地点前缀不断叠加变长）","minutes":0,
 "offers":[{"actor":"hero","side":"buy或sell（从队员视角）","merchant":"商人名","item":"手册物品名","lots":1,"amount_cp":40,"witness":"商人公开报出物品与总价的原句"}],
 "transfers":[{"actor":"hero","direction":"receive或give","counterparty":"对方人物名","item":"物品或金币","quantity":50,"escrow":false,"condition":"赎回条件，非抵押留空","reason":"事由","witness":"从observations逐字复制的原句"}],
 "memories":[{"kind":"event|npc|thread|secret|clue|ruling","topic":"稳定主题","text":"一个新增事实","source":"由来",
 "audience":"hero或dm","witness":"公开记录必填，从observations逐字复制能独立理解的连续的一两句话","anchor":"原创线索对应秘密topic，模组线索写实际资料id，其余省略"}]}
当商人明确向队员提出尚未成交的具体报价，把品名、份数、成交总价写进商人原话，并登记 offers，供下回合接受。已经结清或尚未报出金额则 offers 填 []。
当NPC在非买卖情境中（如借款、垫付、奖赏、交付信物、要求抵押）把具体钱物摆到主角面前或谈妥等待下回合收下/交出、但本轮引擎尚未通过 custody/item 结清时，必须把该笔待交接实物登记进 transfers（正文停在钱物摆在面前或待交接状态，不得提前写已经收进怀里或已被拿走）；若本轮已通过 custody/item 结清入账，则正文须如实描写已经收下/入袋或已交出，且 transfers 填 []；尚未明确数量或未同意交付时 transfers 填 []。
队员正在赎罪试炼时，依据已经发生的场景和结算判断目标。真正满足完成条件后，用角色名、既定试炼名明确叙述成功；尚在进行或已经失败就写实际进展。
玩家日志逐字使用 witness。优先用段落编号"P1"/"P2"作为witness，表示直接摘取observations以空行隔开的第几段。也可以逐字复制一个短原句。所有新增的重要承诺、线索、情报须在 observations 中实际说出或看到，然后再写公开记录；仅记录有后续价值的线索、承诺、人物关系或局势变故，不必把纯清点钱袋物品或普通赶路流水写入 memories。新角色只能获得本轮现场见证、实际收到的物证或由 NPC 亲口告诉的事；前任的隐秘知识不能作为现任的记忆。
只在场景和角色兴趣适合时自然创造伏笔。首次出现原创真实线索时，写一项 kind:clue（可感迹象）及一项 kind:secret（幕后答案），在 secret.topic 中为谜事取名，再把这个名字逐字复制到 clue.anchor；clue.topic 单独描述玩家看见的迹象。已有秘密沿用原 topic。秘密必须写明下列字段：
{"kind":"secret","topic":"稳定秘密代号","audience":"dm","text":"已确定且能够解释迹象的隐蔽真相","source":"原创主持设定","actor":"造成迹象的具体人、团体或事物","motive":"为何这样做或发生的机制","evidence":["实际能查证的独立证据一","实际能查证的独立证据二"]}。
秘密应能回答谁做了什么、为什么、从哪里还可佐证，真相一经创建不改写。允许玩家提出未列出的合理取证办法。不得在公开信息中透露尚未查到的幕后设定。NPC自己知道的事须有证据或来源。
私下进展记为thread，给出行动者、条件与经过时间。过去的承诺会继续影响人物。新建 ruling 记录当桌裁定和出处。minutes 填本轮具体经过时间（含已结算休息，不重复累加）。已入账的成交与花费已经发生，正文须按实际结果描述。只叙述已结算的数值与行动。若玩家明确休养或等待数天/数晚并已演出完成，场景时间要算足中间的昼夜；单次长休的8小时只占这段时间的一部分。不要把守卫看不见的行动或暗骰细节说给玩家。
若规则意图中标出了可见风险，只需按情境自然融入叙事描写即可，不必单独另起系统提示段。天色、日照、早晚与昼夜描写须严格符合「当前世界时间」及本轮实际经过时间，不得与当前时辰矛盾（例如 20:30 属刚入夜，除非本轮确实推进了数小时，否则不要写成子夜/半夜）。对玩家叙述时一律使用自然日常中文，不要生硬照搬“按规则”“擒抱”“失能”“豁免动作”“HP/AC”等桌面术语。
与NPC商谈借贷、字据、抵押或委托条件时，先核对「结算后队伍」的实际背包（不得要求玩家抵押背包里已经没有的物品）；若玩家已给出明确金额、期限和可用条件，NPC应果断拍板或明确拒绝，不要每回合不断加码拖延。NPC发问前先对照「近期对话」，不要反复追问玩家已经回答或明确表示不清楚的同类问题，依据已有情报推进NPC的决定或下一步行动。同一障碍连续受阻时须按「连续失败破局要求（Fail-Forward）」实质推进局势或指明替代出路，严禁连续回合复读相同的僵持收尾句。"""


def recall_terms(ctx):
    trail = ctx["主线与人物"]["最近主线锚点"]
    agreement = ctx.get("对照的旧委托") or trail[-1]
    ref = library.read(agreement["id"])
    if not ref or ref["kind"] != "campaign":
        return None
    seen = [m["text"] for m in ctx.get("世界档案", []) if m.get("visible") and m.get("epoch") == ctx.get("当前主角视角编号")]
    places = {"here": ctx["当前地点"]}
    previous = agreement.get("location", "")
    if previous and re.split(r"[·／/]", previous)[0] == re.split(r"[·／/]", ctx["当前地点"])[0]:
        places["meeting"] = previous
    ask = {
        "玩家": ctx["输入"], "此刻所在": ctx["当前地点"], "曾经见闻": seen[-8:],
        "当时委托记录": agreement["cause"], "可用地点": places,
        "据以核对的模组原文": handbook.focus(ref, ctx["输入"], 1200)["text"],
    }
    reply = deepseek.ask(
        "你是中文D&D主持。玩家只想复核已知委托。根据已发生的会面和模组原文回答其询问的当初条件。"
        "用一小段现场答话或回忆，保留人物口吻，分清开条件与已付钱。若后来又谈过，区分原本条件和已见证的新约定；已离去或死亡的人只在回忆中引用。没有动作或检定，停在玩家自己决定的时刻。"
        "若资料未交代对方是谁或如何交付，如实保留未知。保持现有真相和未公开的秘密。"
        "返回 JSON {\"observations\":\"一段给玩家的回复\",\"location\":\"here\",\"minutes\":0}。用可用地点键。只有玩家愿意去城内问人才可选择旧会面地点，否则原地回想。minutes是本地询问用时。",
        ask, stage="重温已知委托", temperature=.25, max_tokens=550,
    )
    scene = reply.get("observations")
    mins = reply.get("minutes", 0)
    if not isinstance(scene, str) or not scene.strip() or type(mins) not in (int, float) or not 0 <= mins <= 60:
        return None
    scene = scene.strip()
    place = places.get(reply.get("location", "here"))
    if not place:
        return None
    draft = {
        "observations": scene, "minutes": mins, "location": place, "canonical_scene": True,
        "storyline": {"route": ctx.get("玩家选择的路线", "主线")},
        "memories": [{"kind": "event", "topic": "复核先前委托", "text": scene, "source": ref["id"], "audience": "hero", "witness": scene}],
    }
    worldbook.apply_route(draft, ctx)
    return draft


def observe_intent(text, threats):
    return deepseek.ask(
        "只分类玩家正在执行的行动，返回JSON {key,method}。仅在玩家实际停下其他事来观察可达的对应现场时选perceive（看听迹象）、insight（判断人物）、investigate（分析结构）。physical仅用于当场实际掀开指定遮挡物或抓住正在操作它的手，必然直接看见其中实物；怀疑、询问、远看、尝试搜身但未实际接触均不算。其他行动、假设或目标不符返回method=other。不得代玩家决定。",
        {"玩家": text, "现场": [{"key": k, "对象": v["object"], "人物": v.get("owner"), "地点": v["place"]} for k, v in threats.items()]},
        stage="现场行动识别", temperature=0, max_tokens=120,
    )


def public_scene(text, recent, place, name, profile):
    return {
        "玩家行动": text, "地点": place, "人物": name,
        "人物表现": {k: profile[k] for k in ("性格", "作风", "态度") if k in profile},
        "近期台词": [{"role": m["role"], "text": m["text"]} for m in retrieval.compact_dialogue(recent)[-5:] if m.get("role") in ("user", "assistant") and m.get("text")],
    }


def play_scene(facts):
    story = deepseek.ask(
        "你是DM。用中文以角色眼前的动作、环境和符合人物性格的对话演完这一拍，给玩家留下回应空间。"
        "只能呈现公开事实。将可见事实自然演出来；没有发现时写寻常的现场反应，不增写可疑细节，不宣告检定失败。"
        "玩家的猜测不是事实。保持项目、地点、道具连续，不改变引擎结算。返回JSON：scene为完整正文，attitude为公开态度；"
        "若要求劝退，warning填正文里的原话。",
        facts, stage="现场演出", max_tokens=800,
    )
    checks.string(story.get("scene"), "场景叙事", 3000)
    return story


def wager_scene(ctx, op, public, state, people):
    receipt = state["wagers"]["rounds"][-1]
    name = receipt["opponent"]
    prior = (people or {}).get(name, {}).get("interest", {})
    event = {
        "profile": op.get("profile", {}),
        "impact": "受损" if receipt["delta_cp"] > 0 else "获益" if receipt["delta_cp"] < 0 else "中性",
        "ignored": op.get("ignored") is True,
    }
    if prior.get("阶段", 0) >= 2 and event["ignored"]:
        event["impact"] = "施压"
    profile = worldbook.interest_step(prior, event)
    stage = profile["阶段"]
    cue = (
        "按画像正常来往", "表现戒备，仍遵守约定", "明确劝退或限度，给玩家退路",
        "根据此前的劝退与人物作风升级公开冲突，留给玩家回应空间",
    )[stage]
    place = op.get("place") or ctx["当前地点"]
    facts = public_scene(ctx["输入"], ctx["近期对话"], place, name, profile)
    settlement = public[-1]
    facts.update(阶段要求=cue, 已结算=list(public))
    if stage == 2:
        facts["必填字段"] = "warning：NPC明确劝退的一句直接引语，逐字写进scene"
    memories = []
    if stage >= 2 and profile["手段"] == "灰色":
        existing = {k: v for k, v in state.get("concealed_threats", {}).items() if v["place"] == place and v["owner"] == name}
        fields = ("object", "truth", "sign", "inference", "consequence", "surface")
        payload = {**facts, "幕后已有": existing, "利益画像": profile}
        for attempt in range(2):
            scheme = deepseek.ask(
                "设计幕后诡计，只输出一层JSON。根据本局实际项目、现有物件与性格设计手法。"
                "仅在延续已有同一诡计时返回reuse（已有key）；否则按以下字段逐项填中文短句，不加外层字段："
                "activity（项目和手法短名）、object（可直接接触的遮挡物）、truth（实物真相）、sign（察觉迹象）、"
                "inference（调查推论）、consequence（揭穿时立即可见的反应）、surface（无暗示的正常表象）。",
                payload, stage="幕后设计", max_tokens=850,
            )
            key = scheme.get("reuse")
            if isinstance(key, str) and key in existing:
                threat = existing[key]
                break
            try:
                activity = checks.string(scheme.get("activity"), "项目", 60)
                details = {k: checks.string(scheme.get(k), k, 500) for k in fields}
            except ValueError as exc:
                if attempt:
                    raise
                payload["需要补齐"] = str(exc)
                continue
            key, threat = encounters.open_threat(state, {
                **details, "key": "对局·" + name + "·" + activity, "place": place,
                "owner": name, "skill": "巧手", "modifier": 2, "motive": profile["底线"],
            })
            break
        if not threat.get("exposed"):
            found = encounters.notice_concealed(state, threat, "passive", public)
            if found:
                facts["可见事实"] = found
                memories.append({"kind": "clue", "topic": name, "text": found, "witness": found, "source": "现场", "audience": "hero", "anchor": "隐蔽现场·" + key})
    story = play_scene(facts)
    line = story["scene"]
    event["attitude"] = story.get("attitude") or profile["态度"]
    if stage == 2:
        warning = story.get("warning")
        if not isinstance(warning, str) or not warning.strip():
            reply = deepseek.ask("提取或续写NPC符合当前语气的一句劝退台词，JSON返回warning。", {"公开场景": line}, stage="人物劝退", max_tokens=150)
            warning = reply.get("warning")
        warning = checks.string(warning, "劝退原话", 240)
        if warning not in line:
            line += "\n\n" + warning
        event["warning"] = warning
    memories.append({"kind": "event", "topic": name, "witness": line[:450], "text": line[:450], "source": "现场", "audience": "hero"})
    return {
        "observations": line, "canonical_scene": True, "location": place, "minutes": 0, "memories": memories,
        "storyline": {"route": ctx.get("玩家选择的路线") if ctx.get("玩家选择的路线") in ("支线", "主线") else "支线"},
        "npc_updates": [{"name": name, "field": "关系", "subject": "主角", "fact": event["attitude"], "source": "现场", "cause": settlement, "interest": event}],
    }


def _plain_prose_fallback(lines, state, location):
    """Turn raw engine receipts into readable Chinese prose if all narration retries fail."""
    from view import plain_receipts
    clean = []
    combat_opened = any("加入场景" in s or "先攻：" in s for s in lines)
    joined_names = []
    hero_name = (state.get("party", {}).get("hero") or {}).get("name", "你")
    for line in dict.fromkeys(lines):
        if m := re.match(r"^(.+?)加入场景。?$", line):
            joined_names.append(m[1])
            continue
        if "先攻：" in line or line.startswith(("轮到", "第 ")) and line.endswith("。"):
            continue
        if re.search(r"移动[\d.]+尺", line):
            who = re.sub(r"被?移动.*$", "", line).strip()
            if who == hero_name:
                clean.append("你迈步拉近距离，逼近到交手范围。")
            elif who:
                clean.append(f"{who}挪动位置，逼近到交手范围。")
            continue
        if m := re.match(r"^(.+?)以(.+?)攻击(.+?)：.+?(成功|失败|命中目标|未命中目标)$", line):
            atk, weapon, tgt, res = m.groups()
            hit = res in ("成功", "命中目标")
            tgt_label = "你" if tgt == hero_name else tgt
            if atk == hero_name:
                clean.append(f"你挥起{weapon}朝{tgt_label}攻去，{'正中目标' if hit else '未能命中'}。")
            else:
                clean.append(f"{atk}用{weapon}朝{tgt_label}发动袭击，{'正中目标' if hit else '擦身落空'}。")
            continue
        if re.match(r"^.+?：\d+d\d+", line):
            continue
        if m := re.match(r"^(.+?)\s*受到\s*(\d+)\s*点伤害，剩余\s*HP\s*(\d+)。?$", line):
            tgt, dmg, rem = m.groups()
            tgt_label = "你" if tgt == hero_name else tgt
            clean.append(f"{tgt_label}硬吃下这一下（受创 {dmg} 点，眼下还剩 {rem} 点生命）。")
            continue
        clean.append(plain_receipts.format_line(line))
    parts = []
    if combat_opened:
        foes = "、".join(dict.fromkeys(joined_names))
        parts.append(f"局势骤然翻脸，{foes or '暗处的敌人'}现身逼近，战斗当场爆发。")
    parts.extend(dict.fromkeys(clean))
    combat = state.get("combat", {})
    if combat.get("active") and combat.get("order") and combat["order"][combat["index"]] == "hero":
        parts.append("现在轮到你出手了，你打算怎么应对？")
    elif not parts:
        parts.append(f"你仍在{location}，局势紧绷，眼下由你决定下一步。")
    return "\n\n".join(parts)


def narrate(draft, risk=""):
    return draft["observations"].strip()
