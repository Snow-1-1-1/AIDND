"""Replay every PHB spell-field query at the chat entry point in a disposable game."""
import json
import math
import os
import statistics
import tempfile
import time
import uuid
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

from dm import campaign
from dm import deepseek
from dm import handbook_service as handbook
from books import library
from books.catalog import spell_details,tables


def run():
    rows=[]
    names=set().union(*tables()[0].values())
    details=spell_details()

    @lru_cache(maxsize=800)
    def original(source):
        return library.read(source)["text"]

    with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"fields.db")),patch.object(deepseek,"ask",side_effect=AssertionError("规则字段查询调用了模型")):
        campaign.init()
        for name in sorted(names):
            start=time.perf_counter()
            game=campaign.run(str(uuid.uuid4()),f"查规则：{name}的环阶、学派、施法时间、施法距离、成分、持续时间、专注、仪式和基础职业法术表？")
            ms=round((time.perf_counter()-start)*1000,1)
            message=game["messages"][-1]
            reply=handbook.normalize(message["text"])
            refs=message["evidence"]
            stats=message["stats"]
            assert refs and all(r["quote"] in original(r["id"]) for r in refs),name
            for field,key in (("施法时间","time"),("施法距离","distance"),("法术成分","components"),("持续时间","duration")):
                assert handbook.normalize(field+"："+details[name][key]) in reply,name
            assert not game["minutes"] and not any(stats.values()),name
            rows.append({"name":name,"page":details[name]["page"],"ms":ms,"references":len(refs)})
    times=sorted(r["ms"] for r in rows)
    summary={"passed":len(rows),"fields_per_question":9,"checked_citations":sum(r["references"] for r in rows),
             "p50_ms":round(statistics.median(times),1),"p95_ms":times[math.ceil(.95*len(times))-1],
             "input_tokens":0,"output_tokens":0,"api_calls":0}
    return {"summary":summary,"cases":rows}


if __name__=="__main__":
    data=run()
    (Path(__file__).resolve().parents[1]/"审计"/"法术字段回放.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps(data["summary"],ensure_ascii=False))
