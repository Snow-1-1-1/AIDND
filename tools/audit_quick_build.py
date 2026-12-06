"""Verify every concrete PHB race, class and background at the local character-creation entry."""
import json
from pathlib import Path
from unittest.mock import patch

from dm import deepseek
from dm import campaign
from dm import director
from dm import quick_build
from engine import rules


def audit():
    names=list(quick_build.RACE)
    jobs=list(quick_build.CLASS)
    backgrounds=list(dict.fromkeys([*quick_build.BACKGROUND,*quick_build.BG_VARIANTS]))
    counts={job:0 for job in jobs}
    with patch.object(deepseek,"ask",side_effect=AssertionError("建卡调用了模型")):
        for job in jobs:
            for race in names:
                for bg in backgrounds:
                    state=rules.initial()
                    world=director.fresh_world()
                    q=f"请为主角「照影」建卡：种族为{race}，职业为{job}，背景为{bg}。其余按手册快速建卡。"
                    ck=quick_build.checkpoint(q,state,world)
                    card=state["party"].get("hero") or {}
                    assert (card.get("race"),card.get("class"),card.get("background"))==(race,job,bg),(race,job,bg)
                    assert card["hp"]==card["max_hp"]>0 and card["ac"]>0 and ck["evidence"],(race,job,bg)
                    saved=json.loads(campaign.dump(state))
                    campaign.recover_unfinished_hero(saved)
                    assert set(saved["party"])=={"hero"},(race,job,bg)
                    restored=saved["party"]["hero"]
                    assert restored["name"]=="照影" and set(restored["abilities"])==set(rules.ABILITIES),(race,job,bg)
                    assert restored["inventory"]==card["inventory"] and restored["inventory"],(race,job,bg)
                    assert world==director.fresh_world() and state["minutes"]==0
                    counts[job]+=1
    return {"total":sum(counts.values()),"per_class":counts,"races":names,"backgrounds":backgrounds,
            "model_calls":0,"scope":"PHB一级、主角、明确授权手册默认选择；每种组合检查卡面、依据、时钟与世界状态。"}


if __name__=="__main__":
    result=audit()
    path=Path(__file__).resolve().parents[1]/"审计"/"快速建卡组合核查.json"
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(f"已核验 {result['total']} 种建卡组合")
