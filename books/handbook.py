import unicodedata
"""Locate and verify public 2014 handbook passages."""
from functools import lru_cache
from contextlib import closing
import re,sqlite3,unicodedata
from books import library


PUBLIC_BOOKS = ("phb", "dmg", "monster", *library.OPTIONAL)


_QUOTES=str.maketrans({**dict.fromkeys("“”「」『』", chr(34)), **dict.fromkeys("‘’", chr(39)), **dict.fromkeys("*_`",None)})

def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).translate(_QUOTES)).casefold()


def lookup(query, kinds, limit):
    return getattr(library, "lookup", library.search)(query,kinds=kinds,limit=limit)


def focus(hit, query, cap=2000):
    """Present relevant windows of long sections; keep coordinates in the original."""
    body = hit["text"]
    if len(body)<=cap:
        return hit
    words = set(library._terms(query))
    chunks = [(i,body[i:i+650]) for i in range(0,len(body),550)]
    ranked = sorted(chunks,key=lambda c:sum(k in c[1].casefold() for k in words),reverse=True)
    pieces = sorted(dict([chunks[0],*ranked[:max(1,cap//650-1)]]).items())
    return {**hit,"text":"\n[…]\n".join(v for _,v in pieces)}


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


def spell_references(text, limit=5):
    sources=dict.fromkeys(s for _,_,s in spell_mentions(text))
    return [h for sid in list(sources)[:limit] if (h:=library.read(sid))]


def requested_books(question):
    found=tuple(k for k in PUBLIC_BOOKS if library.LABELS[k] in question or re.search(r"(?<![a-z])"+k+r"(?![a-z])",question,re.I))
    return found or PUBLIC_BOOKS


def proof(raw, hits):
    by_id = {h["id"]:h for h in hits}
    result=[]
    if not isinstance(raw,list):
        raise ValueError("需要逐条证据")
    for p in raw:
        if not isinstance(p,dict):
            raise ValueError("证据格式异常")
        h=by_id.get(p.get("id"))
        quote=p.get("quote")
        if not h or not isinstance(quote,str) or len(normalize(quote))<3:
            raise ValueError("引用未逐字匹配本次检索的原文")
        if quote.strip() not in h["text"]:
            # Recover PDF layout differences while preserving continuous source text.
            src=h["text"];candidate=normalize(quote)
            mapping=[];chars=[]
            for i,ch in enumerate(src):
                for n in normalize(ch):
                    chars.append(n);mapping.append(i)
            start="".join(chars).find(candidate)
            if start>=0:
                quote=src[mapping[start]:mapping[start+len(candidate)-1]+1]
                result.append({"id":h["id"],"title":h["title"],"quote":quote})
                continue
            raise ValueError(f"引文必须逐字连续匹配标出的原文。请核对 {h['id']} 中的「{quote[:100]}」，从该条目复制直接支持裁定的短句。")
        result.append({"id":h["id"],"title":h["title"],"quote":quote.strip()})
    return result


def exact_clause(ref,quote):
    if not isinstance(quote,str):raise ValueError("请引用直接支撑本次法术用途的连续条文。")
    fold=normalize
    sought=fold(quote)
    chars=[];offsets=[]
    for i,char in enumerate(ref["text"]):
        for part in fold(char):
            chars.append(part)
            offsets.append(i)
    pos="".join(chars).find(sought)
    if len(sought)<5 or len(sought)>550 or pos<0:
        raise ValueError("请逐字引用该法术原文中说明此用途、限制或效果的一句。")
    start,end=offsets[pos],offsets[pos+len(sought)-1]+1
    evidence={"id":ref["id"],"title":ref["title"],"quote":ref["text"][start:end]}
    from books import spell_clauses
    if not ref["id"].startswith("phb:"):return evidence
    name=ref["text"].splitlines()[1].split()[0]
    for row in spell_clauses.clauses_for(name):
        if any(p["start"]<=start and p["end"]>=end for p in row["parts"]):
            evidence["clause_id"]=row["id"]
            break
    return evidence


def render_passages(question,hits,selected,notice=""):
    refs=[]
    snippets=[]
    for h in hits:
        window=focus(h,question,1100)["text"]
        lines=[line for line in window.splitlines() if line.strip() and not line.startswith(("〔PDF p","[…]"))]
        if not lines:continue
        body="\n".join(lines)[:350].strip()
        if not body:continue
        # Keep the exact displayed passage so an excerpt can be opened and
        # checked even while the provider is unavailable.
        quote=next((line for line in lines if len(line.strip())>=8),lines[0])
        if selected and len(lines)>1:
            real=h["text"]
            start=real.find(lines[1],real.find(lines[0])+len(lines[0]))
            if start>=0:
                end=real.find("。",start)
                quote=real[start:min(start+180,end+1 if end>=start else start+140)].strip()
        refs.append({"id":h["id"],"title":h["title"],"quote":quote})
        snippets.append(f"{h['title']} [{len(refs)}]\n{body}")
    heading=notice+"\n\n" if notice else ""
    return heading+("本地检索到以下原书片段。\n\n"+"\n\n".join(snippets) if snippets else "请输入更具体的书名、页码或条目名称来定位原文。"),refs
