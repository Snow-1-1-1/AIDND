"""Short planning protocol for freely browsing a nearby shop in a settlement."""
import re
from rules_catalog import spell_details


PROTOCOL=(
    "玩家想在附近一家店铺看看或招呼店主。结合当前地点、已有见闻、幕后实况和店主自己的意愿判断。想学一门手艺而先找人聊，只结算这次拜访。学会熟练项、买卖或正式开工需要之后的实际条件。"
    "原地交谈、街口的短步行和肉眼可见的陈设可写 ops=[]，由现场主持表现可见事实。"
    "若确实有不确定且有后果的检定，按原文使用 check(actor,ability,skill,dc,reason,hidden)，附来源。"
    "若需计价、取得物品、长途旅行、战斗、施法或其他完整规则，输出 full_rules:true 和 ops:[]，然后用完整协议裁定。"
)


def fits(ctx):
    text=ctx.get("输入","")
    place=ctx.get("当前地点","")
    state=ctx.get("权威角色与战局",{})
    if not re.search("城|镇|村|街|巷|集市|码头|货栈",place) or not state.get("party",{}).get("hero"):
        return False
    if state.get("combat",{}).get("active") or ctx.get("无法执行的部分") or ctx.get("此处原模组与实际变化"):
        return False
    if any(e.get("status") in ("alive","stable") and e.get("location",place)==place for e in state.get("enemies",{}).values()):
        return False
    browsing=re.search(r"(?:就|只)(?:看看?|看和聊|看一看|随便逛逛|随便看看)[，、, ]*(?:也)?不(?:买(?:东西)?|购物)",text)
    nearby=re.search(r"旁边|附近|隔壁|街口|街角|对面|隔着.{0,3}(?:街|巷)|这条街",text)
    shop=re.search(r"店|铺|橱窗|摊位|摊主",text)
    intent=text[:browsing.start()]+text[browsing.end():] if browsing else text
    intent=re.sub(r"暂缓出城|(?:把)?出城(?:的事|的打算)?(?:先)?放一放|(?:先不|晚些再|稍后再)出城","",intent)
    visit=re.search(r"去(?:找|拜访|看|做|一家[^，。！？]{0,12}[店铺])|想找|走进|进门",intent)
    worker=re.search(r"手艺人|匠人|工匠|掌柜|师傅|店主|铺主|[店铺]",intent)
    contact=re.search(r"愿意聊|打个招呼|怎么称呼|上前说话|先看一眼|想请教|愿意教|问问来历",intent)
    revisit=(shop and re.search(r"店|铺",place) and re.search(r"同一家|回访|按.{0,8}约定",intent)
             and re.search(r"问.{0,24}(?:注意到|看到|听到|变化|近况)",intent))
    if not (browsing and nearby and shop) and not (visit and worker and contact) and not revisit:return False
    if re.search(r"已经学会|学会了|获得.{0,5}熟练|直接掌握|升级|拜师学艺|付钱|支付|花费|[银铜]币",intent):return False
    if any(s in intent for s in spell_details()):return False
    if revisit:intent=re.sub(r"第二天(?=回到|回访|重返)","次日",intent)
    return not re.search(r"攻击|拔剑|战斗|施法|施放|法术|偷|躲|潜行|跟踪|跟随|追|调查|秘密|暗中|暗号|欺骗|说服|威胁|检定|掷骰|发现机关|搜[寻索]|闯|买|卖|送给|偷拿|领取|付款|金币|出城|出镇|城外|镇外|邻(?:城|镇|村)|上路|旅行|赶路|里路|英里|小时|[一二三四五六七八九十\d]+天|天后|正式(?:开始|拜师)|如果|除非|趁机",intent)
