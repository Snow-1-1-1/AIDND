"""Player-facing PHB maneuver choices, source text and the two live die pools."""
import re

from books import library
from dm import text_match
from engine import rules_precision as precision
from engine.rules_paths import MANEUVERS

_BOTH_SUBJECTS = ("我们俩", "我们两人", "主角和同伴", "主角与同伴", "主角、同伴", "我和同伴", "我与同伴", "我、同伴", "队伍各自")
_QUERY_MARKERS = (
    "什么", "哪些", "多少", "几个", "几种", "几项", "几枚", "几颗", "几粒", "哪几", "哪种", "哪项",
    "含义", "意思", "解释", "介绍", "规则", "怎么", "如何", "可选", "一览", "清单", "列表",
    "?", "？", "查看", "查询", "列出", "列一下", "还剩", "剩余",
)
_OPTIONS_KEEP = ("可选", "可以选", "能选", "自选", "可供", "全部", "所有", "书中")
_ALL_MANEUVERS = ("全部", "所有", "十六种", "16种")
_DETAIL_WORDS = ("逐项", "逐个", "各自", "分别", "每种", "每项", "原文", "效果", "释义")
_NAMED_QUERY_WORDS = (
    "什么意思", "是什么", "是啥", "解释", "介绍", "条文", "规则", "原文", "什么效果",
    "有什么用", "有什么效果", "有什么区别", "怎么用", "怎么结算", "如何使用", "如何结算", "含义", "怎样用",
)
_UPGRADE_BLOCKS = ("如何获得", "怎么获得", "如何升级", "怎么升级", "如何变成", "怎么变成", "如何晋升", "怎么晋升", "战士如何加入", "战士怎么加入", "同伴如何加入", "同伴怎么加入")
_DIALOGUE_BLOCKS = ("我向", "我询问", "我去问", "“", "”", "「", "」")


def _subjects(text,state):
    party=state.get("party",{})
    text=re.sub(r"请?告诉我|请?帮我(?:查查?|看下|看看)|我想(?:知道|了解|问问?)","",text)
    if text_match.has_any(text,_BOTH_SUBJECTS):return ["hero","companion"]
    heroes=[]
    for who in ("hero","companion"):
        name=party.get(who,{}).get("name")
        markers=["我","主角"] if who=="hero" else ["同伴","队友"]
        if name and name not in ("hero","companion"):markers.append(name)
        if who=="hero" and text_match.has_any(text,("我的同伴","我的队友")):markers.remove("我")
        if text_match.has_any(text,markers):heroes.append(who)
    return heroes or ["hero"]


def _card_lines(card):
    choices=card.get("choices",{})
    feat="战技专家" in card.get("feats",[])
    master=card.get("subclasses",{}).get("战士")=="战斗大师"
    trained=[]
    groups=[]
    for selected,label,names in ((master,"战斗大师",choices.get("战技",[])),(feat,"战技专家",choices.get("专长·战技专家",{}).get("maneuvers",[]))):
        if selected:
            actual=[n for n in names if n in MANEUVERS]
            trained.extend(actual);groups.append(label+"习得"+("、".join(actual) if actual else" 0 项"))
    heading=f"{card['name']}已学 {len(set(trained))} 项战技"
    lines=[heading+"。"+("。".join(groups)+"。" if groups else "")]
    for key,label in ((precision.CLASS_POOL,"职业卓越骰"),(precision.FEAT_POOL,"专长卓越骰")):
        resource=card.get("resources",{}).get(key)
        if resource:lines.append(f"{label}剩余 {resource['remaining']} / {resource['max']} 枚。")
    if not any(k in card.get("resources",{}) for k in (precision.CLASS_POOL,precision.FEAT_POOL)):
        lines.append("角色卡尚未取得卓越骰。")
    return lines,set(trained)


def answer(text,state=None):
    if not isinstance(text,str) or len(text)>200:return None
    q=text.strip()
    named=[n for n in MANEUVERS if n in q]
    if not named and not text_match.has_any(q,("战技","卓越骰")):return None
    if text_match.has_any(q,_DIALOGUE_BLOCKS) or re.search(r"(?:我|帮我|我要|准备)(?:去|先)?(?:招募|雇[用佣]|邀请)|问(?:问)?(?:他|她|同伴|队友|酒保|卫兵|战士)|(?:地精|教官|酒保|铁匠|路人|守卫)(?:说|问)",q):return None
    if re.search(r"(?:我(?:现在|这次|要|想|决定|打算)?|帮我|给我|接着|顺便|随后|然后|马上|现在|再)(?:用|施展|发动|使用|消耗|攻击|移动|挥|砍|射|创建|建立|建卡|选择|学习|招募|邀请|绑定|替换)|(?:命中|失手|受伤)(?:时|就|后)(?:用|花|发动)|用(?:长剑|战斧|武器|弓|弩|匕首|这招|它)(?:来)?(?:攻击|打|射|刺)|(?:花|消耗)(?:掉)?(?:一|1)(?:枚|颗|粒)卓越骰(?:进行|来|用以)|(?:改选|直接选|帮我选)|(?:使用|发动|施展)(?:一次|本次)?(?:战技)?[^，。？?]{0,9}(?:打|砍|刺|攻击)(?:地精|敌人|目标|他|她)",q):return None
    if not text_match.has_any(q,_QUERY_MARKERS):return None
    options=bool(re.search(r"哪些战技(?:可以|可|能)?选|(?:可[以选]*|能|自选|要)[^。？?]{0,5}(?:哪些|哪几|几种|几项|多少)(?:种|项|个|招)?战技|(?:全[部套]|可选)(?:的)?战技|战技.{0,8}(?:清单|列表|可选|能选|可以选|都有哪些|一览)|(?:列出|看看|查看)(?:所有|全部|可选)战技",q))
    personal=bool(re.search(r"已(?:经)?(?:学|选)|习得.{0,3}(?:哪些|几)|学过|学了|掌握|卡上|我的战技|(?:我|主角|同伴|队友)(?:都)?(?:会|有)(?:什么|哪些)|(?:剩|还有|还剩|有).{0,5}(?:几|多少).{0,4}(?:枚|卓越骰)|卓越骰.{0,8}(?:剩|还有|多少|几枚)|(?:查询|查看)(?:我|主角|同伴|队友).{0,8}(?:战技|卓越骰)",q))
    if not personal and text_match.has_any(q,("有哪几种战技","有哪些战技","有什么战技","有哪几种可供选择的战技","有哪些可供选择的战技","有什么可供选择的战技")):options=True
    if personal and not text_match.has_any(q,_OPTIONS_KEEP):options=False
    if not named and "战技" in q and text_match.has_any(q,_ALL_MANEUVERS) and text_match.has_any(q,_DETAIL_WORDS):
        options=True;named=MANEUVERS
    if not(options or personal or named):return None
    if not options and not personal and named and not text_match.has_any(q,_NAMED_QUERY_WORDS):return None
    if all(n in {"反击","鼓舞","格挡"} for n in named) and named and not (personal or options or "战技" in q):
        if not re.fullmatch(r"(?:请|查规则|请问|查一下|解释下?|解释一下|介绍一下|战斗中)?(?:格挡|反击|鼓舞)(?:是什么意思|是什么|是什么效果|是啥|有哪些效果|有什么用|怎么用|如何使用|什么效果|条文|原文)?[呀呢吗啊。?!？]*",q):
            return None
    if text_match.has_any(q,_UPGRADE_BLOCKS):return None
    if personal and state is None:return None
    cited=[]
    def cite(source,excerpt=None):
        hit=library.read(source)
        if hit and not any(h["id"]==hit["id"] for h in cited):
            cited.append({"id":hit["id"],"title":hit["title"],"quote":excerpt or hit["text"][:275].strip()})
    lines=[]
    if options:
        lines.extend([f"《玩家手册》第 74 页共有 {len(MANEUVERS)} 种战技。","、".join(MANEUVERS)+"。",
                      "战技专家专长选 2 项（第 168 页）。战斗大师在战士 3 级选 3 项，在战士 7、10、15 级各新增 2 项；每次习得新战技时还可替换一项已学战技（第 73 页）。"])
        cite(precision.CLASS_SOURCE);cite(precision.FEAT_SOURCE)
    if named:
        # The complete maneuver paragraphs share one physical page. The UI opens that exact page.
        from engine import rules_maneuvers
        for name in named:
            quote=rules_maneuvers.evidence({},name)[1][0]["quote"]
            lines.append("《玩家手册》第 74 页　"+"".join(quote.splitlines()).strip())
            cite("phb:p74",quote)
    elif options:cite("phb:p74")
    if state is not None and (personal or options and state.get("party")):
        for who in _subjects(q,state):
            card=state.get("party",{}).get(who)
            if not card:
                lines.append("尚未建立"+("同伴" if who=="companion" else "主角")+"的角色卡。")
                continue
            owned,trained=_card_lines(card);lines.append("".join(owned))
            if options:
                lines.append(f"书中还有 {len(set(MANEUVERS)-trained)} 项未登记为{card['name']}已学；新增选择要取得专长或达到相应职业等级。")
            if precision.CLASS_POOL in card.get("resources",{}):cite(precision.CLASS_SOURCE)
            if precision.FEAT_POOL in card.get("resources",{}):cite(precision.FEAT_SOURCE)
    return "\n\n".join(lines),cited
