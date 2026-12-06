"""Play two social spells through public chat, with honest dice and an isolated SQLite game."""
import argparse
import json
import os
import time
import uuid
from pathlib import Path

from dm import campaign
from engine import rules as r


def run(folder):
    folder.mkdir(parents=True,exist_ok=False)
    os.environ["AIDM_SAVE"]=str((folder/"game.sqlite3").resolve())
    campaign.init()
    result={"存档":os.environ["AIDM_SAVE"],"场景设置":"普通聊天创建一级诗人。两名有地精数据块的渡口值守者位于5尺及10尺处，预存其平日按规矩接待陌生旅客的中立态度。所有对话、施法与骰子走真实入口。","回合":[]}
    def say(line):
        action=str(uuid.uuid4());start=time.monotonic()
        with campaign.connection() as db:
            state,_=campaign.game(db);old=len(state["rolls"])
        snap=campaign.run(action,line);msg=snap["messages"][-1]
        with campaign.connection() as db:
            s,w=campaign.game(db);h=s["party"].get("hero",{})
            row={"输入":line,"回复":msg["text"],"耗时毫秒":round((time.monotonic()-start)*1000),
                 "模型":campaign.call_totals(db,action),"条文":[e["id"] for e in msg["evidence"]],"地点":w["location"],
                 "分钟":s["minutes"],"当前法术位":h.get("slots"),"施法者专注":h.get("concentration"),
                 "实际新增骰据":s["rolls"][old:],"NPC各自魔法记忆":{key:r.social_magic.npc_memory(s,key) for key in ("one","two")},
                 "仍在生效":{key:[f["source"] for f in card.get("effects",[]) if f.get("source") in r.social_magic.REF] for key,card in r.effects.all_units(s).items()},
                 "请求":{key:(s.get("social_contacts",{}).get(key,{}).get("requests") or [None])[-1] for key in ("one","two")}}
        result["回合"].append(row)
        (folder/"回放.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        return row
    say("请为主角「绛岚」建卡：种族为人类，职业为吟游诗人，背景为智者。职业戏法选交友术、恶言相加。已知一环法术选魅惑人类、侦测魔法、治愈真言、雷鸣波。保留以上自选，其余按手册快速建卡。")
    with campaign.connection() as db:
        s,w=campaign.game(db);assert s["party"]["hero"]["name"]=="绛岚"
        place="溪边的值守驿站";s["scene_location"]=w["location"]=place
        for k,name in (("one","栎叶"),("two","灰耳")):
            r.apply(s,[{"op":"spawn","id":k,"monster":"地精","name":name}])
            s["social_contacts"] = s.get("social_contacts",{})
            s["social_contacts"][k]={"name":name,"baseline":"冷漠","reason":"这两位值守者按规矩接待陌生旅客。","requests":[]}
        s.setdefault("scene_positions",{})[place]={"hero":0,"one":5,"two":10}
        w["memories"].append({"kind":"event","visible":True,"epoch":w["epoch"],"source":"亲历 · "+place,
            "time":s["minutes"],"action":"场景夹具","topic":"渡口值守者","text":"两位地精值守者栎叶和灰耳照例问候来往旅客。你在溪边的值守驿站，栎叶在你身前5尺，灰耳在同一方向10尺处。"})
        db.execute("UPDATE game SET state=?,world=?",(campaign.dump(s),campaign.dump(w)))
    charm=say("我对灰耳施放魅惑人类。")
    assert len(charm["实际新增骰据"])==1 and r.social_magic.REF[r.social_magic.PERSON] in charm["条文"],charm["回复"]
    friends=say("我对栎叶施放交友术。")
    assert friends["施法者专注"]=="交友术",friends["回复"]
    talk=say("我向栎叶游说：我不会耽误你的值守，请你指给我附近可以徒步过河的浅滩。我原地交涉，想用魅力（游说）检定看看他是否愿意指路。")
    result["交涉取得优势"]=any(d.get("advantage")==1 for d in talk["实际新增骰据"])
    end=say("我结束对交友术的专注。")
    assert end["NPC各自魔法记忆"]["one"] and not end["施法者专注"]
    (folder/"回放.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("folder",type=Path);p.add_argument("report",type=Path);args=p.parse_args()
    result=run(args.folder)
    args.report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("完成",len(result["回合"]),"条聊天。交涉取得优势",result["交涉取得优势"])
