"""Recover workshop and teaching agreements from attributed, visible dialogue."""
import re


def withdrawal(kind, line):
    pattern = r"不再.{0,6}教|不教你了|停止授课|取消.{0,8}(?:课程|约定)" if kind == "teacher" else r"收回.{0,12}(?:工具|熔炉|作坊)|不再.{0,14}(?:借|开放)|不能再.{0,9}用"
    return bool(re.search(pattern, line))


SPEECH=re.compile(r'[“「‘]([^”」’\n]{1,600})[”」’]')
INTRO=re.compile(r"(?:我叫|叫我)([\u3400-\u9fff·]{2,15}?)(?:就行|[，。！？”、])|^([\u3400-\u9fff]{2,6}·[\u3400-\u9fff]{2,8})[。！：，]")
PLAYER=re.compile(r"(?:你|玩家|学徒|学生|冒险者)(?:[^。！？]{0,32}?)(?:说|问|回答|表示|宣称|自称|对.{0,12}道|转述|复述)[^。！？]{0,6}$")
REFUSE=re.compile(r"不教你|拒绝.{0,8}(?:教|收徒)|不愿.{0,7}教|不肯.{0,7}教|[不没]能教|不收徒|没.{0,5}答应|不算谈妥|没(?:有)?谈妥|(?:我|课程).{0,4}不收你(?:为徒|做学生|当学徒|[。！？]|$)|(?:尚|还|暂)未同意|没(?:有)?资格教|我只是(?:转述|复述)|(?:那|这)(?:都)?是你说的|你替我答应")
ACCEPT=re.compile(r"就这么定|说定了|一言为定|谈妥|我答应|我愿意|我肯教|成交|我认(?:了)?|那就定|可以开课|这事定了|我收下你|一天一付[，,、 ]*(?:行|好|没问题)|你哪天来[，,、 ]*我哪天教")
LESSON=re.compile(r"我.{0,12}教|跟(?:着)?我学|课程|开课|第一课|第一天|上课|学满.{0,9}天|教得动|教得了|授课|八小时|跟着念")
CONDITION=re.compile(r"除非|假如|如果|要是|只要|才肯教|才愿意教|必须先|你要先|先得|得先|先去|只有.{0,20}才|到时候再说|再考虑|我挑学生|你先(?:说说|说清|回答|证明|告诉我|解释)|先.{0,12}(?:图纸|礼金|押金|介绍信|信物|担保|证明|完成|考验)")
STATIONERY=re.compile(r"(?:开课前|头一堂课|第一堂课|第一课|上课时|来上课时)?[，、 ]*(?:你要|你得|务必|记得|请你|必须)?(?:带上你自己的|自备|自己带(?:上|好|齐)?)(?:纸笔|纸和笔|纸与笔)")


def _writing_supplies(line):
    return any(not re.search(r"不必|不需要?|不用|可以不|不要求|你愿意的话|看你自己|可选",clause)
               and STATIONERY.search(clause) for clause in re.split(r"[。！？；]",line))


def accepts_teacher(proof,subject):
    """A teacher commits to teaching this student under the stated course."""
    if subject not in proof or _barrier(proof):return False
    # "跑商的都跟我学过" is biographical. A course proposal has to be
    # directed to the student, or voiced in the first person.
    return bool(re.search(r"我[，、][\u3400-\u9fff·]{2,18}[，、]\s*(?:会|来|愿意)?教你|(?:我收你|我带你)(?:为徒|学|练)|(?:可以|愿意|行)[，。！]\s*(?:我来|我会)?教你|(?:愿意|同意|答应).{0,10}教|我(?:愿|肯|可以|来|会|能|一并)?教你|我(?:肯|愿|来|可以)教|可以教你|我收下你|收你为徒|从.{0,9}起.{0,7}教|你(?:可以|愿意|就|来)?跟(?:着)?我学(?!过)|(?:^|[，：。])跟(?:着)?我学(?!过)",proof))


def _aliases(name):
    return {name,name.split("·",1)[0]}


def _introduced(quote):
    return {next(g for g in m.groups() if g) for m in INTRO.finditer(quote)}


def _speeches(scene,names):
    """A name in a preceding *quote*, or the addressee, cannot assign the next voice."""
    previous=None;stop=0
    for m in SPEECH.finditer(scene):
        quote=m[1];between=scene[stop:m.start()];stop=m.end()
        # A nearby preceding statement of the narrator can name the acting NPC.
        prefix=between[-100:]
        candidates={n for n in names if _introduced(quote)&_aliases(n)}
        if not candidates:
            candidates={n for n in names if any(a in prefix for a in _aliases(n))}
        if PLAYER.search(prefix) or re.search(r"(?:你|玩家|学徒|学生)对.{0,15}[：:]\s*$",prefix):
            previous=None;continue
        if not candidates and previous and (not prefix.strip() or re.search(r"他|她|接着|又补|继续|顿了顿",prefix)) and not re.search(r"另一个|另一位|旁人|接话的|打断|插嘴|另一人",prefix):
            candidates={previous}
        if len(candidates)!=1:
            previous=None;continue
        who=previous=next(iter(candidates));yield who,quote


def _barrier(line):
    # Day-one tuition and deciding the first lesson's date are terms of
    # training, not an unrelated qualification or favor.
    if re.search(r"(?:开课前|头一堂课|第一堂课|第一课).{0,16}(?:带上|自备|带齐|拿来).{0,12}(?:工具|介绍信|礼物|推荐信|信物)",line):return True
    for m in CONDITION.finditer(line):
        clause=re.split(r"[。！？；—]",line[m.start():])[0]
        if re.search(r"只想听.{0,9}不想(?:写字|动笔).{0,8}(?:趁早说|提前说)",clause):continue
        if m[0] in {"得先","必须先","先得"} and re.search(r"(?:当天|头一天|第一天)的(?:钱|学费)$",line[:m.start()]) and re.match(r"(?:得先|必须先|先得)(?:付|交|摆|放)",clause):continue
        if re.search(r"哪天|开课时间|上课时间|从哪天开始|当天的(?:钱|学费)",clause) and not re.search(r"除非|图纸|信物|押金|介绍信",clause):continue
        return True
    return bool(REFUSE.search(line))


def changes(state,draft,ctx):
    from engine import trade as library_trade
    from engine import rules_build
    from engine import rules_downtime as work
    scene=draft["observations"];raw=draft.get("work_offers",[])
    if not isinstance(raw,list):raise ValueError("休整约定须逐项登记。")
    rows=[{k:v for k,v in row.items() if not k.startswith("_")} if isinstance(row,dict) else row for row in raw]
    place=draft.get("location") or ctx.get("当前地点","")
    active=[v for v in state.get("downtime_offers",[]) if v["epoch"]==ctx.get("当前主角视角编号",0) and work._location_matches(v["place"],place)]
    last=next((m["text"] for m in reversed(ctx.get("近期对话",[])) if m.get("role") in ("assistant","dm")), "")
    if ctx.get("当前地点") and place and not work._location_matches(place,ctx["当前地点"]):last=""
    names={v["name"] for v in active}
    people=ctx.get("主线与人物",{}).get("相关人物档案",{})
    if isinstance(people,dict):names.update(n for n in people if isinstance(n,str))
    names.update(r["name"] for r in rows if isinstance(r,dict) and isinstance(r.get("name"),str))
    names.update(r["name"] for r in draft.get("npc_updates",[]) if isinstance(r,dict) and isinstance(r.get("name"),str))
    for passage in (scene,last):
        for m in SPEECH.finditer(passage):
            if not PLAYER.search(passage[max(0,m.start()-85):m.start()]):names.update(_introduced(m[1]))
    # A short name is only an alias when exactly one known full name shares it.
    for short in tuple(names):
        full=[n for n in names if n!=short and short in _aliases(n)]
        if len(full)==1:
            names.discard(short)
            for row in rows:
                if isinstance(row,dict) and row.get("kind")=="teacher" and row.get("name")==short:row["name"]=full[0]
    spoken=list(_speeches(scene,names));before=list(_speeches(last,names))
    subjects=rules_build.LANGUAGES+rules_build.TOOLS
    for row in rows:
        if not isinstance(row,dict) or row.get("kind")!="teacher" or not isinstance(row.get("subject"),str):continue
        for lang in rules_build.LANGUAGES:
            if re.fullmatch(re.escape(lang)+r"(?:(?:及|与|和)(?:"+re.escape(lang.removesuffix("语"))+r"文(?:字)?|其文字|其书写|读写)|[（(](?:说与写|听说读写|口语和文字|读写)[）)])",row["subject"]):
                row["subject"]=lang;break
    request=ctx.get("输入","")
    keys={(r.get("kind"),r.get("name"),r.get("subject")):r for r in rows if isinstance(r,dict)}
    for offer in active:
        key=(offer["kind"],offer["name"],offer["subject"])
        if key in keys:continue
        for who,quote in spoken:
            if who==key[1] and key[2] in quote and withdrawal(key[0],quote):
                row={"kind":key[0],"name":who,"subject":key[2],"withdrawn":True,"witness":quote}
                rows.append(row);keys[key]=row;break
    for who in names:
        current=[q for n,q in spoken if n==who]
        prior=[q for n,q in before if n==who]
        offered={sub for sub in subjects if any(sub in line and re.search(r"教|学|课程|会说",line) for line in prior)}
        direct={sub for sub in subjects if any(sub in line for line in current)}
        wanted={sub for sub in subjects if sub in request}
        quotes=" ".join(current)
        for subject in subjects:
            key=("teacher",who,subject);row=keys.get(key)
            if row and row.get("withdrawn"):continue
            if not row and not work.INTEREST.search(request):continue
            declared=(row or {}).get("witness")
            if not row and subject not in direct|offered:continue
            proper=all(not _barrier(line) for line in current) and all(price==100 for price in library_trade._prices(quotes))
            # Do not repair an invented quote with an unrelated genuine sentence.
            genuine=[q for q in current if declared is None or isinstance(declared,str) and declared.strip("“”「」‘’") in scene and
                     (declared.strip("“”「」‘’") in q or q in declared)]
            literal=next((q for q in genuine if proper and accepts_teacher(q,subject)),None)
            anchor=None
            if not literal and proper and (not wanted or subject in wanted) and offered=={subject} and direct.issubset({subject}):
                prior_ok=not any(_barrier(line) for line in prior)
                prices=library_trade._prices(" ".join(prior+current))
                if prior_ok and all(price==100 for price in prices) and LESSON.search(quotes):
                    literal=next((q for q in genuine if ACCEPT.search(q)),None)
                    if literal:anchor=next(q for q in prior if subject in q and re.search(r"教|学|课程|会说",q))
            if not literal:
                if row:raise ValueError("导师的实际发言尚未证实这项授课约定，请先核对或省略这条记录。")
                continue
            # The saved receipt may quote the speech alone when the public
            # attribution is directly adjacent; the earlier anchor remains independent.
            if not work._npc_said(scene,literal,who):
                if row:raise ValueError("导师姓名与公开课约无法对应。")
                continue
            if not row:
                row={"kind":"teacher","name":who,"subject":subject};rows.append(row);keys[key]=row
            row["witness"]=literal
            if anchor:row["_anchor"]=anchor
            supply_line=next((line for line in current if _writing_supplies(line)),None)
            if supply_line:
                row["_supplies"]=["书写材料"]
                row["_supplies_witness"]=supply_line
            if work.course_start(quotes,state.get("minutes",0)) is not None:
                scheduled=next((line for line in current if work.course_start(line,state.get("minutes",0)) is not None),None)
                if scheduled and scheduled!=literal:row["_schedule_witness"]=scheduled
    return rows
