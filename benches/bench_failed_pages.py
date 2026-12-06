"""Fresh answers to a frozen baseline's misses, with the old and a source-only judge."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

from tools import audit_pages
from dm import deepseek
from dm import handbook_service as handbook
from books import library
from dm import page_overview


BASE="delivered-ship10"
ORIGINAL="只评估答案是否回答问题且与给定原书关键事实相容。其他同样有依据的补充不扣分；遗漏关键条件、数量错误或仅称无法判断则失败。返回JSON {\"ok\":true或false,\"why\":\"一句具体原因\"}。"
SOURCE_JUDGE=("你独立评估桌游答复。仅根据实际提问与原书材料，不猜出题者本想问什么。两册同页、可选规则、译名冲突等若由答复妥善澄清，不应因假设了隐藏前提而扣分。"
              "审查关键条件、数量、表格的行列以及答复是否自相矛盾。若答复符合材料且足以回应原提问，判pass；有实质缺漏或错项判fail；"
              "若资料无法判断给定答复是否正确，判unassessable。请返回 JSON {verdict:'pass/fail/unassessable',reason:'一句具体说明'}。")
# Grading context only. The answer function never receives any originating page or side material.
RELATED={("dmg",179):["phb:r265-286"],("dmg",186):["phb:r144-596"],("phb",125):["dmg:r177-1575"],
         ("phb",212):["phb:r211-2515","phb:r266-1006"],("phb",275):["phb:r274-1584","phb:r266-1006","phb:r311-715"],
         ("dmg",204):["dmg:r203-2017"],("dmg",229):["dmg:r229-0"]}


def history():
    with sqlite3.connect(audit_pages.DB.resolve().as_uri()+"?mode=ro",uri=True) as db:
        rows=db.execute("SELECT p.book,p.page,p.result,r.result FROM probes p JOIN reviews r USING(book,page) WHERE p.mode=? ORDER BY p.book,p.page",(BASE,)).fetchall()
    return rows,sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()


def judge_sources(book,page):
    materials={}
    for sid in [f"{book}:p{page}",*RELATED.get((book,page),[])]:
        hit=library.read(sid)
        if hit:materials[hit["title"]+" ["+sid+"]"]=hit["text"]
    if book=="phb" and page in (44,184):
        sid=f"dmg:p{page}";materials[sid]=library.read(sid)["text"]
        p=library._files()["phb"];st=p.stat()
        materials[f"phb:p{page}·原页渲染"]=page_overview.footer(str(p),st.st_mtime_ns,st.st_size,page)
    return materials


def exam(job):
    book,page,baseline,review=job
    old=json.loads(baseline);case=json.loads(review);q=old["question"]
    row={"book":book,"page":page,"question":q,"original_answer":old["answer"],"original_reason":old["reason"],"original_expected":case["expected"],
         "original_quote":case["quote"],"original_sha256":sha256(baseline.encode()).hexdigest(),"calls":[]}
    try:
        with deepseek.observe(row["calls"].append):
            row["retrieved"]=[h["id"] for h in handbook.query_hits(q)]
            answer,evidence=handbook.answer(q,{"party":{}},[],offline_excerpt=False)
            row.update(answer=answer,evidence=evidence)
            row["quotes_match"]=bool(evidence) and all((hit:=library.read(e["id"])) and handbook.normalize(e["quote"]) in handbook.normalize(hit["text"]) for e in evidence)
            row["old_rubric"]=(deepseek.ask(ORIGINAL,{"问题":q,"参考事实":case["expected"],"参考原句":case["quote"],"实际答复":answer},
                                                   stage="盲测评阅",temperature=0,max_tokens=180) if evidence else {"ok":False,"why":"未找到足够的依据"})
            materials=judge_sources(book,page)
            row["grader_source_ids"]=list(materials)
            row["source_rubric"]=deepseek.ask(SOURCE_JUDGE,{"原始提问":q,"实际答复":answer,"独立提供的本地原书":materials},
                                            stage="原页交叉复核",temperature=0,max_tokens=220)
    except Exception as exc:row["error"]=str(exc)
    return row


def run(folder,workers,retry=None,only=None):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_RULE_CACHE"]=str(folder/"fresh-cache.sqlite3")
    all_rows,digest=history()
    failed=[v for v in all_rows if not json.loads(v[2])["correct"]]
    assert len(all_rows)==549 and len(failed)==13
    if retry:
        prior=json.loads(retry.read_text(encoding="utf8"))
        pairs={(r["book"],r["page"]) for r in prior["rows"] if r.get("source_rubric",{}).get("verdict")!="pass"}
        failed=[v for v in failed if v[:2] in pairs]
    if only:failed=[v for v in failed if f"{v[0]}:{v[1]}"==only]
    report={"baseline":BASE,"baseline_sha256":digest,"baseline_passed":536,"baseline_total":549,"started_utc":datetime.now(timezone.utc).isoformat(),
            "answer_method":"handbook.answer，原问题原样、空角色卡、无先前对话、独立空缓存；来源页和评阅资料仅对评分者提供。","rows":[]}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs=[pool.submit(exam,job) for job in failed]
        for job in as_completed(jobs):
            row=job.result();report["rows"].append(row);report["rows"].sort(key=lambda r:(r["book"],r["page"]))
            print(row["book"],row["page"],row.get("old_rubric"),row.get("source_rubric"),row.get("error",""),flush=True)
            (folder/"receipts.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    calls=[c for row in report["rows"] for c in row["calls"]]
    report["usage"]={"calls":len(calls),**{k:sum(c.get(k) or 0 for c in calls) for k in ("input","output","cached")}}
    report["unchanged_baseline"]=digest==history()[1]
    (folder/"receipts.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(report["usage"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("--workers",type=int,default=3)
    p.add_argument("--retry-source-misses",type=Path)
    p.add_argument("--only",help="原失败项的 book:page，仅作定向回放")
    args=p.parse_args();run(args.folder.resolve(),args.workers,args.retry_source_misses,args.only)
