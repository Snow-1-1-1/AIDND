"""Structured character options read from the optional local Markdown exports."""
import os
from pathlib import Path
import re

ROOT=Path(os.environ.get("AIDM_BOOKS_DIR",Path(__file__).resolve().parents[1]))
FILES={"mpmm":"魔邓肯巨献_多元宇宙的怪物.md","xge":"珊娜萨的万事指南.md","tce":"塔莎的万事坩埚.md","sac":"贤者谏言合集（2014）.md"}
FILES.update(ftd="费资本的巨龙宝库.md",bgg="毕格比巨献：巨人之荣耀.md",scag="剑湾冒险者指南.md")
ALIASES={"战旗骑士":"紫龙骑士","紫龙骑士(旗将)":"紫龙骑士","永亡宗":"长死宗","不朽者宗主":"不朽者","魔契师":"邪术师","战地匠师":"战斗铁卫","剑咏":"剑咏者","灵能战士":"灵能武士","慈悲宗":"命流宗",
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

OPTION_FEATURES={}
ANCESTRIES={}
RACE_ALIASES={}
CANTRIPS={}
DOMAIN_SPELLS={}
STRIKE_REQUIREMENTS={}
jobs={"神龙宗":"武僧","龙兽守卫":"游侠","巨人道途":"野蛮人","奥秘领域":"牧师","王冠之誓":"圣武士",
      "长死宗":"武僧","紫龙骑士":"战士","不朽者":"邪术师","战狂道途":"野蛮人","日魂宗":"武僧",
      "策士":"游荡者","剑客":"游荡者","风暴术法":"术士"}
for kind in ("ftd","bgg","scag"):
    for chapter,title,body,sid in sections(kind):
        name=ALIASES.get(title.split()[0],title.split()[0])
        base=re.match(r"(龙裔|半身人) \((色彩|宝石|金属|鬼智)\)",title)
        if base:
            name=base[2]+base[1]
            RACE_ALIASES[base[0]]=name
            traits=re.findall(r"^\*\*\*([^*]+?)[.。]\*\*\*",body,re.M)
            half=base[1]=="半身人"
            RACES[name]=dict(sizes=["小型" if half else "中型"],speed=25 if half else 30,darkvision=0,
                             movement={},resistances=[],traits=traits,fixed="dex dex wis" if half else "")
            SOURCES["race",name]=sid
            if not half:
                ANCESTRIES[name]={a+"龙":d for a,d in re.findall(r"^\|\s*([\u3400-\u9fff]+)\s*\|\s*([\u3400-\u9fff]+)\s*\|",body,re.M) if d!="伤害类型"}
        elif name in jobs and (levels:=re.findall(r"^\*\*\*等级 (\d+): (.+?)(?: [A-Z][^*]*)?[.。]\*\*\*",body,re.M)):
            job=jobs[name]
            if name not in SUBCLASSES.setdefault(job,[]):
                SUBCLASSES[job].append(name)
                FEATURES[name]=[(int(level),feature) for level,feature in levels]
                SOURCES["subclass",name]=sid
            if name in ("王冠之誓","奥秘领域"):
                heading=next(i for i,line in enumerate(body.splitlines(),1) if line.startswith("##### ") and "法术" in line)
                SOURCES["domain_spells",name]=f"{kind}:L{int(sid.split(':L')[1])+heading}"
                DOMAIN_SPELLS[name]=" ".join(spell for row in body.splitlines() if re.match(r"^\|\s*\d",row) for spell in re.findall(r"\*([^*]+)\*",row))
        elif chapter in ("龙类专长","专长") and re.search(r" [A-Z]",title):
            FEATS[name]=body
            SOURCES["feat",name]=sid
            if req:=re.search(r"先决条件: 等级 4\+, 巨人打击（(.+?)）",body):STRIKE_REQUIREMENTS[name]=req[1]
        if name in RACES or name in FEATURES:
            for offset,line in enumerate(body.splitlines(),1):
                match=re.match(r"^\*\*\*(?:等级 \d+: )?([^*.。]+?)(?: [A-Z][^*]*)?[.。]\*\*\*",line)
                if match:
                    OPTION_FEATURES[name,match[1]]=f"{kind}:L{int(sid.split(':L')[1])+offset}"
if (path:=ROOT/FILES["scag"]).is_file():
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    for i,line in enumerate(lines):
        if line.startswith("#### ") and i+1<len(lines) and "戏法*" in lines[i+1]:
            name=line[5:].split()[0]
            fields=dict(re.findall(r"^- \*\*(.+?):\*\* (.+)$","\n".join(lines[i+2:i+8]),re.M))
            CANTRIPS[name]=dict(source=f"scag:L{i+1}",page=i+1,school=lines[i+1].strip("*"),
                                time=fields["施法时间"],distance=fields["施法距离"],components=fields["法术成分"],duration=fields["持续时间"])
            SOURCES["spell",name]=CANTRIPS[name]["source"]
