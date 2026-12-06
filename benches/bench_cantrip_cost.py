"""Compare a single marked-target attack from identical setups; both use MODEX and real dice."""
import argparse
from contextlib import nullcontext
import json
import os
from pathlib import Path
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from engine import rules


def setup():
    s=rules.initial()
    rules.apply(s,[{"op":"create","name":"乌荷","class":"邪术师","race":"人类","background":"智者"}])
    place="行会训练场"
    s.update(scene_location=place,scene_positions={place:{"hero":0,"archer":20}})
    rules.apply(s,[{"op":"spawn","id":"archer","name":"持弓地精","monster":"地精"},
                   {"op":"cast","spell":"脆弱诅咒","target":"archer","ability":"wis"}])
    w={**director.fresh_world(),"location":place}
    opening="乌荷在平坦的训练场内，二十尺外的持弓地精清晰可见，刚刚受到了乌荷的脆弱诅咒。"
    seed=str(uuid4())
    director.remember(w,{"canonical_scene":True,"observations":opening,"location":place,"minutes":0,
                      "memories":[{"kind":"event","topic":"训练场","source":"现场","text":opening,"witness":opening,"audience":"hero"}]},0,seed)
    return s,w,seed,opening


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    s,w,seed,opening=setup()
    q="我用魔能爆攻击二十尺外的持弓地精。"
    results=[]
    for mode in ("完整协议","单一目标协议"):
        os.environ["AIDM_SAVE"]=str((folder/(mode+".sqlite3")).resolve());campaign.init()
        with campaign.connection() as db:
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
            db.execute("INSERT INTO turns(id,input,stage,message,epoch) VALUES(?,?,'done',?,0)",
                       (seed,"观察练习情景",campaign.dump({"role":"assistant","text":opening,"scene_place":w["location"],
                        "witness_version":1,"witnessed_for":{"hero":s["party"]["hero"]["id"]}})))
        tid=str(uuid4());start=monotonic()
        use=patch("dm.retrieval.targeted_cantrip",return_value=None) if mode=="完整协议" else nullcontext()
        with use:data=campaign.run(tid,q)
        ms=round((monotonic()-start)*1000);message=data["messages"][-1]
        with campaign.connection() as db:
            after,_=campaign.game(db)
            phases=[dict(r) for r in db.execute("SELECT stage,input,output,ms FROM api_calls WHERE turn_id=? ORDER BY rowid",(tid,))]
        new=after["rolls"][len(s["rolls"]):]
        assert any("魔能爆" in roll["text"] for roll in new) and after["party"]["hero"]["slots"]==s["party"]["hero"]["slots"]
        assert "魔能爆" in str(message["evidence"])
        results.append({"模式":mode,"输入":q,"回复":message["text"],"证据":[v["id"] for v in message["evidence"]],
                        "实际掷骰":new,"目标剩余HP":after["enemies"]["archer"]["hp"],"耗时毫秒":ms,"用量":message["stats"],"阶段":phases})
        (folder/"回放.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
    return results


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path)
    for row in run(p.parse_args().folder):print(row["模式"],row["用量"],row["耗时毫秒"])
