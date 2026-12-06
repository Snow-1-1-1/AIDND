"""Oathbreaker atonement, anchored to committed, visible previous turns."""
from engine import checks
from engine import rules_effects
import re

from engine import rules_dmg_options as dmg


SOURCE="dmg:r75-958"
PENDING={"renounced","trial"}
LABELS={"renounced":"已悔过，待立誓","trial":"正在试炼","restored":"已恢复圣誓","forfeited":"再次背誓，永久失去赎罪资格"}
SCHEMA="""oath_atone 是《城主指南》PDF 75页破誓者赎罪专用操作，source=dmg:r75-958。mode=renounce，须 DM 同意 dm_approved:true、非邪恶 alignment、deed_quote（从过去已公开的实际团内场景逐字引出证明悔改的言行）；随即失去破誓能力。mode=dedicate 选择 deity 和 oath，DM 安排 trial（明确的试炼名）、criterion（具体完成条件）、risk（危险）。若更改堕落前有记录的神祇或誓言，另需 allow_change:true。玩家一次选齐可用 mode=begin 合并上述两步。mode=restore 仅在后续已提交场景中，DM 已见证并明确宣布该角色完成指定试炼后生效，completion_quote 可选；不能用玩家的自称、同一回合的草稿、计划、承诺、预言代替。主持在真正完成、失败或中断试炼时应写清角色名、试炼名和实际结果。"""


def action_request(text):
    return (not re.search(r"如果|假如|能否|可不可以|吗[？?]?$|规则(?:上|书)",text) and
            bool(re.search(r"(?:我要|我想|我决定|我请求|请(?:帮我)?|我现在|我选择|我愿意).{0,15}(?:赎罪|悔改|恢复.{0,5}誓言|重立.{0,3}誓言|进行救赎|接受.{0,8}试炼)",text)))


def record_context(db, world, state, ops):
    # Only the server populates this argument. Including the pending turn's
    # position prevents the declaration of the trial from witnessing itself.
    epoch=world["epoch"]
    position=db.execute("SELECT coalesce(max(rowid),0) FROM turns").fetchone()[0]
    patterns=set()
    for op in ops:
        if not isinstance(op,dict) or op.get("op")!="oath_atone":continue
        card=state["party"].get(op.get("actor","hero"),{})
        if op.get("mode") in {"renounce","begin"}:patterns.add(op.get("deed_quote",""))
        elif op.get("mode")=="restore":patterns.update((card.get("oath_atonement",{}).get("trial",""),op.get("completion_quote","")))
    needles=[p.strip() for p in patterns if isinstance(p,str) and len(p.strip())>=2]
    events=[]
    if needles:
        from json import loads
        legacy={m.get("action") for m in world.get("memories",[]) if m.get("visible") and m.get("kind")=="event" and m.get("epoch")==epoch}
        filters=" OR ".join("instr(json_extract(message,'$.text'),?)>0" for _ in needles)
        rows=db.execute("SELECT rowid,id,message FROM turns WHERE stage='done' AND epoch=? AND ("+filters+") ORDER BY rowid DESC",
                        (epoch,*needles))
        for seq,turn_id,encoded in rows:
            message=loads(encoded)
            if message.get("role")!="assistant":continue
            actors=message.get("witnessed_for")
            if message.get("witness_version")==1 and not actors:continue
            if actors and message.get("witness_version")!=1:
                # Old party-wide defaults do not establish that companions witnessed a scene.
                actors={"hero":actors.get("hero","")}
            if not actors and turn_id not in legacy and not message.get("rolls"):continue
            events.append({"seq":seq,"turn":turn_id,"actors":actors or {},"text":message["text"]})
    return {"position":position,"events":events}


def sentence_list(text):
    return [s.strip() for s in re.split(r"(?<=[。！？!?])|\n+",text) if s.strip()]


def actor_mentioned(sentence,card,role,actors):
    if actors and actors.get(role)!=card["id"]:return False
    return card["name"] in sentence or bool(actors) and role=="hero" and "你" in sentence


def witness(card,role,context,quote,trial=None,after=0):
    future=re.compile(r"尚未|还没|未能|未(?:完成|通过|达成)|没(?:有)?(?:通过|完成|达成)|失败|假如|如果|要是|一旦|才(?:能|会)|将(?:会|要)|准备|计划|尝试|声称|谎称|自称|预言|据说|传言|谣传|梦见|幻觉|能否|是否|[?？]")
    for event in context.get("events",[]):
        if event["seq"]<=after:continue
        for sentence in sentence_list(event["text"]):
            if quote and quote not in sentence:continue
            if not actor_mentioned(sentence,card,role,event["actors"]) or future.search(sentence):continue
            if trial:
                if trial not in sentence:continue
                subject=re.escape(card["name"])
                if role=="hero" and event["actors"]:subject+=r"|你(?:们)?"
                completed=r"(?:(?:现已|已经|确已|终于|成功|确实已|业已|已)(?:顺利)?(?:完成|通过|达成)|(?:完成|通过|达成)了)"
                # The player/character must have succeeded. Somebody else's
                # victory in a sentence addressed to the player cannot qualify.
                assertion=fr"(?:{subject})(?:亲自|也|已然|最终|现今|一行人|团队|成功地)?{completed}了?"
                title=re.escape(trial)
                if not re.search(fr"{assertion}(?:这项|名为|这场|了|名叫|了这项|了这场|[「“《『\s])*{title}|{title}[」”》』]?[，、。！：:\s]*(?:这项试炼[，、\s]*)?{assertion}(?=[。，！\s」”》』]|$)",sentence):continue
            return {"turn":event["turn"],"seq":event["seq"],"quote":sentence}
    checks.require(False,"需已提交的团内场景见证该角色完成指定试炼。" if trial else "请引用已提交团内场景中该角色实际证明悔改的言行。")


def remove_powers(state,role,card):
    from engine import rules_build as build
    features=set(card.get("subclass_features",{}).get("圣武士",[]))
    card["subclasses"]["圣武士"]=""
    if card["class"]=="圣武士":card["subclass"]=""
    card["subclass_features"]["圣武士"]=[]
    for feature in features:
        card.get("feature_sources",{}).pop(feature,None)
    card.get("resources",{}).pop("恐惧之王",None)
    view=build.book_view(card,"圣武士")
    view["domain_spells"]={}
    build.store_book(card,"圣武士",view)
    for key,unit in rules_effects.all_units(state).items():
        def from_oath(fx):
            return fx.get("caster_id")==role and (fx.get("source") in {"控制亡灵","恐怖显现","dmg:r75-626"} or fx.get("name")=="恐惧之王")
        if any(from_oath(fx) for fx in unit.get("effects",[])):
            rules_effects.remove(state,key,from_oath)


def apply(state,op,out,sources,user_request,context):
    from engine import rules_paths as paths
    role=op.get("actor","hero");c=checks.actor(state,role);mode=op.get("mode")
    checks.require(role in state["party"] and c["status"]=="alive","需在场且存活的角色。")
    checks.require(mode in {"begin","renounce","dedicate","restore"},"请选择赎罪、立誓接受试炼或恢复圣誓。")
    checks.require(op.get("source")==SOURCE and any(h.get("id")==SOURCE for h in sources),"须先查《城主指南》破誓者的救赎原文。")
    rec=c.get("oath_atonement",{})
    checks.require(rec.get("stage")!="forfeited","再次背誓后再无赎罪的机会。")
    if mode in {"begin","renounce"}:
        checks.require(not rec and c.get("subclasses",{}).get("圣武士")=="破誓者","目前的破誓者才可开始首次赎罪。")
        checks.require(op.get("dm_approved") is True,"需要 DM 认可脱离邪恶的言行，并允许赎罪。")
        alignment=op.get("alignment")
        checks.require(alignment in dmg.ALIGNMENTS and not alignment.endswith("邪恶"),"须先转为非邪恶阵营。")
        if user_request is not None:
            checks.require(re.search("赎罪|救赎|悔过|悔改|弃恶|脱离邪恶|重立誓言",user_request) and (alignment in user_request or re.search("不再邪恶|弃恶|脱离邪恶|放弃邪恶",user_request)),"须由玩家明确悔改、离开邪恶阵营。")
        quote=checks.string(op.get("deed_quote"),"角色以言行证明悔改的场景引文",500)
        checks.require(len(quote)>=4 and context is not None,"需要已提交的场景见证。")
        proof=witness(c,role,context,quote)
        prev=(c.get("oath_history") or [{}])[-1]
        rec={"stage":"renounced","source":SOURCE,"former_oath":prev.get("previous",""),"former_deity":prev.get("deity",c.get("deity","")),
             "former_alignment":c.get("alignment",""),"alignment":alignment,"conduct":proof,"renounced_at":state["minutes"]}
        remove_powers(state,role,c)
        c.update(alignment=alignment,oath_atonement=rec)
        out.append(f"{c['name']}以实际言行悔改，转为{alignment}；已失去破誓者法术与特性。")
    if mode in {"begin","dedicate"}:
        checks.require(rec.get("stage")=="renounced","须先完成悔改，且各人一次只接受一项赎罪试炼。")
        checks.require(op.get("dm_approved") is True,"试炼由 DM 决定并认可。")
        deity=checks.string(op.get("deity"),"守护神",80);oath=op.get("oath")
        checks.require(oath in paths.OATH,"选择《玩家手册》中有效的神圣誓言。")
        if user_request is not None:
            delegated=re.search("代选|替我选|帮我选|由你选",user_request)
            same=re.search("沿用原本|恢复原誓|原来|原本",user_request)
            checks.require(delegated or (oath in user_request or same and oath==rec["former_oath"]) and (deity in user_request or same and deity==rec["former_deity"]),"请保留玩家选定的守护神和神圣誓言。")
        changed=(rec["former_oath"] and rec["former_oath"]!=oath) or (rec["former_deity"] and rec["former_deity"]!=deity)
        checks.require(not changed or op.get("allow_change") is True,"改选堕落前的守护神或神圣誓言须经 DM 同意。")
        title=checks.string(op.get("trial"),"DM 指定的试炼名",80)
        checks.require(len(title)>=2 and context is not None,"需指定试炼并记录它开始时的存档位置。")
        rec.update(stage="trial",deity=deity,oath=oath,trial=title,criterion=checks.string(op.get("criterion"),"具体完成条件",300),
                   risk=checks.string(op.get("risk"),"试炼危险",300),assigned_after=context["position"],assigned_at=state["minutes"])
        c["deity"]=deity
        out.append(f"{c['name']}选择{deity}与{oath}，接受{title}。完成条件为{rec['criterion']}。")
    if mode=="restore":
        checks.require(rec.get("stage")=="trial","须已选择神祇、誓言并接受具体试炼。")
        checks.require(c.get("alignment") in dmg.ALIGNMENTS and not c["alignment"].endswith("邪恶"),"恢复前须维持非邪恶阵营。")
        checks.require(context is not None,"需核对后续实际发生的试炼结果。")
        quote=op.get("completion_quote","")
        checks.require(isinstance(quote,str) and len(quote)<=500,"试炼见证引文须为简短原话。")
        proof=witness(c,role,context,quote,rec["trial"],rec["assigned_after"])
        rec.update(stage="restored",completion=proof,restored_at=state["minutes"])
        c["subclasses"]["圣武士"]=rec["oath"]
        if c["class"]=="圣武士":c["subclass"]=rec["oath"]
        paths.refresh(c,"圣武士",{})
        out.append(f"{c['name']}完成{rec['trial']}，恢复{rec['oath']}相应等级的圣誓法术与特性。")
