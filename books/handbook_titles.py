"""Resolve a reader's named handbook heading and its printed parent sections."""
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
import re
import sqlite3
from typing import NamedTuple

from books import book_index
from books import library
from books import source_context
from books import source_sections


class Heading(NamedTuple):
    id: str
    book: str
    name: str
    trail: str
    start: int
    end: int
    ancestors: tuple


def _printed_aliases(title):
    names=book_index.aliases(title)
    # Split at the English gloss after the entire Chinese label. Capitalized
    # abbreviations can belong to that label (NPC 资料板 and 豁免DC).
    for sep in re.finditer(r"D&D\s+(?=[A-Z])|(?<![A-Za-z])[Aa]\s+(?=[A-Z])|[A-Z][a-z][A-Za-z]*|(?<=[\u3400-\u9fff])[a-z]{2,}",title):
        prefix=title[:sep.start()].strip()
        if not re.search(r"[\u3400-\u9fff]",prefix):continue
        if sep[0].strip()=='A' and title[sep.end():].startswith('Magic Item Table'):continue
        names.append(prefix)
        # Some English labels start with an abbreviation (e.g. NPC Stat Blocks).
        abbrev=re.search(r'\s+[A-Z][A-Z0-9&]+$',prefix)
        if abbrev:names.append(prefix[:abbrev.start()].strip())
        break
    return names


@lru_cache(maxsize=2)
def contents_pages(db_path,signature):
    with closing(sqlite3.connect(db_path)) as db:
        rows=db.execute("SELECT kind,number,text FROM pages WHERE kind IN ('phb','dmg') AND text LIKE '目录%'")
        return {book:n for book,n,t in rows if re.fullmatch(r'目录\s*(?:Contents)?',t.splitlines()[0].strip(),re.I)}


@lru_cache(maxsize=2)
def _verified_ranges(db_path,signature):
    with closing(sqlite3.connect(db_path)) as db:
        verified=source_sections.valid_catalog(db)
    return verified,{child for parent in verified for child in source_sections.CUTS.get(parent,())}


@lru_cache(maxsize=2)
def _catalog(db_path,signature):
    by_name=defaultdict(list)
    owners={h["id"]:job for job,features in source_context._catalogue()["features"].items() for _,h in features}
    with closing(sqlite3.connect(db_path)) as db:
        verified,_=_verified_ranges(db_path,signature)
        toc=contents_pages(db_path,signature)
        rows=db.execute("""SELECT id,kind,name,trail,start,end FROM records
            WHERE kind IN ('phb','dmg') AND instr(id,':r')>0 ORDER BY kind,start,rowid""")
        for sid,kind,name,trail,start,end in rows:
            if start==toc.get(kind) or re.fullmatch(r"第\s*\d+\s*页",name):continue
            if sid in verified:end=source_sections.RANGES[sid][-1][0]
            parent=[part for part in trail.split(" › ") if not re.fullmatch(r'目录\s*(?:Contents)?',part,re.I)]
            if parent and book_index.compact(parent[-1])==book_index.compact(name):parent.pop()
            if sid in owners and not any(owners[sid] in part for part in parent):parent.append(owners[sid])
            trail=" › ".join(parent)
            path=tuple(tuple(book_index.compact(x) for x in book_index.aliases(p)) for p in parent)
            row=Heading(sid,kind,name,trail,start,end,path)
            aliases=_printed_aliases(name)
            if sid in source_sections.EXISTING_TABLES:
                owner,names=source_sections.EXISTING_TABLES[sid]
                if owner in verified:aliases.extend(names)
            for key in dict.fromkeys(book_index.compact(a) for a in aliases):
                if key:by_name[key].append(row)
        for sid,(parent,name,aliases) in source_sections.TABLES.items():
            if sid not in verified or parent not in verified:continue
            n=source_sections.RANGES[sid][0][0]
            row=Heading(sid,sid[:3],name+"（表）",name+" › 表格",n,n,())
            # The printed caption can be identical to nearby prose. Keep both
            # choices under that caption and the qualified aliases for the table.
            for key in dict.fromkeys(book_index.compact(a) for a in (*aliases,*_printed_aliases(name))):
                by_name[key].append(row)
    return dict(by_name)


_QUOTED=re.compile(r'''“([^”\n]{1,100})”|「([^」\n]{1,100})」|‘([^’\n]{1,100})’|《([^》\n]{1,100})》|〈([^〉\n]{1,100})〉|『([^』\n]{1,100})』|"([^"\n]{1,100})"|(?<![a-zA-Z0-9])'([^\n]{1,100}?)'(?![a-zA-Z0-9])''')
_READ=r"(?:打开|只看|查看|查阅|查询|查一下|帮我查|给我看(?:看)?|想看|请贴出|^(?:请|麻烦)?查)"
_RAW=re.compile(_READ+r".{0,140}(?:原文|原条文|正文)|(?:打开|查看|只看)原文")
_NAMED=re.compile(r"(?:名叫|名为|叫做|叫作|里叫|中叫)\s*([^，。？！；,;?!]{1,90})")
_END=re.compile(r"(?:的原文|的条文|的规则(?:原文)?|这个条目|这一条原文|的这个条目|是怎么规定的|具体怎么说)")


def _names(question,catalog):
    labels={book_index.compact(x) for x in library.LABELS.values()}
    def norm(s):return book_index.compact(s)
    quoted=[norm(m.group(m.lastindex)) for m in _QUOTED.finditer(question)]
    names=[n for n in quoted if n in catalog and n not in labels]
    if names:return list(dict.fromkeys(names))
    if not (_RAW.search(question) or _NAMED.search(question) or _END.search(question)):return []
    for m in _NAMED.finditer(question):
        word=norm(m[1])
        matches=[k for k in catalog if word.startswith(k)]
        if matches:names.append(max(matches,key=len))
    for m in _END.finditer(question):
        lead=norm(question[:m.start()])
        matches=[k for k in catalog if lead.endswith(k)]
        if matches:names.append(max(matches,key=len))
    return list(dict.fromkeys(names))


def raw_request(question):
    # An explanation can ask for supporting evidence without asking to read
    # only the original text. Preserve the full question in that case.
    framing=_QUOTED.sub('标题',question)
    if re.search(r"为什么|差别|怎么(?:办|处理|判断)|分别|如果|能否|能不能|对比|比较|并(?:解释|告诉)|然后|随后|接着|顺便|(?:，|。|、|并)\s*(?:我(?:要|决定|试|施)|再(?:去|掷|施放|攻击))|(?:并|再|同时)(?:对.{1,16}?)?(?:施放|施展|掷骰|攻击|建卡|出发|付款)",framing):return False
    return bool(_RAW.search(framing))


def quoted_subjects(question):
    books={book_index.compact(s) for s in (*library.LABELS.values(),'PHB','DMG','MM')}
    return [m.group(m.lastindex) for m in _QUOTED.finditer(question) if book_index.compact(m.group(m.lastindex)) not in books]


def contents_request(question):
    residue=re.sub(r"(?:玩家手册|城主指南|PHB|DMG)|[《》〈〉「」『』“”‘’\"'\s，,：:？?。！!]+",'',question,flags=re.I)
    return bool(re.fullmatch(r'(?:请|麻烦)?(?:帮我|给我|我想)?(?:查(?:一下|看|阅)?|打开|看(?:看)?|只看|翻到)?(?:这本书|整本书|整本|全书|书中|书里)?的?(?:目录|章节目录|目录页)(?:的?原文)?',residue))


def standalone_reading(question):
    if not raw_request(question):return False
    if re.search(r'玩家手册|城主指南|规则书|查规则|查手册|查条文|原书|(?<![a-z])(?:PHB|DMG)(?![a-z])',question,re.I):return True
    return bool(quoted_subjects(question) and re.fullmatch(r'(?:请|麻烦)?(?:帮我|给我|我想)?(?:查(?:一下|看|阅)?|打开|看(?:看)?|想看|只看)\s*标题\s*(?:的)?(?:原文|正文)[。？！?\s]*',_QUOTED.sub('标题',question)))


def heading_only(question):
    return bool(re.search(r'''(?:这[一个项]*条目|这[一条段]*条文|这个标题|[”」’"'〉』》]的(?:条目|标题))(?:具体|究竟|原文)?(?:怎么说|写了什么|讲什么|是什么)[？?。 ]*$''',question))


def groups(question,books):
    if not (set(books)&{"phb","dmg"}) or not (_QUOTED.search(question) or _RAW.search(question) or _END.search(question) or _NAMED.search(question)):
        return {}
    library.prepare()
    catalog=_catalog(str(library.DB),library._ready)
    _,cuts=_verified_ranges(str(library.DB),library._ready)
    titles=_names(question,catalog)
    counting=re.search(r"同名|(?:几个|多少|几处).{0,12}标题|标题.{0,15}(?:几个|多少|几处)",question)
    if not counting and re.search(r'''(?:表格|骰表|表)[“「‘"'〈『]|[”」’"'〉』]\s*(?:的|这张|那张)?(?:表格|骰表|表)''',question):
        titles=[key+"表" if key+"表" in catalog and key+"表" in source_sections.TABLE_NAMES else key for key in titles]
    result={}
    scoped={}
    if len(books)>1:
        # Book qualifiers apply to following quoted titles until a new book is named.
        markers=list(re.finditer(r'玩家手册|城主指南|(?<![a-z])(?:PHB|DMG)(?![a-z])',question,re.I))
        previous=0;active=set()
        for quoted in _QUOTED.finditer(question):
            term=book_index.compact(quoted.group(quoted.lastindex))
            if term not in titles:continue
            announced={('phb' if m[0].lower() in ('玩家手册','phb') else 'dmg') for m in markers if previous<=m.start()<quoted.start()}
            if announced:active=announced
            if active:scoped.setdefault(term,set()).update(active)
            previous=quoted.end()
    for key in titles:
        # The title itself cannot disambiguate a homonym. Use ancestors named
        # elsewhere in the question, including English and Chinese headings.
        outside=_QUOTED.sub(lambda m:"" if book_index.compact(m.group(m.lastindex))==key else m.group(0),question)
        surrounding=book_index.compact(outside)
        if outside==question:
            lead,_,end=surrounding.rpartition(key)
            surrounding=lead+end
        page=re.search(r"第\s*(\d+)\s*页",question)
        ranked=[]
        for row in catalog[key]:
            if row.book not in scoped.get(key,books) or page and not row.start<=int(page[1])<=row.end:continue
            score=sum(max((min(28,len(alias)) for alias in part if len(alias)>=2 and alias in surrounding),default=0) for part in row.ancestors)
            ranked.append((score,row))
        if ranked:
            # Prefer printed headings to verified quoted words or cells, but
            # preserve the latter as direct lookup terms when used on their own.
            printed=[item for item in ranked if item[1].id not in cuts]
            if printed and not counting:ranked=printed
            top=max(score for score,_ in ranked)
            tied=[row for score,row in ranked if score==top]
            # A named section and its verified continuation refer to one printed heading.
            fragments={library.RULE_CONTINUATIONS[r.id][0] for r in tied if r.id in library.RULE_CONTINUATIONS}
            result[key]=[r for r in tied if r.id not in fragments]
    return result


def readings(selected,limit=8):
    """Leave space for multiple titles in comparisons."""
    queues=[list(rows) for rows in selected.values()]
    found=[]
    while len(found)<limit and any(queues):
        for queue in queues:
            if queue and len(found)<limit:
                row=queue.pop(0)
                if row.id not in found:found.append(row.id)
    return [hit for sid in found if (hit:=library.read(sid))]


def clarify(selected):
    if len(selected)!=1:return None
    key,rows=next(iter(selected.items()))
    if len(rows)<2:return None
    options=[];evidence=[]
    for row in rows:
        parent=" › ".join(row.trail.split(" › ")[-2:])
        options.append(f"《{library.LABELS[row.book]}》第 {row.start} 页 · {parent or row.name}")
        hit=library.read(row.id)
        quote=next((line.strip() for line in hit["text"].splitlines() if line.strip()),"")
        if quote:evidence.append({"id":row.id,"title":hit["title"],"quote":quote})
    if len(set(options))!=len(rows):
        for i,row in enumerate(rows):
            h=library.read(row.id)
            brief=next((s.strip() for s in h["text"].splitlines()[1:] if len(s.strip())>=4),"")
            if brief:options[i]+=" · "+brief[:36]
    return "“"+key+"”在本地索引有多处同名记录。你想读哪一处？\n\n"+"\n".join(f"{i}. {p}" for i,p in enumerate(options,1)),evidence


def followup(text,recent,*,render=None):
    if render is None:
        render = render_selection
    if len(recent)<2 or len(text)>60:return None
    msg=recent[-1]
    if msg.get("role")!="assistant":return None
    prompt=re.match(r"^“([^”\n]+)”在(?:本地索引有多处同名记录|原书有多处同名条文)。你想读哪一处？",msg.get("text",""))
    if not prompt:return None
    if re.search(r"攻击|施展|施放|建卡|移动|出发|不看|算了|另外|顺便|然后",text):return None
    from books import spell_index as handbook
    original=recent[-2].get("text","")
    books=tuple(k for k in handbook.requested_books(original) if k in handbook.requested_books(text))
    shown={p.get("id") for p in msg.get("evidence",[])}
    if not shown:
        pages={(book,int(page)) for book,page in re.findall(r"《([^》]+)》第\s*(\d+)\s*页",msg["text"])}
        shown={r.id for rows in groups(original,books).values() for r in rows if (library.LABELS[r.book],r.start) in pages}
    before={key:[row for row in rows if row.id in shown]
            for key,rows in groups("“"+prompt[1]+"”",books).items()}
    if number:=re.fullmatch(r"(?:我选|请看|打开|选)?第?\s*(\d+|[一二三四五六七八九十]+|最后一?)\s*(?:项|条|个)[。！! ]*",text.strip()):
        rows=before.get(prompt[1],[])
        n=number[1]
        digits="零一二三四五六七八九"
        if n.startswith('最后'):idx=len(rows)
        elif n.isdecimal():idx=int(n)
        elif "十" in n:
            tens,_,ones=n.partition("十")
            idx=(digits.find(tens) if tens else 1)*10+(digits.find(ones) if ones else 0)
        else:idx=digits.find(n)
        if 1<=idx<=len(rows):
            return render(text,named={prompt[1]:[rows[idx-1]]})
        if rows:return clarify({prompt[1]:rows})
    after=groups(text+" “"+prompt[1]+"”",books)
    after={key:[r for r in rows if r in before.get(key,[])] for key,rows in after.items()}
    if not any(after.values()) or sum(map(len,after.values()))>=sum(map(len,before.values())) and not re.search(r"第\s*\d+\s*页",text):
        return None
    return render(text,named=after)


def render_selection(text, *, named):
    from books.passages import render_passages
    return render_passages(text, readings(named), named)
