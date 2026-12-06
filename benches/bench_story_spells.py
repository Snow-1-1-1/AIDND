"""Exercise improvised object magic and a ritual conversation in temporary games."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import deepseek
from dm import director
from engine import rules


def trial(spell,job,prompt,attempts=3):
    with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"demo.sqlite3")):
        campaign.init()
        with campaign.connection() as db:
            state,world=campaign.game(db)
            rules.apply(state,[{"op":"create","name":"艾芙","race":"人类","class":job,"background":"智者","spells":[spell]}])
            slots=state["party"]["hero"]["slots"][:]
            world["location"]="货车营地"
            world["memories"].append({"kind":"event","topic":"拉车的牛","text":"一头健康的拉车牛在营地草地吃草，旁边有零散石子。","visible":True,"source":"现场","epoch":0})
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        start=time.perf_counter();action=str(uuid4());errors=[];result=None
        trace=[]
        planner=director.plan_ops
        def observe_plan(ctx,feedback=""):
            plan=planner(ctx,feedback)
            trace.append({"feedback":feedback.partition(" 上一批：")[0],"ops":plan.get("ops",[]),"need":plan.get("need",[])})
            return plan
        with patch("dm.planning.plan_ops",side_effect=observe_plan):
            for _ in range(attempts):
                try:
                    result=campaign.run(action,prompt);break
                except deepseek.ModelError as exc:
                    errors.append(str(exc))
                    if isinstance(exc,deepseek.AccountError):break
        with campaign.connection() as db:
            state,world=campaign.game(db)
            calls,inputs,outputs,network=db.execute("SELECT count(*),sum(input),sum(output),sum(ms) FROM api_calls WHERE turn_id=?",(action,)).fetchone()
            stages=[dict(v) for v in db.execute("SELECT stage,count(*) calls,sum(input) input,sum(output) output,sum(ms) ms FROM api_calls WHERE turn_id=? GROUP BY stage",(action,))]
        message=result["messages"][-1] if result else {}
        duration=state["minutes"]
        scene=rules.exploration_magic.context(state,world["location"])
        bindings=[(b["subject"],b["until"]) for b in state.get("book_bindings",{}).values()]
        bindings.extend((b["中心"],b["到期分钟"]) for b in scene["照明"])
        applied=bool(result and message.get("evidence") and slots==state["party"]["hero"]["slots"])
        if spell=="光亮术":applied=applied and any("石" in name and abs(end-duration-60)<.001 for name,end in bindings)
        else:applied=applied and 10<=duration<10.2 and "牛" in message["text"] and any(b["法术"]==spell for b in scene["交流"])
        return dict(spell=spell,passed=applied,minutes=duration,bindings=bindings,retries=len(errors),
                    calls=calls,input=inputs,output=outputs,api_ms=network,wall_ms=round((time.perf_counter()-start)*1000),
                    reply=message.get("text",""),errors=errors,stages=stages,plans=trace)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=Path(__file__).parents[1]/".aidm"/"story-spells.json")
    parser.add_argument("--attempts",type=int,choices=(1,2,3),default=1)
    parser.add_argument("--spell",choices=("动物交谈","光亮术"))
    args=parser.parse_args()
    jobs=[("光亮术","法师","我用随身材料包施放光亮术，触碰营地脚边的石子，让它发光。我把这颗石子留在营地。"),
          ("动物交谈","德鲁伊","我花十分钟仪式施放动物交谈，想知道营地那头拉车牛刚才看到了什么。我只问它一个问题。")]
    out=[]
    for job in jobs:
        if args.spell and args.spell!=job[0]:continue
        out.append(trial(*job,attempts=args.attempts))
        print({k:v for k,v in out[-1].items() if k!="reply"},flush=True)
        args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
        if any("HTTP 402" in e or "HTTP 401" in e or "HTTP 403" in e for e in out[-1]["errors"]):break
