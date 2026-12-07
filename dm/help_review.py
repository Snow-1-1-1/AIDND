from engine import checks as checks_module
from engine.rules_help import THREAD, evidence, obvious, request_ops


def review(state,ops,ctx):
    """Adjudicate individual ability and practical benefit for open-ended methods."""
    from llm import deepseek
    decisions={}
    for op in request_ops(ops):
        if op.get("target"):continue
        task=op.get("task","");method=op.get("method","")
        if not isinstance(task,str) or not isinstance(method,str) or not task or not method or THREAD.search(task):continue
        if obvious(task,method):continue
        key=op.get("actor","hero");ally=op.get("ally")
        if not isinstance(key,str) or not isinstance(ally,str):continue
        pair={}
        for who in (key,ally):
            card=checks_module.actor(state,who)
            pair[who]={k:card.get(k) for k in ("name","abilities","tools","inventory","conditions","status","species","race")}
        _,quotes=evidence()
        visible=[{"role":m.get("role"),"text":m.get("text","")[-480:]} for m in ctx.get("近期对话",[])[-4:] if not m.get("withheld")]
        verdict=deepseek.ask("你是桌边规则裁判。核对本次协助是否符合所给原文和现场。返回 can_attempt（协助者能独立尝试该行为）、useful（多人和这个方法实质有益）、reason（一句具体理由）。两个布尔量均须为真才产生协助。技能不熟练并不普遍等于不能尝试。不要替角色掷骰、发物品或提前宣布成功。",
                         {"原文":[p["quote"] for p in quotes],"请求":ctx.get("输入",""),"地点":ctx.get("当前地点",""),
                          "行动":{p:op.get(p) for p in ("actor","ally","task","method","ability","skill","tool")},
                          "角色":pair,"现场":visible},stage="协助可行性",temperature=0,max_tokens=210)
        decisions[key,ally,task,method]=verdict
    return decisions
