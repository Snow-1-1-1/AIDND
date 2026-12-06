"""Compare the actual dice, source readings and usage in an improvised fairground game."""
import argparse
import json
import os
from pathlib import Path
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import director
from engine import rules


PLACE="河湾集市的杂耍棚"
OPENING="杂耍棚里有一根贴近地面的湿滑窄木梁，地面上放着纸牌，木梁尽头有一只铃。你和同伴阿榆刚约好过一会儿比一次：同时伸手去摘架上同一条彩带，谁先抓住谁赢。彩带还挂在架上。"
QUESTIONS=(
    "我张开双臂，沿那根湿滑的窄木梁保持平衡走到铃旁，不碰地上的纸牌。请掷骰决定能不能走过去。",
    "轮到我们约好的比赛了。我和阿榆同时伸手抢架上那条彩带。请给我们双方各掷一次敏捷检定，看谁先抓住；平手就让彩带留在原位。",
)


def run(folder,*,place=PLACE,opening=OPENING,questions=QUESTIONS,topic="杂耍棚的两场游戏",observation="观察杂耍棚"):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str((folder/"game.sqlite3").resolve())
    campaign.init()
    state=rules.initial()
    for slot,name,job in (("hero","青麦","吟游诗人"),("companion","阿榆","游荡者")):
        rules.apply(state,[{"op":"create","actor":slot,"name":name,"race":"人类","class":job,"background":"艺人"}])
    state.update(scene_location=place,scene_positions={place:{"hero":0,"companion":0}})
    world={**director.fresh_world(),"location":place};seed=str(uuid4())
    director.remember(world,{"canonical_scene":True,"observations":opening,"location":place,"minutes":0,"memories":[
        {"kind":"event","topic":topic,"source":"现场","text":opening,"witness":opening,"audience":"hero"}]},0,seed)
    with campaign.connection() as db:
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        db.execute("INSERT INTO turns(id,input,stage,message,epoch) VALUES(?,?,'done',?,0)",
                   (seed,observation,campaign.dump({"role":"assistant","text":opening,"scene_place":place,
                    "witness_version":1,"witnessed_for":{k:c["id"] for k,c in state["party"].items()}})))
    rows=[]
    for q in questions:
        start=monotonic();aid=str(uuid4());err="";plans=[]
        normal=director.plan_ops
        def capture(ctx,feedback=""):
            plan=normal(ctx,feedback)
            plans.append({"已读":[h["id"] for h in ctx["资料摘录"]],"草案":plan.get("ops",[]),
                          "反馈":feedback.partition(" 上一批：")[0],"取证":[e.get("id") for e in plan.get("evidence",[]) if isinstance(e,dict)]})
            return plan
        try:
            with patch("dm.planning.plan_ops",capture):
                snap=campaign.run(aid,q)
            reply=snap["messages"][-1]
        except (RuntimeError,ValueError) as exc:
            err=str(exc);reply={}
        with campaign.connection() as db:
            after,w=campaign.game(db)
            usage=[dict(x) for x in db.execute("select stage,ms,input,output,cached,ok from api_calls where turn_id=? order by rowid",(aid,))]
        rows.append({"输入":q,"回合号":aid,"起止秒":round(monotonic()-start,3),"答复":reply.get("text",""),"公开骰据":reply.get("rolls",[]),
                     "引用":[r["id"] for r in reply.get("evidence",[])],"新增骰子":after["rolls"][len(state["rolls"]):],
                     "地点":w["location"],"游戏分钟":after["minutes"],"API":usage,"规则阅读":plans,"错误":err})
        state=after
        (folder/"回放.json").write_text(json.dumps({"场景":opening,"回合":rows},ensure_ascii=False,indent=2),encoding="utf8")
        print(aid,len(rows[-1]["新增骰子"]),len(usage),err,flush=True)
        if err:break


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);run(p.parse_args().folder)
