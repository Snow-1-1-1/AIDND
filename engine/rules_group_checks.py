"""PHB 175. Resolve a shared task using each participant's own ability check."""
from engine import checks
from engine import initiative
from engine import rules_beasts
from books import catalog as rules_catalog
from engine import rules_effects
import re

from engine.rules_contests import role


SOURCE="phb:r175-1077"
COOP="phb:r175-832"
WORD=re.compile(r"(?:团体|团队|全队|集体)(?:的|一起|共同|进行|作出|作|做)?(?:属性|力量|敏捷|体质|智力|感知|魅力)?\s*(?:[（(][^）)]{1,8}[）)])?\s*检定|各(?:自)?掷.{0,12}(?:一半|半数).{0,12}(?:全队|大家)")
SEPARATE=re.compile(r"各走各的|各查各的|各自(?:去|先)?(?:调查|查探|搜寻|搜索|走访|行动|找线索)|分(?:头|开)(?:去|各自)?(?:调查|查探|搜查|搜索|走访|行动)|互不通报|各自的(?:发现|线索|结果)|各(?:算|记)各的")
DEFERRED=re.compile(r"(?:不(?:作|做|用|需要|进行)|不要(?:做|作)?|取消|无须|无需|暂缓).{0,8}(?:团体|团队|集体).{0,10}检定|(?:团体|团队|集体).{0,10}检定.{0,7}(?:留到|放到|改到|下次再|明天再)|(?:明天|改天|下次|以后)再.{0,9}(?:团体|团队|集体).{0,10}检定")
SEQUENCE=re.compile(r"然后|接着|随后|之后|再一起|再共同")
CONTINUOUS=re.compile(r"(?:同时|一直|持续|始终|一起|一同|共同|合力).{0,9}(?:扶住|撑住|托住|稳住(?!自己|各自|重心|身体|身形|身子|脚步|脚跟|阵脚|平衡)|顶住|抓紧|举着|抬起|抬着|推着|拉住|抵住|举起|维持|保持阵形)|(?:谁都|两人都|任何人都).{0,4}不能松手")
ASSENT=re.compile(r"答应|愿意|同意|配合|加入|一起帮|也来帮")
UNCONFIRMED=re.compile(r"如果|假如|倘若|要是|一旦|只要|万一|除非|假设|可能|也许|或许|看来会|恐怕|随时会|将要|即将|还没|没有|未曾|尚未|并未|并没有|会不会|能否|是否|据说|听说|转述|转告|复述|回忆|先前|上次|昨天|昨日|当年|曾经|以前|之前|[？?]")
REFUSAL=re.compile(r"拒绝|反悔|作罢|取消|不(?:想|要|打算|会|能|肯|愿|同意|再|配合|加入)|别算上我")
EVENT=re.compile(r"下沉|沉下去|塌陷|坍塌|崩塌|断裂|折断|断开|碎裂|倾覆|倾斜|倾倒|坠落|落下|砸下|滑落|滑塌|松脱|裂开|裂了|塌了|涌入|涌来|冲来|卷来|冲垮|冲倒|漫过|暴涨|涨起|刮起|掀起|熄灭|炸响|炸开|爆裂|爆发|震动|震颤|晃动|摇晃|摇动|翻滚|轰鸣|响起|传来|逼近|袭来|扑来|扑向|撞上|撞向|(?:突然|忽然|猝然|骤然|猛然|猛地|刹那间|霎时)[^，。；]{1,16}")
ANTICIPATED_EVENT=re.compile(r"(?:会|将|快要|怕要|好像要|差点|几乎|并非|不像|不是|未见|并未见).{0,6}(?:"+EVENT.pattern+")")
REACTION=re.compile(r"平衡|站稳|稳住(?:脚步|脚跟|重心|身体|身形|身子)|稳住自己|免于|避免|不被|免遭|稳住阵脚|辨清|辨明|察觉|留意到|及时发现|能否听见|能否看见|避开|躲开|闪开")
WORK=re.compile(r"查看|检查|检视|勘察|调查|搜索|搜查|修理|修补|抬起|撑住|扶住|托住|举起|推开|拉开|拆除|搭建|绘制|商议|交涉|谈判|盘问|拾取|开锁")
SENTENCE=re.compile(r'(?:[^。！？!?；;\n“「"”」]|“[^”]*”|「[^」]*」|"[^"]*")+(?:[。！？!?；;]+|(?=\n|$))')
SCHEMA=("group_check:当整组一起成功或失败时使用。members列实际参加者ID（可给{actor,advantage,sense}），"
        "另给共同的ability、可选skill或tool、dc和具体reason。每人各用自己的修正掷骰，至少半数成功则全体成功。"
        "帮助一名主事者、独立观察、争同一件物品、区域豁免分别适用其他规则。"
        "其他阵营的具名参与者须在agreements:{ID:该生物同意为此事合作的现场连续原句}中给出实际见证。先攻中主动任务由成员轮流各花动作：首次group_check传入正在行动的actor，之后group_join仅传actor及可选task编号。"
        "须持续同时用力或保持配合直至结算的任务传continuous:true；已经留下的调查成果可以保留。"
        "若当前现场刚发生外来事件，整组即时察觉或维持平衡等可另给trigger，引用最近一次本人目击的实际变化。每一事件只触发一次。商量、推测、主动搜查或持续用力须照常花动作。")


def moment(state):
    combat=state.get("combat",{})
    return [state.get("minutes",0),combat.get("round") if combat.get("active") else None,
            combat.get("index") if combat.get("active") else None]


def scene_witnesses(recent,state,place):
    """Read full source sentences before dialogue truncation, keeping only the current hero's public observations."""
    hero=state.get("party",{}).get("hero",{}).get("id")
    if not hero or not place:return []
    records=[]
    latest_scene=True
    last_reply=next((m for m in reversed(recent) if m.get("role")=="assistant"),None)
    for m in reversed(recent):
        if m.get("role")!="assistant" or not m.get("scene_place"):continue
        if m["scene_place"]!=place:break
        latest=latest_scene
        latest_scene=False
        if m.get("witnessed_for",{}).get("hero")!=hero or m.get("scene_relay") or not m.get("action_id"):continue
        viewers=[k for k,i in m["witnessed_for"].items() if state["party"].get(k,{}).get("id")==i]
        text=m["text"]
        # Older public messages sometimes prefixed a risk paragraph before narration.
        start=m.get("scene_offset",text.find("\n\n")+2 if "\n\n" in text else 0)
        if m.get("withheld"):
            own=m.get("individual_accounts",{}).get("hero",{})
            if own.get("id")!=hero or not own.get("text"):continue
            text=own["text"];start=0;viewers=["hero"]
        if not isinstance(start,int) or not 0<=start<=len(text):continue
        for match in reversed(list(SENTENCE.finditer(text[start:]))):
            line=match[0].strip()
            if not (ASSENT.search(line) or REFUSAL.search(line) or latest and EVENT.search(line)):continue
            records.append({"id":m["action_id"],"offset":start+match.start(),"line":line,"viewers":viewers,
                            "current":latest and ("scene_moment" in m or m is last_reply) and m.get("scene_moment",moment(state))==moment(state),
                            "moment":m.get("scene_moment",moment(state))})
    return records


def _trigger(state,op,context,keys,reason,continuous):
    trigger=checks.string(op["trigger"],"引发即时团体检定的已发生事件",180).strip("。！! ")
    checks.require(len(trigger)>=4 and not continuous and not WORK.search(reason)
              and REACTION.search(reason),"主动调查或持续工作须在本人回合行动。即时检定需要说明对现场事件的直接反应。")
    request=(context or {}).get("request","")
    checks.require(not re.search(r"(?:我(?:们)?|全队|大家|一起|主动)(?:先|要|去|一同|仔细|开始|试着|来|实际|都)*(?:"+WORK.pattern+")",request)
              or REACTION.search(request),"玩家提出的主动工作仍须在本人回合花动作。")
    party_roles=set(keys).intersection(state["party"])
    for w in (context or {}).get("group_witnesses",[]):
        if not isinstance(w,dict) or not w["current"] or w["moment"]!=moment(state) or not party_roles.issubset(w["viewers"]):continue
        line=w["line"]
        if (trigger not in line or UNCONFIRMED.search(line) or ANTICIPATED_EVENT.search(line) or ASSENT.search(line) or REFUSAL.search(line)
                or re.search(r'[“「"]|说|提醒|警告|声称|告诉|喊道|表示|仍在|仍然|继续|依旧|一直|还在|早已|并不|尚不|不会|并非|仿佛|好像|猜测|当心|小心|免得|说不定',line)):continue
        if not EVENT.search(trigger):continue
        event=[w["id"],w["offset"]]
        checks.require(not any(row.get("group_trigger_event")==event for row in state["rolls"]),"此处同一现场事件已经结算。")
        return event
    raise ValueError("即时团体检定须来自本人及参与队员当前同时亲历的外在变化。主动工作须由每个成员在本人回合行动。")


def _agreed(name,quote,records,reason):
    from books import library
    task=re.sub(WORK.pattern+r"|一起|一同|亲自|仔细|合力|共同|大家|两人|我们|帮助|协助|彼此|行动|合作|进行|任务|[的是和与]"," ",reason)
    words={w for w in library._terms(task) if len(w)>=2}
    if not any(w in quote for w in words):return False
    for record in records:
        line=record if isinstance(record,str) else record["line"]
        if name not in line:continue
        if (REFUSAL.search(line) and line.lstrip().startswith(name) and
                (any(w in line for w in words) or re.search(r"反悔|别算上我|退出|不再(?:加入|配合|帮忙)|取消(?:合作|约定)",line))):return False
        assent=ASSENT.search(line)
        if not assent:continue
        subject=re.split(r'[，“「："：,]',line[:assent.start()])[-1].strip()
        if name not in subject and not re.fullmatch(r"(?:我|我们)?(?:也|会|都|现在|当然|可以|就|明确|当即|确实)*",subject):continue
        if (quote in line and name in quote and ASSENT.search(quote) and not UNCONFIRMED.search(line)
                and not REFUSAL.search(line) and re.match(r"^(?:(?:你们?|大家)(?:看到|看见|听到|听见))?"+re.escape(name),line)
                and not re.search(r"转述|转达|复述|问道|问你|询问|转告|据说|他愿意|她愿意|他们愿意",line)):
            return True
    return False


def shared_task(text):
    return bool(re.search(r"我们|全队|全组|大家|两人|我和|我跟",text) and
                re.search(r"互相补足|共同承担|一起成败|同进同退|合起来判断|一起成功.{0,5}一起失败|半数.{0,5}通过|一条.{0,9}(?:全队|大家|我们俩?).{0,6}(?:走|通过)|全队.{0,6}能否一起",text)
                and not re.search(r"争夺|比试|看谁|比赛|各走各的|互不通报",text))


def requested(text):
    return bool((WORD.search(text) or shared_task(text)) and not _individual_only(text)
                and not re.search(r"假如|查规则|只想了解|先不|别掷|上次|刚才|怎么判|规则怎么|如果(?:将来|下次|过几天)",text))


def _individual_only(text):
    negative=DEFERRED.search(text)
    if not negative and not SEPARATE.search(text):return False
    if (not negative and re.search(r"同一(?:件|个|项|处|扇|座|块)",text) and
            re.search(r"共同成败|全队一起成败|至少半数.{0,6}(?:成功|通过).{0,12}(?:全队|大家|整队)",text)):
        return False
    # A second, expressly chosen group activity can follow independent work.
    # Exchanging the individual findings later does not merge their rolls.
    return not any((WORD.search(part) or CONTINUOUS.search(part)) and not DEFERRED.search(part)
                   for part in SEQUENCE.split(text)[1:])


def members(state,op):
    raw=op.get("members",[])
    if not isinstance(raw,list):return []
    return [role(state,x.get("actor") if isinstance(x,dict) else x) for x in raw]


def source_op(state,op):
    if op.get("op")!="group_join":return op
    key=role(state,op.get("actor","hero"))
    for name,t in state["combat"].get("group_checks",{}).items():
        if key in t["members"] and name==op.get("task",name) and key not in t["indices"]:
            return {**t["check"],"op":"group_check","hidden":t["hidden"]}
    return op


def _unit(state,key,place,active=True):
    from engine import witnesses as party_witnesses
    checks.require(isinstance(key,str),"每位参与者都须有真实角色编号。")
    checks.require(key in rules_effects.all_units(state),"团体检定（group_check）仅适用于已登记的队伍或在场机制单位；未登记的叙事NPC不能列入 members，请改用主角自身的普通属性检定（check）或纯叙事处理。")
    card=checks.actor(state,key)
    checks.require(party_witnesses.present(card,place) and (not card.get("location") or card["location"]==place)
              and card.get("presence","present")=="present",card["name"]+"当前无法在此参加团体检定。")
    if state["combat"].get("active"):checks.require(key in state["combat"]["actors"],"参与者必须在同一场遭遇中。")
    if active:checks.require(not rules_effects.effect_names(card)&(rules_effects.INCAPACITATED|{"加速倦怠"}),card["name"]+"当前不能主动参加此项工作。")
    return card


def _start(state,op,context):
    keys=members(state,op)
    checks.require(all(isinstance(k,str) for k in keys) and len(set(keys))==len(keys) and len(keys)>=2,"团体检定需要至少两位不同的实际参与者。")
    checks.require(op.get("ability") in rules_catalog.ABILITIES and not any(k in op for k in ("save","passive","opponent")),"团体检定使用一次共同任务的主动属性检定。")
    dc=checks.integer(op.get("dc"),1,40,"共同难度")
    reason=checks.string(op.get("reason"),"共同完成的任务",180)
    checks.require(isinstance(op.get("continuous",False),bool),"持续配合的标记须为布尔值。")
    continuous=bool(op.get("continuous") or CONTINUOUS.search(reason+" "+(context or {}).get("request","")))
    trigger=_trigger(state,op,context,keys,reason,continuous) if op.get("trigger") else None
    active=not trigger or continuous
    hidden=op.get("hidden",False);checks.require(isinstance(hidden,bool),"请说明是否暗掷。")
    place=state.get("scene_location","")
    sides={}
    allowed={"actor","advantage","use_effect","sense","social","terrain","terrain_task","ranger_enemy"}
    for key,spec in zip(keys,op["members"]):
        card=_unit(state,key,place,active)
        side=spec if isinstance(spec,dict) else {}
        checks.require(set(side)<=allowed,"成员修正可以不同，团体使用共同的难度、任务及属性。")
        sides[key]={"actor":key,"id":card.get("id",key),"name":card["name"],"options":{k:v for k,v in side.items() if k!="actor"}}
    outsiders=set(keys).intersection(state["enemies"])
    if outsiders and outsiders!=set(keys):
        quotes=op.get("agreements",{})
        for k in outsiders:
            line=quotes.get(k,"") if isinstance(quotes,dict) else ""
            checks.require(isinstance(line,str) and len(line)>=6 and _agreed(sides[k]["name"],line,(context or {}).get("group_witnesses",[]),reason),
                      "其他阵营的生物要实际同意参与眼前这项任务，请先向其提出。")
    if outsiders==set(keys) and all(state["enemies"][k].get("concealed") for k in keys):
        checks.require(hidden,"尚未现身的生物共同检定需要暗掷。")
    return {"place":place,"reason":reason,"dc":dc,"hidden":hidden,"members":sides,"indices":{},"continuous":continuous,"active":active,"trigger_event":trigger,
            "check":{k:op[k] for k in ("ability","skill","tool","sense","terrain","terrain_task") if k in op}}


def _roll(state,task,key,out,context):
    entry=task["members"][key]
    card=_unit(state,key,task["place"],task.get("active",True))
    checks.require(state.get("scene_location","")==task["place"] and card.get("id",key)==entry["id"],"旧任务的参与者或地点已改变。")
    checks.require(key not in task["indices"],"这一位成员已为本次共同任务作过检定。")
    index=len(state["rolls"])
    check={**task["check"],**entry["options"],"actor":key,"reason":task["reason"],"dc":task["dc"],"hidden":task["hidden"]}
    checks.resolve_check(state,check,out,context)
    task["indices"][key]=index
    state["rolls"][index].update(group_check=True,group_index=min(task["indices"].values()),group_members=list(task["members"]),group_pending=True)


def _finish(state,task,out):
    members=task["members"]
    rows=[state["rolls"][task["indices"][k]] for k in members]
    passed=sum(bool(row["success"]) for row in rows)
    required=(len(rows)+1)//2
    success=passed>=required
    names=[m["name"] for m in members.values()]
    verdict=f"{'、'.join(names)}的团体检定{'成功' if success else '失败'}。{len(rows)} 人中 {passed} 人通过，至少需要 {required} 人。"
    for row in rows:
        row.update(group_pending=False,group_success=success,group_passed=passed,group_required=required)
    final=state["rolls"][max(task["indices"].values())]
    final.update(group_verdict=verdict,group_ids={k:v["id"] for k,v in members.items()})
    if task.get("trigger_event"):final["group_trigger_event"]=task["trigger_event"]
    if not task["hidden"]:out.append(verdict)
    return success


def outcomes(rows):
    games={}
    for row in rows:
        if isinstance(row,dict) and row.get("group_check"):
            games[row["group_index"]]=row
    return list(games.values())


def verify_scene(draft,rows):
    games=outcomes(rows)
    if len(games)!=1:return
    group=games[0]
    for clause in re.split(r"[，。！？；,;!?\n]",draft.get("observations","")):
        if re.search(r"如果|要是|假如|下次|之前|原以为|能否|是否",clause):continue
        match=re.search(r"(?:团体检定|全队(?:的)?检定|整组(?:的)?检定|队伍(?:的)?检定)(?:已经|最终|仍然|结果为|结果是|结果|判定为|宣告|以|为)?(成功|失败|通过|没通过)",clause)
        if match and (group["group_pending"] or group["group_success"]!=(match[1] in {"成功","通过"})):
            raise ValueError("按各成员的真实检定和至少半数通过的规则叙述。尚未集齐成员检定时，共同结果待定。")


def _interrupted(state,task):
    continuous=task.get("continuous",bool(CONTINUOUS.search(task["reason"])))
    for key in task["indices"]:
        card=state["party"].get(key) or state["enemies"].get(key)
        if not card or card.get("id",key)!=task["members"][key]["id"]:return True
        if continuous:
            try:_unit(state,key,task["place"])
            except ValueError:return True
    return False


def apply(state,op,out,context):
    battle=state["combat"]
    if op["op"]=="group_join":
        key=role(state,op.get("actor","hero"))
        pending=battle.get("group_checks",{})
        choices=[name for name,t in pending.items() if key in t["members"] and key not in t["indices"] and name==op.get("task",name)]
        checks.require(battle.get("active") and len(choices)==1,"请选择仍在进行且本人尚未参与的团体任务。")
        name=choices[0];task=pending[name]
        if _interrupted(state,task):
            # Check the joining actor before changing an interrupted task.
            card=_unit(state,key,task["place"])
            checks.require(state.get("scene_location","")==task["place"] and card.get("id",key)==task["members"][key]["id"],
                      "旧任务的参与者或地点已改变。")
            checks.require(rules_beasts.on_turn(state,key),"只能在本人回合继续团体任务。")
            for index in task["indices"].values():state["rolls"][index]["group_interrupted"]=True
            del pending[name]
            if not task["hidden"]:out.append(name+"的人员或持续配合已经中断。没有结算共同成败，仍可重新组织。")
            return "interrupted"
    else:
        task=_start(state,op,context)
        if not battle.get("active") or op.get("trigger"):
            for key in task["members"]:_roll(state,task,key,out,context)
            return _finish(state,task,out)
        key=role(state,op.get("actor","hero"))
        checks.require(key in task["members"],"发起者本人必须参加这项共同任务。")
        pending=battle.setdefault("group_checks",{})
        checks.require(not any(t["reason"]==task["reason"] and set(t["members"])==set(task["members"]) for t in pending.values()),"这项团体任务已经开始，请继续已有任务。")
        battle["group_serial"]=battle.get("group_serial",0)+1
        name=f"团体{battle['group_serial']}"
        pending[name]=task
    initiative.spend(state,key,"action")
    _roll(state,task,key,out,context)
    if len(task["indices"])==len(task["members"]):
        del pending[name]
        return _finish(state,task,out)
    if not task["hidden"]:
        waiting="、".join(v["name"] for k,v in task["members"].items() if k not in task["indices"])
        out.append(f"{name}等待{waiting}的行动，队伍结果待定。")
    return "pending"


def require_plan(text,ops,state=None):
    if _individual_only(text) and any(o.get("op") in {"group_check","group_join"} for o in ops):
        raise ValueError("玩家选择各自行动或暂缓团体检定。分别处理当前任务与各自结果。")
    if state is not None and len(rules_effects.all_units(state))<2:return
    if requested(text) and any(o.get("op") in {"check","contest"} for o in ops) and not any(o.get("op") in {"group_check","group_join"} for o in ops):
        raise ValueError("玩家描述全队面对同一结果。请用 group_check 为每位实际参与者检定，并按至少半数成功结算。")


def recall(text,state,visible):
    if not re.fullmatch(r"(?:我想知道|请告诉我|回顾一下)?(?:刚才|上次|刚刚|最近|上一次)(?:我们俩?|全队|大家|队伍|那次|那场|的|进行的)*(?:团体|团队|集体)(?:属性|求生|生存|隐匿|察觉|调查|运动|感知)?检定(?:的)?[，, ]*(?:结果(?:怎样|如何|是什么|怎么样)|过了吗|成功了吗|有几人通过|各掷了多少|骰面是多少)[？?。]*",text.strip()):return None
    owner=state["party"].get("hero",{}).get("id")
    for row in reversed(state.get("rolls",[])):
        verdict=row.get("group_verdict")
        if not verdict or row.get("hidden") or not owner or row["group_ids"].get("hero")!=owner:continue
        if not visible(owner,verdict,row["text"]):continue
        reply=verdict
        if re.search(r"骰面|各掷",text):
            for member in state["rolls"][row["group_index"]:]:
                if member.get("group_index")==row["group_index"] and visible(owner,member["text"],member["text"]):
                    reply+="\n"+member["text"]
        from books import library
        from engine import ability_sources
        return reply,ability_sources.proof({"op":"group_check"},[library.read(SOURCE)])
    return "你的见闻里暂时没有可核对的团体检定结算。",[]
