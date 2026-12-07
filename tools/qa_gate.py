"""Exercise the active book catalog and a disposable table, optionally using real DM calls."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def character(job="战士",race="人类",**options):
    from engine import rules
    state=rules.initial()
    rules.apply(state,[{"op":"create","actor":"hero","name":"青枝","race":race,"class":job,"background":"士兵",**options}])
    return state


def save(state):
    from dm import persistence
    with persistence.connection() as db:
        db.execute("UPDATE game SET state=? WHERE id=1",(persistence.dump(state),))


def inspect(state):
    from dm import growth_drafts, identity_facts, player_catalog, projection
    hero=state["party"]["hero"]
    save(state)
    sheet=projection.snapshot()["party"]["hero"]
    assert sheet["id"]==hero["id"] and sheet["level"]==hero["level"]
    player_catalog.view(hero)
    for question in ("我的种族特质有哪些？","我的子职特性有哪些？"):
        assert identity_facts.sheet_answer(question,state),question
    assert growth_drafts.hp_evidence(hero["class"])["quote"]
    assert growth_drafts.asi_evidence(hero["class"])["quote"]


def level(state,**choices):
    from engine import rules
    state["party"]["hero"]["xp"]=400000
    rules.apply(state,[{"op":"level",**choices}])


def offline():
    from books import catalog, library, supplements
    from dm import player_catalog, growth_drafts
    from engine import rules, rules_build
    groups=player_catalog.catalog()["groups"]
    from dm import quick_build
    from itertools import product
    for race,job,background in product(catalog.RACE,catalog.CLASS,catalog.BACKGROUND):
        refs=quick_build.evidence({"race":race,"class":job,"background":background})
        assert refs and all(row.get("quote") for row in refs), (race,job,background)
    for race in catalog.RACE:
        state=character(race=race)
        state["party"]["hero"]["xp"]=300
        draft=growth_drafts.checkpoint("我升到战士2级，生命值取固定值。",state,{})
        assert draft and state["party"]["hero"]["level"]==2
        inspect(state)
    for job,(unlock,branches) in catalog.SUBCLASS.items():
        for branch in branches.split():
            state=character(job,**({"subclass":branch} if unlock==1 else {}))
            for n in range(2,max(2,unlock)+1):
                level(state,**({"subclass":branch} if n==unlock else {}))
            assert state["party"]["hero"]["subclasses"][job]==branch
            inspect(state)
    for feat in rules_build.FEATS:
        state=character("战士")
        level(state)
        level(state,subclass="奥法骑士")
        hero=state["party"]["hero"]
        if strike:=supplements.STRIKE_REQUIREMENTS.get(feat):
            rules_build.take_feat(hero,"巨人打击",{"strike":strike})
        if feat=="仪式施法者":hero["abilities"]["int"]=max(13,hero["abilities"]["int"])
        if feat in rules_build.FEAT_STAT:
            attr=rules_build.FEAT_STAT[feat]
            hero["abilities"][attr]=max(13,hero["abilities"][attr])
        level(state,feat=feat)
        assert feat in state["party"]["hero"]["feats"]
        inspect(state)
    counts={}
    names=set()
    files=library._files()
    for kind in ("monster","mpmm","ftd","bgg"):
        if kind not in files:continue
        blocks=re.findall(r"^>## [^\n]+\n(?:^>(?!## )[^\n]*\n?)*",files[kind].read_text(encoding="utf-8-sig"),re.M)
        for block in blocks:
            row=library._parse_monster(block.splitlines(),kind)
            assert row,block.splitlines()[0]
            name=row["name"]
            state=rules.initial()
            rules.apply(state,[{"op":"spawn","id":"qa","monster":name}])
            assert state["enemies"]["qa"]["max_hp"]>0
            names.add(name)
        counts[kind]=len(blocks)
    assert len(names)>0 and all(counts[k]==n for k,n in {"monster":569,"mpmm":260,"ftd":87,"bgg":72}.items() if k in files)
    return {**{k:len(groups[k]) for k in ("race","class","subclass","feat")},"monster_unique":len(names),"blocks":counts}


def live():
    from dm import persistence, turns
    from engine import rules
    state=character("法师",race="宝石龙裔")
    save(state)
    for key,prompt in (("lore","我是初到剑湾的旅人，想向当地向导打听无冬城和深水城的关系。"),
                       ("battle","我用火焰箭攻击面前的水晶龙雏龙，然后结束我的回合。")):
        if key=="battle":
            with persistence.connection() as db:state,_=persistence.game(db)
            rules.apply(state,[{"op":"spawn","id":"dragon","monster":"水晶龙雏龙"},
                               {"op":"start_combat","actors":["hero","dragon"]}])
            combat=state["combat"]
            if combat["order"][combat["index"]]!="hero":rules.apply(state,[{"op":"turn"}])
            save(state)
        start=time.monotonic()
        turns.run(key,prompt)
        with persistence.connection() as db:
            stats=persistence.call_totals(db,key)
            assert db.execute("SELECT stage FROM turns WHERE id=?",(key,)).fetchone()[0]=="done"
            after,_=persistence.game(db)
        assert stats["calls"]>0 and stats["output_tokens"]>0
        if key=="battle":assert len(after["rolls"])>len(state["rolls"])
        hit=stats["cached_tokens"]
        miss=stats["input_tokens"]-hit
        # Official DeepSeek Flash off-peak / peak CNY per million tokens.
        cost=(hit*.02+miss+stats["output_tokens"]*4)/1e6
        print(json.dumps(dict(turn=key,seconds=round(time.monotonic()-start,2),**stats,
                              flash_cny_range=[round(cost,5),round(2*cost,5)]),ensure_ascii=False),flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aidm-gate-") as folder:
        os.environ["AIDM_SAVE"]=str(Path(folder)/"table.sqlite3")
        from dm import persistence
        from books import library
        # Only the immutable book index is shared across gate runs.
        cache=Path(os.getenv("LOCALAPPDATA") or tempfile.gettempdir())/"AIDND"/"qa-books"
        library.DB=cache/"library.sqlite3"
        persistence.init()
        with library.fixed_book_snapshot():
            print(json.dumps(offline(),ensure_ascii=False),flush=True)
        if args.live:live()


if __name__=="__main__":
    main()
