"""Player-authored personality and the PHB 125 roleplaying inspiration rule."""
from engine import checks
from books import catalog as rules_catalog
import re

from books import library


GAIN="phb:r125-151"
USE="phb:r125-327"
LIMIT="dmg:r176-1395"
TRACK="dmg:r177-1575"
TRAIT="phb:r123-1452"
FIELDS={"traits":"个性特点","ideal":"理想","bond":"牵绊","flaw":"缺点"}
KINDS={"attack":"攻击检定","check":"属性检定","save":"豁免检定"}


def holding_question(text):
    if "激励" not in text or re.search(r"诗人|激励骰|战斗激励",text):return False
    return bool(re.search(r"保留|留到|留着|以后|下次|叠加|积[累攒]|存|攒|持有|最多|几份|两份|两个激励|同时拥有|几轮|多久|期限|过期|失效|跨场|换场|读档|立刻|立即|当场花|马上用",text))


def holding_sources():
    return [h for sid in (GAIN,LIMIT,TRACK,USE) if (h:=library.read(sid))]


def asks_table(question):
    return bool(re.search(r"本桌|这桌|这张桌|本团|我们这(?:一)?桌|这个(?:程序|跑团系统)|这个存档",question))


def asks_timing(question):
    return bool(re.search(r"保留|留到|留着|以后|下次|晚点|晚些|存着|存起来|几轮|多久|期限|过期|失效|跨场|换场|读档|场景|立刻|立即|当场花|马上用",question))


def holding_answer(question):
    """Answer number, tracking, duration and spending only when the player asks."""
    if not holding_question(question) or not re.search(r"[？?]|能否|是否|可否|最多|查规则|查手册|怎么|多少",question):return None
    if re.search(r"我的角色卡|我(?:现在|目前)有|我还(?:剩|有)|这次.{0,8}攻击|然后|随后|接着|帮我|替我|请把|请给|我(?:选择|决定|现在)|对.{0,6}施[放展]|赠|转交|转让|给队友|上限以外|家规|物品|金币|买|伤害|加值|重掷|额外行动|怎么(?:得到|获得)|如何(?:得到|获得)|只(?:查|看)|[Pp][Hh][Bb]|[Dd][Mm][Gg]|玩家手册|城主指南",question):return None
    refs={h["id"]:h for h in holding_sources()}
    if any(sid not in refs for sid in (GAIN,LIMIT,TRACK,USE)):return None
    evidence=[]
    def cite(sid,pattern):
        h=refs[sid];part=re.search(pattern,h["text"])
        if not part:raise LookupError(sid)
        evidence.append({"id":sid,"title":h["title"],"quote":part.group()})
        return f"[{len(evidence)}]"
    try:
        gain=cite(GAIN,r"面对某件事情时，.{0,18}有或者没有激励。\s*“激励”无法\s*积累起来留待后用。")
        cap=cite(LIMIT,r"一个角色同一时间至多只能保有一个激励。")
        lines=[f"激励不能积攒或叠加。角色只有“有激励”和“没有激励”两种情况，同时最多持有一个。{gain}{cap}"]
        if asks_timing(question):
            held=cite(TRACK,r"玩家通常都是查看自己的角色卡来判断自己是否正持有\s*激励，")
            spend=cite(TRACK,r"当玩家使用激励时，\s*掷\s*完这颗骰子再把它还你。")
            lines.append(f"已经获得一份时，可以在角色卡上标记；以骰子作标记时，使用激励掷完骰后交回。{held}{spend}"
                         f"就手里这一份的使用期限，本地条文没有写明须在几轮内使用，也没有写明能否跨场景。{gain}{held}{spend}")
            if rest:=re.search("长休|短休",question):
                lines.append(f"上述条文也没有列出{rest[0]}时清除激励的规则。{held}{gain}")
        if re.search(r"掷骰|骰子|检定|豁免|优势|好处|如何用|怎么用|怎么花|如何花",question):
            use=cite(USE,r"你获得的激励，\s*可以用于你的一次([^。]+)。\s*使用激励可以使你的该次掷骰具有优势。")
            lines.append(f"花掉这份激励，可以让自己的一次攻击检定、豁免检定或属性检定获得优势。{use}")
            if re.search(r"具体|怎么掷|怎样掷|怎么取|怎么算",question):
                adv="phb:r173-999";ref=library.read(adv)
                if ref:
                    refs[adv]=ref
                    dice=cite(adv,r"此时，你在进行相应的掷骰后要\s*再掷一次 d20，具有优势时采用骰值较高者")
                    lines.append(f"有优势时掷两颗 d20，取较高的骰值。{dice}")
        if asks_table(question):
            lines.append("本桌的存档会记录你是否持有激励。切换场景或读档时沿用角色卡标记；你可以指定下一次攻击、豁免或属性检定，等对应检定实际掷骰时才消耗这一份。")
    except LookupError:return None
    return "".join(lines),evidence


def check_holding_answer(question,explanation,evidence,materials):
    if not holding_question(question) or not asks_timing(question):return
    available={h["id"] for h in materials}
    if TRACK not in available or GAIN not in available:return
    cited={e["id"] for e in evidence}
    if not {TRACK,GAIN}<=cited:
        raise ValueError("分别引用玩家手册的积累限制以及城主指南的记录或使用办法。")
    for clause in re.split(r"[。；！？\n]",explanation):
        if not clause:continue
        # Describing an expressly chosen table procedure is different from
        # attributing a universal deadline or guarantee to the rulebook.
        if asks_table(question) and asks_table(clause):continue
        for part in re.split(r"但(?:是)?|然而|不过(?!期)|所以|因此",clause):
            if re.search(r"(?:未(?:写明|说明|规定|明确|提到)|没有(?:写明|说|规定|明确|提到)|并非|不能(?:据此|断言|判定|确定)|不代表|不(?:要求|保证))",part):continue
            expiry=r"(?:必须|须|只能|务必|一律|需要).{0,10}(?:立刻|马上|当场|立即|本回合内).{0,8}(?:花|用|消耗)|(?:立即|自动|必定|一定).{0,4}(?:作废|过期|失效)|(?:永远|永久|无限期|任意久).{0,5}(?:持有|保留|有效|使用|储存)|(?:可以|保证|允许|一定|总是|必然).{0,12}(?:跨场景|跨场次|跨越场景|留到下个场景)|(?:绝不|永不|永远不).{0,4}(?:失效|过期)"
            guaranteed_delay=r"(?:肯定能|当然能|当然可以|明确允许|一定能|可以|能够).{0,12}(?:保留|存|留|攒)(?:着|起来)?(?:到|给|至)?(?:任意|以后|之后|下次|下一场|下个场景)"
            forbidden_delay=r"(?:不能|禁止|不允许).{0,5}(?:跨场景|跨场次|跨越场景)|(?:跨场景|下个场景|本回合结束).{0,5}(?:就会|一定|必须|便会).{0,4}(?:作废|过期|消失|失效)"
            if any(re.search(rule,part) for rule in (expiry,guaranteed_delay,forbidden_delay)):
                raise ValueError("请按原文区分数量上限、角色卡标记和使用时限；这些段落没有规定立即花费、固定期限或保证跨场。")


SCHEMA="""character_detail: actor,roleplay:{traits:[至多两项],ideal,bond,flaw} 登记玩家亲自写出或明确委托拟写的人设。create也可附roleplay，仅作扮演描述。inspiration: actor,mode:use/give/cancel；use须指定roll:attack/check/save，可附ability或target筛选下一次自己的实际掷骰。give指定另一名有独立角色卡的队员和reason。只在玩家主动决定使用或赠与时操作。获得激励由场景主持酌情奖励。"""


def relevant(text):
    return bool(re.search(r"(?<!诗人)激励|个性特点|人物特点|理想|牵绊|羁绊|性格缺点|改人设",text))


def references(text):
    if relevant(text):
        return [h for sid in (TRAIT,GAIN,USE) if (h:=library.read(sid))]
    return []


def authorized(text,op):
    text=re.sub(r"诗人激励骰?|战斗激励骰?|激励骰","",text)
    mode=op.get("mode")
    clauses=re.split(r"[。！？?；;，,]",text)
    for clause in clauses:
        if not re.search("激励|灵感",clause):continue
        if re.search(r"如果|假如|能不能|可以.{0,8}吗|能否|怎么|会怎样|是否|吗$",clause):continue
        if mode=="cancel":
            if re.search("取消|撤回|撤销|不用|别用",clause):return True
            continue
        if re.search(r"(?:不用|不想|不要|暂不|不花|别|保留|留着|不能|没有)",clause):continue
        if mode=="give" and re.search(r"(?:激励|灵感).{0,8}(?:赠|送|转交|给)|(?:赠|送|转让|转交).{0,12}(?:激励|灵感)",clause):return True
        if mode=="use" and re.search(r"(?:使用|动用|消耗|花掉|花费|花|预留|用).{0,8}(?:激励|灵感)|(?:激励|灵感).{0,6}(?:用在|用于|换取|换优势|换成优势)",clause):return True
    return False


def authored(text,profile):
    if not isinstance(profile,dict):return False
    if re.search(r"(?:替我|帮我|由你|请你|你来|自动|随机).{0,15}(?:拟|写|设计|生成|设定|决定|选).{0,15}(?:人设|扮演|人物特点|性格|理想|牵绊|缺点)|(?:人设|扮演|性格|理想|牵绊|缺点).{0,12}(?:由你|你来|随机|自动|帮我拟)",text):
        return True
    values=[v for k,v in profile.items() if k!="traits"]+list(profile.get("traits",[]) if isinstance(profile.get("traits",[]),list) else [])
    return bool(values) and all(isinstance(v,str) and v.strip("。！？ ") and v.strip("。！？ ") in text for v in values)


def details(card,data):
    checks.require(isinstance(data,dict) and data and set(data)<=set(FIELDS),"人物扮演栏支持个性特点、理想、牵绊和缺点。")
    profile=dict(card.get("roleplay",{}))
    for key,value in data.items():
        if key=="traits":
            checks.require(isinstance(value,list) and 1<=len(value)<=2,"请写一到两项个性特点。")
            value=[checks.string(v,"个性特点",200) for v in value]
            checks.require(len(set(value))==len(value),"两项特点应各有其意。")
        else:value=checks.string(value,FIELDS[key],250)
        profile[key]=value
    card["roleplay"]=profile


def operate(state,op,out):
    key=op.get("actor","hero")
    checks.require(key in state["party"],"请选择实际的玩家角色卡。")
    card=state["party"][key]
    if op["op"]=="character_detail":
        details(card,op.get("roleplay"))
        out.append(f"{card['name']}的人物扮演栏已更新。")
        return
    mode=op.get("mode")
    checks.require(mode in {"use","cancel","give"},"角色可以使用、赠予或取消预留的激励。")
    if mode=="cancel":
        card.pop("inspiration_plan",None)
        return
    checks.require(card.get("inspiration") is True,"角色卡当前没有可用的激励。")
    if mode=="give":
        target=op.get("target")
        checks.require(target in state["party"] and target!=key,"赠予激励须选择另一张玩家角色卡。")
        other=state["party"][target]
        checks.require(not other.get("inspiration"),"受赠者已经拥有激励，无法叠加。")
        reason=checks.string(op.get("reason"),"赠予缘由",250)
        card["inspiration"]=False
        card.pop("inspiration_plan",None)
        other.update(inspiration=True,inspiration_reason=f"{card['name']}赠予：{reason}")
        out.append(f"{card['name']}将激励赠予{other['name']}。")
        return
    kind=op.get("roll")
    checks.require(kind in KINDS,"在掷骰前指定要获得优势的攻击、属性或豁免检定。")
    rule={"roll":kind}
    if "ability" in op:
        checks.require(kind!="attack" and op["ability"] in (*rules_catalog.ABILITIES,"death"),"该检定的属性不适用。")
        rule["ability"]=op["ability"]
    if "target" in op:
        checks.actor(state,op["target"])
        rule["target"]=op["target"]
    card["inspiration_plan"]=rule
    out.append(f"{card['name']}为下一次指定的{KINDS[kind]}预留了激励。")


def use_for_roll(card,attack,save_ability,ability,target,context):
    plan=card.get("inspiration_plan")
    if not plan or not card.get("inspiration") or (context or {}).get("passive"):return False
    kind="attack" if attack else "save" if save_ability else "check"
    if plan["roll"]!=kind or plan.get("ability",save_ability or ability)!=(save_ability or ability):return False
    if "target" in plan and plan["target"]!=target:return False
    card["inspiration"]=False
    card.pop("inspiration_plan",None)
    return True


def award_rows(draft,state):
    """Only the DM's final witnessed scene may nominate players for an award."""
    rows=draft.get("inspiration_awards",[])
    checks.require(isinstance(rows,list) and len(rows)<=len(state["party"]),"激励奖励须对应本轮实际在场的角色。")
    scene=draft.get("observations","")
    accepted={}
    for row in rows:
        checks.require(isinstance(row,dict),"激励奖励格式无效。")
        key=row.get("actor")
        checks.require(key in state["party"] and key not in accepted,"激励的角色位缺失或重复。")
        reason=checks.string(row.get("reason"),"主持决定奖励这次扮演的理由",250)
        witness=checks.string(row.get("witness"),"实际描写该行为的场景原句",600)
        checks.require(witness in scene and len(witness)>=4,"请从本轮场景引用角色真正做过的事以解释激励。")
        accepted[key]=reason
    return accepted


def validate_awards(draft,state,text):
    rows=award_rows(draft,state)
    if not rows:return
    clauses=[s.strip() for s in re.split(r"[，,。！？?；;]",text) if s.strip()]
    asking=lambda s:bool(re.search(r"激励|灵感",s) and re.search(r"给|奖励|拿|获得|发|应得|索要|算|领取|宣布|加上",s))
    checks.require(not clauses or not all(asking(s) for s in clauses),"仅索要或宣告取得激励不能作为扮演奖励的事件。")
    for row in draft.get("inspiration_awards",[]):
        checks.require(not asking(row["witness"]),"请引用角色实际作出的选择，不能把索取或发放激励本身列为见证。")


def award(state,draft,action_id,out):
    granted=False
    for key,reason in award_rows(draft,state).items():
        card=state["party"][key]
        if card.get("inspiration") or card.get("inspiration_turn")==action_id:continue
        card.update(inspiration=True,inspiration_turn=action_id,inspiration_reason=reason)
        out.append(f"{card['name']}获得激励。{reason}（玩家手册第125页）")
        granted=True
    return granted
