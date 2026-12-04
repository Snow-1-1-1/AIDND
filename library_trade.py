"""Settle PHB market lots from a character's actual purse."""
import re
from fractions import Fraction
from uuid import uuid4

from library import AMMO_ALIASES, item
import rules_goodberry as berries


COINS = {"铜币":1,"银币":10,"银金币":50,"金币":100,"铂金币":1000}


def _number(token):
    if token.isdecimal():
        return int(token)
    digits = "零一二三四五六七八九"
    total = pending = 0
    for ch in token.replace("两","二"):
        if ch in digits:
            pending = digits.index(ch)
        elif ch in "十百千":
            total += (pending or 1)*{"十":10,"百":100,"千":1000}[ch]
            pending = 0
    return total+pending


def _prices(line):
    number=r"(?:[零一二两三四五六七八九十百千]+|\d+(?:\.\d+)?)"
    coin=r"\s*(?:枚|个)?\s*(?:铂金|银金|金|银|铜)(?:币|块)?"
    vague=rf"(?:大约|大概|约莫|约)\s*{number}{coin}|(?:{number}(?:{coin})?\s*(?:到|至|[-~～])\s*{number}|[一二两三四五六七八九]{{2}}|[十百千]?几){coin}|{number}{coin}\s*左右"
    values=[]
    for clause in re.split(r"[，,。；;！？!?\n]",line):
        if not re.search(vague,clause):
            values.extend(_exact_prices(clause))
    return values


def _exact_prices(line):
    end = None
    values = []
    for m in re.finditer(r"([零一二两三四五六七八九十百千]+|\d+(?:\.\d+)?)\s*(?:枚|个)?\s*(铂金|银金|金|银|铜)(?:币|块)?", line):
        count = Fraction(m[1]) if "." in m[1] else _number(m[1])
        amount = count*COINS[m[2]+"币"]
        if end is not None and line[end:m.start()].strip() in {"","和","加","加上","另加"}:
            values[-1] += amount
        else:
            values.append(amount)
        end = m.end()
    return [int(value) for value in values if int(value)==value]


def record_offers(state, draft, ctx):
    """Freeze a DM's visible quote for a later turn. Never read player claims."""
    location = draft.get("location") or ctx.get("当前地点","")
    now = max(ctx.get("累计游戏分钟",0)+draft.get("minutes",0),state.get("minutes",0))
    live = [q for q in state.get("market_offers",[]) if q["location"]==location and q["expires"]>=now]
    quotes = draft.get("offers",[])
    if not isinstance(quotes,list) or len(quotes)>5:
        raise ValueError("商人报价须是至多五项的数组。")
    for quote in quotes:
        if not isinstance(quote,dict):
            raise ValueError("报价须含商人、原话和可结算的金额。")
        actor = state["party"].get(quote.get("actor","hero"))
        merchant, witness = quote.get("merchant"), quote.get("witness")
        name, lots, amount, side = (quote.get(k) for k in ("item","lots","amount_cp","side"))
        rec=(berries.shop_record(state,actor,side,merchant,location) if name==berries.ITEM and isinstance(merchant,str)
             else market_item(actor,name,side))
        if not (actor and isinstance(merchant,str) and 1<=len(merchant)<=100
                and isinstance(witness,str) and witness and witness in draft["observations"]
                and isinstance(name,str) and rec and (name in witness or name in ctx.get("输入","")
                    or name in draft["observations"] or rec.get("tinker_material") and "发条材料" in witness)
                and type(lots) is int and 1<=lots<=10000 and side in ("buy","sell")
                and type(amount) is int and 1<=amount<=100000000 and amount in _prices(witness)):
            raise ValueError("商人报价的品名及总价须出现在本轮公开场景的原句中。")
        if rec.get("requires_quote") or rec.get("tinker_material"):
            from rules_downtime import _npc_said
            offer=(r"我(?:愿意|可以|肯|来|愿|能)?(?:出|给|买|收|付|要)|(?:买下|收下|收购|我买了)" if side=="sell" else
                   r"我(?:愿意|可以|肯|愿|能)?(?:卖|只收|收你|要价)|卖给你|卖你|给你.{0,15}(?:铜|银|金)币")
            if (not _npc_said(draft["observations"],witness,merchant) or not re.search(offer,witness) or
                    re.search("如果|若是|除非|不收|不买|不卖|没有答应|没答应|听说|传闻",witness)):
                raise ValueError(f"{name}需要本地交易对象亲口确认的有效报价。")
            noun=r"份\s*(?:价值.{1,9}的)?发条材料" if rec.get("tinker_material") else r"(?:枚|粒|颗|个)\s*神莓"
            pattern=r"(\d+|[零一二两三四五六七八九十百]+)\s*"+noun
            count=re.search(pattern,witness) or re.search(pattern,ctx.get("输入",""))
            if (count and _number(count[1])!=lots) or (not count and lots!=1):
                raise ValueError(f"{name}成交数量须与现场谈妥的报价一致。")
            if rec.get("tinker_material") and amount not in _prices(re.sub(r"价值\s*(?:10|十)\s*(?:金币|gp)","",witness,flags=re.I)):
                raise ValueError("材料的标称价值不是商人口中的成交价。")
        if rec.get("artwork"):
            from rules_downtime import _npc_said
            interested=re.search(r"我(?:愿(?:意)?|可以|肯|能)?(?:出|给|买|收|要)|我.{0,8}(?:买下|收下)|(?:我要|我收|我买)了",witness)
            declined=re.search(r"不(?:会|愿|能|肯|打算|想|买|收|出|给)|没(?:有)?(?:答应|同意)|你已经答应|假如|如果|除非|要是",witness)
            if not interested or declined or not _npc_said(draft["observations"],witness,merchant):
                raise ValueError("出售原创作品需要这位买家亲口提出的收购价。")
        record = {"id":uuid4().hex[:12],"item":rec["name"],"merchant":merchant,
                  "actor_id":actor["id"],"side":side,"lots":lots,"amount_cp":amount,
                  "witness":witness[:600],"location":location,"expires":now+60}
        live = [q for q in live if (q["actor_id"],q["merchant"],q["side"],q["item"]) !=
                (record["actor_id"],merchant,side,record["item"])]
        live.append(record)
    state["market_offers"] = live[-16:]


def _credit(inventory, amount):
    for coin in ("金币", "银币", "铜币"):
        count, amount = divmod(amount, COINS[coin])
        if count:
            inventory[coin] = inventory.get(coin,0) + count


def _pay(inventory, amount):
    if balance(inventory) < amount:
        raise ValueError(f"钱袋不足。此笔交易需要 {amount} 铜币。")
    # Spend small change first. Only break a larger denomination when needed.
    for coin, value in COINS.items():
        count = min(inventory.get(coin,0), (amount+value-1)//value)
        if count:
            inventory[coin] -= count
            amount -= value*count
        if amount <= 0:
            _credit(inventory,-amount)
            return


def balance(inventory):
    return sum(inventory.get(c,0)*value for c,value in COINS.items())


def uncertain_purchase(text,state,world):
    if not state["party"].get("hero"):return None
    number=r"(?:\d+|[零一二两三四五六七八九十百千]+)"
    vague=rf"(?:大约|大概|约){number}|{number}(?:到|至|[-~～]){number}|[一二两三四五六七八九]{{2}}|(?:十|二十)?几"
    match=re.fullmatch(rf"(?:我(?:想|要|打算)?)?(买|购买|卖|卖掉)({vague})(支|个|组|件|把|份|瓶|根)([^，。！？!?]{{1,40}})[。！!]?",text.strip())
    if not match:return None
    rec=item(AMMO_ALIASES.get(match[4],match[4]))
    if not rec:return None
    name=rec["name"]
    lot=rec["lot_size"]
    pack=f"手册中每组有 {lot} 件。" if lot>1 else ""
    return {"state":state,"world":world,"sources":[],"outcomes":[],"plan":{},
            "fixed_reply":f"你想{match[1]}多少{name}？{pack}请告诉我确切数量。"}


def inventory_query(text,state,world):
    question=text.strip().rstrip("？?。").strip()
    owner=re.match(r"((?:请问[，, ]*)?(?:(?:帮我)?(?:看看|查看|打开)(?:一下)?)?)(?:我的)?同伴",question)
    if owner:question=owner[1]+"我"+question[owner.end():]
    wallet=re.fullmatch(r"(?:请问[，, ]*)?(?:我)?(?:现在|身上|手头|目前)*(?:还)?(?:有|剩下?)多少钱(?:呢|啊)?",question)
    denomination=re.fullmatch(r"(?:请问[，, ]*)?(?:我)?(?:现在|身上|手头|目前)*(?:还)?(?:有|剩下?)(?:多少|几)枚?(铜币|银币|银金币|金币|铂金币)(?:呢|啊)?",question)
    pack=re.fullmatch(r"(?:(?:帮我)?(?:看看|查看|打开)(?:一下)?(?:我的?)?背包|"
                      r"(?:(?:帮我)?(?:看看|查看)(?:一下)?)?(?:我的?)?背包(?:里|中)(?:都|还)?有(?:什么|啥|哪些物品|哪些东西))(?:呢|啊)?",question)
    card=state["party"].get("companion" if owner else "hero")
    missing={"state":state,"world":world,"sources":[],"evidence":[],"outcomes":[],"plan":{},
             "fixed_reply":"当前队伍中没有同伴可供查看。"}
    if not card and not owner:
        missing.update(fixed_reply="主角卡尚未保存。完成建卡后，所选的起始装备和钱币会记入背包。",open_hero_builder=True)
    if not card and (wallet or denomination or pack):return missing
    possessive=f"同伴「{card['name']}」的" if owner and card else ""
    inventory=card["inventory"] if card else {}
    if not (wallet or denomination or pack):
        count=re.fullmatch(r"(?:请问[，, ]*)?(?:我(?:的)?(?:背包里|身上|现在|目前)?|背包里)(?:还)?(?:有|剩下?)(?:多少|几)([\w·（）() +－-]{1,48}?)(?:呢|啊)?",question)
        if not count:return None
        token=count[1]
        candidates=[token]
        if token[0] in "个件份把支根袋瓶张颗块套本枚":candidates.append(token[1:])
        for name in candidates:
            if name not in inventory:
                published=item(name)
                if not published:continue
                name=published["name"]
            if name in COINS:continue
            if not card:return missing
            return {"state":state,"world":world,"sources":[],"evidence":[],"outcomes":[],"plan":{},
                    "fixed_reply":f"{possessive}随身物品：{name} × {inventory.get(name,0)}。"}
        return None
    coins="、".join(f"{name} {inventory[name]} 枚" for name in reversed(COINS) if inventory.get(name,0)>0)
    total=balance(inventory)
    lines=[f"{possessive}随身钱币：{coins or '无'}。合计 {total} 铜币。"]
    if denomination:
        name=denomination[1]
        lines.insert(0,f"{card['name'] if owner else '你'}实际持有的{name}有 {inventory.get(name,0)} 枚。")
    if pack:
        items="、".join(f"{name} × {qty}" for name,qty in inventory.items() if name not in COINS and qty>0)
        lines.insert(0,f"{possessive}随身物品：{items or '无'}。")
    from library import read
    source=read("phb:r143-1466")
    proof={"id":source["id"],"title":source["title"],"quote":source["text"].partition("\n")[2].strip()}
    return {"state":state,"world":world,"sources":[source],"evidence":[proof],"outcomes":[],
            "plan":{"citations":[source["id"]]},"fixed_reply":"\n".join(lines)}


def market_item(card,name,side):
    if not isinstance(name,str):return None
    from rules_gnomes import MATERIAL,ROCK
    if name==MATERIAL:return {"name":name,"price_cp":1000,"lot_size":1,"source":ROCK,"tinker_material":True}
    if published:=item(name):return published
    if side!="sell" or not card or not card["inventory"].get(name,0):return None
    for project in card.get("downtime",{}).get("crafts",[]):
        for made in project["products"]:
            if made["item"]==name and made.get("design") and made["delivered"]:
                return {"name":name,"lot_size":1,"price_cp":made["price_cp"],"source":made["design"],"artwork":True}
    return None


def check_purchase_handoff(request,ops,state=None):
    if not re.search(r"(?:交给|递给|分给|转交给)(?:身旁的|我的)?同伴",request):
        return
    for purchase in ops:
        if purchase.get("op")!="trade" or purchase.get("side")!="buy" or purchase.get("actor","hero")!="hero":
            continue
        name=purchase.get("item")
        if not isinstance(name,str):continue
        name=AMMO_ALIASES.get(name,name)
        spellings=[name,*(alias for alias,canonical in AMMO_ALIASES.items() if canonical==name)]
        mentioned="(?:"+"|".join(map(re.escape,spellings))+")"
        if name=="箭":mentioned="(?<!弩)"+mentioned
        if not re.search(mentioned,request):continue
        changes=[op for op in ops if op.get("op")=="item" and isinstance(op.get("item"),str)
                 and AMMO_ALIASES.get(op["item"],op["item"])==name and type(op.get("quantity")) is int]
        received=sum(op["quantity"] for op in changes if op.get("actor")=="companion")
        given=-sum(op["quantity"] for op in changes if op.get("actor","hero")=="hero")
        declined=re.search(mentioned+r"[，,。；;]\s*(?:这次|现在|暂时|先)?(?:别|不要|不用|不必|不)"
                           r"(?:交给|递给|分给|转交给)(?:身旁的|我的)?同伴[。！!]?\s*$",request)
        if declined and (given>0 or received>0):
            raise ValueError(f"玩家只同意购买{name}，请保留购买并取消交给同伴的操作。")
        if state is not None and (received or given):
            from rules_sleep import present
            if not all(role in state["party"] and present(state,state["party"][role]) for role in ("hero","companion")):
                raise ValueError("交接物品需要主角与同伴在同一现场。")
        count=r"[零一二两三四五六七八九十百千\d]+"
        handoff=re.search(mentioned+r"[，,]?\s*(?:再|并)?把其中("+count+r")(组|支|件)(?:("+count+
                          r")(?:支|件))?(?:交给|递给|分给|转交给)(?:身旁的|我的)?同伴[。！!]?\s*$",request)
        if handoff and not re.search(r"如果|假如|假设|要是|是否|要不要|能否|能不能",request) and (record:=item(name)):
            quantity=_number(handoff[1])*(record["lot_size"] if handoff[2]=="组" else 1)
            if handoff[3] and _number(handoff[3])!=quantity:
                raise ValueError("交接份数与件数不一致，请确认玩家要交出的数量。")
            if received!=quantity or given!=quantity:
                raise ValueError(f"玩家明确要求把{quantity}件{name}交给同伴，须在本次购买后同步更新双方背包。")
        if received!=given:
            raise ValueError("队内交接须同时用 item 从主角扣除、给同伴增加同种同量实物。两边数量按支或件登记，trade 仍按组结算。")


def trade(state, op, sources):
    from rules_sleep import present
    card = state["party"].get(op.get("actor","hero"))
    if not card or card.get("status")!="alive":
        raise ValueError("交易者须为当前存活的队员。")
    if not present(state,card):
        raise ValueError("交易者需要在商人所在的当前地点。")
    name = op.get("item")
    place=state.get("scene_location","")
    rec=(berries.shop_record(state,card,op.get("side"),op.get("merchant"),place)
         if name==berries.ITEM and isinstance(op.get("merchant"),str) else market_item(card,name,op.get("side")))
    if not rec:
        raise ValueError("手册市价表中没有这件物品。确认具体品名、出售渠道和已有的报价。")
    merchant = op.get("merchant")
    if not isinstance(merchant,str) or not merchant.strip() or len(merchant)>100:
        raise ValueError("需要记录场景中实际成交的商人。")
    lots = op.get("lots",1)
    if type(lots) is not int or not 1 <= lots <= 10000:
        raise ValueError("交易份数须为 1 到 10000 的整数。")
    name = rec["name"]
    from adventure_delivery import shop_trade_guard
    quantity = lots*rec["lot_size"]
    amount = lots*rec["price_cp"]
    inventory = card["inventory"]
    quote = None
    existing = [q for q in state.get("market_offers",[]) if q["actor_id"]==card.get("id")
                and q["side"]==op.get("side") and q["item"]==name and q["expires"]>=state.get("minutes",0)
                and (not state.get("scene_location") or q["location"]==state["scene_location"])]
    if op.get("quote_id"):
        quote = next((q for q in existing if q["id"]==op["quote_id"]),None)
        if not quote or quote["lots"]!=lots or quote["merchant"]!=merchant.strip():
            raise ValueError("这份报价已失效或与本次交易不符。")
        amount, merchant = quote["amount_cp"],quote["merchant"]
    elif any(q["merchant"]==merchant for q in existing):
        raise ValueError("已有该商人的报价，请按玩家接受的 quote_id 成交。")
    if rec.get("artwork") and not quote:raise ValueError("成品估价不等于成交，须有此地买家实际提出的有效报价。")
    if rec.get("tinker_material") and (not quote or quote["location"]!=place):
        raise ValueError("须先有这里的商人给这份发条材料一个实际报价。")
    if rec.get("requires_quote") and (not quote or quote["merchant"]!=op.get("merchant") or quote["location"]!=place):
        raise ValueError("神莓须按真实商人、当地库存和一笔有效报价成交。")
    shop_trade_guard(state,{**op,"merchant":merchant},rec)
    previous_coins={coin:inventory.get(coin,0) for coin in COINS}
    if op.get("side") == "buy":
        if rec.get("requires_quote"):
            if balance(inventory)<amount:raise ValueError("钱袋不足。")
            berries.shop_transfer(state,card,"buy",merchant,place,quantity)
        _pay(inventory,amount)
        inventory[name] = inventory.get(name,0)+quantity
        verb = "购入"
        cash_change = -amount
    elif op.get("side") == "sell":
        held = inventory.get(name,0)
        equipped = int(card.get("armor")==name) + sum(v==name for v in card.get("hands",{}).values())
        if name=="盾牌" and not card.get("hands"): equipped+=int(bool(card.get("shield")))
        if name in card.get("worn_magic",{}):equipped=max(1,equipped)
        if held - equipped < quantity:
            raise ValueError("背包内没有足够数量的可售物品，已穿戴的装备需先卸下。")
        if not quote and not rec.get("trade_good"):
            amount //= 2
        if not amount:
            raise ValueError("回收总价不足一枚铜币。")
        if rec.get("requires_quote"):berries.shop_transfer(state,card,"sell",merchant,place,quantity)
        _credit(inventory,amount)
        inventory[name] -= quantity
        quantity = -quantity
        cash_change = amount
        verb = "售出"
    else:
        raise ValueError("交易方向须为 buy 或 sell。")
    basis = f"{merchant}的报价 · {quote['witness']}" if quote else rec["source"]
    coin_changes={coin:inventory.get(coin,0)-count for coin,count in previous_coins.items()
                  if inventory.get(coin,0)!=count}
    card.setdefault("inventory_history",[]).append({"item":name, "quantity":quantity,
                     "lots":lots,"lot_size":rec["lot_size"],
                     "merchant":merchant.strip(),"cash_change_cp":cash_change,"coin_changes":coin_changes,"source":basis})
    if quote:
        state["market_offers"].remove(quote)
    return [f"{card['name']}已与{merchant.strip()}钱货两清。{verb}{name} × {abs(quantity)}，"
            f"{'实付' if cash_change<0 else '实收'} {amount} 铜币（{basis}）。现有{name} × {inventory.get(name,0)}。"]
