"""Play a freely chosen detour in an isolated save; retain observations and usage."""
import argparse
import json
import os
import sqlite3
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek


TURNS=[
    ("建卡","请为主角「阿黛」建卡：种族为木精灵，职业为游侠，背景为化外之民。其余按手册快速建卡。"),
    ("模组开场","我准备好了，按战役书的开场开始冒险。先让我听听委托人请我做什么，等我决定再动身。"),
    ("另走支线","我把护送的事暂且搁下，留在无冬城。我想去一家钟表铺，问问铺主怎么称呼、最近有没有一桩古怪的修理活。"),
    ("自选解法","我想从声音查起。我请铺主把有异状的物件留在原处，让我隔着柜台听一听，再请他明天见我时说说有没有变化。"),
    ("回访店主","我按昨天的约定，第二天回到同一家钟表铺找那位铺主。我问他，从上次到现在，他自己注意到了什么变化？"),
    ("回到主线","我想回到最早的护送委托。我在城里核实当初的委托人、交货地点和报酬。先不动身。"),
]


def main(output,resume=False):
    save=output.with_suffix(".bench.sqlite3").resolve()
    if not resume and (save.exists() or output.exists()):
        raise SystemExit("请选择新报告文件，或用 --resume 续办原测试。")
    if resume and not (save.is_file() and output.is_file()):
        raise SystemExit("续办需要同一份测试存档和报告。")
    rows=json.loads(output.read_text(encoding="utf8")) if resume and output.exists() else []
    call=deepseek.ask
    trace=[]
    def observe(system,payload,**kwargs):
        stage=kwargs.get("stage","主持")
        entry={"stage":stage,"input_chars":len(system)+len(json.dumps(payload,ensure_ascii=False))}
        for k in ("修正要求","上轮反馈","纠正"):
            if payload.get(k):entry["repair"]=str(payload[k])[:400]
        if stage=="结算复核" and payload.get("仍有效的保管承诺"):
            entry["reviewed_commitments"]=payload["仍有效的保管承诺"]
        trace.append(entry)
        result=call(system,payload,**kwargs)
        if stage=="结算复核" and result.get("ok") is False:entry["issue"]=result.get("issues","")[:400]
        if stage=="场景与记忆":
            entry["clue_anchors"]=[m.get("anchor") for m in result.get("memories",[]) if isinstance(m,dict) and m.get("kind")=="clue"]
        return result
    with patch.dict(os.environ,AIDM_SAVE=str(save)),patch.object(deepseek,"ask",side_effect=observe):
        campaign.init()
        for i,(name,prompt) in enumerate(TURNS):
            old=rows[i] if i<len(rows) else {}
            if old and not old.get("error"):continue
            trace.clear()
            action=old.get("action") or str(uuid.uuid4())
            start=time.perf_counter()
            err=""
            try: result=campaign.run(action,prompt)
            except deepseek.ModelError as exc:err=str(exc);result=campaign.snapshot()
            with campaign.connection() as db:
                _,world=campaign.game(db)
                usage=campaign.call_totals(db,action)
            msg=result["messages"][-1]
            visible=[m for m in world["memories"] if m.get("visible")]
            secret=[m for m in world["memories"] if m["kind"]=="secret"]
            row={"turn":name,"action":action,"prompt":prompt,"reply":msg["text"] if msg.get("action_id")==action else "",
                 "error":err,"stats":usage,"wall_ms":old.get("wall_ms",0)+round((time.perf_counter()-start)*1000),"location":world["location"],
                 "trace":old.get("trace",[])+list(trace),"prior_errors":old.get("prior_errors",[])+([old["error"]] if old.get("error") else []),
                 "minutes":world["elapsed"],"route":world.get("route"),"anchors":[s["id"] for s in world.get("story",[])],
                 "people":sorted(world.get("people",{})),"promises":[f["fact"] for p in world.get("people",{}).values()
                        for f in p["facts"].values() if f["field"]=="承诺"],
                 "visible_events":len(visible),"clues":sum(m["kind"]=="clue" for m in visible),"secrets":len(secret),
                 "secrets_with_two_leads":sum(len(m.get("evidence",[]))>=2 for m in secret)}
            rows[i:i+1]=[row]
            output.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
            print(name,row["location"],row["route"],usage["calls"],row["wall_ms"],err,flush=True)
            if err:break


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--resume",action="store_true")
    parser.add_argument("--recap-from",type=Path,help="从一个已完成的测试战役复制现场，仅实测复述委托。")
    args=parser.parse_args()
    if args.recap_from:
        origin=args.recap_from.resolve()
        if not origin.name.endswith(".bench.sqlite3") or not origin.is_file() or args.output.exists():
            parser.error("请指定现有 .bench.sqlite3 测试存档和新报告文件。")
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"copy.sqlite3")):
            with sqlite3.connect(origin.as_uri()+"?mode=ro",uri=True) as src,campaign.connection() as dest:src.backup(dest)
            turn=str(uuid.uuid4());start=time.perf_counter()
            response=campaign.run(turn,TURNS[-1][1])
            row=response["messages"][-1]
            with campaign.connection() as db:
                _,w=campaign.game(db)
                stages=[dict(v) for v in db.execute("select stage,ms,input,output from api_calls where turn_id=?",(turn,))]
            args.output.write_text(json.dumps({"prompt":TURNS[-1][1],"reply":row["text"],"stats":row["stats"],"stages":stages,
                "wall_ms":round(1000*(time.perf_counter()-start)),"route":w["route"],"location":w["location"],
                "anchors":[s["id"] for s in w["story"]]},ensure_ascii=False,indent=2),encoding="utf8")
            print(row["stats"],w["location"],flush=True)
    else:main(args.output,args.resume)
