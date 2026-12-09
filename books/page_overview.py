"""Read-only questions about what is actually printed on a physical PDF page."""
from functools import lru_cache
from collections import Counter
import re
import unicodedata

from books import book_bundle, library


PAGE=re.compile(r"第\s*(\d{1,4})\s*页")
BOOK=re.compile(r"玩家手册|城主指南|(?<![a-z])(?:phb|dmg)(?![a-z])",re.I)
MARKDOWN_BOOK=re.compile(r"怪物手册(?:[（(]2014[）)])?|Monster Manual|(?<![a-z])mm(?![a-z])|凡戴尔的失落矿坑|Lost Mine of Phandelver|(?<![a-z])lmop(?![a-z])|(?:本次|本地|当前)?(?:战役书|战役模组)|(?:当前|这个)模组",re.I)
FILL=re.compile(r"规则咨询|查规则|查手册|查条文|帮我查(?:看)?|给我看看|请问|请|想知道|告诉我|物理|原书|PDF|看看|这[一两]?本|里|在",re.I)
OVERVIEW=re.compile(r"(?:上|中|里|面)?(?:都|究竟|具体)?(?:印[着了的]?|写[着了的]?|画[着了的]?|有|是)(?:是)?(?:些什么|哪些内容|什么内容|什么|哪些图文|什么图|空白页?吗|只有页码吗)|(?:上|面)?(?:是否|是不是)(?:空白页?|只有页码)|(?:的)?(?:内容|版面)(?:是什么|有哪些|有什么)?")
HEAD=re.compile(r"^([\u3400-\u9fff、与／]{2,23})\s+[A-Z][A-Za-z][ A-Za-z’'\-():＆&]{1,90}$")


def markdown_page(question,*,standalone=True):
    """An explicit reference to a line-indexed book and a physical page."""
    q=unicodedata.normalize("NFKC",question).strip()
    if BOOK.search(q):return None
    pages=list(re.finditer(r"第\s*(\d{1,4})\s*页|(?<![a-z])(?:p(?:age)?\.?\s*)(\d{1,4})(?![a-z0-9])",q,re.I))
    titles=list(MARKDOWN_BOOK.finditer(q))
    if len(pages)!=1 or len(titles)!=1:return None
    page,title=pages[0],titles[0]
    if standalone:
        residue=MARKDOWN_BOOK.sub("",q[:page.start()]+q[page.end():])
        residue=re.sub(r"查阅|浏览|查询|请打开|打开|给我看|查看|只看|阅读|全部|完整|整页|原文|全文|原书|这(?:一|个)页|的|查|翻开|翻到","",FILL.sub("",residue))
        residue=re.sub(r"[\s《》〈〉「」():：,.，。?!？！]","",residue)
        if residue and not OVERVIEW.fullmatch(residue):return None
    kind="monster" if re.search(r"怪物|monster|^mm$",title[0],re.I) else "campaign"
    return int(page[1] or page[2]),kind


def markdown_notice(question):
    if found:=markdown_page(question):
        number,kind=found
        guidance=("可以输入怪物名称查公开条目，或打开已有的行号引用。" if kind=="monster" else
                  "想回顾你亲历的场景、人物和约定，可以查看冒险记录，或直接问我你当时看见了什么。")
        return (f"本地《{library.LABELS[kind]}》使用按标题、行号整理的 Markdown，缺少可核对的 PDF 第 {number} 页。"+guidance,[])


def compact(text):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",text)).casefold()


@lru_cache(maxsize=128)
def display_heads(path,mtime,size,number):
    if book_bundle.is_bundle(path):
        return set(book_bundle.load(path,mtime,size)["display_heads"].get(str(number),()))
    import fitz
    with fitz.open(path) as doc:
        blocks=doc[number-1].get_text("dict",flags=0)["blocks"]
    lines=[line["spans"] for block in blocks for line in block.get("lines",[]) if line["spans"]]
    weights=Counter()
    for line in lines:
        for span in line:weights[round(span["size"],1)]+=len(span["text"].strip())
    normal=weights.most_common(1)[0][0] if weights else 0
    def styled(spans):
        actual=[s for s in spans if s["text"].strip()]
        return bool(actual and all(s["size"]>1.07*normal or s["flags"]&16 or "Hei" in s["font"] for s in actual))
    return {compact("".join(s["text"] for s in spans)) for spans in lines if styled(spans)}


def request(question):
    if found:=markdown_page(question):return found[0],[found[1]]
    q=unicodedata.normalize("NFKC",question).strip()
    pages=list(PAGE.finditer(q))
    if len(pages)!=1:return None
    residue=FILL.sub("",BOOK.sub("",q[:pages[0].start()]+q[pages[0].end():]))
    residue=re.sub(r"[\s《》〈〉:：,.，。?!？！]", "",residue)
    if not OVERVIEW.fullmatch(residue):return None
    books=list(dict.fromkeys("phb" if m[0].casefold() in {"phb","玩家手册"} else "dmg" for m in BOOK.finditer(q)))
    return int(pages[0][1]),books


@lru_cache(maxsize=128)
def footer(path,mtime,size,number):
    """Confirm one physical footer using text position, visible artwork and rendered body."""
    if book_bundle.is_bundle(path):
        return book_bundle.load(path,mtime,size)["footers"].get(str(number))
    import fitz
    with fitz.open(path) as doc:
        page=doc[number-1]
        area=page.rect
        words=page.get_text("words")
        if len(words)!=1 or words[0][4]!=str(number) or words[0][1]<area.height*.9:return None
        # A scanned illustration can expose only a footer in the text layer.
        # Require a blank rendered body and check for non-text artwork as well.
        if page.get_image_info() or list(page.annots() or ()):return None
        body=fitz.Rect(area.x0,area.y0,area.x1,area.y0+.9*area.height)
        raster=page.get_pixmap(matrix=fitz.Matrix(.75,.75),colorspace=fitz.csGRAY,clip=body)
        if min(raster.samples)<254:return None
        paths=[d["rect"] for d in page.get_drawings() if d["rect"].intersects(area)]
        if any(p.y0<body.y1 for p in paths):return None
        side=words[0][0]/area.width
        location="左下角" if side<.3 else "右下角" if side>.7 else "下方"
        decoration="，旁边是页脚装饰线" if paths else ""
        return f"正文区域空白。页面{location}印着页码 {number}{decoration}"


def answer(question,history=()):
    if notice:=markdown_notice(question):return notice
    parsed=request(question)
    if not parsed:return None
    number,books=parsed
    if not books:
        # Use an explicit recent reading context if the player established one.
        for turn in reversed(history[-4:]):
            if turn.get("role")!="user":continue
            match=re.search(r"(?:我(?:正在|在|刚翻开|翻开)|接下来(?:只)?查|我现在(?:读|看)|这次(?:只)?查)(?:看|读|查)?\s*[《〈]?("+BOOK.pattern+"|"+MARKDOWN_BOOK.pattern+")",turn.get("text",""),re.I)
            if match:
                if MARKDOWN_BOOK.fullmatch(match[1]):return markdown_notice(f"《{match[1]}》第{number}页")
                books=["phb" if match[1].casefold() in {"phb","玩家手册"} else "dmg"];break
    books=books or ["phb","dmg"]
    lines=[];refs=[]
    def cite(hit,quote):
        refs.append({"id":hit["id"],"title":hit["title"],"quote":quote})
        return f"[{len(refs)}]"
    for book in books:
        hit=library.read(f"{book}:p{number}")
        if not hit:continue
        label=f"《{library.LABELS[book]}》PDF 第 {number} 页"
        if hit.get("figure"):
            figure=library.read(hit["figure"]["id"])
            name=figure["title"].rsplit(" · ",1)[-1].partition(" ")[0].removesuffix("（图示）")
            lines.append(label+"有「"+name+"」。"+figure["text"]+" "+cite(figure,figure["text"]))
            continue
        text=hit["text"].strip()
        path=library._files()[book];stamp=path.stat()
        if text==str(number):
            visual=footer(str(path),stamp.st_mtime_ns,stamp.st_size,number)
            if visual:
                lines.append(label+"，"+visual+"。 "+cite(hit,text));continue
            lines.append(label+f"的文字层只读出页码 {number}。图像内容需对照原页。 "+cite(hit,text))
            continue
        printed=display_heads(str(path),stamp.st_mtime_ns,stamp.st_size,number)
        headings=[m for line in text.splitlines() if (m:=HEAD.fullmatch(line.strip())) and compact(m[0]) in printed]
        if headings:
            listed=[]
            for m in headings[:4]:
                listed.append("「"+m[1]+"」"+cite(hit,m[0]))
            lines.append(label+"可读到"+"、".join(listed)+"。")
            continue
        quote=next((line.strip() for line in text.splitlines() if len(line.strip())>=6),text[:150])
        if quote:lines.append(label+"可读到「"+quote+"」。 "+cite(hit,quote))
    return ("\n".join(lines),refs) if lines else ("在指定的本地规则书中没有查到这个 PDF 页码。",[])
