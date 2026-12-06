"""Play a Goodberry casting, sharing, meal and expiration in an isolated normal chat."""
import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from dm import campaign
from engine import rules as r
from engine import rules_goodberry as b

PLACE="树屋的饭桌旁"


def setup():
    s=r.initial();s["scene_location"]=PLACE
    r.apply(s,[{"op":"create","class":"德鲁伊","race":"人类","name":"落星","background":"隐士","spells":[b.NAME]},
               {"op":"create","actor":"companion","class":"战士","race":"人类","name":"榆青","background":"士兵"},
               {"op":"equip","main":"","off":"","shield":False}])
    s["scene_positions"]={PLACE:{"hero":0,"companion":5}}
    r.actor(s,"companion")["hp"]-=3
    return s


def snapshot(s):
    return {"分钟":s["minutes"],"人物":{k:{"名":c["name"],"HP":c["hp"],"槽":c["slots"],
        "有效":c["inventory"].get(b.ITEM,0),"失效":c["inventory"].get(b.STALE,0),"批次":c.get("goodberry_batches",[]),
        "饭水":c.get("nutrition",{}),"口粮":c["inventory"].get("口粮",0)}
        for k,c in s["party"].items()}}


def run(folder,implicit=False):
    folder.mkdir(parents=True,exist_ok=False);os.environ["AIDM_SAVE"]=str(folder/"campaign.sqlite3")
    campaign.init();s=setup()
    with campaign.connection() as db:
        _,w=campaign.game(db);w["location"]=PLACE
        w["memories"].append({"kind":"event","topic":"树屋中的两人","text":"落星与榆青在自己的树屋内，隔着五尺，榆青说愿意接过落星给的神莓，等落星示意再自己吃。这里可以安心等候。","source":"独立实际验证场景","visible":True,"epoch":0,"time":0})
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    rows=[]
    cases=[("施法","我用德鲁伊法器施放一环神莓术，这次只创造六枚神莓，全部收进我的行囊。"),
           ("转赠","我从自己的行囊里取出两枚神莓，递给身旁的榆青，让她先收好。"),
           ("食用","我示意榆青现在花一个动作亲自吃下她手里的一枚神莓。她留好另一枚。"),
           ("失效","我们留在树屋安全等候整整24小时，看各自行囊里剩下的神莓是否已失效。只推进这段时间。")]
    if implicit:
        cases[1]=("转赠","我从刚收好的那六枚里取出两颗，递给身旁的榆青，让她先收好。")
        cases[2]=("食用","我示意榆青现在花一个动作自己吃下其中一枚，把另一枚留好。")
    for name,query in cases:
        tid=str(uuid4());before=snapshot(s);m={};error=""
        try:
            m=campaign.run(tid,query)["messages"][-1]
            campaign.run(tid,query)
        except Exception as exc:error=str(exc)
        with campaign.connection() as db:s,_=campaign.game(db);stats=campaign.call_totals(db,tid)
        after=snapshot(s);a,c=after["人物"]["hero"],after["人物"]["companion"];oldc=before["人物"]["companion"]
        counts=(a["有效"],c["有效"])
        if name=="施法":ok=counts==(6,0) and sum(a["槽"])==sum(before["人物"]["hero"]["槽"])-1 and len(a["批次"])==1
        elif name=="转赠":ok=counts==(4,2) and a["批次"][0]["id"]==c["批次"][0]["id"]
        elif name=="食用":ok=counts==(4,1) and c["HP"]==oldc["HP"]+1 and c["饭水"]["days"]["0"]["water"]==0 and a["口粮"]==before["人物"]["hero"]["口粮"]
        else:ok=counts==(0,0) and (a["失效"],c["失效"])==(4,1) and round(after["分钟"]-before["分钟"],2)==1440
        rows.append({"阶段":name,"输入":query,"回合ID":tid,"之前":before,"之后":after,"叙述":m.get("text"),
                     "原文依据":m.get("evidence",[]),"结算":m.get("rolls",[]),"调用":stats,"错误":error,"通过":bool(ok and not error)})
        (folder/"receipts.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        print(name,rows[-1]["通过"],stats,error,flush=True)
        if not rows[-1]["通过"]:break
    return len(rows)==4 and all(row["通过"] for row in rows)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("--implicit",action="store_true");args=p.parse_args()
    raise SystemExit(0 if run(args.folder.resolve(),args.implicit) else 1)
