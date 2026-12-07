"""Single declared cantrip at a quiet table; compound plans stay with the campaign DM."""
from engine import rules_mending
from engine import transactions
import re

from llm import deepseek
from books import library
from engine import rules_minor_magic as magic
from dm import simple_cast
from dm import spell_case
from books import spell_clauses

CLAUSE={"forecast":"天气状况","bloom":"鲜花","bud":"叶蕾","germinate":"种子","sensory":"感[官观]效应","sound":"某种声音",
        "ignite":"熄灭","extinguish":"熄灭","clean":"清洁","soil":"清洁","warm":"温暖","chill":"温暖","flavor":"调味",
        "mark":"色斑","trinket":"小玩意","image":"小玩意","voice":"声音在","flame":"火焰闪烁","tremor":"地面震动",
        "open":"门或窗","close":"门或窗","eyes":"眼睛","dismiss":"解散|驱散"}


def checkpoint(text,s,world,recent):
    named=[name for name in magic.REF if name in text]
    if len(named)!=1 or len(text)>300:return None
    name=named[0];card=s.get("party",{}).get("hero")
    if card and re.fullmatch(r"(?:我(?:自己)?(?:的|施放的|施展的))?"+name+r"(?:现在|目前)?(?:还剩下|还有|还在维持|正在维持|仍然维持)(?:多少|什么|哪些)(?:个)?(?:持续)?效果[？?。]?",text):
        ref=library.read(magic.REF[name])
        if not ref:return None
        current=[(v["text"],v["until"]) for v in s.get("minor_effects",[]) if v["spell"]==name and v["owner_id"]==card["id"]]
        current.extend((v["consequence"],v["until"]) for _,v in magic.legacy(s,"hero",name))
        quote=next(p["quote"] for row in spell_clauses.clauses_for(name) for p in row["parts"] if "持续时间" in p["quote"])
        proof=spell_case.exact_clause(ref,quote)
        lines=[f"{desc}（记录剩余{max(0,until-s['minutes']):g}分钟）" for desc,until in current]
        message="你这次施放的持续效果："+ "；".join(lines)+"。" if lines else "你目前没有仍在维持的"+name+"效果。"
        return {"sources":[ref],"recall":"","plan":{"ops":[]},"state":s,"world":world,"fixed_reply":message,"outcomes":[],"evidence":[proof]}
    if not card or card.get("travel_separated") or not simple_cast.quiet_scene(s,world,recent):return None
    if not re.search(r"(?:我|请让我|请帮我).{0,32}(?:施放|施展|释放|使用|用|解散|驱散)",text):return None
    if re.search(r"查规则|规则上|能不能用|能否施|可以用吗|需要什么成分|先别|暂不|暂时不|不施放|如果|假如|然后|顺便|再(?:用|问|让|走|施放)|告诉.{1,10}人|超魔|精妙法术|契约|替我施",text):return None
    ref=library.read(magic.REF[name])
    if not ref:return None
    here=world["location"];ctx={"origin":here,"web_terrain":[w["text"] for w in rules_mending.witnesses(world,"hero",card)],
        "weather_reports":magic.weather_reports(world.get("memories",[]),here,world.get("epoch"))}
    grounds=magic.context(s,here)
    door=re.fullmatch(r"我(?:想|要)?(?:用|施放|施展)奇术[，,]?(?:让|把)(?:(?:旁边|手边|面前|身旁)的|这扇|那扇)?([\u3400-\u9fff]{1,12}?[门窗])(?:也|一下|立刻|猛地|马上)*(打开|关上|合上)[。！!]?",text)
    if door and any(door[1] in fact for fact in ctx["web_terrain"]):
        result={"mode":"open" if door[2]=="打开" else "close","subject":door[1]}
    elif name==magic.DRUID and re.fullmatch(r"我(?:想|要)?(?:用|施放|施展)德鲁伊伎俩[，,]?(?:预报|预测|查看|看看|察看)(?:此地|当地|这里)?(?:未来|接下来)?(?:24|二十四)?(?:小时)?的?天气[。！!]?",text):
        result={"mode":"forecast"}
    else:
        result=deepseek.ask("把玩家明确提出的一次戏法转换为一个扁平JSON对象，如 {\"mode\":\"mark\",\"subject\":\"手帕\",\"holder\":\"hero\",\"detail\":\"一只麻雀\"}。书页是唯一法术依据。"
            "如果是提问、含其他行动、需要决定对象、想尝试条文外动作、让别人作反应或有额外后果，返回{\"mode\":\"refer\"}交给主持。可表达的行动直接选mode：即使门已上锁也选open，由引擎核对能否成功。"
            "仅按玩家所指填写subject（真实物件名，按背包或证据原样）、holder（若是明确的本人持物填hero）、detail（纯感官内容）、channel。物件位置由引擎从现场确定，省略point。空中声响等没有物件的落点可填整数point。"
            "解除确实存在的效果用mode:dismiss并给effect_id；不要创造现场物件、位置、数字、所有权和剧情。可用mode："+", ".join(sorted(magic.MODES[name])),
            {"玩家":text,"法术原文":ref["text"],"背包":[k for k,v in card.get("inventory",{}).items() if v>0],
             "当地观察":ctx["web_terrain"][-5:],"当前状况":grounds},stage="戏法意图",temperature=0,max_tokens=230)
        if isinstance(result,dict) and isinstance(result.get("utility"),dict):result=result["utility"]
        if not isinstance(result,dict) or result.get("mode") not in (magic.MODES[name]|{"dismiss"}):return None
    mode=result["mode"]
    op=({"op":"minor_dismiss","effect_id":result.get("effect_id")} if mode=="dismiss" else
        {"op":"cast","spell":name,"utility":{k:v for k,v in result.items() if k in {"mode","point","subject","holder","detail","channel","extent","clear_path"}}})
    if mode=="dismiss":
        if not re.search(r"解散|驱散|解除|结束|取消",text):return None
        if not any(v["id"]==op["effect_id"] and v["spell"]==name for v in s.get("minor_effects",[])) and not any(op["effect_id"]=="legacy:"+tag for tag,_ in magic.legacy(s,"hero",name)):return None
    quote=next((p["quote"] for row in spell_clauses.clauses_for(name) for p in row["parts"]
                if re.search(CLAUSE[mode],"".join(p["quote"].split()))),None)
    if not quote:return None
    proof=[spell_case.exact_clause(ref,quote)];sources=[ref]
    if mode=="forecast":
        table=library.read(magic.WEATHER)
        if not table:return None
        sources.append(table);proof.append(spell_case.exact_clause(table,"你可以选择一项适合战役的天气或按表格"))
    plan={"ops":[op],"verified":proof,"citations":[r["id"] for r in sources],"intrinsic_time_only":True}
    base={"sources":sources,"recall":"","plan":plan,"state":s}
    try:out=transactions.apply(s,[op],sources,user_request=text,travel_context=ctx)
    except ValueError as exc:
        return {**base,"plan":{"ops":[]},"world":world,"fixed_reply":str(exc),"evidence":proof,"outcomes":[]}
    line="".join(out)
    plan["road_scene"]={"observations":line,"minutes":0,"location":here,"canonical_scene":True,"trail_witnesses":{"hero":card["id"]},
                        "memories":[{"kind":"event","topic":name,"text":line,"witness":line,"source":"现场","audience":"hero"}]}
    return {**base,"outcomes":out,"rolls":[]}
