"""Exercise fresh creation, stored measurements and carrying in real Chrome (py -3.11)."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
from urllib.request import urlopen

import websocket
from benches.bench_spell_catalog import ROOT, Chrome, poll, port


def main():
    root=Path(tempfile.mkdtemp(prefix="physique-",dir=ROOT/".aidm"))
    db=root/"game.sqlite3";debug=port();url=f"http://127.0.0.1:{port()}"
    env={**os.environ,"AIDM_SAVE":str(db),"MODEX":"","DEEPSEEK_API_KEY":"","MODEX_REVIEWER_API_KEY":"","PYTHONUTF8":"1"}
    def start(cmd):
        return subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    server=start([ROOT/".venv/Scripts/python.exe","-m","uvicorn","app:app","--host","127.0.0.1","--port",url.rsplit(":",1)[1]])
    browser=None
    try:
        game=lambda:json.load(urlopen(url+"/api/game",timeout=4))
        poll(game)
        chrome=shutil.which("chrome") or str(Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe")
        browser=start([chrome,"--headless=new","--no-first-run","--disable-gpu",f"--remote-debugging-port={debug}",
                       "--remote-debugging-address=127.0.0.1","--user-data-dir="+str(root/"chrome"),url])
        page=poll(lambda:next(t for t in json.load(urlopen(f"http://127.0.0.1:{debug}/json",timeout=3)) if t["type"]=="page"))
        ui=Chrome(websocket.create_connection(page["webSocketDebuggerUrl"],suppress_origin=True,timeout=10))
        def viewport(w,h):
            ui.call("Emulation.setDeviceMetricsOverride",dict(width=w,height=h,deviceScaleFactor=1,mobile=w<500))
        def ready():
            poll(lambda:ui.js("document.querySelector('#status-label')?.innerText==='已保存至本机'"))
        def send():
            previous=len(game()["messages"]);ui.click("document.querySelector('#send:not([disabled])')")
            poll(lambda:len(game()["messages"])>=previous+2);ready()
            return game()["messages"][-1]
        def choose(tab,label):
            ui.button(tab,".builder-tabs")
            ui.click("Array.from(document.querySelectorAll('.book-grid button')).find(b=>b.querySelector('strong')?.innerText==="+json.dumps(label)+")")
        viewport(1440,900);ready()
        ui.click("document.querySelector('nav [data-panel=party]')")
        poll(lambda:ui.js("!!document.querySelector('.builder-tabs')"))
        ui.query("灰雀",".name-field");choose("种族","人类");choose("职业","战士");choose("背景","士兵")
        ui.click("Array.from(document.querySelectorAll('summary')).find(n=>n.textContent==='身高与体重（可选）')")
        ui.js("(()=>{let n=document.querySelector('[aria-label=身高体重方式]');n.value='roll';n.dispatchEvent(new Event('change'));})()")
        ui.button("其余按手册快速建卡")
        build=ui.js("document.querySelector('#input').value")
        assert build.endswith("身高与体重按手册掷骰。"),build
        msg=send();assert "灰雀" in msg["text"] and any("身高调整" in s for s in msg["rolls"])
        observations=[]
        for width,height in [(1440,900),(390,844)]:
            viewport(width,height);ui.call("Page.reload",{"ignoreCache":True});ready()
            ui.click("document.querySelector('nav [data-panel=party]')")
            physique=game()["party"]["hero"]["physical_profile"]["description"]
            assert physique in ui.js("document.querySelector('#sheet-body').innerText")
            def ref(heading):
                ui.click("Array.from(document.querySelectorAll('#sheet-body h4')).find(n=>n.innerText==="+json.dumps(heading)+").parentElement.querySelector('.ref-action')")
            ref("身高与体重");poll(lambda:ui.js("document.querySelector('#reference-title').textContent.includes('121')"))
            ui.click("document.querySelector('#close-reference')");ui.button("装备与行囊")
            ui.click("Array.from(document.querySelectorAll('#sheet-body summary')).find(n=>n.innerText==='逐项查看重量')")
            panel=ui.js("Array.from(document.querySelectorAll('#sheet-body h3,#sheet-body h4')).find(n=>n.innerText==='随身负重')?.parentElement?.innerText")
            assert panel and all(x in panel for x in ["至少","链甲","盾牌","水袋","金币","未确定"]),panel
            ref("随身负重");poll(lambda:ui.js("document.querySelector('#reference-title').textContent.includes('176')"))
            ui.click("document.querySelector('#close-reference')")
            assert ui.js("document.documentElement.scrollWidth<=window.innerWidth+1")
            observations.append({"视口":[width,height],"角色卡":physique,"行囊":panel,"打开来源":[121,176],"无横向溢出":True})
            ui.click("document.querySelector('#close-sheet')")
        ui.query("请为同伴「褐羽」建卡：种族为人类，职业为法师，背景为智者。其余按手册快速建卡。","#input")
        send();assert game()["party"]["companion"]["physical_profile"]["weight_lb"] is None
        ui.query("为同伴登记身高172厘米，体重65公斤。","#input");manual=send()
        ui.query("我的行囊有多重？","#input");bag=send()
        with sqlite3.connect(db) as con:
            state,world=map(json.loads,con.execute("SELECT state,world FROM game").fetchone())
            calls=con.execute("SELECT count(*) FROM api_calls").fetchone()[0]
        assert calls==0 and state["minutes"]==0 and world["location"]=="冒险启程前"
        report={"浏览器":ui.call("Browser.getVersion",{})["product"],"隔离存档":str(db.relative_to(ROOT)),"建卡草稿":build,
                "建卡回复":msg["text"],"可见结算":msg["rolls"],"实际骰面":state["rolls"],"双端刷新":observations,
                "同伴手动登记":manual["text"],"负重问答":bag["text"],"游戏分钟":0,"模型调用":calls,
                "限制":"空水袋的空重、未称量的背景纪念物，以及无当前体重的变形由主持人裁定；负重按通常规则，未启用变体。"}
        path=ROOT/"审计"/"身高体重与负重双端实玩.json"
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n","utf8");print(path)
    finally:
        for process in (browser,server):
            if process:process.terminate();process.wait(timeout=12)


if __name__=="__main__":main()
