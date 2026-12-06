"""One new SQLite game, a trained fighter, then a real unreplaced attack d20."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

from dm import campaign
from engine import rules
from engine import rules_precision as p

BUILD="请为主角「青槊」建卡：种族为变体人类，职业为战士，背景为士兵。首级专长选战技专家。专长战技选精准攻击、格挡。保留以上自选，其余按手册快速建卡。"
SWING="我用长剑攻击训练地精，先看攻击骰，再决定是否使用精准攻击。"


def run(save):
    if save.exists():raise ValueError("回放需要新文件名。")
    os.environ["AIDM_SAVE"]=str(save.resolve())
    campaign.init()
    log=[]
    def say(request,action=None):
        action=action or str(uuid.uuid4());start=time.monotonic()
        snap=campaign.run(action,request)
        with campaign.connection() as db:
            s,_=campaign.game(db);c=s["party"]["hero"];foe=s["enemies"].get("g",{})
            latest=snap["messages"][-1]
            log.append({"action":action,"request":request,"reply":latest["text"],"ms":round((time.monotonic()-start)*1000),
                        "stat":campaign.call_totals(db,action),"sources":[e["id"] for e in latest["evidence"]],
                        "d20":(s.get("precision_pending") or {}).get("face"),"feat_remaining":c["resources"][p.FEAT_POOL]["remaining"],
                        "target_hp":foe.get("hp"),"hero_actions":s["combat"].get("budgets",{}).get("hero",{}).get("action"),"rolls":s["rolls"][-4:]})
        return action
    say(BUILD)
    with campaign.connection() as db:
        s,w=campaign.game(db);s["scene_location"]=w["location"]="练剑场"
        rules.apply(s,[{"op":"spawn","id":"g","name":"训练地精","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=(20,1)):
            rules.apply(s,[{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":5}}])
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    preview=say(SWING)
    say(SWING,preview)
    decide=say("使用卓越骰。")
    say("使用卓越骰。",decide)
    assert log[1]["d20"]==log[2]["d20"] and log[1]["feat_remaining"]==1 and log[1]["target_hp"]==7
    assert log[3]["feat_remaining"]==log[4]["feat_remaining"]==0 and log[3]["hero_actions"]==0
    attack=next(r for r in log[3]["rolls"] if any("精准攻击" in tag for tag,_ in r.get("extra",[])))
    assert attack["faces"]==[log[1]["d20"]]
    return {"save":str(save.resolve()),"fixture":"已建一级战士后，夹具加入怪物手册地精并固定双方先攻；武器攻击、卓越骰、如命中时的伤害均由正常引擎随机。","log":log}


if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("save",type=Path);a.add_argument("report",type=Path);args=a.parse_args()
    result=run(args.save)
    args.report.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print(result["log"][1]["reply"],result["log"][3]["reply"])
