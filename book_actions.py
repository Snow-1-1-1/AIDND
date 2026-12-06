"""Generic, source-bound operations for procedures outside the character tables."""
import re
import unicodedata

OPS = {"book_table","book_progress","book_binding","book_option","attune","unattune","wear_magic","charges","pearl_of_power","staff_self_armor","staff_mage_armor","staff_shield","drink_healing_potion"}
SCHEMA = """
卷轴和充能物品施法用cast(item=背包中的确切物品,spell=施展的法术,rank=可选升环)，不用另扣充能或法术位。
喝治疗药水或给队友喂药用 drink_healing_potion，actor 持药并使用动作，target 为自己或能接触到的队友，item 为背包中确切的药水名称，source 为城主指南第140页治疗药水表或普通治疗药水的战役附录条目。
使用防护法杖施放法师护甲用 staff_mage_armor，target 为可触及的自愿目标，给他人施放时填 willing_targets，item 为防护法杖，source 为战役附录物品原文。这个动作自行扣除充能。防护法杖施放护盾术用 staff_shield，消耗动作和2充能。
法力再生珍珠用 pearl_of_power，item 为法力再生珍珠，source 取物品条文，rank 选择已消耗法术位的原环阶。兼职角色选择契约位时填 pact:true。命令语、动作与黎明次数由引擎核对。
读书操作均需要source=本轮实际查到的原文id。book_table：table为原文骰表的表头（如温度），由后端选行掷骰；hidden=true用于主持暗表。
book_option：只有玩家明确提出采用或停用书内可选规则时才提交 name、enabled（布尔）、quote（具体条文）、source；在后续检定中先确认该规则已开启。击杀经验和角色数据始终依既定游戏设置结算。
book_progress：actor、name、delta（带符号整数）、unit、reason、quote（逐字支撑本次变更的条文）；维护条文要求的特殊进度或次数，不能修改金币、经验、职业资源或生命值。
book_binding：针对书中有规则且会影响后续场景的契约、诅咒、魔法物品特性或世界条件，保存其适用范围和解除条件。subject取在场角色位或当前地点/物件确切名称，name、trigger、consequence、end_condition、reason、quote逐字规则、minutes（有定时才填）。 mode:'end'仅依已满足的解除条件结束同名记录。绑定仅提供后续裁定的事实，数值变化仍用本引擎操作。
attune/unattune：actor、item（背包的确切魔法物品）、source（物品自己条文）， spend_short_rest 默认为true，为专注同调经过一小时，不能和另一个同调合并；若刚完成同一短休传false。wear_magic：actor,item,source,worn（布尔）表示着装/卸下饰品。charges：actor,item,source,amount（使用正整数充能）或 mode:'dawn' / 'dusk'（按物品条文在黎明 / 黄昏恢复）；数值和骰式读取物品条文。
"""

def norm(v):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",str(v))).casefold()


POTION_TABLE="dmg:r140-923"


def healing_potion_row(text,item):
    if not re.fullmatch(r"(?:高等|强效|极效)?治疗药水",item):return None
    return re.search(r"^"+re.escape(item)+r"[ \t]+(?:[a-z]+[ \t]+)?\S+[ \t]+(\d+d\d+\+\d+)$",text,re.M)


def finish_binding(state,key,reason,at=None):
    row=state["book_bindings"].pop(key)
    state.setdefault("book_history",[]).append({**row,"ended":state["minutes"] if at is None else at,"ended_by":reason})


def expire_bindings(state):
    for key,row in list(state.get("book_bindings",{}).items()):
        if row.get("until") is not None and row["until"]<=state["minutes"]:
            finish_binding(state,key,"持续时间结束",row["until"])


def worn_properties(hit,need):
    compact=norm(hit["text"])
    spec={"requires_attunement":need,"source":hit["id"]}
    bonus=re.search(r"(?:你的)?ac(和豁免(?:检定)?)?(?:获得|具有|得到)\+(\d+)加值",compact)
    if bonus:
        spec["AC"]=int(bonus[2])
        if bonus[1]:spec["save"]=int(bonus[2])
    spec["unarmored"]="没有穿着护甲也没有使用盾牌" in compact
    if save:=re.search(r"豁免(?:检定)?(?:获得|具有|得到)\+(\d+)加值",compact):spec["save"]=int(save[1])
    if speed:=re.search(r"速度(?:增加|提高|加快)(\d+)(?:英)?尺",compact):spec["speed"]=int(speed[1])
    spec["resists"]=re.findall(r"(心灵|光耀|毒素|寒冷|火焰|力场|死灵|雷鸣|闪电|强酸)(?:伤害)?(?:具有|获得|拥有)?抗性",compact)
    from rules_statblocks import STATS
    if save:=re.search(r"((?:(?:力量|敏捷|智力|体质|感知|魅力)[、和或,]*)+)豁免检定上?具有优势",compact):
        spec["save_stats"]=[v for n,v in STATS.items() if n in save[1]]
    if "豁免检定" in compact and "避免或结束" in compact and "优势" in compact:
        spec["save_conditions"]=[n for n in ("麻痹","束缚","恐慌","中毒") if n in compact.replace("限制","束缚")]
    return spec


def magic_bonus(card, stat):
    worn=card.get("worn_magic",{})
    for spec in worn.values():
        if "unarmored" not in spec and spec.get("source"):
            import library
            hit=library.read(spec["source"])
            if hit:spec.update(worn_properties(hit,spec["requires_attunement"]))
    return sum(spec.get(stat,0) for name,spec in worn.items()
               if card.get("inventory",{}).get(name,0)>0 and
               (not spec.get("unarmored") or not (card.get("armor") or card.get("shield"))) and
               (not spec["requires_attunement"] or name in card.get("attuned",[])))

def attunement_requirement(descriptor):
    clause=re.search(r"\((?:须|需|需要)([^()]*?)同调\)",norm(descriptor))
    return clause[1] if clause else ""


def check_requirement(card,requirement,out):
    import rules
    jobs=card.get("class_levels") or {card.get("class"):card.get("level",0)}
    device=jobs.get("游荡者",0)>=13 and card.get("subclasses",{}).get("游荡者")=="盗贼"
    requirement=requirement.replace("魔契师","邪术师")
    applicable=[j for j in rules.CLASS if j in requirement]
    if "诗人" in requirement:applicable.append("吟游诗人")
    if applicable and not device:rules.require(any(j in jobs for j in applicable),"不满足该物品的职业先决条件")
    if "矮人" in requirement and not device:rules.require("矮人" in card["race"],"该物品要求矮人同调")
    if "精灵或半精灵" in requirement and not device:rules.require("精灵" in card["race"],"该物品要求精灵或半精灵同调")
    if "中立善良" in requirement:rules.require(card.get("alignment")=="中立善良","该物品要求中立善良阵营")
    for alignment in ("善良","邪恶"):
        if alignment+"阵营生物" in requirement:
            rules.require(card.get("alignment","").endswith(alignment),f"该物品要求{alignment}阵营")
    if "非守序" in requirement:
        alignment=card.get("alignment")
        rules.require(alignment in rules.dmg_options.ALIGNMENTS and not alignment.startswith("守序"),"该物品要求已确定的非守序阵营")
    minimum=re.search(r"(\d+)级",requirement)
    if minimum and not device:rules.require(card["level"]>=int(minimum[1]),"不满足该物品的等级先决条件")
    if "施法者" in requirement:rules.require(rules.build.has_spell(card),"须具备施法能力")
    if device and (applicable or "矮人" in requirement or "精灵或半精灵" in requirement or minimum):
        out.append("使用魔法装置允许忽略该物品的职业、种族和等级要求（玩家手册第97页）。")


def service_attunement(state):
    import rules
    for key,card in state["party"].items():
        for item in list(card.get("attuned",[])):
            meta=card.setdefault("attunement_details",{}).setdefault(item,{})
            if "requirement" not in meta:
                import library
                sid=rules.divination.item_source(item,library._ready)
                hit=library.read(sid) if sid else None
                meta["requirement"]=attunement_requirement("".join(hit["text"].splitlines()[:6])) if hit else ""
            try:check_requirement(card,meta.get("requirement",""),[])
            except ValueError:
                card["attuned"].remove(item)
                rules.recalc_ac(card)
                continue
            if card.get("inventory",{}).get(item):meta.pop("away",None);continue
            distances=[]
            for other,holder in state["party"].items():
                if holder["inventory"].get(item):
                    a,b=(rules.divination.where(state,k) for k in (key,other))
                    distances.append(rules.exploration_magic.known_distance(a,b) if a is not None and b is not None else None)
            for row in state.get("ground_items",[]):
                if row.get("item")==item and row.get("location")==rules.divination.scene(state):
                    distances.append(rules.exploration_magic.known_distance(rules.divination.where(state,key),row.get("position")))
            if distances and any(d is not None and d<=100 for d in distances):meta.pop("away",None)
            elif state["minutes"]-meta.setdefault("away",state["minutes"])>=1440:
                card["attuned"].remove(item)
                rules.recalc_ac(card)


def tables(text):
    result=[]
    header=re.compile(r"^\s*(\d*)d(4|6|8|10|12|20|100|%)\s+([^\d].{0,90})$",re.I)
    row=re.compile(r"^\s*(\d{1,3})(?:\s*[~～–—\-至]\s*(\d{1,3}))?\s+(.+)$")
    lines=text.splitlines()
    for i,line in enumerate(lines):
        match=header.match(line)
        if not match: continue
        count=int(match[1] or 1); sides=int(match[2].replace("%","100"))
        first=count; last=count*sides; expected=first; rows=[]
        for raw in lines[i+1:]:
            if raw.startswith("〔PDF p") or not raw.strip(): continue
            cell=row.match(raw)
            if not cell:
                if rows and not header.match(raw):
                    rows[-1][2]+=" "+raw.strip()
                    continue
                break
            lo=int(cell[1]);hi=int(cell[2] or cell[1])
            lo=100 if lo==0 and sides==100 else lo
            hi=100 if hi==0 and sides==100 else hi
            if lo!=expected or hi<lo or hi>last:break
            rows.append([lo,hi,cell[3].strip()]);expected=hi+1
            if hi==last:break
        if expected==last+1: result.append((match[3].strip(),count,sides,rows))
    return result


def apply(state,op,out,sources):
    import rules
    hit=next((s for s in sources if s.get("id")==op.get("source")),None)
    rules.require(hit is not None,"须先查到完整原文，再提交source")
    text=hit["text"];compact=norm(text);kind=op["op"]
    if kind=="book_option":
        name=rules.string(op.get("name"),"可选规则名",100)
        quote=rules.string(op.get("quote"),"所采用的规则",500)
        rules.require(hit["kind"] in ("dmg","phb") and norm(quote) in compact and len(norm(quote))>3,"需要本次查到的可选条文")
        enabled=op.get("enabled")
        rules.require(type(enabled) is bool,"须明确启用或停用")
        state.setdefault("book_options",{})[name]={"enabled":enabled,"source":hit["id"],"quote":quote}
        out.append(f"本团{'启用' if enabled else '停用'}{name}（{hit['title']}）。");return
    if kind=="book_binding":
        subject=rules.string(op.get("subject"),"影响的对象",90)
        name=rules.string(op.get("name"),"条文效果名",90)
        quote=rules.string(op.get("quote"),"持续规则依据",450)
        rules.require(len(norm(quote))>=4 and norm(quote) in compact,"持续规则依据须在原文中")
        key=subject+"/"+name
        ledger=state.setdefault("book_bindings",{})
        reason=rules.string(op.get("reason"),"实际发生的事件",240)
        if op.get("mode")=="end":
            rules.require(key in ledger,"没有可结束的有效规则")
            finish_binding(state,key,reason)
        else:
            duration=op.get("minutes")
            if duration is not None:
                rules.require(type(duration) in (float,int) and 0<duration<=52560000,"持续分钟须为有限正数")
            spell=op.get("concentration_spell")
            caster=op.get("actor","hero")
            if spell:
                rules.require(rules.actor(state,caster).get("concentration")==spell,"施法者必须在专注该法术")
            if hit["kind"]=="phb" and "施法时间" in text and re.search(r"(?:你(?:再次|再度)施[展放]该法术|你再施放此法术).{0,65}(?:该|此)法术(?:终止|结束)",compact):
                for prior in [k for k,b in ledger.items() if b["source"]==hit["id"] and b.get("actor")==caster]:
                    finish_binding(state,prior,"同一施法者再次施放")
            if key in ledger:finish_binding(state,key,"同名条件已更新")
            ledger[key]={"name":name,"subject":subject,"source":hit["id"],"quote":quote,"reason":reason,
                         "trigger":rules.string(op.get("trigger"),"触发条件",200),
                         "consequence":rules.string(op.get("consequence"),"规则影响",300),
                         "end_condition":rules.string(op.get("end_condition"),"结束条件",200),
                         "start":state["minutes"],"until":state["minutes"]+duration if duration else None,
                         "place":state.get("scene_location",""),"actor":op.get("actor","hero")}
            hero=state.get("party",{}).get("hero",{})
            if hero.get("id") and caster=="hero" and hit["kind"] in ("phb","dmg"):
                if not op.get("hidden"):
                    ledger[key].update(viewer=hero["id"],public_label=f"{subject} · {name}")
                elif op.get("cast_label")==name and name in hero.get("spells",[]):
                    ledger[key].update(viewer=hero["id"],public_label=name)
            if spell:ledger[key].update(caster=caster,concentration_spell=spell)
        if not op.get("hidden") and hit["kind"] in ("phb","dmg"):
            out.append(f"{subject}：{name}（{reason}）。")
        return
    if kind=="book_table":
        name=norm(op.get("table",""))
        if ":t-" in hit["id"]:
            from book_tables import roll_spec
            spec=roll_spec(hit["id"])
            rules.require(spec is not None,"该表按指定条件查列，无独立骰面。")
            choices=[spec]
        elif re.search(r"魔法物品表\s*[A-I]\b|Magic Item Table [A-I]\b",hit["title"],re.I):
            import library
            face=rules.dice(100)
            result=library.roll_table(hit["id"],face)
            faces=[face]
            if result.get("subdie"):
                subface=rules.dice(result["subdie"]);faces.append(subface)
                result=library.roll_table(hit["id"],face,subface)
            answer=result.get("subresult",result["text"])
            rules.record(state,out,f"{hit['title']}：{faces}，{answer}",faces,op.get("hidden",False),source=hit["id"],result=answer,place=state.get("scene_location",""))
            return
        else:
            choices=[t for t in tables(text) if name and name in norm(t[0])]
        rules.require(len(choices)==1,"需有唯一、覆盖完整数字范围的书表；请补查具体表头或相邻页")
        title,count,sides,rows=choices[0]
        faces=[rules.dice(sides) for _ in range(count)];total=sum(faces)
        answer=next(r[2] for r in rows if r[0]<=total<=r[1])
        rules.record(state,out,f"{title}：{count}d{sides} {faces} = {total}，{answer}",faces,
                     bool(op.get("hidden")) or hit["kind"]=="campaign",source=hit["id"],result=answer)
        return
    actor=op.get("actor","hero")
    card=rules.actor(state,actor)
    rules.require(actor in state["party"] and card["status"]=="alive","需要在场的存活队员")
    if kind=="book_progress":
        name=rules.string(op.get("name"),"规则进度",80);unit=rules.string(op.get("unit"),"单位",20)
        quote=rules.string(op.get("quote"),"进度依据",400)
        rules.require(len(norm(quote))>=4 and norm(quote) in compact,"进度依据必须逐字匹配原文")
        delta=rules.integer(op.get("delta"),-1000,1000,"变化")
        reason=rules.string(op.get("reason"),"造成变化的实际事件",160)
        table=card.setdefault("book_progress",{})
        tag=hit["id"]+"/"+name
        rec=table.setdefault(tag,{"name":name,"unit":unit,"value":0,"source":hit["id"]})
        rules.require(rec["unit"]==unit and rec["value"]+delta>=0,"单位不一致或目标没有足够的进度")
        rec["value"]+=delta;rec["last_event"]=reason
        out.append(f"{card['name']}的{name} {delta:+}，累计 {rec['value']} {unit}（{reason}）。");return
    item=rules.string(op.get("item"),"魔法物品",90)
    rules.require(kind=="unattune" or card["inventory"].get(item,0)>0,"背包里没有这件物品")
    heading=hit["title"].rsplit(" · ",1)[-1]
    from library import CAMPAIGN_ITEM_NAMES
    item_name=CAMPAIGN_ITEM_NAMES.get(item,item)
    if kind=="drink_healing_potion":
        dice=None
        if hit["id"]==POTION_TABLE:
            dice=healing_potion_row(text,item)
        elif item=="治疗药水" and "Potion of Healing" in heading:
            dice=re.search(r"饮用此药水后,你恢复(\d+d\d+\+\d+)点生命值",compact)
        rules.require(dice,"需要与背包内药水品质一致的恢复条文")
        target=op.get("target",actor)
        rules.require(target in state["party"],"需要指定一名队员")
        patient=state["party"][target]
        if target!=actor:
            start,end=(rules.divination.where(state,k) for k in (actor,target))
            rules.require(patient["status"]!="dead","死者需要复活")
            rules.require(start is not None and end is not None and rules.exploration_magic.separation(start,end)<=5,"需要靠近到能够接触受药者的位置")
        rules.spend(state,actor,"action")
        rules.process(state,dict(op="item",actor=actor,item=item,quantity=-1,reason="饮用治疗药水"),out,sources)
        rules.heal(patient,rules.damage_roll(state,dice[1],out,"治疗药水恢复"),out)
        if not state["combat"].get("active"):rules.clock(state,.1)
        return
    rules.require(any(norm(n) in norm(heading) for n in (item,item_name)),"请使用该物品自己的条目")
    descriptor="".join(line for line in text.splitlines()[:6] if not line.startswith("〔PDF"))
    need="同调" in descriptor
    attuned=card.setdefault("attuned",[])
    if kind=="wear_magic":
        worn=card.setdefault("worn_magic",{})
        if op.get("worn",True):
            rules.require(any(k in descriptor for k in ("戒指","斗篷","项链","护符","奇物","护腕")),"护甲、盾牌与武器使用equip操作")
            spec=worn_properties(hit,need)
            worn[item]=spec
        else:
            rules.require(item in worn,"尚未着装该物品")
            del worn[item]
        rules.recalc_ac(card)
        out.append(f"{card['name']}{'着装' if item in worn else '卸下'}{item}，AC {card['ac']}。");return
    if kind in ("attune","unattune"):
        if kind=="attune":
            rules.require(need and all(CAMPAIGN_ITEM_NAMES.get(n,n)!=item_name for n in attuned) and len(attuned)<3,"需要可同调、尚未同调的物品和空闲的同调位")
            requirement=attunement_requirement(descriptor)
            check_requirement(card,requirement,out)
        else:
            rules.require(item in attuned and "诅咒" not in text,"物品未同调或诅咒阻止自愿解除")
            rules.require(item!="月刃","按月刃条文，同调持续至持有者死亡或武器被摧毁。")
        if op.get("spend_short_rest",True):
            rules.process(state,{"op":"rest","kind":"short"},out,sources)
        rules.require(card.get("attunement_rest")!=state["minutes"],"一次短休只能专注一件物品")
        if not op.get("spend_short_rest",True):
            rules.require(card.get("last_short_rest_at")==state["minutes"],"须刚完成同一段短休")
        card["attunement_rest"]=state["minutes"]
        if kind=="attune":
            for other in state["party"].values():
                if other is not card and item in other.get("attuned",[]) and not other["inventory"].get(item):
                    other["attuned"].remove(item)
                    rules.recalc_ac(other)
            attuned.append(item)
            card.setdefault("attunement_details",{})[item]={"requirement":requirement}
        else: attuned.remove(item)
        rules.recalc_ac(card)
        out.append(f"{card['name']}{'完成' if kind=='attune' else '解除'}与{item}的同调。");return
    recovering=kind=="charges" and op.get("mode") in ("dawn","dusk")
    if not recovering:
        rules.require(not need or item in attuned,"需要先完成同调")
    if kind in ("staff_self_armor","staff_mage_armor","staff_shield"):
        spell="护盾术" if kind=="staff_shield" else "法师护甲"
        rules.require(item=="防护法杖" and item in attuned and spell in text and "Staff of Defense" in heading,"需要已同调的防护法杖及附录原文")
        if kind in ("staff_self_armor","staff_shield"):
            rules.require(op.get("target",actor)==actor and op.get("targets",[]) in ([],[actor]),"这次施法只针对自己")
        rules.require(item in card.get("hands",{}).values(),"须先手持防护法杖")
        lists=rules.tables()[0]
        jobs=set(card["class_levels"])
        if any(sub in ("奥法骑士","诡术师") for sub in card.get("subclasses",{}).values()):jobs.add("法师")
        rules.require(any(spell in lists.get(job,{}) for job in jobs),f"{spell}须在持用者的职业法术列表中")
        rules.require(not rules.rage.active(card) and not rules.forms.active(card),"当前形态或狂暴状态无法用法杖施法")
        rules.spend(state,actor,"action")
        if not state["combat"].get("active"):rules.clock(state,.1)
        if kind=="staff_shield":
            rules.grant_shield(state,card)
            out.append(f"{card['name']}施放护盾术，当前 AC {card['ac']}，持续到自己下回合开始。")
        else:
            rules.mage_armor.protection(state,actor,{k:op[k] for k in ("target","targets","willing_targets","willing") if k in op},out,None)
        update_charges(state,{**op,"mode":"spend","amount":2 if kind=="staff_shield" else 1},card,item,compact,out)
        return
    if kind=="pearl_of_power":
        rules.require(item=="法力再生珍珠" and item in attuned,"需要已同调的法力再生珍珠")
        day=int(state["minutes"]//1440)
        rules.require(card.get("pearl_used_day")!=day,"珍珠须等到次日黎明才能再次启动")
        rules.require("沉默" not in rules.conditions.all_names(card) and rules.silence.sound_reaches(state,actor,actor),"沉默术阻止说出珍珠的命令语")
        rank=rules.integer(op.get("rank"),1,9,"已消耗法术位的环阶")
        restored=min(rank,3)
        if op.get("pact") and list(card["class_levels"])!=["邪术师"]:
            pact=card.get("pact",{})
            rules.require(pact.get("rank")==rank and pact["remaining"]+pact.get("pearl_converted",0)<pact["max"],"没有该环阶可恢复的已消耗契约位")
            rules.spend(state,actor,"action")
            if restored==rank:pact["remaining"]+=1
            else:
                pact["pearl_converted"]=pact.get("pearl_converted",0)+1
                pact["pearl_slots"]=pact.get("pearl_slots",0)+1
            card["pearl_used_day"]=day
            out.append(f"{card['name']}以法力再生珍珠恢复一个 {restored} 环契约位。")
            return
        slots=card["slots"];maximum=card["slot_max"]
        converted=card.get("pearl_converted",{}).get(str(rank),0)
        rules.require(rank<=len(maximum) and slots[rank-1]-rules.build.flexible_slots(card,rank)+converted<maximum[rank-1],"该环阶没有可恢复的已消耗法术位")
        rules.spend(state,actor,"action")
        slots[restored-1]+=1
        if rank>3:
            card.setdefault("pearl_converted",{})[str(rank)]=converted+1
        if list(card["class_levels"])==["邪术师"] and card.get("pact"):
            card["pact"]["remaining"]=slots[card["pact"]["rank"]-1]
        card["pearl_used_day"]=day
        out.append(f"{card['name']}说出法力再生珍珠的命令语，恢复一个 {restored} 环法术位。")
        return
    rules.require(item!="公羊戒指" or op.get("mode")=="dawn","公羊戒指用 ram_ring 一次结算充能、攻击或破物检定")
    return update_charges(state,op,card,item,compact,out)


def casting_item(card,op,spell):
    import rules as r
    import library
    item=op.get("item") or ""
    if not isinstance(item,str) or not any(word in item for word in ("卷轴","法杖","魔杖")):return None
    scroll="卷轴" in item
    lists=r.tables()[0]
    jobs=[job for job in card.get("spellbooks",{}) if spell in r.spells_for(r.build.book_view(card,job))]
    levels=[pool[spell] for pool in lists.values() if spell in pool]
    r.require(levels and card["inventory"].get(item,0)>0,"物品或法术未登记")
    level=min(levels)
    ability=r.CASTER.get(jobs[0],"int") if jobs else "int"
    if scroll:
        from spell_copy import written_spells
        kind,contents=written_spells(item)
        r.require(jobs and kind=="scroll" and contents==(spell,),"须持有记载本职法术的对应卷轴")
        return {"scroll":True,"level":level,"rank":level,"ability":ability,"dc":(13,13,13,15,15,17,17,18,18,19)[level]}
    hits=library.lookup(item,["campaign"],4)
    hit=next((h for h in hits if re.match(r"^#+\s*"+re.escape(item)+r"(?=\s|$)",h["text"])),None)
    if not hit:
        ref=r.divination.item_source(item,library._ready)
        hit=library.read(ref) if ref else None
    if not hit or "充能" not in hit["text"]:return None
    body=norm(hit["text"]).replace("*","")
    r.require(spell in body,"物品条文未授予该法术")
    r.require(item in card.get("hands",{}).values(),"须持握施法物品")
    if "同调" in body.split("---")[0]:r.require(item in card.get("attuned",[]),"须先与物品同调")
    if "职业" in body and "列表" in body:r.require(jobs,"法术不在职业列表内")
    fixed=re.search(re.escape(spell)+r"\((?:消耗)?(\d+)(?:次|发)?充能(?:[,;，；][^)]*?dc(\d+).*?)?\)",body)
    rank=r.integer(op.get("rank",level),level,9,"物品施法环阶")
    scaling="每多消耗1发充能" in body
    r.require(fixed or scaling and ("施展法术"+spell in body or "施展"+spell in body),"未找到该法术的充能费用")
    r.require(rank==level or scaling,"物品不支持升环")
    return {"level":level,"ability":ability,"rank":rank,"cost":int(fixed[1]) if fixed else 1+rank-level,
            "dc":int(fixed[2]) if fixed and fixed[2] else None,"source":hit["id"],"body":body}


def recharge_rule(compact):
    return re.search(r"(黎明|黄昏)(?:时)?(?:每天)?(?:恢复|重新获得)(\d+d\d+(?:[+-]\d+)?|\d+)",compact)


def recharge_items(state,start,out):
    import library
    import rules
    end=state["minutes"]
    if start//720==end//720:return
    entries=[(item,charge,True) for card in state["party"].values()
             for item,charge in card.get("item_charges",{}).items() if card.get("inventory",{}).get(item)]
    entries.extend((row["item"],row["item_charge"],False) for row in state.get("ground_items",[])
                   if "item_charge" in row and "item" in row)
    for item,charge,carried in entries:
        if not isinstance(charge,dict) or not {"remaining","max"}<=charge.keys():continue
        source=charge.get("source")
        if source:hit=library.read(source)
        elif item in ("蜘蛛法杖","防护法杖","魔法飞弹魔杖"):
            hits=library.lookup(item,["campaign"],1)
            hit=hits[0] if hits else None
        else:continue
        regen=recharge_rule(norm(hit["text"])) if hit else None
        if not regen:continue
        offset=720 if regen[1]=="黄昏" else 0
        first=int((start-offset)//1440)
        last=int((end-offset)//1440)
        for day in range(max(first,charge.get("day",first))+1,last+1):
            charge["day"]=day
            if charge["remaining"]>=charge["max"]:
                charge["day"]=last
                break
            if carried:
                amount=rules.damage_roll(state,regen[2],out,item+"·"+regen[1]+"充能恢复")
            else:
                amount,_=rules.roll_expr(regen[2])
            charge["remaining"]=min(charge["max"],charge["remaining"]+amount)
            if carried:out.append(f"{item}剩余充能 {charge['remaining']}/{charge['max']}。")


def update_charges(state,op,card,item,compact,out):
    import rules
    match=re.search(r"(?:有|具备)(\d+)(?:发|次|点|个)?充能",compact)
    rules.require(match is not None,"此条目未确认充能上限")
    cap=int(match[1])
    regen=recharge_rule(compact)
    dusk=bool(regen and regen[1]=="黄昏")
    # The campaign clock already counts dawns in 1440-minute intervals.
    day=int((state["minutes"]-(720 if dusk else 0))//1440)
    charge=card.setdefault("item_charges",{}).setdefault(item,{"remaining":cap,"max":cap,"day":day})
    if op.get("source"):charge["source"]=op["source"]
    if op.get("mode") in ("dawn","dusk"):
        phase="黄昏" if dusk else "黎明"
        rules.require(regen and op["mode"]==("dusk" if dusk else "dawn") and day>charge["day"],
                      f"须经过新的{phase}且条文给出了恢复骰式")
        n=rules.damage_roll(state,regen[2],out,"充能恢复")
        charge.update(remaining=min(cap,charge["remaining"]+n),day=day)
    else:
        amount=rules.integer(op.get("amount"),1,charge["remaining"],"消耗充能");charge["remaining"]-=amount
        if not charge["remaining"] and re.search(r"(?:充能耗尽|最后一[发个次]充能(?:点)?).{0,24}d20",compact) and re.search(r"(?:化为|摧毁|毁灭)",compact):
            face=rules.dice(20);rules.record(state,out,f"充能耗尽：d20 [{face}]",[face])
            if face==1 and re.search(r"(?:骰值为|结果为|如果是)1",compact):
                attuned=card.get("attuned",[])
                if item in attuned:attuned.remove(item)
                card.get("worn_magic",{}).pop(item,None)
                del card["item_charges"][item]
                rules.process(state,dict(op="item",actor=op.get("actor","hero"),item=item,
                              quantity=-1,reason="末次充能掷出1，物品按条文毁坏"),out,[])
                rules.recalc_ac(card)
                out.append(f"{item}耗尽充能后毁坏。");return
    out.append(f"{item}剩余充能 {charge['remaining']}/{cap}。")


from functools import lru_cache

@lru_cache(maxsize=2048)
def named_equipment(name,db_path,signature):
    """Only indexed item headings establish an equipment identity."""
    import library
    import rules as r
    import sqlite3
    from contextlib import closing
    if not name or not db_path.is_file():return {}
    with closing(sqlite3.connect(db_path)) as db:
        rows=db.execute("SELECT id FROM passages WHERE kind='campaign' AND title LIKE ? UNION ALL SELECT id FROM records WHERE kind='dmg' AND title LIKE ?",(("% · "+name+"%"),)*2).fetchall()
    for sid, in rows:
        hit=library.read(sid)
        if not hit:continue
        lines=hit["text"].splitlines()
        if hit["kind"]=="campaign":
            if not library.adventure_item_entry(hit) or not re.match(r"^#+\s*"+re.escape(name)+r"(?:\s|$)",lines[0]):continue
        elif not r.divination.item_record(hit) or r.divination.heading(hit)!=name:continue
        desc=norm("".join(lines[:5])).replace("*","")
        base=re.search(r"(武器|护甲|轻甲|中甲|重甲)\(([^)]+)\)",desc)
        if not base:continue
        text=norm(hit["text"])
        bonus=re.search(r"(?:攻击(?:检定)?和伤害(?:掷骰|骰|检定)?|ac)[^。]{0,18}\+(\d+)(?:的)?加值",text)
        types=r"(异怪|不死生物|植物|龙类|邪魔)"
        extra=re.search(types+r"[^。]{0,15}额外(?:的|造成)?(\d+d\d+)点?(..)(?:伤害|damage)",text)
        maximum=re.search(r"攻击"+types+r"[^。]+最大伤害",text)
        return {"base":base[2],"bonus":int(bonus[1]) if bonus else 0,"need":"同调" in desc,
                "extra":extra.groups() if extra else None,"maximum":maximum[1] if maximum else None,
                "lit_only":"在发光时" in text,"dragon_breath":"吐息武器" in text and "豁免检定优势" in text}
    return {}

def equipment(name):
    import library
    return named_equipment(name,library.DB,library._ready)

def active_worn(card):
    for name,spec in card.get("worn_magic",{}).items():
        if not card.get("inventory",{}).get(name) or spec.get("requires_attunement") and name not in card.get("attuned",[]):continue
        if spec.get("unarmored") and (card.get("armor") or card.get("shield")):continue
        yield spec

def save_advantage(card,stat,context):
    ctx=context or {}
    if ctx.get("breath") and ctx.get("source_type") in ("龙","龙类"):
        armor=card.get("armor")
        spec=equipment(armor)
        if spec.get("dragon_breath") and (not spec["need"] or armor in card.get("attuned",[])):return True
    return any(stat in spec.get("save_stats",[]) or ctx.get("against_condition") in spec.get("save_conditions",[]) for spec in active_worn(card))
