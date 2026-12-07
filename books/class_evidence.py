from functools import lru_cache
import re
from books import library
from books.catalog import SUBCLASS


FEATURES={
    "野蛮人":"原初道途","吟游诗人":"诗人学院","牧师":"选择领域","德鲁伊":"德鲁伊结社",
    "战士":"武术范型","武僧":"宗派","圣武士":"神圣誓言","游侠":"游侠范型",
    "游荡者":"游荡者范型","术士":"术法起源","邪术师":"异界宗主","法师":"奥术传承",
}

if "奇械师" in SUBCLASS:FEATURES["奇械师"]="奇械师专业"


@lru_cache(maxsize=24)
def _class_fact(signature,job):
    feature=FEATURES[job];rows=library.class_rows(job)
    level=next(i for i,line in enumerate(rows,1) if feature in line)
    if level!=SUBCLASS[job][0]:raise ValueError(f"{job}在本地职业表与建卡选项中的首选等级不一致")
    from books import supplements
    if sid:=supplements.SOURCES.get(("class_feature",feature)):
        hit=library.read(sid)
        return level,hit["start"],{"id":sid,"title":hit["title"],"quote":hit["text"].splitlines()[0]}
    for hit in library.lookup(job+"职业表",["phb"],6):
        if hit["title"].replace("游荡着","游荡者").endswith(job+"职业表"):
            line=next((s for s in hit["text"].splitlines() if re.match(rf"^{level}(?:st|nd|rd|th)\s",s) and feature in s),None)
            if line:return level,hit["start"],{"id":hit["id"],"title":hit["title"],"quote":line}
    raise ValueError(f"无法定位{job}职业表中的选择行")


def wealth_rule(job):
    from books.library import read
    source=read("phb:r143-523")
    match=re.search(r"^"+re.escape(job)+r" (\d)d4(?:[×x](10))? gp",source["text"],re.M)
    if not match:raise ValueError("未找到职业起始财富表")
    evidence={"id":source["id"],"title":source["title"],"quote":match[0]}
    return int(match[1]),int(match[2] or 1),evidence
