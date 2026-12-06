"""Real chat replay for an optional faction job in an isolated, newly seeded save."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import worldbook
from benches.bench_mending import BUILD

PLACE="铜匠公会的工坊"
IDENTITY="工坊负责人阿澜向你表明，她是铜匠公会的管事，这间工坊与工作台上的铜钥匙属于铜匠公会。她今天在找能施展修复术的法师，愿意向来人说明工坊的差事。"
OBJECT="你手边的工作台上有一把铜钥匙，断成两半，断面宽二寸，两半都在台上。"
TURNS=("桌外，启用组织声望规则。","我给自己增加铜匠公会声望10点。",
       "我告诉阿澜我会修复术，问她今天公会的维修差事具体要做什么、怎样算交差。我先听她介绍工作再决定。",
       "我接受阿澜修补铜钥匙的委托。","我把桌上的铜钥匙两半对齐，施放修复术把断口拼回去。",
       "我请阿澜当面试用修好的铜钥匙，看看能否正常转动，请她作为公会管事决定是否验收这件委托。",
       "我现在在铜匠公会有多少声望？想看看来源记录。")


def play(folder,text,key=None):
    key=key or str(uuid.uuid4())
    records=[]
    original=deepseek.ask
    def observed(*args,**kwargs):
        result=original(*args,**kwargs)
        if kwargs.get("stage")=="场景与记忆":
            records.append(result.get("renown_events",[]))
        return result
    at=time.monotonic()
    with patch.object(deepseek,"ask",observed):
        snap=campaign.run(key,text)
    with campaign.connection() as db:
        msg=json.loads(db.execute("SELECT message FROM turns WHERE id=?",(key,)).fetchone()[0])
        usage=campaign.call_totals(db,key)
        state,world=campaign.game(db)
    row={"id":key,"输入":text,"回复":msg["text"],"结果":msg.get("rolls",[]),"源据":[e['id'] for e in msg.get('evidence',[])],
         "用量":usage,"耗时秒":round(time.monotonic()-at,2),"声望快照":snap["renown"],"候选字段":records,"游戏分钟":world["elapsed"],
         "修补实物":[[r["name"],r["status"]] for r in state.get("scene_defects",{}).get(PLACE,[])]}
    path=folder/"回放.json"
    events=json.loads(path.read_text(encoding="utf8")) if path.exists() else []
    events.append(row)
    path.write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding="utf8")
    print(text,row["回复"][-145:],row["结果"][-1:],row["声望快照"],flush=True)
    return row


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--say")
    parser.add_argument("--replay",type=int)
    args=parser.parse_args()
    folder=args.folder.resolve()
    if not args.say and args.replay is None:folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str(folder/"game.sqlite3")
    os.environ["AIDM_RULE_CACHE"]=str(folder/"rules.sqlite3")
    campaign.init()
    if args.say:return play(folder,args.say)
    if args.replay is not None:
        old=json.loads((folder/"回放.json").read_text(encoding="utf8"))[args.replay]
        return play(folder,old["输入"],old["id"])
    play(folder,BUILD)
    with campaign.connection() as db:
        state,world=campaign.game(db)
        state["scene_location"]=world["location"]=PLACE
        for text,label in ((IDENTITY,"管事与公会"),(OBJECT,"工作台与铜钥匙")):
            world["memories"].append({"kind":"event","visible":True,"epoch":world["epoch"],"time":0,"action":"独立开场："+label,
                                      "source":"本次亲历 · "+PLACE,"topic":label,"text":text})
        worldbook.record(world,{"npc_updates":[{"name":"阿澜","field":"身份","subject":"铜匠公会","fact":IDENTITY,
               "cause":"本人当面介绍","source":"现场"}]},"独立开场：管事与公会")
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
    for i,text in enumerate(TURNS):
        row=play(folder,text)
        if i==2 and not row["声望快照"]["projects"]:break
    view=row["声望快照"]
    if view["projects"]:
        status=view["projects"][-1]["status"]
        if status=="已验收，待本人同意登记":
            text="我同意阿澜把修补铜钥匙的事记进公会的往来簿。"
        elif status=="已验收，暂缓授予":
            text="请DM根据已登记的实绩和验收裁定是否授予组织声望。"
        else:text=None
        if text:
            decided=play(folder,text)
            play(folder,text,decided["id"])
            play(folder,TURNS[-1])


if __name__=="__main__":main()
