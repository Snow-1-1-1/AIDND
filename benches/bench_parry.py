"""Replay the local PHB p74 Parry decision using public campaign chat and a fresh save."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

from dm import campaign
from engine import rules as r
from benches.bench_maneuvers import BUILD


def run(path):
    if path.exists():raise ValueError("请使用全新隔离存档。")
    path.parent.mkdir(parents=True,exist_ok=True);os.environ["AIDM_SAVE"]=str(path.resolve());campaign.init()
    log=[]
    swing={"op":"attack","actor":"foe","target":"hero","weapon":"弯刀"}
    def say(text,aid=None):
        aid=aid or str(uuid.uuid4());then=time.perf_counter()
        with patch("dm.npc_turns.npc_actions",return_value=[swing]):
            snap=campaign.run(aid,text)
        with campaign.connection() as db:
            s,_=campaign.game(db);c=s["party"]["hero"];pending=s.get("parry_pending",{})
            row={"action":aid,"request":text,"reply":snap["messages"][-1]["text"],"ms":round((time.perf_counter()-then)*1000),
                 "sources":[h["id"] for h in snap["messages"][-1]["evidence"]],"hp":c["hp"],"temp_hp":c.get("temp_hp",0),
                 "dice":c["resources"][r.precision.FEAT_POOL]["remaining"],"turn":s["combat"].get("order",[None])[s["combat"].get("index",0)] if s["combat"].get("order") else None,
                 "decision":pending.get("question"),"pending_rolls":pending.get("tape"),"rolls":s["rolls"],"calls":campaign.call_totals(db,aid)}
            log.append(row);return row
    say(BUILD.replace("摔绊攻击、灵巧步法","格挡、灵巧步法"))
    with campaign.connection() as db:
        s,w=campaign.game(db);s["scene_location"]=w["location"]="木栅训练场"
        r.apply(s,[{"op":"spawn","id":"foe","monster":"地精","name":"练习地精"}])
        with patch("engine.checks.dice",side_effect=(1,20)):
            r.apply(s,[{"op":"start_combat","actors":["hero","foe"],"positions":{"hero":0,"foe":5}}])
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    request="下一次练习地精的近战攻击命中时，先告诉我伤害，再决定是否格挡。"
    for i in range(16):
        if i:
            with campaign.connection() as db:
                s,_=campaign.game(db);r.apply(s,[{"op":"turn"}]);db.execute("UPDATE game SET state=?",(campaign.dump(s),))
        row=say(request)
        if row["decision"]:break
    assert row["decision"] and row["turn"]=="foe" and row["dice"]==1,row
    pending=row
    row=say("使用格挡。")
    assert row["turn"]=="hero" and not row["decision"] and row["dice"]==0,row
    retry=say("使用格挡。",row["action"])
    assert all(row[k]==retry[k] for k in ("rolls","turn","hp","temp_hp","dice"))
    assert "phb:p74" in row["sources"] and row["rolls"][len(pending["rolls"])]["faces"]==[pending["pending_rolls"][0][1]],row
    return {"save":str(path.resolve()),"fixture":"一级变体人类战士由普通聊天创建，正规怪物为地精，双方先攻固定。练习地精策略固定为对主角用弯刀，使用正式NPC先攻循环。攻击、伤害、格挡骰均真实随机。练习敌人失手时由主角让过下一回合。","messages":log}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("save",type=Path);p.add_argument("report",type=Path);args=p.parse_args()
    d=run(args.save);args.report.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")
    print(len(d["messages"]),"条聊天，格挡后 HP",d["messages"][-1]["hp"])
