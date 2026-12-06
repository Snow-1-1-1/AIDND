"""Replay a declared Charger shove against a fresh combat fixture."""
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import deepseek
from engine import rules
from tests.test_feats import arena


def run():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["AIDM_SAVE"] = str(Path(tmp) / "charger.sqlite")
        campaign.init()
        state = arena("冲锋手", distance=15)
        hero = state["party"]["hero"]
        rules.build.equip_hands(hero, {"main":"", "off":""})
        assert hero["inventory"]["长剑"] > 0
        with campaign.connection() as db:
            _, world = campaign.game(db)
            state["scene_location"] = world["location"] = "训练场"
            db.execute("UPDATE game SET state=?,world=?", (campaign.dump(state), campaign.dump(world)))
        action = str(uuid4())
        start = time.perf_counter()
        scene_equipment = []
        ask = deepseek.ask
        def observe(system, payload, **kwargs):
            if kwargs.get("stage") == "场景与记忆":
                sheet = payload["结算后队伍"]["hero"]
                assert payload["可见敌人的武器记录"] == {"g":"手持物未确认"}
                assert payload["结算后与主角相距（尺）"]["g"] == 12
                scene_equipment.append((sheet["hands"], sheet["armor"], sheet["shield"]))
            return ask(system, payload, **kwargs)
        with patch("engine.checks.dice", side_effect=[2, 18]), patch.object(deepseek, "ask", side_effect=observe):
            snapshot = campaign.run(action, "我用动作疾走，直线向地精前进10尺，接着用冲锋手的附赠动作推撞它，成功就把它向前推开7尺。我先留在这里，不结束回合。")
        message = snapshot["messages"][-1]
        with campaign.connection() as db:
            state, _ = campaign.game(db)
            print(campaign.call_totals(db, action), round(time.perf_counter() - start, 2))
        print(message["text"], message["rolls"])
        assert scene_equipment and all(row == ({"main":"","off":""},hero["armor"],False) for row in scene_equipment)
        assert state["combat"]["positions"] == {"hero":10, "g":22}
        assert state["combat"]["order"][state["combat"]["index"]] == "hero"
        assert "phb:r165-1279" in [entry["id"] for entry in message["evidence"]]
        assert [roll["faces"] for roll in state["rolls"][-2:]] == [[2],[18]]


if __name__ == "__main__":
    run()
