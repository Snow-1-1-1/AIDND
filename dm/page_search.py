from books.page_procedures import _inline_titles, procedures
"""Page-level fallback for questions spanning adjacent headings and printed tables."""
from collections import Counter, defaultdict
from functools import lru_cache
import math
import re
import sqlite3
from contextlib import closing

from books import library






@lru_cache(maxsize=1)
def _lexicon(version):
    with sqlite3.connect(library.DB) as db:
        rows=db.execute("SELECT kind, number, text FROM pages").fetchall()
        sections=db.execute("SELECT kind,start,name FROM records ORDER BY start").fetchall()
    labels=defaultdict(list)
    for k,p,name in sections:labels[k,p].append(name)
    postings=defaultdict(list)
    for kind,p,text in rows:
        counts=Counter(library._terms(text))
        titles=Counter(library._terms(" ".join(labels[kind,p])))
        for term,freq in counts.items():
            w=freq/(freq+1.1*(.33+.67*len(text)/1450))
            postings[term].append((kind,p,w+min(.9,.35*titles[term])))
    return postings,len(rows),labels


def pages(query,limit=6,kinds=("phb","dmg")):
    library.prepare()
    postings,total,labels=_lexicon(library.DB.stat().st_mtime_ns)
    scores=defaultdict(float)
    for term in set(library._terms(query)):
        hits=postings.get(term,[])
        weight=math.log(1+(total-len(hits)+.5)/(len(hits)+.5))
        for book,p,tf in hits:
            if book in kinds:scores[book,p]+=tf*weight
    ranked=sorted(scores,key=scores.get,reverse=True)
    return [(k,p,labels[k,p]) for k,p in ranked[:limit]]


def material(kind,page,layout=False):
    return library.read(f"{kind}:p{page}"+(":layout" if layout else ""))


def reading_list(query,hits,terms=(),limit=6):
    """Rank complete printed pages independently and include neighbours of exact headings."""
    order=[]
    def add(book,num):
        if book in ("phb","dmg") and num>0 and (book,num) not in order:order.append((book,num))
    for k,p,_ in pages(query+" "+" ".join(terms),limit):add(k,p)
    for h in hits[:5]:
        p=h.get("start")
        if isinstance(p,int):
            add(h["kind"],p)
            if h["kind"] in ("phb","dmg"):add(h["kind"],p+1)
    table=bool(re.search(r"环|级|多少|几尺|价格|重量|伤害|速度|表|上限|数量",query))
    return [h for k,p in order[:limit+3] if (h:=material(k,p,table))]


def navigate(query):
    """Ask a librarian to narrow the actual table of contents, then select pages."""
    from llm import deepseek
    library.prepare()
    _,_,labels=_lexicon(library.DB.stat().st_mtime_ns)
    catalog={}
    for kind in ("phb","dmg"):
        for start in range(1,max(p for k,p in labels if k==kind)+1,8):
            heads=[re.split(r"[A-Za-z]",s)[0][:20] for p in range(start,start+8) for s in labels[kind,p]]
            names=list(dict.fromkeys(s for s in heads if s))
            if names:
                stride=max(1,len(names)//10)
                catalog[f"{kind}:{start}"]="、".join(names[::stride][:12])
    chosen=deepseek.ask('按原书目录帮玩家找答案。返回JSON {"blocks":["书:起始页"],"terms":["具体条目或同义词"]}。最多选择四组确有可能的章节；重要的是问题讨论的对象和规则语境。',{"问题":query,"分组目录":catalog},stage="目录定位",temperature=0,max_tokens=280)
    shortlisted={}
    for code in chosen.get("blocks",[])[:4]:
        if code not in catalog:continue
        kind,start=code.split(":")
        for p in range(max(1,int(start)-1),int(start)+9):
            if (kind,p) in labels:shortlisted[f"{kind}:{p}"]="、".join(labels[kind,p])[:400]
    if not shortlisted:return []
    selected=deepseek.ask('从这些原书页的条目中选择能回答问题的至多5页。返回JSON {"pages":["书:页"]}。',{"问题":query,"候选":shortlisted},stage="目录选页",temperature=0,max_tokens=140)
    result=[]
    for code in selected.get("pages",[])[:5]:
        if code in shortlisted:
            kind,page=code.split(":")
            for layout in (False,True):
                item=material(kind,int(page),layout)
                if item:result.append(item)
    return result

