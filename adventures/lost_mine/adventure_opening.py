"""The published Neverwinter job, before the players decide how to proceed."""
from functools import lru_cache
import re

from books import library
from books.adventure_index import outline
from adventures.opening import opening_request


PLACE="无冬城 · 货车旁"
EMPLOYER="刚铎·寻岩者"
ESCORT="修达·霍温特"
INTRO="你还在无冬城。货车旁，两头拉车的牛静静站着；缰绳无人握着，车轮一动也没动。车里装着面粉、咸猪肉、提灯和采矿用具。"
JOB="你记得好友刚铎·寻岩者在这里托付的差事：把这辆四轮货车和补给平安送到凡达林的巴森补给店。货到之后，店主会付每位护送者十枚金币。"
DEPARTED="刚铎说他和兄弟们发现了“大宝贝”，别的没有细讲。他和战士修达·霍温特随后骑马先行，要去凡达林处理事务。"
BOOK=re.compile(r"战役书|模组|原战役|原书|凡戴尔的失落矿坑")
ALT=re.compile(r"自定|自创|另(?:选|开|设)|换个开场|不用.{0,8}(?:原|护送|模组)|不(?:按|要).{0,6}(?:模组|原书|战役书|护送开场)")
START=re.compile(r"(?:(?:我(?:们)?(?:想|要|准备)?|请|就|现在)?(?:开始|进入)(?:这个)?(?:冒险|战役|剧情)|(?:请)?(?:按|按照|从|用|遵循)(?:这个|本地|本次|原)?(?:战役书|模组|原书|凡戴尔的失落矿坑)(?:的)?(?:原定|原本|原有|护送)?(?:开头|开场|冒险引子)(?:来|开始冒险|开始|讲起)?|(?:请)?(?:按|按照)(?:本地)?(?:战役书|模组)(?:开始冒险|开始|开局))")
WAIT=re.compile(r"(?:(?:我|我们)?(?:先不|暂不|不急着|还不|不马上|不立刻)(?:出城|出发|动身|上路)|(?:先)?等(?:我|我们)(?:自己)?(?:决定|准备好)(?:了|好)?再(?:出发|动身|上路)|先(?:在城里|留在无冬城)(?:待着|停留)?|(?:在)?出发前)")
HEAR=re.compile(r"(?:我(?:们)?(?:想|要)?|先|请|让我|让我们|听听|听一下|看一下|想|要|再|回想|回忆|想想|当时|当初|说说|告诉我|听|一听|问问|问一下|听清|听明白)*(?:委托人|雇主|刚铎(?:·寻岩者)?|这份委托|这桩差事|委托内容|委托)(?:当时|当初|之前|是|都|要|想|请|让我|我|我们|具体|怎么|说|做|的|了|什么|说过|什么意思|交代|原话|怎么说|什么事|什么差事|怎么回事|要求|报酬|内容)*")
READY=re.compile(r"(?:我|我们|大家|队伍)?(?:已经)?(?:准备好了|备妥了|好了|准备完毕)")
TERMS=re.compile(r"(?:我(?:想|要)?|请)?(?:回忆|回想|回顾)(?:一下)?(?:当初|最早|原先)?(?:的)?(?:护送委托|护送差事)(?:的)?(?:委托人|雇主|交货地点|目的地|报酬|条件)(?:(?:、|和|与|及)(?:委托人|雇主|交货地点|目的地|报酬|条件))*")


@lru_cache(maxsize=2)
def _sources(path,stamp):
    docs={title:library.read(ref) for title,chapter,ref,_ in outline(path,stamp)
          if (chapter,title) in {("简介","在凡达林见我"),("地精箭矢","地精箭矢")}}
    hook=docs.get("在凡达林见我");road=docs.get("地精箭矢")
    if not hook or not road:return None
    if not all(s in hook["text"] for s in ("身处无冬城","四轮货车","先行前往小镇","凡达林的巴森补给店主","每人10金币",EMPLOYER,ESCORT)):return None
    if not all(s in road["text"] for s in ("骑马先行出发","大宝贝","两头牛拉动货车","牛会停在原地","面粉","咸猪肉","提灯","采矿补给品")):return None
    return hook,road


def sources():
    path=library._files()["campaign"]
    return _sources(path,path.stat().st_mtime_ns)


def bits(text):
    return [p.strip() for p in re.split(r"[，,。；;！？!?\n]",text) if p.strip()]


def checkpoint(text,state,world,witnessed=None):
    hero=state.get("party",{}).get("hero",{})
    if not hero or hero.get("status")!="alive" or state.get("combat",{}).get("active") or not text or ALT.search(text):return None
    first=(world["location"]=="冒险启程前" and not world.get("story"))
    parts=bits(text)
    if not parts:return None
    payment_query=re.fullmatch(r"(?:我(?:的)?|这次|这趟)?护送(?:货车)?(?:的)?(?:报酬|工钱)(?:是谁付的?|谁来付|谁付的?|是多少|有多少|到账了吗|已经领了吗|结清了吗)[？?。]?",text.strip())
    if payment_query:
        from adventures.lost_mine import adventure_delivery
        paid=(adventure_delivery.ledger(state) or {}).get("paid",{}).get(hero["id"])
        if paid:
            return {"state":state,"world":world,"plan":{},"sources":[],"outcomes":[],"evidence":[],
                    "fixed_reply":f"巴森补给店的交货账上已登记你领取了 {paid} 金币，付款人是{adventure_delivery.MERCHANT}。"}
    if first:
        explicit=any(START.fullmatch(p) for p in parts) and all(
            any(pat.fullmatch(p) for pat in (READY,START,HEAR,WAIT)) for p in parts)
        return standard_opening(state) if explicit or opening_request(text) else None
    # A request to recall recruitment draws only on this character's witnessed offer.
    if not payment_query and (not all(HEAR.fullmatch(p) or TERMS.fullmatch(p) for p in parts) or not re.search(r"回想|回忆|回顾|当时|当初",text)):return None
    epoch=world.get("epoch",0)
    accounts=[m for m in world.get("memories",[]) if m.get("visible") and m.get("epoch")==epoch and m.get("text") in (JOB,DEPARTED)]
    if not accounts:return None
    actions={m.get("action") for m in accounts if m.get("action")}
    seen={a for a in actions if witnessed and witnessed(a,epoch,hero["id"])}
    known={m["text"] for m in accounts if m.get("action") in seen}
    if payment_query and JOB in known:
        return {"state":state,"world":world,"plan":{},"sources":[],"outcomes":[],"evidence":[],
                "fixed_reply":JOB.replace("在这里","在无冬城")+" 交货账上还没有你领取这笔报酬的记录。"}
    if payment_query:return {"state":state,"world":world,"plan":{},"sources":[],"outcomes":[],"evidence":[],
                             "fixed_reply":"这位角色没有亲历这份护送约定的记录。"}
    return {"state":state,"world":world,"plan":{},"sources":[],"outcomes":[],"evidence":[],
            "fixed_reply":"\n\n".join(line.replace("在这里","在无冬城") for line in (JOB,DEPARTED) if line in known)
                          or "这位角色的亲历记录里没有当初听取护送委托的经过。"}


def standard_opening(state):
    hits=sources()
    if not hits:return None
    hook,road=hits
    def memory(topic,body,source):
        return {"kind":"event","topic":topic,"text":body,"witness":body,"source":source["id"],"audience":"hero"}
    scene={"observations":"\n\n".join((INTRO,JOB,DEPARTED,"你接下来打算做什么？")),"location":PLACE,"minutes":0,"canonical_scene":True,
           "storyline":{"route":"主线","id":hook["id"],"cause":"在无冬城回忆刚铎托付的护送差事，货车仍停在原处。"},
           "memories":[memory("无冬城的受托货车",INTRO,road),memory("护送委托与货到报酬",JOB,hook),memory("先行的两人",DEPARTED,road)],
           "npc_updates":[{"name":EMPLOYER,"aliases":["刚铎"],"field":"承诺","subject":"护送补给的报酬","fact":JOB,
                           "cause":"回忆在无冬城听到的招募约定。","source":hook["id"]},
                          {"name":ESCORT,"aliases":["修达"],"field":"所在","subject":"先于货车动身","fact":DEPARTED,
                           "cause":"回忆两人离开无冬城。","source":road["id"]}]}
    return {"state":state,"plan":{"ops":[],"road_scene":scene,"intrinsic_time_only":True},"sources":[hook,road],"outcomes":[],"rolls":[],"recall":""}


def frame(ctx,world):
    request=ctx["输入"];place=world["location"]
    if not ctx.get("权威角色与战局",{}).get("party",{}).get("hero") or world.get("epoch",0) or ALT.search(request):return
    if place=="冒险启程前":
        if not (BOOK.search(request) and re.search(r"开场|开头|开始|启程|出发|冒险引子",request)):return
    elif not ("无冬城" in place and re.search(r"刚铎|修达|巴森|货车|牛车|驮马|委托",request)
              and any(m.get("text")==JOB and m.get("visible") for m in world.get("memories",[]))):return
    if not sources():return
    ctx["护送开场原文边界"]={
        "地点":"招募在无冬城，巴森补给店是凡达林的交货地点，书中未给无冬城集合点取商店名。",
        "先后":"招募可作为回忆或明示的过去场景。护卫修达与刚铎随后骑马先行，当前去向仅知目的地。玩家若找人，推进实际寻访。",
        "车货":"两头牛拉四轮货车，车载采矿补给及食物；无人执缰时车停下。两个先行者自己的坐骑是马。",
        "玩家决定":"保留此刻在城停留、调查线索、自定起因、延后或拒绝护送的选择。若后续亲历已经改变这些事实，依真实记录续演。"}


def validate(draft,ctx):
    if ctx.get("当前地点")!="冒险启程前" or not ctx.get("护送开场原文边界"):return
    loc=draft.get("location","")
    if "巴森" in loc and ("无冬城" in loc or "凡达林" not in loc):
        raise ValueError("巴森补给店在凡达林。无冬城的起点使用已知地点，不可移植目的地的店铺。")
    if any(WAIT.fullmatch(p) for p in bits(ctx.get("输入",""))) and re.search(r"凡达林|三猪小径|大公路",loc):
        raise ValueError("玩家仍要在无冬城决定下一步；先停在启程前的当前场景。")
    scene=draft.get("observations","")
    if re.search(r"(?:拉车的|套在车前的|套着车的|拉着货车的)(?:两匹)?(?:驮马|挽马|马匹)|(?:两匹(?:驮马|马)|驮马|挽马)(?:正|套着|拉着|牵引|拉动).{0,4}(?:四轮)?货车",scene):
        raise ValueError("战役开场时货车由两头牛拉；两位先行者则是骑马。")
    if "无冬城" not in loc:return
    current=re.compile(r"(?:刚铎|修达)(?:[·・](?:寻岩者|霍温特))?[^。！？\n]{0,14}?(?:此刻|现在|仍然|正在|还在)[^。！？\n]{0,16}(?:等你|等着你|等候|等你们|马车旁|货车旁|无冬城|站在这|向你伸手|和你说话)")
    for paragraph in [*scene.split("\n"),*(row.get("fact","") for row in draft.get("npc_updates",[])
                                           if isinstance(row,dict) and row.get("field")=="所在")]:
        if current.search(paragraph) and not re.search(r"回忆|回想|记得|当时|当初|那时|离开前|先行前|问.{0,4}是否",paragraph):
            raise ValueError("此刻刚铎和修达已经骑马先行。招募对话可在明示的回忆中听到，在城内寻访请继续玩家的行动。")
