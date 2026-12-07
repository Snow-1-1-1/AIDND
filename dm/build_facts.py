"""Read-only character-building questions answered from this PHB's local records."""
from functools import lru_cache
import re
import unicodedata

from dm import handbook_service as handbook
from books import library
from engine.rules_build import FEATS
from books.catalog import SUBCLASS


FEATURES={
    "野蛮人":"原初道途","吟游诗人":"诗人学院","牧师":"选择领域","德鲁伊":"德鲁伊结社",
    "战士":"武术范型","武僧":"宗派","圣武士":"神圣誓言","游侠":"游侠范型",
    "游荡者":"游荡者范型","术士":"术法起源","邪术师":"异界宗主","法师":"奥术传承",
}
if "奇械师" in SUBCLASS:FEATURES["奇械师"]="奇械师专业"
THRESHOLD=r"先决条件|先决|前置条件|前置|前提条件|前提|门槛|条件|要求|要满足|需要具备|需要(?:什么|哪些)|要求多少"
LEVEL=r"几级|多少级|第[一二三四五六七八九十\d]+级|等级|什么时候|何时"
SUB_TERMS=r"子职业|子职|亚职业|分支|学派|范型|结社|学院|领域|宗派|道途|起源|宗主|誓言|奥术传承"
PUNCT=re.compile(r'[\s？?！!，,。、；;：:“”‘’「」『』《》【】（）()\[\]/·—+\-]+')
PREFIX=re.compile(r"^(?:(?:查规则|查手册|规则咨询|建卡咨询|请问|请教|请|帮我查一下|帮我查查|帮我查|帮我看看|给我查一下|我想了解一下|我想了解|我想知道|我想查一下|我想查|麻烦|能否告诉我|告诉我|对照原书|确认一下)[：:\s，,]*)+")
COMMON="""是什么 有什么 有哪些 是多少 哪些 哪个 哪几个 哪几种 什么 分别 各自 一下 请问 请 帮忙
比较一下 对比一下 对比 比较 列出来 列一下 列出 分类 按 照 按照 开列 一览 总览 清单 全部 所有
两者 二者 这两个 这两项 这项 这个 这些 两个 两项 各个 每个 各 每项 以及 跟 和 与 或 及
分别有什么区别 有什么区别 有啥区别 有什么不同 区别 不同 在 方面 上 中 里 的 是 吗 么 呢 啊 有
没有 需不需要 无需 不需要 需要 不用 无 未列明 未列出 未列 未写 未注明 有无 有没有 有关 明确
列明 列出 标明 满足 具备 列了 这本 书中 原书 原文 本地 玩家手册 phb 2014版 2014 版 建卡 时
选取 选 择 选择 获取 获得 解锁 才 能 几个 多少 种 个 项 本书 规则书 说明 分为 写明 要 仅 只 查 分组 查查 是否 是不是 分别是 列有""".split()
FEAT_WORDS=COMMON+"""专长 先决条件 先决 前置条件 前置 前提条件 前提 门槛 条件 要求 什么属性 属性 熟练项 施法能力
力量 敏捷 体质 智力 感知 魅力 至少 几点 多少点 几级 等级 级 42 四十二 取得 本身 条目""".split()
CLASS_WORDS=COMMON+"""子职业 子职 亚职业 分支 学派 范型 结社 学院 领域 宗派 道途 起源 宗主 誓言
奥术传承 职业 职业等级 等级 几级 多少级 什么时候 何时 开始 进入 决定 确定 第 到 达到 级 学习 其
几时 最早 才能""".split()+list(FEATURES.values())
def _only_words(text,words):
    prefixes={0}
    for i in range(len(text)):
        if i in prefixes:
            prefixes.update(i+len(word) for word in words if text.startswith(word,i))
    return len(text) in prefixes


def _named(text,names):
    pattern=re.compile("|".join(map(re.escape,sorted(names,key=len,reverse=True))))
    matches=list(pattern.finditer(text))
    return list(dict.fromkeys(m[0] for m in matches)),pattern.sub("",text)


def _intent(question):
    if not isinstance(question,str) or len(question)>220:return None
    raw=unicodedata.normalize("NFKC",question).strip()
    if re.search(r"\bDMG\b|城主指南|玩家手册2024|2024版",raw,re.I):return None
    query=PUNCT.sub("",PREFIX.sub("",raw).lower())
    if not query:return None
    proficiency=re.fullmatch(r"("+"|".join(FEATURES)+r")(?:建卡时|一级时)?(?:的)?(?:(护甲|武器|工具|豁免)熟练项?(?:有哪些|是什么)|擅长哪些(护甲|武器|工具|豁免))",query)
    if proficiency:return "proficiency",[proficiency[1]],proficiency[2] or proficiency[3]
    skills=re.fullmatch(r"("+"|".join(FEATURES)+r")(?:的|建卡时的?)?(?:职业技能(?:能选几项|有哪些|怎么选|能选哪些)|能从哪些技能里选几个)",query)
    if skills:return "skills",[skills[1]],None
    wealth=re.fullmatch(r"("+"|".join(FEATURES)+r")(?:的|建卡时的?)?(?:起始财富|起始金币|初始金币)(?:怎么掷|怎么骰|是多少|有多少|怎么算)(?:呢)?",query)
    if wealth:return "wealth",[wealth[1]],None
    equipment=re.fullmatch(r"("+"|".join(FEATURES)+r")(?:的)?(?:起始装备|初始装备)(?:有哪些|有什么|怎么选|是什么)|("+"|".join(FEATURES)+r")(?:建卡时|开局)(?:能带什么装备|有哪些装备)",query)
    if equipment:return "equipment",[equipment[1] or equipment[2]],None
    if re.fullmatch(r"(?:我?(?:有了?|拥有))?演员(?:专长)?(?:模仿(?:别人|他人|目标|一个生物)(?:的)?(?:声音|嗓音|口吻)(?:之前)?(?:需要|至少要|要|得)听(?:对方)?多久|(?:需要|至少要|要|得)听(?:对方|目标)?(?:说话|发声)?多久才能模仿(?:对方|目标|他)?的?(?:声音|嗓音|口吻))",query):
        return "voice_listening",["演员"],None
    if "专长" in query:
        names,rest=_named(query,FEATS)
        if len(names)==2 and re.fullmatch(r"(?:比较|对比)?(?:一下)?(?:专长)?(?:和|与|跟)(?:这两个|这两项|两个|两项)?(?:专长)?(?:的)?(?:分别|各自)?(?:有什么效果|有哪些效果|有什么区别|效果有什么区别|效果)",rest):
            return "feat_effects",names,None
        if len(names)==1 and re.fullmatch(r"(?:专长的?|的专长)(?:(?:有哪些|有什么|有啥|有什么样的)|(?:[一二三四五六七八九十\d]+项|所有|具体|全部)?)(?:效果|增益|好处|作用)(?:分别)?(?:是什么|是哪些|有哪些|有什么|都是什么|吗|呢)?",rest):
            return "feat_effects",names,None
    # A residual verb, subject, or second question outside these grammars always
    # goes to the standard DM. A label such as 查规则 does not override that rule.
    if re.search(THRESHOLD,query):
        names,rest=_named(query,FEATS)
        if not _only_words(rest,FEAT_WORDS) or not names and "专长" not in query:return None
        if re.search(r"(?:^|[，,。；;])\s*(?:请)?(?:选取|选择|选|获得|学习).{0,16}(?:[，,。；;]|$)",PREFIX.sub("",raw)) and not re.search(r"(?:需|要|才|有什么|哪些).{0,15}(?:条件|门槛|要求)",query):return None
        bulk=bool(re.search(r"哪|全部|所有|每项|清单|一览|总览|列|42|四十二|分组",query))
        if not names and not bulk:return None
        if not names and re.search(r"等级|属性|力量|敏捷|体质|智力|感知|魅力|施法能力|熟练项",rest):return None
        negative=bool(re.search(r"没有|未(?:列|写|注明)|不需要|不用|无需|无(?:先决|前提|前置|门槛|条件|要求)",query))
        both=bool(re.search(r"(?:和|与|以及)(?:没有|无|未列)|有无|有没有",query))
        gated=bool(re.search(r"(?:专长有|有(?:先决|前提|前置|条件|要求|门槛)|列有|需要具备)",query))
        all_rows=both or not (negative or gated) and re.search(r"全部|所有|每项|42|四十二|一览|清单|总览",query)
        group="all" if all_rows else "absent" if negative else "required"
        return "feats",names,group
    if re.search(LEVEL,query):
        subs={sub:job for job,(_,items) in SUBCLASS.items() for sub in items.split()}
        names,rest=_named(query,{*FEATURES,*subs})
        if not _only_words(rest,CLASS_WORDS):return None
        if not any(n in subs for n in names) and not re.search(SUB_TERMS,query):return None
        if not names and not re.search(r"各职业|所有职业|全部职业|哪些职业|每个职业",query):return None
        return "classes",names,None
    return None


def matches(question):
    return _intent(question) is not None


@lru_cache(maxsize=2)
def _feats(signature):
    index=handbook._feat_index(signature)
    rows={}
    for name in FEATS:
        record=library.read(index[name])
        lines=record["text"].splitlines()
        if record["kind"]!="phb":
            text=next((line for line in lines if line.startswith("先决条件")),next(line for line in lines if line.strip()))
            threshold=re.match(r"先决条件\s*[：:]\s*(.+)",text)
            rows[name]=(threshold[1] if threshold else None,record["start"],{"id":record["id"],"title":record["title"],"quote":text})
            continue
        i=next(j for j,line in enumerate(lines) if line.startswith(name+" "))
        first=lines[i+1]
        threshold=re.match(r"先决条件\s*[：:]\s*(.+)",first)
        quote=first if threshold else lines[i]+"\n"+first
        rows[name]=(threshold[1] if threshold else None,record["start"],{"id":record["id"],"title":record["title"],"quote":quote})
    return rows


@lru_cache(maxsize=24)
def _class_fact(signature,job):
    feature=FEATURES[job];rows=library.class_rows(job)
    level=next(i for i,line in enumerate(rows,1) if feature in line)
    if level!=SUBCLASS[job][0]:raise ValueError(f"{job}在本地职业表与建卡选项中的首选等级不一致")
    from books import supplements
    if sid:=supplements.SOURCES.get(("class_feature",feature)):
        hit=library.read(sid)
        return level,hit["start"],{"id":sid,"title":hit["title"],"quote":hit["text"].splitlines()[0]}
    for hit in library.lookup(job+"职业表",["phb"],6):
        if hit["title"].replace("游荡着","游荡者").endswith(job+"职业表"):
            line=next((s for s in hit["text"].splitlines() if re.match(rf"^{level}(?:st|nd|rd|th)\s",s) and feature in s),None)
            if line:return level,hit["start"],{"id":hit["id"],"title":hit["title"],"quote":line}
    raise ValueError(f"无法定位{job}职业表中的选择行")


def _class_slot_answer(question):
    jobs=r"法师|牧师|术士|德鲁伊|吟游诗人|圣武士|游侠|邪术师|奥法骑士|诡术师"
    match=re.fullmatch(r"(?:请问|查规则[：:]\s*)?(?:我的)?(?:("+jobs+r")(?:在)?\s*(\d{1,2})\s*级(?:时)?|(\d{1,2})\s*级(?:的)?("+jobs+r"))"
                       r"(?:最高)?(?:能|可以)(?:使用|施放|施展)几环法术[？?]?",question.strip())
    if not match:return
    job,level=match[1] or match[4],int(match[2] or match[3])
    if not 1<=level<=20:return
    library.prepare()
    subclass_tables={"奥法骑士":("战士","phb:r75-1084"),"诡术师":("游荡者","phb:r98-1052")}
    if job in subclass_tables:
        owner,sid=subclass_tables[job]
        if level<3:
            unlock,_,ref=_class_fact(library._ready,owner)
            return f"{owner}在 {unlock} 级才能选择{job}。{level} 级时尚未获得该子职的法术位[1]。",[ref]
        table=library.read(sid)
    else:
        _,_,ref=_class_fact(library._ready,job)
        table=library.read(ref["id"])
    def printed_row(lv):
        # PDF line wrapping can occur inside a feature name, before the slot columns.
        span=re.search(rf"(?ms)^{lv}(?:st|nd|rd|th)\b.*?(?=^\d+(?:st|nd|rd|th)\b|\Z)",table["text"])
        if not span:return None
        tail=(r"\d+\s+\d+\s+环\s+(?:\d+|—)" if job=="邪术师" else
              r"(?:[1-9－—][ \t]+){"+str(width-1)+r"}[1-9－—]")
        end=re.search(r"(?m)(?<!\S)"+tail+r"[ \t]*$",span[0])
        return span[0][:end.end()].strip() if end else None
    width=4 if job in subclass_tables else 5 if job in ("圣武士","游侠") else 9
    row=printed_row(level)
    if not row:return
    proof={"id":table["id"],"title":table["title"],"quote":row}
    if job=="邪术师":
        count,rank=row.split()[-4:-2]
        answer=f"{level} 级邪术师有 {count} 个 {rank} 环契约法术位[1]。"
        for lv in range(level,10,-1):
            previous=printed_row(lv)
            arcanum=re.search(r"玄奥秘法（(\d+)\s*环）",previous or "")
            if arcanum:
                ref=1 if lv==level else 2
                return answer+f"玄奥秘法另可施放最高 {arcanum[1]} 环的所选法术[{ref}]。",[proof]+([] if ref==1 else [{**proof,"quote":previous}])
        return answer,[proof]
    slots=row.split()[-width:]
    highest=max((i for i,n in enumerate(slots,1) if n.isdigit()),default=0)
    if not highest:return f"按{job}职业表，{level} 级{job}尚无法术位[1]。",[proof]
    return f"按{job}职业表，{level} 级{job}最高有 {highest} 环法术位，共 {slots[highest-1]} 个[1]。",[proof]


def _feat_effect(name,sig,topic):
    record=library.read(handbook._feat_index(sig)[name])
    source_lines=record["text"].splitlines()
    if source_lines and source_lines[-1].strip()==str(record["end"]):
        source_lines.pop()
    if record["kind"]!="phb":
        body="\n".join(source_lines[1:]).strip()
        return name+"（《"+library.LABELS[record["kind"]]+"》）\n"+body,[{"id":record["id"],"title":record["title"],"quote":body}]
    heading=next(i for i,line in enumerate(source_lines) if line.startswith(name+" "))
    body="\n".join(source_lines[heading+1:]).strip()
    if not body:return None
    if topic=="voice_listening":
        passage=next((s for s in body.split("•") if "至少 1 分钟" in s),None)
        if not passage:return None
        return "".join(passage.splitlines()).strip()+"（《玩家手册》第 "+str(record["start"])+" 页）",[{"id":record["id"],"title":record["title"],"quote":passage.strip()}]
    # Preserve the original text in the receipt; join only typesetting wraps for display.
    blocks=re.split(r"\n(?=•)|\n\s*\n",body)
    display=[]
    for block in blocks:
        if block.startswith("先决条件") and "\n" in block:
            requirement,block=block.split("\n",1)
            display.append(requirement)
        line="".join(part.strip() for part in block.splitlines()).strip()
        if line:display.append(line.replace("•","• ",1) if line.startswith("•") and not line.startswith("• ") else line)
    reference={"id":record["id"],"title":record["title"],"quote":body}
    return f"{name}（《玩家手册》第 {record['start']} 页）\n"+"\n".join(display),[reference]


def answer(question):
    if isinstance(question,str) and "动作如潮" in question:
        q=unicodedata.normalize("NFKC",question).strip()
        query=re.fullmatch(r"(?:查规则\s*:\s*|请问)?(?:战士(?:几级|多少级)(?:获得|学会|解锁)动作如潮|(?:战士的)?动作如潮(?:几级获得|几级解锁|怎么恢复|如何恢复|短休能恢复吗))(?:[?,。]\s*(?:短休|长休)(?:能|可以)?恢复吗)?[?。]?",q)
        if query:
            hit=library.read("phb:r72-708")
            if hit:
                body=hit["text"].split("\n",2)[-1].strip()
                return "动作如潮（《玩家手册》第 72 页）\n"+body.replace("\n",""),[{"id":hit["id"],"title":hit["title"],"quote":body}]
    if isinstance(question,str) and (slots:=_class_slot_answer(question)):return slots
    intent=_intent(question)
    if not intent:return None
    topic,names,group=intent
    library.prepare();sig=library._ready
    evidence=[];lines=[]
    from books import supplements
    if topic in {"skills","proficiency","equipment","wealth"} and (sid:=supplements.SOURCES.get(("class_basics",names[0]))):
        hit=library.read(sid)
        label={"skills":"技能","proficiency":group,"equipment":"起始装备","wealth":"起始装备"}[topic]
        quote=next(line for line in hit["text"].splitlines() if line.startswith(label+"："))
        return names[0]+" · "+quote,[{"id":sid,"title":hit["title"],"quote":quote}]
    if topic in ("skills","proficiency"):
        from dm.player_catalog import CLASS_PROFICIENCY_REFS
        job=names[0]
        hit=library.read(CLASS_PROFICIENCY_REFS[job])
        label="技能" if topic=="skills" else group
        quote=re.search(r"^"+label+r"：[^\n]*(?:\n(?![^\n：]+：|\d+$)[^\n]+)*",hit["text"],re.M)[0]
        line=quote.replace("\n","")
        if topic=="skills":line=line.replace("杂技","体操").replace("说服","游说")
        return f"{job}的职业{line}（《玩家手册》第 {hit['start']} 页）",[{"id":hit["id"],"title":hit["title"],"quote":quote}]
    if topic=="wealth":
        from engine.rules_build import wealth_rule
        job=names[0]
        count,multiplier,row=wealth_rule(job)
        hit=library.read("phb:r143-259")
        quote=hit["text"].split("创建角色时",1)[1].split("物品。",1)[0]
        evidence=[row,{"id":hit["id"],"title":hit["title"],"quote":"创建角色时"+quote+"物品。"}]
        formula=row["quote"].split()[1]
        return (f"{job}的起始财富掷 {formula}，结果为 {count*multiplier} 至 {4*count*multiplier} 金币。"
                "选择这笔钱，就用它自行购买装备，替代职业和背景提供的起始装备（《玩家手册》第 143 页）。"),evidence
    if topic=="equipment":
        from dm.player_catalog import STARTING_EQUIPMENT_REFS
        job=names[0]
        hit=library.read(STARTING_EQUIPMENT_REFS[job])
        body=hit["text"].split("\n",2)[-1].strip()
        display=re.sub(r"\n\d+\s*$","",body)
        return f"{job}的职业起始装备（《玩家手册》第 {hit['start']} 页）\n"+display,[{"id":hit["id"],"title":hit["title"],"quote":body}]
    if topic in ("feat_effects","voice_listening"):
        for name in names:
            entry=_feat_effect(name,sig,topic)
            if not entry:return None
            display,refs=entry
            lines.append(display)
            evidence.extend(refs)
        return "\n\n".join(lines),evidence
    if topic=="feats":
        facts=_feats(sig)
        selected=names or [n for n,(req,_,_) in facts.items() if facts[n][2]["id"].startswith("phb:") and (group=="all" or (req is not None)==(group=="required"))]
        for n in selected:
            req,page,ref=facts[n]
            lines.append(f"- {n}，{req or '该条目未列先决条件'}（《玩家手册》第 {page} 页）。")
            evidence.append(dict(ref))
        if not names:
            title={"required":"条目明确列有先决条件","absent":"条目未列先决条件","all":"已核对先决条件"}[group]
            lines.insert(0,f"《玩家手册》中{title}的专长共 {len(selected)} 项。\n")
    else:
        subs={sub:job for job,(_,items) in SUBCLASS.items() for sub in items.split()}
        for name in names or FEATURES:
            job=subs.get(name,name);lv,page,ref=_class_fact(sig,job)
            choice=name if name in subs else "子职业"
            location=ref["title"] if ref["id"].startswith("tce:") else f"《玩家手册》第 {page} 页职业表"
            lines.append(f"- {job}在本职业第 {lv} 级可选择{choice}（{location}）。")
            if ref not in evidence:evidence.append(dict(ref))
            if name in subs:
                candidates=library.lookup(name,["phb"],5)
                hit=next((h for h in candidates if h["title"].rsplit(" · ",1)[-1].startswith(name)),None)
                if hit:
                    title=next((s for s in hit["text"].splitlines() if s.startswith(name)),"")
                    if title:evidence.append({"id":hit["id"],"title":hit["title"],"quote":title})
    return "\n".join(lines),evidence
