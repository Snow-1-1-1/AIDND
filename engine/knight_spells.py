"""PHB 75. Keep the origin of each Eldritch Knight's unrestricted spell slot."""
from engine import characters
from engine import checks
from books import catalog as rules_catalog
from itertools import permutations
import re

from books.catalog import spell_details

REF="phb:r75-0"
OPEN={3,8,14,20}


def level_request(text,s,key="hero"):
    c=s.get("party",{}).get(key,{})
    header=re.match(r"(?:我)?(?:要|现在)?(?:把|将)?战士(?:升至|升到|提升到|升为)([0-9]{1,2})级[，,]",text)
    if not header:return None
    chunks=re.split(r"[。，,；;]",text[header.end():].rstrip("。"));op={"op":"level","actor":key,"class":"战士"};spells=[]
    abilities=dict(zip("力量 敏捷 体质 智力 感知 魅力".split(),rules_catalog.ABILITIES))
    for piece in chunks:
        if piece in ("选奥法骑士","选择奥法骑士"):op["subclass"]="奥法骑士"
        elif m:=re.fullmatch(r"(?:戏法|有环法术)选([\u3400-\u9fff、]+)",piece):spells.extend(m[1].split("、"))
        elif m:=re.fullmatch(r"(?:自由|任意)学派名额选([\u3400-\u9fff]+)",piece):op["open_spell"]=m[1]
        elif m:=re.fullmatch(r"(?:新学|学会)([\u3400-\u9fff]+)",piece):op["learn_spell"]=m[1]
        elif m:=re.fullmatch(r"用([\u3400-\u9fff]+)(?:替换|换掉)([\u3400-\u9fff]+)",piece):op["replace_spell"]={"from":m[2],"to":m[1]}
        elif m:=re.fullmatch(r"(.{2})(?:与|和)(.{2})各加(?:1|一点)",piece):
            if m[1] not in abilities or m[2] not in abilities:return None
            op["asi"]=[abilities[m[1]],abilities[m[2]]]
        else:return None
    if c.get("subclasses",{}).get("战士")!="奥法骑士" and op.get("subclass")!="奥法骑士":return None
    if spells:op["spells"]=spells
    return int(header[1]),op


def prepare(view,op,old):
    if view["subclass"]!="奥法骑士":return op
    swap=op.get("replace_spell")
    if swap is not None:
        checks.require(isinstance(swap,dict) and all(isinstance(swap.get(k),str) for k in ("from","to")),
                  "换法术须说明原有法术与新法术。")
        checks.require(swap["from"] in old and swap["to"] not in old,"须替换本职业实际已知的法术，换入一种新的法师法术。")
    learn=op.get("learn_spell")
    if learn:checks.require(isinstance(learn,str) and learn not in old,"请指定本级新习得的法术。")
    if "spells" not in op and (swap or learn):
        selected=[s for s in old if not swap or s!=swap["from"]]
        if swap:selected.append(swap["to"])
        if learn:selected.append(learn)
        return {**op,"spells":selected}
    return op


def remember(c,view,op,old):
    if view["subclass"]!="奥法骑士":return
    pool=characters.spells_for(view);n=view["level"]
    def usual(s):return any(k in spell_details()[s]["school"] for k in ("防护","塑能"))
    previous=[s for s in old if pool.get(s,0)>0]
    chosen=[s for s in view["spells"] if pool.get(s,0)>0]
    ledger=c.get("knight_spell_origins",{})
    # Legacy sheets did not say which in-school spell occupied the free choice.
    # An off-school spell itself proves it came from an unrestricted slot.
    known={s:ledger.get(s,{"slot_level":None,"open":not usual(s),"learned_at":None}) for s in previous}
    lost=[s for s in previous if s not in chosen];added=[s for s in chosen if s not in previous]
    checks.require(len(lost)<=1,"奥法骑士每次提升战士等级至多替换一个已知有环法术。")
    swap=op.get("replace_spell");learn=op.get("learn_spell");opened=op.get("open_spell")
    if swap:checks.require(lost==[swap["from"]] and swap["to"] in added,"换法术须与本职业的新清单相符，不能换戏法。")
    fresh=len(chosen)-len(previous)
    if learn:checks.require(fresh and learn in added,"此战士等级无新增有环法术名额，或未实际选择这道新法术。")
    if opened:checks.require(n in OPEN and opened in added,"自由学派名额仅在战士3、8、14、20级新学法术时指定。")
    slots=[(known[lost[0]]["slot_level"],known[lost[0]]["open"],"swap")] if lost else []
    slots.extend((n,n in OPEN and i==fresh-1,"new") for i in range(fresh))
    for order in permutations(added):
        if all((free or usual(s)) and (not swap or mode!="swap" or s==swap["to"])
               and (not learn or s!=learn or mode=="new") and (not opened or s!=opened or free and mode=="new")
               for s,(_,free,mode) in zip(order,slots)):
            saved={s:known[s] for s in previous if s not in lost}
            saved.update({s:{"slot_level":lv,"open":free,"learned_at":n} for s,(lv,free,_) in zip(order,slots)})
            c["knight_spell_origins"]=saved
            return
    checks.require(False,"此名额只允许防护系或塑能系。换入其他学派，须替换源自战士3、8、14、20级任意学派名额的有环法术。")
