from books.catalog import ABILITIES
from engine import rules_conditions as conditions
from engine import rules_effects as effects
from engine import checks


def open_threat(state,spec):
    key=checks.string(spec.get("key"),"隐蔽事件",120)
    store=state.setdefault("concealed_threats",{})
    if key in store:return key,store[key]
    row={field:checks.string(spec.get(field),field,500) for field in
         ("place","object","sign","inference","truth","surface","consequence")}
    row.update(owner=spec.get("owner","现场"),motive=spec.get("motive","隐蔽"))
    if type(spec.get("dc")) is int:
        row["dc"]=checks.integer(spec["dc"],1,40,"现场难度")
    else:
        skill=spec.get("skill","隐匿")
        checks.require(skill in ("隐匿","巧手"),"隐蔽行动需使用隐匿或巧手")
        unit=spec.get("unit")
        if unit in effects.all_units(state):
            checks.resolve_check(state,{"actor":unit,"ability":"dex","skill":skill,"reason":"隐蔽行动","hidden":True},[],opposed=True)
            row["dc"]=state["rolls"][-1]["total"]
        else:
            face=checks.dice(20)
            row["dc"]=face+checks.integer(spec.get("modifier",0),-5,20,"敏捷技能调整值")
            checks.record(state,[],"隐蔽行动",[face],True,total=row["dc"])
    row["advantage"]=checks.integer(spec.get("advantage",0),-1,1,"感知环境")
    store[key]=row
    return key,row


def notice_concealed(state,threat,method,out):
    """Keep all unsuccessful dice on the DM side, including across reloads."""
    hero=checks.actor(state,"hero")
    viewer=hero["id"]
    skill={"passive":"察觉","perceive":"察觉","insight":"洞悉","investigate":"调查"}.get(method)
    if method=="physical":
        threat["exposed"]=True
        return threat["truth"]
    checks.require(skill is not None,"未知观察方式")
    ability="int" if skill=="调查" else "wis"
    seen=threat.setdefault("noticed",{}).setdefault(viewer,[])
    if method in seen:return threat["inference"] if skill=="调查" else threat["sign"]
    attempted=threat.setdefault("attempts",{}).setdefault(viewer,{})
    # The opportunity changes when the obstacle, the observer's condition or the scene changes.
    advantage=threat.get("advantage",0)
    circumstance=[threat.get("revision",0),advantage,hero["abilities"][ability],sorted(conditions.all_names(hero)),
                  hero.get("level"),skill in hero.get("skills",[]),sorted(hero.get("feats",[]))]
    if attempted.get(method)==circumstance:return None
    attempted[method]=circumstance
    check={"actor":"hero","skill":skill,"ability":ability,"passive":True,"dc":10,"hidden":True,
           "advantage":advantage,"reason":"观察现场"}
    checks.resolve_check(state,check,[])
    floor=state["rolls"][-1]["total"]
    faces=[]
    total=floor
    if method!="passive":
        checks.resolve_check(state,{**check,"passive":False},[],opposed=True)
        rolled=state["rolls"][-1]
        total=max(floor,rolled["total"]);faces=rolled["faces"]
    dc=threat["dc"]
    if total<dc:return None
    seen.append(method)
    label="被动察觉" if method=="passive" else skill
    checks.record(state,out,f"{label} {total} ≥ {dc}，发现异常。",faces,total=total,dc=dc,success=True)
    return threat["inference"] if skill=="调查" else threat["sign"]


class WagerUnavailable(ValueError):
    """A proposed match cannot start with the money actually available."""


def settle_wager(state,op,out):
    """An even-stakes match. Both sides must cover a loss before either die is rolled."""
    from engine import trade as money
    stake=op.get("stake_cp")
    checks.require(type(stake) is int and stake>0,"请确认双方同意的正整数铜币赌注（1金币=100铜币）。")
    who=op.get("actor","hero")
    card=checks.actor(state,who)
    checks.require(who in state["party"] and card["status"]=="alive" and not card.get("travel_separated") and not state["combat"].get("active"),"参赛者须在场并能行动")
    name=checks.string(op.get("opponent"),"对手名称",60)
    checks.require(name not in {c["name"] for c in state["party"].values()},"队内不使用外部奖金。")
    if money.balance(card["inventory"])<stake:raise WagerUnavailable("你没有足够本金，双方都没有下注。")
    book=state.setdefault("wagers",{"unallocated_cp":2000,"purses":{},"rounds":[]})
    purses=book["purses"]
    if name not in purses:
        funds=min(1000,book["unallocated_cp"])
        purses[name]=funds
        book["unallocated_cp"]-=funds
    if purses[name]<stake:raise WagerUnavailable("对方无法匹配这笔赌注，双方都没有下注。")
    ability=op.get("ability")
    checks.require(ability is None or ability in ABILITIES,"按运气比骰不填属性；能力比赛须用合法属性。")
    opposition=next((unit for unit in state.get("enemies",{}).values() if unit["name"]==name),None)
    faces=[checks.dice(20),checks.dice(20)]
    totals=[faces[0]+(checks.mod(card,ability) if ability else 0),faces[1]+(checks.mod(opposition,ability) if ability and opposition else 0)]
    delta=stake*((totals[0]>totals[1])-(totals[0]<totals[1]))
    if delta>0:money._credit(card["inventory"],delta)
    if delta<0:money._pay(card["inventory"],-delta)
    purses[name]-=delta
    book["rounds"].append({"opponent":name,"actor":card["id"],"stake_cp":stake,"delta_cp":delta,"balance_cp":money.balance(card["inventory"])})
    line=f"{card['name']}与{name}比试：{totals[0]} 对 {totals[1]}，"+(f"赢得{delta}铜币" if delta>0 else f"付出{-delta}铜币" if delta<0 else "平局，各自收回本金")+"。"
    checks.record(state,out,line,faces)
    return "success" if delta>0 else "failure" if delta<0 else "tie"
