"""Exercise finding a mentor, training and pausing through the normal chat entry."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

from dm import campaign
from dm import director
from dm import deepseek
from engine import trade as library_trade
from engine import rules
from engine import rules_downtime as work


def main(output,seed=False,replay=None):
    if output.exists():raise ValueError("请选择新的报告路径。")
    rows=[]
    folder=output.resolve().parent/(output.stem+"-save")
    folder.mkdir(parents=True,exist_ok=False)
    save=folder/"town.sqlite3"
    with patch.dict(os.environ,AIDM_SAVE=str(save)):
        campaign.init()
        state=rules.initial()
        rules.apply(state,[{"op":"create","class":"战士","race":"人类","background":"公会工匠","name":"迟杉","tools":{"工艺":["铁匠工具"]}}])
        world={**director.fresh_world(),"location":"河湾镇 · 公会会馆","route":"支线"}
        if seed:
            line="兹拉说：“我愿意教你地精语，每天一金币。”"
            work.record_offers(state,{"observations":line,"location":world["location"],"work_offers":[
                {"kind":"teacher","name":"兹拉","subject":"地精语","witness":line}]},{"当前主角视角编号":0})
        if replay:
            previous=json.loads(replay.read_text(encoding="utf-8-sig"))
            index=next(i for i,r in enumerate(previous) if r["opportunities"])
            original=previous[index];at=original["minutes"]
            state["minutes"]=world["elapsed"]=at
            witness=original["opportunities"][0]
            work.record_offers(state,{"observations":original["reply"],"location":original["place"],"work_offers":[
                {k:witness[k] for k in ("kind","name","subject","witness")}]},{"当前主角视角编号":0,"输入":original["request"],"当前地点":original["place"],
                    "近期对话":[{"role":"assistant","text":r["reply"]} for r in previous[:index]]})
            world["memories"].append({"kind":"event","topic":"本人约定的授课日期","text":original["reply"],"source":"真实历史场景 "+original["turn"],"epoch":0,"time":at,"visible":True})
        with campaign.connection() as db:
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
        def prompt(text):
            start=time.monotonic();action=str(uuid.uuid4());error=""
            corrections=[];scenes=[]
            send=deepseek.ask
            def measured(system,payload,**options):
                if isinstance(payload,dict):
                    for key in ("引擎上次提示","修正要求","修正提示"):
                        if payload.get(key):corrections.append(payload[key])
                result=send(system,payload,**options)
                if options.get("stage")=="场景与记忆":
                    scenes.append({k:result.get(k) for k in ("observations","work_offers")})
                return result
            try:
                with patch.object(deepseek,"ask",side_effect=measured):
                    msg=campaign.run(action,text)["messages"][-1]
            except Exception as exc:
                error=str(exc);msg={}
            with campaign.connection() as db:
                s,w=campaign.game(db);c=s["party"]["hero"];stats=campaign.call_totals(db,action)
                stages=[dict(r) for r in db.execute("SELECT stage,input,output,ms FROM api_calls WHERE turn_id=?",(action,))]
                phase=db.execute("SELECT stage FROM turns WHERE id=?",(action,)).fetchone()
            row={"turn":action,"stage":phase[0] if phase else "","save":str(save),"request":text,"reply":msg.get("text"),"receipt":msg.get("rolls",[]),"engine_minutes":s["minutes"],"minutes":w["elapsed"],"place":w["location"],"progress":work.sheet(c),
                 "opportunities":s.get("downtime_offers",[]),"wallet_cp":sum(c["inventory"].get(k,0)*v for k,v in library_trade.COINS.items()),
                 "languages":c["languages"],"evidence":[h["id"] for h in msg.get("evidence",[])],"stats":stats,"stages":stages,
                 "wall_ms":round((time.monotonic()-start)*1000),"error":error,"corrections":corrections}
            if scenes:row["draft_scenes"]=scenes
            if seed:row["fixture"]="开场已由兹拉当面明确应允教地精语"
            if replay:row["fixture"]="从真实回合 "+original["turn"]+" 重演当面授课约定；未重演寻师过程。"
            rows.append(row)
            output.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
            print(len(rows),row["minutes"],row["wallet_cp"],len(row["opportunities"]),stats["calls"],error,flush=True)
            if error:raise RuntimeError(error)
            return row
        intro={"opportunities":state.get("downtime_offers",[]),"wallet_cp":1500,"minutes":state["minutes"],"progress":[]} if seed or replay else prompt("我在会馆里找一位会地精语的导师。我向愿意教新人的老师打个招呼，问他怎么称呼、能否按每天一金币教我地精语。今天只谈条件，还不上课。")
        if not intro["opportunities"]:
            intro=prompt("我认真回答老师：我愿意从第一课的八小时开始练，一天一付。我先与老师谈妥在这里教我地精语的约定，听他的答复，然后由我决定什么时候开始。现在不上课。")
        if not intro["opportunities"]:
            intro=prompt("我愿意跟老师练习地精语和文字，按日付费。我请老师直接告诉我，愿意教我地精语吗？若愿意，我们把老师的名字、课程名和一日学费记清楚，明早再来上课。")
        if not intro["opportunities"]:raise ValueError("本次交谈尚无可用导师约定，已保留原话。")
        offer=next(o for o in intro["opportunities"] if o["subject"]=="地精语" and o["kind"]=="teacher")
        teacher=offer["name"]
        training=f"我留下来跟{teacher}学习地精语，今天先认真练八小时，付一天学费。"
        start= intro["minutes"]
        if offer.get("not_before",0)>intro["minutes"]:
            attempt=prompt(training)
            assert all(attempt[k]==intro[k] for k in ("progress","wallet_cp")) and intro["minutes"]<=attempt["minutes"]<offer["not_before"]
            start=offer["not_before"]
            if start==(attempt["minutes"]//1440+1)*1440:
                training=f"我等到明早，再跟{teacher}学习地精语八小时，付一天学费。"
            else:
                gap=start-attempt["minutes"]
                waited=prompt(f"我在会馆附近等待整整{gap:g}分钟，再回来赴约。只跳过这段时间，这一轮先不上课，不交费。")
                assert waited["minutes"]==start and waited["wallet_cp"]==intro["wallet_cp"] and waited["progress"]==intro["progress"]
        trained=prompt(training)
        assert trained["progress"] and "1/250 " in trained["progress"][0]["detail"] and trained["wallet_cp"]==intro["wallet_cp"]-100
        assert trained["minutes"]==start+480 and "地精语" not in trained["languages"] and work.TRAIN in trained["evidence"]
        paused=prompt("我先暂停课程。查一下我的地精语训练进度和已交的学费。")
        assert paused["progress"]==trained["progress"] and paused["minutes"]==trained["minutes"] and paused["wallet_cp"]==trained["wallet_cp"]


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("output",type=Path)
    fixture=p.add_mutually_exclusive_group();fixture.add_argument("--known-teacher",action="store_true");fixture.add_argument("--replay-appointment",type=Path)
    args=p.parse_args()
    main(args.output,args.known_teacher,args.replay_appointment)
