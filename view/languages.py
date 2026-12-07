from books import library
from engine.languages import EXOTIC, SECRET, STANDARD, approved_linguist_languages, table


RULE="phb:r123-0"

TRAIN="phb:r187-1617"

def evidence(*refs):
    result=[]
    for ref in dict.fromkeys(refs):
        if not ref or not ref.startswith("phb:"):continue
        row=library.read(ref)
        if row:result.append({"id":ref,"title":row["title"],"quote":row["text"].split("\n",1)[-1][:440]})
    return result

def profile(card,racial=None):
    from view.ancestry import racial_profile
    from engine.knowledge_domain import BLESSING_REF
    known=card.get("languages") or []
    if racial is None:racial=racial_profile(card) if card.get("race") else {}
    racial=racial or {}
    grants={}
    def grant(languages,label,ref):
        for lang in languages:
            if lang in known and label not in [g["label"] for g in grants.get(lang,[])]:
                grants.setdefault(lang,[]).append({"label":label,"ref":ref})
    race=card.get("race","种族")
    grant(racial.get("native_languages",[]),race+"固定语言",(racial.get("language_source") or {}).get("id",RULE))
    chosen=card.get("creation_languages",{});parts=[]
    if chosen.get("racial_count"):parts.append(race)
    if chosen.get("background_count"):parts.append(card.get("background","")+"背景")
    if parts:grant(chosen.get("selected",[]),"、".join(parts)+"的建卡自选",RULE)
    grant((card.get("custom_background") or {}).get("languages",[]),"自订背景","phb:p125")
    picks=card.get("choices",{})
    grant(picks.get("知识祝福语言",[]),"知识祝福",BLESSING_REF)
    if "龙族血脉" in (card.get("subclass"),*card.get("subclasses",{}).values()):
        grant(["龙语"],"术士·巨龙先祖","phb:r102-1563")
    grant(picks.get("宿敌语言",[]),"游侠宿敌","phb:r91-0")
    grant(picks.get("专长·语言学家",{}).get("languages",[]),"语言学家专长","phb:r167-1128")
    for job,lang in (("德鲁伊","德鲁伊语"),("游荡者","盗贼黑话")):
        if card.get("class_levels",{}).get(job) or card.get("class")==job:grant([lang],job+"职业",SECRET[lang])
    completed=[n for n,row in card.get("downtime",{}).get("training",{}).items() if row.get("days",0)>=250]
    grant(completed,"完成语言训练",TRAIN)
    rows=table()
    return [{**rows.get(n,{"name":n,"category":"秘密语言" if n in SECRET else "角色记录","script":"","ref":SECRET.get(n,RULE)}),
             "grants":grants.get(n,[])} for n in known]
