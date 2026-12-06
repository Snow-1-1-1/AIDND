import re
from engine import rules_stonecunning as stone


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
