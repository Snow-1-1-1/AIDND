"""Source-addressable clauses in the local PHB. Categories guide reading, not effect execution."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from functools import lru_cache
from math import log1p
from pathlib import Path
import re
import unicodedata

from books import handbook
from books import library
from books.catalog import SPELL_NAMES, tables

OUTPUT = Path(__file__).parents[1] / "审计" / "法术正文条款核查.csv"
SUMMARY = OUTPUT.with_name("法术正文条款核查说明.md")
BASELINE = OUTPUT.with_name("法术逐项能力.csv")
MARK = re.compile(r"(?m)^〔PDF p(\d+)〕[ \t]*\n")
FIELDS = re.compile(r"(?m)^(施法时间|施法距离|法术成分|持续时间)[ \t]*[：:；;]")
LABEL = {"施法时间":"施法时机","施法距离":"距离与区域","法术成分":"成分","持续时间":"持续与专注"}
PATTERNS = {
    "目标与资格":r"目标|指定|选择|生物|物件|受术|自愿|非自愿|可见|能看见|所见|施法者|愿意|免疫|活物|死者|尸体|同伴|敌人",
    "距离与区域":r"施法距离|范围|区域|半径|直径|锥状|球状|立方|柱状|线状|触及|触碰|[寸尺里]|阻挡|阻隔|阻碍|遮蔽|掩护|障碍|墙壁|绕过|穿过|平面",
    "持续与专注":r"持续|专注|维持|分钟|小时|日内|日后|天内|轮内|永久|直至|直到|持续时间",
    "行动与触发":r"动作|反应|回合|施展|施放|触发|每当|首次|第一次|每次|开始时|结束时|命令|口令",
    "耗材与价值":r"消耗|耗材|价值|\d[\d,.]*(?:gp|sp|cp|金币|银币|铜币)|烧尽|作为.{0,4}材料|花费|消耗品",
    "豁免与检定":r"豁免|检定|鉴识|法术DC|挑战等级|调整值|优势|劣势",
    "攻击与伤害":r"伤害|攻击|命中|暴击|重击|抗性|攻击检定|击中|扣除生命",
    "生命与状态":r"生命值|生命骰|治疗|伤势|恢复|复活|死亡|死去|复生|魅惑|目盲|力竭|致盲|震慑|麻痹|麻醉|石化|耳聋|恐慌|失能|中毒|束缚|受擒|昏迷|隐形|倒地|疾病|诅咒|复原",
    "终止与重试":r"终止|提前结束|解除|结束该|结束法术|效果结束|取消|消散|消失|不再|直到|直至|驱散|失去专注|再(?:次|进行|施展)|重新|重复|重试|重掷|重投|再也不能",
    "升环与成长":r"升环|更高环|更高法术位|更高的法术位|法术位每比|每高一环|第?\d+级时|达到\d+级|到达\d+级",
    "选项与限制":r"不能|无法|不会|不受|不对|只能|必须|不得|至少|至多|最多|除非|除外|例外|无效|选择|选项|取决于|如果|若|当.{0,28}时|只要|只有|前提|不应|否则",
    "观察与交互":r"看见|看到|能听|听到|察觉|获知|得知|感知到|知晓|交谈|回答|回复|信息|命令|态度|幻象|幻觉|记忆|意图|语言|声音|光照",
    "移动与位面":r"移动|速度|传送|位面|飞行|攀爬|穿越|地形|难行|传送门|瞬移|推开|拉动|推离|穿过|牵引",
    "创造与物件":r"创造|制造|物件|物体|召唤|装备|构装体|墙壁|墙体|建筑|物品|复制|幻象|分身|武器|盔甲|物质",
    "属性与数值":r"属性|体质|力量值|力量为|敏捷|智力|感知为|魅力|游戏资料|护甲等级|数量|两倍|加值|扣减|调整值|(?<![a-z])(?:DC|AC)(?![a-z])",
    "形态与环境":r"改变.{0,4}外貌|外观|形态|躯体|体型|透明|风向|风势|天气|降水|气温|地面|水体|火焰|温度|可燃|塑形|变形|环境",
    "施法限制与资源":r"法术位|法术成分|法术材料|消耗|法术无效|施法失败|法术.{0,5}失败|无法施[放展]|不能施[放展]|模仿.{0,18}法术|施法能力",
    "表格与随机":r"随机|掷骰|暗骰|掷出|掷[一两]?次|掷一个|掷\d|重掷|重投|下表|上表|表格|概率|几率|[％%]|\d*d(?:100|20|12|10|8|6|4)(?!\d)",
}
RULE_TAGS = {tag:re.compile(pattern,re.I) for tag,pattern in PATTERNS.items()}
REVIEWS = {
    "DM明示裁量":r"DM|地下城主|城主(?:可以|决定|判断)",
    "依赖目标或现场事实":r"你知道|你知晓|熟悉|听说过|曾经|见过|了解程度|关系|合理|信仰|意愿|自愿|真实姓名|真实名字|显然|不确定|根据情况|取决于|由.{1,10}决定",
    "另查条目或表格":r"下表|上表|表格|见表|见附录|见第.{1,4}章|详见|具体见|数据见|数据参照|数据资料|怪物图鉴|怪物手册|城主指南|玩家手册|见.{1,12}相关条目|按照.{2,20}所述",
}
REVIEW_TAGS = {tag:re.compile(pattern,re.I) for tag,pattern in REVIEWS.items()}
# These are literal headers and row grammars, not answers to sample questions.
TABLE_ROWS = {
    "体型 HP AC 攻击 力量 敏捷":r"^(?:微|小|中|大|巨)型\s+\d+\s+\d+",
    "等级 状况":r"^\d+\s+[\u3400-\u9fff]",
    "材质 持续时间":r"^.{1,65}\s\d+\s*(?:日|小时|分钟)$",
    "d100 种族":r"^\d+(?:[-~～]\d+)?\s+\S+",
    "熟悉程度 遇难 相似地区 目标错误 目标正确":r"^\S+\s+(?:(?:\d+[-~～]\d+|—)\s+){3}(?:\d+[-~～]\d+|—)$",
    "了解程度 豁免调整值":r"^.+?\s+[+−-]\d+$",
    "联系程度 豁免调整值":r"^.+?\s+[+−-]\d+$",
}
TABLE_PATTERNS = {header:re.compile(pattern) for header,pattern in TABLE_ROWS.items()}
BOUNDARY = re.compile(r"(?<=[。！？!?])(?!(?:[）)」』”]))|(?<=[。！？!?][）)」』”])|(?m:^\s*(?=•|升环施法效应|\d+[.．]\s*[\u3400-\u9fff]))")
OPTION = re.compile(r"^(?:\d+[.．]?\s*)?([\u3400-\u9fff]{1,16})\s+[A-Za-z][A-Za-z ’'\-\n]+[。．.]")
CATEGORY_HINTS = {
    "目标与资格":"能否 对谁 谁能 持有 生物 可否 目标 自愿 自己 敌人 选几个",
    "距离与区域":"多远 隔着 隔墙 几尺 拐角 范围 接触 屏障 直线 穿墙",
    "持续与专注":"多久 多长时间 专注 持续 钟头 持续时间",
    "耗材与价值":"费用 多少钱 成本 材料 消耗 珍珠 金币",
    "豁免与检定":"能救 豁免 骰子 难度 成功 失败 检定",
    "攻击与伤害":"伤害 减半 抗性 命中 攻击 伤多少",
    "升环与成长":"升环 高环 升级 几级 戏法成长",
    "终止与重试":"解除 取消 打断 结束 提前 停止 再试 重复",
    "表格与随机":"查表 骰面 投出 随机 对应 几率 概率",
}


def flat(text):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",text)).casefold()


@dataclass(frozen=True)
class Piece:
    """Map logical reading order into both the complete section and the physical page."""
    lo:int
    hi:int
    page:int
    source_start:int
    page_start:int


def page_pieces(ref):
    raw=ref["text"];marks=list(MARK.finditer(raw))
    if not marks:raise ValueError(f"{ref['id']}缺少原页标记")
    parts=[];pieces=[];cursor=0
    for i,m in enumerate(marks):
        page=int(m[1]);end=marks[i+1].start() if i+1<len(marks) else len(raw)
        chunk=raw[m.end():end].rstrip()
        foot=re.search(rf"(?:^|\n){page}\s*$",chunk)
        if foot:chunk=chunk[:foot.start()].rstrip()
        if not chunk:continue
        origin=library.page("phb",page)
        start=origin.find(chunk)
        if start<0 or origin.find(chunk,start+1)>=0:raise ValueError(f"{ref['id']}无法在原页{page}唯一定位正文")
        if parts:parts.append("\n");cursor+=1
        pieces.append(Piece(cursor,cursor+len(chunk),page,m.end(),start));parts.append(chunk);cursor+=len(chunk)
    return "".join(parts),pieces


def trim(text,start,end):
    while start<end and text[start].isspace():start+=1
    while end>start and text[end-1].isspace():end-=1
    return start,end


def spans(text,pieces,lo,hi):
    for p in pieces:
        start,end=trim(text,max(lo,p.lo),min(hi,p.hi))
        if start<end:
            a=start-p.lo;b=end-p.lo
            yield {"page":p.page,"page_start":p.page_start+a,"page_end":p.page_start+b,
                   "start":p.source_start+a,"end":p.source_start+b,"quote":text[start:end]}


def body_runs(text,start):
    """Identify printed tables before splitting prose; retain full rows and real column headings."""
    lines=[(m.start(),m.end(),m[0].rstrip()) for m in re.compile(r"[^\n]+").finditer(text,start)]
    i=0;body=start
    while i<len(lines):
        lo,hi,line=lines[i];line=line.strip()
        if line not in TABLE_PATTERNS and line!="d10 行为":i+=1;continue
        if body<lo:yield "正文",body,lo,""
        title=lines[i-1][2] if line=="等级 状况" and i else ""
        context=" / ".join(x for x in [title,line] if x)
        yield "表头",lo,hi,context
        j=i+1
        if line=="d10 行为":
            # The four outcomes have wrapped sentences, and the following
            # prose resumes after the final die interval's complete sentence.
            while j<len(lines):
                row_lo,row_hi,row=lines[j]
                die=re.match(r"^(\d+)(?:[-~～](\d+))?\s+",row)
                if not die:break
                j+=1
                while j<len(lines) and not re.match(r"^\d+(?:[-~～]\d+)?\s+",lines[j][2]):
                    if int(die[2] or die[1])==10 and text[row_lo:row_hi].rstrip().endswith("。"):break
                    row_hi=lines[j][1];j+=1
                yield "表行",row_lo,row_hi,context
        else:
            matcher=TABLE_PATTERNS[line]
            while j<len(lines) and matcher.match(lines[j][2].strip()):
                yield "表行",lines[j][0],lines[j][1],context;j+=1
        if j==i+1:raise ValueError(f"空表头 {context}")
        body=lines[j-1][1];i=j
    if body<len(text):yield "正文",body,len(text),""


def parse(name,ref):
    text,pieces=page_pieces(ref);marks=list(FIELDS.finditer(text))
    if [m[1] for m in marks]!=list(LABEL):raise ValueError(f"{name}的四项表头不完整")
    clauses=[]
    def add(kind,lo,hi,context="",extra=()):
        lo,hi=trim(text,lo,hi)
        if lo>=hi:return
        fields=list(spans(text,pieces,lo,hi));value=flat(text[lo:hi])
        categories=list(extra);review=[]
        if kind=="正文" or kind=="表行":
            tagged_value=value+flat(context) if kind=="表行" else value
            categories.extend(tag for tag,pattern in RULE_TAGS.items() if pattern.search(tagged_value))
            if not categories:
                categories.append("其他正文");review.append("本句未识别专项标签")
        elif kind=="法术成分" and RULE_TAGS["耗材与价值"].search(value):categories.append("耗材与价值")
        elif kind=="持续时间" and "特殊" in value:review.append("持续时间须连读正文")
        if kind=="环阶与学派" and "换" in value:review.append("原页环阶字形待辨")
        review.extend(tag for tag,pattern in REVIEW_TAGS.items() if pattern.search(value))
        if len(fields)>1:review.append("跨页或分段续句")
        clauses.append({"id":f"{ref['id']}#c{len(clauses)+1:03}","spell":name,"source":ref["id"],
                        "kind":kind,"categories":list(dict.fromkeys(categories)),"context":context,"parts":fields,"review":review})
    school_start=text.rfind("\n",0,marks[0].start()-1)+1
    add("环阶与学派",school_start,marks[0].start(),extra=["环阶与学派"])
    for i,m in enumerate(marks):
        end=marks[i+1].start() if i<3 else text.index("\n",m.start())
        add(m[1],m.start(),end,extra=[LABEL[m[1]]])
    body_start=end;context="";upgrade=False
    for kind,lo,hi,heading in body_runs(text,body_start):
        if kind!="正文":
            add(kind,lo,hi,heading,["表格与随机"]);context="";continue
        cuts=[lo]
        for boundary in BOUNDARY.finditer(text,lo,hi):
            previous=text[cuts[-1]:boundary.start()].strip()
            # A heading names the following rule. Keep its first operative
            # sentence so that a cited result cannot consist of a heading alone.
            if (previous=="升环施法效应。" or OPTION.fullmatch(previous)
                    or re.fullmatch(r"第\s*\d+(?:\s*[~～-]\s*\d+)?\s*轮。",previous)
                    or re.match(r"\s*[）)」』”]",text[boundary.start():hi])):continue
            cuts.append(boundary.start())
        cuts.append(hi)
        for a,b in zip(cuts,cuts[1:]):
            a,b=trim(text,a,b)
            if a>=b:continue
            part=text[a:b];special=[]
            if part.startswith("升环施法效应"):context="升环施法效应";upgrade=True
            elif option:=OPTION.match(part):context=option[1];upgrade=False
            if upgrade:special.append("升环与成长")
            if part.startswith("•"):special.append("选项与限制")
            add(kind,a,b,context,special)
    return clauses


def _canonical(name):
    return SPELL_NAMES.get(name.strip().replace("／","/"),name.strip().replace("／","/"))


@lru_cache(maxsize=512)
def _cached(signature,name):
    idx=handbook._spell_index(signature);sid=idx.get(name.casefold())
    if sid is None:return []
    ref=library.read(sid)
    if ":L" in sid:
        rows=[]
        for i,line in enumerate(ref["text"].splitlines()):
            if not line.strip() or line.startswith(("#","---","___","**职业")):continue
            match=re.match(r"^- \*\*(.+?):\*\*",line)
            kind="环阶与学派" if i==1 else match[1] if match else "正文"
            tags=[label for label,pattern in RULE_TAGS.items() if pattern.search(line)]
            rows.append(dict(id=f"{sid}#c{len(rows)+1:03}",spell=name,source=sid,kind=kind,
                             categories=tags or [LABEL.get(kind,kind)],context="",review=[],
                             parts=[dict(page=ref["start"]+i,quote=line)]))
        return rows
    printed=ref["text"].splitlines()[1].split()[0]
    return parse(_canonical(printed),ref)


def clauses_for(name, *, categories=(),query="",limit=None):
    """Read clauses in book order, optionally filter tags or rank by a situation. Parts are exact quotes."""
    if not isinstance(name,str) or not name.strip():return []
    library.prepare()
    all_rows=_cached(library._ready,_canonical(name))
    wanted={categories} if isinstance(categories,str) else set(categories)
    rows=[r for r in all_rows if not wanted or wanted.intersection(r["categories"])]
    if query and rows:
        q=flat(query);cleaned=q.replace(flat(name),"")
        grams={cleaned[i:i+2] for i in range(len(cleaned)-1) if re.fullmatch(r"[\w\u3400-\u9fff]{2}",cleaned[i:i+2])}
        hints={tag for tag,terms in CATEGORY_HINTS.items() if any(w in cleaned for w in terms.split())}
        numeric=set(re.findall(r"\d+(?:d\d+|尺|寸|分钟|小时|日|环|级)?",cleaned))
        variants=(("复制","模仿"),("失去施展","无法施放"),("施放","施展"),("看见","看到"),("同意","自愿"),
                  ("消失","终止"),("提前停止","提前结束"),("挡住","阻挡"),("同一平面","同一位面"))
        for a,b in variants:
            if a in cleaned:grams.add(b)
            if b in cleaned:grams.add(a)
        texts={r["id"]:flat("".join(p["quote"] for p in r["parts"])) for r in rows}
        weights={g:log1p((len(rows)+1)/(1+sum(g in v for v in texts.values()))) for g in grams}
        rolled=re.search(r"(?:掷到|掷出|骰到|骰出|投出|投到|掷得|点数为|骰面为?)\s*(\d+)",cleaned)
        def score(row):
            value=texts[row["id"]]
            points=sum(w for g,w in weights.items() if g in value)+2*sum(x in value for x in numeric)
            if row["kind"]=="表行":
                context=flat(row["context"])
                points+=sum(0.6*w for g,w in weights.items() if g in context)
                first=row["parts"][0]["quote"].split()[0]
                points+=4*int(len(first)>=2 and flat(first) in cleaned)
                die=re.fullmatch(r"(\d+)(?:[-~～](\d+))?",first)
                if rolled and die and int(die[1])<=int(rolled[1])<=int(die[2] or die[1]):points+=15
            return points+1.3*len(hints.intersection(row["categories"]))+int(row["kind"] in {"正文","表行"})
        rows=sorted(rows,key=score,reverse=True)
    if limit is not None:
        if type(limit) is not int or limit<0:raise ValueError("limit 应为非负整数")
        rows=rows[:limit]
    from copy import deepcopy
    return deepcopy(rows)


def focus(name,query,limit=8):
    """Small prompt supplement. A nearby heading is context, not an independent statement of eligibility."""
    return [{"id":r["id"],"source":r["source"],"tags":r["categories"],"context":r["context"],
             "parts":[{"page":p["page"],"quote":p["quote"]} for p in r["parts"]],"review":r["review"]}
            for r in clauses_for(name,query=query,limit=limit)]


def read(clause_id):
    m=re.fullmatch(r"(phb:r\d+-\d+|[a-z]+:L\d+)#c(\d+)",str(clause_id))
    if not m:return None
    ref=library.read(m[1])
    if ref and ":L" in m[1]:
        return next((r for r in clauses_for(ref["text"].splitlines()[0].lstrip("# ").split()[0]) if r["id"]==clause_id),None)
    if not ref or not FIELDS.search(ref["text"]):return None
    name=_canonical(ref["text"].splitlines()[1].split()[0])
    return next((r for r in clauses_for(name) if r["id"]==clause_id),None)

COLUMNS=["法术","职业和环阶","既有结算分类","法术原文ID","条款ID","段别","检索分类","附近小标题或同表列头","须结合原文的原因",
         "同一条款分片序号","分片总数","PDF页","物理页起始字符","物理页结束字符","法术正文起始字符","法术正文结束字符","本页连续原文"]


def fresh_pages():
    """Read PHB spell pages 211-289 independently of the SQLite index."""
    from books import book_bundle
    pdf=library._files()["phb"]
    if book_bundle.is_bundle(pdf):
        sheets=book_bundle.read(pdf)["raw"][210:289]
        if len(sheets)<79:raise ValueError("本地 PHB 第211至289页不完整")
        return {211+i:page.strip() for i,page in enumerate(sheets)}
    import shutil
    import subprocess
    result=subprocess.run([shutil.which("pdftotext") or "pdftotext","-raw","-f","211","-l","289",
                           "-enc","UTF-8",str(pdf),"-"],capture_output=True,check=True,timeout=90)
    sheets=result.stdout.decode("utf-8").replace("\r","").split("\f")
    if len(sheets)<79:raise ValueError("本地 PHB 第211至289页不完整")
    return {211+i:page.strip() for i,page in enumerate(sheets[:79])}


def verify(ref,clauses,pages):
    """Prove every non-space character after the bilingual title has one index owner."""
    text,pieces=page_pieces(ref)
    expected=re.sub(r"\s+","",text.split("\n",1)[1])
    recovered=[];last=0
    for clause in clauses:
        if not clause["parts"] or clause["source"]!=ref["id"]:raise ValueError(clause["id"])
        for part in clause["parts"]:
            quote=part["quote"];start,end=part["start"],part["end"]
            whole=pages[part["page"]]
            if not quote or start<last or ref["text"][start:end]!=quote or whole[part["page_start"]:part["page_end"]]!=quote:
                raise ValueError(f"{clause['id']}的连续引文或位置不符")
            recovered.append(re.sub(r"\s+","",quote));last=end
    if "".join(recovered)!=expected:raise ValueError(f"{ref['id']}有原文漏句或重复")
    return pieces


def audit():
    """Compare source completeness and tag coverage with the pre-existing resolver inventory."""
    import hashlib
    from collections import defaultdict
    with BASELINE.open(encoding="utf-8-sig") as fp:
        previous={row["法术真名"]:row["结算方式"] for row in csv.DictReader(fp)}
    classes=tables()[0]
    names=set.union(*(set(book) for book in classes.values()))
    if set(previous)!=names or len(names)!=361:raise ValueError("职业法表与既有逐项能力表的法术范围不一致")
    pages=fresh_pages();covered={p:bytearray(len(t)) for p,t in pages.items()}
    counts=Counter();spell_counts=defaultdict(set);rows=[];spell_records=[]
    index={};pdf=library._files()["phb"]
    for name in sorted(names):
        clauses=clauses_for(name)
        if not clauses or clauses[0]["spell"]!=name:raise ValueError(f"无法定位{name}")
        ref=library.read(clauses[0]["source"]);scope=previous[name]
        if ref["id"] in index:raise ValueError(f"两个法术重用同一正文 {name}")
        index[ref["id"]]=name
        for piece in verify(ref,clauses,pages):
            a=piece.page_start;b=a+piece.hi-piece.lo
            if any(covered[piece.page][a:b]):raise ValueError(f"{name}与相邻法术正文重叠")
            covered[piece.page][a:b]=b"\x01"*(b-a)
        owners="、".join(f"{job}{book[name]}环" for job,book in classes.items() if name in book)
        for c in clauses:
            groups=[("总计","全部条款"),("段别",c["kind"])]
            groups.extend(("分类",v) for v in c["categories"])
            groups.extend(("须结合原文",v) for v in c["review"])
            for group,label in groups:
                for scope_key in [scope,"全部"]:
                    key=(group,label,scope_key);counts[key]+=1;spell_counts[key].add(name)
            for i,p in enumerate(c["parts"],1):
                rows.append([name,owners,scope,ref["id"],c["id"],c["kind"],"、".join(c["categories"]),c["context"],
                             "、".join(c["review"]),i,len(c["parts"]),p["page"],p["page_start"],p["page_end"],p["start"],p["end"],p["quote"]])
        spell_records.append((name,scope,clauses))
    # The first page also contains a preceding class spell list. The picture-only
    # break, footers and inter-entry spaces do not count as body content.
    first=min(piece["page_start"] for _,_,cs in spell_records for c in cs for piece in c["parts"] if piece["page"]==211)
    first_title=pages[211].rfind("\n",0,pages[211].rfind("\n",0,first))+1
    for page,raw in pages.items():
        begin=first_title if page==211 else 0
        end=len(raw);footer=re.search(rf"(?:^|\n){page}\s*$",raw)
        if footer:end=footer.start()
        missing=[ch for i,ch in enumerate(raw[begin:end],begin) if not ch.isspace() and not covered[page][i]]
        if missing:raise ValueError(f"第{page}页仍有正文未归属：{''.join(missing[:60])}")
    rows.sort(key=lambda v:(v[11],v[12],v[10]))
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    with OUTPUT.open("w",encoding="utf-8-sig",newline="") as fp:
        writer=csv.writer(fp);writer.writerow(COLUMNS);writer.writerows(rows)
    total=counts["总计","全部条款","全部"]
    opened="按原文情境裁定";specific="含专用结算"
    def coverage(group,label,scope):
        key=group,label,scope
        return f"{len(spell_counts[key])} / {counts[key]}"
    note=["# 法术正文条款核查","",
          f"本地《玩家手册》PHB 第211至289页收录 {len(names)} 个法术。本次回查得到 {total} 条，CSV 有 {len(rows)} 个可分别定位的连续引文分片。原 PDF 文件的 SHA-256 为 `{hashlib.sha256(pdf.read_bytes()).hexdigest()}`。","",
          f"既有法术能力表列为按原文情境裁定的有 {len(spell_counts['总计','全部条款',opened])} 种（{counts['总计','全部条款',opened]} 条），列为含专用结算的有 {len(spell_counts['总计','全部条款',specific])} 种（{counts['总计','全部条款',specific]} 条）。本表检验引文与页码，效果回放成绩在原有《法术逐项能力.csv》单独记录。","",
          "每行保留同一物理页内的一段连续原文，包括中文排版的原始换行。页内位置从该页 `pdftotext -raw` 输出去除首尾空白后以零起算，起始含、结束不含。正文位置采用 `library.read(法术原文ID)['text']` 的零起始偏移。跨页续句共用条款 ID，按分片序号依次阅读。表行附有印刷列头，附近小标题帮助回读所在段落。","",
          "生成时重新用 Poppler 从本地 PDF 读取第211至289页，并验证每个引文与两个位置。每个法术自环阶学派至正文结尾的非空白字符均须恰好覆盖一次。另检查这些页自第一条法术标题至末页正文均有唯一所属法术。法术前的职业列表、页码、插画和空白不计。","",
          "标注依据句子中的词形、正文小标题和表头；分类可以重叠。未识别专项标签的句子整句保留。检索标签供定位原文，完整施法仍需结合前后句、表内行列、对象与现场。标为 DM 明示裁量表示本句直接提到主持人，其他含糊情形可能仍需人工辨认。","",
          "下表各格依次为法术数 / 条款数。","","| 规则类别 | 全部 | 按原文情境裁定 | 含专用结算 |","|---|---:|---:|---:|"]
    for group in ("分类","须结合原文"):
        if group=="须结合原文":note.extend(["","## 需连读或结合现场的段落","","| 标记 | 全部 | 按原文情境裁定 | 含专用结算 |","|---|---:|---:|---:|"])
        labels=sorted({label for g,label,_ in counts if g==group})
        for label in labels:note.append("| "+" | ".join([label,*[coverage(group,label,scope) for scope in ("全部",opened,specific)]])+" |")
    note.extend(["","## 复核入口","",
                 "运行 `python -X utf8 spell_clauses.py` 可重新核对并生成本表；运行 `python -X utf8 -m unittest test_spell_clauses` 可验证引文、跨页续句、表格和针对性查询。使用 `clauses_for(法术名)` 可按原书顺序通读，`focus(法术名, 问题)` 提供与提问相关的条款，`read(条款ID)` 取得各分片及原页位置。",""])
    SUMMARY.write_text("\n".join(note),encoding="utf-8")
    return len(names),total,len(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--spell");parser.add_argument("--query",default="");args=parser.parse_args()
    if args.spell:
        for r in focus(args.spell,args.query):print(r)
    else:print(OUTPUT,audit())
