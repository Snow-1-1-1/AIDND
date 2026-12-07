from llm import deepseek
import re
from dm import retrieval
from engine import transactions
from engine.rules_research import ResearchReviewError, SOURCE, context, project, subject


def review(ctx,state,sources,ops):
    """Check whether the chosen method can disclose this fact in this world."""
    for op in ops:
        if op.get("op")!="downtime" or op.get("mode")!="research":continue
        actor=op.get("actor","hero")
        from copy import deepcopy
        from engine import rules_travel
        card=deepcopy(state["party"].get(actor,{}))
        if not card:raise ValueError("请选择在场的调查者。")
        view={"research_plans":deepcopy(state.get("research_plans",{}))}
        row,design=project(view,card,op,sources,rules_travel.context(ctx),ctx.get("输入",""))
        days=op.get("days",1)
        if type(days) is not int:raise ValueError("请给出实际投入的整数工作日。")
        if row["id"] in state.get("research_plans",{}) and not op.get("resume_access"):
            from engine import rules_downtime as work
            now=state["minutes"]
            calendar=card.get("downtime",{}).get("calendar",{})
            prior=calendar.get("minutes",{}).get("调查："+row["id"],0) if now<calendar.get("start",0)+1440 else 0
            possible=days if days>1 or prior>=480 or prior+work._minutes(op)>=480 else 0
            if row["days"]+possible<design["required"]:continue
        facts=ctx.get("世界档案",[])
        finding=design.get("finding") or {}
        source=next((h["text"] for h in sources if h["id"]==finding.get("source")),"")
        if finding.get("source","").startswith("campaign:") and not source:
            from books import library
            hit=library.read(finding["source"])
            source=hit["text"] if hit else ""
        pos=max(0,source.find(finding.get("quote","")))
        source=source[max(0,pos-440):pos+950]
        payload={"玩家问题":ctx["输入"],"课题":row["topic"],"当前调查地点":design["place"],"实际可用渠道":design["access"],
                 "调查者":{k:card.get(k) for k in ("name","conditions","effects","skills","languages","tools")},
                 "来源节选":source,"调查方案":design,
                 "先前公开情形":context(ctx)["research_witnesses"][-6:],
                 "相关世界事实":[{k:m.get(k) for k in ("kind","topic","text","evidence","time")} for m in facts[-10:]]}
        verdict=deepseek.ask("审核休整调查的因果关系。返回 JSON {ok:true} 或 {ok:false,issue:给主持的具体修正}。"
            "调查途径须在该地对该角色真正可用，检定与天数须符合具体方法。查获的那一句须回答或推进玩家的实际问题，能用此渠道得知；"
            "不能把主持备注、幕后动机或单凭玩家的断言当成资料。旧档案不能无缘无故得知敌人现况或被推翻的历史。"
            "无结果仅指此渠道没有查证，若已有明确可查的对应证据则不可漏答。",payload,temperature=0,stage="调查依据",max_tokens=220)
        if verdict.get("ok") is not True:raise ResearchReviewError(str(verdict.get("issue","请核对课题、已开放渠道与发现之间的依据。")))


def continuation(text,state,world,recent):
    """A clearly named repeat uses its saved ruling and the same rules transaction."""
    from books import library
    from engine import trade as library_trade
    from engine import rules_downtime as work
    hero=state.get("party",{}).get("hero",{})
    if not hero or state.get("combat",{}).get("active"):return None
    rows=hero.get("downtime",{}).get("research",[])
    body=re.sub(r"[\s，,。！!]","",text)
    for row in rows:
        match=re.fullmatch(r"我?(?:继续|接着)研究"+re.escape(subject(row["topic"]))+r"(?:今天)?(?:再|先)?(?:投入|花|用)("+work.NUM+r")(小时|分钟|天|日)",body)
        if not match:continue
        amount=library_trade._number(match[1])
        if amount<=0 or row["place"]!=world["location"]:return None
        refs=[library.read(sid) for sid in (work.DAY,SOURCE)]
        evidence=[{"id":h["id"],"title":h["title"],"quote":h["text"].split("\n",2)[-1].strip()[:620]} for h in refs]
        plan={"ops":[],"citations":[work.DAY,SOURCE],"verified":evidence,"intrinsic_time_only":True}
        checkpoint={"sources":refs,"recall":"","state":state,"plan":plan,"outcomes":[]}
        if row["status"]!="调查中":
            return {**checkpoint,"world":world,"evidence":evidence,
                    "fixed_reply":row.get("result","上次调查已在这里受阻。发现新材料或换一条可核实的途径后，可以再试。")}
        op={"op":"downtime","mode":"research","actor":"hero","project":row["id"],
            {"天":"days","日":"days","小时":"hours","分钟":"minutes"}[match[2]]:amount}
        ctx=retrieval.context(text,recent,state,world,refs,row["topic"])
        from engine.rules_travel import context as travel_context
        start=len(state["rolls"])
        try:
            review(ctx,state,refs,[op])
            results=transactions.apply(state,[op],refs,user_request=text,travel_context=travel_context(ctx))
        except ResearchReviewError:
            return None
        except ValueError as exc:
            return {**checkpoint,"world":world,"evidence":evidence,"fixed_reply":str(exc)}
        plan["ops"]=[op]
        return {**checkpoint,"outcomes":results,"rolls":state["rolls"][start:]}
    return None
