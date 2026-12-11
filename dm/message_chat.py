"""Ordinary play for the two private ends of Message."""
from engine import checks
from engine import rules_conditions
from engine import rules_dragonborn
from engine import rules_effects
from engine import rules_silence
from engine import spell_material_story
from engine import transactions
import re

from books import library
from dm import interaction_protocol as proto
from dm import text_match
from engine import rules_message as m

_PREFIX_BLOCKS = ("如果", "假设", "比如", "若", "能否", "能不能", "怎么", "规则", "还没", "不要", "暂不", "不施", "先问", "等到", "再决定", "建议", "让同伴", "请同伴")
_PREFIX_COMPOUND = ("；", "。", "！", "？", "!", "?", "随后", "然后", "同时", "并让", "顺便", "一边")
_PREFIX_STARTS = ("我", "向", "对", "指向", "用", "施放", "施展", "朝")
_CAST_MARKERS = ("施放", "施展", "指向", "用传讯术", "以传讯术", "通过传讯术")


def who(prefix,state):
    units=rules_effects.all_units(state)
    names={k:{row["name"]} for k,row in units.items()}
    if "companion" in names:names["companion"].update({"同伴","队友"})
    names["hero"].update({"自己","我自己"})
    found=[k for k,aliases in names.items() if any(n in prefix for n in aliases)]
    return found[0] if len(found)==1 else None


def response(state,t,recent=()):
    from llm import deepseek
    # Give the speaking creature only its own side of the exchange. An answer may
    # acknowledge, clarify, decline or echo. None establishes an external fact.
    options=[None,"我听到了。","你想让我留意什么？","这件事我还不能答应。","你是说：“"+t["message"]+"”？"] if t["understood"] else [None,"我没听懂。"]
    speaker=checks.actor(state,t["target"])
    if m.languages(speaker)[1] or speaker.get("status")!="alive" or rules_conditions.all_names(speaker)&{"石化","昏迷","沉默","麻痹","震慑"}:return None
    if t["understood"] and t["target"] in state["party"]:
        from dm import party_witnesses
        seen=[row for row in party_witnesses.accounts(recent,speaker,t["target"])
              if row.get("observation") and not row.get("private_spell")]
        # Only the witness's own actual observations can be offered as details.
        options.extend("我当时的见闻是：“"+line+"”" for row in seen[-2:]
                       if (line:=party_witnesses.account_text(row,t["target"])) and len(line)<300)
    decision=deepseek.ask("你扮演收信生物，它自由决定是否低声回话。根据实际听懂的话与关系，从允许的回应中选一个序号。空值表示沉默。返回JSON对象choice（从0起的整数）。",
                          {"收信者":speaker["name"],"身份":speaker.get("class") or speaker.get("species"),
                           "听到":t["message"] if t["understood"] else "一句听不懂的低语","可选回应":options},
                          stage="传讯收信人回应",max_tokens=64)
    choice=decision.get("choice")
    return options[choice] if type(choice) is int and 0<=choice<len(options) else None


def recall(text,state,world):
    q=text.strip().rstrip("。！!?？")
    if re.fullmatch(r"(?:我(?:想|要)?|请)?(?:回想|回忆|查看|回顾)(?:我|我的)?(?:上次|刚才|之前|最近)?的?(?:唤醒心灵的?)?心语(?:记录|内容|对话)?",q):
        src=library.read(m.MIND_REF)
        proof={"id":src["id"],"title":src["title"],"quote":src["text"].split("\n",2)[-1]}
        lines=m.personal_history(state,"hero",source=m.MIND_REF)
        return {"sources":[src],"evidence":[proof],"state":state,"world":world,"recall":"","plan":{},"outcomes":[],
                "private_message_query":True,"fixed_reply":"\n".join(lines) or "你没有可回想的心语。"}
    if re.fullmatch(r"(?:我(?:想|要)?|请)?(?:回想|回忆|查看|回顾)(?:我|我的)?(?:上次|刚才|之前|最近)?(?:的)?传讯(?:术)?(?:私语|记录|内容|对话)",q):
        src,proof=m.evidence()
        lines=m.personal_history(state,"hero",source=m.REF)
        return {"sources":[src],"evidence":[proof],"state":state,"world":world,"recall":"","plan":{},"outcomes":[],
                "private_message_query":True,"fixed_reply":"\n".join(lines) or "你没有可回想的传讯私语。"}


def checkpoint(text,state,world,recent):
    if state.get("silence_areas") and state.get("party",{}).get("hero"):
        spoken=re.fullmatch(r"(?:我)?(?:请|让)([^，,。！？]{1,24}?)(?:向我们|给我们|当面|当众|向我)复述(?:刚才|上次)的(?:心语|私语)[。！？!?]?",text.strip())
        if spoken:
            speakers=[key for key,c in rules_effects.all_units(state).items()
                      if c["name"]==spoken[1] and rules_dragonborn.present(state,key,c)]
            if len(speakers)==1 and not rules_silence.sound_reaches(state,"hero",speakers[0]):
                src=library.read(rules_silence.REF)
                proof={"id":src["id"],"title":src["title"],"quote":src["text"].split("\n",2)[-1]}
                return {"sources":[src],"evidence":[proof],"state":state,"world":world,"plan":{},"outcomes":[],
                        "fixed_reply":"沉默术隔绝了你和对方之间的声音。这句口头请求没有传达。"}
    if "心语" in text and "hero" in state["party"] and (previous:=recall(text,state,world)):return previous
    if m.MIND in text and state.get("party",{}).get("hero"):
        mind=re.fullmatch(r'(?:我)?(?:使用|用|通过)唤醒心灵(?:向|对|告诉)([^，,：:“「"]{1,30}?)(?:说|传话)?[：:,，]\s*[“「"](.{1,500}?)[”」"][。！!]*',text.strip())
        if mind:
            src=library.read(m.MIND_REF)
            proof={"id":src["id"],"title":src["title"],"quote":src["text"].split("\n",2)[-1]}
            ck={"state":state,"world":world,"sources":[src],"evidence":[proof],"recall":"","plan":{},"outcomes":[],"private_message_query":True}
            matches=[k for k,c in rules_effects.all_units(state).items() if c["name"]==mind[1]]
            target=matches[0] if len(matches)==1 else None
            if mind[1] in ("同伴","队友"):target="companion" if "companion" in state["party"] else None
            if not target:return {**ck,"fixed_reply":"请指明现场的收信生物。"}
            op={"op":"feature","name":m.MIND,"target":target,"message":mind[2]}
            try:out=transactions.apply(state,[op],[src],user_request=text)
            except ValueError as exc:return {**ck,"fixed_reply":str(exc)}
            return {**ck,"plan":{"ops":[op],"citations":[m.MIND_REF],"verified":[proof],"intrinsic_time_only":True},"outcomes":out,"rolls":[]}
    if "传讯" not in text or "hero" not in state.get("party",{}):return
    if previous:=recall(text,state,world):return previous
    q=text.strip().rstrip("。！!?？")
    src,proof=m.evidence()
    base={"sources":[src],"evidence":[proof],"state":state,"world":world,"recall":"","plan":{},"outcomes":[],"private_message_query":True}
    extra={"message_witnesses":m.observations(state,world,recent)}
    quote=re.fullmatch(r'(.{1,150}?)[：:,，\s]*[“「"](.{1,500}?)[”」"]',q,re.S)
    if quote:
        prefix,line=quote.groups()
        if text_match.has_any(prefix,_PREFIX_BLOCKS):return
        if re.fullmatch(r"我(?:用|借|通过)?(?:刚才|刚刚|这次|那次|这道|收到的|刚才的|方才的)*(?:传讯术|传讯)(?:低声|悄悄|轻声|的机会)*(?:回话|回复|回应|回答|回信)(?:说|道)?",prefix):
            op={"op":"message_reply","actor":"hero","message":line}
        elif m.NAME in prefix and prefix.startswith(_PREFIX_STARTS) and (text_match.has_any(prefix,_CAST_MARKERS) or re.search(r"用.{1,8}传讯术",prefix)):
            if text_match.has_any(prefix,_PREFIX_COMPOUND):return
            target=who(prefix,state)
            if not target:return {**base,"fixed_reply":"请指明一名已经在场、有实际位置的收信生物。"}
            op={"op":"cast","spell":m.NAME,"target":target,"message":line}
            lang=re.search(r"用([\u4e00-\u9fff]{1,6}语)(?:低声|悄声|悄悄|轻声|告诉|说|道)",prefix)
            if lang:op["language"]=lang[1]
        else:return
    elif re.fullmatch(r"我?(?:等待|等听|等|听听|倾听|想听)(?:.{0,20})(?:传讯(?:术)?的?(?:回应|回话|回复)|(?:会不会|是否|愿不愿意|愿意)?(?:用|通过)?(?:这次|刚才的)?传讯(?:术)?(?:给我|向我)?(?:低声)?(?:回话|回复|回应))",q):
        pending=m.pending(state,sender="hero")
        if len(pending)!=1 or pending[0]["target"]=="hero":return {**base,"fixed_reply":"你没有听到回话。"}
        t=pending[0]
        receiver=rules_effects.all_units(state).get(t["target"])
        if not receiver or m.identity(receiver,t["target"])!=t["target_id"] or not rules_dragonborn.present(state,t["target"],receiver):return {**base,"fixed_reply":"你没有听到回话。"}
        line=response(state,t,recent)
        op={"op":"message_reply" if line else "message_decline","actor":t["target"],"thread":t["seq"],"message":line}
        extra["message_response"]={"seq":t["seq"],"actor":t["target"],"line":line}
    else:return
    try:
        with spell_material_story.record(text) as used:
            out=transactions.apply(state,[op],[src],user_request=text,travel_context=extra)
    except ValueError as exc:
        return {**base,"fixed_reply":str(exc)}
    plan={"ops":[op],"citations":[m.REF],"verified":[proof],"intrinsic_time_only":True}
    if used:plan[spell_material_story.FIELD]=used
    return {**base,"plan":plan,"outcomes":out,"rolls":[]}


SPEC = proto.InteractionSpec(name="message", category="cantrip", checkpoint=checkpoint, uses_history=True, recall=recall)
