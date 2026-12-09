"""Mechanical reference indexes derived from the user's own handbook."""
from functools import lru_cache
from pathlib import Path
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

SPELL_NAMES={"动物交谈术":"动物交谈","植物交谈术":"植物交谈","异界盟誓":"异界誓盟","行踪无迹":"行动无踪","操纵水体":"操控水体","虫群疫病":"疫病虫群","圣居术":"圣居","信实守卫":"信仰守卫","迷雾步":"迷踪步","水面行走":"水上行走"}
ROOT = Path(__file__).resolve().parents[1]
ABILITIES = "str dex con int wis cha".split()
ABILITY_NAMES = dict(str="力量", dex="敏捷", con="体质", int="智力", wis="感知", cha="魅力")
CLASS = {
    # Hit die, ability priority, saving throws, number of class skills, allowed skills
    "野蛮人": (12,"str con dex wis cha int","str con",2,"驯兽 运动 威吓 自然 察觉 求生"),
    "吟游诗人": (8,"cha dex con wis int str","dex cha",3,"*"),
    "牧师": (8,"wis con str dex cha int","wis cha",2,"历史 洞悉 医药 游说 宗教"),
    "德鲁伊": (8,"wis con dex int cha str","int wis",2,"奥秘 驯兽 洞悉 医药 自然 察觉 宗教 求生"),
    "战士": (10,"str con dex wis cha int","str con",2,"体操 驯兽 运动 历史 洞悉 威吓 察觉 求生"),
    "武僧": (8,"dex wis con str int cha","str dex",2,"体操 运动 历史 洞悉 宗教 隐匿"),
    "圣武士": (10,"str cha con wis dex int","wis cha",2,"运动 洞悉 威吓 医药 游说 宗教"),
    "游侠": (10,"dex wis con str int cha","str dex",3,"驯兽 运动 洞悉 调查 自然 察觉 隐匿 求生"),
    "游荡者": (8,"dex int con cha wis str","dex int",4,"体操 运动 欺瞒 洞悉 威吓 调查 察觉 表演 游说 巧手 隐匿"),
    "术士": (6,"cha con dex wis int str","con cha",2,"奥秘 欺瞒 洞悉 威吓 游说 宗教"),
    "邪术师": (8,"cha con dex wis int str","wis cha",2,"奥秘 欺瞒 威吓 洞悉 历史 自然 宗教"),
    "法师": (6,"int con dex wis cha str","int wis",2,"奥秘 历史 洞悉 调查 医药 宗教"),
}
SKILL = dict((s,a) for a,skills in {
    "str":"运动","dex":"体操 巧手 隐匿","int":"奥秘 历史 调查 自然 宗教",
    "wis":"驯兽 洞悉 医药 察觉 求生","cha":"欺瞒 威吓 表演 游说"
}.items() for s in skills.split())
SKILL_ALIAS = {"欺诈":"欺瞒","欺骗":"欺瞒","说服":"游说","洞察":"洞悉","侦查":"调查","潜行":"隐匿","杂技":"体操","特技":"体操","医疗":"医药","生存":"求生"}
RACE = {"变体人类":"","人类":"str dex con int wis cha","丘陵矮人":"con con wis","山地矮人":"con con str str","高等精灵":"dex dex int","木精灵":"dex dex wis","卓尔":"dex dex cha","轻足半身人":"dex dex cha","敦实半身人":"dex dex con","龙裔":"str str cha","森林侏儒":"int int dex","岩侏儒":"int int con","半精灵":"cha cha","半兽人":"str str con","提夫林":"cha cha int"}
RACE_ALIAS={"丘陵矮人":"丘陵矮人","丘矮人":"丘陵矮人","山矮人":"山地矮人","黑暗精灵":"卓尔","黑暗精灵（卓尔）":"卓尔","黑暗精灵卓尔":"卓尔","高精灵":"高等精灵","岩石侏儒":"岩侏儒","强壮半身人":"敦实半身人"}
RACE_ALIAS.update({"野精灵":"木精灵","绿精灵":"木精灵","森林精灵":"木精灵","毛腿半身人":"轻足半身人","高挑半身人":"轻足半身人"})
BACKGROUND = {"侍僧":"洞悉 宗教","骗子":"欺瞒 巧手","罪犯":"欺瞒 隐匿","艺人":"体操 表演","平民英雄":"驯兽 求生","公会工匠":"洞悉 游说","隐士":"医药 宗教","贵族":"历史 游说","化外之民":"运动 求生","智者":"奥秘 历史","水手":"运动 察觉","士兵":"运动 威吓","流浪儿":"巧手 隐匿"}
BACKGROUND_ALIAS={"密探":"间谍"}
BG_VARIANTS={"间谍":"罪犯","角斗士":"艺人","公会商人":"公会工匠","骑士":"贵族","海盗":"水手"}
BACKGROUND_GEAR={
"侍僧":"圣徽 祷告经书 熏香*5 法衣 普通服装 腰包 金币*15","骗子":"高档服装 易容工具 骗术道具 腰包 金币*15","罪犯":"撬棍 深色连帽服装 普通服装 腰包 金币*15","艺人":"乐器 仰慕者信物 演出服 腰包 金币*15","平民英雄":"工匠工具 铲子 铁壶 普通服装 腰包 金币*10","公会工匠":"工匠工具 公会介绍信 旅行服 腰包 金币*15","隐士":"笔记 卷轴盒 冬季毯 普通服装 草药工具 金币*5","贵族":"高档服装 玺戒 血统证书卷轴 钱袋 金币*25","化外之民":"手杖 狩猎陷阱 猎物纪念品 旅行服 腰包 金币*10","智者":"墨水 鹅毛笔 小刀 同僚的信 普通服装 腰包 金币*10","水手":"挽缆栓（短棒） 丝绳（50尺） 护身符 普通服装 腰包 金币*10","士兵":"军衔徽章 战利品 骨骰 普通服装 腰包 金币*10","流浪儿":"小刀 城市地图 宠物鼠 父母纪念品 普通服装 腰包 金币*10"}
# Commas separate slots; | alternatives; + items granted together. Categories accept any matching weapon.
START = {
"野蛮人":"巨斧|军用近战,手斧*2|简易,探索套组,标枪*4",
"吟游诗人":"刺剑|长剑|简易,大使套组|艺人套组,鲁特琴|乐器,皮甲,匕首",
"牧师":"硬头锤|战锤,鳞甲|皮甲|链甲,轻弩+弩矢*20|简易,祭司套组|探索套组,盾牌,圣徽",
"德鲁伊":"木盾|简易,弯刀|简易近战,皮甲,探索套组,德鲁伊法器",
"战士":"链甲|皮甲+长弓+箭*20,军用+盾牌|军用+军用,轻弩+弩矢*20|手斧*2,地城套组|探索套组",
"武僧":"短剑|简易,地城套组|探索套组,飞镖*10",
"圣武士":"军用+盾牌|军用+军用,标枪*5|简易近战,祭司套组|探索套组,链甲,圣徽",
"游侠":"鳞甲|皮甲,短剑*2|简易近战+简易近战,地城套组|探索套组,长弓,箭*20",
"游荡者":"刺剑|短剑,短弓+箭*20|短剑,窃贼套组|地城套组|探索套组,皮甲,匕首*2,盗贼工具",
"术士":"轻弩+弩矢*20|简易,材料包|奥术法器,地城套组|探索套组,匕首*2",
"邪术师":"轻弩+弩矢*20|简易,材料包|奥术法器,学者套组|地城套组,皮甲,简易,匕首*2",
"法师":"长棍|匕首,材料包|奥术法器,学者套组|探索套组,法术书"}
SLOTS = [[int(c) for c in s] for s in "2 3 42 43 432 433 4331 4332 43331 43332 433321 433321 4333211 4333211 43332111 43332111 433321111 433331111 433332111 433332211".split()]
CASTER = {"法师":"int","牧师":"wis","德鲁伊":"wis","游侠":"wis","圣武士":"cha","术士":"cha","邪术师":"cha","吟游诗人":"cha"}
SUBCLASS = {
"牧师":(1,"知识领域 生命领域 光明领域 自然领域 风暴领域 诡术领域 战争领域"),
"术士":(1,"龙族血脉 狂野魔法"),"邪术师":(1,"至高妖精 邪魔 旧日支配者"),
"德鲁伊":(2,"大地结社 月亮结社"),"法师":(2,"防护学派 咒法学派 预言学派 附魔学派 塑能学派 幻术学派 死灵学派 变化学派"),
"战士":(3,"勇士 战斗大师 奥法骑士"),"野蛮人":(3,"狂战士道途 图腾武者道途"),"游荡者":(3,"盗贼 刺客 诡术师"),"武僧":(3,"散打宗 暗影宗 四象宗"),"游侠":(3,"猎人 驯兽师"),"吟游诗人":(3,"逸闻学院 勇气学院"),"圣武士":(3,"奉献之誓 古贤之誓 复仇之誓")}
PHB_CLASSES=CLASS.copy()
PHB_SUBCLASSES=SUBCLASS.copy()
PHB_RACES=RACE.copy()
from books import supplements
RACE.update({name:info.get("fixed","") for name,info in supplements.RACES.items()})
RACE_ALIAS.update(supplements.RACE_ALIASES)
for name in supplements.RACES:
    if name.endswith("元素裔"):RACE_ALIAS["元素裔 ("+name[0]+")"]=name
if ("class","奇械师") in supplements.SOURCES:
    CLASS["奇械师"]=(8,"int con dex wis cha str","con int",2,"奥秘 历史 调查 医药 自然 察觉 巧手")
    START["奇械师"]="简易,简易,轻弩+弩矢*20,镶钉皮甲|鳞甲,盗贼工具,地城套组"
    CASTER["奇械师"]="int"
for job,names in supplements.SUBCLASSES.items():
    level,prior=SUBCLASS.get(job,(3,""))
    SUBCLASS[job]=(level," ".join([*prior.split(),*names]))

def _tables_from_pdf(book):
    exe=shutil.which("pdftotext") or "pdftotext"
    def extract(start,end,fmt):
        return subprocess.check_output([exe,"-q","-enc","UTF-8","-f",str(start),"-l",str(end),fmt,str(book),"-"],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).decode("utf8")
    parsed=ET.fromstring(extract(207,211,"-bbox"))
    spells={}
    owner=None
    rank=None
    for i,page in enumerate(parsed.findall(".//{*}page")):
        words=[(float(w.get("xMin")),float(w.get("yMin")),w.text or "") for w in page.findall("{*}word")]
        for col,base in enumerate([56.66,183.29,309.79,436.3]):
            if i==4 and col>=2: break
            for x,y,word in sorted(words,key=lambda w:w[1]):
                if abs(x-base)>2 or y>790 or (i==0 and y<144): continue
                if re.match(r"^[0-9]$",word):
                    rank=int(word)
                    continue
                if word.endswith("法术") and word[:-2] in CASTER:
                    owner=word[:-2]
                    continue
                if owner and rank is not None and re.fullmatch(r"[\u3400-\u9fff/／·]+",word) and word not in {"环","戏法"}:
                    spells.setdefault(owner,{}).setdefault(word.replace("／","/"),rank)
    weapons={}
    category=""
    for line in extract(149,149,"-layout").splitlines():
        if "武器" in line and ("Weapon" in line):
            category=line.split("武器")[0].strip()
        m=re.match(r"\s*([\u3400-\u9fff]+)\s+.*?\d+ [gsc]p\s+(\d+d\d+|1|—)\s*(钝击|穿刺|挥砍)?\s+(.+)$",line)
        if m: weapons[m[1]]={"dice":m[2],"type":m[3] or "","category":category,"traits":m[4]}
    spells={j:{SPELL_NAMES.get(s,s):n for s,n in pool.items()} for j,pool in spells.items()}
    return spells,weapons


@lru_cache
def tables():
    from books import book_bundle, library
    book=library._files()["phb"]
    if book_bundle.is_bundle(book):
        data=book_bundle.read(book)
        spells={j:{name:meta[0] for name,meta in pool.items()} for j,pool in data["spell_entries"].items()}
        weapons={k:dict(v) for k,v in data["weapons"].items()}
    else:
        spells,weapons=_tables_from_pdf(book)
    if "奇械师" in CLASS:
        # Only expose spells whose original PHB spell entry is available locally.
        listed="""酸液飞溅 创造篝火 舞光术 火焰箭 神导术 光亮术 法师之手 修复术 传讯术 毒气喷涌 魔法伎俩 冷冻射线 提升抗性 电爪 维生术 荆棘之鞭
        警报术 弹射术 疗伤术 侦测魔法 易容术 迅捷撤离 妖火术 虚假生命 羽落术 油腻术 鉴定术 跳跃术 大步奔行 净化食粮 庇护术
        援助术 变身术 秘法锁 朦胧术 不灭明焰 黑暗视觉 强化属性 变巨缩小术 灼热金属 隐形术 次级复原术 浮空术 魔嘴术 魔化武器 防护毒素 识破隐形 蛛行术 蛛网术
        闪现术 造粮术 解除魔法 元素武器 飞行术 气化形体 加速术 防护法阵 防护能量 回生术 水下呼吸 水上行走
        秘法眼 鬼斧神工 行动自如 李欧蒙秘藏箱 摩登肯忠犬 摩登肯私人密室 欧提路克弹力法球 石肤术 塑石术
        活化物件 毕格比之手 造物术 高等复原术 技能赋予 化石为泥 石墙术"""
        all_spells={s:n for pool in spells.values() for s,n in pool.items()}
        spells["奇械师"]={s:all_spells[s] for s in listed.split() if s in all_spells}
    for job in ("法师","邪术师","术士","奇械师"):
        if job in spells:spells[job].update(dict.fromkeys(supplements.CANTRIPS,0))
    return spells,weapons


@lru_cache
def spell_details():
    from books.library import page
    rows={}
    spell_names=set().union(*(set(pool) for pool in tables()[0].values()))
    spell_names.update(["植物交谈","动物交谈","异界誓盟"])
    fields={"施法时间":"time","施法距离":"distance","法术成分":"components","持续时间":"duration"}
    for n in range(211,290):
        lines=page("phb",n).splitlines()
        for i,line in enumerate(lines):
            parts=line.split(maxsplit=1)
            if len(parts)!=2 or parts[0].replace("／","/") not in spell_names or not re.match("[A-Za-z]",parts[1]):
                continue
            name=parts[0].replace("／","/")
            data={"page":n,"school":lines[i+1] if i+1<len(lines) else ""}
            field=None
            for row in lines[i+2:i+18]:
                label=re.match(r"^(施法时间|施法距离|法术成分|持续时间)\s*[：:；;](.*)",row)
                if label:
                    field=fields[label[1]]
                    if field in data:break
                    data[field]=label[2].strip()
                    if field=="duration": break
                elif field: data[field]+=row.strip()
            if all(k in data for k in fields.values()): rows[name]=data
    for alias,canonical in {"动物交谈术":"动物交谈","植物交谈术":"植物交谈","异界盟誓":"异界誓盟"}.items():
        if canonical in rows: rows[alias]=rows[canonical]
    rows.update(supplements.CANTRIPS)
    return rows


PACKS = {
"窃贼套组":"背包 滚珠*1000 弦线 铃铛 蜡烛*5 撬棍 锤子 岩钉*10 附盖提灯 灯油*2 口粮*5 火绒盒 水袋 麻绳",
"大使套组":"箱子 卷轴匣*2 高档服装 墨水 墨水笔 油灯 灯油*2 纸*5 香水 封蜡 肥皂",
"地城套组":"背包 撬棍 锤子 岩钉*10 火把*10 火绒盒 口粮*10 水袋 麻绳",
"艺人套组":"背包 铺盖 表演服装*2 蜡烛*5 口粮*5 水袋 易容工具",
"探索套组":"背包 铺盖 野炊工具 火绒盒 火把*10 口粮*10 水袋 麻绳",
"祭司套组":"背包 毯子 蜡烛*10 火绒盒 募捐盒 熏香*2 香炉 祭袍 口粮*2 水袋",
"学者套组":"背包 学科书 墨水 墨水笔 羊皮纸*10 小袋沙 小刀"}

DRAGON_ELEMENTS = {"黑龙":"强酸","蓝龙":"闪电","黄铜龙":"火焰","青铜龙":"闪电","赤铜龙":"强酸",
            "金龙":"火焰","绿龙":"毒素","红龙":"火焰","银龙":"冷冻","白龙":"冷冻"}
DRAGON_LINES = {"黑龙","蓝龙","黄铜龙","青铜龙","赤铜龙"}

DANCING_LIMIT = "每处仅发出半径10尺微光。人形没有实体、感官或攻击能力；光线可供现场观察，看到什么仍取决于观察者的位置和感官。"

DANCING_NAME = "舞光术"
