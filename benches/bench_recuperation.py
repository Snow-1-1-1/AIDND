"""Real chat in an isolated game. Save either outcome of the DC 15 roll."""
import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from dm import campaign
from engine import rules as r
from engine import rules_recuperation as rec


def patient():
    state=r.initial();state["scene_location"]="橡木客舍"
    r.apply(state,[{"op":"create","name":"鹿鸣","class":"战士","race":"人类","background":"士兵"}])
    r.conditions.apply_condition(state,"hero","下水道瘟疫",{"source":rec.PLAGUE,"ailment":"disease"},[])
    r.conditions.change_fatigue(state,"hero",1,[])
    return state


def main(folder,resume=False):
    folder.mkdir(parents=True,exist_ok=resume)
    os.environ["AIDM_SAVE"]=str(folder/"campaign.sqlite3");campaign.init()
    if resume:
        trace=json.loads((folder/"receipts.json").read_text(encoding="utf8"))
    else:
        trace=[];state=patient()
        with campaign.connection() as db:
            _,world=campaign.game(db);world["location"]=state["scene_location"]
            world["memories"].append({"kind":"event","topic":"确诊","text":"鹿鸣在橡木客舍，由医师确诊为已经发作的下水道瘟疫，正在受一级力竭影响。","source":"独立场景","visible":True,"epoch":0,"time":0})
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
    def ask(text):
        tid=str(uuid4());msg={};error=""
        try:msg=campaign.run(tid,text)["messages"][-1]
        except Exception as e:error=str(e)
        with campaign.connection() as db:
            state,world=campaign.game(db);stats=campaign.call_totals(db,tid)
        row={"输入":text,"回合":tid,"答复":msg.get("text"),"骰据":msg.get("rolls",[]),"依据":msg.get("evidence",[]),"角色分钟":state["minutes"],
             "世界分钟":world["elapsed"],"卡片":state["party"]["hero"].get("downtime",{}).get("recuperation",{}),"调用":stats,"错误":error}
        trace.append(row);(folder/"receipts.json").write_text(json.dumps(trace,ensure_ascii=False,indent=2),encoding="utf8")
        print(tid,stats,error,row["卡片"],flush=True)
        assert not error and row["角色分钟"]==row["世界分钟"] and any(h["id"]==rec.SOURCE for h in row["依据"])
        return row
    first=trace[0] if trace else ask("我留在橡木客舍休养三天，每天八小时来调养已确诊的下水道瘟疫。我先做满这三天，到时候我再决定是否进行休养豁免。")
    assert first["角色分钟"]==3360 and first["卡片"]["stage"]=="roll" and not any("d20" in s for s in first["骰据"])
    rolled=trace[1] if len(trace)>1 else ask("三个休养日都已完成，现在我选择进行休养的体质豁免。按实际骰子来，先不代我选成功后的收益。")
    assert rolled["角色分钟"]==3360 and sum("d20" in s for s in rolled["骰据"])==1
    if rolled["卡片"]["stage"]=="choose":
        choice=trace[2] if len(trace)>2 else ask("休养成功后，我选择随后二十四小时内，对抗现有的下水道瘟疫时获得豁免优势。")
        assert choice["角色分钟"]==3360 and choice["卡片"]["advantage"]["until"]==4800


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("--resume",action="store_true")
    args=p.parse_args();main(args.folder.resolve(),args.resume)
