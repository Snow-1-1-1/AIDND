
from contextlib import closing
from books import library
from functools import lru_cache
import re
import sqlite3


HEADER=re.compile(r"^[\u3400-\u9fff：]{2,14}\s+[A-Z][A-Za-z ',:’\-]+(?:。|$)")


def reference(hit,quote):
    return {"id":hit["id"],"title":hit["title"],"quote":quote}


def excerpt(lines):
    if not lines:return ""
    # Keep original PDF line breaks so the quotation can be located verbatim.
    kept=[]
    for line in lines:
        if kept and (HEADER.match(line) or line.startswith(("语言 language。","语言。你能够","〔PDF")) or line.isdigit()):break
        kept.append(line)
        if sum(len(s) for s in kept)>210:break
    return "\n".join(kept).strip()[:300]


@lru_cache(maxsize=2)
def records(signature):
    entries={}
    with closing(sqlite3.connect(library.DB)) as db:
        for sid,title,trail in db.execute("SELECT id,name,trail FROM records WHERE kind='phb' AND start BETWEEN 45 AND 143 ORDER BY rowid"):
            title=heading(title)
            scope=tuple(heading(n) for n in trail.split(" › ")[:-1])
            entries.setdefault(title.split("：")[-1],[]).append((sid,scope))
    return entries


def scoped(name,parent):
    library.prepare()
    return [library.read(sid) for sid,scope in records(library._ready).get(name,[]) if parent in scope]


def under(hit,label,occurrence=0):
    lines=hit["text"].splitlines()
    candidates=[i for i,s in enumerate(lines) if re.match(re.escape(label)+r"\s+[A-Z]",s)]
    if len(candidates)<=occurrence:return None
    quote=excerpt(lines[candidates[occurrence]:])
    return reference(hit,quote) if quote else None


def heading(value):
    return re.split(r"[A-Za-z]",value,1)[0].strip().replace(" ","")
