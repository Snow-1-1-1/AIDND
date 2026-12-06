"""Real Chrome clicks, a new SQLite, and one open-ended conversation with the configured DM."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
from urllib.request import urlopen

import websocket
from benches.bench_spell_catalog import Chrome, port, poll, snapshot

ROOT=Path(__file__).parents[1].resolve()


def main():
    folder=Path(tempfile.mkdtemp(prefix="languages-",dir=ROOT/".aidm"));db=folder/"game.sqlite3"
    web,debug=port(),port();url=f"http://127.0.0.1:{web}"
    env={**os.environ,"AIDM_SAVE":str(db),"PYTHONDONTWRITEBYTECODE":"1","PYTHONUTF8":"1","PYTHONPATH":str(ROOT)}
    python=ROOT/".venv/Scripts/python.exe"
    def start(cmd):return subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    srv=start([python,"-B","-m","uvicorn","app:app","--port",str(web)]);br=None
    report={"样本库":str(db.relative_to(ROOT)),"夹具":"从空存档正常创建主角。随后模拟一张尚未记录知识祝福两门语言的旧同伴卡；在石廊加入可见的守门者，其石巨人数据块列巨人语。态度、意愿和回答由 DM 裁定。","聊天":[],"界面":[]}
    def game():return json.load(urlopen(url+"/api/game",timeout=5))
    def ready():poll(lambda:ui.js("document.querySelector('#status-label')?.innerText==='已保存至本机'"))
    def send(text):
        prev=len(game()["messages"]);ui.query(text,"#input");ui.click("document.querySelector('#send:not([disabled])')")
        deadline=time.monotonic()+170
        while time.monotonic()<deadline:
            g=game()
            if len(g["messages"])>=prev+2:break
            time.sleep(.45)
        else:raise AssertionError("聊天超时 "+str(g.get("pending")))
        msg=g["messages"][-1]
        report["聊天"].append({"玩家":text,"DM":msg["text"],"用量":msg.get("stats"),"原文":[e["id"] for e in msg.get("evidence",[])],
                              "实际语言":g["party"]["hero"]["languages"],"分钟":g["minutes"]})
        return msg,g
    try:
        poll(game);chrome=shutil.which("chrome") or str(Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe")
        br=start([chrome,"--headless=new","--no-first-run","--disable-gpu",f"--remote-debugging-port={debug}","--user-data-dir="+str(folder/"chrome"),url])
        tab=poll(lambda:next(t for t in json.load(urlopen(f"http://127.0.0.1:{debug}/json")) if t["type"]=="page"))
        ui=Chrome(websocket.create_connection(tab["webSocketDebuggerUrl"],suppress_origin=True,timeout=15));report["浏览器"]=ui.call("Browser.getVersion",{})["product"]
        def size(w,h):ui.call("Emulation.setDeviceMetricsOverride",dict(width=w,height=h,deviceScaleFactor=1,mobile=w<500))
        def party():ui.click("document.querySelector('nav [data-panel=party]')")
        def select(label):
            ui.click("Array.from(document.querySelectorAll('#sheet-body button')).find(b=>b.querySelector('strong')?.textContent==="+json.dumps(label)+")")
        size(1440,900);ready();party();poll(lambda:ui.js("!!document.querySelector('.builder-tabs')"))
        ui.query("榆青","[aria-label=角色姓名]")
        for tab,label in [("种族","人类"),("职业","战士"),("背景","士兵"),("额外语言","巨人语")]:
            ui.button(tab,".builder-tabs");select(label)
        ui.button("查「巨人语」的原文");poll(lambda:"标准语言" in (ui.js("document.querySelector('#reference-title').innerText") or ""))
        report["建卡中语言原文"]=ui.js("document.querySelector('#reference-title').innerText");ui.click("document.querySelector('#close-reference')")
        ui.button("其余按手册快速建卡");draft=ui.js("document.querySelector('#input').value")
        assert "巨人语" in draft
        _,g=send(draft);assert g["party"]["hero"]["languages"]==["通用语","巨人语"]
        for width,height in [(1440,900),(390,844)]:
            size(width,height);ui.call("Page.reload",{"ignoreCache":True});ready();before=snapshot(db);party();ui.button("种族特质",".card-tabs")
            ui.click("Array.from(document.querySelectorAll('#sheet-body summary')).find(e=>e.innerText.includes('每门语言的来源与文字'))")
            line=ui.js("Array.from(document.querySelectorAll('#sheet-body details[open]')).map(e=>e.innerText).join(' ')")
            refs=[]
            for button in ["标准语言表","特种语言表","原初语方言与语言选择"]:
                ui.button(button);poll(lambda:ui.js("document.querySelector('#reference-panel').open && document.querySelector('#reference-body').innerText.includes('〔PDF p123〕')"));title=ui.js("document.querySelector('#reference-title').innerText")
                refs.append(title);ui.click("document.querySelector('#close-reference')")
            ui.click("document.querySelector('#close-sheet')");assert snapshot(db)==before
            assert "人类的建卡自选" in line and "巨人语" in line and "矮人语文字" in line,line
            report["界面"].append({"宽度":width,"选择来源":line,"打开的手册条目":refs,"查阅未改动存档":True})
        for utterance in ["我会说哪些语言？","原初语有哪些方言？","我直接学会龙语，把它记在角色卡上。"]:
            msg,g=send(utterance);assert not msg["stats"]["calls"] and g["minutes"]==0 and "龙语" not in g["party"]["hero"]["languages"]
        fixture="""import json,campaign,rules
with campaign.connection() as db:
 s,w=campaign.game(db);w['location']=s['scene_location']='石廊';s['party']['hero']['travel_location']='石廊'
 rules.apply(s,[{'op':'create','actor':'companion','name':'松烟','race':'人类','class':'牧师','subclass':'知识领域','background':'士兵'}])
 c=s['party']['companion'];former=c['choices'].pop('知识祝福语言');c['languages']=[n for n in c['languages'] if n not in former]
 rules.apply(s,[{'op':'spawn','id':'guard','monster':'石巨人','name':'守门者'}])
 db.execute('update game set state=?,world=?',(json.dumps(s,ensure_ascii=False),json.dumps(w,ensure_ascii=False)))
"""
        subprocess.run([python,"-B","-c",fixture],cwd=ROOT,env=env,check=True)
        ui.call("Page.reload",{"ignoreCache":True});ready()
        party();ui.button("同伴 · 松烟",".actor-switch");ui.button("角色",".card-tabs")
        for label,val in [("知识祝福第一门语言","巨人语"),("知识祝福第二门语言","地精语")]:
            ui.js("(()=>{const e=document.querySelector("+json.dumps('[aria-label="'+label+'"]')+");e.value="+json.dumps(val)+";e.dispatchEvent(new Event('change'));})()")
        ui.button("把两门语言带入聊天");draft=ui.js("document.querySelector('#input').value")
        prev=game();msg,g=send(draft)
        assert g["party"]["hero"]==prev["party"]["hero"] and g["party"]["companion"]["choices"]["知识祝福语言"]==["巨人语","地精语"] and msg["stats"]["calls"]==0
        ui.call("Page.reload",{"ignoreCache":True});ready();party();ui.button("同伴 · 松烟",".actor-switch");ui.button("角色",".card-tabs")
        assert ui.js("document.querySelector('[aria-label=知识祝福第一门语言]')===null")
        report["同伴后补"]={"界面草稿":draft,"剩余选择控件":0,"实际已授语言":g["party"]["companion"]["choices"]["知识祝福语言"],"主角保持原卡":True}
        ui.click("document.querySelector('#close-sheet')")
        fail,g=send("我用通用语向守门者问好。");assert not fail["stats"]["calls"] and "没有建立" in fail["text"] and "石巨人" not in fail["text"]
        ok,g=send("我用巨人语对守门者说：“你好，我叫榆青。你愿意和我说句话吗？”")
        assert ok.get("stats",{}).get("calls",0)>0 and g["party"]["hero"]["languages"]==["通用语","巨人语"]
        report["结论"]="通过"
    except Exception as err:
        report["结论"]="未通过";report["失败"]=repr(err);raise
    finally:
        local=folder/"语言实测.json";local.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n","utf8");print(local,report["结论"],report.get("失败",""))
        if report["结论"]=="通过":shutil.copyfile(local,ROOT/"审计/角色语言与现场口语双端实玩.json")
        for p in (br,srv):
            if p and p.poll() is None:p.terminate();p.wait(timeout=12)

if __name__=="__main__":main()
