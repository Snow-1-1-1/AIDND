"""Vocabulary and templates from printed monster actions."""
import re


NUM=dict(zip("一二两三四五六七八九", (1,2,2,3,4,5,6,7,8,9)))


STEMS=("触手 触须","触碰 触击","咬击 啃咬","尾巴 尾击","喙击 喙啄","徒手 徒手打击","爪击 爪",
       "噩梦 梦魇","死灵 暗蚀","碎片 碎晶","冰寒之握 颤栗之触","奥术飞弹 奥能箭 魔能矢",
       "心灵 灵能","恐怖接触 恐怖交流","眼射线 眼波射线","冲击 爆","震撼 电击","毒爆 毒液爆发")


def stem(name):
    for group in sorted(STEMS,key=lambda g:max(map(len,g.split())),reverse=True):
        root,*others=group.split()
        for word in others:name=name.replace(word,root) if root not in name else name
    return re.sub("不和谐|不和之","不和",name).removesuffix("攻击")


def action_name(title):
    """Form qualifiers describe availability and are not part of a weapon's name."""
    return re.sub(r"\s*[(（][^()（）]*形态[^()（）]*[)）]\s*$","",title).strip()


def weapon(unit,term):
    actions=unit.get("attacks",[])
    for act in actions:
        if action_name(act["name"])==action_name(term):return act["name"]
    key=stem(action_name(term))
    if key in {"近战","远程","武器",""}:
        return next((a["name"] for a in actions if not key or key in unit.get("stat_traits",{}).get(a["name"],"")),None)
    matches=[a["name"] for a in actions if (root:=stem(action_name(a["name"]))) and (root in key or key in root)]
    return max(matches,key=lambda n:len(stem(action_name(n))),default=None)


COUNT=r"[一二两三四五六七八九1-9]"
def combo(unit,option):
    traits=unit.get("stat_traits",{})
    text=next((v for k,v in traits.items() if action_name(k)=="多重攻击"),"")
    if not text:return []
    # Keep the enumeration after the total and any opening ability. Conditional
    # replacements are not additional attacks in the default sequence.
    opener=re.match(r".*?(?:先使用|先发动).*?(?:然后再|之后再)",text)
    if opener:text=text[opener.end():]
    parts=re.split(r"或者(?!之后)|或是|或(?!者|更多|更小|更大)",text)
    if not 1<=option<=len(parts):raise ValueError("没有这套多重攻击组合")
    clause=parts[option-1]
    clause=re.split(r"[。；;](?=如果|若|它还|它也|它可以用|在|该攻击)",clause)[0]
    clause=re.sub(COUNT+r"次攻击\s*[:：,，]\s*(?="+COUNT+r"次)","",clause)
    constrained=re.search("("+COUNT+r")次攻击[,，]其中只能有("+COUNT+r")次(.+?)攻击",clause)
    if constrained:
        def number(v):return NUM.get(v) or int(v)
        limited=weapon(unit,constrained[3])
        other=next((a["name"] for a in unit.get("attacks",[]) if a["name"]!=limited),None)
        if limited and other:return [other]*(number(constrained[1])-number(constrained[2]))+[limited]*number(constrained[2])
    seq=[];last=1
    for m in re.finditer("("+COUNT+r")次([^。:：，,；;]*?)(?=(?:和|以及|并且)?"+COUNT+r"次|[。:：，,；;]|$)",clause):
        last=NUM.get(m[1]) or int(m[1])
        term=re.sub(r"^(?:都用|使用|是用|用|是|其)+","",m[2]).removesuffix("攻击")
        if not term and seq:continue
        name=weapon(unit,term)
        if not name and len(unit.get("attacks",[]))==1:name=unit["attacks"][0]["name"]
        if name:seq.extend([name]*last)
    if seq and option>1 and (specific:=weapon(unit,clause)) and "以其" in clause:
        seq=[specific]*len(seq)
    if not seq and option==1:
        name=weapon(unit,clause)
        if name:seq=[name]
    if not seq and option>1:
        name=weapon(unit,clause)
        prior=combo(unit,1)
        if name:seq=[name]*len(prior)
    return seq


STATS={"力量":"str","敏捷":"dex","体质":"con","体魄":"con","智力":"int","感知":"wis","魅力":"cha"}


DAMAGE=r"(钝击|穿刺|挥砍|劈砍|闪电|雷鸣|强酸|火焰|冷冻|寒冷|力场|死灵|暗蚀|黯蚀|光耀|心灵|毒素)"


def save_profile(text):
    text=re.sub(r"\s+","",text).replace("英尺","尺")
    dc=re.search(r"DC(\d+)",text,re.I)
    stat=re.search("("+"|".join(STATS)+")豁免",text)
    if not dc or not stat:return None
    ranges=[int(v) for v in re.findall(r"(\d+)尺",text)]
    zone="cone" if re.search("锥形|锥状|线形|线状|直线",text) else "sphere" if re.search("半径|周围|周边|身边|每个在|每个位于",text) else "chosen"
    radius=re.search(r"(\d+)尺半径|(?:周围|裂隙|半径)(\d+)尺",text)
    area=int(radius[1] or radius[2]) if radius else ranges[0] if ranges else 0
    damage=re.findall(r"\((\d+d\d+(?:[+-]\d+)?)\)(?:点|的|来自[^。()]{1,10}的)*"+DAMAGE+r"(?:伤害|damage)",text)
    condition=re.search(r"(震慑|麻痹|恐慌|中毒|失能|魅惑)(?:状态|的目标|[一二三四五六七八九十\d]+分钟)",text)
    return dict(stat=STATS[stat[1]],dc=int(dc[1]),zone=zone,reach=max(ranges,default=0),radius=area,damage=damage,
                half=bool(re.search("减半|一半",text)),condition=condition[1] if condition else "",
                repeat=bool(re.search("回合结束.{0,6}(?:重复|重新|再(?:次|进行))",text)),text=text)


def regeneration(detail):
    amount=re.search(r"(?:恢复|回复)(\d+)点生命值",detail)
    if not amount:return None
    suppression=detail.partition("受到")[2].split("则")[0]
    types=set(re.findall(DAMAGE,suppression))
    if "圣水" in suppression:types.add("圣水")
    return {"amount":int(amount[1]),"suppressed_by":sorted(types),"avoid_sun_water":"流水" in detail}
