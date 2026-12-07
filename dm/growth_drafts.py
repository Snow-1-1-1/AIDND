"""Conservative local settlement of explicit PHB level choices from the sheet or chat."""
from engine import rules_build
from books import catalog as rules_catalog
from engine import transactions
from copy import deepcopy
import re

from books import library
from dm import player_catalog


END="。若本级还有必须自选的项目，请列出选项让我决定。"
PERSON=r"我要为(?P<role>主角|同伴)「(?P<name>[^「」\r\n]{1,60})」"
UP=r"提升(?P<job>[^，\s]{1,10})到职业等级 (?P<level>[1-9]\d?)，"
SUB=re.compile(PERSON+UP+r"子职选择「(?P<pick>[^「」]+)」"+re.escape(END))
FEAT=re.compile(PERSON+UP+r"用这次属性值提升机会选择专长「(?P<pick>[^「」]+)」"+re.escape(END))
MULTI=re.compile(PERSON+r"升级并首次兼职「(?P<job>[^「」]+)」，取得该职业第 1 级"+re.escape(END))
JOB="(?:"+"|".join(map(re.escape,rules_catalog.CLASS))+")"
LEVEL=r"(?:[1-9]\d?|二十|十[一二三四五六七八九]?|[一二三四五六七八九两])"
WHO=r"(我让同伴|让同伴|请让同伴|请为同伴|为同伴|同伴|我|主角)"
INTENT=r"(?:这次|本次|这一级)?(?:确定|决定)?(?:要|想要)?"
NAT_MULTI=re.compile(WHO+INTENT+r"(?:首次)?兼职("+JOB+r")(?:[,，]?(?:取得|升(?:到)?)(?:它的|其|该职业的?|这个职业的?)?第?[1一]级)?")
NAT_SUB=re.compile(WHO+INTENT+r"(?:把)?(?:升(?:级)?|提升)("+JOB+r")(?:到|至)?("+LEVEL+r")级[,，]?(?:我的?)?(?:子职业|子职|子类)(?:我)?(?:选择|选|定为)「?([^「」，,。！？?]+)」?")
NAT_FEAT=re.compile(r"("+JOB+r")升(?:到|至)?("+LEVEL+r")级[,，]"+WHO+r"(?:用|拿)(?:这次|此次|本次)?(?:属性值提升|属性提升)(?:机会)?(?:选择|选|换成)「?([^「」，,。！？?]+?)」?专长")


def as_level(word):
    if word.isascii():return int(word)
    word=word.replace("两","二")
    digits="〇一二三四五六七八九"
    if "十" not in word:return digits.find(word)
    left,_,right=word.partition("十")
    return (digits.find(left) if left else 1)*10+(digits.find(right) if right else 0)


def selection(text):
    sub=SUB.fullmatch(text);feat=FEAT.fullmatch(text);multi=MULTI.fullmatch(text)
    if match:=sub or feat or multi:
        job=match["job"];kind="multiclass" if multi else "subclass" if sub else "feat"
        return (match["role"],match["name"],kind,job,job if multi else match["pick"],None if multi else int(match["level"]))
    line=re.sub(r"\s+","",text.strip()).rstrip("。！!")
    sub=NAT_SUB.fullmatch(line);feat=NAT_FEAT.fullmatch(line);multi=NAT_MULTI.fullmatch(line)
    if multi:who,job=multi.groups();kind,name,n="multiclass",job,None
    elif sub:
        who,job,num,name=sub.groups();kind,n="subclass",as_level(num)
        if name not in rules_catalog.SUBCLASS[job][1].split():return None
    elif feat:
        job,num,who,name=feat.groups();kind,n="feat",as_level(num)
        if name not in rules_build.FEATS:return None
    else:return None
    return ("同伴" if "同伴" in who else "主角",None,kind,job,name,n)


HP_SOURCES={"野蛮人":"phb:r47-895","吟游诗人":"phb:r52-846","牧师":"phb:r57-1186",
            "德鲁伊":"phb:r65-1503","战士":"phb:r71-941","武僧":"phb:r77-1218",
            "圣武士":"phb:r84-39","游侠":"phb:r90-1103","游荡者":"phb:r95-988",
            "术士":"phb:r100-1629","邪术师":"phb:r106-1363","法师":"phb:r113-1498"}


ASI_SOURCES={"野蛮人":"phb:r49-0","吟游诗人":"phb:r54-514","牧师":"phb:r59-262",
             "德鲁伊":"phb:r67-827","战士":"phb:r72-991","武僧":"phb:r78-1558",
             "圣武士":"phb:r85-991","游侠":"phb:r92-551","游荡者":"phb:r96-1007",
             "术士":"phb:r102-1018","邪术师":"phb:r108-474","法师":"phb:r115-330"}


artificer_basics=rules_catalog.supplements.SOURCES.get(("class_basics","奇械师"))
if artificer_basics:
    HP_SOURCES["奇械师"]=artificer_basics
if source:=rules_catalog.supplements.SOURCES.get(("class_feature","属性值提升")):
    ASI_SOURCES["奇械师"]=source


def asi_evidence(job,level=None):
    sid=rules_catalog.supplements.SOURCES.get(("asi_level",level)) if job=="奇械师" else None
    hit=library.read(sid or ASI_SOURCES[job])
    if hit["kind"]=="tce":
        quote=next(line for line in hit["text"].splitlines() if "属性" in line and "20" in line)
        return {"id":hit["id"],"title":hit["title"],"quote":quote}
    return {"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("\n",2)[2].strip()}


def hp_evidence(job):
    hit=library.read(HP_SOURCES[job])
    text=hit["text"]
    start=text.index("生命骰：")
    if hit["kind"]=="tce":return {"id":hit["id"],"title":hit["title"],"quote":text[start:].splitlines()[0]}
    end=text.index("你的体质调整值",text.index("升级生命值："))+len("你的体质调整值")
    quote=text[start:end]
    return {"id":hit["id"],"title":hit["title"],"quote":quote}


def health_receipt(out,before,after):
    lines=[line for line in out if "升级生命骰：" in line]
    lines.append(f"生命上限 {before} → {after}。")
    return "\n"+"\n".join(lines)


def evidence(name,multiclass):
    hits=[]
    if multiclass:hits.append(library.read("phb:r163-1120"))
    for row in library.lookup(name,"phb",12):
        if re.match(re.escape(name)+r"\s*[A-Za-z]",row["title"].split("·")[-1].strip()):
            hits.append(row);break
    return [{"id":h["id"],"title":h["title"],"quote":h["text"].split("\n",1)[-1][:300].strip()} for h in hits]


def other_choices(before,after,job,op):
    """Spot options the standard builder would otherwise fill on the player's behalf."""
    from dm.growth_options import feat_needs
    notes=[]
    feat=op.get("feat")
    for key,items in after.get("choices",{}).items():
        if feat and key=="专长·"+feat:continue
        if items and before.get("choices",{}).get(key)!=items:notes.append(key.replace("专长·","专长选项 · "))
    for key,label in {"styles":"战斗风格","expertise":"专精","skills":"技能","tools":"工具或乐器","languages":"语言"}.items():
        acquired=set(after.get(key,[]))-set(before.get(key,[]))
        if key=="tools" and op.get("subclass")=="刺客":acquired-= {"易容工具","毒药工具"}
        if acquired:notes.append(label)
    if not op.get("subclass") and after["subclasses"].get(job) and not before["subclasses"].get(job):
        notes.append("子职（"+"、".join(rules_catalog.SUBCLASS[job][1].split())+"）")
    old_book=before.get("spellbooks",{}).get(job,{})
    new_book=after.get("spellbooks",{}).get(job,{})
    learned=set(new_book.get("spells",[]))-set(old_book.get("spells",[]))-set(new_book.get("domain_spells",{}))
    if learned:notes.append("本职业新习得的戏法或法术")
    if feat:notes.extend(feat_needs(feat,{},before))
    if op.get("subclass")=="战斗大师" and before["class_levels"].get(job)==2:
        notes.append("战争学徒的一种工匠工具熟练（"+"、".join(rules_build.ARTISAN)+"）")
    if "战技" in notes and op.get("subclass")=="战斗大师":
        from engine import rules_paths
        notes[notes.index("战技")]="初学三项战技（"+"、".join(rules_paths.MANEUVERS)+"）"
    return list(dict.fromkeys(notes))


def checkpoint(text,s,w):
    from dm import growth_pending
    life=r"(?:这次|本次)?(?:升级)?生命值(?:选择|用)?(掷(?:职业)?生命骰|取固定值)[。！!]?"
    named_actor=re.match(r"^(主角|同伴)「([^「」\r\n]+)」(?=升到)",text)
    action_text=named_actor[1]+text[named_actor.end():] if named_actor else text
    line=re.sub(r"\s+","",action_text)
    upgrade=WHO+r"(?:升级到|升到|升至)("+JOB+r")("+LEVEL+r")级[，,]?"
    hp=re.fullmatch(upgrade+life,line)
    names={name:key for key,name in player_catalog.ABILITY_NAMES.items()}
    ability="("+"|".join(names)+")"
    asi=re.fullmatch(upgrade+ability+r"(?:和"+ability+r"各)?(?:加|提升|提高)([12一二两])点?(?:[，,]"+life+r")?[。！!]?",line)
    if hp or asi:
        who,job,level=(hp or asi).groups()[:3]
        method=(hp[4] if hp else asi[7]) or "取固定值"
        actor="companion" if "同伴" in who else "hero"
        card=s["party"].get(actor)
        ck={"state":s,"world":w,"plan":{},"sources":[],"evidence":[],"outcomes":[],"recall":""}
        if named_actor and (not card or card["name"]!=named_actor[2]):
            return {**ck,"fixed_reply":"队伍中该位置的角色已变更，请重新打开当前角色卡。"}
        if not card or not card["class_levels"].get(job) or card["class_levels"][job]+1!=as_level(level):
            return {**ck,"fixed_reply":"请指定现有职业的下一级。"}
        op=dict(op="level",actor=actor,hp_method="rolled" if method.startswith("掷") else "fixed",**{"class":job})
        if asi:
            ck["evidence"].append(asi_evidence(job,as_level(level)))
            first,second,points=asi.groups()[3:6]
            split=second is not None
            if not rules_build.allows_asi(job,as_level(level)):
                return {**ck,"fixed_reply":"该职业本级没有属性值提升。"}
            if (split and (points not in "1一" or first==second)) or (not split and points not in "2二两"):
                return {**ck,"fixed_reply":"请选择一项属性提升 2 点，或两项不同属性各提升 1 点。"}
            op["asi"]=[names[first],names[second or first]]
        trial=deepcopy(s)
        try:out=transactions.apply(trial,[op],user_request=text)
        except ValueError as err:return {**ck,"fixed_reply":str(err)}
        needs=other_choices(card,trial["party"][actor],job,op)
        if needs:return {**ck,"fixed_reply":"本级还需要选择"+"、".join(needs)+"。请在升级时一并指定。"}
        s.update(trial)
        if asi:
            out.append("、".join(f"{player_catalog.ABILITY_NAMES[a]} {card['abilities'][a]} → {trial['party'][actor]['abilities'][a]}" for a in dict.fromkeys(op["asi"])))
        ck["evidence"].append(hp_evidence(job))
        return {**ck,"plan":{"ops":[op]},"outcomes":out,"fixed_reply":"\n".join(out)}
    draft=text.strip()
    ending=END if draft.endswith(END) else ""
    stem=draft.removesuffix(END)
    suffix=re.search(r"[，,]\s*"+life+r"$",stem)
    pick=selection(stem[:suffix.start()]+ending if suffix else text)
    if not pick:return growth_pending.checkpoint(s,w,text)
    role,person,kind,job,name,n=pick
    actor="hero" if role=="主角" else "companion"
    multi=kind=="multiclass";feat=kind=="feat";sub=kind=="subclass"
    c=s["party"].get(actor)
    ck={"state":s,"world":w,"plan":{},"sources":[],"evidence":[],"recall":"","outcomes":[]}
    if not c or person and c["name"]!=person:
        return {**ck,"fixed_reply":"队伍中该位置的角色已变更，请重新打开当前角色卡。"}
    c=deepcopy(c);rules_build.init_card(c)
    opts=player_catalog.advancement_choices(c)
    next_level=c["class_levels"].get(job,0)+1
    valid=(job in opts.get("multiclass",[]) if multi else n==next_level and
           (name in opts.get("subclasses",{}).get(job,[]) if sub else
            job in opts.get("feat_jobs",[]) and name in opts.get("feats",[])))
    if not valid:return {**ck,"fixed_reply":"这项选择不符合当前角色的等级、经验或先决条件。请重新查看成长面板。"}
    ck["evidence"]=evidence(name,bool(multi))
    ck["evidence"].append(hp_evidence(job))
    op={"op":"level","actor":actor,"class":job}
    if suffix:op["hp_method"]="rolled" if suffix[1].startswith("掷") else "fixed"
    if sub:op["subclass"]=name
    if feat:op["feat"]=name
    pending=growth_pending.get(s,actor)
    if pending:
        original=pending.get("choice") or pending["subclass"]
        if name==original:return growth_pending.checkpoint(s,w,role+"继续"+original+"升级")
        return {**ck,"fixed_reply":f"原选择「{original}」仍在等待补充。如要更改，请先取消这次升级。"}
    proposed=deepcopy(s)
    preview=op
    if feat and name=="元素导师":
        preview={**op,"feat_choices":{"element":rules_build.available_adept_elements(c)[0]}}
    try:out=transactions.apply(proposed,[preview],user_request=text)
    except ValueError as err:
        growth_pending.begin(s,actor,op,[str(err)])
        return {**ck,"fixed_reply":f"{c['name']}保留「{name}」，尚未升级。{err}"}
    updated=proposed["party"][actor]
    needed=other_choices(c,updated,job,op)
    if needed:
        growth_pending.begin(s,actor,op,needed)
        return {**ck,"fixed_reply":f"{c['name']}拟提升{job}至 {next_level} 级，已指定「{name}」。还需选择："+"、".join(needed)+"。请告诉我你的选择。角色仍为原等级。"}
    s.update(proposed)
    label="子职" if sub else "专长" if feat else "兼职职业"
    return {**ck,"plan":{"ops":[op]},"outcomes":out,
            "fixed_reply":f"{updated['name']}达到角色 {updated['level']} 级，{job} {next_level} 级。{label}为「{name}」。"+health_receipt(out,c["max_hp"],updated["max_hp"])}
