"""Read the printed PHB equipment tables for questions about ordinary items."""
from functools import lru_cache
from fractions import Fraction
import re
import unicodedata

from books import library


FIELDS = re.compile(r"价格|价钱|售价|多少钱|多少金币|重量|多重|几磅|多少磅|伤害骰|伤害类型|伤害|射程|属性|特性|护甲等级|力量要求|力量需求|隐匿|潜行|AC",re.I)
WEAR = re.compile(r"穿|着装|装着|卸甲|卸下|脱下|脱掉|戴上|摘下")
HOW_LONG = re.compile(r"多久|多长时间|几分钟|多少分钟|几个动作|耗时|要多长")
ROW = re.compile(r"^\s*([\u3400-\u9fff]+)\s+[a-z][a-z ]*?\s+([\d,]+\s+[gsc]p)\s+(.+)$",re.I)
SUBJECT = re.compile(r"我想(?:用|拿)(?:一把|一柄|一支|一张|一条|一个)?([\u3400-\u9fff]{1,8})攻击[，,]\s*它")
WORDS = re.compile(r"玩家手册|规则咨询|查手册|查规则|规则书|桌外|请问|我想知道|我想了解|请告诉我|请列出|请查一下|比较一下|比较|对比|标准|普通|基础|武器|防具|装备表|表里|一把|一柄|一张|一件|一个|分别|各自|各有|原书|书上|书里的|多少|有哪些|有什么|是什么|要多少|是多少|多长|是什么样的|它们|请|的|是|和|与|及|有|它|呢|吗|为|重|值")
PUNCT=re.compile(r"[\s，,。？?：:、；;「」《》]+")

SUPPLY_ROW = re.compile(r"^([\u3400-\u9fff]+)\s+([A-Za-z].*?)\s+([\d,]+\s+(?:cp|sp|ep|gp|pp))\s+(－|—|(?:\d+½|½|\d+/\d+|\d+)\s*磅(?:[（(]承满[）)])?)$")
UNIT = {"箭":"支", "吹矢":"支", "弩矢":"支", "投石索弹丸":"枚", "滚珠":"粒", "铁蒺藜":"枚", "长铁钉":"根"}
GEAR_PRICE = r"价格|价钱|售价|多少钱|多少金币"
GEAR_WEIGHT = r"重量|多重|几磅|多少磅"


@lru_cache(maxsize=2)
def supplies(signature):
    """Keep a single column's exact row so a citation never includes its neighbour."""
    items={}
    for page in (150,154):
        hit=library.read(f"phb:p{page}")
        for line in hit["text"].splitlines():
            matched=SUPPLY_ROW.fullmatch(line.strip())
            if not matched:continue
            name,description,price,weight=matched.groups()
            row=(page,hit["id"],hit["title"],line.strip(),price,weight,description,name)
            items[name]=row
            alias=re.search(r"或([\u3400-\u9fff]+)\s+[A-Za-z]",description)
            if alias:items[alias[1]]=row
    return items


def supply_column(row, question, single=False):
    _,_,_,_,price,weight,description,name=row
    label=name
    package=re.search(r"[（(]([^）)]+)[）)]",description)
    if package:
        unit=package[1]
        if unit.isdecimal() and name in UNIT:unit=f"{unit}{UNIT[name]}一组"
        label+="（"+unit+"）"
    fields=[]
    record=library.item(name) if single else None
    if single and (not record or record["lot_size"]<=1):return None
    if re.search(GEAR_PRICE,question):
        if single:
            share=Fraction(record["price_cp"],record["lot_size"])
            fields.append(f"原表按整组计价 {price}，分摊到一{UNIT[name]}为 {share} cp")
        else:fields.append("价格 "+price)
    if re.search(GEAR_WEIGHT,question):
        if weight in {"－","—"}:fields.append("重量栏为「"+weight+"」，书中未给出磅数")
        elif single:
            if record["weight_lb"] is None:return None
            pounds=Fraction(str(record["weight_lb"]))/record["lot_size"]
            fields.append(f"一{UNIT[name]}折合 {pounds} 磅（整组 {weight}）")
        else:fields.append("重量 "+weight)
    return label+"　"+"，".join(fields) if fields else None


@lru_cache(maxsize=2)
def tables(signature):
    rows={}
    for page in (145,149):
        hit=library.read(f"phb:p{page}:layout")
        for line in hit["text"].splitlines():
            m=ROW.match(line)
            if m:
                rows[m[1]]=(page,hit["id"],hit["title"],line.strip(),m[2],m[3])
    return rows


def names_in(text,rows):
    # 长矛 and 矛 can both appear in a comparison. Match the longest at each position.
    return list(dict.fromkeys(re.findall("|".join(sorted(map(re.escape,rows),key=len,reverse=True)),text)))


def references(text):
    ids=[]
    if WEAR.search(text) and HOW_LONG.search(text) and re.search("甲|盾",text):
        ids.append("phb:p146:layout")
    if FIELDS.search(text):
        library.prepare()
        rows=tables(library._ready)
        if re.search(GEAR_PRICE+"|"+GEAR_WEIGHT,text):
            rows={**supplies(library._ready),**rows}
        ids.extend(rows[name][1] for name in names_in(text,rows))
    return [library.read(sid) for sid in dict.fromkeys(ids)]


def answer(question):
    text=unicodedata.normalize("NFKC",question).strip()
    if not FIELDS.search(text):return None
    # A question about a particular attack, an enchanted item, an individual
    # character, a sale or a special property still needs its own context.
    text=SUBJECT.sub(r"\1",text)
    library.prepare()
    rows={**supplies(library._ready),**tables(library._ready)}
    names=names_in(text,rows)
    if not names:return None
    single=False
    if len(names)==1 and names[0] in UNIT:
        name=names[0]
        counted=re.search(r"(?:一|1|每|单)"+UNIT[name]+re.escape(name),text)
        if counted:
            single=True
            text=text[:counted.start()]+name+text[counted.end():]
    rest=re.sub("|".join(map(re.escape,sorted(names,key=len,reverse=True))),"",text)
    rest=re.sub(r"(?:常规|正常|普通|最大|最远)(?=射程)","",rest)
    if "射程" in text:rest=re.sub(r"多少(?:英)?尺|几(?:英)?尺","多少",rest)
    if PUNCT.sub("",WORDS.sub("",FIELDS.sub("",rest))):return None
    evidence=[];lines=[]
    for name in names:
        if rows[name][0] in {150,154}:
            if re.search(r"伤害|射程|属性|特性|护甲等级|力量要求|力量需求|隐匿|潜行|AC",question,re.I):return None
            line=supply_column(rows[name],text,single)
            if not line:return None
            _,sid,title,quote,*_=rows[name]
            evidence.append({"id":sid,"title":title,"quote":quote})
            lines.append(f"{line} [{len(evidence)}]")
            continue
        page,sid,title,quote,price,fields=rows[name]
        if page==149:
            data=re.fullmatch(r"(—|\d+(?:d\d+)?\s+(?:穿刺|挥砍|钝击))\s+(—|[\d/]+\s*磅)\s+(.+)",fields)
            if not data:return None
            damage,weight,traits=data.groups()
            columns=[("价格",price,r"价格|价钱|售价|多少钱|多少金币"),("伤害",damage,"伤害"),
                     ("重量",weight,r"重量|多重|几磅|多少磅"),("属性",traits,"属性|特性")]
            if "射程" in text:
                limits=re.search(r"射程\s*(\d+)\s*/\s*(\d+)",traits)
                if not limits:return None
                columns.extend([("常规射程",limits[1]+" 尺","射程"),("最大射程",limits[2]+" 尺","射程")])
        else:
            data=re.fullmatch(r"(.+?)\s{2,}(力量\s*\d+|－|—)\s+(劣势|－|—)\s+(\d+\s*磅)",fields)
            if not data:return None
            ac,strength,stealth,weight=data.groups()
            columns=[("价格",price,r"价格|价钱|售价|多少钱|多少金币"),("护甲等级",ac,"护甲等级|AC|属性|特性"),
                     ("力量要求",strength,"力量|属性|特性"),("隐匿",stealth,"隐匿|潜行|属性|特性"),
                     ("重量",weight,r"重量|多重|几磅|多少磅")]
        if (page==149 and re.search(r"护甲等级|力量要求|力量需求|隐匿|潜行|AC",question,re.I)
                or page==145 and re.search(r"伤害|射程",question)
                or page==149 and "射程" in question and "射程" not in fields):
            return None
        evidence.append({"id":sid,"title":title,"quote":quote})
        detail="，".join(f"{label} {value}" for label,value,pattern in columns if re.search(pattern,text,re.I))
        lines.append(f"{name}　{detail} [{len(evidence)}]")
    if "射程" in text:
        hit=library.read("phb:r195-217")
        quote=hit["text"].split("某些远程攻击",1)
        if len(quote)==2:
            evidence.append({"id":hit["id"],"title":hit["title"],"quote":"某些远程攻击"+quote[1]})
            lines.append(f"超过常规射程、仍在最大射程内时，攻击具有劣势；超过最大射程就无法指定该目标。 [{len(evidence)}]")
    return "\n".join(lines),evidence
