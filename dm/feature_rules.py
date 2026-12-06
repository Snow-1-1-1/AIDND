from engine.feature_catalog import KI_TECHNIQUES, RACE_GROUPS, TRAIT_HEADINGS, heading, index, inline_text, monk_level, owned, racial_sources, sources
"""Match a character's granted ability to its own printed PHB text."""
from engine import checks
from engine import rules_primal
from engine import rules_silence
from contextlib import closing
from functools import lru_cache
import re
import sqlite3

from books import library
from books.catalog import SUBCLASS





def ki_summary(card):
    pool=card.get("resources",{}).get("气")
    if monk_level(card)>=2 and pool is not None:
        return {"remaining":pool["remaining"],"max":pool["max"],
                "dc":8+checks.proficiency(card)+checks.mod(card,"wis"),
                "recovery":"短休或长休期间冥想至少30分钟，恢复全部气。","source":"phb:r78-541"}















def wanted(state,op):
    if op.get("op")=="check":
        from engine import rules_stonecunning
        card=state.get("party",{}).get(op.get("actor","hero"),{})
        if rules_stonecunning.applies(card,op):return [library.read(rules_stonecunning.REF)]
    if op.get("op") in {"feature","beast"} and (op.get("op")=="beast" or op.get("name") in {"野兽伙伴","野兽伴侣"}):
        from engine.rules_beasts import SOURCE
        return [library.read(SOURCE)]
    if op.get("op")=="bardic":
        from engine.rules_bardic import SOURCE
        return [library.read(SOURCE)]
    card=state.get("party",{}).get(op.get("actor","hero"),{})
    if op.get("op") in {"feature","resource"} and isinstance(op.get("name"),str):
        return sources(card,op["name"])
    if op.get("op")=="inspiration":
        from engine import rules_inspiration
        return [library.read(rules_inspiration.USE)]
    if op.get("op")=="wild_shape":
        sid="phb:r66-1618"
        if op.get("mode")=="heal":sid="phb:r69-569"
        if op.get("form") in {"气元素","土元素","火元素","水元素"}:sid="phb:r69-917"
        return [library.read(sid)]
    return []


def sheet_answer(text,state):
    ki_question=re.fullmatch(r"(?:请问|看看|查看)?(?P<who>我|主角|同伴)?(?:的|现在|目前)?"
                             r"(?:会哪些基础气招式|掌握了哪些基础气能力|有哪些基础气招式|还剩多少(?:点)?气|气还剩多少|气怎么恢复|气豁免\s*(?:DC|难度)\s*(?:是)?多少)"
                             r"[？?。]?",text.strip(),re.I)
    if ki_question:
        card=state["party"].get("companion" if ki_question["who"]=="同伴" else "hero")
        if not card:return None
        refs=[rules_primal.evidence("phb:r78-541")]
        if monk_level(card)<2:return f"{card['name']}要到武僧 2 级才掌握气和三项基础气能力。",refs
        ki=ki_summary(card)
        if not ki:return None
        lines=[f"{card['name']}目前剩余 {ki['remaining']} 点气，上限 {ki['max']}。"]
        if "恢复" in text:lines.append(ki["recovery"])
        if "豁免" in text:lines.append(f"气豁免 DC 为 {ki['dc']}（8＋熟练加值＋感知调整值）。")
        if "哪些" in text:
            for name,ref in KI_TECHNIQUES.items():
                entry=rules_primal.evidence(ref)
                refs.append(entry)
                lines.append(f"{name}（见[{len(refs)}]）　"+entry["quote"].replace("\n",""))
        return "\n".join(lines),refs
    if re.fullmatch(r"(?:请问|请帮我看看|看看|查看)?(?:我|主角|同伴)?的?维持生命(?:现在|这次|目前)?(?:能怎么分|还能用几次|能分配多少(?:点)?|能分多少(?:点)?|还剩多少次)[？?。]?",text.strip()):
        import math
        from engine.rules_spells import life_domain_level
        key="companion" if "同伴" in text else "hero"
        card=state["party"].get(key)
        if not card:return None
        proof=rules_primal.evidence("phb:r60-1543")
        level=life_domain_level(card)
        if level<2:return f"{card['name']}尚未取得维持生命，需要至少 2 级生命领域牧师。",[proof]
        remaining=card["resources"].get("引导神力",{}).get("remaining",0)
        lines=[f"{card['name']}的引导神力剩余 {remaining} 次。维持生命每次最多分配 {5*level} 点，须展示圣徽并用一个动作。"]
        site,origin=rules_silence.location(state,key)
        for actor,unit in state["party"].items():
            if unit["status"] in {"dead","escaped"}:continue
            place,point=rules_silence.location(state,actor)
            if actor!=key:
                if place!=site:continue
                if point is None or origin is None:
                    lines.append(f"{unit['name']}的位置尚待确认。")
                    continue
                if math.dist(rules_silence.coordinates(point),rules_silence.coordinates(origin))>30:continue
            cap=min(5*level,max(0,unit["max_hp"]//2-unit["hp"])) if remaining else 0
            lines.append(f"{unit['name']}当前 {unit['hp']}/{unit['max_hp']} HP，至多可分配 {cap} 点。")
        return "\n".join(lines),[proof]
    m=re.fullmatch(r"(?:请问|请解释|解释一下|看看|查看)?(?:我的|主角的|同伴的)?(?:职业特性|种族特质|子职特性|专长|能力)?[「『]?([\u3400-\u9fff]{2,12}?)[」』]?(?:怎么用|有什么用|怎样使用|有什么效果|是什么|的原文是什么|的?距离(?:是)?多少(?:尺)?|最远(?:能传|能用|能到)多远|需要(?:懂得|懂|使用)?(?:对方的语言|共同语言)吗|需要(?:看见|看到)目标吗)[？?。]?",text.strip())
    if not m:return None
    card=state["party"].get("companion" if "同伴的" in text else "hero",{})
    name=m[1]
    if not any(label in text for label in ("我的","主角的","同伴的")) and name not in owned(card):return None
    if name in {"石工知识","石工学识","石中精妙"}:
        from dm import identity_facts
        from engine import rules_stonecunning as stone
        ref=identity_facts.under(library.read(stone.REF),stone.NAME)
        if ref:
            if not stone.owned(card):
                return ("这张角色卡目前没有可用的「石中精妙」。",[ref])
            bonus=2*checks.proficiency(card)
            return (f"{card['name']}的「石中精妙」用于辨认石制品的起源。作智力（历史）检定时视为熟练，这次熟练加值为 +{bonus}（通常熟练加值的两倍）。[1]",[ref])
    hits=sources(card,name)
    if len(hits)!=1:return None
    hit=hits[0]
    body=hit["text"].splitlines()
    quote=hit.get("feature_text") or "\n".join(body[2:]).strip()
    if not quote or len(quote)>2500:return None
    return (f"{card['name']}的{m[1]}（《{library.LABELS[hit['kind']]}》第 {hit['start']} 页）\n\n"+re.sub(r"(?<=[\u3400-\u9fff，；])\n(?=[\u3400-\u9fff])","",quote),
            [{"id":hit["id"],"title":hit["title"],"quote":quote[:600]}])
