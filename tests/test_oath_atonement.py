"""Offline exercise of the saved atonement transaction and witnessed trial."""
import json
import os
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from books import library
from engine import oath_atonement as oath
from engine import rules


class AtonementTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env=patch.dict(os.environ,AIDM_SAVE=str(Path(temp.name)/"oath.sqlite3"))
        env.start();self.addCleanup(env.stop)
        campaign.init()
        self.sources=[library.read(oath.SOURCE),*rules.dmg_options.references("破誓者")]
        self.s=rules.initial()
        create={"op":"create","actor":"hero","name":"霜岚","class":"圣武士","race":"人类","background":"士兵","alignment":"守序邪恶","deity":"提尔"}
        rules.apply(self.s,[create])
        self.advance(5)
        self.break_oath()
        self.actor_id=self.s["party"]["hero"]["id"]
        self.saved("霜岚放下武器，亲手把被扣押的村民送回了家。")
        self.renounce={"op":"oath_atone","mode":"renounce","dm_approved":True,"alignment":"中立善良",
                       "source":oath.SOURCE,"deed_quote":"亲手把被扣押的村民送回了家"}
        self.dedicate={"op":"oath_atone","mode":"dedicate","source":oath.SOURCE,"dm_approved":True,"deity":"提尔",
                       "oath":"奉献之誓","trial":"灰塔试炼","risk":"塔内仍有石像鬼守卫","criterion":"将灰塔的囚徒安全带回村庄"}
        self.restore={"op":"oath_atone","mode":"restore","source":oath.SOURCE}

    def advance(self,n):
        for lv in range(self.s["party"]["hero"]["level"]+1,n+1):
            c=self.s["party"]["hero"];c["xp"]=library.xp_thresholds()[lv-1]
            op={"op":"level"}
            if lv in (4,8,12,16,19):
                a=min(c["abilities"],key=c["abilities"].get);op["asi"]=[a,a]
            rules.apply(self.s,[op])

    def break_oath(self):
        op={"op":"oathbreak","subclass":"破誓者","dm_approved":True,"alignment":"守序邪恶","oath_event":"为了邪恶王座背弃誓言"}
        rules.apply(self.s,[op],self.sources,user_request="我选择守序邪恶，为王座背弃誓言，成为破誓者。")

    def saved(self,text,*,epoch=0,role="assistant",marked=True,foreign=False,stage="done",claimed="玩家的意图"):
        turn=str(uuid.uuid4())
        message={"role":role,"text":text,"action_id":turn,"rolls":[]}
        if marked:message["witnessed_for"]={"hero":"另一位冒险者" if foreign else self.actor_id}
        with campaign.connection() as db:
            db.execute("INSERT INTO turns(id,input,stage,message,epoch) VALUES(?,?,?,?,?)",(turn,claimed,stage,json.dumps(message,ensure_ascii=False),epoch))
        return turn

    def apply(self,*ops,request=None):
        # Exercise the same SQLite-backed witness path as chat adjudication.
        q=request or "我要赎罪，转为中立善良，选择提尔和奉献之誓。"
        with patch("dm.planning.plan_ops",return_value={"ops":list(ops)}):
            _,new,_,_=campaign.apply_plan({"输入":q},self.s,self.sources)
        self.s=new

    def rejected(self,*ops):
        from dm.deepseek import ModelError
        before=deepcopy(self.s)
        with self.assertRaises(ModelError):self.apply(*ops)
        self.assertEqual(before,self.s)

    def test_durable_removal_trial_and_restoration(self):
        self.advance(20)
        rules.apply(self.s,[{"op":"feature","name":"恐惧之王","targets":["hero"]}])
        self.apply(self.renounce)
        c=self.s["party"]["hero"]
        self.assertEqual(c["alignment"],"中立善良");self.assertEqual(c["subclass"],"")
        self.assertFalse(c["spellbooks"]["圣武士"]["domain_spells"])
        self.assertNotIn("恐惧之王",c["resources"])
        self.assertNotIn("恐惧之王",rules.effects.effect_names(c))
        self.apply(self.dedicate)
        self.rejected(self.restore)
        with campaign.connection() as db:db.execute("UPDATE game SET state=?",(campaign.dump(self.s),))
        with campaign.connection() as db:self.s,_=campaign.game(db)
        self.assertEqual(campaign.public_party(self.s)["hero"]["oath_atonement"]["status"],"正在试炼")
        witnessed=self.saved("祭坛重新亮起。霜岚已经完成了灰塔试炼，囚徒也安全回到了村中。")
        self.apply(self.restore)
        c=self.s["party"]["hero"]
        self.assertEqual(c["oath_atonement"]["completion"]["turn"],witnessed)
        self.assertEqual(c["subclasses"]["圣武士"],"奉献之誓")
        self.assertEqual(len(c["domain_spells"]),10);self.assertIn("庇护术",c["domain_spells"])
        self.assertNotIn("炼狱叱喝",c["domain_spells"])
        self.assertIn("至圣光轮",c["subclass_features"]["圣武士"])
        self.rejected(self.restore)
        self.break_oath()
        self.assertEqual(self.s["party"]["hero"]["oath_atonement"]["stage"],"forfeited")
        self.rejected(self.renounce)
        self.assertEqual(self.s["party"]["hero"]["subclass"],"破誓者")

    def test_unsuitable_evidence_cannot_restore_and_ui_reports_progress(self):
        self.saved("霜岚已经完成了灰塔试炼。")
        self.apply({**self.dedicate,**self.renounce,"mode":"begin"})
        for bad in ("如果霜岚完成了灰塔试炼，你就能恢复誓言。","霜岚还没完成灰塔试炼。",
                    "霜岚已经完成了收税任务，但灰塔试炼仍在途中。","祭司已经完成了灰塔试炼，霜岚在一旁等候。",
                    "霜岚自称已经完成了灰塔试炼。"):
            self.saved(bad)
        self.saved("霜岚已经完成了灰塔试炼。",foreign=True)
        self.saved("霜岚已经完成了灰塔试炼。",marked=False)
        self.saved("霜岚已经完成了灰塔试炼。",role="user")
        self.saved("霜岚已经完成了灰塔试炼。",epoch=1)
        self.saved("你想如何行动？",claimed="霜岚已经完成了灰塔试炼。")
        self.rejected({**self.restore,"completion_quote":"完成了灰塔试炼","events":[{"witness":"我通关了"}]})
        self.advance(9)
        c=self.s["party"]["hero"];self.assertEqual(c["level"],9);self.assertEqual(c["subclass"],"")
        self.assertFalse(c["domain_spells"]);self.assertFalse(c["subclass_features"]["圣武士"])
        self.saved("霜岚终于通过了灰塔试炼！")
        self.apply(self.restore)
        self.assertEqual(len(self.s["party"]["hero"]["domain_spells"]),6)

    def test_preconditions_and_batch_failure_roll_back(self):
        self.rejected(self.dedicate)
        self.rejected({**self.renounce,"dm_approved":False})
        self.rejected({**self.renounce,"alignment":"混乱邪恶"})
        self.rejected({**self.renounce,"deed_quote":"霜岚说自己肯定会救人"})
        self.rejected(self.renounce,{**self.dedicate,"oath":"复仇之誓"})
        self.rejected(self.renounce,{**self.dedicate,"deity":"海姆"})
        self.rejected(self.renounce,self.dedicate,self.restore)
        self.apply(self.renounce,self.dedicate)
        c=self.s["party"]["hero"];c["xp"]=library.xp_thresholds()[5]
        with self.assertRaisesRegex(ValueError,"赎罪试炼"):
            rules.apply(self.s,[{"op":"level","subclass":"复仇之誓"}])
        self.assertEqual(self.s["party"]["hero"]["level"],5)

    def test_substituted_deity_and_oath_require_specific_permission(self):
        from dm.deepseek import ModelError
        changed={**self.dedicate,"deity":"海姆","oath":"古贤之誓"}
        request="我要赎罪，转为中立善良，选择海姆并宣古贤之誓。"
        self.apply(self.renounce)
        before=deepcopy(self.s)
        with self.assertRaises(ModelError):self.apply(changed,request=request)
        self.assertEqual(before,self.s)
        self.apply({**changed,"allow_change":True},request=request)
        self.saved("霜岚通过了灰塔试炼。")
        self.apply(self.restore)
        c=self.s["party"]["hero"]
        self.assertEqual((c["deity"],c["subclass"]),("海姆","古贤之誓"))
        self.assertIn("迷踪步",c["spellbooks"]["圣武士"]["domain_spells"])


if __name__=="__main__":unittest.main()
