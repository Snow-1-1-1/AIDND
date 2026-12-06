from engine import characters
from engine import checks
from engine import rules_conditions
from engine import rules_d4
from engine import rules_divination
from engine import rules_dragonborn
from engine import rules_effects
from engine import rules_exploration_magic
from engine import rules_forms
from engine import rules_hiding
from engine import rules_silence
from engine import rules_web
from engine import rules_wild_shape
from adventures import hooks as adventure_hooks
"""Message (PHB 259). Keep the whispered speech and the return whisper with their actual participants."""
import math
import re

from books import library

NAME="传讯术"
REF="phb:r259-1173"
MIND="唤醒心灵"
MIND_REF="phb:r110-355"
SCHEMA=("传讯术用cast,target,message（玩家实际低语的原话），language可选。120尺，只指向一个已有生物；"
        "墙后须有已结识且知道它现在在那里的凭据。旁听者、无关NPC和公开记事不能获悉私语。"
        "收信者可以在一轮内自愿低语回复一次；独立使用message_reply，不能由发信人替对方编造回信。")
WIRES={"铜线","一小段铜线"}
BLOCK={"石":12,"普通金属":1,"金属":1,"木":36,"木料":36}


def evidence():
    src=library.read(REF)
    return src,{"id":REF,"title":src["title"],"quote":src["text"].split("持续时间：1 轮\n")[1]}


def spoken(value):
    checks.require(isinstance(value,str) and 0<len(value.strip())<=500,"请给出这次实际低声说出的一段话。")
    return value.strip()


def material(card,item,owner):
    if item in WIRES:checks.require(card.get("inventory",{}).get(item,0)>0,"你身上没有所指的铜线。")
    foci={"法师":["奥术法器"],"术士":["奥术法器"],"吟游诗人":characters.BARD_FOCI}.get(owner,[])
    if not item:
        choices=[n for n in card.get("hands",{}).values() if n in [*foci,*WIRES]]
        return next((n for n in [*choices,"材料包",*foci,*sorted(WIRES)] if card.get("inventory",{}).get(n,0)>0),None)
    return item


def identity(card,key):
    return (card.get("id") or key)+"/"+card["name"]


def languages(card):
    from engine import languages as langs
    form=rules_forms.active(card)
    if form:return set(form.get("form_languages",[])),not rules_wild_shape._can_speak(form)
    if card.get("class"):
        known=set(card.get("languages",[]))-set(langs.SECRET)
        if card.get("class")=="德鲁伊" or card.get("class_levels",{}).get("德鲁伊"):known.add("德鲁伊语")
        return known,False
    row=langs.voice_line(card) or {}
    return set(row.get("known",[])),row.get("no_voice",not row.get("known"))


def speech_language(card,choice=None):
    known,no_voice=languages(card)
    checks.require(not no_voice and known,"当前生物无法以已核实的口语低声说话。")
    if choice:
        checks.require(choice in known,"说话者不掌握指定的口语。")
        return choice
    return "通用语" if "通用语" in known else sorted(known)[0]


def position(s,key):
    card=checks.actor(s,key)
    checks.require(card.get("status") not in {"dead","escaped"} and rules_dragonborn.present(s,key,card),
              "先确认现场确有这个生物，并知道应当指向何处。")
    point=rules_web.position(s,key)
    checks.require(point is not None,"先核实现场二者的位置和距离。")
    return rules_silence.coordinates(point)


def same_point(raw,point):
    return raw is not None and rules_silence.coordinates(raw)==point


def observations(s,world,recent):
    """Only the given character's already witnessed, located narration can ground a direction."""
    from engine import witnesses as party_witnesses
    result={}
    place=s.get("scene_location","") or world.get("location","")
    for key,card in s["party"].items():
        rows=[]
        for msg in party_witnesses.accounts(recent,card,key):
            if msg.get("scene_place")!=place or msg.get("private_spell"):continue
            from engine import rules_group_checks
            rows.append({"text":party_witnesses.account_text(msg,key),"current":msg.get("scene_moment")==rules_group_checks.moment(s)})
        if key=="hero":
            for m in world.get("memories",[]):
                if m.get("visible") and m.get("epoch")==world.get("epoch",0) and m.get("source")=="本次亲历 · "+place:
                    rows.append({"text":m.get("text",""),"current":m.get("time")==s["minutes"]})
        result[key]=rows
    return result


def locate(s,src,dst,witnesses):
    """Remembered acquaintanceship outlasts a scene. A position behind a barrier does not."""
    unit=checks.actor(s,dst)
    row={"familiar":src==dst,"behind":False,"opening":False,"solid":False,"walls":[],"via":[]}
    name=re.escape(unit["name"])
    for witness in witnesses.get(src,[]):
        text=witness["text"]
        for sentence in re.split(r"[。！？；\n]",text):
            # Reported, hypothetical and negative statements cannot prove a location.
            if re.search(r"传闻|听说|或许|可能|大概|如果|若是|也许|好像|没看见|不确定|猜测|“|「",sentence):continue
            if re.search(r"(?:熟识|认识多年|熟悉的同伴|曾一同旅行|旧友|老友).{0,12}"+name+
                         "|"+name+r".{0,12}(?:是你的旧友|是你熟识的|曾和你同行|你们相识已久)",sentence):
                row["familiar"]=True
            # A number on the combat map can locate a visible unit, but must not
            # reveal a concealed creature. Require current witnessed evidence.
            current=witness.get("current") is True
            if current and re.search(r"(?:亲眼见到|亲眼看到|亲眼看见|眼看着|看见|看到|确认)"+name+
                               r".{0,16}(?:墙后|门后|屏风后|屏障后|隔板后|转角后|拐角后|墙的另(?:一边|一侧)|在.{0,5}(?:墙|门|屏风|隔板)(?:的)?后)",sentence):
                row["behind"]=True
                if re.search(r"墙|门后|隔板|屏风|屏障",sentence):row["solid"]=True
                dimension=re.search(r"(\d+(?:\.\d+)?|一|两|二|三|六|十二)\s*(英?尺|英?寸)(?:厚的?|的厚度)?(石[墙板门]|木[墙板门]|普通金属[板墙门]?|铁[墙板门])",sentence)
                if dimension:
                    nums={"一":1,"两":2,"二":2,"三":3,"六":6,"十二":12}
                    n=nums.get(dimension[1],dimension[1])
                    kind={"石":"石","木":"木"}.get(dimension[3][0],"普通金属")
                    row["walls"].append({"material":kind,"inches":float(n)*(12 if "尺" in dimension[2] else 1)})
                if re.search(r"(?:薄铅片|一层铅|铅制[板墙门])",sentence):row["walls"].append({"material":"铅","inches":.01})
            if current and name in sentence and re.search(r"(?:贯通|连通|直通|通往|通向).{0,12}"+name+
                       "|"+name+r".{0,10}(?:所在|一侧).{0,12}(?:贯通|连通|直通)",sentence) and re.search(r"敞开的门洞|贯通的孔洞|敞开的缺口|相通的转角|开着的门洞",sentence):
                row["opening"]=True
                row["behind"]=True
                waypoint=re.search(r"(?:门洞|孔洞|缺口|转角)(?:位于|处于|位置为|坐标为?)?[（(]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[）)]",sentence)
                if waypoint:row["via"]=[list(map(int,waypoint.groups()))]
    return row


def facts(s,src,dst,here,there,witnesses):
    place=s.get("scene_location","")
    sender=checks.actor(s,src);target=checks.actor(s,dst)
    stored=s.get("arcane_paths",{}).get(place+"/"+sender.get("id",src),{}).get(dst,{})
    if stored and not (same_point(stored.get("origin"),here) and same_point(stored.get("point"),there)):
        stored={}
        checks.require(not target.get("unknown_barrier"),"两人位置已有变化，先重新确认现场的屏障和位置。")
    path=stored.get("path",{})
    relationship=locate(s,src,dst,witnesses)
    return relationship,path


def crosses_silence(s,place,points):
    for area in rules_silence.active(s):
        if area["place"]!=place:continue
        center=area["point"]
        for a,b in zip(points,points[1:]):
            v=[y-x for x,y in zip(a,b)]
            length=sum(x*x for x in v)
            factor=max(0,min(1,sum((p-x)*d for p,x,d in zip(center,a,v))/length)) if length else 0
            if math.dist(center,[x+factor*d for x,d in zip(a,v)])<=20:return True
    return False


def packet_path(s,src,dst,here,there,known,path):

    target=checks.actor(s,dst)
    walls=path.get("barriers",[]) or known["walls"]
    opening=known["opening"]
    module_wall=adventure_hooks.for_campaign(s).adventure_lookout.cover(s,src,dst)=="total"
    opaque=bool(walls or known["solid"] or module_wall or target.get("unknown_barrier") or path.get("visible") is False)
    concealed=(target.get("concealed") or "隐形" in rules_conditions.all_names(target)
               or rules_effects.effect_names(target)&{"隐形术","高等隐形术"} or rules_hiding.hidden_from(s,dst,src)
               or "目盲" in rules_conditions.all_names(checks.actor(s,src))
               or s.get("light_sources") and rules_exploration_magic.dark_line(s,src,dst))
    if src!=dst and (opaque or concealed):
        checks.require(known["behind"],"需要施法者实际掌握对方的当前位置，才能指向对方。")
    if src!=dst and (walls or known["solid"] or module_wall or target.get("unknown_barrier")) and not opening:
        checks.require(known["familiar"],"法术须穿过实体时，施法者须熟悉目标且知道它就在屏障后。")
        checks.require(walls,"屏障材质及厚度尚未核实，也未确认有能传递低语的开口。")
    if not opening:
        sizes={}
        for wall in walls:
            kind=wall["material"]
            if kind=="金属":kind="普通金属"
            if kind=="木料":kind="木"
            sizes[kind]=sizes.get(kind,0)+wall["inches"]
        if sizes.get("铅",0)>0 or any(sizes.get(k,0)>=n for k,n in BLOCK.items()):return False
    via=known["via"] if opening else []
    return not crosses_silence(s,s.get("scene_location",""),[here,*via,there])


def can_hear(s,key):
    card=checks.actor(s,key)
    return card.get("status")=="alive" and not rules_conditions.all_names(card)&{"耳聋","昏迷","石化"}


def understands(card,language,speaker):
    from engine import languages as player_languages
    return (player_languages.family(language) in {player_languages.family(n) for n in languages(card)[0]} or
            bool(rules_effects.effect_names(card)&{"巧言术","通晓语言"})
            or bool(languages(card)[0] and "巧言术" in rules_effects.effect_names(speaker)))


def bind(s,op,request,travel_context):
    message=spoken(op.get("message"))
    if request is not None:checks.require(message in request,"请保留施法者实际低语的原话。")
    checks.require(not any(k in op for k in ("reply","response","path","known_behind","familiar","reply_text","_witnesses")),
              "收信者的答复、双方位置与曾经见闻各有其来源。")
    caster=op.get("actor","hero")
    if op.get("metamagic")!="精妙法术":
        checks.require(not rules_silence.contains(s,s.get("scene_location",""),position(s,caster)),"沉默中无法提供传讯术的言语成分。")
    return {**op,"_witnesses":(travel_context or {}).get("message_witnesses",{})}


def guard(ops,request):
    speech=[o for o in ops if o.get("spell")==NAME or o.get("op")=="message_reply" or o.get("name")==MIND]
    for o in speech:
        if o.get("name")==MIND and request is not None:
            checks.require(spoken(o.get("message")) in request,"请给出实际要通过心灵传达的原话。")
    outside=request or ""
    for o in speech:
        line=o.get("message")
        if isinstance(line,str) and line:outside=outside.replace(line,"")
    for op in ops:
        if op.get("op") in {"effect","ruling","book_binding","item","resource","book_progress"}:
            checks.require(op.get("source")!=REF and op.get("name")!=NAME and NAME not in str(op.get("reason","")),"传讯术只能传递实际说出的低语。")
        if speech and op.get("op") in {"item","trade","recover","spawn","xp","revive"}:
            # An order or promise quoted in a whisper is not a second action.
            # Independent transfers still go through their normal validators.
            intents={"item":r"拾起|捡起|拿起|拿走|取走|收下|交给|递给|丢下|喝下|吃下",
                     "trade":r"购买|买下|卖给|出售", "recover":r"取回|拾回|收回",
                     "spawn":r"召唤|释放笼中", "revive":r"施放.{0,8}(?:复活|回生)|进行复活",
                     "xp":r"领取.{0,8}经验|结算.{0,8}经验"}
            kind=op["op"];item=op.get("item")
            checks.require(re.search(r"(?:我(?:自己|亲手)?|然后|随后|接着|同时|并|再)(?:从.{1,18}?)?(?:"+intents[kind]+")",outside)
                      and (kind not in {"item","trade","recover"} or isinstance(item,str) and item in outside),
                      "私语中的约定、呼唤或要求不能代替实际交接或到场。请按现场另行处理相应行动。")


def cast(s,op,out,caster,item):
    targets=rules_d4.targets(op)
    checks.require(len(targets)==1,"传讯术一次需指向一个实际生物。")
    dst=targets[0]
    start,end=position(s,caster),position(s,dst)
    checks.require(math.dist(start,end)<=120,"传讯术的目标须在120尺内。")
    sender,receiver=checks.actor(s,caster),checks.actor(s,dst)
    lang=speech_language(sender,op.get("language"))
    related,path=facts(s,caster,dst,start,end,op.get("_witnesses",{}))
    heard=packet_path(s,caster,dst,start,end,related,path) and can_hear(s,dst) and "沉默" not in rules_conditions.all_names(sender) and "沉默" not in rules_conditions.all_names(receiver)
    threads=s.setdefault("message_threads",[])
    num=s["message_sequence"]=s.get("message_sequence",0)+1
    t={"seq":num,"last_event":num,"sender":caster,"target":dst,"sender_id":identity(sender,caster),"target_id":identity(receiver,dst),
       "sender_name":sender["name"],"target_name":receiver["name"],"message":spoken(op.get("message")),"language":lang,
       "delivered":heard,"understood":heard and understands(receiver,lang,sender),"place":s["scene_location"],"until":round(s["minutes"]+.1,2),
       "initiative":bool(s["combat"].get("active")),"last_kind":"cast","ref":REF,"answered":False,
       "origin":start,"endpoint":end,"path_at_cast":path,"known_at_cast":related,"material":item}
    threads.append(t)
    out.append(f"{sender['name']}指向{receiver['name']}，低声说完了传讯。")


def awakened_mind(s,op,out,key):
    dst=op.get("target")
    checks.require(dst and dst!=key,"请指明现场的另一名生物。")
    sender,receiver=checks.actor(s,key),checks.actor(s,dst)
    here,there=position(s,key),position(s,dst)
    dist=math.dist(here,there)
    checks.require(dist<=30,"唤醒心灵的目标须在 30 尺内。")
    _,path=facts(s,key,dst,here,there,{})
    checks.require(path.get("visible") is not False and not receiver.get("unknown_barrier")
              and rules_divination.geometry(path)[1] and not rules_hiding.hidden_from(s,dst,key)
              and rules_conditions.sees_unit(s,key,dst,dist),"唤醒心灵需要看见目标。")
    checks.require(bool(languages(receiver)[0]),"尚无依据确认目标能理解至少一种语言。")
    line=spoken(op.get("message"))
    seq=s["message_sequence"]=s.get("message_sequence",0)+1
    s.setdefault("message_threads",[]).append(dict(seq=seq,last_event=seq,last_kind="cast",ref=MIND_REF,
        sender=key,target=dst,sender_id=identity(sender,key),target_id=identity(receiver,dst),
        target_name=receiver["name"],sender_name=sender["name"],place=s["scene_location"],message=line,
        closed=True,answered=False,delivered=True,understood=True))
    out.append(f"{sender['name']}向{receiver['name']}传达了心语。")


def live(s,t):
    if t.get("closed") or t["answered"]:return False
    if t.get("initiative") and s["combat"].get("active"):return s["minutes"]<=t["until"]+1e-8
    return s["minutes"]<t["until"]-1e-8


def turn(s,key):
    for t in s.get("message_threads",[]):
        if t["sender"]==key and t.get("initiative"):t["closed"]=True


def pending(s,receiver=None,sender=None):
    return [t for t in s.get("message_threads",[]) if t["delivered"] and live(s,t)
            and (receiver is None or t["target"]==receiver) and (sender is None or t["sender"]==sender)]


def respond(s,op,out,request,context):
    who=op.get("actor","hero")
    available=[t for t in pending(s,receiver=who) if not op.get("thread") or op["thread"]==t["seq"]]
    checks.require(len(available)==1,"当前没有能这样回复的唯一传讯；请确认对象、时限及是否已回复。")
    t=available[0];dst=t["sender"]
    speaker,listener=checks.actor(s,who),checks.actor(s,dst)
    checks.require(identity(speaker,who)==t["target_id"] and identity(listener,dst)==t["sender_id"],"这段私语属于当时的两名生物。")
    checks.require(s.get("scene_location")==t["place"],"已离开原来的传讯现场。")
    if op.get("op")=="message_decline":
        checks.require(who!="hero" and (context or {}).get("message_response")=={"seq":t["seq"],"actor":who,"line":None},"只有收信人能决定沉默。")
        t["closed"]=True
        t["last_kind"]="no_reply"
        t["last_event"]=s["message_sequence"]=s["message_sequence"]+1
        return
    line=spoken(op.get("message"))
    if who=="hero":
        checks.require(request is None or line in request,"请使用回复者实际说出的原话。")
    else:
        decision=(context or {}).get("message_response",{})
        checks.require(decision=={"seq":t["seq"],"actor":who,"line":line},"须由实际收信人选择这段回复。")
    checks.require(speaker.get("status")=="alive" and not rules_conditions.all_names(speaker)&{"石化","昏迷","沉默","麻痹","震慑"},"收信人此刻无法低声回复。")
    lang=speech_language(speaker,op.get("language") or (t["language"] if t["language"] in languages(speaker)[0] else None))
    a,b=position(s,who),position(s,dst)
    route=t["path_at_cast"]
    if a!=t["endpoint"] or b!=t["origin"]:
        checks.require(not route.get("barriers") and not listener.get("unknown_barrier") and not speaker.get("unknown_barrier"),
                  "位置已经变化，需要重新确认这次回话的实际通路。")
    related,path=facts(s,dst,who,b,a,(context or {}).get("message_witnesses",{}))
    prior=t["known_at_cast"]
    if a==t["endpoint"] and b==t["origin"]:
        related={**prior,"familiar":True,"behind":True,"walls":related["walls"] or prior["walls"]}
    reaches=(packet_path(s,dst,who,b,a,related,path) and can_hear(s,dst)
             and "沉默" not in rules_conditions.all_names(listener))
    num=s["message_sequence"]=s.get("message_sequence",0)+1
    t.update(answered=True,answer=line,answer_language=lang,answer_heard=reaches,
             answer_understood=reaches and understands(listener,lang,speaker),last_event=num,last_kind="reply")
    out.append(f"{speaker['name']}用传讯术的回话机会低语作答。")


def account(s,t,key,kind):
    card=rules_effects.all_units(s).get(key)
    if not card:return ""
    me=identity(card,key)
    if t.get("ref")==MIND_REF:
        if me==t["sender_id"]:return f"你向{t['target_name']}传达心语：“{t['message']}”"
        if me==t["target_id"]:return f"你收到了心语：“{t['message']}”"
        return ""
    if kind=="no_reply":
        return "你没有听到回话。" if me==t["sender_id"] else ""
    reply=kind=="reply"
    src,dst=(t["target_id"],t["sender_id"]) if reply else (t["sender_id"],t["target_id"])
    if me==src:
        return ("你低声回复" if reply else f"你指向{t['target_name']}传讯")+f"：“{t['answer' if reply else 'message']}”"
    if me==dst and t["answer_heard" if reply else "delivered"]:
        if not t["answer_understood" if reply else "understood"]:return "你听见了一句低语，其中的语言你听不懂。"
        return ("你听见了低声的回话" if reply else "你听见传给你的一句低语")+f"：“{t['answer' if reply else 'message']}”"
    return ""


def private_scene(ctx,plan,s):
    ops=plan.get("ops",[])
    if not any(o.get("spell")==NAME or o.get("name")==MIND or o.get("op") in {"message_reply","message_decline"} for o in ops):return
    since=ctx.get("权威角色与战局",{}).get("message_sequence",0)
    events=[(t,t["last_kind"]) for t in s.get("message_threads",[]) if t["last_event"]>since]
    if not events:return
    accounts={}
    for key,c in s["party"].items():
        lines=[line for t,kind in events if (line:=account(s,t,key,kind))]
        if lines:accounts[key]={"id":c["id"],"text":"\n".join(lines)}
    return {"observations":accounts.get("hero",{}).get("text","你没有听到这次私语。"),
            "minutes":round(s["minutes"]-ctx.get("权威角色与战局",{}).get("minutes",s["minutes"]),2),
            "location":s["scene_location"],"canonical_scene":True,"private_whisper":True,"memories":[],"_whispers":accounts}


def personal_history(s,key,*,shared_with=None,source=None):
    peer=identity(checks.actor(s,shared_with),shared_with) if shared_with else None
    history=[]
    for thread in reversed(s.get("message_threads",[])):
        if source and thread.get("ref",REF)!=source:continue
        if peer and peer not in (thread["sender_id"],thread["target_id"]):continue
        kinds=("reply","cast") if thread["answered"] else ("cast",)
        rows=[row for kind in kinds if (row:=account(s,thread,key,kind))]
        if rows:
            history.append(rows)
            if len(history)==12:break
    return [row for rows in reversed(history) for row in reversed(rows)]
