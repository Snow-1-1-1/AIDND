"""Run a Knowledge cleric's creation, advancement and temporary tool check in real chat."""
import argparse
import json
import os
from pathlib import Path
from time import monotonic
from uuid import uuid4

from dm import campaign
from dm import deepseek


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str((folder/"campaign.sqlite3").resolve())
    campaign.init()
    report={"预置":"从空存档通过第一条消息建卡。之后给同一角色登记先前护送所得300 XP、木雕工具与练习木块，以及木匠工坊当前位置。后续升级、能力、判骰和等待均由聊天提交。","回合":[]}
    def turn(text):
        key=str(uuid4());start=monotonic();errors=[]
        for attempt in range(2):
            try:
                snap=campaign.run(key,text);break
            except deepseek.ModelError as exc:
                errors.append(str(exc))
                if attempt:raise
        seconds=round(monotonic()-start,3)
        card=snap["party"]["hero"];msg=snap["messages"][-1]
        with campaign.connection() as db:
            state,_=campaign.game(db)
        row={"玩家":text,"回合号":key,"答复":msg["text"],"引用":[r["id"] for r in msg["evidence"]],"等级":card["level"],
             "分钟":snap["minutes"],"领域":card["knowledge_domain"],"引导神力":card["resources"].get("引导神力"),"木块":card["inventory"].get("练习木块"),
             "回合用量":msg["stats"],"端到端秒":seconds,"续办":errors}
        report["回合"].append(row);(folder/"回放.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print(card["level"],row["分钟"],row["回合用量"],seconds,flush=True)
        return row,state
    first,_=turn("请为主角「知秋」建卡：种族为人类，职业为牧师，背景为士兵。子职选知识领域。知识祝福技能选历史、自然。知识祝福语言选精灵语、地精语。其余按手册快速建卡。")
    assert first["领域"]["languages"]==["精灵语","地精语"]
    with campaign.connection() as db:
        state,world=campaign.game(db);card=state["party"]["hero"]
        card["xp"]=300;card["inventory"].update({"木雕工具":1,"练习木块":1})
        world["location"]=state["scene_location"]="木匠工坊"
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(state),campaign.dump(world)))
    lv,_=turn("我已经攒够经验，现在将牧师从一级提升到二级。")
    assert lv["等级"]==2
    active,_=turn("我用引导神力施展岁月知识，选择木雕工具。")
    assert active["引导神力"]["remaining"]==0 and active["领域"]["temporary"]["subject"]=="木雕工具"
    before,_=turn("我现在凭岁月知识熟练什么？还剩多久？")
    assert before["分钟"]==active["分钟"]
    tested,after=turn("我用木雕工具在练习木块上刻一个船形花纹。请为刻清细节实际掷一次敏捷检定，难度由DM决定。")
    rolls=[r for r in after["rolls"] if r.get("knowledge_proficiency")=="tool"]
    assert rolls and {"phb:r59-1960","phb:r154-0"}<=set(tested["引用"])
    report["实际掷骰"]=rolls
    end,_=turn("我在工坊原地等待十分钟。")
    assert "temporary" not in end["领域"] and end["分钟"]>=active["分钟"]+10
    later,_=turn("我现在凭岁月知识熟练什么？")
    assert "没有生效" in later["答复"]
    (folder/"回放.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);run(p.parse_args().folder)
