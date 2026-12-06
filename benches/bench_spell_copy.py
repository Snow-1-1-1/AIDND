"""Play through two real transcription attempts from identified, pre-owned sources."""
import argparse
import json
import os
from pathlib import Path
from time import monotonic
from uuid import uuid4

from dm import campaign
from dm import director
from engine import rules


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str((folder/"campaign.sqlite3").resolve())
    campaign.init()
    state=rules.initial()
    rules.apply(state,[{"op":"create","name":"闻溪","class":"法师","race":"人类","background":"智者"}])
    hero=state["party"]["hero"]
    hero["inventory"].update({"金币":100,"易容术卷轴":1,"导师法术书（警报术、鉴定术）":1})
    place="图书馆的抄写室"
    with campaign.connection() as db:
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump({**director.fresh_world(),"location":place})))
    rows=[]
    def turn(line,key=None):
        key=key or str(uuid4());start=monotonic()
        snap=campaign.run(key,line);elapsed=round((monotonic()-start)*1000)
        card=snap["party"]["hero"];msg=snap["messages"][-1]
        result={"输入":line,"回合编号":key,"回复":msg["text"],"来源":[e["id"] for e in msg["evidence"]],
                "用量":msg["stats"],"端到端毫秒":elapsed,"世界分钟":snap["minutes"],"金币":card["inventory"]["金币"],
                "卷轴":card["inventory"].get("易容术卷轴",0),"原本":card["inventory"]["导师法术书（警报术、鉴定术）"],
                "抄录记录":card.get("transcriptions",[]),"准备":card["prepared"],"法术书":card["spells"]}
        rows.append(result)
        return result
    estimate=turn("如果我把易容术卷轴抄进法术书需要多久、多少钱？失败了卷轴还在吗？")
    assert estimate["世界分钟"]==0 and estimate["金币"]==100 and estimate["卷轴"]==1 and "DC 11" in estimate["回复"]
    first=turn("我把易容术卷轴上的易容术抄进自己的法术书。")
    again=turn(first["输入"],first["回合编号"])
    assert first["抄录记录"]==again["抄录记录"] and first["金币"]==again["金币"]==50
    outcome=first["抄录记录"][0]["success"]
    assert (("易容术" in first["法术书"])==outcome and first["卷轴"]==0 and first["世界分钟"]==120)
    book=turn("我把导师法术书（警报术、鉴定术）中的警报术抄入法术书。")
    assert book["金币"]==0 and book["世界分钟"]==240 and "警报术" in book["法术书"] and book["原本"]==1
    refused=turn("我把导师法术书（警报术、鉴定术）中的鉴定术抄入法术书。")
    assert "钱袋不足" in refused["回复"] and refused["抄录记录"]==book["抄录记录"] and refused["世界分钟"]==240
    assert all(row["准备"]==hero["prepared"] and row["用量"]["calls"]==0 for row in rows)
    (folder/"回放.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    for turn in run(parser.parse_args().folder):print(turn["回复"],turn["端到端毫秒"])
