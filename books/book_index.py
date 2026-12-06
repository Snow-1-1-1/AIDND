"""Recover section anchors from the PDF's own bookmarks and type styles.

The canonical prose is the Poppler content-stream reading order used for
mechanical tables. Geometric page layout remains a separate evidence view.
"""
from __future__ import annotations

from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

# Captions from visual inspection of the local edition. Never reuse page-based
# annotations if somebody replaces the file with a different edition.
PHB_EDITION = "0f6ce6167a9812d43a4942a4754ce6ae6b53e5f6b98f1e59c6491f3ca46d87b3"
FIGURES = {
    6:("游戏用骰","骰子示意与相邻页配套；具体骰式按同章正文读取。"),
    7:("二十面骰与优势","骰子和人物插画；检定及优势、劣势的计算见本页正文。"),
    8:("冒险与魔法插画","人物和骰子插画；叙事与魔法说明见本页文字。"),
    122:("矮人文字示例字母表 Dwarvish Script","图格按 A 至 Z 展示字母与矮人文字符号的对应。字形请查看原页。"),
    123:("精灵文字示例字母表 Elvish Script","图格按 A 至 Z 展示精灵文字符号；本页文字表还列出通用和珍稀语言。"),
    124:("龙语文字示例字母表 Draconic Script","图格展示拉丁字母与龙语文字符号的对应。字形请查看原页。"),
    143:("五种钱币示意","图中有五种不同外形的钱币，其价值换算见同页表格。"),
    145:("护甲外形示意","着甲人物的外观参照，护甲数值及力量和隐匿栏位见原页护甲表。"),
    146:("武器外形示意","画面在右栏并列多件武器；着甲与卸甲耗时请读左栏表格。"),
    147:("武器外形示意","画面展示不同武器外形；武器属性和临时武器裁定见本页文字。"),
    204:("法术效应区域和源点 Areas of Effect Point of Origin",
         "图用标记指出线形、锥形、立方体、球形和柱形效应的源点。判定范围时同时查阅本页及下一页的源点和区域条文。"),
    290:("状态示意图 Conditions","角色形象配合状态名称；致盲、魅惑、耳聋、恐慌、受擒、失能的效果由同页条文给出。"),
    291:("状态和力竭示意图","状态插画旁另有力竭等级表；效果与累积规则以该表各行和说明为准。"),
    292:("状态示意图及状态名称","姿态、倒地等外观配合状态条文，需要判断机械影响时读取本页的对应状态。"),
    300:("位面系统外部视图 Outer View","球形示意的上下方分别标为正位面和负位面，中间标注外层位面。"),
    303:("存在位面大轮图 Great Wheel Cosmology Planes",
         "中心标注物质位面，并标出妖精荒野与堕影冥界。外围画出以太位面、四种元素与元素混沌，以及分列各方向的外层位面；星界、上层和下层位面、守序与混乱两侧、正负位面也标在图上。相对方位与各地名以图中的实际标注为准。")
}

def compact(value):
    return "".join(c for c in unicodedata.normalize("NFKC",value).casefold() if c.isalnum())


def aliases(title):
    title = re.sub(r"\s*(?:[0-9]\s*[环级换]|戏法)\s*(?:防护|咒法|预言|附魔|塑能|幻术|死灵|变化).*?$","",title)
    split = re.search(r"[a-zA-Z]{2,}",title)
    opts = [title]
    if split:
        opts.extend([title[:split.start()].strip(),title[split.start():].strip()])
    enhanced=re.search(r"[+＋]\s*1.*?[+＋]\s*2.*?[+＋]\s*3",title)
    if enhanced and split:
        label=title[:split.start()].strip(" ，,、")
        for n in (1,2,3):
            opts.extend((f"{label}+{n}",f"+{n}{label}"))
    return list(dict.fromkeys(s for s in opts if len(s)>1))


def pdf_structure(path):
    # python.exe used to launch automated tests need not be the application
    # interpreter. Use the local app runtime to read the user-owned PDF.
    try:
        import pymupdf as fitz
    except ImportError:
        exe = Path(__file__).parents[1] / ".venv" / "Scripts" / "python.exe"
        if not exe.exists() or Path(sys.executable).resolve()==exe.resolve():
            raise RuntimeError("建立规则目录需要 PyMuPDF，运行项目的启动脚本安装依赖。")
        p = subprocess.run([str(exe), "-X","utf8","-m","books.book_index",str(path.resolve())],cwd=Path(__file__).parents[1],capture_output=True,
                           check=True,timeout=180)
        return json.loads(p.stdout)
    with fitz.open(path) as doc:
        styled = []
        for p in doc:
            titles = []
            # Exclude images to bound memory when inspecting illustrated pages.
            for b in p.get_text("dict",flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]:
                for line in b.get("lines",[]):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    title = "".join(s["text"] for s in line["spans"]).strip()
                    if (2<=len(title)<=100 and re.search(r"[\u3400-\u9fff]",title) and
                        (spans[0]["color"]==0x800000 or re.search(r"(?:表[ A-Za-z0-9]*|职业表)$",title))):
                        titles.append(title)
            styled.append(titles)
        return {"toc":doc.get_toc(), "styled":styled, "pages":len(doc)}


def _header_lines(text, titles):
    """Locate actual heading lines (not the same words in prose elsewhere)."""
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1]+len(line))
    bodies = [compact(line) for line in lines]
    matches = {}
    for title,trail,depth in titles:
        names = aliases(title)
        keys = [compact(s) for s in names if len(compact(s))>1]
        if not keys:
            continue
        best = None
        for i,b in enumerate(bodies):
            if not b:
                continue
            joint = b + (bodies[i+1] if i+1<len(bodies) else "")
            # Entire bilingual label, or just the Chinese heading on its own
            # line (including line wraps on a long English translation).
            if b==keys[0]:
                score=0
            elif joint.startswith(keys[0]) and len(b)<=len(keys[0]):
                score=1
            elif b in keys:
                score=2
            elif len(keys)>1 and b.startswith(keys[1]) and re.match(
                  r"^.{1,30}?\s*[A-Z][a-z]",lines[i].strip()) and len(b)<93:
                score=3
            else:
                continue
            candidate=(score,i)
            if best is None or candidate<best:
                best=candidate
        if best is not None:
            offset=offsets[best[1]]
            prior=matches.get(offset)
            if prior is None or (trail and not prior[1]) or (bool(trail)==bool(prior[1]) and len(title)>len(prior[0])):
                matches[offset]=(title,trail,depth)
    return matches


def sections(raw_pages, structure):
    book=defaultdict(list)
    stack=[]
    for depth,title,page in structure["toc"]:
        if not 1<=page<=len(raw_pages):
            continue
        stack=stack[:depth-1]
        stack.append(title)
        book[page].append((title," › ".join(stack),depth))
    result=[]
    active=None
    outline=""
    for page,body in enumerate(raw_pages,1):
        if page>structure["pages"]:
            break
        if book[page]:
            outline=book[page][0][1]
        candidates=book[page]+[(t,"",10) for t in structure["styled"][page-1]]
        # Some headings in the DMG have black type and never enter bookmarks.
        lines=body.splitlines()
        detailed_outline=len(structure["toc"])>500
        for i,line in enumerate(lines):
            s=line.strip()
            # Fully bookmarked pages already distinguish body text from real
            # headings. Don't split personal name lists into false subsections.
            if detailed_outline:
                continue
            if re.fullmatch(r"[\u3400-\u9fff·]{2,22}\s+[A-Z][A-Za-z0-9 ’&',():/\-]{2,74}",s
            ):
                # The four-column PHB spell lists are not full spell entries.
                if page < 207 or page>211 or any("施法时间" in a for a in lines[i+1:i+5]):
                    candidates.append((s,"",10))
            if i+1<len(lines) and re.fullmatch(r"[\u3400-\u9fff0-9A-Z ]{2,25}",s) and re.fullmatch(
                r"[A-Z][a-zA-Z ’'(),\-]{3,60}",lines[i+1].strip()):
                candidates.append((s+" "+lines[i+1].strip(),"",10))
        anchors=_header_lines(body,candidates)
        points=sorted(set(anchors)|{0,len(body)})
        for lo,hi in zip(points,points[1:]):
            if lo in anchors:
                title,trail,depth=anchors[lo]
                if trail: outline=trail
                active={"name":title,"trail":trail or outline,"start":page,"end":page,
                        "offset":lo,"depth":depth,"pieces":[]}
                result.append(active)
            if active is None:
                active={"name":f"第 {page} 页","trail":outline,"start":page,"end":page,
                        "offset":0,"depth":1,"pieces":[]}
                result.append(active)
            chunk=body[lo:hi].strip()
            if chunk and chunk!=str(page):
                active["pieces"].append((page,chunk))
                active["end"]=page
    result=[r for r in result if r["pieces"]]
    # In a two-column page, a die table may be drawn in the right column,
    # after unrelated left-column entries in the PDF's content stream. Tie
    # back an effect table only when the same physical page has a unique rule
    # explicitly instructing a roll of that die; keep the chart's own ID.
    for i,rec in enumerate(list(result)):
        for j,(n,piece) in enumerate(list(rec["pieces"])):
            m=re.search(r"(?im)^(d(100|20|12|10|8|6|4))\s+(?:效应|效果)\s*\n(?=0?1[~～\-\s])",piece)
            if not m or m.start()<80: continue
            candidates=[]
            pattern=re.compile(r"(?:骰|掷|投).{0,10}?"+re.escape(m[1])+r"\b",re.I|re.S)
            for prev in result[max(0,i-12):i+1]:
                body="\n".join(s for page,s in prev["pieces"] if page==n)
                if prev is rec: body=piece[:m.start()]
                if pattern.search(body) and "效应" in body:
                    candidates.append(prev)
            if len(candidates)!=1 or candidates[0] is rec:continue
            owner=candidates[0]
            chart=piece[m.start():].strip()
            rec["pieces"][j]=(n,piece[:m.start()].rstrip())
            owner.setdefault("supplements",[]).append((n,chart))
    return iter(result)


if __name__=="__main__":
    sys.stdout.buffer.write(json.dumps(pdf_structure(Path(sys.argv[1])),ensure_ascii=False).encode("utf8"))
