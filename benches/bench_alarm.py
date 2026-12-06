"""Run the printed Alarm rules through ordinary HTTP chat in a new disposable campaign."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx


@contextmanager
def host():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    proc=subprocess.Popen([sys.executable,"-B","-m","uvicorn","app:app","--host","127.0.0.1","--port",str(port),
                           "--log-level","error","--no-access-log"],cwd=Path(__file__).resolve().parents[1],
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}",timeout=40,trust_env=False) as client:
            for _ in range(400):
                assert proc.poll() is None,"临时服务启动失败"
                try:
                    if client.get("/api/version").is_success:break
                except httpx.ConnectError:pass
                time.sleep(.05)
            else:raise RuntimeError("临时服务未就绪")
            yield client
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def run(folder):
    folder=folder.resolve();folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str(folder/"table.sqlite3");os.environ["MODEX_REVIEWER_API_KEY"]=""
    from dm import campaign
    from engine import rules
    from engine import rules_alarm
    campaign.init()
    rows=[]
    def ask(client,q,id=None):
        key=id or str(uuid4())
        snap=client.post("/api/turn",json={"id":key,"text":q}).raise_for_status().json()
        m=snap["messages"][-1]
        with campaign.connection() as db:
            state,_=campaign.game(db)
            marks=[{"place":a["place"],"minutes_left":round(a["until"]-state["minutes"],2),"mode":a["mode"],
                    "kind":a["kind"],"side":a["side"],"exempt_count":len(a["exempt"])} for a in rules_alarm.active(state)]
        row={"turn":key,"text":q,"reply":m["text"],"outcomes":m["rolls"],"evidence":[v["id"] for v in m["evidence"]],
             "calls":m["stats"]["calls"],"slots":snap["party"].get("hero",{}).get("slots"),"minutes":snap["minutes"],"active":marks}
        rows.append(row)
        assert row["calls"]==0,row
        return row
    with host() as client:
        made=ask(client,"请为主角「宿星」建卡：种族为人类，职业为法师，背景为智者。今日准备选警报术。法术书一环法术选警报术。其余按手册快速建卡。")
        ask(client,"请为同伴「柯禾」建卡：种族为人类，职业为战士，背景为士兵。其余按手册快速建卡。")
        with campaign.connection() as db:
            s,w=campaign.game(db)
            assert set(s["party"])=={"hero","companion"} and rules_alarm.NAME in s["party"]["hero"]["prepared"]
            w["location"]=s["scene_location"]="营地石廊"
            s["scene_positions"]={w["location"]:{"hero":0,"companion":-5}}
            s["light_objects"]={"camp-gate":{"id":"camp-gate","name":"橡木门","place":w["location"],"point":4,"holder":None}}
            db.execute("UPDATE game SET state=?,world=? WHERE id=1",(campaign.dump(s),campaign.dump(w)))
        ward=ask(client,"我从脚下向前布置边长10尺的立方区域，用仪式施放警报术，选择精神警报，我不触发。")
        assert ward["minutes"]==made["minutes"]+11 and ward["slots"]==made["slots"] and len(ward["active"])==1
        retry=ask(client,ward["text"],ward["turn"])
        assert retry["active"]==ward["active"] and retry["minutes"]==ward["minutes"]
        gate=ask(client,"我给橡木门施放一环警报术，选择声音警报，我不触发。")
        assert gate["minutes"]==ward["minutes"]+1 and gate["slots"][0]==made["slots"][0]-1
    with host() as client:
        after=client.get("/api/game").raise_for_status().json()
        assert after["minutes"]==gate["minutes"]
        check=ask(client,"敌人闯入了营地，我的警报术响了吗？")
        assert "没有收到" in check["reply"] and check["minutes"]==gate["minutes"]
        ask(client,"我在营地开始守夜。")
        ask(client,"我在营地睡下。")
        moved=ask(client,"同伴沿现场标尺向前走10尺。")
        assert "惊醒" in moved["reply"] and "柯禾" not in moved["reply"] and "柯禾" not in "".join(moved["outcomes"])
        ask(client,"我伸手触碰橡木门。")
        final=ask(client,"我的警报术还剩多久？")
        assert "乒" in final["reply"] and len(final["active"])==2
        ringing=ask(client,"同伴伸手触碰橡木门。")
        assert "摇铃声" in ringing["reply"] and "10秒" in ringing["reply"]
        for row in (ward,moved,final):
            assert any(x.startswith(rules_alarm.REF) for x in row["evidence"]) and client.get("/api/reference",params={"id":row["evidence"][0]}).status_code==200
    result={"方式":"本机实际HTTP GET和POST，两个先后启动的独立 Python/ASGI 进程，共用一份新SQLite。",
            "夹具":"两名角色由聊天创建。仅预置营地及已定位的实物橡木门；标尺主角0、同伴-5、门4尺。没有预置警报或闯入者。",
            "重开服务后公开分钟一致":True,"资料":"PHB物理第211页 phb:r211-2198","独立存档":str(folder/"table.sqlite3"),
            "普通聊天":rows,"模型调用":sum(v["calls"] for v in rows)}
    (folder/"实玩.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("directory",type=Path)
    data=run(parser.parse_args().directory);print(len(data["普通聊天"]),"chat turns,",data["模型调用"],"model calls")
