from collections import Counter
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from engine import ability_generation as scores
from dm import campaign
from books import library
from dm import quick_build
from engine import rules as r
from tests.test_rules import make


class InitialScores(unittest.TestCase):
    def setUp(self):
        self.state=r.initial()
        self.faces=[1,2,3,4,6,6,6,1,1,1,1,1,3,3,3,3,5,5,5,1,2,2,2,2]
        self.values=[9,18,3,9,15,6]

    def draw(self,actor="hero"):
        with patch("engine.checks.dice",side_effect=self.faces):
            return r.apply(self.state,[{"op":"roll_abilities","actor":actor}])

    def test_recovered_character_keeps_original_rolls_without_reroll(self):
        self.draw()
        base=dict(zip(scores.NAMES,self.values))
        generation=scores.scores_for(self.state,{"score_method":"rolled","abilities":base},"")
        scores.clear(self.state,"hero")
        self.state["party"]["hero"]={"name":"冬青","ability_generation":generation}
        campaign.recover_unfinished_hero(self.state)
        with patch("engine.checks.dice",side_effect=AssertionError("不应重掷")):
            r.apply(self.state,[{"op":"roll_abilities"}])
            self.assertEqual(scores.scores_for(self.state,{"score_method":"rolled"},""),generation)
        for key,value in (("dice",[[7,1,1,1]]*6),("pool",[18]*6),("base",{})):
            scores.clear(self.state,"hero")
            with patch.dict(self.state["unfinished_hero"]["ability_generation"],{key:value}):
                campaign.recover_unfinished_hero(self.state)
                self.assertIsNone(scores.pending(self.state,"hero"))
        self.state["pending_abilities"]={"hero":[12]*6}
        campaign.recover_unfinished_hero(self.state)
        self.assertEqual(scores.pending(self.state,"hero")["pool"],[12]*6)

    def test_actual_four_dice_and_named_references_across_the_two_printed_pages(self):
        self.draw()
        view=scores.pending(self.state,"hero")
        self.assertEqual(view["pool"],self.values)
        self.assertEqual([x for row in view["dice"] for x in row],self.faces)
        self.assertEqual(len(self.state["rolls"]),6)
        for ref in scores.refs("point_buy"):
            self.assertIn(ref["quote"],library.read(ref["id"])["text"])
        cost=library.read(scores.COST_TABLE)["text"].splitlines()[3:]
        pairs=[line.split() for line in cost]
        printed={int(k):int(v) for a,b,c,d in pairs for k,v in ((a,b),(c,d))}
        self.assertEqual([printed[v] for v in range(8,16)],list(scores.COST))
        with patch("engine.checks.dice",side_effect=AssertionError):r.apply(self.state,[{"op":"roll_abilities"}])
        self.assertEqual(self.values,scores.pending(self.state,"hero")["pool"])

    def test_partial_allocation_duplicates_swapping_rollback_and_delegation(self):
        self.draw()
        r.apply(self.state,[{"op":"assign_abilities","abilities":{"str":18,"dex":9,"wis":9}}])
        old=deepcopy(self.state)
        for bad in ({"cha":9},{"dex":18},{"int":19},{}):
            with self.assertRaises(ValueError):r.apply(self.state,[{"op":"assign_abilities","abilities":bad}])
            self.assertEqual(old,self.state)
        r.apply(self.state,[{"op":"assign_abilities","abilities":{"str":9,"dex":18}}])
        with self.assertRaisesRegex(ValueError,"分配骰值"):make(self.state,"战士")
        c=make(self.state,"战士",score_method="rolled")
        base=c["ability_generation"]["base"]
        self.assertEqual(Counter(base.values()),Counter(self.values));self.assertEqual([base[k] for k in ("str","dex","wis")],[9,18,9])
        self.assertEqual(c["abilities"],{k:v+1 for k,v in base.items()})
        self.assertEqual(c["ability_generation"]["dice"],old["ability_draws"]["hero"])
        self.assertIsNone(scores.pending(self.state,"hero"))
        with self.assertRaisesRegex(ValueError,"在世角色"):self.draw()

    def test_point_budget_standard_and_adjustments_are_independent(self):
        base=dict(str=15,dex=12,con=12,int=8,wis=8,cha=8)
        for op in ({"score_method":"array","abilities":base},{"score_method":"point_buy","abilities":dict(base,str=16)},{"abilities":{k:15 for k in base}},{"abilities":dict(base,str=True)}):
            with self.assertRaises(ValueError):make(self.state,"战士",**op)
        c=make(self.state,"战士",score_method="point_buy",abilities=base)
        self.assertEqual(c["ability_generation"]["spent"],17)
        self.assertEqual(r.mod(c,"int"),-1);self.assertEqual(r.mod(c,"str"),3)
        self.assertIn("4 点",scores.point_quote("购点把智力从13提高到15需要多少点？"))

    def test_each_printed_modifier_interval_including_both_extremes(self):
        seen={}
        for line in library.read(scores.MODIFIERS)["text"].splitlines()[3:]:
            first,first_mod,second,second_mod=line.split()
            for interval,modifier in ((first,first_mod),(second,second_mod)):
                ends=list(map(int,interval.split("~")))
                for value in range(ends[0],ends[-1]+1):
                    self.assertEqual(r.mod({"abilities":{"str":value}},"str"),int(modifier))
                    seen[value]=int(modifier)
        self.assertEqual(set(seen),set(range(1,31)))
        c=make(self.state,"战士",score_method="point_buy",abilities=dict.fromkeys(scores.NAMES,8))
        self.assertEqual(c["ability_generation"]["spent"],0)

    def test_changed_method_or_character_slot_cannot_consume_other_dice(self):
        self.draw("hero");self.draw("companion")
        c=make(self.state,"战士",score_method="array")
        self.assertEqual(c["ability_generation"]["method"],"array")
        self.assertIsNone(scores.pending(self.state,"hero"))
        self.assertEqual(scores.pending(self.state,"companion")["pool"],self.values)
        # Earlier saves retained the scores without a separate record of their four faces.
        self.state.pop("ability_draws")
        c=make(self.state,"游荡者","companion",score_method="rolled")
        self.assertEqual(c["ability_generation"]["dice"],[])

    def test_natural_chat_partial_choice_then_quick_build_reload_and_same_id(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"AIDM_SAVE":str(Path(d)/"table.sqlite3")}):
            campaign.init()
            def talk(q):return campaign.run(str(uuid4()),q)
            req=str(uuid4());prompt="请先为主角掷六组初始属性。"
            self.assertFalse(talk("为主角掷六组初始属性？")["ability_drafts"])
            with patch("engine.checks.dice",side_effect=self.faces):first=campaign.run(req,prompt)
            self.assertEqual(first["ability_drafts"]["hero"]["pool"],self.values)
            self.assertEqual(first,campaign.run(req,prompt))
            self.assertEqual(len(first["messages"][-1]["rolls"]),6)
            preview=talk("最高给智力？")
            self.assertIn("智力18",preview["messages"][-1]["text"])
            self.assertEqual(preview["ability_drafts"],first["ability_drafts"])
            self.assertEqual(talk("我把最高给智力，最低给力量。")["ability_drafts"]["hero"]["assigned"],{"int":18,"str":3})
            missing=talk("把敏捷和智力对调。")
            self.assertIn("先给这两项",missing["messages"][-1]["text"])
            self.assertEqual(missing["ability_drafts"]["hero"]["assigned"],{"int":18,"str":3})
            fail=talk("体质18")["messages"][-1]
            self.assertIn("超出",fail["text"]);self.assertEqual(fail["stats"]["calls"],0)
            talk("敏捷15、体质9、感知9、魅力6");campaign.init()
            for question in ("如果把敏捷和智力对调，会变成多少？","把敏捷和智力互换？"):
                preview=talk(question)
                self.assertIn("基础敏捷为18，智力为15",preview["messages"][-1]["text"])
                self.assertEqual(preview["ability_drafts"]["hero"]["assigned"]["dex"],15)
            req=str(uuid4());prompt="把敏捷和智力对调。"
            swapped=campaign.run(req,prompt)
            self.assertEqual(swapped,campaign.run(req,prompt))
            self.assertEqual(swapped["ability_drafts"]["hero"]["assigned"]["dex"],18)
            final=talk("请为主角「月陶」建卡：种族为人类，职业为法师，背景为智者。其余按手册快速建卡。")
            card=final["party"]["hero"]
            self.assertEqual(card["abilities"]["int"],16);self.assertEqual(card["abilities"]["dex"],19)
            self.assertEqual(card["abilities"]["str"],4);self.assertFalse(final["ability_drafts"])
            self.assertTrue(all(m["stats"]["calls"]==0 for m in final["messages"] if m["role"]=="assistant" and m.get("action_id")))
            self.assertIn(scores.GENERATE,[s["id"] for s in final["messages"][-1]["evidence"]])
            self.assertEqual(card["ability_generation"]["method"],"rolled")

    def test_builder_accepts_unspent_points_and_rejects_fictitious_rolled_values(self):
        q="请为主角「月陶」建卡：种族为人类，职业为战士，背景为智者。"
        w={"location":"冒险启程前","epoch":0}
        out=quick_build.checkpoint(q+"27点购点属性选力量15、敏捷12、体质12、智力8、感知8、魅力8。其余按手册快速建卡。",self.state,w)
        self.assertEqual(out["state"]["party"]["hero"]["ability_generation"]["spent"],17)
        self.state=r.initial();self.draw();before=deepcopy(self.state)
        out=quick_build.checkpoint(q+"掷骰属性选力量18、敏捷18、体质18、智力18、感知18、魅力18。其余按手册快速建卡。",self.state,w)
        self.assertIn("实际掷出",out["fixed_reply"]);self.assertEqual(before,self.state)

    def test_delegation_ignores_invented_selections_and_keeps_player_priority(self):
        self.draw()
        w={"location":"冒险启程前","epoch":0}
        q="他叫墨篆，是人类法师，智者背景。请建好角色卡，其余分配交给你。"
        ident=dict(other=[],role="hero",name="墨篆",race="人类",job="法师",background="智者")
        r.apply(self.state,[{"op":"assign_abilities","actor":"hero","abilities":{"int":9}}])
        for wrong in (dict(ident,name="陌生人"),dict(ident,role="companion"),dict(ident,other=["还要学指定法术"])):
            with patch("dm.deepseek.ask",return_value=wrong):
                self.assertIsNone(quick_build.delegated_roll(q,self.state,w))
            self.assertFalse(self.state["party"])
        allowed="智力沿用已经分配的9，其他五项按法师的优先顺序分配，剩下的建卡选择也都交给你。请替我把这张角色卡建好。"
        with patch("dm.deepseek.ask",return_value=dict(ident,other=[allowed.replace("已经","已选")])):
            out=quick_build.delegated_roll(q,self.state,w)
        c=out["state"]["party"]["hero"]
        self.assertEqual(c["name"],"墨篆");self.assertEqual(c["ability_generation"]["base"]["int"],9)
        self.assertEqual(Counter(c["ability_generation"]["base"].values()),Counter(self.values))
        self.assertIn(scores.GENERATE,[v["id"] for v in out["evidence"]])
