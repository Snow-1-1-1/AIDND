"""Exercise Stunning Strike through the ordinary chat and save paths."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from engine import rules
from tests.test_mobility import party, combat
from tests.test_build import raise_level


def run():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["AIDM_SAVE"] = str(Path(tmp) / "stun.sqlite")
        campaign.init()
        state = party("武僧")
        for _ in range(4):
            raise_level(state)
        combat(state)
        state["combat"]["positions"].update(hero=0, goblin=5)
        state["enemies"]["goblin"].update(hp=50, max_hp=50)
        with campaign.connection() as db:
            _, world = campaign.game(db)
            world["location"] = state["scene_location"]
            db.execute("UPDATE game SET state=?,world=?", (campaign.dump(state), campaign.dump(world)))
        request = "我用徒手打击攻击地精一次，命中就花一点气发动震慑拳。我先不结束回合。"
        action = str(uuid4())
        with patch("engine.checks.dice",side_effect=[18,3,1]):
            msg = campaign.run(action,request)["messages"][-1]
        print(msg["rolls"], msg["stats"], flush=True)
        assert [f for f in msg["faces_by_row"] if f] == [[18],[3],[1]]
        assert "phb:r79-54" in [e["id"] for e in msg["evidence"]]
        assert campaign.run(action,request)["messages"][-1]["rolls"] == msg["rolls"]
        with campaign.connection() as db:
            state,_ = campaign.game(db)
            assert state["party"]["hero"]["resources"]["气"]["remaining"] == 4
            assert "震慑" in rules.conditions.all_names(state["enemies"]["goblin"])


if __name__ == "__main__":
    run()
