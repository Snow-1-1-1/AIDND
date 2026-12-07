"""PHB 75. Track one physical weapon across multiple knights, hands and locations."""
from engine import scene_coordinates as geo
from engine import characters
from engine import checks
from engine import initiative
from engine import rules_beasts
from engine import rules_build
from engine import rules_conditions
from engine import rules_divination
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_familiar
from engine import rules_feat_support
from engine import rules_forms
from engine import rules_sleep
import re
import uuid

REF="phb:r75-836"
NAME="武器联结"
SCHEMA="""奥法骑士武器联结用weapon_bond(actor,item,mode)。bind为持续一小时仪式，短休同时进行用short_rest:true，不另加rest或advance；可用begin后经过真实时间finish，武器须一直在触及内。选择所在地上的实物用ground:true，别人的武器用holder:真实角色id，同名可给weapon_id。第三把replace:要解除的旧武器。recall花一个附赠动作取回到一只空手（hand:main/off），同位面才可；place主动在脚边放下一把，release解除自己的一条联结。升级战士可以用learn_spell、replace_spell:{from,to}、open_spell指定自由学派名额。"""


def inventory(s):
    return s.get("bond_weapons",{})


def units(s):
    cards=list(rules_effects.all_units(s).values())+s.get("fallen",[])
    return {c["id"]:c for c in cards if isinstance(c,dict) and c.get("id")}


def guard(s,ops,context,request=None):
    dedicated=[o for o in ops if o.get("op")=="weapon_bond" or o.get("op")=="feature" and o.get("name")==NAME]
    if dedicated:
        rules_familiar.record_planes(s,context,[g["location"] for g in s.get("ground_items",[]) if g.get("bond_ids")])
        if request:
            for o in dedicated:
                if old:=o.get("replace"):
                    c=checks.actor(s,o.get("actor","hero"))
                    expected=next((w["item"] for w in c.get("weapon_bonds",[]) if w["id"]==old),old)
                    checks.require((expected in request or old in request) and re.search("解除|放弃|取代|替换|换掉|取消",request),"请由联结者指定愿意解除的旧武器。")
        checks.require(not (any(o.get("mode")=="bind" for o in dedicated) and any(o.get("op") in {"advance","rest"} for o in ops)),
                  "完整联结仪式已经计时；要兼做短休请在同一次仪式指定。")
    checks.require(not any(o.get("op") in {"effect","ruling","book_binding","use"} and
                      (o.get("source")==REF or o.get("name")==NAME) for o in ops),"武器联结须通过真实仪式、实物或召回操作结算。")


def place(s,c):
    return c.get("travel_location","") if c.get("travel_separated") else c.get("location",s.get("scene_location",""))


def links(c):return {row["id"] for row in c.get("weapon_bonds",[])}


def grips(s,c):
    if not inventory(s):return {}
    rows={i:x for i,x in inventory(s).items() if x.get("holder")==c["id"]}
    saved=c.get("bond_grips",{});used=set();result={}
    for slot,name in c.get("hands",{}).items():
        choices=[i for i,v in rows.items() if v["item"]==name and i not in used]
        if choices:
            best=saved.get(slot)
            if best not in choices:best=next((i for i in choices if i in links(c)),choices[0])
            used.add(best);result[slot]=best
    return result


def ground(s,instance):
    return next((g for g in s.get("ground_items",[]) if instance in g.get("bond_ids",[]) and g["quantity"]>0),None)


def target(s,c,op):
    name=op.get("item")
    checks.require(isinstance(name,str) and characters.weapon_data(name),"请选择一件已有武器。")
    key=op.get("actor","hero")
    if op.get("ground"):
        here=place(s,c);point=rules_sleep.position(s,key)
        candidates=[g for g in s.get("ground_items",[]) if g["item"]==name and g["quantity"] and g["location"]==here and
                    point is not None and g.get("position") is not None and geo.distance(point,g["position"])<=5]
        if op.get("weapon_id"):candidates=[g for g in candidates if op["weapon_id"] in g.get("bond_ids",[])]
        checks.require(len(candidates)==1,"请指定一件确实在触及内的地面武器；同名可指定实物编号。")
        ground_row=candidates[0];ids=ground_row.get("bond_ids",[]);holder=None;quantity=ground_row["quantity"]
    else:
        other=op.get("holder",key);holder=checks.actor(s,other)
        if other!=key:
            a=rules_sleep.position(s,key);b=rules_sleep.position(s,other)
            checks.require(a is not None and b is not None and geo.distance(a,b)<=5,"仪式期间该武器必须实际在触及范围内。")
        quantity=holder.get("inventory",{}).get(name,0);ground_row=None
        checks.require(quantity>0,"所指持有人没有这件武器。")
        ids=[i for i,w in inventory(s).items() if w["item"]==name and w.get("holder")==holder["id"]]
    ref=op.get("weapon_id")
    if ref:
        checks.require(ref in ids,"实物编号与此处武器不符。")
        return ref
    if ids and not op.get("unmarked"):
        checks.require(len(ids)==1 and quantity==1,"同名武器不止一件，请选已编号的实物，或明确选择其中尚未编号的一把。")
        return ids[0]
    checks.require(quantity>len(ids),"这里没有尚未编号的这类武器。")
    ref=uuid.uuid4().hex
    s.setdefault("bond_weapons",{})[ref]={"item":name,"holder":holder["id"] if holder else None}
    if ground_row is not None:ground_row.setdefault("bond_ids",[]).append(ref)
    return ref


def owned(c,choice):
    rows=[v["id"] for v in c.get("weapon_bonds",[]) if choice in (v["id"],v["item"])]
    checks.require(len(rows)==1,"请选择一件自己已经联结的武器；同名时请使用实物编号。")
    return rows[0]


def protected(s,key,item):
    c=checks.actor(s,key)
    if not c.get("weapon_bonds") or "失能" in rules_conditions.all_names(c):return False
    slot=next((k for k,n in c.get("hands",{}).items() if n==item),None)
    return grips(s,c).get(slot) in links(c)


def dropped(s,c,row,ids):
    for i in ids:
        if i in inventory(s) and inventory(s)[i].get("holder")==c.get("id"):
            row.setdefault("bond_ids",[]).append(i);inventory(s)[i]["holder"]=None


def picked(s,c,row):
    if row.get("bond_ids"):
        i=row["bond_ids"].pop(0);inventory(s)[i]["holder"]=c["id"]


def release(c,i):
    c["weapon_bonds"]=[b for b in c["weapon_bonds"] if b["id"]!=i]


def close(s,c,p):
    if p.get("replace"):
        checks.require(p["replace"] in links(c),"用于替换的原联结已经改变。")
        release(c,p["replace"])
    checks.require(len(links(c))<2 and p["id"] not in links(c),"每人至多联结两件不同实物。")
    c.setdefault("weapon_bonds",[]).append({"id":p["id"],"item":inventory(s)[p["id"]]["item"],"source":REF})
    c.pop("bond_ritual",None)


def contact(s,key,c,i):
    w=inventory(s).get(i,{})
    if not rules_feat_support.awake(c):return False
    if w.get("holder")==c["id"]:return True
    point=rules_sleep.position(s,key)
    if point is None:return False
    other=next((k for k,v in rules_effects.all_units(s).items() if v.get("id")==w.get("holder")),None)
    if other:
        there=rules_sleep.position(s,other)
        return there is not None and geo.distance(there,point)<=5
    g=ground(s,i)
    return bool(g and g["location"]==place(s,c) and g.get("position") is not None and geo.distance(g["position"],point)<=5)


def settle(s,out):
    if not inventory(s):return
    for c in units(s).values():
        # If an external inventory operation removed a particular copy without
        # recording its destination, another copy cannot be conjured in its place.
        for name in {w["item"] for w in inventory(s).values() if w.get("holder")==c["id"]}:
            held=[w for w in inventory(s).values() if w.get("holder")==c["id"] and w["item"]==name]
            for w in held[max(0,c.get("inventory",{}).get(name,0)):]:w["holder"]=None
        if c.get("hands"):c["bond_grips"]=grips(s,c)
    for key,c in s.get("party",{}).items():
        p=c.get("bond_ritual")
        if p and not contact(s,key,c,p["id"]):
            c.pop("bond_ritual");out.append(f"{c['name']}的武器联结仪式中断。")


def action(s,op,out):
    key=op.get("actor","hero");c=checks.actor(s,key);mode=op.get("mode")
    checks.require(c.get("subclasses",{}).get("战士")=="奥法骑士" and c.get("class_levels",{}).get("战士",0)>=3,"需要至少3级奥法骑士。")
    checks.require(rules_feat_support.awake(c),"失能时不能主动进行武器联结。")
    rules_forms.guard(c,{"op":"feature","requires_hands":True})
    if mode in ("bind","begin"):
        checks.require(not c.get("bond_ritual"),"角色已有进行中的武器联结仪式。")
        if s["combat"].get("active"):
            checks.require(mode=="begin","先攻中请先开始仪式，按实际回合维持接触；不能直接跳过一小时。")
            checks.require(rules_beasts.on_turn(s,key),"请在自己的回合开始仪式。")
        i=target(s,c,op);old=owned(c,op["replace"]) if op.get("replace") else None
        checks.require(i not in links(c),"你已和这件实物建立联结。")
        checks.require(len(links(c))<2 or old,"第三把需要指明解除哪一条原联结。")
        p={"id":i,"start":s["minutes"],"replace":old}
        c["bond_ritual"]=p
        if mode=="begin":
            out.append(f"{c['name']}开始触碰{op['item']}举行武器联结仪式，需持续一小时。");return
        if op.get("short_rest"):recovery.rest(s,{"kind":"short","hit_dice":op.get("hit_dice",{})},out)
        else:initiative.clock(s,60)
    elif mode=="finish":
        p=c.get("bond_ritual")
        checks.require(p and s["minutes"]-p["start"]>=60,"实际接触武器的仪式尚未满一小时。")
    elif mode=="release":
        release(c,owned(c,op.get("weapon_id") or op.get("item")));out.append("已解除这件武器与你的联结。");return
    elif mode in ("recall","place"):
        return move_weapon(s,key,c,op,out)
    else:raise ValueError("须说明武器联结的实际用途或选择。")
    checks.require(contact(s,key,c,p["id"]),"结束仪式时须仍能接触到原来的武器。")
    close(s,c,p);out.append(f"{c['name']}完成一小时仪式，与{inventory(s)[p['id']]['item']}建立武器联结。")


def move_weapon(s,key,c,op,out):
    i=owned(c,op.get("weapon_id") or op.get("item"));w=inventory(s)[i];name=w["item"];hands=c["hands"]
    holder=units(s).get(w.get("holder"));g=ground(s,i)
    if op["mode"]=="place":
        checks.require(holder is c and c["inventory"].get(name,0)>0,"只能放下自己持有的联结武器。")
        position=rules_sleep.position(s,key);checks.require(position is not None,"先确认所处位置。")
        if s["combat"].get("active"):checks.require(rules_beasts.on_turn(s,key),"须在本人回合放下武器。")
        row={"item":name,"quantity":1,"location":place(s,c),"position":position,"owner":c["name"]}
        s.setdefault("ground_items",[]).append(row);dropped(s,c,row,[i])
        _leave(s,c,name,i)
        rules_exploration_magic.dropped(s,key,name,row);rules_divination.transfer(s,c["id"],place(s,c),name)
        out.append(f"{c['name']}把联结的{name}放到了脚边。");return
    checks.require(holder is not None or g is not None,"没有可靠记录能确认这件实物当前所在位面。")
    there=place(s,holder) if holder else g["location"];here=place(s,c)
    checks.require(here==there or rules_familiar.plane(s,here) and rules_familiar.plane(s,here)==rules_familiar.plane(s,there),"召回需要同一位面的已有位置记录。")
    checks.require(not (holder is c and i in grips(s,c).values()),"这把联结武器已经在你的手中。")
    slot=op.get("hand") or next((k for k,v in hands.items() if not v),None)
    checks.require(slot in ("main","off") and not hands[slot],"召回需要一只空手，请先明确腾出哪只手。")
    initiative.spend(s,key,"bonus")
    if holder is not c:
        if g:
            g["bond_ids"].remove(i);g["quantity"]-=1
            if not g["quantity"]:s["ground_items"].remove(g)
            rules_exploration_magic.collected(s,key,g)
        else:_leave(s,holder,name,i)
        c["inventory"][name]=c["inventory"].get(name,0)+1
        rules_divination.transfer(s,holder["id"] if holder else there,c["id"],name)
    w["holder"]=c["id"];c.setdefault("bond_grips",{})[slot]=i
    rules_build.equip_hands(c,{slot:name})
    out.append(f"{c['name']}用附赠动作把联结的{name}召回到{'主手' if slot=='main' else '副手'}。")


def _leave(s,c,name,i):
    slot=next((slot for slot,num in c.get("bond_grips",{}).items() if num==i),None)
    if slot and c.get("hands",{}).get(slot)==name:c["hands"][slot]="";c["bond_grips"].pop(slot,None)
    c["inventory"][name]-=1
    if not c["inventory"][name]:del c["inventory"][name]
    if c.get("hands"):characters.recalc_ac(c)


def bind_rule_extensions(
    *, recovery_provider,
):
    """Install domain providers during engine initialization."""
    global recovery
    recovery = recovery_provider
