"""Read-only catalog journey in real Chrome. Run with py -3.11 bench_spell_catalog.py (websocket-client)."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
from urllib.request import urlopen

import websocket


ROOT=Path(__file__).resolve().parents[1]
MARKER="灰墙幕后的蓝色蜡印，仅供测试主持。"


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


def poll(check):
    for _ in range(200):
        try:
            if value:=check():return value
        except (OSError,StopIteration):pass
        time.sleep(.1)
    raise AssertionError("未在20秒内进入预期的页面状态")


class Chrome:
    def __init__(self,ws):
        self.ws=ws;self.seq=0

    def call(self,name,params):
        self.seq+=1
        self.ws.send(json.dumps({"id":self.seq,"method":name,"params":params}))
        while True:
            result=json.loads(self.ws.recv())
            if result.get("id")==self.seq:
                if "error" in result:raise RuntimeError(result["error"])
                return result["result"]

    def js(self,code):
        result=self.call("Runtime.evaluate",{"expression":code,"returnByValue":True})
        if "exceptionDetails" in result:raise AssertionError(code)
        return result["result"].get("value")

    def click(self,expr):
        poll(lambda:self.js("!!("+expr+")"));self.js("("+expr+").click()")

    def button(self,label,area="#sheet-body"):
        self.click("Array.from(document.querySelectorAll("+json.dumps(area+" button")+")).find(b=>b.textContent==="+json.dumps(label)+")")

    def field(self,index,value):
        self.js("(()=>{const n=document.querySelectorAll('.spell-filters select')["+str(index)+"];n.value="+json.dumps(value)+";n.dispatchEvent(new Event('change'));})()")

    def query(self,value,selector=".spell-search input"):
        self.js("(()=>{const n=document.querySelector("+json.dumps(selector)+");n.value="+json.dumps(value)+";n.dispatchEvent(new Event('input',{bubbles:true}));})()")

    def count(self):
        return self.js("document.querySelector('.catalog-count').innerText")


def snapshot(db):
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as conn:
        state,world=conn.execute("SELECT state,world FROM game").fetchone()
        return {"角色与战局":hashlib.sha256(state.encode()).hexdigest(),"世界":hashlib.sha256(world.encode()).hexdigest(),
                "回合":conn.execute("SELECT COUNT(*) FROM turns").fetchone()[0],"模型调用":conn.execute("SELECT COUNT(*) FROM api_calls").fetchone()[0]}


def main(online=False):
    folder=Path(tempfile.mkdtemp(prefix="spell-catalog-",dir=ROOT/".aidm"))
    gamefile=folder/"isolated.sqlite3";web=port();debug=port();url=f"http://127.0.0.1:{web}"
    env={**os.environ,"AIDM_SAVE":str(gamefile),"PYTHONUTF8":"1"}
    if not online:env.update(MODEX="",DEEPSEEK_API_KEY="",MODEX_REVIEWER_API_KEY="")
    runner=ROOT/".venv"/"Scripts"/"python.exe"
    chrome=shutil.which("chrome") or str(Path(os.environ["ProgramFiles"])/"Google/Chrome/Application/chrome.exe")
    def start(command):
        return subprocess.Popen(command,cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    server=start([runner,"-m","uvicorn","app:app","--host","127.0.0.1","--port",str(web)])
    browser=None
    try:
        game=lambda:json.load(urlopen(url+"/api/game",timeout=3))
        poll(game)
        with sqlite3.connect(gamefile) as conn:
            world=json.loads(conn.execute("SELECT world FROM game").fetchone()[0])
            world["memories"].append({"kind":"secret","visible":False,"topic":"演练秘密","text":MARKER,"source":"主持","epoch":0,"time":0,"action":"fixture"})
            conn.execute("UPDATE game SET world=?",(json.dumps(world,ensure_ascii=False),))
        browser=start([chrome,"--headless=new","--no-first-run","--disable-gpu","--remote-debugging-address=127.0.0.1",f"--remote-debugging-port={debug}",
                       "--user-data-dir="+str(folder/"chrome"),url])
        tab=poll(lambda:next(t for t in json.load(urlopen(f"http://127.0.0.1:{debug}/json",timeout=3)) if t["type"]=="page"))
        ui=Chrome(websocket.create_connection(tab["webSocketDebuggerUrl"],suppress_origin=True,timeout=10))
        ui.call("Emulation.setDeviceMetricsOverride",{"width":1440,"height":900,"deviceScaleFactor":1,"mobile":False})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')");ui.query("草稿名字",".name-field")
        before=snapshot(gamefile)
        for job,formula,limits in (("战士","5d4×10","50 至 200"),("武僧","5d4","5 至 20")):
            ui.button("职业",".builder-tabs")
            ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.querySelector('strong').textContent==="+json.dumps(job)+")")
            ui.button("装备",".builder-tabs")
            assert f"{job}起始财富 {formula}，可得 {limits} 金币。" in ui.js("document.querySelector('#sheet-body').innerText")
            ui.button("查看职业起始财富表")
            poll(lambda:ui.js("document.querySelector('#reference-panel').open && document.querySelector('#reference-title').textContent.includes('143')"))
            poll(lambda:job+" "+formula+" gp" in ui.js("document.querySelector('#reference-body').innerText"))
            ui.click("document.querySelector('#close-reference')")
            assert ui.js("document.querySelector('.name-field').value")=="草稿名字"
        assert snapshot(gamefile)==before
        ui.button("职业",".builder-tabs")
        ui.click("document.querySelector('.book-option[aria-pressed=true]')")
        ui.button("查法术目录")
        poll(lambda:ui.js("!!document.querySelector('.catalog-count')"));assert "361" in ui.count()
        ui.button("下一页");assert "21–40" in ui.count()
        ui.field(0,"法师");ui.field(1,"9");ui.query("wish");assert "共 1 项" in ui.count()
        ui.click("document.querySelector('.spell-catalog-results summary')")
        details=ui.js("document.querySelector('.spell-catalog-results details').innerText")
        assert all(word in details for word in ("祈愿术","施法时间","距离","成分","持续时间","术士、法师"))
        ui.button("查原文",".spell-catalog-results");poll(lambda:ui.js("document.querySelector('#reference-title').textContent.includes('祈愿术')"))
        hit=ui.js("document.querySelector('#reference-title').innerText")
        ui.click("document.querySelector('#close-reference')");ui.button("返回建卡选项")
        assert ui.js("document.querySelector('.name-field').value")=="草稿名字" and snapshot(gamefile)==before
        ui.js("chooseBuild('class',{name:'邪术师'});chooseBuild('subclass',{name:'邪魔'});chooseBuild('spell',{name:'燃烧之手'});chooseBuild('spell',{name:'巫术箭'});chooseBuild('subclass',{name:'旧日支配者'})")
        ui.button("燃烧之手（当前职业或子职无法选取，移出自选）")
        assert ui.js("buildDraft().spell")==["巫术箭"]
        ui.js("chooseBuild('class',{name:'法师'});chooseBuild('prepared',{name:'睡眠术'});chooseBuild('spell',{name:'光亮术'});chooseBuild('spell',{name:'护盾术'});chooseBuild('prepared',{name:'护盾术'})")
        ui.button("睡眠术（不在当前法术书，取消准备）")
        assert ui.js("buildDraft().prepared")==["护盾术"]
        ui.js("builderTabs[selectedActor]='prepared';renderSheet()")
        ui.js("Object.assign(buildDraft(),{race:'变体人类',raceAbility:['智力','体质'],feat:'敏锐心灵',ability:'力量8 敏捷15 体质13 智力14 感知12 魅力10'});renderSheet()")
        assert "智力 16（调整值 +3），加上 1 个职业等级，每日最多自选 4 个法术" in ui.js("document.querySelector('#sheet').innerText")
        ui.js("buildDraft().ability='智力14';renderSheet()")
        assert "确定种族和属性分配后" in ui.js("document.querySelector('#sheet').innerText")
        ui.js("delete buildDraft().ability;renderSheet()")
        ui.button("今天先不自选准备法术")
        assert ui.js("buildSpellFields(buildDraft(),bookData.class.find(j=>j.name==='法师')).at(-1)[1]")==["无"]
        assert "护盾术" in ui.js("buildDraft().spell")
        ui.button("改为按手册推荐准备")
        ui.js("chooseBuild('prepared',{name:'护盾术'})")
        ui.button("与 DM 讨论（暂不建卡）")
        proposal=ui.js("document.querySelector('#input').value")
        for field in ("职业戏法选光亮术。","法术书一环法术选护盾术。","今日准备选护盾术。"):
            assert field in proposal,proposal
        ui.js("storageSet('builder.hero',null)")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.query("绛叶",".name-field")
        for label,picks in (("种族",["人类"]),("职业",["法师"]),("背景",["智者"]),
                            ("一环法术",["法师护甲","虚假生命"]),("今日准备",["法师护甲","虚假生命"])):
            ui.button(label,".builder-tabs")
            for pick in picks:
                ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.querySelector('strong')?.textContent==="+json.dumps(pick)+")")
        built_input=ui.js("quickBuildText(buildDraft(),bookData.class.find(j=>j.name==='法师'))")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:game()["party"].get("hero",{}).get("name")=="绛叶")
        before2=snapshot(gamefile);evidence=[]
        for width,height in [(1440,900),(390,844)]:
            ui.call("Emulation.setDeviceMetricsOverride",dict(width=width,height=height,deviceScaleFactor=1,mobile=width==390))
            ui.call("Page.reload",{"ignoreCache":True});poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.click("document.querySelector('nav [data-panel=party]')");ui.button("法术")
            prepared_names=ui.js("[...document.querySelectorAll('#sheet-body p')].find(p=>p.textContent.startsWith('自选法术 · '))?.textContent")
            assert set(prepared_names.removeprefix("自选法术 · ").split("、"))=={"法师护甲","虚假生命"}
            ui.button("浏览全部法术")
            poll(lambda:ui.js("!!document.querySelector('.catalog-count')"));assert "361" in ui.count()
            ui.field(2,"book");book=ui.count();assert "共 6 项" in book
            ui.field(2,"prepared");prepared=ui.count();assert "共 2 项" in prepared
            ui.field(2,"");ui.field(0,"法师");ui.field(1,"2");ui.query("隐形")
            names=ui.js("Array.from(document.querySelectorAll('.spell-catalog-results summary strong'),x=>x.textContent)")
            assert "隐形术" in names and "识破隐形" in names,names
            ui.click("Array.from(document.querySelectorAll('.spell-catalog-results summary')).find(x=>x.querySelector('strong').textContent==='隐形术')")
            row=ui.js("document.querySelector('.spell-catalog-results details[open]').innerText");assert "未记入角色卡" in row
            ui.button("查原文",".spell-catalog-results details[open]");poll(lambda:ui.js("document.querySelector('#reference-title').textContent.includes('隐形术')"))
            exact=ui.js("document.querySelector('#reference-title').textContent");assert "高等" not in exact and "识破" not in exact
            ui.click("document.querySelector('#close-reference')");assert ui.js("document.querySelector('.spell-search input').value")=="隐形"
            assert ui.js("document.documentElement.scrollWidth===innerWidth && document.querySelector('#sheet').scrollWidth<=document.querySelector('#sheet').clientWidth")
            assert MARKER not in ui.js("document.body.innerText") and MARKER not in json.dumps(game(),ensure_ascii=False)
            ui.click("document.querySelector('#close-sheet')");ui.click("document.querySelector('nav [data-panel=spells]')")
            assert "同伴 · 未建卡" not in ui.js("document.querySelector('#sheet').innerText")
            ui.field(0,"");ui.field(1,"");ui.query("动物交谈术")
            assert ui.js("document.querySelector('.spell-catalog-results summary strong').textContent")== "动物交谈"
            ui.query("不存在的法术名称");assert ui.count()=="共 0 项"
            evidence.append({"视口":[width,height],"法师法术书":book,"当日准备":prepared,"二环隐形搜索":names,"条目":row,"打开原文":exact,
                "导航直达":True,"未显示空同伴入口":True,"别名查询":"动物交谈术 → 动物交谈","空结果":"共 0 项","无横溢":True})
        after_lookup=snapshot(gamefile)
        assert after_lookup==before2
        # Verify preparation survives a temporary loss of spellcasting ability.
        from tests.test_rules import make
        from engine import rules
        wizard=rules.initial()
        hero=make(wizard,"法师",spells=["侦测魔法"],prepared=["侦测魔法"])
        readiness=[]
        for raging in (False,True,False):
            hero["effects"]=[{"name":rules.rage.NAME,"until":1}] if raging else []
            with sqlite3.connect(gamefile) as conn:
                conn.execute("UPDATE game SET state=?",(json.dumps(wizard),))
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.click("document.querySelector('nav [data-panel=spells]')")
            poll(lambda:ui.js("!!document.querySelector('.catalog-count')"))
            ui.query("侦测魔法");ui.field(2,"prepared")
            assert ui.count()=="共 1 项"
            ui.click("document.querySelector('.spell-catalog-results summary')")
            detail=ui.js("document.querySelector('.spell-catalog-results details[open]').innerText")
            assert ("狂暴持续期间无法施展法术" in detail)==raging
            ui.field(2,"available")
            assert ui.count()==("共 0 项" if raging else "共 1 项")
            readiness.append({"狂暴":raging,"准备条目":detail,"可施放筛选":ui.count()})
        wizard=rules.initial()
        hero=make(wizard,"法师",race="变体人类",feat="仪式施法者",
                  feat_choices={"spell_class":"法师","rituals":["侦测魔法","获得魔宠"]},
                  spells=["侦测魔法"],prepared=["侦测魔法"])
        hero["inventory"].pop("法术书")
        hero["hands"]={"main":"仪式书","off":""}
        with sqlite3.connect(gamefile) as conn:
            conn.execute("UPDATE game SET state=?",(json.dumps(wizard),))
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=spells]')")
        poll(lambda:ui.js("!!document.querySelector('.catalog-count')"))
        ui.query("侦测魔法")
        badge=ui.js("document.querySelector('.spell-catalog-results summary .spell-note').textContent")
        assert set(badge.split(" · "))=={"已准备","法术书已收录","仪式书"},badge
        ui.click("document.querySelector('.spell-catalog-results summary')")
        two_books=ui.js("document.querySelector('.spell-catalog-results details[open]').innerText")
        assert "已准备 · 法术书已收录 · 法师仪式须持法术书 · 可施放" in two_books
        assert "仪式书 · 可用仪式" in two_books
        ui.field(0,"仪式施法者")
        assert ui.count()=="共 1 项"
        assert ui.js("document.querySelector('.spell-catalog-results summary .spell-note').textContent")=="仪式书"
        ui.field(2,"prepared")
        assert ui.count()=="共 0 项"
        ui.field(2,"available")
        assert ui.count()=="共 1 项"
        ui.field(0,"");ui.field(2,"")
        ui.click("document.querySelector('#close-sheet')")
        ui.click("document.querySelector('nav [data-panel=party]')");ui.button("法术")
        ui.click("[...document.querySelectorAll('#sheet-body .spell-row summary')].find(n=>n.querySelector('strong')?.textContent==='侦测魔法')")
        ui.button("用仪式施法者举行仪式","#sheet-body .spell-row[open]")
        ritual_draft=ui.js("document.querySelector('#input').value")
        assert "使用仪式施法者来源以仪式施放「侦测魔法」" in ritual_draft
        if online:
            before_ritual=game()
            ui.click("document.querySelector('#send:not([disabled])')")
            for _ in range(180):
                after=game()
                if after["messages"][-1].get("action_id")!=before_ritual["messages"][-1].get("action_id") and after["messages"][-1]["role"]=="assistant":break
                time.sleep(1)
            msg=after["messages"][-1]
            assert abs(after["minutes"]-before_ritual["minutes"]-10.1)<.001,msg["text"]
            assert after["party"]["hero"]["slots"]==before_ritual["party"]["hero"]["slots"]
            assert after["party"]["hero"]["concentration"]=="侦测魔法"
            assert msg["evidence"]
        from tests.test_dmg_options import DMGBuildTests
        fixture=DMGBuildTests()
        oath=fixture.create(job="圣武士")
        fixture.level(oath,3,subclass="古贤之誓")
        fixture.level(oath,5)
        with sqlite3.connect(gamefile) as conn:
            conn.execute("UPDATE game SET state=?", (json.dumps(oath,ensure_ascii=False),))
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=spells]')")
        poll(lambda:ui.js("!!document.querySelector('.catalog-count')"))
        ui.field(2,"prepared")
        ui.query("迷踪步")
        ui.field(0,"圣武士")
        assert ui.js("document.querySelector('.spell-catalog-results summary .spell-note')?.textContent")=="始终准备"
        ui.field(0,"法师")
        assert ui.count()=="共 0 项"
        ui.field(0,"圣武士")
        ui.click("document.querySelector('.spell-catalog-results summary')")
        opened={}
        for button,title in [("查原文","迷踪步"),("古贤之誓法术表原文","古贤圣誓法术")]:
            ui.button(button,".spell-catalog-results")
            poll(lambda:ui.js("document.querySelector('#reference-title').textContent.includes("+json.dumps(title)+")"))
            opened[button]=ui.js("document.querySelector('#reference-title').textContent")
            ui.click("document.querySelector('#close-reference')")
        hero=game()["party"]["hero"]
        limits=next(p for p in hero["preparation_limits"] if p["class"]=="圣武士")
        assert limits["automatic"]==4 and limits["selected"]==len(set(hero["prepared"])-set(hero["domain_spells"]))
        assert limits["class_level"]==5 and limits["counted_levels"]==2
        oath_views=[]
        choices=["祝福术","命令术","疗伤术","援助术"]
        for index,(width,height) in enumerate([(390,844),(1440,900)]*2):
            if index==2:
                rules.apply(oath,[{"op":"prepare","class":"圣武士","prepared":choices}])
                with sqlite3.connect(gamefile) as conn:
                    conn.execute("UPDATE game SET state=?",(json.dumps(oath,ensure_ascii=False),))
                hero=game()["party"]["hero"]
            ui.call("Emulation.setDeviceMetricsOverride",dict(width=width,height=height,deviceScaleFactor=1,mobile=width==390))
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.click("document.querySelector('nav [data-panel=party]')");ui.button("法术")
            lines=ui.js("[...document.querySelectorAll('#sheet-body p')].map(p=>p.textContent)")
            def listed(label):
                return next((row[len(label):].split("、") for row in lines if row.startswith(label)),[])
            automatic=listed("始终准备法术 · ")
            selected=listed("自选法术 · ")
            assert set(automatic)=={"诱捕打击","动物交谈","月华之光","迷踪步"}
            assert set(selected)==set(hero["prepared"])-set(automatic)
            current=next(p for p in hero["preparation_limits"] if p["class"]=="圣武士")
            assert any("圣武士 5 级" in line and "最高可准备 2 环法术" in line for line in lines)
            assert len(selected)==current["selected"] and set(selected).isdisjoint(automatic)
            assert set(selected)==(set(choices) if index>=2 else set())
            assert current["limit"]==4 and current["automatic"]==4
            oath_views.append({"宽度":width,"自选":selected,"始终准备":automatic})
        catalog=json.load(urlopen(url+"/api/catalog",timeout=8))
        assert MARKER not in json.dumps(catalog,ensure_ascii=False) and all(s["source_id"].startswith("phb:r") for s in catalog["groups"]["spell"])
        result={"浏览器版本":ui.call("Browser.getVersion",{})["product"],"独立存档":str(gamefile.relative_to(ROOT)),"建卡前":{"检索":"法师 · 9环 · wish","打开原文":hit,"资料字段":details,"建卡草稿保留":True,"读前后相同":True},
                "建卡输入":built_input,"人物法术页入口":evidence,"人物查阅前":before2,"人物查阅后":after_lookup,"古贤之誓五级":{"迷踪步":"始终准备","准备名额":limits,"原文":opened},"已植入的私密标记在公开页面与存档快照中均不可见":True}
        result["侦测魔法状态切换"]=readiness
        result["古贤之誓五级"]["角色卡双端清单"]=oath_views
        result["两种来源的侦测魔法"]=two_books
        if online:result["从角色卡发送仪式"]={"输入":ritual_draft,"消息":msg,"经过分钟":after["minutes"]-before_ritual["minutes"]}
        report=ROOT/"审计"/"法术目录双端查阅.json";report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n","utf8")
        print(report)
    finally:
        for p in (browser,server):
            if p:p.terminate();p.wait(timeout=12)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--online",action="store_true")
    main(parser.parse_args().online)
