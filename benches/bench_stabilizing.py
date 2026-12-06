"""Two fresh ASGI processes, one disposable SQLite and a normal public chat."""
import argparse
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from benches.bench_alarm import host
from dm import campaign
from engine import rules as r
from engine import rules_stabilizing as aid


PLACE = "林间驿站的空房"


def run(folder,online):
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str(folder/"game.sqlite3")
    campaign.init()
    started=time.monotonic()
    report={"方法":"两次独立启动 ASGI，普通聊天经 POST /api/turn，公开角色卡经 GET /api/game。"
            "两人由聊天建卡。夹具登记伤者在驿站高台上，水平相隔3尺、高差4尺，实际相距5尺。主角空出持锤手并领到一个医疗包。"
            "夹具用规则引擎实际结算致昏和两次来自环境的再次受伤。复苏用既有稳定计时调用世界时钟。",
            "地点":PLACE,"库":os.environ["AIDM_SAVE"],"来源":[aid.SPELL,aid.STABLE,aid.DEATH,aid.KIT,aid.HEALER,aid.MONSTERS],
            "普通聊天":[],"夹具事件":[],"结果":{}}
    def write():
        report["耗时秒"]=round(time.monotonic()-started,2)
        (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    def ask(client,q,key=None):
        key=key or str(uuid4())
        start=time.monotonic()
        response=client.post("/api/turn",json={"id":key,"text":q},timeout=300)
        with campaign.connection() as db:
            state,world=campaign.game(db)
            elapsed=round((time.monotonic()-start)*1000)
            row={"输入":q,"ID":key,"HTTP":response.status_code,"时长毫秒":elapsed,"用量":campaign.call_totals(db,key),
                 "世界分钟":world["elapsed"],"引擎分钟":state["minutes"],"骰账条数":len(state["rolls"])}
            patient=state["party"].get("companion")
            if patient:
                row["同伴"]={k:patient.get(k) for k in ("name","hp","max_hp","status","death_fail","death_success","wakes_at")}
        if response.is_success:
            message=response.json()["messages"][-1]
            row.update(回复=message["text"],依据=[v["id"] for v in message["evidence"]])
        else:row["错误"]=response.text
        report["普通聊天"].append(row)
        write()
        return row

    def event(kind):
        with campaign.connection() as db:
            state,world=campaign.game(db)
            patient=r.actor(state,"companion")
            receipts=[]
            if kind=="开场伤势":
                assert aid.NAME in r.actor(state,"hero")["spells"]
                state["scene_location"]=world["location"]=PLACE
                state["scene_positions"]={PLACE:{"hero":0,"companion":[3,0,4]}}
                receipts+=r.apply(state,[{"op":"equip","main":""},{"op":"item","item":"医疗包","quantity":1,
                               "reason":"独立夹具中，驿站值班员已当面交付一个完整医疗包"}])
                patient=r.actor(state,"companion")
                r.harm(state,"companion",patient["hp"],receipts)
            elif kind=="等候自然恢复":
                wait=round(patient["wakes_at"]-state["minutes"],2)
                r.clock(state,wait)
                world["elapsed"]=round(world["elapsed"]+wait,2)
                receipts.append(f"按已写入的自然恢复时点经过{wait}分钟。")
            else:
                r.harm(state,"companion",max(1,patient["hp"]),receipts)
            witness="两人仍在房内，只有他们两人，手臂可以触及。"+" ".join(receipts)
            world["memories"].append({"kind":"event","topic":kind,"text":witness,"source":"本次亲历 · "+PLACE,
                                      "visible":True,"epoch":world["epoch"],"time":world["elapsed"]})
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        report["夹具事件"].append({"名":kind,"结算":receipts})
        write()
    with host() as client:
        ask(client,"请为主角「银杉」建卡：种族为人类，职业为牧师，背景为侍僧。职业戏法选维生术、神导术、圣火术。其余按手册快速建卡。")
        ask(client,"请为同伴「砾石」建卡：种族为人类，职业为战士，背景为士兵。其余按手册快速建卡。")
        event("开场伤势")
        first=ask(client,"我给砾石施放维生术。")
        assert first["同伴"]["status"]=="stable" and first["同伴"]["hp"]==0 and aid.SPELL in first["依据"]
        repeat=ask(client,first["输入"],first["ID"])
        report["结果"]["同ID重放"]=all(repeat[k]==first[k] for k in ("同伴","世界分钟","骰账条数","回复","用量"))
        assert report["结果"]["同ID重放"]
    with host() as client:
        sheet=client.get("/api/game").raise_for_status().json()["party"]["companion"]
        report["结果"]["重启后公开角色卡"]={k:sheet[k] for k in ("name","hp","max_hp","status")}
        after=ask(client,"砾石现在稳定了吗？")
        assert after["同伴"]==first["同伴"] and "昏迷" in after["回复"]
        event("稳定后再次受伤")
        kit=ask(client,"我用医疗包为砾石急救。")
        assert kit["同伴"]["status"]=="stable" and kit["同伴"]["hp"]==0 and aid.KIT in kit["依据"]
        with campaign.connection() as db:
            state,_=campaign.game(db)
            assert r.actor(state,"hero")["inventory"]["医疗包（剩余9次）"]==1
        report["结果"]["医疗包剩余次数"]=9
        event("等候自然恢复")
        wake=ask(client,"砾石现在苏醒了吗？")
        assert (wake["同伴"]["hp"],wake["同伴"]["status"])==(1,"alive")
        if online:
            event("苏醒后又一次受伤")
            free=ask(client,"我蹲到砾石身旁，空着的手轻触他的肩膀，低声念出维生术。想留心看看他呼吸的变化，先不挪动他。")
            report["结果"]["自由措辞确认"]=(free["HTTP"]==200 and free["用量"]["calls"]>0 and
                free["同伴"]["status"]=="stable" and free["同伴"]["hp"]==0 and aid.SPELL in free["依据"])
            assert report["结果"]["自由措辞确认"], free
        report["结果"]["完成"]=True
        # Duplicate request totals refer to the same stored call log.
        unique={row["ID"]:row["用量"] for row in report["普通聊天"]}
        report["模型总用量"]={k:sum(v[k] for v in unique.values()) for k in next(iter(unique.values()))}
        write()
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("--online",action="store_true")
    args=p.parse_args()
    result=run(args.folder,args.online)
    print(result["结果"],result["模型总用量"])
