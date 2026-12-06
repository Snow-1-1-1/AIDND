"""One live Bardic Inspiration use from chat in an isolated game."""
import argparse
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import deepseek
from dm import director
from engine import rules


def trial():
    prompt="我用吟游诗人的职业特性「诗人激励」，以附赠动作对五尺外能听见我的同伴唱一小段曲子，让她保留这枚激励骰供稍后使用。"
    with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"trial.sqlite3")):
        campaign.init()
        with campaign.connection() as db:
            state,world=campaign.game(db)
            for actor,name,job in (("hero","辛弦","吟游诗人"),("companion","柯雅","战士")):
                rules.apply(state,[{"op":"create","actor":actor,"name":name,"race":"人类","class":job,"background":"艺人"}])
            world["location"]="营地"
            before=state["party"]["hero"]["resources"]["诗人激励"]["remaining"]
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        turn=str(uuid4())
        output={"prompt":prompt,"before":before,"plans":[],"passed":False}
        planner=director.plan_ops
        def observe(ctx,feedback=""):
            plan=planner(ctx,feedback)
            output["plans"].append({"ops":plan["ops"],"feedback":feedback.partition(" 上一批：")[0]})
            return plan
        try:
            with patch("dm.planning.plan_ops",side_effect=observe):
                result=campaign.run(turn,prompt)
                output["reply"]=result["messages"][-1]["text"]
                output["evidence"]=result["messages"][-1]["evidence"]
        except deepseek.ModelError as exc:
            output["error"]=str(exc)
        with campaign.connection() as db:
            state,_=campaign.game(db)
            output["calls"]=[dict(v) for v in db.execute("SELECT stage,ms,input,output,ok FROM api_calls WHERE turn_id=?",(turn,))]
        output["after"]=state["party"]["hero"]["resources"]["诗人激励"]["remaining"]
        output["bindings"]=list(state.get("book_bindings",{}).values())
        fx=state["party"]["companion"].get("effects",[])
        output["recipient_effects"]=fx
        registered=any(b["subject"] in {"companion","柯雅"} and b["source"]=="phb:r53-1559"
                       and b.get("until")==b.get("start",0)+10 and "d6" in str(b).lower() for b in output["bindings"])
        registered|=any(e.get("source")=="phb:r53-1559" and e.get("until")==10 and "d6" in str(e).lower() for e in fx)
        output["passed"]=bool(output.get("reply") and output["after"]==before-1 and registered and
                              any(c["stage"]=="开放特性裁定" and c["ok"] for c in output["calls"]))
        return output


def spend_trial(previous):
    """Start with the exact receipt exported by the earlier live grant."""
    original=json.loads(previous.read_text(encoding="utf8"))
    if not original.get("passed") or not original.get("recipient_effects"):raise ValueError("缺少已核验的真实受益者状态。")
    with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"spend.sqlite3")):
        campaign.init()
        with campaign.connection() as db:
            state,world=campaign.game(db)
            for actor,name,job in (("hero","辛弦","吟游诗人"),("companion","柯雅","战士")):
                rules.apply(state,[{"op":"create","actor":actor,"name":name,"race":"人类","class":job,"background":"艺人"}])
            state["party"]["companion"]["effects"]=original["recipient_effects"]
            state["party"]["hero"]["resources"][rules.bardic.NAME]["remaining"]=original["after"]
            world["location"]="货车营地"
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        prompt="请让柯雅实际做一次感知（察觉）检定，检查营地车旁泥里的足迹。她持有诗人激励骰，我想先看她的 d20 骰面，再决定要不要使用这枚骰子。"
        output={"legacy_receipt":original["recipient_effects"],"prompt":prompt,"passed":False,"plans":[]}
        first=str(uuid4());second=str(uuid4())
        try:
            planner=director.plan_ops
            def observe(ctx,feedback=""):
                plan=planner(ctx,feedback)
                output["plans"].append({"feedback":feedback.partition(" 上一批：")[0],"ops":plan.get("ops")})
                return plan
            with patch("dm.planning.plan_ops",side_effect=observe):
                result=campaign.run(first,prompt)
            output["preview_reply"]=result["messages"][-1]["text"]
            with campaign.connection() as db:state,_=campaign.game(db)
            pending=state.get("bardic_pending",{})
            output["shown_faces"]=pending.get("faces")
            if pending:
                final=campaign.run(second,"使用激励骰")
                output["result_reply"]=final["messages"][-1]["text"]
        except deepseek.ModelError as exc:output["error"]=str(exc)
        with campaign.connection() as db:
            state,_=campaign.game(db)
            output["calls"]=[dict(v) for v in db.execute("SELECT turn_id,stage,input,output,ok FROM api_calls WHERE turn_id IN (?,?)",(first,second))]
        row=next((r for r in reversed(state["rolls"]) if any("诗人激励" in str(e) for e in r.get("extra",[]))),{})
        output.update(roll=row,remaining=list(rules.bardic.receipts(state,"companion")))
        output["passed"]=bool(row and row["faces"]==output["shown_faces"] and
                              row["total"]==max(row["faces"]) + row["modifier"] +sum(e[1] for e in row["extra"]) and
                              not output["remaining"] and not state.get("bardic_pending"))
        return output


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--spend-from",type=Path,help="重放旧授予存档中的真实激励骰，并完成新的察觉检定")
    args=parser.parse_args()
    if not args.live:parser.error("请使用 --live 启动真实主持回合")
    result=spend_trial(args.spend_from) if args.spend_from else trial()
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("通过",result["passed"],"调用",len(result["calls"]),result.get("error",""))
