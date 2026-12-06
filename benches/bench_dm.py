"""Replay independent cases with a real API key, always in temporary games."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import time
import uuid
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from books import library
from engine import rules

CASES = [
 ("feat","查规则：警觉专长的三项效果分别是什么？",["先攻","5","清醒","突袭","优势"],"165"),
 ("spell","查规则：法师护甲如何计算 AC，持续多久？",["13","敏捷","8"],"256"),
 ("class","查规则：战士几级获得动作如潮？短休能恢复吗？",["2","短休"],"72"),
 ("warm","查规则：警觉专长的三项效果分别是什么？",["先攻","5","清醒","突袭","优势"],"165"),
 ("sheet","查看我的背包",["长剑"],""),
 ("scene","我在路边停车，问同伴对我们下一站有什么打算。",[],""),
 ("action","我喝水后找一个安全的地方，与同伴完成一小时短休。",[],""),
 ("short_rest","我们在这里短休一小时。",[],"186"),
]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--repeat",type=int,default=1)
    args=parser.parse_args()
    rows=[]
    collector=deepseek._observer
    original=deepseek.ask
    for _ in range(args.repeat):
        for case,text,expected,page in CASES:
            with tempfile.TemporaryDirectory() as scratch, patch.dict(os.environ,AIDM_SAVE=str(Path(scratch)/"game.sqlite3"),AIDM_RULE_CACHE=str(Path(scratch)/"cache.sqlite3")):
                campaign.init()
                with campaign.connection() as db:
                    state, world=campaign.game(db)
                    rules.apply(state,[{"op":"create","actor":actor,"class":"战士","name":name,"race":"人类","background":"士兵"} for actor,name in (("hero","洛"),("companion","荻"))],[])
                    if case in ("action","short_rest"):
                        for card in state["party"].values():
                            card["resources"]["回气"]["remaining"]=0
                    world["location"]="无冬城城外的大路"
                    db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
                calls=[]
                def measured(*a,**kw):
                    previous=collector.get()
                    def observe(event):
                        calls.append(event)
                        if previous: previous(event)
                    with deepseek.observe(observe):
                        return original(*a,**kw)
                if case=="warm":
                    campaign.run(str(uuid.uuid4()),text)
                start=time.perf_counter();account_blocked=False
                try:
                    with patch.object(deepseek,"ask",side_effect=measured):
                        result=campaign.run(str(uuid.uuid4()),text)
                    msg=result["messages"][-1]
                    reply=msg["text"]
                    normalized=reply.translate(str.maketrans("一二三四五六七八九","123456789")).replace("短休息","短休")
                    hits=[x for x in expected if x in normalized]
                    citation=bool(page) and any(re.search(rf"(?<!\d){page}(?!\d)",ref) for ref in msg.get("sources",[]))
                    if case in ("feat","spell","class","warm"):
                        citation=any(
                            (source := library.read(item["id"])) and item.get("quote")
                            and item["quote"] in source["text"]
                            and re.search(rf"(?<!\d){page}(?!\d)",source["title"])
                            for item in msg.get("evidence",[])
                        )
                    ok=len(hits)==len(expected) and (not page or citation)
                    if case in ("action","short_rest"):
                        ok=ok and result["minutes"]>=60 and all(
                            result["party"][actor]["resources"]["回气"]["remaining"]==1
                            for actor in ("hero","companion"))
                    if case=="short_rest":
                        ok=ok and result["minutes"]==60 and not any(c["stage"] in ("分流与检索词","规则裁定") for c in calls)
                    if case=="scene": ok=ok and bool(reply.strip()) and result["party"]["hero"]["xp"]==0
                    if case in ("feat","spell","class","sheet","warm"): ok=ok and result["minutes"]==0
                    if case=="warm":ok=ok and not calls
                except Exception as exc:
                    reply=repr(exc);ok=False;citation=False;hits=[]
                    account_blocked=isinstance(exc,deepseek.AccountError)
                rows.append({"case":case,"wall_ms":round((time.perf_counter()-start)*1000),"calls":calls,
                             "pass":ok,"matched":hits,"citation":citation,"reply":reply})
                args.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
                print(case,ok,len(calls),rows[-1]["wall_ms"],flush=True)
                if account_blocked:return

if __name__=="__main__":
    main()

