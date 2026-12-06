"""Play Sleep and its wake action through the normal chat in a fresh independent save."""
import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from dm import campaign
from engine import rules as r
from engine import rules_sleep as sleep


PLACE="谷地的演练草坪"


def setup():
    s=r.initial()
    s["scene_location"]=PLACE
    r.apply(s,[{"op":"create","class":"吟游诗人","race":"半精灵","background":"艺人","name":"灰弦",
                "spells":["睡眠术","疗伤术","不谐低语","妖火"]},
               {"op":"create","actor":"companion","class":"战士","race":"人类","background":"士兵","name":"长风"},
               {"op":"equip","main":"","off":"","shield":False},
               {"op":"spawn","id":"guest","monster":"地精","name":"阿鼓"},
               {"op":"spawn","id":"witness","monster":"地精","name":"小鼓"}])
    r.actor(s,"companion")["hp"]=3
    r.actor(s,"guest")["hp"]=2
    s["scene_positions"]={PLACE:{"hero":0,"companion":5,"guest":20,"witness":21}}
    return s


def snapshot(s):
    return {"分钟":s["minutes"],"法术位":r.actor(s,"hero")["slots"],"专注":r.actor(s,"hero")["concentration"],
            "生物":{key:{"名字":u["name"],"位置":sleep.position(s,key),"HP":u["hp"],"沉睡":sleep.sleeping(u),
                        "状态":sorted(r.conditions.all_names(u)),"效果":[f for f in u["effects"] if sleep.is_sleep(f)]}
                    for key,u in r.effects.all_units(s).items()}}


def run(folder,resume=False):
    folder.mkdir(parents=True,exist_ok=resume)
    os.environ["AIDM_SAVE"]=str(folder/"campaign.sqlite3")
    report=folder/"receipts.json"
    if resume:
        history=json.loads(report.read_text(encoding="utf8"))
        with campaign.connection() as db:s,_=campaign.game(db)
    else:
        history=[]
        campaign.init()
        s=setup()
        with campaign.connection() as db:
            _,w=campaign.game(db);w["location"]=PLACE
            w["memories"].append({"kind":"event","topic":"自愿的睡眠术演练","text":"开阔平地，只有灰弦和三名清醒且同意参与的志愿者。半精灵灰弦的脚下是起点；同伴长风站在五尺处，地精客人阿鼓在二十尺处，小鼓在二十一尺处。两名地精都是友好的客人。大家说好演练后只须轻摇长风，阿鼓则等法术到期。","source":"独立验证场景","visible":True,"epoch":0,"time":0})
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    cases=[("施法","我拿起鲁特琴作为施法法器，对我自己脚下这一点施放一环睡眠术。周围的同伴和两位地精客人都同意演练。我停下来看谁睡着。",{"companion","guest"}),
           ("摇醒","我留在原地，伸手轻轻摇醒五尺内的长风。我只摇他的肩膀，不动阿鼓。",{"guest"}),
           ("到期","我在原地安静等整整一分钟，等阿鼓自己醒来。",set())]
    for stage,query,expected in cases:
        previous=next((row for row in history if row["阶段"]==stage),None)
        if previous and previous["通过"]:continue
        if previous:history.remove(previous)
        tid=previous["回合"] if previous else str(uuid4())
        before=previous["之前"] if previous else snapshot(s);error="";m={}
        try:m=campaign.run(tid,query)["messages"][-1]
        except Exception as exc:error=str(exc)
        with campaign.connection() as db:
            s,_=campaign.game(db);stats=campaign.call_totals(db,tid)
        after=snapshot(s);actual={k for k,c in after["生物"].items() if c["沉睡"]}
        pool=[z for z in s["rolls"] if z.get("spell_sleep_pool")]
        passed=(not error and actual==expected and len(pool)==1 and len(pool[0]["faces"])==5
                and (stage=="到期" or any(h["id"]==sleep.REF for h in m.get("evidence",[])))
                and (sum(before["法术位"])-sum(after["法术位"])==int(stage=="施法"))
                and (stage not in ("摇醒","到期") or "仍倒在原地" in m.get("text","")))
        history.append({"阶段":stage,"输入":query,"回合":tid,"之前":before,"之后":after,"池":pool,"叙述":m.get("text"),
                        "原文依据":m.get("evidence",[]),"调用":stats,"错误":error,"通过":passed})
        if previous:history[-1]["上次未完成"]={"错误":previous["错误"],"当时累计调用":previous["调用"]}
        report.write_text(json.dumps(history,ensure_ascii=False,indent=2),encoding="utf8")
        print(stage,stats,passed,error,flush=True)
        if not passed:break
    return len(history)==3 and all(row["通过"] for row in history)


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("folder",type=Path);parser.add_argument("--resume",action="store_true")
    args=parser.parse_args()
    raise SystemExit(0 if run(args.folder.resolve(),args.resume) else 1)
