"""Audit the local editions page by page; rerun with the project's Python.

The inventory records source accessibility and extraction evidence. A source
accessible for a ruling is a different claim from an implemented game effect.
"""
from __future__ import annotations
import csv
from collections import Counter, defaultdict
import hashlib
import json
import io
from pathlib import Path
import re
import sqlite3
import unicodedata
import unittest

import pymupdf as fitz

from books import book_index
from books import library

REPORT = library.ROOT / "审计"
CACHE = library.ROOT / ".aidm" / "book-audit"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def normalized(s):
    return book_index.compact(s)


def stripe_cells(page):
    """Locate actual cell boundaries from the books' alternating shaded rows.

    Superseded inner text padding rectangles are discarded. Each result
    includes visible cell contents and a PDF rectangle, so the original row
    and adjacent unshaded rows can be rechecked in the physical layout.
    """
    groups=defaultdict(list)
    for d in page.get_drawings():
        r=d["rect"]; fill=d.get("fill")
        if not fill or len(fill)<3 or not 4<=r.height<=115 or not 8<=r.width<=555 or r.x0<0:
            continue
        if not (.83<=fill[0]<=.91 and .83<=fill[1]<=.93 and .72<=fill[2]<=.88):
            continue
        groups[(round(r.y0),round(r.y1))].append((r.x0,r.x1))
    words=page.get_text("words")
    rows=[]
    for (y0,y1),intervals in sorted(groups.items()):
        cells=[]
        for x0,x1 in sorted(intervals,key=lambda v:(v[0],-v[1])):
            if any(a-.6<=x0 and x1<=b+.6 for a,b in cells):
                continue
            cells.append((x0,x1))
        if len(cells)<2: continue
        row=[]
        for x0,x1 in cells:
            found=[w for w in words if x0<=(w[0]+w[2])/2<x1 and y0<=(w[1]+w[3])/2<y1]
            found.sort(key=lambda w:(round(w[1]/3.5),w[0]))
            row.append({"left":round(x0,1),"right":round(x1,1),"text":" ".join(w[4] for w in found)})
        if sum(bool(r["text"]) for r in row)>=2:
            rows.append({"top":y0,"bottom":y1,"cells":row})
    return rows


def numeric_values(s):
    return set(re.findall(r"(?<!\d)\d+(?:[,.]\d{3})*(?:[dD/]\d+)?",unicodedata.normalize("NFKC",s)))


def per_page(kind, doc, n, rows, rendered):
    p=doc[n-1]
    pix=p.get_pixmap(matrix=fitz.Matrix(.8,.8),colorspace=fitz.csGRAY,alpha=False)
    image=rendered/f"{kind}-{n:03d}.png"
    pix.save(image)
    body_pix=p.get_pixmap(matrix=fitz.Matrix(.6,.6),colorspace=fitz.csGRAY,alpha=False,
                          clip=fitz.Rect(20,26,p.rect.width-20,p.rect.height-53))
    # Count neutral text/line art darker than the coloured paper & footer.
    dark=sum(count for grey,count in Counter(body_pix.samples).items() if grey<150)
    raw=library.page(kind,n)
    physical=library.page_layout(kind,n)
    native=p.get_text()
    # The local DMG prints page n-1 at the foot. Poppler omits this font,
    # MuPDF reads it. Compare body evidence separately and retain that label.
    words=p.get_text("words")
    footer={w[4] for w in words if w[1]>p.rect.height-50 and w[4].isdecimal()}
    body_words=[w for w in words if not(w[1]>p.rect.height-50 and w[4] in footer)]
    raw_compact=normalized(raw)
    layout_compact=normalized(physical)
    native_words=list(dict.fromkeys(w[4] for w in body_words if normalized(w[4])))
    missing=[w for w in native_words if len(normalized(w))>1 and normalized(w) not in raw_compact
             and normalized(w) not in layout_compact]
    nums=numeric_values(" ".join(native_words))-numeric_values(raw)-numeric_values(physical)
    # Standalone page headings are rare, so geometric rendering distinguishes
    # a blank body from a plate that needs separate visual inspection.
    material="正文"
    if len(raw_compact)<70:
        material="扉页或分部标题" if len(raw_compact)>8 else ("空白正文／仅页码" if dark<30 else "少文字图版")
    tables=stripe_cells(p)
    if tables and material=="正文": material="正文及表格"
    if "角色卡" in raw[:300] and n>300 and kind=="phb":material="表单"
    anchors=[r for r in rows if r[1]==n]
    continuing=[r[0] for r in rows if r[1]<n<=r[2]]
    pages_text=[]
    for title,start,end,content in rows:
        if start<=n<=end:
            parts=re.split(r"(?m)^〔PDF p(\d+)〕\n",content)
            pages_text.extend(parts[i+1] for i in range(1,len(parts),2) if int(parts[i])==n)
    record_text=normalized("".join(pages_text))
    unreachable=[w for w in native_words if len(normalized(w))>=4 and normalized(w) in raw_compact
                 and normalized(w) not in record_text]
    # A cited page must resolve even if no semantic record begins on it.
    direct=library.read(f"{kind}:p{n}")
    if direct is None or normalized(direct["text"])!=raw_compact:
        raise AssertionError(f"不可回查 {kind} {n}")
    topics=[]
    for label,pattern in [("行动经济",r"附赠动作|反应动作|攻击动作"),("检定与豁免",r"豁免|属性检定|DC\s*\d"),
             ("建卡与养成",r"职业特性|选择.*?熟练|属性值提升"),("战斗状态",r"生命值|伤害抗性|陷入.*?状态"),
             ("法术",r"施法时间|施法距离|法术位"),("物品与经济",r"\bgp\b|魔法物品|同调"),
             ("世界与主持",r"冒险|地下城主|聚居地|城镇|地下城"),("表格",r"d100|d20|职业表")]:
        if re.search(pattern,raw):topics.append(label)
    probe=""
    for sentence in re.split(r"[。！？\n]",raw):
        if 8<=len(sentence)<=110 and re.search(
            r"检定|豁免|持续时间|每次|生命值|\d+d\d+|法术位|伤害|能力值|[需可]要|必须|\d+\s*(?:尺|gp|sp|磅|小时)",sentence
        ):
            probe=sentence.strip()
            break
    if not probe and tables:
        probe="对照表中同一行："+" ｜ ".join(c["text"] for c in tables[0]["cells"] if c["text"])
    if not probe:
        probe=next((r[0] for r in anchors if len(r[0])>2),continuing[0] if continuing else material)
    return {"book":kind,"page":n,"type":material,"printed_footer":" / ".join(sorted(footer)),
        "example":probe,"bookmarks":len(anchors),"sections":[r[0] for r in anchors],
        "continuing":continuing,"topics":topics,"native_tokens":len(native_words),
        "missing_words":missing,"missing_numeric":sorted(nums),"missing_section_words":unreachable,
        "raw_chars":len(raw),"layout_chars":len(physical),"native_chars":len(native),
        "image_count":len(p.get_image_info()),"dark_body_pixels":dark,
        "render_sha256":sha(pix.samples),"source_sha256":sha(raw.encode()),"striped_rows":tables,
        "render":str(image.relative_to(library.ROOT)),"lookup_id":f"{kind}:p{n}","layout_id":f"{kind}:p{n}:layout"}


def mechanical_tests():
    checks={
        "test_ability_generation.InitialScores":([12,13],"真实六组四骰弃低、已掷分数逐项分配、标准数组、购点表全部价格、1–30的全部调整值，以及建卡前后的种族加值"),
        "test_dancing_lights.DancingLights":([230],"舞光术的灯数、灯间距离、照明半径、合并形态、附赠动作与专注"),
        "test_mage_hand.MageHandTests":([98,256],"法师之手的实际施法和操纵、所持物归属、诡术师的法师之手戏法及高等用法"),
        "test_message_spell.MessageSpell":([259],"传讯术的距离、阻碍与组件，私语的实际收件人和一次回应"),
        "test_book_reading.NaturalBookReadingTests":([3,7,29,78,173,196,211,274,275,("dmg",3),("dmg",79),("dmg",206),("dmg",208),("dmg",218)],"按书名和原书标题直接查阅，引号、同名菜单、深位次选择、整页目录和跨页法术均从普通聊天回到对应原文"),
        "test_wagon_journey.EntrustedJourneyTests":([181,182],"按已见证的受托货车和实际交通方式结算单日或分段行程，与测试模组第124、155、161、174和184行交叉核对"),
        "test_source_sections.PrintedSectionTests":([33,132,133,159,185,186,("dmg",10),("dmg",13),("dmg",15),("dmg",16),("dmg",19),("dmg",21),("dmg",28),("dmg",29),("dmg",35),("dmg",36),("dmg",38),("dmg",39),("dmg",41),("dmg",43),("dmg",44),("dmg",45),("dmg",49),("dmg",50),("dmg",51),("dmg",53),("dmg",58),("dmg",65),("dmg",66),("dmg",70),("dmg",76),("dmg",80),("dmg",89),("dmg",93),("dmg",99),("dmg",127),("dmg",130),("dmg",133),("dmg",135),("dmg",139),("dmg",141),("dmg",150),("dmg",159),("dmg",162),("dmg",164),("dmg",165),("dmg",166),("dmg",167),("dmg",174),("dmg",182),("dmg",183),("dmg",186),("dmg",199),("dmg",210),("dmg",214),("dmg",215),("dmg",217),("dmg",218)],"54 个具名条目的实际正文和六个独立表题按 PDF 栏核引文、原条目及子片链接；验证阅读边界"),
        "test_mobility.MobilityTests":([7,72,78,165,182,190,205,254,256],"当场施放跳跃术与大步奔行，按实际力量、助跑、尺数、专长和职业计算移动，核验困难落地、距离与履历"),
        "test_aid.AidTests":([205,211],"援助术的合法目标、升环、重叠、到期及零生命和变形结算"),
        "test_spell_material_story":([203,211,219],"核对施法时手里实际使用的法器或组件，核验援助术、祝福术叙述和可重复使用的材料"),
        "test_alarm.AlarmRules":([201,202,203,211],"警报术的实际施法用时、仪式、目标、进入和触及触发、守夜与到期"),
        "test_source_continuations.SourceContinuations":([137,195,("dmg",47),("dmg",69),("dmg",105),("dmg",106),("dmg",186)],"七个原有主标题直接读回本栏正文、艺术品原表跨页、保留子片与真正同名规则的来源边界"),
        "test_heritage_facts.HeritageFactsTests":([17,19,20,22,23,24,27,28,30,31,33,34,36,37,39,41,43,123],"九个种族和十五个建卡选项的命名文化、文字、语言与例外；逐字核对引句及九种人类地域命名"),
        "test_player_languages.PlayerLanguages":([59,123,224,283],"核对语言表、方言、知识领域的名额、语言来历及有据可查的交谈双方与语言法术"),
        "test_gnomes":([37],"按岩侏儒的实际材料、工具、用时和装置数量结算，裁定森林侏儒与小型野兽的简单交流"),
        "test_scene_doors.DoorMemoryTests":([("dmg",95)],"可识别门扇的开闭与虚掩、亲眼见闻、人物更替、跨地点重访、旧存档与重复请求"),
        "test_library.LocalBooks.test_advancement_and_class_tables":([15],"20级累计经验及12职业数值表"),
        "test_library.LocalBooks.test_equipment_numbers":([145,149],"印刷装备数值抽核"),
        "test_library.LocalBooks.test_trade_prices_lots_and_purse":([143,144,149,150,157],"货币、批量物资和购销入账"),
        "test_rules.GameRulesTests.test_spells_and_resources":([186,256],"施法位扣除、休息恢复及法师护甲"),
        "test_rules.GameRulesTests.test_death_replacement":([197],"濒死、死亡与新主角"),
        "test_rules.GameRulesTests.test_core_class_progressions":([47,53,57,65,71,77,83,90,95,100,106,113],"十二职业升级与法术位上限"),
        "test_forms":([266],"变形目标、野兽卡、溢出伤害、专注/到期恢复、回合与旧形态"),
        "test_wild_shape":([66,67,69],"已见兽形、等级限制、装备、专注、形态生命值和结社能力"),
        "test_beasts":([93],"驯兽师伙伴资格、绑定替换、独立生命值、共同先攻、指挥及法术共享"),
        "test_images":([118,258,260,276],"幻影尺寸与感官、动作移动、各观察者识破、专注与高环持续"),
        "test_roleplay_inspiration":([123,124,125],"人物扮演设定，激励的给予、使用、赠予及检定优势"),
        "test_inspiration_qa":([125,173,("dmg",176),("dmg",177)],"激励数量、筹码与角色卡、三类掷骰、优势，以及原文与本桌跨场存档约定"),
        "test_class_features":([60,63,72,84,85],"同名领域能力的原文、动作如潮的本回合限制、圣疗祛病解毒及神佑"),
        "test_racial_selections":([20,24,31,34,39],"种族自选和熟练来源、首级专长与属性、先祖及种族戏法"),
        "test_racial_hiding":([24,28,174,177,183,192,194,195],"木精灵的自然遮蔽、轻足半身人的体型掩护、一次隐匿骰与各观察者的察觉、搜索或攻击后暴露"),
        "test_quick_selections":([13,14,123],"具体指定的开卡技能、属性预算、装备分组、语言和起始施法"),
        "test_feature_case":([48,53,60],"按所属职业与分支核对开放特性，再核实实际用途及后续结算"),
        "test_bardic":([53],"诗人激励的持有者、骰面、预留、使用时机和十分钟期限"),
        "test_spell_clauses":(list(range(211,290)),"法术逐条原页、连续文字及表头定位（正文引文核验）"),
        "test_divination":([231,252,("dmg",107)],"侦测和鉴定的距离、阻挡、可见灵光、物品使用属性及诅咒"),
        "test_false_life":([198,239],"虚假生命升环、临时生命替换与吸收、到期恢复"),
        "test_exploration_magic":([224,230,255,277,283],"光暗的目标和半径、移动与留置、三种语言法术的能力界限和期限"),
        "test_travel":([181,182,183,("dmg",84),("dmg",179)],"步调和时间、强行军、迷路重找与追踪"),
        "test_road_handover":([181,182,185],"支线返回时核实受托货车和已发生的行程，读旅行表决定路程与时间，保留补给节点和玩家的决定"),
        "test_supplies":([185,("dmg",84)],"觅食求生、食水的计量和分配、饥渴力竭"),
        "test_downtime":([132,187],"工匠起始工具、实地师资、非连续训练日和工坊手作的材料与出货"),
        "test_downtime_parallel":([187],"两名学员的师资、各自支付与同一世界时钟"),
        "test_downtime_craft":([187],"手作数量和材料预算、普通艺术品估价、完工入包与实际成交"),
        "test_research.ResearchTests":([187],"依实际资料查证、分日计时收费、调查检定、共同见闻与同伴报告"),
        "test_recuperation":([187,("dmg",190)],"三天休养、体质豁免及指定病因的时限与康复"),
        "test_restoration.RestorationTests":([205,255,270],"逐一解除疾病或状态、毒素防护与能量抗性、时间和专注"),
        "test_vigor":([215,250],"临时生命值来源与到期、同意、恐惧免疫及命中触发"),
        "test_sleep":([23,39,86,276],"睡眠术的生命值池、范围、免疫、唤醒与倒地"),
        "test_web":([287,288],"蛛网的支撑、移动、束缚、脱逃、燃烧与专注"),
        "test_thoughts":([231,233],"侦测思想的距离、阻挡、匿名感知、表层想法与深入探查"),
        "test_spell_interactions":([203,231,276,287,288],"多名施法者、失能与豁免、燃烧唤醒和专注替换后的持久状态"),
        "test_personal_wards":([114,239,256],"法师建卡自选、防护施法、临时生命、护甲等级与主动解散"),
        "test_spell_copy":([58,66,84,114,118,169,240,246,251,("dmg",148)],"抄录原本与卷轴、学派折扣、仪式书、长休准备法术和其他法术在工时中的实际影响"),
        "test_wizard_book_limit":([113,114,164,288],"越级抄录和准备的真实资格、兼职法师等级、卷轴原本、法术书与今日清单的独立读回"),
        "test_silence":([102,191,201,202,203,204,275,276,290],"沉默固定球与边界、雷鸣免疫、粉碎音波对生物及地面物件的共用伤害骰、精妙法术、仪式及听觉"),
        "test_social_magic":([221,244,290,("dmg",180)],"魅惑人类与交友术的目标及豁免、关系与亲历、到期后的知情、敌对与后续行动"),
        "test_handbook_examples":([("dmg",144),("dmg",179),("dmg",186)],"按书计算公羊戒指两发充能及快速魅影驹里程，可选朝向和格子平分侧弧，聊天查问保留状态"),
        "test_minor_magic":([153,236,267,282,("dmg",83)],"德鲁伊伎俩的当地预报、魔法伎俩记号与临时实物、奇术的锁况，火源与持续时间按现场实测"),
        "test_weapon_bond":([74,75,290,292],"奥法骑士实物联结与召回、缴械与失能、择校和指定等级的任意学派名额"),
        "test_physique":([40,121,136,143,145,149,150,153,176],"按表或自选身高体重，衣物称谓、穿戴件数、钱币、成束弹药、水袋与未知重量的负重下限"),
        "test_adventure_ledge":([121,176],"用实际体重和物资负重下限裁决模组西岔：逐人或同时通过、伤害与回访"),
        "test_hex":([205,251,271],"脆弱诅咒选定属性的检定、真正命中、转移、升环和解除"),
        "test_cantrip_planning":([237,251],"已确认目标的魔能爆、实际距离及诅咒原文，维持同一套掷骰与现场裁定"),
        "test_goodberry":([185,246],"神莓的施法批次、转手、逐枚食用、食水分账和24小时到期"),
        "test_familiar":([107,111,189,192,240],"魔宠的原料、形态及职业扩展、独立行动、感官、触及法术传递和解散归返"),
        "test_knowledge_domain":([58,59,154,157,173,174,197,("dmg",186)],"知识祝福自选语言和专精、岁月知识的一次动作与资源、十分钟内的工具及技能检定、急救、到期与读档"),
        "test_level_preparation":([58,66,84,114],"升级后实际准备的清单和上限、依职业加入常备法术与戏法、首次准备和长休后主动换表的用时"),
        "test_dragonborn":([34,196,204,205],"十种龙族先祖、形状与战场朝向、范围内生物、豁免、抗性和按人物等级成长的吐息"),
        "test_stonecunning":([20,173,177],"本人种族和亚种来源、矮人石中精妙的检定内容、双倍熟练、真实骰与普通历史问答"),
        "test_stonework_scene":([20,174],"石制品起源检定失败后的可见目击、独立行动与收剑、成功与失败各按实际骰面保存"),
        "test_brief_wait.ShortWaitTests.test_wait_reads_active_rule_and_records_only_an_actual_expiry":([59],"原地短暂等候前读取正在生效的岁月知识，按实际经过的分钟数核实到期"),
        "test_ranger":([90,91,181,182,183,("dmg",84),("dmg",179)],"宿敌对象和语言、偏好地形、追踪辨迹、导航和觅食的真实前提与实际修正"),
        "test_weapon_grip":([147,149],"持有与攻击的双手要求、两用近战伤害骰和对决加值"),
        "test_check_request":([174],"玩家明确要求用骰裁决时，核对本轮实际检定、行动者与成败"),
        "test_ability_sources.CheckSourcesTests":([154,174,175,176,177,178,179,182],"六属性十八技能、工具和属性搭配、豁免与被动、创意动作的依据及暗掷引文"),
        "test_ability_sources.ContestTests":([53,174,193],"双方对抗的总值和平局、各方加值及行动、激励骰预览、公开见闻"),
        "test_armor_equipment":([144,145,146],"护甲与盾牌的穿卸时间、熟练、力量和潜行、战斗动作及已穿戴的护甲等级"),
        "test_handbook_equipment":([145,146,149,150,154],"普通武器和防具、冒险用品与工具的印刷行及查表回答；整组与单件、承满重量及穿卸表来源"),
        "test_precision":([73,74,168],"精准攻击在武器攻击中追加真实卓越骰、战斗大师与战技专家的资源及看骰后决定"),
        "test_group_checks":([53,175,178],"团体任务的逐人属性检定、至少半数成功、诗人激励、只勘察通路与本人回合的行动"),
        "test_group_boundaries":([175],"分头调查与共同成败、先到桥头再看、跨回合合作与成员实际在场"),
        "test_renown":([("dmg",19)],"启用组织声望后按个人和组织记录，核实履约和验收、DM裁量、奖励去重及续存"),
        "test_spell_dice":([205,216,219,248,272],"祝福、灾祸、神导与提升抗性按对象、距离、豁免和专注持续，受术者决定加骰时机"),
        "test_maneuvers":([73,74,168],"已学战技的触发、卓越骰、一次攻击的限制、实际目标、豁免与回合状态"),
        "test_maneuver_questions":([73,74,168],"玩家在建卡前和先攻中查十六种战技的本地正文，按本人或同伴的角色卡核对已学与两种卓越骰"),
        "test_parry":([73,74,168,198,203],"本地译本格挡的近战伤害触发、卓越骰与敏捷减伤、玩家选择和同一伤害的临时生命与专注"),
        "test_mending":([202,203,259],"修复术的实际裂损、持有与接触、施法成分，每轮动作、专注和中断"),
        "test_social":([("dmg",180),("dmg",181)],"三种态度和请求代价、角色扮演改变态度、反应表与履约"),
        "test_ram_ring":([("dmg",144)],"公羊戒指的同调、充能、攻击与推离、破坏物件的力量检定"),
        "test_build_facts":(list(range(165,171)),"42 项专长的完整效果、前置条件及比较均按本地具名条目读取"),
        "test_growth_drafts":([15,47,71,72,73,95,163,165,170],"实际经验与职业等级校验，子职、专长或首次兼职的点选和手打、同伴归属与缺项提醒"),
        "test_growth_pending":([71,72,73,74,75,154],"战斗大师的三项战技与战争学徒工具，分次补选、读档、返回与实际取得"),
        "test_growth_options":([59,60,74,75,97,163,164,165,168],"玩家指定的兼职与领域、子职、专长在后续选择中保留，核对必选法术、固定熟练及属性收益"),
        "test_quick_build":([11,12,13,14,15],"按明确的角色构想本地快速建卡、起始资源、角色位与重发存档"),
        "test_custom_background.CustomBackgroundTests":([125],"范例技能与重复熟练替换、工具与语言、已有背景特性、装备包与起始财富、扮演资料及读档原文"),
        "test_help_action.HelpActionTests":([175,192],"合作资格与共用工具、战斗协助的距离和到期、首击和多位帮助者、公开与暗骰"),
        "test_tactical_cantrips.TacticalCantrips":([197,203,204,218,284],"剑刃防护的武器攻击伤害抗性、克敌机先的专注与下一回合对指定目标的首击"),
        "test_shillelagh.Shillelagh":([149,150,151,202,203,275],"实际持握与施法材料、橡棍术施法属性与伤害骰、魔法武器和松手失效"),
        "test_stabilizing.Stabilization":([151,167,197,198,277],"维生术触及与目标资格、急救与医疗包、医疗师及稳定者的昏迷和恢复时序"),
    }
    evidence=defaultdict(list); status={}
    for name,(pages,mechanic) in checks.items():
        suite=unittest.defaultTestLoader.loadTestsFromName(name)
        log=io.StringIO()
        res=unittest.TextTestRunner(stream=log,verbosity=0).run(suite)
        status[name]={"ok":res.wasSuccessful(),"cases":res.testsRun}
        if not res.wasSuccessful():
            status[name]["detail"]=log.getvalue()[-1300:]
        else:
            for p in pages:
                key=p if isinstance(p,tuple) else ("phb",p)
                evidence[key].append(f"{mechanic}（{name}）")
    return evidence,status


def markdown_audit(path,kind):
    lines=path.read_text(encoding="utf-8-sig").splitlines()
    heads=0;stats=0;errors=[];seen={}; cards_checked=0
    for i,s in enumerate(lines):
        if s.startswith(">## "):
            stats+=1
            rec=library.monster(s[4:].strip())
            if not rec:errors.append(f"{i+1} 缺少生物数值")
        elif not re.match(r"^#{1,6}\s+",s):continue
        else:heads+=1
        # The importer deliberately deduplicates repeated, identical blocks.
        row=library.read(f"{kind}:L{i+1}")
        stop=next((j for j in range(i+1,len(lines)) if re.match(r"^#{1,6}\s|^>## ",lines[j])
                   or (s.startswith(">## ") and not lines[j].startswith(">"))),len(lines))
        norm=normalized("\n".join(lines[i:stop]))
        if row is None and norm not in seen:
            errors.append(f"{i+1} 无法按源行定位")
        if s.startswith(">## "):
            block=library._parse_monster(lines[i:stop],"")
            if block and rec and all(rec.get(key)==block.get(key) for key in
                        ("hp","xp","ac","str","dex","con","int","wis","cha","attack_bonus","damage")):
                cards_checked+=1
            else:
                errors.append(f"{i+1} 单卡的原文数值与结算接口不一致")
        seen[norm]=i+1
    return {"book":kind,"sha256":sha(path.read_bytes()),"lines":len(lines),"headings":heads,
            "statblocks_including_duplicates":stats,"statblocks_checked":cards_checked,"exceptions":errors}


def main():
    library.prepare()
    REPORT.mkdir(exist_ok=True)
    CACHE.mkdir(parents=True,exist_ok=True)
    rendered=CACHE/"rendered"
    rendered.mkdir(exist_ok=True)
    evidence, tests=mechanical_tests()
    for filename,page_col,name_col,status_col in (("法术逐项能力.csv","PHB页","法术真名","结算方式"),
            ("专长行为核查.csv","原书页序","专长","核查状态")):
        artifact=REPORT/filename
        if artifact.is_file():
            with artifact.open(encoding="utf-8-sig",newline="") as stream:
                for row in csv.DictReader(stream):
                    if row[page_col].strip().isdigit():
                        evidence["phb",int(row[page_col])].append(f"{row[name_col]}（{row[status_col]}，见{filename}）")
    if (REPORT/"城主指南可选建卡核查.md").is_file():
        for n in (74,75,213):
            evidence["dmg",n].append("可选建卡与成长已测试，具体动作和待验边界见城主指南可选建卡核查.md")
    spell_replay=REPORT/"法术字段回放.json"
    if spell_replay.exists():
        by_page=Counter(row["page"] for row in json.loads(spell_replay.read_text(encoding="utf8"))["cases"])
        for page,count in by_page.items():
            evidence["phb",page].append(f"本页起始的{count}项法术已通过带原文的九字段聊天回放，见法术字段回放.json")
    summary={"mechanical_evidence":tests}; all_rows=[]
    for kind,path in library._files().items():
        if kind not in ("phb","dmg"):
            summary[kind]=markdown_audit(path,kind)
            continue
        with sqlite3.connect(library.DB) as db:
            rows=db.execute("SELECT name,start,end,text FROM records WHERE kind=? AND trail!='原页图示' ORDER BY rowid",(kind,)).fetchall()
        with fitz.open(path) as doc:
            page_rows=[per_page(kind,doc,n,rows,rendered) for n in range(1,len(doc)+1)]
            all_rows.extend(page_rows)
            summary[kind]={"file":path.name,"sha256":sha(path.read_bytes()),"pages":len(doc),
               "toc_entries":len(doc.get_toc()),"named_records":len(rows),
               "cross_page_records":sum(start!=end for _,start,end,_ in rows),
               "page_types":dict(Counter(p["type"] for p in page_rows)),
               "shaded_table_pages":sum(bool(p["striped_rows"]) for p in page_rows)}
    fields=["书籍","源文件","PDF页","印刷页脚","页面内容","主要条目","承接前页","规则主题","本页定位例证","正文字符","原页核对词元","缺失词元",
            "待核数字","未进入具名条目的词","底纹表行","图像数","图示内容","正文墨迹","完整条文入口","版式入口","原页渲染","核对状态","机械执行验证"]
    with (REPORT/"规则书逐页核查.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(fields)
        for r in all_rows:
            gap=bool(r["missing_words"] or r["missing_numeric"] or r["missing_section_words"])
            cov="；".join(evidence.get((r["book"],r["page"]),[]))
            if not cov:cov="本页已可引用，具体规则结算尚未逐条验证" if r["type"] not in ("扉页或分部标题","空白正文／仅页码","少文字图版") else "图示、标题或留白，无独立数值结算"
            fig=book_index.FIGURES.get(r["page"],("",""))[0] if r["book"]=="phb" and summary["phb"]["sha256"]==book_index.PHB_EDITION else ""
            w.writerow([library.LABELS[r["book"]],summary[r["book"]]["file"],r["page"],r["printed_footer"],r["type"]," / ".join(r["sections"])," / ".join(r["continuing"]),
                "、".join(r["topics"]),r["example"],r["raw_chars"],r["native_tokens"]," / ".join(r["missing_words"]),
                " / ".join(r["missing_numeric"])," / ".join(r["missing_section_words"]),len(r["striped_rows"]),
                r["image_count"],fig,r["dark_body_pixels"],r["lookup_id"],r["layout_id"],r["render"],
                "需逐项复核差异" if gap else "已渲染、文字与页引用已对照",cov])
    with (CACHE/"pages.jsonl").open("w",encoding="utf-8") as f:
        for rec in all_rows:
            f.write(json.dumps(rec,ensure_ascii=False).replace("\u2028","\\u2028").replace("\u2029","\\u2029")+"\n")
    (REPORT/"本地书库核查.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False))
    return all(result["ok"] for result in tests.values()) and all(
        not summary[kind]["exceptions"] for kind in ("monster","campaign"))


if __name__=="__main__":
    raise SystemExit(0 if main() else 1)
