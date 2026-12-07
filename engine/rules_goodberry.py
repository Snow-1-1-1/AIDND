"""Goodberry (PHB 246). The batch travels with the berry and keeps its original expiry."""
from engine import scene_coordinates as geo
from engine import checks
from engine import rules_beasts
from engine import rules_conditions
from engine import rules_effects
from engine import rules_sleep
import re
from uuid import uuid4

NAME="神莓术"
ITEM="神莓"
STALE="失效的神莓"
UNCERTAIN="来历未核实的浆果"
REF="phb:r246-631"
SUMMARY="一次施法在术者手中创造至多10枚。持有者花一个动作吃一枚，恢复1 HP并满足一天营养；未食用者24小时后失效。"
SCHEMA="""神莓术用 cast.spell:'神莓术',quantity:1..10（默认10），果实出现在术者自己手中，勿填目标或再加item。吃莓用 {op:'berry',mode:'eat',actor:实际持有且自主吃的生物编号}；一个动作一枚，不得用自动喂昏迷者代替。交给近旁的实际生物用 {op:'berry',mode:'give',actor:持有人,target:受赠者,quantity:数量}。放在脚边 mode:'drop'，从当地地面捡一枚用 pickup.item:'神莓'。每批到期不因转手重置。市价未载明，必须有实际买家报价与当地现货，用 trade+quote_id；口粮和饮水分别结算。"""


def set_count(card,name,amount):
    inv=card.setdefault("inventory",{})
    if amount:inv[name]=amount
    else:inv.pop(name,None)


def put(card,pieces):
    if not pieces:return
    lots=card.setdefault("goodberry_batches",[])
    for piece in pieces:
        same=next((row for row in lots if row["id"]==piece["id"]),None)
        if same:same["quantity"]+=piece["quantity"]
        else:lots.append(dict(piece))
    lots.sort(key=lambda b:(b["expires"],b["id"]))


def take(card,count):
    lots=card.get("goodberry_batches",[])
    checks.require(type(count) is int and count>0 and sum(b["quantity"] for b in lots)>=count,"没有足量尚在24小时效期内且有施法记录的神莓。")
    chosen=[]
    for lot in lots:
        n=min(count,lot["quantity"])
        chosen.append({**lot,"quantity":n});lot["quantity"]-=n;count-=n
        if not count:break
    card["goodberry_batches"]=[b for b in lots if b["quantity"]>0]
    return chosen


def note(card,pieces,sign,reason,at):
    card.setdefault("inventory_history",[]).append({"item":ITEM,"quantity":sign*sum(b["quantity"] for b in pieces),
         "source":reason,"at":at,"batches":[{"id":b["id"],"quantity":b["quantity"],"expires":b["expires"]} for b in pieces]})


def service(state):
    now=state["minutes"]
    cards=[*rules_effects.all_units(state).values(),*state.get("fallen",[]),*state.get("berry_merchants",{}).values()]
    cards.extend(layer["before"] for c in list(cards) for layer in c.get("form_state",{}).get("layers",[]) if "before" in layer)
    for c in cards:
        lots=c.get("goodberry_batches",[])
        inv=c.get("inventory",{})
        if not lots and not inv.get(ITEM):continue
        actual=inv.get(ITEM,0)
        total=sum(b["quantity"] for b in lots)
        if actual<total:
            take(c,total-actual)
            lots=c["goodberry_batches"]
        if actual>total:set_count(c,UNCERTAIN,inv.get(UNCERTAIN,0)+actual-total)
        expired=sum(b["quantity"] for b in lots if b["expires"]<=now)
        c["goodberry_batches"]=[b for b in lots if b["expires"]>now]
        set_count(c,ITEM,sum(b["quantity"] for b in c["goodberry_batches"]))
        if expired:set_count(c,STALE,inv.get(STALE,0)+expired)
    # A drop creates one ground stack per batch. Ordinary pickup then preserves its provenance.
    for row in state.get("ground_items",[]):
        if row["item"]!=ITEM:continue
        lots=row.get("goodberry_batches",[])
        if not lots or lots[0]["expires"]<=now:
            row["item"]=STALE if lots else UNCERTAIN
            row.pop("goodberry_batches",None)


def cast(state,op,out,key):
    checks.require(not op.get("targets") and op.get("target",key)==key,"神莓只会出现在施法者自己手中。")
    n=checks.integer(op.get("quantity",10),0,10,"每次施法创造的神莓数量")
    c=checks.actor(state,key);now=state["minutes"];expiry=round(now+1440,2)
    if not n:
        out.append(f"{c['name']}选择不创造浆果。")
        return
    pieces=[{"id":uuid4().hex[:16],"source":REF,"caster_id":c["id"],"created":now,"expires":expiry,"quantity":n}]
    put(c,pieces)
    set_count(c,ITEM,c["inventory"].get(ITEM,0)+n)
    note(c,pieces,1,REF,now)
    out.append(f"{c['name']}手中出现{n}枚神莓，已收入行囊；本批于游戏第{expiry:g}分钟失效。")


def restore_form(card,layer):
    before=layer["before"]
    # These loose berries were acquired after the transformation; the old gear is held in 'before'.
    if card.get("goodberry_batches"):put(before,card["goodberry_batches"])
    if layer.get("kind")!="荒野形态" and "inventory" in before:
        for name in (ITEM,STALE,UNCERTAIN):
            amount=card.get("inventory",{}).get(name,0)
            if amount:set_count(before,name,before["inventory"].get(name,0)+amount)


def guard(ops):
    for op in ops:
        if op.get("op")=="item" and op.get("item")==ITEM:
            raise ValueError("有效神莓须来自真实施法、转交、拾取、遗物或成交。不能通过通用物品操作生成或消耗。")
        if op.get("op") in ("ruling","effect","book_binding","book_progress") and op.get("source") in (NAME,REF):
            raise ValueError("神莓通过施法和持有者的实际食用结算。")
        if op.get("op")=="use" and ITEM in str(op.get("name","")):
            raise ValueError("请用 berry 食用本人行囊里的有效神莓。")


def verify_quantity(op,request):
    if not request:return
    from engine.trade import _number
    match=re.search(r"(?:创造|造出|制作|生成|变出|做出|结出|只要)(\d+|[零一二两三四五六七八九十百]+)\s*(?:枚|颗|个|粒)",request.splitlines()[-1])
    if match:checks.require(op.get("quantity",10)==_number(match[1]),"请按玩家明确选择的数量施展，每次至多十枚。")


def nutrition(state,key,card):
    from engine import rules_supplies as food
    now=state["minutes"]
    nut=food.ledger(card,now)
    if not nut.get("active") and food.index(nut,now)>0:
        nut.update(start=now,next=0,days={})
    row=food.day(nut,food.index(nut,now))
    row.update(goodberry_food_at=now,last_intake=now)
    nut["goodberry_until"]=round(now+1440,2)
    # Do not enable wilderness bookkeeping merely because a character ate in town.
    if key in state["party"]:food.unlock(card,row,now)


def interact(state,key):
    c=checks.actor(state,key)
    checks.require(c.get("status")=="alive" and not rules_conditions.all_names(c)&rules_conditions.INCAPACITATED,"交接实物需要清醒且能行动。")
    if state["combat"].get("active"):
        checks.require(rules_beasts.on_turn(state,key),"须在本人回合交接实物。")
        checks.require(key not in state["combat"].get("surprised",[]),"突袭回合无法主动交接物件。")
        budget=initiative.turn_budget(state,key)
        if budget.get("drawn"):initiative.spend(state,key,"action")
        budget["drawn"]=True


def operate(state,op,out):
    key=op.get("actor","hero");c=checks.actor(state,key);mode=op.get("mode")
    n=checks.integer(op.get("quantity",1),1,100000,"神莓枚数")
    if mode=="eat":
        checks.require(n==1 and op.get("target",key)==key,"持有者每花一个动作只能自行吃一枚神莓。")
        initiative.spend(state,key,"action");pieces=take(c,1);set_count(c,ITEM,c["inventory"][ITEM]-1)
        hp=c["hp"];damage.heal(c,1,out);nutrition(state,key,c)
        out.append(f"{c['name']}吃下一枚神莓，实际恢复{c['hp']-hp}点生命值，满足一整天的食物营养；饮水另计。")
        if not state["combat"].get("active"):initiative.clock(state,0.1)
    else:
        checks.require(mode in {"give","drop"},"神莓操作须为 eat/give/drop。")
        interact(state,key)
        p=rules_sleep.position(state,key)
        checks.require(p is not None,"需要已确认的交接位置。")
        if mode=="give":
            t=op.get("target");other=checks.actor(state,t);q=rules_sleep.position(state,t)
            checks.require(t!=key and q is not None and geo.distance(p,q)<=5,"须将神莓交给身边5尺内另一位已在场的生物。")
            checks.require(other["status"]=="alive" and not rules_conditions.all_names(other)&rules_conditions.INCAPACITATED,"受赠者需要能接取神莓，可先放在其脚边。")
            pieces=take(c,n);put(other,pieces);set_count(other,ITEM,other.get("inventory",{}).get(ITEM,0)+n)
            note(other,pieces,1,c["name"]+"转赠",state["minutes"])
            out.append(f"{c['name']}交给{other['name']}{n}枚神莓，沿用原批次的失效时间。")
        else:
            pieces=take(c,n)
            for lot in pieces:
                state.setdefault("ground_items",[]).append({"item":ITEM,"quantity":lot["quantity"],"location":state.get("scene_location",""),
                                                           "position":p,"owner":c["name"],"goodberry_batches":[lot]})
            out.append(f"{c['name']}在脚边放下{n}枚神莓。")
        set_count(c,ITEM,c["inventory"][ITEM]-n)
    note(c,pieces,-1,mode,state["minutes"])


def shop(state,place,merchant,create=False):
    key=place+"\n"+merchant
    sellers=state.get("berry_merchants",{})
    if create:return state.setdefault("berry_merchants",{}).setdefault(key,{"inventory":{},"goodberry_batches":[]})
    return sellers.get(key,{})


def shop_record(state,card,side,merchant,place):
    stock=card if side=="sell" else shop(state,place,merchant)
    if not stock or not stock.get("inventory",{}).get(ITEM):return None
    return {"name":ITEM,"price_cp":0,"lot_size":1,"source":REF,"requires_quote":True}


def shop_transfer(state,card,side,merchant,place,n):
    seller=shop(state,place,merchant,create=True)
    src,dst=(card,seller) if side=="sell" else (seller,card)
    put(dst,take(src,n))
    delta=n if side=="sell" else -n
    set_count(seller,ITEM,seller["inventory"].get(ITEM,0)+delta)


def related(text,state=None,recent=()):
    if re.search("神莓|魔法浆果",text):return True
    if not (state and re.search("浆果|莓果|果子|其中.{0,2}(?:颗|枚)|这[几两一二三四五六七八九十百0-9]{0,3}[颗枚]|[一两三四五六七八九十0-9]颗",text)):return False
    recent_text="".join(m.get("text","") for m in recent[-4:] if isinstance(m,dict))
    return ITEM in recent_text and any(c.get("goodberry_batches") for c in state.get("party",{}).values())


def wait_scene(ctx,plan,state):
    text=ctx.get("输入","");ops=plan.get("ops",[])
    if not related(text,ctx.get("权威角色与战局"),ctx.get("近期对话",[])) or not re.search(r"(?:等候|等待|等)[^。！？]{0,18}(?:24|二十四)\s*小时",text):return None
    if re.search(r"赶路|采购|练习|调查|寻找|采集|长休|短休|训练|旅行|施法|攻击|问问|交换|递给|交给",text):return None
    if not ops or any(o.get("op")!="advance" for o in ops):return None
    before=ctx.get("权威角色与战局",{});elapsed=round(state["minutes"]-before.get("minutes",0),2)
    if elapsed!=1440:return None
    lines=[]
    for key,c in state.get("party",{}).items():
        old=before.get("party",{}).get(key,{}).get("inventory",{})
        lost=old.get(ITEM,0)-c["inventory"].get(ITEM,0)
        if lost>0:lines.append(f"{c['name']}行囊中的{lost}枚神莓失去了魔力，仍留在原处。")
    if not lines:return None
    return {"observations":"你们等过了二十四小时。"+"".join(lines),"minutes":elapsed,"location":ctx["当前地点"],
            "memories":[],"canonical_scene":True}


def bind_rule_extensions(
    *, damage_provider, initiative_provider,
):
    """Install domain providers during engine initialization."""
    global damage, initiative
    damage = damage_provider
    initiative = initiative_provider
