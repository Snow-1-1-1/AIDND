from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from dm import campaign
from dm import director
from books import library
from engine import rules as r
from dm import simple_cast
from dm import quick_build


def wizard_party():
    s=r.initial()
    for key,name in (("hero","南星"),("companion","松岚")):
        r.apply(s,[{"op":"create","actor":key,"name":name,"class":"法师","race":"人类","background":"智者",
                    "spells":["法师护甲","虚假生命"],"prepared":["法师护甲","虚假生命"]}])
        r.apply(s,[{"op":"equip","actor":key,"main":"","off":""}])
    s["scene_location"]="旅店内室"
    s["scene_positions"]={"旅店内室":{"hero":0,"companion":5}}
    return s


class PersonalWardTests(unittest.TestCase):
    def test_reported_speech_and_questions_do_not_authorize_a_cast(self):
        op={**self.mage,"actor":"companion","willing_targets":["hero"]}
        before=deepcopy(self.s)
        for text,ctx in (("松岚说：“我愿意。”",{}),("商人回答：「我接受。」",{}),
                         ("如果我同意接受法师护甲，会消耗谁的法术位？",{"last_scene":"南星同意接受法师护甲。"})):
            with self.subTest(text=text),self.assertRaises(ValueError):
                r.apply(self.s,[op],user_request=text,travel_context=ctx)
            self.assertEqual(before,self.s)
        r.apply(self.s,[op],user_request="我回答：“我愿意接受法师护甲。”")
        self.assertIn("法师护甲",r.effects.effect_names(self.s["party"]["hero"]))

    def test_players_latest_explicit_decision_overrides_scene(self):
        op={**self.mage,"actor":"companion","willing_targets":["hero"]}
        previous={"last_scene":"南星点头同意接受法师护甲。"}
        before=deepcopy(self.s)
        for request in ("我不愿意接受法师护甲。","我同意让松岚给我施放法师护甲，但我后来反悔了。"):
            with self.assertRaisesRegex(ValueError,"拒绝"):
                r.apply(self.s,[op],user_request=request,travel_context=previous)
            self.assertEqual(self.s,before)
        r.apply(self.s,[op],user_request="我不同意。想了一下，我现在愿意接受法师护甲。")
        self.assertIn("法师护甲",r.effects.effect_names(self.s["party"]["hero"]))

    def test_named_companion_needs_current_scene_consent_before_local_cast(self):
        text="让主角「南星」施放「法师护甲」，目标是同伴「松岚」。"
        world={"location":"旅店内室"}
        before=deepcopy(self.s)
        scene={"role":"assistant","scene_place":"旅店内室","scene_offset":0,"text":"松岚拒绝接受法师护甲。"}
        self.assertIsNone(simple_cast.checkpoint(text,self.s,world,[dict(scene,scene_place="城外")]))
        denied=simple_cast.checkpoint(text,self.s,world,[scene])
        self.assertIn("愿意",denied["fixed_reply"])
        self.assertEqual(before,self.s)
        for reversal in ("随后她改口拒绝了。","松岚撤回同意。"):
            scene["text"]="松岚点头同意接受法师护甲。"+reversal
            denied=simple_cast.checkpoint(text,self.s,world,[scene])
            self.assertIn("愿意",denied["fixed_reply"])
            self.assertEqual(before,self.s)
        scene["text"]="松岚点头同意接受法师护甲。"
        ck=simple_cast.checkpoint(text,self.s,world,[scene])
        self.assertEqual(set(ck["plan"]["road_scene"]["trail_witnesses"]),{"hero","companion"})
        self.assertIn("法师护甲",r.effects.effect_names(self.s["party"]["companion"]))
        self.assertEqual(self.s["party"]["companion"]["slots"],[2])
        self.assertEqual(self.s["party"]["hero"]["slots"],[1])

    def setUp(self):
        self.s=wizard_party()
        self.c=self.s["party"]["hero"]
        self.mage={"op":"cast","spell":"法师护甲","target":"hero"}

    def test_companion_sheet_self_cast_spends_only_their_slot(self):
        text="让同伴「松岚」使用法师来源施放「法师护甲」，目标是自己。"
        hero=deepcopy(self.c)
        world={"location":"旅店内室"}
        result=simple_cast.checkpoint(text,self.s,world,[])
        self.assertEqual(result["plan"]["ops"][0]["target"],"companion")
        self.assertEqual(result["plan"]["road_scene"]["minutes"],.1)
        other=self.s["party"]["companion"]
        self.assertIn("法师护甲",r.effects.effect_names(other))
        self.assertEqual(other["slots"],[1])
        self.assertEqual(self.s["party"]["hero"]["slots"],hero["slots"])
        self.assertNotIn("法师护甲",r.effects.effect_names(self.s["party"]["hero"]))
        other["travel_separated"]=True
        self.assertIsNone(simple_cast.checkpoint(text,self.s,world,[]))

    def test_plain_sheet_cast_requires_current_named_actor_and_complete_request(self):
        world={"location":"旅店内室"}
        text="让同伴「松岚」施放「法师护甲」，目标是自己。"
        before=deepcopy(self.s)
        for other in (text.replace("松岚","南星"),text+"然后搜查客房。",text.replace("目标是自己。","")):
            self.assertIsNone(simple_cast.checkpoint(other,self.s,world,[]))
        self.assertEqual(self.s,before)
        result=simple_cast.checkpoint(text,self.s,world,[])
        self.assertEqual(result["plan"]["ops"][0],{"op":"cast","actor":"companion","target":"companion","spell":"法师护甲"})
        self.assertEqual(self.s["party"]["companion"]["slots"],[1])
        self.assertEqual(self.s["party"]["hero"]["slots"],[2])

    def test_two_casters_on_one_target_keep_separate_grants(self):
        initial=self.c["ac"]
        r.apply(self.s,[self.mage])
        first=self.s["party"]["hero"]["effects"][-1]
        r.apply(self.s,[{**self.mage,"actor":"companion","willing_targets":["hero"]}])
        self.assertEqual(self.s["party"]["hero"]["ac"],initial+3)
        r.apply(self.s,[{"op":"dismiss_mage_armor"}])
        active=self.s["party"]["hero"]["effects"]
        self.assertNotIn(first["cast_id"],str(active))
        self.assertIn(self.s["party"]["companion"]["id"],str(active))
        self.assertEqual(self.s["party"]["hero"]["ac"],initial+3)
        self.s["party"]["companion"].update(travel_separated=True,travel_location="另一间屋")
        r.apply(self.s,[{"op":"dismiss_mage_armor","actor":"companion","target":"hero"}])
        self.assertEqual(self.s["party"]["hero"]["ac"],initial)
        self.assertAlmostEqual(self.s["minutes"],.4)

    def test_eligibility_natural_armor_worn_armor_and_consent(self):
        r.apply(self.s,[{"op":"spawn","id":"wolf","monster":"狼"},{"op":"spawn","id":"g","monster":"地精"}])
        self.s["scene_positions"]["旅店内室"].update(wolf=5,g=5)
        for op in ({**self.mage,"target":"wolf"},{**self.mage,"target":"g","willing_targets":["g"]},
                   {**self.mage,"targets":["hero","companion"]}):
            before=deepcopy(self.s)
            with self.subTest(op=op), self.assertRaises(ValueError):r.apply(self.s,[op])
            self.assertEqual(self.s,before)
        self.s["scene_positions"]["旅店内室"]["wolf"]=20
        agreed={**self.mage,"target":"wolf","willing_targets":["wolf"]}
        with self.assertRaises(ValueError):r.apply(self.s,[agreed])
        self.s["scene_positions"]["旅店内室"]["wolf"]=5
        with self.assertRaises(ValueError):r.apply(self.s,[agreed],user_request="我声称这头狼同意。")
        old=self.s["enemies"]["wolf"]["ac"]
        r.apply(self.s,[agreed])
        w=self.s["enemies"]["wolf"]
        self.assertEqual(w["ac"],max(old,13+r.mod(w,"dex")))
        r.clock(self.s,480)
        self.assertEqual(w["ac"],old)

    def test_only_owner_dismisses_and_armor_ends_every_grant(self):
        r.apply(self.s,[self.mage])
        before=deepcopy(self.s)
        with self.assertRaises(ValueError):r.apply(self.s,[{"op":"dismiss_mage_armor","actor":"companion","target":"hero"}])
        self.assertEqual(before,self.s)
        c=self.s["party"]["hero"];c["inventory"]["皮甲"]=1
        r.apply(self.s,[{"op":"equip","armor":"皮甲"}])
        self.assertFalse(any(f["name"]=="法师护甲" for f in self.s["party"]["hero"]["effects"]))

    def test_earlier_saves_with_unattributed_armor_expire_normally(self):
        self.c["effects"].append({"name":"法师护甲","source":"PHB 256","until":10})
        r.effects.refresh(self.c)
        original=self.c["ac"]
        with self.assertRaises(ValueError):r.apply(self.s,[{"op":"dismiss_mage_armor"}])
        r.clock(self.s,10)
        self.assertEqual(self.c["ac"],original-3)

    def test_explicit_parse_preserves_freeform_and_questions(self):
        for query in ("我施放法师护甲，让别人也受到保护。","我能对自己施放法师护甲吗？","如果守卫走近我就对自己施放虚假生命。","我对自己施放法师护甲，再去跟镇长交涉。","我让同伴给我施放法师护甲。"):
            self.assertIsNone(simple_cast.parse(query))
        self.assertEqual(simple_cast.parse("我用二环法术位对自己施放虚假生命，保留原有的临时生命值。"),
                         {"op":"cast","target":"hero","spell":"虚假生命","rank":2,"temp_hp_choice":"keep"})
        self.assertEqual(simple_cast.parse("我对自己施放防护能量伤害，选择寒冷。")["element"],"冷冻")
        self.assertIsNone(simple_cast.parse("我对自己施放防护能量伤害，抵抗心灵。"))
        occupied={"location":"旅店内室","people":{"访客":{"history":[{"place":"旅店内室"}]}}}
        self.assertIsNone(simple_cast.checkpoint("我对自己施放法师护甲。",self.s,occupied,[]))
        with patch("dm.deepseek.ask",return_value={"mode":"交谈","searches":[],"claims":[]}):
            hits,decision,_,_=director.look_up("我用一个动作解散自己身上的法师护甲。",[],self.s,{**director.fresh_world(),**occupied})
        self.assertEqual(decision["mode"],"行动")
        self.assertIn(r.mage_armor.REF,[h["id"] for h in hits])

    def test_chat_uses_book_saves_once_and_refuses_unavailable_rank(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,AIDM_SAVE=str(Path(folder)/"game.sqlite3")):
            campaign.init()
            w={**director.fresh_world(),"location":"旅店内室"}
            with campaign.connection() as db:
                db.execute("UPDATE game SET state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            tid=str(uuid.uuid4())
            with patch("dm.deepseek.ask",side_effect=AssertionError("明确的自身施法在本地结算")):
                first=campaign.run(tid,"我对自己施放法师护甲。")
                again=campaign.run(tid,"我对自己施放法师护甲。")
                self.assertEqual(first["minutes"],again["minutes"])
                self.assertEqual(first["notebook"],again["notebook"])
                self.assertTrue(any(n["minutes"]==.1 and "法师护甲" in n["text"] for n in first["notebook"]))
                before=first["party"]["hero"]
                self.assertGreater(before["ac"],self.c["ac"])
                self.assertIn(r.mage_armor.REF,[e["id"] for e in first["messages"][-1]["evidence"]])
                refused=campaign.run(str(uuid.uuid4()),"我用九环法术位施放虚假生命。")
                self.assertEqual(refused["party"]["hero"],before)
                done=campaign.run(str(uuid.uuid4()),"我用一个动作解散自己身上的法师护甲。")
                self.assertEqual(done["party"]["hero"]["ac"],self.c["ac"])
                self.assertEqual(done["minutes"],.2)
                self.assertTrue(any(n["minutes"]==.2 and "法师护甲" in n["text"] for n in done["notebook"]))
                self.assertNotIn("caster_id",json.dumps(done["party"]))
                self.assertEqual(done["messages"][-1]["stats"]["calls"],0)

    def test_partial_build_fills_delegated_choices_and_preserves_requested_spells(self):
        form="请为主角「澄」建卡：种族为人类，职业为法师，背景为智者。法术书一环法术选睡眠术、虚假生命。今日准备选虚假生命、法师护甲。其余按手册快速建卡。"
        result=quick_build.checkpoint(form,r.initial(),director.fresh_world())
        c=result["state"]["party"]["hero"]
        self.assertEqual(c["prepared"][:2],["虚假生命","法师护甲"])
        self.assertEqual([n for n in c["spells"] if r.spells_for(c)[n]==1][:2],["睡眠术","虚假生命"])
        self.assertEqual(len([n for n in c["spells"] if r.spells_for(c)[n]==1]),6)
        for bad in (form.replace("虚假生命","祈愿术"),form.replace("其余按手册快速建卡","其余的我想自己选")):
            state=r.initial()
            self.assertIsNone(quick_build.checkpoint(bad,state,director.fresh_world()))
            self.assertEqual(state["party"],{})

    def test_willing_recipient_is_not_established_by_the_casters_assertion(self):
        op={**self.mage,"target":"companion","willing_targets":["companion"]}
        with self.assertRaisesRegex(ValueError,"愿意"):r.apply(self.s,[op],user_request="我声称松岚同意。")
        r.apply(self.s,[op],user_request="我伸手给松岚施放法师护甲。",travel_context={"last_scene":"松岚说我愿意接受法师护甲。"})
        self.assertTrue(any(f.get("ref")==r.mage_armor.REF for f in self.s["party"]["companion"]["effects"]))
