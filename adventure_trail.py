"""The published goblin trail, from the cleared road bend to the cave mouth."""
from fractions import Fraction
from copy import deepcopy
from functools import lru_cache
import re

import adventure_road as road
import library
import rules
import worldbook
from book_tables import integer


KEY="cragmaw-goblin-trail"
ENTRANCE="克拉摩窝点 · 洞口"
PATH="地精小径 · "
LENGTH=5
# The module gives two approximate travel times, not surveyed distances.
# At the normal three-mile hourly pace these first crossings are 0.5 and 1 mile.
HAZARDS=(("圈套",.5,12),("陷坑",1.,15))
SOURCE="campaign:L214"
NUM=r"(?:\d+(?:\.\d+)?|半|[一二两三四五六七八九十百零]+)"
LIMIT=re.compile(r"("+NUM+r")\s*(分钟|小时|英里|里路|里地|里|英尺|尺|步|米)(?!处)")
MOVE=re.compile(r"追踪|循迹|追上|追去|追击|沿.{0,20}(?:走|进|追|行|去)|向.{0,10}(?:走|进发)|继续(?:前进|前行|走|赶路|追|跟|深入)|往前|前往|领队|带路|打头|走在前|走前面|出发|徒步|步行|跟随|跟着.{0,16}(?:走|足迹|踪迹|小径|脚印|地精)|步入|进入小径|踏上|向前走")
BACK=re.compile(r"(?:回到|撤回|退回|折返|返回|回去|走回|原路返回).{0,8}(?:弯道|车旁|马车|货车|大路|伏击地点|伏击现场)|沿原路(?:退回|返回|折返)")
SEARCH=re.compile(r"(?:检查|搜索|搜寻|搜查|查找|寻找|查看|察看|调查|辨认|辨别|勘查|辨识|追查|观察|看看|查探).{0,18}(?:踪迹|足迹|脚印|拖痕|痕迹|伏击|周围|四周|附近|现场|战场|路边|灌木|小径)|(?:足迹|脚印|伏击现场|踪迹).{0,8}(?:调查|检查|辨认)")
NO_MOVE=re.compile(r"(?:不|别|不要|不打算|暂不|先不)(?:再|立即|急着|继续)?(?:走|进|往前|前进|追|出发|跟过去|跟踪)|只(?:看|观察|检查|调查|辨认|找)")
SPECIAL=re.compile(r"[?？]|假如|假设|如果我|本来想|原本想|不想|能不能|规则书|施法|施展|法术|潜行|隐身|飞行|飞过|侦察术|召唤|幻影|攻击(?:敌人|地精)|审问|谈判|说服|交货|采购|伏击他们")


@lru_cache(maxsize=2)
def _sources(path,stamp):
    names={t:i for t,chapter,i,_ in worldbook._outline(path,stamp) if chapter==road.ROAD and t in {"地精踪迹","1. 洞口"}}
    if len(names)!=2:return ()
    docs=tuple(library.read(names[n]) for n in ("地精踪迹","1. 洞口"))
    return docs if all(v in docs[0]["text"] for v in ("五英里","DC 12","DC 15","75点经验值","两具人类体型")) else ()


def sources():
    path=library._files()["campaign"]
    return _sources(path,path.stat().st_mtime_ns)


def record(s):
    return s.get("adventure_sites",{}).get(KEY,{})


def _here(s,world):
    loc=world.get("location","")
    return loc if loc==s.get("scene_location",loc) and (loc in {road.SITE,ENTRANCE} or loc.startswith(PATH)) else ""


def _group(s,here,*,include_separated=False):
    return [k for k,c in s["party"].items() if c["status"]!="dead" and
            (not c.get("travel_separated") or include_separated and c.get("travel_location")==here)]


def _pending(e,where):
    p=e.get("pending",{})
    return p if p.get("where")==where else e.get("other_pending",{}).get(where,{})


def _remember_pending(e,p):
    old=e.get("pending",{})
    others=e.setdefault("other_pending",{})
    if old and old["where"]!=p["where"]:others[old["where"]]=old
    others.pop(p["where"],None);e["pending"]=p


def _remove_pending(e,where):
    others=e.get("other_pending",{})
    if e.get("pending",{}).get("where")==where:
        e.pop("pending")
        if others:e["pending"]=others.pop(next(iter(others)))
    else:others.pop(where,None)


def guide(s,here):
    for k in road.record(s).get("roster",[]):
        unit=s["enemies"].get(k,{})
        if unit.get("status")!="alive" or unit.get("location",here)!=here:continue
        if not rules.feat_support.awake(unit):continue
        for req in reversed(s.get("social_contacts",{}).get(k,{}).get("requests",[])):
            if re.search("带路|引路|引领|带.{0,8}(?:窝点|藏身处)|带.{0,12}避开.{0,5}陷阱",req["request"]):
                if req.get("accepted"):return k
                break
    return None


def _cleared(s,here):
    site=road.record(s);ids=site.get("roster",[])
    if not ids or s["combat"].get("active"):return False
    friendly=guide(s,here)
    return all(k in s["enemies"] and (k==friendly or s["enemies"][k]["status"] in {"stable","dying","dead","escaped"}
            or "束缚" in rules.effects.effect_names(s["enemies"][k])
            or s["enemies"][k].get("location",road.SITE)!=road.SITE) for k in ids)


def _role(text,s):
    for k,c in s["party"].items():
        for token in (c["name"],"同伴" if k=="companion" else "我"):
            if token and re.search(re.escape(token)+r"(?:来|去|当|负责|在|走在|走|打|排|作为|当作)?(?:最?前(?:面|边|方|头)?|打头|领队|开路|探路|带头|领路|带队|排头)",text):return k
    return None


def _limits(text):
    found=LIMIT.findall(text)
    if len(found)!=1:return None
    raw,unit=found[0]
    try:value=.5 if raw=="半" else float(raw) if raw[0].isdigit() else integer(raw)
    except (ValueError,KeyError):return None
    if unit in {"分钟","小时"}:return "minutes",value*(60 if unit=="小时" else 1)
    scale={"米":3.28084/5280,"步":2.5/5280,"英尺":1/5280,"尺":1/5280}
    return "miles",value*scale.get(unit,1)


def local_intent(text,s,world):
    if len(text)>220:return None
    declaration=re.fullmatch(r"(.+?)[，,。；;]\s*(?:如果|要是|若)(?:我|自己)?(?:摔下去|掉下去|坠落|跌落|摔下去受伤)(?:，|,)?(?:我)?就(?:用|使用|发动)轻身坠[。！!]?\s*",text)
    if declaration:
        op=local_intent(declaration[1],s,world)
        if op and op["mode"] in {"walk","back","release"}:
            return {**op,"slow_fall":"hero"}
        return None
    here=_here(s,world);prior=record(s)
    if not here or s["combat"].get("active") or "hero" not in _group(s,here) or not sources():return None
    if SPECIAL.search(text):return None
    # A remote scouting party and split viewpoints need the normal scene planner.
    if re.search(r"我(?:自己)?(?:留守|守车|殿后等)|我(?:在原地|留在|留下|等在|等着).{0,22}(?:同伴|队友|去探)|(?:让|叫|派).{0,8}(?:单独|一个人|独自)|(?:单派|只派)同伴",text):return None
    if re.search(r"扔|投掷|抛出|丢.{0,5}石|伪装|用.{0,8}(?:试探|探路|引开)|放出.{0,6}(?:魔宠|猎鹰|伙伴)|吹响|引诱|搭桥|架桥|飞越|架绳",text):return None
    if re.search(r"(?:不|别|暂不|先不|不再|不打算|不准备|不用)(?:继续)?(?:检查|搜索|寻找|追查|查看|割|砍|绕|爬|返回|撤回|折返)",text):return None
    if re.search(r"不要?(?:割|绕|放|爬|回|退|追|搜|查)|别(?:割|绕|放|爬|回|退|追|搜|查)",text) and not SEARCH.search(text):return None
    if here==road.SITE and _cleared(s,here) and SEARCH.search(text):
        if not prior or not MOVE.search(text) or NO_MOVE.search(text):
            return {"mode":"inspect","text":text}
    if not prior.get("found"):
        if here==road.SITE and guide(s,here) and _cleared(s,here) and re.search(r"(?:地精|俘虏).{0,10}(?:带路|领路|引路)|跟(?:着|随).{0,8}(?:地精|俘虏)",text):
            return {"mode":"walk","text":text,"limit":_limits(text),"guided_start":True}
        return None
    if prior.get("awaiting_order") and prior.get("order_request"):
        for k,c in s["party"].items():
            subject=re.escape(c["name"])+"|"+("我" if k=="hero" else "同伴")
            if re.fullmatch(r"(?:让|选|由)?(?:"+subject+r")(?:来|负责)?(?:领队|走在最前面|打头|带头|开路|走前面)?[。！.!]?",text.strip()):
                return {**prior["order_request"],"chosen_leader":k}
    pending=_pending(prior,here)
    if pending.get("where")==here:
        if pending["state"]=="hanging" and re.search(r"割断|砍断|斩断|切断|割开|放下|解救",text):return {"mode":"release","text":text}
        if pending["state"]=="fallen" and re.search(r"爬出|爬上|拉上|拉出|带出",text):return {"mode":"climb","text":text}
        if pending["state"]=="seen" and pending["trap"]=="圈套" and re.search(r"(?:割断|砍断|斩断|切断|割开).{0,8}(?:绳|圈套)",text):return {"mode":"disable","text":text}
        if pending["state"]=="seen" and re.search(r"绕开|绕过|避开|绕行|从旁边.{0,4}(?:走|过)",text):return {"mode":"bypass","text":text}
    if (BACK.search(text) or re.search(r"(?:折返|回去|返回).{0,12}(?:救|圈套|陷坑)",text)) and here!=road.SITE:return {"mode":"back","text":text,"limit":_limits(text)}
    if NO_MOVE.search(text) or re.search(r"返回凡达林|回凡达林|去凡达林|换路|另找|去商店|不沿|不跟|先回城",text):return None
    if here==ENTRANCE:return None
    heading=bool(re.search(r"小径|踪迹|脚印|足迹|拖痕|西北|窝点|地精留下",text))
    if not MOVE.search(text) or not (heading or here.startswith(PATH) or prior.get("awaiting_order") or _role(text,s)):return None
    if re.search(r"顺便|与此同时|再买|再去.{0,5}(?:镇|城|店)|等到|先.{0,15}(?:谈|制作|找人|休息)",text):return None
    if len(LIMIT.findall(text))>1 or re.search(r"到(?:下个|第一个|最近的).{0,4}(?:岔路|桥|哨岗|营地)|只走几步",text):return None
    hold=bool(re.search(r"不(?:再)?踏|不踩|不碰|不过去|不跨|不触碰|不触发|不穿过|确认安全.{0,4}再|看不清.{0,5}(?:就停|不走)|保持距离|停在.{0,5}(?:陷阱|圈套|陷坑)前",text))
    return {"mode":"walk","text":text,"limit":_limits(text),"hold":hold}


def _position(loc,entry):
    if loc==road.SITE:return 0.
    if loc==ENTRANCE:return float(LENGTH)
    return entry.get("positions",{}).get(loc,0.)


def _place(s,entry,party,old,x):
    loc=road.SITE if x<=1e-7 else ENTRANCE if x>=LENGTH-1e-7 else PATH+f"{x:.6f}".rstrip("0").rstrip(".")+"英里处"
    entry.setdefault("positions",{})[loc]=x
    for k,c in s["party"].items():
        if k in party:c.update(travel_location=loc,travel_separated=False)
        elif not c.get("travel_separated"):c.update(travel_location=old,travel_separated=True)
    road._place(s,loc,party=party)
    return loc


def _check(s,key,skill,dc,out,*,passive=False,save=False,fast=False,hidden=False):
    c=rules.actor(s,key);ability="dex" if save else "wis"
    bonus=rules.mod(c,ability)
    if save:bonus+=rules.proficiency(c)*int(ability in c.get("saves",[]))
    elif skill in c.get("skills",[]):bonus+=rules.proficiency(c)*(1+int(skill in c.get("expertise",[])))
    elif c.get("class_levels",{}).get("吟游诗人",0)>=2:bonus+=rules.proficiency(c)//2
    ctx={"source":SOURCE,"trap":True,"fast_pace":fast}
    if not save:ctx.update(skill=skill,passive=passive)
    return rules.d20(s,out,c["name"]+(" 躲避陷阱" if save else " 被动察觉" if passive else " "+skill),bonus,dc,
                     hidden=hidden,actor_key=key,ability=ability,save_ability=ability if save else None,context=ctx)[0]


def _inspect(s,e,text,out,here):
    import party_witnesses
    key=party_witnesses.observer(text,s["party"])
    if key not in _group(s,here) or not rules.feat_support.awake(s["party"][key]):return "你指定检查的人没有在这里参与调查。"
    e["found"]=True
    detail="北侧灌木后有一条向西北延伸的小径。来回踩踏的地面表明这里曾反复设伏。"
    if re.search(r"只(?:看看|检查|看|寻找).{0,8}(?:有没有|小路|出口)|不(?:去)?辨认|不查(?:脚印|足迹)",text):return detail
    actor=s["party"][key];by=e.setdefault("tracks_by",{})
    if actor["id"] not in by:by[actor["id"]]=_check(s,key,"求生",10,out,hidden=True)
    if by[actor["id"]]:detail+=("你" if key=="hero" else actor["name"])+"辨出十几名地精的往返足迹，还看到了两具人类大小的躯体被拖走的痕迹。"
    return detail


def _hazard(s,e,idx,leader,searching,fast,here,out,hold=False,slow_fall=None):
    name,x,dc=HAZARDS[idx];c=s["party"][leader];trap=e["traps"].setdefault(name,{})
    noticed=(searching or idx==1) and _check(s,leader,"察觉",dc,out,passive=True,fast=fast,hidden=True)
    if not noticed:noticed=_check(s,leader,"察觉",dc,out,fast=fast,hidden=True)
    if not noticed and hold:
        e["halted"]={"where":here,"near":name,"leader":c["id"]}
        return f"{c['name']}尚未辨出前方是否安全。队伍停在原处，没有踏过去。"
    trap["known"]=True
    _remember_pending(e,{"where":here,"trap":name,"leader":c["id"],"state":"seen"})
    if noticed:return f"{c['name']}在踏过去之前发现了{name}。你们停在它前面。"
    safe=_check(s,leader,None,10,out,save=True)
    if idx==0:
        trap["spent"]=True
        if safe:
            _remove_pending(e,here);return f"前方的圈套突然收紧，{c['name']}及时闪过，圈套已经触发。"
        e["pending"]["state"]="hanging"
        c.setdefault("condition_sources",[]).append({"name":"束缚","source":SOURCE,"trap":KEY})
        return f"{c['name']}被圈套倒吊在离地十尺处，已陷入束缚。"
    trap["open"]=True
    if safe:return f"遮盖陷坑的地面塌下，{c['name']}及时站稳，坑口露了出来。"
    e["pending"]["state"]="fallen"
    _fall_ten_feet(s,leader,out,"跌入陷坑",slow_fall)
    return f"{c['name']}落入十尺深的坑中。坑壁并不陡。"


def _fall_ten_feet(s,target,out,reason,slow_fall=None):
    rolled=rules.damage_roll(s,"1d6",out,reason)
    card=s["party"][target]
    level=card.get("class_levels",{}).get("武僧",card.get("level",0) if card.get("class")=="武僧" else 0)
    if level>=4:
        feature=library.read("phb:r78-1676")
        if feature:
            try:
                rules.spend(s if slow_fall==target else deepcopy(s),target,"reaction")
            except ValueError as exc:
                out.append(f"轻身坠无法发动：{exc}。")
            else:
                if slow_fall!=target:
                    s["trail_fall_choice"]={"actor":target,"damage":rolled,"reduction":5*level}
                    return
                prevented=min(rolled,5*level)
                rolled-=prevented
                out.append(f"{card['name']}用反应发动轻身坠，减免 {prevented} 点坠落伤害。〔phb:r78-1676〕")
    if rules.harm(s,target,rolled,out,damage_type="钝击",trap=True):
        rules.conditions.apply_condition(s,target,"倒地",{},out)


def fall_prompt(s):
    p=s["trail_fall_choice"]
    return f"{s['party'][p['actor']]['name']}的坠落伤害骰为 {p['damage']} 点。要用反应发动轻身坠吗？可以回复「使用轻身坠」或「不用」。"


def resolve_fall(text,s,world):
    p=s["trail_fall_choice"]
    out=[]
    answer=text.strip().rstrip("。！!").strip()
    accept=answer in {"用","使用","是","好","用轻身坠","使用轻身坠","发动轻身坠","我用轻身坠"}
    reply=fall_prompt(s)
    if accept or answer in {"不","否","不用","不用轻身坠","不使用轻身坠","放弃"}:
        damage=p["damage"]
        if accept:
            rules.spend(s,p["actor"],"reaction")
            damage=max(0,damage-p["reduction"])
        if rules.harm(s,p["actor"],damage,out,damage_type="钝击",trap=True):
            rules.conditions.apply_condition(s,p["actor"],"倒地",{},out)
        del s["trail_fall_choice"]
        reply=("你选择发动轻身坠。" if accept else "你选择保留反应。")+"".join(out)
    src=library.read("phb:r78-1676")
    return {"sources":[src],"evidence":[{"id":src["id"],"title":src["title"],"quote":"\n".join(src["text"].splitlines()[2:4])}],
            "state":s,"world":world,"plan":{},"outcomes":out,"fixed_reply":reply}


def _help(s,e,mode,text,here,party,out,slow_fall=None):
    p=_pending(e,here);trap=e["traps"][p["trap"]]
    target=next((k for k in party if s["party"][k]["id"]==p["leader"]),None)
    if mode=="bypass":
        trap["bypass"]=True;_remove_pending(e,here)
        return "你们绕过了"+p["trap"]+"，记住了安全的落脚处。"
    if not target and mode!="disable":return "先前遇险的人不在这支同行队伍中。"
    c=s["party"].get(target,{})
    if mode=="climb":
        if not rules.feat_support.awake(c) and len(party)<2:return "坑里的人无法自行爬出，身边也没有能够施援的人。"
        p["state"]="seen"
        return c["name"]+"从坑里出来了。坑口仍在原地。"
    requested=[w for w in rules.tables()[1] if re.search(r"(?:用|拿|持|拔出).{0,4}"+re.escape(w),text)]
    wielders=[k for k in party if re.search(re.escape(s["party"][k]["name"])+r"(?:来|去|举起|来用|拔出|用|拿).{0,8}(?:割|砍|斩|切)",text)]
    if not wielders and re.search(r"我(?:用|拿|先托住|托住|持|拔出|割|斩|砍)",text):wielders=["hero"]
    blades=[(key,name) for key in wielders or party for name,n in s["party"][key].get("inventory",{}).items()
            if n>0 and (not requested or any(w in name for w in requested)) and rules.weapon_data(name).get("type")=="挥砍" and rules.feat_support.awake(s["party"][key])]
    if not blades:return "要解开这个圈套，需要对绳索造成至少一点挥砍伤害；在场人员没有可用的挥砍武器。"
    safe=bool(re.search("小心|稳稳|慢慢|接住|托住|扶住|轻轻|缓缓|先固定",text))
    if safe and mode!="disable" and not any(k!=target and rules.feat_support.awake(s["party"][k]) for k in party):return "还缺一个在场的人托住被吊起的同伴；你也可以另想能安全着地的办法。"
    wielder,blade=blades[0]
    data=rules.weapon_data(blade);w=s["party"][wielder]
    mod=max(rules.mod(w,"str"),rules.mod(w,"dex")) if "灵巧" in data.get("traits","") else rules.mod(w,"str")
    if rules.damage_roll(s,data["dice"]+f"{mod+data.get('bonus',0):+}",out,blade+"对圈套绳索")<1:return "这一下没有割断绳索。"
    if mode=="disable":
        trap["spent"]=True;_remove_pending(e,here)
        return "绳索被割断，这处圈套已经失效。"
    c["condition_sources"]=[fx for fx in c.get("condition_sources",[]) if fx.get("trap")!=KEY]
    if not safe:_fall_ten_feet(s,target,out,"从圈套落地",slow_fall)
    _remove_pending(e,here)
    return f"{blades[0][1]}割断绳索。"+(f"{c['name']}被小心放回地面。" if safe else f"{c['name']}从十尺高处落地。")


def _victory(s):
    site=road.record(s)
    if site.get("robbed") or not _cleared(s,road.SITE):return False
    return any(s["enemies"][k]["status"] in {"dead","dying","stable"} or "束缚" in rules.effects.effect_names(s["enemies"][k])
               for k in site["roster"])


def _arrive(s,e,party,out):
    e["reached"]=True
    if _victory(s):
        rewarded=e.setdefault("awarded",[])
        for key in party:
            c=s["party"][key]
            if c["id"] not in rewarded:
                c["xp"]+=75;rewarded.append(c["id"])
                out.append(f"{c['name']}完成地精踪迹里程碑，获得 75 EXP。")
    return "山坡脚下出现一个大洞口，浅溪从洞口流出，溪流右岸有一条进洞的干燥窄路。你停在洞外。"


def _party_and_leader(s,e,here,text,chosen=None):
    rejoin=bool(re.search(r"会合|汇合|重新和|带上(?:同伴|队友)|与同伴一起",text))
    present=_group(s,here,include_separated=rejoin)
    if re.search("我(?:自己|一个人|独自|独行)|只有我|我单独|让同伴.{0,8}(?:留|守|等)|同伴.{0,5}(?:留|守车|等在)",text):
        party=["hero"]
    else:party=present
    picked=chosen or _role(text,s)
    if picked and picked not in party:return party,None,"你指定的领队不在同行队列里。"
    if picked:leader=picked
    elif len(party)==1:leader=party[0]
    else:leader=next((k for k in party if s["party"][k]["id"]==e.get("leader")),None)
    if not leader:
        e["awaiting_order"]=True
        return party,None,"小径前后只能排成一列。谁走在最前面？"
    e.update(leader=s["party"][leader]["id"],awaiting_order=False)
    return party,leader,""


def _walk(s,e,op,world,out):
    here=world["location"];text=op["text"]
    if op.get("guided_start"):e["found"]=True
    party,leader,stop=_party_and_leader(s,e,here,text,op.get("chosen_leader"))
    if stop:
        if e.get("awaiting_order"):e["order_request"]=dict(op)
        return stop,here
    e.pop("order_request",None)
    back=op["mode"]=="back"
    held=e.get("halted",{})
    if held.get("where")==here and op.get("hold"):return "前方的情况没有变化，你保持距离，留在原处。",here
    p=_pending(e,here)
    if p.get("where")==here and p.get("state") in {"hanging","fallen"} and any(s["party"][k]["id"]==p["leader"] for k in party):
        return "领队仍被吊在原处。" if p["state"]=="hanging" else "领队仍在坑底。",here
    if not back and p.get("where")==here and p.get("state")=="seen":
        return "已发现的"+p["trap"]+"仍挡在队伍面前。你打算怎样通过？",here
    if re.search("驾驶|驾车|赶着.{0,5}车|把车.{0,5}(?:驶入|开进)",text):return "小径只容队伍步行。货车还在原处。",here
    if re.search("(?:地精|俘虏).{0,8}(?:领路|引路|带路)|跟(?:着|随).{0,5}(?:地精|俘虏)",text):
        if not (unit:=guide(s,here)):return "没有在场并已答应带路的地精。",here
        e["guide"]=unit
    guide_id=e.get("guide")
    escorted=bool(guide_id in s["enemies"] and guide(s,here)==guide_id)
    pace="慢速" if re.search("慢速|慢步调|放慢步调",text) else "快速" if re.search("快速|快步调|加快步调",text) else "正常"
    start=_position(here,e);dest=0 if back else LENGTH
    trap_limit=None
    reunion=False
    for idx,(name,x,dc) in sorted(enumerate(HAZARDS),reverse=back):
        trap=e["traps"].get(name,{})
        unresolved=_pending(e,PATH+f"{x:g}英里处")
        waiting=unresolved.get("state") in {"hanging","fallen"} and any(c["id"]==unresolved["leader"] and c.get("travel_location")==unresolved.get("where") for c in s["party"].values())
        if not waiting and (trap.get("spent") or trap.get("bypass")):continue
        ahead=dest<=x<start-1e-7 if back else start+1e-7<x<=dest
        if ahead:
            trap_limit=idx;dest=x;reunion=waiting;break
    if op.get("hold") and trap_limit is not None and not reunion:
        dest=max(start,dest-5/5280)
    limit=op.get("limit")
    hours_rate=rules.rules_travel.pace_rows(library._ready)[pace][1]
    if max(rules.conditions.fatigue(s["party"][k]) for k in party)>=2:hours_rate/=2
    requested=abs(dest-start)
    if limit:requested=min(requested,limit[1]*(hours_rate/60 if limit[0]=="minutes" else 1))
    if not requested:return "你留在原地。",here
    rtravel=rules.rules_travel
    s.setdefault("travel",{"routes":{},"march":{}})
    segment={"lost":False,"miles":0,"total":None}
    t0=s["minutes"]
    march={"request":text,"last_scene":s.get("travel",{}).get("hero_last",{}).get("stopped","")}
    moved,_,reason=rtravel.advance_leg(s,{"pace":pace,"push_on":rtravel.accepts_forced_march(march)},party,segment,"miles",Fraction(str(requested)),set(),out)
    if not moved:return reason or "队伍没有前进。",here
    if here==road.SITE and road.record(s).get("wagon",False):
        import adventure_delivery
        adventure_delivery.park(s,here)
    now=round(start+(-1 if back else 1)*float(moved),8)
    if held.get("where")==here:e.pop("halted",None)
    loc=_place(s,e,party,here,now)
    if escorted:s["enemies"][guide_id]["location"]=loc
    travel=s["travel"];seq=travel["sequence"]=travel.get("sequence",0)+1
    travel["last"]={"party":party[:],"location":loc,"destination":road.SITE if back else "小径尽头","distance_miles":float(moved),
                    "elapsed":round(s["minutes"]-t0,2),"arrived":loc in {road.SITE,ENTRANCE},"lost":False,"route_miles":now,
                    "route_total":LENGTH,"sequence":seq,"stopped":reason,"pace":pace,"mode":"walk","source":SOURCE}
    travel["hero_last"]=dict(travel["last"])
    group_id=",".join(sorted(s["party"][k]["id"] for k in party))
    travel["routes"][group_id]={"origin":ENTRANCE if back else road.SITE,"destination":road.SITE if back else "小径尽头",
                                "location":loc,"miles":LENGTH-now if back else now,"total":LENGTH,"arrived":loc in {road.SITE,ENTRANCE},"lost":False,"source":SOURCE}
    if p.get("where")==here and p.get("state")=="seen":_remove_pending(e,here)
    if loc==ENTRANCE:return _arrive(s,e,party,out),loc
    if loc==road.SITE:return "你沿走过的小径回到伏击地点。",loc
    if trap_limit is not None and abs(now-dest)<1e-6:
        name=HAZARDS[trap_limit][0]
        if reunion:return "你回到先前的"+name+"旁，留在这里的同伴仍在现场。",loc
        if escorted:
            e["traps"].setdefault(name,{}).update(known=True,bypass=True)
            return "领路的地精示意绕行。你们避过了"+name+"，记住了通过的位置。",loc
        if e["traps"].get(name,{}).get("known"):
            _remember_pending(e,{"state":"seen","where":loc,"leader":s["party"][leader]["id"],"trap":name})
            return "你又见到了先前发现的"+name+"。",loc
        search=bool(re.search(r"搜(?:寻|索)|留意|留心|寻找|查找|检查|警惕|注意|提防|警戒|查探",text) and
                    not re.search(r"(?:不|别)(?:再)?(?:搜寻|搜索|留意|检查|寻找|警戒)",text))
        return _hazard(s,e,trap_limit,leader,search,pace=="快速",loc,out,hold=op.get("hold",False),slow_fall=op.get("slow_fall")),loc
    return (reason+"。" if reason else "")+f"你们沿小径走了{float(moved):.4g}英里，在林中停下。",loc


def execute(op,s,world):
    here=world["location"];start=s["minutes"];out=[]
    e=s.setdefault("adventure_sites",{}).setdefault(KEY,{"found":False,"traps":{}})
    mode=op["mode"]
    if mode=="inspect":scene=_inspect(s,e,op["text"],out,here)
    elif mode in {"walk","back"}:scene,here=_walk(s,e,op,world,out)
    else:scene=_help(s,e,mode,op["text"],here,_group(s,here,include_separated=True),out,op.get("slow_fall"))
    src=sources()[1 if here==ENTRANCE else 0]["id"]
    draft={"observations":scene,"location":here,"minutes":round(s["minutes"]-start,2),"canonical_scene":True,
           "trail_witnesses":{k:s["party"][k]["id"] for k in _group(s,here,include_separated=True) if rules.feat_support.awake(s["party"][k])},
           "memories":[{"kind":"event","topic":"小径上的见闻","text":scene,"witness":scene,"source":"现场","audience":"hero"}],
           "storyline":{"route":world.get("route","主线"),"id":src,"cause":scene}}
    if s.get("trail_fall_choice"):draft["observations"]+=" "+fall_prompt(s)
    if mode=="inspect":
        import party_witnesses
        actor=party_witnesses.observer(op["text"],s["party"])
        draft["personal_observer"]=actor
        draft["trail_witnesses"]={k:v for k,v in draft["trail_witnesses"].items() if k==actor}
    return draft,out


def context(s,location):
    e=record(s)
    if not e or location not in (road.SITE,ENTRANCE) and not location.startswith(PATH):return {}
    return {"已发现小径":e.get("found"),"已查看足迹的角色":e.get("tracks_by",{}),"目前在场":_group(s,location),
            "已知地形变化":{k:v for k,v in e.get("traps",{}).items() if v.get("known")},"未解决的现场情况":_pending(e,location),"到过洞口":e.get("reached",False),
            "仍在场的向导":guide(s,location),"裁定":"角色只知道已经发现或触发的危险，遇到新的危险停步。保持此前的伤势、已绕行路段、分队和实际位置。"}


def references(s,world,text):
    here=_here(s,world)
    if not here:return ()
    if here.startswith(PATH) or here==road.SITE and (record(s).get("found") or _cleared(s,here)) and re.search(r"踪迹|小径|搜查|脚印|陷阱|圈套|陷坑|向导|领路",text):
        return sources()[:1]
    return ()
