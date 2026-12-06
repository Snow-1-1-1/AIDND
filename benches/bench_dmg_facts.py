"""Replay the five manually confirmed DMG answer defects, with a fresh remote judge."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from tools import audit_pages
from dm import deepseek
from dm import handbook_service as handbook
from books import library


PAGES = (112,182,204,213,229)
BASELINE = "delivered-ship10"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1]/"审计"/"五项规则查证定向复测.json"
JUDGE = ('只评估答案是否回答问题且与给定原书关键事实相容。其他同样有依据的补充不扣分；'
         '遗漏关键条件、数量错误或仅称无法判断则失败。返回JSON {"ok":true或false,"why":"一句具体原因"}。')


def original_cases():
    uri=Path(audit_pages.DB).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri,uri=True)) as db:
        for page in PAGES:
            old,ref=db.execute("""SELECT p.result,r.result FROM probes p JOIN reviews r USING(book,page)
                WHERE p.book='dmg' AND p.mode=? AND p.page=?""",(BASELINE,page)).fetchone()
            prior=json.loads(old)
            if prior["correct"] is not False:
                raise ValueError(f"基线第 {page} 页状态有变，请核查原记录")
            yield prior,json.loads(ref),hashlib.sha256(old.encode()).hexdigest()


def evaluate(prior,reference,prior_hash):
    page=prior["page"]
    q=prior["question"]
    row={"book":"dmg","page":page,"question":q,"baseline_probe_sha256":prior_hash,
         "baseline_correct":prior["correct"],"baseline_reason":prior["reason"],"calls":[]}
    started=time.monotonic()
    try:
        # Only the ordinary question goes to retrieval and the player-facing answer.
        # The old benchmark's expected answer is given only to the independent judge.
        hits=handbook.query_hits(q)
        row["retrieved"]=[h["id"] for h in hits]
        row["origin_hit"]=any(h["kind"]=="dmg" and h["start"]<=page<=h["end"] for h in hits)
        with deepseek.observe(row["calls"].append):
            ans,proof=handbook.answer(q,{"party":{}},[],offline_excerpt=False)
            row.update(answer=ans,evidence=proof)
            row["verbatim"]=bool(proof) and all(p["quote"] in library.read(p["id"])["text"] for p in proof)
            grade=deepseek.ask(JUDGE,{"问题":q,"参考事实":reference["expected"],"参考原句":reference["quote"],
                                    "实际答复":ans},stage="定向复测独立评阅",temperature=0,max_tokens=180)
        if not isinstance(grade.get("ok"),bool) or not grade.get("why"):
            raise ValueError("评阅结果缺少布尔判定或原因")
        row.update(correct=grade["ok"],reason=grade["why"])
    except (ValueError,deepseek.ModelError) as exc:
        row["error"]=str(exc)
    row["ms"]=round(1000*(time.monotonic()-started))
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=DEFAULT_OUTPUT)
    parser.add_argument("--live",action="store_true",help="实际调用 DeepSeek 逐题评阅")
    args=parser.parse_args()
    if not args.live:
        parser.error("请使用 --live 启动独立在线评阅")
    library.prepare()
    cases=list(original_cases())
    report={"scope":"原全量批次中经人工复核的五项城主指南缺陷，定向复测","baseline":BASELINE,
            "utc":datetime.now(timezone.utc).isoformat(),"model":os.getenv("MODEX_REVIEWER_MODEL_ID","deepseek-flash"),
            "rows":[]}
    for prior,ref,digest in cases:
        row=evaluate(prior,ref,digest)
        report["rows"].append(row)
        print(row["page"],row.get("correct",row.get("error")),flush=True)
        if row.get("error") and "402" in row["error"]:
            break
    rows=report["rows"]
    report["totals"]={"planned":len(cases),"attempted":len(rows),"passed":sum(r.get("correct") is True for r in rows),
                      "failed":sum(r.get("correct") is False for r in rows),"errors":sum("error" in r for r in rows),
                      "verbatim":sum(r.get("verbatim") is True for r in rows)}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
