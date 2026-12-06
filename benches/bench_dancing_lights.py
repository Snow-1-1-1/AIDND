"""Drive chat and inspect the actual light card on desktop and phone after reopening SQLite."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen


def run(folder):
    folder=folder.resolve();folder.mkdir(parents=True,exist_ok=False)
    os.environ.update(AIDM_SAVE=str(folder/"table.sqlite3"),PYTHONDONTWRITEBYTECODE="1")
    from benches.bench_alarm import host
    from books import library
    from engine.rules_dancing_lights import REF,HUMANOID
    sys.path.append(str(Path(os.environ["APPDATA"])/"Python/Python311/site-packages"))
    import websocket
    from benches.bench_spell_catalog import Chrome,poll,port
    turns=[];panels=[]
    def chat(ui,client,q):
        count=len(client.get("/api/game").json()["messages"])
        ui.query(q,"#input");ui.click("document.querySelector('#send:not([disabled])')")
        def result():
            snapshot=client.get("/api/game").json()
            return snapshot if not snapshot["pending"] and len(snapshot["messages"])==count+2 else None
        snap=poll(result);m=snap["messages"][-1]
        turns.append({"输入":q,"答复":m["text"],"引用":m.get("evidence",[]),"模型用量":m.get("stats",{}),"分钟":snap["minutes"],
                      "当前光源":snap["party"].get("hero",{}).get("dancing_lights")})
        print(q,m["text"][:100],flush=True)
        return snap["party"]["hero"]

    def inspect(ui,width,expected):
        ui.call("Emulation.setDeviceMetricsOverride",dict(width=width,height=844 if width==390 else 900,deviceScaleFactor=1,mobile=width==390))
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.innerText==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')");ui.button("角色")
        path="Array.from(document.querySelectorAll('#sheet-body .card-section')).find(n=>n.querySelector('h4')?.textContent==='舞光术光源')"
        poll(lambda:ui.js("!!("+path+")"))
        visible=ui.js("(()=>{const e="+path+";e.scrollIntoView({block:'center',behavior:'instant'});const b=e.getBoundingClientRect();return e.checkVisibility()&&b.top>=0&&b.bottom<=innerHeight?e.innerText:null})()")
        assert visible and expected in visible and "半径10尺微光" in visible,visible
        assert ui.js("document.querySelector('#sheet-body').scrollWidth<=document.querySelector('#sheet-body').clientWidth+1")
        filename=f"舞光术-{width}px.png";(folder/filename).write_bytes(base64.b64decode(ui.call("Page.captureScreenshot",{"format":"png"})["data"]))
        ui.click("("+path+").querySelector('button')")
        poll(lambda:ui.js("document.querySelector('#reference-title').innerText.includes('第 230 页')"))
        assert ui.js("document.querySelector('#reference-body').textContent")==library.read(REF)["text"]
        ui.click("document.querySelector('#close-reference')");ui.click("document.querySelector('#close-sheet')")
        panels.append({"宽度":width,"屏上文字":visible,"点开的原文":REF,"截图":str(folder/filename)})

    for phase in (1,2):
        with host() as client:
            p=port();url=str(client.base_url)
            proc=subprocess.Popen([str(Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe"),
                "--headless=new","--disable-gpu","--no-first-run",f"--remote-debugging-port={p}",
                "--remote-debugging-address=127.0.0.1","--user-data-dir="+str(folder/f"chrome-{phase}"),url],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                tab=poll(lambda:next(t for t in json.load(urlopen(f"http://127.0.0.1:{p}/json",timeout=3)) if t["type"]=="page" and t["url"].startswith(url)))
                ui=Chrome(websocket.create_connection(tab["webSocketDebuggerUrl"],suppress_origin=True,timeout=15))
                poll(lambda:ui.js("document.querySelector('#status-label')?.innerText==='已保存至本机'"))
                if phase==1:
                    assert not client.get("/api/game").json()["party"]
                    card=chat(ui,client,"请为主角「照叶」建卡：种族为人类，职业为法师，背景为智者。职业戏法选舞光术、法师之手、火焰箭。其余按手册快速建卡。")
                    assert "舞光术" in card["spells"]
                    card=chat(ui,client,"我施放舞光术，让四个光球分别悬在前方0、10、20、30尺处。")
                    assert card["dancing_lights"]["points"]==[0,10,20,30]
                    assert chat(ui,client,"我用附赠动作让光球一起向前移动20尺。")["dancing_lights"]["points"]==[20,30,40,50]
                else:
                    snap=client.get("/api/game").json();assert snap["party"]["hero"]["dancing_lights"]["points"]==[20,30,40,50]
                    inspect(ui,1440,"20尺、30尺、40尺、50尺")
                    card=chat(ui,client,"我把四个光球移到前方40尺处合为一个中型类人光影。")
                    assert card["dancing_lights"]["shape"]==HUMANOID and card["dancing_lights"]["points"]==[40]
                    inspect(ui,390,"中型类人光影")
                    card=chat(ui,client,"我用一个附赠动作让光影向前移动61尺。")
                    assert card["dancing_lights"]["points"]==[40]
                    card=chat(ui,client,"我结束对舞光术的专注。")
                    assert not card.get("dancing_lights") and card["slots"][0]==2
                ui.ws.close()
            finally:proc.terminate();proc.wait(timeout=15)
    report={"方法":"从空SQLite普通输入建卡、施法；两个独立本地HTTP服务进程与Chrome。没有预写人物、战斗、位置或材料。","存档":os.environ["AIDM_SAVE"],
            "本地物理页":230,"来源":REF,"从普通聊天得到的回合":turns,"真实卡面":panels,
            "范围":"实机路径核对多灯、跨进程、移动、合并、越界和主动停止；黑暗术解除、硬时限、战斗预算及暗洞战斗和察觉另由专项覆盖。"}
    (folder/"实玩.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report


def geometry(folder,source):
    """Repeat one normal HTTP turn in each old-style position fixture."""
    import sqlite3
    from uuid import uuid4
    from time import monotonic
    folder=folder.resolve();folder.mkdir(parents=True,exist_ok=False)
    from benches.bench_alarm import host
    trials=[]
    for i,origin in enumerate([7,[7,0,0],[0,0,10]]):
        path=folder/f"坐标{i+1}.sqlite3"
        with sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True) as a,sqlite3.connect(path) as b:
            a.backup(b);s=json.loads(b.execute("select state from game where id=1").fetchone()[0])
            s.setdefault("scene_positions",{}).setdefault(s["scene_location"],{})["hero"]=origin
            b.execute("update game set state=? where id=1",(json.dumps(s,ensure_ascii=False),))
        os.environ["AIDM_SAVE"]=str(path)
        q="我施放舞光术，让两盏灯笼分别悬在前方10、20尺处。"
        prompts=[q] if i<2 else [q,"我施放舞光术，让两盏灯笼分别悬在坐标（0，0，20）、（0，0，30）。"]
        with host() as cli:
            for k,prompt in enumerate(prompts):
                before=cli.get("/api/game").json();start=monotonic()
                answer=cli.post("/api/turn",json={"id":str(uuid4()),"text":prompt},timeout=100);answer.raise_for_status()
                snap=cli.get("/api/game").json();msg=snap["messages"][-1];c=snap["party"]["hero"]
                assert msg["evidence"] and any(ev["id"]=="phb:r230-350" for ev in msg["evidence"])
                assert snap["pending"] is None and len(snap["messages"])==len(before["messages"])+2
                assert c["slots"]==before["party"]["hero"]["slots"] and c["inventory"]==before["party"]["hero"]["inventory"]
                fx=c.get("dancing_lights")
                if i<2:assert fx["points"]==[17,27]
                elif k==0:assert "三维坐标" in msg["text"] and before["minutes"]==snap["minutes"] and not fx and not c["concentration"]
                else:assert fx["points"]==[[0,0,20],[0,0,30]] and c["concentration"]=="舞光术"
                trials.append({"桌":str(path),"原存档坐标":origin,"请求":prompt,"HTTP":answer.status_code,"答复":msg["text"],
                    "分钟前后":[before["minutes"],snap["minutes"]],"法术位":c["slots"],"行囊一致":True,
                    "当前光源":fx,"书证":msg["evidence"],"模型用量":msg.get("stats",{}),"耗时秒":round(monotonic()-start,3)})
        with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
            state=json.loads(db.execute("select state from game where id=1").fetchone()[0])
            assert state["scene_positions"][state["scene_location"]]["hero"]==origin
    out={"方法":"从已普通聊天建卡的SQLite复制三个隔离桌，只设置旧数轴、同轴三元坐标和离轴三元坐标。每次在真实本地HTTP进程发普通中文；最后一桌由玩家提供明确的三个坐标分量。","源存档":str(source.resolve()),"四次回合":trials}
    (folder/"实玩.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("--geometry-from",type=Path)
    args=p.parse_args()
    if args.geometry_from:geometry(args.folder,args.geometry_from)
    else:run(args.folder)
