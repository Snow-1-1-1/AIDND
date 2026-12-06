"""Exercise the public chat turn entry point in a disposable, book-legal level-three scenario."""
import argparse
import json
import os
import time
import uuid
from pathlib import Path

from dm import campaign
from engine import rules


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str((folder/"campaign.sqlite3").resolve())
    campaign.init()
    rows=[]
    def act(text):
        turn=str(uuid.uuid4());start=time.monotonic()
        snapshot=campaign.run(turn,text)
        message=snapshot["messages"][-1]
        with campaign.connection() as db:
            s,w=campaign.game(db)
            row={"输入":text,"回复":message["text"],"毫秒":round(1000*(time.monotonic()-start)),
                 "统计":message["stats"],"条文":[e["id"] for e in message["evidence"]],
                 "位置":rules.web.position(s,"hero"),"区域":rules.silence.context(s,w["location"]),
                 "状态":sorted(rules.conditions.all_names(s["party"]["hero"])),"法术位":s["party"]["hero"]["slots"]}
        rows.append(row)
        (folder/"回放.json").write_text(json.dumps(rows,indent=2,ensure_ascii=False),encoding="utf8")
        return row
    act("请为主角「归声」建卡：种族为人类，职业为牧师，背景为侍僧。其余按手册快速建卡。")
    with campaign.connection() as db:
        s,w=campaign.game(db);here="钟匠的练习长廊"
        for xp in (300,900):
            s["party"]["hero"]["xp"]=xp
            rules.apply(s,[{"op":"level"}])
        rules.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":["沉默术","疗伤术"]},
                       {"op":"equip","main":"","off":""}])
        s["scene_location"]=w["location"]=here
        s["scene_positions"]={here:{"hero":0}}
        w["elapsed"]=s["minutes"]
        w["memories"].append({"kind":"event","visible":True,"epoch":w["epoch"],"source":"本次亲历 · "+here,
            "time":w["elapsed"],"action":"场景夹具","topic":"练习用的通道","text":"你站在一条平直空旷的石廊起点，从脚下往前四十尺通畅可走，通道尽头有一排空木架。"})
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    first=act("我以自己为中心，用一个二环法术位施放沉默术。")
    assert "耳聋" in first["状态"] and rules.silence.REF in first["条文"]
    silent=act("我原地拍手，只听自己能不能听见掌声。")
    assert "没有掌声" in silent["回复"]
    creative=act("我留在原地，用靴跟轻敲石地，把指尖按在旁边的地面上。请描述这个试验中我能听见什么、能用手感受到什么。")
    assert "耳聋" in creative["状态"] and rules.silence.REF in creative["条文"]
    assert "听不见" in creative["回复"] and "手指" in creative["回复"] and "地面" in creative["回复"]
    assert creative["统计"]["calls"]==1
    walk=act("我向前走30尺。")
    assert walk["位置"]==30 and "耳聋" not in walk["状态"] and walk["区域"][0]["固定源点"]==[0,0,0]
    audible=act("我原地拍手，只听自己能不能听见掌声。")
    assert "听见了自己的掌声" in audible["回复"]
    end=act("我结束对沉默术的专注。")
    assert not end["区域"]
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path)
    print(f"{len(run(p.parse_args().folder))} 个隔离存档聊天回合。")
