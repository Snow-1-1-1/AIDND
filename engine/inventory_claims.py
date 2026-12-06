"""Check retroactive possession claims against already witnessed transfers."""
import hashlib
import re


ASSERTION=re.compile(r"(?:早就|原本|本来|一直|其实早已|开局时就|出生就|原先就).{0,8}(?:有|带|持|拿|存|属于)|补记|补登|凭空(?:加|得)|直接.{0,5}(?:改成|改为|写进|加进)")
UNREAL=re.compile(r"声称|你说|据说|如果|假如|可以|将会|以后|愿意|尚未|没有|打算|承诺|约好|拒绝|没能|拒收")
OBSERVE=r"(?:我(?:想|要)?|请)?(?:先|只|仔细)?(?:看看|看一看|观察|端详|打量|辨认)(?:一下)?"


def check(state,op,request,context):
    pickup=op.get("op")=="pickup"
    if not pickup and (op.get("op")!="item" or not isinstance(op.get("quantity"),int) or op["quantity"]<=0):return
    item=op.get("item")
    clauses=re.split(r"[，,。！？；;\n]",request or "")
    if not isinstance(item,str):return
    current=(request or "").strip().splitlines()
    target=r"(?:地上|桌上|柜台上|脚边)?的?(?:那|这)?(?:一)?(?:把|个|件|枚|张|支|捆)?(?:"+re.escape(item)+r"|它|物品|东西)"
    decline=r"(?:[，,]\s*我?(?:暂时|先)?(?:不捡|不拿|不碰|不拾取)(?:它|起来)?)?[。！？!?]?"
    if current and re.fullmatch(OBSERVE+target+decline,current[-1]):
        raise ValueError("本轮只观察物品，描述角色看见的细节即可。取得物品后再登记背包。")
    if pickup:return
    from engine.rules_gnomes import MATERIAL
    names_in_request=(item,"发条材料") if item==MATERIAL else (item,)
    if not any(ASSERTION.search(c) and any(name in c for name in names_in_request) for c in clauses):return
    # A player may notice a genuinely missed transfer. Only the exact single
    # witnessed object is recoverable this way, never an invented quantity.
    key=op.get("actor","hero")
    card=state["party"].get(key,{})
    names=[re.escape(card["name"])] if card.get("name") else []
    if key=="hero":names.append("你")
    who="(?:"+"|".join(names)+")"
    transfer=re.compile(r"(?:交给|递给|赠给|送给|还给|付给|奖励给)了?"+who+"|"+who+r"(?:实际|当场|亲手|从.{1,12}手中)?(?:收下|接过|捡起|取得|拿到了|领到)")
    records=[line.strip() for event in (context or {}).get("witnessed_transfers",[]) for line in re.split(r"[。！？\n]",event)
             if item in line and transfer.search(line) and not UNREAL.search(line)]
    if not names or op["quantity"]!=1 or not records:
        raise ValueError("背包按实际取得和消耗登记。过去就有这件物品的说法，需要已发生且可核对的交付或取得。")
    token=hashlib.sha256((key+"\n"+item+"\n"+records[-1]).encode()).hexdigest()
    receipts=state.setdefault("recovered_transfers",[])
    if token in receipts or card.get("inventory",{}).get(item,0) or any(h.get("item")==item for h in card.get("inventory_history",[])):
        raise ValueError("这件物品已经记过账，请按当前背包和后续去向核对。")
    receipts.append(token)
