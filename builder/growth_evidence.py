from books import catalog as rules_catalog
import re
from books import library


HP_SOURCES={"野蛮人":"phb:r47-895","吟游诗人":"phb:r52-846","牧师":"phb:r57-1186",
            "德鲁伊":"phb:r65-1503","战士":"phb:r71-941","武僧":"phb:r77-1218",
            "圣武士":"phb:r84-39","游侠":"phb:r90-1103","游荡者":"phb:r95-988",
            "术士":"phb:r100-1629","邪术师":"phb:r106-1363","法师":"phb:r113-1498"}

artificer_basics=rules_catalog.supplements.SOURCES.get(("class_basics","奇械师"))
if artificer_basics:
    HP_SOURCES["奇械师"]=artificer_basics


def hp_evidence(job):
    hit=library.read(HP_SOURCES[job])
    text=hit["text"]
    start=text.index("生命骰：")
    if hit["kind"]=="tce":return {"id":hit["id"],"title":hit["title"],"quote":text[start:].splitlines()[0]}
    end=text.index("你的体质调整值",text.index("升级生命值："))+len("你的体质调整值")
    quote=text[start:end]
    return {"id":hit["id"],"title":hit["title"],"quote":quote}

def health_receipt(out,before,after):
    lines=[line for line in out if "升级生命骰：" in line]
    lines.append(f"生命上限 {before} → {after}。")
    return "\n"+"\n".join(lines)

def evidence(name,multiclass):
    hits=[]
    if multiclass:hits.append(library.read("phb:r163-1120"))
    for row in library.lookup(name,"phb",12):
        if re.match(re.escape(name)+r"\s*[A-Za-z]",row["title"].split("·")[-1].strip()):
            hits.append(row);break
    return [{"id":h["id"],"title":h["title"],"quote":h["text"].split("\n",1)[-1][:300].strip()} for h in hits]
