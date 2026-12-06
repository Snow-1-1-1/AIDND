"""Bounded integration replay. DM scenes are fixtures; only the optional spell verdict goes online."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import deepseek
from dm import director
from dm import handbook_service as handbook
from books import library
from engine import rules
from benches.bench_road import DRIVE
from tests.test_adventure_opening import CREATE, OPEN


def say(text):
    return campaign.run(str(uuid4()),text)


def read():
    with campaign.connection() as db:
        return campaign.game(db)


def play(text,ops,line,source,place,route="主线",npc=None):
    ref=library.read(source)
    assert ref and ref["text"]
    draft={"observations":line,"location":place,"minutes":0,"canonical_scene":True,
           "storyline":{"route":route,"id":source,"cause":line},
           "memories":[{"kind":"event","topic":place,"text":line,"witness":line,"source":source,"audience":"hero"}]}
    if npc:
        draft["npc_updates"]=[{"name":npc,"field":"变化","subject":place,"fact":line,"source":source,"cause":text}]
    with patch("dm.retrieval.look_up",return_value=([ref],"",[],False)),patch("dm.planning.plan_ops",return_value={"ops":ops}),patch("dm.narration.resolve",return_value=draft):
        snap=say(text)
    assert line in snap["messages"][-1]["text"],snap["messages"][-1]["text"]
    return snap


def journey():
    campaign.init()
    assert say(CREATE)["party"]["hero"]
    say(OPEN)
    say(DRIVE)
    assert len(read()[0]["enemies"])>=4
    say("我们绕过路障，继续驾着货车前往凡达林。")
    say("我去巴森补给店。")
    say("我把刚铎托付的货车和补给交给巴森。")
    hero=read()[0]["party"]["hero"]
    say("我离开巴森补给店，回到主街。")
    line="你从十尺高的货棚跃下，把卡住的木闩顶开。巴森扶住木门，让其他人过去。"
    from adventures.lost_mine import adventure_trail
    fall=adventure_trail.FALL if hasattr(adventure_trail,"FALL") else "phb:r183-705"
    ref=library.read(fall)
    assert "坠落" in ref["text"],ref["title"]
    op={"op":"ruling","actor":"hero","target":"hero","kind":"damage","dice":"1d6","source":fall,"reason":"从十尺货棚坠地"}
    with patch("engine.checks.dice",return_value=2):
        snap=play("我跳下十尺高的货棚去顶开木闩。",[op],line,fall,"凡达林货棚","支线","巴森")
    assert snap["party"]["hero"]["hp"]==hero["hp"]-2 and snap["notebook"]
    play("我要长休。",[{"op":"rest","kind":"long"}],"你在镇上休息一夜。","phb:r186-1215","凡达林")
    # Compressed chapter-three rescue and map disclosure; preserve the witnessed route.
    clue="你把刚铎带回镇口。刚铎向你指明了通往回声洞的路线。"
    play("我救出被囚的刚铎，请他指路。",[{"op":"advance","minutes":960}],clue,"campaign:L1933","凡达林",npc="刚铎·寻岩者")
    print("before restart",flush=True)


def ending():
    campaign.init()
    old,world=read()
    assert world["location"]=="凡达林" and world["route"]=="主线"
    assert any("货棚" in n["text"] for n in campaign.snapshot()["notebook"])
    assert any("木闩" in str(p["history"]) for p in world["people"].values())
    with patch("engine.checks.dice",return_value=10):
        for prompt in ("我从凡达林向回声洞徒步。","沿原路继续走到入口就停。"):
            if read()[1]["location"]=="回声洞入口":break
            result=say(prompt); print(result["messages"][-1]["text"],flush=True)
    assert read()[1]["location"]=="回声洞入口"
    # Replay the table's surrender and rescue before settling the module's share.
    line="你们解救了南卓，将黑蜘蛛捆住交给守卫。矿井重回寻岩者手中。"
    play("我们解救南卓，把黑蜘蛛交给守卫。",[],line,"campaign:L2354","回声洞",npc="南卓·寻岩者")
    assert "黑蜘蛛" in str(read()[1]["people"]["南卓·寻岩者"]["history"])
    cash=campaign.snapshot()["party"]["hero"]["equipment_view"]["wallet_cp"]
    ref=library.read("campaign:L2354")
    assert "10%" in ref["text"]
    ask=deepseek.ask
    count=0
    def limited(*args,**kwargs):
        nonlocal count
        count+=1
        if count>5:raise AssertionError("终章调用预算已用尽")
        return ask(*args,**kwargs)
    with patch.object(deepseek,"ask",side_effect=limited),patch("dm.retrieval.look_up",return_value=([ref],{"mode":"交谈","topic":"刚铎与南卓"},[],False)):
        snap=say("我问刚铎和南卓，矿井收复后谁来管理？他们愿意给我们什么约定？我听他们亲口说。")
    assert snap["party"]["hero"]["equipment_view"]["wallet_cp"]==cash
    state,w=read()
    reward=lambda text:any(x in text for x in ("10%","百分之十","一成","十分之一"))
    assert reward(snap["messages"][-1]["text"]),snap["messages"][-1]["text"]
    assert reward(str(w["people"])) and any(reward(n["text"]) for n in campaign.snapshot()["notebook"])
    print("终章实际调用",count,flush=True)



def spell(live):
    from dm import spell_case
    from tests.test_rules import make
    campaign.init()
    with campaign.connection() as db:
        state,world=campaign.game(db)
        make(state,spells=["油腻术"],prepared=["油腻术"])
        db.execute("update game set state=?",(campaign.dump(state),))
    ref=handbook.spell_references("油腻术")[0]
    text="我对面前十尺处无人空地施放油腻术。"
    plan={"ops":[{"op":"cast","spell":"油腻术"}]}
    ctx=director.context(text,[],state,world,[ref],"")
    with patch.object(deepseek,"ask",wraps=deepseek.ask) as budget:
        if not live:raise ValueError("spell verification requires one live verdict")
        spell_case.adjudicate(ctx,plan,[("油腻术",ref)])
        assert budget.call_count==1
    # Replay this actual verdict; avoid paying for a second identical adjudication.
    with patch.object(spell_case,"adjudicate"),patch.object(deepseek,"ask",return_value={"ok":True}):
        snap=play(text,plan["ops"],"空地上铺满光滑的油脂。",ref["id"],world["location"])
    assert snap["active_rules"] and snap["active_rules"]==campaign.snapshot()["active_rules"]
    assert snap["party"]["hero"]["slots"]==[1]
    assert any("油腻术" in r["label"] for r in snap["active_rules"])


if __name__=="__main__":
    if sys.argv[1:]==["ending"]:
        ending()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["AIDM_SAVE"]=str(Path(tmp)/"journey.db")
            with patch.object(deepseek,"ask",side_effect=AssertionError("未预期的联网")):journey()
            subprocess.run([sys.executable,"-X","utf8","-m","benches.bench_release_journey","ending"],cwd=Path(__file__).parents[1],check=True)
            os.environ["AIDM_SAVE"]=str(Path(tmp)/"spell.db")
            if "--journey-only" not in sys.argv:spell(True)
        print("verified")



