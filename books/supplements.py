"""Structured character options read from the optional local Markdown exports."""
import os
from pathlib import Path
import re

ROOT=Path(os.environ.get("AIDM_BOOKS_DIR",Path(__file__).resolve().parents[1]))
FILES={"mpmm":"魔邓肯巨献_多元宇宙的怪物.md","xge":"珊娜萨的万事指南.md","tce":"塔莎的万事坩埚.md","sac":"贤者谏言合集（2014）.md"}
ALIASES={"魔契师":"邪术师","战地匠师":"战斗铁卫","剑咏":"剑咏者","灵能战士":"灵能武士","慈悲宗":"命流宗",
         "异怪之心":"畸变心智","机关之魂":"时械之魂"}
def sections(kind):
    path=ROOT/FILES[kind]
    if not path.is_file():return
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    chapter=""
    for i,line in enumerate(lines):
        if line.startswith("# "):chapter=line[2:]
        if not line.startswith("## "):continue
        end=i+1
        while end<len(lines) and not re.match(r"^#{1,2} ",lines[end]):end+=1
        yield chapter,line[3:],"\n".join(lines[i+1:end]),f"{kind}:L{i+1}"

RACES={}
SOURCES={}
SUBCLASSES={}
FEATURES={}
CLASS_ROWS=[]
FEATS={}
for chapter,title,body,sid in sections("mpmm"):
    if chapter!="奇幻种族":continue
    name=title.split()[0]
    if element:=re.match(r"元素裔 \((.)\)",title):name=element[1]+"元素裔"
    speed=re.search(r"\*\*速度:\*\* (\d+) 尺([^\n]*)",body)
    sizes=re.search(r"\*\*体型:\*\* ([^\n]*)",body)[1]
    traits=dict(re.findall(r"^\*\*\*([^*]+?)[.。]\*\*\* ([^\n]+)",body,re.M))
    dark=re.search(r"(\d+)\s*尺",traits.get("黑暗视觉",""))
    resists={damage for line in traits.values() for sentence in line.split("。") if "伤害" in sentence and "抗性" in sentence
             for damage in ("暗蚀","光耀","火焰","毒素","强酸","心灵","闪电","寒冷") if damage in sentence}
    RACES[name]={"sizes":re.findall(r"[小中]型",sizes),"speed":int(speed[1]),"darkvision":int(dark[1]) if dark else 0,
                 "movement":{key:int(speed[1]) for word,key in (("飞行","flight_speed"),("游泳","swim_speed"),("攀爬","climb_speed")) if word in speed[2]},
                 "resistances":sorted("黯蚀" if d=="暗蚀" else d for d in resists),"traits":list(traits)}
    SOURCES["race",name]=sid
for chapter,title,body,sid in sections("tce"):
    if chapter=="原书分页导出补遗" and title=="奇械师建卡资料":
        SOURCES["class_basics","奇械师"]=sid
    if chapter=="角色选项" and title=="奇械师" and body.strip():
        SOURCES["class",title]=sid
    if not re.search(r" [A-Z]",title):continue
    name=ALIASES.get(title.split()[0],title.split()[0])
    if chapter=="专长":
        FEATS[name]=body
        SOURCES["feat",name]=sid
    elif name=="奇械师":
        SOURCES.setdefault(("class",name),sid)
        first=int(sid.partition(":L")[2])
        for line_number,line in enumerate(body.splitlines(),first+1):
            heading=re.match(r"^#### 等级 (\d+): (\S+) [A-Z]",line)
            if heading and heading[2]=="属性值提升":SOURCES["asi_level",int(heading[1])]=f"tce:L{line_number}"
            if heading:SOURCES.setdefault(("class_feature",heading[2]),f"tce:L{line_number}")
        entries=re.findall(r"^#### 等级 (\d+): (.+?)(?: [A-Z].*)?$",body,re.M)
        CLASS_ROWS=["、".join(text for lv,text in entries if int(lv)==n) for n in range(1,21)]
    elif chapter in {"角色选项","野蛮人","吟游诗人","牧师","德鲁伊","战士","武僧","圣武士","游侠","游荡者","术士","魔契师","法师"} and re.search(r"^\*\*\*等级 \d+",body,re.M):
        job="奇械师" if chapter=="角色选项" else ALIASES.get(chapter,chapter)
        FEATURES[name]=[(int(lv),text.strip()) for lv,text in re.findall(r"^\*\*\*等级 (\d+): (.+?)(?: [A-Z][^*]*)?[.。]\*\*\*",body,re.M)]
        SUBCLASSES.setdefault(job,[]).append(name)
        SOURCES["subclass",name]=sid
