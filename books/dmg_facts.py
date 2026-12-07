"""Read-only answers derived from complete DMG entries, printed rows and examples."""
from contextlib import closing
from fractions import Fraction
from functools import lru_cache
import re
import sqlite3
import unicodedata

from books import library


NUM = r"\d+(?:/\d+)?"
HABITAT_ALIASES = {"森林":"丛林", "林地":"丛林", "极地":"冻土", "沿海":"海岸", "沙漠":"荒漠",
                   "丘陵":"丘地", "山脉":"山地", "城市":"城中", "城镇":"城中"}
RACES = {"雅灵":("dmg:r213-186", ("雅灵", "伊拉德林", "eladrin")),
         "阿斯莫":("dmg:r213-865", ("阿斯莫", "阿斯玛", "aasimar"))}
SHARED = """查规则 查手册 查条文 规则咨询 城主指南 2014版 dmg 原书 规则 手册 书中 书上
    帮我查一下 请问 请 告诉我 具体 分别 大概 大约 其中 我 我的 这个 这件 它 其 一个 一把 一面
    如果 若 假如 假设 时 是否 是不是 会不会 有哪些 哪些 有哪几种 是多少 多少 有什么 什么 能否
    可否 可以 能不能 会 吗 么 呢 是 为 的 和 与 或 及 在 到 里 下 中 有 列出 列举 列一下 怎么 如何"""
PUNCT = re.compile(r"""[\s“”‘’"'《》【】()，。？！：；、,.:;?!＝=]+""")


def _only(q, words, patterns=()):
    """Unrecognised words may be a second question, game action or stateful request."""
    rest = q
    for pattern in patterns:
        rest = re.sub(pattern, "", rest, flags=re.I)
    rest = PUNCT.sub("", rest)
    tokens = set((SHARED + " " + words).lower().split())
    reachable = {0}
    for i in range(len(rest)):
        if i in reachable:
            reachable.update(i+len(token) for token in tokens if rest.startswith(token,i))
    return len(rest) in reachable


def _proof(record, quote):
    return {"id":record["id"], "title":record["title"], "quote":quote.strip()}


def _plain(raw):
    return re.sub(r"(?<=[A-Za-z])\n(?=[A-Za-z])", " ", raw.strip()).replace("\n","")


@lru_cache(maxsize=2)
def _xp_table(signature):
    table = library.read("dmg:p204")
    rows = {}
    pattern = rf"^({NUM})\s+(\d+(?: 或 \d+)?)\s+({NUM})\s+(\d+)$"
    for m in re.finditer(pattern,table["text"],re.M):
        for rank,amount in ((m[1],m[2]),(m[3],m[4])):
            rows[rank]=(amount,m[0])
    return table,rows


@lru_cache(maxsize=2)
def _regions(signature):
    with closing(sqlite3.connect(library.DB)) as db:
        rows = db.execute("SELECT id,title FROM records WHERE kind='dmg' AND title LIKE '% Monsters'")
        result = {}
        for sid,title in rows:
            name = re.search(r"· ([\u3400-\u9fff]+)怪物\s+[A-Za-z ]+ Monsters$", title)
            if name:
                result[name[1]] = sid
        return result


def _region(q):
    if not re.search("怪物|生物",q):
        return None
    rating = re.search(rf"(?:挑战等级|挑战级别|cr)\s*(?:为|是|等于)?\s*({NUM})(?![.\d/])",q)
    if not rating or len(re.findall(NUM,q))!=1:
        return None
    library.prepare()
    regions = _regions(library.DB.stat().st_mtime_ns)
    names = {**{name:name for name in regions}, **HABITAT_ALIASES}
    locations = [(key, name) for key,name in names.items() if key in q and name in regions]
    if len(locations) != 1:
        return None
    alias,name = locations[0]
    if not _only(q, "挑战等级 挑战级别 cr 怪物 生物 环境 名单 清单 与 对应 经验值 经验 xp 每只 每种 各值 等于 "+alias, [NUM]):
        return None
    rec = library.read(regions[name])
    header = re.search(r"怪物\s+挑战等级\s*[（(]\s*XP\s*[）)]\s*", rec["text"], re.I)
    if not header:
        return None
    body = rec["text"][header.end():]
    start = 0
    for line in re.finditer(rf"({NUM})\s*[(（]\s*([\d,]+)\s*XP\s*[)）]", body, re.I):
        if line[1] == rating[1]:
            raw = body[start:line.start()].strip().rstrip(",，")
            names = []
            for part in re.split(r"[,，]", raw):
                entry = re.fullmatch(r"([\u3400-\u9fff·\s]+?)\s*[A-Za-z].*",part.strip(),re.S)
                if entry:
                    creature = re.sub(r"\s","",entry[1])
                elif re.fullmatch(r"[a-z][a-z'’ -]*",part.strip(),re.I):
                    creature = part.strip()
                else:
                    return None
                qualifier = re.search(r"[（(]([^()（）]+)[)）]",part)
                if qualifier:
                    creature += "（"+_plain(qualifier[1])+"）"
                names.append(creature)
            if names:
                xp_source,xp_rows = _xp_table(library.DB.stat().st_mtime_ns)
                experience = f"每只 {line[2]} XP"
                refs = [_proof(rec,body[start:line.end()])]
                if line[1] in xp_rows and xp_rows[line[1]][0]!=line[2].replace(",",""):
                    standard,quote=xp_rows[line[1]]
                    experience = f"环境表标为 {line[2]} XP。第 204 页的挑战等级通表给 CR {line[1]} 列的是 {standard} XP"
                    refs.append(_proof(xp_source,quote))
                return (f"{name}环境表中，挑战等级 {line[1]} 的怪物共 {len(names)} 种，{experience}。"
                        +"、".join(names)+"。",refs)
        start = line.end()
    return None


def _challenge_xp(q):
    rating=re.search(r"(?:挑战等级|挑战级别|cr)\s*(?:等于|为|是|=)?\s*("+NUM+r")(?![.\d/])",q)
    if rating and re.search("经验|xp",q) and _only(q,"挑战等级 挑战级别 cr 对应 生物 怪物 xp 经验 经验值 值 等于", [NUM]):
        library.prepare()
        table,rows=_xp_table(library.DB.stat().st_mtime_ns)
        if rating[1] in rows and len(re.findall(NUM,q))==1:
            amount,quote=rows[rating[1]]
            return f"挑战等级 {rating[1]} 对应 {amount} XP。",[_proof(table,quote)]
    creature=re.fullmatch(r"(?:查规则[:：]\s*)?(?:请问)?([一-鿿·]{1,30}?)的(?:挑战等级|cr)(?:是多少|为多少|是什么)?[,，、]?\s*(?:和|及|对应)?(?:多少)?(?:经验值|经验|xp)(?:是多少|为多少)?[?？]?",q)
    if creature and (card:=library.monster(creature[1])):
        sid=library.statblock_id(card["source"])
        if not sid or not sid.startswith("monster:"):return
        record=library.read(sid)
        data=re.search(r"(?im)^.*?\*\*CR\*\*\s+("+NUM+r")\s*\(XP\s+([\d,]+).*",record["text"])
        if data and int(data[2].replace(",",""))==card["xp"]:
            return f"{card['name']}的挑战等级为 {data[1]}，对应 {card['xp']} XP。",[_proof(record,data[0])]


def _challenge(q):
    if not re.search("最终|最后|平均|综合", q):
        return None
    text = r"(?:挑战等级|挑战级别|cr)\s*(?:为|是|等于|=)?\s*("+NUM+r")(?![.\d/])"
    defense = re.search("(?:防御|防守)"+text, q)
    offense = re.search("(?:进攻|攻击)"+text, q)
    if not defense or not offense or len(re.findall(NUM,q))!=2 or not _only(q,"怪物 防御 防守 进攻 攻击 最终 最后 平均 综合 挑战等级 挑战级别 cr 算 计算 等于", [NUM]):
        return None
    rec = library.read("dmg:r203-2017")
    quote = re.search(r"平均挑战等级 Average Challenge Rating。.*?则其最终挑战等级为\s*\d+。",rec["text"],re.S)
    _,rows = _xp_table(library.DB.stat().st_mtime_ns)
    levels = {Fraction(v) for v in rows}
    if not quote or not levels:
        return None
    try:
        a,b = Fraction(defense[1]),Fraction(offense[1])
    except ZeroDivisionError:
        return None
    if {a,b} - levels:
        return None
    mean = (a+b)/2
    result = min(levels,key=lambda x:(abs(mean-x),-x))
    return (f"最终挑战等级为 {result}。防御 {a} 与进攻 {b} 的平均值是 {float(mean):g}，再取最近的已列挑战等级。"
            +("与相邻两级等距时，这里沿用书中示例取较高一级。" if sum(abs(mean-v)==abs(mean-result) for v in levels)>1 else ""),
            [_proof(rec,quote[0])])


def _properties(q):
    if "小得益" not in q and "小益处" not in q:
        return None
    rec = library.read("dmg:p112")
    table = re.search(r"d20 小得益\s*(.*?)有哪些小习性",rec["text"],re.S)
    if not table:
        return None
    ordinal = re.search(r"(?:掷出|骰出|投出|第)\s*(\d+)\s*(?:项|点)?",q)
    row_start = r"^\d+ [\u3400-\u9fff]+(?: [A-Za-z]+|，)"
    for row in re.finditer(r"^(\d+) (.+?)(?="+row_start+r"|\Z)",table[1],re.S|re.M):
        heading = re.match(r"([\u3400-\u9fff]+)\s+([A-Za-z ]+)。",row[2])
        name = heading[1] if heading else ""
        if not (name and name in q or ordinal and ordinal[1]==row[1]):
            continue
        terms = "魔法物品 物品 小得益 小益处 掷出 掷得 骰出 投出 第 项 点 获得 穿着 携带 持有 持有者 调用 效果 作用 写 "+name
        temps = r"(?:华氏|摄氏)\s*(-?\d+(?:\.\d+)?)\s*度?|(-?\d+(?:\.\d+)?)\s*(?:华氏度?|摄氏度?|°[fc])"
        if name=="温度" and _only(q,terms+" 站在 身处 环境 环境里 环境下 环境中 环境造成 受 受到 热 冷 冷热 寒冷 炎热 高温 低温 伤害 保护 穿着它", [temps, r"\d+"]):
            measures = list(re.finditer(temps,q))
            endpoints = re.findall(r"(-?\d+)\s*华氏",row[2])
            if len(measures)==1 and len(endpoints)==2:
                m=measures[0]
                value=float(m[1] or m[2])
                if "摄氏" in m[0] or "°c" in m[0]:
                    value=value*9/5+32
                lo,hi=map(int,endpoints)
                verdict = "持有者在这个温度下不会受到冷热环境造成的伤害。" if lo<=value<=hi else "这个温度超出了该条目列明的保护范围。"
                return verdict+f"条目给出的范围是华氏 {lo} 至 {hi} 度，含两端。", [_proof(rec,row[0])]
        if _only(q,terms,[r"\d+"]):
            return _plain(row[2]), [_proof(rec,row[0])]
    return None


def _race(q):
    for name,(sid,aliases) in RACES.items():
        if not any(alias in q for alias in aliases):
            continue
        words = " ".join(aliases)+" 亚种 亚种族 种族 种族特质 种族特性 特性 特质 属性值加成 精灵 武器 武器训练 "+ \
            "妖精步伐 能 施展 施放 法术 多久 用 一次 恢复 充能 次数 使用 具有 哪种 天界抗性 天界遗赠 熟练项 一览"
        if not _only(q,words) or not re.search("特质|特性|妖精步伐|武器训练|天界遗赠|天界抗性|属性值加成",q):
            return None
        rec=library.read(sid)
        intro=re.search(r"(?:以下特性|种族特质如下)[：:]\s*",rec["text"])
        if not intro:
            return None
        text=rec["text"][intro.end():]
        matches=list(re.finditer(r"^([\u3400-\u9fff]+) [A-Z][a-zA-Z ]+。",text,re.M))
        traits=[];refs=[]
        for i,m in enumerate(matches):
            raw=text[m.start():matches[i+1].start() if i+1<len(matches) else len(text)]
            details=_plain(raw[m.end()-m.start():])
            traits.append(f"{m[1]}。{details}")
            refs.append(_proof(rec,raw))
        if traits:
            return f"《城主指南》的{name}范例给出以下特质。\n"+"\n".join("• "+s for s in traits),refs


def _object(q):
    if not re.search(r"物件|石墙|石壁|木门|石柱",q) or not re.search(r"ac|hp|护甲等级|生命值",q):
        return None
    ac_record=library.read("dmg:r182-581")
    hp_record=library.read("dmg:r182-866")
    ac_table=ac_record["text"].split("材质 AC 材质 AC\n")[-1].split("生命值 Hit Point")[0]
    materials={}
    for m in re.finditer(r"([\u3400-\u9fff、]+)(?: [A-Za-z]+)?\s+(\d+)",ac_table):
        for material in m[1].split("、"):
            materials[material]=(m[2],m[0])
    sizes={s[1]:(s[2], s[3], s[0]) for s in re.finditer(r"^(微型|小型|中型|大型)[（(].+?[)）]\s*([\d]+\(\d+d\d+\))\s*(\d+\(\d+d\d+\))",hp_record["text"],re.M)}
    found=[m for m in materials if m in q]
    if len(found)!=1:
        return None
    mat=found[0]
    if not _only(q," ".join(materials)+" 物件 石墙 石壁 木门 石柱 制 石制 材质 普通 剑 用一把 用 去 砍 砍穿 能 砸穿 "+
                 "大型 中型 小型 微型 脆弱 坚固 结实 部分 分段 墙段 的话 ac hp 护甲等级 生命值 参考 按"):
        return None
    asks_hp=bool(re.search("hp|生命值",q))
    body=[];refs=[]
    if "剑" in q and ("石墙" in q or "石壁" in q):
        obj=library.read("dmg:r182-171")
        quote=re.search(r"一名战士.*?损坏掉。",obj["text"],re.S)
        if not quote:return None
        body.append("普通剑砍不穿石墙。书中的例子指出剑会先于墙损坏。")
        refs.append(_proof(obj,quote[0]))
    elif "剑" in q:return None
    if re.search("ac|护甲等级",q):
        ac,quote=materials[mat]
        body.append(f"{mat}材质的物件 AC 为 {ac}。")
        refs.append(_proof(ac_record,quote))
    if asks_hp:
        specified=[key for key in sizes if key in q]
        if len(specified)>1 or "脆弱" in q and re.search("坚固|结实",q):
            return None
        size=specified[0] if specified else None
        if not size and ("石墙" in q or "石壁" in q):
            size="大型"
            body.append("整面墙的 HP 由 DM 按规模决定，可以分段计算。若将一段墙视为大型坚固物件，按下列参考值结算。")
            text=re.search("你可以自行设定巨型.*?分别给它们设定生命值。",hp_record["text"],re.S)
            if not text:return None
            refs.append(_proof(hp_record,text[0]))
            durability="坚固"
        else:durability=next((x for x in ("脆弱","坚固","结实") if x in q),"")
        if not size:return None
        fragile,resilient,quote=sizes[size]
        if durability in ("坚固","结实"): summary="坚固 "+resilient
        elif durability=="脆弱": summary="脆弱 "+fragile
        else: summary="脆弱 "+fragile+"，坚固 "+resilient
        body.append(f"{size}物件的参考 HP 为{summary}。")
        refs.append(_proof(hp_record,quote))
    return ("".join(body),refs) if body else None


def _renown(q):
    if ("声望" not in q or not re.search("组织|派系|教团|委派|委托",q)
            or not re.search("声望.{0,10}(?:涨|增|升|加|几|多少|得|差别)|(?:涨|增|升|加|几|多少|得).{0,8}声望",q)):
        return None
    # Other uses of renown (rank, losing it, piety, downtime) have their own rules.
    if re.search("等级|阶级|头衔|失去|降低|虔诚|休整|休养|天数|花费|入会|声望值.{0,6}能|惩罚|减|并帮我|写入|登记",q):
        return None
    rec=library.read("dmg:r19-224")
    consent=re.search(r"一般情况下，\s*你可以.*?是否获得相应的声望奖励。",rec["text"],re.S)
    rates=re.search(r"躬行一项(.*?)，可以.*?提升\s*(\d+)。完成一项(.*?)，或(.*?)，则可以.*?提升\s*(\d+)。",rec["text"],re.S)
    if not consent or not rates:
        return None
    ordinary, commissioned, direct = (_plain(rates[i]) for i in (1,3,4))
    lower,higher=rates[2],rates[5]
    # A description may establish one sufficient higher-award condition while
    # expressly denying the other. Evaluate each clause before comparing them.
    clauses=re.split(r"[。？！；，、,;!?]|但是|不过|而且|可是|但|与应",q)
    compare=bool(re.search("差别|区别|分别|相比|两种|哪些情况|什么情况下",q))
    benefit=r"(?:直接.{0,6}(?:获益|受益|得益|得到(?:了)?(?:好处|收益))|(?:组织|教团|公会|派系).{0,3}直接受惠)"
    assignment=r"(?:(?:组织|教团|公会|派系).{0,5}(?:委派|委托|交办|指派)|(?:接到|接受|受|应).{0,7}(?:委派|委托|交办|指派))"
    high=[]
    for clause in clauses:
        for condition in (benefit,assignment):
            found=re.search(condition,clause)
            if not found:
                continue
            prefix=clause[:found.start()]
            uncertain=r"是否|能否|并非|[没未]|不(?:会|能|曾|是|确定|清楚|知道|直接)|也许|可能"
            if re.search(r"(?:"+uncertain+r"|无需|无须).{0,10}$",prefix) or re.search(uncertain,found[0]+clause[found.end():]):
                continue
            high.append(condition)
    aligned=bool(re.search(r"(?:只是|只是做了|仅仅?|只).{0,10}符合.{0,6}(?:宗旨|利益|目标|理念)",q))
    if not compare and high:
        application=f"若题述情况成立且 DM 决定奖励，适用提升 {higher} 点的情形。"
    elif not compare and aligned and not re.search("是否|不清楚|不确定|不知道|也许|可能",q):
        application=f"若仅有符合组织利益这一项，DM 决定奖励时可以提升 {lower} 点。"
    else:
        application="是否自发行动并不能单独确定点数，还要核实组织是否特别委派，或是否因这件事直接获益。"
    return (f"{application}[1] 一项{ordinary}，可以提升 {lower} 点。完成一项{commissioned}，或{direct}，"
            f"均可以提升 {higher} 点。[1] 一般由 DM 在完成任务并获得经验值奖励时决定是否给声望奖励。[2]",
            [_proof(rec,rates[0]),_proof(rec,consent[0])])


def _shield_arc(q):
    side=re.search(r"([左右])(?:臂|手)(?:持用|持|拿着|握着|装备)(?:一面)?盾",q)
    if not side or not re.search(r"ac|护甲等级",q) or not re.search(r"还算|算吗|有效|适用|生效|有加值|能挡|计入|算不算",q):return None
    if not _only(q,"左臂 右臂 左手 右手 持用 持 握着 拿着 装备 一面 盾牌 盾 敌人 从 来自 目标 袭来 攻击 我 所在 方格 格子 正好 恰好 一半 各占 一半在 前 后 正 左 右 侧 弧 方 边 向 朝向 可选规则 启用 开启 默认 ac 加值 护甲等级 还算 还 算 算不算 有效 适用 生效 计入 有加值 能挡",()):return None
    facing=library.read("dmg:r186-0");base=library.read("phb:p144")
    if not facing or not base:return None
    ordinary=re.search(r"持用一面盾牌可以令你的护甲等级加\s*(\d+)。",base["text"])
    shield=re.search(r"盾牌提供给\s*AC\s*的加值只在抵抗来自前弧与盾牌所在侧\s*弧的攻击时才能凑效。",facing["text"])
    boundary=re.search(r"如果超过一半的方格或六角格位于一个弧区内，.*?一\s*半在侧弧一半在后弧，则它就处于侧弧。",facing["text"],re.S)
    if not all((ordinary,shield,boundary)):return None
    hand=side[1];other="左" if hand=="右" else "右"
    where=re.search(r"(?:从|来自|在|处于)(?:我|其|自己)?的?(?:正)?(前弧|后弧|左侧?弧|右侧?弧)",q)
    if re.search("左后|右后|左前|右前",q):
        conclusion="单凭方位描述还要看格子实际落在哪个弧区。"
    elif where and "一半" not in q:
        inside=where[1][0] in (hand,"前")
        conclusion="题中指定的弧区"+("能获得" if inside else "不能获得")+"盾牌加值。"
    else:conclusion=""
    return (f"默认规则下，持一面普通盾牌使 AC 加 {ordinary[1]}，来袭方位不改变这项加值。[1] "
            f"启用可选朝向规则时，{hand}臂持盾能防前弧和{hand}侧弧；后弧、{other}侧弧不计盾牌加值。[2] "
            +conclusion+f"若格子过半落在某弧，就归该弧；若正好一半在{hand}侧弧、一半在后弧，归{hand}侧弧，可以计入盾牌加值。[3]",
            [_proof(base,ordinary[0]),_proof(facing,shield[0]),_proof(facing,boundary[0])])


def _charged_hit(q):
    amount=re.search(r"(\d+|[零一二两三四五六七八九十])\s*(?:发|次|点|枚|个)\s*充能",q)
    if not amount or "公羊戒指" not in q or not re.search(r"多少|几个|多远|几尺",q):return None
    damage="伤害" in q;push=bool(re.search("推开|推远|推移",q))
    if not (damage or push) or not _only(q,"戴着 佩戴 着装 使用 用 消耗 花费 耗费 花 命中 击中 攻击 目标 一名 一个 生物 敌人 受到 造成 力场伤害 伤害 骰 伤害骰 公羊戒指 并 被 向后 向远处 推开 推远 推移 距离 多远 几尺 几个 能看见 看得见 可见 范围 以内 内 后 它 他", (re.escape(amount[0]),r"60\s*尺")):return None
    hit=library.read("dmg:r144-321")
    if not hit:return None
    header=re.search(r"着装这枚戒指时，.*?(\d+)\s*到\s*(\d+)\s*发充能以攻击你周围\s*(\d+)\s*尺内一名你能看见的生物。",hit["text"],re.S)
    each=re.search(r"每消耗\s*1\s*发充能，\s*目标就受到\s*(\d+)d(\d+)\s*的力场伤害并被向远\s*离你的方向推开\s*(\d+)\s*尺。",hit["text"])
    if not header or not each:return None
    n=int(amount[1]) if amount[1].isdigit() else "零一二三四五六七八九十".index(amount[1].replace("两","二"))
    if not int(header[1])<=n<=int(header[2]):
        return f"公羊戒指一次攻击可以消耗 {header[1]} 至 {header[2]} 发充能，不能按 {n} 发结算。[1]",[_proof(hit,header[0])]
    return (f"消耗 {n} 发充能并命中，目标受到 {n*int(each[1])}d{each[2]} 力场伤害，并向远离使用者的方向推开 {n*int(each[3])} 尺。[1] "
            f"着装后需用一个动作，目标须在 {header[3]} 尺内且使用者能看见它。[2]",
            [_proof(hit,each[0]),_proof(hit,header[0])])


def _steed_hour(q):
    if "魅影驹" not in q or not re.search(r"多少里|几里|多远",q):return None
    if not re.search(r"(?:1|一)\s*(?:个)?小时|每小时",q):return None
    paces=re.findall(r"慢速|缓慢|普通|正常|快速",q)
    if len(set(paces))!=1 or not _only(q,"骑乘 骑 骑着 骑上 速度 速度为 具有 魅影驹 以 按 普通 正常 慢速 缓慢 快速 步调 旅行 赶路 行进 能 能走 行走 移动 走 多远 几里 里 英里 距离 内 路程 最多 走完 每小时", (r"100\s*尺",r"(?:1|一)\s*(?:个)?小时")):return None
    dmg=library.read("dmg:r178-1876");phb=library.read("phb:r265-286")
    if not dmg or not phb:return None
    spell=re.search(r"不过其具有速度\s*(\d+)\s*尺，\s*其每小时路程普通时可达\s*(\d+)\s*里，\s*以快速步调行进时可达\s*(\d+)\s*里。",phb["text"])
    sample=re.search(r"1\s*小时内，\s*该角色\s*可以旅行\s*(\d+)、\s*(\d+)\s*或\s*(\d+)\s*里路。",dmg["text"])
    if not spell or not sample or (spell[2],spell[3])!=(sample[2],sample[3]):return None
    speed={"慢速":sample[1],"缓慢":sample[1],"普通":sample[2],"正常":sample[2],"快速":sample[3]}[paces[0]]
    return (f"以{paces[0]}步调骑乘魅影驹，1 小时可行 {speed} 里。[1][2] 书中的速度为 {spell[1]} 尺，"
            f"每小时慢速 {sample[1]} 里、普通 {sample[2]} 里、快速 {sample[3]} 里。",[_proof(dmg,sample[0]),_proof(phb,spell[0])])


def _ninja_tradition(q):
    if "忍者" not in q or not _only(q,"忍者 武僧 想 让 当 玩 扮演 扮作 扮 成 该 应该 适合 选 选择 哪个 哪种 宗派 职业 子职 对应 武侠 设定 路线"):
        return None
    entry=library.read("dmg:r33-1900")
    sentence=re.search(r"忍者 ninja[^。]+。",entry["text"])
    if not sentence:return None
    from books import class_evidence as build_facts
    level,_,proof=build_facts._class_fact(library._ready,"武僧")
    return f"按《城主指南》的武侠设定示例，可以扮演一名暗影宗武僧[1]。武僧在本职业第 {level} 级选择宗派[2]。",[_proof(entry,sentence[0]),proof]


def answer(question):
    if not isinstance(question,str) or len(question)>220:
        return None
    q=unicodedata.normalize("NFKC",question).lower().replace("⁄","/").replace("−","-").strip()
    if not re.search(r"玩家手册|phb|2024",q):
        if calculation:=_shield_arc(q) or _charged_hit(q) or _steed_hour(q) or _ninja_tradition(q):return calculation
    if re.search(r"玩家手册|phb|2024",q) or not re.search(r"声望|小得益|小益处|挑战|\bcr|(?<=[\u3400-\u9fff])cr|雅灵|伊拉德林|eladrin|阿斯莫|阿斯玛|aasimar|物件|石墙|石壁|木门|石柱",q):
        return None
    return _renown(q) or _properties(q) or _challenge(q) or _challenge_xp(q) or _region(q) or _race(q) or _object(q)


def references(question):
    fact=answer(question)
    if fact:return [library.read(sid) for sid in dict.fromkeys(r["id"] for r in fact[1])]
    if re.search("忍者|武士道|日式武士|中式武侠",question) and re.search("职业|宗派|誓言|武僧|圣武士|设定",question):
        return [library.read("dmg:r33-1900")]
    return []
