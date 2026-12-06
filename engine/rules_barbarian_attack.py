"""PHB 47–49, 41 and 196. Declare recklessness at the first attack, then roll normally."""
from engine import checks
from engine import rules_forms
import re

from books import library

RECKLESS="鲁莽攻击"
BRUTAL="凶蛮重击"
SAVAGE="凶蛮攻击"
R_REF="phb:r48-560"
B_REF="phb:r49-324"
ORC="phb:p41"
TABLE="phb:r47-0"
CRIT="phb:r196-1251"
SCHEMA=" 野蛮人自己回合第一次真实攻击可选reckless:true，限玩家明确选择。向后续攻击套用已登记风险；不要另造优势。灵巧武器可选attack_ability:str/dex。重击附加骰按所用武器自动结算，可用brutal_critical:false或savage_attacks:false放弃相应额外骰。"


def level(card):
    return card.get("class_levels",{}).get("野蛮人",0)


def racial(card):
    return card.get("race")=="半兽人" and (not rules_forms.active(card) or rules_forms.wild(card))


def own(s,k):
    c=s["combat"]
    return bool(c.get("active") and c["order"][c["index"]]==k)


def record(s,k):
    c=s["combat"];unit=s["party"].get(k,{})
    row=c.get("barbarian_attacks",{}).get(k,{})
    return row if c.get("active") and row.get("owner")==unit.get("id") else {}


def previous(s,k):
    c=s["combat"];row=c.get("last_weapon_attack",{})
    return (row.get("actor")==k and (row.get("round"),row.get("index"))==(c.get("round"),c.get("index")))


def sheet(s,k):
    unit=s["party"].get(k,{})
    n=level(unit);orc=racial(unit)
    if not n and not orc:return {}
    row=record(s,k)
    return {"level":n,"reckless":{"first_available":n>=2 and unit.get("status")=="alive" and own(s,k) and not row and not previous(s,k),
                                  "chosen_this_turn":bool(row.get("chosen")) and own(s,k),"exposed":bool(row.get("chosen")),"source":R_REF},
            "brutal":{"dice":sum(n>=threshold for threshold in (9,13,17)),"source":B_REF},
            "savage_attacks":{"dice":int(orc),"source":ORC}}


def begin_turn(s,k):
    s["combat"].get("barbarian_attacks",{}).pop(k,None)


def first_attack(s,k,op,out):
    chosen=(op or {}).get("reckless",False)
    checks.require(type(chosen) is bool,"须明确选择是否使用鲁莽攻击。")
    card=s["party"].get(k,{})
    if chosen:
        checks.require(level(card)>=2,"鲁莽攻击需要至少2级野蛮人。")
        checks.require(own(s,k),"只能在自己的先攻回合选择鲁莽攻击。")
        checks.require(not record(s,k) and not previous(s,k),"本回合的第一次攻击已经发动，不能追溯选择鲁莽攻击。")
    if own(s,k) and level(card)>=2 and not record(s,k):
        s["combat"].setdefault("barbarian_attacks",{})[k]={"owner":card["id"],"chosen":chosen}
        if chosen:out.append(f"{card['name']}在首攻时选择鲁莽攻击；本回合的力量近战武器攻击有优势，直到自己的下回合，对其发动的攻击也有优势。")


def advantages(s,a,b,strength_melee):
    labels=[]
    if strength_melee and own(s,a) and record(s,a).get("chosen"):labels.append(RECKLESS)
    if record(s,b).get("chosen"):labels.append("对手鲁莽攻击")
    return labels


def select_ability(c,op,options):
    chosen=op.get("attack_ability")
    if chosen is None:return max(options,key=lambda key:checks.mod(c,key))
    checks.require(chosen in options,"这次武器攻击不能使用所选属性。")
    return chosen


def printed_ability(card,expr,traits,melee):
    """For retained wild-shape features, use a printed natural weapon's actual damage modifier."""
    if not melee or "近战武器攻击" not in re.sub(r"\s+","",traits):return None
    match=re.fullmatch(r"\d+d\d+([+-]\d+)?",expr.replace(" ",""))
    if not match:return None
    modifier=int(match[1] or 0)
    return next((a for a in ("str","dex") if checks.mod(card,a)==modifier),None)


def weapon_damage(s,me,op,expr,out,weapon,critical,melee_weapon):
    from engine import rules_combat
    k=op.get("actor","hero")
    reroll=op.get("great_weapon_reroll",False)
    for field in ("savage_attacks","brutal_critical"):
        checks.require(type(op.get(field,True)) is bool,"额外武器伤害骰只能依原书选用或放弃。")
    def one(reason):
        amount=attacks.damage_roll(s,expr,out,reason,critical,reroll_low=reroll,weapon_actor=k)
        match=re.match(r"\d+d(\d+)",expr)
        if critical and melee_weapon and weapon!="徒手" and match:
            sides=int(match[1]);n=level(me)
            for name,sid,count,field in [(BRUTAL,B_REF,sum(n>=threshold for threshold in (9,13,17)),"brutal_critical"),
                                         (SAVAGE,ORC,int(racial(me)),"savage_attacks")]:
                if count and op.get(field,True):
                    amount+=attacks.damage_roll(s,f"{count}d{sides}",out,name+"（"+weapon+"）",reroll_low=reroll,weapon_actor=k)
                    s["rolls"][-1].update(source=sid,weapon=weapon,weapon_die_sides=sides,feature_dice=count)
        return amount
    amount=one(weapon)
    if op.get("savage"):
        checks.require("凶蛮打手" in me.get("feats",[]) and melee_weapon and weapon!="徒手" and rules_combat.once(s,k,"凶蛮打手"),
                  "凶蛮打手须为近战武器且每回合一次。")
        amount=max(amount,one("凶蛮打手"))
    return amount


def guard(ops,text):
    for o in ops:
        if o.get("reckless"):
            checks.require(o.get("op") in {"attack","cast"},"鲁莽攻击要在自己的首攻时选择。")
            if text is not None:
                clauses=[line for line in re.findall(r"[^，,。！？!?；;\n]+[？?]?",text) if "鲁莽" in line]
                checks.require(clauses,"需由玩家明确选择鲁莽攻击及其风险。")
                choice=clauses[-1]
                checks.require(not re.search(r"(?:不再|暂不|不打算|不想|不要|不)(?:用|使用|开启|发动|采取|选择|选|宣告)?(?:这次|这招)?鲁莽|(?:放弃|暂缓|取消)(?:使用|选择|宣告|发动)?鲁莽",choice)
                          and not re.search(r"如果|假如|能否|能不能|可不可以|是否|怎么|[吗？?]",choice),
                          "请先确认这次攻击是否发动鲁莽攻击。")
            checks.require(not o.get("advantage"),"鲁莽攻击的优势由攻击方式与实际属性判定。")
        if o.get("op") in {"effect","ruling","book_binding","book_progress","resource"}:
            checks.require(o.get("source") not in (R_REF,B_REF) and o.get("name") not in (RECKLESS,BRUTAL,SAVAGE),
                      "鲁莽攻击和暴击附加骰须通过实际攻击结算。")
        for option in ("brutal_critical","savage_attacks"):
            if option in o:checks.require(type(o[option]) is bool,"额外武器伤害骰只能依原书选用或放弃。")


def evidence(sid):
    hit=library.read(sid);body=hit["text"]
    if sid==ORC:quote=re.search(r"凶蛮攻击 Savage Attacks。.*?额外伤害中。",body,re.S).group()
    elif sid==TABLE:quote=next(line for line in body.splitlines() if "17th" in line)
    else:quote=body.split("\n",2)[2].strip()
    return hit,{"id":sid,"title":hit["title"],"quote":quote}


def bind_rule_extensions(
    *, attacks_provider,
):
    """Install domain providers during engine initialization."""
    global attacks
    attacks = attacks_provider
