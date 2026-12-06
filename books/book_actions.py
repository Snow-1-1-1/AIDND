"""Parse printed magic item properties and charge tables."""
import re
import unicodedata


def norm(v):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",str(v))).casefold()


POTION_TABLE="dmg:r140-923"


def healing_potion_row(text,item):
    if not re.fullmatch(r"(?:高等|强效|极效)?治疗药水",item):return None
    return re.search(r"^"+re.escape(item)+r"[ \t]+(?:[a-z]+[ \t]+)?\S+[ \t]+(\d+d\d+\+\d+)$",text,re.M)


def worn_properties(hit,need):
    compact=norm(hit["text"])
    spec={"requires_attunement":need,"source":hit["id"]}
    bonus=re.search(r"(?:你的)?ac(和豁免(?:检定)?)?(?:获得|具有|得到)\+(\d+)加值",compact)
    if bonus:
        spec["AC"]=int(bonus[2])
        if bonus[1]:spec["save"]=int(bonus[2])
    spec["unarmored"]="没有穿着护甲也没有使用盾牌" in compact
    if save:=re.search(r"豁免(?:检定)?(?:获得|具有|得到)\+(\d+)加值",compact):spec["save"]=int(save[1])
    if speed:=re.search(r"速度(?:增加|提高|加快)(\d+)(?:英)?尺",compact):spec["speed"]=int(speed[1])
    spec["resists"]=re.findall(r"(心灵|光耀|毒素|寒冷|火焰|力场|死灵|雷鸣|闪电|强酸)(?:伤害)?(?:具有|获得|拥有)?抗性",compact)
    from books.monster_text import STATS
    if save:=re.search(r"((?:(?:力量|敏捷|智力|体质|感知|魅力)[、和或,]*)+)豁免检定上?具有优势",compact):
        spec["save_stats"]=[v for n,v in STATS.items() if n in save[1]]
    if "豁免检定" in compact and "避免或结束" in compact and "优势" in compact:
        spec["save_conditions"]=[n for n in ("麻痹","束缚","恐慌","中毒") if n in compact.replace("限制","束缚")]
    return spec


def attunement_requirement(descriptor):
    clause=re.search(r"\((?:须|需|需要)([^()]*?)同调\)",norm(descriptor))
    return clause[1] if clause else ""


def tables(text):
    result=[]
    header=re.compile(r"^\s*(\d*)d(4|6|8|10|12|20|100|%)\s+([^\d].{0,90})$",re.I)
    row=re.compile(r"^\s*(\d{1,3})(?:\s*[~～–—\-至]\s*(\d{1,3}))?\s+(.+)$")
    lines=text.splitlines()
    for i,line in enumerate(lines):
        match=header.match(line)
        if not match: continue
        count=int(match[1] or 1); sides=int(match[2].replace("%","100"))
        first=count; last=count*sides; expected=first; rows=[]
        for raw in lines[i+1:]:
            if raw.startswith("〔PDF p") or not raw.strip(): continue
            cell=row.match(raw)
            if not cell:
                if rows and not header.match(raw):
                    rows[-1][2]+=" "+raw.strip()
                    continue
                break
            lo=int(cell[1]);hi=int(cell[2] or cell[1])
            lo=100 if lo==0 and sides==100 else lo
            hi=100 if hi==0 and sides==100 else hi
            if lo!=expected or hi<lo or hi>last:break
            rows.append([lo,hi,cell[3].strip()]);expected=hi+1
            if hi==last:break
        if expected==last+1: result.append((match[3].strip(),count,sides,rows))
    return result


def recharge_rule(compact):
    return re.search(r"(黎明|黄昏)(?:时)?(?:每天)?(?:恢复|重新获得)(\d+d\d+(?:[+-]\d+)?|\d+)",compact)
