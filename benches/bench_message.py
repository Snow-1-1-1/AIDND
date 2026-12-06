"""Repeat the ordinary HTTP playtest on a fresh isolated SQLite file."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from benches.bench_alarm import host


def run(folder):
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    store=folder/"table.sqlite3"
    os.environ["AIDM_SAVE"]=str(store)
    from dm import campaign
    from dm import director
    from engine import rules as r
    from engine import rules_message as m
    from dm import party_witnesses
    campaign.init()
    begin=time.perf_counter()
    rows=[]
    report={"来源":m.REF,"物理页":259,"入口":"POST /api/turn，两个全新服务进程共用此隔离 SQLite",
            "夹具":"自然聊天创建两名角色。随后仅布置码头测距环境（0/60/15尺），巡哨按实际地精数据块生成。",
            "数据库":str(store),"回合":rows}
    def save():
        (folder/"result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    def ask(client,text,key=None):
        key=key or str(uuid4())
        start=time.perf_counter()
        res=client.post("/api/turn",json={"id":key,"text":text},timeout=140)
        row={"id":key,"input":text,"http":res.status_code,"wall_ms":round((time.perf_counter()-start)*1000)}
        if res.is_error:
            row["detail"]=res.text;rows.append(row);save();res.raise_for_status()
        view=res.json();reply=view["messages"][-1]
        row.update(reply=reply["text"],outcomes=reply["rolls"],stats=reply["stats"],sources=[a["id"] for a in reply["evidence"]],
                   minutes=view["minutes"],slots=view["party"].get("hero",{}).get("slots"))
        rows.append(row);save()
        return row
    with host() as client:
        ask(client,"请为主角「山茶」建卡：种族为人类，职业为法师，背景为智者。职业戏法选传讯术、光亮术、法师之手。其余按手册快速建卡。")
        ask(client,"请为同伴「柏叶」建卡：种族为人类，职业为战士，背景为士兵。其余按手册快速建卡。")
        with campaign.connection() as db:
            s,w=campaign.game(db)
            assert m.NAME in s["party"]["hero"]["spells"]
            w["location"]=s["scene_location"]="渡口木栈道"
            r.apply(s,[{"op":"spawn","id":"scout","monster":"地精","name":"巡哨"}])
            s["scene_positions"]={w["location"]:{"hero":0,"companion":60,"scout":15}}
            db.execute("UPDATE game SET state=?,world=? WHERE id=1",(campaign.dump(s),campaign.dump(w)))
        sent=ask(client,"我指向柏叶，施放传讯术，低声说：“看旗绳的结，别叫醒巡哨。”")
        assert m.REF in sent["sources"] and "旗绳" in sent["reply"] and sent["minutes"]==.1
        duplicate=ask(client,sent["input"],sent["id"])
        assert duplicate["minutes"]==sent["minutes"]
    with host() as client:
        view=client.get("/api/game").raise_for_status().json()
        assert view["minutes"]==.1
        with campaign.connection() as db:
            s,w=campaign.game(db);history=campaign.messages(db,w["epoch"]);t=s["message_threads"][0]
            assert len(s["message_threads"])==1 and t["delivered"] and not t["answered"]
            assert "旗绳" in party_witnesses.dialogue(history,s,"companion")[-1]["text"]
            assert "旗绳" not in json.dumps(director.compact_dialogue(history),ensure_ascii=False)
            assert not m.account(s,t,"scout","cast") and "旗绳" not in json.dumps(view["notebook"],ensure_ascii=False)
            assert t["material"] in s["party"]["hero"]["inventory"]
            report["重开时核实"]={"私语数":len(s["message_threads"]),"主角/同伴得知":True,"旁观巡哨得知":False,"公开笔记含私语":False,
                             "共用导演对话含私语":False,"回复前重载":True,"实际材料":t["material"],"材料消耗件数":0}
        answer=ask(client,"我等柏叶自愿选择是否用传讯术给我回话。")
        recalled=ask(client,"我回想上次传讯记录。")
        assert "旗绳" in recalled["reply"]
        with campaign.connection() as db:
            s,w=campaign.game(db);t=s["message_threads"][0]
            assert t["answered"] or t.get("closed")
            assert all(s["party"][k]["xp"]==0 for k in ("hero","companion"))
            report["收信人选择"]="自愿回应" if t["answered"] else "选择保持沉默"
            report["听见回话的第三人"]=bool(m.account(s,t,"scout","reply")) if t["answered"] else False
            assert not report["听见回话的第三人"]
        assert answer["stats"]["calls"]==1 and answer["minutes"]==recalled["minutes"]==.1
    actual={v["id"]:v for v in rows}.values()
    report["实耗"]={k:sum(x["stats"].get(k,0) or 0 for x in actual) for k in ("calls","input_tokens","output_tokens","api_ms")}
    report["耗时秒"]=round(time.perf_counter()-begin,2)
    report["数据库SHA256"]=hashlib.sha256(store.read_bytes()).hexdigest()
    report["原始档案目录"]=str(folder.relative_to(Path(__file__).resolve().parents[1]))
    report["边界"]="墙体与回合顺序另由 test_message_spell 在正常 rules.apply 入口检验。此次 HTTP 接收人是队友，夹具未编写答复内容。"
    report["pass"]=True
    save()
    print(folder/"result.json")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    run(parser.parse_args().folder)
