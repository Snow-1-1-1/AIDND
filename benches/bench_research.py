"""Exercise a secret-backed downtime investigation through the actual chat entry."""
import argparse
import json
import os
import time
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import director
from engine import trade as library_trade
from engine import rules
from engine import rules_research


PLACE="河湾镇 · 桥务档案室"
TOPIC="旧桥铜楔的来历"
ACCESS="管理员把按工坊编好索引的旧桥维修卷宗放到你面前，准许你查阅和抄录，查找交货记录只需逐项抄核。"
CLUE="木工交货单记着三枚铜楔来自柏松工坊。"
SECRET="铜楔是老桥匠私下留给女儿的记号。"


def main(out,seek=False):
    folder=out.parent/(out.stem+"-save")
    folder.mkdir(parents=True,exist_ok=False)
    with patch.dict(os.environ,AIDM_SAVE=str(folder/"research.sqlite3")):
        campaign.init()
        state=rules.initial()
        rules.apply(state,[{"op":"create","class":"战士","race":"人类","background":"公会工匠","name":"迟杉","tools":{"工艺":["木匠工具"]}}])
        world={**director.fresh_world(),"location":PLACE,"route":"支线"}
        world["memories"]=[
            {"kind":"event","topic":"旧桥维修卷宗","text":ACCESS,"visible":True,"source":"本次亲历 · "+PLACE,"epoch":0,"time":0},
            {"kind":"secret","topic":"旧桥铜楔","text":SECRET,"evidence":[CLUE,"桥墩的铜楔背面压着两棵松树的印痕。"],
             "actor":"老桥匠","motive":"为女儿留下记号","visible":False,"source":"原创主持设定","epoch":0,"time":0}]
        if seek:world["memories"]=world["memories"][1:]
        with campaign.connection() as db:
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        rows=[]
        def play(request):
            action=str(uuid.uuid4())
            start=time.monotonic()
            error=""
            corrections=[]
            send=deepseek.ask
            def logged(system,payload,**options):
                if isinstance(payload,dict) and payload.get("引擎上次提示"):
                    corrections.append(payload["引擎上次提示"])
                return send(system,payload,**options)
            try:
                with patch.object(deepseek,"ask",side_effect=logged):
                    public=campaign.run(action,request)
            except Exception as exc:
                error=str(exc)
                public=campaign.snapshot()
            with campaign.connection() as db:
                s,w=campaign.game(db)
                stats=campaign.call_totals(db,action)
                stages=[dict(r) for r in db.execute("SELECT stage,input,output,ms FROM api_calls WHERE turn_id=?",(action,))]
            card=s["party"]["hero"]
            message=public["messages"][-1]
            projects=card.get("downtime",{}).get("research",[])
            p=projects[-1] if projects else {}
            row={"turn":action,"request":request,"reply":message.get("text"),"evidence":[h["id"] for h in message.get("evidence",[])],
                 "status":p.get("status"),"days":p.get("days"),"fees_cp":p.get("fees_cp"),"minutes":s["minutes"],"world_minutes":w["elapsed"],
                 "wallet_cp":sum(card["inventory"].get(k,0)*v for k,v in library_trade.COINS.items()),
                 "visible_clue":CLUE in json.dumps(public,ensure_ascii=False),"secret_exposed":SECRET in json.dumps(public,ensure_ascii=False),
                 "stages":stages,"stats":stats,"wall_ms":round((time.monotonic()-start)*1000),"error":error,"corrections":corrections}
            rows.append(row)
            out.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
            print(len(rows),row["status"],row["minutes"],row["wallet_cp"],stats["calls"],error,flush=True)
            assert not error and not row["secret_exposed"] and row["minutes"]==row["world_minutes"],row
            return row
        if seek:
            answer=play("我花一天在档案室向管理员申请借阅卷宗，考证旧桥铜楔的来历。我等他答复。")
            assert answer["status"] is None and answer["wallet_cp"]==1500 and not answer["visible_clue"] and answer["minutes"]<480,answer
            return
        first=play("我今天花四小时查阅旧桥维修卷宗，研究旧桥铜楔的来历。")
        assert first["minutes"]==240 and first["fees_cp"]==0 and first["status"]=="调查中" and not first["visible_clue"],first
        status=play("我的研究进度和调查开销是多少？")
        assert status["minutes"]==240 and status["stats"]["calls"]==0 and not status["visible_clue"],status
        partial=play("我继续研究旧桥铜楔的来历，再投入一小时。")
        assert partial["minutes"]==300 and not partial["visible_clue"] and partial["stats"]["calls"]==0,partial
        latest=play("我继续研究旧桥铜楔的来历，再投入三小时。")
        for _ in range(5):
            if latest["status"]!="调查中":break
            latest=play("我继续研究旧桥铜楔的来历，再投入一天。")
        assert latest["status"]=="已结题" and latest["visible_clue"] and latest["wallet_cp"]==first["wallet_cp"]-100*latest["days"],latest
        assert rules_research.SOURCE in latest["evidence"],latest


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--seek",action="store_true")
    args=p.parse_args()
    main(args.output,args.seek)
