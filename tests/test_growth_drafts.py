from books import catalog as printed_catalog
import copy
import re
import unittest

from books import library
from dm import player_catalog as catalog
from engine import rules
from dm import growth_drafts


def game(job="战士"):
    state=rules.initial()
    rules.apply(state,[{"op":"create","actor":"hero","name":"榆枝","class":job,"race":"人类","background":"士兵"}])
    return state


def ready(state):
    c=state["party"]["hero"]
    c["xp"]=library.xp_thresholds()[c["level"]]


def advance(state,**choices):
    ready(state);rules.apply(state,[{"op":"level",**choices}])


class GrowthDrafts(unittest.TestCase):
    def test_ability_increase_levels_against_every_printed_class_entry(self):
        self.assertEqual(set(growth_drafts.ASI_SOURCES),set(rules.CLASS))
        for job in rules.CLASS:
            with self.subTest(job=job):
                ref=growth_drafts.asi_evidence(job)
                self.assertIn(ref["quote"],library.read(ref["id"])["text"])
                levels={int(n) for n in re.findall(r"\d+",ref["quote"].split("级时")[0])}
                if job=="奇械师":
                    levels={lv for (kind,lv),sid in printed_catalog.supplements.SOURCES.items() if kind=="asi_level" and str(lv) in growth_drafts.asi_evidence(job,lv)["quote"]}
                self.assertEqual(levels,{n for n in range(1,21) if rules.build.allows_asi(job,n)})
    def test_ability_increase_chat_checks_level_cap_and_retroactive_health(self):
        s=game();ready(s)
        reply=growth_drafts.checkpoint("我升到战士2级，体质加2点。",s,{})
        self.assertIn("没有属性值提升",reply["fixed_reply"])
        self.assertEqual(reply["evidence"],[growth_drafts.asi_evidence("战士")])
        advance(s);advance(s,subclass="勇士");ready(s)
        c=s["party"]["hero"];c["abilities"]["str"]=20
        before=copy.deepcopy(s)
        denied=growth_drafts.checkpoint("我升到战士4级，体质和力量各加1点。",s,{})
        self.assertIn("不得超过20",denied["fixed_reply"]);self.assertEqual(s,before)
        con=c["abilities"]["con"];maximum=c["max_hp"]
        result=growth_drafts.checkpoint("我升到战士4级，体质加两点，生命值取固定值。",s,{})
        card=s["party"]["hero"]
        self.assertIn(f"体质 {con} → {con+2}",result["fixed_reply"])
        self.assertIn(growth_drafts.asi_evidence("战士"),result["evidence"])
        self.assertEqual(card["max_hp"],maximum+6+rules.mod(card,"con")+3)

    def test_sheet_draft_preserves_named_actor_and_hp_method(self):
        for method,expected in (("取固定值","fixed"),("掷职业生命骰","rolled")):
            s=game();advance(s);ready(s)
            prompt="我要为主角「榆枝」提升战士到职业等级 3，子职选择「勇士」，这次生命值"+method+growth_drafts.END
            stale=growth_drafts.checkpoint(prompt.replace("榆枝","青叶"),s,{})
            self.assertIn("角色已变更",stale["fixed_reply"])
            final=growth_drafts.checkpoint(prompt,s,{})
            self.assertEqual(final["plan"]["ops"][0]["hp_method"],expected)
            self.assertEqual(s["party"]["hero"]["subclasses"]["战士"],"勇士")
            self.assertEqual("升级生命骰：" in final["fixed_reply"],expected=="rolled")

    def test_sheet_split_ability_increase(self):
        s=game();advance(s);advance(s,subclass="勇士");ready(s)
        ask="主角「榆枝」升到战士4级，力量和体质各加1点，生命值掷职业生命骰。"
        old=copy.deepcopy(s)
        self.assertIn("角色已变更",growth_drafts.checkpoint(ask.replace("榆枝","青叶"),s,{})["fixed_reply"])
        self.assertEqual(old,s)
        msg=growth_drafts.checkpoint(ask,s,{})
        self.assertEqual(msg["plan"]["ops"][0]["asi"],["str","con"])
        self.assertIn("升级生命骰",msg["fixed_reply"])
        for k in ("str","con"):
            self.assertEqual(s["party"]["hero"]["abilities"][k],old["party"]["hero"]["abilities"][k]+1)

    def test_health_references_match_every_class_die_and_fixed_gain(self):
        self.assertEqual(set(growth_drafts.HP_SOURCES),set(rules.CLASS))
        for job,(die,*_) in rules.CLASS.items():
            with self.subTest(job=job):
                ref=growth_drafts.hp_evidence(job)
                self.assertIn(ref["quote"],library.read(ref["id"])["text"])
                text="".join(ref["quote"].split())
                self.assertIn(f"每{job}等级1d{die}",text)
                expected=f"1d{die}（或取固定值{die//2+1}）" if job=="奇械师" else f"{job}等级{die//2+1}（1d{die}）"
                self.assertIn(expected,text)

    def test_hp_roll_with_spaces_and_a_multiturn_subclass_choice(self):
        s=game();ready(s)
        first=growth_drafts.checkpoint("我升到战士 2 级，这次生命值掷职业生命骰。",s,{})
        self.assertIn("1d10",first["fixed_reply"])
        ready(s)
        draft=growth_drafts.checkpoint("我升战士 3 级，子职选战斗大师，这次生命值掷职业生命骰。",s,{})
        self.assertIn("工匠工具",draft["fixed_reply"])
        self.assertEqual(s["party"]["hero"]["level"],2)
        previous=s["party"]["hero"]["max_hp"]
        final=growth_drafts.checkpoint("我选格挡、精准攻击、缴械攻击，工具选木匠工具。",s,{})
        self.assertEqual(final["plan"]["ops"][0]["hp_method"],"rolled")
        self.assertEqual(s["party"]["hero"]["subclasses"]["战士"],"战斗大师")
        self.assertEqual(sum("升级生命骰" in row["text"] for row in s["rolls"]),2)
        rolled=[row["text"] for row in s["rolls"] if "升级生命骰" in row["text"]][-1]
        self.assertIn(rolled,final["fixed_reply"])
        self.assertIn(f"生命上限 {previous} → {s['party']['hero']['max_hp']}",final["fixed_reply"])
        self.assertIn(growth_drafts.hp_evidence("战士"),final["evidence"])

    def test_readonly_and_only_at_threshold(self):
        s=game();c=s["party"]["hero"];ready(s);c["xp"]-=1
        before=copy.deepcopy(c);self.assertEqual(catalog.view(c)["advancement_choices"],{})
        self.assertEqual(c,before)
        c["xp"]+=1
        for update in ({"status":"dead"},{"level":20},{"form_state":{"layers":[{}]}}):
            self.assertEqual(catalog.advancement_choices({**c,**update}),{})

    def test_subclass_exact_class_level_not_total_and_immutable_choice(self):
        s=game();advance(s);ready(s);c=s["party"]["hero"]
        self.assertEqual(set(catalog.advancement_choices(c)["subclasses"]["战士"]),set(rules.SUBCLASS["战士"][1].split()))
        name=printed_catalog.PHB_SUBCLASSES["战士"][1].split()[0]
        rules.apply(s,[{"op":"level","class":"战士","subclass":name}])
        self.assertEqual(s["party"]["hero"]["subclasses"]["战士"],name)
        ready(s);self.assertFalse(catalog.advancement_choices(s["party"]["hero"])["subclasses"])

    def test_multiclass_rechecks_all_existing_classes_and_next_level_feats(self):
        s=game();ready(s);c=s["party"]["hero"];c["abilities"].update(str=16,dex=9,wis=13)
        options=catalog.advancement_choices(c)
        self.assertIn("野蛮人",options["multiclass"]);self.assertNotIn("游侠",options["multiclass"])
        self.assertFalse(options["feats"]);self.assertFalse(options["subclasses"])
        c["abilities"].update(str=8,dex=8)
        self.assertFalse(catalog.advancement_choices(c)["multiclass"])
        c["abilities"]["str"]=16
        rules.apply(s,[{"op":"level","class":"野蛮人"}])
        self.assertEqual(s["party"]["hero"]["class_levels"],{"战士":1,"野蛮人":1})
        ready(s);self.assertFalse(catalog.advancement_choices(s["party"]["hero"])["subclasses"])

    def test_feat_uses_current_prereqs_and_shared_offcycle_asi_levels(self):
        s=game();advance(s);advance(s);ready(s);c=s["party"]["hero"]
        self.assertIn("战士",catalog.advancement_choices(c)["feat_jobs"])
        self.assertNotIn("战地施法者",catalog.advancement_choices(c)["feats"])
        name="警觉";self.assertIn(name,catalog.advancement_choices(c)["feats"])
        rules.apply(s,[{"op":"level","feat":name}]);advance(s);ready(s);c=s["party"]["hero"]
        self.assertEqual(catalog.advancement_choices(c)["feat_jobs"],["战士"])
        self.assertNotIn(name,catalog.advancement_choices(c)["feats"])
        self.assertTrue(rules.build.allows_asi("游荡者",10));self.assertFalse(rules.build.allows_asi("法师",10))

    def test_extra_selections_hold_same_state_and_free_text_remains_with_dm(self):
        s=game();advance(s);ready(s);w={"location":"工坊"};before=copy.deepcopy(s)
        base="我要为主角「榆枝」提升战士到职业等级 3，子职选择「战斗大师」"
        msg=growth_drafts.checkpoint(base+growth_drafts.END,s,w)
        self.assertIn("战技",msg["fixed_reply"]);self.assertIn("工匠工具",msg["fixed_reply"])
        self.assertEqual({k:v for k,v in s.items() if k!="pending_advancement"},before);self.assertTrue(msg["evidence"])
        before=copy.deepcopy(s)
        self.assertIsNone(growth_drafts.checkpoint(base+"。我先去找人学习战技。",s,w))
        stale=base.replace("等级 3","等级 4")+growth_drafts.END
        self.assertIn("先决条件",growth_drafts.checkpoint(stale,s,w)["fixed_reply"]);self.assertEqual(s,before)

    def test_handwritten_hero_choices_keep_named_class_subclass_and_feat(self):
        s=game();advance(s);ready(s);w={"location":"工坊"}
        for text,field,pick in [("我升战士三级，子职业选勇士。","subclasses","勇士"),
                ("战士升到4级，我用这次属性值提升选警觉专长。","feats","警觉"),
                ("我这次要兼职野蛮人，升它的第一级。","class_levels","野蛮人")]:
            ready(s)
            with self.subTest(text=text):
                result=growth_drafts.checkpoint(text,s,w);self.assertTrue(result["evidence"])
                options=s["party"]["hero"][field]
                self.assertIn(pick,options.values() if field=="subclasses" else options)
        self.assertEqual(s["party"]["hero"]["class_levels"],{"战士":4,"野蛮人":1})
        self.assertEqual(s["minutes"],0);self.assertEqual(w,{"location":"工坊"})

    def test_handwritten_companion_target_questions_hypotheses_and_low_xp(self):
        s=game();w={"location":"工坊"}
        rules.apply(s,[{"op":"create","actor":"companion","name":"青芽","class":"战士","race":"人类","background":"士兵"}])
        before=copy.deepcopy(s)
        blocked=growth_drafts.checkpoint("让同伴这次兼职野蛮人。",s,w)
        self.assertIn("经验",blocked["fixed_reply"]);self.assertEqual(s,before)
        for text in ["我可以兼职野蛮人吗？","我要是升战士三级，子职业选勇士，会怎样？","我升战士三级，子职业选勇士，然后进城。","如果让同伴兼职野蛮人呢？","战士升到4级，我想问警觉专长的先决条件。"]:
            self.assertIsNone(growth_drafts.checkpoint(text,s,w))
        s["party"]["companion"]["xp"]=300
        result=growth_drafts.checkpoint("请为同伴首次兼职野蛮人，取得该职业第1级。",s,w)
        self.assertIn("青芽",result["fixed_reply"])
        self.assertEqual(s["party"]["companion"]["class_levels"],{"战士":1,"野蛮人":1});self.assertEqual(s["party"]["hero"],before["party"]["hero"])


if __name__=="__main__":unittest.main()
