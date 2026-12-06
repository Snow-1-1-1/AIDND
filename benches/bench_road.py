"""Branch the same isolated module checkpoint and measure ordinary chat turns."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import uuid
from unittest.mock import patch

from adventures.lost_mine import adventure_road as road
from dm import campaign
from dm import deepseek


DRIVE="我接下委托，护送货车前往凡达林。赶路无事的几天直接略过，遇到需要我决定的事情就停下。"
WATCH="我留在原地，仔细观察路旁的灌木。"
BACK="我不靠近，沿原路退回弯道前。"
RETURN="我折返到原先的弯道，在远处停下。"
APPROACH="我走近那两匹死马查看。"
IMPROVISE="我留在来路，用口哨吹一段车夫常哼的小调，再听一听弯道方向有没有什么回应。我留在树后。"


def copy_save(src,dest):
    with sqlite3.connect(src.resolve().as_uri()+"?mode=ro",uri=True) as first,sqlite3.connect(dest) as target:
        first.backup(target)


def run(source,output,measured=False):
    if not source.name.endswith(".bench.sqlite3") or not source.is_file() or output.exists():
        raise ValueError("请选择已有的隔离测试存档和一个新的报告文件。")
    rows=[]
    def turn(branch,label,prompt):
        start=time.monotonic()
        result={};error=""
        repairs=[]
        action=str(uuid.uuid4())
        ask=deepseek.ask
        def traced(system,payload,**kwargs):
            if isinstance(payload,dict) and payload.get("引擎上次提示"):
                repairs.append(payload["引擎上次提示"][:350])
            return ask(system,payload,**kwargs)
        try:
            with patch.object(deepseek,"ask",side_effect=traced):
                result=campaign.run(action,prompt)
        except Exception as exc:
            error=f"{type(exc).__name__}: {exc}"
        with campaign.connection() as db:
            state,world=campaign.game(db)
            stats=campaign.call_totals(db,action)
            stages=[dict(r) for r in db.execute("SELECT stage,ms,input,output FROM api_calls WHERE turn_id=?",(action,))]
        site=road.record(state)
        msg=(result.get("messages") or [{}])[-1]
        row={"branch":branch,"turn":label,"request":prompt,"reply":msg.get("text",""),"rolls":msg.get("rolls",[]),
             "location":world["location"],"minutes":world["elapsed"],"visits":site.get("visits"),"roster":site.get("roster",[]),
             "combat":bool(state["combat"].get("active")),"stats":stats,"stages":stages,"repairs":repairs,
             "wall_ms":round((time.monotonic()-start)*1000),"error":error}
        rows.append(row)
        output.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        print(branch,label,row["location"],row["wall_ms"],stats["calls"],error,flush=True)
        if error:raise RuntimeError(error)
        return row
    with tempfile.TemporaryDirectory() as tmp:
        checkpoint=Path(tmp)/"checkpoint.sqlite3"
        copy_save(source,checkpoint)
        with patch.dict(os.environ,AIDM_SAVE=str(checkpoint)):
            request=("我接下原来的委托，驾着货车从无冬城出发，沿大公路南行再转上三猪小径，目的地是凡达林。"
                     "我按正常步调安排四天赶路，路上若有需要决定的事情就停下。" if measured else DRIVE)
            arrived=turn("共同起点","逐日护送" if measured else "护送",request)
            assert arrived["location"]==road.SITE and not arrived["combat"] and len(arrived["roster"])==4
            assert "地精" not in arrived["reply"] and "埋伏" not in arrived["reply"]
            if measured:return
        for branch,steps in (("绕开",[("远望",WATCH),("撤回",BACK),("折返",RETURN)]),
                             ("创意",[("撤回",BACK),("自选行动",IMPROVISE)]),
                             ("接近",[("上前",APPROACH)])):
            save=Path(tmp)/(branch+".sqlite3")
            copy_save(checkpoint,save)
            with patch.dict(os.environ,AIDM_SAVE=str(save)):
                for name,prompt in steps:
                    row=turn(branch,name,prompt)
                    assert row["roster"]==arrived["roster"]
                    if name in ("远望","撤回","折返"):assert not row["combat"]
                    if name=="折返":assert row["visits"]==2


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--measured",action="store_true",help="通过模型正常规划四天护送，并在经过的实际里程触发遭遇。")
    a=p.parse_args()
    run(a.source,a.output,a.measured)
