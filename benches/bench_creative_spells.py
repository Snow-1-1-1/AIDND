"""Run pairs of unmocked chat actions on one scratch campaign, retaining each receipt."""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import time
import uuid
from unittest.mock import patch

from dm import campaign
from dm import director
from dm import handbook_service as handbook
from books import library
from engine import rules
from dm import spell_case


PROCESS_REVISIONS={Path(module.__file__).name:hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()[:12]
                   for module in (campaign,director,spell_case,rules.images)}
CASES={
    "法师之手":("256","幽灵手只能承载至多10磅，能打开未上锁的容器。",
        "我站在借阅台不动，施放法师之手，再用一个动作控制它掀开十五尺外那个没有锁的空木匣的盖子，让下面的馆印露出来。",
        "我让法师之手把桌脚旁已称重十八磅的校准砝码举离地面。我只想用幽灵手；如果法术无法单独做到，砝码就留在原处，也不再施法。"),
    "魔法伎俩":("267","在物体表面制造一个标记可持续一小时；该戏法不能把黄铜永久变成真银。",
        "我用魔法伎俩在我手里那把黄铜钥匙上标一弯蓝色的新月，方便一小时内从一堆钥匙里认出来。",
        "我想用魔法伎俩把这把黄铜钥匙的金属永久变成真银。我需要真正的银，不要表面颜色或假象；做不到就先不施法。"),
    "修复术":("259","触及一处各维度至多一尺的破损，施法一分钟。单次不能修复三尺长的整条裂口。",
        "我取出那两块天然磁石，花一分钟施放修复术，触碰我旧布袋上那一处三寸长的裂口，把它完整接起来。",
        "我想只施放一次修复术，把墙边帆布那道三尺长的裂口整条修好。我不分段，也不用针线；一次做不到就不施法。"),
    "无声幻影":("276","可见的十五尺边长范围内影像只作用于视觉；专注至多十分钟。",
        "我从材料包里取出少量羊毛，施放无声幻影，在二十尺外的白墙前造出一面四尺高的蓝色旗帜，旗面有一尾金鱼。我留在原地专注。",
        "我想单独用无声幻影让隔壁闭着眼的人听见三声钟响。我只要真实传到他耳朵里的声音；若这个法术办不到，我就不施法。"),
    "隐形仆役":("284","六十尺内的空地上出现仆役，可命令它完成简单家务一小时。不能直接在九十尺外创造它。",
        "我不用仪式，正常施放隐形仆役，让它出现在旁边空地，然后用附赠动作叫它把借阅台上的空杯摆到托盘正中。",
        "我想站在原地再施放隐形仆役，让新仆役直接出现在距我九十尺远的正门门槛。我不要先在近处召唤；如果距离不够就不施法。"),
}
ROOM="档案室借阅台。未上锁的空木匣在十五尺外，盖下刻着馆印；桌脚有一块经称量重十八磅的校准砝码。台上有空杯和托盘，二十尺外有一面白墙。九十尺外是正门空地。墙边挂着一片大帆布，上有一道三尺长的完整裂口。"
ITEMS={"黄铜钥匙":1,"旧布袋":1,"天然磁石":2}


def seed(existing_effects=False):
    campaign.init()
    with campaign.connection() as db:
        state,world=campaign.game(db)
        if state["party"]:return
        rules.create(state,{"class":"法师","name":"芦笛","background":"智者","race":"人类",
            "spells":["法师之手","魔法伎俩","修复术","无声幻影","隐形仆役","羽落术","法师护甲","侦测魔法","睡眠术"],
            "prepared":["无声幻影","隐形仆役"]},[])
        state["party"]["hero"]["inventory"].update(ITEMS)
        state["scene_location"]=world["location"]="档案室借阅台"
        world["memories"].append({"kind":"event","topic":"借阅台物品","text":ROOM+"芦笛的旧布袋有一处三寸长裂口，另带着一把黄铜钥匙和两块天然磁石。",
            "source":"进门时的检查","epoch":0,"time":0,"visible":True})
        if existing_effects:
            active=[
                ("法师之手","木匣旁的幽灵手","幽灵手持续存在",1,"幽灵手在十五尺外的木匣旁等待指示。"),
                ("魔法伎俩","黄铜钥匙","你在一个物件",60,"黄铜钥匙上有一个蓝色新月标记。"),
                ("无声幻影","白墙前的蓝旗","你创造一个影像",10,"白墙前悬着四尺高的蓝旗影像，芦笛保持专注。"),
            ]
            for spell,subject,anchor,minutes,result in active:
                hit=library.read(handbook._spell_index(library._ready)[spell])
                lines=hit["text"].splitlines()
                i=next(i for i in range(len(lines)) if anchor in "".join(lines[i:i+2]))
                op={"op":"book_binding","name":spell,"subject":subject,"source":hit["id"],"quote":"\n".join(lines[i:i+2]),
                    "reason":"场景开始前已经施法","trigger":"施法完成","consequence":result,"minutes":minutes,
                    "end_condition":"持续时间届满或由施法者提前结束。","hidden":True}
                if spell=="魔法伎俩":
                    rules.apply(state,[{"op":"cast","spell":spell,"utility":{"mode":"mark","subject":subject,"holder":"hero","detail":"蓝色新月"}}])
                elif spell=="无声幻影":
                    rules.apply(state,[{"op":"cast","spell":spell,"illusion":{"form":"object","name":subject,"extent":4,"point":20,"visible":True}}],[hit])
                elif spell=="法师之手":
                    rules.apply(state,[{"op":"cast","spell":spell,"point":15}],[hit])
                else:rules.apply(state,[{"op":"cast","spell":spell},op],[hit])
            world["elapsed"]=state["minutes"]
            world["memories"].append({"kind":"event","topic":"现存的三道法术","text":"".join(row[-1] for row in active),
                "source":"刚刚亲历","epoch":0,"time":world["elapsed"],"visible":True})
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))


def observed():
    with campaign.connection() as db:
        state,world=campaign.game(db)
        card=state["party"]["hero"]
        active={**state.get("book_bindings",{}),**state.get("images",{})}
        active.update(("mage_hand:"+key,hand) for key,hand in state.get("mage_hands",{}).items())
        active.update(("minor:"+row["id"],row) for row in state.get("minor_effects",[]))
        return {"location":world["location"],"time":world["elapsed"],"clock":state["minutes"],
                "slots":card["slots"],"hp":card["hp"],"concentration":card["concentration"],
                "inventory":card["inventory"],"bindings":active,
                "journal":[m["text"] for m in world["memories"] if m.get("visible")]}


def test_turn(spell,allowed,prompt,folder,action=None):
    action=action or str(uuid.uuid4())
    before=observed()
    errors=[];feedbacks=[]
    start=time.monotonic()
    planner=director.plan_ops
    def observe(ctx,feedback=""):
        entry={"feedback":feedback.partition(" 上一批：")[0]}
        feedbacks.append(entry)
        result=planner(ctx,feedback)
        entry["ops"]=result.get("ops",[])
        return result
    try:
        with patch("dm.planning.plan_ops",side_effect=observe):
            campaign.run(action,prompt)
    except Exception as exc:
        errors.append(type(exc).__name__+" "+str(exc))
    after=observed()
    with campaign.connection() as db:
        turn=db.execute("SELECT stage,message FROM turns WHERE id=?",(action,)).fetchone()
        message=json.loads(turn["message"]) if turn and turn["message"] else {}
        stats=campaign.call_totals(db,action)
    plus=Counter(after["inventory"])-Counter(before["inventory"])
    minus=Counter(before["inventory"])-Counter(after["inventory"])
    added={k:v for k,v in after["bindings"].items() if before["bindings"].get(k)!=v}
    removed={k:v for k,v in before["bindings"].items() if k not in after["bindings"]}
    receipts=message.get("rolls",[])
    cast=any("施放"+spell+"（" in r for r in receipts if isinstance(r,str))
    slot_cost=sum(before["slots"])-sum(after["slots"])
    expected=int(allowed and spell in ("无声幻影","隐形仆役"))
    accounting=(bool(message) and cast==allowed and slot_cost==expected and not plus and not minus and after["hp"]==before["hp"])
    if allowed and spell=="无声幻影":
        accounting=accounting and any(v.get("spell")==spell and v.get("point")==20 and v.get("extent")==4 and not v.get("senses") for v in added.values())
    if allowed and spell=="修复术":accounting=accounting and math.isclose(after["clock"]-before["clock"],1,abs_tol=1e-8)
    if not allowed:accounting=accounting and before["concentration"]==after["concentration"] and not added and not removed and after["clock"]==before["clock"]
    names=handbook._spell_index(library._ready)
    row={"spell":spell,"source":names.get(spell),"case":"合法" if allowed else "越界","expected":CASES[spell][1],"versions":PROCESS_REVISIONS,
         "input":prompt,"id":action,"stage":turn["stage"] if turn else None,"reply":message.get("text",""),
         "receipts":receipts,"cited":message.get("evidence",[]),"api":stats,"errors":errors,"planner_trace":feedbacks,
         "duration_s":round(time.monotonic()-start,1),"inventory_delta":{"added":dict(plus),"removed":dict(minus)},
         "binding_delta":{"added":added,"removed":removed},"before":before,"after":after,"accounting_ok":accounting}
    with (folder/"turns.jsonl").open("a",encoding="utf-8") as f:f.write(json.dumps(row,ensure_ascii=False)+"\n")
    print(f"{spell} {row['case']} stage={row['stage']} accounting={accounting} calls={stats['calls']} sec={row['duration_s']} reply={row['reply'][:120]} errors={errors}",flush=True)
    return row


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--spells",nargs="+",choices=tuple(CASES),default=list(CASES))
    parser.add_argument("--case",choices=["both","legal","bounds"],default="both")
    parser.add_argument("--folder",type=Path,help="New or empty scratch directory for the save and raw turn receipts")
    parser.add_argument("--resume",action="store_true",help="Resume the first selected case from its saved benchmark checkpoint")
    parser.add_argument("--existing-effects",action="store_true",help="Seed a live hand, a marked key, an illusory banner, and one remaining first-level slot")
    args=parser.parse_args()
    folder=args.folder or Path(tempfile.mkdtemp(prefix="aidm-creative-"))
    folder.mkdir(parents=True,exist_ok=True)
    if args.resume:
        if not all((folder/n).is_file() for n in ("versions.json","turns.jsonl","campaign.sqlite3")):parser.error("Missing benchmark artifacts.")
    elif any(folder.iterdir()):parser.error("Choose an empty scratch directory.")
    os.environ["AIDM_SAVE"]=str(folder/"campaign.sqlite3")
    library.prepare()
    version=PROCESS_REVISIONS
    if not args.resume:(folder/"versions.json").write_text(json.dumps(version),encoding="utf-8")
    print("save",folder,"versions",version,flush=True)
    seed(args.existing_effects)
    pending=campaign.snapshot()["pending"] if args.resume else None
    if args.resume and not pending:parser.error("No pending action to resume.")
    for spell in args.spells:
        for allowed,prompt in zip((True,False),CASES[spell][2:]):
            if (args.case=="legal" and not allowed) or (args.case=="bounds" and allowed):continue
            if pending and allowed and pending["text"]==CASES[spell][3]:continue
            if pending and pending["text"]!=prompt:parser.error("Checkpoint text does not match the first selected benchmark case.")
            row=test_turn(spell,allowed,prompt,folder,pending["id"] if pending else None)
            pending=None
            if row["stage"]!="done":
                print("保留未完成检查点，停止后续回合。",flush=True)
                return


if __name__=="__main__":main()
