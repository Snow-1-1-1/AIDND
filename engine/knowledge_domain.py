"""PHB 58–59, Knowledge clerics, permanent languages and temporary proficiency."""
from engine import checks
from engine import initiative
from engine import rules_bardic
from engine import rules_build
from books import catalog as rules_catalog
from engine import rules_downtime
from engine import rules_forms
from engine import rules_help
from engine import rules_mage_hand
from engine import rules_mobility
from engine import transactions
import re

from books import library


BLESSING="知识祝福"
BLESSING_SKILLS=("奥秘","历史","自然","宗教")
LANGUAGE_CHOICE="知识祝福语言"
AGES="岁月知识"
CHANNEL="引导神力"
BLESSING_REF="phb:r59-1848"
AGES_REF="phb:r59-1960"
CHANNEL_REF="phb:r58-1230"
TOOL_REF="phb:r154-0"
VEHICLE_REFS={"陆运载具":"phb:r157-285","水运载具":"phb:r157-664"}
PROF_REF="phb:r173-1538"
OVERLAP_REF="dmg:r186-986"


def cleric_level(card):
    if card.get("subclasses",{}).get("牧师")!="知识领域":return 0
    return card.get("class_levels",{}).get("牧师",0)


def choose_languages(card,choice,*,reserved=()):
    checks.require(cleric_level(card)>0,"知识祝福是知识领域牧师的一级特性。")
    existing=card["choices"].get(LANGUAGE_CHOICE)
    if existing:
        checks.require(choice is not None and set(checks.names(choice,LANGUAGE_CHOICE))==set(existing),"这次知识祝福的两门语言已经选定。")
        return existing
    result=rules_build.select(choice,2,rules_build.LANGUAGES,LANGUAGE_CHOICE,[*card["languages"],*reserved])
    card["choices"][LANGUAGE_CHOICE]=result
    card["languages"].extend(result)
    return result


def current(card):
    return next((e for e in reversed(card.get("effects",[])) if
                 e.get("name")==AGES and e.get("source")==AGES_REF and e.get("subject")),None)


def expiry_receipt(before,after):
    owner=before.get("party",{}).get("hero",{})
    card=after.get("party",{}).get("hero",{})
    active=current(owner)
    if not active or owner.get("id")!=card.get("id") or current(card):return None
    if before.get("minutes",0)<active["until"]<=after.get("minutes",0):
        return f"{card['name']}的岁月知识已满 10 分钟，{active['subject']}的临时熟练到期。"


def apply(state,op,out):
    actor=op.get("actor","hero");card=checks.actor(state,actor)
    if op.get("name")==BLESSING:
        chosen=choose_languages(card,checks.names(op.get("languages"),LANGUAGE_CHOICE))
        out.append(f"{card['name']}的知识祝福语言是"+"、".join(chosen)+"。")
        return
    checks.require(cleric_level(card)>=2,"岁月知识需要知识领域牧师至少二级。")
    skill,tool=op.get("skill"),tool_category(op.get("tool"))
    checks.require(bool(skill)!=bool(tool) and (skill in rules_catalog.SKILL if skill else tool in rules_build.TOOLS),"岁月知识须选一种技能或工具。")
    subject=skill or tool
    pool=card["resources"].get(CHANNEL,{})
    checks.require(pool.get("remaining",0)>0,"引导神力次数已用完，完成短休或长休后恢复。")
    initiative.spend(state,actor,"action")
    pool["remaining"]-=1
    if not state["combat"].get("active"):initiative.clock(state,0.1)
    card["effects"].append({"name":AGES,"subject":subject,"kind":"skill" if skill else "tool",
                            "until":round(state["minutes"]+10,2),"source":AGES_REF})
    out.append(f"{card['name']}消耗一次引导神力，在接下来的 10 分钟内熟练使用{subject}。")


def base_save_modifier(card,ability):
    form=rules_forms.active(card)
    if form and ability in form["save_bonus"]:return form["save_bonus"][ability]
    return checks.mod(card,ability)+check_bonus(card,ability,None,None,True)


def base_skill_modifier(card,skill):
    ability=rules_catalog.SKILL[skill]
    form=rules_forms.active(card)
    if form and skill in form["skill_bonus"]:return form["skill_bonus"][skill]
    return checks.mod(card,ability)+check_bonus(card,ability,skill,None,False)


def check_bonus(card,ability,skill,tool,saving):
    return check_training(card,ability,skill,tool,saving)[0]


def check_training(card,ability,skill,tool,saving):
    amount=checks.proficiency(card)
    if saving:return (amount if ability in card.get("saves",[]) else 0),"豁免熟练加值"
    borrowed=current(card)
    temporary=borrowed and borrowed["subject"] in (skill,tool)
    proficient_skill=bool(skill and skill in card.get("skills",[]))
    proficient_tool=bool(tool and tool in card.get("tools",[]))
    if proficient_skill or proficient_tool or temporary:
        expert=(skill and skill in card.get("expertise",[])) or (tool and tool in card.get("expertise",[]))
        if expert:return amount*2,"专精（双倍熟练加值）"
        if temporary and not (proficient_skill or proficient_tool):return amount,"岁月知识（临时熟练）"
        return amount,"熟练加值"
    if ability in {"str","dex","con"} and rules_mobility.champion(card):return (amount+1)//2,"运动健将（半数熟练加值向上取整）"
    jack=rules_bardic.jack_bonus(card)
    return (jack,"万事通（半数熟练加值向下取整）") if jack else (0,"未熟练")


GAMING_ITEMS={
    "骰子":("骰子","整副骰子","骨骰"),
    "龙棋":("龙棋","整套龙棋"),
    "扑克牌":("扑克牌","整副纸牌","纸牌"),
    "三龙牌":("三龙牌","整副三龙牌"),
}


def tool_category(tool):
    return next((name for name,items in GAMING_ITEMS.items() if tool in items),tool)


def check_tool(state,card,op,scene=None):
    tool=op.get("tool")
    if tool is None:return None
    tool=tool_category(tool)
    checks.require(isinstance(tool,str) and tool in rules_build.TOOLS and not op.get("save"),"工具须属于工具熟练列表，且用于属性检定；若并非使用标准熟练工具，请去掉 tool 字段改做普通属性检定。")
    scene=scene or {}
    site=scene.get("origin");epoch=scene.get("downtime_epoch")
    workshop=site and epoch is not None and rules_downtime.grant(state,"workshop",tool,site,epoch,learner=card.get("id"))
    inv=card.get("inventory",{})
    vehicles={"陆运载具":("四轮客车","二轮货车","二轮战车","木橇","四轮货车"),
              "水运载具":("桨帆船","龙骨船","单帆长船","划艇","帆船","战舰")}
    physical_names=vehicles.get(tool,GAMING_ITEMS.get(tool,(tool,)))
    held=any(inv.get(n,0)>0 for n in physical_names)
    if tool=="陆运载具" and site and state.get("road_journey",{}).get("at")==site:
        held=held or state["road_journey"].get("wagon",False)
    hand=rules_mage_hand.current(state,op.get("actor","hero")) if scene.get("mage_hand_tools") is True else None
    remote=bool(hand and hand["owner_id"]==card["id"] and hand.get("cargo",{}).get("item")==tool)
    checks.require(held or workshop or remote or rules_help.shared_tool(state,card,tool,op,physical_names),"本次工具检定需要实际可用的"+tool+"；若主角未持有该工具且不享有工具熟练加值，请去掉 tool 字段改做普通属性检定，或空 ops 说明缺少工具。")
    return tool


def evidence(*refs):
    found=[]
    for sid in refs:
        hit=library.read(sid)
        quote="\n".join(hit["text"].splitlines()[1:]).strip()
        found.append((hit,{"id":sid,"title":hit["title"],"quote":quote[:600]}))
    return found


def sheet(card):
    if not cleric_level(card):return {}
    data={"skills":card.get("choices",{}).get(BLESSING,[]),"languages":card.get("choices",{}).get(LANGUAGE_CHOICE,[]),
          "source":BLESSING_REF}
    if effect:=current(card):
        data["temporary"]={"subject":effect["subject"],"kind":effect["kind"],"until":effect["until"],"source":AGES_REF}
    return {"knowledge_domain":data}


def guard(ops):
    actors={o.get("actor","hero") for o in ops if o.get("op")=="feature" and o.get("name")==AGES}
    for op in ops:
        if op.get("op") in {"effect","ruling","book_binding","book_progress"}:
            checks.require(op.get("source") not in (AGES_REF,BLESSING_REF) and op.get("name")!=AGES,
                      "知识祝福和岁月知识须由职业能力结算。")
        if op.get("op")=="resource" and op.get("name")==CHANNEL and op.get("actor","hero") in actors:
            raise ValueError("岁月知识会实际消耗一次引导神力，无需另扣。")


def references(text):
    refs=[]
    if BLESSING in text:refs.append(BLESSING_REF)
    if AGES in text:refs.extend((AGES_REF,CHANNEL_REF))
    if AGES in text and ("工具" in text or "熟练" in text):refs.extend((TOOL_REF,PROF_REF))
    return refs


def checking_tool(text,state):
    """Connect a player's explicit first-person tool check to the active proficiency."""
    active=current(state.get("party",{}).get("hero",{}))
    if not active or active["kind"]!="tool" or not re.search(r"检定|掷骰|投骰",text):return None
    name=active["subject"]
    names="|".join(map(re.escape,GAMING_ITEMS.get(name,(name,))))
    if not re.search(r"(?:我|由我)(?:想|打算)?(?:使用|用|拿起)(?:我(?:的)?|自己的|手里的|随身的)?(?:"+names+r")",text):return None
    if re.search(r"如果|假如|先问|能不能|是否|[？?]|然后|若|同伴来|代我",text):return None
    return name


def checkpoint(text,state,world):
    raw=text.strip().rstrip("？?！!。")
    if not references(raw):return None
    tagged=re.fullmatch(r"为(主角|同伴)「([^「」]+)」选择知识祝福语言[：:]([\w]+)[、和与]([\w]+)",raw)
    person="companion" if (tagged and tagged[1]=="同伴") or raw.startswith(("同伴","让同伴")) else "hero"
    card=state["party"].get(person)
    if not card:return None
    if tagged:
        if tagged[2]!=card["name"]:return packet(state,world,[BLESSING_REF],"这个角色位置的姓名已变更，请重新查看角色卡。")
        raw="知识祝福语言选"+tagged[3]+"、"+tagged[4]
    elif person=="companion" and not raw.startswith("同伴的"):return None
    queries=(("祝福",r"(?:我|主角|同伴)的知识祝福(?:给了我|包括|有|选了|给了他|给了她)(?:哪些|什么)(?:技能和语言|语言和技能|语言|技能)"),
             ("岁月",r"(?:我|主角|同伴)(?:的|现在凭|用)?岁月知识(?:现在|还)?(?:熟练什么|剩多久|还有多久|选了什么|选择了什么)(?:[？?，,](?:还剩|还有)多久)?"))
    for kind,pattern in queries:
        if re.fullmatch(pattern,raw):
            info=sheet(card).get("knowledge_domain",{})
            if not info:reply=f"{card['name']}没有知识领域。"
            elif kind=="祝福":
                reply="知识祝福技能："+"、".join(info["skills"])+"。语言："+("、".join(info["languages"]) or "还可选择两门")+"。"
            elif active:=info.get("temporary"):
                reply=f"{card['name']}目前熟练使用{active['subject']}，还剩 {active['until']-state['minutes']:g} 分钟。"
            else:reply=f"{card['name']}现在没有生效的岁月知识。"
            return packet(state,world,references(raw),reply)
    if "?" in text or "？" in text or state["combat"].get("active"):return None
    bless=re.fullmatch(r"(?:我(?:的)?|主角的|同伴的|为我选的)?知识祝福(?:的)?语言(?:选|选了|选择|定为)([\w]+?)(?:、|和|与)([\w]+)",raw)
    use=re.fullmatch(r"(?:我)?(?:使用|施展|发动|动用|用)(?:引导神力(?:施展|发动|使用)?[：:·]?)?岁月知识[，,：:]?(?:我)?(?:选择|选|暂时掌握|暂时熟练|获得)?(?:对)?(?:「|《)?([\w·]+?)(?:」|》)?(?:的熟练项|熟练项)?",raw)
    if bless:
        languages=list(bless.groups())
        from engine.languages import STANDARD_LANGUAGES
        if not set(languages)<=STANDARD_LANGUAGES:return None
        op={"op":"feature","actor":person,"name":BLESSING,"languages":languages}
    elif use:
        subject=tool_category(use[1])
        if subject not in rules_catalog.SKILL and subject not in rules_build.TOOLS:return None
        op={"op":"feature","actor":person,"name":AGES,("skill" if subject in rules_catalog.SKILL else "tool"):subject}
    else:return None
    refs=references(raw)
    if use and current(card):refs.append(OVERLAP_REF)
    pairs=evidence(*refs);hits=[h for h,_ in pairs];cites=[c for _,c in pairs]
    try:out=transactions.apply(state,[op],hits,user_request=text)
    except ValueError as error:return packet(state,world,refs,str(error))
    note="\n".join(out)
    draft={"observations":note,"location":world["location"],"minutes":0,"memories":[],"canonical_scene":True}
    return {"state":state,"sources":hits,"recall":"","evidence":cites,"outcomes":out,"rolls":[],
            "plan":{"ops":[op],"verified":cites,"citations":refs,"intrinsic_time_only":True,"road_scene":draft}}


def packet(state,world,refs,reply):
    pairs=evidence(*refs)
    return {"state":state,"world":world,"sources":[h for h,_ in pairs],"evidence":[c for _,c in pairs],
            "recall":"","plan":{},"outcomes":[],"fixed_reply":reply}
