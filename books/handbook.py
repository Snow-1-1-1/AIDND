from books.passages import focus, render_passages
"""Locate and verify public 2014 handbook passages."""
from books.spell_index import PUBLIC_BOOKS, _spell_index, spell_mentions, requested_books
import unicodedata
from functools import lru_cache
from contextlib import closing
from books import library, handbook_titles, page_overview
import re
import sqlite3


_QUOTES=str.maketrans({**dict.fromkeys("“”「」『』", chr(34)), **dict.fromkeys("‘’", chr(39)), **dict.fromkeys("*_`",None)})

def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).translate(_QUOTES)).casefold()


def lookup(query, kinds, limit):
    return getattr(library, "lookup", library.search)(query,kinds=kinds,limit=limit)




def spell_references(text, limit=5):
    sources=dict.fromkeys(s for _,_,s in spell_mentions(text))
    return [h for sid in list(sources)[:limit] if (h:=library.read(sid))]


@lru_cache(maxsize=2)
def english_spell_map(signature):
    from books.catalog import spell_details
    known=set(spell_details().keys())
    mapping={}
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT name FROM records WHERE kind='phb' AND start BETWEEN 211 AND 289")
        for (title,) in rows:
            m=re.match(r"^([\u3400-\u9fff·/]+)\s*([A-Za-z][A-Za-z'’/\- ]*?)\s+(?:\d+环|戏法|防护|咒法|预言|附魔|塑能|幻术|死灵|变化)",title)
            if not m:continue
            cn=m[1]
            if cn in known:
                eng=re.sub(r"\s+"," ",m[2].replace("’","'")).strip().lower()
                mapping[eng]=cn
    return mapping


def resolve_spell_name(value, aliases=None):
    """Resolve Chinese, alias, glossed, or English PHB spell names to canonical Chinese."""
    if not isinstance(value,str):return ""
    clean=value.strip().strip("「」《》“”\"'")
    if not clean:return ""
    from books.catalog import spell_details
    known=spell_details()
    alias_map=aliases or {}
    if clean in known:return clean
    if clean in alias_map:return alias_map[clean]
    base=re.split(r"[（(]",clean,maxsplit=1)[0].strip()
    if base in known:return base
    if base in alias_map:return alias_map[base]
    library.prepare()
    eng_map=english_spell_map(library._ready)
    for phrase in re.findall(r"[A-Za-z][A-Za-z'’/\- ]*",clean):
        key=re.sub(r"\s+"," ",phrase.replace("’","'")).strip().lower()
        if key in eng_map:return eng_map[key]
    return clean


def proof(raw, hits, *, optional_statblocks=()):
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
            # Indexed excerpts can carry a third, numeric chunk component.
            kind, _, coordinates=h["id"].partition(":")
            line, _, chunk=coordinates.partition(":")
            stat_line=quote.strip().lstrip("> ").strip()
            if (f"{kind}:{line}" in optional_statblocks and (not chunk or chunk.isdecimal())
                    and kind in {"monster","mpmm","ftd","bgg"}
                    and stat_line.startswith(("**先攻**","**先攻加值**","**Initiative**"))
                    and all(ch in "+-−()（）0123456789 ：:" for ch in stat_line.split("**",2)[-1])):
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




@lru_cache(maxsize=2)
def _feat_index(signature):
    from books.feat_catalog import FEATS
    result={}
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT id,name FROM records WHERE kind='phb' AND start BETWEEN 165 AND 170").fetchall()
    for sid,title in rows:
        name=re.split(r"[a-z]",title,flags=re.I)[0].strip()
        if name in FEATS:result[name]=sid
    from books.supplements import SOURCES
    result.update({name:sid for (kind,name),sid in SOURCES.items() if kind=="feat"})
    return result

def feat_references(text,owned=()):
    library.prepare()
    return [library.read(sid) for name,sid in _feat_index(library._ready).items()
            if name in text and ("专长" in text or name in owned or text.strip()==name)]


def query_hits(question, extra=(), *, anticipated=lambda text: (), inspiration=lambda text: ()):
    from books import spell_options, dmg_facts, page_procedures, handbook_equipment, source_context, book_tables
    if page_overview.markdown_page(question,standalone=False):return []
    cleaned = re.sub(r"^(查规则|查手册|查条文|规则咨询)[：:\s]*","",question)
    books=requested_books(question)
    named=handbook_titles.groups(question,books)
    if named and not extra and handbook_titles.heading_only(question):
        return handbook_titles.readings(named,limit=15)
    combined={}
    if "phb" in books and not re.search(r"第\s*\d+\s*页",cleaned):
        combined.update((h["id"],h) for h in spell_options.references(cleaned))
        for start,_,sid in spell_mentions(cleaned):
            if re.search(r"(?:施展|施放|吟唱|释放)(?:了)?\s*[《「“]?$",cleaned[:start]):
                combined[sid]=library.read(sid)
    combined.update((h["id"],h) for h in handbook_titles.readings(named))
    if not re.search(r"第\s*\d+\s*页",question):
        combined.update((h["id"],h) for h in inspiration(cleaned) if h["kind"] in books)
        if "dmg" in books:
            combined.update((h["id"],h) for h in dmg_facts.references(cleaned) if h["kind"] in books)
        if "phb" in books:
            if re.search(r"几环|最高环阶|法术位",cleaned) and re.search(r"[0-9一二三四五六七八九十]+\s*级",cleaned):
                from books.catalog import CLASS
                for job in CLASS:
                    if job in cleaned:
                        table=next((h for h in lookup(job+"职业表",["phb"],4)
                                    if h["title"].replace("游荡着","游荡者").endswith(job+"职业表")),None)
                        if table:combined.setdefault(table["id"],table)
            combined.update((h["id"],h) for h in handbook_equipment.references(cleaned))
            for ref in anticipated(cleaned):
                if hit:=library.read(ref):combined[ref]=hit
            combined.update((h["id"],h) for h in feat_references(cleaned))
        combined.update((h["id"],h) for h in page_procedures.procedures(cleaned,books))
        combined.update((h["id"],h) for h in book_tables.table_evidence(cleaned) if h["kind"] in books)
        for h in source_context.supplement(cleaned,list(combined.values())):
            if h["kind"] in books:combined.setdefault(h["id"],h)
        if "phb" in books:
            combined.update((h["id"],h) for h in spell_references(cleaned))
    for q in [*extra,cleaned]:
        for hit in lookup(q,books,5):
            combined.setdefault(hit["id"],hit)
            fig=hit.get("figure")
            if fig:
                record=library.read(fig["id"])
                if record:combined.setdefault(record["id"],record)
    return [hit for hit in combined.values() if hit["kind"] in books][:15]


def original_passages(question, notice="", *, named=None, search=query_hits):
    selected=handbook_titles.groups(question,requested_books(question)) if named is None else named
    if selected and (choice:=handbook_titles.clarify(selected)):return choice
    if (named is None and not selected and set(requested_books(question))&{'phb','dmg'} and
            handbook_titles.quoted_subjects(question) and handbook_titles.raw_request(question)):
        labels='、'.join(handbook_titles.quoted_subjects(question))
        return f'所指书中的具名条目未匹配到“{labels}”。可以给我物理页码、章节名或另一个标题写法。',[]
    hits=handbook_titles.readings(selected) if selected else search(question)[:3]
    return render_passages(question,hits,selected,notice)


def named_reading(question,recent=(), *, render=original_passages):
    """Explicit requests for public reading and replies to a confirmed library menu."""
    wealth=re.fullmatch(r"(?:请问|请查一下)?([\u4e00-\u9fff]{2,5}?)(?:的)?(?:起始财富|起始资金|起始金币)(?:是多少|有多少|怎么算|怎么掷|范围是多少)[？?。]?",question.strip())
    if wealth:
        from books.catalog import CLASS
        from books.class_evidence import wealth_rule
        job=wealth[1]
        if job in CLASS:
            count,multiplier,source=wealth_rule(job)
            formula=f"{count}d4"+(f" × {multiplier}" if multiplier!=1 else "")
            return f"{job}选择职业起始财富时掷 {formula}，可得 {count*multiplier} 至 {4*count*multiplier} 金币。",[source]
    appendix=re.fullmatch(r"(?:请)?(?:查看|打开|读一下|查)(?:《?凡戴尔的失落矿坑》?|战役|模组)?附录[AaＡ]?\s*(?:里|中|的|[：: ])*[《「“]?([^《》「」“”，。！？?]{1,65}?)[》」”]?(?:的)?(?:原文|条目)?[。？?]?",question.strip())
    if appendix:
        name=appendix[1].strip()
        for hit in library.lookup(name,["campaign"],4):
            if not library.adventure_item_entry(hit):continue
            title=hit["text"].splitlines()[0].removeprefix("#### ")
            names=re.fullmatch(r"(.+?)\s+((?:\+1 )?[A-Za-z].*)",title)
            if names and any(library.book_index.compact(name)==library.book_index.compact(n) for n in names.groups()):
                quote=next((line for line in hit["text"].splitlines()[1:] if line.strip()),title)
                return hit["text"],[{"id":hit["id"],"title":hit["title"],"quote":quote}]
        return f"魔法物品附录中没有找到名为“{name}”的条目。",[]
    if choice:=handbook_titles.followup(question,recent,render=render):return choice
    if handbook_titles.contents_request(question):
        library.prepare()
        pages=handbook_titles.contents_pages(str(library.DB),library._ready)
        headings=[];refs=[]
        for book in requested_books(question):
            if book not in pages:continue
            h=library.read(f'{book}:p{pages[book]}');headings.append(f'《{library.LABELS[book]}》目录 · PDF 第 {pages[book]} 页\n'+h['text'])
            refs.append({'id':h['id'],'title':h['title'],'quote':h['text'].splitlines()[0]})
        if refs:return '\n\n'.join(headings),refs
    if not handbook_titles.standalone_reading(question):return None
    if page_overview.markdown_page(question,standalone=False):return None
    return render(question)


def staff_rules(question):
    match=re.fullmatch(r"(?:查规则[：: ]*)?(蜘蛛法杖|防护法杖|魔法飞弹魔杖)(?:的)?(能施放哪些法术|可以施放哪些法术|有哪些法术|有几次充能|充能上限是多少|什么时候恢复充能|怎么恢复充能|用完充能会怎样)[？?。]?",question.strip())
    if not match:return
    item,topic=match.groups()
    hits=library.lookup(item,["campaign"],1)
    if not hits or not library.adventure_item_entry(hits[0]):return
    hit=hits[0]
    recovery=any(word in topic for word in ("恢复","用完"))
    quote=next((line for line in hit["text"].splitlines() if "充能" in line and
                (("黎明" in line or "黄昏" in line) if recovery else "持" in line and "法术" in line or "手持法杖" in line)),None)
    if quote:return quote+" [1]",[{"id":hit["id"],"title":hit["title"],"quote":quote}]
