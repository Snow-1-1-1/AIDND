"""Separate an unsuccessful appraisal from what a character already saw or did."""
import re

import rules_stonecunning as stone


def subject(reason):
    found=re.findall(stone.WORK,str(reason))
    return found[-1] if found else "石制品"


def neutral_roll(row,public,actor,reason):
    if row.get("hidden") or row.get("success") is not False:return
    label="辨认"+subject(reason)+"的起源"
    before=row["text"];_,sep,after=before.rpartition("：")
    if sep:
        other="（岁月知识·历史）" if "（石中精妙）（岁月知识·历史）" in before else ""
        row["text"]=actor+" "+label+"（石中精妙）"+other+sep+after
        if before in public:public[public.index(before)]=row["text"]
    row["check_reason"]=label


_RECALL=re.compile(r"(?:我(?:翻看|回顾)(?:刚才的|之前的)?(?:冒险记录|冒险日志)[。；，,\s]*)?"
                   r"(?:上次|刚才|刚刚|上一轮|先前)(?P<who>同伴|我)?(?:用石中精妙)?(?:辨认|鉴定|检查|追溯)(?:那块|这块|那座|这座)?"
                   r"(?P<item>"+stone.WORK+r")(?:的(?:起源|来历))?的?(?:历史|智力（历史）)?检定的?(?:结果|骰面|点数)(?:是什么|是多少|如何|怎样)"
                   r"[？?。]?(?:我有(?:足够的)?证据(?:确定|断定|证明)(?P=item)(?:是|出自)[\u3400-\u9fff]{1,15}(?:的吗|吗)[？?。]?)?")


def recall(text,state,recent):
    """Use a visible receipt the same character witnessed, including after reopening."""
    match=_RECALL.fullmatch(text.strip())
    if not match:return None
    key="companion" if match["who"]=="同伴" else "hero"
    character=state.get("party",{}).get(key,{})
    for row in reversed(state.get("rolls",[])):
        if (row.get("hidden") or not row.get("stonecunning") or row.get("check_actor")!=key
                or subject(row.get("check_reason"))!=match["item"]):continue
        if row.get("success") is not False:return None
        visible=any(msg.get("role")=="assistant" and (msg.get("witnessed_for") or {}).get(key)==character.get("id")
                    and character.get("id") and row["text"] in msg.get("rolls",[]) for msg in recent)
        if not visible:return None
        # Reconstruct old receipts from the numerical outcome. Historical labels
        # sometimes repeated the player's guess in the question itself.
        numbers=f"d20 {row['faces']}，总计 {row['total']}，目标 {row['dc']}"
        return (f"{character['name']}上次辨认{match['item']}的检定未通过（{numbers}）。这次检定没有查明它的制作者或来历。",
                [stone.evidence()[1]])
    return None


def witnessed(ctx,key,target):
    # A player's guess, a narrator's private file, and an NPC's beliefs cannot
    # supply a new answer to a failed check. Reuse established local sightings only.
    actor_id=ctx.get("权威角色与战局",{}).get("party",{}).get(key,{}).get("id")
    records=[]
    for m in ctx.get("世界档案",[]):
        ids=m.get("witness_ids") or {}
        if (m.get("visible") and m.get("kind") in {"event","clue"} and m.get("epoch")==ctx.get("当前主角视角编号",0)
                and m.get("source")=="本次亲历 · "+ctx.get("当前地点","")
                and (actor_id in ids.values() if isinstance(ids,dict) and ids else actor_id in ids if ids else key=="hero")
                and target in m.get("text","") and 0<len(m["text"])<=270):
            records.append(m["text"])
    return records[-2:]


OTHER=re.compile(r"(?:询问|问|打听|请教|打招呼|致谢|道谢|招手|挥手|归还|交给|收起|借用|点亮|施放|施展|去找|放回|合上|翻开|举起|走向|离开|转身|拿起|买|卖|推门)")
CHECK=re.compile(r"石中精妙|石工知识|凿痕|刻痕|判断|辨认|推断|检定|掷骰|认出|来历|起源|产地|身份|年代|出自|哪一族|哪位工匠|制作者|工艺|猜测|我猜|我想知道|我怀疑|假设")
SEPARATE=re.compile(r"[。；;！!？?\n]+|[，,、]?\s*(?:随后|然后|接着|此外|另外|顺便|同时|并且|并(?=向|问|说|把|将|请)|再(?=问|把|还|去|向|将|拿|请))")


def remaining(text,targets):
    parts=[]
    for part in SEPARATE.split(text):
        part=part.strip("，,；; ")
        if not part:continue
        if re.search(r"(?:如果|若是?|只有|只要|要是)(?:这次)?(?:检定成功|鉴定成功|辨认出|认出|能认出|通过检定)",part):continue
        if OTHER.search(part) or not (CHECK.search(part) or any(t in part for t in targets)):
            parts.append(part)
    return "。".join(parts)


def ground_request(state,ops,request):
    """Carry a single explicit player-selected appraisal into its matching check."""
    if stone.NAME not in request:return ops
    candidates=[(i,op) for i,op in enumerate(ops) if op.get("op")=="check" and op.get("ability")=="int"
                and op.get("skill")=="历史" and not op.get("save")]
    if len(candidates)!=1:return ops
    i,op=candidates[0];card=state["party"].get(op.get("actor","hero"),{})
    if not stone.owned(card) or stone.applies(card,op):return ops
    reason=op.get("reason","")
    for phrase in re.split(r"[。；;，,!?！？\n]",request):
        if stone.NAME not in phrase or not stone.applies(card,{**op,"reason":phrase}):continue
        target=subject(phrase)
        if target not in reason or not re.search(stone.ORIGIN,reason):continue
        # Do not reinterpret a different historical question about an inscription.
        if re.search(r"(?:记载|碑文中|文字中|背景故事|关于人物|家族史|王朝史)",reason):continue
        grounded=list(ops)
        grounded[i]={**op,"reason":"辨认"+target+"的起源"}
        return grounded
    return ops


def origin_claim(row):
    protected=r"(?:来历|起源|产地|古代|年代|年头|历史|造于|出自|源自|产自|手笔|手艺|手工|所制|所造|制作|打造|建造|雕制|雕凿|开凿|雕刻|制成|风格|遗物|遗迹|遗产|遗留|王朝|时代|工匠|石匠|祖传|百年|千年)"
    return re.search(protected,row) is not None


def guard_plan(state,ops,request=""):
    """A written conclusion in a proposed operation must depend on its actual roll."""
    target=None
    examined=False
    for op in ops:
        if not isinstance(op,dict):continue
        if op.get("op")=="check":
            card=state.get("party",{}).get(op.get("actor","hero"),{})
            target=subject(op.get("reason")) if stone.applies(card,op) else None
            examined=examined or target is not None
        elif target and op.get("when")!="success" and op.get("op") in {"ruling","book_progress","book_binding","book_option","effect","item"}:
            claim=" ".join(str(op.get(k,"")) for k in ("name","subject","topic","text","fact","item","reason","effect","result"))
            if target in claim and origin_claim(claim):
                raise ValueError("石制品来历须等真实检定；相关结论不能无条件写入状态。独立行动可按原意结算。")
    move=re.search(r"(?:然后|接着|随后)我(?:把|将)?收起(?:自己(?:的)?)?(主手|副手)(?:的)?(?:武器|盾牌)",request)
    if examined and move:
        hand="main" if move[1]=="主手" else "off"
        if state["party"].get("hero",{}).get("hands",{}).get(hand) and not any(
                op.get("op")=="equip" and op.get("actor","hero")=="hero" and op.get(hand)==""
                and op.get("when") is None for op in ops):
            raise ValueError("角色也明确选择收起"+move[1]+"持物。请另用 equip 清空实际持握栏并核对行动经济。")


def check_side(draft,targets,known,successful):
    # Strip exact pre-existing sightings before checking a new assertion. A
    # separate successful stone appraisal remains eligible for its own result.
    import json
    lines=[draft.get("observations",""),draft.get("location","")]
    for k in ("memories","npc_updates","offers","work_offers","storyline"):
        if draft.get(k):lines.append(json.dumps(draft[k],ensure_ascii=False))
    parts=[]
    for line in lines:
        for fact in known:line=line.replace(fact,"")
        if line:parts.append(line)
    if not parts:return
    import deepseek
    result=deepseek.ask("核查一段独立行动是否凭空确认了先前历史检定未辨明的石制品来源。检查可见叙述和持久记录（含NPC、线索、秘密、约定）。"
        "有意图、提问、明确的个人猜想、普通身体动作或不知情的回答可以；直接或暗示肯定族属、制作者、产地、年代、风格，"
        "或悄悄把猜想存成幕后事实，均须有下列既有亲历支持。另一项真实成功的石中精妙可证实其实际鉴定对象的来历，"
        "不能把甲碑的成功结果混作乙碑的来源；指代不清则保留未知。独立事项照常。"
        "只返回JSON {\"valid\":true} 或 {\"valid\":false}。",{"失败对象":targets,"已证实亲历":known,"独立成功的检定":successful,"独立行动的草稿":parts},
        stage="石制品来源界限",temperature=0,max_tokens=80)
    if result.get("valid") is not True:
        raise ValueError("独立行动的叙事或档案仍将未辨明的石制品来历当作事实。")


def resolve(ctx,plan,public,rolls,state,people,narrate_other):
    failed=[r for r in rolls if r.get("stonecunning") and r.get("success") is False and not r.get("hidden")]
    if not failed:return None
    ops=list(plan.get("ops",[]));kept=[];consumed=[]
    after_failure=False
    for op in ops:
        if after_failure and op.get("when")=="success":continue
        actor=op.get("actor","hero")
        if op.get("op")=="check":after_failure=False
        if op.get("op")=="check" and op.get("ability")=="int" and op.get("skill")=="历史" and not op.get("save"):
            # Match to the actual rolled row even when other attempts succeeded.
            idx=next((i for i,r in enumerate(rolls) if i not in consumed and r.get("stonecunning")
                      and r.get("check_actor")==actor and subject(r.get("check_reason"))==subject(op.get("reason"))),None)
            if idx is not None:
                consumed.append(idx)
                if rolls[idx] in failed:
                    after_failure=True
                    continue
        if op.get("op")!="advance":kept.append(op)
    targets=list(dict.fromkeys(subject(r.get("check_reason")) for r in failed))
    known=list(dict.fromkeys(fact for r in failed for fact in witnessed(ctx,r["check_actor"],subject(r["check_reason"]))))
    lines=[]
    for r in failed:
        key=r.get("check_actor","hero")
        who="你" if key=="hero" else state["party"][key]["name"]
        lines.append(who+"检查了"+subject(r.get("check_reason"))+"。这次检定没能辨明它的来历。")
    receipt="\n".join(dict.fromkeys(lines))
    if known:receipt+="\n\n此前亲历的现场仍可确认：\n"+"\n".join(known)
    memo={"kind":"event","topic":"辨认"+"、".join(targets)+"的来历","text":lines[0],"witness":lines[0],
          "source":"现场","audience":"hero"}
    duration=max(0,state.get("minutes",0)-ctx.get("权威角色与战局",{}).get("minutes",0))
    remainder=remaining(ctx.get("输入",""),targets)
    plan["risk"]=""
    leftover=[row for row in rolls if row not in failed]
    other_public=[line for line in public if not any(r.get("text")==line for r in failed)]
    if not kept and not remainder:
        return {"observations":receipt,"minutes":duration,"location":ctx["当前地点"],"memories":[memo],"canonical_scene":True}
    other_plan={k:plan[k] for k in ("citations","verified","intrinsic_time_only","road_scene") if k in plan}
    other_plan.update(ops=kept,guidance="仅处理剩余的独立行动。先前的石制品鉴定没有查明作者、族属、年代或产地；请保留该未知状态。")
    clean={**ctx,"输入":remainder or "继续处理已经结算的独立行动。","_prior_secrets":{}}
    clean["世界档案"]=[m for m in ctx.get("世界档案",[]) if m.get("visible") and m.get("epoch")==ctx.get("当前主角视角编号",0)]
    clean["近期对话"]=[m for m in ctx.get("近期对话",[]) if m.get("role")=="assistant"]
    clean.pop("石中精妙检定",None)
    successful=[r.get("check_reason","") for r in leftover if r.get("stonecunning") and r.get("success") and not r.get("hidden")]
    for attempt in range(2):
        extra=narrate_other(clean,other_plan,other_public,leftover,state,people=people)
        try:check_side(extra,targets,known,successful)
        except ValueError:
            if attempt==0:
                other_plan["guidance"]+=" 重写独立事项，只说实际能做、能看到的事；所有记录也须保持这一点。"
                continue
            import deepseek
            raise deepseek.ModelError("独立行动的说法尚未与已知来源对齐；掷骰与动作已保留，可用原行动继续。")
        extra["observations"]=receipt+"\n\n"+extra["observations"]
        extra["memories"]=[memo,*extra.get("memories",[])]
        extra["minutes"]=max(duration,extra.get("minutes",0))
        return extra
