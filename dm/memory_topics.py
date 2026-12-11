"""Keep labels of witnessed memories consistent with the event and its clock."""
import re
from dm import text_match


EVENTS = {
    "过夜":r"过(?:了|完)?(?:整整)?(?:一|整)?夜|过(?:了)?一晚|过夜|度过(?:了)?(?:整个|一)?(?:夜晚|夜|晚)|待了(?:整整)?一夜|留宿|夜宿|露宿|睡(?:了)?(?:整整)?一(?:整)?夜|守了(?:整整)?一夜|(?:一直)?(?:等|待|睡|守)(?:到了?|至)天亮",
    "扎营":r"扎(?:下|起|好|了)?营|搭(?:好|起|建|了)?(?:了)?(?:帐篷|营帐|营地)|立下营地",
    "长休":r"长休(?:息)?","短休":r"短休(?:息)?",
}
_REPORT_TERMS = (
    "提到", "提及", "谈及", "谈起", "讲述", "回忆", "传闻", "听说", "问道", "问起",
    "询问", "邀请", "建议", "表示", "告诉", "提醒",
    "他说", "她说", "它说", "店主说", "守卫说", "你说", "我说",
    "道:", "道：", "道，", "道,", "道「", "道“",
    "说:", "说：", "说，", "说,", "说「", "说“",
    "问:", "问：", "问，", "问,", "问「", "问“",
)
_REPORT_SPEAK_RE = re.compile(r"跟.{1,8}说")
_FUTURE_TERMS = (
    "打算", "计划", "将会", "将在", "将要", "准备", "想要", "想在", "约好", "约定",
    "打定主意", "决定", "预定", "拟在", "若要", "可以", "提议",
)
_FUTURE_TAIL_TERMS = ("明晚", "以后", "日后", "下次", "待会儿", "将来")
NEGATIVE = re.compile(r"没有|并未|尚未|未曾|没(?:有)?(?:在.{0,8})?(?:过夜|留宿|长休|短休|扎营)|不(?:会|能|曾|想|打算|愿|必|用|作|再)?(?:在.{0,8})?(?:过夜|扎营|留宿|长休|短休)|拒绝|放弃")
_CONDITIONAL_TERMS = ("是否", "能否", "能不能", "会不会", "如果", "假如", "倘若", "要是", "未决定")
_HISTORY_TERMS = ("上一次", "上次", "上一个", "上一回", "上回", "前一天", "前一晚", "昨日", "昨晚", "昨夜", "早年", "往年", "从前", "曾经")
_ONGOING_TERMS = ("开始", "刚开始", "刚刚开始", "着手", "正在", "刚搭好", "准备用")
QUOTED = re.compile(r"「[^」]*」|『[^』]*』|“[^”]*”|\"[^\"]*\"")


def _has_report(text):
    return text_match.has_any(text, _REPORT_TERMS) or bool(_REPORT_SPEAK_RE.search(text))


def modes(fragment, match):
    """Classify only the clause containing the event. Quoted speech retains its speaker."""
    start=max(fragment.rfind(c,0,match.start()) for c in "。！？；\n")+1
    before=fragment[start:match.start()]
    clause=fragment[start:match.end()]
    earlier=before.rsplit("，",1)[-1].rsplit(",",1)[-1]
    flags=set()
    if _has_report(before) or any(q.start()<=match.start()<q.end() for q in QUOTED.finditer(fragment)):flags.add("reported")
    if text_match.has_any(earlier,_FUTURE_TERMS) or any(t in earlier[-18:] for t in _FUTURE_TAIL_TERMS):flags.add("planned")
    if NEGATIVE.search(clause):flags.add("negative")
    if text_match.has_any(before,_CONDITIONAL_TERMS) or fragment[match.end():match.end()+1] in ("？","?"):flags.add("conditional")
    if text_match.has_any(earlier,_HISTORY_TERMS):flags.add("historical")
    if text_match.has_any(earlier,_ONGOING_TERMS):flags.add("ongoing")
    return flags


def minutes_claim(text):
    """Only an explicit elapsed action, excluding times of day and future plans."""
    pattern=r"(?:等待|等候|守候|训练|赶路|停留|研读|休息|睡|值守|持续|耗时|用时|等)(?:了|整整|满|足|共|约|近|耗时|用时|达)*\s*(\d+(?:\.\d+)?|[两一二三四五六七八九十半]+)\s*(?:个)?(分钟|小时|天|周)"
    digits=dict(zip("一二三四五六七八九",range(1,10)),两=2,半=.5)
    for m in re.finditer(pattern,text):
        if modes(text,m):continue
        token=m[1]
        if token[0].isdigit():n=float(token)
        elif "十" in token:
            tens,_,ones=token.partition("十");n=10*digits.get(tens,1)+digits.get(ones,0)
        elif token in digits:n=digits[token]
        else:continue
        yield n*{"分钟":1,"小时":60,"天":1440,"周":10080}[m[2]]


def terms(text,pattern):
    return [modes(text,m) for m in re.finditer(pattern,text)]


def witnessed_label(witness,category):
    # Keep attributions if a speaker is describing an earlier night or a future stay.
    if category and (QUOTED.search(witness) or _has_report(witness)):
        return witness.strip(" 。")[:100]
    sentences=text_match.split_sentences(witness)
    for line in sentences:
        if category and re.search(EVENTS.get(category,r"(?!)"),line):return line.strip(" 。")[:100]
    for line in sentences:
        for clause in text_match.split_clauses(line):
            if re.search(r"(?:你|队伍|一行人).{0,24}(?:停(?:下|住|步)|驻足|歇脚)",clause):
                return clause.strip(" 。")[:100]
    return (sentences[0] if sentences else witness).strip(" 。")[:100]


def stop_only(request):
    if not request:return False
    # End today's play or halt a journey does not itself authorize a night to pass.
    stop=re.search(r"(?:就在|只在|只想|只要|先|就|便|原地).{0,16}(?:停下|停步|停住|驻足|歇脚)|到此为止|不再(?:继续)?(?:赶路|前进)|不继续赶路",request)
    if not stop:return False
    for pattern in (EVENTS["过夜"],EVENTS["长休"],r"(?:等|待)到(?:明天|早晨)"):
        if any(not (qualifier&{"reported","negative","conditional","historical"}) for qualifier in terms(request,pattern)):
            return False
    return True


def validate_scene(draft,request,elapsed,ops):
    """If the visible scene itself extends an explicit stop, the director must revise it."""
    if not stop_only(request) or any(o.get("op")=="rest" for o in ops):return
    scene=draft.get("observations","")
    for m in re.finditer(EVENTS["过夜"]+"|"+EVENTS["长休"],scene):
        prefix=scene[max(0,m.start()-28):m.start()]
        if modes(scene,m) or not re.search(r"(?:你们?|我们|大家|队伍|一行人)[^。！？；]{0,24}$",prefix):continue
        raise ValueError(f"玩家只要求停步，本轮经过{elapsed:g}分钟。请叙述实际停步，把之后是否过夜留给玩家决定。")


def grounded(topic,witness,elapsed=None,rests=None):
    """Unknown elapsed/operations denotes a legacy read; keep its witnessed past facts."""
    if not witness or not isinstance(topic,str):return topic
    for category,pattern in EVENTS.items():
        claims=terms(topic,pattern)
        if not claims:continue
        observed=terms(witness,pattern)
        if category=="过夜" and not observed:
            passage=re.search(r"(?:入夜|夜幕|天黑|夜色|安顿下来|睡下|扎营|搭(?:起|好|了)帐篷).{0,75}(?:次日|翌日|翌晨|第二天|天亮|破晓|清晨)|(?:次日|翌日|第二天)(?:清晨|天亮|一早).{0,20}(?:醒来|收起帐篷|拆营)",witness,re.S)
            if passage:observed.append(modes(witness,passage))
        for qualifier in claims:
            if not any(qualifier==mode or qualifier=={"reported"} and "reported" in mode for mode in observed):
                return witnessed_label(witness,category)
            if qualifier:continue
            if category in ("长休","短休") and rests is not None:
                if ("long" if category=="长休" else "short") not in rests:
                    return "本轮休整记录"
            if elapsed is not None and elapsed==0 and category=="过夜":return "夜间见闻"
    stated=list(minutes_claim(topic))
    if stated and elapsed is not None and max(stated)>elapsed+1e-8:
        return witnessed_label(witness,None) if not list(minutes_claim(witness)) else "本轮行程记录"
    return topic


def unique_witnessed_events(rows):
    seen={}
    result=[]
    for row in rows:
        if (row.get("kind")!="event" or not row.get("visible") or not row.get("action")
                or not str(row.get("source","")).startswith("本次亲历 · ") or row.get("witness_ids")):
            result.append(row)
            continue
        key=(row["action"],row.get("epoch"),row.get("time"),row["source"],row["text"])
        if key not in seen:
            seen[key]=len(result)
            result.append(row)
            continue
        index=seen[key]
        first=result[index]
        aliases=dict.fromkeys([*first.get("topic_aliases",[]),row["topic"],*row.get("topic_aliases",[])])
        aliases.pop(first["topic"],None)
        if aliases:result[index]={**first,"topic_aliases":list(aliases)}
    return result


def for_recall(rows):
    result=[]
    for row in rows:
        if row.get("kind")!="secret" and row.get("visible") and str(row.get("source","")).startswith("本次亲历 · "):
            title=grounded(row["topic"],row.get("text",""))
            if title!=row["topic"]:row={**row,"topic":title}
        result.append(row)
    return unique_witnessed_events(result)
