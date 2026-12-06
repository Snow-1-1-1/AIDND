"""Blind handbook evaluation. Answer generation never receives the originating page."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re
import sqlite3
import time
import threading
from collections import Counter

from tools import audit_pages
from dm import deepseek
from dm import handbook_service as handbook
from books import library

account_blocked=threading.Event()


def cases():
    with sqlite3.connect(audit_pages.DB) as db:
        for book,page,result in db.execute("SELECT book,page,result FROM reviews WHERE status='ok' ORDER BY book,page"):
            data=json.loads(result)
            if data.get("query") and data.get("quote") and data.get("expected"):
                yield book,page,data

def evaluate(job,full,mode):
    book,page,case=job
    with sqlite3.connect(audit_pages.DB) as db:
        row=db.execute("SELECT result FROM probes WHERE mode=? AND book=? AND page=?",(mode,book,page)).fetchone()
    if row:return json.loads(row[0])
    if account_blocked.is_set():return {"book":book,"page":page,"error":"账户请求被拒，跳过余题"}
    q=case["query"]
    if mode.startswith("delivered") and re.search(r"这[一张个]*页|本页|该页|此页",q):
        q=f"{library.LABELS[book]}第{page}页，"+q
    start=time.monotonic();calls=[]
    try:
        hits=handbook.query_hits(q)
        found=any(h.get("kind")==book and (h.get("start",0)<=page<=h.get("end",-1) or f"第 {page} 页" in h["title"]) for h in hits)
        res={"book":book,"page":page,"hit":found,"top":[h["id"] for h in hits],"question":q}
        if full:
            with deepseek.observe(calls.append):
                answer,evidence=handbook.answer(q,{"party":{}},[],offline_excerpt=False)
                if evidence:
                    judge=deepseek.ask("""只评估答案是否回答问题且与给定原书关键事实相容。其他同样有依据的补充不扣分；遗漏关键条件、数量错误或仅称无法判断则失败。返回JSON {"ok":true或false,"why":"一句具体原因"}。""",
                        {"问题":q,"参考事实":case["expected"],"参考原句":case["quote"],"实际答复":answer},
                        stage="盲测评阅",temperature=0,max_tokens=180)
                else:judge={"ok":False,"why":"未找到足够的依据"}
            res.update(answer=answer,evidence=evidence,correct=judge.get("ok") is True,reason=judge.get("why",""),
                       tokens=sum((r["input"] or 0)+(r["output"] or 0) for r in calls if r["stage"]!="盲测评阅"))
        res["ms"]=round((time.monotonic()-start)*1000)
        with sqlite3.connect(audit_pages.DB,timeout=30) as db:
            db.execute("INSERT OR REPLACE INTO probes VALUES(?,?,?,?)",(mode,book,page,json.dumps(res,ensure_ascii=False)))
    except Exception as exc:
        if isinstance(exc,deepseek.AccountError):account_blocked.set()
        return {"book":book,"page":page,"error":repr(exc)}
    return res

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--full",action="store_true");ap.add_argument("--workers",type=int,default=8)
    ap.add_argument("--stride",type=int,default=1);ap.add_argument("--offset",type=int,default=0)
    ap.add_argument("--label");ap.add_argument("--failed-from")
    args=ap.parse_args()
    library.prepare()
    with sqlite3.connect(audit_pages.DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS probes(mode TEXT,book TEXT,page INTEGER,result TEXT,PRIMARY KEY(mode,book,page))")
    batch=list(cases())[args.offset::args.stride];counts=Counter()
    if args.failed_from:
        with sqlite3.connect(audit_pages.DB) as db:
            passed={(b,p) for b,p,r in db.execute("SELECT book,page,result FROM probes WHERE mode=?",(args.failed_from,)) if json.loads(r).get("correct")}
        batch=[r for r in batch if r[:2] not in passed]
    mode=args.label or ("answer" if args.full else "retrieve")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        tasks=[pool.submit(evaluate,job,args.full,mode) for job in batch]
        for n,f in enumerate(as_completed(tasks),1):
            r=f.result();counts["complete"]+=1;counts["error"]+=int("error" in r);counts["hit"]+=int(r.get("hit",False));counts["correct"]+=int(r.get("correct",False))
            if n%30==0 or n==len(tasks):print(dict(counts),flush=True)
if __name__=="__main__":main()

