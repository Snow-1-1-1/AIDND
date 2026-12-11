from view.reputation import NAMES, journal, enabled, projects, public
"""Optional, individual DMG 19 renown from witnessed faction work."""
import re

from books import library
from dm import party_witnesses, text_match
from engine import work_witness


SOURCE="dmg:r19-224"
OPTION="dmg:r19-0"
MECHANICS={"repair":("修","补合","接合"),"return":("归还","送还","交还","送回","交付","带回","送交"),"report":("调查","查明","查清","查实","勘察","查验","检查","查一查")}
OFFER_TERMS=("委托","委派","交给你","拜托","托付","请你","请帮","帮我","帮我们","劳烦","就算交差","算你交差","工钱按件算")
ACCEPTED_TERMS=("验收通过","验收合格","验收了","通过验收","交差了","我留着交差","交接完毕","修好了","修好啦","确实修好","已修复","能用了","能用啦","可以用了","可以用啦","收到了","完好如初","已经收下","当场收下","合格了","算成了","做完了","我确认","我们确认","我收下","我们收下","我已收到","我们已收到","我收到","我们收到","我接收","我们接收","我接受","我们接受","我认可","我们认可")
CONSENT_OFFER=re.compile(r"(?:(?:你|您).{0,8}(?:愿意|同意).{0,32}(?:登记|记[入进在]|记.{0,7}(?:名簿|往来簿))|(?:登记|记[进入]).{0,20}(?:愿意|同意|可以吗))")
JOINT=re.compile(r"(?:两|三|四|这几|全|每)(?:项|样|件|部|一件|一项).{0,8}(?:都|一起|全部).{0,30}(?:交差|完成|才算|才结)|全都.{0,12}(?:做好|完成).{0,12}(?:交差|算完)")
WAIVE_TERMS=("不用你","不必你","无须你","免了","免除")
BLOCK_TERMS=("谎称","自称","转述","听说","没有验收","没有收到","没有完成","没有修好","没有确认","没有委托","尚未验收","尚未完成","尚未修好","未能确认","未能验收","未能收到","未确认","未验收","未收到","不予验收","若能","假如","如果","还没","不能确认")
AFFIL_TERMS=("代表","成员","负责人","会长","书记","会计","管事","掌柜","领队","执事","职员","雇员","保管员","库管","接洽员","书记员","理事")
_AFFIL_DENY=("自称","冒充","听说","假装","不是","不能","不可","不再","不代表","并非","曾经是","原来是","已离开","已退出")
_AFFIL_LEFT=("被开除","离开","脱离","退出","辞职","不再代表","无权代表")
_ACK_DENY=("等等","尚待验收","不算完成","不予完成","不能完成","还需查","还需核","还需验收","你说","你自称")
_RETURN_VERBS=("交给","交还","归还","递给","送回","交付","送交")
_REPORT_VERBS=("发现","查明","确认","辨认出","看清","找到","查出")
_DEMO_REFS=("这把","把它","这件","这个","这东西","认它")
_VALID_SCENE_SKIP=("如果","假如","将来","可能","规则","曾经","那次","上次","是否","能否","没有","并未")


def _has_offer(text):
    return text_match.has_any(text,OFFER_TERMS) or ("帮" in text and text_match.has_any(text,("能否","可愿","能不能"))) or ("托给" in text and "这件事" in text) or (text_match.has_any(text,("修好","送回","归还")) and text_match.has_any(text,("我付","我给")))


def _has_accepted(text):
    return text_match.has_any(text,ACCEPTED_TERMS) or text.startswith(("成了，","成了。","成了！"))


def _has_waive(text):
    return text_match.has_any(text,WAIVE_TERMS) or (text_match.has_any(text,("单独","单算","另外","另行")) and text_match.has_any(text,("委托","差事","任务")))
GUIDE="""如本桌启用组织声望，公开现场确有机会才额外输出 renown_events 数组，否则省略。offer/interest/ack 三种 kind；organization 为确已公开的组织全名，contact 为当场有身份的NPC姓名，focus 为实物或调查对象的精确短称（须在这人的原话中出现），method 为 repair/return/report，witness 为发言人当场直接说的连续文字。offer 是代表明确委派，interest 是公开说明组织目标或直接利益。玩家自称或建议不等于NPC授权，NPC可以拒绝。每项行动由玩家决定。ack 是该委托人亲自确认已完成；独立原话应明确对象与验收结果。judgment 由DM择 grant/defer/decline，直接获益时 benefit=direct，仅符合组织宗旨=aligned。已验收的确有实绩的非战斗工作亦可以按本桌酌情授予；无实绩时等待，绝不在叙述先声称已经增加声望、获得头衔或资源。无角色明确提出要求时不要强插组织邀约。"""










def context(state,world):
    if not enabled(world):return {}
    hero=state.get("party",{}).get("hero",{})
    return {"本桌组织往来":{"规则":"DMG第19页；已选用。只有实际完成且已核准才可能提升。","我的公开事项":[
        {k:p[k] for k in ("organization","contact","focus","method","status","commissioned")} for p in projects(world,hero.get("id"))[-12:]]}}


def evidence(sid):
    src=library.read(sid)
    lines=src["text"].splitlines()[2:]
    quote="\n".join(lines[:5])
    if sid==SOURCE:
        terms=re.search(r"躬行一项.*?组织内声望提升\s*2。",src["text"],re.S)
        if terms:quote=terms[0]
    return {"id":sid,"title":src["title"],"quote":quote}


def _checkpoint(state,world,text,ref=OPTION):
    return {"sources":[],"evidence":[evidence(ref)],"state":state,"world":world,"plan":{},"outcomes":[],"fixed_reply":text}


def validate_scene(scene):
    if "声望" not in scene:return
    number=r"[0-9零一二两三四五六七八九十百]+"
    for clause in text_match.split_sentences(scene):
        if text_match.has_any(clause,_VALID_SCENE_SKIP):continue
        if re.search(fr"声望\s*(?:[+＋]|(?:已)?(?:提升|增加|提高|上涨|奖励|加上|上升)(?:了|至|到)?)\s*{number}|(?:授予你|给你|你(?:本次|因此|现在)?(?:已)?(?:获[得取]|得到了))\s*{number}\s*点.{0,6}声望",clause):
            raise ValueError("请只描写已发生的行为、组织授权和NPC验收；本次声望点数由持久账本结算后单独显示。")


def _show(state,world):
    view=public(state,world)
    rows=[f"{r['name']}：{r['points']} 点。" for r in view["organizations"]]
    rows.extend(f"{r['title']}（{r['contact']}）：{r['status']}。"+(f"原约定：“{r['requirement']}”" if r.get("requirement") else "") for r in view["projects"])
    for org in view["organizations"]:
        rows.extend(f"{h['task']}获 {h['points']} 点。{h['basis']}。见证：“{h['witness']}”" for h in org["history"])
    return ("本桌已启用组织声望。" if view["enabled"] else "本桌未启用组织声望。")+("\n"+"\n".join(rows) if rows else "当前主角尚无登记的组织往来，起始声望为 0。")


def _latest_scene(state,world,recent):
    speech=next((m for m in reversed(recent) if m.get("role")=="assistant" and m.get("scene_place")),None)
    if speech and speech["scene_place"]==world["location"] and speech.get("witnessed_for",{}).get("hero")==state["party"]["hero"]["id"]:
        prior={"draft":{"observations":speech["text"],"location":speech["scene_place"]},"outcomes":speech.get("rolls",[])}
        settle(state,state,world,prior,"",speech["action_id"],speech)


def _decision(p,turn,other):
    from llm import deepseek
    if p.get("last_judged")==p["ack"]["turn"]:return "DM 已就这份见证作过裁定，现阶段仍为"+NAMES[p["status"]]+"。"
    ruling=p.get("pending_judgment")
    if ruling not in ("grant","defer","decline"):
        try:
            ruling=deepseek.ask("你是本桌DM。根据本地原文与独立记录，酌定是否为这项已验收的任务授予组织声望。一般在经验奖励时授予；本桌可在有意义且已验收的非战斗任务完成时单独裁定，也可暂缓或不授予。只返回JSON {judgment:grant/defer/decline}。无需计算点数。",{
                "规则":library.read(SOURCE)["text"][:550],"邀约原话":p["offer"]["line"],"实绩":p["proof"],
                "验收原话":p["ack"]["line"],"特别委派":p["commissioned"],"组织获益事实":p.get("benefit") or "未另证实"},
                stage="组织声望裁定",temperature=0,max_tokens=72).get("judgment")
        except deepseek.ModelError:
            return "已保存验收，DM 的声望裁定暂未完成，可稍后继续。"
    if ruling not in ("grant","defer","decline"):return "已保存验收，暂待 DM 作出明确的声望裁定。"
    p["last_judged"]=p["ack"]["turn"]
    return _award(p,{"judgment":ruling},turn,other)


def checkpoint(text,state,world,recent=(),turn=None):
    toggle=re.fullmatch(r"(?:桌外[，：: ]*|本桌|请|我希望|我们|请为本桌|从现在起|采用|请DM|请主持人|我想)*(开启|启用|采用|关闭|停用)(?:本桌|战役|城主指南|DMG|的|可选|选用|组织|派系|第19页|第\s*19\s*页|《城主指南》)*声望(?:的)?(?:规则|系统|选项|机制|记录)?[。！ ]*",text,re.I)
    if toggle:
        turn_on=toggle[1] not in ("关闭","停用")
        settings=world.setdefault("renown",{})
        if turn_on and not settings.get("enabled"):settings["since"]=turn
        settings["enabled"]=turn_on
        return _checkpoint(state,world,"已启用组织声望。从现在的组织往来分别记录，完成后由 DM 依实际见证决定是否授予。" if turn_on else "已停用组织声望。既有记录仍可查阅。")
    if not state.get("party",{}).get("hero"):return None
    registration=text_match.has_any(text,("我愿意","我同意","我答应","我接受","我不愿意","我不同意","我拒绝")) and text_match.has_any(text,("记进","记入","登记","记在","记录","往来簿","名簿"))
    review=text_match.has_any(text,("请","让")) and text_match.has_any(text,("dm","主持","城主"),ci=True) and text_match.has_any(text,("裁定","判断","审核")) and "声望" in text
    if enabled(world) and (registration or review) and not text_match.has_any(text,("如果","然后","顺便","另外","并买","并去","并领取","？","?")) and not ("给我" in text and "点" in text):
        owner=state["party"]["hero"]["id"]
        if any(p["status"]=="proved" for p in projects(world,owner)):_latest_scene(state,world,recent)
        options=[p for p in projects(world,owner) if p["status"] in ({"consent"} if registration else {"waiting"})]
        named=[p for p in options if any(p[k] in text for k in ("organization","contact","focus"))]
        if len(named or options)==1:
            p=(named or options)[0]
            if registration:
                if p["ack"].get("place",p["place"])!=world["location"] or not party_witnesses.present(state["party"]["hero"],world["location"]):
                    return _checkpoint(state,world,"需要先回到对方所在的地点，或实际传达这项选择。",SOURCE)
                if text_match.has_any(text,("不愿意","不同意","拒绝")):
                    p["status"]="no_award"
                    return _checkpoint(state,world,"你选择不留名。这次委托已完成，本次不登记声望。",SOURCE)
                p["registration"]["consent_turn"]=turn
                p["status"]="waiting"
            return _checkpoint(state,world,_decision(p,turn,projects(world,owner)),SOURCE)
        if review:return _checkpoint(state,world,"当前没有能凭已有实绩及验收记录裁定的单一事项。"+_show(state,world),SOURCE)
    asks=bool("声望" in text and (text_match.has_any(text,("面板","来源记录","声望记录","声望明细","有多少","有几点","的声望是")) or text_match.has_any(text,("查看","查查","查询","查一下","当前","目前","现在","已有","记了","我的"))))
    self_grant=bool("声望" in text and text_match.has_any(text,("给我","给自己","替我","让我","我要","直接","自己","加上","加到","增加到","记上","记为","领取","领到","补发","授予我","奖励我","改成","设为")) and not text_match.has_any(text,("查规则","书上","原文","若","假设","能否","如果","多少","规则写","规则怎么","规则解释")))
    if (asks or self_grant) and not text_match.has_any(text,("查规则","手册怎么","手册里怎么","指南","原文","如果","然后","顺便","并去","并跟","并问","并购买","并前往","我问","我向","什么情况","声望吗")):
        extra="声望按当事角色的任务实绩、组织验收和 DM 裁定登记。" if self_grant else ""
        return _checkpoint(state,world,extra+_show(state,world),SOURCE)
    if not enabled(world):return None
    accept=text_match.has_any(text,("接下","接受","承接","接了","同意接","重新接下")) and "我" in text
    decline=text_match.has_any(text,("不接","拒绝","婉拒","放弃")) and "我" in text
    if (accept or decline) and len(text)<72 and not text_match.has_any(text,("然后","接着","并且","顺便","同时","再去","如果","但是","？","?")):
        if recent and not projects(world,state["party"]["hero"]["id"]):
            # Recover an exact published invitation even if the optional model
            # metadata was absent on the speaking turn. Use this hero's latest
            # witnessed scene at this site, after the table enabled the rule.
            history=list(recent)
            since=journal(world).get("since")
            for i,m in enumerate(history):
                if m.get("role")=="assistant" and (since and m.get("action_id")==since or not since and m.get("text","").startswith("已启用组织声望。")):
                    history=history[i+1:]
                    break
            else:history=[]
            _latest_scene(state,world,history)
        ps=projects(world,state["party"]["hero"]["id"])
        options=[p for p in ps if p["status"] in ("offer","declined","active") and (p["focus"] in text or p["organization"] in text or p["contact"] in text)]
        if not options and text_match.has_any(text,("委托","差事","任务","活")) and "这" in text:
            options=[p for p in ps if p["status"]=="offer"]
        if len(options)==1:
            p=options[0];p["status"]="active" if accept else "declined"
            return _checkpoint(state,world,f"{p['title']}：{NAMES[p['status']]}。约定人是{p['contact']}。",SOURCE)
    return None


def _attributed(scene,contact,witness,people):
    if not witness or len(witness)<4 or len(witness)>320:return False
    return any(speaker==contact and witness in speech for speaker,speech in work_witness._speeches(scene,{*people,contact}))


def _affiliated(world,hero,org,npc,scene,speech):
    def declaration(line):
        if org not in line or text_match.has_any(line,_AFFIL_DENY):return False
        if any(p+org in line for p in ("我是","我代表","我来自","我是替","我们是","我们","我受")):return True
        if npc in line and text_match.has_any(line,AFFIL_TERMS):
            return any(org+t in line or org+"的"+t in line for t in AFFIL_TERMS) or text_match.has_any(line,("属于"+org,"供职于"+org,"代表"+org))
        return False
    visible=[m for m in world.get("memories",[]) if m.get("visible") and m.get("epoch")==world.get("epoch",0)
             and m.get("kind") in {"event","npc"} and str(m.get("source","")).startswith("本次亲历")
             and (not m.get("witness_ids") or hero in m["witness_ids"].values())]
    for m in reversed(visible):
        line=m.get("text","")
        if npc in line and org in line and text_match.has_any(line,_AFFIL_LEFT):return False
        if npc in line and declaration(line):break
    if declaration(speech):return True
    # The narrator can establish a representative's identity. Do not take
    # another speaker's assertion or private NPC-sheet field as public proof.
    prose=work_witness.SPEECH.sub("",scene)
    if any(declaration(s) for s in text_match.split_sentences(prose)):return True
    for m in reversed(visible):
        if any(declaration(s) for s in text_match.split_sentences(m.get("text","")) if npc in s):return True
    return False


def _benefit(speech,org,focus):
    if focus not in speech or text_match.has_any(speech,BLOCK_TERMS):return ""
    groups=("我们","本会","本组织","公会","教团","协会","商会",org)
    if any(g in speech for g in groups):
        if text_match.has_any(speech,("自用","直接受益","直接获益","自己的","自己使用","正用","在用","急用","正需","急需","要用","用来","需要","财物","收回","用得上")):
            return "direct"
        if any(f"{verb}{g}" in speech or f"{verb}给{g}" in speech for verb in ("归还","交还","送回","返还") for g in groups):
            return "direct"
        if any(f"{verb}{g}{own}" in speech for verb in ("修好","修好了") for g in groups for own in ("的","自己的")):
            return "direct"
    if text_match.has_any(speech,("宗旨","利益","职责","目标")) and text_match.has_any(speech,("符合","是")):return "aligned"
    return ""


def _identity(p):
    return (p["owner"],p["organization"],p["contact"],p["focus"],p["method"])


def _joint_terms(line,focus):
    if not JOINT.search(line):return None
    from books import book_tables
    terms=[]
    for m in re.finditer(fr"({book_tables.NUM})(?:只|把|件|个|盏|张|枚)([\u3400-\u9fff]{{2,12}}?)(?=的|坏了|破了|需要|松了|都有)",line):
        if m[2]!=focus:terms.append({"object":m[2],"count":book_tables.integer(m[1]),"done":[]})
    return {"line":line,"terms":terms}


def _remaining(p,before,after):
    joint=p.get("joint")
    if not joint or joint.get("waived"):return False
    if p["method"]!="repair" or not joint["terms"]:return True
    here=p["place"];original=before.get("scene_defects",{}).get(here,[])
    repaired=after.get("scene_defects",{}).get(here,[])
    for term in joint["terms"]:
        for r in repaired:
            if not r.get("name","").endswith(term["object"]) or r.get("repaired_by")!=p["owner"] or r.get("status")!="已修复":continue
            identity=[r["name"],r.get("receipt")]
            if identity not in term["done"] and any([old["name"],old.get("receipt")]==identity and old["status"]=="破损" for old in original):
                term["done"].append(identity)
    return any(len(t["done"])<t["count"] for t in joint["terms"])


def _repair_rows(state,role):
    card=state["party"].get(role,{})
    return [*card.get("item_defects",[]),*(r for v in state.get("scene_defects",{}).values() for r in v)]


def _public_orgs(world,owner,npc):
    record=world.get("people",{}).get(npc,{})
    facts=[m["text"] for m in world.get("memories",[]) if m.get("visible") and m.get("epoch")==world.get("epoch",0)
           and m.get("kind") in {"event","npc"} and str(m.get("source","")).startswith("本次亲历") and npc in m.get("text","")]
    names={f.get("subject","") for f in record.get("facts",{}).values() if f.get("field") in {"身份","关系"}}
    for line in facts:
        names.update(re.findall(r"(?:是|代表|来自|担任)([\u3400-\u9fff·]{2,16}?(?:公会|协会|教团|商行|联盟|商会|学院|行会))",line))
    return [n for n in names if len(n)>2 and _affiliated(world,owner,n,npc,"","")]


def _spoken_focus(focus,speech,scene,objects):
    if focus in speech:return True
    # A demonstrative reference is usable only when the scene names the exact
    # object and no second known object could have the same noun.
    return (len(focus)>=3 and focus[-2:] in scene and sum(x.endswith(focus[-2:]) for x in set(objects))==1
            and (focus[-2:] in speech or text_match.has_any(speech,_DEMO_REFS)))


def _dialogue_rows(state,world,scene,log,people):
    owner=state.get("party",{}).get("hero",{}).get("id")
    place=world["location"]
    objects={r["name"] for r in state.get("scene_defects",{}).get(place,[]) if owner in r.get("viewers",[])}
    result=[]
    for npc,speech in work_witness._speeches(scene,people):
        for p in log:
            if (p["owner"]==owner and p["contact"]==npc and p.get("proof") and p["status"] in {"proved","waiting"}
                    and _has_accepted(speech) and _spoken_focus(p["focus"],speech,scene,[*objects,p["focus"]])):
                result.append({"kind":"ack","organization":p["organization"],"contact":npc,"focus":p["focus"],
                               "method":p["method"],"witness":speech})
        if not _has_offer(speech) or not text_match.has_any(speech,MECHANICS["repair"]):continue
        selected=[f for f in objects if _spoken_focus(f,speech,scene,objects)]
        orgs=_public_orgs(world,owner,npc)
        if len(selected)==len(orgs)==1:
            result.append({"kind":"offer","organization":orgs[0],"contact":npc,"focus":selected[0],
                           "method":"repair","witness":speech})
    return result


def _work(before,after,p,ck,request,turn):
    role=p["role"];user=after["party"].get(role,{})
    if user.get("id")!=p["owner"] or before["party"].get(role,{}).get("id")!=p["owner"]:return
    focus=p["focus"]
    if p["method"]=="repair":
        if after.get("scene_location")!=p["place"]:return
        for r in _repair_rows(after,role):
            if r.get("name")!=focus or r.get("status")!="已修复" or r.get("repaired_by")!=p["owner"]:continue
            if p.get("asset_receipt") and r.get("receipt")!=p["asset_receipt"]:continue
            matches=[x for x in _repair_rows(before,role) if x.get("name")==focus and x.get("defect")==r.get("defect") and x.get("receipt")==r.get("receipt")]
            if any(x.get("status")=="破损" for x in matches):
                return {"turn":turn,"line":focus+"的"+r["defect"]+"已经修复。","source":r.get("spell_source","现场")}
    if p["method"]=="return":
        prev=before["party"][role].get("inventory",{}).get(focus,0)
        now=user.get("inventory",{}).get(focus,0)
        moved=any(o.get("op")=="item" and o.get("actor","hero")==role and o.get("item")==focus and isinstance(o.get("quantity"),int)
                  and o["quantity"]<=-p.get("quantity",1) for o in ck.get("plan",{}).get("ops",[]))
        if moved and prev-now>=p.get("quantity",1) and text_match.has_any(request,_RETURN_VERBS) and focus in request and p["contact"] in request and after.get("scene_location")==p["place"]:
            return {"turn":turn,"line":f"{focus}已从{user['name']}的行囊移交给{p['contact']}。","source":"行囊出入账"}
    if p["method"]=="report":
        ops=[op for op in ck.get("plan",{}).get("ops",[]) if op.get("op")=="check"]
        rolls=[row for row in ck.get("rolls",[]) if isinstance(row,dict) and row.get("success") is True and not row.get("hidden")
               and row.get("check_actor")==role and focus in row.get("check_reason","")]
        obs=ck.get("draft",{}).get("observations","")
        if (len(ops)==1 and ops[0].get("actor","hero")==role and focus in request and focus in ops[0].get("reason","")
                and rolls and focus in obs and text_match.has_any(obs,_REPORT_VERBS)):
            return {"turn":turn,"line":next((s.strip()[:180] for s in text_match.split_sentences(obs) if focus in s and s.strip()),focus),"source":"现场实际检定"}
    return None


def _award(p,row,turn,other):
    """The DM chooses whether to grant. The ledger alone determines the amount."""
    if p.get("award") or p["status"]=="no_award" or not p.get("proof") or not p.get("ack"):return ""
    choice=row.get("judgment")
    if choice=="decline":
        p["status"]="no_award"
        return "组织事项已验收。DM 本次决定不授予声望。"
    category="commissioned" if p["commissioned"] else p.get("benefit")
    if choice!="grant" or category not in {"commissioned","direct","aligned"}:
        p["status"]="waiting"
        return "组织事项已验收，声望暂缓授予。"
    if any(q is not p and q["owner"]==p["owner"] and q["organization"]==p["organization"] and q.get("award")
           and q.get("proof",{}).get("turn")==p["proof"]["turn"] and q["method"]==p["method"] and q["focus"]==p["focus"]
           for q in other):
        p["status"]="no_award"
        return "这项实绩已经计入本人在该组织的声望。"
    points=1 if category=="aligned" else 2
    basis={"commissioned":"组织特别委派的事项已完成并验收","direct":"本次行动已让组织直接受益","aligned":"本次行动符合组织利益"}[category]
    p["award"]={"points":points,"basis":basis,"witness":p["ack"]["line"],"source":SOURCE,"turn":turn}
    p["status"]="awarded"
    return f"{p['organization']}声望 +{points}，记在{p['actor_name']}名下。{basis}。"


def settle(before,after,world,ck,request,turn,witnesses):
    if not enabled(world) or not before.get("party"):return []
    ledger=world["renown"];log=ledger.setdefault("projects",[])
    draft=ck.get("draft") or {}
    scene=draft.get("observations","")
    if not isinstance(scene,str) or not scene:return []
    actual=witnesses.get("witnessed_for",{})
    notes=[]
    people=set(world.get("people",{}))
    people.update(x["name"] for x in draft.get("npc_updates",[]) if isinstance(x,dict) and isinstance(x.get("name"),str))
    for p in log:
        if p["owner"]!=actual.get(p["role"]):continue
        if p.get("proof") and p["status"] in {"proved","partial"}:
            if "joint" not in p:p["joint"]=_joint_terms(p["offer"]["line"],p["focus"])
            if p.get("joint") and not p["joint"].get("waived"):
                for npc,line in work_witness._speeches(scene,people):
                    if (npc==p["contact"] and _has_waive(line) and not text_match.has_any(line,BLOCK_TERMS) and
                            (p["focus"] in line or any(t["object"] in line for t in p["joint"]["terms"]))):
                        p["joint"]["waived"]={"line":line,"turn":turn}
                        break
            if _remaining(p,before,after):p["status"]="partial"
            elif p["status"]=="partial":p["status"]="proved"
        if p["status"] not in {"offer","active"}:continue
        if p.get("joint"):_remaining(p,before,after)
        if proof:=_work(before,after,p,ck,request,turn):
            proof["本次经验变化"]=after["party"][p["role"]].get("xp",0)-before["party"][p["role"]].get("xp",0)
            p["proof"]=proof;p["status"]="partial" if _remaining(p,before,after) else "proved"
            notes.append(p["title"]+("已有现场实绩，原约定还有其他交差条件。" if p["status"]=="partial" else "已有现场实绩，等待"+p["contact"]+"验收。"))
    entries=draft.get("renown_events") or []
    if not isinstance(entries,list):entries=[]
    place=draft.get("location") or world["location"]
    fallback=_dialogue_rows(after,world,scene,log,people)
    for row in [*entries[:8],*fallback]:
        if not isinstance(row,dict):continue
        kind=row.get("kind")
        if kind not in ("offer","interest","ack"):continue
        org,npc,focus,speech=(row.get(k) for k in ("organization","contact","focus","witness"))
        if not all(isinstance(v,str) and 1<len(v.strip())<=50 for v in (org,npc,focus)) or not isinstance(speech,str):continue
        if npc not in people or any(c.get("name")==npc for c in after["party"].values()):continue
        speech=speech.strip().strip('“”「」‘’')
        objects=[r["name"] for r in after.get("scene_defects",{}).get(place,[])]
        if not _attributed(scene,npc,speech,people) or not _spoken_focus(focus,speech,scene,objects) or text_match.has_any(speech,BLOCK_TERMS):continue
        role=row.get("actor","hero")
        if role not in ("hero","companion"):continue
        actor=after["party"].get(role,{});owner=actor.get("id")
        if not owner or actual.get(role)!=owner or not party_witnesses.present(actor,place):continue
        if role=="companion" and actor["name"] not in speech:continue
        method=row.get("method")
        if not isinstance(method,str) or method not in MECHANICS:continue
        info={"organization":org,"contact":npc,"focus":focus,"method":method,"owner":owner}
        p=next((x for x in log if _identity(x)==_identity(info)),None)
        if kind in ("offer","interest"):
            if p or not _affiliated(world,owner,org,npc,scene,speech) or not text_match.has_any(speech,MECHANICS[method]):continue
            if re.search(r"(?:拒绝|暂不|暂缓|不(?:会|能|肯|想|愿|予)?|还没(?:有)?|并未).{0,8}(?:委托|委派|交给你|托付|请你)|不(?:想|需要|必)(?:你|你来).{0,5}(?:修|还|查)",speech):continue
            commissioned=kind=="offer" and _has_offer(speech)
            if commissioned and any(text_match.has_any(str(note),("没有答应","仍未答应")) or ("拒绝了" in str(note) and "请求" in str(note)) for note in ck.get("outcomes",[])):continue
            benefit=_benefit(speech,org,focus)
            if not commissioned and not benefit:continue
            title={"repair":"修补","return":"归还","report":"查明"}[method]+focus
            p={**info,"actor_name":actor["name"],"role":role,"title":title,"place":place,"offer":{"turn":turn,"line":speech},
               "commissioned":commissioned,"benefit":benefit,"status":"offer"}
            for who,line in work_witness._speeches(scene,people):
                if who==npc and (joint:=_joint_terms(line,focus)):p["joint"]=joint;break
            if method=="repair":
                receipts={r.get("receipt") for r in after.get("scene_defects",{}).get(place,[]) if r.get("name")==focus and r.get("status")=="破损"}
                if len(receipts)==1:p["asset_receipt"]=receipts.pop()
            if method=="return":
                from books import book_tables
                qty=re.search(fr"({book_tables.NUM})(?:把|枚|根|份|件|支|本|瓶|袋|箱|张|块){re.escape(focus)}",speech)
                p["quantity"]=book_tables.integer(qty[1]) if qty else 1
                if not p["quantity"]:continue
            log.append(p);notes.append(f"已记下{org}与{npc}提出的事项：{title}。你可以接受、婉拒或另作打算。")
        elif (p and p.get("proof") and p["status"] in {"proved","waiting"} and npc==p["contact"] and
              _has_accepted(speech) and not text_match.has_any(speech,_ACK_DENY)):
            if p.get("ack",{}).get("line")==speech:continue
            p["ack"]={"turn":turn,"line":speech,"place":place}
            p["benefit"]=_benefit(speech,org,focus) or p["benefit"]
            consent=next((s for who,s in work_witness._speeches(scene,people|{npc}) if who==npc and CONSENT_OFFER.search(s)),None)
            if consent:
                p["registration"]={"line":consent,"turn":turn}
                p["pending_judgment"]=row.get("judgment")
                p["status"]="consent"
                notes.append(f"{npc}已验收{focus}，询问你是否同意留名。")
            else:
                if row.get("judgment") in ("grant","defer","decline"):p["last_judged"]=turn
                if notice:=_award(p,row,turn,log):notes.append(notice)
    return notes
