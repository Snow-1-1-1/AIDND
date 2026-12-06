"""PHB 125 background packages and same-kind proficiency substitutions."""
from engine import checks
import re

from books import library
from books.catalog import BACKGROUND, BG_VARIANTS, SKILL


SOURCE="phb:p125-s8:1"
PROFICIENCIES="phb:p125-s4:1"
EQUIPMENT="phb:p125-s6:1"
FEATURE_VARIANTS={"骑士":"家仆","海盗":"恶名"}
LABELS={"自定义背景名":"custom_name","背景技能范例":"custom_skill_base","背景特性范例":"custom_feature",
        "背景工具或语言":"custom_training","重复熟练替换":"custom_swaps","背景装备方式":"custom_equipment",
        "人物特点":"custom_traits","人物理想":"custom_ideal","人物牵绊":"custom_bond","人物缺点":"custom_flaw"}


def feature(origin):
    from engine import rules_build as build
    return FEATURE_VARIANTS.get(origin) or build.BG_FEATURE[BG_VARIANTS.get(origin,origin)]


def selections(op,picks,standard_languages):
    """Resolve the catalog's explicit selections. Incomplete drafts stay in chat."""
    from engine import rules_build as build
    if not any(k.startswith("custom_") for k in picks):return True
    required=("custom_name","custom_skill_base","custom_feature","custom_equipment")
    if any(len(picks.get(k,[]))!=1 for k in required):return False
    name,skill_base,origin,mode=(picks[k][0] for k in required)
    if not re.fullmatch(r"[\w· -]{1,40}",name) or skill_base not in BACKGROUND or origin not in {*BACKGROUND,*BG_VARIANTS}:return False
    training=picks.get("custom_training",[])
    if len(training)!=2 or not set(training)<=set(build.TOOLS)|standard_languages:return False
    if mode not in ("范例装备包","职业起始财富"):return False
    if mode=="职业起始财富":
        if "equipment" in picks or "background_gear" in picks:return False
        op["starting_wealth"]=True
    swaps={}
    for item in picks.get("custom_swaps",[]):
        old,sep,new=item.partition("换成")
        if not sep or not old or not new or old in swaps:return False
        swaps[old]=new
    if re.search(r"待定|未定|没想好",name):return False
    op["custom_background"]={"base":op["background"],"skill_base":skill_base,"feature_from":origin,
        "tools":[n for n in training if n in build.TOOLS],"languages":[n for n in training if n in standard_languages],
        "replacements":swaps}
    op["background"]=name
    profile={}
    for key in ("traits","ideal","bond","flaw"):
        values=picks.get("custom_"+key)
        if values:
            if len(values)>(2 if key=="traits" else 1):return False
            profile[key]=values if key=="traits" else values[0]
    if profile:op["roleplay"]=profile
    return True


def normalize(op,data):
    from engine.rules_build import select, TOOLS, LANGUAGES
    checks.require(isinstance(data,dict) and set(data)<={"base","skill_base","skills","feature_from","languages","tools","replacements"},
              "自定义背景只能组合有出处的范例选项。自创特性需要先与 DM 商定。")
    origins=set(BACKGROUND)|set(BG_VARIANTS)
    base=data.get("base");skill_base=data.get("skill_base",base);origin=data.get("feature_from",base)
    checks.require("starting_wealth" not in op or isinstance(op["starting_wealth"],bool),"请明确选择职业起始财富或范例装备。")
    checks.require(all(isinstance(n,str) and n in origins for n in (base,skill_base,origin)),"请选已有背景范例作为装备、技能和特性的来源。")
    baseline=BACKGROUND[BG_VARIANTS.get(skill_base,skill_base)].split()
    skills=select(data.get("skills"),2,baseline,"背景技能")
    languages=checks.names(data.get("languages",[]),"背景语言")
    tools=checks.names(data.get("tools",[]),"背景工具")
    checks.require(len(tools)+len(languages)==2 and set(tools)<=set(TOOLS) and set(languages)<=set(LANGUAGES),"背景工具熟练和语言合计选两项。")
    replacements=data.get("replacements",{})
    checks.require(isinstance(replacements,dict),"重复熟练项须注明原项和同类别的新项。")
    race=op.get("race");job=op.get("class")
    fixed_skills=set(checks.names(op.get("skills",[]),"职业技能")+checks.names(op.get("race_skills",[]),"种族技能"))
    if race in ("高等精灵","木精灵","卓尔","雅灵"):fixed_skills.add("察觉")
    if race=="半兽人":fixed_skills.add("威吓")
    if isinstance(op.get("racial_skill"),str):fixed_skills.add(op["racial_skill"])
    fixed_tools=set()
    if race=="岩侏儒":fixed_tools.add("修理工具")
    if job=="游荡者":fixed_tools.add("盗贼工具")
    if job=="德鲁伊":fixed_tools.add("草药工具")
    choices=op.get("tools",{})
    checks.require(isinstance(choices,dict),"工具自选需要按已获的类别给出。")
    categories={"矮人工艺":race in ("丘陵矮人","山地矮人"),"乐器":job=="吟游诗人","乐器或工艺":job=="武僧"}
    for key,active in categories.items():
        if active:fixed_tools.update(checks.names(choices.get(key,[]),"职业或种族工具"))
    if race=="变体人类" and op.get("feat")=="熟习":
        choices=op.get("feat_choices",{})
        checks.require(isinstance(choices,dict),"专长选项须为对象。")
        profs=set(checks.names(choices.get("proficiencies",[]),"熟习专长"))
        fixed_skills|=profs&set(SKILL);fixed_tools|=profs&set(TOOLS)
    skills,tools=list(skills),list(tools)
    for old,new in replacements.items():
        checks.require(isinstance(old,str) and isinstance(new,str),"重复熟练项须为技能或工具名称。")
        current,granted,available=(skills,fixed_skills,SKILL) if old in skills else (tools,fixed_tools,TOOLS)
        checks.require(old in current and old in granted and new in available and new not in current and new not in granted,
                  "只有与实际种族、职业或其他已选来源重复的技能或工具，才能换为同类未掌握的一项。")
        current[current.index(old)]=new
    return {"base":base,"skill_base":skill_base,"skills":skills,"feature_from":origin,"tools":tools,"languages":languages,
            "replacements":dict(replacements),"equipment_mode":"职业起始财富" if op.get("starting_wealth") else "范例装备包"}


def evidence(custom):
    from books.identity_index import scoped
    def cite(hit,quote):return {"id":hit["id"],"title":hit["title"],"quote":quote}
    h=library.read(SOURCE)
    refs=[cite(h,h["text"].split("\n",1)[1].strip())]
    h=library.read(EQUIPMENT);refs.append(cite(h,h["text"].split("\n",1)[1].strip()))
    if custom.get("replacements"):
        hit=library.read(PROFICIENCIES);refs.append(cite(hit,hit["text"][hit["text"].index("如果"):]))
    origin=custom["feature_from"]
    hits=scoped(feature(origin),BG_VARIANTS.get(origin,origin))
    if hits:
        quote="\n".join(hits[0]["text"].splitlines()[2:]).strip()
        if quote:refs.append(cite(hits[0],quote[:260]))
    return refs
