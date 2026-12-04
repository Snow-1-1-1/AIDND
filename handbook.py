"""Read-only, evidence-first handbook consultation and rule selection."""
import re
import unicodedata
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
import sqlite3
from contextlib import closing

import deepseek
import rules_inspiration
import handbook_equipment
import library
import page_search
import page_overview
import book_tables
import source_context
import handbook_titles

PUBLIC_BOOKS = ("phb", "dmg", "monster")


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def lookup(query, kinds, limit):
    return getattr(library, "lookup", library.search)(query,kinds=kinds,limit=limit)


def focus(hit, query, cap=2000):
    """Present relevant windows of long sections; keep coordinates in the original."""
    body = hit["text"]
    if len(body)<=cap:
        return hit
    words = set(library._terms(query))
    chunks = [(i,body[i:i+650]) for i in range(0,len(body),550)]
    ranked = sorted(chunks,key=lambda c:sum(k in c[1].casefold() for k in words),reverse=True)
    pieces = sorted(dict([chunks[0],*ranked[:max(1,cap//650-1)]]).items())
    return {**hit,"text":"\n[…]\n".join(v for _,v in pieces)}


def consultation(text):
    if page_overview.request(text):return True
    if handbook_titles.standalone_reading(text) or handbook_titles.contents_request(text):return True
    if text.startswith(("查规则","查手册","规则咨询","查条文","查看原文","只看原文","打开原文")):
        return True
    if re.search(r"(然后|随后|再帮我|接着我|并帮我|帮我选|给我选|帮我建|我要用|我决定|我问他|我问她|我试)",text):
        return False
    if ("仪式" in text and re.fullmatch(r"[^。！？?]*(?:要多久|需要多久|要多长时间|需要多长时间|要几分钟)[呢啊]?[？?。]?",text.strip())):
        return True
    return bool(re.search(r"(规则书|手册|专长|子职|种族|职业|戏法|法术|熟练|豁免|法术位|AC|施法|伤害骰|先攻|夹击|短休|长休|兼职|多职业|护甲等级|装备|射程|属性值|突袭|攻击检定)",text,re.I)
                and re.search(r"是什么|有什么|哪些|怎么|多少|几级|多久|介绍|请解释|区别|条件|能否|能不能|吗[？?]?$|[？?]$",text))


def explicit_action(text):
    from oath_atonement import action_request
    from rules_dancing_lights import declared
    if declared(text):return True
    if action_request(text):return True
    action_text=re.sub(r"^我(?:只)?用[^。！？?\n]+[。；;]\s*(?=我(?:以|用)仪式(?:施放|施展))","",text.strip())
    first=re.split(r"([。！？!?])",action_text,1)
    declaration=first[0]
    if "仪式" in declaration and re.search(r"念完|施放|施展",declaration):
        if (re.search(r"如果|假如|要是|能否|能不能|可以|是否|没有|不打算|并未|先不|不想|会不会|吗",declaration)
                or re.search(r"(?:多久|多长时间|几分钟)[呢啊]?$",declaration)
                or len(first)>1 and first[1] in "?？"):
            return False
        if declaration.startswith("我") and re.search(r"(?:念完[^，,]{0,20}仪式|以仪式(?:施放|施展)|用仪式(?:施放|施展))",declaration):
            return True
    return bool(re.search(r"立即建卡|为(?:主角|同伴|我)建卡|帮我建|我授权|我决定|我要(?:购买|买|升级|施放|施展|装备|攻击)|我(?:施放|举起|攻击)|直接(?:付款|结账|升级)",text))

@lru_cache(maxsize=2)
def _spell_index(signature):
    from rules_catalog import SPELL_NAMES, spell_details
    entries={}
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT id,name,start FROM records WHERE kind='phb' AND start BETWEEN 211 AND 289 AND instr(substr(text,1,260),'施法时间')>0 ORDER BY rowid").fetchall()
    details=spell_details()
    for source,title,page in rows:
        chinese,sep,rest=re.match(r"^([^A-Za-z]*)([A-Za-z]?)(.*)$",title).groups()
        chinese=chinese.strip().replace("／","/")
        if chinese in details and details[chinese]["page"]==page:
            entries[chinese]=source
            english=re.split(r"[\d\u3400-\u9fff（(]",sep+rest)[0].strip().casefold()
            if english:entries[english]=source
    for alias,canonical in SPELL_NAMES.items():
        if canonical in entries:entries[alias]=entries[canonical]
    return entries


def spell_mentions(text):
    library.prepare()
    normalized=text.casefold().replace("／","/")
    spans=[]
    for name,source in _spell_index(library._ready).items():
        if name not in normalized:continue
        pattern=r"(?<![a-z])"+re.escape(name)+r"(?![a-z])" if name.isascii() else re.escape(name)
        spans.extend((m.start(),m.end(),source) for m in re.finditer(pattern,normalized))
    return [(a,b,s) for a,b,s in sorted(set(spans))
            if not any(x<=a and y>=b and y-x>b-a for x,y,_ in spans)]


def spell_references(text, limit=5):
    sources=dict.fromkeys(s for _,_,s in spell_mentions(text))
    return [h for sid in list(sources)[:limit] if (h:=library.read(sid))]


@lru_cache(maxsize=2)
def _feat_index(signature):
    import rules_build
    result={}
    with closing(sqlite3.connect(library.DB)) as db:
        rows=db.execute("SELECT id,name FROM records WHERE kind='phb' AND start BETWEEN 165 AND 170").fetchall()
    for sid,title in rows:
        name=re.split(r"[a-z]",title,flags=re.I)[0].strip()
        if name in rules_build.FEATS:result[name]=sid
    return result


def feat_references(text,owned=()):
    library.prepare()
    return [library.read(sid) for name,sid in _feat_index(library._ready).items()
            if name in text and ("专长" in text or name in owned or text.strip()==name)]


def requested_books(question):
    found=tuple(k for k in PUBLIC_BOOKS if library.LABELS[k] in question or re.search(r"(?<![a-z])"+k+r"(?![a-z])",question,re.I))
    return found or PUBLIC_BOOKS


def query_hits(question, extra=()):
    if page_overview.markdown_page(question,standalone=False):return []
    import spell_options
    cleaned = re.sub(r"^(查规则|查手册|查条文|规则咨询)[：:\s]*","",question)
    books=requested_books(question)
    named=handbook_titles.groups(question,books)
    if named and not extra and handbook_titles.heading_only(question):
        return handbook_titles.readings(named,limit=15)
    combined={}
    if "phb" in books and not re.search(r"第\s*\d+\s*页",cleaned):
        combined.update((h["id"],h) for h in spell_options.references(cleaned))
        for start,_,sid in spell_mentions(cleaned):
            if re.search(r"(?:施展|施放|吟唱|释放)(?:了)?\s*[《「“]?$",cleaned[:start]):
                combined[sid]=library.read(sid)
    combined.update((h["id"],h) for h in handbook_titles.readings(named))
    if not re.search(r"第\s*\d+\s*页",question):
        if rules_inspiration.holding_question(cleaned):
            combined.update((h["id"],h) for h in rules_inspiration.holding_sources() if h["kind"] in books)
        if "dmg" in books:
            import dmg_facts
            combined.update((h["id"],h) for h in dmg_facts.references(cleaned) if h["kind"] in books)
        if "phb" in books:
            if re.search(r"几环|最高环阶|法术位",cleaned) and re.search(r"[0-9一二三四五六七八九十]+\s*级",cleaned):
                from rules_catalog import CLASS
                for job in CLASS:
                    if job in cleaned:
                        table=next((h for h in lookup(job+"职业表",["phb"],4)
                                    if h["title"].replace("游荡着","游荡者").endswith(job+"职业表")),None)
                        if table:combined.setdefault(table["id"],table)
            import ability_sources
            combined.update((h["id"],h) for h in handbook_equipment.references(cleaned))
            for ref in ability_sources.anticipated(cleaned):
                if hit:=library.read(ref):combined[ref]=hit
            combined.update((h["id"],h) for h in feat_references(cleaned))
        combined.update((h["id"],h) for h in page_search.procedures(cleaned,books))
        combined.update((h["id"],h) for h in book_tables.table_evidence(cleaned) if h["kind"] in books)
        for h in source_context.supplement(cleaned,list(combined.values())):
            if h["kind"] in books:combined.setdefault(h["id"],h)
        if "phb" in books:
            combined.update((h["id"],h) for h in spell_references(cleaned))
    for q in [*extra,cleaned]:
        for hit in lookup(q,books,5):
            combined.setdefault(hit["id"],hit)
            fig=hit.get("figure")
            if fig:
                record=library.read(fig["id"])
                if record:combined.setdefault(record["id"],record)
    return list(combined.values())[:15]


def proof(raw, hits):
    by_id = {h["id"]:h for h in hits}
    result=[]
    if not isinstance(raw,list):
        raise ValueError("需要逐条证据")
    for p in raw:
        if not isinstance(p,dict):
            raise ValueError("证据格式异常")
        h=by_id.get(p.get("id"))
        quote=p.get("quote")
        if not h or not isinstance(quote,str) or len(normalize(quote))<3:
            raise ValueError("引用未逐字匹配本次检索的原文")
        if quote.strip() not in h["text"]:
            # Recover PDF layout differences while preserving continuous source text.
            src=h["text"];candidate=normalize(quote)
            mapping=[];chars=[]
            for i,ch in enumerate(src):
                for n in normalize(ch):
                    chars.append(n);mapping.append(i)
            start="".join(chars).find(candidate)
            if start>=0:
                quote=src[mapping[start]:mapping[start+len(candidate)-1]+1]
                result.append({"id":h["id"],"title":h["title"],"quote":quote})
                continue
            raise ValueError(f"引文必须逐字连续匹配标出的原文。请核对 {h['id']} 中的「{quote[:100]}」，从该条目复制直接支持裁定的短句。")
        result.append({"id":h["id"],"title":h["title"],"quote":quote.strip()})
    return result


def original_passages(question, notice="", *, named=None):
    selected=handbook_titles.groups(question,requested_books(question)) if named is None else named
    if selected and (choice:=handbook_titles.clarify(selected)):return choice
    if (named is None and not selected and set(requested_books(question))&{'phb','dmg'} and
            handbook_titles.quoted_subjects(question) and handbook_titles.raw_request(question)):
        labels='、'.join(handbook_titles.quoted_subjects(question))
        return f'所指书中的具名条目未匹配到“{labels}”。可以给我物理页码、章节名或另一个标题写法。',[]
    refs=[]
    snippets=[]
    for h in (handbook_titles.readings(selected) if selected else query_hits(question)[:3]):
        window=focus(h,question,1100)["text"]
        lines=[line for line in window.splitlines() if line.strip() and not line.startswith(("〔PDF p","[…]"))]
        if not lines:continue
        body="\n".join(lines)[:350].strip()
        if not body:continue
        # Keep the exact displayed passage so an excerpt can be opened and
        # checked even while the provider is unavailable.
        quote=next((line for line in lines if len(line.strip())>=8),lines[0])
        if selected and len(lines)>1:
            real=h["text"]
            start=real.find(lines[1],real.find(lines[0])+len(lines[0]))
            if start>=0:
                end=real.find("。",start)
                quote=real[start:min(start+180,end+1 if end>=start else start+140)].strip()
        refs.append({"id":h["id"],"title":h["title"],"quote":quote})
        snippets.append(f"{h['title']} [{len(refs)}]\n{body}")
    heading=notice+"\n\n" if notice else ""
    return heading+("本地检索到以下原书片段。\n\n"+"\n\n".join(snippets) if snippets else "请输入更具体的书名、页码或条目名称来定位原文。"),refs


def named_reading(question,recent=()):
    """Explicit requests for public reading and replies to a confirmed library menu."""
    wealth=re.fullmatch(r"(?:请问|请查一下)?([\u4e00-\u9fff]{2,5}?)(?:的)?(?:起始财富|起始资金|起始金币)(?:是多少|有多少|怎么算|怎么掷|范围是多少)[？?。]?",question.strip())
    if wealth:
        from rules_catalog import CLASS
        from rules_build import wealth_rule
        job=wealth[1]
        if job in CLASS:
            count,multiplier,source=wealth_rule(job)
            formula=f"{count}d4"+(f" × {multiplier}" if multiplier!=1 else "")
            return f"{job}选择职业起始财富时掷 {formula}，可得 {count*multiplier} 至 {4*count*multiplier} 金币。",[source]
    appendix=re.fullmatch(r"(?:请)?(?:查看|打开|读一下|查)(?:《?凡戴尔的失落矿坑》?|战役|模组)?附录[AaＡ]?\s*(?:里|中|的|[：: ])*[《「“]?([^《》「」“”，。！？?]{1,65}?)[》」”]?(?:的)?(?:原文|条目)?[。？?]?",question.strip())
    if appendix:
        name=appendix[1].strip()
        for hit in library.lookup(name,["campaign"],4):
            if not library.adventure_item_entry(hit):continue
            title=hit["text"].splitlines()[0].removeprefix("#### ")
            names=re.fullmatch(r"(.+?)\s+((?:\+1 )?[A-Za-z].*)",title)
            if names and any(library.book_index.compact(name)==library.book_index.compact(n) for n in names.groups()):
                quote=next((line for line in hit["text"].splitlines()[1:] if line.strip()),title)
                return hit["text"],[{"id":hit["id"],"title":hit["title"],"quote":quote}]
        return f"魔法物品附录中没有找到名为“{name}”的条目。",[]
    if choice:=handbook_titles.followup(question,recent):return choice
    if handbook_titles.contents_request(question):
        library.prepare()
        pages=handbook_titles.contents_pages(str(library.DB),library._ready)
        headings=[];refs=[]
        for book in requested_books(question):
            if book not in pages:continue
            h=library.read(f'{book}:p{pages[book]}');headings.append(f'《{library.LABELS[book]}》目录 · PDF 第 {pages[book]} 页\n'+h['text'])
            refs.append({'id':h['id'],'title':h['title'],'quote':h['text'].splitlines()[0]})
        if refs:return '\n\n'.join(headings),refs
    if not handbook_titles.standalone_reading(question):return None
    if page_overview.markdown_page(question,standalone=False):return None
    return original_passages(question)


def staff_rules(question):
    match=re.fullmatch(r"(?:查规则[：: ]*)?(蜘蛛法杖|防护法杖|魔法飞弹魔杖)(?:的)?(能施放哪些法术|可以施放哪些法术|有哪些法术|有几次充能|充能上限是多少|什么时候恢复充能|怎么恢复充能|用完充能会怎样)[？?。]?",question.strip())
    if not match:return
    item,topic=match.groups()
    hits=library.lookup(item,["campaign"],1)
    if not hits or not library.adventure_item_entry(hits[0]):return
    hit=hits[0]
    recovery=any(word in topic for word in ("恢复","用完"))
    quote=next((line for line in hit["text"].splitlines() if "充能" in line and
                (("黎明" in line or "黄昏" in line) if recovery else "持" in line and "法术" in line or "手持法杖" in line)),None)
    if quote:return quote+" [1]",[{"id":hit["id"],"title":hit["title"],"quote":quote}]


def local_facts(question,state=None):
    blades=re.fullmatch(r"(?:查规则[：:]\s*)?(剑刃防护|剑刃护壁)(?:与|和|跟)(剑刃防护|剑刃护壁)(?:有什么区别|有何区别|的区别|有什么不同)[？?。]?",question.strip())
    if blades and blades[1]!=blades[2]:
        ward=library.read("phb:r218-1817")
        barrier=library.read("phb:r218-1505")
        if ward and barrier:
            reply=("剑刃防护是对自己施放的戏法。直到你的下一回合结束，你对武器攻击造成的钝击、穿刺和挥砍伤害具有抗性。[1]\n\n"
                   "剑刃护壁是六环法术，在 90 尺内立起刃墙，专注至多 10 分钟。墙后有四分之三掩护，墙内是困难地形。"
                   "生物在一个回合内首次进入墙体，或在墙体内开始自己的回合，须作敏捷豁免；失败受 6d10 挥砍伤害，成功减半。[2]")
            return reply,[{"id":hit["id"],"title":hit["title"],"quote":hit["text"].split("\n",2)[2].removesuffix("\n218")} for hit in (ward,barrier)]
    targets=re.fullmatch(r"(?:查规则[：:]\s*)?动物形态(?:能对自己施放吗|能把自己变成野兽吗|需要目标自愿吗|能对不愿意的目标施放吗|能同时影响多少(?:人|个目标)|能让不同目标变成不同野兽吗)[？?。]?",question.strip())
    if targets:
        spell=library.read("phb:r212-1205")
        if spell:
            start=spell["text"].index("施法距离：")
            end=spell["text"].index("而目标的游戏资料",start)
            reply="动物形态可以指定距施法者 30 尺内任意数量的其他自愿生物，施法者本人和不愿意的生物都不符合目标条件。你可以为每个目标分别选择不同的合法野兽形态。"
            return reply,[{"id":spell["id"],"title":spell["title"],"quote":spell["text"][start:end]}]
    shape=re.fullmatch(r"(?:用)?动物形态(?:能|可以|能不能)(?:把目标|把同伴|让同伴)?变成([一-鿿]{1,16}?)(?:吗|么)?[？?。]?",question.strip())
    if shape:
        from fractions import Fraction
        import rules_forms
        block=rules_forms.block(shape[1])
        spell=library.read("phb:r212-1205")
        if block and spell:
            creature,ref,header,cr,body=block
            traits=re.match(r"(超巨型|巨型|大型|中型|小型|微型)\s+([^\s，,（(]+)",header)
            if traits:
                allowed=traits[2]=="野兽" and traits[1] not in ("巨型","超巨型") and Fraction(cr)<=4
                quote=spell["text"].split("你施法",1)[1].split("你可以",1)[0]
                stat=library.read(ref)
                cr_line=next(line for line in body.splitlines() if "**CR**" in line)
                reply=f"{creature['name']}是{traits[1]}{traits[2]}，挑战等级 {cr} [2]。动物形态要求大型或更小的野兽，挑战等级至多 4 [1]。这个形态"+("符合" if allowed else "不符合")+"条件。"
                return reply,[{"id":spell["id"],"title":spell["title"],"quote":"你施法"+quote},
                              {"id":ref,"title":stat["title"],"quote":body[body.index(header):body.index(cr_line)+len(cr_line)]}]
    late=re.fullmatch(r"(?:查规则[：:]\s*)?(?:如果)?动物信使(?:术)?(?:如果|要是)?(?:在)?(?:法术)?(?:到期时|持续时间内|结束时)(?:还)?(?:没|没有|未能)(?:赶到|到达|抵达)(?:目的地)?[，,]?(?:会怎样|会怎么样|怎么办|消息会怎样|信使会回来吗)[？?。]?",question.strip())
    if late:
        hit=library.read("phb:r212-736")
        if hit:
            clause=re.search(r"如果法术持续.*?施法的地点。",hit["text"],re.S)
            if clause:
                return "如果法术到期时信使仍未抵达目的地，消息就会遗失。野兽会自行寻找返回施法地点的路。",[{"id":hit["id"],"title":hit["title"],"quote":clause[0]}]
    destination=re.fullmatch(r"(?:查规则[：:]\s*)?(?:我(?:能|可以)用)?动物信使(?:术)?(?:能|可以|能不能)?(?:把信|把消息)?(?:送信到|送到|去)(?:一个)?我(?:从未|从没|没|没有)去过的(?:地方|地点)(?:送信)?(?:吗|么)?[？?。]?",question.strip())
    if destination:
        hit=library.read("phb:r212-736")
        if hit:
            start=hit["text"].index("再选择一个")
            end=hit["text"].index("最后再说",start)
            quote=hit["text"][start:end].strip()
            return "目的地必须是施法者曾经造访过的地点。你还需要描述收信人的特征，让信使在那里找到符合描述的人。",[{"id":hit["id"],"title":hit["title"],"quote":quote}]
    messenger=re.fullmatch(r"(?:查规则[：:]\s*)?(?:用)?(?:([2-9二三四五六七八九两])环(?:法术位)?(?:施放|施展)?的?)?动物信使(?:术)?(?:能走多远|能飞多远|能送多远|能持续多久|的持续时间是多久)[？?。]?",question.strip())
    if messenger:
        rank=messenger[1] or "2"
        rank=int(rank) if rank.isdigit() else "一二三四五六七八九".index(rank.replace("两","二"))+1
        hit=library.read("phb:r212-736")
        if hit:
            days=1+2*(rank-2)
            reply=f"{rank} 环动物信使持续 {days*24} 小时。按手册每 24 小时的行程推算，飞行信使全程可行 {days*50} 里，非飞行信使可行 {days*25} 里。"
            return reply,[{"id":hit["id"],"title":hit["title"],"quote":hit["text"].partition("持续时间：")[2].strip()}]
    if state:
        combined=re.fullmatch(r"((?:我|主角|同伴)的(蜘蛛法杖|防护法杖|魔法飞弹魔杖)(?:现在|目前)?(?:还剩|剩余|还有)(?:多少|几)(?:次|点|个|发)?充能)[，,？?。]\s*(?:它)?((?:什么时候|怎么)恢复(?:充能)?|用完(?:充能)?会怎样)[？?。]?",question.strip())
        if combined:
            balance=sheet_answer(combined[1],state)
            topic="用完充能会怎样" if combined[3].startswith("用完") else combined[3].removesuffix("充能")+"充能"
            rule=staff_rules(combined[2]+topic)
            if balance and rule:return balance+"\n"+rule[0],rule[1]
    squeeze=re.fullmatch(
        r"(?:查规则[：:]\s*)?(?:如果|假如)?(?:我|生物)?挤(?:身)?(?:通过|穿过|过|进|入)"
        r"(?:一段|一条)?(?:狭窄|狭小)(?:的)?(?:空间|通道|走廊)(?:时)?[，,]?"
        r"(?:前进\s*([1-9]\d{0,3})\s*尺(?:需要|要|消耗)多少移动力|有什么(?:规则|限制|影响)|"
        r"(?:攻击检定|敏捷豁免)(?:会)?有劣势吗)[？?。]?",question.strip())
    if squeeze:
        src=library.read("phb:p192-s1:1")
        if src:
            reply="生物可以挤过比自身体型小一级的生物所占的空间。挤行时，每前进 1 尺要花 2 尺移动力；自身的攻击检定和敏捷豁免有劣势，其他生物对它的攻击检定有优势。"
            if squeeze[1]:
                feet=int(squeeze[1])
                reply+=f"仅计挤行，前进 {feet} 尺需要 {2*feet} 尺移动力。"
            return reply,[{"id":src["id"],"title":src["title"],"quote":src["text"].split("\n",1)[-1].strip()}]
    if row:=book_tables.named_roll_answer(question):return row
    ritual=re.fullmatch(r"查规则[：:](主角|同伴)「([^」]+)」以仪式施放「([^」]+)」需要多久，有哪些条件[？?]",question.strip())
    if not ritual:
        ritual=re.fullmatch(r"(我|主角|同伴|队友)(?:「([^」]+)」)?(?:用|以)仪式(?:施放|施展)「?([\u3400-\u9fff]{2,16}?)」?(?:需要多久|要多久|需要多长时间|要几分钟)[呢啊]?[？?。]?",question.strip())
    if ritual and state:
        import player_catalog
        card=state["party"].get("hero" if ritual[1] in {"我","主角"} else "companion")
        if not card:return "这名队员还没有角色卡。",[]
        if ritual[2] and card["name"]!=ritual[2]:return "角色卡已变更，请从当前角色的法术清单重新查询。",[]
        spell=next((s for s in player_catalog.spellbook(card) if s["name"]==ritual[3]),None)
        if spell and "ritual_minutes" in spell:
            seconds=round(spell["ritual_minutes"]*60)
            elapsed=f"{seconds//60} 分钟"+(f" {seconds%60} 秒" if seconds%60 else "")
            reply=f"{card['name']}以仪式施放「{spell['name']}」需要 {elapsed}，不消耗法术位。法术成分为 {spell['components']}。施法期间每回合须使用动作并保持专注。"
            if card.get("concentration"):reply+=f"开始仪式会结束对「{card['concentration']}」的专注。"
            keys=[spell["source_id"],"phb:r201-1938","phb:r202-562"]
            if books:=spell.get("missing_ritual_books"):
                reply+="当前没有携带"+"和".join(books)+("，取回其中一本即可满足持书条件。" if len(books)>1 else "，须先取回才能通过这本书施展仪式。")
                keys.extend("phb:r114-1908" if book=="法术书" else "phb:r169-0" for book in books)
            for origin,reasons in spell.get("ritual_blockers",{}).items():
                if reasons!=["当前缺少法术书"]:
                    reply+=f"通过{origin}施展仪式时，"+"；".join(reasons)+"。"
            rows=[library.read(key) for key in keys]
            return reply,[{"id":h["id"],"title":h["title"],"quote":h["text"].split("\n",1)[-1][:320].strip()} for h in rows]
    if item:=staff_rules(question):return item
    import heritage_facts
    if heritage:=heritage_facts.answer(question,state):return heritage
    import maneuver_questions
    if maneuvers:=maneuver_questions.answer(question,state):return maneuvers
    import spell_facts
    import spell_options
    import build_facts
    import dmg_facts
    return rules_inspiration.holding_answer(question) or spell_facts.answer(question) or spell_options.answer(question) or build_facts.answer(question) or dmg_facts.answer(question) or handbook_equipment.answer(question)


def answer(question,state,prior,*,offline_excerpt=True):
    """Memoize only verified answers; character-specific or follow-up facts enter the key."""
    if reading:=page_overview.markdown_notice(question):return reading
    if handbook_titles.contents_request(question) and (toc:=named_reading(question)):return toc
    if handbook_titles.raw_request(question) or re.search(r"查看原文|只看原文|直接(?:给我|看)(?:书中)?原文|打开原文",question):
        return original_passages(question)
    if handbook_titles.heading_only(question):
        selected=handbook_titles.groups(question,requested_books(question))
        if selected:return original_passages(question,named=selected)
    physical=page_overview.answer(question,prior)
    if physical is not None:return physical
    direct=local_facts(question,state)
    if direct is not None:return direct
    personal=bool(re.search(r"我|队伍|同伴|他|她|我的|现在|本次|这次",question))
    fields=("name","class","class_levels","subclass","subclasses","level","race","abilities","feats","spells","prepared","hands","armor","skills","tools","choices","resources","slots","pact_slots","inventory","effects","conditions","ac","hp","max_hp","concentration","status","attuned","worn_magic","item_charges")
    party={}
    if personal:
        import rules_forms
        for k,c in state["party"].items():
            party[k]={a:c[a] for a in (*fields,"temp_hp","temp_hp_source","nutrition") if a in c}
            party[k].update(rules_forms.sheet(c))
    history=[] if question.startswith(("查规则","查手册","查条文")) and not re.search("刚才|上面|那[项个]|这[个项]|它|前面",question) else [m["text"][-400:] for m in prior[-2:]]
    books=library._files()
    refs=[(k,p.stat().st_mtime_ns,p.stat().st_size) for k,p in books.items()]
    import handbook_heading_evidence
    revision="verified-14" if rules_inspiration.holding_question(question) else "verified-11"
    if book_tables.rolled_face(book_tables.compact(question)) is not None:
        revision="dice-row-2"
    elif handbook_heading_evidence.requested(question):
        revision="printed-title-1"
    if handbook_titles.groups(question,requested_books(question)):revision+="-named-sections"
    key=hashlib.sha256(json.dumps(["quote-review-6",revision,refs,question,party,history,os.getenv("MODEX_REVIEWER_MODEL_ID")],sort_keys=True).encode()).hexdigest()
    path=Path(os.environ.get("AIDM_RULE_CACHE",library.DB.with_name("rule_answers.sqlite3")))
    with closing(sqlite3.connect(path,timeout=30)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS replies(signature TEXT PRIMARY KEY,data TEXT NOT NULL)")
        old=db.execute("SELECT data FROM replies WHERE signature=?",(key,)).fetchone()
        if old:return tuple(json.loads(old[0]))
    try:
        result=_answer(question,party,history)
    except deepseek.AccountError as exc:
        if not offline_excerpt:raise
        return original_passages(question,str(exc))
    if result[1]:
        with closing(sqlite3.connect(path,timeout=30)) as db, db:
            db.execute("INSERT OR REPLACE INTO replies VALUES(?,?)",(key,json.dumps(result,ensure_ascii=False)))
    return result


def _answer(question, party, history):
    import handbook_heading_evidence
    heading_rows=handbook_heading_evidence.evidence(question,requested_books(question))
    heading_context={"原页标题核对":heading_rows,"标题读法":"问独立标题数量时只计独立印刷行，正文提及保留用于读懂内容。版式有未确认项时勿报确定总数。"} if heading_rows else {}
    hits=query_hits(question)
    err=""
    holding="分开核对已有一份资源可在何时使用、新的一份能否叠加。上限与使用期限分别需要依据；检查是否实际写有到手立即使用或过期，还要核对角色卡如何记录及使用后何时移去。" if rules_inspiration.holding_question(question) else ""
    terms=[]
    for attempt in range(3):
        if attempt:
            extra=page_search.reading_list(question,hits,terms)
            if attempt==2:extra=page_search.navigate(question)+extra[:4]
            extra=[h for h in extra if h["kind"] in requested_books(question)]
            materials=[focus(h,question+" "+" ".join(terms),2500) for h in [*hits[:5],*extra]]
        else:
            materials=[focus(h,question) for h in hits]
        if heading_rows:
            present={h["id"] for h in materials}
            for group in heading_rows:
                for row in group["检索条目"]:
                    sid=row["条目ID"]
                    if row["版式判定"]=="独立印刷行" and sid not in present:
                        source=library.read(sid)
                        materials.append({**source,"text":source["text"][:350]})
                        present.add(sid)
        coordinates=book_tables.row_coordinates(question,materials)
        table_context={"所问骰面原表位置":coordinates,"骰表读法":"骰面落在印刷区间内。若描述第几行，按对应栏内数据行计数，表头不计。"} if coordinates else {}
        response=deepseek.ask("""你在回答桌外2014年规则问题。仅依据给出的本地资料和角色卡，逐个回答子问题。返回 JSON
{"answer":"简洁清楚的中文解说，陈述适用条件。每项事实句后标[1]等证据序号。","evidence":[{"id":"来源ID","quote":"支撑该句的连续原文，数值与限制必须都来自这里，可跨多项"}],"search":["需要补查的确切规则名"]}。
正文编号对应 evidence 数组的逐条引文顺序；同一来源的不同引文各有自己的序号。优先采用同名条文本体。只解答玩家实际问的事项；引用必要的条件即可，不扩展不相关的升环/职业细节。表格须核对行与列。默认、可选、当桌决定须区分。2014年条文优先。如果段落断在页末，找下一页。若内容不足，answer留空并给出1–4个检索词；不得以记忆补全。解说使用自己的话。纯咨询，不能改卡、掷骰或推进时间。""",
            {"问题":question,"相关角色":party,"上文":history,"资料":materials,"读法":source_context.question_advice(question,materials)+holding,"修正":err,**heading_context,**table_context},
             temperature=0.05,stage="查书答疑",max_tokens=2100)
        try:
            prose=response.get("answer","")
            if not isinstance(prose,str):raise ValueError("说明需要是文字")
            evidence=[]
            mapping={}
            for old,p in enumerate(response.get("evidence") or [],1):
                if not isinstance(p,dict) or not isinstance(p.get("quote"),str):continue
                portions=[s.strip() for s in re.split(r"(?:…+|\.{3,}|\[省略\])",p["quote"]) if s.strip()]
                indices=[]
                for portion in portions:
                    item=proof([{**p,"quote":portion}],materials)[0]
                    quotes=[item["quote"]]
                    if ":t-" in item["id"]:
                        table=library.read(item["id"])["text"]
                        if item["quote"] not in table:
                            quotes=[]
                            for line in item["quote"].splitlines():
                                if not line.strip():continue
                                if line not in table:raise ValueError("表格引文须对应原表中的实际行")
                                if quotes and quotes[-1]+"\n"+line in table:quotes[-1]+="\n"+line
                                else:quotes.append(line)
                    for quote in quotes:
                        entry={**item,"quote":quote}
                        if entry not in evidence:evidence.append(entry)
                        indices.append(evidence.index(entry)+1)
                mapping[old]=indices
            def renumber(m):
                cited=[int(value) for value in re.findall(r"\d+",m[1])]
                if not cited or any(not mapping.get(value) for value in cited):
                    raise ValueError("答文引用了没有对应原文的编号")
                ids=dict.fromkeys(i for value in cited for i in mapping[value])
                return "".join(f"[{i}]" for i in ids)
            prose=re.sub(r"[\[【]([\d\s,，、]+)[\]】]",renumber,prose)
            groups=re.findall(r"[\[【]([\d\s,，、]+)[\]】]",prose)
            numbers = {int(n) for group in groups for n in re.findall(r"\d+",group)}
            if not numbers and prose.strip() and len(evidence)==1:
                prose=prose.strip()+" [1]";numbers={1}
            if not evidence or not prose.strip() or not numbers or not numbers.issubset(set(range(1,len(evidence)+1))):
                raise ValueError("答案须带与证据一一对应的序号")
            if attempt<2 and re.search(r"截断|未能确认|未(?:给出|列出|找到|明确)|不足以|无法(?:确认|判断|确定|给出|直接|回答)|没有(?:给出|记载)|未提及|(?:现有|本地|当前|这些)?(?:资料|条文|原文).{0,18}(?:没有|缺少|缺乏|只说明|不足|未含|不含)",prose):
                raise ValueError("优先补查其他同名条目、上下页及原表以解答缺失的部分")
            passages={h["id"]:normalize(h["text"]) for h in materials}
            rules_inspiration.check_holding_answer(question,prose,evidence,materials)
            handbook_heading_evidence.check(prose,heading_rows)
            book_tables.check_row_ordinals(prose,evidence,coordinates)
            repeated={e["id"] for e in evidence if sum(other["id"]==e["id"] for other in evidence)>1}
            checked=[]
            for i,e in enumerate(evidence,1):
                body=passages[e["id"]];needle=normalize(e["quote"]);at=body.find(needle)
                checked.append({**e,"编号":i,"前后条文":body[max(0,at-150):at+len(needle)+150] if at>=0 and e["id"] not in repeated else ""})
            numbered_parts=[part for part in re.split(r"(?<=[。！？])|\n",prose) if re.search(r"\[\d+\]",part)]
            citation_task=({"逐句重编号":numbered_parts,"要求":"这些句子涉及同源多引文。逐句独立挑选真正支撑它的编号。ok为true时必须给出 aligned 数组，每项为对应句子的编号数组，包括本来正确的句子。"} if any(i not in numbers and e["id"] in repeated for i,e in enumerate(evidence,1)) else {})
            review_prompt="""检查中文2014年规则问答，每个事实和数字是否由该句方括号内编号的原文直接支撑，是否涵盖问题、限定条件。核对所有算式和快慢、前后等排序，包括补充说明。同一条目的不同引文各有编号，逐句只用所引编号的 quote 支持结论。前后条文仅用于发现断章取义。不能将相邻条目或表格行错认作证据。返回JSON {"ok":true}；若仅编号不符，可在成功结果中用 "citations":[{"text":"答文中逐字出现的整句含原编号","ids":[1,2]}] 校正；发现实质误读或遗漏则返回 {"ok":false,"issue":"具体错误","search":["需查的条目"]}。"""
            if citation_task:
                review_prompt='独立审查答文的事实、数字和限定条件。忽略原编号，逐个给“逐句重编号”中的句子挑选支撑它的 quote 编号。即使原编号有误，只要给出的引文足以回答，就返回 {"ok":true,"aligned":[[1,2],[3]]}，每句一个整数数组。若引文不足或答错，返回 {"ok":false,"issue":"具体缺漏"}。'
            verdict=deepseek.ask(review_prompt,
                {"问题":question,"解释":prose,"原文":checked,**citation_task,**heading_context,**table_context,**({"核对语义":holding} if holding else {})},stage="核对规则",temperature=0,max_tokens=320)
            if verdict.get("ok") is not True:
                response["search"]=verdict.get("search",[])
                raise ValueError(str(verdict.get("issue","证据不充分")))
            if citation_task:
                aligned=verdict.get("aligned")
                if not isinstance(aligned,list) or len(aligned)!=len(numbered_parts):
                    raise ValueError("同源多段引文需要逐句定位。")
                verdict["citations"]=[{"text":part,"ids":ids} for part,ids in zip(numbered_parts,aligned)]
            for fix in verdict.get("citations",[]) or []:
                if not isinstance(fix,dict):raise ValueError("引文编号修正格式无效")
                old=fix.get("text");ids=fix.get("ids")
                if not isinstance(old,str) or not old.strip() or prose.count(old)!=1 or not isinstance(ids,list) or not ids or any(type(i) is not int or not 1<=i<=len(evidence) for i in ids):
                    raise ValueError("引文编号修正必须对应真实句子和证据")
                clean=re.sub(r"[\[【][\d\s,，、]+[\]】]","",old)
                suffix=clean[-1:] if clean.endswith(("。","！","？")) else ""
                body=clean[:-1] if suffix else clean
                prose=prose.replace(old,body+"".join(f"[{i}]" for i in dict.fromkeys(ids))+suffix,1)
            return prose,evidence
        except (TypeError,ValueError) as exc:
            err=str(exc)
            terms = response.get("search") or []
            if attempt==0 and not terms:
                hint=deepseek.ask('返回JSON {"terms":["本地2014年书中的短词"]}。为此问题选最多四个确切条目名、同义翻译或章节。',{"问题":question},temperature=0,stage="扩展检索",max_tokens=160)
                terms=hint.get("terms") or []
            terms=[s for s in terms if isinstance(s,str)][:4] if isinstance(terms,list) else []
            if isinstance(terms,list) and terms:
                hits=query_hits(question,[s for s in terms[:4] if isinstance(s,str)])
    located="、".join(dict.fromkeys(h["title"] for h in hits[:2]))
    return ("我查到了"+located+"，但还没核实足以回答全部问题的条文。可以指定书页，或补充你使用的职业能力、法术或现场条件。") if located else "需要更具体的书名、规则名称或现场条件才能继续核实。",[]


def attribute_answer(text,state):
    attribute=re.fullmatch(r"(我|主角|同伴)(?:现在|目前)?的?(力量|敏捷|体质|智力|感知|魅力)(属性值|值|调整值|属性调整值)?(?:是多少|有多少|多少)[？?。]?",text.strip())
    if attribute:
        import rules
        from rules_catalog import ABILITY_NAMES
        card=state["party"].get("companion" if attribute[1]=="同伴" else "hero")
        if not card:return "这张角色卡尚未建立。",[]
        ability=next(key for key,name in ABILITY_NAMES.items() if name==attribute[2])
        reply=f"{card['name']}当前的{attribute[2]}为 {card['abilities'][ability]}，调整值为 {rules.mod(card,ability):+d}。"
        hit=library.read("phb:p173-s2:1")
        quote="只需将相应的属性值减去 10 然后除以 2（向下取整）"
        if hit and quote in hit["text"]:
            return reply+" 按玩家手册计算 [1]。",[{"id":hit["id"],"title":hit["title"],"quote":quote}]
        return reply,[]


def sheet_answer(text,state):
    result=sheet_answer_with_evidence(text,state)
    return result[0] if result else None


def sheet_answer_with_evidence(text,state):
    messenger=re.fullmatch(r"(我|主角|同伴)(?:的)?(?:上次|最近一次)(?:施放的)?动物信使(?:还剩多久|还有多久到期)[？?。]?",text.strip())
    all_messengers=re.fullmatch(r"(我|主角|同伴)(?:的)?动物信使(?:各自|分别)还剩多久[？?。]?",text.strip())
    returning=re.fullmatch(r"(我|主角|同伴)(?:的)?上次(?:施放的)?动物信使(?:如果|要是)?(?:没能|没有|没|未能)(?:按时)?(?:赶到|抵达|送到)(?:目的地)?[，,]?(?:会)?(?:返回|回到|回)哪里[？?。]?",text.strip())
    distance=re.fullmatch(r"(我|主角|同伴)(?:的)?(?:上次|最近一次)?(?:施放的)?动物信使(?:[「“]?([^「」“”，。？?]{1,40}?)[」”]?)??(?:现在)?(?:最多)?还能(?:走|飞|送|行进)多远[？?。]?",text.strip())
    entrusted=re.fullmatch(r"(我|主角|同伴)(?:上次|最近一次)(?:让|托|派)(?:动物)?信使(?:给谁带了什么话|带了什么(?:话|口信)|给谁(?:带话|送信))[？?。]?",text.strip())
    if messenger or all_messengers or returning or distance or entrusted:
        who=(messenger or all_messengers or returning or distance or entrusted)[1]
        card=state["party"].get("companion" if who=="同伴" else "hero") or {}
        records=card.get("animal_messengers",[])
        if not records and card.get("last_animal_messenger"):records=[card["last_animal_messenger"]]
        if entrusted:
            if not records:return "这张角色卡还没有动物信使派遣记录。",[]
            latest=records[-1]
            recipient=latest.get("recipient") or "未登记"
            message=f"「{latest['message']}」" if latest.get("message") else "未登记"
            return f"上次托付的信使是{latest['name']}。收信人描述：{recipient}。口信原文：{message}",[]
        if not records:return "这张角色卡没有登记动物信使的截止时间。",[]
        if distance:
            name=distance[2]
            matches=[row for row in records if row["name"]==name] if name else records[-1:]
            if not matches:return f"这张角色卡没有名为「{name}」的动物信使记录。",[]
            lines=[]
            for record in matches:
                remaining=max(0,record["until"]-state["minutes"])
                daily=record.get("miles_per_day")
                if not remaining:result="法术已到期，剩余送信行程为 0 里。"
                elif daily in (25,50):result=f"按每日 {daily} 里估算，余下 {remaining:g} 分钟最多还能行进 {remaining*daily/1440:.2f} 里。"
                else:result=f"存档未记录飞行能力。余下 {remaining:g} 分钟，按飞行估算最多 {remaining*50/1440:.2f} 里，按非飞行估算最多 {remaining*25/1440:.2f} 里。"
                origin=f"（从{record['origin']}出发）" if len(matches)>1 and record.get("origin") else ""
                lines.append(record["name"]+origin+"："+result)
            hit=library.read("phb:r212-736")
            quote=hit["text"].split("会飞的信使",1)[1].split("里。",1)[0]
            return "\n".join(lines)+" [1]",[{"id":hit["id"],"title":hit["title"],"quote":"会飞的信使"+quote+"里。"}]
        if returning:
            origin=records[-1].get("origin")
            location=f"存档记录的施法地点是{origin}。" if origin else "这次施法的具体地点未登记。"
            hit=library.read("phb:r212-736")
            quote="兽将自行寻路返回你施法的地点。"
            return "若法术到期仍未抵达，信使将自行寻路返回施法地点。"+location,([{"id":hit["id"],"title":hit["title"],"quote":quote}] if hit and quote in hit["text"] else [])
        lines=[]
        for record in (records[-1:] if messenger else records):
            remaining=max(0,round(record["until"]-state["minutes"],2))
            timing=f"距法术到期还有 {remaining:g} 分钟" if remaining else "法术期限已过"
            lines.append(f"{card['name']}以 {record['rank']} 环施放动物信使，目标是{record['name']}。{timing}。")
        return "\n".join(lines),[]
    attribute=attribute_answer(text,state)
    if attribute is not None:return attribute
    saving=re.fullmatch(r"(我|主角|同伴)(?:现在|目前)?的(力量|敏捷|体质|智力|感知|魅力)豁免(?:检定)?(?:基础)?加值(?:是多少|有多少)[？?。]?",text.strip())
    if saving:
        import rules
        import knowledge_domain
        from rules_catalog import ABILITY_NAMES
        card=state["party"].get("companion" if saving[1]=="同伴" else "hero")
        if not card:return "这张角色卡尚未建立。",[]
        ability=next(key for key,name in ABILITY_NAMES.items() if name==saving[2])
        base=knowledge_domain.base_save_modifier(card,ability)
        form=rules.forms.active(card)
        attr=rules.mod(card,ability)
        if form and ability in form["save_bonus"]:
            detail="使用当前形态记录的豁免加值"
        else:
            detail=f"属性调整值 {attr:+d}，豁免熟练加值 {base-attr:+d}"
        reply=f"{card['name']}的{saving[2]}豁免基础加值为 {base:+d}（{detail}）。"
        hit=library.read("phb:p179-s2:1")
        quote="具有某\n属性豁免熟练项的角色进行相应属性豁免时，可以将其熟练加\n值加入豁免检定结果中。"
        if hit and quote in hit["text"]:
            return reply+" 豁免熟练项规则见 [1]。",[{"id":hit["id"],"title":hit["title"],"quote":quote}]
        return reply,[]
    lock=re.fullmatch(r"(我|主角|同伴)(?:现在|目前)?用盗贼工具(?:开锁|撬锁)[，,]?\s*(?:检定)?(?:基础)?加值(?:是多少|有多少)[？?。]?",text.strip())
    if lock:
        import rules
        import knowledge_domain
        card=state["party"].get("companion" if lock[1]=="同伴" else "hero")
        if not card:return "这张角色卡尚未建立。",[]
        attr=rules.mod(card,"dex")
        training,label=knowledge_domain.check_training(card,"dex",None,"盗贼工具",False)
        reply=f"{card['name']}用盗贼工具开锁时，敏捷检定基础加值为 {attr+training:+d}（敏捷调整值 {attr:+d}，{label} {training:+d}）。"
        feature_refs={"专精":"phb:p96-s1:1","岁月知识":knowledge_domain.AGES_REF,
                      "万事通":rules.bardic.JACK_SOURCE,"运动健将":"phb:p72-s19:1"}
        refs=["phb:p177:1",feature_refs.get(label.partition("（")[0],"phb:p154:1")]
        evidence=[]
        for ref in refs:
            hit=library.read(ref)
            quote=hit["text"].partition("其他敏捷检定。")[2].split("⚫ 解除陷阱")[0].strip() if ref==refs[0] else hit["text"].strip()
            evidence.append({"id":ref,"title":hit["title"],"quote":quote})
        return reply+" 开锁的属性与工具加值依据见 [1][2]。",evidence
    modifier=re.fullmatch(r"(我|主角|同伴)(?:现在|目前)?的([\u3400-\u9fff]{2,4}?)(?:检定|技能)?(?:基础)?加值(?:是多少|有多少)[？?。]?",text.strip())
    if modifier:
        import rules
        import knowledge_domain
        from rules_catalog import ABILITY_NAMES
        skill=rules.SKILL_ALIAS.get(modifier[2],modifier[2])
        if skill in rules.SKILL:
            card=state["party"].get("companion" if modifier[1]=="同伴" else "hero")
            if not card:return "这张角色卡尚未建立。",[]
            ability=rules.SKILL[skill]
            attr=rules.mod(card,ability)
            form=rules.forms.active(card)
            if form and skill in form["skill_bonus"]:
                total=form["skill_bonus"][skill]
                reply=f"{card['name']}当前形态的{skill}基础检定加值为 {total:+d}（{ABILITY_NAMES[ability]}检定）。"
                hit=library.read(form["ref"]) if form.get("ref") else None
                if hit:
                    published,_=rules.forms.printed_bonuses(hit["text"])
                    line=next((line.strip() for line in hit["text"].splitlines() if "**技能**" in line and skill in line),"")
                    if skill in published and line:
                        reply+=f"《怪物手册》中{form['name']}的{skill}为 {published[skill]:+d} [1]。"
                        if rules.forms.wild(card) and total!=published[skill]:
                            reply+="上面的实际加值已计入荒野形态保留的角色属性或熟练项。"
                        return reply,[{"id":hit["id"],"title":hit["title"],"quote":line}]
                return reply,[]
            bonus,reason=knowledge_domain.check_training(card,ability,skill,None,False)
            reply=f"{card['name']}的{skill}基础检定加值为 {attr+bonus:+d}（{ABILITY_NAMES[ability]}调整值 {attr:+d}，{reason} {bonus:+d}）。"
            ref="phb:p12-s10:1"
            if reason.startswith("万事通"):ref="phb:p54:1"
            elif reason.startswith("运动健将"):ref="phb:p72-s19:1"
            elif reason.startswith("岁月知识"):ref=knowledge_domain.AGES_REF
            elif reason.startswith("专精"):
                if skill in card.get("choices",{}).get(knowledge_domain.BLESSING,[]):ref=knowledge_domain.BLESSING_REF
                elif card.get("class")=="吟游诗人":ref="phb:p54-s3:1"
                elif card.get("class")=="游荡者":ref="phb:p96-s1:1"
                else:ref="phb:p173-s4:1"
            hit=library.read(ref)
            if hit:
                quote=hit["text"].split("• 你使用拥有熟练项的工具")[0].strip() if ref=="phb:p12-s10:1" else hit["text"].strip()
                return reply+" 规则依据 [1]。",[{"id":ref,"title":hit["title"],"quote":quote}]
            return reply,[]
    answer=_other_sheet_answer(text,state)
    return (answer,[]) if answer is not None else None


def _other_sheet_answer(text,state):
    skill_list=re.fullmatch(r"(我|主角|同伴)(?:现在|目前)?(?:擅长哪些技能|熟练哪些技能|有哪些技能熟练项|的技能熟练项有哪些|有哪些技能专精|的技能专精有哪些)[？?。]?",text.strip())
    if skill_list:
        import knowledge_domain
        card=state["party"].get("companion" if skill_list[1]=="同伴" else "hero")
        if not card:return "这张角色卡尚未建立。"
        trained=card.get("skills",[])
        expert=[name for name in trained if name in card.get("expertise",[])]
        expertise="技能专精（双倍熟练加值）："+("、".join(expert) or "无")+"。"
        if "专精" in text:return card["name"]+"的"+expertise
        reply=card["name"]+"的常驻技能熟练项："+("、".join(trained) or "无")+"。"+expertise
        active=knowledge_domain.current(card)
        if active and active.get("kind")=="skill":
            remaining=round(active["until"]-state["minutes"],2)
            if remaining>0:reply+=f"岁月知识授予的临时技能熟练项：{active['subject']}，还剩 {remaining:g} 分钟。"
        return reply
    tools=re.fullmatch(r"(我|主角|同伴)(?:目前|现在)?(?:有哪些(工具熟练项)|的(工具熟练项)(?:有哪些|是什么)|建卡时(?:选了|选择了)哪些职业工具|的(?:初始)?职业工具(?:熟练项)?(?:有哪些|是什么))[？?。]?",text.strip())
    if tools:
        card=state["party"].get("companion" if tools[1]=="同伴" else "hero")
        if not card:return "这张角色卡尚未建立。"
        training=card.get("tools",[])
        total=f"{card['name']}的工具熟练项："+("、".join(training) or "无")+"。"
        if tools[2] or tools[3]:
            import knowledge_domain
            active=knowledge_domain.current(card)
            if active and active.get("kind")=="tool":
                remaining=round(active["until"]-state["minutes"],2)
                if remaining>0:
                    total=f"{card['name']}的常驻工具熟练项："+("、".join(training) or "无")+"。"
                    total+=f"岁月知识授予的临时工具熟练项：{active['subject']}，还剩 {remaining:g} 分钟。"
            return total
        grant=card.get("choices",{}).get("职业工具",[])
        if not grant:return total+"这张卡没有单独记录建卡时选择的职业工具。"
        answer="卡上记录的建卡职业工具是"+"、".join(grant)+"。"
        if card.get("class")=="吟游诗人" and len(grant)<3:
            answer+="职业来源仅记录了一部分。"+total
        return answer
    skills=re.fullmatch(r"(我|主角|同伴)(?:建卡时(?:选了|选择了)哪些职业技能|的(?:初始)?职业技能(?:有哪些|是什么))[？?。]?",text.strip())
    if skills:
        card=state["party"].get("companion" if skills[1]=="同伴" else "hero")
        if not card:return "这张角色卡尚未建立。"
        selected=card.get("choices",{}).get("职业技能")
        if not selected:return f"{card['name']}的角色卡没有单独记录建卡时的职业技能选择。"
        return f"{card['name']}建卡时选择的职业技能是"+"、".join(selected)+"。"
    from rules_divination import journal
    arcane=journal(text,state)
    if arcane is not None:return arcane
    from rules_supplies import sheet_answer as supplies_answer
    summary=supplies_answer(text,state)
    if summary is not None:return summary
    charge=re.fullmatch(r"(我|主角|同伴)的([\w·+（）() -]{1,45}?)(?:现在|目前)?(?:还剩|剩余|还有)(?:多少|几)(?:次|点|个|发)?充能[？?。]?",text.strip())
    if charge:
        card=state["party"].get("companion" if charge[1]=="同伴" else "hero")
        if not card:return "这张角色卡尚未建立。"
        item=charge[2]
        if card.get("inventory",{}).get(item,0)>0:
            record=card.get("item_charges",{}).get(item)
            if record is None:return f"{card['name']}的背包里有{item}，角色卡尚未记录它的当前充能。"
            return f"{card['name']}的{item}剩余 {record['remaining']} / {record['max']} 次充能。"
        return f"{card['name']}的背包里没有{item}。"
    own=re.fullmatch(r"(?:请)?(?:查看|打开|看看|告诉我)?(?:我|主角|同伴)(?:现在|目前)?(?:的|还有|有|是否有)?(扮演资料|人设|个性特点|理想|牵绊|缺点|激励)(?:是什么|有哪些|吗|呢|有吗)?[？?。]?",text)
    if own:
        import rules_inspiration as inspiration
        card=state["party"].get("companion" if "同伴" in text else "hero")
        if not card:return "这张角色卡尚未建立。"
        field=own[1]
        if field=="激励":
            status="拥有激励" if card.get("inspiration") else "当前没有激励"
            planned=card.get("inspiration_plan")
            if planned:status+="，已预留给下一次指定的"+inspiration.KINDS[planned["roll"]]
            return card["name"]+status+"。"
        profile=card.get("roleplay",{})
        fields=[(k,v) for k,v in inspiration.FIELDS.items() if field in ("扮演资料","人设",v)]
        return "\n".join(f"{v}：{'、'.join(profile[k]) if k=='traits' else profile[k]}" if k in profile else f"{v}尚未登记。" for k,v in fields)
    match=re.fullmatch(r"(?:请|帮我)?(?:查看|显示|打开|看一下|看看)(?:我(?:现在|目前)?的|我的|主角的|同伴的)?(背包|行囊|装备|AC|护甲等级|生命值|临时生命值|法术位|已准备的法术|已学的法术|可施放的法术)[。！？?？]?",text,re.I)
    subject=match[1] if match else None
    if not subject:
        phrase=text.strip("。！？?？ ").replace("目前","现在")
        if len(phrase)>45 or re.search(r"[，,。；;]|怎么|为什么|如果|能不能|假如|是否可以|然后|之后|查规则|规则书|施放.{1,15}(?:给|对|在)|我要",phrase):return None
        if not re.search(r"我|主角|同伴|角色卡",phrase):return None
        suffix=r"(?:呀|呢|啊|了|吗)?$"
        if re.search(r"(?:施放|施展|使用|受到|受伤|命中|喝下|治疗|变形|升级|卸下|脱下|换上|换成).{0,20}(?:后|时|会|能剩)|将会|之后",phrase):return None
        categories=[
            ("临时生命值",r"(?:临时生命值?|临时[Hh][Pp]).{0,5}(?:多少|几点)|(?:多少|几点)(?:的)?临时(?:生命值?|[Hh][Pp])"),
            ("生命值",r"(?:生命值|[Hh][Pp]|血量).{0,5}(?:多少|几点)|(?:多少|几点)(?:生命值|[Hh][Pp]|血)"),
            ("背包",r"(?:背包|行囊|包里|身上带).*(?:什么|哪些|有什么|多少)"),
            ("法术位",r"(?:剩|有|留|多少|几[个项]|用掉).{0,10}法术位|法术位.{0,10}(?:剩|几个|多少)"),
            ("AC",r"(?:ac|护甲等级|防御等级).{0,8}(?:几|多少)"),
            ("已准备的法术",r"准备(?:好)?了?(?:哪些|什么)(?:的)?法术|准备的法术有哪些"),
            ("已学的法术",r"(?:学会|学|已知|掌握)了?(?:哪些|什么)法术|会哪些法术|已知法术有哪些"),
            ("可施放的法术",r"(?:能|可以)(?:施放|施展|用)(?:哪些|什么)法术"),
            ("装备",r"(?:装备|穿着|手上拿着|手里拿着)(?:着|了|的)?(?:哪些|什么)(?:武器|护甲|装备)?")]
        for label,pattern in categories:
            if re.search("(?:"+pattern+")"+suffix,phrase,re.I):
                subject=label;break
        if not subject:return None
    c=state["party"].get("companion" if "同伴" in text else "hero")
    if not c: return "这张角色卡尚未建立。可以告诉我你的角色构想，或者打开建卡目录查看选项。"
    if subject=="临时生命值":
        amount=c.get("temp_hp",0)
        content=f"{amount} 点"+(f"（{c['temp_hp_source']}）" if amount and c.get("temp_hp_source") else "")
    elif subject=="生命值":
        content=f"{c['hp']} / {c['max_hp']}"
        from rules_conditions import fatigue
        if fatigue(c)>=4 and "unexhausted_max_hp" in c:
            content+=f"（力竭 {fatigue(c)} 级，当前上限减半；降至 3 级或更低时，按当前效果计算的上限为 {c['unexhausted_max_hp']}）"
        if c.get("form_state"):
            import rules_forms
            form=rules_forms.sheet(c)["form"]
            content+=f"（{form['name']}形态，原形 {form['normal_hp']} / {form['normal_max_hp']}）"
    elif subject in ("背包","行囊"):
        content="、".join(f"{i} × {n}" for i,n in c["inventory"].items() if n>0) or "空"
    elif subject.upper() in ("AC","护甲等级"):
        import rules
        subject="护甲等级（AC）"
        parts=rules.ac_components(c)
        content=f"{sum(v for _,v in parts)}（"+"、".join(f"{n} {v:+}" for n,v in parts)+"）"
    elif subject=="装备":
        hands=c.get("hands") or {}
        content="、".join(dict.fromkeys(str(v) for v in [hands.get("main"),hands.get("off"),c.get("armor"),"盾牌" if c.get("shield") else None] if v)) or "无"
    elif subject=="法术位":
        slots=[]
        from rules_build import pact_slot_display
        pact=pact_slot_display(c)
        pure_pact=pact.get("standalone")
        for rank,remaining in enumerate(c["slots"],1):
            maximum=c["slot_max"][rank-1] if rank<=len(c["slot_max"]) else 0
            if pure_pact:continue
            extra=c.get("flexible_slots",{}).get(str(rank),0)
            if maximum or remaining:
                label=f"{rank}环 {remaining}/{maximum}" if maximum else f"{rank}环 剩余 {remaining}"
                slots.append(label+(f"（含灵活施法生成 {extra} 个）" if extra else ""))
        if pact.get("max"):
            slots.append(f"契约魔法 {pact['rank']}环 {pact['remaining']}/{pact['max']}")
            pearl=pact.get("pearl_slots",0)
            if pearl:slots.append(f"珍珠恢复的契约位 3环 剩余 {pearl}")
        content="、".join(slots) or "无"
    else:
        import player_catalog
        rows=player_catalog.view(c)["spellbook"]
        scope={"已准备的法术":"prepared","已学的法术":"known","可施放的法术":"available"}[subject]
        entries=[]
        for row in rows:
            origins=[owner for owner,scopes in row["scopes_by_origin"].items() if scope in scopes]
            if not origins:continue
            labels=row["labels"]
            if len(c.get("spellbooks",{}))>1 or len(row["origins"])>1:
                labels=[owner+"·"+"/".join(row["labels_by_origin"][owner]) for owner in origins]
            entries.append(row["name"]+"（"+"/".join(labels)+"）")
        content="、".join(entries) or "无"
    return f"{c['name']}的{subject}：{content}。"

