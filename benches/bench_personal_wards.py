"""Benchmark supported level-one spell actions from an empty disposable campaign."""
import argparse
import json
import os
from pathlib import Path
from time import monotonic
from uuid import uuid4

from dm import campaign


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str((folder/"campaign.sqlite3").resolve())
    campaign.init()
    rows=[]
    def act(query,tid=None):
        turn=tid or str(uuid4())
        started=monotonic()
        snapshot=campaign.run(turn,query)
        message=snapshot["messages"][-1]
        hero=snapshot["party"]["hero"]
        rows.append({"request":query,"turn":turn,"reply":message["text"],"proof":[h["id"] for h in message["evidence"]],
                     "stats":message["stats"],"ms":round((monotonic()-started)*1000),"ac":hero["ac"],"temp_hp":hero.get("temp_hp",0),
                     "slots":hero["slots"],"minutes":snapshot["minutes"]})
        (folder/"回放.json").write_text(json.dumps(rows,indent=2,ensure_ascii=False),encoding="utf-8")
        return rows[-1]
    created=act("请为主角「南星」建卡：种族为人类，职业为法师，背景为智者。今日准备选法师护甲、虚假生命。法术书一环法术选法师护甲、虚假生命。其余按手册快速建卡。")
    ward=act("我给自己施放法师护甲。")
    assert ward["ac"]==created["ac"]+3 and ward["slots"][0]==created["slots"][0]-1 and "phb:r256-973" in ward["proof"],ward
    replay=act(ward["request"],ward["turn"])
    assert all(replay[k]==ward[k] for k in ("ac","slots","minutes"))
    false_life=act("我用一环法术位施放虚假生命。")
    assert 5<=false_life["temp_hp"]<=8 and false_life["slots"][0]==ward["slots"][0]-1
    refused=act("我用一环法术位施放虚假生命。")
    assert all(refused[k]==false_life[k] for k in ("temp_hp","slots","minutes"))
    ended=act("我用一个动作解散自己身上的法师护甲。")
    assert ended["ac"]==created["ac"] and ended["temp_hp"]==false_life["temp_hp"] and ended["slots"]==false_life["slots"]
    assert all(row["stats"]["calls"]==0 for row in rows)
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    data=run(p.parse_args().folder)
    print([(r["ac"],r["slots"],r["ms"]) for r in data])
