"""Preserve the player's chosen observation point in scenes without actual displacement."""
from engine import rules_effects
from engine import rules_message
from engine import rules_web
import math
import re

_QUOTED=re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|"[^"]*"|‘[^’]*’')
_HOLD=re.compile(r"(?:留|待|停|站|蹲|守|坐|趴)(?:着)?在(?:原地|原处|原位|这里不动)|(?:原地|原处)(?:不动|站定|等着|等候|站着|蹲着)|(?:双脚|两脚|脚下|脚步).{0,5}(?:不动|没动|留在原处|留在刚才的地方)|(?:不|别)(?:再)?(?:移动脚步|挪(?:动)?(?:脚步|一步|位置)|移动位置|离开原地|往前走|前进一步)")
_AVOID=re.compile(r"(?:不|别|不要)(?:再|会|去|主动|继续)?(?:靠近|接近|走近|往前走|向前走|上前)")
_OTHER=re.compile(r"(?:让|叫|命令|嘱咐|告诉|劝|叮嘱|指挥|示意|要求|提醒|希望)(?:队友|同伴|其他人|他们|她们|他|她|它|你|.{1,6})(?:先|都|暂时|自己)?$|(?:同伴|队友|伙伴|守卫|他|她|它|向导|地精|商人|他们|你们)(?:仍|就|会|先|继续|要)?$")
_MOTION=re.compile(r"(?:迈|跨|踏|挪|移|上前)[了出开]?(?:半|[一二两三几数]|\d+)?步(?:走|靠|往|朝|向|到|来到|接近|近)?|(?:走|跑|挪|移步|踱|溜|蹑行|爬)(?:了|上)?(?:向|近|到|进|入|上前|过去|去|(?:[一两二三几数]|\d+)步)|迈开(?:步子|步伐)|(?:往前|向前|向后|往后|朝前|上前)(?:迈|跨|踏|挪|走|行进)|(?:快步|悄步|蹑手蹑脚|蹑足)(?:靠近|接近)|(?:上前|靠近|接近|来到|后退|退回|退开)")
_ADVERB=r"于是|随即|接着|然后|随后|转而|又|先|再|便|就|已经|主动|干脆|终于|慢慢地?|小心地?|轻轻地?|悄悄地?|快步|径直|朝前|向前|向后|往前|往后|仍然|仍|依然|继续|也|缓缓|一点点|直接"
_INTRO=re.compile(r"(?:(?:"+_ADVERB+r")\s*){0,5}(?:(?:沿着?|顺着|从|向|朝|往)[\w·]{1,10})?(?:(?:"+_ADVERB+r")\s*){0,4}")
_OTHER_ACTION=re.compile(r"守卫|同伴|队友|伙计|向导|商人|地精|弓手|身影|人影|树叶|落叶|叶片|叶子|水流|影子|脚步声|来人|货车|马匹|他们|她们|对方|它|他|她")
_DENIAL=re.compile(r"不|没|未|无需|无须|无意|并非|避免|禁止|拒绝|何必|打算等|想起|回想|刚才曾|刚才已经|似乎要|看起来像|也许|仿佛要|(?:可以|能够|必须|需要|只能|得|得先|将会|想要|问你|是否|假设|如果|要是|除非|倘若|否则|要不要|要不|要么|选择|准备|正要|打算|将要|就要|想象|设想|等到)")
_SENSORY=re.compile(r"听|声|辨音")
_MEASURE=re.compile(r"观察|打量|看(?:看|一看)|辨别|辨认|确认|留意|听听|倾听|听一听")


_THROW=re.compile(r"抛|扔|掷|投(?:出|入|进|到|向|过去)|丢(?:出|到|进|入|向|过)|甩(?:出|给)|弹(?:出|向)|扬手(?:一送|送出)|(?:甩腕|挥手|扬手|离手|脱手)[^，。！？]{0,10}(?:飞出|飞向|划过|送出)")
_HAND=re.compile(r"(?:放|搁|递|塞|插)(?:在|到|上|给|进|入|过去|向)|轻放|轻搁")
_UNREACHABLE=re.compile(r"够不(?:着|到|上)|够不到|无法(?:触及|够到)|触不(?:到|及)|(?:超出|超越).{0,8}(?:臂展|手臂|手能及)|(?:伸手|手臂|指尖|手指).{0,7}(?:还差|仍差|离.{1,7}还)")
_RELEASE=re.compile(r"松(?:开)?(?:了)?(?:手|手指|指头)|任其(?:落|滑)下|让它(?:落下|掉下)|撒手|放开(?:手指|手掌)")
_HORIZONTAL=re.compile(r"(?:相隔|相距|隔着|隔了|离.{0,8}还?有|相差|距离.{0,5})(?:好|大约|约)?[数几半一二两三四五六七八九十\d]+(?:步|尺|米)|横向|横隔")
_VERTICAL=re.compile(r"正下方|正上方|从.{0,8}(?:桥上|桥面|栏杆上|井沿|窗台)|(?:水面|目标|对方|容器|篮子)就在.{0,8}(?:下方|脚下)")
_LANDED=re.compile(r"(?:落|掉|滑|飘|漂|沉|触|滑|接|滚|掉)(?:在|到|进|入|向|上)|(?:被|顺着|随着|随即).{0,8}(?:水流|溪水|流去|风带)|(?:被对方接住|对方接过|响起落水声|水花溅起)")
def _affirmed(pattern,text):
    for chunk in re.split(r"[，。！？；,!?;]",_QUOTED.sub("",text)):
        if re.search(r"如果|假如|若是|除非|要是|可以选择|是否|请选择|要不要|如果愿意",chunk):continue
        for match in pattern.finditer(chunk):
            if not re.search(r"(?:不|没|未|别|无须|不要|不用|不能|可以|打算|需要|应该|只有|能否|要么|还是|要不要)(?:去|再|直接|亲手|自己|轻轻|把.{1,8}|将.{1,8})?$",chunk[:match.start()]):
                return True
    return False


def _interaction(text,scene,clauses):
    throw=_affirmed(_THROW,text);hand=_affirmed(_HAND,text)
    if not (hand or throw):return
    hero_actions="，".join(clauses)
    performed_throw=_affirmed(_THROW,hero_actions)
    if throw and not performed_throw and _affirmed(_RELEASE,hero_actions) and _LANDED.search(scene):
        raise ValueError("玩家明确选择从原处投掷。请按物件从手中抛出后的轨迹和实际结果叙述，保留所选手法。")
    if hand and not throw and performed_throw:
        raise ValueError("玩家选择伸手放置或交付。若需要投掷，请先停在够不到的位置，让玩家决定。")
    if hand and not throw and _UNREACHABLE.search(scene) and _affirmed(_RELEASE,hero_actions) and _LANDED.search(scene):
        if _HORIZONTAL.search(scene) or not _VERTICAL.search(scene):
            raise ValueError("场景说伸手够不到。松手只能让物件向下掉；目标与手之间有横向距离时，请停在未完成的动作上，让玩家决定是否抛过去。")

def constraint(text):
    """Return the player's own explicit limit; dialogue and orders for others do not count."""
    plain=_QUOTED.sub("",text or "")
    clauses=re.split(r"[，,。！!？?；;\n]",plain)
    # Orders such as “走到树下，然后留在原地观察” explicitly permit a move.
    if any(re.match(r"(?:然后|随后|接着|之后|最后)?(?:我|我们)?(?:先|再|然后|接着|随后|直接|主动)?(?:走到|走向|迈步|跑到|折回|退到|绕到|前往|返回|往前走)",c.strip()) for c in clauses):
        if not re.search(r"如果|假如|要是|能否|是否",plain):return ""
    mode=""
    for chunk in clauses:
        for pattern,limit in ((_HOLD,"hold"),(_AVOID,"avoid")):
            for m in pattern.finditer(chunk):
                head=chunk[:m.start()]
                if re.search(r"(?:如果|假如|倘若|要是|假设|说过|刚才|先前|之前|过去|为什么)",head):continue
                if re.search(r"(?:我问|我(?:对|跟).{1,8}说|让我看看.{0,4}是否)",head):continue
                if _OTHER.search(head) and not re.search(r"(?:而我|至于我|我自己|我本人|我俩|我们)(?:先|就)?$",head):continue
                if limit=="hold" and m[0].startswith("留"):
                    # “留在原处” also takes objects and other subjects. Enforce it
                    # only when the implied or named subject is clearly the player.
                    prefix=re.split(r"(?:至于我|而我|但我)",head)[-1].strip()
                    if not re.fullmatch(r"(?:这次|此时|随后|然后|暂时|最后)?(?:我自己|我本人|我们|我俩|我|咱们|自己)?(?:本人|自己|两人|都|也|先|就|决定|选择|仍然|仍|继续|暂时|坚持|还是|只|要|一起)*",prefix):
                        continue
                if limit=="hold":return limit
                mode=limit
    return mode


def observation(text):
    if re.search(r"资料|规则|记忆|交易|买卖|钱|价格|工作|奖励|领赏|道具|武器|攻击|投石索|射击|人物卡|法术|职业|经验|约定|账|施展|制造|制作|治疗|暗号|陷阱|地图|侦测",text):return False
    return bool(constraint(text) and _MEASURE.search(text))


def guidance(text):
    mode=constraint(text)
    if not mode:return {}
    cue=("按玩家选定的观察点写动作和地点。原地能伸手、俯身、转身；够不到的动作应停在选择处，投掷或走近由玩家决定。"
         if mode=="hold" else "保留玩家与目标的距离，只叙述不用走近即可完成的动作；够不到就停在可选办法处。")
    if _affirmed(_THROW,text):cue+="本次明确选择投掷，从手中抛出后才写轨迹和落点。"
    elif _affirmed(_HAND,text):cue+="本次选择伸手放置或交付；先确定目标够得着。松手只会下落，有横向距离则停在选择处，请玩家自己决定下一步。"
    if _SENSORY.search(text):
        cue+="听不清的声音可写实际听感。声源、方位或距离须来自当前地点的书摘、既有世界事实或本轮成功辨认；自创环境声不能充当既定模组线索。"
    return {"玩家指定的观察位置":cue}


def _position(state):
    hero=state.get("party",{}).get("hero",{})
    combat=state.get("combat",{})
    pos=combat.get("positions",{}).get("hero") if combat.get("active") else None
    return hero.get("travel_location") or state.get("scene_location"),pos


def _moved(ctx,after):
    if not after:return False
    before=ctx.get("权威角色与战局",{})
    a,b=_position(before);c,d=_position(after)
    if a and c and a!=c or b is not None and d is not None and b!=d:return True
    prior=before.get("travel",{}).get("hero_last",{})
    leg=after.get("travel",{}).get("hero_last",{})
    return bool("hero" in leg.get("party",[]) and leg.get("sequence",0)>prior.get("sequence",0) and leg.get("distance_miles",0)>0)


def _hero_clauses(scene,name):
    heroic=True
    spoken=_QUOTED.sub("",scene)
    for sentence in re.findall(r"[^。！？!?；;\n]+[。！？!?；;]?",spoken):
        if sentence.rstrip().endswith(("？","?")):continue
        choice=False
        for part in re.split(r"[，,：:]",sentence.rstrip("。！!；;")):
            part=part.strip()
            if not part:continue
            if re.search(r"你(?:可以|能|要|愿意)选择|(?:有|以下)(?:两|三)种办法|供你选择",part):choice=True
            if choice:continue
            you=re.match(r"(?:(?:此时|随后|然后|于是|接着|而|但)\s*)?(?:你们|你|"+(re.escape(name) if name else r"(?!)")+r")",part)
            if you:
                heroic=True;body=part[you.end():]
                if re.match(r"(?:的|面前的|眼前的)(?:同伴|伙伴|守卫|队友)|(?:看见|看到|看着|注意到|听见|听到)(?:一名|一个|那名|这名|那只)?(?:对方|守卫|地精|同伴|队友|他|她|它)",body):heroic=False
            else:
                body=part
                if _OTHER_ACTION.match(body):heroic=False
            if heroic:yield body


def _narrated_step(clauses):
    for body in clauses:
        for m in _MOTION.finditer(body):
            prefix=body[:m.start()]
            if m.group().startswith(("走","迈","踏","挪","跨","跑","踱")):
                prefix=re.sub(r"^(?:站起身来?|站起|起身|弯腰|直起身来?|俯下身|俯身)(?:后)?","",prefix)
            if len(prefix)>45 or _DENIAL.search(prefix) or not _INTRO.fullmatch(prefix):continue
            # A body part can move freely without the hero stepping.
            if re.match(r"(?:原地踏步|站在|伸手|侧身|俯身|弯腰|把|将|看见|看着|听见|听到)",prefix):continue
            yield m.group(),body[m.start():]


_ROUTE_STUDY=re.compile(r"(?:辨认|辨别|判断|评估|观察|勘察|勘查|检查|检视|寻找|找出|找|辨明|商量|确认|规划).{0,34}(?:路线|渡口|浅滩|落脚点|涉水点|涉水处|过河点|通路|退路|走法|哪条路|如何过去|哪里能过|怎么过河|哪里能下脚|水纹)")
_SET_OFF=re.compile(r"(?:^|[，,。；;！!\n]|就|随即|直接|接着|随后|并且|然后|并|一边|同时)(?:我(?:们|俩)?|全队|咱们|两人|大家)?(?:一起|也|就|愿意|决定|开始|先|试着){0,3}(?:(?:沿着?|从|循着|按).{1,16})?(?:穿过|过河|渡河|涉水|过桥|渡过去|走过去|踩过去|动身|出发|往前走|踏上|走到|绕到|穿行|摸过去|上路|步行|跋涉|边走边)")
_FIRST_MOVE=re.compile(
    r"(?:^|[，,。；;！!\n])\s*(?:(?:我(?:们|俩)?|咱们|两人|大家|全队)(?:(?:和|跟|带着?|领着?|陪着?|与)[^，。；！？,;!?]{1,12}?)?)?"
    r"(?:一起|现在|决定|先|径直|直接|已经|就|便|结伴){0,4}"
    r"(?:赶往|前往|赶到|抵达|走到|走上|走下|走近|去到|来到|踏上|移到|下到|上到|到达|到(?!底|时候|哪里|哪儿)|"
    r"(?:走|迈|挪|跑|前进|移动)(?:了|上|近|约|大约)?[一二两三四五六七八九十几百\d]+(?:步|米|尺)|"
    r"(?:向|往|朝|沿着?)[^，。；！？,;!?]{1,16}?(?:走|前进|移动|行进|迈|挪|跑))")
_CROSSED=re.compile(r"(?:你(?:们)?|两人|二人|队伍|大家|两个人)(?:沿|顺着|循着|从|往|一起|已经|成功|开始|踏|迈|走|终于|随后|小心|蹚|涉|跨|进入|抵达|登上|到达).{0,58}(?:踏(?:入|上)|踩过去|走过去|涉过|蹚过|穿过|走到|来到|过了河|到了对岸|抵达对岸|上了对岸)|(?:脚下已经|你们现在|此刻你们|你们已(?:经)?)(?:站在|到了|抵达|到达|进入).{0,12}(?:对岸|彼岸|中段|河中|浅滩中)")


def route_study(text):
    plain=_QUOTED.sub("",text)
    study=_ROUTE_STUDY.search(plain)
    if not study:return False
    # A separately declared approach may occur before the inspection. An
    # imagined route or decision about movement after looking stays pending.
    approaches=_FIRST_MOVE.finditer(plain[:study.start()])
    return not (_SET_OFF.search(plain) or any(not re.search(r"不|没|能否|是否|如果|假如|打听|考虑|商量|讨论",m[0]) for m in approaches))


def speaker_distance(ctx,state):
    key=ctx.get("权威角色与战局",{}).get("交谈对象编号")
    if not key or not state:return None
    if key not in rules_effects.all_units(state) or "hero" not in state["party"]:return None
    if rules_web.place_of(state,key)!=rules_web.place_of(state,"hero"):return None
    try:
        return math.dist(rules_message.position(state,key),rules_message.position(state,"hero"))
    except ValueError:
        return None


def validate(draft,ctx,after=None):
    reconcile_return(draft,ctx,after)
    distance=speaker_distance(ctx,after)
    if distance is not None and distance>5:
        name=ctx["权威角色与战局"]["这次交谈的双方"][-1]
        near=re.compile(re.escape(name)+r"(?:就|正|仍|还)?(?:站|坐|蹲|跪|缩|趴|伏)?在你(?:的)?(?:脚边|脚旁|脚下|身旁|手边)")
        if _affirmed(near,draft.get("observations","")):
            raise ValueError(f"{name}与主角相距{distance:g}尺。请按结算后的位置描写交谈。")
    text=ctx.get("输入","");limit=constraint(text)
    if route_study(text) and not _moved(ctx,after):
        place=ctx.get("当前地点")
        crossed=False
        for sentence in re.split(r"[。！？!?；;\n]",_QUOTED.sub("",draft.get("observations",""))):
            if re.search(r"若|如果|可以|只要|打算|能否|是否|尚未|还没|并未|没有|要不要|准备好|似乎能|才能|能够",sentence):continue
            if _CROSSED.search(sentence):crossed=True;break
        if (place and draft.get("location",place)!=place) or crossed:
            raise ValueError("玩家选择勘察通路，此轮仅找到或未找到走法。留在 "+str(place or "原观察地点")+"，将是否踏上路线交还玩家；记事也只保存已获知的线索。")
    if not limit or _moved(ctx,after):return
    place=ctx.get("当前地点")
    if limit=="hold" and place and draft.get("location",place)!=place:
        raise ValueError("玩家决定留在原处，本轮没有已结算的移动。请保留地点 "+place+"，在原处描写能完成的尝试。")
    hero=ctx.get("权威角色与战局",{}).get("party",{}).get("hero",{})
    clauses=list(_hero_clauses(draft["observations"],hero.get("name","")))
    _interaction(text,draft["observations"],clauses)
    for verb,detail in _narrated_step(clauses):
        if limit=="avoid" and re.search(r"后退|退回|退开|向后|往后|离开",detail):continue
        raise ValueError("玩家指定了观察位置，本轮没有实际位移。请删除代主角“"+detail[:14]+"”的动作。只写从原位能做、能察觉的事；若手够不到，说明距离或请玩家选择是否投掷。")


def _nearby_visited(ctx,origin):
    places={s.get("location","") for s in ctx.get("主线与人物",{}).get("最近主线锚点",[])}
    places.update(s["source"].removeprefix("本次亲历 · ") for s in ctx.get("世界档案",[])
                  if s.get("visible") and s.get("source","").startswith("本次亲历 · "))
    places.discard(origin)
    # Require actual evidence that the two labels share a local setting.
    return {p for p in places if isinstance(p,str) and len(p)>=2 and (re.match(re.escape(p)+r"(?:旁|边|附近|外|内|·)",origin)
            or "·" in p and "·" in origin and p.split("·")[0].strip()==origin.split("·")[0].strip())}


_LATER_MOVE=re.compile(r"又(?:折返|赶往|跑去|回到)|继续(?:前往|赶路|出发)|接着(?:去|走|前往)|随后(?:去|前往|赶往)|离开(?:了)?(?:此处|那里)")
_NOT_ARRIVED=re.compile(r"(?:还没|尚未)(?:到|抵达|进门)|仍在途中|在半路|半途被|未能回到")
_AGAIN=r"(?:走回(?:到)?|折返(?:到|至)?|返回(?:到)?|回到|回)(?:了)?"
_HOW=r"(?:(?:已经|徒步|步行|原路|转身|独自|径直|沿着?(?:原路|这条路|(?:[这那一]条)?(?:窄|小|民|旧|长)?(?:路|巷子?|街道))))*"
_BYE=r"(?:道(?:了)?别(?:后)?|告别(?:后)?)?"
_OUTSIDE=r"(?:(?:所在的?|旁边的?|边上的?|外面的?|门前的?|门口的?|那条|这条)(?:那条)?(?:大街|街道|小巷|街口|广场))"


def reconcile_return(draft,ctx,after):
    """Reconcile one explicitly completed local return with a stale final-place field."""
    draft.pop("_departed_scene",None)
    old=ctx.get("当前地点","");where=draft.get("location")
    if not old or not where or _moved(ctx,after):return
    requested=_QUOTED.sub("",ctx.get("输入",""))
    if not re.search(_AGAIN,requested):return
    scene=draft.get("observations","")
    masked=_QUOTED.sub(lambda m:" "*len(m[0]),scene)
    destinations=_nearby_visited(ctx,old)
    for dest in destinations:
        in_transit=(isinstance(where,str) and where.startswith(old.split("·")[0]) and
                    re.search(r"(?:途中|路上|半路)$",where))
        # Match the same explicit name on both sides. Short names must identify
        # just one previously visited nearby location (e.g. 货栈 -> 无冬城货栈).
        for n in range(len(dest)):
            alias=dest[n:].strip(" ·")
            if len(alias)<2 or sum(p.endswith(alias) for p in destinations)!=1:continue
            if in_transit and not re.search(_AGAIN+re.escape(alias)+r"(?:的)?(?:途中|路上|半路)$",where):continue
            endpoint=r"(?:先前的|原来的)?"+re.escape(alias)+r"(?=[。；;！!，,\n]|$)"
            user=re.search(r"(?:^|[，,；;。\n])(?:随后|然后|最后|接着)?(?:我(?:们)?)?"+_BYE+_HOW+_AGAIN+endpoint,requested)
            if not user or re.search(r"去|走|回|赶往|折返|抵达|前往|离开|出城|动身|上路|驶|飞往",requested[user.end():]):continue
            clause=re.split(r"[。！？!?；;\n]",requested[:user.start()])[-1]
            if re.search(r"如果|除非|万一|要是|只有|倘若|若是|假如",clause):continue
            nearby_endpoint=r"(?:先前的|原来的)?"+re.escape(alias)+r"(?P<outside>"+_OUTSIDE+r")?(?=[。；;！!，,\n]|$)"
            narrator=re.search(r"(?:^|[。！？!\n])\s*(?:随后|然后|于是)?你(?:们)?"+_BYE+r"[，,]?"+_HOW+_AGAIN+nearby_endpoint,masked)
            if not narrator:continue
            outside=narrator["outside"]
            street=dest+"旁"+re.search(r"大街|街道|小巷|街口|广场",outside)[0] if outside else None
            if where not in (old,dest,street) and not in_transit:continue
            tail=masked[narrator.end():]
            hero=ctx.get("权威角色与战局",{}).get("party",{}).get("hero",{}).get("name","")
            if any(_LATER_MOVE.match(c) or re.match(r"(?:再|又|随后|然后)(?:走|去|到|出|进|离|返|回)",c) for c in _hero_clauses(tail,hero)):continue
            if re.search(r"跟着你|跟随你|与你同行|与你一起|[「“]",scene[narrator.end():]):continue
            if not in_transit and _NOT_ARRIVED.search(tail):continue
            if street and not in_transit:
                draft["location"]=street
            elif where==old:draft["location"]=dest
            draft["_departed_scene"]={"place":old,"split":narrator.start()}
            return


def earlier_updates(world,draft):
    """An agreement made before leaving a shop belongs to that established shopkeeper."""
    departure=draft.get("_departed_scene")
    if not departure or world.get("location")!=departure["place"]:return []
    before=draft["observations"][:departure["split"]]
    people=world.get("people",{});early=[]
    for row in draft.get("npc_updates",[]):
        name=row.get("name","")
        history=people.get(name,{}).get("history",[])
        if name and name in before and history and history[-1].get("place")==departure["place"] and row.get("field") in {"承诺","关系","性格","知识","变化"}:
            early.append(row)
    return early
