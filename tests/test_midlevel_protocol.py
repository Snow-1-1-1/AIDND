"""Natural-language turn regression with only the model transport simulated."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import deepseek
from engine import rules as r
from tests.test_rules import make
from tests.test_build import raise_level


class ProtocolTurnTests(unittest.TestCase):
    def turn(self, state, question, name, guide, op, expected):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, AIDM_SAVE=str(Path(folder)/"game.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                _, world = campaign.game(db)
                world["location"]="庭院"
                db.execute("UPDATE game SET state=?,world=?", (campaign.dump(state), campaign.dump(world)))
            stages=[]
            def reply(system, payload, *, stage, **kwargs):
                stages.append(stage)
                if stage=="分流与检索词":
                    return {"mode":"行动","searches":[{"kind":"phb","q":name}],"claims":[]}
                if stage=="规则裁定":
                    self.assertIn(guide,system)
                    hits=payload["资料摘录"]
                    hit=next(h for h in hits if name in h["text"])
                    quote=next(line for line in hit["text"].splitlines() if name in line)
                    return {"ops":[op],"evidence":[{"id":hit["id"],"quote":quote}]}
                if stage=="场景与记忆":
                    self.assertIn(expected,campaign.dump(payload))
                    return {"observations":expected,"location":"庭院","memories":[],"minutes":0}
                if stage=="结算复核":return {"ok":True}
                self.fail(stage)
            with patch.object(deepseek,"ask",side_effect=reply),patch("engine.checks.dice",return_value=20):
                msg=campaign.run(str(uuid4()),question)["messages"][-1]
            self.assertEqual(stages.count("规则裁定"),1)
            self.assertIn(expected,msg["text"])
            with campaign.connection() as db:return campaign.game(db)[0]

    def party(self, job, spell=None):
        s=r.initial()
        make(s,job)
        if spell:
            for i in range(8):raise_level(s,**({"subclass":"塑能学派"} if i==0 and job=="法师" else {}))
        make(s,"战士","companion",name="云杉")
        s.update(scene_location="庭院",scene_positions={"庭院":{"hero":0,"companion":5}})
        c=s["party"]["hero"]
        c["hands"]={"main":"","off":""}
        c["inventory"]["材料包"]=1
        if spell:
            if job=="法师":c["spellbooks"][job]["spells"].append(spell)
            r.apply(s,[dict(op="rest",kind="long"),{"op":"prepare","class":job,"prepared":[spell]}])
        return s

    def test_banish(self):
        s=self.party("法师","放逐术")
        r.apply(s,[dict(op="spawn",id="foe",monster="地精",name="灰耳")])
        s["scene_positions"]["庭院"]["foe"]=10
        s=self.turn(s,"我对灰耳施放放逐术。","放逐术",r.planar.CONTRACTS["放逐术"],dict(op="cast",spell="放逐术",target="foe"),"灰耳豁免成功，未被放逐。")
        self.assertFalse(s["enemies"]["foe"].get("banished"))
        self.assertIn("灰耳 放逐术魅力豁免",s["rolls"][-1]["text"])

    def test_restore(self):
        s=self.party("牧师","高等复原术")
        c=s["party"]["hero"]
        c["inventory"]["钻石粉（100gp）"]=1
        r.conditions.apply_condition(s,"companion","石化",{},[])
        s=self.turn(s,"我触碰云杉，施放高等复原术解除石化。","高等复原术",r.restoration.CONTRACTS["高等复原术"],dict(op="cast",spell="高等复原术",target="companion",cure="石化"),"石化得到复原")
        self.assertNotIn("石化",r.conditions.all_names(s["party"]["companion"]))
        self.assertFalse(s["party"]["hero"]["inventory"].get("钻石粉（100gp）"))

    def test_door(self):
        s=self.party("法师","任意门")
        with self.assertRaisesRegex(ValueError,"willing_targets"):
            r.apply(s,[dict(op="cast",spell="任意门",targets=["companion"],point=100)])
        s=self.turn(s,"云杉同意跟我走，我施放任意门带他传到一百尺处。","任意门",r.planar.CONTRACTS["任意门"],dict(op="cast",spell="任意门",targets=["companion"],willing_targets=["companion"],point=100),"传送至100尺处")
        self.assertEqual(s["scene_positions"]["庭院"],{"hero":100,"companion":100})

    def test_powder_choice(self):
        s=self.party("牧师","高等复原术")
        r.conditions.apply_condition(s,"companion","石化",{},[])
        cast=dict(op="cast",spell="高等复原术",target="companion",cure="石化")
        inventory=s["party"]["hero"]["inventory"]
        inventory["钻石粉（50gp）"]=1
        with self.assertRaisesRegex(ValueError,r"cast\.item"):r.apply(s,[cast])
        inventory.update({"钻石粉（100gp）":1,"钻石粉（200gp）":1})
        with self.assertRaisesRegex(ValueError,r"cast\.item"):r.apply(s,[cast])
        r.apply(s,[{**cast,"item":"钻石粉（100gp）"}])
        inventory=s["party"]["hero"]["inventory"]
        self.assertFalse(inventory.get("钻石粉（100gp）"))
        self.assertEqual(inventory["钻石粉（200gp）"],1)

    def test_stillness(self):
        s=self.party("武僧")
        c=s["party"]["hero"];c["level"]=c["class_levels"]["武僧"]=7
        c["conditions"]=["恐慌"]
        s=self.turn(s,"我调匀呼吸，用心如止水摆脱恐慌。","心如止水","feature(name:'心如止水'",dict(op="feature",name="心如止水",condition="恐慌"),"恐慌")
        self.assertNotIn("恐慌",r.conditions.all_names(s["party"]["hero"]))
