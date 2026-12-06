"""Track the last witnessed position of identifiable doors (DMG, local PDF p.95)."""
import re

from books import library


SOURCE = "dmg:r95-685"
# Unnamed doors are common at adjoining sites. A bare “门” cannot identify one.
DOOR = re.compile(r"(?:蓝漆|红漆|绿漆|黑漆|白漆|朱漆|褪色|包铁|镶铜|雕花|双扇|拱形|栅栏|铁皮|橡木|青铜|石砌|木栅|铁栅|东侧|西侧|北侧|南侧)(?:的)?(?:后|侧|小|大|木|铁|石|铜|栅|板|闸){0,3}门|(?:木板|铁栅栏|橡木板)门")
STATES = {
    "虚掩": (r"虚掩(?:着)?|半开(?:着)?|半掩(?:着)?|开着一条缝|停在半开(?:的)?(?:位置)?", r"掩成一条缝|留了(?:一道|一条)缝"),
    "敞开": (r"敞开(?:着)?|敞着|洞开|大开(?:着)?|开着|开了", r"推开|拉开|打开|敞开|吹开"),
    "关闭": (r"紧闭(?:着)?|关闭(?:着)?|关着|关上了|合拢(?:着)?|闭合(?:着)?", r"关上|合上|带上|掩紧|关严|推闭|关闭"),
}
UNCERTAIN = re.compile(r"如果|要是|除非|假如|也许|可能|似乎|仿佛|打算|准备|企图|尝试|试(?:图|着)|想要|能否|是否|能不能|即将|尚未|还没|没有|没能|未能|无法|不能|并未|别把|不要|并不|看不清|看不见|听说|回忆|记得|曾经|据说|之前|先前|原本|本来|想象|梦[里中见]|[？?]")
DIALOGUE = re.compile(r"“[^”]*(?:”|$)|「[^」]*(?:」|$)|\"[^\"]*(?:\"|$)", re.S)
BOUNDARY = re.compile(r"[^，,。！!？?；;\n]+[？?]?")
DOOR_PRONOUN = re.compile(r"(?:这扇门|那扇门|门扇|门板|木门|铁门|石门)")
MOTION = re.compile(r"(?:门扇|门板|木门|铁门|石门|扇门|门)(?:便|就|又|也|随即|随之|终于|慢慢|缓缓|轻轻|应声|吱呀一声|向[里内外]|往[里内外]|朝[里内外]){0,4}(?P<verb>荡开|推开|打开|敞开|摆开|弹开|合拢|合上|闭拢|关上|掩上)(?P<gap>(?:了)?(?:一道|一条|条|道)(?:窄)?缝(?:隙)?)?")
ACTOR = r"(?:你们?|我|他|她|它|对方|有人|门卫|看守|守卫|店主|老板|伙计|[\u3400-\u9fff]{1,10}(?:匠|婆|师傅|卫兵|学徒))"
GUIDE = """《城主指南》PDF第95页：沿用同一地点那扇门最后的实际状态，包括虚掩。回到铺口或进入屋里不会重置它。只有本轮确有人或物开关时才写出改变它的具体动作。站在店外若看不见里面的门，就只叙述看得到的部分；隔地回忆只用当时见闻。
当玩家观察或操作一扇能分辨的门时，若看到了结果，在场景中自然写清门名和最终位置；同时返回 door_notes:[{"name":"场景中的门名","position":"敞开|虚掩|关闭","witness":"含门名和结果的连续场景原句或P1","action":"若此次确实改变了门扇，填写同一见闻中导致变化的具体动作原话；否则留空"}]。新的门使用能在下次识别的门名。"""
POSITIONS = {
    "虚掩": r"(?:半开|半掩|虚掩)(?:着)?|停在(?:半途|半道|半路)|(?:才|只|推|开)到一半|(?:开|荡|推|留|露)[^，。；\n]{0,10}(?:条|道)(?:细|小|窄)?缝|开了一点",
    "关闭": r"紧闭|严丝合缝|合拢|关严|关上|关闭|闭合|关着|合上|带上|严严实实地合",
    "敞开": r"敞开|大开|敞着|(?<!半)开着|全开|推开|拉开|打开|洞开|荡开|让开",
}
TOUCH = re.compile(r"推|拉|送|带上|(?:往|向)回(?:一|轻轻)?带|合上|关闭|关上|掩|扳|甩|拨|踢|撞|吹|拽|拉动|开门")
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


def same_site(first, second):
    if not first or not second:
        return False
    suffix=r"(?:的)?(?:店堂|店内|铺内|屋内|门口|门前|门边|店门前|店门口)$"
    return first==second or re.sub(suffix,"",first)==re.sub(suffix,"",second)


def owner(known, place, name):
    if name in known.get(place,{}):
        return place
    possible=[p for p,doors in known.items() if same_site(p,place) and name in doors]
    return possible[0] if len(possible)==1 else place


def parts(scene):
    # Preserve the character offsets for a turn that leaves one site for another.
    narrative = DIALOGUE.sub(lambda m: " " * len(m[0]), scene)
    for sentence in re.finditer(r"[^。！？!?；;\n]+[？?]?",narrative):
        if re.search(r"如果|要是|除非|假如|回忆|记得|曾经|据说|梦[里中见]|[？?]",sentence[0]):
            continue
        yield from BOUNDARY.finditer(narrative,sentence.start(),sentence.end())


def observed(clause, name):
    if name not in clause or UNCERTAIN.search(clause):
        return None
    n = re.escape(name)
    prefix, _, tail = clause.partition(name)
    if re.search(r"(?:说|问|传言|猜测|写道)[：:]\s*$", prefix):
        return None
    matches = []
    for position, (static, action) in STATES.items():
        # An action must name the door and have actually taken place.
        before = re.search(rf"(?P<who>{ACTOR}|[\u3400-\u9fff]{{2,6}}?)(?:伸手|随手|亲手|缓缓|轻轻|用力|顺手)?(?:把|将)(?:那扇|这扇|一扇)?{n}(?:缓缓|轻轻|重新)?(?:{action})(?:了)?", clause)
        after = re.search(rf"(?P<who>{ACTOR}|[\u3400-\u9fff]{{2,6}}?)(?:伸手|随手|亲手|缓缓|轻轻|用力|顺手)?(?:{action})(?:了)?(?:那扇|这扇|一扇)?{n}", clause)
        passive = re.search(rf"{n}被(?P<who>{ACTOR}|[\u3400-\u9fff]{{2,6}}?)(?:缓缓|轻轻)?(?:{action})(?:了)?",clause)
        move = before or after or passive
        if move and not re.search(r"不|欲|会|要|待|请|让|劝|等|命令|想|帮忙|应当|应该",clause[:move.start()]+move["who"]) and not re.match(r"(?:以|之)?前|的话|吗",clause[move.end():]):
            matches.append((move.end(), True, position))
        resting = re.match(rf"(?:仍然|依旧|还是|仍旧|已经|正|一直|现在|此时|此刻|仍|是|就|便|着实|完全|微微|已经被|被)?(?:{static})(?!始|启)", tail)
        if resting:
            matches.append((len(prefix)+len(name)+resting.end(), False, position))
    if not matches:
        return None
    # e.g. 开着一条缝 is more specific than 开着.
    _, moved, position = max(matches, key=lambda x:(x[0],x[1]))
    return position, moved


def read_scene(draft, start, known):
    end = draft.get("location") or start
    depart = draft.get("_departed_scene") or {}
    scene = draft.get("observations") or ""
    referent = None
    last_motion = None
    for chunk in parts(scene):
        clause = chunk[0].strip()
        gap=referent and re.search(POSITIONS["虚掩"],clause)
        if not clause or "门" not in clause and not gap:
            continue
        if start != end and not depart:
            # A place change alone does not locate a door in either room.
            places = [p for p in (start,end) if p and p in clause]
            if len(places)==1:
                place=places[0]
            else:
                nearby=scene[max(0,chunk.start()-110):chunk.start()]
                arrived=re.search(r"你(?:们)?[^。？！\n]{0,35}(?:回到|返回|回到了|来到|抵达|走进|走回|走到|回到了)[^。？！\n]{1,30}[。，]",nearby)
                if not arrived or UNCERTAIN.search(arrived[0]) or DIALOGUE.search(arrived[0]):
                    continue
                if not any(n in clause for p,doors in known.items() if same_site(p,end) for n in doors):
                    continue
                place=end
        else:
            place = start if depart and chunk.start()<depart["split"] else end
        local={n for p,doors in known.items() if same_site(p,place) for n in doors}
        names = sorted(local | {m[0] for m in DOOR.finditer(clause)},key=len,reverse=True)
        mentioned=[n for n in names if n in clause and not any(n!=other and n in other and other in clause for other in names)]
        if len(mentioned)==1:
            referent = (place,mentioned[0],chunk.start())
        elif len(mentioned)>1 or re.search(r"另.{0,3}扇门|第二扇门|一旁的门|另外的门",clause):
            referent = None
        matched = []
        for name in names:
            if name not in clause or any(name in longer for longer in matched):
                continue
            result = observed(clause, name)
            if result:
                matched.append(name)
                if result[1]:
                    last_motion=(place,name,chunk.start())
                yield owner(known,place,name), name, *result, clause
        if matched or not referent or referent[0]!=place:
            continue
        _,name,offset=referent
        witness=scene[offset:chunk.end()].strip()
        if len(witness)>150 or "\n" in witness or UNCERTAIN.search(witness) or DIALOGUE.search(witness):
            continue
        pronoun=DOOR_PRONOUN.search(clause)
        if gap and re.search(r"推|送|拉|荡开|让开",witness) and not re.search(r"抽屉|窗|柜子|眼睛|嘴",clause):
            last_motion=(place,name,chunk.start())
            yield owner(known,place,name),name,"虚掩",True,witness
            continue
        if name not in clause and not pronoun:
            continue
        motion=MOTION.search(clause)
        if motion:
            position="虚掩" if motion["gap"] else "关闭" if motion["verb"] in ("合拢","合上","闭拢","关上","掩上") else "敞开"
            last_motion=(place,name,chunk.start())
            yield owner(known,place,name),name,position,True,witness
        elif pronoun and name not in clause:
            if result:=observed(clause,pronoun[0]):
                follows_motion=last_motion is not None and last_motion[:2]==(place,name) and last_motion[2]>=offset
                yield owner(known,place,name),name,result[0],result[1] or follows_motion,witness


def attested_notes(draft,start,known):
    notes=draft.get("door_notes",[])
    if not isinstance(notes,list):
        return
    scene=draft.get("observations","")
    paragraphs=[p.strip() for p in re.split(r"\n\s*\n",scene) if p.strip()]
    for note in notes[:8]:
        if not isinstance(note,dict):
            continue
        name,position,line,action=(note.get(k,"") for k in ("name","position","witness","action"))
        if not all(isinstance(t,str) for t in (name,position,line,action)) or not (2<=len(name)<=22 and "门" in name and position in POSITIONS):
            continue
        if name in {"这扇门","那扇门","一扇门","这道门","那道门","木门","门扇","门板","石门","铁门"}:
            continue
        if re.fullmatch(r"P[1-9]\d?",line) and int(line[1:])<=len(paragraphs):
            line=paragraphs[int(line[1:])-1]
        if not line or line not in scene:
            continue
        action=action.strip("。！？!?，, \n")
        if action and action in scene and action not in line:
            begin,finish=scene.find(action),scene.find(line)+len(line)
            if begin<scene.find(line) and finish-begin<=650:
                line=scene[begin:finish]
        narrative=DIALOGUE.sub("",line)
        physical=[m[0] for m in parts(narrative) if not UNCERTAIN.search(m[0])]
        other_doors={m[0] for m in DOOR.finditer(narrative) if m[0] not in name}
        if other_doors or not any(name in s for s in physical):
            continue
        # A freely written scene may say the door opened and then stopped ajar.
        # The last explicit position in the witnessed passage wins.
        explicit=[]
        for s in physical:
            if name not in s and re.search(r"店门|铺子?的门|另一(?:道|扇)门|外门|大门口",s):
                continue
            if re.search(r"窗|抽屉|橱柜|木箱|盒盖|嘴|眼睛",s) and "门" not in s:
                continue
            states=[(m.end(),len(m[0]),p) for p,pattern in POSITIONS.items() for m in re.finditer(pattern,s)]
            if states:
                explicit.append(max(states,key=lambda item:item[:2])[2])
        if not explicit:
            continue
        position=explicit[-1]
        if position=="敞开" and "虚掩" in explicit and not re.search(r"全开|完全敞开|推到底|重新推开",narrative):
            position="虚掩"
        moved=bool(action and action in narrative and TOUCH.search(action) and not UNCERTAIN.search(action))
        end=draft.get("location") or start
        split=draft.get("_departed_scene")
        place=start if split and scene.find(line)<split["split"] else end
        if start!=end and not split and start in line and end not in line:
            place=start
        yield owner(known,place,name),name,position,moved,line


def events(draft,start,known):
    # The typed final position can resolve a pronoun or a newly named fixture.
    # Keep independent events; replace only the same door's inferred summary.
    final={(p,n):(p,n,s,a,w) for p,n,s,a,w in attested_notes(draft,start,known)}
    for row in read_scene(draft,start,known):
        if row[:2] not in final:
            yield row
    yield from final.values()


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


def record(world, draft, start, turn):
    known = world.get("doors", {})
    epoch = str(world.get("epoch",0))
    for place,name,position,moved,line in events(draft,start,known):
        known = world.setdefault("doors", {})
        entry = known.setdefault(place, {}).setdefault(name, {"seen":{},"changes":[]})
        previous = entry.get("latest")
        if previous and previous["state"]!=position and not moved:
            continue
        fact = {"state":position,"witness":line,"turn":turn,"minute":world["elapsed"]}
        if not previous or previous["state"]!=position:
            entry["changes"].append(fact)
        entry["latest"] = fact
        if draft.get("_hero_saw_doors",True):
            entry["seen"][epoch] = fact


def migrate(world):
    if "doors" in world:
        return
    world["doors"]={}
    for row in world.get("memories",[]):
        source=row.get("source","")
        if not row.get("visible") or not source.startswith("本次亲历 · "):
            continue
        place=source.removeprefix("本次亲历 · ").strip()
        if place and "门" in row.get("text",""):
            past={"doors":world["doors"],"epoch":row.get("epoch",0),"elapsed":row.get("time",0)}
            record(past,{"location":place,"observations":row["text"]},place,row.get("action"))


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
