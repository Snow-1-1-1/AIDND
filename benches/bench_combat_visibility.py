"""Verify public combat and real narration when a foe's position is unknown."""
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import deepseek
from tests.test_feats import arena


def run():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["AIDM_SAVE"] = str(Path(tmp) / "visibility.sqlite")
        campaign.init()
        state = arena("警觉", distance=37)
        state["enemies"]["g"].update(name="铜铃哨兵", conditions=["隐形"])
        with campaign.connection() as db:
            _, world = campaign.game(db)
            state["scene_location"] = world["location"] = "训练场"
            db.execute("UPDATE game SET state=?,world=?", (campaign.dump(state), campaign.dump(world)))

        ask = deepseek.ask
        stages = []
        def observe(system, payload, **kwargs):
            stages.append(kwargs.get("stage"))
            return ask(system, payload, **kwargs)

        start = time.monotonic()
        with patch.object(deepseek, "ask", side_effect=observe):
            snapshot = campaign.run(str(uuid4()), "我留在原地用动作闪避，等对方先露出破绽。先别结束我的回合。")
        message = snapshot["messages"][-1]
        print(message["text"], message["stats"], round(time.monotonic()-start, 2))
        assert "场景与记忆" not in stages and "规则裁定" not in stages
        assert snapshot["combat"] == {"round":1,"active":"hero"}
        assert "眼下看不见对手的动作" in message["text"]
        assert "phb:r192-1526" in [ref["id"] for ref in message["evidence"]]
        assert any("回避" in line for line in message["rolls"])
        for value in ("37", "三十七", "铜铃哨兵"):
            assert value not in message["text"]
        assert campaign.snapshot()["messages"][-1]["text"] == message["text"]


if __name__ == "__main__":
    run()
