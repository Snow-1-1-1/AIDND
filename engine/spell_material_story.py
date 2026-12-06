"""Carry the component actually used in a successful cast into that turn's narration."""
from contextlib import contextmanager
from contextvars import ContextVar
import re


_capture = ContextVar("material_use", default=None)
FIELD = "实际施法用物"


@contextmanager
def record(request):
    receipts = []
    token = _capture.set((request or "", receipts))
    try:
        yield receipts
    finally:
        _capture.reset(token)


def ingredients(component):
    enclosed = re.search(r"[（(](.+)[）)]", component)
    if not enclosed:
        return []
    parts = re.split(r"[、，,；;]|或者|以及|加上|或|和", enclosed[1])
    quant = r"^(?:(?:一|两|数|几)(?:小|大)?(?:小块|小片|块|片|撮|把|条|滴|钵|杯|小球|球|根|段|枝|支|束|只|枚|个|团|柄|撮|点|缕|层|颗)|少量|若干|少许|一些|适量)"
    return [v for part in parts if 2<=len(v:=re.sub(quant,"",part.strip()))<=24]


def material_pattern(name):
    # The book's colour-plus-material nouns also occur as e.g. 白色的布片.
    if len(name)==2 and name[0] in "白红蓝绿紫黑银金" and name[1] in "布纸蜡绳":
        return re.escape(name[0])+r"(?:色(?:的)?)?"+re.escape(name[1])+r"(?:片|条)?"
    return re.escape(name)


def selected(text, item, *, using=False):
    verbs = r"用|以" if using else r"用|以|拿起|取出|拿出|手持|握着|托着|举起|托起|将|把|捻起|掏出"
    pattern=rf"(?:{verbs})(?:手中(?:的)?|背包(?:里|中)的|一小片|一片|我的|自己的)?(?:{material_pattern(item)})"
    return any(not re.search(r"(?:没有|不想|不打算|不要|[不没未别])(?:再|去)?$",text[max(0,m.start()-6):m.start()])
               for m in re.finditer(pattern,text))


def actual(card, spell, component, item, focus):
    """Costless, unconsumed M components only. A pouch can supply the printed material."""
    entry = _capture.get()
    if entry is None:
        return item
    request, receipts = entry
    names = ingredients(component)
    if not names:
        return item
    inv = card["inventory"]
    foci = sorted(n for n in focus if inv.get(n,0))
    available = [n for n,q in inv.items() if q and (n in component or
                 any(re.fullmatch(r"(?:一小片|一小块|一片|一块)?"+material_pattern(v),n) for v in names))]
    declared = [n for n in [*foci,*available,"材料包"] if inv.get(n,0) and selected(request,n)]
    named_materials = [name for name in names if selected(request,name)]
    specific = next((n for n in available if any(re.search(material_pattern(name),n) for name in named_materials)),None)
    if named_materials and not specific and not declared and not inv.get("材料包",0):
        raise ValueError("请先确认背包中实际持有指定材料，或明确改用可用法器。")
    chosen_for_spell = [name for name in declared if selected(request,name,using=True)]
    choices = chosen_for_spell or declared
    physical = (item if item in choices else None) or next(iter(choices),None) or specific
    if not physical and inv.get(item,0) and item in {*foci,*available,"材料包"}:
        physical = item
    if not physical:
        physical = next((n for n in foci if n in card.get("hands",{}).values()),None)
        physical = physical or ("材料包" if inv.get("材料包",0) else next(iter(foci),None))
    if physical:
        receipts.append({"施法者":card["name"],"法术":spell,"实际用物":physical,"书面材料":names,
                         "使用法器替代":physical in foci and physical not in available})
    return physical or item


def validate(draft, receipts):
    focus_uses = [u for u in receipts if u["使用法器替代"]]
    if not focus_uses:
        return
    # With several spells, another caster might genuinely use the same item.
    supplied = {name for use in receipts if not use["使用法器替代"] for name in use["书面材料"]}
    texts = [draft.get("observations","")]
    for memory in draft.get("memories",[]):
        if isinstance(memory,dict) and memory.get("kind")!="secret":
            texts.extend(memory.get(k,"") for k in ("topic","text","witness"))
    action = r"(?:捻|拈|揉|握|攥|托|拿|抓|捏|蘸|抽|取|掏|搓|撒|洒|涂|抹|举|捧|撕|消耗|烧掉)"
    for use in focus_uses:
        for term in use["书面材料"]:
            if term in supplied:
                continue
            token = material_pattern(term)
            for text in texts:
                if not isinstance(text,str):
                    continue
                for clause in re.split(r"[。！？；，,\n]",text):
                    if re.search(r"无需|不用|不必|未用|没有|并未|原文|手册|无需消耗|若用|如果|好像|仿佛",clause):
                        continue
                    if re.search(action+rf"[^。；，]{{0,12}}{token}|{token}[^。；，]{{0,13}}"+action,clause):
                        raise ValueError(f"{use['施法者']}施展{use['法术']}时实际使用{use['实际用物']}代替材料。"
                                         f"请重写现场和相应记事，将取用、捻动或消耗{term}的描写改为本轮真实用物。")
