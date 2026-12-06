"""Player's Handbook p.187. Long projects keep their time, costs and beneficiaries."""
from engine import initiative
from engine import checks
from engine import rules_build
from engine import rules_conditions
from engine import rules_effects
import re
from uuid import uuid4

from books import library
from engine import trade as library_trade
from engine import rules_research as research


NUM=r"(?:[0-9]{1,4}|[一二两三四五六七八九十百千零]{1,8})"
DAY="phb:r187-149"
CRAFT="phb:r187-399"
TRAIN="phb:r187-1617"
TOOLS="phb:r154-217"
LANG="phb:r123-0"
NUTRITION_PAUSE="休整在本日饮食结算时停下。可以查看队伍状况，再安排接下来的时间。"
PRICES={145:"phb:r145-624",149:"phb:r149-0",150:"phb:r150-0",154:TOOLS}
INTEREST=re.compile(r"导师|老师|师傅|拜师|学徒|授课|课程|上课|学费|指导我|教.{0,12}(?:语|工具)|训练.{0,12}(?:语|工具)|学.{0,15}(?:语|工具)|休整期|用熔炉|借.{0,10}(?:工坊|工具|熔炉)|手作|手工制|亲手制|打造|锻造|估价|雕刻|创作|制作.{0,10}(?:装备|护甲|件|把|个|套|支|条|张|箭|弩矢|玻璃瓶)")
SCHEMA="""downtime 仅用于 PHB187 训练和非魔法手作。actor=hero/companion，days 是玩家授权的工作日。每日投入用 hours（可有半小时）或 minutes（整分钟），默认8小时。
mode=train，subject=新语言或工具，teacher=愿教此项目的导师全名。先在现场取得导师同意。无导师或只是询问先演出交谈。
mode=craft，tool=熟练的工匠工具，items=[{item:装备表物品准确名称或已估价作品名,lots:按表计几份}]；要按单件可给 quantity 代替 lots。共同制作时 helpers 为同地点角色位列表；要续办传 project=已登记编号，不重复开新单。
学费、工具资格、原料、每天进度、日历与入包由 downtime 一次处理，不另用 advance、item、book_progress 或 trade。原话只打算投入一天时不要填完成全课程的天数。
师傅答应授课或借用设施时可以在实际公开对话中约定；玩家自称认识师傅、早已学习或自称有材料不足以结算。"""
OFFER_SCHEMA="""如果本场亲口答应授课或开放作坊，在 work_offers 中记录。每项 {kind:'teacher'或'workshop',name:导师或主人姓名,subject:所教语言/工具或可用工匠工具,witness:从公开场景逐字摘录含同意、项目和可核对主体的连续原话}。
未答应或仍有待满足的条件，留空。店主可以拒绝。若确实接受，现场让学员听到老师称呼与课程名，例如“那就说定了。我教你地精语，每天一金币。”即使前一轮已提到也要说清达成了什么约定。收回许可时，另列同一 kind/name/subject、withdrawn:true 和收回的现场原话。
玩家设计普通艺术品，请在实地估价后用 kind='design'，name=估价人，subject=作品全名，tool=适合的工匠工具，market_cp=单件市场估价，witness=估价人实际说出品名和具体价格的原句。这是市场估值，成交仍须顾客真正出价。"""
ART={"画家工具":r"画像|肖像|水彩|插画|版画|素描|风景画|油画|画作|壁画",
     "制图工具":r"地图|舆图|海图","织布工具":r"挂毯|刺绣|织锦|绣像","木雕工具":r"木雕|木像|木刻",
     "陶匠工具":r"陶塑|泥塑|陶像|陶瓶|陶盘","泥瓦匠工具":r"石雕|石像","玻璃匠工具":r"玻璃像|花瓶",
     "珠宝匠工具":r"胸针|坠饰|首饰","书法工具":r"书法|题词|字帖|手抄本"}


def references(text):
    if research.INTEREST.search(text):return [h for sid in (DAY,research.SOURCE) if (h:=library.read(sid))]
    if not INTEREST.search(text):return []
    ids=[DAY]
    if re.search(r"导师|老师|师傅|拜师|授课|课程|学费|教.{0,12}(?:语|工具)|学习|训练|学.{0,15}(?:语|工具)",text):ids.extend((TRAIN,LANG,TOOLS))
    if re.search(r"工具|工坊|熔炉|手作|制|打造|锻造|休整期",text):ids.extend((CRAFT,TOOLS))
    return [h for sid in dict.fromkeys(ids) if (h:=library.read(sid))]


def _location_matches(actual,saved):
    norm=lambda v:re.sub(r"[\s·・,，—-]","",v)
    return bool(actual and saved and norm(actual)==norm(saved))


def _npc_said(scene,quote,who):
    start=scene.find(quote)
    if start<0:return False
    prefix=scene[max(0,start-240):start]
    claim=prefix+quote
    # A player may quote an offer to an NPC. The nearby occurrence of the
    # NPC's name identifies the addressee in that case, not the speaker.
    aliases=[who]
    if "·" in who:aliases.append(who.split("·")[0])
    name="(?:"+"|".join(re.escape(a) for a in aliases)+")"
    if re.search(r"(?:你|我|玩家).{0,7}(?:对|向|跟|告诉)\s*"+name+r".{0,5}(?:说|道|表示|承诺)[：:，,\s“‘]",quote):return False
    if re.search(r"(?:你|我|学徒|玩家)(?:.{0,8})(?:对|跟|向|问|告诉)\s*"+name+r".{0,6}(?:说|问|表示|宣称|承诺|道)[：:，,\s“‘]*[^。！？]{0,95}$",claim):return False
    if re.search(r"(?:你|我).{0,8}(?:对|向|跟|告诉)\s*"+name+r".{0,5}(?:说|道)[：:\s“‘]*$",prefix):return False
    if re.search(name+r".{0,9}(?:摇头|拒绝|否认|没有答应|并未同意)",scene[start+len(quote):start+len(quote)+85]):return False
    return any(a in quote or a in prefix for a in aliases)


def _allows(kind,proof,subject):
    if kind=="teacher":
        from engine.work_witness import accepts_teacher
        return accepts_teacher(proof,subject)
    if subject not in proof or re.search(r"拒绝|并不|不能|不愿|不肯|不教|不借|还没|先付|得先|先要|除非|要是|如果|只要|暂时不|假如",proof):return False
    return bool(re.search(r"可以.{0,15}(?:用|借|来)|允许.{0,14}用|借给你|借你用|尽管用|归你用|同意.{0,15}用|对你开放|给你用",proof))


def course_start(words,now):
    # Use the same elapsed game days as returning to a next-day appointment.
    tomorrow=r"(?:明早|明晨|明天(?:早上|清晨)?|明日|次日)"
    if re.search(r"今天.{0,6}(?:也能|也行|也可|就能|就可以)|随时(?:能|可以)?(?:来|上课)",words):return None
    if re.search(tomorrow+r".{0,10}(?:也行|也可以|都行|也成)|(?:如果|要是|假如).{0,8}"+tomorrow,words):return None
    for date,days in ((r"后天(?:早上|清晨)?",2),(tomorrow,1)):
        if re.search(date+r"[^。！？]{0,17}(?:来|开课|开讲|上课|第一课|开学|起教)|(?:第一课|开课|开讲).{0,9}"+date,words):
            return (int(now//1440)+days)*1440
    return None


def record_offers(state,draft,ctx):
    from engine.work_witness import changes, withdrawal
    rows=changes(state,draft,ctx)
    if not rows:return
    checks.require(isinstance(rows,list) and len(rows)<=4,"请逐项记录本场实际谈妥的师傅或作坊。")
    place=draft.get("location") or ctx.get("当前地点","")
    scene=draft["observations"]
    offers=list(state.get("downtime_offers",[]))
    for row in rows:
        checks.require(isinstance(row,dict),"休整约定须有项目和原话。")
        kind=row.get("kind");checks.require(kind in ("teacher","workshop","design"),"休整约定类型无效。")
        who=checks.string(row.get("name"),"对方称呼",60)
        subject=checks.string(row.get("subject"),"教授项目或作坊工具",50)
        quote=checks.string(row.get("witness"),"师傅同意的原话",420)
        attributed=_npc_said(scene,quote,who)
        fees=library_trade._prices(quote)
        anchor=row.get("_anchor","")
        checks.require(attributed and (subject in quote or subject in anchor),"请逐字引用确由对方说出具体项目的现场文字。")
        details={}
        if row.get("withdrawn"):
            checks.require(kind in ("teacher","workshop") and withdrawal(kind,quote),"请引用该导师或作坊主人明确收回许可的原话。")
        elif kind=="design":
            tool=checks.string(row.get("tool"),"作品对应工具",45)
            price=checks.integer(row.get("market_cp"),1,100000000,"作品市场估价")
            checks.require(not library.item(subject) and tool in ART and re.search(ART[tool],subject)
                      and not re.search(r"魔法|神器|法器|诅咒|附魔|凭证|通行证|契约|施法|释放|施放|释放法术|免疫|隐形|传送|复活|充能|同调",subject),"用现场估价记录原创普通艺术品；手册已有成品沿用原表。")
            checks.require(price in fees and re.search(r"估价|市价|市值|市场价|行情|值.{0,4}(?:枚|金|银|铜)",quote)
                      and not re.search(r"你说|你自称|假如|如果|不值|哪值|才怪|据你说|你开价",quote),"需要估价人给出作品的实际市场估价。")
            details={"tool":tool,"price_cp":price}
        else:
            checks.require(_allows(kind,quote,subject) or anchor,"公开答复尚未同意这一项目，也可将机会列表留空。")
            checks.require(not fees or kind=="teacher" and all(price==100 for price in fees),"请先处理师傅另外要求的工钱或场租，再登记可使用的机会。")
            allowed=set(rules_build.LANGUAGES+rules_build.TOOLS) if kind=="teacher" else set(rules_build.ARTISAN)
            checks.require(subject in allowed,"此处需使用手册中的语言或工具名称。")
            if kind=="teacher":
                group=bool(re.search(r"你们|两位|二位|两个人|各位|你俩",quote))
                students=[c["id"] for k,c in state["party"].items() if (group and not c.get("travel_separated")) or c.get("name") in quote]
                details["students"]=students or [state["party"]["hero"]["id"]]
                if "书写材料" in row.get("_supplies",[]) and (proof:=row.get("_supplies_witness")) and proof in scene:
                    details["first_class_supplies"]=["书写材料"]
                    details["supplies_witness"]=proof
                now=max(state.get("minutes",0),ctx.get("累计游戏分钟",0)+draft.get("minutes",0))
                schedule=row.get("_schedule_witness","")
                if schedule and schedule in scene and _npc_said(scene,schedule,who):details["schedule_witness"]=schedule
                opens=course_start(quote+" "+details.get("schedule_witness",""),now)
                if opens is not None:
                    previous=next((x for x in offers if x.get("witness")==quote and x.get("name")==who and x.get("place")==place
                                   and x.get("epoch")==ctx.get("当前主角视角编号",0) and x.get("subject")==subject),None)
                    details["not_before"]=previous.get("not_before",opens) if previous else opens
        if anchor:details["prior_witness"]=anchor
        withdrawn=row.get("withdrawn",False)
        row={"kind":kind,"name":who,"subject":subject,"place":place,"witness":quote,"epoch":ctx.get("当前主角视角编号",0),**details}
        offers[:]=[x for x in offers if any(x.get(k)!=row[k] for k in ("kind","name","subject","place","epoch"))]
        if not withdrawn:offers.append(row)
    state["downtime_offers"]=offers


def grant(state,kind,subject,place,epoch,who=None,learner=None):
    return next((o for o in reversed(state.get("downtime_offers",[])) if o["kind"]==kind and o["subject"]==subject
                 and _location_matches(place,o["place"]) and o["epoch"]==epoch and (who is None or o["name"]==who)
                 and (not learner or learner in o.get("students",[state.get("party",{}).get("hero",{}).get("id")]))),None)


def required(op):
    if op.get("mode")=="research":return research.SOURCE
    return TRAIN if op.get("mode")=="train" else CRAFT


def class_access(card,offer,now):
    if now<offer.get("not_before",0):return "还没到导师约定的开课时间。"
    record=card.get("downtime",{}).get("training",{}).get(offer["subject"],{})
    if "书写材料" in offer.get("first_class_supplies",[]) and offer["name"] not in record.get("attended",[]):
        held=card["inventory"]
        if not (any(held.get(n,0)>0 for n in ("纸","羊皮纸")) and held.get("墨水笔",0)>0):
            return "这位导师要求第一堂课自备纸笔。请先备好纸或羊皮纸及墨水笔，或者和导师谈好借用。"
    return ""


def _expect(hit_ids,sid):
    checks.require(sid in hit_ids,"本次休整须先核对相应原文 "+sid)


def _tools(rec):
    name=rec["english"].lower()
    page=rec["source"]
    if name in {"arrows","crossbow bolts"}:return {"木雕工具"}
    wood={"club","greatclub","quarterstaff","arrows","crossbow bolts","shortbow","longbow"}
    if "149" in page:
        if name in wood:return {"木雕工具"}
        if "crossbow" in name:return {"木匠工具","木雕工具"}
        if name in {"sling","whip"}:return {"皮匠工具"}
        if name=="net":return {"织布工具"}
        if name in {"spear","javelin"}:return {"木雕工具","铁匠工具"}
        return {"铁匠工具"}
    if "145" in page:
        if name=="shield":return {"木匠工具","铁匠工具"}
        if name in {"leather","studded leather","hide"}:return {"皮匠工具"}
        if name=="padded":return {"织布工具"}
        return {"铁匠工具"}
    groups={"玻璃匠工具":r"glass|vial|hourglass|magnifying glass","陶匠工具":r"jug|pitcher|clay|pottery",
            "木匠工具":r"barrel|bucket|ladder|chest|pole|ram, portable|block and tackle",
            "木雕工具":r"torch|wooden staff|wooden stake|totem","皮匠工具":r"backpack|pouch|quiver|waterskin|case,",
            "织布工具":r"clothes|robes|blanket|bedroll|rope|sack|tent|costume|sail|canvas",
            "铁匠工具":r"chain|crowbar|hammer|piton|spikes|shovel|iron pot|lock|steel mirror|manacles|caltrops|grappling hook",
            "酿酒工具":r"ale|wine","厨师工具":r"rations|bread|cheese"}
    return {tool for tool,pattern in groups.items() if re.search(pattern,name)}


def _products(state,items,tool,workers,place,epoch):
    checks.require(isinstance(items,list) and 0<len(items)<=24,"请列出要制作的物品和份数。")
    result=[]
    for row in items:
        checks.require(isinstance(row,dict),"请按装备表列出手作物品。")
        name=checks.string(row.get("item"),"手作物品",80)
        rec=library.item(name)
        design=None
        if not rec:
            design=grant(state,"design",name,place,epoch)
            checks.require(design and design["tool"]==tool,"尚无这件原创作品与制作工具相符的实地估价。")
            rec={"name":name,"lot_size":1,"price_cp":design["price_cp"]}
        else:checks.require(rec.get("price_cp",0)>0 and tool in _tools(rec),"请先按本地装备表确认非魔法成品、标价和相应制作工具；特殊物品需按专门条文裁定。")
        if "quantity" in row:
            checks.require("lots" not in row and rec["price_cp"]%rec["lot_size"]==0,"使用可从原表换算的单件价和实际数量；不能同时给出份数。")
            rec={**rec,"price_cp":rec["price_cp"]//rec["lot_size"],"lot_size":1}
        lots=checks.integer(row.get("quantity",row.get("lots",1)),1,10000,"制作数量")
        result.append({"item":rec["name"],"lots":lots,"lot_size":rec["lot_size"],"price_cp":rec["price_cp"],"delivered":0,
                       **({"design":design["witness"]} if design else {})})
    if workers>1:checks.require(len(result)==1 and result[0]["lots"]==1,"合作者按原文可一起制作同一件成品，其余物品请分别立项。")
    return result


def _project(state,card,op,partners,place,epoch):
    projects=card.setdefault("downtime",{}).setdefault("crafts",[])
    if op.get("project"):
        project=next((p for p in projects if p["id"]==op["project"]),None)
        checks.require(project and project["value_cp"]<project["total_cp"],"这个制作项目已经完成或不在该角色名下。")
        checks.require(not op.get("items") and op.get("tool",project["tool"])==project["tool"],"续办沿用已登记的成品和制作工具。")
        return project
    tool=checks.string(op.get("tool"),"工匠工具",45)
    products=_products(state,op.get("items"),tool,len(partners),place,epoch)
    progress=next((p for p in projects if p["value_cp"]<p["total_cp"] and p["tool"]==tool
                   and [(x["item"],x["lots"]) for x in p["products"]]==[(x["item"],x["lots"]) for x in products]),None)
    if progress:return progress
    project={"id":uuid4().hex[:12],"tool":tool,"products":products,"value_cp":0,"materials_cp":0,
             "total_cp":sum(p["price_cp"]*p["lots"] for p in products),"source":CRAFT}
    projects.append(project)
    return project


def _supply(card,project,credit):
    inv=card["inventory"]
    credit=min(credit,project["total_cp"]-project["value_cp"])
    if not credit:return 0
    material=card["downtime"].setdefault("material_half_cp",{})
    tool=project["tool"]
    # Buy in whole copper; retain unused half-copper as materials of the same trade.
    owed=credit-material.get(tool,0)
    cost=(owed+1)//2
    if cost:library_trade._pay(inv,cost)
    if "materials_cp" in project:project["materials_cp"]+=cost
    material[tool]=2*cost-owed
    project["value_cp"]+=credit
    value=project["value_cp"]
    for p in project["products"]:
        finished=min(p["lots"],value//p["price_cp"])
        count=(finished-p["delivered"])*p["lot_size"]
        if count:
            inv[p["item"]]=inv.get(p["item"],0)+count
            card.setdefault("inventory_history",[]).append({"item":p["item"],"quantity":count,"source":"手作完成 · "+project["id"]})
        p["delivered"]=finished
        value-=finished*p["price_cp"]
        if finished<p["lots"]:break
    return cost


def _calendar(card,now):
    work=card.setdefault("downtime",{})
    window=work.get("calendar")
    if not window or now>=window["start"]+1440:
        window=work["calendar"]={"start":now,"minutes":{}}
    if "minutes" not in window:window["minutes"]={k:round(v*60) for k,v in window.pop("hours",{}).items()}
    return window


def _minutes(op):
    if "minutes" in op:
        checks.require("hours" not in op,"每日时长仅给出分钟或小时其中一项。")
        return checks.integer(op["minutes"],1,1440,"每日工作分钟")
    hrs=op.get("hours",8)
    checks.require(type(hrs) in (int,float) and 0<hrs<=24 and float(hrs*60).is_integer(),"每日实际投入应为整分钟。")
    return int(hrs*60)


def nutrition_cutoff(state):
    deadlines=[]
    for card in state["party"].values():
        account=card.get("nutrition",{})
        if account.get("active") and card.get("status")!="dead":
            deadlines.append(account["start"]+(account["next"]+1)*1440)
    return min(deadlines,default=None)


def _duration_allowed(request,days,minutes):
    if request is None:return
    chosen=[clause for clause in re.split(r"[，。！？；,;]",request) if not re.search(r"据说|听说|书上|规定|一共需要|总共需要|整套要|完整课程|通常要|已经花了|还要多少|总共要|以前|据称",clause)]
    schedule=" ".join(chosen)
    days_in=[library_trade._number(m[1]) for m in re.finditer(r"(?<![\d一二三四五六七八九十百千])("+NUM+r")(?:个)?(?:整天|工作日|天|日)",schedule)]
    if re.search("今天|今日|当日|先练一天|只.{0,4}一天",schedule):days_in=[1]
    spans=[]
    for match in re.finditer(r"(?:(\d+\.\d+|"+NUM+r")?(?:个)?(半)?(?:小时|钟头)(半)?(?:零|又)?\s*(?:("+NUM+r")分(?:钟)?)?|("+NUM+r")(?:个)?分钟)",schedule):
        whole,before,after,extra,mins=match.groups()
        if not any(match.groups()):continue
        hours=float(whole) if whole and "." in whole else library_trade._number(whole or "")
        spans.append(hours*60+30*int(bool(before or after))+library_trade._number(extra or mins or ""))
    checks.require(days==1 or days_in and days<=max(days_in),"多日休整需要玩家亲自给出要投入的实际天数。")
    if days_in:checks.require(days<=max(days_in),"计划超出玩家选择的休整天数。")
    if spans:checks.require(minutes in spans,"请按玩家实际指定的分钟或时数工作。")
    if not spans and minutes!=480:checks.require(False,"标准工作日为8小时，其他时数按玩家的安排。")
    checks.require(not re.search(r"假装|其实没学|声称.{0,7}(?:早已|已经)|我(?:早就|早已|以前就)(?:学会|练完|做好)|不(?:开始|制作|学习|上课|花钱)|只(?:问|想问|询问)|(?:问问|打听|先问|找一位|寻找).{0,20}(?:能否|愿不愿|导师|肯教|开课)|需要(?:多少|多久)|多少钱|[？?]$",request),"请从当前实际行动开始登记休整；寻师和询价可先交谈。")


NEXT_DAY_WAIT=re.compile(r"(?:等到|等至|等|留到)(?:第[二2]天|次日|明天|明早|明晨|明日)(?:早上|清晨)?")


def guard_batch(plan,request,now=None):
    work=[o for o in plan["ops"] if o.get("op")=="downtime"]
    for o in work:_duration_allowed(request,checks.integer(o.get("days",1),1,3650,"休整天数"),_minutes(o))
    if len(work)>1:
        by_actor={}
        for o in work:
            for actor in (o.get("actor","hero"),*o.get("helpers",[])):
                by_actor[actor]=by_actor.get(actor,0)+o.get("days",1)
        for days in by_actor.values():
            if days>1:_duration_allowed(request,days,_minutes(work[0]))
    additional=[o for o in plan["ops"] if o.get("op") in {"advance","item","book_progress","trade"}]
    if (len(additional)==1 and additional[0].get("op")=="advance" and plan["ops"][0] is additional[0]
            and now is not None and NEXT_DAY_WAIT.search(request)):
        if additional[0].get("minutes")!=1440-(now%1440):raise ValueError("只等到约定的下一游戏日，再开始课程。")
        if len(work)+1==len(plan["ops"]):plan["intrinsic_time_only"]=True
        return
    if additional and not re.search(r"(?:然后|另(?:外|行)|随后|做完后|学完后|接着).{0,12}(?:买|卖|等|停留|休息|交给)",request):
        raise ValueError("学费、原料、工期、领取成品及学习进度由 downtime 一次结算，不另行支付或加物品。")
    if len(work)==len(plan["ops"]):plan["intrinsic_time_only"]=True


def _budget(text):
    caps=[]
    for clause in re.split(r"[，。；,;]",text or ""):
        match=re.search(r"(?:至多|最多|不超过|预算|上限|只愿|仅愿|只花|只用|仅花|只付|只能花|不多于)",clause)
        if match and (amounts:=library_trade._prices(clause[match.start():])):caps.append(max(amounts))
    return min(caps) if caps else None


def _check_scope(state,op,subject,products,request):
    if request is None:return
    neg=re.compile(r"别|不要|不再|不学|不做|禁止|放下|暂缓|暂停")
    pieces=re.split(r"[，。；,;]",request)
    positive=" ".join(neg.split(line,maxsplit=1)[0] for line in pieces)
    negative=" ".join(neg.split(line,maxsplit=1)[1] for line in pieces if neg.search(line))
    if op.get("helpers"):
        checks.require(not re.search(r"独自|独力|一个人|单独|不让.{0,6}(?:参与|帮)",request)
                  and re.search(r"一起|合力|共同|合作|合做|帮我|搭把手|我们俩|我俩|分工",positive),"只计算玩家实际安排参与制作的角色。")
    if subject:
        named=[s for s in rules_build.LANGUAGES+rules_build.TOOLS if s in positive]
        checks.require((not named or subject in named) and not (subject in negative and subject not in positive),"请按玩家选定的学习项目安排。")
    elif products:
        names=library.market_names()
        names.update({o["subject"]:o["subject"] for o in state.get("downtime_offers",[]) if o["kind"]=="design"})
        requested=set()
        for match in re.finditer(r"(?:打造|锻造|制作|手作|雕刻|做|造|画)(?:一共|总共|一件|一把|一幅|一张|一支|几件|这件|这个|普通的|普通|"+NUM+r"[件把幅支张条套个批份])*("+ "|".join(map(re.escape,sorted(names,key=len,reverse=True)))+r")",positive):
            requested.add(names[match[1]])
        if requested:checks.require(requested.issubset({p["item"] for p in products}),"请按玩家本轮点名的手作项目登记，不能续办其他项目。")
        for product in products:
            name=product["item"]
            if re.search(r"只.{0,8}(?:做|制|造|雕|画)",positive):
                checks.require(name in positive,"本轮只制作玩家点名的成品。")
            m=re.search(r"("+NUM+r")(把|件|支|条|套|个|幅|张|双|瓶|份|批)(?:普通的|普通|新的)?"+re.escape(name),positive)
            if m:
                count=product["lots"]*(1 if m[2] in ("份","批") else product["lot_size"])
                checks.require(count==library_trade._number(m[1]),"成品数量须与玩家本轮指定的份数或件数相同。")
            checks.require(not (name in negative and name not in positive),"玩家已明确排除这件成品。")


def apply(state,op,out,sources,ctx,request,*,advance_clock=None):
    tick=advance_clock or initiative.clock
    mode=op.get("mode")
    checks.require(mode in ("train","craft","research"),"请选择已登记的休整活动类型。")
    _expect({h["id"] for h in sources},required(op))
    checks.require(not state.get("combat",{}).get("active"),"战斗中无法进行休整活动。")
    key=op.get("actor","hero")
    checks.require(key in state["party"],"请选择实际角色。")
    c=state["party"][key]
    place=(ctx or {}).get("origin") or state.get("scene_location","")
    epoch=(ctx or {}).get("downtime_epoch",0)
    days=checks.integer(op.get("days",1),1,3650,"休整天数")
    minutes=_minutes(op)
    _duration_allowed(request,days,minutes)
    max_cost=_budget(request)
    helpers=op.get("helpers",[])
    checks.require(isinstance(helpers,list) and all(isinstance(k,str) and k in state["party"] for k in helpers),"助手必须为实际队友。")
    partners=[key,*helpers]
    checks.require(len(set(partners))==len(partners),"同一人一天只能贡献一次完整工作日。")
    for k in partners:
        worker=state["party"][k]
        checks.require(worker["status"]=="alive" and not (set(rules_effects.effect_names(worker))&rules_conditions.INCAPACITATED),"参与者必须能实际工作。")
        checks.require(not worker.get("travel_separated") or _location_matches(worker.get("travel_location",""),place),"合作者须实际在同一地点。")
    if mode=="research":
        checks.require(not helpers,"请逐位登记负责调查并支付开销的人。")
        project,design=research.project(state,c,op,sources,ctx,request)
        activity="调查："+project["id"]
        research.check(state,key,project,design,out,request)
    elif mode=="train":
        checks.require(not helpers,"每个学员分别核算师资、学费和训练天数。")
        subject=checks.string(op.get("subject"),"学习项目",45)
        field="languages" if subject in rules_build.LANGUAGES else "tools"
        checks.require(subject in (rules_build.LANGUAGES if field=="languages" else rules_build.TOOLS),"标准训练仅授予一种新语言或一项工具熟练。")
        checks.require(subject not in c.get(field,[]),"角色已经掌握这项语言或工具。")
        teacher=checks.string(op.get("teacher"),"实际导师",60)
        _check_scope(state,op,subject,None,request)
        lesson=grant(state,"teacher",subject,place,epoch,teacher,learner=c["id"])
        checks.require(lesson,"此地还没有这位导师同意为该角色教授该项目的记录，先找愿意教你的导师。")
        barrier=class_access(c,lesson,state["minutes"])
        checks.require(not barrier,barrier)
        progress=c.setdefault("downtime",{}).setdefault("training",{}).setdefault(subject,{"days":0,"fees_cp":0,"source":TRAIN})
        progress.update(teacher=teacher,place=place)
        activity="学："+subject
    else:
        project=_project(state,c,op,partners,place,epoch)
        _check_scope(state,op,None,project["products"],request)
        tool=project["tool"]
        checks.require(len(partners)==1 or len(project["products"])==1 and project["products"][0]["lots"]==1,"合作者可共同制作同一件成品。")
        checks.require(all(tool in state["party"][k].get("tools",[]) for k in partners),"每位制作者都须对相应工具熟练。")
        workshop=grant(state,"workshop",tool,place,epoch)
        if not workshop and not any(state["party"][k]["inventory"].get(tool,0)>0 for k in partners):
            # Older sheets stored the earned PHB kit as an unchosen inventory item.
            if c.get("background") in ("公会工匠","公会商人","平民英雄") and c["inventory"].get("工匠工具"):
                rules_build.choose_background_kit(c,tool)
        checks.require(workshop or any(state["party"][k]["inventory"].get(tool,0)>0 for k in partners),"请先取得实际可用的制作工具。")
        metal=tool=="铁匠工具" and any(library.item(p["item"])["source"].endswith(("145 页","149 页")) for p in project["products"])
        checks.require(not metal or workshop and re.search("熔炉|锻炉|锻造炉",workshop["witness"]),"打造金属武器护甲还需取得实际可用的熔炉。")
        activity="手作"
        deliveries=[p["delivered"] for p in project["products"]]
    cost=0;credited=0;spent_minutes=0
    cutoff=nutrition_cutoff(state)
    checks.require(cutoff is None or cutoff>state["minutes"],"先完成已经到期的饮食判定，再安排下一段工作。")
    def advance(amount):
        actual=amount if cutoff is None else min(amount,max(0,cutoff-state["minutes"]))
        if actual:tick(state,actual)
        return actual
    for day in range(days):
        if mode=="research" and project["status"]!="调查中":break
        current=state["minutes"]
        windows=[_calendar(state["party"][k],current) for k in partners]
        completed=[w for w in windows if w["minutes"].get(activity,0)>=480]
        if completed:
            # A second full credit is possible on the next workday.
            checks.require(not (request and re.search(r"今天|今日|当天|同一天|现在只",request) and day==0),"今天这项活动已达到一天的进度。")
            advance(max(w["start"]+1440-current for w in completed))
            current=state["minutes"]
            if cutoff is not None and current>=cutoff:break
            windows=[_calendar(state["party"][k],current) for k in partners]
        remaining=minutes
        workdays=0
        while remaining>0:
            now=state["minutes"]
            windows=[_calendar(state["party"][k],now) for k in partners]
            before=[w["minutes"].get(activity,0) for w in windows]
            if mode=="train" and before[0]==0:
                checks.require(max_cost is None or cost+100<=max_cost,"学费会超过玩家给出的预算。")
                library_trade._pay(c["inventory"],100);progress["fees_cp"]+=100;cost+=100
            if mode=="train" and teacher not in progress.setdefault("attended",[]):progress["attended"].append(teacher)
            part=min(remaining,min(w["start"]+1440-now for w in windows))
            if mode=="research" and before[0]<480:part=min(part,480-before[0])
            actual=advance(part)
            for w,old in zip(windows,before):w["minutes"][activity]=old+actual
            workdays+=sum(old<480<=old+actual for old in before)
            spent_minutes+=actual
            remaining-=actual
            if mode=="research" and before[0]<480<=before[0]+actual:
                checks.require(max_cost is None or cost+100<=max_cost,"调查开销会超出玩家给出的预算。")
                library_trade._pay(c["inventory"],100);cost+=100
                project["fees_cp"]+=100;project["days"]+=1
                research.check(state,key,project,design,out,request)
                if project["status"]!="调查中":break
            if (cutoff is not None and state["minutes"]>=cutoff or mode=="train" and progress["days"]+workdays>=250
                    or max_cost is not None and cost>=max_cost and remaining>0):break
        credited+=workdays
        if mode=="research":
            if project["status"]!="调查中":break
        elif mode=="train":
            progress["days"]+=workdays
            if progress["days"]==250:
                c.setdefault(field,[]).append(subject)
                break
        elif workdays:
            production=500*workdays
            if max_cost is not None:
                allowance=(max_cost-cost)*2+c["downtime"].get("material_half_cp",{}).get(tool,0)
                production=min(production,allowance)
                checks.require(production>0,"原料超过玩家给出的预算。")
            cost+=_supply(c,project,production)
            if project["value_cp"]==project["total_cp"]:break
        if max_cost is not None and cost>=max_cost or cutoff is not None and state["minutes"]>=cutoff:break
        if day+1<days:
            advance(1440-minutes)
            if cutoff is not None and state["minutes"]>=cutoff:break
    if mode=="research":
        out.append(f"{c['name']}研究「{project['topic']}」，本次投入 {spent_minutes:g} 分钟。累计 {project['days']} 个调查日，本次调查费 {cost} 铜币。")
        if "result" in project:out.append(project["result"])
        elif project["status"]=="待新线索":out.append("这条调查途径受阻。可以另找线索或试一种有依据的新办法。")
    elif mode=="train":
        duration=f"{spent_minutes//60}小时" if spent_minutes%60==0 else f"{spent_minutes}分钟"
        out.append(f"{c['name']}随{teacher}学习{subject}，本次投入{duration}。累计 {progress['days']}/250 个训练日，本次学费 {cost} 铜币。"
                   +("已记入角色卡。" if progress["days"]==250 else ""))
    else:
        produced=[p["item"]+" × "+str((p["delivered"]-previous)*p["lot_size"]) for p,previous in zip(project["products"],deliveries) if p["delivered"]>previous]
        out.append(f"{c['name']}的手作本次合计 {credited} 人日，原料 {cost} 铜币，成品市价进度 {project['value_cp']}/{project['total_cp']} 铜币。"
                   +("已入包："+"、".join(produced)+"。" if produced else "成品仍在制作中。"))


    if cutoff is not None and state["minutes"]>=cutoff:
        out.append(NUTRITION_PAUSE)


def sheet(card):
    state=card.get("downtime",{})
    rows=[{"name":name,"detail":f"{p['days']}/250 个训练日 · {p['teacher']} · 累计学费 {p['fees_cp']//100} 金币",
           "status":"已掌握" if p["days"]>=250 else "训练中","source":TRAIN} for name,p in state.get("training",{}).items()]
    for p in state.get("crafts",[]):
        rows.append({"name":"、".join(x["item"]+" × "+str(x["lots"]*x["lot_size"]) for x in p["products"]),
                     "detail":f"成品市价进度 {p['value_cp']}/{p['total_cp']} 铜币"
                              +(f" · 累计原料费 {p['materials_cp']} 铜币" if "materials_cp" in p else ""),
                     "status":"已完成" if p["value_cp"]==p["total_cp"] else "制作中","source":CRAFT})
    from engine import rules_recuperation
    return rows+research.sheet(card)+rules_recuperation.sheet(card)


def sheet_answer(text,state):
    if not re.search(r"休养进度|调查进度|研究进度|调查开销|研究经费|训练进度|制作进度|手作进度|休整进度|已交.{0,4}学费|已付.{0,4}学费|课程进度",text):return None
    if re.search(r"然后|随后|接着|并(?:开始|继续|投入)|再(?:学|练|做)|去找|开始学习|继续.{0,6}(?:学习|制作)",text):return None
    if not re.search(r"查|看|核对|多少|还差|报一下|告诉我|进度[？?。]?$",text):return None
    role="companion" if "同伴" in text else "hero"
    card=state["party"].get(role,{})
    rows=sheet(card)
    if role=="companion":research.shared_notes(state,card,rows)
    specific=[p for p in rows if p["name"] in text]
    facts=specific or rows
    reply="\n".join(p["name"]+"："+p["detail"] for p in facts) if facts else "角色卡上还没有登记休整活动。"
    return reply,[]


def booked_lesson(text,state,world):
    """Resolve a plainly dated lesson with a named, local, consenting teacher."""
    hero=state["party"].get("hero")
    if not hero or state.get("combat",{}).get("active"):return None
    if not state.get("downtime_offers"):return None
    eligible=[x for x in state["downtime_offers"] if x["kind"]=="teacher" and x["name"] in text and x["subject"] in text
              and grant(state,"teacher",x["subject"],world["location"],world["epoch"],x["name"],hero["id"])]
    if len(eligible)!=1:return None
    offer=eligible[0]
    body=re.sub(r"[\s，,。！!]","",text)
    waiting=re.match(r"我(?:先)?("+NEXT_DAY_WAIT.pattern+r")(?:再|然后|届时|到时)?",body)
    delay=0
    if waiting:
        if nutrition_cutoff(state) is not None:return None
        delay=1440-state["minutes"]%1440
        if not float(delay).is_integer():return None
        body="我"+body[waiting.end():].removeprefix("我")
    grammar=(r"我(?:留下来)?(?:今天)?(?:开始|继续)?(?:跟|随|向)"+re.escape(offer["name"])+r"(?:老师)?(?:学习|学|练习)"
             +re.escape(offer["subject"])+r"(?:今天|今日)?(?:先)?(?:认真)?(?:练|学|上课|学习)?("+NUM+r")(小时|分钟)(?:付一天学费|照约付费|按约付费)?")
    m=re.fullmatch(grammar,body)
    if not m:return None
    minutes=library_trade._number(m[1])*(60 if m[2]=="小时" else 1)
    refs=[library.read(DAY),library.read(TRAIN)]
    if not all(refs):return None
    evidence=[{"id":ref["id"],"title":ref["title"],"quote":ref["text"].split("\n",2)[-1].rstrip("0123456789\n")}
              for ref in refs]
    barrier=class_access(hero,offer,state["minutes"]+delay)
    if barrier:
        return {"sources":refs,"recall":"","state":state,"world":world,"plan":{},"outcomes":[],"evidence":evidence,
                "fixed_reply":f"{offer['name']}的课还没开始。{barrier}\n今天的学费和训练进度均未登记。"}
    op={"op":"downtime","mode":"train","actor":"hero","subject":offer["subject"],"teacher":offer["name"],"minutes":minutes}
    ops=[{"op":"advance","minutes":int(delay)},op] if delay else [op]
    start=len(state["rolls"])
    try:
        out=transactions.apply(state,ops,refs,user_request=text,travel_context={"origin":world["location"],"downtime_epoch":world["epoch"]})
    except ValueError:return None
    return {"sources":refs,"recall":"","state":state,"plan":{"ops":ops,"citations":[TRAIN,DAY],"verified":evidence,"intrinsic_time_only":True,"booked_lesson":True},
            "outcomes":out,"rolls":state["rolls"][start:]}


def bind_rule_extensions(
    *, transactions_provider,
):
    """Install domain providers during engine initialization."""
    global transactions
    transactions = transactions_provider
