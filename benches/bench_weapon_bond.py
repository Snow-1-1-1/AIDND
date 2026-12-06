"""Exercise a knight's advancement, ritual, physical weapon and refusal over normal chat."""
import argparse
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

from dm import campaign
from engine import rules as r


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str((folder/"game.sqlite3").resolve())
    campaign.init();rows=[]
    def say(q,uid=None):
        aid=uid or str(uuid.uuid4());start=time.monotonic()
        m=campaign.run(aid,q)["messages"][-1]
        with campaign.connection() as db:
            s,w=campaign.game(db);c=s["party"]["hero"]
            row={"id":aid,"输入":q,"回复":m["text"],"耗时毫秒":round(1000*(time.monotonic()-start)),"模型":campaign.call_totals(db,aid),
                 "出处":[v["id"] for v in m["evidence"]],"snapshot":{"角色":c["id"],"等级":c["level"],"已知法术":c["spells"],
                 "法术来源":c.get("knight_spell_origins"),"联结":c.get("weapon_bonds",[]),"双手":c["hands"],
                 "库存长剑":c["inventory"].get("长剑",0),"地面":s.get("ground_items",[]),"法术位":c["slots"],"世界分钟":w["elapsed"],"规则分钟":s["minutes"]}}
        rows.append(row)
        (folder/"回放.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")
        return row
    say("请为主角「听泉」建卡：种族为人类，职业为战士，背景为士兵。其余按手册快速建卡。")
    with campaign.connection() as db:
        s,w=campaign.game(db);c=s["party"]["hero"];c["xp"]=900
        r.apply(s,[{"op":"level","class":"战士"}])
        s["scene_location"]=w["location"]="渡口驻地";s["scene_positions"]={"渡口驻地":{"hero":0}}
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    promoted=say("我将战士升到3级，选择奥法骑士。戏法选火焰箭、法师之手；有环法术选燃烧之手、护盾术、魔法飞弹；自由学派名额选魔法飞弹。")
    assert promoted["snapshot"]["法术来源"]["魔法飞弹"]["open"]
    bond=say("我趁短休与长剑建立武器联结。")
    assert len(bond["snapshot"]["联结"])==1 and bond["snapshot"]["规则分钟"]-promoted["snapshot"]["规则分钟"]==60
    dup=say("我趁短休与长剑建立武器联结。",bond["id"]);assert dup["snapshot"]==bond["snapshot"]
    down=say("我把联结的长剑放在脚边。");assert down["snapshot"]["库存长剑"]==0 and down["snapshot"]["地面"][0]["bond_ids"]
    up=say("我用附赠动作把联结的长剑召回到主手。");assert up["snapshot"]["库存长剑"]==1 and not up["snapshot"]["地面"]
    no=say("我花一个小时与巨剑建立武器联结。");assert no["snapshot"]==up["snapshot"]
    with campaign.connection() as db:
        s,_=campaign.game(db);s["party"]["hero"]["xp"]=2700
        db.execute("UPDATE game SET state=?",(campaign.dump(s),))
    bad=say("我将战士升到4级，用睡眠术替换护盾术，新学警报术，智力与体质各加1。");assert bad["snapshot"]==no["snapshot"]
    good=say("我将战士升到4级，用睡眠术替换魔法飞弹，新学警报术，智力与体质各加1。")
    assert good["snapshot"]["等级"]==4 and good["snapshot"]["法术来源"]["睡眠术"]["slot_level"]==3
    return {"存档":os.environ["AIDM_SAVE"],"说明":"公开普通聊天创建一级人类战士。隔离夹具赋予900 XP并按规则升到2级，后续补到2700 XP。选择子职、分配法术、短休联结、放下、召回、错误申请和升四级均经过普通聊天。每回合关闭并重开SQLite连接核对状态。","回合":rows}


def creative(folder,source):
    folder.mkdir(parents=True,exist_ok=False);save=(folder/"game.sqlite3").resolve()
    with sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True) as src,sqlite3.connect(save) as dst:src.backup(dst)
    os.environ["AIDM_SAVE"]=str(save);result={"来源":str(source.resolve()),"存档":str(save),"回合":[]}
    for line in ("我把联结的长剑放在脚边。",
                 "我站在原处，故意把右手掌心朝上摊开，不弯腰捡剑。我想用奥法骑士的武器联结，让刚放到脚边的那把长剑回到我的主手，看看接住时剑柄是什么触感。"):
        aid=str(uuid.uuid4());then=time.monotonic()
        row={"id":aid,"输入":line}
        try:
            snap=campaign.run(aid,line);msg=snap["messages"][-1];row.update(回复=msg["text"],引用=[v["id"] for v in msg["evidence"]],引擎收据=msg["rolls"])
        except Exception as exc:
            row["错误"]=str(exc)
        with campaign.connection() as db:
            s,w=campaign.game(db);c=s["party"]["hero"]
            row.update(耗时毫秒=round((time.monotonic()-then)*1000),调用=campaign.call_totals(db,aid),
                       双手=c["hands"],库存长剑=c["inventory"].get("长剑",0),联结实物=c.get("weapon_bonds"),
                       地面=s.get("ground_items",[]),世界分钟=w["elapsed"],规则分钟=s["minutes"])
        result["回合"].append(row)
    result["恢复的是原物"]=bool(not row.get("错误") and not row["地面"] and row["库存长剑"]==1 and row["双手"]["main"]=="长剑" and
                             result["回合"][0]["地面"][0]["bond_ids"]==[row["联结实物"][0]["id"]])
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("report",type=Path)
    p.add_argument("--creative-from",type=Path);a=p.parse_args()
    result=creative(a.folder,a.creative_from) if a.creative_from else run(a.folder)
    a.report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(len(result["回合"]),"个聊天回合")
