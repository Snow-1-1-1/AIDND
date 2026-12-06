"""Measure a single continuous character, rules and NPC conversation in an isolated save."""
import argparse
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import director
from engine import rules


def recall_response(text):
    for quote in re.finditer(r"[“「]([^”」]+)[”」]",text):
        lead=re.split(r"[。！？\n”」]",text[:quote.start()])[-1]
        if re.search(r"(?:你|霍格)(?:向.{1,8})?(?:回想|想起|记得|问|说|低声说|提到|告诉)",lead):
            continue
        speech=quote[1]
        if re.search(r"蓝[\s…、，,]*羽[\s…、，,]*向[\s…、，,]*北",speech):
            return "复述原话"
        if re.search(r"(?:不愿|不肯|拒绝|不打算|不想|不能|不敢).{0,12}(?:复述|当众说|重复|说出)",speech):
            return "明确拒绝复述"
        if re.search(r"(?:复述|再说一遍|重复|说出来).{0,16}(?:得先|除非|先答应|先保证)",speech):
            return "提出复述条件"
    return "需人工核对"


def replay():
    rows=[]
    def say(case,question):
        uid=str(uuid.uuid4())
        start=time.perf_counter()
        result=campaign.run(uid,question)
        elapsed=round((time.perf_counter()-start)*1000)
        message=result["messages"][-1]
        with campaign.connection() as db:
            usage=campaign.call_totals(db,uid)
            stages=[dict(r) for r in db.execute("SELECT stage,ms,input,output,cached FROM api_calls WHERE turn_id=? ORDER BY rowid",(uid,))]
        rows.append(dict(case=case,question=question,reply=message["text"],ms=elapsed,usage=usage,stages=stages))
        return result,message

    campaign.init()
    snap,_=say("建卡","请为主角「霍格」建卡：种族为变体人类，职业为邪术师，背景为骗子。子职选旧日支配者。行骗道具选作弊骰子。其余按手册快速建卡。")
    hero=snap["party"]["hero"]
    rows[-1]["passed"]=(set(snap["party"])=={"hero"} and hero["name"]=="霍格" and hero["race"]=="变体人类"
                        and hero["class"]=="邪术师" and hero["background"]=="骗子"
                        and hero["subclass"]=="旧日支配者" and hero["inventory"].get("作弊骰子")==1)
    _,msg=say("规则问答","唤醒心灵需要看见目标吗？")
    rows[-1]["passed"]=any(x["id"]=="phb:r110-355" for x in msg["evidence"]) and all(k in msg["text"] for k in ("30 尺","看见","至少能够理解一种语言"))
    opening,msg=say("接受委托前","按战役书的开场，听听委托，我暂不出发。")
    rows[-1]["passed"]=bool(msg["text"] and set(opening["party"])=={"hero"})
    departure,msg=say("独自出发","我接受刚铎的护送委托，独自驾着货车沿大公路南下，只走一小时。")
    rows[-1]["passed"]=(set(departure["party"])=={"hero"} and not msg.get("open_hero_builder")
                        and departure["party"]["hero"]["id"]==hero["id"]
                        and (departure["location"]!=opening["location"] or departure["minutes"]>opening["minutes"]))
    with campaign.connection() as db:
        state,world=campaign.game(db)
        state["scene_location"]=world["location"]="庭院"
        rules.apply(state,[dict(op="spawn",id="scout",monster="地精",name="巡哨")])
        state["scene_positions"]={"庭院":{"hero":0,"scout":15}}
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
    _,msg=say("私语","我用唤醒心灵对巡哨说：“蓝羽向北。”")
    with campaign.connection() as db:
        state,world=campaign.game(db)
        rows[-1]["passed"]=("蓝羽向北" in msg["text"] and "蓝羽向北" in str(rules.message_spell.personal_history(state,"scout"))
                            and "蓝羽向北" not in str(world["memories"]))
    question="我问巡哨还记得刚才的心语吗，请他当面复述那四个字。"
    ctx=director.context(question,[],state,world,[],"")
    memories=ctx["权威角色与战局"].get("仅当前交谈对象亲历的双方私语",{})
    _,msg=say("NPC 回忆",question)
    row=rows[-1]
    row["remembered"]=set(memories)=={"巡哨"} and any("蓝羽向北" in line for line in memories["巡哨"])
    row["response"]=recall_response(msg["text"])
    row["passed"]=row["remembered"] and row["response"]!="需人工核对"
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"game.sqlite3")):
        rows=replay()
    args.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n","utf8")
    for row in rows:print(row["case"],row["passed"],row["ms"],row["usage"])
    raise SystemExit(int(not all(row["passed"] for row in rows)))
