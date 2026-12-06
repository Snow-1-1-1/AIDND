"""Public Chinese chat for three cantrips; each character lives in its own disposable save."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid

from dm import campaign
from engine import rules
from engine import rules_minor_magic as magic


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    rows=[]
    def act(query):
        turn=str(uuid.uuid4());start=time.monotonic()
        msg=campaign.run(turn,query)["messages"][-1]
        with campaign.connection() as db:
            state,world=campaign.game(db)
            row={"输入":query,"行动编号":turn,"答复":msg["text"],"规则":[e["id"] for e in msg["evidence"]],
                 "用量":msg["stats"],"毫秒":round((time.monotonic()-start)*1000),
                 "物件和现象":magic.context(state,world["location"]),"游戏分钟":state["minutes"]}
        rows.append(row)
        (folder/"回放.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        return row
    for spell,job in ((magic.PREST,"法师"),(magic.DRUID,"德鲁伊"),(magic.THAUM,"牧师")):
        os.environ["AIDM_SAVE"]=str((folder/(job+".sqlite3")).resolve())
        campaign.init();act(f"请为主角「禾青」建卡：种族为人类，职业为{job}，背景为智者。戏法选择{spell}。其余按手册快速建卡。")
        with campaign.connection() as db:
            s,w=campaign.game(db);here="园丁工坊";s["scene_location"]=w["location"]=here;s["scene_positions"]={here:{"hero":0}}
            rules.apply(s,[{"op":"equip","main":"","off":""}])
            s["party"]["hero"]["inventory"]["黄铜钥匙"]=1
            w["memories"].append({"kind":"event","topic":"园丁工坊的布置","text":"战线5尺处有一扇未上锁的木门。战线5尺处有一枚体积不到一立方尺的木杯。战线7尺处有一扇已经上锁的铁门。战线8尺处有一朵未开的鲜花。","visible":True,
                "source":"本次亲历 · "+here,"epoch":w["epoch"],"time":w["elapsed"],"action":"工坊夹具"})
            db.execute("UPDATE game SET state=?, world=?",(campaign.dump(s),campaign.dump(w)))
        if spell==magic.PREST:
            marked=act("我用魔法伎俩在我手里的黄铜钥匙上留下蓝色的新月记号。")
            assert any("新月" in fx["现象"] for fx in marked["物件和现象"]["当前现象"])
            warmed=act("我用魔法伎俩让旁边的木杯变暖。")
            assert any("温暖" in fx["现象"] for fx in warmed["物件和现象"]["当前现象"])
            off=act("我用一个动作解散魔法伎俩留在黄铜钥匙上的蓝色新月。")
            assert all("新月" not in fx["现象"] for fx in off["物件和现象"]["当前现象"])
            assert any("温暖" in fx["现象"] for fx in off["物件和现象"]["当前现象"])
        elif spell==magic.DRUID:
            weather=act("我用德鲁伊伎俩预报此地未来24小时的天气。")
            assert "未来24小时" in weather["答复"] and magic.WEATHER in weather["规则"]
            flower=act("我用德鲁伊伎俩，让面前那朵鲜花绽放。")
            assert any(obj.get("growth")=="绽放" for obj in flower["物件和现象"]["实物状况"])
        else:
            open_door=act("我用奇术，让木门一下打开。")
            assert any(obj.get("open") is True for obj in open_door["物件和现象"]["实物状况"])
            blocked=act("我用奇术，让旁边的铁门也打开。")
            assert all(obj["物件"]!="铁门" or not obj.get("open") for obj in blocked["物件和现象"]["实物状况"])
            assert "锁" in blocked["答复"]
        assert magic.REF[spell] in rows[-1]["规则"]
    return len(rows)


if __name__=="__main__":
    args=argparse.ArgumentParser();args.add_argument("folder",type=Path)
    print(run(args.parse_args().folder),"个隔离普通聊天回合通过")
