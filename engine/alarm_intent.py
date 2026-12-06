from engine import rules_alarm as alarm
from engine import checks
import re
from engine import rules_effects
from engine import rules_web


NUMBER=r"(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千]+)"


NUMBERS={n:i for i,n in enumerate("零 一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四 十五 十六 十七 十八 十九 二十".split())}
NUMBERS.update(两=2,三十=30)


QUESTION=re.compile(r"如果|假设|假如|也许|据说|能不能|可不可以|是否可以|要不要|可能|我想知道|听说|并不|取消|别施|不施|然后|接着|并且|再去|顺便|接下来|[？?]")


def number(t):
    if t.isdigit():return int(t)
    if "." in t:return float(t)
    if t in NUMBERS:return NUMBERS[t]
    if re.fullmatch(r"[二三四五六七八九]十[一二三四五六七八九]?",t):
        tens,unit=t.split("十");return NUMBERS[tens]*10+NUMBERS.get(unit,0)
    raise ValueError("请用明确的尺数说明距离或边长。")


def actor_prefix(text,s):
    c=s.get("party",{}).get("companion")
    if c:
        match=re.match(rf"(?:我(?:请|让)|请|让)?(?:同伴|队友|{re.escape(c['name'])})(?:来|去)?",text)
        if match:return "companion",text[match.end():]
    return "hero",re.sub(r"^我(?:自己)?","",text)


def action(text,s):
    if not s.get("alarms") or QUESTION.search(text):return None
    key,phrase=actor_prefix(text.strip().strip("。！"),s)
    if key not in s["party"] or not any(a["place"]==rules_web.place_of(s,key) for a in alarm.active(s)):return None
    name=next((a["name"] for a in alarm.active(s) if a["kind"]=="opening" and a["name"] in phrase),None)
    if name and re.fullmatch(r"(?:伸手|亲手)?(?:触碰|摸|碰)(?:一下|一碰|了)?(?:这扇|那扇|这道|那道)?"+re.escape(name),phrase):
        return {"op":"alarm_action","actor":key,"mode":"touch","name":name}
    move=re.fullmatch(r"(?:沿(?:现场|营地)?标尺)?(?:向|往)(前|后)(?:走|移动|步行)("+NUMBER+r")(?:英)?尺",phrase)
    if move:
        try:feet=number(move[2])
        except ValueError:return None
        return {"op":"alarm_action","actor":key,"mode":"walk","feet":feet*(1 if move[1]=="前" else -1)}
    for mode,pattern in (("sleep",r"(?:在(?:这里|此地|营地|营帐里))?(?:开始睡觉|睡下|躺下睡觉|入睡)"),
                         ("watch",r"(?:在(?:这里|此地|营地))?(?:开始|负责)守夜"),("wake",r"(?:现在)?醒来")):
        if re.fullmatch(pattern,phrase):return {"op":"alarm_action","actor":key,"mode":mode}
    return None


def exemptions(text,s,key):
    m=re.search(r"(?:让|指定)?([^，,。；;：:]{1,50}?)(?:不触发|不会触发|不引发)(?:警报(?:术)?)?|(?:豁免名单|排除名单|排除|豁免)[为是：: ]*([^，,。；;：:]{1,50})",text)
    if not m:return []
    names=re.split(r"以及|还有|和|与|、|及",m[1] or m[2])
    units=rules_effects.all_units(s);found=[]
    for n in names:
        n=re.sub(r"^(?:只让|只指定|我指定|指定|让|只|把|仅|施法者)","",n.strip())
        if n in ("我","我自己","自己","本人","我本人"):ids=[key if n in ("自己","本人") else "hero"]
        elif n in ("同伴","队友","我的同伴"):ids=["companion"] if "companion" in units else []
        else:ids=[k for k,c in units.items() if c.get("name")==n]
        checks.require(len(ids)==1,"请逐一说出不触发警报的生物，例如“我和同伴不触发”。")
        found.extend(ids)
    return list(dict.fromkeys(found))
