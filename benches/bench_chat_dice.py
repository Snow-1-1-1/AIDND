"""Check real chat dice animation and persisted history in isolated Chrome."""
import json
import os
import sqlite3
import sys
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path
from urllib.request import urlopen
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from engine import rules
from tests.test_rules import make
import websocket
from benches.bench_spell_catalog import Chrome, ROOT, poll, port


def recovered_scores(ui,env,url,rolled=False):
    base=dict(zip(("str","dex","con","int","wis","cha"),(8,15,15,15,8,8)))
    generation={"method":"point_buy","base":base}
    if rolled:
        dice=[[1,2,3,4],[6,6,6,1],[1,1,1,1],[3,3,3,3],[5,5,5,1],[2,2,2,2]]
        pool=[sum(row)-min(row) for row in dice]
        base=dict(zip(base,pool))
        generation={"method":"rolled","base":base,"dice":dice,"pool":pool}
    state=rules.initial()
    state["party"]["hero"]={"name":"青石","class":"法师","race":"人类","background":"智者",
                            "ability_generation":generation}
    with sqlite3.connect(env["AIDM_SAVE"]) as db:
        db.execute("UPDATE game SET state=?",(json.dumps(state),))
    ui.call("Page.reload",{"ignoreCache":True})
    poll(lambda:ui.js("typeof game!=='undefined' && game?.unfinished_hero_name==='青石'"))
    ui.click("document.querySelector('nav [data-panel=party]')")
    ui.button("属性",".builder-tabs")
    if rolled:
        assert ui.js("document.querySelector('[aria-label=属性生成方式]').value")=="掷骰"
        assert ui.js("[...document.querySelectorAll('.roll-distribution select')].map(s=>Number(s.value))")==pool
        ui.js("const dex=document.querySelector('[aria-label=掷骰分配敏捷]');dex.value='swap:int';dex.dispatchEvent(new Event('change'))")
        base["dex"],base["int"]=base["int"],base["dex"]
        assert ui.js("[...document.querySelectorAll('.roll-distribution select')].map(s=>Number(s.value))")==list(base.values())
    else:
        assert ui.js("document.querySelector('[aria-label=属性生成方式]').value")=="27点购点"
        assert ui.js("[...document.querySelectorAll('.roll-distribution select')].map(s=>Number(s.value))")==list(base.values())
        assert ui.js("document.querySelector('[aria-label=基础力量] option[value=\"9\"]').disabled")
        ui.js("const dex=document.querySelector('[aria-label=基础敏捷]');dex.value='14';dex.dispatchEvent(new Event('change'))")
        assert "剩余 2 / 27 点" in ui.js("document.querySelector('#sheet').innerText")
        ui.js("const again=document.querySelector('[aria-label=基础敏捷]');again.value='15';again.dispatchEvent(new Event('change'))")
        ui.button("清除本地属性选择")
        def choose(label,value):
            ui.js(f"(()=>{{const select=document.querySelector('[aria-label={label}]');select.value='{value}';select.dispatchEvent(new Event('change'))}})()")
        choose("基础力量",15)
        assert ui.js("document.querySelector('[aria-label=基础敏捷] option[value=\"15\"]').disabled")
        choose("基础力量","")
        assert not ui.js("document.querySelector('[aria-label=基础敏捷] option[value=\"15\"]').disabled")
        choose("属性生成方式","27点购点")
        for label,value in zip("力量 敏捷 体质 智力 感知 魅力".split(),base.values()):
            choose("基础"+label,value)
        choose("属性生成方式","标准数组")
        assert ui.js("document.querySelector('[aria-label=基础力量]').value")==""
        choose("基础力量",14)
        choose("属性生成方式","掷骰")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("typeof game!=='undefined' && game?.unfinished_hero_name==='青石'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("属性",".builder-tabs")
        assert ui.js("document.querySelector('[aria-label=属性生成方式]').value")=="掷骰"
        choose("属性生成方式","标准数组")
        assert ui.js("document.querySelector('[aria-label=基础力量]').value")=="14"
        choose("属性生成方式","27点购点")
        assert ui.js("[...document.querySelectorAll('.roll-distribution select')].map(s=>Number(s.value))")==list(base.values())
    ui.button("创建角色（其余按手册推荐）")
    poll(lambda:ui.js("game?.party?.hero?.name==='青石'"))
    snap=json.load(urlopen(url+"/api/game",timeout=5))
    origin=snap["party"]["hero"]["ability_generation"]
    assert all(origin[k]==v for k,v in generation.items())
    if not rolled:assert origin["spent"]==27
    assert snap["messages"][-1]["stats"]["calls"]==0


def recovered_language(ui,env,url):
    state=rules.initial()
    state["unfinished_hero"]={"name":"霍格","race":"半精灵","class":"战士","background":"士兵",
                              "choices":{"额外语言":["矮人语"],"种族属性加值":["int","wis"],"种族技能":["奥秘","自然"],"职业技能":["察觉","求生"]}}
    with sqlite3.connect(env["AIDM_SAVE"]) as db:
        db.execute("UPDATE game SET state=?",(json.dumps(state),))
    def open_tab(label="额外语言"):
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("typeof game!=='undefined' && game?.unfinished_hero_name==='霍格'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button(label,".builder-tabs")
    selected="Array.from(document.querySelectorAll('.book-option[aria-pressed=true] strong'), el=>el.textContent)"
    for label,picks in (("种族加值",["智力 ✓","感知 ✓"]),("种族技能",["奥秘 ✓","自然 ✓"])):
        open_tab(label)
        assert sorted(ui.js(selected))==sorted(picks)
        for _ in picks:ui.click("document.querySelector('.book-option[aria-pressed=true]')")
        open_tab(label)
        assert ui.js(selected)==[]
    open_tab()
    assert ui.js(selected)==["矮人语 ✓"]
    ui.click("document.querySelector('.book-option[aria-pressed=true]')")
    open_tab()
    assert ui.js(selected)==[]
    ui.click("Array.from(document.querySelectorAll('.book-option')).find(el=>el.querySelector('strong').textContent==='巨人语')")
    open_tab()
    assert ui.js(selected)==["巨人语 ✓"]
    open_tab("技能")
    assert sorted(ui.js(selected))==sorted(["察觉 ✓","求生 ✓"])
    ui.button("创建角色（其余按手册推荐）")
    poll(lambda:ui.js("game?.party?.hero?.name==='霍格'"))
    snap=json.load(urlopen(url+"/api/game",timeout=5))
    assert "巨人语" in snap["party"]["hero"]["languages"] and "矮人语" not in snap["party"]["hero"]["languages"]
    assert snap["messages"][-1]["stats"]["calls"]==0
    assert set(snap["party"]["hero"]["choices"]["职业技能"])=={"察觉","求生"}


def main():
    folder = Path(tempfile.mkdtemp(prefix="dice-chat-", dir=ROOT / ".aidm"))
    web, debug = port(), port()
    url = f"http://127.0.0.1:{web}"
    env = {**os.environ, "AIDM_SAVE": str(folder / "game.sqlite3"), "PYTHONUTF8": "1"}
    with ExitStack() as stack:
        def start(command):
            proc = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            stack.callback(proc.wait)
            stack.callback(proc.terminate)

        start([ROOT / ".venv/Scripts/python.exe", "-m", "uvicorn", "app:app", "--port", str(web)])
        poll(lambda: json.load(urlopen(url + "/api/game", timeout=3)))
        start([Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe",
               "--headless=new", "--no-first-run", f"--remote-debugging-port={debug}",
               "--user-data-dir=" + str(folder / "chrome"), url])
        tab = poll(lambda: next(t for t in json.load(urlopen(f"http://127.0.0.1:{debug}/json"))
                                if t["type"] == "page"))
        ws = websocket.create_connection(tab["webSocketDebuggerUrl"], suppress_origin=True, timeout=10)
        stack.callback(ws.close)
        ui = Chrome(ws)
        poll(lambda: ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        if "--pickup-wallet" in sys.argv:
            from engine.trade import balance
            state=rules.initial()
            hero=make(state,"战士")
            total=balance(hero["inventory"])+20
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                place=json.loads(db.execute("SELECT world FROM game").fetchone()[0])["location"]
                state["ground_items"]=[dict(item="银币",quantity=2,location=place,position=0)]
                db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.query("我捡起两枚银币。","#input")
            ui.click("document.querySelector('#send:not([disabled])')")
            poll(lambda:ui.js("document.querySelector('#transcript article:last-child')?.innerText") and
                 f"折合 {total} 铜币" in ui.js("document.querySelector('#transcript article:last-child').innerText"))
            for refresh in (False,True):
                if refresh:
                    ui.call("Page.reload",{"ignoreCache":True})
                    poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
                usage="[...document.querySelectorAll('#transcript article:last-child summary')].find(s=>s.textContent.includes('本轮用量'))"
                ui.click(usage)
                figures=ui.js(usage+".parentElement.innerText")
                assert all(label in figures for label in ("模型调用 0 次","输入 0 tokens","输出 0 tokens","API 请求累计耗时 0.00 秒","服务端回合总耗时")),figures
                ui.click("document.querySelector('nav [data-panel=inventory]')")
                history="[...document.querySelectorAll('#sheet-body summary')].find(s=>s.textContent==='最近的背包变动')"
                ui.click(history)
                visible=ui.js("document.querySelector('#sheet-body').innerText")
                assert f"折合 {total/100:g} 金币" in visible,visible
                assert visible.count("银币 +2")==1 and "实收折合 20 铜币" in visible,visible
            print("聊天入账、钱袋余额及唯一一笔拾取流水均已在刷新前后验证。")
            return
        if "--tool-expertise" in sys.argv:
            state=rules.initial()
            make(state,"游荡者",skills=["体操","隐匿","巧手","调查"],expertise=["体操","盗贼工具"])
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(campaign.dump(state),))
            for _ in range(2):
                ui.call("Page.reload",{"ignoreCache":True})
                poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
                ui.click("document.querySelector('nav [data-panel=party]')")
                ui.button("角色",".card-tabs")
                field="[...document.querySelectorAll('#sheet-body dt')].find(x=>x.innerText==='工具熟练加值')"
                assert "盗贼工具 +4" in ui.js(field+".nextElementSibling.innerText")
                ui.button("装备与行囊",".card-tabs")
                row="[...document.querySelectorAll('#sheet-body dt')].find(x=>x.textContent==='盗贼工具 × 1')"
                assert ui.js("Boolean("+row+")")
            print("角色卡工具专精 +4 与随身工具数量 1 均通过刷新复查。")
            return
        if "--recovered-language" in sys.argv:
            recovered_language(ui,env,url)
            return
        if "--recovered-point-buy" in sys.argv or "--recovered-rolls" in sys.argv:
            recovered_scores(ui,env,url,rolled="--recovered-rolls" in sys.argv)
            return
        ui.js("""window.diceAnimations=0; document.addEventListener('animationstart', e=>{
            if(e.animationName==='chat-die-roll') window.diceAnimations++})""")
        ui.query("请先为主角掷六组初始属性。", "#input")
        ui.click("document.querySelector('#send:not([disabled])')")
        poll(lambda: ui.js("window.diceAnimations===6"))
        rows = "[...document.querySelectorAll('.message-body .chat-dice')].map(x=>x.textContent)"
        receipts = ui.js(rows)
        assert len(receipts) == 6 and all("4d6" in row for row in receipts)
        assert ui.js("document.querySelectorAll('details .chat-dice').length") == 0
        ui.call("Page.reload", {"ignoreCache": True})
        poll(lambda: ui.js(rows) == receipts)
        assert ui.js("document.querySelectorAll('.dice-enter').length") == 0
        ui.query("请先为主角掷六组初始属性。", "#input")
        ui.click("document.querySelector('#send:not([disabled])')")
        poll(lambda:ui.js("document.querySelector('#transcript article:last-child details')?.textContent.includes('已掷出的六项属性')"))
        assert ui.js(rows)==receipts
        from tests.test_spell_dice import arena
        state=arena()
        rules.build.innate(state["party"]["hero"],"酸液飞溅",0,"int","高等精灵")
        state["scene_positions"]["营地"].update(g=[0,6,8],h=[0,9,12])
        action={"id":str(uuid4()),"text":"我同时对铜铃和灰耳施放酸液飞溅。"}
        with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]):
            with campaign.connection() as db:
                _,world=campaign.game(db)
                world["location"]="营地"
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
            campaign.start(action["id"],action["text"])
            with patch("engine.checks.dice",side_effect=[4,1,20]):
                outcomes=rules.apply(state,[dict(op="cast",spell="酸液飞溅",targets=["g","h"],innate=True)])
            campaign.advance(action["id"],"new","resolved",dict(state=state,world=world,plan={},sources=[],
                             outcomes=outcomes,fixed_reply="铜铃被酸液溅中，灰耳及时躲开。"))
        ui.js("""window.acidAnimations=0;document.addEventListener('animationstart',e=>{
            if(e.animationName==='chat-die-roll')window.acidAnimations++})""")
        ui.js("void submitTurn("+json.dumps(action)+")")
        poll(lambda:ui.js("window.acidAnimations===3"))
        last_rows="[...document.querySelectorAll('#transcript article:last-child .message-body .chat-dice')].map(x=>x.textContent)"
        acid_rows=ui.js(last_rows)
        assert len(acid_rows)==3 and all(word in row for word,row in zip(("1d6","铜铃","灰耳"),acid_rows))
        assert all(face in row for face,row in zip(("[4]","[1]","[20]"),acid_rows))
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js(last_rows)==acid_rows)
        assert not ui.js("!!document.querySelector('.dice-enter')")
        from tests.test_adventure_trail import camp
        trail_state,trail_world=camp(companion=False)
        monk=trail_state["party"]["hero"]
        monk["class_levels"]["武僧"]=4
        monk["level"]=sum(monk["class_levels"].values())
        hp=monk["hp"]
        with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]):
            with campaign.connection() as db:
                db.execute("update game set state=?,world=?",(campaign.dump(trail_state),campaign.dump(trail_world)))
            with patch("engine.checks.dice",side_effect=[2,1,20,1,1,5]),patch("dm.deepseek.ask",side_effect=AssertionError("本地陷阱")):
                for request in ("我检查伏击现场，辨认脚印。","我领队，沿小径前进。","继续前进。"):
                    prompt=campaign.run(str(uuid4()),request)["messages"][-1]
            assert "伤害骰为 5 点" in prompt["text"],prompt["text"]
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#transcript article:last-child')?.textContent.includes('要用反应发动轻身坠吗')"))
        fall_rows=ui.js(last_rows)
        assert any("1d6" in row and "5" in row for row in fall_rows),fall_rows
        assert not ui.js("!!document.querySelector('.dice-enter')")
        assert ui.js("[...document.querySelectorAll('#transcript article:last-child .recall-sites button')].map(b=>b.textContent)")==["使用轻身坠","不用轻身坠"]
        ui.button("使用轻身坠","#transcript article:last-child")
        poll(lambda:ui.js("document.querySelector('#transcript article:last-child')?.textContent.includes('选择发动轻身坠')"))
        assert not ui.js("!!document.querySelector('#transcript .recall-sites button')")
        with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]),campaign.connection() as db:
            saved,_=campaign.game(db)
            assert saved["party"]["hero"]["hp"]==hp and "trail_fall_choice" not in saved
            assert "倒地" not in rules.effects.effect_names(saved["party"]["hero"])
        print("Reloaded the trap die and selected Slow Fall in Chrome; no HP lost.")
        fighter=rules.initial()
        wielder=make(fighter,"战士",style="巨武器战斗")
        wielder["inventory"]["巨剑"]=1
        rules.apply(fighter,[{"op":"equip","main":"巨剑","off":"","shield":False},
                             {"op":"spawn","id":"foe","monster":"食人魔"}])
        foe_hp=fighter["enemies"]["foe"]["hp"]
        with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]):
            with campaign.connection() as db:
                _,world=campaign.game(db)
                db.execute("UPDATE game SET state=?",(campaign.dump(fighter),))
            attack_id=str(uuid4())
            campaign.start(attack_id,"我用巨剑攻击食人魔。")
            with patch.object(rules.secrets,"randbelow",side_effect=[14,0,1]):
                outcomes=rules.apply(fighter,[{"op":"attack","weapon":"巨剑","target":"foe","great_weapon_reroll":"ask"}])
            campaign.advance(attack_id,"new","resolved",dict(state=fighter,world=world,plan={},sources=[],
                             outcomes=outcomes,fixed_reply=outcomes[0]))
            campaign.run(attack_id,"我用巨剑攻击食人魔。")
        ui.call("Page.reload",{"ignoreCache":True})
        latest="#transcript article:last-child"
        ui.button("保留这枚",latest)
        poll(lambda:ui.js("document.querySelector('#transcript article:last-child')?.textContent.includes('第 2 枚')"))
        ui.button("重掷这枚",latest)
        poll(lambda:ui.js("game?.messages.at(-1)?.role==='assistant' && !game.messages.at(-1).reply_options"))
        with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]),campaign.connection() as db:
            saved,_=campaign.game(db)
        faces=saved["rolls"][-1]["faces"]
        assert "weapon_die_pending" not in saved and len(faces)==2 and faces[0]==1
        damage=sum(faces)+rules.mod(wielder,"str")
        assert saved["enemies"]["foe"]["hp"]==foe_hp-damage
        assert any(str(faces) in row for row in ui.js(last_rows))
        print("Kept first greatsword die and rerolled second in Chrome; displayed faces matched HP loss.")
        from tests.test_progressions import career
        for job,path,level,resource,pending_key,button in (
                ("战士","勇士",9,"不屈","fighter_save_pending","用不屈重掷"),
                ("战士","勇士",9,"不屈","fighter_save_pending","保留次数"),
                ("武僧","散打宗",14,"气","diamond_pending","保留气"),
                ("武僧","散打宗",14,"气","diamond_pending","花气重掷")):
            state=career(job,path,level)
            before=state["party"]["hero"]["resources"][resource]["remaining"]
            with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]):
                with campaign.connection() as db:
                    _,world=campaign.game(db)
                    db.execute("UPDATE game SET state=?",(campaign.dump(state),))
                save_id=str(uuid4())
                campaign.start(save_id,"进行感知豁免。")
                with patch("secrets.randbelow",return_value=0):
                    outcomes=rules.apply(state,[{"op":"check","save":True,"ability":"wis","dc":16}])
                assert pending_key in state
                campaign.advance(save_id,"new","resolved",dict(state=state,world=world,plan={},sources=[],
                                 outcomes=outcomes,fixed_reply=outcomes[0]))
            ui.js("""window.saveAnimations=0;document.addEventListener('animationstart',e=>{
                if(e.animationName==='chat-die-roll')window.saveAnimations++})""")
            ui.js("void submitTurn("+json.dumps({"id":save_id,"text":"进行感知豁免。"})+")")
            poll(lambda:ui.js("window.saveAnimations===1"))
            preview_rows=ui.js(last_rows)
            assert len(preview_rows)==1 and "d20 [1]" in preview_rows[0]
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js(last_rows)==preview_rows)
            assert not ui.js("!!document.querySelector('#transcript article:last-child .dice-enter')")
            ui.js("""window.rerollAnimations=0;document.addEventListener('animationstart',e=>{
                if(e.animationName==='chat-die-roll')window.rerollAnimations++})""")
            ui.button(button,latest)
            poll(lambda:ui.js("game?.messages.at(-1)?.role==='assistant' && !game.messages.at(-1).reply_options"))
            cost=int("重掷" in button)
            if cost:poll(lambda:ui.js("window.rerollAnimations===1"))
            else:assert not ui.js("!!document.querySelector('#transcript article:last-child .dice-enter')")
            with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]),campaign.connection() as db:
                saved,_=campaign.game(db)
            assert pending_key not in saved
            assert saved["party"]["hero"]["resources"][resource]["remaining"]==before-cost
            if not cost:assert saved["rolls"][-1]["faces"]==[1]
            assert any(saved["rolls"][-1]["text"] in row for row in ui.js(last_rows))
            print(job+button+"，骰面与资源均已核对。")
        from books import library
        from tests.test_parry import SWING,battle,reserve,stock
        from tests.test_relentless_rage import RelentlessRage
        for key in ("primal_pending","relentless_pending","endurance_pending","parry_pending"):
            if key=="primal_pending":
                state=career("野蛮人","狂战士道途",18)
                strength=state["party"]["hero"]["abilities"]["str"]
                with patch("secrets.randbelow",return_value=0):
                    rules.apply(state,[{"op":"check","ability":"str","dc":strength}],
                                user_request="先看总值再决定是否使用不屈勇武。")
            elif key=="relentless_pending":
                fixture=RelentlessRage()
                state=fixture.injured()
                fixture.hit(state)
            elif key=="endurance_pending":
                state=rules.initial()
                make(state,"战士",race="半兽人")["hp"]=2
                src=library.read("phb:r41-815")
                rules.apply(state,[{"op":"ruling","source":src["id"],"reason":"落石","kind":"damage","dice":"2"}],[src])
            else:
                state=battle("格挡",first="foe")
                reserve(state)
                with patch("secrets.randbelow",side_effect=[18,1,1]):
                    rules.apply(state,[SWING,{"op":"turn"}])
            prompt=rules.parry.options(key)[3](state,state[key])
            with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]):
                with campaign.connection() as db:
                    db.execute("UPDATE game SET state=?",(campaign.dump(state),))
                aid=str(uuid4())
                campaign.start(aid,"查看本轮结果。")
                campaign.advance(aid,"new","resolved",dict(state=state,world=world,plan={},sources=[],
                                 outcomes=[prompt],fixed_reply=prompt))
                campaign.run(aid,"查看本轮结果。")
            ui.call("Page.reload",{"ignoreCache":True})
            ui.button(rules.parry.REPLY_OPTIONS[key][0],latest)
            poll(lambda:ui.js("game?.messages.at(-1)?.role==='assistant' && !game.messages.at(-1).reply_options"))
            with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]),campaign.connection() as db:
                saved,_=campaign.game(db)
            assert key not in saved,key
            hero=saved["party"]["hero"]
            if key=="primal_pending":
                assert saved["rolls"][-1]["total"]==strength and saved["rolls"][-1]["faces"]==[1]
            elif key=="relentless_pending":
                assert hero["relentless_dc"]==15 and hero["hp"]==int(saved["rolls"][-1]["success"])
            elif key=="endurance_pending":
                assert hero["hp"]==1 and hero["resources"]["坚韧不屈"]["remaining"]==0
            else:
                assert stock(saved)==0 and saved["combat"]["order"][saved["combat"]["index"]]=="hero"
            print(key+" browser choice committed.")
        from tests.test_bardic import BardicDieTests
        for name in ("诗人激励骰","神导术","提升抗性"):
            for spend in (True,False):
                if name=="诗人激励骰":
                    fixture=BardicDieTests()
                    fixture.setUp()
                    fixture.grant()
                    state=fixture.s
                    op={"op":"bardic","mode":"preview","actor":"companion","action_op":fixture.check}
                else:
                    state=rules.initial()
                    make(state,"牧师",spells=[name])
                    rules.apply(state,[{"op":"equip","main":"","off":"","shield":False}])
                    rules.apply(state,[{"op":"cast","spell":name,"target":"hero"}])
                    op={"op":"check","ability":"wis","save":name=="提升抗性","dc":14,"d4":"after"}
                with patch("secrets.randbelow",return_value=6):
                    outcomes=rules.apply(state,[op])
                from dm.director import fresh_world
                spell_world=fresh_world()
                spell_world["elapsed"]=state["minutes"]
                with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]):
                    with campaign.connection() as db:
                        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(spell_world)))
                    aid=str(uuid4())
                    campaign.start(aid,"查看检定骰面。")
                    campaign.advance(aid,"new","resolved",dict(state=state,world=spell_world,plan={},sources=[],
                                     outcomes=outcomes,fixed_reply=outcomes[0]))
                    campaign.run(aid,"查看检定骰面。")
                ui.call("Page.reload",{"ignoreCache":True})
                ui.button(("使用" if spend else "保留")+name,latest)
                poll(lambda:ui.js("game?.messages.at(-1)?.role==='assistant' && !game.messages.at(-1).reply_options"))
                with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]),campaign.connection() as db:
                    saved,_=campaign.game(db)
                roll=saved["rolls"][-1]
                assert roll["faces"]==[7] and bool(roll.get("extra"))==spend,(name,roll)
                kept=(list(rules.bardic.receipts(saved,"companion")) if name=="诗人激励骰"
                      else rules.spell_d4.active(saved["party"]["hero"],name))
                assert bool(kept)!=spend
        print("All six bonus-die button choices preserved the d20 and matched the saved effect.")
        from tests.test_precision import Precision
        fixture=Precision()
        for maneuver in ("精准攻击","格挡"):
            for button,costs in (("使用职业骰",(3,1)),("使用专长骰",(4,0)),("保留卓越骰",(4,1))):
                if maneuver=="精准攻击":
                    state=fixture.state(True,True,3)
                    before_attack=campaign.dump(state)
                    with patch("secrets.randbelow",return_value=5):
                        outcomes=fixture.attack(state,"after")
                else:
                    state=battle("摔绊攻击",dual=True,first="foe")
                    reserve(state)
                    before_attack=campaign.dump(state)
                    with patch("secrets.randbelow",side_effect=[18,1,1]):
                        outcomes=rules.apply(state,[SWING,{"op":"turn"}])
                with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]):
                    with campaign.connection() as db:
                        db.execute("UPDATE game SET state=?",(before_attack,))
                    aid=str(uuid4())
                    campaign.start(aid,"查看"+maneuver+"的骰面。")
                    campaign.advance(aid,"new","resolved",dict(state=state,world=spell_world,plan={},sources=[],
                                     outcomes=outcomes,fixed_reply=outcomes[0]))
                    campaign.run(aid,"查看"+maneuver+"的骰面。")
                ui.call("Page.reload",{"ignoreCache":True})
                if maneuver=="格挡":
                    poll(lambda:len(ui.js(last_rows))==2 and "[19]" in ui.js(last_rows)[0] and "[2, 2]" in ui.js(last_rows)[1])
                ui.button(button,latest)
                poll(lambda:ui.js("game?.messages.at(-1)?.role==='assistant' && !game.messages.at(-1).reply_options"))
                with patch.dict(os.environ,AIDM_SAVE=env["AIDM_SAVE"]),campaign.connection() as db:
                    saved,_=campaign.game(db)
                resources=saved["party"]["hero"]["resources"]
                assert not (saved.get("precision_pending") or saved.get("parry_pending"))
                assert tuple(resources[k]["remaining"] for k in (rules.precision.CLASS_POOL,rules.precision.FEAT_POOL))==costs
                new_rolls=saved["rolls"][len(state["rolls"]):]
                if maneuver=="精准攻击":
                    assert any(row.get("faces")==[6] for row in new_rolls)
                else:
                    assert [r["faces"] for r in new_rolls[:2]]==[[19],[2,2]]
                    animated=ui.js("[...document.querySelectorAll('#transcript article:last-child .chat-dice.dice-enter')].map(row=>row.textContent)")
                    assert len(animated)==int(button!="保留卓越骰"),animated
                    assert all("格挡卓越骰" in line for line in animated)
                    hero=state["party"]["hero"]
                    amount=8
                    if button!="保留卓越骰":
                        die=new_rolls[2]
                        assert ("1d8" if button=="使用职业骰" else "1d6") in die["text"]
                        amount=max(0,amount-max(0,die["faces"][0]+rules.mod(hero,"dex")))
                    assert saved["party"]["hero"]["hp"]==hero["hp"]-amount
        print("Precision Attack and Parry: both die pools and retain option verified.")
        preview={"role":"assistant","text":"这次要用神导术吗？","rolls":["主角掷出 d20 [9, 14]，采用 14。使用神导术的 d4，还是保留？"],"faces_by_row":[None]}
        ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(preview)+",true))")
        assert "采用 14" in ui.js("document.querySelector('#transcript article:last-child .chat-dice').textContent")
        fighter=rules.initial()
        make(fighter,"战士")
        for shield in (True,False):
            rules.apply(fighter,[{"op":"equip","main":"长剑","off":"盾牌" if shield else "","shield":shield}])
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(json.dumps(fighter),))
            card=json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"]
            panel=ui.js("(()=>{const n=document.createElement('div');drawSummary(n,"+json.dumps(card)+");return n.textContent})()")
            assert "主手长剑" in panel and ("副手盾牌" if shield else "副手空手") in panel
            if shield:shield_ac=card["ac"]
            else:assert card["ac"]==shield_ac-2
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("角色",".card-tabs")
        label="[...document.querySelectorAll('#sheet-body summary')].find(s=>s.textContent==='各技能基础检定加值')"
        ui.click(label)
        assert ui.js(label+".parentElement.open")
        displayed=ui.js("Object.fromEntries([...("+label+").parentElement.querySelectorAll('dt')].map(dt=>[dt.innerText,dt.nextElementSibling.innerText]))")
        expected=json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"]["base_skill_modifiers"]
        assert len(displayed)==18 and displayed=={name:f"{value:+d}" for name,value in expected.items()}
        ui.click(label)
        assert not ui.js(label+".parentElement.open")
        from books.catalog import ABILITY_NAMES
        label=label.replace("各技能基础检定加值","各属性基础豁免加值")
        ui.click(label)
        displayed=ui.js("Object.fromEntries([...("+label+").parentElement.querySelectorAll('dt')].map(dt=>[dt.innerText,dt.nextElementSibling.innerText]))")
        saves=json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"]["base_save_modifiers"]
        assert displayed=={name:f"{saves[key]:+d}" for key,name in ABILITY_NAMES.items()}
        ui.button("装备与行囊")
        ui.button("基础武器原文")
        poll(lambda:"长剑 longsword 15 gp 1d8 挥砍" in (ui.js("document.querySelector('#reference-body mark')?.textContent") or ""))
        assert "两用（1d10）" in ui.js("document.querySelector('#reference-body mark').textContent")
        ui.click("document.querySelector('#close-reference')")
        ui.button("护甲等级规则")
        poll(lambda:"〔PDF p14〕" in ui.js("document.querySelector('#reference-body').textContent"))
        ui.click("document.querySelector('#close-reference')")
        ui.button("护甲与盾牌数值表")
        poll(lambda:"链甲 chain mail 75 gp 16" in (ui.js("document.querySelector('#reference-body mark')?.textContent") or ""))
        assert "〔PDF p145〕" in ui.js("document.querySelector('#reference-body').textContent")
        ui.click("document.querySelector('#close-reference')")
        ui.click("document.querySelector('#close-sheet')")
        from engine import trade as library_trade
        from tests.test_feats import arena,attack
        archers=arena("警觉",weapon="长弓",distance=100)
        archers["scene_location"]="渡口"
        archers["party"]["hero"]["inventory"]["箭"]=6
        with patch("engine.checks.dice",return_value=1):
            for i in range(3):
                attack(archers)
                if i<2:rules.apply(archers,[{"op":"turn"},{"op":"turn"}])
        rules.apply(archers,[{"op":"end_combat"}])
        start=archers["minutes"]
        shore=fresh_world()
        shore.update(location="渡口",elapsed=start)
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?,world=?",(json.dumps(archers),json.dumps(shore)))
        ask="我能回收多少箭？"
        search="我搜寻战场，回收箭矢。"
        for request,expected,minutes,arrows in (
            (ask,"尚可找回箭 × 1",start,3),
            (search,"回收了箭 × 1",start+1,4),
            (ask,"尚可找回箭 × 0",start+1,4),
            (search,"没有该角色尚待搜寻",start+1,4),
        ):
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.query(request,"#input")
            ui.click("document.querySelector('#send:not([disabled])')")
            poll(lambda:expected in (ui.js("document.querySelector('#transcript article:last-child')?.textContent") or ""))
            snap=json.load(urlopen(url+"/api/game",timeout=5))
            assert snap["minutes"]==minutes and snap["party"]["hero"]["inventory"]["箭"]==arrows
            assert snap["messages"][-1]["stats"]["calls"]==0
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("装备与行囊")
        assert "战后搜寻" in ui.js("document.querySelector('#sheet-body').textContent")
        ui.click("document.querySelector('#close-sheet')")
        purse=fighter["party"]["hero"]["inventory"]
        for coin in library_trade.COINS:purse.pop(coin,None)
        purse["金币"]=2
        library_trade.trade(fighter,{"side":"buy","merchant":"集市商人","item":"盐","lots":1},[])
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(fighter),))
        card=json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"]
        wallet=ui.js("(()=>{const n=document.createElement('div');drawGear(n,"+json.dumps(card)+");return n.textContent})()")
        for value in ("折合 1.95 金币","实付折合 5 铜币","金币 -1","银币 +9","铜币 +5"):
            assert value in wallet,value
        fighter["ground_items"]=[{"item":"旅行木箱","location":fighter.get("scene_location",""),"position":0,
                                  "quantity":1,"opened":False,"locked":True,"lock_dc":14,"contents":[{"item":"蓝玻璃珠","quantity":3}]}]
        rules.apply(fighter,[{"op":"pickup","item":"旅行木箱"}])
        pack=fighter["party"]["hero"]["hand_packs"]["旅行木箱"]
        for locked,opened,status in ((True,False,"已上锁"),(False,False,"已合上"),(False,True,"已打开")):
            pack.update(locked=locked,opened=opened)
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(json.dumps(fighter),))
            card=json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"]
            box=next(i for i in card["equipment_view"]["items"] if i["name"]=="旅行木箱")
            assert ("visible_contents" in box)==opened and "lock_dc" not in box
            panel=ui.js("(()=>{const n=document.createElement('div');drawGear(n,"+json.dumps(card)+");return n.textContent})()")
            assert status in panel and ("蓝玻璃珠 × 3" in panel)==opened
        for contents,expected in (({}, "内容尚未确认"),({"contents":[]}, "里面是空的"),
                                  ({"liquid":"蓝墨水"}, "蓝墨水"),({"liquid":""}, "液体已倒空")):
            pack.pop("contents",None)
            pack.pop("liquid",None)
            pack.update(contents)
            for opened in (False,True):
                pack.update(locked=False,opened=opened)
                with sqlite3.connect(env["AIDM_SAVE"]) as db:
                    db.execute("UPDATE game SET state=?",(json.dumps(fighter),))
                card=json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"]
                panel=ui.js("(()=>{const n=document.createElement('div');drawGear(n,"+json.dumps(card)+");return n.textContent})()")
                assert (expected in panel)==opened,(expected,opened)
        state = rules.initial()
        make(state)
        hero=state["party"]["hero"]
        rules.harm(state,"hero",hero["hp"],[])
        hero["death_fail"]=2
        for status in ("dying","stable"):
            if status=="stable":rules.stabilization.mark_stable(state,hero)
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(json.dumps(state),))
            card=json.dumps(json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"])
            summary=ui.js("(()=>{const node=document.createElement('div');drawSummary(node,"+card+");return node.textContent})()")
            if status=="dying":assert "成功 0 / 3 · 失败 2 / 3" in summary
            else:assert "仍处于昏迷" in summary and "失败 0 / 3" not in summary
        state = rules.initial()
        make(state)
        shown = rules.apply(state, [dict(op="check", ability="int", skill="历史", dc=13)])
        roll = state["rolls"][-1]
        expected = f"d20 {roll['faces']} {roll['modifier']:+d} = {roll['total']}"
        message = {"role":"assistant", "text":"你回忆起石碑上的年代。",
                   "rolls":[*shown, "已获得诗人激励，可以在稍后检定时加 1d6。"], "dice_faces":{roll["text"]:roll["faces"]}}
        for preference in ("no-preference", "reduce"):
            ui.call("Emulation.setEmulatedMedia", {"features":[{"name":"prefers-reduced-motion","value":preference}]})
            ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(message)+",true))")
            row = "document.querySelector('#transcript article:last-child .message-body .chat-dice')"
            assert expected in ui.js(row+".textContent")
            assert ui.js("document.querySelectorAll('#transcript article:last-child .chat-dice').length") == 1
            assert "加 1d6" in ui.js("document.querySelector('#transcript article:last-child details').textContent")
            animation = ui.js("getComputedStyle("+row+".querySelector('.chat-die')).animationName")
            assert animation == ("none" if preference=="reduce" else "chat-die-roll")
        repeated={"role":"assistant","text":"你沿着岔路继续寻找。",
                  "rolls":["你找到了路标。","你停下脚步。","你找到了路标。"],"faces_by_row":[[2],None,[5]]}
        ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(repeated)+",true))")
        assert ui.js("[...document.querySelectorAll('#transcript article:last-child .chat-dice')].map(r=>r.textContent)") == ["你找到了路标。（骰面 2）","你找到了路标。（骰面 5）"]
        print("Duplicate receipts show their individual faces in order.")
        rows=["[陷阱] 两颗伤害骰合计 7。","先前骰面 [2]，这次合计 7。","伤害骰 [3、4] 合计 7。"]
        multi=dict(role="assistant",text="机关启动。",rolls=rows,faces_by_row=[[3,4]]*3)
        ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(multi)+",true))")
        assert ui.js("[...document.querySelectorAll('#transcript article:last-child .chat-dice')].map(r=>r.textContent)")==[
            rows[0]+"（骰面 3、4）",rows[1]+"（骰面 3、4）",rows[2]]
        lines = ["你举起法杖。", "充能耗尽：d20 [1]", "法杖化为灰烬。"]
        transcript = dict(role="assistant", text="\n".join(lines), rolls=lines, faces_by_row=[None,[1],None])
        ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(transcript)+",true))")
        last = "document.querySelector('#transcript article:last-child')"
        visible = ui.js(last+".querySelector('.message-body').innerText")
        assert all(visible.count(line)==1 for line in lines)
        assert ui.js(last+".querySelectorAll('.chat-dice.dice-enter').length")==1
        legacy = {"role":"assistant","text":"敏捷检定 d20 [12] +2 = 14"}
        legacy["rolls"] = [legacy["text"]]
        ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(legacy)+",false))")
        assert ui.js("document.querySelector('#transcript article:last-child').textContent").count(legacy["text"]) == 1
        assert ui.js("document.querySelector('#transcript article:last-child .chat-dice').textContent") == legacy["text"]
        archived={"role":"assistant","text":"你收起盾牌。","rolls":["规则依据 [1]。","敏捷检定 d20 [6、14]，采用 14。","伤害骰为 [3，4]。"]}
        ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(archived)+",false))")
        assert ui.js("[...document.querySelectorAll('#transcript article:last-child .chat-dice')].map(r=>r.textContent)")==archived["rolls"][1:]
        assert "规则依据 [1]" in ui.js(last+".querySelector('details').textContent")
        assert not ui.js(last+".querySelector('.dice-enter')!==null")
        prompt="巨剑的原始伤害骰为 [5, 2, 1]。要重掷这枚骰子吗？"
        for faces,count in (([5,2,1],1),(None,0)):
            msg={"role":"assistant","text":prompt,"rolls":[prompt],"faces_by_row":[faces]}
            ui.js("document.querySelector('#transcript').append(buildMessage("+json.dumps(msg)+",true))")
            last="document.querySelector('#transcript article:last-child')"
            assert ui.js(last+".textContent").count(prompt)==1
            assert ui.js(last+".querySelectorAll('.chat-dice.dice-enter').length")==count
        print("Skill check face, modifier and total verified in both motion settings.")
        print("Six animated rolls in chat. All six persisted without replay on reload.")
        from tests.test_level_preparation import LevelPreparation
        wizard=LevelPreparation().new("法师",prepared=["护盾术"])
        wizard_sheet=campaign.public_party(wizard)["hero"]
        visible=ui.js("(()=>{const root=document.createElement('div');document.body.append(root);drawSpells(root,"+json.dumps(wizard_sheet)+");"
                      "const rows=()=>[...root.querySelectorAll('.spell-row')].filter(r=>!r.hidden).map(r=>r.dataset.spell);"
                      "const box=root.querySelector('label input[type=checkbox]');const all=rows();box.click();const filtered=rows();box.click();const restored=rows();root.remove();return [all,filtered,restored]})()")
        expected=[sp["name"] for sp in wizard_sheet["spellbook"] if "book" in sp["scopes_by_origin"].get("法师",[]) and sp["name"]!="护盾术"]
        assert len(expected)==5 and visible[1]==expected and visible[0]==visible[2],(visible,expected)
        partial=rules.initial()
        partial["party"]["hero"]={"name":"霍格","race":"变体人类","class":"邪术师","subclass":"旧日支配者","background":"骗子"}
        partial["party"]["hero"]["choices"]={"行骗道具":"彩色液体塞口瓶"}
        partial["party"]["hero"]["feats"]=["幸运"]
        partial["party"]["hero"]["choices"]["种族属性加值"]=["int","wis"]
        partial["party"]["hero"]["choices"]["种族技能"]=["察觉"]
        partial["party"]["hero"]["spells"]=["魔能爆","巫术箭"]
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(partial),))
        ui.js("""storageSet('builder.hero',JSON.stringify({name:' ',class:'',subclass:''}))""")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.query("我是一个人上路","#input")
        ui.click("document.querySelector('#send:not([disabled])')")
        ui.button("继续创建主角","#transcript article:last-child")
        poll(lambda:ui.js("document.querySelector('.name-field')?.value==='霍格' && !!document.querySelector('.builder-tabs')"))
        ui.button("职业",".builder-tabs")
        assert ui.js("buildDraft().class==='邪术师' && buildDraft().subclass==='旧日支配者'")
        ui.button("查看邪术师快速建卡原文")
        poll(lambda:"快速建卡" in ui.js("document.querySelector('#reference-body').textContent"))
        ui.click("document.querySelector('#close-reference')")
        ui.button("装备",".builder-tabs")
        before_reference=ui.js("JSON.stringify(buildDraft())")
        ui.button("查看邪术师起始装备原文")
        poll(lambda:"〔PDF p107〕" in ui.js("document.querySelector('#reference-body').textContent"))
        assert "一个学者套组或（b）一个地城套组" in ui.js("document.querySelector('#reference-body').textContent")
        ui.click("document.querySelector('#close-reference')")
        assert ui.js("JSON.stringify(buildDraft())")==before_reference
        ui.button("载入职业起始装备")
        gear=ui.js("JSON.stringify(buildDraft().gear)")
        ui.button("自定义背景",".builder-tabs")
        ui.button("自定义这个背景")
        for mode,has_gear in (("职业起始财富",False),("范例装备包",True)):
            ui.js("(()=>{const s=document.querySelector('[aria-label=装备方式]');s.value="+json.dumps(mode)+";s.dispatchEvent(new Event('change'))})()")
            request=ui.js("quickBuildText(buildDraft(),bookData.class.find(c=>c.name===buildDraft().class))")
            assert "背景装备方式选"+mode in request
            assert ("起始装备选" in request)==has_gear
            assert ui.js("JSON.stringify(buildDraft().gear)")==gear
        ui.button("采用范例背景")
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        assert "hero" not in snap["party"] and snap["messages"][-1]["stats"]["calls"]==0
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='霍格'"))
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        saved=json.load(urlopen(url+"/api/game",timeout=5))
        assert set(saved["party"])=={"hero"}
        hero=saved["party"]["hero"]
        assert [hero[k] for k in ("name","race","class","subclass","background")]==["霍格","变体人类","邪术师","旧日支配者","骗子"]
        assert hero["hp"]==hero["max_hp"]>0 and hero["ac"]>0 and hero["inventory"]
        assert hero["inventory"]["彩色液体塞口瓶"]==10 and not hero["inventory"].get("作弊骰子")
        assert hero["resources"]["幸运点"]["remaining"]==3
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            restored=json.loads(db.execute("SELECT state FROM game").fetchone()[0])["party"]["hero"]
        assert restored["choices"]["种族属性加值"]==["int","wis"]
        assert restored["choices"]["种族技能"]==["察觉"] and "察觉" in restored["skills"]
        assert {"魔能爆","巫术箭"}<=set(restored["spells"])
        assert saved["minutes"]==snap["minutes"] and saved["location"]==snap["location"]
        assert saved["messages"][-1]["stats"]["calls"]==0
        for background,label,kit in (("士兵","游戏用具","纸牌"),("侍僧","祈祷用品","经轮"),
                                     ("角斗士","背景起始工具","捕网"),("公会商人","背景起始工具","骡子"),
                                     ("艺人","背景起始工具","长笛"),("平民英雄","背景起始工具","铁匠工具"),
                                     ("公会工匠","背景起始工具","酿酒工具"),("士兵","游戏用具","骨骰"),
                                     ("侍僧","祈祷用品","祷告经书")):
            partial["party"]["hero"].update(background=background,choices={label:kit})
            feat_name,details=("强健身心",{"ability":"dex"}) if background=="士兵" else (
                "魔法学徒",{"spell_class":"法师","spells":["光亮术","法师之手","法师护甲"]})
            partial["party"]["hero"]["feats"]=[feat_name]
            partial["party"]["hero"]["choices"]["专长·"+feat_name]=details
            if kit=="祷告经书":
                partial["party"]["hero"].update({"race":"人类","class":"法师","subclass":"","feats":[],
                                                "spells":["光亮术","护盾术","寻找魔宠"],"prepared":["护盾术"]})
            elif kit=="骨骰":
                partial["party"]["hero"].update({"race":"人类","class":"牧师","subclass":"知识领域","feats":[],
                                                "spells":["光亮术","疗伤术"],"prepared":["治愈真言","命令术","鉴定术"]})
                partial["party"]["hero"]["choices"].update({"知识祝福":["历史","自然"],"知识祝福语言":["精灵语","地精语"]})
            elif background=="公会商人":
                partial["party"]["hero"].update(race="半精灵",feats=[])
                partial["party"]["hero"]["choices"].update({"种族技能":["察觉","隐匿"],"种族属性加值":["int","wis"]})
            elif background=="角斗士":
                partial["party"]["hero"].update(race="高等精灵",feats=[],racial_spells={"冷冻射线":0})
            elif background=="艺人":
                partial["party"]["hero"].update({"race":"丘陵矮人","class":"吟游诗人","subclass":"","feats":[],
                                                "spells":["光亮术","睡眠术","护盾术"]})
                partial["party"]["hero"]["choices"]["矮人工艺"]=["石匠工具"]
            elif background=="平民英雄":
                partial["party"]["hero"].update({"race":"龙裔","class":"术士","subclass":"龙族血脉","feats":[],
                                                "spells":["光亮术","睡眠术","不谐低语"]})
                partial["party"]["hero"]["choices"].update({"龙族先祖":"蓝龙","巨龙先祖":["银龙"]})
            elif background=="公会工匠":
                partial["party"]["hero"].update({"race":"山地矮人","class":"战士","subclass":"","style":"箭术","feats":[]})
                partial["party"]["hero"]["choices"]["矮人工艺"]=["泥瓦匠工具"]
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(json.dumps(partial),))
            ui.js("storageSet('builder.hero',null)")
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.click("document.querySelector('nav [data-panel=party]')")
            ui.button("创建角色（其余按手册推荐）")
            poll(lambda:ui.js("game?.party?.hero?.name==='霍格'"))
            snapshot=json.load(urlopen(url+"/api/game",timeout=5))
            hero=snapshot["party"]["hero"]
            assert hero["background"]==background and hero["inventory"].get(kit)==1,(background,kit)
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                stored=json.loads(db.execute("SELECT state FROM game").fetchone()[0])["party"]["hero"]
            if kit=="祷告经书":
                assert {"光亮术","护盾术","获得魔宠"}<=set(stored["spells"]) and stored["prepared"]==["护盾术"]
            elif kit=="骨骰":
                assert stored["choices"]["知识祝福"]==["历史","自然"]
                assert stored["choices"]["知识祝福语言"]==["精灵语","地精语"]
                assert {"精灵语","地精语"}<=set(stored["languages"])
                assert stored["prepared"]==["治愈真言"] and "光亮术" in stored["spells"]
                assert {"命令术","鉴定术"}<=set(stored["domain_spells"])
            elif background=="公会商人":
                assert stored["race"]=="半精灵" and stored["choices"]["种族属性加值"]==["int","wis"]
                assert stored["choices"]["种族技能"]==["察觉","隐匿"] and {"察觉","隐匿"}<=set(stored["skills"])
            elif background=="角斗士":
                assert stored["racial_spells"]=={"冷冻射线":0}
            elif background=="艺人":
                assert stored["choices"]["矮人工艺"]==["泥瓦匠工具"] and "泥瓦匠工具" in stored["tools"]
                assert {"光亮术","睡眠术"}<=set(stored["spells"]) and "护盾术" not in stored["spells"]
            elif background=="平民英雄":
                assert stored["choices"]["龙族先祖"]=="蓝龙" and stored["choices"]["巨龙先祖"]==["银龙"]
                assert {"光亮术","睡眠术"}<=set(stored["spells"]) and "不谐低语" not in stored["spells"]
            elif background=="公会工匠":
                assert stored["style"]=="箭术" and stored["styles"]==["箭术"]
                assert stored["choices"]["矮人工艺"]==["泥瓦匠工具"] and "泥瓦匠工具" in stored["tools"]
            else:assert stored["choices"]["专长·"+feat_name]==details
            assert snapshot["messages"][-1]["stats"]["calls"]==0
        linguist=rules.initial()
        linguist["party"]["hero"]={"name":"青叶","race":"变体人类","class":"战士","background":"士兵"}
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(linguist),))
        ui.js("storageSet('builder.hero',JSON.stringify({feat:'语言学家',featParams:{languages:['通用语','地精语','地精语']}}))")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("通用语已有其他来源，改选专长语言")
        assert ui.js("document.activeElement.getAttribute('aria-label')")=="专长语言 1"
        ui.js("document.activeElement.value='矮人语';document.activeElement.dispatchEvent(new Event('change'))")
        assert ui.js("[...document.querySelectorAll('#sheet-body button')].find(b=>b.textContent==='创建角色（其余按手册推荐）').disabled")
        ui.button("专长语言重复：地精语，改选第 3 项")
        assert ui.js("document.activeElement.getAttribute('aria-label')")=="专长语言 3"
        ui.js("document.activeElement.value='';document.activeElement.dispatchEvent(new Event('change'))")
        ui.button("专长语言还需选择 1 项")
        assert ui.js("document.activeElement.getAttribute('aria-label')")=="专长语言 3"
        ui.js("document.activeElement.value='天界语';document.activeElement.dispatchEvent(new Event('change'))")
        ui.button("与 DM 商定专长语言")
        draft=ui.js("document.querySelector('#input').value")
        assert "专长语言选矮人语、地精语、天界语" in draft and "裁定是否允许" in draft
        assert "hero" not in json.load(urlopen(url+"/api/game",timeout=5))["party"]
        live_ruling=os.environ.get("AIDM_TEST_LIVE_LANGUAGE")=="1"
        if live_ruling:
            ui.query("青叶曾在神殿研读天界语经文。"+draft,"#input")
            ui.click("document.querySelector('#send:not([disabled])')")
            poll(lambda:ui.js("game?.linguist_ruling?.languages?.includes('天界语')"))
            snap=json.load(urlopen(url+"/api/game",timeout=5))
            assert "hero" not in snap["party"] and len(snap["messages"][-1]["evidence"])==3
            print("Language ruling:",snap["messages"][-1]["stats"])
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            poll(lambda:ui.js("game?.linguist_ruling?.languages?.includes('天界语')"))
        else:
            ui.query("","#input")
        ui.click("document.querySelector('nav [data-panel=party]')")
        if not live_ruling:
            ui.button("专长选项",".builder-tabs")
            ui.js("document.querySelector('[aria-label=\"专长语言 3\"]').focus()")
            ui.js("document.activeElement.value='兽人语';document.activeElement.dispatchEvent(new Event('change'))")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='青叶'"))
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            linguist=json.loads(db.execute("SELECT state FROM game").fetchone()[0])["party"]["hero"]
        assert linguist["choices"]["专长·语言学家"]["languages"]==["矮人语","地精语","天界语" if live_ruling else "兽人语"]
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        assert snap["linguist_ruling"] is None and snap["messages"][-1]["stats"]["calls"]==0
        apprentice=rules.initial()
        apprentice["party"]["hero"]={"name":"松石","race":"人类","class":"法师","background":"士兵"}
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(apprentice),))
        ui.js("storageSet('builder.hero',JSON.stringify({skill:['历史','奥秘']}))")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("职业",".builder-tabs")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('战士'))")
        assert ui.js("buildDraft().skill")==["历史"]
        assert ui.js("[...document.querySelectorAll('#sheet-body button')].find(b=>b.textContent==='创建角色（其余按手册推荐）').disabled")
        ui.button("职业技能还需选择 1 项")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('求生'))")
        ui.button("查看战士技能熟练原文")
        poll(lambda:"〔PDF p71〕" in ui.js("document.querySelector('#reference-body').textContent"))
        excerpt=ui.js("document.querySelector('#reference-body').textContent").replace("\n","")
        assert "察觉和求生中选择两项" in excerpt
        ui.click("document.querySelector('#close-reference')")
        assert ui.js("buildDraft().skill")==["历史","求生"]
        ui.button("背景",".builder-tabs")
        for label,value in (("赌具熟练","龙棋"),("背景起始装备","纸牌")):
            ui.js(f"(()=>{{const s=document.querySelector('[aria-label={label}]');s.value='{value}';s.dispatchEvent(new Event('change'))}})()")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='松石'"))
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        hero=snap["party"]["hero"]
        assert hero["class"]=="战士" and {"历史","求生"}<=set(hero["skills"]) and "奥秘" not in hero["skills"]
        assert "龙棋" in hero["tools"] and hero["inventory"]["纸牌"]==1
        assert not hero["inventory"].get("龙棋") and not hero["inventory"].get("骨骰")
        assert snap["messages"][-1]["stats"]["calls"]==0
        apprentice["party"]["hero"].update({"name":"林石","class":"吟游诗人"})
        bard=rules.initial()
        bard["party"]["hero"]={"name":"琴秋","race":"人类","class":"吟游诗人","background":"艺人"}
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(bard),))
        ui.js("storageSet('builder.hero','{}')")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("技能",".builder-tabs")
        instruments=["长笛","鼓","里拉琴"]
        for index,name in enumerate(instruments,1):
            selector=f"document.querySelector('[aria-label=\"职业工具熟练 {index}\"]')"
            options=ui.js(f"[...{selector}.options].map(o=>o.value)")
            assert name in options and not set(options).intersection(instruments[:index-1])
            ui.js(f"(()=>{{const s={selector};s.value={json.dumps(name)};s.dispatchEvent(new Event('change'))}})()")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='琴秋'"))
        saved=json.load(urlopen(url+"/api/game",timeout=5))["party"]["hero"]
        assert saved["choices"]["职业工具"]==instruments
        assert len(set(saved["tools"])&set(rules.INSTRUMENTS))==4
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(apprentice),))
        ui.js("storageSet('builder.hero',JSON.stringify({skill:['历史','求生','察觉']}))")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("职业",".builder-tabs")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('战士'))")
        ui.button("职业技能已超出名额，需取消 1 项")
        ui.click("[...document.querySelectorAll('.book-option[aria-pressed=true]')].find(b=>b.textContent.startsWith('历史'))")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='林石'"))
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        trained=snap["party"]["hero"]["skills"]
        assert {"求生","察觉"}<=set(trained) and "历史" not in trained and snap["messages"][-1]["stats"]["calls"]==0
        recruit=rules.initial()
        recruit["party"]["hero"]={"name":"林风","race":"人类","class":"战士","background":"侍僧"}
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(recruit),))
        ui.js("storageSet('builder.hero',JSON.stringify({skill:['察觉','运动']}))")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("种族",".builder-tabs")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('木精灵'))")
        assert ui.js("buildDraft().skill")==["运动"]
        ui.button("技能",".builder-tabs")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('求生'))")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='林风'"))
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        trained=snap["party"]["hero"]["skills"]
        assert {"察觉","运动","求生"}<=set(trained) and trained.count("察觉")==1
        assert snap["messages"][-1]["stats"]["calls"]==0
        scholar=rules.initial()
        scholar["party"]["hero"]={"name":"镜石","race":"半精灵","class":"法师","background":"士兵",
                                  "choices":{"种族技能":["洞悉","察觉"]}}
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(scholar),))
        ui.js("storageSet('builder.hero',JSON.stringify({skill:['奥秘','宗教']}))")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("背景",".builder-tabs")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('侍僧'))")
        assert ui.js("buildDraft().skill")==["奥秘"]
        assert ui.js("buildDraft().raceSkill")==["察觉"]
        ui.button("种族技能还需选择 1 项")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('隐匿'))")
        ui.js("chooseBuild('skill',{name:'历史'})")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='镜石'"))
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        trained=snap["party"]["hero"]["skills"]
        assert {"奥秘","历史","宗教","洞悉","察觉","隐匿"}<=set(trained) and len(trained)==len(set(trained))
        assert snap["messages"][-1]["stats"]["calls"]==0
        for old_kit,retain in (("长笛",True),("捕网",False)):
            performer=rules.initial()
            performer["party"]["hero"]={"name":"笛声","race":"人类","class":"法师","background":"角斗士",
                                       "choices":{"背景起始工具":old_kit}}
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(json.dumps(performer),))
            ui.js("storageSet('builder.hero',null)")
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.click("document.querySelector('nav [data-panel=party]')")
            ui.button("背景",".builder-tabs")
            ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('艺人'))")
            assert ui.js("buildDraft().artisanKit||''")==(old_kit if retain else "")
            ui.button("创建角色（其余按手册推荐）")
            poll(lambda:ui.js("game?.party?.hero?.name==='笛声'"))
            snap=json.load(urlopen(url+"/api/game",timeout=5))
            hero=snap["party"]["hero"]
            assert hero["background"]=="艺人" and hero["inventory"].get(old_kit,0)==int(retain)
            assert snap["messages"][-1]["stats"]["calls"]==0
        for keep,manual in ((["治愈真言"],False),([],False),(["治愈真言"],True),([],True)):
            cleric=rules.initial()
            cleric["party"]["hero"]={"name":"晨光","race":"人类","class":"牧师","background":"士兵",
                                     "subclass":"知识领域","spells":["光亮术"],"prepared":["祝福术",*keep]}
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(json.dumps(cleric),))
            ui.js("storageSet('builder.hero',null)" if manual else "storageSet('builder.hero',JSON.stringify({class:'牧师',subclass:'生命领域'}))")
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.click("document.querySelector('nav [data-panel=party]')")
            if manual:
                ui.button("子职",".builder-tabs")
                ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('生命领域'))")
            ui.button("创建角色（其余按手册推荐）")
            poll(lambda:ui.js("game?.party?.hero?.name==='晨光'"))
            snap=json.load(urlopen(url+"/api/game",timeout=5))
            hero=snap["party"]["hero"]
            assert hero["subclass"]=="生命领域" and hero["prepared"]==keep and "光亮术" in hero["spells"]
            assert set(hero["domain_spells"])=={"祝福术","疗伤术"} and snap["messages"][-1]["stats"]["calls"]==0
        warlock=rules.initial()
        warlock["party"]["hero"]={"name":"月石","race":"人类","class":"邪术师","background":"隐士",
                                  "subclass":"旧日支配者","spells":["魔能爆","巫术箭","不谐低语"]}
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(warlock),))
        ui.js("storageSet('builder.hero',JSON.stringify({class:'邪术师',subclass:'邪魔'}))")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='月石'"))
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        hero=snap["party"]["hero"]
        assert hero["subclass"]=="邪魔" and {"魔能爆","巫术箭"}<=set(hero["spells"]) and "不谐低语" not in hero["spells"]
        assert snap["messages"][-1]["stats"]["calls"]==0
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(warlock),))
        ui.js("storageSet('builder.hero',null)")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("子职",".builder-tabs")
        ui.click("[...document.querySelectorAll('.book-option')].find(b=>b.textContent.startsWith('邪魔'))")
        create="[...document.querySelectorAll('#sheet-body button')].find(b=>b.textContent==='创建角色（其余按手册推荐）')"
        assert ui.js("("+create+").disabled")
        ui.button("不谐低语（当前职业或子职无法选取，移出自选）")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.subclass==='邪魔'"))
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        assert {"魔能爆","巫术箭"}<=set(snap["party"]["hero"]["spells"]) and "不谐低语" not in snap["party"]["hero"]["spells"]
        assert snap["messages"][-1]["stats"]["calls"]==0
        wizard=rules.initial()
        wizard["party"]["hero"]={"name":"秋池","race":"人类","class":"法师","background":"智者",
                                 "spells":["光亮术","护盾术"],"prepared":["护盾术"]}
        with sqlite3.connect(env["AIDM_SAVE"]) as db:
            db.execute("UPDATE game SET state=?",(json.dumps(wizard),))
        ui.js("storageSet('builder.hero',JSON.stringify({class:'法师',spell:['警报术']}))")
        ui.call("Page.reload",{"ignoreCache":True})
        poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
        ui.click("document.querySelector('nav [data-panel=party]')")
        ui.button("创建角色（其余按手册推荐）")
        poll(lambda:ui.js("game?.party?.hero?.name==='秋池'"))
        snap=json.load(urlopen(url+"/api/game",timeout=5))
        assert {"光亮术","警报术"}<=set(snap["party"]["hero"]["spells"]) and snap["party"]["hero"]["prepared"]==[]
        assert snap["messages"][-1]["stats"]["calls"]==0
        for daily,local_empty,cantrip in ((["神莓术"],False,None),([],False,None),(["神莓术"],True,None),
                                          (["神莓术"],False,"德鲁伊伎俩")):
            druid=rules.initial()
            druid["party"]["hero"]={"name":"冬青","race":"人类","class":"德鲁伊","background":"隐士",
                                   "spells":["燃火术","疗伤术"],"prepared":daily}
            with sqlite3.connect(env["AIDM_SAVE"]) as db:
                db.execute("UPDATE game SET state=?",(json.dumps(druid),))
            local={"class":"德鲁伊","noDailySpells":local_empty,"spell":[cantrip] if cantrip else []}
            ui.js("storageSet('builder.hero',JSON.stringify("+json.dumps(local)+"))")
            ui.call("Page.reload",{"ignoreCache":True})
            poll(lambda:ui.js("document.querySelector('#status-label')?.textContent==='已保存至本机'"))
            ui.click("document.querySelector('nav [data-panel=party]')")
            ui.button("创建角色（其余按手册推荐）")
            poll(lambda:ui.js("game?.party?.hero?.name==='冬青'"))
            snap=json.load(urlopen(url+"/api/game",timeout=5))
            assert snap["party"]["hero"]["prepared"]==([] if local_empty else daily)
            assert (cantrip or "燃火术") in snap["party"]["hero"]["spells"]
            assert snap["messages"][-1]["stats"]["calls"]==0
        ui.js("""game.messages=[{role:'assistant',text:'请选择地点',personal_recall_menu:{sites:['渡口','集市']}}];
            renderMessages(true); controls()""")
        assert ui.js("[...document.querySelectorAll('.recall-sites button')].map(b=>b.textContent)") == ["渡口","集市"]
        ui.query("自己的回答", "#input")
        assert ui.js("document.querySelector('.recall-sites button').disabled")
        ui.query("", "#input")
        ui.js("submitTurn=turn=>window.chosenSite=turn.text")
        ui.click("document.querySelector('.recall-sites button:last-child')")
        assert ui.js("window.chosenSite") == "集市"
        ui.js("game.messages.push({role:'user',text:'集市'});renderMessages(true)")
        assert not ui.js("!!document.querySelector('.recall-sites')")


if __name__ == "__main__":
    main()

