from engine import checks
from engine import custody as custody_state
from engine import encounters
from engine import entourage
from engine import rules_alarm
from engine import rules_conditions
from engine import rules_divination
from engine import rules_downtime
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_gnomes
from engine import rules_goodberry
from engine import rules_help
from engine import rules_hex
from engine import rules_images
from engine import rules_inspiration
from engine import rules_message
from engine import rules_minor_magic
from engine import rules_mobility
from engine import rules_ranger
from engine import rules_recuperation
from engine import rules_silence
from engine import rules_sleep
from engine import rules_social
from engine import rules_stabilizing
from engine import rules_supplies
from engine import rules_web
from engine import spell_material_story
from engine import world_clock
from adventures import hooks as adventure_hooks

from dm import check_request
from llm import deepseek
from books import handbook
from books import library
from engine import trade as library_trade
import re
from dm import scene_doors
from dm import scene_position
from dm import text_match
from dm import worldbook
from dm import retrieval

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
_HEARING_SOUND_WORDS = ("声", "响", "磕", "碰")
_HEARING_UNCERTAIN = ("好像", "也许", "可能", "不确定", "不清楚", "说不准", "没感觉", "没有感觉")
_DOWNTIME_CHAT_TERMS = ("并问", "顺便", "说起", "套话", "打听", "暗中", "观察", "讨论", "探听", "约定", "留意", "谈谈")
_WAKE_CHAT_TERMS = ("问", "打听", "交谈", "聊天", "告诉", "我说", "顺便", "观察", "检查")
_THUNDER_TERMS = ("雷鸣", "巨响", "响声", "雷声", "听见", "听到")
_REVISIT_TERMS = ("回访", "赴约", "上次", "昨天", "同一家")
_TIME_ACTION_TERMS = ("等待", "等到", "前往", "赶路", "旅行", "行军", "休息", "分钟后", "小时后", "直到")
_CUSTODY_PROMISE_TERMS = ("保管", "留在", "留置", "不碰", "不动", "不交", "原处", "原位", "代管")
_OFFER_QUERY_TERMS = ("买", "卖", "收购", "报价", "多少钱", "价钱", "价码", "还价", "议价", "出价")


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


def scene_paragraphs(scene):
    paragraphs=re.split(r"\n\s*\n",scene.strip())
    if len(paragraphs)==1:
        paragraphs=[line.strip() for line in scene.splitlines() if line.strip()]
    return paragraphs


def _norm_sentence(text):
    return re.sub(r"[\s，,。！？!?；;：:、\"'“”‘’「」『』（）()—\-·…]+", "", str(text or ""))


def _bigram_jaccard(a, b):
    if not a or not b:
        return 0.0
    sa = {a[i:i+2] for i in range(len(a) - 1)} if len(a) >= 2 else {a}
    sb = {b[i:i+2] for i in range(len(b) - 1)} if len(b) >= 2 else {b}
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
    scene=draft.get("observations")
    if not isinstance(scene,str) or not isinstance(draft.get("memories"),list):return
    def significant(char):
        return char not in "，。！？、；：‘’“’,.!?;:的了" and not char.isspace()
    paragraphs=scene_paragraphs(scene)
    for row in draft["memories"][:]:
        if not isinstance(row,dict) or row.get("audience")!="hero" or row.get("kind")=="secret":continue
        quote=row.get("witness")
        if isinstance(quote,str) and re.fullmatch(r"P[1-9]\d?",quote):
            idx=int(quote[1:])-1
            if idx<len(paragraphs):
                row["witness"]=paragraphs[idx].strip()
                continue
        if not isinstance(quote,str) or quote in scene:continue
        needle="".join(c for c in quote if significant(c))
        if len(needle)>=4 and not any(c.isdigit() for c in needle):
            matches=[]
            for paragraph in paragraphs:
                indices=[i for i,c in enumerate(paragraph) if significant(c)]
                normalized="".join(paragraph[i] for i in indices)
                start=normalized.find(needle)
                if start>=0:
                    if normalized.find(needle,start+1)>=0:break
                    matches.append(paragraph[indices[start]:indices[start+len(needle)-1]+1])
            else:
                if len(matches)==1:
                    row["witness"]=matches[0]
                    continue
        if allow_fallback:
            # On final attempt, preserve a valid scene rather than crashing on paraphrased memory witness.
            terms={needle[i:i+2] for i in range(max(0,len(needle)-1))}
            scored=[(sum(1 for t in terms if t in p),p) for p in paragraphs if len(p.strip())>=4]
            best=max(scored,key=lambda x:x[0],default=(0,""))
            if best[0]>=2:
                row["witness"]=best[1].strip()
                if row.get("kind")=="clue":
                    row["kind"]="event"
                    row.pop("anchor",None)
            else:
                draft["memories"].remove(row)


def clean_scene_labels(draft):
    scene=draft.get("observations")
    if not isinstance(scene,str):return
    scene=re.sub(r"(?:\n\s*P[1-9]\d?[ \t]*)+\s*\Z","",scene)
    draft["observations"]=scene
    markers=list(re.finditer(r"(?m)^[ \t]*P(\d{1,2})[ \t.:：、]+",scene))
    if len(markers)<2 or [int(m[1]) for m in markers]!=list(range(1,len(markers)+1)):return
    paragraphs=[scene[m.end():markers[i+1].start() if i+1<len(markers) else len(scene)].strip() for i,m in enumerate(markers)]
    if not all(paragraphs):return
    draft["observations"]="\n\n".join(([scene[:markers[0].start()].strip()] if scene[:markers[0].start()].strip() else [])+paragraphs)
    for row in draft.get("memories",[]) if isinstance(draft.get("memories",[]),list) else []:
        if isinstance(row,dict) and isinstance(row.get("witness"),str):
            row["witness"]=re.sub(r"^P\d{1,2}[ \t.:：、]+","",row["witness"]).strip()


def return_time(ctx):
    text=ctx.get("输入","")
    time_skip=ctx.get("time_skip")
    if time_skip=="none":
        return 0
    if time_skip!="next_day_return":
        # Legacy fallback when called directly without lookup_hints semantic classification.
        if not re.search(r"(?:第二天|次日|翌日|隔天|明天).{0,14}(?:回到|回来|回访|重返|来访|拜访|赴约|登门)|(?:等到|一直等到)(?:第二天|次日|翌日|明天)",text):
            return 0
        if re.search(r"如果|假如|(?:约好|约定他|让他|让她|请他|请她|告诉他|答应他|打算|计划).{0,8}(?:明天|次日|第二天)|问.{0,9}(?:明天|第二天).{0,6}(?:能否|是否|会不会)",text):
            return 0
    now=ctx.get("累计游戏分钟",0)
    facts=[f for name,p in ctx.get("主线与人物",{}).get("相关人物档案",{}).items() for f in p.get("当前事实",[])
           if f.get("place")==ctx.get("当前地点") or name in text or any(a in text for a in p.get("别名",[]))]
    fixed=[r for r in facts if r.get("field")=="承诺" and text_match.has_any(r.get("fact",""),_PROMISE_SAME_TIME) and
           text_match.has_any(r.get("fact",""),_PROMISE_NEXT_DAY)]
    if fixed:return max(0,max(r.get("time",now) for r in fixed)+1440-now)
    # The game clock measures elapsed time. An unspecified next-day return
    # advances to the next game day; explicit waits in hours stay with the planner.
    if text_match.has_any(text,("午夜","凌晨","跨零点")) or re.search(r"\d+\s*(?:小时|分钟)后",text):return 0
    return 1440-(now%1440)


def attach_clues(draft,ctx,allow_observation=False,settled_spell_die=False,settled_assistance=False):
    rows=draft.get("memories",[])
    if not isinstance(rows,list):return
    sources=[m["id"] for m in ctx["资料摘录"] if m["kind"]=="campaign"]
    known={m["topic"] for m in ctx["世界档案"] if m["kind"]=="secret"}
    known.update(ctx.get("_prior_secrets",{}))
    new_topics={m["topic"] for m in rows if isinstance(m,dict) and m.get("kind")=="secret" and isinstance(m.get("topic"),str)}
    known.update(new_topics)
    for m in rows[:]:
        if not isinstance(m,dict) or m.get("kind")!="clue":continue
        value=m.get("anchor")
        if not isinstance(value,str):value=""
        if value in known or value in sources:continue
        equivalent=next((s for s in sources if s.removesuffix(":1")==value.removesuffix(":1")),None)
        if equivalent:
            m["anchor"]=equivalent
        elif m.get("topic") in new_topics:
            m["anchor"]=m["topic"]
        elif settled_spell_die or settled_assistance and not (known or sources):
            quote=m.get("witness");scene=draft.get("observations","")
            if isinstance(quote,str) and re.fullmatch(r"P[1-9]\d?",quote):
                index=int(quote[1:])-1;paragraphs=scene_paragraphs(scene)
                quote=paragraphs[index] if index<len(paragraphs) else ""
            if m.get("audience")=="hero" and isinstance(quote,str) and len(quote.strip())>=4 and quote in scene:
                m.clear();m.update(kind="event",topic="检定时的亲历",text=quote,witness=quote,source="现场",audience="hero")
            else:rows.remove(m)
        elif allow_observation and m.get("audience")=="hero":
            # A witnessed event survives on its own merits. No hidden causal
            # link is recorded without an actual known anchor.
            m["kind"]="event"
            m.pop("anchor",None)


def _validate_scene(draft, ctx, state=None, *, last_attempt=False):
    scene = draft.get("observations")
    if not isinstance(scene,str) or not scene.strip():
        raise ValueError("请写出最终可见的完整场景")
    journey_miles=None
    from dm import renown
    if not last_attempt:
        renown.validate_scene(scene)
    journey_miles=adventure_hooks.for_campaign(ctx).validate_scene_pre(draft,ctx,state)
    from dm import player_languages
    player_languages.validate(draft,ctx)
    scene_position.validate(draft,ctx,state,last_attempt=last_attempt)
    rows = draft.get("memories",[])
    if not isinstance(rows,list) or len(rows)>24:
        if last_attempt:
            rows = draft["memories"] = rows[:24] if isinstance(rows,list) else []
        else:
            raise ValueError("每轮须提供最多24条新增记录")
    anchors = {m["topic"] for m in ctx["世界档案"] if m["kind"]=="secret"}
    established={m["topic"]:m for m in ctx["世界档案"] if m["kind"]=="secret"}
    established.update(ctx.get("_prior_secrets",{}))
    anchors.update(m["id"] for m in ctx["资料摘录"] if m["kind"]=="campaign")
    kept=[]
    for m in list(rows):
        if not isinstance(m,dict) or not all(isinstance(m.get(k),str) and m[k].strip() for k in ("kind","topic","text","source")):
            if last_attempt:continue
            raise ValueError("每条记录都需要类别、主题、事实和来源")
        if m["kind"]=="secret":
            previous=established.get(m["topic"])
            if previous and any(previous.get(k) is not None and previous[k]!=m.get(k) for k in ("text","actor","motive","evidence")):
                if last_attempt:continue
                raise ValueError(f"已有伏笔「{m['topic']}」的幕后事实已经发生，请沿用其原始行动者和原因；本次新线索引用原主题即可。已登记事实："+str(previous.get("text",""))[:290])
            if not all(isinstance(m.get(k),str) and m[k].strip() for k in ("actor","motive")):
                if last_attempt:continue
                raise ValueError("原创秘密缺少幕后行动者或动机")
            paths = m.get("evidence")
            if not isinstance(paths,list) or len(paths)<2 or not all(isinstance(s,str) and s.strip() for s in paths) or len(set(paths))<2:
                if last_attempt:continue
                raise ValueError("秘密须给出两个具体可调查的独立证据")
            anchors.add(m["topic"])
            established[m["topic"]]=m
        elif m.get("audience")=="hero":
            quote = m.get("witness")
            if isinstance(quote,str) and re.fullmatch(r"P[1-9]\d?",quote):
                paragraphs=scene_paragraphs(scene)
                idx=int(quote[1:])-1
                if idx<len(paragraphs):
                    quote=m["witness"]=paragraphs[idx].strip()
            if not isinstance(quote,str) or len(quote.strip())<4 or quote.strip() not in scene:
                if last_attempt:continue
                raise ValueError("公开记录的witness须从最终场景逐字引用，请核对或删除未发生的记录")
        kept.append(m)
    final_rows=[]
    for m in kept:
        if m["kind"]=="clue" and m.get("anchor") not in anchors and m.get("anchor") not in established:
            if last_attempt:
                if m.get("audience")=="hero" and isinstance(m.get("witness"),str) and m["witness"].strip() in scene:
                    m["kind"]="event"
                    m.pop("anchor",None)
                    final_rows.append(m)
                continue
            raise ValueError("线索必须指向已有秘密、新建的完整秘密或本轮实际查到的模组资料id。请在 anchor 逐字使用对应主题或资料id。现有："+"、".join(sorted(anchors)[:32]))
        final_rows.append(m)
    if last_attempt:
        draft["memories"]=final_rows
    duration = draft.get("minutes",0)
    if isinstance(duration,bool) or not isinstance(duration,(float,int)) or not 0<=duration<=525600:
        if last_attempt:
            try:
                coerced = float(duration) if isinstance(duration, str) else 0
            except ValueError:
                coerced = 0
            draft["minutes"] = coerced if 0 <= coerced <= 525600 else 0
        else:
            raise ValueError("请按实际经过填写非负分钟数")
    return journey_miles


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
    # Longer downtime matters even when the player requests no mechanical rest.
    return mechanical_request(ctx.get("输入","")) or bool(re.search(r"(?:[两一二三四五六七八九十半\d]+\s*(?:天|日|夜|晚|周|月|小时))", ctx.get("输入","")))


def mechanical_request(text):
    if any(term in text for term in ("押注","赌","下注","加注","彩头")):return True
    if rules_gnomes.requested(text):return True
    if re.search(r"(?:使用|施展|发动|运用|用).{0,12}岁月知识|知识祝福.{0,3}语言(?:选|定为)",text):return True
    if re.search(r"(?:命令|召回|解散|借用|通过|让|唤回|施放|施展|使用).{0,14}魔宠|魔宠.{0,7}(?:传递|用反应|感官)",text):return True
    if rules_hex.MOVE.search(text) and text_match.has_any(text,_MECH_HEX_TERMS) and not text_match.has_any(text,_MECH_HEX_BLOCKS):return True
    if rules_goodberry.related(text) and text_match.has_any(text,_MECH_BERRY_VERBS):return True
    if text_match.has_any(text,_MECH_THOUGHT_TERMS) or re.search(r"深入.{0,5}(?:思想|思维|读心)",text):return True
    if rules_sleep.WAKE.search(text):return True
    if rules_recuperation.INTEREST.search(text):return True
    roll_mode=check_request.intent(text)
    if roll_mode=="current":return True
    if roll_mode=="reference":text=re.sub(r"掷骰(?:子)?|投骰(?:子)?","",text)
    if rules_downtime.INTEREST.search(text) or rules_downtime.research.INTEREST.search(text):return True
    if re.search(r"(?:调查|打量|识破|触碰|伸手|穿过|移动|操控|挪动|解除|指挥).{0,16}幻[影像象]|幻[影像象].{0,12}(?:移动|说话|改形)",text):return True
    if rules_social.relevant(text):return True
    if any(rules_inspiration.authorized(text,{"mode":m}) for m in ("use","give","cancel")):return True
    if re.search(r"(?:填|写下|记下|设为|登记|设定|改成|改为).{0,12}(?:理想|牵绊|个性|缺点)|(?:理想|牵绊|个性|缺点).{0,4}(?:是|改成|改为)",text):return True
    from engine import rules_travel
    if rules_divination.INTEREST.search(text):return True
    if rules_travel.relevant(text) or rules_supplies.REQUEST.search(text):return True
    from engine import oath_atonement
    if oath_atonement.action_request(text):return True
    from engine import protocols
    if protocols.is_hostile_declaration(text):return True
    return text_match.has_any(text,_MECH_CORE_TERMS)


def _review_scene(ctx, plan, public, state, draft, *, custody=(), recognition=None, hearing=None, journey_miles=None):
    before = ctx.get("权威角色与战局",{})
    if hearing:
        observations=" ".join(str(m.get("text","")) for m in ctx.get("世界档案",[]) if m.get("visible"))
        for quote in re.findall(r"[“「]([^”」]+)[”」]",draft.get("observations","")):
            if re.search(r"听(?:见|到)的(?:是|却是)(?:别的|另一个|另一种)",quote) and not any(
                phrase.strip() in observations for phrase in re.split(r"[，。！？；——]",quote)
                if len(phrase.strip())>=4 and text_match.has_any(phrase,_HEARING_SOUND_WORDS)
            ):
                raise ValueError("听闻记录仅涉及那次雷声。没有依据的另一种声音不能作为已听见的新线索。")
            for clause in text_match.split_clauses(quote):
                if text_match.has_any(clause,_HEARING_UNCERTAIN):continue
                detail=re.search(r"(?:脚下|地面|地板|石板).{0,4}(?:一震|震了|震动|颤了)|(?:头顶|脚底|背后|墙后).{0,3}(?:炸开|炸响|传来)|闷得胸口发紧",clause)
                if detail and detail[0] not in observations:
                    raise ValueError("个人听闻只确认各人是否听见雷声。删去缺少现场依据的方位或震感："+detail[0])
    elapsed = max(0,state.get("minutes",0)-before.get("minutes",0))
    guide="""你核对游戏的最终叙述和记账。仅返回 JSON {"ok":true,"issues":""} 或 {"ok":false,"issues":"直接指出具体矛盾，以及应按何种已发生的事实修订"}。
引擎结算具有权威。「已发生的权威结算」既含玩家动作，也含先攻决出后敌方或同伴在非玩家回合中已实际执行的移动、攻击、施法与伤害——凡已出现在「已发生的权威结算」里的行动与伤害，正文必须如实描写，不得仅因「执行的动作」里只有 start_combat 而误判矛盾。若玩家先攻落后于敌方而被抢先行动或击倒，允许描写玩家起势、抬手准备或动作被打断（只要明确未完成施法、未产生法术效果或伤害即可），不要对此类起势描写判矛盾。只有在「已发生的权威结算」里确实未发生任何攻击或敌对施法时，才不得宣告命中、法术喷发、伤害或击倒、应停在双方就位。本轮没有trade、item或custody操作时，本轮场景不得叙述钱货已交付、物品或钱袋已经被主角收进怀里/到手/清点为更高数额，也不得叙述主角把随身物品实际交出或被NPC拿走收起；没有cast等相应操作时不能叙述本轮实际施法。若「待交接实物（尚未入账）」中仍有未结清项，正文须停留在物品摆在原处或柜台上等待交接的状态；「当前抵押托管在外（不在背包）」中的物品已不在主角行囊中。核对文本中声称的主角持有数量，不得超出「结算后行囊」实际总数（例如行囊共60枚金币时，单独清点其中50枚赎金袋属于合理子集，不算矛盾；但行囊只有10枚时不得写成拥有或清点出50枚）。provisions 是实物装载与饮食，travel.forage 仅发现当地食水；按实际扣除与分配区分现场存量、容器内水量和每人已摄入量。检查物品名称与数量、成交价（1金币=10银币=100铜币）、是否已完成、法术/生命/休息/死亡状态、行动与检定成败。已入账的成交不能叙成还在还价或让玩家再决定；不得把失败写成成功、把未花费写成已经花费。不需要在正文逐项重复引擎的数值。
检查实际经过的时间。赴约最低分钟若为正，表示玩家明确从上次现场等到次日，本轮合计包含两次会面之间的整段时间。传入的引擎耗时是本轮最低耗时，minutes是场景本轮合计；最终用两者较大值。如果行动用了更长的剧情时间，minutes必须充分包括整段。明确在旅店住了两晚后到了第三天，不可能只过去8小时；住若干晚需要跨相邻夜晚。不把过去传闻、未来期限或尚未做的计划算在本轮内。若等待被事件提前打断，则只计实际经过的时间。若「场景本轮合计分钟」达到360分钟以上（超过6小时或跨夜），正文必须明确描写这段时间的流逝或昼夜交替，不得在只写了数分钟当面交谈的场景里悄然推进数小时。同时核对正文的天色、日照、早晚与昼夜描写是否与「本轮开始世界时间」「本轮结束世界时间」相符，不得把清晨写成日落或把白昼写成深夜。
逐项核对保管承诺，逐句查正文、对白及对昨夜的追述。人物自称“一夜没动”不能抵消随后描述的触摸或重新收放。承诺不碰的物件不能凭手感获得新线索；留在原处和不触碰是两个独立条件。玩家回访问变化时，若承诺物品留在原处，场景却取出、转交或挪动，须指出原句并要求改写；允许观察、打开容器或玩家明确授权的移动。隔柜听声和看见朝外表面的痕迹都可直接发生，不能仅因观察距离近就推断曾触碰。
若传入辨认依据，核对正文及拟写入的记忆。成功可以凭知识认出原文指定的对象；新增可复查的身份证据（例如铭文、家徽、署名）须在现场原文或此前已见事实中有依据。检定只揭示身份或传说；不能顺带确认原文没有的可调查痕迹，或替既有现象补设成因（如地基被暗中撬动），除非此前事实已记载该变化。失败时保留未辨认的信息。氛围描写和人物感想不需要逐字对应。
若提供沉默术的声音传播结算，逐人检查。交谈双方可以传声时，可以选择不答，但不能把沉默区域写成说话者失声或提问者听不到的原因。旁听者可能独自在沉默区域内。
若有个人听闻记录，检查每位角色对那次巨响的陈述与待记事实。听见巨响本身仅支持听觉，不足以确认地面震动、看见声源、声音来自某个方向或其他人也听见。若另有已发生的现场见闻可支持这些陈述，则可保留；角色表达猜测或不知道也合理。继续处理玩家同时提出的动作。
不要对创作偏好、文字风格或不必重复的细节报错。未经查证的NPC消息可以作为传闻。只判定真正矛盾。"""
    start_min = ctx.get("累计游戏分钟", before.get("minutes", 0))
    end_min = start_min + max(elapsed, draft.get("minutes", 0) if isinstance(draft.get("minutes", 0), (int, float)) else 0)
    payload={"用户本轮行动":ctx.get("输入",""),"执行的动作":plan.get("ops",[]),"已发生的权威结算":public,"本轮玩家明确请求的已结算检定":plan.get("requested_check_results",[]),
         "本轮开始世界时间":world_clock.summary(start_min),"本轮结束世界时间":world_clock.summary(end_min),
         "引擎本轮已耗分钟":elapsed,"场景本轮合计分钟":draft.get("minutes",0),
         "赴约含跨日等待的最低分钟":return_time(ctx),
           "本轮开始时的持续规则":[(v.get("name"),v.get("subject")) for v in before.get("book_bindings",{}).values()],
           "本轮结算后仍在的持续规则":[(v.get("name"),v.get("subject")) for v in state.get("book_bindings",{}).values()],
         "结算后行囊":{k:v.get("inventory",{}) for k,v in state.get("party",{}).items()},
         **({"待交接实物（尚未入账）":custody_state.active_pending(state,ctx.get("当前地点",""),state.get("minutes",0))} if custody_state.active_pending(state,ctx.get("当前地点",""),state.get("minutes",0)) else {}),
         **({"当前抵押托管在外（不在背包）":custody_state.active_escrow(state)} if custody_state.active_escrow(state) else {}),
         **entourage.projection(state,state.get("scene_location") or ctx.get("当前地点","")),
         **({"个人听闻记录":hearing,"已有现场见闻":[m.get("text") for m in ctx.get("世界档案",[]) if m.get("visible")][-8:],
             "听闻回合待记事实":draft.get("memories",[])} if hearing else {}),
         **({"辨认依据":recognition,"待记事实":draft.get("memories",[])} if recognition else {}),
         **({"沉默术的声音传播结算":before["沉默术对本轮对白的影响"],"交谈双方":before["这次交谈的双方"]}
            if before.get("沉默术对本轮对白的影响") else {}),
         "仍有效的保管承诺":custody,"实际呈现场景":draft["observations"]}
    if (hearing and not custody and not recognition and not elapsed and not return_time(ctx)
            and not before.get("沉默术对本轮对白的影响") and not _needs_review(ctx,plan,public)
            and not mechanical_request(draft["observations"])):
        guide='复核每个人对巨响的亲历和待记事实。仅听见雷声不能证明声源、震动或其他声响。允许猜测、拒答和现场表情。核对玩家的其他要求，若捏造已完成的行动或新增线索，指出原句。返回 JSON {"ok":true,"issues":""} 或给出 ok:false 和具体修正。'
        payload={k:payload[k] for k in ("用户本轮行动","个人听闻记录","已有现场见闻","听闻回合待记事实","实际呈现场景","场景本轮合计分钟")}
    if journey_miles==0 and any(op.get("op")=="rest" for op in plan.get("ops",())):
        payload["本轮实际行车里程"]=0
        guide+="\n原地休整可以经过时间。若正文或记忆称本轮又赶了一段路，须按零里程指出矛盾。允许回顾此前的行程。"
        payload["本轮待记事实"]=draft.get("memories",[])
    verdict=deepseek.ask(guide,payload,temperature=0,stage="结算复核",max_tokens=480)
    if verdict.get("ok") is not True:
        issue = verdict.get("issues")
        raise ValueError("依据已保存的权威结算修正叙述和日志，保留实际用于行动的时间：" +
                         (str(issue)[:700] if issue else "未确认本轮叙述与结算相符"))


def starts_adventure(text):
    if worldbook.opening_request(text):return True
    positive=re.sub(r"(?:等我|等到|准备好后再|别|不要|暂不|先不|不用|等会再|稍后再).{0,7}(?:出发|启程|开始冒险|开场|进剧情|动身)","",text)
    return bool(re.search(r"出发|启程|开始冒险|开始战役|进入战役|进入剧情|开始剧情|(?:模组|战役书|战役).{0,3}开场|开场.{0,3}(?:委托|场景)",positive))


def recall_terms(ctx):
    trail=ctx["主线与人物"]["最近主线锚点"]
    agreement=ctx.get("对照的旧委托") or trail[-1]
    ref=library.read(agreement["id"])
    if not ref or ref["kind"]!="campaign":return None
    seen=[m["text"] for m in ctx.get("世界档案",[]) if m.get("visible") and m.get("epoch")==ctx.get("当前主角视角编号")]
    places={"here":ctx["当前地点"]}
    previous=agreement.get("location","")
    if previous and re.split(r"[·／/]",previous)[0]==re.split(r"[·／/]",ctx["当前地点"])[0]:
        places["meeting"]=previous
    ask={"玩家":ctx["输入"],"此刻所在":ctx["当前地点"],"曾经见闻":seen[-8:],"当时委托记录":agreement["cause"],
         "可用地点":places,"据以核对的模组原文":handbook.focus(ref,ctx["输入"],1200)["text"]}
    reply=deepseek.ask("你是中文D&D主持。玩家只想复核已知委托。根据已发生的会面和模组原文回答其询问的当初条件。"
        "用一小段现场答话或回忆，保留人物口吻，分清开条件与已付钱。若后来又谈过，区分原本条件和已见证的新约定；已离去或死亡的人只在回忆中引用。没有动作或检定，停在玩家自己决定的时刻。"
        "若资料未交代对方是谁或如何交付，如实保留未知。保持现有真相和未公开的秘密。"
        "返回 JSON {\"observations\":\"一段给玩家的回复\",\"location\":\"here\",\"minutes\":0}。用可用地点键。只有玩家愿意去城内问人才可选择旧会面地点，否则原地回想。minutes是本地询问用时。",
        ask,stage="重温已知委托",temperature=.25,max_tokens=550)
    scene=reply.get("observations")
    mins=reply.get("minutes",0)
    if not isinstance(scene,str) or not scene.strip() or type(mins) not in (int,float) or not 0<=mins<=60:return None
    scene=scene.strip()
    place=places.get(reply.get("location","here"))
    if not place:return None
    draft={"observations":scene,"minutes":mins,"location":place,"canonical_scene":True,
           "storyline":{"route":ctx.get("玩家选择的路线","主线")},"memories":[{"kind":"event","topic":"复核先前委托",
           "text":scene,"source":ref["id"],"audience":"hero","witness":scene}]}
    worldbook.apply_route(draft,ctx)
    return draft


def observe_intent(text,threats):
    return deepseek.ask("只分类玩家正在执行的行动，返回JSON {key,method}。仅在玩家实际停下其他事来观察可达的对应现场时选perceive（看听迹象）、insight（判断人物）、investigate（分析结构）。physical仅用于当场实际掀开指定遮挡物或抓住正在操作它的手，必然直接看见其中实物；怀疑、询问、远看、尝试搜身但未实际接触均不算。其他行动、假设或目标不符返回method=other。不得代玩家决定。",
        {"玩家":text,"现场":[{"key":k,"对象":v["object"],"人物":v.get("owner"),"地点":v["place"]} for k,v in threats.items()]},
        stage="现场行动识别",temperature=0,max_tokens=120)


def public_scene(text,recent,place,name,profile):
    return {"玩家行动":text,"地点":place,"人物":name,
            "人物表现":{k:profile[k] for k in ("性格","作风","态度") if k in profile},
            "近期台词":[{"role":m["role"],"text":m["text"]} for m in retrieval.compact_dialogue(recent)[-5:] if m.get("role") in ("user","assistant") and m.get("text")]}


def play_scene(facts):
    story=deepseek.ask("你是DM。用中文以角色眼前的动作、环境和符合人物性格的对话演完这一拍，给玩家留下回应空间。"
        "只能呈现公开事实。将可见事实自然演出来；没有发现时写寻常的现场反应，不增写可疑细节，不宣告检定失败。"
        "玩家的猜测不是事实。保持项目、地点、道具连续，不改变引擎结算。返回JSON：scene为完整正文，attitude为公开态度；"
        "若要求劝退，warning填正文里的原话。",facts,stage="现场演出",max_tokens=800)
    checks.string(story.get("scene"),"场景叙事",3000)
    return story


def wager_scene(ctx,op,public,state,people):
    receipt=state["wagers"]["rounds"][-1]
    name=receipt["opponent"]
    prior=(people or {}).get(name,{}).get("interest",{})
    event={"profile":op.get("profile",{}),"impact":"受损" if receipt["delta_cp"]>0 else "获益" if receipt["delta_cp"]<0 else "中性",
           "ignored":op.get("ignored") is True}
    if prior.get("阶段",0)>=2 and event["ignored"]:event["impact"]="施压"
    profile=worldbook.interest_step(prior,event)
    stage=profile["阶段"]
    cue=("按画像正常来往","表现戒备，仍遵守约定","明确劝退或限度，给玩家退路",
         "根据此前的劝退与人物作风升级公开冲突，留给玩家回应空间")[stage]
    place=op.get("place") or ctx["当前地点"]
    facts=public_scene(ctx["输入"],ctx["近期对话"],place,name,profile)
    settlement=public[-1]
    facts.update(阶段要求=cue,已结算=list(public))
    if stage==2:facts["必填字段"]="warning：NPC明确劝退的一句直接引语，逐字写进scene"
    memories=[]
    if stage>=2 and profile["手段"]=="灰色":
        existing={k:v for k,v in state.get("concealed_threats",{}).items() if v["place"]==place and v["owner"]==name}
        fields=("object","truth","sign","inference","consequence","surface")
        payload={**facts,"幕后已有":existing,"利益画像":profile}
        for attempt in range(2):
            scheme=deepseek.ask("设计幕后诡计，只输出一层JSON。根据本局实际项目、现有物件与性格设计手法。"
                "仅在延续已有同一诡计时返回reuse（已有key）；否则按以下字段逐项填中文短句，不加外层字段："
                "activity（项目和手法短名）、object（可直接接触的遮挡物）、truth（实物真相）、sign（察觉迹象）、"
                "inference（调查推论）、consequence（揭穿时立即可见的反应）、surface（无暗示的正常表象）。",
                payload,stage="幕后设计",max_tokens=850)
            key=scheme.get("reuse")
            if isinstance(key,str) and key in existing:
                threat=existing[key]
                break
            try:
                activity=checks.string(scheme.get("activity"),"项目",60)
                details={k:checks.string(scheme.get(k),k,500) for k in fields}
            except ValueError as exc:
                if attempt:raise
                payload["需要补齐"]=str(exc)
                continue
            key,threat=encounters.open_threat(state,{**details,"key":"对局·"+name+"·"+activity,"place":place,
                "owner":name,"skill":"巧手","modifier":2,"motive":profile["底线"]})
            break
        if not threat.get("exposed"):
            found=encounters.notice_concealed(state,threat,"passive",public)
            if found:
                facts["可见事实"]=found
                memories.append({"kind":"clue","topic":name,"text":found,"witness":found,"source":"现场","audience":"hero","anchor":"隐蔽现场·"+key})
    story=play_scene(facts)
    line=story["scene"]
    event["attitude"]=story.get("attitude") or profile["态度"]
    if stage==2:
        warning=story.get("warning")
        if not isinstance(warning,str) or not warning.strip():
            reply=deepseek.ask("提取或续写NPC符合当前语气的一句劝退台词，JSON返回warning。",{"公开场景":line},stage="人物劝退",max_tokens=150)
            warning=reply.get("warning")
        warning=checks.string(warning,"劝退原话",240)
        if warning not in line:line+="\n\n"+warning
        event["warning"]=warning
    memories.append({"kind":"event","topic":name,"witness":line[:450],"text":line[:450],"source":"现场","audience":"hero"})
    return {"observations":line,"canonical_scene":True,"location":place,"minutes":0,"memories":memories,
            "storyline":{"route":ctx.get("玩家选择的路线") if ctx.get("玩家选择的路线") in ("支线","主线") else "支线"},
            "npc_updates":[{"name":name,"field":"关系","subject":"主角","fact":event["attitude"],"source":"现场",
                            "cause":settlement,"interest":event}]}


class InvalidScene(deepseek.ModelError):
    """All scene drafts failed validation."""


def _soft_check(attempt, fn, *args, **kwargs):
    """Enforce secondary prose guards strictly on attempts 0–1; soften on final attempt 2."""
    try:
        fn(*args, **kwargs)
    except ValueError:
        if attempt < 2:
            raise


def resolve(ctx, plan, public, rolls, state, *, people=None, observation=None):
    if plan.get("unrolled") and not plan.get("ops"):
        return {"observations":plan["unrolled"],"location":ctx["当前地点"],"minutes":0,"memories":[],"canonical_scene":True}
    if facts:=observation:
        return {"observations":play_scene(facts)["scene"],"location":facts["地点"],"minutes":0,"canonical_scene":True}
    if wager:=next((o for o in plan.get("ops",[]) if o.get("op")=="wager"),None):
        return wager_scene(ctx,wager,public,state,people)
    if (plan.get("stationary_dodge") and plan.get("ops")==[{"op":"use","name":"回避"}]
            and state["party"]["hero"].get("dodging") and state["combat"].get("active")
            and state["combat"]["order"][state["combat"]["index"]]=="hero" and not rolls):
        observations=retrieval.combat_observations(state)
        enemies_present=state["enemies"].keys() & state["combat"]["positions"].keys()
        if enemies_present and not observations["可见敌人的武器记录"] and not observations["听声辨位所得战线位置（尺）"]:
            return {"observations":"你留在原地，调整站姿准备闪避。眼下看不见对手的动作。你的动作已用，回合仍在继续。",
                    "minutes":0,"location":ctx["当前地点"],"memories":[],"canonical_scene":True,"limited_perception":True}
    if whisper:=rules_message.private_scene(ctx,plan,state):return whisper
    from dm import help_chat
    if not rolls and not state.get("combat",{}).get("active"):
        if assisted:=help_chat.pending_scene(plan.get("ops",[]),public,ctx):return assisted
    if plan.get("jump_gesture"):
        from dm import mobility_chat
        if gesture:=mobility_chat.gesture_scene(ctx,plan,public,state):return gesture

    if bridge_turn:=adventure_hooks.for_campaign(ctx).turn_override_scene(ctx,state,plan,public):return bridge_turn
    from dm import stonework_scene
    if stone_scene:=stonework_scene.resolve(ctx,plan,public,rolls,state,people,resolve):return stone_scene
    from dm import familiar_chat
    if result:=familiar_chat.scene(ctx,plan,public,state):return result
    ctx=familiar_chat.vantage(ctx,plan,state)
    from dm import thoughts_chat
    if mental:=thoughts_chat.scene(ctx,plan,public,state):return mental
    if vigil:=rules_sleep.wait_scene(ctx,plan,state):return vigil
    if berries:=rules_goodberry.wait_scene(ctx,plan,state):return berries
    if web_scene:=rules_web.scene(ctx,plan,public,state):return web_scene
    if hex_scene:=rules_hex.scene(ctx,plan,public,state):return hex_scene
    if plan.get("seeking_research"):
        ctx={**ctx,"世界档案":retrieval.witnessed_memories(ctx),
             "_prior_secrets":{},"资料摘录":[h for h in ctx.get("资料摘录",[]) if h.get("kind")!="campaign" or h.get("id")==ctx.get("此处原模组与实际变化",{}).get("冒险原文")]}
    if result:=rules_downtime.research.resolved_scene(ctx,plan,public,state):
        further=[o for o in plan["ops"] if not (o.get("op")=="downtime" and o.get("mode")=="research")]
        conversation=re.search(r"并问|顺便问|再问|并对.{1,9}说|然后.{0,8}(?:道谢|谈谈|聊聊|询问)",ctx.get("输入",""))
        if not further and not conversation:return result
        # The narrator of the other action gets the earned discovery only.
        # The private research design may include unrevealed campaign facts.
        clean={**ctx,"世界档案":retrieval.witnessed_memories(ctx),
               "_prior_secrets":{},"资料摘录":[h for h in ctx.get("资料摘录",[]) if h["kind"]!="campaign"]}
        clean.pop("此处原模组与实际变化",None)
        rest={k:plan[k] for k in ("verified","citations","intrinsic_time_only","road_scene","requested_check_results") if k in plan}
        rest.update(ops=further,guidance="调查已有公开收据。继续处理玩家本轮另行选择的行动。")
        extra=resolve(clean,rest,public,rolls,state,people=people)
        if result["observations"] not in extra["observations"]:
            extra["observations"]=result["observations"]+"\n\n"+extra["observations"]
        extra["memories"]=[*result["memories"],*extra.get("memories",[])]
        return extra
    if (plan.get("ops") and all(o.get("op") in {"downtime","recuperate"} or plan.get("booked_lesson") and o.get("op")=="advance" for o in plan["ops"]) and public
            and not text_match.has_any(ctx.get("输入",""),_DOWNTIME_CHAT_TERMS)):
        line="\n".join(public)
        return {"observations":line,"location":ctx["当前地点"],"minutes":state["minutes"]-ctx["权威角色与战局"]["minutes"],
                "canonical_scene":True,"memories":[{"kind":"event","topic":"休整期间的进度","text":line,"witness":line,"source":"现场","audience":"hero"}]}

    if waypoint:=adventure_hooks.for_campaign(ctx).travel_waypoint_scene(state,ctx,plan):
        return waypoint
    if traced:=rules_ranger.trace_scene(ctx,plan,state,public):return traced
    if lore:=rules_ranger.ordinary_lore(ctx,plan,state):return lore
    if road_draft:=adventure_hooks.for_campaign(ctx).road_scene_draft(plan,public):
        return road_draft
    if plan.get("declined_spell") and not plan.get("ops"):
        return {"observations":plan["declined_spell"],"minutes":0,"location":ctx["当前地点"],"memories":[],"canonical_scene":True}
    if (len(plan.get("ops",[]))==1 and plan["ops"][0].get("op")=="wake_sleep" and public
            and not text_match.has_any(ctx.get("输入",""),_WAKE_CHAT_TERMS)):
        elapsed=state["minutes"]-ctx["权威角色与战局"]["minutes"]
        return {"observations":"\n".join(public),"minutes":elapsed,"location":ctx["当前地点"],"memories":[],"canonical_scene":True}
    if plan.get("recap") and not plan.get("ops") and (result:=recall_terms(ctx)):
        return result
    lens=(retrieval.survey_context(ctx) if ctx.get("此处原模组与实际变化") and retrieval.ordinary_survey(ctx.get("输入",""),state)
          and all(o.get("op")=="check" for o in plan.get("ops",[])) else ctx)
    request = {k:v for k,v in lens.items() if k not in ("权威角色与战局","资料摘录","_prior_secrets","_registered_story","_engine_settled")}
    before_min = ctx.get("累计游戏分钟", 0)
    after_min = max(before_min, state.get("minutes", 0))
    request["当前世界时间"] = world_clock.summary(after_min)
    if after_min > before_min:
        request["本轮开始世界时间"] = world_clock.summary(before_min)
    if (leg:=state.get("travel",{}).get("hero_last",{})).get("arrived") and any(op.get("op")=="travel" for op in plan.get("ops",[])):
        request["抵达现场"]="已到达"+leg["location"]+"。演出角色看见的场所及可互动对象。"
    if route:=state.get("road_journey"):
        request["已结算护送路程"]={"当前路段":route.get("section"),"累计里程":route.get("miles",0),"距转入小径里数":max(0,route.get("turnoff_miles",0)-route.get("miles",0))}
    if not any(op.get("op")=="cast" for op in plan.get("ops",())):
        request["施法边界"]="本轮未执行新施法。不得把玩家意图演成法术喷发、命中或伤害；既有效果仅按已结算结果描写。"
    if hero:=state["party"].get("hero"):
        request["第二人称视角"]=f"本轮的「你」就是{hero['name']}。"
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
    if shared:=ctx.get("权威角色与战局",{}).get("仅当前交谈对象亲历的双方私语"):
        request["当前交谈对象可以回忆的双方私语"]=shared
        if acoustic:=ctx["权威角色与战局"].get("沉默术对本轮对白的影响"):
            request["已按现场位置结算的声音传播"]=acoustic
        request["现场交谈"]={"地点":ctx["当前地点"],"双方":ctx["权威角色与战局"].get("这次交谈的双方",[]),
                          "旁听者":"当面复述只表示向提问者开口。描述第三者的目光、反应或听闻前，核对当前地点已有的现场记录。担心泄密可以由说话者自己表达。"}
        if (distance:=scene_position.speaker_distance(ctx,state)) is not None:
            request["现场交谈"]["结算后双方相距（尺）"]=distance
        request["私语与本轮交谈"]="记录中发送者和接收者的方向必须保留。玩家当面提问时使用现场对白；只有本轮明确发动并成功结算了能力才能描述新的心灵传话。对方愿意复述时引用亲历原话，拒绝或转移话题时用可观察的言行表现。"

    if (authorized:=adventure_hooks.for_campaign(ctx).observation_permissions(ctx)) is not None:
        request["受托货车旁的玩家选择"]={"已明确选择":sorted(authorized),"本轮边界":"照实描述玩家察看的牛、车和缰绳。亲自握缰、登车及驾车离开分别由玩家选择。"}
    secrets=[m["topic"] for m in ctx.get("世界档案",[]) if m["kind"]=="secret"]
    if secrets:
        request["可复用的伏笔"]={"已有秘密名称":secrets,"登记":"发现新迹象时，clue.anchor 逐字取对应秘密名称。尚不清楚关系的现场发现可以记为 event。"}
    request["资料摘录"]=[h for h in ctx["资料摘录"] if h["kind"]=="campaign" and h in lens["资料摘录"] or h["id"] in plan.get("citations",[])]
    sheet_fields=("name","class","race","level","subclass","background","hp","max_hp","temp_hp","status","conditions","concentration","slots","slot_max","spells","prepared","xp","inventory","roleplay","inspiration","hands","armor","shield")
    def _narrator_card(c):
        row={f:c.get(f) for f in sheet_fields if c.get(f) not in (None,"",[]) or f in ("name","hp","max_hp","status")}
        active_fx=list(dict.fromkeys(e["name"] for e in c.get("effects",[]) if isinstance(e,dict) and e.get("name")))
        if active_fx:row["active_effects"]=active_fx
        return row
    request.update(规则意图=plan,公开结果=public,本次全部骰子=rolls,
                   结算后队伍={k:_narrator_card(c) for k,c in state["party"].items()},
                   结算后战局=state.get("combat"),现场探索法术=rules_exploration_magic.context(state,ctx.get("当前地点",state.get("scene_location",""))))
    if ground:=retrieval.visible_ground(state,state.get("scene_location") or ctx.get("当前地点")):
        request["结算后现场地面物件"]=ground
    if pending_tx:=custody_state.active_pending(state,state.get("scene_location") or ctx.get("当前地点",""),state.get("minutes",0)):
        request["待交接实物（尚未入账）"]=pending_tx
    if escrowed:=custody_state.active_escrow(state):
        request["当前抵押托管在外（不在背包）"]=escrowed
    if ent_view:=entourage.projection(state,state.get("scene_location") or ctx.get("当前地点","")):
        request.update(ent_view)
        request["随行载具与人员规则"]="status 为 following 的载具与随行NPC正随队伍一起在当前地点同行，status 为 parked/waiting 的留在各自标注地点；叙述现场与行程时必须严格保持一致，严禁让随行载具或车夫/随行NPC无故消失或突然闪现。"
    ff = check_request.fail_forward_context(state, state.get("scene_location") or ctx.get("当前地点", ""))
    if ff:
        request.update(ff)
    ops=plan.get("ops",[])
    affected=[o.get("merchant") for o in ops if o.get("op")=="trade"]
    affected.extend(o.get("npc") for o in ops if o.get("op")=="social_request")
    ctx["本轮利益交锋对象"]=[name for name in affected if isinstance(name,str) and name]
    if ctx["本轮利益交锋对象"]:request["本轮利益交锋对象"]=ctx["本轮利益交锋对象"]
    stunned=[c["name"] for c in state["party"].values() if "震慑" in rules_conditions.all_names(c)]
    if stunned:
        request["受震慑的队员"]={"队员":stunned,"状态原文":library.read("phb:r292-295")["text"],
                            "交谈记录":"按实际发生的方向分别写明谁说了原话、谁尝试回应、回应是否成句；事件标题与见证正文须描述同一结果。"}
    if state.get("combat",{}).get("active"):
        request.update(retrieval.combat_observations(state))
        unseen=set(state.get("enemies",{})).intersection(state["combat"].get("positions",{})).difference(request["可见敌人的武器记录"])
        if unseen:
            request["规则意图"]={"citations":plan.get("citations",[])}
            request["当前感知边界"]="至少有一名敌人当前不可见。只有列入可见敌人记录的对手才可描写身体、动作或兵器。等待时可以写主角自身的动作和现场环境，停在当前回合，敌人的新动作须有行动回执。"
            if any(o.get("op")=="use" and o.get("name") in {"闪避","回避"} for o in ops):
                request["回避生效条件"]=library.read("phb:r192-1526")["text"]
    if state.get("combat",{}).get("active") or any(o.get("op")=="equip" for o in ops):
        request["装备描写"]="按结算后队伍的 hands 和 armor 描写当前手持及穿戴。敌方武器以武器记录和已见场景为据。手持物未确认时，直接描写脚步、身体接触、姿态或表情，略去手中物件。"
    if text_match.has_any(ctx.get("输入",""),_THUNDER_TERMS):
        witnesses=[{"角色":c["name"],**c["thunder_witness"]} for k,c in rules_effects.all_units(state).items()
                   if c.get("thunder_witness") and rules_divination.where(state,k) is not None]
        if witnesses:
            request["最近雷鸣的个人听闻"]=witnesses
            request["回答听闻问题"]="听见者亲历的是一声雷霆巨响。方位、具体成因、施法者身份、其他人的感受各须另有见闻才可说出；角色可以就自己没有把握的细节坦言不清楚。"
    recognition=None
    if any(o.get("op")=="check" and o.get("skill")=="历史" for o in ops):
        refs=[h["text"] for h in request["资料摘录"] if h.get("kind")=="campaign" and "历史" in h["text"]]
        if refs:
            recognition={"现场原文":refs,"已见事实":[m["text"] for m in ctx.get("世界档案",[]) if m.get("visible") and m.get("place")==ctx.get("当前地点")]}
            request["历史检定叙事"]="依实际骰据讲述角色凭记忆想起的知识。本轮新揭示的内容限于检定对应的原文。实际物证及现场变化的成因只沿用已经确立的事实。"
    material_uses=plan.get(spell_material_story.FIELD,[])
    if rules_help.request_ops(ops) or any(isinstance(row,dict) and row.get("assisted_by") for row in rolls):
        request["合作的实际结果"]="区分谁帮忙和谁做了检定，只描写公开结果支持的配合与成败。单独一次协助尚未完成那项任务。"
        request["调查所得"]="可见的纹路、当事人的原话等可记作 event 并逐字摘取现场见证。若要把所得写成真实剧情线索，须同时提供它指向的既有秘密、模组原文，或有行动者、动机及两条调查途径的新秘密。"
    if any(o.get("op")=="jump" for o in ops):
        request["跳跃回执"]={o.get("actor","hero"):checks.actor(state,o.get("actor","hero")).get("last_jump") for o in ops if o.get("op")=="jump"}
        request["跳跃场景"]="按回执描述实际的助跑与腾跃尺数。已在场的队员可说话、开玩笑或做手势回应。队员若也完成跳跃或跨越障碍，须有他们自己的跳跃回执。"
    if material_uses:
        request["施法描写依据"]="规则意图中的实际施法用物来自施法时的行囊和选择。描写该实物；若使用法器替代，则以法器和法术效果来呈现施法。"
    if any(r.get("group_check") for r in rolls if isinstance(r,dict)):
        request["团体结果"]="以实际总通过人数裁定全队共同面对的事。单个成员骰低仍能受益于他人。先攻中尚未完成的任务等待下一位。玩家只做了观察或选路时，让他们自己决定是否出发。暗掷只讲实际可觉察的后果。"
    if text_match.has_any(ctx.get("输入",""),_REVISIT_TERMS) or re.search(r"按.{0,8}约定",ctx.get("输入","")):
        commitments=[(name,f["fact"]) for name,p in ctx.get("主线与人物",{}).get("相关人物档案",{}).items()
                     for f in p.get("当前事实",[]) if f.get("field")=="承诺" and f.get("fact")
                     and (f.get("place")==ctx.get("当前地点") or name in ctx["输入"])]
        if commitments:
            request["回访时仍须核对的承诺"]=commitments
            request["回访现场"]="逐项核对承诺中物品的位置、保管人和可做的操作。人物在约定范围内展示见闻；若已发生违约或转移，须有具体事件依据。保留现场物件最近一次可确认的位置。"
    request["本地幻象"]=rules_images.context(state,ctx.get("当前地点",state.get("scene_location","")),public=True)
    minor=rules_minor_magic.context(state,state.get("scene_location",""))
    if any(minor.values()):request["当前地点的戏法后果"]=minor
    if state.get("silence_areas"):
        request["声音传播"]=rules_silence.context(state,ctx.get("当前地点",state.get("scene_location","")))
        request["已确认整体在球内且免疫雷鸣的物件"]=rules_silence.covered_objects(state,state.get("scene_location",""))
        request["现场听觉"]="请按声源及听者当时位置叙述；区域中无法发声、声音无法传入。手势、字迹、脚印和视线仍可用于行动。位置不明不可擅自断言对方听到。"
    if (any(o.get("op")=="wake_sleep" or o.get("spell")==rules_sleep.NAME for o in ops)
            or any(rules_sleep.sleeping(c) for c in rules_effects.all_units(ctx.get("权威角色与战局",{})).values())):
        request["睡眠术结算后可见状态"]={c["name"]:sorted(rules_conditions.all_names(c)) for c in rules_effects.all_units(state).values()
                                     if not c.get("concealed") and rules_sleep.present(state,c)}
        request["唤醒后续"]="仍倒地者可睁眼或说话。站立、捡拾或重新装备先前掉落的武器各按真实行动结算；别提前替他们进行这些动作。"
    if request["本地幻象"] or any(o.get("op")=="image_interact" for o in ops):
        request["幻象叙事依据"]="本轮施法只产生影像。只有 image_interact 实际执行过，才叙述这次接触或调查。别提前代人穿触，不公开NPC未说出口的判断。"
        request["本次全部骰子"]=[roll for roll in rolls if not isinstance(roll,dict) or not roll.get("hidden")]
    if state["party"] and (ref:=library.read(rules_inspiration.GAIN)):
        request["扮演激励"]={"依据":ref["text"][:550],"裁定":"若本轮人物的实际行动体现特点、牵绊或缺点，可酌情给出 inspiration_awards 数组，每项为 actor、reason、witness（场景连续原句）。仅提出索要激励、填写设定或转述以往事迹不会获得奖励。"}
    if any(o.get("op")=="arcane_observe" or o.get("spell") in rules_divination.SPELLS for o in ops):
        elapsed=max(0,state["minutes"]-ctx["权威角色与战局"]["minutes"])
        if all(o.get("op") in {"arcane_observe","arcane_clue","equip"} or o.get("op")=="cast" and o.get("spell") in rules_divination.SPELLS for o in ops):
            return {"observations":"\n".join(public),"minutes":elapsed,"location":ctx["当前地点"],"memories":[],"canonical_scene":True,"arcane_only":True}
        request["侦察所得"]=[v for v in state.get("arcane_history",[]) if v["at"]>=ctx["权威角色与战局"]["minutes"]][-8:]
        request["侦察叙事"]="仅呈现本轮公开结果给出的存在、位置、灵光或物件使用属性；保留幕后身份、隐藏物品、诅咒、阵营及动机。未给出学派时不推测。鉴定不等于同调或取得物品。"
    if any(o.get("op")=="travel" for o in ops):
        request["权威行程"]=state.get("travel",{}).get("last",{})
        request["行程叙事"]="按结算的地点、时间和里程叙述。目的地未抵达时，停在途中供玩家选择；不能宣布获得未入账的物品。"
        if section:=request["权威行程"].get("road_section"):
            request["本段实际道路"]=section+"。大公路向南，转入三猪小径后才向东；按当前位置写作，途中可见的细节与下一处决策留给现场。"
    anchored_time=None
    early_opening,anchored_time=adventure_hooks.for_campaign(ctx).opening_create_frame(request,ctx,ops,public,starts_adventure(ctx.get("输入","")))
    if early_opening is not None:
        return early_opening
    combat_actions={"monster_action","cast","attack","move","stand","pickup","turn","start_combat","end_combat","effect","use","resource","feature","ruling","end_concentration","death_save","stabilize","charges","scene_object","tactic"}
    combat_actions.update({"light_object","dismiss_light","dancing_lights","read_magic","wake_sleep","berry","jump","step_wind"})
    if any(o.get("op") in {"cast","revive"} for o in ops):combat_actions.update({"equip","book_binding","book_progress","revive"})
    if plan.get("intrinsic_time_only") or ops and all(o.get("op") in combat_actions for o in ops) and not text_match.has_any(ctx.get("输入",""),_TIME_ACTION_TERMS):
        anchored_time=max(0,state.get("minutes",0)-ctx.get("权威角色与战局",{}).get("minutes",0))
        request["本轮引擎时长"]=f"{anchored_time}分钟。停在行动刚刚结算的时刻，保留仍在持续的效果。"
    minimum=return_time(ctx)
    if minimum:request["经过时间下限"]=f"此刻已赴次日的约，包含中间等待，合计至少 {minimum:g} 分钟。"
    from dm import town_visit
    if town_visit.fits(ctx):
        request["拜访现场"]="玩家已经说出口的问题，请在本轮演出店主的实际回应。若不愿透露姓名或修理活，也让玩家听到或看到对方的反应。"
    for attempt in range(3):
        work_guide=rules_downtime.OFFER_SCHEMA if ("downtime" in ctx.get("protocol_intents",()) or rules_downtime.INTEREST.search(ctx.get("输入",""))) else ""
        if ctx.get("本桌组织往来"):
            from dm import renown
            work_guide+="\n"+renown.GUIDE
        if ctx.get("已见门扇") or "门" in ctx.get("输入",""):
            work_guide+="\n"+scene_doors.GUIDE
        draft = deepseek.ask(retrieval.PRINCIPLES + "\n" + MEMORY_SCHEMA + worldbook.SCHEMA+work_guide,deepseek.ordered_payload(request),stage="场景与记忆",max_tokens=3400)
        try:
            if anchored_time is not None:draft["minutes"]=anchored_time
            if minimum and isinstance(draft.get("minutes",0),(int,float)):draft["minutes"]=max(draft.get("minutes",0),minimum)
            clean_scene_labels(draft)
            align_witnesses(draft, allow_fallback=attempt==2)
            attach_clues(draft,ctx,allow_observation=attempt==2,settled_spell_die=bool(attempt and plan.get("settled_spell_die")),
                         settled_assistance=attempt==2 and any(row.get("assisted_by") and not row.get("hidden") for row in rolls))
            journey_miles=_validate_scene(draft,ctx,state,last_attempt=attempt==2)
            if attempt<2 and not plan.get("recap"):
                _detect_repetition(draft,ctx)
            _soft_check(attempt, spell_material_story.validate, draft, material_uses)
            _soft_check(attempt, rules_mobility.verify_scene, draft, state, ops)
            _soft_check(attempt, rules_stabilizing.verify_scene, draft, state, ops)
            try:
                scene_doors.validate(draft,ctx)
            except ValueError:
                if attempt<2:raise
                draft.pop("door_notes",None)
            _soft_check(attempt, rules_alarm.check_scene, state, draft, public)
            from dm import memory_topics
            try:
                memory_topics.validate_scene(draft,ctx.get("输入",""),max(draft.get("minutes",0),state.get("minutes",0)-ctx.get("权威角色与战局",{}).get("minutes",0)),ops)
            except ValueError:
                if attempt<2:raise
                draft["memories"]=[m for m in draft.get("memories",[]) if isinstance(m,dict) and m.get("kind")=="secret"]
            _soft_check(attempt, check_request.verify_scene, draft, plan)
            from engine import rules_contests
            _soft_check(attempt, rules_contests.verify_scene, draft, rolls)
            from engine import rules_group_checks
            _soft_check(attempt, rules_group_checks.verify_scene, draft, rolls)
            adventure_hooks.for_campaign(ctx).validate_scene_post(ctx,draft,state,ops,rolls)
            _soft_check(attempt, rules_images.check_scene, draft, state, ops, ctx.get("输入",""))
            try:
                rules_inspiration.validate_awards(draft,state,ctx.get("输入",""))
            except ValueError:
                if attempt<2:raise
                draft["inspiration_awards"]=[]
            try:
                worldbook.validate(draft,ctx,last_attempt=attempt==2)
            except ValueError:
                if attempt<2:raise
                draft["npc_updates"]=[]
                draft["storyline"]={"route":ctx.get("主线与人物",{}).get("当前路线","主线")}
            if people is not None and draft.get("npc_updates"):
                if attempt==2:
                    cleaned_updates=[]
                    for row in draft["npc_updates"]:
                        try:
                            cleaned_updates.extend(worldbook.canonical_people(people,[row],place=draft.get("location") or ctx["当前地点"],scene=draft["observations"]))
                        except ValueError:
                            continue
                    draft["npc_updates"]=cleaned_updates
                else:
                    draft["npc_updates"]=worldbook.canonical_people(people,draft["npc_updates"],place=draft.get("location") or ctx["当前地点"],scene=draft["observations"])
            try:
                worldbook.apply_route(draft,ctx)
            except ValueError:
                if attempt<2:raise
                draft["storyline"]={"route":ctx.get("主线与人物",{}).get("当前路线","主线")}
            custody=[row for row in request.get("回访时仍须核对的承诺",[])
                     if text_match.has_any(row[1],_CUSTODY_PROMISE_TERMS)]
            hearing=request.get("最近雷鸣的个人听闻")
            if hearing or recognition or custody or ctx.get("权威角色与战局",{}).get("沉默术对本轮对白的影响") or _needs_review(ctx,plan,public,state,draft):
                _review_scene(ctx,plan,public,state,draft,custody=custody,recognition=recognition,hearing=hearing,journey_miles=journey_miles)
            if not draft.get("offers") and not any(o.get("op")=="trade" for o in plan.get("ops",[])):
                # Spoken offers often use pronouns ("这捆，四十铜") after a
                # player names the goods. Extract the DM's words before commit.
                if library_trade._prices(draft["observations"]) and text_match.has_any(ctx["输入"],_OFFER_QUERY_TERMS):
                    parsed = deepseek.ask("从店主的实际发言中登记仍待玩家接受的具体报价。只采信本轮店主提出的金额。"
                        "没有确定报价则返回 JSON {\"offers\":[]}。否则返回 offers 数组，单项含 actor(hero/companion)、"
                        "side(buy表示主角买,sell表示主角卖)、merchant、item(手册中的物品名)、lots(份数)、"
                        "amount_cp(总铜币价)、witness(逐字复制场景中含金额的连续原句)。"
                        "买卖标的可以由玩家本轮提问确定。不得用玩家声称的价格作依据。",
                        {"场景":draft["observations"],"玩家提问":ctx["输入"]}, temperature=0)
                    draft["offers"] = parsed.get("offers",[])
            # Validate contracts against one accepted scene.
            # A rejected rewrite cannot leave a quote or transfer available on the next attempt.
            accepted=dict(state)
            try:
                library_trade.record_offers(accepted,draft,ctx)
            except ValueError:
                if attempt<2:raise
                draft["offers"]=[]
            try:
                custody_state.record_pending(accepted,draft,ctx)
            except ValueError:
                if attempt<2:raise
                draft["transfers"]=[]
            if work_guide or state.get("downtime_offers"):
                try:rules_downtime.record_offers(accepted,draft,ctx)
                except ValueError:
                    if attempt<2:raise
                    # Preserve the witnessed conversation without awarding an
                    # unverified contract. The player can clarify it in play.
                    draft["work_offers"]=[]
            for key in ("market_offers","downtime_offers","pending_transfers"):
                if key in accepted:state[key]=accepted[key]
            for field in ("trail_witnesses","personal_observer"):draft.pop(field,None)
            draft["canonical_scene"] = True
            if "当前感知边界" in request:draft["limited_perception"]=True
            return draft
        except ValueError as exc:
            request["修正要求"] = str(exc)
            request["刚才的草稿"] = draft
    from engine import ability_sources
    if len(ops)==1 and ops[0].get("op")=="contest" and re.search(ability_sources.VOICE_MIMIC,ctx["输入"]):
        from engine import rules_contests
        pairs=list(rules_contests.pairs(rolls))
        if len(pairs)==1:
            left,right=pairs[0]
            skills=[side.get("skill") for side in (ops[0],ops[0].get("opponent",{}))]
            if set(skills)=={"洞悉","欺瞒"}:
                listener=(left,right)[skills.index("洞悉")]
                line=rules_contests.voice_verdict(listener)+"。"
                return {"observations":line,"location":ctx["当前地点"],"minutes":0,"memories":[],"canonical_scene":True}
    if len(ops)==1 and ops[0].get("op")=="rest" and public:
        # The party already completed this rest. Preserve its actual duration and
        # location if a scene draft keeps inventing an extra journey or event.
        elapsed=max(0,state.get("minutes",0)-ctx.get("权威角色与战局",{}).get("minutes",0))
        return {"observations":f"你们在{ctx['当前地点']}完成了这次休息。"+" ".join(public),
                "minutes":elapsed,"location":ctx["当前地点"],"memories":[],"canonical_scene":True}
    if public or rolls or (ops and ctx.get("_engine_settled")):
        lines=[line.strip() for line in public if isinstance(line,str) and line.strip()]
        guidance=plan.get("guidance") or ""
        # Use the planner's emphasis without printing private instructions.
        lines.sort(key=lambda line:line not in guidance)
        if not lines and isinstance(guidance,str):
            witnessed=[m.get("text","") for m in retrieval.witnessed_memories(ctx)]
            lines=[line for line in witnessed if line and line in guidance]
        summary=_plain_prose_fallback(lines,state,ctx["当前地点"])
        return {"observations":summary,"minutes":0,
                "location":ctx["当前地点"],"memories":[],"canonical_scene":True}
    raise InvalidScene("场景与记录未能对齐，请重试本回合或换种说法。")


def _plain_prose_fallback(lines, state, location):
    """Turn raw engine receipts into readable Chinese prose if all narration retries fail."""
    from view import plain_receipts
    clean=[]
    combat_opened=any("加入场景" in s or "先攻：" in s for s in lines)
    joined_names=[]
    hero_name=(state.get("party",{}).get("hero") or {}).get("name","你")
    for line in dict.fromkeys(lines):
        if m:=re.match(r"^(.+?)加入场景。?$",line):
            joined_names.append(m[1]);continue
        if "先攻：" in line or line.startswith(("轮到","第 ")) and line.endswith("。"):
            continue
        if re.search(r"移动[\d.]+尺",line):
            who=re.sub(r"被?移动.*$","",line).strip()
            if who==hero_name:
                clean.append("你迈步拉近距离，逼近到交手范围。")
            elif who:
                clean.append(f"{who}挪动位置，逼近到交手范围。")
            continue
        if m:=re.match(r"^(.+?)以(.+?)攻击(.+?)：.+?(成功|失败|命中目标|未命中目标)$",line):
            atk,weapon,tgt,res=m.groups()
            hit=res in ("成功","命中目标")
            tgt_label="你" if tgt==hero_name else tgt
            if atk==hero_name:
                clean.append(f"你挥起{weapon}朝{tgt_label}攻去，{'正中目标' if hit else '未能命中'}。")
            else:
                clean.append(f"{atk}用{weapon}朝{tgt_label}发动袭击，{'正中目标' if hit else '擦身落空'}。")
            continue
        if re.match(r"^.+?：\d+d\d+",line):
            continue
        if m:=re.match(r"^(.+?)\s*受到\s*(\d+)\s*点伤害，剩余\s*HP\s*(\d+)。?$",line):
            tgt,dmg,rem=m.groups()
            tgt_label="你" if tgt==hero_name else tgt
            clean.append(f"{tgt_label}硬吃下这一下（受创 {dmg} 点，眼下还剩 {rem} 点生命）。")
            continue
        clean.append(plain_receipts.format_line(line))
    parts=[]
    if combat_opened:
        foes="、".join(dict.fromkeys(joined_names))
        parts.append(f"局势骤然翻脸，{foes or '暗处的敌人'}现身逼近，战斗当场爆发。")
    parts.extend(dict.fromkeys(clean))
    combat=state.get("combat",{})
    if combat.get("active") and combat.get("order") and combat["order"][combat["index"]]=="hero":
        parts.append("现在轮到你出手了，你打算怎么应对？")
    elif not parts:
        parts.append(f"你仍在{location}，局势紧绷，眼下由你决定下一步。")
    return "\n\n".join(parts)


def remember(world, draft, engine_minutes, action_id, *, outcomes=None):
    obs = draft.get("observations")
    if not isinstance(obs,str) or not obs.strip():
        raise ValueError("缺少可呈现的场景")
    elapsed=max(engine_minutes, min(max(0,draft.get("minutes",0)),525600))
    world["elapsed"] = round(world["elapsed"]+elapsed,2)
    scene_doors.record(world,draft,world.get("location",""),action_id)
    early=scene_position.earlier_updates(world,draft)
    if early:
        worldbook.record(world,{"npc_updates":early},action_id)
        draft={**draft,"npc_updates":[r for r in draft.get("npc_updates",[]) if r not in early]}
    loc = draft.get("location")
    if isinstance(loc,str) and loc.strip():
        world["location"] = loc[:100]
    known = {m["topic"] for m in world["memories"] if m["kind"]=="secret"}
    rests=None if outcomes is None else {kind for kind,line in (("short","队伍完成1小时短休。"),("long","队伍完成8小时长休。")) if line in outcomes}
    new_entries=[]
    for m in draft.get("memories",[])[:24]:
        if not isinstance(m,dict) or not all(isinstance(m.get(k),str) and m[k].strip() for k in ("kind","topic","text","source")):
            continue
        kind, topic = m["kind"], m["topic"][:100]
        if kind not in ("event","npc","thread","secret","clue","ruling") or kind=="secret" and topic in known:
            continue
        visible = kind!="secret" and m.get("audience")=="hero"
        text, source = m["text"][:1000], m["source"][:250]
        if visible and draft.get("canonical_scene"):
            text = m["witness"].strip()
            from dm import memory_topics
            topic=m["topic"]=memory_topics.grounded(topic,text,elapsed,rests)
            departure=draft.get("_departed_scene")
            place=world["location"]
            if departure and text in obs[:departure["split"]] and text not in obs[departure["split"]:]:place=departure["place"]
            source = "本次亲历 · " + place
        entry = {"kind":kind,"topic":topic,"text":text,"source":source,"visible":visible,"epoch":world["epoch"],
                 "time":world["elapsed"],"action":action_id}
        if kind=="secret":
            known.add(topic)
            if m.get("actor") and m.get("motive") and m.get("evidence"):
                entry.update(actor=m["actor"],motive=m["motive"],evidence=m["evidence"])
        if m.get("witness_ids"):entry["witness_ids"]=m["witness_ids"]
        if kind=="clue" and m.get("anchor"):
            entry["anchor"] = m["anchor"]
        new_entries.append(entry)
    from dm import memory_topics
    world["memories"].extend(memory_topics.unique_witnessed_events(new_entries))
    worldbook.record(world,draft,action_id)


def narrate(draft, risk=""):
    return draft["observations"].strip()
