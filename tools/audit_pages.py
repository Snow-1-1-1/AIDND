"""Read every physical handbook page with the configured model and check a passage.
Outputs private, resumable QA records. A passed probe only checks that example.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
import unicodedata

from dm import deepseek
from books import library

BASE=Path(__file__).parents[1]/".aidm"
DB=BASE/"page_readings.sqlite3"
VERSION="3"
LOCK=threading.Lock()
ACCOUNT_BLOCKED=threading.Event()

def flat(s):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",s))

def supported(quote,raw,layout):
    needle=flat(quote)
    return bool(re.search(r"[^\W_]",needle)) and any(needle in flat(txt) for txt in (raw,layout))

def initialize():
    BASE.mkdir(exist_ok=True)
    with sqlite3.connect(DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS reviews(book TEXT,page INTEGER,signature TEXT,status TEXT,result TEXT,PRIMARY KEY(book,page))")

def review(job):
    kind,page,raw,layout=job
    sig=hashlib.sha256((VERSION+raw+layout).encode()).hexdigest()
    with sqlite3.connect(DB) as db:
        prev=db.execute("SELECT status,result FROM reviews WHERE book=? AND page=? AND signature=?",(kind,page,sig)).fetchone()
        if prev and prev[0]=="ok":
            quote=json.loads(prev[1]).get("quote","")
            if not quote or supported(quote,raw,layout):return True
    if ACCOUNT_BLOCKED.is_set():return False
    error=""
    calls=[]
    for _ in range(3):
        try:
            with deepseek.observe(calls.append):
                data=deepseek.ask("""审阅用户本地D&D中文手册的一张物理页。阅读全页，用短语识别该页的内容和可验证规则。返回JSON
{"type":"rule|table|lore|front|index|sheet|image","topics":["用实际条目名称概括各块"],"query":"用玩家口吻问一个本页能自足回答的具体问题，包含足以定位的对象，不含书名页码","expected":"一句话回答","quote":"能支撑答案的精确、连续、本页原文不超过100字","needs":["原页表格或跨页或图像要人工注意之处"]}。
规则或有内容的表格务必给出一条具体原文及其用例，关注数字、适用条件和例外。跨页仅检验这一页直接支持的信息。表格证据选同一短行。目录、表单、插图和出版信息允许没有问题，但仍列出实际内容。不要把规则检索等同于已实现。""",
                        {"book":kind,"page":page,"text":raw,"table_rows":layout if re.search(r"\d\s{2,}\S",layout) else "",
                         "上次校验":error},stage="逐页审阅",temperature=0,max_tokens=700)
            typ=data["type"]; evidence=data.get("quote","")
            if typ not in ("rule","table","lore","front","index","sheet","image"):raise ValueError("类别必须来自清单")
            if not isinstance(data.get("topics"),list) or not data["topics"]:raise ValueError("列出本页主题")
            if typ in ("rule","table") and (len(flat(evidence))<2 or not data.get("expected") or not data.get("query")):raise ValueError("给出可回答的问题和短的逐字证据")
            if evidence and not supported(evidence,raw,layout):
                raise ValueError("请用text中一个连续短句作为quote，不能拼接；可更换问题")
            status="ok";break
        except deepseek.AccountError as exc:
            ACCOUNT_BLOCKED.set()
            data={"error":str(exc)};status="retry";break
        except (deepseek.ModelError,KeyError,TypeError,ValueError) as exc:
            error=str(exc)[:250];data={"error":error};status="retry"
            time.sleep(0.3)
    data["api_calls"]=len(calls);data["tokens"]=sum((c["input"] or 0)+(c["output"] or 0) for c in calls)
    with LOCK,sqlite3.connect(DB) as db:
        db.execute("INSERT OR REPLACE INTO reviews VALUES(?,?,?,?,?)",(kind,page,sig,status,json.dumps(data,ensure_ascii=False)))
    return status=="ok"

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--workers",type=int,default=8)
    args=ap.parse_args();initialize()
    jobs=[]
    for kind in ("phb","dmg"):
        path=library._files()[kind]
        pages=library._pdf_pages(path)
        layouts=library._pdf_pages(path,"-layout")
        import pymupdf
        with pymupdf.open(path) as doc: count=len(doc)
        for page in range(1,count+1):
            record=library.read(f"{kind}:p{page}")
            figure=(record or {}).get("figure",{}).get("caption","")
            text=pages[page-1]+("\n原图目视核对："+figure if figure else "")
            jobs.append((kind,page,text,layouts[page-1]))
    good=0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures=[pool.submit(review,j) for j in jobs]
        for n,f in enumerate(as_completed(futures),1):
            good+=int(f.result())
            if n%25==0 or n==len(jobs):print(f"{n}/{len(jobs)} verified {good}",flush=True)
    if good!=len(jobs):raise SystemExit(1)

if __name__=="__main__":main()

