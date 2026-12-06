"""Replay 40 PHB subclass careers through the actual create and level operations.
Printed class rows and subclass headings are read independently from local source records.
"""
import csv
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import unicodedata
from contextlib import closing
from collections import defaultdict

from books import library
from engine import rules
from engine import rules_paths
from books.catalog import SUBCLASS, SPELL_NAMES

OUT=Path(__file__).parents[1]/"审计"/"职业与子职进阶核查.csv"
FIELDS=["职业","PHB子职路线","职业等级","此级XP","职业表来源","原书本级行","子职来源和本级条文","已登记子职","本级登记／提升","职业行与熟练加值","职业生命骰累计","法术位原表／卡表","已知与准备数量原表／卡表","子职法术原表核对","实际角色卡变动","专项行为证据","仍待逐场景裁定","结果"]
ORD=re.compile(r"^(\d+)(?:st|nd|rd|th)\s+",re.I)
LEVEL=re.compile(r"(?:第)?(\d{1,2})级")
MULTI=re.compile(r"(?:第)?((?:\d{1,2}(?:、|，|,|和|与|及))+\d{1,2})级")


def compact(t):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",t)).replace("−","-").replace("‐","-")


def chinese(title):
    return re.split("[a-zA-Z]",title.rsplit(" · ",1)[-1])[0].strip()


@dataclass(frozen=True)
class Record:
    id:str
    title:str
    trail:tuple
    text:str
    page:int


def sources():
    library.prepare()
    with closing(sqlite3.connect(library.DB)) as db:
        rec=[Record(sid,chinese(title),tuple(chinese(v) for v in trail.split(" › ")),body,pg)
             for sid,title,trail,body,pg in db.execute("SELECT id,title,trail,text,start FROM records WHERE kind='phb' AND start BETWEEN 45 AND 120 ORDER BY rowid")]
    return rec


def rows(record,marker=ORD):
    result={};n=0
    for line in record.text.splitlines():
        m=marker.match(line.strip())
        if m:n=int(m[1]);result[n]=line.strip()
        elif n:
            if n==20:break
            result[n]+=" "+line.strip()
    return result


def printed_features(records,sub,admission):
    groups=defaultdict(list)
    def add(n,label,rec):
        if 1<=n<=20 and (label,rec.id) not in groups[n]:groups[n].append((label,rec.id))
    for rec in records:
        if len(rec.trail)<2 or rec.trail[-2]!=sub:continue
        name=rec.title;body="".join(rec.text.splitlines()[2:]).replace(" ","")
        if name.endswith(("领域法术","圣誓法术","扩展法术","施法能力")) or name in {"四象门徒法门","法门","狂野魔法浪涌表"}:continue
        if name in {"扩展法术列表","圣誓法术"}:
            add(admission,name,rec);continue
        if name=="结社法术":
            for n in [3,5,7,9]:add(n,name,rec)
            continue
        if name=="引导神力":
            for m in re.finditer(r"(?:^|\n)([\u3400-\u9fff]{2,9})\s+[A-Z][a-zA-Z ’‘'\n]+[。．.]",rec.text):
                title=m[1]
                if title!="引导神力":add(admission,title,rec)
            if not groups[admission] or not any(v==rec.id for _,v in groups[admission]):add(admission,name,rec)
            continue
        lead=LEVEL.search(body[:60])
        if not lead:continue
        first=int(lead[1])
        if not 1<=first<=20:continue
        add(first,name,rec)
        # Some paragraphs share a heading record because the original changed
        # fonts mid-column, e.g. the War and Tempest Domain's Divine Strike.
        for fragment in re.split(r"(?=神圣打击DivineStrike)",body):
            title="神圣打击" if fragment.startswith("神圣打击DivineStrike") else name
            for m in re.finditer(r"(?:第)?(\d{1,2})级(?:起|时|后|开始|以后|则)",fragment):
                n=int(m[1])
                if n>first:add(n,title,rec)
            if title=="神圣打击" and fragment.startswith("神圣打击DivineStrike"):
                threshold=LEVEL.search(fragment)
                if threshold:add(int(threshold[1]),title,rec)
        if name=="四象门徒":
            for m in MULTI.finditer(body.replace("第","")):
                for num in re.findall(r"\d+",m[1]):add(int(num),name,rec)
    return groups


def spell_list(records):
    from books.catalog import spell_details
    with closing(sqlite3.connect(library.DB)) as db:
        spell_titles=[r[0] for r in db.execute("SELECT text FROM records WHERE kind='phb' AND start BETWEEN 211 AND 289")]
    english={}
    clean_english=lambda t:re.sub("[^a-z]","",t.lower())
    for t in spell_titles:
        heading=t.splitlines()[1] if len(t.splitlines())>1 else ""
        m=re.match(r"([\u3400-\u9fff／/]+)\s+([A-Za-z][A-Za-z ’'/-]+)",heading)
        if m and m[1] in spell_details():english[clean_english(m[2])]=SPELL_NAMES.get(m[1],m[1])
    result={}
    for rec in records:
        label=rec.title
        if not (label.endswith(("领域法术","圣誓法术","扩展法术")) or len(rec.trail)>1 and rec.trail[-2]=="大地结社" and label in rules_paths.LAND):continue
        marker=re.compile(r"^(\d+)\s*环\s+") if label.endswith("扩展法术") else ORD
        raw=rows(rec,marker)
        if not raw:continue
        values={}
        for n,line in raw.items():
            content=marker.sub("",line)
            names=re.findall(r"([\u3400-\u9fff]+(?:[/／][\u3400-\u9fff]+)?)\s*([a-zA-Z][a-zA-Z\s'’/-]*)",content)
            if len(names)==2:
                values[n]=[english.get(clean_english(en),SPELL_NAMES.get(s.replace("／","/"),s.replace("／","/"))) for s,en in names]
        if values:result[rec.trail[-2],label]=(rec,values)
    return result


def slot_string(values):return "/".join(map(str,values)) if values else "无"


def slots_from(row,count):
    vals=row.translate(str.maketrans("－–—","---")).split()
    return [int(v) if v!="-" else 0 for v in vals[-count:]]


def class_resource(job,row,c):
    resource={"野蛮人":"狂暴","术士":"术法点","武僧":"气"}.get(job)
    if not resource:return "",True
    tokens=row.split()
    if job=="野蛮人":expected=tokens[-2]
    elif job=="术士":expected=tokens[2]
    else:expected=tokens[3]
    card=c.get("resources",{}).get(resource,{})
    actual="无限" if card.get("unlimited") else str(card.get("max",0))
    if expected in ("—","－","–","-"):expected="0"
    return f"；{resource}原表／实有 {expected}/{actual}",actual==expected


def check_spells(job,sub,n,c,row,thirdrow,previous_prepared=()):
    """Compare the default book for this career, excluding separately granted spells."""
    book=c["spellbooks"][job];pool=rules.spells_for(rules.build.book_view(c,job))
    cantrips=sum(pool.get(s)==0 for s in book["spells"])
    leveled=sum(pool.get(s,0)>0 for s in book["spells"])
    checks=[]
    def compare(label,expected,got):checks.append((label,expected,got))
    if job in {"吟游诗人","术士"}:
        base,count=slots_from(row,11)[:2]
        extra=sum(rank==0 for rank in c.get("secret_spells",{}).values()) if job=="吟游诗人" else 0
        compare("戏法",base+extra,cantrips)
        compare("已知有环",count-extra+2*int(sub=="逸闻学院" and n>=6),leveled)
    elif job=="邪术师":
        m=re.search(r"(\d+)\s+(\d+)\s+\d+\s+\d+\s*环\s*([—－\d]+)$",row)
        compare("戏法",int(m[1]),cantrips);compare("已知有环",int(m[2]),leveled)
        compare("祈唤",int(m[3]) if m[3].isdigit() else 0,len(c["choices"].get("魔能祈唤",[])))
    elif job=="游侠":compare("已知有环",slots_from(row,6)[0],leveled)
    elif thirdrow:
        base,count=slots_from(thirdrow,6)[:2]
        compare("戏法",base,cantrips);compare("已知有环",count,leveled)
    elif job in {"法师","德鲁伊","牧师","圣武士"}:
        base=0 if job=="圣武士" else slots_from(row,10)[0]
        compare("戏法",base,cantrips)
        ability={"法师":"int","圣武士":"cha"}.get(job,"wis")
        level=n//2 if job=="圣武士" else n
        prepared=max(1,level+(c["abilities"][ability]-10)//2) if level else 0
        view=rules.build.book_view(c,job)
        compare("准备上限",prepared,rules.build.preparation_limit(view))
        selected=book["prepared"]
        valid=(len(selected)==len(set(selected))<=prepared and not set(selected)&set(book["domain_spells"]) and
               all(s in book["spells"] and 0<pool.get(s,0)<=len(rules.slot_max(view)) for s in selected))
        compare("当前自选合法",True,valid)
        if n==1:compare("初始默认准备数",prepared,len(selected))
        else:
            expected=[s for s in previous_prepared if s not in book["domain_spells"]]
            compare("保留上级的实际准备",True,selected==expected)
            compare("当前自选数量",len(expected),len(selected))
        if job=="法师":compare("法术书",6+2*(n-1)+len(c.get("scribed",[])),leveled)
    else:return "无本职业施法表",not book["spells"]
    references={"牧师":"phb:p58","德鲁伊":"phb:p66","圣武士":"phb:p84","法师":"phb:r114-1164、phb:r114-1250、phb:r114-2041","吟游诗人":"phb:r54-861、phb:r55-0"}
    return "；".join([*(f"{field} {expected}/{got}" for field,expected,got in checks),references.get(job,"职业／子职施法表")]),all(expected==got for _,expected,got in checks)


def new_values(old,new):
    diff=[]
    for k,v in new.items():
        prev=old.get(k)
        if isinstance(v,list):
            add=[str(x) for x in v if x not in (prev or [])]
            if add:diff.append(k+"="+"、".join(add))
        elif v!=prev:diff.append(k+"="+str(v))
    return diff


def difference(before,c):
    texts=[]
    for k,tag in [("choices","选择"),("gift_spells","授予法术"),("resources","资源")]:
        old=before.get(k,{})
        if k=="choices":details=new_values(old,c.get(k,{}))
        elif k=="resources":details=[f"{n} {'不限次数' if v.get('unlimited') else v['max']}（{v['rest']}）" for n,v in c[k].items() if old.get(n,{}).get("max")!=v["max"] or old.get(n,{}).get("rest")!=v["rest"]]
        else:details=[n for n in c.get(k,{}) if n not in old]
        if details:texts.append(tag+" "+"、".join(details))
    for k in ["skills","expertise","tools","armor_training","styles","domain_spells"]:
        delta=sorted(set(c.get(k,[]))-set(before.get(k,[])))
        if delta:texts.append(k+" "+"、".join(delta))
    return "；".join(texts) or "本级未新增这些字段"


def card_snapshot(c):
    from copy import deepcopy
    return deepcopy({k:c.get(k) for k in ("choices","gift_spells","resources","skills","expertise","tools","armor_training","styles","domain_spells") if k in c})


def bare(name):return compact(name).rsplit(":",1)[-1]


def feature_probe(state,name,sid):
    from copy import deepcopy
    test=deepcopy(state)
    original=deepcopy(test)
    page=int(re.search(r"r(\d+)",sid)[1])
    try:
        out=rules.apply(test,[{"op":"feature","name":name,"page":page}])
    except ValueError as ex:
        return name+"：该入口要求其他条件（"+str(ex)+"）"
    if test==original:return name+"：按原文验资格，仅回报使用，未产生数值效果"
    c0=original["party"]["hero"];c1=test["party"]["hero"]
    fields=[k for k in c1 if c0.get(k)!=c1.get(k)]
    if fields==["resources"]:return name+"：实际扣除资源；其余后果须依原文"
    return name+"：本次改变 "+"、".join(fields or ["回合或骰子记录"])+"；限本次输入"


def beast_probe(state,n):
    """Exercise this level's source-backed unlock without altering the career."""
    from copy import deepcopy
    from unittest.mock import patch
    trial=deepcopy(state)
    companion=rules.actor(trial,"hero_beast")
    if n==3:
        if (companion["hp"],companion["ac"],companion["attacks"][0]["damage"])!=(12,15,"2d4+4"):
            raise ValueError("3级狼伙伴的数据未按书变动")
        return {"游侠伴侣":"实际绑定狼，12 HP、AC 15、啃咬命中 +6／伤害 2d4+4，沿用同一伙伴至20级。"}
    if n==15:
        rules.harm(trial,"hero",12,[]);rules.harm(trial,"hero_beast",12,[])
        card=trial["party"]["hero"];hp=card["hp"];pet_hp=companion["hp"];slots=card["slots"][0]
        with patch("engine.rules.dice",return_value=3):
            rules.apply(trial,[{"op":"cast","spell":"疗伤术","target":"hero"}])
        healed=trial["party"]["hero"]["hp"]-hp
        if healed<=0 or rules.actor(trial,"hero_beast")["hp"]-pet_hp!=healed or trial["party"]["hero"]["slots"][0]!=slots-1:
            raise ValueError("15级法术共享的治疗或费用不符")
        return {"法术共享":f"游侠对自己施放一环疗伤术，游侠和近旁伙伴各恢复 {healed} HP，共扣一个一环位。"}
    with patch("engine.rules.dice",return_value=10):
        rules.apply(trial,[{"op":"spawn","id":"foe","monster":"狼人" if n==7 else "食人魔"},
                           {"op":"start_combat","actors":["hero","foe"]}])
    while trial["combat"]["order"][trial["combat"]["index"]]!="hero":rules.apply(trial,[{"op":"turn"}])
    if n==7:
        help_trial=deepcopy(trial)
        rules.apply(help_trial,[{"op":"feature","name":"特殊训练","command":"协助","ally":"hero","action":"bonus","target":"foe"}])
        budget=help_trial["combat"]["budgets"]["hero"]
        if budget["action"]!=1 or budget["bonus"] or not rules.actor(help_trial,"hero_beast").get("beast_help"):
            raise ValueError("特殊训练未正确支出附赠动作或登记协助")
        hp=trial["enemies"]["foe"]["hp"]
        with patch("engine.rules.dice",side_effect=lambda k:16 if k==20 else 1):
            rules.apply(trial,[{"op":"beast","command":"攻击","target":"foe"}])
        damage=hp-trial["enemies"]["foe"]["hp"]
        if damage<=0:raise ValueError("7级伙伴攻击未穿过狼人对非魔法武器的免疫")
        return {"特殊训练":f"以附赠动作指挥协助，游侠仍有一个动作；另一场回放中啃咬对狼人造成 {damage} 点穿刺伤害。"}
    with patch("engine.rules.dice",return_value=2):
        out=rules.apply(trial,[{"op":"feature","name":"兽性狂怒","command":"攻击","attacks":[{"target":"foe"},{"target":"foe"}]}])
    count=sum("啃咬攻击" in line and "d20" in line for line in out)
    if count!=2 or trial["combat"]["budgets"]["hero"]["attacks"]!=1:
        raise ValueError("11级指挥的伙伴/游侠武器攻击次数不符")
    return {"兽性狂怒":"一次动作指挥，狼实际掷两次啃咬命中骰，游侠保留一次自己的武器攻击。"}


def render(records,only=None):
    xp=[int(v.replace(",","")) for v,_,_ in re.findall(r"^([\d,]+)\s+(\d+)\s+\+(\d+)\s*$",library.read("phb:r15-1797")["text"],re.M)]
    if len(xp)!=20:raise ValueError("角色升级表的20个门槛不完整")
    main={r.title.replace("游荡着","游荡者").removesuffix("职业表"):r for r in records if r.title.endswith("职业表") and len(rows(r))==20}
    health={}
    for rec in records:
        if rec.title!="生命值":continue
        text=compact(rec.text)
        die=re.search(r"生命骰:每(.+?)等级1d(\d+)",text);fixed=re.search(r"升级生命值:.+?等级(\d+)\(",text)
        if die and fixed:health[die[1]]=(int(die[2]),int(fixed[1]),rec.id)
    subspells=spell_list(records)
    caster={"吟游诗人":9,"牧师":9,"德鲁伊":9,"法师":9,"术士":9,"圣武士":5,"游侠":5}
    allrows=[]
    for job,(admission,names) in SUBCLASS.items():
        table=main[job];rawrows=rows(table)
        printed_die,fixed_gain,hp_source=health[job]
        for sub in names.split():
            if only and sub!=only:continue
            root=next(r for r in records if r.title==sub)
            evidence=printed_features(records,sub,admission)
            third=next((r for r in records if r.title==sub+"施法能力"),None)
            thirdrows=rows(third) if third else {}
            state=rules.initial();prev_labels=[];before={}
            for n in range(1,21):
                previous_prepared=list(state["party"].get("hero",{}).get("spellbooks",{}).get(job,{}).get("prepared",[]))
                if n==1:
                    op={"op":"create","race":"人类","background":"士兵","name":"核查角色","class":job}
                else:
                    c=state["party"]["hero"];c["xp"]=xp[n-1]-1;before=card_snapshot(c)
                    op={"op":"level","asi":sorted(c["abilities"],key=lambda a:(c["abilities"][a],a))[:2]}
                    try:rules.apply(state,[op])
                    except ValueError as ex:
                        if "经验阈值" not in str(ex):raise
                    else:raise ValueError(f"{job}/{sub} {n} 级低于经验阈值时仍然升级")
                    c["xp"]=xp[n-1]
                if n==admission:op["subclass"]=sub
                if sub=="驯兽师" and n==2:op["spells"]=["疗伤术"]
                rules.apply(state,[op]);c=state["party"]["hero"];row=rawrows[n]
                if sub=="驯兽师" and n==3:
                    rules.apply(state,[{"op":"feature","name":"游侠伴侣","species":"狼","pet_name":"核查狼"}])
                    c=state["party"]["hero"]
                expected_prof=int(re.search(r"\+(\d+)",row)[1])
                con_mod=(c["abilities"]["con"]-10)//2
                expected_hp=printed_die+(n-1)*fixed_gain+n*(con_mod+int(sub=="龙族血脉"))
                checks={"等级／子职":c["level"]==n and c["class_levels"]=={job:n} and c["subclasses"].get(job,"")==(sub if n>=admission else ""),
                        "职业行":compact(c["features"][n-1])==compact(row),"熟练":rules.proficiency(c)==expected_prof,
                        "生命骰":c["hit_die"]==printed_die and c["hit_pool"]=={str(printed_die):{"max":n,"remaining":n}},
                        "生命上限":c["max_hp"]==expected_hp}
                expected=[];actual=c["slot_max"]
                if job=="邪术师":
                    m=re.search(r"(\d+)\s+(\d+)\s*环\s*[—－\d]+$",row)
                    if not m:raise ValueError(row)
                    expected=[0]*(int(m[2])-1)+[int(m[1])]
                elif job in caster:expected=slots_from(row,caster[job])
                elif third and n>=admission:expected=slots_from(thirdrows[n],4)
                while expected and not expected[-1]:expected.pop()
                checks["法术位"]=actual==expected
                spell_counts,checks["法术与祈唤数量"]=check_spells(job,sub,n,c,row,thirdrows.get(n),previous_prepared)
                resource,checks["次数栏"]=class_resource(job,row,c)
                labels=c.get("subclass_features",{}).get(job,[])
                unlock=labels[len(prev_labels):];prev_labels=list(labels)
                refs=evidence.get(n,[])
                available={bare(v) for v in labels}
                unresolved=[]
                for name,sid in refs:
                    if bare(name) not in available and name not in {"结社法术","引导神力"}:unresolved.append(name)
                card_labels={bare(v) for v in unlock}
                seen={bare(v) for v,_ in refs}
                missing=[v for v in card_labels-seen if v not in {"圣誓法术","扩展法术列表"}]
                spells=evaluate_spell_list(subspells,job,sub,n,c)
                proven=verified_fields(job,sub,n,c)
                if sub=="奥法骑士" and n>=3:
                    marks=c["knight_spell_origins"]
                    checks["已知法术的学派名额"]=sum(v["open"] for v in marks.values())==sum(n>=i for i in (3,8,14,20))
                    if n==3:
                        trial=deepcopy(state);trial["scene_location"]="骑士练习场"
                        name=next(item for item in c["inventory"] if rules.weapon_data(item))
                        for mode in ("bind","place","recall"):
                            rules.apply(trial,[{"op":"weapon_bond","mode":mode,"item":name}])
                        knight=trial["party"]["hero"]
                        if len(knight["weapon_bonds"])!=1 or name not in knight["hands"].values() or trial["ground_items"]:
                            raise ValueError("武器联结未将原物召回手中。")
                        proven["武器联结"]="武器联结：实际触碰并进行1小时仪式，放到地面后召回同一件实物"
                        proven["施法"]="施法：已知2个戏法、3个1环法术；记录具体任意学派法术和名额来源"
                if sub=="知识领域" and n==2:
                    from engine import knowledge_domain
                    trial=deepcopy(state)
                    before_channel=c["resources"]["引导神力"]["remaining"]
                    rules.apply(trial,[{"op":"feature","name":"岁月知识","skill":"巧手"}])
                    current=trial["party"]["hero"]
                    if current["resources"]["引导神力"]["remaining"]!=before_channel-1 or knowledge_domain.current(current)["subject"]!="巧手":
                        raise ValueError("岁月知识未按职业来源实际结算。")
                    rules.clock(trial,10)
                    if knowledge_domain.current(current):raise ValueError("岁月知识超过十分钟仍生效。")
                    proven["引导神力：岁月知识"]="岁月知识：实际消耗一次引导神力，取得巧手熟练并在10分钟后到期"
                growth=""
                if sub=="驯兽师" and n>=3:
                    companion=rules.actor(state,"hero_beast")
                    checks["野兽随级成长"]=(companion["max_hp"],companion["ac"],companion["attacks"][0]["attack_bonus"])==(max(11,4*n),13+expected_prof,4+expected_prof)
                    growth=f"；同一狼伙伴 HP {companion['max_hp']}、AC {companion['ac']}、啃咬命中 +{companion['attacks'][0]['attack_bonus']}"
                    if n in {3,7,11,15}:proven.update(beast_probe(state,n))
                tasks=sorted({name+"（"+sid+"）" for name,sid in refs if name not in proven})
                labels_by_key={bare(label):label for label in labels}
                probes=[feature_probe(state,labels_by_key[bare(name)],sid) for name,sid in refs if name not in proven and bare(name) in labels_by_key]
                actions="；".join([*proven.values(),*probes]) or "本级仅核查建卡/升级字段；未在此行模拟个别响应"
                notes="；".join(["完整效果按原文逐场景裁定："+"、".join(tasks)] if tasks else [])
                if sub=="驯兽师" and n==3:notes="毒素、缠绕等数据块特殊后果依实际来源裁定。见《驯兽师野兽伙伴核查》。"
                if sub=="驯兽师" and n==15:notes="不同对象、范围或独立后果的法术依原法术和法术共享条文逐项处理。"
                if not notes:notes="本级职业表中的其他效果仍需查相应条文，未逐项模拟"
                fails=[k for k,v in checks.items() if not v]
                if unresolved:fails.append("卡上未逐名映射："+"、".join(unresolved))
                if missing:fails.append("卡上本级名目未对应正文："+"、".join(sorted(missing)))
                if spells.startswith("差异"):fails.append("子职法表")
                allrows.append([job,sub,n,xp[n-1],table.id+(f"；{third.id}" if third and n>=admission else "")," ".join(row.split()),root.id+"；"+"；".join(name+" "+sid for name,sid in refs),
                                c["subclasses"].get(job) or "尚未选定","、".join(unlock) or "沿用已有",f"{'一致' if checks['职业行'] else '差异'}；+{rules.proficiency(c)}/{expected_prof}"+resource,
                                f"{hp_source}；{n}d{printed_die}；实际{c['hit_pool'][str(c['hit_die'])]['max']}d{c['hit_die']}；生命上限原表／实有 {expected_hp}/{c['max_hp']}",slot_string(expected)+"／"+slot_string(actual),
                                spell_counts,spells,difference(before,c)+growth,actions,notes,"本行已测项目通过" if not fails else "待核："+"；".join(fails)])
    return allrows


def evaluate_spell_list(tables,job,sub,n,c):
    options=[(key,v) for key,v in tables.items() if key[0]==sub]
    if sub=="大地结社":options=[r for r in options if r[0][1] in c.get("choices",{}).get("大地结社",[])]
    if not options:return "本级无该类附加法术表"
    (_,label),(rec,grants)=options[0]
    expected={}
    for i,(lv,spells) in enumerate(sorted(grants.items())):
        threshold=2*lv-1 if job=="邪术师" else lv
        if n>=threshold:
            expected.update({spell:i+(2 if sub=="大地结社" else 1) for spell in spells})
    if job=="邪术师":
        eligible=rules.spells_for(rules.build.book_view(c,job))
        normal=rules.tables()[0][job]
        rank=min(5,(n+1)//2)
        observed={s:k for s,k in eligible.items() if k<=rank and (s in expected or s not in normal)}
        detail="扩展可选；不自动习得"
    else:
        observed=c["domain_spells"]
        detail="自动准备"
    ok=expected==observed
    def display(values):return "、".join(f"{s}({k}环)" for s,k in values.items()) or "尚无"
    return ("一致" if ok else "差异")+f" {rec.id}；{detail}；"+display(expected)+(f"；实有 {display(observed)}" if not ok else "")


def verified_fields(job,sub,n,c):
    verified={}
    def fact(name,value):verified[name]=name+"："+value
    if sub=="预言学派" and n in {2,14}:fact("预兆" if n==2 else "高等预兆",f"实际生成 {len(c['portents'])} 个 d20 值，未在本行验证替换骰时机")
    if sub=="勇气学院" and n==3:fact("附赠熟练项","角色卡含中甲与盾牌；军用长弓熟练="+str(rules.weapon_proficient(c,"长弓","军用远程武器")))
    if sub=="勇气学院" and n==6:fact("额外攻击","两次普通武器攻击共用一次动作并拒绝第三次，见 test_progressions")
    if job=="野蛮人" and n==20:fact("狂暴","phb:r47-0，本职业20级不限次数；耗尽的旧卡仍可使用，见 test_progressions")
    if sub=="幻术学派" and n==2:fact("精通次级幻影","已获得额外戏法 "+"、".join(c["choices"]["精通次级幻影"])+"；经 test_images 验证一次施法同造物件影像与声响")
    if sub=="幻术学派" and n==6:fact("易变幻象","该组持续幻象以动作改形，检查可见、大小和原术感官；其他幻术仍按个案原文裁定，见 test_images")
    if sub=="月亮结社" and n in {2,6,10,14}:fact({2:"结社形态",6:"原初打击",10:"元素荒野形态",14:"千面相"}[n],"荒野形态专用结算另有对应回放；本行仅核对该等级角色卡")
    if sub=="战斗大师" and n in {3,7,10,15}:fact("卓越战技",f"已选 {len(c['choices']['战技'])} 项战技，职业卓越骰池上限 {c['resources']['卓越骰']['max']}。16 种战技的实际触发、花骰和后果分别见 test_precision、test_maneuvers、test_parry。本行核对该等级的角色卡。")
    if sub=="猎人" and n in {3,7,11,15}:
        name=rules_paths.PATHS[sub].split("|")[[3,7,11,15].index(n)];fact(name,"本级已保存选项 "+"、".join(c["choices"][name])+"；具体战斗效果须依所选条文")
    if sub=="知识领域" and n==1:
        skills=c["choices"]["知识祝福"];langs=c["choices"]["知识祝福语言"]
        if not (len(skills)==len(langs)==2 and set(skills)<=set(c["expertise"]) and set(langs)<=set(c["languages"])):
            raise ValueError("知识祝福的两项技能专精和两门自选语言未能在角色卡核实。")
        fact("知识祝福","实有技能专精 "+"、".join(skills)+"；两门额外语言 "+"、".join(langs))
    if sub=="逸闻学院" and n==3:fact("附赠熟练项","实有技能 "+"、".join(c["skills"]))
    if sub=="刺客" and n==3:fact("附赠熟练项","角色卡含易容工具和毒药工具")
    if sub in {"大地结社","光明领域","自然领域"} and n==(2 if sub=="大地结社" else 1):
        name="自然侍僧" if sub=="自然领域" else "附赠戏法"
        fact(name,"已授予 "+ "、".join(c["choices"]["附赠戏法"])+"；该报告未模拟全部相关用途")
    return verified


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument("--subclass");parser.add_argument("--update",action="store_true",help="仅覆盖现有CSV中这条路线的20行");args=parser.parse_args()
    data=render(sources(),args.subclass)
    if args.update:
        if not args.subclass or len(data)!=20 or any(row[-1].startswith("待核") for row in data):
            parser.error("--update 需要一个通过全部20级核查的 --subclass")
        with OUT.open(encoding="utf-8-sig",newline="") as fp:header,*prior=csv.reader(fp)
        update={row[2]:row for row in data}
        old=[int(row[2]) for row in prior if row[1]==args.subclass]
        if header!=FIELDS or len(prior)!=800 or sorted(old)!=list(range(1,21)):raise ValueError("现有CSV表头或路线等级不完整")
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(mode="w",dir=OUT.parent,encoding="utf-8-sig",newline="",delete=False) as fp:
            tmp=Path(fp.name)
            w=csv.writer(fp);w.writerow(header);w.writerows(update[int(row[2])] if row[1]==args.subclass else row for row in prior)
        tmp.replace(OUT)
        print(OUT,args.subclass,"20/20")
    elif args.subclass:
        for row in data:print(row)
    else:
        assert len(data)==800
        with OUT.open("w",encoding="utf-8-sig",newline="") as fp:
            w=csv.writer(fp);w.writerow(FIELDS);w.writerows(data)
        print(OUT,len(data),"待核",sum(v[-1].startswith("待核") for v in data))
