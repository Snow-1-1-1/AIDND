"""Look up the rule for an ability check before deciding and rolling it."""
import re

from books import library
from books.catalog import SKILL,SKILL_ALIAS

CHECK="phb:r174-218"
CONTEST="phb:r174-701"
ACTOR="phb:r165-1077"
SAVE="phb:r179-423"
VARIANT="phb:r175-100"
PASSIVE="phb:r175-511"
TOOL="phb:r154-0"
ABILITY={"str":"phb:r175-1471","dex":"phb:r176-723","con":"phb:r177-1264",
         "int":"phb:r177-1764","wis":"phb:r178-470","cha":"phb:r178-1555"}
LABELS=dict(zip(("力量","敏捷","体质","智力","感知","魅力"),ABILITY))
ACT=re.compile(r"检定|掷骰|投骰|判定|骰子|掷一次|测试谁|看谁|比试")
OPPOSE=re.compile(r"(?:双方|我们(?:两人)?|二人|两人|各自).{0,17}(?:各掷|各投|各自掷|各作.{0,6}检定|对抗检定)|对抗检定|同时.{0,6}(?:抢|争夺)|比(?:一比|一次)?(?:掰手腕|扳手腕)|(?:掰|扳)手腕.{0,7}(?:谁|比)|一边.{0,10}顶住.{0,10}另一边")
GRAPPLE=re.compile(r"擒抱(?!藤|者)|(?:抓住|抱住|按住).{0,18}(?:留在原地|不让.{0,4}(?:逃|走|动)|挣脱|躲开)")
ESCAPE=re.compile(r"(?:我(?:要|想)?|我来)?(?:试着|尝试)?(?:用(?:力量|敏捷)?[（(]?(?P<skill>运动|体操|特技|杂技)[）)]?)?(?:挣脱|逃脱)(?:(?:他|她|它|对方)的)?(?:擒抱|抓握)?[。！!]?")
VOICE_MIMIC=r"(?:模仿|假扮|冒充).{0,14}(?:声音|嗓音|说话口吻)|(?:听出|辨认|分辨).{0,12}模仿"
SITUATIONS=(
    (VOICE_MIMIC,(ACTOR,CONTEST,CHECK,ABILITY["cha"],ABILITY["wis"])),
    (r"保持平衡|稳住平衡|走钢丝|沿.{0,12}窄(?:木)?梁|湿滑.{0,8}(?:窄梁|木梁)",("phb:r176-723",)),
    (r"攀爬|游过.{0,6}(?:急流|河水)|逆流游|匍匐前进",("phb:r182-580","phb:r175-1471")),
    (r"助跑.{0,12}跳|立定跳|跳远|跳高|跳过.{0,6}(?:沟|裂缝|断口)",("phb:r182-786",)),
    (r"辨认.{0,9}(?:谎话|谎言)|判断.{0,8}(?:撒谎|说谎)|观察.{0,6}肢体语言",("phb:r178-470",)),
    (r"听音|辨听|侧耳分辨|分辨.{0,6}(?:声音|节奏)",("phb:r178-470","phb:r178-813")),
    (r"循着.{0,7}(?:足迹|脚印)|查找.{0,5}密门|寻找.{0,7}隐藏物件",("phb:r178-813",)),
    (r"(?:辨认|检查|观察|勘查|检视|比对).{0,10}(?:水纹|水势|水底泥沙|下脚处)|(?:勘察|勘查|辨别).{0,7}(?:可走的路线|涉水路线)",(CHECK,ABILITY["wis"],"phb:r178-813")),
)


def skill_ref(skill):
    return "phb:r178-813" if skill in ("察觉","求生") else ABILITY[SKILL[skill]]


def inspect_traces(text):
    clauses=[c.strip() for c in re.split(r"[。！？；，,;!?]",text) if c.strip()]
    look=r"(?:我)?(?:再|先)?(?:凑近|仔细|蹲下)?(?:检查|看看|观察|检视|察看|勘查|比对)"
    subject=r"(?:那块|这块|那道|这道|地上的|新铺的|那块新铺的)?(?:石板|灰浆|刻痕|脚印|泥印|石缝|边缘|痕迹)"
    return bool(clauses and all(re.fullmatch(look+subject+r"(?:上|里)?(?:有没有留下什么|有什么痕迹|有什么异常)?|(?:沿着|顺着)"+subject+r"看一圈",c) for c in clauses))


def anticipated(text):
    ids=[]
    from engine import ability_generation as initial
    if initial.TOPIC.search(text):
        ids.extend((initial.GENERATE,initial.MODIFIERS))
        if "购点" in text:ids.extend((initial.VARIANT,initial.COST_TABLE))
    from engine import rules_group_checks as group
    if group.WORD.search(text):ids.append(group.SOURCE)
    if group.shared_task(text):ids.extend((group.SOURCE,group.COOP,CHECK))
    from engine import rules_help
    if rules_help.WORDS.search(text) or re.search(r"团队合作|合作检定",text):ids.extend(rules_help.REFS)
    if OPPOSE.search(text):ids.append(CONTEST)
    if GRAPPLE.search(text) or ESCAPE.fullmatch(text.strip()):
        ids.extend(("phb:p195-s8:1","phb:p290-s5:1",CONTEST,CHECK,ABILITY["str"],ABILITY["dex"]))
    for pattern,refs in SITUATIONS:
        if re.search(pattern,text):ids.extend(refs)
    if inspect_traces(text):ids.extend((CHECK,ABILITY["int"],skill_ref("察觉")))
    if ACT.search(text):
        ids.append(SAVE if "豁免" in text else CHECK)
        ids.extend(ABILITY[key] for word,key in LABELS.items() if word in text)
        for name in (*SKILL,*SKILL_ALIAS):
            if re.search(r"(?:[（(]|(?:掷|做|用)(?:一次)?|^)" +name+r"(?:[)）]|检定)|"+name+r"检定",text):
                ids.append(skill_ref(SKILL_ALIAS.get(name,name)))
        if "被动" in text:ids.append(PASSIVE)
    return list(dict.fromkeys(ids))


def simple_check(text):
    if GRAPPLE.search(text) or re.search(VOICE_MIMIC,text):return False
    return inspect_traces(text) or bool(ACT.search(text) and any(re.search(pattern,text) for pattern,_ in SITUATIONS)
                and not re.search(r"然后|接着|同时|施法|施放|施展|法术|装备|消耗|交易|攻击|激励|战斗|工具|豁免|对抗",text))


def for_side(op):
    if op.get("save"):return [SAVE]
    ability=op.get("ability","wis");skill=SKILL_ALIAS.get(op.get("skill"),op.get("skill"))
    refs=[CHECK]
    if ability in ABILITY:refs.append(ABILITY[ability])
    if skill in SKILL:
        refs.append(skill_ref(skill))
        if SKILL[skill]!=ability:refs.append(VARIANT)
    if op.get("tool"):refs.append(TOOL)
    if op.get("impersonating") and ability=="cha" and skill in ("表演","欺瞒"):
        refs.append(ACTOR)
    elif re.search(VOICE_MIMIC,str(op.get("reason",""))):
        refs.append(ACTOR)
    if op.get("passive"):refs.append(PASSIVE)
    return list(dict.fromkeys(refs))


def read_for_plan(ctx,sources,ops):
    """A newly inferred kind of check gets its actual source before the final ruling."""
    needed=[]
    for op in ops:
        if op.get("op")=="group_check":
            from engine import rules_group_checks as group
            needed.extend([group.SOURCE,*for_side(op)])
        if op.get("op")=="check":needed.extend(for_side(op))
        if op.get("op")=="contest":
            needed.extend([CONTEST,*for_side(op)])
            if isinstance(op.get("opponent"),dict):needed.extend(for_side(op["opponent"]))
    return supply(ctx,sources,needed)


def supply(ctx,sources,needed):
    excerpts=ctx.setdefault("资料摘录",[])
    seen={h["id"] for h in excerpts}
    indexed={h["id"] for h in sources}
    added=[]
    for ref in dict.fromkeys(needed):
        if ref in seen and ref in indexed:continue
        hit=library.read(ref)
        if hit:
            if ref not in indexed:sources.append(hit)
            if ref not in seen and excerpts is not sources:excerpts.append(hit)
            added.append(ref)
    return added


def proof(op,hits,*,private=False):
    """Quote the actual paragraph for the rolled skill or the contested comparison."""
    if op.get("hidden") and not private:return []
    skill=SKILL_ALIAS.get(op.get("skill"),op.get("skill"))
    if op.get("op")=="contest":
        refs=[(CONTEST,"参与对抗")]
        if re.search(VOICE_MIMIC,str(op.get("reason",""))):
            refs.append((ACTOR,"前提是你必须听"))
    elif op.get("op") in {"check","group_check"}:
        refs=[(SAVE,"豁免检定或简称")] if op.get("save") else [(CHECK,"每当需要进行属性检定")]
        if op["op"]=="group_check":
            from engine import rules_group_checks as group
            refs.insert(0,(group.SOURCE,"进行团"))
        if not op.get("save"):
            if skill in SKILL:
                refs.append((skill_ref(skill),skill+" "))
                if op.get("ability","wis")!=SKILL[skill]:refs.append((VARIANT,""))
            elif op.get("ability","wis") in ABILITY:refs.append((ABILITY[op.get("ability","wis")],""))
            if op.get("tool"):refs.append((TOOL,""))
            if op.get("passive"):refs.append((PASSIVE,""))
    else:return []
    by_id={h["id"]:h for h in hits}
    result=[]
    for ref,anchor in refs:
        hit=by_id.get(ref)
        if not hit:continue
        body=hit["text"];start=body.find(anchor) if anchor else -1
        if start<0:start=body.find("\n",body.find("\n")+1)+1
        cut=body.find("。",start)
        if 0<cut-start<30:cut=body.find("。",cut+1)
        if ref==ACTOR and (detected:=body.find("便会意识到",start))>=0:cut=body.find("。",detected)
        if ref==CONTEST and (tie:=body.find("如果结果出现平局",start))>=0:cut=body.find("。",tie)
        if op.get("op")=="group_check" and ref==group.SOURCE and (threshold:=body.find("否则团体检定失败",start))>=0:cut=body.find("。",threshold)
        end=min(len(body),start+350,cut+1 if cut>=start else len(body))
        quote=body[start:end].strip()
        if quote:result.append({"id":ref,"title":hit["title"],"quote":quote})
    return result


def public_receipts(plan,ops,skill_ops,hits):
    hidden=[o for o in skill_ops if o.get("hidden")]
    if not hidden:return
    if len(hidden)==len(skill_ops) and all(o["op"] in {"check","contest","group_check","group_join","advance"} for o in ops):
        plan["verified"]=[];plan["citations"]=[]
        return
    def articles(check):
        if check["op"]=="group_check":
            from engine import rules_group_checks
            return {rules_group_checks.SOURCE,*for_side(check)}
        if check["op"]=="contest":return {CONTEST,*for_side(check),*for_side(check.get("opponent",{}))}
        return set(for_side(check))
    secret=set().union(*(articles(o) for o in hidden))
    visible=[o for o in skill_ops if not o.get("hidden")]
    shared={o.get("source") for o in ops if not o.get("hidden")}
    for o in visible:shared.update(articles(o))
    # Two different skills can share a printed paragraph. Replace any selected
    # quotation from that paragraph with the public skill's own sentence.
    public_quotes={p["id"]:p for o in visible for p in proof(o,hits)}
    keep=lambda ref:ref not in secret or ref in shared
    plan["verified"]=[public_quotes.get(p["id"],p) if p["id"] in secret else p for p in plan.get("verified",[]) if keep(p["id"])]
    plan["citations"]=[ref for ref in plan.get("citations",[]) if keep(ref)]
