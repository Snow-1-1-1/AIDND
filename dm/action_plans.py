from engine import plan_contracts
from dm import research_review
from dm import help_review
from dm import narration
from dm import planning
from engine import ability_generation
from engine import barbarian_instinct
from engine import casting
from engine import characters
from engine import checks
from engine import custody as custody_state
from engine import encounters


def combat_statblock_refs(ops, state):
    """Only setup-only plans can dispense with a redundant stat-block summary."""
    if not ops or any(op.get("op") not in {"spawn","start_combat"} for op in ops):
        return set()
    refs=set()
    for op in ops:
        if op["op"]=="spawn":
            name=op.get("monster")
            monsters=[library.resolve_monster(name)] if isinstance(name,str) else []
        else:
            monsters=[state.get("enemies",{}).get(key) for key in op.get("actors",[]) if isinstance(key,str)]
        for monster in monsters:
            if monster and (ref:=library.statblock_id(monster.get("source"))):
                refs.add(ref)
    return refs


def custody_pending(state, ctx):
    return bool(custody_state.active_pending(state, ctx.get("当前地点", ""), state.get("minutes", 0)))
from engine import oath_atonement
from engine import rules_bardic
from engine import rules_build
from engine import rules_d4
from engine import rules_divination
from engine import rules_dmg_options
from engine import rules_downtime
from engine import rules_dragonborn
from engine import rules_goodberry
from engine import rules_help
from engine import rules_minor_magic
from engine import rules_parry
from engine import rules_primal
from engine import rules_ranger
from engine import rules_recuperation
from engine import rules_spells
from engine import rules_supplies
from engine import rules_travel
from engine import spell_material_story
from engine import transactions
from adventures import hooks as adventure_hooks




from dm import check_request
import copy
from llm import deepseek
from books import handbook
from books import library
import re
from books.catalog import spell_details
from dm import text_match
from dm import worldbook
from dm import local_actions
from storage import persistence

_OWN_TURN_EXTRA_TERMS = ("等待", "等候", "等到", "等上", "小时", "分钟", "休息", "旅行", "赶路", "行军", "停留", "抄写", "搜索", "施法仪式")
_ARMOR_EXTRA_TERMS = ("等待", "等候", "等上", "赶路", "旅行", "用餐", "停留")
_PREPARE_EXTRA_TERMS = ("等待", "等候", "等上", "赶路", "旅行", "用餐", "读信", "停留")
_INTRINSIC_DURATION_TERMS = ("施法", "施放", "仪式", "长休", "短休")
_OVERNIGHT_TERMS = ("过夜", "次日", "翌日", "明天", "明早", "明晨")


def own_turn_boundary(request):
    boundary=r"(?:直到|直至|等到)(?:再次|重新|又|下一次)?轮到(?:我|主角)(?:的回合|行动)?"
    if not re.search(boundary,request):return False
    rest=re.sub(boundary,"",request)
    return not text_match.has_any(rest,_OWN_TURN_EXTRA_TERMS)


def reconcile_action_time(plan,request,now=None):
    from dm import spell_copy
    spell_copy.reconcile(plan,request)
    if any(o.get("op")=="equip" and "armor" in o for o in plan["ops"] if isinstance(o,dict)):
        for op in plan["ops"]:
            if op.get("op")=="advance":
                extra=op.get("additional_for")
                if not isinstance(extra,str) or extra not in request or not text_match.has_any(extra,_ARMOR_EXTRA_TERMS):
                    raise ValueError("穿脱甲由引擎按类别直接计时。另有独立活动时，请引用玩家的额外活动原话。")
        if all(o.get("op")=="equip" for o in plan["ops"]):plan["intrinsic_time_only"]=True
    if any(o.get("op")=="prepare" for o in plan["ops"] if isinstance(o,dict)):
        for op in plan["ops"]:
            if op.get("op")=="advance":
                extra=op.get("additional_for")
                if not isinstance(extra,str) or len(extra.strip())<3 or extra not in request or not text_match.has_any(extra,_PREPARE_EXTRA_TERMS):
                    raise ValueError("更换准备法术由引擎计时。另有独立活动时，请引用玩家安排该活动的原话。")
        if all(o.get("op") in {"rest","prepare"} for o in plan["ops"]):plan["intrinsic_time_only"]=True
    if any(o.get("op")=="recuperate" for o in plan["ops"] if isinstance(o,dict)):
        rules_recuperation.guard(plan["ops"],request)
        plan["intrinsic_time_only"]=True
    if any(o.get("op")=="downtime" for o in plan["ops"] if isinstance(o,dict)):
        rules_downtime.guard_batch(plan,request,now)
    """Casting and rests advance the rules clock inside their own operation."""
    rules_travel.reject_clock_only(plan["ops"],request)
    rules_supplies.guard_plan(plan["ops"],request)
    rules_divination.guard_plan(plan["ops"],request)
    if any(o.get("op")=="travel" for o in plan["ops"] if isinstance(o,dict)):
        rules_travel.reconcile_time(plan,request)
    included=[]
    for op in plan["ops"]:
        if not isinstance(op,dict) or op.get("when"):continue
        if op.get("op") in {"cast","revive"}:
            spell=characters.SPELL_ALIAS.get(op.get("spell"),op.get("spell"))
            timing=spell_details().get(spell,{}).get("time","")
            minutes=casting.casting_minutes(timing,op.get("ritual"))
            if minutes:included.append(minutes)
        elif op.get("op")=="rest" and op.get("kind") in {"short","long"}:
            included.append(60 if op["kind"]=="short" else 480)
    if not included:return
    matches={*included,sum(included)}
    matches.update(int(m) for m in tuple(matches) if m!=int(m))
    separate=re.search(r"(?:另[外行]?|额外|再|继续|先|然后|之后|以后|接着)[，、\s]*(?:原地)?(?:等候|等上|等待|等|停留|赶路|旅行|行军|巡逻|搜寻|搜索|抄写|练习|交谈.{0,4}(?:分钟|小时))",request)
    result=[]
    for op in plan["ops"]:
        if op.get("op")!="advance" or op.get("minutes") not in matches or op.get("when"):
            result.append(op);continue
        quote=op.get("additional_for")
        same_activity=r"(?:(?:我|也|愿意|可以|总共|为此|多|花费|用时|耗时|花|用|需要|等候?)*[\d.一二三四五六七八九十百半个]+(?:分钟|小时))|(?:.*(?:施法|施放|仪式|长休|短休|休息)(?:所需|需要|耗时|用时|共|的)?[\d.一二三四五六七八九十百半个]+(?:分钟|小时))"
        if isinstance(quote,str) and len(quote.strip())>=2 and quote.strip() in request and not re.fullmatch(same_activity,quote.strip(" 。。，")):
            result.append(op);continue
        quoted_duration=isinstance(quote,str) and quote.strip() in request and text_match.has_any(quote,_INTRINSIC_DURATION_TERMS)
        if separate and not quoted_duration:
            raise ValueError("施法或休息本身已计时。另有同样长的独立活动时，请用 advance.additional_for 引用玩家安排额外活动的原话。")
        plan["intrinsic_time_only"]=True
    plan["ops"]=result


EXPLICIT_SLOT=re.compile(r"我(?:要)?(?:使用|用|消耗)(?:一个|一枚)?(?P<rank>[1-9一二三四五六七八九])环(?P<pool>共享法术位|契约(?:法术)?位|法术位)[，,]?(?:以(?P<identity>[\u4e00-\u9fff]{1,12})的身份)?(?:对(?P<recipient>自己|我自己|目标))?施放[「《]?(?P<spell>[^」》。！？?，,]+)[」》]?[。！!]?")


def cast_identity_problem(slot,card):
    from books.catalog import SUBCLASS,spell_details
    identity=slot["identity"]
    if not identity:return None
    for job,(_,paths) in SUBCLASS.items():
        extra=[sub for sub,(owner,_) in rules_dmg_options.SUBCLASSES.items() if owner==job]
        if identity==job or any(identity==sub+job for sub in [*paths.split(),*extra]):
            if job not in card.get("spellbooks",{}) or identity not in (job,(card.get("subclasses",{}).get(job) or "")+job):
                return f"你的角色卡没有「{identity}」这一施法来源。请从角色卡已有的来源中选择。"
            spell=characters.SPELL_ALIAS.get(slot["spell"],slot["spell"])
            if spell not in spell_details():return None
            try:
                rules_build.spell_context(card,{"spell_class":job},spell)
            except ValueError as exc:
                alternatives=[]
                for other in card["spellbooks"]:
                    if other==job:continue
                    try:rules_build.spell_context(card,{"spell_class":other},spell)
                    except ValueError:continue
                    alternatives.append(other)
                hint="你的"+"、".join(alternatives)+"清单可提供这个法术。要改用哪个来源，由你决定。" if alternatives else ""
                return f"按{job}清单施放「{spell}」时，{exc}。"+hint
            return None


def cast_identity_followup(text,recent,card):
    choice=re.fullmatch(r"(?:那就|那我|我)?(?:改用|用|选)([\u4e00-\u9fff]{1,12})[。！!]?",text.strip())
    if not choice or len(recent)<2 or choice[1] not in card.get("spellbooks",{}):return text
    previous=recent[-2]["text"].strip()
    slot=EXPLICIT_SLOT.fullmatch(previous)
    if not slot or not slot["identity"]:return text
    reason=cast_identity_problem(slot,card)
    if not reason or reason!=recent[-1]["text"]:return text
    return previous[:slot.start("identity")]+choice[1]+previous[slot.end("identity"):]


def apply_plan(ctx, state, sources, *, world=None):
    from engine import rules_stonecunning
    from engine import ability_sources
    from engine import rules_contests
    from engine import rules_group_checks
    rules_stonecunning.guide(ctx,state,sources)
    feedback = ""
    missing_checks=0
    research=rules_downtime.research
    request=ctx.get("输入","")
    if "震慑拳" in request:ability_sources.supply(ctx,sources,["phb:r79-54","phb:r78-541","phb:r78-76","phb:r292-295"])
    if "冥想" in request and any("气" in card.get("resources",{}) for card in state["party"].values()):
        ability_sources.supply(ctx,sources,["phb:r78-541"])
    if "坚强防御" in request:
        ability_sources.supply(ctx,sources,["phb:r78-856","phb:r192-1526"])
    if "疾风连击" in request:
        ability_sources.supply(ctx,sources,["phb:r78-791"])
    simple_dodge=state.get("combat",{}).get("active") and re.fullmatch(
        r"我?(?:留在原地|原地)?(?:用(?:一个)?动作|执行)?(?:闪避|回避)(?:动作)?"
        r"(?:[，,]等对方先露出破绽)?(?:[，,。]先?(?:别|不)结束(?:我的|本次|本)?回合)?[。！!]?",request.strip())
    if simple_dodge:
        dodge_ref="phb:r192-1526"
        ability_sources.supply(ctx,sources,[dodge_ref])
        dodge_proof=rules_primal.evidence(dodge_ref)
    if "冲锋手" in request:
        ability_sources.supply(ctx,sources,["phb:r165-1279","phb:r192-1314","phb:r195-1911"])
    if "休憩曲" in request:
        ability_sources.supply(ctx,sources,["phb:r54-88","phb:r186-1215"])
        ctx["休憩曲结算"]="在短休期间实际演奏或以话语施展休憩曲，需要在 rest 操作写 song_of_rest 为表演者 id。即便选择稍后再花生命骰，也要登记演奏。"
    commission=adventure_hooks.for_campaign(state).preparing_commission(state,world,request)
    if commission:
        ability_sources.supply(ctx,sources,[rules_travel.PACE,rules_travel.MARCH])
        ctx["当前护送委托"]="玩家在已经见证的交车地点，车仍在这里。实际要求驾送时，travel 的车辆填货车，目的地为凡达林。依玩家对步调、时长和沿途事务的选择行进。"
    ability_sources.supply(ctx,sources,ability_sources.anticipated(request))
    if ability_sources.ESCAPE.fullmatch(request.strip()) and (ref:=rules_contests.monster_escape_source(state)):
        ability_sources.supply(ctx,sources,[ref])
    if research.undertaking(request) and research.seeking_access(ctx) and check_request.intent(request)!="current":
        return {"ops":[],"seeking_research":True,"guidance":"玩家在寻找真实调查途径。演出本次寻找或申请会遇见谁、是否开放、需哪些实际条件，给玩家决定接下来怎么办。尚未取得的资料内容和调查发现仍未知。"},state,[],[]
    from engine.rules_images import ImpossibleImage
    prior_block=None
    errors=0
    lookups=0
    last_error=""
    while errors<4:
        source_count=len(sources)
        try:
            if ctx.get("本轮约定比赛") and not feedback:
                plan={"ops":[{**ctx["本轮约定比赛"],"op":"wager","actor":"hero"}]}
            elif simple_dodge and not feedback:
                plan={"ops":[{"op":"use","name":"回避"}],"stationary_dodge":True,"evidence":[dodge_proof],
                      "verified":[dodge_proof],"citations":[dodge_ref]}
            else:
                plan = (not feedback and rules_contests.escape_plan(request,state,sources)) or planning.plan_ops(ctx,feedback)
            plan["ops"]=[checks.normalize_op(state,o) if isinstance(o,dict) else o for o in plan["ops"]]
            for op in plan["ops"]:
                if isinstance(op,dict) and op.get("op")=="wager":
                    name=checks.string(op.get("opponent"),"对手名称",60)
                    prior=(world or {}).get("people",{}).get(name,{}).get("interest")
                    worldbook.interest_step(prior,{"profile":op.get("profile"),"impact":"中性"})
                    if op.get("place"):checks.string(op["place"],"比赛地点",100)
            casts=[op for op in plan.get("ops",[]) if isinstance(op,dict) and op.get("op")=="cast"]
            if casts and (explicit:=EXPLICIT_SLOT.fullmatch(request.strip())):
                from books.catalog import spell_details
                name=characters.SPELL_ALIAS.get(explicit["spell"],explicit["spell"])
                if name in spell_details():
                    if len(casts)!=1 or characters.SPELL_ALIAS.get(casts[0].get("spell"),casts[0].get("spell"))!=name:
                        raise ValueError(f"玩家只要求施放一次{name}。请修正施法名称或次数，然后按实际可用法术位结算。")
                    cast=casts[0]
                    card=state["party"]["hero"]
                    for job in card.get("spellbooks",{}):
                        subclass=card.get("subclasses",{}).get(job) or ""
                        if explicit["identity"] in (job,subclass+job):
                            cast["spell_class"]=job
                            cast.pop("innate",None)
                            break
                    if cast.get("actor","hero")!="hero":
                        raise ValueError("玩家明确由主角施法，施法者须为 hero。")
                    if explicit["recipient"] in ("自己","我自己"):
                        if cast.get("target","hero")!="hero" or any(t!="hero" for t in (cast.get("targets") or [])):
                            raise ValueError("玩家明确对自己施放，受术目标须为 hero。")
                        cast.setdefault("target","hero")
                    from engine.trade import _number
                    casts[0]["rank"]=_number(explicit["rank"])
                    if explicit["pool"]!="法术位":casts[0]["pact"]=explicit["pool"].startswith("契约")
            if text_match.has_any(request,_OVERNIGHT_TERMS):
                for op in plan["ops"]:
                    if op.get("op")=="rest" and op.get("kind")=="long":op["overnight"]=True
            if not plan.get("need") and not plan["ops"]:
                from dm import spell_case
                refusal=spell_case.empty_cast(ctx,state)
                if refusal:return refusal,state,[],[]
            if not plan.get("need"):
                plan_contracts.validate(plan["ops"],ctx.get("operation_choices"),exploring=not state.get("combat",{}).get("active"))
            if commission and not plan.get("need") and adventure_hooks.for_campaign(state).planned_departure(state,plan.get("ops",[]),ctx):
                moved=copy.deepcopy(state)
                departure=local_actions.road_checkpoint("resume",moved,world)
                for hit in departure["sources"]:
                    if all(row["id"]!=hit["id"] for row in sources):sources.append(hit)
                return departure["plan"],moved,departure["outcomes"],departure["rolls"]
            rules_ranger.level_intent(state,plan.get("ops",[]),request)
            research_action=rules_downtime.research.undertaking(ctx.get("输入",""))
            has_research=any(o.get("op")=="downtime" and o.get("mode")=="research" for o in plan.get("ops",[]) if isinstance(o,dict))
            if research_action and not has_research and not plan.get("need"):
                if feedback and not plan.get("ops"):
                    return {"ops":[],"unrolled":"这次调查尚未开始。可以先确认能够查阅的材料或愿意受访的人，再决定投入的时间。"},state,[],[]
                raise ValueError("玩家正在安排休整期深入调查。使用 downtime/research；确实没有可核实的渠道时先说明前提，不给出调查结论。")
            if stop:=check_request.validate_plan(ctx,state,plan):return stop,state,[],[]
            rules_contests.require_plan(request,plan.get("ops",[]),state)
            rules_group_checks.require_plan(request,plan.get("ops",[]),state)
            rules_help.require_plan(request,plan.get("ops",[]),in_combat=state["combat"].get("active"))
            from dm import scene_position
            if scene_position.route_study(request) and any(o.get("op") in {"move","travel"} for o in plan.get("ops",[])):
                raise ValueError("玩家只安排了勘察路线。先结算勘察，等待玩家明确决定后再走这段路。")
            from engine import knowledge_domain
            tool=knowledge_domain.checking_tool(request,state)
            hero_checks=[o for o in plan.get("ops",[]) if o.get("op")=="check" and o.get("actor","hero")=="hero" and not o.get("save")]
            if tool and len(hero_checks)==1 and not hero_checks[0].get("tool"):
                raise ValueError(f"这次检定明确使用{tool}，请在 check.tool 传入其名称，由角色卡核对实际熟练项。")
            rules_bardic.honor_choice(state,ctx.get("输入",""),plan)
            for generated_only in ("recap","declined_spell"):plan.pop(generated_only,None)
            reconcile_action_time(plan,ctx.get("输入",""),state.get("minutes",0))
            turn_ops={o.get("op") for o in plan["ops"] if isinstance(o,dict) and isinstance(o.get("op"),str)}
            if (state.get("combat",{}).get("active") and "turn" in turn_ops and own_turn_boundary(ctx.get("输入",""))
                    and turn_ops<={"turn","attack","cast","move","stand","use","feature","resource","equip","advance","end_concentration","check","scene_object","tactic"}):
                if any(o.get("op")=="advance" for o in plan["ops"]):
                    raise ValueError("交还本回合后仅处理先攻顺序。轮次自带时钟，请删除重复的 advance。")
                plan["intrinsic_time_only"]=True
            skill_ops=[]
            for operation in plan["ops"]:
                if not isinstance(operation,dict):continue
                chosen=operation.get("action_op",{}) if operation.get("op")=="bardic" and operation.get("mode")=="preview" else operation
                if isinstance(chosen,dict) and chosen.get("op") in ("check","contest","group_check","group_join"):skill_ops.append(rules_group_checks.source_op(state,chosen))
            if skill_ops:
                additional=ability_sources.read_for_plan(ctx,sources,skill_ops)
                if additional and ctx.get("先查书"):
                    raise ValueError("已按本次选择的检定读到原条文 "+", ".join(additional)+"；结合这些原文重新裁定。")
            pure_turn = plan["ops"] == [{"op": "turn"}]
            if not pure_turn and (ctx.get("先查书") or skill_ops or any(isinstance(o,dict) and o.get("op") in {"feature","resource","bardic","beast","downtime","recuperate","scribe","prepare"} for o in plan["ops"])):
                queries=plan.get("need",[])
                if queries and isinstance(queries,list):
                    known={h["id"] for h in sources}
                    count_before=len(known)
                    for term in queries[:4]:
                        if not isinstance(term,str): continue
                        for hit in handbook.lookup(term,handbook.PUBLIC_BOOKS,3):
                            if hit["id"] not in known:
                                sources.append(hit);known.add(hit["id"])
                                ctx["资料摘录"].append(handbook.focus(hit,term))
                    if len(known)>count_before:
                        raise ValueError("已补查条目；根据补充证据裁定，如依据仍然不足请解释还缺什么。")
                    if not plan.get("evidence") and plan["ops"]:
                        raise ValueError("本次查找已完成，请引用现有来源；证据仍不足时说明所缺事实并暂停操作。")
                evidence=plan.get("evidence",[])
                if ("冲锋手" in request and any(o.get("op")=="feature" and o.get("name")=="冲锋手" for o in plan["ops"])
                    and all(o.get("op")=="move" or (o.get("op"),o.get("name")) in
                            {("feature","冲锋手"),("use","疾走")} for o in plan["ops"])):
                    evidence=[{"id":ref,"quote":library.read(ref)["text"].split("\n",2)[2]}
                              for ref in ("phb:r165-1279","phb:r195-1911")]
                    if any(o.get("op")=="use" for o in plan["ops"]):
                        evidence.append({"id":"phb:r192-1314","quote":"执行疾走动作时，你可以在本回合里获得额外的移动力。"})
                proof=handbook.proof(evidence,ctx["资料摘录"], optional_statblocks=combat_statblock_refs(plan["ops"],state))
                for op in skill_ops:
                    for cite in ability_sources.proof(op,ctx["资料摘录"],private=True):
                        if op["op"]=="group_check" and cite["id"]==rules_group_checks.SOURCE:
                            proof=[p for p in proof if p["id"]!=cite["id"]]
                        if not any(e["id"]==cite["id"] for e in proof):proof.append(cite)
                for entry in rules_ranger.pace_proof(plan["ops"],request,sources):
                    if entry not in proof:proof.append(entry)
                for op in plan["ops"]:
                    if isinstance(op,dict) and op.get("op")=="prepare":
                        entry=rules_build.preparation_source(state["party"].get(op.get("actor","hero"),{}),op)
                        if entry:
                            hit,cite=entry
                            if cite not in proof:proof.append(cite)
                            if not any(h["id"]==hit["id"] for h in sources):sources.append(hit)
                    if isinstance(op,dict) and op.get("op")=="scribe":
                        from dm import spell_copy
                        for entry in spell_copy.proof(op,state["party"].get(op.get("actor","hero"),{})):
                            if not any(p["id"]==entry["id"] and p["quote"]==entry["quote"] for p in proof):proof.append(entry)
                            if not any(h["id"]==entry["id"] for h in sources):sources.append(library.read(entry["id"]))
                if any(o.get("op")=="bardic" for o in plan["ops"]) and not any(e["id"]==rules_bardic.SOURCE for e in proof):
                    h,e=rules_bardic.use_evidence()
                    proof.append(e)
                    if not any(v["id"]==h["id"] for v in sources):sources.append(h)
                cited_ids={e["id"] for e in proof}
                plan["verified"]=[e for e in proof if e["id"].partition(":")[0] in {"phb","dmg",*library.OPTIONAL}]
                cast_refs=[]
                for index,op in enumerate(plan["ops"]):
                    if isinstance(op,dict) and op.get("op") in {"feature","resource","inspiration","wild_shape","bardic","beast"}:
                        from dm import feature_rules
                        needed=feature_rules.wanted(state,op)
                        if needed and not any(h["id"] in cited_ids for h in needed):
                            for h in needed:
                                if h["id"] not in {s["id"] for s in sources}:
                                    sources.append(h);ctx["资料摘录"].append(handbook.focus(h,ctx["输入"]))
                            raise ValueError("请引用本角色实际拥有的能力及使用条件："+ "、".join(h["id"] for h in needed))
                    if not isinstance(op,dict) or op.get("op")!="cast":continue
                    spell=op.get("spell","")
                    same=handbook.spell_references(spell,1) if isinstance(spell,str) else []
                    if same and same[0]["id"] not in cited_ids:
                        ref=same[0]
                        if ref["id"] not in {h["id"] for h in sources}:
                            sources.append(ref);ctx["资料摘录"].append(handbook.focus(ref,ctx["输入"]))
                        raise ValueError(f"请先依据 {ref['id']} 的{spell}条文，引用本次生效的条件")
                    if spell=="祈愿术" and isinstance(op.get("duplicate_spell"),str):
                        spell=op["duplicate_spell"]
                        same=handbook.spell_references(spell,1)
                        if same and same[0]["id"] not in cited_ids:
                            if same[0]["id"] not in {h["id"] for h in sources}:
                                sources.append(same[0]);ctx["资料摘录"].append(handbook.focus(same[0],ctx["输入"]))
                            raise ValueError("请同时引用复制法术条文 "+same[0]["id"])
                    if same:
                        cast_refs.append((spell,same[0]))
                        for binding in plan["ops"][index+1:]:
                            if isinstance(binding,dict) and binding.get("op")=="cast":break
                            if (isinstance(binding,dict) and binding.get("op")=="book_binding" and binding.get("source")==same[0]["id"]
                                    and binding.get("mode")!="end" and "专注" in spell_details().get(spell,{}).get("duration","")):
                                binding.update(actor=op.get("actor","hero"),concentration_spell=spell)
                already_planned={id(o) for o in plan["ops"]}
                if cast_refs:
                    from dm import spell_case
                    try:
                        spell_case.adjudicate(ctx,plan,cast_refs)
                    except spell_case.Unavailable as exc:
                        if sum(o.get("op")=="cast" for o in plan["ops"])!=1 or any(o.get("op") not in {"cast","equip"} and
                                (o.get("op") not in {"book_binding","effect","ruling"} or o.get("source")!=exc.source["id"]) for o in plan["ops"]):
                            raise
                        return {"ops":[],"verified":[exc.source],"citations":[exc.source["id"]],"declined_spell":str(exc)},state,[],[]
                from dm import feature_case
                reviewed_features=feature_case.adjudicate(ctx,state,plan)
                native={"cast","create","level","multiclass","attack","check","contest","rest","ruling","effect","resource","equip","death_save","prepare","trade","revive","book_table","book_progress","attune","unattune","charges","feature","scribe"}
                if any(o.get("op") in native|{"group_check","group_join"} for o in plan["ops"]) and not proof:
                    raise ValueError("这次规则动作必须附能核对的原文，请用need补查或填写evidence。")
                plan["citations"]=[e["id"] for e in proof]
                for action_index,op in enumerate(plan["ops"]):
                    if op.get("op")=="berry" and rules_goodberry.REF not in cited_ids:
                        raise ValueError("取用有效神莓请先引用该术的实际条文 "+rules_goodberry.REF)
                    if op.get("op")=="arcane_observe":
                        actor=op.get("actor","hero")
                        spell=next((cast["spell"] for cast in reversed(plan["ops"][:action_index]) if cast.get("op")=="cast" and cast.get("actor","hero")==actor and cast.get("spell") in rules_divination.SENSE),None) or (rules_divination.current(state,actor) if actor in state["party"] else None)
                        if spell and rules_divination.REF[spell] not in cited_ids:raise ValueError("请引用当前侦测的实际法术条文 "+rules_divination.REF[spell])
                    if op.get("op")=="provisions":
                        needed=rules_supplies.needed_source(op)
                        if needed not in cited_ids:raise ValueError("请引用本次补给涉及的条文 "+needed)
                    if op.get("op")=="recuperate" and rules_recuperation.SOURCE not in cited_ids:
                        raise ValueError("请引用休养所用的玩家手册第187页原文 "+rules_recuperation.SOURCE)
                    if op.get("op")=="downtime":
                        needed=rules_downtime.required(op)
                        if needed not in cited_ids:raise ValueError("请引用实际休整活动原文 "+needed)
                    if op.get("op")=="travel":
                        if op.get("forage") and rules_supplies.YIELD not in cited_ids:raise ValueError("请引用本地觅食难度和产量表 "+rules_supplies.YIELD)
                        travel_source=rules_travel.TRACK if op.get("mode") in {"track","retrack"} else rules_travel.PACE
                        if travel_source not in plan["citations"]:raise ValueError("请引用本次行程采用的实际规则表 "+travel_source)
                if any(o.get("op")=="oath_atone" for o in plan["ops"]) and oath_atonement.SOURCE not in plan["citations"]:
                    raise ValueError("赎罪事务须引用《城主指南》破誓者的救赎原文。")
                bespoke=[o for o in plan["ops"] if id(o) in already_planned and id(o) not in reviewed_features and o.get("op") in {"ruling","effect","book_progress","book_binding","book_option","attune","charges","wear_magic"}]
                if bespoke:
                    if any(o.get("source") not in plan["citations"] for o in bespoke):
                        raise ValueError("每个特殊裁定均须引用相应原文")
                    verdict=deepseek.ask("""根据证据、队伍能力与场景，核验拟执行的特殊规则操作。检查实体有能力、耗费正确且数值骰式/门槛/持续时间和前提确实成立，分清规则与当桌裁量。只返回JSON {"ok":true} 或 {"ok":false,"issue":"需要补查或修订之处"}。""",
                        {"玩家":ctx["输入"],"行动":bespoke,"证据":proof,"据以裁定的全文":[h["text"][:5000] for h in sources if h["id"] in {o.get("source") for o in bespoke if isinstance(o.get("source"),str)}],"队伍":ctx["权威角色与战局"]["party"]},
                        temperature=0,stage="特殊条文核验",max_tokens=380)
                    if verdict.get("ok") is not True:raise ValueError(str(verdict.get("issue","规则依据不足")))
            from engine import protocols
            combat_needed = "combat" in ctx.get("protocol_intents",()) or protocols.is_hostile_declaration(request,ctx.get("operation_choices"))
            if not state.get("combat",{}).get("active") and combat_needed and not any(o.get("op")=="start_combat" for o in plan["ops"]):
                hostile=any(op.get("op")=="attack" or rules_spells.hostile_cast(op) for op in plan["ops"])
                omitted=(not plan["ops"] and not plan.get("unrolled") and not plan.get("declined_spell")
                         and narration.mechanical_request(request))
                if hostile or omitted:
                    raise ValueError("交火先实体化现场敌人并提交 start_combat；先攻决出后才能结算攻击或施法。")
            if not plan["ops"] and ctx.get("travel_push_on")=="push" and ctx.get("行军满八小时待确认"):
                raise ValueError("玩家已在每日八小时满额停步后确认继续赶路（travel_push_on=push）。请直接提交 travel(..., push_on:true) 推进本段强行军（未指定时长可先推进 hours:1），不要空动作再次询问。")
            if not plan["ops"] and (narration.mechanical_request(ctx["输入"]) or "custody" in ctx.get("protocol_intents",()) or custody_pending(state,ctx)):
                omitted = planning.audit_empty_plan(ctx,plan)
                if omitted:
                    raise ValueError(omitted)
            new_state = copy.deepcopy(state)
            new_state["scene_location"]=ctx.get("当前地点",state.get("scene_location",""))
            research_review.review(ctx,state,sources,plan["ops"])
            adventure_hooks.for_campaign(state).guard_plan(new_state,plan["ops"],ctx)
            start_index = len(new_state.get("rolls",[]))
            observation=[]
            if spec:=plan.get("concealed"):
                key,threat=encounters.open_threat(new_state,spec)
                decision=narration.observe_intent(request,{key:threat})
                method=decision.get("method") if decision.get("key")==key else None
                if method not in ("perceive","insight","investigate","physical"):method="passive"
                clue=encounters.notice_concealed(new_state,threat,method,observation)
                plan["observed_scene"]=threat["surface"]+(" "+clue if clue else "")
                if method=="physical":plan["observed_scene"]+=" "+threat["consequence"]
                for op in plan["ops"]:
                    if op.get("op")=="start_combat" and "hero" in op.get("actors",[]):
                        others=[k for k in op.get("surprised",[]) if k!="hero"]
                        op["surprised"]=others if clue else [*others,"hero"]
            witnesses=None
            if any(o.get("op")=="oath_atone" for o in plan["ops"]):
                with persistence.connection() as db:
                    _,saved_world=persistence.game(db)
                    witnesses=oath_atonement.record_context(db,saved_world,state,plan["ops"])
            if not state.get("combat",{}).get("active") and any(o.get("op")=="start_combat" for o in plan.get("ops",[])):
                from dm import spell_case
                if blocked := spell_case.hero_cast_block(state, request):
                    prior_g = str(plan.get("guidance") or "").strip()
                    note = f"注意：{blocked[1]} 本轮先开战定先攻，严禁假装玩家正准备施放「{blocked[0]}」或询问其落点/目标，请直接点明该法术眼下施放不出来并让玩家改选别的应对。"
                    plan["guidance"] = (prior_g + " " + note).strip()
            with spell_material_story.record(request) as material_uses:
                public=transactions.apply(new_state,plan["ops"],sources,user_request=rules_dmg_options.request_with_confirmation(ctx),
                               oath_witnesses=witnesses,travel_context={**rules_travel.context(ctx),"weather_reports":rules_minor_magic.weather_reports(ctx.get("世界档案",[]),ctx.get("当前地点",""),ctx.get("当前主角视角编号")),"thought_people":ctx.get("主线与人物",{}).get("相关人物档案",{}),
                               "breath_scene":rules_dragonborn.local_scene(ctx.get("近期对话",[]),ctx.get("当前地点","")),
                               "message_witnesses":ctx.get("传讯的本人见证",{}),"group_witnesses":ctx.get("团体行动的在场见证",[]),"hide_witnesses":ctx.get("身边遮蔽见闻",[]),"jump_observations":ctx.get("跳跃的现场见闻",[]),
                               "help_decisions":help_review.review(new_state,plan["ops"],ctx)})
            plan.pop(spell_material_story.FIELD,None)
            public[:0]=observation
            if material_uses:plan[spell_material_story.FIELD]=material_uses
            rows=new_state.get("rolls",[])[start_index:]
            from dm import player_languages
            player_languages.cite_mark(rows,public,plan,sources)
            rules_help.cite(plan["ops"],rows,plan,sources)
            ability_generation.cite_actions(plan,new_state,sources)
            champion=any(op.get("op")=="level" and
                         rules_primal.barbarian_level(state["party"].get(op.get("actor","hero"),{}))==19 and
                         rules_primal.barbarian_level(new_state["party"].get(op.get("actor","hero"),{}))==20
                         for op in plan["ops"])
            for sid in dict.fromkeys(([rules_primal.CHAMPION] if champion else [])+
                                     [rules_primal.MIGHT for row in rows if row.get("indomitable") and not row.get("hidden")]):
                if not any(hit["id"]==sid for hit in sources):sources.append(library.read(sid))
                if sid not in plan.setdefault("citations",[]):plan["citations"].append(sid)
                if not any(ref["id"]==sid for ref in plan.setdefault("verified",[])):plan["verified"].append(rules_primal.evidence(sid))
            ability_sources.public_receipts(plan,plan["ops"],skill_ops,ctx["资料摘录"])
            rules_stonecunning.cite_public(rows,plan,sources)
            barbarian_instinct.cite(rows,plan,sources)
            from engine import rules_barbarian_attack as critical_rules
            for sid in dict.fromkeys(row.get("reckless_source") or row["source"] for row in rows if (row.get("feature_dice") or row.get("reckless_source")) and not row.get("hidden")):
                hit,proof=critical_rules.evidence(sid)
                if not any(h["id"]==sid for h in sources):sources.append(hit)
                if sid not in plan.setdefault("citations",[]):plan["citations"].append(sid)
                if not any(ref["id"]==sid for ref in plan.setdefault("verified",[])):plan["verified"].append(proof)
            rules_d4.cite(rows,plan,sources,new_state.get("spell_die_pending"))
            knowledge_checks={r["knowledge_proficiency"] for r in rows if r.get("knowledge_proficiency") and not r.get("hidden")}
            if knowledge_checks:
                refs=[knowledge_domain.AGES_REF,knowledge_domain.PROF_REF]
                if "tool" in knowledge_checks:refs.append(knowledge_domain.TOOL_REF)
                for roll in rows:
                    if not roll.get("knowledge_proficiency") or roll.get("hidden"):continue
                    if vehicle:=roll.get("vehicle_source"):refs.append(vehicle)
                    if roll.get("check_reason")=="急救":refs.append("phb:r197-1625")
                for hit,cite in knowledge_domain.evidence(*dict.fromkeys(refs)):
                    if not any(h["id"]==hit["id"] for h in sources):sources.append(hit)
                    if cite["id"] not in plan.setdefault("citations",[]):plan["citations"].append(cite["id"])
                    if not any(c["id"]==cite["id"] for c in plan.setdefault("verified",[])):plan["verified"].append(cite)
            if not rules_parry.pending_type(new_state) and not any(new_state.get(key) for key in ("bardic_pending","precision_pending","spell_die_pending")):
                if results:=check_request.receipts(ctx,state,plan["ops"],rows):plan["requested_check_results"]=results
            if has_research and all(o.get("op")=="downtime" and o.get("mode")=="research" for o in plan["ops"]):
                plan["risk"]=""
            return plan, new_state, public, rows
        except checks.ActionUnavailable as exc:
            card=state["party"].get(exc.actor,{})
            if exc.final:return {"ops":[],"unrolled":str(exc)+"。"},state,[],[]
            labels=[card.get("name"),{"hero":"主角","companion":"同伴"}.get(exc.actor)]
            labels.extend(o.get("spell") for o in plan["ops"] if o.get("actor","hero")==exc.actor)
            block=(exc.actor,str(exc))
            if exc.actor=="hero" and not any(c.get("name") in request for k,c in state["party"].items() if k!="hero" and c.get("name")):
                budget=state.get("combat",{}).get("budgets",{}).get(exc.actor,{})
                if budget:
                    extras=[]
                    from engine import scene_coordinates as geo
                    if budget.get("feet",0)>0:extras.append(f"再移动最多 {geo.format_feet(budget['feet'])} 尺")
                    if budget.get("bonus",0)>0:extras.append("用一次快速附赠行动")
                    extra_txt=("还可以"+"、".join(extras)+"，或者") if extras else "可以"
                    hint=f" 你{extra_txt}直接说「过」「就这样」或「结束回合」让下一位行动。"
                else:
                    hint=""
                return {"ops":[],"unrolled":f"{card.get('name','主角')}本回合的主要行动已经用过，这次没能再出手。"+hint},state,[],[]
            if block==prior_block and any(label and label in request for label in labels):
                return {"ops":[],"unrolled":f"{card.get('name',exc.actor)}：{exc}。本次行动未执行。"},state,[],[]
            prior_block=block
            last_error=str(exc).strip()
            errors+=1
            feedback=f"上一批动作全部未执行。{exc}。请核对行动者、回合与剩余资源。"
        except (ImpossibleImage,encounters.WagerUnavailable) as exc:
            return {"ops":[],"unrolled":str(exc)},state,[],[]
        except check_request.MissingCheck as exc:
            last_error=str(exc).strip()
            errors+=1
            missing_checks+=1
            if missing_checks>=2:return check_request.paused(),state,[],[]
            feedback=str(exc)
        except (KeyError, TypeError, ValueError) as exc:
            if "每24小时可受益于一次长休" in str(exc):
                return {
                    "ops": [],
                    "unrolled": "你距上次长休还没满 24 小时，眼下不能再次享受长休恢复。你可以先原地短休一小时喘口气、就地扎营过夜等到明早再长休，或者继续赶路——你打算怎么安排？",
                    "reply_options": ["先短休一小时", "就地扎营过夜到明早", "继续赶路"],
                }, state, [], []
            if "尚未准备法术" in str(exc):
                from dm import spell_case
                hero_cast = next((o.get("spell") for o in locals().get("plan",{}).get("ops",[]) if isinstance(o,dict) and o.get("op")=="cast" and o.get("actor","hero")=="hero"), None)
                if blocked := spell_case.hero_cast_block(state, request, spell_name=hero_cast):
                    return {"ops":[],"unrolled":blocked[1]},state,[],[]
            if isinstance(exc,rules_travel.VehicleUnavailable) and (note:=adventure_hooks.for_campaign(state).vehicle_unavailable_reply(state,world,ctx)):
                return {"ops":[],"unrolled":note},state,[],[]
            last_error=str(exc).strip()
            supplied = []
            if lookups < 4 and isinstance(exc, ValueError):
                refs = re.findall(r"(?<![A-Za-z0-9_])(?:phb|dmg):r[0-9]+-[0-9]+(?![A-Za-z0-9_])", str(exc))
                if refs:
                    supplied = ability_sources.supply(ctx, sources, refs)
            if (supplied or len(sources)>source_count) and lookups<4:
                lookups+=1
            else:
                errors+=1
            feedback = "上一批动作全部未执行。请修正：" + str(exc)[:600] + " 上一批：" + persistence.dump(locals().get("plan",{}))[:2200]
            if supplied:
                feedback += " 已补入资料摘录：" + "、".join(supplied) + "。请直接阅读并引用。"
            if errors==3:
                feedback += "\n【最终修正提示】这是最后一次修正机会。若专用操作（如 help、工具检定或特殊裁定）前提不成立，切勿重复相同报错路径；请改用合法的普通属性检定（不带不成立的 tool/help 字段），或返回空 ops 并在 guidance 中说明缺失前提，由地下城主向玩家自然确认。"
    combat_now = state.get("combat") or {}
    if (combat_now.get("active") and combat_now.get("order")
            and combat_now["order"][combat_now.get("index", 0)] == "hero"
            and combat_now.get("budgets", {}).get("hero", {}).get("action", 0) <= 0):
        return {
            "ops": [],
            "unrolled": "你本回合的主要行动已经用过了，刚才没完全听清你接下来要做什么——你是想直接结束自己的回合、轮到对方行动吗？",
            "reply_options": ["结束回合", "先看看局势"],
        }, state, [], []
    reason = re.sub(r"\s+", " ", last_error).strip()[:120]
    if reason and re.search(r"-10000|positions\[|coords|kind 须为|size 须为|ops 需要|Traceback|NoneType|TypeError|KeyError|AttributeError|unhashable|JSON|\{'op':|cast\.targets|object\.holder|位移需要有效战场位置|角色编号不存在|没有此豁免动作|引用未逐字匹配", reason):
        reason = "刚才对你的行动意图或现场目标未能对齐"
    detail = f"（{reason}）" if reason else ""
    raise deepseek.ModelError(f"本轮动作未通过规则校验{detail}。请补充说明具体做法或换种说法再试一次。")
