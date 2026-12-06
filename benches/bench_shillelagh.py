"""Real browser chat and gear readback on one fresh, independent SQLite table."""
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
    os.environ.update(AIDM_SAVE=str(folder/"table.sqlite3"),MODEX_REVIEWER_API_KEY="",PYTHONDONTWRITEBYTECODE="1")
    from dm import campaign
    from books import library
    from engine import rules
    from engine import rules_shillelagh as wood
    from benches.bench_alarm import host
    # Chrome CDP transport lives in the installed Python user packages on this Windows desk.
    sys.path.append(str(Path(os.environ.get("APPDATA","."))/"Python/Python311/site-packages"))
    from benches.bench_spell_catalog import Chrome,poll,port
    import websocket
    build="请为主角「芦叶」建卡：种族为人类，职业为德鲁伊，背景为智者。职业戏法选橡棍术、神导术。起始装备选长棍、短棒、皮甲、探索套组、德鲁伊法器。其余按手册快速建卡。"
    readings=[];turns=[]
    def stored():
        with campaign.connection() as db:return campaign.game(db)
    def panel(ui,client,mode,phase,enchanted):
        width,height=(1440,900) if mode=="桌面" else (390,844)
        ui.call("Emulation.setDeviceMetricsOverride",dict(width=width,height=height,deviceScaleFactor=1,mobile=width==390))
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.innerText==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')");ui.button("装备与行囊")
        row="Array.from(document.querySelectorAll('.inventory-row')).find(x=>x.querySelector('strong')?.innerText==='长棍')"
        poll(lambda:ui.js("!!("+row+")"))
        visible=ui.js("(()=>{const e="+row+";e.scrollIntoView({block:'center',behavior:'instant'});const p=e.getBoundingClientRect();return e.checkVisibility()&&p.y>=0&&p.bottom<=innerHeight?e.innerText:null})()")
        assert "1d6" in visible and ("魔法近战" in visible)==enchanted,visible
        assert (width>390 or ui.js("document.querySelector('#sheet-body').scrollWidth<=document.querySelector('#sheet-body').clientWidth+1"))
        snap=client.get("/api/game").json();card=snap["party"]["hero"]
        record={"阶段":phase,"视口":[width,height],"装备行实际可见":visible,"已持有":card["hands"],
                "持续效果":[v for v in card.get("active_effects",[]) if v["name"]==wood.NAME],"游戏分钟":snap["minutes"]}
        if enchanted:
            assert all(x in visible for x in ("感知：命中+5，伤害1d8+3","力量：命中+1，伤害1d8-1"))
            img=folder/f"{mode}-装备行.png";img.write_bytes(base64.b64decode(ui.call("Page.captureScreenshot",{"format":"png"})["data"]))
            record["装备截图"]=str(img)
            ui.button("橡棍术原文",".inventory-row")
            poll(lambda:ui.js("document.querySelector('#reference-title').innerText.includes('第 275 页')"))
            assert ui.js("document.querySelector('#reference-body').textContent")==library.read(wood.REF)["text"]
            ui.click("document.querySelector('#close-reference')");record["全文源"]=wood.REF
        readings.append(record);ui.click("document.querySelector('#close-sheet')")
    def chat(ui,c,q):
        before=c.get("/api/game").json()
        ui.query(q,"#input");ui.click("document.querySelector('#send:not([disabled])')")
        def result():
            snap=c.get("/api/game").json()
            return snap if not snap.get("pending") and len(snap["messages"])==len(before["messages"])+2 else None
        snap=poll(result);m=snap["messages"][-1]
        turns.append({k:v for k,v in dict(输入=q,答复=m["text"],公开投骰及回执=m.get("rolls",[]),书证=m.get("evidence",[]),用量=m["stats"],分钟=snap["minutes"]).items()})
        print(q[:18],m["text"][:100],flush=True)
        return snap
    def play(phase):
        with host() as c:
            debug=port();url=str(c.base_url)
            proc=subprocess.Popen([str(Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe"),"--headless=new","--disable-gpu","--no-first-run",
                                   "--remote-debugging-address=127.0.0.1",f"--remote-debugging-port={debug}","--user-data-dir="+str(folder/f"chrome-{phase}"),url],
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                tab=poll(lambda:next(t for t in json.load(urlopen(f"http://127.0.0.1:{debug}/json",timeout=3)) if t["type"]=="page" and t["url"].startswith(url)))
                ui=Chrome(websocket.create_connection(tab["webSocketDebuggerUrl"],suppress_origin=True,timeout=15))
                poll(lambda:ui.js("document.querySelector('#status-label')?.innerText==='已保存至本机'"))
                if phase==1:
                    assert not c.get("/api/game").json()["party"]
                    assert chat(ui,c,build)["party"]["hero"]["hands"]["main"]=="长棍"
                    for mode in ("桌面","手机"):panel(ui,c,mode,"施法前",False)
                    chat(ui,c,"我对手中的长棍施放橡棍术。")
                    assert wood.current(stored()[0]["party"]["hero"])
                else:
                    for mode in ("桌面","手机"):panel(ui,c,mode,"重开进程后",True)
                    with campaign.connection() as db:
                        s,w=campaign.game(db)
                        rules.apply(s,[dict(op="spawn",id="target",name="练习木偶",monster="地精"),dict(op="start_combat",actors=["hero","target"])])
                        # Only the training opponent/initiative are fixtures; all attack and damage dice are real.
                        s["enemies"]["target"].update(ac=5,hp=100,max_hp=100)
                        s["combat"]["index"]=s["combat"]["order"].index("hero");db.execute("UPDATE game SET state=?",(campaign.dump(s),))
                    ui.call("Page.reload",{"ignoreCache":True});poll(lambda:ui.js("document.querySelector('#status-label')?.innerText==='已保存至本机'"))
                    chat(ui,c,"我用感知挥长棍近战攻击练习木偶。")
                    assert "+5 =" in turns[-1]["答复"]
                    chat(ui,c,"我放下手中的长棍。")
                    s,_=stored();assert not wood.current(s["party"]["hero"]) and any(o["item"]=="长棍" for o in s["ground_items"])
                ui.ws.close()
            finally:proc.terminate();proc.wait(timeout=15)
    play(1);play(2)
    assert not any(t["用量"]["calls"] for t in turns)
    with campaign.connection() as db:assert db.execute("select count(*) from api_calls").fetchone()[0]==0
    result={"方法":"两个独立服务进程，一份自然建卡的空SQLite；桌面1440×900和手机390×844的真实Chrome画面与规则书回读。","独立存档":os.environ["AIDM_SAVE"],
            "夹具":"只有施法及重启后创建的练习木偶，使用地精数据，AC 5、生命100，轮到玩家。攻击与伤害按引擎随机实掷。",
            "真实聊天":turns,"卡面实读":readings,"结尾地面物品":safeground(stored()[0]),"模型调用":0}
    (folder/"实玩.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return result


def safeground(state):
    return [{k:r[k] for k in ("item","quantity","owner")} for r in state.get("ground_items",[])]


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);run(p.parse_args().folder)
