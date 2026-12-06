"""Run two real DM visits from identical saves and compare their planning prompts."""
import argparse
from contextlib import nullcontext
import json
import os
from pathlib import Path
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import deepseek
from dm import director
from engine import rules
from dm import town_visit


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    original=json.loads((Path(__file__).parents[1]/"审计"/"自由支线暗号与读档在线实测.json").read_text(encoding="utf8"))
    fixture=original["预置夹具"]
    question=original["回合"][0]["玩家"]
    state=rules.initial()
    rules.apply(state,[{"op":"create","name":"石榴","class":"游侠","race":"人类","background":"化外之民"}])
    world={**director.fresh_world(),"location":fixture["开局位置"],"route":"主线",
           "story":[{"id":fixture["原文"],"cause":fixture["已接受的委托"],"location":fixture["开局位置"],"time":0,"turn":"开局"}]}
    rows=[]
    for label in ("完整协议","附近访店协议"):
        os.environ["AIDM_SAVE"]=str((folder/(label+".sqlite3")).resolve())
        campaign.init()
        with campaign.connection() as db:
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        mode=patch.object(town_visit,"fits",return_value=False) if label=="完整协议" else nullcontext()
        turn=str(uuid4());start=monotonic()
        retries=[];corrections=[]
        real_ask=deepseek.ask
        def record_request(prompt,data,*args,**kwargs):
            if isinstance(data,dict) and data.get("修正要求"):corrections.append(data["修正要求"])
            return real_ask(prompt,data,*args,**kwargs)
        with mode,patch.object(deepseek,"ask",side_effect=record_request):
            for attempt in range(3):
                try:
                    snap=campaign.run(turn,question);break
                except deepseek.ModelError as e:
                    retries.append(str(e))
                    (folder/(label+"重试.json")).write_text(json.dumps([retries,corrections],ensure_ascii=False,indent=2),encoding="utf8")
                    if attempt==2:raise
        elapsed=round((monotonic()-start)*1000)
        msg=snap["messages"][-1]
        with campaign.connection() as db:
            after,story=campaign.game(db)
            phases=[dict(r) for r in db.execute("SELECT stage,ms,input,output,cached FROM api_calls WHERE turn_id=? ORDER BY rowid",(turn,))]
        row={"路径":label,"输入":question,"回复":msg["text"],"实际NPC":list(story.get("people",{})),"地点":story["location"],
             "路线":story.get("route"),"主线":[r["id"] for r in story["story"]],"行囊相同":after["party"]["hero"]["inventory"]==state["party"]["hero"]["inventory"],
             "游戏分钟":snap["minutes"],"用量":msg["stats"],"端到端毫秒":elapsed,"阶段":phases,"原编号续办":retries,"场景修正提示":corrections}
        rows.append(row)
        (folder/"回放.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        assert row["路线"]=="支线" and row["主线"]==[fixture["原文"]] and row["行囊相同"] and row["实际NPC"]
        print(label,row["用量"],elapsed,flush=True)
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    run(parser.parse_args().folder)
