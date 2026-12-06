"""PHB 187, Recuperating. The day credit and its elective save survive separate turns."""
from engine import checks
from engine import initiative
from engine import rules_conditions
from engine import rules_effects
import re
from uuid import uuid4

SOURCE="phb:r187-1140"
PLAGUE="dmg:r190-0"
INTEREST=re.compile(r"休养|休養|调养|休养豁免")
SCHEMA=("recuperate 仅用于 PHB187 休养。mode=work，days、hours或minutes是玩家实际安排的日数与每日投入，默认一天八小时。"
        "三日后可选择进行DC15体质豁免，工作后玩家要求立即豁免时 roll:true，否则另用mode:roll。"
        "成功后根据玩家实际选择用mode:choose，benefit=advantage（随后24小时针对一种尚有效的疾病/毒素豁免）"
        "或 end（解除一项已登记的妨碍恢复生命值效应），subject=记录名，同名用subject_id。"
        "mode:decline为明确放弃已取得的一次机会。休养自身既非长休也不回血，不另填advance、check、effect或ruling。")


def _rec(card):
    return card.setdefault("downtime",{}).setdefault("recuperation",{"days":0,"total":0})


def _rows(card):
    for field in ("effects","condition_sources"):
        for row in card.get(field,()):
            if "suspended_left" not in row:yield field,row


def _plague(row):
    return row.get("name")=="下水道瘟疫" and row.get("source")==PLAGUE and row.get("ailment")=="disease"


def long_rest_block(card):
    return any(_plague(row) and not row.get("recovered_long_rest") for _,row in _rows(card))


def hit_die_recovery(card,amount):
    return amount//2 if any(_plague(row) for _,row in _rows(card)) else amount


def plague_after_rest(state,key,out):
    card=checks.actor(state,key)
    plague=next((row for _,row in _rows(card) if _plague(row)),None)
    if not plague:return
    success=checks.resolve_check(state,{"actor":key,"ability":"con","save":True,"dc":11,"reason":"抵抗下水道瘟疫",
                                   "against_ailment":plague.get("recuperation_id") or plague["name"]},out)
    rules_conditions.change_fatigue(state,key,-1 if success else 1,out)
    if success and rules_conditions.fatigue(card)==0:
        for field in ("condition_sources","effects"):
            if field=="effects":rules_effects.remove(state,key,lambda row:row is plague)
            elif field in card:card[field]=[row for row in card[field] if row is not plague]
        out.append(f"{card['name']}从下水道瘟疫中痊愈。")


def _options(card,register=False):
    if register:
        # An old anonymous ailment receives an identifier only on earning a choice.
        for name in tuple(card.get("conditions",())):
            if name in ("中毒","疾病"):
                card["conditions"].remove(name)
                card.setdefault("condition_sources",[]).append({"name":name})
    petrified="石化" in rules_conditions.all_names(card)
    result=[]
    for field,row in _rows(card):
        name=row["name"];modes=[]
        if not petrified and (row.get("ailment") in ("disease","poison") or name in ("疾病","中毒")):modes.append("advantage")
        if (field=="effects" and name=="冻寒之触" and row.get("source")=="冻寒之触") or (_plague(row) and not row.get("recovered_long_rest")):modes.append("end")
        if not modes:continue
        if register:row.setdefault("recuperation_id",uuid4().hex)
        if "recuperation_id" in row:result.append((row,modes))
    return result


def save_advantage(card,context,now):
    recent=card.get("downtime",{}).get("recuperation",{}).get("advantage",{})
    if recent.get("until",0)<=now:return False
    live=[row for row,allowed in _options(card) if "advantage" in allowed]
    cited=context.get("against_ailment")
    candidates=[row for row in live if cited and cited in (row.get("recuperation_id"),row["name"],row.get("source"))]
    return len(candidates)==1 and candidates[0]["recuperation_id"]==recent["subject_id"]


def wants_roll(request):
    if request is None:return True
    if re.search(r"(?:暂缓|先不|不(?:要|用|作|做|进行)?|之后再决定|再决定是否|等我决定)[^，。；！？]{0,10}(?:豁免|掷骰|投骰|检定)",request):return False
    return bool(re.search(r"豁免|掷骰|投骰|检定",request))


def _resolve(state,key,record,out):
    checks.require(record.get("stage")=="roll","还没有完成三个可计入的休养日，或这次豁免已经进行。")
    passed=checks.resolve_check(state,{"actor":key,"ability":"con","save":True,"dc":15,"reason":"完成三日休养"},out)
    record["stage"]="choose" if passed else ""
    record["rolled_at"]=state["minutes"]
    if not passed:out.append("本次休养豁免失败。");return
    live={row["recuperation_id"] for row,_ in _options(checks.actor(state,key))}
    if not live.intersection(record["eligible"]):
        record["stage"]="";out.append("豁免成功，已登记状况中没有仍可受益的一项。");return
    out.append("休养豁免成功。请选择解除一项妨碍恢复生命的效应，或对一种现有疾病或毒素取得24小时豁免优势。")


def _choose(state,key,op,record,out,request):
    mode=op.get("benefit");card=checks.actor(state,key)
    checks.require(record.get("stage")=="choose" and mode in ("end","advantage"),"须先通过本次休养豁免，再选择一种收益。")
    options=[(row,f) for row,f in _options(card) if mode in f and row["recuperation_id"] in record.get("eligible",[])]
    options=[row for row,_ in options if row["recuperation_id"]==op.get("subject_id") or
             not op.get("subject_id") and op.get("subject") in (row["name"],row.get("source")) and op.get("subject")]
    checks.require(len(options)==1,"请选择成功时已经登记且仍生效的一种病、毒或禁疗来源；同名项目请给出编号。")
    row=options[0];name=row["name"]
    if request is not None:
        checks.require((name in request or "这项" in request or "这一项" in request) and
                  bool(re.search("优势|抵抗|对抗" if mode=="advantage" else "解除|消除|终止|去除",request)),
                  "请让角色本人选择休养收益与具体状况。")
    if mode=="advantage":
        until=record["rolled_at"]+1440
        checks.require(state["minutes"]<until,"该次休养豁免随后的24小时已经过去。")
        record["advantage"]={"subject":name,"subject_id":row["recuperation_id"],"until":until}
        out.append(f"在第{until:g}分钟前，对抵抗{name}这项效应的豁免具有优势。")
    elif _plague(row):
        row["recovered_long_rest"]=True
        out.append(f"{card['name']}身上{name}妨碍长休恢复生命的这一项效应已终止。疾病的其他效应仍在。")
    else:
        rules_effects.remove(state,key,lambda fx:fx is row)
        out.append(f"{card['name']}身上的{name}禁疗效果已终止。")
    record["stage"]=""


def guard(ops,request):
    checks.require(not any(o.get("source")==SOURCE and o.get("op") in {"check","effect","ruling","book_progress","book_binding"} for o in ops),
              "三日休养的进度、豁免与收益须从实际休养流程结算。")
    if not any(o.get("op")=="recuperate" for o in ops):return
    checks.require(len(ops)==1,"单独结算这段休养及其豁免与收益，其他活动可在下一回合进行。")
    if request is not None:
        checks.require(not re.search(r"(?:我|声称|假装).{0,8}(?:早已|早就|已经).{0,8}休养|只(?:想)?问|不(?:打算|进行|要)休养",request),
                  "休养从已实际进行的活动开始登记。")


def apply(state,op,out,sources,request):
    from engine import rules_downtime as work
    work._expect({h["id"] for h in sources},SOURCE)
    key=op.get("actor","hero");card=state["party"].get(key)
    checks.require(card is not None and card.get("status")=="alive" and not state["combat"].get("active"),"休养需要在场的生者和非战斗时间。")
    checks.require(not set(op)&{"target","helpers","dc","success","heal","condition","advantage","rolls","amount","until","effect"},"休养的骰值、时限和对象由本人的实际进度决定。")
    mode=op.get("mode","work");record=_rec(card)
    if mode=="decline":
        checks.require(record.get("stage") in ("roll","choose") and (request is None or re.search(r"放弃|算了|不用这次",request)),"没有已明确放弃的休养机会。")
        record["stage"]="";out.append("已放弃本次休养机会。");return
    if mode=="choose":
        _choose(state,key,op,record,out,request);return
    if mode=="roll":
        checks.require(wants_roll(request),"是否进行已取得的休养豁免由玩家决定。")
        _resolve(state,key,record,out);return
    checks.require(mode=="work" and not record.get("stage"),"上一次休养还有待决定的豁免或收益。")
    days=checks.integer(op.get("days",1),1,3650,"休养天数");minutes=work._minutes(op)
    work._duration_allowed(request,days,minutes)
    if op.get("roll"):
        checks.require(wants_roll(request),"先按玩家决定是否进行休养豁免。")
    cutoff=work.nutrition_cutoff(state)
    checks.require(cutoff is None or cutoff>state["minutes"],"请先完成到期的饮食判定。")
    def advance(n):
        actual=n if cutoff is None else min(n,max(0,cutoff-state["minutes"]))
        if actual:initiative.clock(state,actual)
        return actual
    worked=0
    for day in range(days):
        w=work._calendar(card,state["minutes"]);before=w["minutes"].get("休养",0)
        if before>=480:
            checks.require(not(day==0 and request and re.search("今天|今日|同一天",request)),"今日已计入一日休养。")
            advance(w["start"]+1440-state["minutes"])
            if cutoff is not None and state["minutes"]>=cutoff:break
        left=minutes
        while left>0:
            w=work._calendar(card,state["minutes"]);before=w["minutes"].get("休养",0)
            chunk=min(left,w["start"]+1440-state["minutes"])
            if record["days"]==2 and before<480:chunk=min(chunk,480-before)
            actual=advance(chunk);worked+=actual;left-=actual
            w["minutes"]["休养"]=before+actual
            if before<480<=before+actual:
                record["days"]+=1;record["total"]+=1
                if record["days"]==3:
                    record.update(stage="roll",days=0,eligible=[row["recuperation_id"] for row,_ in _options(card,True)])
            if record.get("stage") or cutoff is not None and state["minutes"]>=cutoff:break
        if record.get("stage") or cutoff is not None and state["minutes"]>=cutoff:break
        if day+1<days:
            advance(1440-minutes)
            if cutoff is not None and state["minutes"]>=cutoff:break
    out.append(f"{card['name']}本次实际休养{worked:g}分钟，累计完成{record['total']}个休养日。")
    if record.get("stage")=="roll":
        if op.get("roll"):_resolve(state,key,record,out)
        else:out.append("本组三日已完成，可自行决定是否进行 DC 15 体质豁免。")
    if cutoff is not None and state["minutes"]>=cutoff:out.append(work.NUTRITION_PAUSE)


def sheet(card):
    rec=card.get("downtime",{}).get("recuperation")
    if not rec:return []
    suffix={"roll":"待决定是否豁免","choose":"豁免成功，待选收益"}.get(rec.get("stage"),f"本组 {rec['days']}/3 日")
    if rec.get("advantage"):suffix+=f" · {rec['advantage']['subject']}豁免优势期限为第{rec['advantage']['until']:g}分钟"
    return [{"name":"休养","detail":f"累计 {rec['total']} 个休养日 · "+suffix,"status":suffix,"source":SOURCE}]
