"""A player's explicit request for a present, uncertain check needs a fresh engine result."""
import re
from books.catalog import SKILL, SKILL_ALIAS
from dm import text_match

PHB="phb:p174-s1:1"
REQUEST=re.compile(r"(?:让|由|用|交给)(?:这次|本次|一颗|实际(?:的)?)?(?:骰子|骰点|掷骰(?:的结果)?|骰面|d20)(?:来|去|实际)?(?:决定|判定|裁定|判断|说了算)|(?:请|帮我|给我|现在|这次|我要|我来|直接|实际|正式)(?:为我|给我|帮我|按规则|进行|再|实际|投一次|做一次|进行一次|作一次|做|作|当场|用|替我|先)*[一项次个]*(?:投骰|掷骰|掷出?d20|骰一次|检定)|我(?:选|要|决定|现在|想)?(?:实际)?(?:投骰|掷骰)|掷骰(?:子)?(?:来|以)?(?:决定|判定|看看|试试)|请.{0,12}(?:用|掷).{0,3}骰.{0,6}(?:决定|判定|结算)",re.I)
ROLL_TERMS=("检定","骰子","骰点","骰面","掷骰","投骰","d20")
PAST_TERMS=("上次","昨天","上一轮","上一回合","上一次","之前","刚才","刚刚","先前","历史记录","历史骰据","历史骰点","历史掷骰记录","当时")
NAMED_CHECK=re.compile(r"(?:请|帮我|给我|现在|这次|我要|我来)(?:为我|给我|帮我|按规则)?(?:做|作|进行|掷)(?:一次|一项|一个)?"
                       r"(?:公开|主动|秘密|隐蔽|实际|暗中)?的?\s*(?:力量|敏捷|体质|智力|感知|魅力)?\s*[（(]?(?:"
                       +"|".join(map(re.escape,(*SKILL,*SKILL_ALIAS)))+r")[）)]?\s*检定")
NOW=re.compile(r"现在.{0,8}(?:再试|执行|掷|投|重试|试一次|尝试)|这次(?:我|请|再|用)|这回(?:我|请|再)|重新(?:掷|投|尝试)|再试一(?:次|遍)|这一次")
QUERY=re.compile(r"(?:能否|可以|可不可以|能不能|是否|怎么|怎样|如何|何时|什么时候).{0,6}(?:让|用|由)?(?:骰子|掷骰|投骰)|怎么(?:判断|掷|投|骰|检定|算)|如何(?:决定|判断|进行|掷|投|检定)|规则.{0,8}(?:是什么|怎么|如何)|(?:需要|应该|能不能|可不可以|是否(?:要|该|需要)?).{0,5}(?:掷骰|投骰|用骰子)|(?:结果|点数|DC|难度).{0,5}(?:多少|是什么|是什么来着)|当时.{0,8}(?:通过|过关|成功|失败)|记得吗|帮我回顾|只(?:问|想了解|想知道)|是怎么|什么情况下")
NEG=re.compile(r"(?:先不|暂不|不用|别|不要|不能|不打算)(?:真的|立即|实际|再|请)?(?:检定|掷骰|投骰|掷|用骰子|让骰子)|不(?:要)?重(?:掷|骰)")
_NON_CHECK_ROLLS=("伤害骰","生命骰","初始属性","随机遭遇表","随机表","4d6","掷先攻","掷一次先攻")
_FUTURE_HYPO=("假如","假设","如果下次","如果以后","如果要","如果想","下次再","下次让","将来","万一","以后再用","以后再")
_HIDDEN_ROLL_TERMS=("暗骰","暗投","暗掷","暗中","秘密","隐藏检定","隐藏骰","隐藏结果","不公开")
_BLOCK_TERMS=("不许","不准","不能","不可","不再","不接受","不允许","拒绝","必须先","需先","缺少","已经离开","已经碎裂","已经锁死","已经结束","尚未开放","不在场")
_NATIVE_OPS={"attack":("攻击","瞄准","射击","命中"),"cast":("施法","施展","施放","法术"),
             "social_request":("游说","说服","交涉","威吓","欺瞒","谈判"),"beast":("野兽伙伴","兽伴"),
             "feature":("使用能力","发动能力","使用特性","发动特性")}
_SCENE_COND=("如果","要是","假如","倘若","才算","否则","上次","先前","下回","下次","前一次","上一轮","考不过就","考不过不收","过了就","过了才")
_SCENE_PASS=("通过了","顺利通过","成功过关","成功通过","顺利过关","过关了","考过了","检定成功")
_SCENE_FAIL=("没通过","没有通过","没过关","没有过关","没考过","没有考过","没成功","没有成功","未通过","未能通过","未过关","未能过关","未考过","未能考过")
INSTRUCTIONS="玩家要求用本轮骰子判定这次具体尝试。可行且不确定时先提交该行动者的主动 check（ability、skill、dc、具体 reason）；沿用相同考验已确认的条件。攻击等有自带检定的动作沿用它的原生骰。以前的骰、无关骰、被动值或单纯经过时间都不能代替。若现场确实不允许，请给 blocked_check，逐字摘取最近公开现场中阻止这次尝试的原句。真实检定完成前，不宣布考核过关、失败或授课。"


def intent(text):
    if not text_match.has_any(text,ROLL_TERMS,ci=True):return ""
    if text_match.has_any(text,_NON_CHECK_ROLLS,ci=True) or re.search(r"掷.{0,4}先攻|骰子.{0,4}决定.{0,10}(?:角色名|职业|种族|出身|颜色|去哪|走哪|选哪|吃什么|属性值)",text,re.I):return ""
    parts=text_match.split_sentences(text_match.strip_quotes(text))
    current=False
    for part in parts:
        if not (REQUEST.search(part) or NAMED_CHECK.search(part)) or NEG.search(part):continue
        if re.search(r"(?:不要|别|暂不|先不|不用)(?:为我|帮我|给我)?(?:做|进行|作|掷).{0,16}检定",part):continue
        if text_match.has_any(part,_FUTURE_HYPO) or re.search(r"等.{0,8}再掷",part):continue
        if (text_match.has_any(part,PAST_TERMS) or QUERY.search(part)) and not NOW.search(part):continue
        current=True
    if current:return "current"
    if QUERY.search(text) or text_match.has_any(text,PAST_TERMS) or NEG.search(text):return "reference"
    return ""


def retry_context(text,state,recent):
    if intent(text)!="current" or not NOW.search(text):return {}
    shown={line for msg in recent if msg.get("role")=="assistant" for line in msg.get("rolls",[]) if isinstance(line,str)}
    candidates=[]
    for row in reversed(state.get("rolls",[])):
        if row.get("text") not in shown or "dc" not in row or not row.get("faces"):continue
        label=row.get("check_reason") or row["text"].split("：",1)[0]
        shared={text[i:i+2] for i in range(len(text)-1) if text[i:i+2] in label and re.fullmatch(r"[\u3400-\u9fff]{2}",text[i:i+2])}
        if shared:candidates.append({"上次考验":label[:160],"当时DC":row["dc"]})
        if len(candidates)>=3:break
    return {"可对照的已公开旧门槛（须另掷本次）":candidates} if candidates else {}


def fail_forward_context(state, location):
    """Project consecutive non-combat obstacle failures into Planner & Narrator context."""
    attempts = state.get("obstacle_attempts") or []
    if not attempts:
        return {}
    now = int(state.get("minutes") or 0)
    place = str(location or state.get("scene_location") or "").strip()
    active = [
        {
            "技能": e.get("skill") or e.get("ability") or "",
            "上次DC": e.get("dc"),
            "连续失败次数": int(e.get("fails", 0)),
            "近期尝试": list(e.get("reasons", []))[-4:],
        }
        for e in attempts
        if isinstance(e, dict)
        and int(e.get("fails", 0)) >= 1
        and (not place or e.get("location") == place)
        and now - int(e.get("at", 0)) <= 120
    ]
    if not active:
        return {}
    out = {"当前地点受阻与连续失败记录": active}
    if any(row["连续失败次数"] >= 2 for row in active):
        out["连续失败破局要求（Fail-Forward）"] = (
            "玩家在同一障碍已连续失败 2 次及以上。严禁继续原地复读「毫无松动/还是打不开，再想别的法子」。"
            "规则裁判与叙事主持必须在本轮实质改变局势——三选一："
            "(1) 若玩家换了合理新方法或新工具，允许降低难度或给予优势并明确推进；"
            "(2) 带代价推进（强行打开/通过但付出时间、响动惊动周围、擦伤或工具受损等明确后果）；"
            "(3) 明确宣告此路/此法行不通，并主动揭示一条可感知的替代路线、新线索或旁侧入口，打破僵局。"
        )
    return out


class MissingCheck(ValueError):pass


def _actors(ctx,state):
    txt=ctx.get("输入","");party=state.get("party",{})
    others=[k for k,c in party.items() if k!="hero" and re.search(r"(?:由|让|请|替|给)(?:"+re.escape(c["name"])+r"|同伴|队友)",txt)]
    return others or ["hero"]


def options(ctx,state):
    actors=_actors(ctx,state)
    return {k for k in actors if k in state.get("party",{}) and state["party"][k].get("status")=="alive"}


def paused(reason=""):
    return {"ops":[],"unrolled":"本次检定尚未进行，结果待定。"+reason}


def witnessed(block,ctx):
    if not isinstance(block,str) or not 5<=len(block)<=200:return ""
    if not text_match.has_any(block,_BLOCK_TERMS):return ""
    public=[m.get("text","") for m in ctx.get("世界档案",[]) if m.get("visible")]
    public.extend(m.get("text","") for m in ctx.get("近期对话",[]) if m.get("role")=="assistant")
    index=next((i for i in reversed(range(len(public))) if block in public[i]),None)
    if index is None:return ""
    if NOW.search(ctx.get("输入","")) and any(text_match.has_any(line,("允许","同意","可以","现在","要么")) and text_match.has_any(line,("再试","重考","再来一次")) for line in public[index+1:]):return ""
    return "当前仍适用的现场条件是“"+block+"”。"


def validate_plan(ctx,state,plan):
    tag=intent(ctx["输入"]);ops=plan.get("ops",[])
    plan.pop("unrolled",None);plan.pop("requested_check_results",None)
    if tag=="reference":
        if any(o.get("op") in {"check","contest","group_check","group_join"} for o in ops) and not text_match.has_any(ctx["输入"],("我尝试","我试着","我再试","我动手","我决定","现在动手","现在尝试","现在试一次")):
            raise ValueError("玩家在问既有骰据、规则或明确要求暂缓。请沿用记录回答。")
        return
    if tag!="current":return
    actors=options(ctx,state)
    if not actors:return paused("指定角色目前无法执行这项尝试。")
    # A player calling for their own active roll expects to see the dice in chat.
    if not text_match.has_any(ctx["输入"],_HIDDEN_ROLL_TERMS):
        for op in ops:
            if op.get("op") == "check" and op.get("actor", "hero") == "hero" and "hero" in actors and not op.get("passive"):
                op["hidden"] = False
    if not ops and (why:=witnessed(plan.get("blocked_check"),ctx)):return paused(why)
    allowed={"check","contest","group_join"}
    allowed.update(k for k,terms in _NATIVE_OPS.items() if text_match.has_any(ctx["输入"],terms))
    if any(t in ctx["输入"] for t in ("能力","特性")) and any(v in ctx["输入"] for v in ("使用","发动")):
        allowed.add("feature")
    if any(o.get("op")=="downtime" and o.get("mode")=="research" and o.get("actor","hero") in actors for o in ops):return
    from engine import rules_contests
    ops=[o.get("action_op",{}) if o.get("op")=="bardic" and o.get("mode")=="preview" else o for o in ops]
    from engine import rules_group_checks
    if any(o.get("op")=="group_check" and actors.intersection(rules_group_checks.members(state,o)) for o in ops):return
    if not any(o.get("op") in allowed and not o.get("passive") and (o.get("actor","hero") in actors or
               o.get("op")=="contest" and actors.intersection(rules_contests.participants(state,o))) for o in ops):
        raise MissingCheck(INSTRUCTIONS)


def receipts(ctx,state,ops,rows):
    if intent(ctx["输入"])!="current":return []
    actors=options(ctx,state);names=[state["party"][k]["name"] for k in actors]
    native=any(o.get("op") not in {"advance","check"} for o in ops)
    from engine import rules_group_checks
    group=[{"group_pending":r["group_pending"],"success":r.get("group_success"),"hidden":bool(r.get("hidden")),"reason":r.get("check_reason","")}
           for r in rules_group_checks.outcomes(rows) if actors.intersection(r["group_members"])]
    chosen=[r for r in rows if not r.get("group_check") and isinstance(r.get("success"),bool) and r.get("faces") and
            (r.get("check_actor") in actors or native and not r.get("check_actor") and any(r.get("text","").startswith(n) for n in names))]
    if not chosen and not group:raise MissingCheck("本批没有为本轮玩家选择产生实际检定骰。请检查条件操作与行动人，提交可实际执行的检定。")
    return group+[{"success":r["success"],"hidden":bool(r.get("hidden")),"reason":r.get("check_reason",""),
             **({"contest_outcome":r["contest_outcome"]} if "contest_outcome" in r else {})} for r in chosen]


def verify_scene(draft,plan):
    rs=plan.get("requested_check_results",[])
    if len(rs)!=1:return
    if "group_pending" in rs[0]:return
    if rs[0].get("contest_outcome")=="tie":return
    succeeded=rs[0]["success"]
    for line in text_match.split_clauses(draft.get("observations","")):
        if text_match.has_any(line,_SCENE_COND):continue
        failed=text_match.has_any(line,_SCENE_FAIL) or (text_match.has_any(line,("本轮","这次","这一项","你的检定","这场检定","这项考核")) and text_match.has_any(line,("失败","没过","未过")))
        passed=text_match.has_any(line,_SCENE_PASS)
        if (succeeded and failed) or (not succeeded and passed and not failed):
            raise ValueError("本轮实际检定"+("成功" if succeeded else "失败")+"。请让本次尝试的叙事与它相符，保留现场尚未定下的选择。")
