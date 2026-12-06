"""Replay character creation and two opposite breath directions in a fresh encounter save."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid
from unittest.mock import patch

from dm import campaign
from engine import rules


def run(output):
    save=output.with_suffix(".sqlite3").resolve()
    if output.exists() or save.exists():raise SystemExit("请为本次实玩指定一个新的报告文件。")
    rows=[]
    def turn(text):
        start=time.monotonic()
        response=campaign.run(str(uuid.uuid4()),text)
        msg=response["messages"][-1]
        with campaign.connection() as db:
            state,_=campaign.game(db)
        cards={k:{"name":v["name"],"hp":v["hp"]} for k,v in rules.effects.all_units(state).items()}
        rows.append({"玩家":text,"回复":msg["text"],"原文引文":msg["evidence"],"统计":msg["stats"],"实耗秒":round(time.monotonic()-start,3),
                     "现场生命":cards,"吐息":response["party"]["hero"]["dragon_breath"]})
    with patch.dict(os.environ,AIDM_SAVE=str(save)):
        campaign.init()
        turn("请为主角「澈」建卡：种族为龙裔，职业为战士，背景为士兵。龙族先祖选蓝龙。保留以上自选，其余按手册快速建卡。")
        turn("请为同伴「绯」建卡：种族为龙裔，职业为战士，背景为士兵。龙族先祖选蓝龙。保留以上自选，其余按手册快速建卡。")
        with campaign.connection() as db:
            s,w=campaign.game(db)
            w["location"]=s["scene_location"]="旧石场"
            pos={"hero":0,"companion":5,"near":15,"far":30,"rear":-5,"outside":35}
            s["scene_positions"]={"旧石场":pos}
            rules.apply(s,[{"op":"spawn","id":key,"monster":"棕熊","name":name} for key,name in (("near","石掌"),("far","树皮"),("rear","岚尾"),("outside","野栗"))])
            rules.apply(s,[{"op":"start_combat","actors":list(pos),"positions":pos}])
            # Fixture actors hold their actions until the player has the floor.
            while s["combat"]["order"][s["combat"]["index"]]!="hero":
                rules.apply(s,[{"op":"turn"}])
            initial={k:v["hp"] for k,v in rules.effects.all_units(s).items()}
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
        turn("我朝石掌喷出闪电吐息。")
        damage={k:initial[k]-v["hp"] for k,v in rows[-1]["现场生命"].items()}
        assert damage["near"]>0 and damage["far"]>0 and "绯的吐息敏捷豁免" in rows[-1]["回复"]
        assert all(damage[k]==0 for k in ("hero","rear","outside"))
        turn("我向战线反向使用吐息武器。")
        assert "休" in rows[-1]["回复"] and rows[-1]["吐息"]["remaining"]==0
        with campaign.connection() as db:
            s,w=campaign.game(db)
            rules.apply(s,[{"op":"end_combat"},{"op":"rest","kind":"short"}])
            w["elapsed"]=s["minutes"]
            db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
        turn("我向战线反向使用吐息武器。")
        assert rows[-1]["现场生命"]["rear"]["hp"]<initial["rear"]
        check=campaign.snapshot()
        assert check["party"]["hero"]["dragon_breath"]["remaining"]==0
    out={"入口":"campaign.run，重新打开同一独立 SQLite；实际规则骰均未替换","存档":str(save),
         "战场准备":"两人经正常聊天建卡。验收在旧石场以本地棕熊数据块生成四只生物，放在已知尺坐标，按真实先攻排队；排在主角之前者在准备阶段结束其回合。第一口吐息结束后试用第二次；随后按引擎结束测试遭遇、短休一小时并重新读取存档。两次布置操作不计作玩家聊天。", 
         "战线尺坐标":pos,"起始生命":initial,"首次吐息造成伤害":damage,"正常聊天":rows}
    output.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
    print(str(output.resolve()),"；聊天",len(rows),"轮；API调用",sum(x["统计"]["calls"] for x in rows),"；首次伤害",damage)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    run(parser.parse_args().output)
