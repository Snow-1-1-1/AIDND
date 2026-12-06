from copy import deepcopy
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from books import library
from engine import rules as r
from engine import rules_aid as aid
from dm import spell_case


PLACE = "晨钟礼堂"


def party():
    state = r.initial()
    state["scene_location"] = PLACE
    for key, name in (("hero","灯芯"),("companion","鸣沙")):
        r.apply(state,[{"op":"create","actor":key,"name":name,"race":"人类","class":"牧师","background":"侍僧"}])
        for level in range(2,6):
            state["party"][key]["xp"] = library.xp_thresholds()[level-1]
            r.apply(state,[{"op":"level","actor":key,**({"asi":["wis","con"]} if level==4 else {})}])
    r.apply(state,[{"op":"rest","kind":"long"},*[
        {"op":"prepare","actor":key,"class":"牧师","prepared":[aid.NAME,"祝福术","疗伤术"]} for key in ("hero","companion")]])
    for key in ("hero","companion"):
        r.apply(state,[{"op":"equip","actor":key,"main":"","off":"","shield":False}])
    r.apply(state,[{"op":"spawn","id":"mole","monster":"獾","name":"白掌"},
                   {"op":"spawn","id":"rat","monster":"老鼠","name":"灰尾"}])
    state["scene_positions"]={PLACE:{"hero":0,"companion":5,"mole":30,"rat":10}}
    return state


def cast(state, *targets, rank=2, actor="hero", **options):
    return r.apply(state,[{"op":"cast","actor":actor,"spell":aid.NAME,"rank":rank,"targets":list(targets),**options}])


class AidTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.initial=party()

    def setUp(self):
        self.s=deepcopy(self.initial)

    def test_three_real_creatures_slot_hands_concentration_and_card(self):
        s=self.s;caster=s["party"]["hero"];caster["concentration"]="祝福术";caster["concentration_until"]=s["minutes"]+30
        before={k:(u["hp"],u["max_hp"]) for k,u in r.effects.all_units(s).items()}
        slots=caster["slots"][1];start=s["minutes"];cast(s,"hero","companion","mole")
        for k in before:
            c=r.actor(s,k);extra=0 if k=="rat" else 5
            self.assertEqual((c["hp"],c["max_hp"]),tuple(v+extra for v in before[k]))
            self.assertEqual(c.get("temp_hp",0),0)
            if extra:self.assertAlmostEqual(aid.winner(c)["until"],s["minutes"]+480)
        self.assertAlmostEqual(s["minutes"]-start,.1)
        self.assertEqual(s["party"]["hero"]["concentration"],"祝福术")
        self.assertEqual(s["party"]["hero"]["slots"][1],slots-1)
        self.assertEqual(campaign.public_party(s)["hero"]["max_hp"],before["hero"][1]+5)
        self.assertTrue(spell_case.has_resolver(aid.NAME))
        self.assertIn("一小片白布",library.read(aid.REF)["text"]);self.assertIn("效应最强",library.read(aid.STACKING)["text"])

    def test_missing_outside_or_blocked_targets_invalid_batches_no_cost(self):
        def position(s):s["scene_positions"][PLACE]["companion"]=31
        def away(s):s["party"]["companion"].update(travel_separated=True,travel_location="码头")
        def dies(s):s["party"]["companion"].update(status="dead",hp=0)
        def wall(s):s["arcane_paths"]={PLACE+"/hero":{"companion":{"origin":0,"point":5,"path":{"barriers":[{"inches":1}]}}}}
        for targets, mutate, options in [
            ([],None,{}),(["hero","hero"],None,{}),(["hero","companion","mole","rat"],None,{"rank":3}),
            (["companion"],position,{}),(["companion"],away,{}),(["companion"],dies,{}),(["companion"],wall,{}),
            (["ghost"],None,{}),(["hero"],None,{"target":"companion"}),(["hero"],None,{"amount":60}),
            (["hero"],None,{"rank":1}),(["hero"],None,{"via_familiar":True}),
            (["hero"],lambda s:s["party"]["hero"]["inventory"].clear(),{})]:
            with self.subTest(targets=targets,mutate=mutate,options=options):
                s=deepcopy(self.s)
                if mutate:mutate(s)
                before=deepcopy(s)
                with self.assertRaises(ValueError):cast(s,*targets,**options)
                self.assertEqual(s,before)
        with self.assertRaises(ValueError):r.apply(self.s,[{"op":"cast","spell":aid.NAME,"target":"hero"},
            {"op":"ruling","kind":"heal","target":"hero","reason":"援助术再结一次","source":aid.REF,"dice":"1d4"}])
        self.assertEqual(self.s,self.initial)

    def test_partial_damage_normal_healing_full_hp_and_temp_hp_remain_distinct(self):
        s=self.s;b=s["party"]["companion"]["hp"]
        r.harm(s,"companion",9,[]);cast(s,"companion",rank=3)
        c=s["party"]["companion"];self.assertEqual((c["hp"],c["max_hp"]),(b+1,b+10))
        r.effects.grant_temp_hp(s,"companion",4,"其他能力")
        r.harm(s,"companion",7,[]);r.heal(c,2,[]);self.assertEqual(c["hp"],b)
        r.clock(s,480);self.assertEqual((c["hp"],c["max_hp"],c.get("temp_hp",0)),(b-10,b,0))
        cast(s,"companion");c=s["party"]["companion"]
        r.heal(c,500,[]);r.effects.grant_temp_hp(s,"companion",8,"其他能力");r.clock(s,480)
        self.assertEqual((c["hp"],c["max_hp"],c["temp_hp"]),(b,b,8))

    def test_higher_slot_ranks_keep_each_targets_damage_after_expiry(self):
        progression=deepcopy(self.initial)
        thresholds=library.xp_thresholds()
        for rank in range(4,10):
            with self.subTest(rank=rank):
                for level in (2*rank-2,2*rank-1):
                    caster=progression["party"]["hero"]
                    caster["xp"]=thresholds[level-1]
                    options={}
                    if level in (8,12,16):
                        options["asi"]=["str","dex"]
                    r.apply(progression,[{"op":"level",**options}])
                r.clock(progression,24*60)
                r.apply(progression,[{"op":"rest","kind":"long"}])
                state=deepcopy(progression)
                caster=state["party"]["hero"]
                self.assertEqual(caster["level"],2*rank-1)
                self.assertEqual(caster["slot_max"][rank-1],1)
                self.assertEqual(caster["slots"][rank-1],1)
                targets=("hero","companion","mole")
                baseline={key:r.actor(state,key)["max_hp"] for key in targets}
                cast(state,*targets,rank=rank)
                bonus=5*(rank-1)
                self.assertEqual(state["party"]["hero"]["slots"][rank-1],0)
                for key,damage in zip(targets,(1,2,0)):
                    target=r.actor(state,key)
                    self.assertEqual((target["hp"],target["max_hp"]),(baseline[key]+bonus,)*2)
                    if damage:r.harm(state,key,damage,[])
                reloaded=json.loads(json.dumps(state))
                r.clock(reloaded,480)
                for key,damage in zip(targets,(1,2,0)):
                    target=r.actor(reloaded,key)
                    self.assertEqual((target["hp"],target["max_hp"]),(baseline[key]-damage,baseline[key]))

    def test_strength_ties_fallback_across_casters_and_reload(self):
        s=self.s;b=s["party"]["hero"]["hp"]
        cast(s,"hero",rank=3);r.clock(s,30);cast(s,"hero",actor="companion")
        r.harm(s,"hero",8,[]);cast(s,"hero",rank=3,actor="companion")
        c=s["party"]["hero"];self.assertEqual((c["hp"],c["max_hp"]),(b+2,b+10))
        self.assertEqual(aid.winner(c)["caster_id"],"companion")
        self.assertEqual(len([e for e in c["effects"] if "aid_amount" in e]),3)
        s=json.loads(json.dumps(s));r.clock(s,10);cast(s,"hero")
        c=s["party"]["hero"];high_end=aid.winner(c)["until"]
        r.clock(s,high_end-s["minutes"]);self.assertEqual((c["hp"],c["max_hp"]),(b-3,b+5))
        self.assertEqual(aid.winner(c)["rank"],2);r.clock(s,11)
        self.assertEqual((c["hp"],c["max_hp"]),(b-8,b))

    def test_weaker_replaced_by_stronger_weak_expiration_is_inert(self):
        s=self.s;base=s["party"]["hero"]["hp"];cast(s,"hero");r.clock(s,60)
        r.harm(s,"hero",4,[]);cast(s,"hero",rank=3)
        c=s["party"]["hero"];self.assertEqual(c["hp"],base+6)
        r.clock(s,420);self.assertEqual((c["hp"],c["max_hp"]),(base+6,base+10))
        r.clock(s,60);self.assertEqual((c["hp"],c["max_hp"]),(base-4,base))

    def test_zero_then_positive_then_expiry_to_dying_is_not_damage(self):
        s=self.s;c=s["party"]["companion"];b=c["max_hp"]
        r.harm(s,"companion",c["hp"],[]);c.update(death_success=1,death_fail=2)
        cast(s,"companion");c=s["party"]["companion"]
        self.assertEqual((c["status"],c["hp"],c["death_fail"],c["death_success"]),("alive",5,0,0))
        c["concentration"]="祝福术";c["concentration_until"]=s["minutes"]+600
        r.effects.grant_temp_hp(s,"companion",7,"仍在的临时生命")
        r.clock(s,480);self.assertEqual((c["status"],c["hp"],c["max_hp"],c["death_fail"],c["temp_hp"],c["concentration"]),("dying",0,b,0,7,""))
        c.update(status="stable",wakes_at=s["minutes"]+100);cast(s,"companion",rank=3)
        c=s["party"]["companion"];self.assertEqual((c["status"],c["hp"]),("alive",10));self.assertNotIn("wakes_at",c)

    def test_equal_recast_on_zero_no_free_heal_or_reset_of_death_saves(self):
        s=self.s;cast(s,"companion");c=s["party"]["companion"];r.harm(s,"companion",c["hp"],[])
        c["death_fail"]=2;cast(s,"companion",actor="hero");c=s["party"]["companion"]
        self.assertEqual((c["status"],c["hp"],c["death_fail"]),("dying",0,2))
        # End both effects now so no intervening death-save turn changes this track.
        r.effects.remove(s,"companion",lambda e:e.get("source")==aid.NAME)
        self.assertEqual((c["status"],c["hp"],c["death_fail"]),("dying",0,2))
        self.assertFalse(aid.winner(c))

    def test_dead_target_never_revived_by_retained_effect(self):
        s=self.s;base=r.actor(s,"rat")["max_hp"];cast(s,"rat");r.harm(s,"rat",100,[])
        r.clock(s,480);t=r.actor(s,"rat")
        self.assertEqual((t["status"],t["hp"],t["max_hp"]),("dead",0,base))

    def test_full_cover_fails_but_sight_consent_and_species_are_not_required(self):
        s=self.s;s["party"]["hero"]["conditions"].append("目盲")
        cast(s,"mole");self.assertEqual(aid.winner(r.actor(s,"mole"))["aid_amount"],5)
        s["party"]["hero"]["conditions"].append("沉默")
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"沉默"):cast(s,"hero")
        self.assertEqual(s,before)

    def test_combat_spends_one_action_and_makes_no_roll(self):
        s=self.s
        r.apply(s,[{"op":"start_combat","actors":["hero","companion","mole"],"positions":{"hero":0,"companion":25,"mole":30}}])
        while not r.beasts.on_turn(s,"hero"):r.apply(s,[{"op":"turn"}])
        t=s["minutes"];rolls=len(s["rolls"])
        cast(s,"hero","companion","mole")
        self.assertEqual(s["minutes"],t);self.assertEqual(len(s["rolls"]),rolls)
        self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        before=deepcopy(s)
        with self.assertRaises(ValueError):cast(s,"hero")
        self.assertEqual(s,before)

    def test_maximum_increase_is_distinct_from_hit_point_recovery(self):
        s=self.s;c=r.actor(s,"companion");c["effects"].append({"name":"冻寒之触","until":s["minutes"]+10})
        r.harm(s,"companion",c["hp"],[]);r.heal(c,3,[])
        self.assertEqual(c["hp"],0)
        cast(s,"companion");self.assertEqual(r.actor(s,"companion")["hp"],5)

    def test_long_rest_and_delayed_stable_wake_respect_expiry(self):
        s=self.s;r.clock(s,1440);c=r.actor(s,"companion");r.harm(s,"companion",c["hp"],[])
        cast(s,"companion");r.apply(s,[{"op":"rest","kind":"long"}]);c=r.actor(s,"companion")
        self.assertEqual((c["status"],c["hp"]),("dying",0))
        cast(s,"companion");c=r.actor(s,"companion");r.harm(s,"companion",5,[])
        c.update(status="stable",wakes_at=s["minutes"]+490)
        r.clock(s,500);self.assertEqual((c["status"],c["hp"]),("alive",1))

    def test_card_distinguishes_overlapping_effects_even_when_equal(self):
        s=self.s;cast(s,"hero");cast(s,"hero",actor="companion")
        view=campaign.public_party(s)["hero"]
        gains=[v for v in view["active_effects"] if v["name"]==aid.NAME]
        self.assertEqual([v["active"] for v in gains],[False,True])
        self.assertTrue(all("+5" in v["summary"] for v in gains))

    def test_natural_expiry_does_not_restore_an_expired_bonus_from_beast_form(self):
        # Enter by normal form engine; the beast and human have separate wounds.
        s=self.s;c=r.actor(s,"companion");base=c["hp"];cast(s,"companion");c=r.actor(s,"companion")
        profile=r.forms.profile("狼");values=r.forms.overlay(c,profile,profile["hp"])
        r.forms.enter(s,"companion",profile,values,source="形态演练",caster="hero",until=s["minutes"]+600,concentration=False)
        self.assertEqual(c["max_hp"],profile["hp"]+5);r.clock(s,480)
        self.assertEqual(c["max_hp"],profile["hp"]);r.clock(s,120)
        self.assertEqual((c["hp"],c["max_hp"]),(base,base))

    def test_new_cast_on_legacy_beast_form_continues_on_return_then_expires(self):
        s=self.s;c=r.actor(s,"companion");base=c["hp"];profile=r.forms.profile("狼")
        r.forms.enter(s,"companion",profile,r.forms.overlay(c,profile,profile["hp"]),source="形态演练",caster="hero",until=s["minutes"]+10,concentration=False)
        layer=c["form_state"]["layers"][-1];layer["added"].remove("aid_bonus");c.pop("aid_bonus")
        cast(s,"companion");c=r.actor(s,"companion");self.assertEqual(c["max_hp"],profile["hp"]+5)
        r.clock(s,10);self.assertEqual((c["hp"],c["max_hp"]),(base+5,base+5))
        r.clock(s,471);self.assertEqual((c["hp"],c["max_hp"]),(base,base))

    def test_plain_chat_and_idempotent_saved_turn(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{"AIDM_SAVE":folder+"/game.sqlite3","AIDM_RULE_CACHE":folder+"/cache.sqlite3"}):
            campaign.init()
            with campaign.connection() as db:
                _,w=campaign.game(db);w["location"]=PLACE
                db.execute("update game set state=?,world=?",(campaign.dump(self.s),campaign.dump(w)))
            for text in ("我给自己和同伴施放援助术。","我用三环法术位对自己与鸣沙施展援助术。"):
                ident=str(uuid4());message=campaign.run(ident,text)["messages"][-1]
                self.assertEqual(message["stats"]["calls"],0);self.assertIn(aid.REF,[e["id"] for e in message["evidence"]])
                with campaign.connection() as db:s,w=campaign.game(db)
                self.assertEqual(len([x for x in s["party"]["hero"]["effects"] if "aid_amount" in x]),1 if "三环" not in text else 2)
                again=campaign.run(ident,text)["messages"][-1];self.assertEqual(again["text"],message["text"])

    def test_hero_addresses_recipient_but_private_investigation_remains_private(self):
        from dm import party_witnesses
        for request, expected in [
            ("我让鸣沙听见我小声说“稳住”，接着只给鸣沙施放援助术。","hero"),
            ("我让鸣沙听见我小声说“稳住”，随后请鸣沙独自倾听墙后的谈话。","companion"),
            ("请同伴独自倾听钟楼的脚步声。","companion")]:
            s=self.s;draft={"observations":"现场的事情已经发生。","location":PLACE}
            result=party_witnesses.settle(s,{},draft,request)
            self.assertEqual(set(result["witnessed_for"]),{expected})
            self.assertEqual(bool(result.get("withheld")),expected=="companion")
