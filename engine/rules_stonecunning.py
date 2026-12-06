"""PHB 20. Dwarves double proficiency when recalling the origin of stonework."""
import re

NAME = "石中精妙"
REF = "phb:p20"
DWARVES = {"丘陵矮人", "山地矮人"}
WORK = r"(?:石(?:制品|砌建筑|制建筑|器|碑|雕|刻|像|门|柱|墙|桥|棺|塔|板|阶|拱门)|石制(?:的)?[\u3400-\u9fff]{1,5}?(?:像|盘|杯|碗|器|祭坛|器皿))"
ORIGIN = r"(?:起源|来源|出处|来历|由来|产地|年代|制作者|建造者|制造者|雕刻者|出自|(?:由)?(?:谁|何人|哪一族|哪个族群|何时|何地)(?:所)?(?:建|造|砌|雕|刻|制作)|(?:建|制|雕|刻|造)于何时)"
MATCH = re.compile(WORK + r"(?:本身)?(?:的|是|最初|最早|原本|究竟|当初|制作|建造|雕刻|修建|及其|与){0,2}(?:是)?" + ORIGIN
                   + "|" + ORIGIN + r"(?:于|自|是|为|的)?(?:这|该|那)(?:座|块|件|尊|个|道|幅|具|面)?" + WORK)
_CRAFT=r"(?:石料|石质|材料|用料|凿痕|刀法|造型|工法|制作工艺|做工|雕法|刻法|形制|款识|署名)"
_FOLLOW=re.compile(r"^(?:辨认|辨识|推断|判断|确定|考证|回忆|追溯|查明)?(?:其|它|此物|这件作品)(?:的)?"
                   +r"(?:"+_CRAFT+r"(?:(?:与|及|和|或)"+_CRAFT+r")?)?(?:是否|究竟|可能)?"+ORIGIN)


def owned(card):
    layers = card.get("form_state", {}).get("layers", [])
    return (card.get("race") in DWARVES and NAME in card.get("traits", [NAME])
            and (not layers or layers[-1].get("kind") == "荒野形态"))


def applies(card, op):
    if not owned(card) or op.get("save") or op.get("ability") != "int" or op.get("skill") != "历史":
        return False
    reason = op.get("reason")
    if not isinstance(reason, str):
        return False
    for sentence in re.split(r"[。；;：:\n]",reason):
        prior=""
        for part in re.split(r"[，,]",sentence):
            if re.search(r"不是|无关|并非|不涉及|无意|不(?:想|去|打算|查|判断|研究|辨认|调查|了解|考虑)",part):
                prior="";continue
            if MATCH.search(part) or re.search(WORK,prior) and _FOLLOW.search(part):return True
            prior=part
    return False


def evidence():
    from books import identity_index as identity_facts
    from books import library
    hit=library.read(REF)
    return hit,identity_facts.under(hit,NAME)


def guide(ctx,state,sources):
    request=ctx.get("输入","")
    if not (NAME in request or MATCH.search(request)) or not any(owned(c) for c in state.get("party",{}).values()):
        return
    hit,cite=evidence()
    if not any(h["id"]==REF for h in sources):sources.append(hit)
    excerpts=ctx.setdefault("资料摘录",[])
    if not any(h["id"]==REF and cite["quote"] in h["text"] for h in excerpts):
        excerpts.append({**hit,"text":cite["quote"]})
    ctx["石中精妙检定"]="石中精妙是石制品起源的智力（历史）检定的一部分。若该行动需要检定，仅用 check(actor,ability:'int',skill:'历史',dc,reason:描述所考察的具体石制品及其起源)。引擎按角色本人计算加值。请根据实际场景和行动判断是否适用，保留其他独立行动。"


def cite_public(rows,plan,sources):
    if not any(r.get("stonecunning") and not r.get("hidden") for r in rows):return
    hit,cite=evidence()
    if not any(h["id"]==REF for h in sources):sources.append(hit)
    if REF not in plan.setdefault("citations",[]):plan["citations"].append(REF)
    if cite not in plan.setdefault("verified",[]):plan["verified"].append(cite)
