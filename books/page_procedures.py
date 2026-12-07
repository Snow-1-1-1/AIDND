from collections import Counter, defaultdict
from functools import lru_cache
import re
import sqlite3
from contextlib import closing
from books import library


@lru_cache(maxsize=1)
def _inline_titles(signature):
    found=defaultdict(list)
    heading=re.compile(r"(?m)^([\u3400-\u9fff]{3,16})\s+[A-Z][A-Za-z '’:,–-]{3,100}(?=[（(。\n])")
    with closing(sqlite3.connect(library.DB)) as db:
        for sid,kind,name,text in db.execute("SELECT id,kind,name,text FROM records WHERE kind IN ('phb','dmg')"):
            heads=list(heading.finditer(text))
            for i,m in enumerate(heads):
                if m[1] in name:continue
                end=heads[i+1].start() if i+1<len(heads) else len(text)
                found[m[1]].append((kind,sid,text[m.start():min(end,m.start()+1250)].strip()))
    return found

def procedures(q,books):
    library.prepare()
    result={}
    titles=_inline_titles(library._ready)
    for name in sorted((n for n in titles if n in q),key=len,reverse=True):
        for kind,sid,body in titles[name]:
            if kind not in books or sid in result:continue
            if len(result)>=4:break
            h=library.read(sid)
            if h:result[sid]={**h,"text":body}
    targets=[]
    contextual=[]
    if "phb" in books:
        if re.search(r"法术.{0,8}豁免|豁免.{0,7}法术",q) and re.search(r"DC|难度|计算|怎么算|公式",q,re.I):
            contextual.append("phb:r205-142")
        if "野蛮人" in q and re.search(r"速度|移动.{0,8}(?:加|提升|变快)|能走多远",q):
            contextual.append("phb:r49-163")
        if re.search(r"已知法术|法术位|学.{0,6}环|几环|施法能力",q):
            for name,ref in (("诡术师","phb:r98-1052"),("奥法骑士","phb:r75-1084")):
                if name in q:contextual.append(ref)
    if re.search(r"物质位面|妖精荒野|堕影冥界|内层位面|外层位面|以太位面|星界",q):
        if "phb" in books and re.search(r"宇宙图|位面图|大轮图|图里|图中|图上",q):
            contextual.append("phb:i303")
        if "dmg" in books and re.search(r"默认宇宙|预设宇宙|分类|哪一类|哪个类别|哪些组别",q):
            contextual.append("dmg:r35-784")
    for sid in contextual:
        if hit:=library.read(sid):result.setdefault(sid,hit)
    if "dmg" in books and re.search(r"冒犯|挽回|化解|补救|重试|再试",q) and re.search(r"态度|敌对|交涉|游说|魅力|关系|失礼|冒犯",q):
        targets.append(("dmg","是否重复 Repeat?"))
    if "phb" in books and re.search(r"兼|多职业|多职|跨职",q) and re.search(r"法术|施法|准备",q):
        targets.append(("phb","兼职施法者：对应施法等级拥有的法术位"))
        # Prefer the continuous printed section, which also covers known and
        # prepared spells and pact magic, to an arbitrary window in a whole page.
        with closing(sqlite3.connect(library.DB)) as db:
            row=db.execute("SELECT id FROM records WHERE kind='phb' AND name LIKE '施法Spellcasting%' AND text LIKE '%兼职职业分别%'").fetchone()
        if row:
            h=library.read(row[0]);result[h["id"]]=h
    for kind,term in targets:
        for h in library.lookup(term,[kind],1):result.setdefault(h["id"],h)
    return list(result.values())
