"""Component lots where the PHB consumes only part of the material set."""
from engine import rules_build
from engine import checks
from collections import Counter
from decimal import Decimal
import re


# Each tuple contains a name predicate, price per piece, count, and expenditure.
MIXED={
    "获得魔宠":[("(?=.*木炭)(?=.*(?:焚香|熏香|薰香))(?=.*香草)",10,1,True),("黄铜(?:火)?盆",0,1,False)],
    "通晓传奇":[("熏香",250,1,True),("象牙板|象牙片",50,4,False)],
    "克隆术":[("钻石",1000,1,True),("目标.*肉|被克隆.*肉|肉样",0,1,True),("瓮|棺|灵柩|卵囊|密封.*容器",2000,1,False)],
}
SCHEMA="获得魔宠、通晓传奇、克隆术的消耗物及可复用物分开入账，cast.materials 可列出背包中的确切物品名，按条文逐项扣除。\n"


COIN_CP = {"cp":1, "铜币":1, "sp":10, "银币":10, "ep":50, "gp":100,
           "金币":100, "金":100, "pp":1000, "铂金币":1000}
PRICE = re.compile(
    r"(?<![\d.,+\-])((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*"
    r"(cp|sp|ep|gp|pp|铜币|银币|铂金币|金币|金)(?![A-Za-z])", re.I)


def listed_prices_cp(item):
    for amount, unit in PRICE.findall(item):
        yield Decimal(amount.replace(",", "")) * COIN_CP[unit.lower()]


def worth_at_least(item, gold):
    return any(price >= gold * 100 for price in listed_prices_cp(item))


def spend(card,spell,item,quantity):
    card["inventory"][item]-=quantity
    held=[slot for slot,name in card.get("hands",{}).items() if name==item]
    if held:
        rules_build.equip_hands(card,{slot:"" for slot in held[:quantity]})
    card.setdefault("inventory_history",[]).append({"item":item,"quantity":-quantity,"source":(spell or "施法")+"消耗材料"})


def apply(card,spell,selected,consume):
    inventory=card["inventory"]
    remaining=Counter(inventory)
    if selected is not None:
        checks.require(isinstance(selected,list) and all(isinstance(i,str) for i in selected),"materials 应为实际物品名称列表")
        remaining=Counter({i:remaining[i] for i in selected})
    spending=Counter()
    if spell=="获得魔宠":
        from engine.rules_familiar import reagents
        spending=reagents(remaining)
        if consume:
            for name,quantity in spending.items():spend(card,spell,name,quantity)
        return
    for pattern,price,count,spent in MIXED[spell]:
        matches=[i for i,q in remaining.items() if q>0 and re.search(pattern,i)
                 and (not price or worth_at_least(i,price))]
        checks.require(sum(remaining[i] for i in matches)>=count,f"{spell}尚缺符合条文的材料，须分别登记消耗物和可复用物")
        for i in matches:
            used=min(count,remaining[i]);remaining[i]-=used;count-=used
            if spent:spending[i]+=used
            if not count:break
    if consume:
        for i,used in spending.items():spend(card,spell,i,used)
