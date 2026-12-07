"""Track the last witnessed position of identifiable doors (DMG, local PDF p.95)."""
from storage.door_history import DOOR, STATES, UNCERTAIN, DIALOGUE, BOUNDARY, DOOR_PRONOUN, MOTION, ACTOR, POSITIONS, TOUCH, same_site, owner, parts, observed, read_scene, attested_notes, events, record, migrate
import re

from books import library


SOURCE = "dmg:r95-685"
# Unnamed doors are common at adjoining sites. A bare “门” cannot identify one.
GUIDE = """《城主指南》PDF第95页：沿用同一地点那扇门最后的实际状态，包括虚掩。回到铺口或进入屋里不会重置它。只有本轮确有人或物开关时才写出改变它的具体动作。站在店外若看不见里面的门，就只叙述看得到的部分；隔地回忆只用当时见闻。
当玩家观察或操作一扇能分辨的门时，若看到了结果，在场景中自然写清门名和最终位置；同时返回 door_notes:[{"name":"场景中的门名","position":"敞开|虚掩|关闭","witness":"含门名和结果的连续场景原句或P1","action":"若此次确实改变了门扇，填写同一见闻中导致变化的具体动作原话；否则留空"}]。新的门使用能在下次识别的门名。"""
PLANNING = "玩家就在已见的具名门扇旁尝试简单开关。结合实际距离、门闩、守卫、受阻或意愿判定是否可行。自由可动就用 ops:[]；确需检定用 check(actor,ability,skill,dc,reason) 并附原书依据。若涉及其他机制、陷阱、锁、法术或有额外行动，返回 full_rules:true 和 ops:[] 交完整规则处理。"


def ordinary(ctx):
    text=ctx.get("输入","")
    known=ctx.get("已见门扇",{})
    state=ctx.get("权威角色与战局",{})
    place=ctx.get("当前地点","")
    if not known or not state.get("party",{}).get("hero") or state.get("combat",{}).get("active") or ctx.get("此处原模组与实际变化") or ctx.get("无法执行的部分"):
        return False
    names={n for p,doors in known.items() if same_site(p,place) for n in doors if n in text}
    if len(names)!=1 or not re.search(r"推开|打开|拉开|关上|轻轻带上|关严",text):
        return False
    words=r"我|伸手|轻轻|小心|试着|慢慢|打开|推开|拉开|关上|带上|关严|把|将|那扇|这扇|这道|那道|就|停在门边|不进去|听听|铰链的声音|门现在是什么样子|现在是什么状态|[，。？！?,\s]"
    rest=re.sub(r"^我听了[\u3400-\u9fff]{1,5}的话[，,]", "",text).replace(next(iter(names)),"")
    return bool(re.fullmatch("(?:"+words+")+",rest))


def view(world, query):
    sites = world.get("doors", {})
    out = {}
    for place, doors in sites.items():
        for name, entry in doors.items():
            if same_site(place,world["location"]) or place in query or name in query:
                out.setdefault(place, {})[name] = entry["latest"]["state"]
    return out


def validate(draft, ctx):
    known = ctx.get("已见门扇", {})
    current = {p:dict(v) for p,v in known.items()}
    for place,name,position,moved,_ in events(draft,ctx.get("当前地点",""),current):
        old = current.setdefault(place, {}).get(name)
        if old and old!=position and not moved:
            raise ValueError(f"{place}的{name}上次{old}。要改变它，请叙述导致变化的可观察事件；若只是重访，沿用原来的门扇状态。")
        current[place][name] = position


def recall(text, state, world):
    if not state.get("party", {}).get("hero") or "门" not in text:
        return None
    if not re.search(r"回忆|回想|记得|记忆里|印象里|上[次回]|当时|离开时",text):
        return None
    sites=world.get("doors", {})
    named_places=[p for p in sites if p in text]
    epoch=str(world.get("epoch",0))
    hits=[(p,n,row["seen"][epoch]) for p,doors in sites.items() for n,row in doors.items()
          if n in text and epoch in row["seen"] and (not named_places or p in named_places)]
    if not hits:
        return None
    rest=text
    for term in sorted({s for p,n,_ in hits for s in (p,n)},key=len,reverse=True):
        rest=rest.replace(term,"")
    if not re.fullmatch(r"(?:我|请|帮我|想|再|只|要|一下|回忆|回想|记得|记忆里|印象里|上[次回]|当时|先前|最后|离开时|看到的|看见的|那扇|那道|这扇|的|是|还|开着|关着|开|关|还是|什么|状态|怎样|怎么样|着|吗|呢|[，。？?\s])+",rest):
        return None
    here=[h for h in hits if same_site(h[0],world["location"])]
    if len(hits)>1 and not here:
        return "你记得不止一处有这种门。你想回忆"+"、".join(dict.fromkeys(p for p,_,_ in hits))+"的哪一处？"
    place,name,last=(here or hits)[0]
    return f"你上次亲眼见到{place}的{name}时，它{last['state']}。当时的见闻是「{last['witness']}」。"


def evidence():
    src=library.read(SOURCE)
    match=re.search(r"如果门开着，.*?直到有人将其关上。",src["text"],re.S)
    return {"id":src["id"],"title":src["title"],"quote":match[0]}
