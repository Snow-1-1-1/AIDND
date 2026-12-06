"""PHB 187. Information has a source, an accessible lead and an actual cost."""
from engine import rules_effects
from engine import checks as checks_module
from books import catalog as rules_catalog
from engine import rules_conditions
import re
from uuid import uuid4



SOURCE="phb:p187-s5:1"
INTEREST=re.compile(r"深入调[查研]|休整.{0,12}(?:研究|调查)|调查进度|研究进度|研究经费|调查开销|研究课题|(?:继续|接着|开始)研究|(?:小时|天|日|分钟).{0,10}(?:翻阅|查阅|整理档案|研究|考证)|(?:翻阅|查阅).{0,10}(?:卷宗|古籍|档案)|(?:图书馆|档案馆|档案室|旧书库|卷宗|酒馆).{0,35}(?:查阅|考证|研究|查证|调查|查档|打听)|(?:查档|查证|考证).{0,30}(?:天|小时|档案|账本)")
SCHEMA="""深入调查用 downtime 的 mode=research。玩家真的开始研究才计时，与导师训练分开。
第一次传 topic（只取课题名称的连续原话）、access（当前地点已经开放的资料渠道编号）。仅在单日花几小时时给 hours 或 minutes 并省略 days。跨日工作用正整数 days 及每天的 hours。
新课题再给 design={days_required:主持确定的总日数, finding:{source,quote} 或 null, checks:[{day,skill,dc}],items:需要实际持有的物品名列表}。
finding 是玩家最终能够通过这个途径查获的一条事实。source 为本轮检索的 campaign 条目 ID，或已存幕后秘密的“秘密：主题”；后者的 quote 只选 evidence 数组里的一条可观察痕迹。只用证据中完整可发现的原话。
普通书架不能查到敌人眼下的位置，研究不存在或本渠道无从找到的事可填 finding:null。额外要求的特定书卷、地名、人物必须已取得或留待玩家探索。
checks 可为空，或依方法在第0天（开始前）至所需天数安排技能检定。一次失败会暂停。后续沿用 project 或原课题名，不重写天数和结论。
若玩家换一种实际方法重试，resume_access 逐字引用新获得的公开渠道，topic/project 仍指原项目。每完整日100铜币，与生活开销分列。过程、内部结论与检定都让引擎结算。"""
ACCESS=re.compile(r"档案|卷宗|古籍|古书|账簿|账本|抄本|旧报|登记册|记录簿|图书|书库|名册|笔记|图谱|手稿|资料|藏书|书架|港务簿|拓本|借阅|抄录|酒钱|打听|愿意.{0,10}(?:谈|讲|协助|受访)|可以.{0,9}(?:问|访问|访谈)")
DENIED=re.compile(r"禁止|(?:尚未|不再|不对外)开放|(?:尚未|没有)获准|不再外借|撤回许可|拒绝.{0,8}(?:查|交谈|借|让)|不(?:准|许|能|肯|可).{0,5}(?:查|借|看|翻|谈)|上了锁|紧锁|除非|若要|得先|未经许可")


def undertaking(text):
    return bool(INTEREST.search(text) and re.search(r"投入|花.{0,8}(?:天|日|小时|分钟)|(?:先|今天|明天|现在|继续|接着|开始).{0,16}(?:查阅|查档|深入调查|考证|研究)|(?:查阅|考证|研究|调查).{0,12}(?:小时|分钟|整天|一天)",text)
                and not re.search(r"只问|先问|想问|只想问|规则|需要几天|要花多久|多少钱|现在不|暂不|暂时不|不开始|暂停|不开工|假如",text))


def seeking_access(ctx):
    text=ctx.get("输入","")
    if re.search(r"施法|施放|施展|攻击|战斗|掷骰|检定|付款|买下|先付|行军|骑马|赶路|出城|然后|随后",text):return False
    nearby=ctx.get("当前地点","")+" ".join(ctx.get("当前地点已亲历的资料",[]))
    if not re.search(r"图书|档案|酒馆|登记处|藏书|书库",nearby):return False
    seek=re.search(r"(?:去|到|进|在|向).{0,18}(?:图书馆|档案馆|档案室|图书室|酒馆|登记处|管理员|档案员|登记员).{0,20}(?:申请|借阅|询问|打听|借|寻访|求见|请教|找人)|(?:找|寻访|请教|求见).{0,12}(?:知情人|档案员|管理员|证人)",text)
    witnesses=context(ctx)
    if not seek:return False
    for label in channels(witnesses):
        try:
            _access(label,witnesses)
            return False
        except ValueError:continue
    return True


def context(ctx):
    place=ctx.get("当前地点","")
    epoch=ctx.get("当前主角视角编号",0)
    memories=ctx.get("世界档案",[])
    public=[m["text"] for m in memories if m.get("visible") and m.get("epoch")==epoch
            and m.get("source")=="本次亲历 · "+place and isinstance(m.get("text"),str)]
    public.extend(ctx.get("当前地点已亲历的资料",[]))
    clues={"秘密："+m["topic"]:m.get("evidence",[]) for m in memories if m.get("kind")=="secret"}
    per_role=ctx.get("在场查阅见证",{})
    return {"research_witnesses":list(dict.fromkeys(public+[s for lines in per_role.values() for s in lines])),
            "research_clues":clues,"research_by_role":per_role,"hero_research_witnesses":public}


def channels(ctx):
    """Use the same numbered, witnessed statements in planning and execution."""
    return {f"渠道{i}":line for i,line in enumerate(ctx.get("research_witnesses",[]),1)
            if ACCESS.search(line)}


def planning_view(ctx):
    view={**ctx,"现场调查渠道编号":channels(context(ctx))}
    if re.search(r"然后|顺便|战斗|施法|并问|并对|编造|交易",ctx["输入"]):return view
    engine=ctx["权威角色与战局"]
    fields=("id","name","status","class","level","skills","expertise","inventory","tools","languages","downtime","travel_location","travel_separated")
    view["权威角色与战局"]={"minutes":engine["minutes"],"party":{k:{f:c[f] for f in fields if f in c} for k,c in engine["party"].items()}}
    view["资料摘录"]=[h for h in ctx["资料摘录"] if h["id"] in (SOURCE,"phb:r187-149") or h["kind"]=="campaign" or "智力检定" in h["title"]]
    return view


def subject(raw):
    # Older rulings sometimes stored the entire spoken action as the title.
    tail=re.search(r"(?:^|[，,。；;])\s*(?:我要|我想|我|并)?(?:继续|接着)?(?:研究|考证|查证|深入调查)([^，,。；;！？!?]{2,60})[。！!？?]?$",raw)
    return tail[1].strip("「」『』“” ") if tail else raw


def withdrawn(access,lines):
    documents=re.findall(r"[\u4e00-\u9fff]{0,6}(?:卷宗|档案|账簿|账本|登记册|名册|手稿|图谱|资料|藏书)",access)
    terms={doc[-n:] for doc in documents for n in (4,5,6) if len(doc)>=n}
    status=False
    for line in lines:
        if access in line:status=False
        for clause in re.split(r"[。！？\n]",line):
            if not DENIED.search(clause):continue
            if any(t in clause for t in terms) or re.search(r"全部|全馆|所有|一律|档案室.{0,3}关闭",clause):status=True
    return status


def _access(quote,ctx):
    quote=checks_module.string(quote,"调查渠道的现场原话",320)
    quote=channels(ctx).get(quote,quote)
    witnessed=[line for line in ctx.get("research_witnesses",[]) if quote in line]
    permitted=False
    for line in witnessed:
        pos=line.find(quote)
        around=re.split(r"[。！？\n]",line[:pos])[-1]+quote+re.split(r"[。！？\n]",line[pos+len(quote):],maxsplit=1)[0]
        if not DENIED.search(around) and not re.search(r"你(?:自称|声称|宣称|假装)|听说.{0,10}可以",around):permitted=True
    checks_module.require(len(quote)>=5 and ACCESS.search(quote) and not DENIED.search(quote) and permitted and not withdrawn(quote,ctx.get("research_witnesses",[])),
              "请先依据当前地点已经开放的实际书卷、访问对象或调查渠道。")
    return quote


def _finding(raw,sources,ctx):
    if raw is None:return None
    checks_module.require(isinstance(raw,dict),"调查所得须有确定来源。")
    source=checks_module.string(raw.get("source"),"调查事实来源",120)
    quote=checks_module.string(raw.get("quote"),"本次可发现的原句",220)
    checks_module.require(len(quote)>=4 and not re.search(r"玩家|角色们|主持人|\bDM\b|\bDC\s*\d|经验值|检定|随机表|见附录|进行遭遇|怪物数据|挑战等级",quote,re.I),
              "调查只公开在世界中能找到的事实。")
    if source.startswith("campaign:"):
        passage=next((h for h in sources if h["id"]==source and h.get("kind")=="campaign"),None)
        checks_module.require(passage and quote in passage["text"],"本轮检索的战役条目须包含这句调查所得。")
    else:
        checks_module.require(quote in ctx.get("research_clues",{}).get(source,[]),"需采用已有伏笔中的一条可调查证据。")
    return {"source":source,"quote":quote}


def _design(raw,access,place,sources,ctx):
    checks_module.require(isinstance(raw,dict) and "finding" in raw,"先确定该渠道可获得的事实、所需时间及调查条件。")
    length=checks_module.integer(raw.get("days_required"),1,3650,"获取信息的研究天数")
    checks=raw.get("checks",[])
    checks_module.require(isinstance(checks,list) and len(checks)<=12,"请列出此课题实际需要的属性检定。")
    gates=[]
    for check in checks:
        checks_module.require(isinstance(check,dict),"研究检定需要日期、技能和难度。")
        skill=rules_catalog.SKILL_ALIAS.get(check.get("skill"),check.get("skill"))
        checks_module.require(skill in rules_catalog.SKILL,"请从手册中选择适用的调查技能。")
        gates.append({"day":checks_module.integer(check.get("day"),0,length,"检定所在研究日"),"skill":skill,
                      "dc":checks_module.integer(check.get("dc"),1,40,"研究难度"),"passed":False})
    items=raw.get("items",[])
    checks_module.require(isinstance(items,list) and len(items)<=8 and all(isinstance(x,str) and 0<len(x)<=60 for x in items),"特定书卷或工具须逐一具名。")
    return {"required":length,"checks":sorted(gates,key=lambda g:g["day"]),"finding":_finding(raw["finding"],sources,ctx),
            "items":items,"access":access,"place":place}


def project(state,card,op,sources,ctx,request):
    place=ctx.get("origin") or state.get("scene_location","")
    def permit_channel(raw):
        quote=_access(raw,ctx)
        role=op.get("actor","hero")
        if "research_by_role" in ctx:
            seen=ctx["research_by_role"].get(role,[])
            if role=="hero":seen=[*seen,*ctx.get("hero_research_witnesses",[])]
            open_to_all=re.search(r"对外开放|任何人|向公众|每位访客|所有访客|公众可|你们(?:都|均|可以|可)",quote)
            checks_module.require(open_to_all or any(quote in line for line in seen),"请先确认调查者本人能接触这些资料，或由知情人引见。")
            if role!="hero":
                checks_module.require(not re.search(r"(?:只|仅|单独|唯独).{0,5}(?:准许你|准你|给你|你本人|你一人|你可以)",quote),"这份个人许可属于先前获得它的人。")
        return quote
    if request:
        checks_module.require(not re.search(r"不(?:打算|想|准备)?(?:开工|调查|研究|查阅|付费)|暂不|只是问|假设|假装|我声称|是否能|是怎么回事|需[要花]+多少钱",request),
                  "仅在玩家实际开始调查时登记时间和费用。")
    rows=card.setdefault("downtime",{}).setdefault("research",[])
    private=state.setdefault("research_plans",{})
    key=op.get("project")
    topic=subject(op["topic"]) if isinstance(op.get("topic"),str) else op.get("topic")
    existing=next((p for p in reversed(rows) if p["id"]==key or not key and subject(p["topic"])==topic),None)
    if existing:
        checks_module.require(existing["status"]!="已结题","这项调查已经结题，可直接查阅角色记录。")
        checks_module.require(not op.get("design") and (not topic or topic==subject(existing["topic"])),"请沿用已登记的课题和裁定。")
        detail=private[existing["id"]]
        checks_module.require(not request or not any(p["topic"] in request and p["topic"]!=existing["topic"] for p in rows),
                  "请沿用本轮玩家点名的课题。")
        checks_module.require(not request or existing["topic"] in request or re.search(r"继续|接着|上次|那份|此前|原课题|原项目|复查|重试",request),"请指出本轮要继续的研究课题。")
        if op.get("resume_access"):
            new=permit_channel(op["resume_access"])
            old=detail.get("attempted",[detail["access"]])
            lines=[clause for line in ctx.get("research_witnesses",[]) for clause in re.split(r"(?<=[。！？])",line)]
            same=any(new in prior or prior in new or any(new in line and prior in line for line in lines) for prior in old)
            unavailable=withdrawn(detail["access"],ctx.get("research_witnesses",[]))
            checks_module.require(not same and (existing["status"]=="待新线索" or unavailable),"重试需要先前受阻，并实际取得新的研究途径。")
            detail["attempted"]=[*old,new]
            detail.update(access=new,place=place)
            existing.update(status="调查中",place=place)
        checks_module.require(existing["status"]!="待新线索","这条调查途径已受阻。可以寻找新材料、访问其他人或换一种办法。")
        checks_module.require(detail["place"]==place,"当前课题的研究材料在此前登记的地点。")
        checks_module.require(not withdrawn(detail["access"],ctx.get("research_witnesses",[])),"这条渠道的查阅许可已收回。请先重新取得许可，或改用另一条渠道。")
    else:
        checks_module.require(not key,"没有该角色名下的研究项目。")
        topic=checks_module.string(topic,"调查课题",90)
        checks_module.require(len(topic)>=2 and (not request or topic in request),"课题必须对应玩家实际提出的问题。")
        access=permit_channel(op.get("access"))
        detail=_design(op.get("design"),access,place,sources,ctx)
        existing={"id":uuid4().hex[:12],"topic":topic,"status":"调查中","days":0,"fees_cp":0,"place":place}
        rows.append(existing);private[existing["id"]]=detail
    missing=[n for n in detail["items"] if card["inventory"].get(n,0)<=0]
    checks_module.require(not missing,"还需实际取得调查所用的物件："+ "、".join(missing))
    return existing,detail




class ResearchReviewError(ValueError):
    """Private DM feedback about a proposed discovery."""


def check(state,actor,row,detail,out,request=None):
    for gate in detail["checks"]:
        if gate["passed"] or gate["day"]>row["days"]:continue
        skill=gate["skill"]
        op={"op":"check","actor":actor,"ability":rules_catalog.SKILL[skill],"skill":skill,
            "dc":gate["dc"],"reason":row["topic"]+"的"+skill+"检定"}
        gate["passed"]=checks_module.resolve_check(state,op,out)
        if not gate["passed"]:
            row["status"]="待新线索"
            return False
    if row["days"]>=detail["required"]:
        row["status"]="已结题"
        result=detail["finding"]["quote"] if detail["finding"] else "这次从所选渠道没有查得可证实的答案。"
        if actor=="hero":row["result"]=result
        else:
            detail["discovered"]=result
            hero=state["party"].get("hero",{})
            jointly=re.search(r"一起(?:查阅|抄录|看|读)",request or "")
            if hero and can_tell(state,detail["place"],"sight" if jointly else "hearing") and (jointly or re.search(r"(?:念|读|转述|报告|汇报|告诉)给?我(?:听)?",request or "")):
                detail.setdefault("told",[]).append(hero["id"])
                out.append(result)
    return True


def sheet(card):
    calendar=card.get("downtime",{}).get("calendar",{})
    partial=calendar.get("minutes",{})
    return [{"name":p["topic"],"detail":f"{p['place']} · 已调查 {p['days']} 日 · 累计调查费 {p['fees_cp']} 铜币"
             +(f" · 最近工作日已投入 {partial['调查：'+p['id']]:g}/480 分钟" if 0<partial.get("调查："+p["id"],0)<480 else "")
             +(" · "+p["result"] if "result" in p else ""),"status":p["status"],"source":SOURCE}
            for p in card.get("downtime",{}).get("research",[])]


def shared_notes(state,card,rows):
    hero=state.get("party",{}).get("hero",{}).get("id")
    projects=card.get("downtime",{}).get("research",[])
    for project in projects:
        detail=state.get("research_plans",{}).get(project["id"],{})
        if not hero or hero not in detail.get("told",[]):continue
        visible=next((r for r in rows if r.get("source")==SOURCE and r["name"]==project["topic"]),None)
        if visible and detail.get("discovered"):visible["detail"]+=" · "+detail["discovered"]


def can_tell(state,place,sense=None):
    from engine.rules_downtime import _location_matches
    if not all(key in state.get("party",{}) for key in ("hero","companion")):return False
    for key in ("hero","companion"):
        c=state["party"][key]
        if c["status"]!="alive" or set(rules_effects.effect_names(c))&rules_conditions.INCAPACITATED:return False
        if c.get("travel_separated") and not _location_matches(c.get("travel_location",""),place):return False
    hero=rules_conditions.all_names(state["party"]["hero"])
    if sense=="hearing" and "耳聋" in hero or sense=="sight" and "目盲" in hero:return False
    return True


def report(text,state,world):
    actor=state.get("party",{}).get("companion")
    if not actor or not state["party"].get("hero"):return None
    person=r"(?:同伴|队友|"+re.escape(actor["name"])+")"
    for p in actor.get("downtime",{}).get("research",[]):
        if p["status"]!="已结题":continue
        q=re.escape(subject(p["topic"]))
        if not re.fullmatch(r"(?:我)?(?:请|让|询问|问问)"+person+r"(?:向我|给我)?(?:汇报|报告|讲讲|告诉我|读给我听|写给我看)(?:关于)?[「“]?"+q+r"[」”]?(?:的)?(?:调查)?(?:结果|发现|进展)?[。！!？?]?",text.strip()):continue
        detail=state.get("research_plans",{}).get(p["id"],{})
        finding=detail.get("discovered")
        if not finding:return None
        sense="sight" if "写给我看" in text else "hearing"
        if not can_tell(state,world["location"],sense):
            reply="你们还需要能在同一地点交谈，才能听到这次调查的发现。"
            if can_tell(state,world["location"]):
                reply="你现在听不见这份口头报告，可以请对方写给你看。" if sense=="hearing" else "你眼下看不清这份记录，可以请对方读给你听。"
            return {"sources":[],"recall":"","world":world,"state":state,"plan":{},"outcomes":[],"fixed_reply":reply}
        hero=state["party"]["hero"]["id"]
        if hero not in detail.setdefault("told",[]):detail["told"].append(hero)
        line=actor["name"]+("写下调查结果，递给你看：" if sense=="sight" else "把调查的结果告诉了你：")+finding
        f=detail.get("finding") or {}
        entry={"kind":"event","topic":p["topic"],"text":finding,"witness":finding,"source":"现场","audience":"hero"}
        if f.get("source","").startswith("秘密："):entry.update(kind="clue",anchor=f["source"][3:])
        scene={"location":world["location"],"observations":line,"minutes":0,"canonical_scene":True,"memories":[entry],
               "trail_witnesses":{role:state["party"][role]["id"] for role in ("hero","companion")}}
        return {"sources":[],"recall":"","state":state,"plan":{"ops":[],"road_scene":scene},"outcomes":[],"rolls":[]}
    return None




def resolved_scene(ctx,plan,lines,state):
    research=[o for o in plan.get("ops",[]) if o.get("op")=="downtime" and o.get("mode")=="research"]
    if not research:return None
    text="\n".join(lines)
    memories=[]
    for op in research:
        actor=op.get("actor","hero")
        if actor!="hero" and not can_tell(state,ctx["当前地点"]):continue
        rows=state["party"][actor].get("downtime",{}).get("research",[])
        for row in rows:
            if row["id"]!=op.get("project") and subject(row["topic"])!=subject(op.get("topic") or ""):continue
            finding=state["research_plans"][row["id"]].get("finding") or {}
            earned=row.get("result") or state["research_plans"][row["id"]].get("discovered")
            if earned and earned in lines:
                entry={"kind":"event","topic":row["topic"],"text":earned,"witness":earned,"source":"现场","audience":"hero"}
                if finding.get("source","").startswith("秘密："):
                    entry.update(kind="clue",anchor=finding["source"][3:])
                memories.append(entry)
    if not memories:
        memories=[{"kind":"event","topic":"调查工作","text":text,"witness":text,"source":"现场","audience":"hero"}]
    participants={o.get("actor","hero") for o in research}
    if any(m["kind"]=="clue" for m in memories):participants.add("hero")
    return {"observations":text,"minutes":state["minutes"]-ctx["权威角色与战局"]["minutes"],"location":ctx["当前地点"],
            "canonical_scene":True,"memories":memories,"trail_witnesses":{k:state["party"][k]["id"] for k in participants}}


def bind_rule_extensions(
    *, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global transactions
    transactions = transactions_provider
