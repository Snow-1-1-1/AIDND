"""Public campaign chat, fresh SQLite, real maneuver attack/save/damage dice."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

from dm import campaign
from engine import rules as r
from engine import rules_maneuvers as m
from tests.test_build import raise_level

BUILD="请为主角「石柳」建卡：种族为变体人类，职业为战士，背景为士兵。首级专长选战技专家。专长战技选摔绊攻击、灵巧步法。保留以上自选，其余按手册快速建卡。"
TRIP="我用长剑攻击练习食人魔，命中就用摔绊攻击，消耗专长骰，以力量计算战技豁免。"
DISTRACT="我用长剑对练习食人魔使出扰乱打击，使用职业骰。"


def run(path):
    if path.exists():raise ValueError("回放需要新的独立存档文件。")
    path.parent.mkdir(parents=True,exist_ok=True)
    os.environ["AIDM_SAVE"]=str(path.resolve());campaign.init()
    log=[]
    def say(text,aid=None):
        aid=aid or str(uuid.uuid4());then=time.perf_counter();snapshot=campaign.run(aid,text)
        with campaign.connection() as db:
            state,_=campaign.game(db);c=state["party"]["hero"];foe=state["enemies"].get("foe",{})
            row={"id":aid,"request":text,"reply":snapshot["messages"][-1]["text"],
                 "sources":[h["id"] for h in snapshot["messages"][-1]["evidence"]],
                 "feat":c["resources"][r.precision.FEAT_POOL]["remaining"],
                 "class":c["resources"].get(r.precision.CLASS_POOL,{}).get("remaining"),
                 "hp":foe.get("hp"),"conditions":sorted(r.effects.effect_names(foe)),"rows":len(state["rolls"]),
                 "profile":{"level":c["level"],"feats":c["feats"],"subclass":c["subclass"],"choices":c["choices"]},
                 "calls":campaign.call_totals(db,aid),"milliseconds":round((time.perf_counter()-then)*1000)}
            log.append(row)
        return row
    say(BUILD)
    with campaign.connection() as db:
        s,w=campaign.game(db);s["scene_location"]=w["location"]="木栅训练场"
        raise_level(s);raise_level(s,subclass="战斗大师",choices={"战技":[m.DISTRACT,m.PUSH,m.MENACE]})
        r.apply(s,[{"op":"spawn","id":"foe","name":"练习食人魔","monster":"食人魔"}])
        with patch("engine.checks.dice",side_effect=(20,1)):r.apply(s,[{"op":"start_combat","actors":["hero","foe"],"positions":{"hero":0,"foe":5}}])
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    def next_round():
        with campaign.connection() as db:
            s,_=campaign.game(db)
            r.apply(s,[{"op":"turn"}])
            if "倒地" in r.effects.effect_names(s["enemies"]["foe"]):r.apply(s,[{"op":"stand","actor":"foe"}])
            r.apply(s,[{"op":"turn"}])
            db.execute("UPDATE game SET state=?",(campaign.dump(s),))
    for i in range(10):
        if i:next_round()
        row=say(TRIP)
        assert "phb:p74" in row["sources"] and row["calls"]["calls"]==0,row
        if row["feat"]==0:break
    assert row["feat"]==0 and row["class"]==4 and row["hp"]<59,row
    retry=say(TRIP,row["id"])
    assert all(row[k]==retry[k] for k in ("hp","feat","class","conditions","rows","reply"))
    for _ in range(10):
        next_round()
        row=say(DISTRACT)
        if row["class"]==3:break
    assert row["class"]==3 and m.DISTRACT in row["conditions"],row
    with campaign.connection() as db:
        s,w=campaign.game(db)
        assert m.DISTRACT in r.effects.effect_names(s["enemies"]["foe"])
        return {"save":str(path.resolve()),"entry":"campaign.run / SQLite重新连接",
                "fixture":"自然语言建卡后，隔离演练使用正常升级操作到三级战斗大师；怪物源为食人魔，固定双方先攻。练习敌手在轮到自己时有需要即起身并让过回合。玩家所有攻击、卓越骰、目标豁免及伤害均由正常随机引擎掷出。",
                "scene":w["location"],"messages":log,"rolls":s["rolls"]}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("save",type=Path);p.add_argument("report",type=Path);args=p.parse_args()
    result=run(args.save)
    args.report.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print("普通聊天回放",len(result["messages"]),"条；真实骰据",len(result["rolls"]),"条。")
