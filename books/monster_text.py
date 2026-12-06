"""Vocabulary and templates from printed monster actions."""
import re


NUM=dict(zip("一二两三四五六七八九", (1,2,2,3,4,5,6,7,8,9)))


STEMS=("触手 触须","咬击 啃咬","尾巴 尾击","喙击 喙啄","徒手 徒手打击","爪击 爪",
       "噩梦 梦魇","死灵 暗蚀","碎片 碎晶","冰寒之握 颤栗之触","奥术飞弹 奥能箭 魔能矢",
       "心灵 灵能","恐怖接触 恐怖交流","眼射线 眼波射线","冲击 爆","震撼 电击","毒爆 毒液爆发")


def stem(name):
    for group in sorted(STEMS,key=lambda g:max(map(len,g.split())),reverse=True):
        root,*others=group.split()
        for word in others:name=name.replace(word,root) if root not in name else name
    return re.sub("不和谐|不和之","不和",name).removesuffix("攻击")


def weapon(unit,term):
    actions=unit.get("attacks",[])
    for act in actions:
        if act["name"]==term:return term
    key=stem(term)
    for act in actions:
        if key and (stem(act["name"])==key or key in stem(act["name"])):return act["name"]
    if term in {"近战","远程","武器",""}:
        return next((a["name"] for a in actions if not term or term in unit["stat_traits"].get(a["name"],"")),None)
    return None


def combo(unit,option):
    text=unit.get("stat_traits",{}).get("多重攻击","").split("。")[0]
    text=re.sub(r"[一二两三四五六七八九\d]+次攻击[,：:]","",text)
    branches=re.split("或者(?!之后)|或是|或(?!者)",text)
    if not text:return []
    if not 1<=option<=len(branches):raise ValueError("没有这套多重攻击组合")
    last=1
    for branch in branches[:option]:
        seq=[]
        for part in re.split(r"(?:和|以及|并且)(?=[一二两三四五六七八九\d]+次)",branch.split(",并")[0]):
            m=re.search(r"([一二两三四五六七八九\d]+)次(.*)",part)
            if m:
                last=NUM.get(m[1]) or int(m[1]);term=m[2].strip(",， ")
            else:term=part
            name=weapon(unit,term.removesuffix("攻击"))
            if not name:return []
            seq.extend([name]*last)
    return seq


STATS={"力量":"str","敏捷":"dex","体质":"con","体魄":"con","智力":"int","感知":"wis","魅力":"cha"}


DAMAGE=r"(钝击|穿刺|挥砍|劈砍|闪电|雷鸣|强酸|火焰|冷冻|寒冷|力场|死灵|暗蚀|黯蚀|光耀|心灵|毒素)"


def save_profile(text):
    text=re.sub(r"\s+","",text).replace("英尺","尺")
    dc=re.search(r"DC(\d+)",text,re.I)
    stat=re.search("("+"|".join(STATS)+")豁免",text)
    if not dc or not stat:return None
    ranges=[int(v) for v in re.findall(r"(\d+)尺",text)]
    zone="cone" if re.search("锥形|锥状|线形|线状|直线",text) else "sphere" if re.search("半径|周围|每个在|每个位于",text) else "chosen"
    radius=re.search(r"(\d+)尺半径|(?:周围|裂隙)(\d+)尺",text)
    area=int(radius[1] or radius[2]) if radius else ranges[0] if ranges else 0
    damage=re.findall(r"\((\d+d\d+(?:[+-]\d+)?)\)(?:点|的|来自[^。()]{1,10}的)*"+DAMAGE+r"(?:伤害|damage)",text)
    condition=re.search(r"(震慑|麻痹|恐慌|中毒|失能|魅惑)(?:状态|的目标)",text)
    return dict(stat=STATS[stat[1]],dc=int(dc[1]),zone=zone,reach=max(ranges,default=0),radius=area,damage=damage,
                half=bool(re.search("减半|一半",text)),condition=condition[1] if condition else "",
                repeat=bool(re.search("回合结束.{0,6}(?:重复|重新|再次)",text)),text=text)
