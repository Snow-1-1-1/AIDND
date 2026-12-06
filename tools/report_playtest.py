"""Export per-page outcomes and a reproducible latency/token report."""
import argparse
import csv
import json
import math
import sqlite3
from collections import defaultdict
from pathlib import Path
from statistics import median

from tools import audit_pages
from books import library


ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"审计"
LABELS={"feat":"询问专长","spell":"询问法术","class":"询问职业特性","warm":"重复已核实的问题","sheet":"查看背包","scene":"与同伴聊天","action":"一小时短休"}


def group_table(rows):
    groups=defaultdict(list)
    for row in rows:groups[row["case"]].append(row)
    lines=["| 场景 | 通过/样本 | 中位响应 | P95 响应 | 中位调用数 | 中位输入 token | 中位输出 token | 输入中位缓存命中 token |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for case,items in groups.items():
        times=sorted(r["wall_ms"] for r in items)
        counts=[len(r["calls"]) for r in items]
        metric=lambda key: int(median(sum(c.get(key) or 0 for c in r["calls"]) for r in items))
        lines.append(f"| {LABELS[case]} | {sum(r['pass'] for r in items)}/{len(items)} | {median(times)/1000:.2f} 秒 | {times[math.ceil(.95*len(times))-1]/1000:.2f} 秒 | {int(median(counts))} | {metric('input'):,} | {metric('output'):,} | {metric('cached'):,} |")
    return "\n".join(lines)


def story_table():
    lines=["独立临时战役保留了每次提交的结果。两次动物交谈分别列出，失败样本计入第一次测试。",
           "", "| 记录 | 法术 | 结算结果 | 游戏内用时 | 调用 | 输入 / 输出 token | API 累计耗时 | 端到端耗时 |",
           "|---|---|---|---:|---:|---:|---:|---:|"]
    fmt=lambda n: f"{n:,}" if n is not None else "无回报"
    for filename,label in (("story-spells-live2.json","首次在线验证"),("story-ritual-hands.json","收起武器后复测"),
                           ("story-spells.json","历史额度中断")):
        path=ROOT/".aidm"/filename
        if not path.exists():continue
        for row in json.loads(path.read_text(encoding="utf8")):
            status="通过" if row["passed"] else "HTTP 402 中断" if any("402" in e for e in row.get("errors",[])) else "规则校验未通过"
            lines.append(f"| {label} | {row['spell']} | {status} | {row['minutes']:g} 分钟 | {row['calls']} | {fmt(row['input'])} / {fmt(row['output'])} | {row['api_ms']/1000:.2f} 秒 | {row['wall_ms']/1000:.2f} 秒 |")
    lines+=["","首次光亮术把发亮石子留在营地。首次动物交谈未提交状态，游戏时钟经过 0 分钟。复测的规划记录先显示双手占用，随后收起弯刀、以仪式施法，再持回弯刀，整个回合经过 10 分钟。",
            "", "两次 HTTP 402 出自更早的网关记录。其后已有在线成功回放。三个数据文件按表中顺序为 `.aidm/story-spells-live2.json`、`.aidm/story-ritual-hands.json` 和 `.aidm/story-spells.json`。"]
    return "\n".join(lines)


def export(mode,round_file):
    OUT.mkdir(exist_ok=True)
    rows=json.loads(round_file.read_text(encoding="utf-8"))
    with sqlite3.connect(audit_pages.DB.resolve().as_uri()+"?mode=ro",uri=True) as db:
        reviews=db.execute("SELECT book,page,status,result FROM reviews ORDER BY CASE book WHEN 'phb' THEN 1 ELSE 2 END,page").fetchall()
        probes={(b,p):json.loads(r) for b,p,r in db.execute("SELECT book,page,result FROM probes WHERE mode=?",(mode,))}
        previous={(b,p):json.loads(r) for b,p,r in db.execute("SELECT book,page,result FROM probes WHERE mode='delivered-final9'")}
        ship_rows=db.execute("SELECT book,page,json_extract(result,'$.correct') FROM probes WHERE mode='delivered-ship10' ORDER BY rowid").fetchall()
        prior={b: (n,ok) for b,n,ok in db.execute("SELECT mode,count(*),sum(json_extract(result,'$.correct')) FROM probes GROUP BY mode")}
        answer_usage=db.execute("SELECT sum(json_extract(result,'$.tokens')) FROM probes").fetchone()[0] or 0
        reading_usage=sum(json.loads(r).get("tokens",0) for _,_,_,r in reviews)
    if not probes:raise ValueError(f"没有可导出的逐页答题批次 {mode}")
    with (OUT/"规则问答逐页实测.csv").open("w",encoding="utf-8-sig",newline="") as out:
        writer=csv.writer(out)
        writer.writerow("规则书 PDF页 逐页阅读 主题 测试问题 对照事实 对照原句 AIDM答复 引用来源 原页命中 自动评阅 判定理由 答题token 本批次 先前批次delivered-final9自动评阅 先前批次答复".split())
        for b,p,status,res in reviews:
            info=json.loads(res);r=probes.get((b,p),{})
            writer.writerow([library.LABELS[b],p,status,"、".join(info.get("topics",[])),r.get("question",info.get("query")),
                info.get("expected"),info.get("quote"),r.get("answer"),"；".join(e["id"] for e in r.get("evidence",[])),
                r.get("hit"),("通过" if r["correct"] else "未通过") if "correct" in r else "未完成",r.get("reason"),r.get("tokens"),
                mode,("通过" if previous[b,p]["correct"] else "未通过") if (b,p) in previous else "未回收",previous.get((b,p),{}).get("answer","")])
    total=len(reviews);complete=len(probes);passed=sum(p.get("correct",False) for p in probes.values())
    derived=sum(p.get("hit",False) for p in probes.values())
    table=group_table(rows)
    local=""
    local_path=OUT/"法术字段回放.json"
    if local_path.exists():
        s=json.loads(local_path.read_text(encoding="utf8"))["summary"]
        local=f"""## 本地法术问答实测

以临时存档通过聊天入口询问 {s['passed']} 个不同法术，每题包含环阶、学派、施法时间、距离、成分、持续时间、专注、仪式和基础职业法术表。逐条回读了 {s['checked_citations']} 处引文，并将时间、距离、成分、持续时间同独立提取的字段比对。每次耗时从提交问题到取得完整战役快照，含存档，不含浏览器渲染。中位数 {s['p50_ms']} 毫秒，P95 为 {s['p95_ms']} 毫秒。整个批次向 DeepSeek 发送 0 次请求，使用 0 token，游戏时钟保持不变。涉及具体人物、目标或场景的复合提问交回常规查书裁定。用 `bench_spell_fields.py` 可重跑。[逐法术记录](法术字段回放.json)
"""
    slow=story_table()
    history="，".join(f"{title} {prior[key][1]}/{prior[key][0]}" for key,title in (("delivered","首轮"),("delivered-final9","表格及来源上下文改进后"),("delivered-targeted9","对前轮未通过题的单独复测"),("delivered-ship10","发布前复测")) if key in prior)
    data_table=["| 规则书 | 回答数 | 自动通过 | 初始检索命中原页 |","|---|---:|---:|---:|"]
    for book in ("phb","dmg"):
        part=[v for (b,_),v in probes.items() if b==book]
        data_table.append(f"| {library.LABELS[book]} | {len(part)} | {sum(v['correct'] for v in part)} | {sum(v['hit'] for v in part)} |")
    stage_text=""
    if len(ship_rows)>=401:
        first,later=ship_rows[:401],ship_rows[401:]
        stage_text=f"发布前批次按入库顺序分段。此前保存的 401 题通过 {sum(v[2] for v in first)} 题，之后补收的 {len(later)} 题通过 {sum(v[2] for v in later)} 题。"
    report=f"""# 规则准确性、响应时间与 DeepSeek 调用

## 按回合分配 DeepSeek 调用

以下是本机独立测试存档的实测值。输入 token 包含缓存命中，耗时取玩家发起请求至该回合完成。不同场景分别计量。

| 回合 | 调用策略与验收条件 | 实测 |
|---|---|---|
| 明确选项、查看角色卡、回忆亲历 | 本地核对书表、角色位与原话。回忆查询按当前角色的亲历记录过滤，复合请求中的新行动仍须裁定。 | 12 个一级子职各 0 次，0.70–0.78 秒。隔十轮追问一项亲历细节为 0 次、54 毫秒。[建卡](一级子职本地建卡复测.json) · [回忆](井边细节十轮后回忆.json) |
| 自由措辞建卡 | 用一次短调用提取玩家点名的选择，在引擎里查职业归属、等级和名额，核对角色卡实值再保存。记录转入通用裁定的开销。 | 一组 12 次实测中，11 次各用 1 次调用、255–263 输入 token，另一次回退共 3 次、16,430 输入。相同明确句式现可本地完成。[原始调用](一级子职自由建卡实测.json) |
| 查规则 | 价格、经验、等级等已能直接读表的题型在本地返回原文行。需要综合条文时检索多条来源，生成答复并按句核对引文。 | CR 5 与成年红龙两题分别为 53、71 毫秒，均为 0 token。变形术题首次答复为 3.79 秒、2 次调用，其装备段落编号随后修正。[原始答复与用量](四道跨页问题实际答复.json) |
| 调查现场 | 只观察痕迹的动作可缩短裁定指令，提供检定条文并保留现场难度、真实骰面和结算复核。含施法、撬开或交易等行动时保留对应规则。 | 石板观察一次复测为 4 次、11,230 输入、852 输出、10.87 秒。原实测为 5 次、35,698 输入、928 输出、13.50 秒。两轮调查结果各按当次结算保存。[复测](石板观察精简裁定复测.json) · [原实测](钟楼告示与石板分支实玩.json) |
| 原创支线 | 向主持提供相关地点、人物、已知事实与秘密。验收时分别检查玩家亲历、后台谜底、调查途径，以及分支读档后的关联。 | 钟楼初次生成用 4 次、18,903 输入、1,054 输出、10.16 秒，写入 1 个秘密和 2 条调查途径。旧渡口一次反复校验共用 14 次、58,381 输入，计入失败恢复成本。[钟楼](钟楼空档首次生成伏笔.json) · [旧渡口](旧渡口无预设谜底实玩.json) |

准确性分三步统计。检索先测候选是否含目标页，549 题中首位、前三、前十五分别命中 287、444、545 题。规则问答另查结论是否正确、关键条件有无遗漏、编号能否指向直接支撑该句的原文。行动回合再回读存档核对实际装备、资源、骰面或新记忆。四道旧漏题的实际答复已有专项核查，全题集最终答对率仍需按当前版本重测。[逐页检索](建卡与查书更新后549题检索复测.json) · [四题核查](四道跨页问题实际答复.json)

## 在桌边会发生什么

| 玩家行为 | 实际处理 |
|---|---|
| 打开角色卡、查看背包 | 读取本地存档。查看不花游戏时间，不向模型发送数据。 |
| 已明确授权采用手册默认选项建卡 | 用玩家选定的角色位、姓名、种族、职业、背景调用本地建卡规则。复用同一行动编号可重取结果。 |
| 比较专长先决条件和查询子职业解锁等级 | 读取相应专长条目或职业表，直接显示原文位置。询问当前人物能否选取时，还要核对实际角色。 |
| 查询法术字段或比较具名法术 | 从本地法术条目和职业表逐项回答，附原句和正文中的持续时间特例。 |
| 重复规则问题 | 对同一资料版本和相关角色信息复用已核对的答复。换书、角色状态变化或追问上下文改变会产生新的缓存键。 |
| 需要解释的规则问题 | 先在玩家手册、城主指南和怪物手册中查找。实体名、职业法表、原表行列和跨页条文进入候选。模型根据引用起草答案，程序检查引文，第二次模型调用检查解释。 |
| 资料不足或存在同名条目 | 定向补查术语和相邻页，必要时沿本地目录再找。最多三轮答疑。仍缺证据时，向玩家指出需要辨明的对象或条件。 |
| 闲谈、调查与支线 | 分流时查战役和人物档案。普通交谈由场景主持回应；检定、买卖、施法等交由后端结算，重要变化和人物承诺写入存档。 |
| 复杂行动 | 先查书并提交结构化动作。程序核对引用、背包、职业能力和资源。特殊条文增加一次规则复核，特殊法术按这次用途核对法术全文。骰子和状态提交后，模型据结算叙述。 |

## 端到端实测

以下 {len(rows)} 次实测来自 `{round_file.name}`，使用本机 MODEX 配置的 DeepSeek。每次用临时战役、同样的两张角色卡及独立答题缓存。重复问题先完成一次未计时的预热。计时从提交玩家输入到拿到完整玩家快照，含本地检索、API 和保存。每组 3 次时，最近秩法的 P95 即组内最慢一次。并发、模型服务负载和网络会改变响应时间。

{table}

{slow}

通过判据包括能核对的答案要点、适用时的来源页和状态变化。查背包不能消耗时间；短休要让时间实际流逝、产生结算。输入包含供应商报告的缓存命中部分；估算用量时输入和输出分别相加。每条聊天记录下可展开调用次数、输入与输出 token、API 用时。这个 API 用时是网络调用的累计时间，端到端表包含本地工作。如供应商在失败前没返回 usage，该次可计次数与耗时，token 无法补计。

{local}
独立实玩另记有训练、手作和地精小径。已谈妥的具名课程可直接从第 187 页与当前约定结算；寻师、交涉和自由调查保留在线主持。各项是独立抽样，不能当作每个回合的固定开销。[训练与手作](休整期训练与手作.md) · [小径连续实玩](地精小径连续聊天实玩.md) · [逐页未过题复核](逐页问题未解决清单.md)

| 独立冒险实玩 | 聊天与游戏状态 | 实际 API 用量 | 专项 |
|---|---|---|---|
| 建卡、听委托、钟表铺支线、次日回访、重提护送 | 六回合从头游玩，保留同一条模组主线。芬奇记得阿黛隔着柜台听过怀表，并告诉她次日新发现的变化。最后在原铺回想委托，货车仍在出发地。 | 本版六回合累计 40.817 秒、14 次请求、输入 79,015、输出 3,938 token。单独的模组开场从 10.104 秒、3 次调用变为 0.182 秒、0 调用。两次生成的店主和线索各有不同。 | [两份完整实玩与修正前开场](从建卡到钟表铺次日回访.json) |
| 查普通防具和武器的价格、重量 | 逐件对回第 145 和 149 页印刷行。原书破折号、固定伤害以及同名包含关系各自保留。 | 50 项查询共 0 次调用、0 token，中位 43.35 毫秒，P95 为 69.3 毫秒。 | [50 组原话与证据](五十件普通装备聊天核查.json) |
| 两人在渡口自创辨路办法 | 玩家各看一侧泥色，再共同选路。相同描述的两份独立存档各自掷骰，一次 0/2、一次 1/2，最终地点均在岸边。 | 提前读取适用的求生条文使这组抽样由 5 次降至 4 次，输入 28,637 → 13,157，输出 1,195 → 995，端到端 15.516 → 13.563 秒。回顾各为 0 调用。 | [包括早期失败的五档实玩](团体检定与渡口实玩.md) |
| 公会委托与自选支线 | 一位玩家修好钥匙并同意署名，公会验收后实获 2 点；另一份委托尚有三只铜壶，留在 0 点。 | 完整交差的 03 档共 15 次调用，输入 58,696，输出 3,792。四份试验合计 43 次，输入 201,858，输出 10,631。 | [奖励与未完成的原话](组织声望与独立支线.md) · [桌面和手机](组织声望双端实测.json) |
| 多人祝福、灾祸与一次性加骰 | 祝福与灾祸随相应目标的真实检定起效，神导术和提升抗性可等看到 d20 再决定。 | 两份独立冒险跨 7 回合共 9 次请求，输入 45,541，输出 2,130。 | [原文、时钟与逐回合用量](四项专注加骰与实战.json) · [持续效果双端显示](多人法术双端持续效果.json) |
| 克拉摩窝点第三区犬舍 | 8 回合。从洞门侧耳、石阶观察、敲击试探，到喂食、安抚、绕行、折返。口粮 10 → 9，终点 11 HP、225 XP。 | 敲击试探用 3 次 DeepSeek 调用，6.477 秒，输入 15,223、输出 565、缓存 2,432 tokens。其余 7 回合以本地规则结算。 | 14 项离线测试。[裁定与边界](犬舍现场核查.md) · [逐回合原始记录](犬舍连续聊天回放.json) |
| 首级法师与自身防护 | 指定两个法术，委托补齐角色卡。施放和解散法师护甲后 AC 为 12 → 15 → 12。虚假生命实掷获得 8 点，资源用尽后的尝试保留原状态。 | 6 次提交含一次原请求重发，分别耗时 859、94、16、93、47、63 毫秒。合计 0 次 API 调用、0 token。 | [逐轮记录及复现](防护施法与建卡核查.md) |
| 睡眠术、摇醒、等待 | 同一份存档连续三回合，跨阵营选择目标并保留醒来后的倒地状态。 | 最终回放合计 9 次调用，输入 45,176（缓存命中 26,752）、输出 1,122，累计 API 时间 24.596 秒。 | [三个版本的实耗及最终存档](睡眠术核查.md) |
| 穿过蛛网、结束专注 | 玩家愿意冒险穿过自己铺的网，真实敏捷豁免后留在网内，下一回合主动放弃专注。 | 走过蛛网、结束专注各调用 2 次，分别耗时 4.406、3.281 秒；输入 6,412、4,885，输出 316、142。首次铺网和重试用量另记。 | [蛛网术实玩](蛛网术核查.md) |
| 卷轴抄录与法术书 | 法师先问清时间、花费、毁卷风险，再决定抄录。一次重发沿用原骰；随后从导师法术书抄录，原本保留。 | 询价、抄卷轴、重发、抄书、钱袋不足分别 375、94、小于 1、78、47 毫秒，五个请求共用 0 token。 | [原文、实玩和角色面板](法术抄录核查.md) |
| 知识领域牧师在工坊刻船 | 自选两门语言、两项专精，升级后消耗引导神力，在练习木块上刻船。DM 定 DC 12，实际检定 14；临时熟练在游戏内十分钟后到期。 | 建卡、启用、两次查卡均用 0 token。雕刻一轮用 6 次调用，输入 17,153、输出 985，端到端 10.594 秒。 | [七轮原始回执](知识领域建卡与工坊聊天回放.json) · [规则与桌面、手机验证](知识领域分项核查.md) |
| 同一工坊原地等待十分钟 | 从相同角色配置的新档分别实跑。时钟前进十分钟，工具仍在，临时熟练到期。最终版还把第 59 页附在到期回执上。现场档案和将发生的约定仍送入裁定。 | 原版与最终版各 3 次请求，整轮输入 13,369 → 5,451，输出 575 → 501 token。端到端 6.688 → 5.687 秒。中间版本一轮为 6.765 秒。 | [三次独立回合的实际用量](工坊短等待调用对照.json) |
| 游侠追踪森林足迹 | 选择地精与兽人为宿敌，在熟悉地形追踪一小时。地图上经过三里；另行回忆宿敌、升到六级增选新宿敌和地形。 | 四轮真实聊天共 12 次调用，输入 69,043、输出 2,224。追踪一轮 2 次调用，输入 7,958、输出 331。 | [现场前提与主持回执](游侠宿敌与自然探索者.md) |
| 龙裔的直线吐息 | 玩家选择蓝龙先祖，在战斗中朝指定方向吐息。范围内的敌我各自豁免，结算抗性；休息后可改向。 | 五轮记录均为 0 次调用、0 token。 | [十种先祖的裁定](龙裔先祖与吐息核查.md) |
| 长休后指定准备蛛网术与护盾术 | 同一份三级法师角色卡，世界时钟均从 480 走到 483 分钟。明确换表现直接回读职业原文，并列出原有戏法。 | 同一指令从 6 次请求、23,391 输入、1,044 输出、11.219 秒变为 0 请求、0 token、0.312 秒。 | [两次聊天回放](法师每日准备聊天回放.json) |
| 德鲁伊分果、同伴进食与次日到期 | 两次实玩从相同场景出发，依次施法、递两颗给同伴、由同伴吃一颗、等到次日。两人手中余果同时失去效力。 | 四轮 14 → 6 次请求，输入 65,513 → 30,438，输出 2,266 → 1,107 token。API 累计用时 25.911 → 12.590 秒。条件明确的交接与食用两轮均为 0 调用。 | [逐轮对照](神莓交接食用成本对照.json) |
| 城内自由找店、看橱窗并问候铺主 | 一名已接下护送的游侠自行走进货栈旁的民巷。两次都遇到主持原创的人物，护送仍保留，个人背包未变。 | 相同起点和输入，各 5 次真实请求。端到端 12.485 → 8.250 秒；输入 16,941 → 9,510，输出 791 → 670 token。开放地点和人物仍由主持演出。另保留一份较早因记忆没有对齐而中断的普通协议样本。 | [同一指令的两个新档与先前中断记录](城内访店聊天开销.json) |
| 召唤魔宠、借用感官及链之魔契 | 普通魔宠五轮，具备缚主之音的邪术师另测八轮，125 尺外同位面交流。两份存档分别在 1440 和 390 像素宽的浏览器核对角色卡和原文。 | 两组已明确目标的操作均为 0 调用、0 token。 | [普通魔宠](获得魔宠双端实测.json) · [链之魔契与缚主之音](链之魔契缚主之音双端实测.json) |
| 以魔能爆攻击已标记的具名地精 | 同一站位、角色与指令，用完整协议和针对单一目标的协议分别实跑；两次均由实际骰源决定是否命中。 | 5 → 4 次请求，规则裁定阶段的输入从两次合计 21,395 降至一次 3,416 token。端到端 8.312 → 5.828 秒，总输入 25,802 → 8,074，输出 578 → 438。两个回合的命中结果不同。 | [两个独立存档的逐阶段记录](单目标戏法开销实测.json) |

## 逐页实测

点名打开原文可直接查询本地书目，按书名、职业或上层标题定位。桌面和手机视口均实际从聊天提交“生命值”，刷新后选择游侠，再问《城主指南》的“充能”，点开第 110 页。两种视口的三次查询各用 0 token。[双端浏览器记录](具名规则双端聊天实测.json)

湿滑木梁和争抢彩带的两种开放行动使用同一套人物和场地做了版本对照。木梁检定从 18,851 输入、643 输出、9.235 秒变为 11,338 输入、656 输出、8.204 秒。彩带对抗从 34,312 输入、1,063 输出、9.859 秒变为 12,964 输入、865 输出、9.609 秒。两人各掷一次，比总值，平手维持原状。每个场景每版各抽一次，单次耗时取决于服务负载。[骰据和逐阶段用量](集市对抗与规则引用回放.json)

卸盾、换甲、修复亲眼所见的物品，以及已掌握路线上的明确出行都能按本地存档结算。修复术在先攻中每轮使用动作并维持专注。战役中询问知情人时仍由 DeepSeek 主持，关系、现场和既有承诺会影响对方愿意透露的内容。[护甲实测](护甲与盾牌双端穿脱实测.json) · [修复术先攻实测](修复术先攻回放.json) · [战役会面与实际行程](第三章至回声洞入口实测.md)

本地两个 PDF 共 {total} 个物理页，每页保留一道题和匹配的原文。答题端仅接收实际题面，部分题面只给页码。另一轮模型调用根据参考事实评分。批次 `{mode}` 已回收 {complete}/{total} 条答复，自动通过 {passed}/{complete}（{passed/complete:.1%}），初始检索命中命题原页 {derived}/{complete}。逐题玩家用量不含独立判分调用。

{chr(10).join(data_table)}

第一轮完整对照为 522/549。该轮 27 个未通过题另行逐个读原件，确认 3 道答错、14 道漏答、4 道题意不唯一、6 道原答有据而自动标答或判分有误。该复核在第 549 题补回前完成，补回的是一条通过题。逐项原因见[问答差错复核](问答差错复核.md)。本轮全量结果单独保存在[逐页问答实测](规则问答逐页实测.csv)，没有用旧轮较好答案替换新答复。每页一道题只能验证本题，目录、图和空白页也在分母内。

历次自动评分为 {history}。定向复测只包含所挑出的难题。{stage_text}复核文档记录了 delivered-ship10 的 13 道自动未通过题，以及书页、完整题面和原答之间的差异。逐页 CSV 保存原始判分，末两列保留 delivered-final9 的判定和原答。[问答差错复核](问答差错复核.md)

法术的施法入口和具体效果另有独立回放。[法术逐项能力](法术逐项能力.csv)

校书与压力测试使用了真实额度。当前数据库保留的 549 条逐页审阅记录合计 {reading_usage:,} token，各轮已落盘的答题记录合计 {answer_usage:,} token，合计 {reading_usage+answer_usage:,} token。这个可复核的小计不含独立评分调用、日常实战用例、未落盘调用以及已被新版审阅覆盖的记录；金额与完整账单以 MODEX 网关或 DeepSeek 的实际计费为准。

## 调用参数和复现

- 第 187 页深入调查的一份新档实测中，开立课题、查询、追加一小时、完成首日分别调用 3、0、0、1 次 API，四轮合计输入 5,119、输出 351 token。犬舍同一次冒险里，绕开房间和投喂可以本地结算，玩家自创的节奏试探则调用在线主持。这些数值只代表各自记录中的样本。[休整期深入调查](休整期深入调查.md) · [犬舍现场核查](犬舍现场核查.md)

- 同一份护送存档分支实测了停车观察、折返、上前调查和用口哨试探。简单且条件明确的操作在本地结算，开放办法仍由 DeepSeek 回应。普通步调安排四天时，程序按实际行程在中途决策点停下。[护送与首场遭遇](护送与首场遭遇.md)
- 从模组开场、自由探索、次日回访到重问原委托的六轮连续样本，保留了每轮的路线、游戏时间、用量和早期失败记录。已有委托的纯复述采用最近的真实战役出处与本角色见闻，总回答上限 550 token。[主支线实测](主支线实测.md)
- 五种开放法术各做一次合法与越界的真实聊天。另在同一角色同时持有三个持续效果时复测了三次条件放弃，核对了法术位、专注、物件和钟表。[创意施法实测](创意施法实测.md)
- 一次实际的诗人激励先从三次余量扣到两次，将十分钟的 d6 登记给同伴。后续察觉检定先显示 d20 的 11，玩家用下一条消息决定花骰。引擎复用 11，加上属性修正 1 和激励骰 2，以 14 对 DC 12 结算。暗检定的门槛保留在主持档案。此项可用 `bench_feature.py` 及专项测试复核。
- 规则答疑输出上限 2,100 token，核对上限 320。日常分流为 700，普通行动规划为 3,200，场景输出为 3,400。由本地校验触发补查或纠错。暂时性连接错误或限流最多重发一次；已落盘的动作与骰子可以按回合 ID 恢复。
- 冷缓存与长战团数据分开测。实际玩家账本在当前存档的 api_calls 表，可按 turn_id、stage 汇总。命题、批量校书与评阅使用独立 SQLite，不影响正式角色与冒险进度。
- 已提交的长回合会显示等待时长、本地处理阶段、已返回的调用数和已报告的 token。本机读取进度不会触发模型、重掷骰子或透露主持秘密。
- 同样七种场景可用 ` .\\.venv\\Scripts\\python.exe -X utf8 bench_dm.py .aidm/rounds-new.json --repeat 3 ` 重测。运行逐页复测时指定新的 `AIDM_RULE_CACHE` 路径以及新的 `--label delivered-批次名`，再运行 `bench_pages.py --full --workers 8 --label delivered-批次名`。使用 `report_playtest.py --label delivered-批次名 --rounds .aidm/rounds-new.json` 可重新生成本报告和 CSV。启动普通游戏无需执行这些批量调用。
"""
    (OUT/"API调用与验收.md").write_text(report,encoding="utf-8")
    print(f"{passed}/{total}，回收 {complete}，端到端 {len(rows)} 次")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--label",required=True)
    p.add_argument("--rounds",required=True,type=Path)
    a=p.parse_args()
    export(a.label,a.rounds)
