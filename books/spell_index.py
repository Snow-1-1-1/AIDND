import re
from functools import lru_cache
import sqlite3
from contextlib import closing
from books import library


PUBLIC_BOOKS = ("phb", "dmg", "monster", *library.OPTIONAL)

@lru_cache(maxsize=2)
def _spell_index(signature):
    from books.catalog import SPELL_NAMES, spell_details
    entries={}
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT id,name,start FROM records WHERE kind='phb' AND start BETWEEN 211 AND 289 AND instr(substr(text,1,260),'施法时间')>0 ORDER BY rowid").fetchall()
    details=spell_details()
    for source,title,page in rows:
        chinese,sep,rest=re.match(r"^([^A-Za-z]*)([A-Za-z]?)(.*)$",title).groups()
        chinese=chinese.strip().replace("／","/")
        if chinese in details and details[chinese]["page"]==page:
            entries[chinese]=source
            english=re.split(r"[\d\u3400-\u9fff（(]",sep+rest)[0].strip().casefold()
            if english:entries[english]=source
    entries.update({name:meta["source"] for name,meta in details.items() if "source" in meta})
    for alias,canonical in SPELL_NAMES.items():
        if canonical in entries:entries[alias]=entries[canonical]
    return entries

def spell_mentions(text):
    library.prepare()
    normalized=text.casefold().replace("／","/")
    spans=[]
    for name,source in _spell_index(library._ready).items():
        if name not in normalized:continue
        pattern=r"(?<![a-z])"+re.escape(name)+r"(?![a-z])" if name.isascii() else re.escape(name)
        spans.extend((m.start(),m.end(),source) for m in re.finditer(pattern,normalized))
    return [(a,b,s) for a,b,s in sorted(set(spans))
            if not any(x<=a and y>=b and y-x>b-a for x,y,_ in spans)]

def requested_books(question):
    found=tuple(k for k in PUBLIC_BOOKS if library.LABELS[k] in question or re.search(r"(?<![a-z])"+k+r"(?![a-z])",question,re.I))
    return found or PUBLIC_BOOKS
