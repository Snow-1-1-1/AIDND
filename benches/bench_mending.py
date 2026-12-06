"""Replay Mending via campaign.run with one declared workshop observation in a fresh save."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

from dm import campaign

BUILD="请为主角「荻音」建卡：种族为人类，职业为法师，背景为智者。职业戏法选修复术、光亮术、法师之手。保留以上自选，其余按手册快速建卡。"
PLACE="铜匠工坊"
WITNESS="荻音的背包底部有一道三寸长的裂口。你手边的工作台上有一把铜钥匙，断成两半，断面宽二寸，两半都在台上。"


def run(path):
    if path.exists():raise ValueError("请选择尚不存在的独立存档。")
    os.environ["AIDM_SAVE"]=str(path.resolve())
    campaign.init()
    events=[]
    def turn(text,action=None):
        key=action or str(uuid.uuid4())
        at=time.monotonic()
        snap=campaign.run(key,text)
        elapsed=round((time.monotonic()-at)*1000)
        with campaign.connection() as db:
            state,world=campaign.game(db)
            msg=json.loads(db.execute("SELECT message FROM turns WHERE id=?",(key,)).fetchone()[0])
            calls=campaign.call_totals(db,key)
        events.append({"action":key,"input":text,"ms":elapsed,"usage":calls,"reply":msg["text"],
                       "references":[e["id"] for e in msg["evidence"]],"clock":state["minutes"],"world_clock":world["elapsed"],
                       "held":snap["party"]["hero"].get("item_condition_rows",[]),
                       "workbench":[{"name":r["name"],"status":r["status"]} for r in state.get("scene_defects",{}).get(PLACE,[])]})
        return key
    turn(BUILD)
    with campaign.connection() as db:
        state,world=campaign.game(db)
        assert "修复术" in state["party"]["hero"]["spells"] and state["party"]["hero"]["inventory"].get("背包")==1
        state["scene_location"]=world["location"]=PLACE
        world["memories"].append({"kind":"event","visible":True,"epoch":world["epoch"],"source":"本次亲历 · "+PLACE,
                                  "time":world["elapsed"],"action":"工坊检查夹具","topic":"案前的实物","text":WITNESS})
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
    repair="我把背包翻过来，用修复术把袋底那道裂口补好。"
    key=turn(repair)
    turn(repair,key)
    turn("我把工作台上的铜钥匙两半对齐，施放修复术把断口拼回去。")
    turn("我想用修复术补好我的银冠上一道三寸裂缝。")
    turn(repair)
    assert [e["clock"] for e in events]==[0,1,1,2,2,2]
    assert events[-1]["held"][0]["status"]=="已修复" and events[-1]["workbench"][0]["status"]=="已修复"
    with campaign.connection() as db:
        state,world=campaign.game(db)
        inv=state["party"]["hero"]["inventory"]
    assert inv.get("背包")==1 and "铜钥匙" not in inv and "银冠" not in inv
    return {"save":str(path.resolve()),"fixture":{"location":PLACE,"committed_before_cast":WITNESS},
            "turns":events,"inventory_after_reload":inv,"assertions":"两件各花一分钟；按请求ID重试幂等；旧裂口、新自称物件均未重复结算。"}


def combat(path):
    """Hero inputs use campaign.run. The opposing referee spends a real Dodge action every round."""
    from engine import rules
    if path.exists():raise ValueError("请选择尚不存在的独立存档。")
    os.environ["AIDM_SAVE"]=str(path.resolve())
    campaign.init()
    campaign.run(str(uuid.uuid4()),BUILD)
    with campaign.connection() as db:
        state,world=campaign.game(db)
        state["scene_location"]=world["location"]=PLACE
        world["memories"].append({"kind":"event","visible":True,"epoch":world["epoch"],"source":"本次亲历 · "+PLACE,
                                  "time":0,"action":"先攻前实物检查","topic":"背包","text":WITNESS})
        rules.apply(state,[{"op":"spawn","id":"guard","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            rules.apply(state,[{"op":"start_combat","actors":["hero","guard"],"positions":{"hero":0,"guard":10}}])
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
    history=[]
    for round_no in range(1,11):
        action=str(uuid.uuid4());text="我用修复术修补背包的裂口。" if round_no==1 else "我继续施展修复术。"
        snap=campaign.run(action,text)
        msg=snap["messages"][-1]
        with campaign.connection() as db:
            state,world=campaign.game(db)
            pending=state["party"]["hero"]["long_cast"]
            assert pending["actions"]==round_no and rules.mending.sheet(state["party"]["hero"])[0]["status"]=="破损"
            row={"round":round_no,"input":text,"reply":msg["text"],"refs":[e["id"] for e in msg["evidence"]],
                 "usage":campaign.call_totals(db,action),"hero_actions":pending["actions"],"clock_before_enemy":state["minutes"]}
            start=state["minutes"]
            row["initiative"]=rules.apply(state,[{"op":"turn"},{"op":"use","actor":"guard","name":"闪避"},{"op":"turn"}])
            world["elapsed"]+=round(state["minutes"]-start,2)
            row["clock_after_enemy"]=state["minutes"]
            row["physical_status"]=rules.mending.sheet(state["party"]["hero"])[0]["status"]
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
            history.append(row)
    assert history[-1]["clock_after_enemy"]==1 and [v["physical_status"] for v in history]==["破损"]*9+["已修复"]
    return {"save":str(path.resolve()),"fixture":"建卡和施法由中文聊天进入，每轮双方正常读取存档。地精先攻由夹具固定为次位，每次独立选择并结算闪避；敌方行动与回合推进直接使用 rules.apply。","rounds":history}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("save",type=Path);p.add_argument("json",type=Path);p.add_argument("--combat",action="store_true");a=p.parse_args()
    report=combat(a.save) if a.combat else run(a.save)
    a.json.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(a.json)
