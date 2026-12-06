"""Live opt-in replay in a new save. Run: python -X utf8 bench_vigor.py <empty-directory>."""
import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from dm import campaign
from books import library
from engine import rules
from engine import rules_vigor as vigor


PROMPTS=[
    "我是吟游诗人艾琳。我和同伴朔风刚约好在庭院里试法，我们都愿意接受。我一只手触碰身边的朔风，另一只手按着自己，花一个二环法术位对我们两人施放英雄气概。这一回合就到这里。",
    "现在由我的邪术师同伴朔风行动。他用自己的材料包，花一个二环契约法术位，对自己施放艾嘉西斯之铠。若与之前得到的临时生命冲突，朔风选择用铠甲提供的新值替换旧值。",
    "我希望朔风再用艾嘉西斯之铠直接给我套上一层霜甲。他仍站在我旁边。如果法术只能给施法者自己，就不要重新施法，也不要改变任何已有防护。"]


def party():
    state=rules.initial();state["scene_location"]="庭院"
    for key,name,job,spells in (("hero","艾琳","吟游诗人",[vigor.HERO]),("companion","朔风","邪术师",[vigor.ARMOR])):
        rules.apply(state,[{"op":"create","actor":key,"name":name,"race":"人类","class":job,"background":"智者","spells":spells},
                           {"op":"equip","actor":key,"main":"","off":"","shield":False}])
        state["party"][key]["inventory"]["材料包"]=1
        for level in (2,3):
            state["party"][key]["xp"]=library.xp_thresholds()[level-1]
            rules.apply(state,[{"op":"level","actor":key}])
    state["scene_positions"]={"庭院":{"hero":0,"companion":5}}
    return state


def brief(s):
    return {"分钟":s["minutes"],"角色":{k:{"姓名":c["name"],"法术位":c["slots"],"契约位":c.get("pact"),
            "专注":c["concentration"],"临时生命":c.get("temp_hp",0),"来源":c.get("temp_hp_source"),"恐慌免疫":rules.spell_hits.immunity(c,"恐慌"),
            "近战命中反伤":vigor.frost(c),"期限":[[e["name"],e["until"]] for e in c.get("effects",[])]} for k,c in s["party"].items()}}


def main():
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);folder=p.parse_args().folder.resolve()
    folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):p.error("请使用空目录。")
    os.environ["AIDM_SAVE"]=str(folder/"campaign.sqlite3")
    library.prepare();campaign.init()
    s=party()
    with campaign.connection() as db:
        _,w=campaign.game(db);w["location"]="庭院"
        w["memories"].append({"kind":"event","topic":"庭院里的两人试法","text":"吟游诗人艾琳和邪术师同伴朔风站在庭院内，相距五尺。朔风同意接受艾琳的英雄气概，之后他要试穿自己施放的艾嘉西斯之铠。","source":"公开约定","visible":True,"epoch":0,"time":0})
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    for i,query in enumerate(PROMPTS):
        tid=str(uuid4());before=brief(s)
        print("turn",i+1,tid,flush=True)
        campaign.run(tid,query)
        with campaign.connection() as db:
            s,_=campaign.game(db)
            info=db.execute("SELECT stage,message FROM turns WHERE id=?",(tid,)).fetchone()
            msg=json.loads(info["message"]);stats=campaign.call_totals(db,tid)
        after=brief(s)
        row={"回合":tid,"输入":query,"叙述":msg["text"],"规则回执":msg["rolls"],"之前":before,"之后":after,"调用":stats}
        with (folder/"receipts.jsonl").open("a",encoding="utf-8") as fp:fp.write(json.dumps(row,ensure_ascii=False)+"\n")
        print(msg["rolls"],after,flush=True)
        assert info["stage"]=="done"
        if i==0:
            assert all(c["恐慌免疫"] and not c["临时生命"] for c in after["角色"].values())
            assert s["party"]["hero"]["concentration"]==vigor.HERO
        elif i==1:
            assert after["角色"]["companion"]["近战命中反伤"]==10 and after["角色"]["hero"]["临时生命"]==rules.mod(s["party"]["hero"],"cha")
        else:assert before==after and not msg["rolls"]


if __name__=="__main__":main()
