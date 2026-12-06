"""Keep observation of the witnessed ox wagon independent of taking the reins."""
import re


REINS=r"(?:握|攥|抓|牵|拉|捏|拿|接|提)(?:起|着|住|过|紧|在手里|到手里|了){0,3}(?:那|这|垂下的|搭在车辕上的|一条|两头牛的|牛的|车上的|手中的|手里的|一端的)*缰绳|(?:把|将)缰绳.{0,8}(?:握|抓|拿|攥|绕)(?:在|进|到)?(?:了)?(?:你[的]?|自己[的]?)?(?:手里|手中|掌心|手上)|执缰"
REINS+=r"|(?:手中|手里|掌心|掌中)的(?:那[根条]|这[根条])?缰绳"
BOARD=r"(?:登上|坐上|爬上|上了|跳上|跨上|坐进)(?:了)?(?:这辆|那辆|原先的|原来那辆|四轮|受托的|停着的)*(?:货车|牛车|车厢|车座|驾驶座|车辕|车)(?!旁|边|前)|坐在(?:货车|牛车|车厢|车座|车辕)(?:里|上)|上车"
DRIVE=r"(?:驾车|赶车|驾着(?:货车|牛车)|赶着(?:货车|牛车)|驱车)(?:驶|出城|离开|上路|启程|前行|动身|出发|南下|往|沿)|(?:驾|赶|催)动(?:了)?(?:两头牛|牛车|货车)|(?:驾车|赶车|发车|出发|上路|动身)"
ACTIONS={"握缰":re.compile(REINS),"上车":re.compile(BOARD),"驾驶":re.compile(DRIVE)}
NEGATIVE=r"不要|不能|不会|没(?:有)?|不(?:去|必|再|曾|急着|打算|想|会|肯|要)?|别|尚未|未曾|还未"
OBSERVE=r"看看|看一看|查看|察看|观察|检查|瞧瞧|确认|看清|是否还在"
PERSON=re.compile(r"车把式|马车夫|车夫|赶车[人的]|驾驶员|过路人|伙计|掌柜|店主|铺主|守卫|小孩|路人|[他她]们?|[你我]们?")


def permissions(ctx):
    text=ctx.get("输入","")
    origin=ctx.get("已见证的原货车出发地")
    if not origin or not ctx.get("受托货车仍可用") or not re.search(OBSERVE,text):return None
    if not re.search(r"货车|牛车|四轮车|车旁|车辕|缰绳|拉车的牛",text) or re.search(r"另[一有].{0,4}(?:车|辆)|别人(?:家)?的车",text):return None
    if ctx.get("当前地点")!=origin and not re.search(r"(?:回到|回去|返回|折返|走回|回|到).{0,18}(?:停货车|原车|原先.{0,5}车|货车旁|牛车旁|车旁)",text):return None
    allowed=set()
    for phrase in re.split(r"[。！？；，、,;\n]",text):
        for name,pattern in ACTIONS.items():
            for m in pattern.finditer(phrase):
                prefix=phrase[:m.start()]
                if re.search(r"是否|要不要|能不能|等我决定|以后|假如|如果|想知道|请问|"+OBSERVE+r".{0,10}(?:有没|谁|[他她]|车夫|车把式)|(?:"+NEGATIVE+r").{0,6}$",prefix):continue
                if re.search(r"让|叫|嘱咐|吩咐|提醒",prefix) or (actor:=list(PERSON.finditer(prefix))) and actor[-1][0][0] not in "我你":continue
                if re.search(r"由我.{0,6}决定|与否",phrase[m.end():]):continue
                allowed.add(name)
    return allowed


def validate(draft,ctx):
    allowed=permissions(ctx)
    if allowed is None:return
    fields=[draft.get("observations",""),(draft.get("storyline") or {}).get("cause","")]
    fields.extend(m.get(k,"") for m in draft.get("memories",[]) if isinstance(m,dict) for k in ("topic","text"))
    for field in fields:
        player=False
        for phrase in re.split(r"([。！？；，,;\n])",field):
            if phrase in ("。","！","？","；",";","\n"):player=False;continue
            for name,pattern in ACTIONS.items():
                if name in allowed:continue
                for m in pattern.finditer(phrase):
                    prefix=phrase[:m.start()];actors=list(PERSON.finditer(prefix))
                    yours=actors[-1][0][0] in "你我" if actors else player
                    if not yours or re.search(r"如果|假如|等你|待你|是否|要不要|可以|随时能|才能|还要先|想要|打算|准备|之前|(?:"+NEGATIVE+r").{0,7}$",prefix):continue
                    if re.match(r"之前|以前|与否|的话",phrase[m.end():]):continue
                    raise ValueError("本轮只确认了回到受托货车旁及玩家明确选择的动作；玩家尚未选择"+name+"。请据此修订现场和记事。")
            if actors:=list(PERSON.finditer(phrase)):player=actors[-1][0][0] in "你我"
