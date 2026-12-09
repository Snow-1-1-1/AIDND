"""Read local printed tables by column and row, with reversible evidence IDs.

A hit is a view of a source-derived table. Its ID opens the complete table via
library.read, and its 'sources' link to the underlying local sections/pages.
Nothing in this module draws a die or changes the state of a game.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
import re
import sqlite3
import subprocess
import unicodedata
import xml.etree.ElementTree as ET

from books import library
from books.catalog import CASTER, SPELL_NAMES


def compact(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).casefold()


def integer(s):
    s = s.strip()
    if s.isdecimal():
        return int(s)
    digits = "零一二三四五六七八九"
    s = s.replace("两", "二").replace("〇", "零")
    if s == "百" or s == "一百":
        return 100
    if "十" in s:
        left, right = s.split("十")
        return (digits.index(left) if left else 1) * 10 + (digits.index(right) if right else 0)
    return digits.index(s) if len(s) == 1 and s in digits else None


NUM = r"(?:[0-9]{1,3}|一百|[一二三四五六七八九]?十[一二三四五六七八九]?|[零一二两三四五六七八九])"
SPAN = r"\d{1,3}(?:\s*[~～—–−至-]\s*\d{1,3})?"
ROW = re.compile(fr"^({SPAN})\s+(.+)")
DIE = re.compile(r"^(\d*)d(100|20|12|10|8|6|4)\s+(.+)",re.I)
MARK = re.compile(r"^〔PDF p(\d+)〕$")


def bounds(label, upper=100):
    values = [int(c) for c in re.findall(r"\d+", label)]
    return tuple((n or upper) for n in (values[0], values[-1]))


def rolled_face(q):
    patterns = (
        fr"(?:d(?:100|20|12|10|8|6|4)|百分骰)(?:的?(?:骰面|点数|结果|结果是|总数)|[，,、:：=]|掷|投|骰|出|得|到|为|是|了)*({NUM})(?!\d)",
        fr"(?:掷出|投出|骰出|掷得|骰面|点数|结果为|结果是|表上的|表上掷|摇出|扔出|掷到了|掷到)(?:了|是|为|等于|=|：|:)?({NUM})",
        fr"(?:骰|掷|投)({NUM})(?![dD天日环])",
    )
    for pat in patterns:
        match=re.search(pat,q,re.I)
        if match:
            value=integer(match[1])
            return 100 if match[1]=="00" else value
    return None


@dataclass
class Table:
    id: str
    title: str
    sources: tuple
    start: int
    end: int
    columns: tuple
    rows: list
    notes: tuple = ()
    die: int = 0
    right_column_start: int | None = 0

    def hit(self, rows=None, extra=()):
        values=self.rows if rows is None else rows
        body=[self.title, " ｜ ".join(self.columns), *(" ｜ ".join(row) for row in values), *self.notes]
        kind=self.id.split(":")[0]
        pages=str(self.start) if self.end==self.start else f"{self.start}–{self.end}"
        result={"id":self.id,"kind":kind,"title":f"{library.LABELS[kind]} · PDF 第 {pages} 页 · {self.title}（原表行列）",
                "start":self.start,"end":self.end,"text":"\n".join(body),"sources":list(self.sources)}
        if extra:
            result["selection"]="；".join(extra)
        return result


def db_rows(sql, args=()):
    library.prepare()
    with closing(sqlite3.connect(library.DB)) as db:
        return db.execute(sql,args).fetchall()


def source(name, kind):
    library.prepare()
    return _source(library._ready,name,kind)


@lru_cache(maxsize=64)
def _source(signature,name,kind):
    rows=db_rows("select id from records where kind=? and name like ? order by length(name),rowid",
                 (kind,name+"%"))
    return library.read(rows[0][0]) if rows else None


def local_tables():
    library.prepare()
    return _local_tables(library._ready)


@lru_cache(maxsize=2)
def _local_tables(signature):
    result={}
    def keep(t):
        result[t.id]=t
    src=source("生成法术位","phb")
    if src:
        text=src["text"]
        header=re.search(r"(?m)^(法术位环阶)\s+(术法点消耗)$",text)
        rows=re.findall(r"(?m)^([1-9] 环) (\d+)$",text)
        if header and rows:
            keep(Table("phb:t-flex","生成法术位", (src["id"],),src["start"],src["end"],header.groups(),rows))
    src=source("物件护甲等级","dmg")
    if src and "材质 AC 材质 AC" in src["text"]:
        lines=src["text"].split("材质 AC 材质 AC\n",1)[1].split("生命值",1)[0].splitlines()
        cells=[(name.strip(),ac) for line in lines for name,ac in re.findall(r"([^\d]+?)\s+(\d+)(?=\s|$)",line)]
        if len(cells)>=2:
            keep(Table("dmg:t-object-ac","物件护甲等级", (src["id"],),src["start"],src["end"],("材质","AC"),cells))
    src=source("对话反应","dmg")
    if src:
        rows=[]
        attitude=None
        for line in src["text"].splitlines():
            h=re.fullmatch(r"DC (.+?)生物的反应",line)
            cell=re.fullmatch(r"(\d+) (.+)",line)
            if h:
                attitude=h[1]
            elif attitude and cell:
                rows.append((attitude,cell[1],cell[2]))
            elif attitude:
                break
        if rows:
            keep(Table("dmg:t-reaction","对话反应",(src["id"],),src["start"],src["end"],("当前态度","DC","生物的反应"),rows))
    src=source("传送术Teleport","phb")
    if src:
        lines=src["text"].splitlines()
        i=next((j for j,v in enumerate(lines) if v.startswith("熟悉程度 遇难 ")),None)
        if i is not None:
            cols=lines[i].split()
            rows=[]
            for line in lines[i+1:]:
                parts=line.split()
                if len(parts)!=len(cols) or not all(re.fullmatch(fr"{SPAN}|—",v) for v in parts[1:]):
                    break
                present=sorted(bounds(v) for v in parts[1:] if v!="—")
                if not partition(present,1,100):
                    break
                rows.append(parts)
            if rows:keep(Table("phb:t-teleport","传送术", (src["id"],),src["start"],src["end"],cols,rows))
    for tab in treasure_tables():
        keep(tab)
    for tab in spell_grant_tables():
        keep(tab)
    for tab in dice_tables():
        keep(tab)
    src=source("经营生意","dmg")
    if src and "d100+日数 结果" in src["text"]:
        before,after=src["text"].split("d100+日数 结果",1)
        rule=before[before.find("角色骰一次百分骰"):before.rfind("经营生意 Running")].replace("\n","")
        rows=[]
        for line in after.strip().splitlines():
            m=re.match(fr"^({SPAN}(?: 或更高)?) (.+)",line)
            if m:rows.append([m[1],m[2]])
            elif rows:rows[-1][1]+=line
        if rule and rows:
            keep(Table("dmg:t-business","经营生意",(src["id"],),src["start"],src["end"],
                       ("d100+日数","结果"),rows,(rule,)))
    return result


def partition(ranges,first,last):
    expected=first
    for lo,hi in ranges:
        if lo!=expected or hi<lo:
            return False
        expected=hi+1
    return expected==last+1


def treasure_tables():
    """The local hoards are full-width tables. Poppler layout preserves the
    precious-stones and magic-item column boundary even when raw lines wrap."""
    for n,layout in db_rows("select number,text from layouts where kind='dmg' and text like '%宝藏：挑战等级%'"):
        blocks=re.split(r"(?m)^((?:个体|库藏)宝藏：挑战等级\s*\d+(?:~\d+|\+))[ \t]*$",layout)
        for title,body in zip(blocks[1::2],blocks[2::2]):
            band=re.search(r"\d+",title)[0]
            hoard=title.startswith("库藏")
            lines=[line for line in body.splitlines() if line.strip()]
            heading=next((i for i,s in enumerate(lines) if s.lstrip().startswith("d100")),None)
            if heading is None:continue
            cols=lines[heading].split()
            sources=(f"dmg:p{n}:layout",)
            base=f"dmg:t-{'hoard' if hoard else 'individual'}-{band}"
            if hoard and heading>=2:
                coin_header=lines[heading-2].split()
                coin_values=lines[heading-1].split()
                if coin_values[0]=="钱币" and len(coin_values)==len(coin_header)+1:
                    coins=list(zip(coin_header,coin_values[1:]))
                    notes=[]
                    for denomination,value in coins:
                        formula=re.fullmatch(r"(\d+)d(\d+)x(\d+)（(\d+)）",value)
                        if formula:
                            dice,sides,mul,printed=map(int,formula.groups())
                            if int(dice*(sides+1)*mul/2)!=printed:
                                notes.append(f"{denomination} 列印刷的骰式与括号平均数有出入，保留原页两项供核对。")
                    yield Table(base+"-coins",title+" · 钱币",sources,n,n,("币种","骰式（原书平均值）"),coins,tuple(notes))
            rows=[]
            for physical in lines[heading+1:]:
                line=physical.strip()
                m=ROW.match(line)
                if not m:break
                if hoard:
                    parts=re.split(r"\s{2,}",line)
                else:
                    parts=line.split()
                    if len(parts)!=len(cols):
                        # The physical renderer can suppress a dash. The local
                        # PDF's independent content-stream extraction retains it.
                        centers=[(h.start()+h.end())/2 for h in re.finditer(r"\S+",lines[heading])]
                        cells=["（空白）"]*len(cols)
                        for token in re.finditer(r"\S+",physical):
                            x=(token.start()+token.end())/2
                            j=min(range(len(cols)),key=lambda i:abs(x-centers[i]))
                            if cells[j]!="（空白）":break
                            cells[j]=token[0]
                        else:
                            parts=cells
                if len(parts)!=len(cols):break
                rows.append(parts)
            if partition([bounds(r[0]) for r in rows],1,100):
                yield Table(base,title,sources,n,n,cols,rows,die=100)


def dice_tables():
    sql="""select id,name,start,end,text from records where kind in ('phb','dmg')
           and (text like '%d100%' or text like '%d20%' or text like '%d12%'
                or text like '%d10%' or text like '%d8%' or text like '%d6%' or text like '%d4%')"""
    for sid,name,start,end,body in db_rows(sql):
        lines=body.splitlines()
        p=start
        for pos,line in enumerate(lines):
            marker=MARK.match(line)
            if marker:p=int(marker[1])
            m=DIE.fullmatch(line.strip())
            if not m:continue
            count,sides=int(m[1] or 1),int(m[2])
            if pos+1>=len(lines) or not ROW.match(lines[pos+1]):continue
            first=ROW.match(lines[pos+1])[1]
            if bounds(first,sides)[0]!=count:continue
            colheads=re.split(fr"\s+{m[1]}d{m[2]}\s+",m[3],flags=re.I)
            if len(colheads)>2 or len(set(colheads))!=1:continue
            if colheads[0].startswith(("CP SP","宝石或艺术品")):continue
            title=(lines[pos-1].strip() if pos else name)
            if title.isascii() and pos>=2:
                prev=lines[pos-2].strip()
                if re.search(r"[\u3400-\u9fff]",prev) and len(prev)<60 and not re.search(r"[，。；]",prev):
                    title=prev+" "+title
            if MARK.match(title) or len(title)>80 or re.search(r"[。！？]$|[。；].{0,65}下表",title) or not title:
                title=name
            parsed=parse_dice_lines(lines[pos+1:],line,len(colheads),count,sides)
            if parsed is None:continue
            rows,last_page,right_start=parsed
            yield Table(f"{sid.replace(':r',':t-dice-')}-{pos}",title,(sid,),p,last_page or p,
                        (f"{m[1]}d{sides}",colheads[0]),rows,die=count*sides,right_column_start=right_start)


def parse_dice_lines(lines,header,ncol,count,sides):
    entries={}
    final=count*sides
    last_key=None
    last_left=None
    page=0
    first_right=None
    for i,line in enumerate(lines):
        marker=MARK.match(line)
        if marker:
            if len(entries) and max(v[0] for v in entries.values())>=final:break
            page=int(marker[1])
            continue
        if line==header or not line.strip() or re.fullmatch(r"\d{1,3}",line):continue
        if DIE.match(line):break
        match=ROW.match(line)
        if not match:
            if last_key is None:break
            if ncol==2:
                # One column can wrap while the adjacent column starts a new
                # die range on the very same physical line (e.g. DMG p227).
                nxt=re.search(fr"\s+({SPAN})\s+(.+)$",line)
                if not nxt or last_left is None:break
                lo,hi=bounds(nxt[1],sides)
                if lo in entries or hi<lo or hi>final:break
                if first_right is None:first_right=lo
                entries[last_left][2]+=" "+line[:nxt.start()].strip()
                entries[lo]=[hi,nxt[1],nxt[2].strip()]
                continue
            if max(v[0] for v in entries.values())==final:
                if i+1<len(lines) and DIE.match(lines[i+1]):break
                if (re.search(r"[。！？）)”]$",entries[last_key][2]) or len(entries[last_key][2])<12
                       or re.search(r"[A-Za-z]{3,}",line) and not re.search(r"[。；，]",line) or len(line)>90):break
            if len(line)>100:break
            entries[last_key][2]+=" "+line.strip()
            continue
        chunks=[(match[1],match[2])]
        if ncol==2:
            last_left=bounds(match[1],sides)[0]
            second=re.search(fr"\s+({SPAN})\s+(\D.+|\D)$",match[2])
            if second:
                chunks=[(match[1],match[2][:second.start()]),(second[1],second[2])]
                if first_right is None:first_right=bounds(second[1],sides)[0]
        dup=False
        for label,value in chunks:
            lo,hi=bounds(label,sides)
            if lo in entries or not count<=lo<=hi<=final or not value.strip():
                dup=True
                break
            entries[lo]=[hi,label,value.strip()]
            last_key=lo
        if dup:break
        if ncol==2 and partition([(k,v[0]) for k,v in sorted(entries.items())],count,final):
            break
    pairs=sorted(entries.items())
    if not partition([(lo,v[0]) for lo,v in pairs],count,final):return None
    return [(v[1],v[2]) for _,v in pairs],page,(first_right if ncol==2 else 0)


def spell_grant_tables():
    heads=re.compile(r"^(法术环阶|(?:圣武士|德鲁伊|牧师)等级) 法术$")
    row=re.compile(r"^(\d+)(?:st|nd|rd|th| 环)\s+(.+)")
    for sid,name,start,end,trail,body in db_rows("select id,name,start,end,trail,text from records where kind='phb' and (text like '%等级 法术%' or text like '%法术环阶 法术%')"):
        lines=body.splitlines()
        for i,head in enumerate(lines):
            m=heads.fullmatch(head)
            if not m or i==0:continue
            title=lines[i-1]
            if MARK.match(title) or title.isascii():title=name
            rows=[]
            for line in lines[i+1:]:
                cells=row.match(line)
                if cells:
                    rows.append([cells[1],cells[2]])
                elif not rows or MARK.match(line) or not re.fullmatch(r"[a-zA-Z ,’'／/\-]+",line):
                    # Wrapped Chinese spell names have their own bilingual
                    # text, and belong to the row if the previous one is open.
                    if rows and rows[-1][1].endswith(("，","、")):
                        rows[-1][1]+=" "+line
                        continue
                    break
                else:rows[-1][1]+=" "+line
            if len(rows)==5 and all(int(a[0])<int(b[0]) for a,b in zip(rows,rows[1:])):
                subject={"法术环阶":"扩展法术列表Expanded","圣武士等级":"圣誓法术Oath",
                         "牧师等级":"领域法术Domain","德鲁伊等级":"结社法术Circle"}[m[1]]
                rules=db_rows("select id from records where kind='phb' and name like ? and rowid<=(select rowid from records where id=?) order by rowid desc limit 1",(subject+"%",sid))
                refs=(sid,rules[0][0]) if rules else (sid,)
                yield Table(sid.replace(":r",":t-grant-")+f"-{i}",title,refs,start,end,(m[1],"法术"),rows)

# Spell data is read in visual column order. The heading and ring apply until
# the next heading, including across a column or a page break.
def spell_entries():
    library.prepare()
    return _spell_entries(library._ready)


def _spell_entries_from_pdf(book):
    exe=library.shutil.which("pdftotext") or "pdftotext"
    raw=subprocess.check_output([exe,"-q","-enc","UTF-8","-f","207","-l","211","-bbox",str(book),"-"],
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    entries=defaultdict(dict)
    owner=None
    rank=None
    for p,page in enumerate(ET.fromstring(raw).findall(".//{*}page"),207):
        words=[(float(w.get("xMin")),float(w.get("yMin")),w.text or "") for w in page.findall("{*}word")]
        for col,x0 in enumerate((56.66,183.29,309.79,436.3),1):
            if p==211 and col>2:break
            for x,y,word in sorted(words,key=lambda w:(w[1],w[0])):
                if abs(x-x0)>2 or y>790 or p==207 and y<144:continue
                if word.endswith("法术") and word[:-2] in CASTER:
                    owner=word[:-2]
                    rank=None
                elif re.fullmatch(r"[0-9]",word):
                    rank=int(word)
                elif owner and rank is not None and word not in ("环","戏法") and re.fullmatch("[\u3400-\u9fff/／·]+",word):
                    name=word.replace("／","/")
                    entries[owner][SPELL_NAMES.get(name,name)]=(rank,p,col,name)
    return entries


@lru_cache(maxsize=2)
def _spell_entries(signature):
    from books import book_bundle
    book=library._files()["phb"]
    if book_bundle.is_bundle(book):
        raw=book_bundle.read(book)["spell_entries"]
        return defaultdict(dict,{owner:{name:tuple(meta) for name,meta in pool.items()} for owner,pool in raw.items()})
    return _spell_entries_from_pdf(book)


CLASS_CODES={"吟游诗人":"bard","牧师":"cleric","德鲁伊":"druid","圣武士":"paladin",
             "游侠":"ranger","术士":"sorcerer","邪术师":"warlock","法师":"wizard"}


def spell_table(classes, rank):
    pools=spell_entries()
    if not all(c in pools for c in classes):return None
    names=set.intersection(*(set(pools[c]) for c in classes))
    rows=[]
    pages=set()
    for name in sorted(names,key=lambda n:(pools[classes[0]][n][0],n)):
        entries=[pools[c][name] for c in classes]
        if rank is not None and any(e[0]!=rank for e in entries):continue
        refs=[f"{a}环 · PDF第{p}页第{col}栏"+(f" · 列表名{label}" if label!=name else "") for a,p,col,label in entries]
        rows.append((name,*refs));pages.update(e[1] for e in entries)
    classes_code=".".join(CLASS_CODES[c] for c in classes)
    tag=str(rank) if rank is not None else "all"
    coverage=sorted(pages or {p for c in classes for _,p,_,_ in pools[c].values()})
    title="、".join(classes)+("共同" if len(classes)>1 else "")+"职业法术列表"+(f" · {rank}环" if rank is not None else "")
    notes=(f"按原书职业列表逐栏匹配，所选范围共 {len(rows)} 项。",)
    return Table("phb:t-spells-"+classes_code+"-"+tag,title,
             tuple(f"phb:p{p}:layout" for p in coverage),coverage[0],coverage[-1],("法术",*classes),rows,notes)


def spell_names_in(q, pools):
    names=set()
    for pool in pools.values():
        for name,(_,_,_,original) in pool.items():
            if name in q or original in q:
                names.add(name)
    return {n for n in names if not any(n!=m and n in m for m in names)}


def spell_hits(q):
    occupied=q
    classes=[]
    for name in sorted(CLASS_CODES,key=len,reverse=True):
        if name in occupied:
            classes.append(name)
            occupied=occupied.replace(name,"")
    if not classes or (len(classes)<2 and not re.search(r"法术列表|职业法术|法术表|哪.{0,3}法术|学.{0,2}法术|法术有哪|哪些戏法|有哪些.{0,4}(?:法术|戏法)|[零一二三四五六七八九0-9]环法术.{0,5}(?:有没有|是否包含|包括|有哪些|能选)",q)):return []
    if len(classes)>1 and not re.search("法术|戏法|[0-9一二三四五六七八九]环|都会|都能学",q):return []
    if re.search("领域|扩展|扩充|宗主|圣誓|结社|誓言|复仇之誓|奉献之誓|古贤之誓",q):return []
    levels=[integer(s) for s in re.findall(fr"({NUM})环",q)]
    if "戏法" in q:levels.append(0)
    rank=levels[0] if len(set(levels))==1 else None
    named=spell_names_in(q,spell_entries())
    classes.sort(key=lambda c:CLASS_CODES[c])
    compare=len(classes)>1 and re.search("各自|分别|区别|不同|独有|专属|只有",q)
    groups=[[c] for c in classes] if compare else [classes]
    if named and len(classes)>1 and not compare:
        groups.extend([c] for c in classes)
    hits=[]
    for group in groups:
        table=spell_table(group,rank)
        if not table:continue
        rows=[r for r in table.rows if not named or r[0] in named]
        hit=table.hit(rows)
        if named and not rows:
            hit["selection"]="按指定职业、环阶及法术名，在完整职业表中匹配到零行。"
        hits.append(hit)
    return hits


def read(source_id):
    m=re.fullmatch(r"phb:t-spells-([a-z.]+)-(all|[0-9])",source_id)
    if m:
        reverse={code:c for c,code in CLASS_CODES.items()}
        names=m[1].split(".")
        if len(set(names))!=len(names) or any(n not in reverse for n in names):return None
        t=spell_table([reverse[n] for n in names],None if m[2]=="all" else int(m[2]))
    else:
        t=local_tables().get(source_id)
    return t.hit() if t else None


def roll_spec(source_id):
    """Give the action engine the entire verified partition, even when its
    consultation hit only displayed a row selected by the player's question."""
    t=local_tables().get(source_id)
    if not t or not t.die:return None
    die=re.fullmatch(r"(\d*)d(\d+)",t.columns[0])
    if not die:return None
    rows=[]
    for row in t.rows:
        low,high=bounds(row[0],t.die)
        value=(row[1] if len(row)==2 else "，".join(f"{c} {v}" for c,v in zip(t.columns[1:],row[1:])))
        rows.append((low,high,value))
    return t.title,int(die[1] or 1),int(die[2]),rows


@lru_cache(maxsize=2)
def named_dice_tables(signature):
    from books.catalog import BG_VARIANTS
    index={}
    background_sections={
        "phb:r127-686":"侍僧","phb:r128-674":"骗子","phb:r129-612":"罪犯",
        "phb:r130-955":"艺人","phb:r131-1503":"平民英雄","phb:r133-453":"公会工匠",
        "phb:r134-638":"隐士","phb:r135-1277":"贵族","phb:r136-1679":"化外之民",
        "phb:r138-203":"智者","phb:r139-598":"水手","phb:r140-755":"士兵","phb:r141-773":"流浪儿",
    }
    for table in _local_tables(signature).values():
        if ":t-dice-" not in table.id:continue
        names={compact(table.title),*(compact(a) for a in library.book_index.aliases(table.title))}
        for source_id in table.sources:
            if background:=background_sections.get(source_id):
                field=table.columns[1]
                backgrounds=[background]+[name for name,base in BG_VARIANTS.items() if base==background]
                if "间谍" in backgrounds:backgrounds.append("密探")
                for label in backgrounds:
                    for heading in (field,"理想") if field=="理念" else (field,):
                        names.update((label+heading,label+"的"+heading,label+"背景的"+heading))
        for name in names:
            index.setdefault((name,table.die),[]).append(table)
    return index


def named_roll_answer(question):
    question=re.sub(r"^查(?:规则)?[：:]?\s*","",question.strip())
    location=re.match(r"^(?:《?(玩家手册|城主指南)》?\s*)?(?:PDF\s*)?第\s*(\d+)\s*页\s*[，,：:]?\s*",question,re.I)
    if location:question=question[location.end():]
    column=re.search(r"[，,]\s*([^，,《》「」]{1,16}?)栏\s*(?=[，,：:])",question)
    if column:question=question[:column.start()]+question[column.end():]
    match=re.fullmatch(r"(?:查规则[：:]?|查)?(?:《([^》]+)》|「([^」]+)」|([^，,。？?《「》」]{2,80}?))(?:表)?[，,：:]?\s*(?:掷|投)?\s*[dD](100|20|12|10|8|6|4)\s*(?:掷出|投出|得到|得|出|为|=)\s*(\d{1,3})(?:点)?[，,]?\s*(?:对应什么|结果是什么|是什么|会得到什么)?[？?。]?",question.strip())
    if not match:return None
    name=next(value for value in match.groups()[:3] if value)
    die,rolled=match.groups()[3:]
    library.prepare()
    tables=named_dice_tables(library._ready).get((compact(name),int(die)),[])
    if location:
        book={"玩家手册":"phb","城主指南":"dmg"}.get(location[1])
        tables=[t for t in tables if t.start<=int(location[2])<=t.end and (not book or t.id.startswith(book+":"))]
    if column:tables=[t for t in tables if compact(column[1]) in {compact(label) for label in t.columns[1:]}]
    if len(tables)!=1:return None
    table=tables[0]
    face=100 if rolled=="00" and table.die==100 else int(rolled)
    for row in table.rows:
        lo,hi=bounds(row[0],table.die)
        if lo<=face<=hi:
            hit=table.hit([row])
            return (f"按「{name}」，d{die} 掷出 {face} 对应 {row[0]}，结果为"+"、".join(row[1:]).rstrip("。")+"。[1]",
                    [{"id":table.id,"title":hit["title"],"quote":" ｜ ".join(row)}])
    return None


def row_coordinates(question, hits):
    """Join a requested face to a verified interval and its position in print."""
    face=rolled_face(compact(question))
    if face is None:return []
    order={h["id"]:i for i,h in enumerate(hits)}
    sources=set(order)
    result=[]
    for t in local_tables().values():
        if not t.die or (t.id not in sources and not sources.intersection(t.sources)):
            continue
        if not (":t-dice-" in t.id or ":t-individual-" in t.id or ":t-hoard-" in t.id):continue
        if t.right_column_start is None:continue
        column_counts=[0,0]
        for row in t.rows:
            low,high=bounds(row[0],t.die)
            column=int(bool(t.right_column_start and low>=t.right_column_start))
            column_counts[column]+=1
            if low<=face<=high:
                result.append({"骰表":t.title,"表ID":t.id,"原始来源":list(t.sources),"骰面":face,
                               "印刷区间":row[0],"栏":("右栏" if column else "左栏") if t.right_column_start else "单栏",
                               "栏内数据行":column_counts[column],"原表结果":row[1:]})
                break
    return sorted(result,key=lambda r:min(order[s] for s in (r["表ID"],*r["原始来源"]) if s in order))


def check_row_ordinals(answer, evidence, coordinates):
    answer=re.sub(r"([。！？；])((?:\[\d+\])+)",r"\2\1",answer)
    for sentence in re.split(r"[。！？；\n]",answer):
        refs={evidence[int(i)-1]["id"] for i in re.findall(r"\[(\d+)\]",sentence) if 1<=int(i)<=len(evidence)}
        rows=[r for r in coordinates if refs.intersection([r["表ID"],*r["原始来源"]])]
        if len(rows)>1:
            rows=[r for r in rows if r["表ID"] in refs or any(s in sentence for s in library.book_index.aliases(r["骰表"]))]
            if len(rows)!=1:continue
        for r in rows:
            cited="".join(evidence[int(i)-1].get("quote","") for i in re.findall(r"\[(\d+)\]",sentence) if 1<=int(i)<=len(evidence))
            for value in r["原表结果"]:
                if value and value in sentence and compact(value) not in compact(cited):
                    raise ValueError("请直接引用含有所掷结果「"+value+"」的数据行，表格介绍不足以支持该结果。")
            numbers=re.findall(r"\d+",r["印刷区间"])
            band=r"\s*[~～—–−至到\-]\s*".join(numbers)
            actual=fr"(?:掷出|掷到|骰出|骰面(?:为|是)?)\s*{r['骰面']}(?!\d)"
            for match in re.finditer(fr"第\s*({NUM})\s*(?:条数据|个数据|数据)?行",sentence):
                ordinal=integer(match[1])
                if ordinal==r["栏内数据行"]:continue
                before=sentence[:match.start()]
                if re.search(r"(?:不是|并非|而非|不在|不能称为).{0,4}$",before):continue
                # Tie the specific row claim to its face or interval. Another
                # row in a comparison need not match the player's input.
                following=sentence[match.end():]
                if (re.search(actual+r"[^，。；]{0,16}$",before) or
                    len(numbers)>1 and re.match(r"[^，。；]{0,12}?(?<!\d)"+band+r"(?!\d)",following)):
                    raise ValueError(f"{r['骰表']}的骰面 {r['骰面']} 落在 {r['印刷区间']}，是{r['栏']}第 {r['栏内数据行']} 个数据行。请按骰面与区间作答。")


def mentioned_band(q):
    digit=fr"(?:\d+/\d+|{NUM})"
    for pattern in (fr"(?:cr|战等|挑战(?:等级|级别)?)[=为是的:：]*({digit})",
                    fr"({digit})(?:级?(?:及|或)?以上|级?及?以下|~{digit})?级?(?:的)?(?:cr|战等|挑战等级)"):
        match=re.search(pattern,q,re.I)
        if match:
            return Fraction(match[1]) if "/" in match[1] else integer(match[1])
    return None


def treasure_hits(q,tables,face):
    if not re.search("宝藏|财宝|库藏|宝库|窖藏|宝藏库|钱币表|treasure",q):return []
    cr=mentioned_band(q)
    if cr is None:return []
    hoard=bool(re.search("库藏|财宝库|宝库|窖藏|宝藏库|囤积|hoard",q))
    if not hoard and not re.search("个体|随身|携带|单个|掉落|individual",q):return []
    family="hoard" if hoard else "individual"
    for t in tables.values():
        if not t.id.startswith("dmg:t-"+family+"-") or t.id.endswith("-coins"):continue
        cut=re.search(r"挑战等级\s*(\d+)(?:~(\d+)|(\+))",t.title)
        if not cut or cr<int(cut[1]) or cut[2] and cr>int(cut[2]):continue
        out=[]
        if hoard:
            coins=tables.get(t.id+"-coins")
            if coins:out.append(coins.hit())
        rows=[r for r in t.rows if face is None or bounds(r[0])[0]<=face<=bounds(r[0])[1]]
        if rows and (not hoard or face is not None or re.search("宝石|艺术品|魔法物品|随机表|全部|完整",q)):
            out.insert(0,t.hit(rows))
        ref=source("使用库藏宝藏表" if hoard else "使用个体宝藏表","dmg")
        if ref:out.append({**ref,"text":ref["text"].split("〔PDF p101〕")[0].strip()})
        return out
    return []


DICE_SYNONYMS=(
    (r"地下城|地牢|地城","地下城"),
    (r"在那里|在哪里|在哪[儿里]?|位于|坐落|建在什么|地点","所在地"),
    (r"谁建|由谁建|建造|建成|建的|创建者","建造者"),
    (r"背景|过去|历史","历史"),
    (r"饰品|小玩意|小饰物","饰品"),
    (r"魔法物品表[a-i]|魔法物品[a-i]表","魔法物品表"),
    (r"什么书|哪些书|书籍|一本书|书目|书和卷","卷轴 卷册"),
    (r"祈愿|祭坛|宗教设备|宗教用品","宗教饰物"),
    (r"堕影冥界|堕影界","堕影"),
)


def dice_hits(q,tables,face):
    reverse=bool(re.search(r"区间|范围|哪个骰面|几点能|点数是|掷几|骰几",q))
    request_roll=bool(re.search(r"随机|掷.{0,15}表|表.{0,8}(?:掷|骰)|帮我(?:掷|骰)|查.{0,12}骰表",q))
    if face is None and not reverse and not request_roll:return []
    wanted=re.search(r"(?:\d*)d(100|20|12|10|8|6|4)(?!\d)",q,re.I)
    sums=re.search(r"(\d+)d(?:100|20|12|10|8|6|4)",q,re.I)
    wanted=int(wanted[1])*(int(sums[1]) if sums else 1) if wanted else None
    topic=q+" "+" ".join(y for x,y in DICE_SYNONYMS if re.search(x,q,re.I))
    query_terms=set(library._terms(topic))
    prices=re.findall(r"(\d+)\s*(?:gp|金币)",q)
    magic=re.search(r"(?:魔法物品表|magicitemtable)([a-i])|魔法物品([a-i])表",q)
    if magic:
        letter=magic[1] or magic[2]
        # Some of the magic-item tables have embedded subdice. Use the
        # nested partition reader for those, preserving the parent roll.
        ref=source("魔法物品表 "+letter.upper(),"dmg")
        if not ref:return []
        if face is None:return [ref]
        try:
            result=library.roll_table(ref["id"],face)
        except ValueError:return [ref]
        ref={**ref,"selection":f"骰面{face}对应 {result['range']}，{result['text']}"}
        if result.get("subdie"):ref["selection"]+=f"；本行另须掷 d{result['subdie']}。"
        return [ref]
    options=[]
    for t in tables.values():
        if ":t-dice-" not in t.id or wanted and t.die!=wanted:continue
        if face is not None and not 1<=face<=t.die:continue
        title=compact(t.title)
        if prices and re.search(r"\d+gp",title) and not any(v+"gp" in title for v in prices):continue
        aliases=library.book_index.aliases(t.title)
        chinese="".join(re.findall(r"[\u3400-\u9fff]+",t.title))
        score=sum(2 for term in set(library._terms(chinese)) & query_terms if len(term)>1)
        score+=sum(len(y) for x,y in DICE_SYNONYMS if re.search(x,q,re.I) and y in title)
        score+=max((len(compact(v))*2 for v in aliases if len(compact(v))>=2 and compact(v) in q),default=0)
        reverse_rows=[]
        if reverse:
            for row in t.rows:
                candidates=re.findall(r"[\u3400-\u9fff]{2,}",row[1])
                if any(len(v)>=2 and v in q for v in candidates):
                    reverse_rows.append(row)
            if reverse_rows:score+=8
        if not score:continue
        rows=[r for r in t.rows if face is not None and bounds(r[0],t.die)[0]<=face<=bounds(r[0],t.die)[1]]
        rows=rows or reverse_rows
        if rows or request_roll and face is None:options.append((score,t,rows or None))
    if not options:return []
    options.sort(key=lambda v:-v[0])
    return [t.hit(rows) for score,t,rows in options[:2] if score==options[0][0]]


def grant_hits(q,tables):
    if not re.search("领域|扩展|扩充|宗主|圣誓|结社|誓言|之誓|大地环",q) or "法术" not in q:return []
    options=[]
    for t in tables.values():
        if ":t-grant-" not in t.id:continue
        name=re.split("[a-z]",t.title,flags=re.I)[0]
        terms=set(library._terms(name))-{"扩展","法术","领域","圣誓","宗主","结社"}
        score=len(terms & set(library._terms(q)))
        if score:options.append((score,t))
    if not options:return []
    best=max(s for s,_ in options)
    hits=[]
    for score,t in options:
        if score!=best:continue
        column=t.columns[0]
        level=re.search(fr"({NUM})"+("环" if column=="法术环阶" else "级"),q)
        rows=[r for r in t.rows if not level or int(r[0])==integer(level[1])]
        hits.append(t.hit(rows or None))
        if len(t.sources)>1:
            rule=library.read(t.sources[1])
            if rule:hits.append(rule)
    return hits[:6]


def table_evidence(question):
    """Return source hits for an explicit local table lookup, without rolling."""
    q=compact(str(question))
    if not q or len(q)>8000:return []
    tables=local_tables()
    out=[]
    if re.search("术法点|巫术点|sorcerypoints|灵活施法",q) and re.search("法术位|法术槽|[一二三四五六七八九0-9]环|spellslot",q):
        t=tables.get("phb:t-flex")
        if t:
            requested={integer(v) for v in re.findall(fr"({NUM})环",q)}
            rows=[r for r in t.rows if not requested or int(r[0].split()[0]) in requested]
            out.append(t.hit(rows))
            for name in ("生成法术位","灵活施法"):
                h=source(name,"phb")
                if h:out.append(h)
    if re.search(r"ac|护甲等级|防御等级",q) and re.search("物件|物体|材质|材料|冰|骨|墙|门|玻璃|木|石|钢|铁|布|纸|绳|秘银|精金|水晶",q):
        t=tables.get("dmg:t-object-ac")
        if t:
            rows=[r for r in t.rows if any(material in q for material in re.split(r"[、\s]+",r[0].casefold()))]
            out.append(t.hit(rows or None))
    if re.search("对话反应|态度|游说|交涉|说服|谈判|魅力检定|友善|冷漠|敌对",q) and re.search("风险|牺牲|态度|dc|难度|反应|游说|说服|帮忙|交涉",q):
        t=tables.get("dmg:t-reaction")
        if t:
            attitudes={r[0] for r in t.rows if r[0] in q}
            if "友好" in q:attitudes.add("友善")
            if "冷淡" in q or "中立" in q:attitudes.add("冷漠")
            requested_dc=re.search(fr"dc(?:为|是|=)?({NUM})",q)
            rows=[r for r in t.rows if (not attitudes or r[0] in attitudes) and (not requested_dc or int(r[1])==integer(requested_dc[1]))]
            out.append(t.hit(rows or None))
            ref=source("3. 魅力检定","dmg")
            if ref:out.append(ref)
    face=rolled_face(q)
    if "传送术" in q and ("熟悉" in q or face is not None):
        t=tables.get("phb:t-teleport")
        if t:
            rows=[r for r in t.rows if r[0] in q or r[0].removeprefix("听过")=="描述" and "描述" in q]
            out.append(t.hit(rows or None))
            ref=library.read(t.sources[0])
            if ref:out.append(ref)
    out+=spell_hits(q)
    out+=grant_hits(q,tables)
    if re.search("经营|营业|打理.{0,8}(?:店|酒馆|生意)",q):
        t=tables.get("dmg:t-business")
        if t:
            days=re.search(fr"({NUM})[天日]",q)
            total=face+min(30,integer(days[1])) if face is not None and days and not re.search("罚值|负债|欠债|债务",q) else None
            selected=[]
            for row in t.rows:
                lo,hi=bounds(row[0])
                if total is None or lo<=total and (total<=hi or "更高" in row[0]):selected.append(row)
            out.append(t.hit(selected or None,() if total is None else (f"未计债务罚值时，查表总数为{total}。",)))
    treasure=treasure_hits(q,tables,face)
    out+=treasure
    if not treasure:out+=dice_hits(q,tables,face)
    return list({h["id"]:h for h in out}.values())
