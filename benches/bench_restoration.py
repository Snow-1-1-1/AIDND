"""Play the three support spells through chat in a new, disposable game."""
import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from dm import campaign
from books import library
from engine import rules as r
from engine import rules_restoration as spells

PLACE="修道院诊室"


def party():
    state=r.initial();state["scene_location"]=PLACE
    r.apply(state,[{"op":"create","class":"牧师","race":"人类","background":"侍僧","name":"星河"},
                   {"op":"create","actor":"companion","class":"战士","race":"人类","background":"士兵","name":"鸣沙"}])
    for n in range(2,6):
        state["party"]["hero"]["xp"]=library.xp_thresholds()[n-1]
        choices={"asi":["wis","con"]} if n==4 else {}
        r.apply(state,[{"op":"level",**choices}])
    r.apply(state,[{"op":"rest","kind":"long"},{"op":"prepare","class":"牧师","prepared":list(spells.REF)},
                   {"op":"equip","main":"","off":"","shield":False}])
    state["scene_positions"]={PLACE:{"hero":0,"companion":5}}
    return state


def snapshot(s):
    return {"时钟":s["minutes"],"法术位":s["party"]["hero"]["slots"],"专注":s["party"]["hero"]["concentration"],
            "同伴状态":sorted(r.conditions.all_names(s["party"]["companion"])),
            "法术来源":{k:[fx for fx in unit["effects"] if fx.get("ref") in spells.REF.values()] for k,unit in s["party"].items()}}


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str(folder/"campaign.sqlite3")
    campaign.init();s=party()
    r.conditions.apply_condition(s,"companion","耳聋",{},[])
    r.conditions.apply_condition(s,"companion","中毒",{},[])
    with campaign.connection() as db:
        _,world=campaign.game(db);world["location"]=PLACE
        world["memories"].append({"kind":"event","topic":"诊室的两人","text":"人类牧师星河与战士鸣沙相距五尺。鸣沙被震耳的钟声震聋，另有中毒症状。他已同意请星河诊治。","source":"独立验证场景","visible":True,"epoch":0,"time":s["minutes"]})
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(world)))
    rows=[]
    for spell,query in [(spells.LESSER,"我伸手碰到身旁的鸣沙，施放次级复原术，只治疗他的耳聋。他身上的中毒这次先不管。"),
                        (spells.POISON,"我再次伸手触碰鸣沙，施放防护毒素。我要中和他身上的毒，并保护他。"),
                        (spells.ENERGY,"我对自己施放防护能量伤害，选择火焰，然后保持专注。")]:
        tid=str(uuid4());before=snapshot(s);error="";msg={}
        try:msg=campaign.run(tid,query)["messages"][-1]
        except Exception as exc:error=str(exc)
        with campaign.connection() as db:
            s,_=campaign.game(db);stats=campaign.call_totals(db,tid)
        after=snapshot(s)
        rows.append({"输入":query,"回合":tid,"之前":before,"之后":after,"叙述":msg.get("text"),"公开骰据":msg.get("rolls",[]),
                     "原文依据":msg.get("evidence",[]),"调用":stats,"错误":error})
        (folder/"receipts.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        print(spell,tid,stats,error,flush=True)
        assert not error and any(hit["id"]==spells.REF[spell] for hit in rows[-1]["原文依据"])
        assert sum(after["法术位"])==sum(before["法术位"])-1
        if spell==spells.LESSER:assert "耳聋" not in after["同伴状态"] and "中毒" in after["同伴状态"]
        elif spell==spells.POISON:assert "中毒" not in after["同伴状态"] and r.restoration.resistances(s["party"]["companion"])=={"毒素"}
        else:assert after["专注"]==spell and r.restoration.resistances(s["party"]["hero"])=={"火焰"}
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path)
    run(p.parse_args().folder.resolve())
