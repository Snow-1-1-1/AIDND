"""PHB 175, 192. One creature assists another with a particular task or attack."""
import re
from difflib import SequenceMatcher

import library

WORKING = "phb:r175-832"
HELP = "phb:r192-1647"
REFS = (WORKING, HELP)
WORDS = re.compile(r"协助|协力|从旁|搭把手|打下手|打掩护|分散.{0,15}注意|为.{1,12}创造.{0,5}机会|帮(?:忙|我|他|她|同伴)|我帮|帮[\u4e00-\u9fff]{1,8}(?:抬|推|撬|核对|辨认|比对)")
SCHEMA = """help: actor 是实际帮忙者，ally 是主事者。攻击填 target（帮忙者5尺内的生物）及 method（如何干扰）；只在帮忙者自己的先攻回合花动作，到其下回合开始前，盟友对该目标的首次攻击检定有优势。无需盟友也在目标旁。
合作一件事填 task（明确同一件工作与对象）、ability、可选 skill/tool、method。仅主事者做相关 check，把同一 task 填在 help_task，并在 reason 具体描述该工作；不额外让帮忙者掷同样的骰。战斗外实际持续合作，战斗中须由帮忙者花动作。两人都能独立尝试且方法确实有益才能协助；开锁需盗贼工具熟练，独自穿针等不能靠多一个人得到优势。模组锁的难度、物品、地点及结果沿用既有证据。若是大家共同承担成败，改用 group_check；卸甲与长休活动使用其已有规则。不要用裸 advantage、effect 或 ruling 复制协助。"""
LOCK = re.compile(r"撬.{0,4}锁|开锁|挑锁|拨.{0,3}锁芯|挑开.{0,6}锁|解开.{0,8}(?:门锁|挂锁|铜锁)|打开.{0,5}(?:挂锁|门锁|铜锁)")
THREAD = re.compile(r"穿针|穿(?:过|进)?针[眼孔]|穿线入针")
JOINT = (
    (r"抬|推|拉|举起|搬|撬开",r"托住|从另[一侧边端]+|另一(?:端|侧|边)|一起(?:推|拉|用力)|撬动|分担重量"),
    (r"检查|核对|查找|搜索|搜查|调查|翻查",r"交叉(?:比对|核对)|分头(?:翻查|搜索|查看)|逐行(?:对照|核对)|另一(?:面|侧|半)|对照.{0,8}(?:条目|记录|纹路|刻痕)"),
    (r"开锁|撬.{0,4}锁",r"稳住.{0,6}(?:锁芯|锁身|锁具)|保持.{0,4}张力|固定.{0,5}锁"),
)


def obvious(task,method):
    if re.search(r"山脉|大山|搬山|山峰|城堡|整座|无限|无中生有|凭空|幻[觉象]|诅咒|不存在|万吨",task+method):return False
    if re.search(r"只是?喊|仅仅喊|口头加油|只顾|假装|假如|并未|没有(?:扶|托|稳|推|拉)",method):return False
    return any(re.search(t,task) and re.search(m,method) for t,m in JOINT)


def request_ops(ops):
    return [o for o in ops if o.get("op")=="help" or o.get("op")=="use" and o.get("name") in {"协助","帮助"}]


def one_lead(text):
    return WORDS.search(text) and re.search(r"由.{1,9}(?:主事|主导|领头|来做|来检定)|让.{1,10}(?:做|来做|来投|来掷).{0,12}检定|我只(?:在旁|帮忙|帮她|帮他)",text)


def plan_context(ctx):
    state=ctx["权威角色与战局"]
    fields=("name","class","abilities","skills","tools","inventory","status","conditions","effects","travel_separated","travel_location")
    people={key:{k:card[k] for k in fields if k in card} for key,card in state["party"].items()}
    return {**ctx,"权威角色与战局":{**{k:state[k] for k in ("help_actions","combat","enemies","scene_positions","scene_location") if k in state},"party":people}}


def require_plan(text,ops,*,in_combat=False):
    import rules as r
    from knowledge_domain import tool_category
    if re.search(r"如果|假如|上次|刚才|规则|能不能|能否|是否|不想|不用|先不|不执行|[？?]",text):return
    explicit=re.search(r"(?:我|同伴).{0,8}(?:用|采取|执行)协助动作",text)
    supporting=one_lead(text)
    if not request_ops(ops) and (explicit and ops or supporting and any(o.get("op") in {"group_check","check"} for o in ops)):
        r.require(False,"玩家明确选择一人主事、另一人协助。请提交实际 help，或说明规则上阻止合作的具体前提。")
    if request_ops(ops):
        if supporting and not in_combat and "检定" in text and not re.search(r"下次|下轮|稍后|待会|等到|先别掷|暂不掷",text):
            for help_op in request_ops(ops):
                if help_op.get("target"):continue
                checks=[op for op in ops[ops.index(help_op)+1:] if op.get("op")=="check" and not op.get("save") and
                        op.get("actor","hero")==help_op.get("ally") and op.get("ability")==help_op.get("ability")]
                task=help_op.get("task","")
                r.require(any(isinstance(task,str) and shares_task(task,op.get("reason","")) and
                              (not op.get("help_task") or shares_task(task,op["help_task"])) and
                              (not help_op.get("skill") or op.get("skill")==help_op["skill"]) and
                              (not help_op.get("tool") or tool_category(op.get("tool"))==tool_category(help_op["tool"])) for op in checks),
                          "玩家要求主事者当场进行检定。请在 help 后提交主事者的 check，reason 和 help_task 均可逐字填写前一项的 task，使用同一技能和工具。")
        for op in ops:
            if (op.get("op") in {"effect","ruling"} and op.get("name") in {"协助","协助优势"}):
                raise ValueError("协助由实际帮助者登记，并在对应检定触发。")
            if op.get("op")=="check" and op.get("advantage")==1 and (op.get("help_task") or any(
                    h.get("ally")==op.get("actor","hero") and h.get("ability")==op.get("ability") for h in request_ops(ops))):
                raise ValueError("协助会从已登记动作核对，不能又在检定上指定同一项优势。")


def review(state,ops,ctx):
    """Adjudicate individual ability and practical benefit for open-ended methods."""
    import deepseek
    import rules as r
    decisions={}
    for op in request_ops(ops):
        if op.get("target"):continue
        task=op.get("task","");method=op.get("method","")
        if not isinstance(task,str) or not isinstance(method,str) or not task or not method or THREAD.search(task):continue
        if obvious(task,method):continue
        key=op.get("actor","hero");ally=op.get("ally")
        if not isinstance(key,str) or not isinstance(ally,str):continue
        pair={}
        for who in (key,ally):
            card=r.actor(state,who)
            pair[who]={k:card.get(k) for k in ("name","abilities","tools","inventory","conditions","status","species","race")}
        _,quotes=evidence()
        visible=[{"role":m.get("role"),"text":m.get("text","")[-480:]} for m in ctx.get("近期对话",[])[-4:] if not m.get("withheld")]
        verdict=deepseek.ask("你是桌边规则裁判。核对本次协助是否符合所给原文和现场。返回 can_attempt（协助者能独立尝试该行为）、useful（多人和这个方法实质有益）、reason（一句具体理由）。两个布尔量均须为真才产生协助。技能不熟练并不普遍等于不能尝试。不要替角色掷骰、发物品或提前宣布成功。",
                         {"原文":[p["quote"] for p in quotes],"请求":ctx.get("输入",""),"地点":ctx.get("当前地点",""),
                          "行动":{p:op.get(p) for p in ("actor","ally","task","method","ability","skill","tool")},
                          "角色":pair,"现场":visible},stage="协助可行性",temperature=0,max_tokens=210)
        decisions[key,ally,task,method]=verdict
    return decisions


def evidence():
    hits=[library.read(sid) for sid in REFS]
    return hits,[{"id":h["id"],"title":h["title"],"quote":"\n".join(h["text"].splitlines()[2:]).strip()} for h in hits]


def cite(ops,rolls,plan,sources):
    if not request_ops(ops) and not any(row.get("assisted_by") and not row.get("hidden") for row in rolls):return
    hits,refs=evidence()
    for hit,ref in zip(hits,refs):
        if not any(s["id"]==hit["id"] for s in sources):sources.append(hit)
        if hit["id"] not in plan.setdefault("citations",[]):plan["citations"].append(hit["id"])
        if not any(s["id"]==hit["id"] for s in plan.setdefault("verified",[])):plan["verified"].append(ref)


def tag(text):
    return re.sub(r"[\s。，、；：,.;:「」《》“”]", "",text or "")


def shares_task(task,reason):
    if not isinstance(task,str) or not isinstance(reason,str):return False
    task,reason=tag(task),tag(reason)
    if not task or not reason:return False
    if task in reason or len(reason)>=3 and reason in task:return True
    # A DM may expand the action in the roll label. Require the same work, a
    # common subject and the identifying end of the task (e.g. 信纸 ... 压痕).
    if len(task)<6 or task[-2:] not in reason:return False
    matcher=SequenceMatcher(None,task,reason,autojunk=False)
    for code,i,j,_,_ in matcher.get_opcodes():
        if code in ("replace","delete") and not re.fullmatch(r"(?:是否|有无|有没有|是否存在|有没有留下|[上的在有无下着过了能否里内中])*",task[i:j]):
            return False
    matching=matcher.get_matching_blocks()
    return max(m.size for m in matching)>=4 and sum(m.size for m in matching)>=max(6,len(task)*.65)


def eligible(state,helper,lead,op):
    import rules as r
    import knowledge_domain
    task=r.string(op.get("task"),"要共同处理的具体事情",100)
    method=r.string(op.get("method"),"实际怎样帮忙",160)
    r.require(len(tag(task))>=2 and len(tag(method))>=2,"请说明具体工作和帮忙的办法。")
    r.require(not THREAD.search(task),"一人穿针引线不能因旁人搭手取得这次检定的优势。")
    ability=op.get("ability");skill=r.SKILL_ALIAS.get(op.get("skill"),op.get("skill"))
    r.require(ability in r.ABILITIES and (not skill or skill in r.SKILL),"请选择本项工作实际用到的属性或技能。")
    tool=knowledge_domain.tool_category(op.get("tool"))
    if LOCK.search(task):
        r.require(not tool or tool=="盗贼工具","撬锁须使用盗贼工具。")
        tool="盗贼工具"
        for c in (helper,lead):
            training=knowledge_domain.current(c)
            r.require(tool in c.get("tools",[]) or (training and training.get("subject")==tool),c["name"]+"缺少独立撬锁所需的盗贼工具熟练。")
        r.require(any(c.get("inventory",{}).get(tool,0)>0 for c in (helper,lead)),"两人需要能用到真实的盗贼工具。")
    elif tool:
        r.require(tool in r.build.TOOLS,"请选择书上实际的工具。")
    return {"task":task,"method":method,"ability":ability,"skill":skill,"tool":tool}


def register(state,op,out,context=None):
    import rules as r
    import rules_group_checks as group
    key=op.get("actor","hero");ally=op.get("ally")
    r.require(isinstance(ally,str) and key!=ally,"协助需要另一位实际参与者。")
    battle=state["combat"].get("active");place=state.get("scene_location","")
    helper=group._unit(state,key,place);lead=group._unit(state,ally,place)
    r.require(not r.familiars.own(state,key) and not r.beasts.owner_of(state,key),"魔宠和野兽伙伴按各自的指令与实际回合执行协助。")
    if r.feat_support.friendly(state,key)!=r.feat_support.friendly(state,ally):
        witness=op.get("agreement","")
        outsider=helper if not r.feat_support.friendly(state,key) else lead
        r.require(not op.get("target") and isinstance(witness,str) and len(witness)>=6 and
                  group._agreed(outsider["name"],witness,(context or {}).get("group_witnesses",[]),op.get("task","")),
                  "需要有据可查的在场同意才能和另一方的人物合作。")
    target=op.get("target")
    row={"actor":key,"id":helper.get("id",key),"ally":ally,"ally_id":lead.get("id",ally),"place":place,"battle":bool(battle)}
    if target:
        r.require(battle,"攻击协助使用实际先攻、站位和回合。")
        foe=group._unit(state,target,place,active=False)
        p=state["combat"]["positions"]
        r.require(target not in (key,ally) and key in p and target in p and abs(p[key]-p[target])<=5,"协助者须在被干扰的另一生物五尺内。")
        r.require(foe["status"] not in {"dead","escaped"} and not r.hiding.hidden_from(state,target,key),"需要能定位并实际干扰在场的生物。")
        method=r.string(op.get("method"),"干扰目标的办法",160)
        row.update(target=target,target_id=foe.get("id",target),method=method)
        detail=f"干扰{foe['name']}，使{lead['name']}对它的第一次攻击检定具有优势"
    else:
        row.update(eligible(state,helper,lead,op))
        if not obvious(row["task"],row["method"]):
            verdict=(context or {}).get("help_decisions",{}).get((key,ally,row["task"],row["method"]))
            r.require(isinstance(verdict,dict),"这种帮忙方式需要结合现场核实是否能独立尝试、多人参与是否有益。")
            if verdict.get("can_attempt") is not True or verdict.get("useful") is not True:
                out.append("本次未能为这项工作提供协助。"+str(verdict.get("reason") or "此方法没有为主事者提供实际帮助。")[:180])
                return False
        detail=f"与{lead['name']}一起{row['task']}，主事者的下一次相应属性检定具有优势"
    if battle:
        r.require(op.get("action") in (None,"action"),"协助需要一个动作。")
        r.spend(state,key,"action")
    active=state.setdefault("help_actions",[])
    # Multiple distinct Help actions may coexist in combat (e.g. Action Surge).
    # In exploration a helper can be actively working on one joint task at a time.
    if not battle:active[:]=[x for x in active if x["actor"]!=key]
    if row not in active:active.append(row)
    out.append(f"{helper['name']}{row['method']}，{detail}。")
    return True


def shared_tool(state,card,tool,op,physical_names):
    for row in state.get("help_actions",[]):
        if row.get("tool")!=tool or row["ally_id"]!=card.get("id") or row["place"]!=state.get("scene_location",""):continue
        if not shares_task(row["task"],op.get("reason","")):continue
        import rules as r
        other=r.effects.all_units(state).get(row["actor"],{})
        if other.get("id",row["actor"])!=row["id"] or not any(other.get("inventory",{}).get(name,0)>0 for name in physical_names):continue
        if r.feat_support.awake(other) and r.dragonborn.present(state,row["actor"],other):
            a,b=(r.divination.where(state,k) for k in (row["actor"],row["ally"]))
            distance=r.exploration_magic.known_distance(a,b)
            if distance is not None and distance<=5:return True
    return False


def begin_turn(state,key):
    if "help_actions" in state:
        state["help_actions"]=[x for x in state["help_actions"] if x["actor"]!=key]
        if not state["help_actions"]:state.pop("help_actions")


def still_present(row,units):
    pairs=[(row["actor"],row["id"]),(row["ally"],row["ally_id"])]
    if row.get("target"):pairs.append((row["target"],row["target_id"]))
    return all(k in units and units[k].get("id",k)==ident for k,ident in pairs)


def interrupt(state,op):
    """A completed combat distraction lasts until the helper's turn. Ongoing work needs its participants."""
    active=state.get("help_actions")
    if not active:return
    kind=op.get("op")
    if kind in {"start_combat","end_combat"}:state.pop("help_actions");return
    if state["combat"].get("active"):return
    if kind in {"rest","travel","downtime","create","abandon_help"}:
        who=op.get("actor","hero")
        active[:]=[v for v in active if who not in (v["actor"],v["ally"]) and v["place"]==state.get("scene_location","")]
        if not active:state.pop("help_actions")


def consume(state,actor,target,attack,save,ability,context):
    import rules as r
    from knowledge_domain import tool_category
    active=state.get("help_actions")
    if not active or not actor or save:return []
    units=r.effects.all_units(state);ctx=context or {};kept=[];used=[]
    for row in active:
        key=row["actor"];ally=row["ally"];foe=row.get("target")
        if row["place"]!=state.get("scene_location","") or row["battle"]!=bool(state["combat"].get("active")):continue
        if not still_present(row,units):continue
        if not row["battle"] and not all(r.feat_support.awake(units[k]) and r.dragonborn.present(state,k,units[k]) for k in (key,ally)):continue
        matches=False
        if ally==actor:
            if attack:matches=bool(foe and target==foe)
            elif not foe and ability==row["ability"]:
                skill=r.SKILL_ALIAS.get(ctx.get("skill"),ctx.get("skill"))
                requested=ctx.get("help_task");reason=ctx.get("reason") or ctx.get("task") or ""
                matches=(row["skill"] in (None,skill) and row["tool"] in (None,tool_category(ctx.get("tool"))) and
                         (not requested or shares_task(row["task"],requested)) and shares_task(row["task"],reason))
        if matches:used.append({"helper":key,"name":units[key]["name"],"task":row.get("task"),"target":foe})
        else:kept.append(row)
    if kept:state["help_actions"]=kept
    else:state.pop("help_actions",None)
    return used
