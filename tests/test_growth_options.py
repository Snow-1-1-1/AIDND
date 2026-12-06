import copy
import json
import unittest
from unittest.mock import patch

from dm import growth_drafts
from dm import growth_pending
from engine import rules
from tests.test_growth_drafts import advance,game,ready


def say(s,text):return growth_drafts.checkpoint(text,s,{"location":"工坊"})


def learn(s,text,options):
    with patch("dm.deepseek.ask",return_value={"options":options}):return say(s,text)


class GrowthOptions(unittest.TestCase):
    def test_ritual_caster_and_spell_sniper_confirm_named_spells_locally(self):
        for feat,label,bad,picks in [
            ("仪式施法者","仪式","护盾术",["侦测魔法","获得魔宠"]),
            ("法术射手","戏法","光亮术",["冷冻射线"]),
        ]:
            with self.subTest(feat=feat),patch("dm.deepseek.ask",side_effect=AssertionError("明确选择无需模型")):
                s=rules.initial()
                rules.apply(s,[{"op":"create","actor":"hero","name":"榆枝","class":"战士","race":"高等精灵",
                                "background":"士兵","abilities":dict(str=15,dex=12,con=14,int=13,wis=10,cha=8)}])
                advance(s);advance(s,subclass="勇士");ready(s)
                say(s,f"战士升到4级，我用这次属性值提升选{feat}专长。")
                if feat=="法术射手":
                    for job in ("牧师","吟游诗人"):
                        rejected=say(s,f"施法职业选{job}。")
                        self.assertIn("没有需要攻击检定的戏法",rejected["fixed_reply"])
                        self.assertEqual(s[growth_pending.KEY]["hero"]["options"],{})
                say(s,"施法职业选法师。")
                rejected=say(s,label+"选"+bad+"。")
                self.assertIn("可选法术",rejected["fixed_reply"])
                self.assertEqual(s[growth_pending.KEY]["hero"]["options"],{"feat_choices":{"spell_class":"法师"}})
                for pick in picks:
                    say(s,label+"选"+pick+"。")
                card=s["party"]["hero"]
                self.assertEqual(card["level"],4)
                self.assertEqual(card["choices"]["专长·"+feat],{"spell_class":"法师","spells":picks})
                if feat=="仪式施法者":self.assertEqual(card["inventory"]["仪式书"],1)

    def test_elemental_adept_can_be_taken_again_for_another_element(self):
        s=rules.initial()
        rules.apply(s,[{"op":"create","actor":"hero","name":"榆枝","class":"战士","race":"高等精灵","background":"士兵"}])
        advance(s);advance(s,subclass="勇士");ready(s)
        with patch("dm.deepseek.ask",side_effect=AssertionError("点名元素无需模型")):
            first=say(s,"战士升到4级，我用这次属性值提升选元素导师专长。")
            self.assertIn("强酸、冷冻、火焰、闪电、雷鸣",first["fixed_reply"])
            say(s,"我选火焰。")
            self.assertEqual(s["party"]["hero"]["adept_elements"],["火焰"])
            advance(s);ready(s)
            second=say(s,"战士升到6级，我用这次属性值提升选元素导师专长。")
            self.assertIn("强酸、冷冻、闪电、雷鸣",second["fixed_reply"])
            resumed=say(s,"继续上次的升级。")
            self.assertEqual(resumed["fixed_reply"].count("强酸、冷冻、闪电、雷鸣"),1)
            self.assertIn("强酸、冷冻、闪电、雷鸣",say(s,"我选火焰。")["fixed_reply"])
            s=json.loads(json.dumps(s))
            say(s,"我再选寒冷伤害。")
        self.assertEqual(s["party"]["hero"]["level"],6)
        self.assertEqual(s["party"]["hero"]["adept_elements"],["火焰","冷冻"])
        from dm.campaign import public_party
        self.assertEqual(public_party(s)["hero"]["adept_elements"],["火焰","冷冻"])

    def test_martial_adept_grants_two_selected_maneuvers_and_one_die(self):
        s=game();advance(s);advance(s,subclass="勇士");ready(s)
        with patch("dm.deepseek.ask",side_effect=AssertionError("明确战技名称无需模型")):
            say(s,"战士升到4级，我用这次属性值提升选战技专家专长。")
            partial=say(s,"战技先选格挡。")
            self.assertIn("战技 1 项",partial["fixed_reply"])
            self.assertNotIn("专长卓越骰d6",s["party"]["hero"]["resources"])
            s=json.loads(json.dumps(s))
            final=say(s,"我再选精准攻击。")
        c=s["party"]["hero"]
        self.assertIn("战技专家",final["fixed_reply"])
        self.assertEqual(c["choices"]["专长·战技专家"]["maneuvers"],["格挡","精准攻击"])
        self.assertEqual(c["resources"]["专长卓越骰d6"],{"max":1,"remaining":1,"rest":"short"})

    def test_skilled_mixes_skills_and_tools_across_replies(self):
        s=game();advance(s);advance(s,subclass="勇士");ready(s)
        c=s["party"]["hero"]
        skill=next(k for k in rules.SKILL if k not in c["skills"])
        a,b=[k for k in rules.build.TOOLS if k not in c["tools"]][:2]
        with patch("dm.deepseek.ask",side_effect=AssertionError("明确补选无需模型")):
            say(s,"战士升到4级，我用这次属性值提升选熟习专长。")
            self.assertIn("本次可选",say(s,"我选"+c["skills"][0]+"。")["fixed_reply"])
            self.assertIn("技能或工具熟练 1 项",say(s,"我先选"+skill+"和"+a+"。")["fixed_reply"])
            self.assertNotIn(a,s["party"]["hero"]["tools"])
            say(s,"工具选"+b+"。")
        after=s["party"]["hero"]
        self.assertEqual(after["level"],4)
        self.assertIn(skill,after["skills"])
        self.assertTrue({a,b}<=set(after["tools"]))
        self.assertEqual(after["choices"]["专长·熟习"]["proficiencies"],[skill,a,b])

    def test_linguist_partial_choices_survive_reload(self):
        s=game();advance(s);advance(s,subclass="勇士");ready(s)
        before=s["party"]["hero"]
        known=list(before["languages"])
        picks=[lang for lang in rules.build.LANGUAGES if lang not in known][:3]
        with patch("dm.deepseek.ask",side_effect=AssertionError("点名语言应在本地结算")):
            say(s,"战士升到4级，我用这次属性值提升选语言学家专长。")
            self.assertIn("本次可选的新语言",say(s,"我选"+known[0]+"。")["fixed_reply"])
            self.assertIn("语言 1 项",say(s,"我先选"+"，".join(picks[:2])+"。")["fixed_reply"])
            self.assertEqual(s["party"]["hero"]["languages"],known)
            s=json.loads(json.dumps(s))
            final=say(s,"我再选"+picks[2]+"。")
        after=s["party"]["hero"]
        self.assertIn("语言学家",final["fixed_reply"])
        self.assertEqual(after["level"],4)
        self.assertEqual(after["languages"],known+picks)
        self.assertEqual(after["abilities"]["int"],before["abilities"]["int"]+1)

    def test_weapon_master_rejects_invalid_partial_attribute_before_saving(self):
        s=game("游荡者");advance(s);advance(s,subclass="刺客");ready(s)
        draft=say(s,"游荡者升到4级，我用这次属性值提升选武器大师专长。")
        self.assertIn("力量、敏捷",draft["fixed_reply"])
        self.assertIn("武器熟练 4 项",draft["fixed_reply"])
        self.assertIn("可选属性为力量、敏捷",say(s,"我选体质。")["fixed_reply"])
        self.assertEqual(s[growth_pending.KEY]["hero"]["options"],{})
        receipt=say(s,"我选敏捷。")
        self.assertIn("武器熟练 4 项",receipt["fixed_reply"])
        self.assertEqual(s[growth_pending.KEY]["hero"]["options"]["feat_choices"],{"ability":"dex"})
        with patch("dm.deepseek.ask",side_effect=AssertionError("点名选择武器应在本地结算")):
            self.assertIn("本次可选",say(s,"武器选匕首。")["fixed_reply"])
            receipt=say(s,"我先选战斧和战锤。")
            self.assertIn("武器熟练 2 项",receipt["fixed_reply"])
            s=json.loads(json.dumps(s))
            before=copy.deepcopy(s)
            resumed=say(s,"继续上次的升级。")["fixed_reply"]
            self.assertIn("已确认：敏捷、战斧、战锤",resumed)
            self.assertIn("武器熟练 2 项",resumed)
            self.assertNotIn("武器熟练 4 项",resumed)
            self.assertEqual(s,before)
            final=say(s,"我再选巨斧、长弓。")
        self.assertIn("武器大师",final["fixed_reply"])
        c=s["party"]["hero"]
        self.assertEqual(c["level"],4)
        self.assertEqual(c["choices"]["专长·武器大师"]["weapons"],["战斧","战锤","巨斧","长弓"])
        self.assertTrue(all(rules.weapon_proficient(c,w,rules.tables()[1][w]["category"]) for w in c["choices"]["专长·武器大师"]["weapons"]))

    def test_resilient_constitution_followup_updates_save_and_prior_levels(self):
        s=game("游荡者");advance(s);advance(s,subclass="刺客");ready(s)
        card=s["party"]["hero"];card["abilities"]["con"]=15
        old=card["max_hp"]
        self.assertNotIn("con",card["saves"])
        with patch("dm.deepseek.ask",side_effect=AssertionError("明确的属性选择应本地结算")):
            say(s,"游荡者升到4级，我用这次属性值提升选强健身心专长。")
            self.assertEqual(s["party"]["hero"]["level"],3)
            receipt=say(s,"我选体质。")
        card=s["party"]["hero"]
        self.assertIn("强健身心",receipt["fixed_reply"])
        self.assertEqual((card["level"],card["abilities"]["con"],card["max_hp"]),(4,16,old+5+3+3))
        self.assertEqual(card["saves"].count("con"),1)

    def test_fixed_feat_increases_and_assassin_training_need_no_player_selection(self):
        s=game();advance(s);advance(s);ready(s)
        before=s["party"]["hero"]["abilities"]["cha"]
        say(s,"战士升到4级，我用这次属性值提升选演员专长。")
        self.assertEqual(s["party"]["hero"]["abilities"]["cha"],before+1)
        self.assertNotIn(growth_pending.KEY,s)
        s=game("游荡者");advance(s);ready(s);say(s,"我升游荡者三级，子职业选刺客。")
        self.assertTrue({"易容工具","毒药工具"}<=set(s["party"]["hero"]["tools"]))
        self.assertNotIn(growth_pending.KEY,s)

    def test_multiclass_subclass_choice_survives_a_separate_incomplete_option(self):
        s=game();ready(s);s["party"]["hero"]["abilities"].update(str=16,wis=16)
        say(s,"我这次要兼职牧师，升它的第一级。")
        learn(s,"我选择生命领域，戏法先选光亮术。",{"subclass":"生命领域","spells":["光亮术"]})
        self.assertEqual(s[growth_pending.KEY]["hero"]["options"]["subclass"],"生命领域")
        self.assertIn("冲突",learn(s,"我选择知识领域。",{"subclass":"知识领域"})["fixed_reply"])
        self.assertEqual(s["party"]["hero"]["class_levels"],{"战士":1})
        self.assertEqual(s["minutes"],0)

    def test_magic_initiate_partial_and_restart_prevent_invented_or_omitted_spell(self):
        s=game();advance(s);advance(s);ready(s)
        say(s,"战士升到4级，我用这次属性值提升选魔法学徒专长。")
        text="我选法师，戏法选光亮术、火焰箭。"
        bad={"feat_choices":{"spell_class":"法师","cantrips":["光亮术"]}}
        self.assertIn("火焰箭",learn(s,text,bad)["fixed_reply"])
        self.assertFalse(s[growth_pending.KEY]["hero"]["options"])
        with patch("dm.deepseek.ask",side_effect=AssertionError("点名职业无需模型")):
            wrong=say(s,"魔法学徒的施法职业选圣武士。")
            self.assertIn("专长施法职业可选",wrong["fixed_reply"])
            self.assertFalse(s[growth_pending.KEY]["hero"]["options"])
            say(s,"魔法学徒的施法职业选法师。")
            self.assertEqual(s[growth_pending.KEY]["hero"]["options"],{"feat_choices":{"spell_class":"法师"}})
        p={"feat_choices":{"spell_class":"法师","cantrips":["光亮术","火焰箭"]}}
        learn(s,text,p);s=json.loads(json.dumps(s));self.assertEqual(s[growth_pending.KEY]["hero"]["options"],p)
        shade={"feat_choices":{"spell":"护盾术"}}
        self.assertIn("没有在你的话中",learn(s,"我决定选魔法飞弹作为一环法术。",shade)["fixed_reply"])
        receipt=learn(s,"一环法术是魔法飞弹。",{"feat_choices":{"spell":"魔法飞弹"}})
        self.assertIn("魔法学徒",receipt["fixed_reply"]);c=s["party"]["hero"]
        self.assertEqual(c["choices"]["专长·魔法学徒"],{"spell_class":"法师","spells":["光亮术","火焰箭","魔法飞弹"]})
        self.assertEqual(c["level"],4);self.assertEqual(s["minutes"],0);self.assertNotIn(growth_pending.KEY,s)

    def test_magic_initiate_first_level_spell_before_cantrips(self):
        s=game();advance(s);advance(s,subclass="勇士");ready(s)
        with patch("dm.deepseek.ask",side_effect=AssertionError("明确法术名称无需模型")):
            say(s,"战士升到4级，我用这次属性值提升选魔法学徒专长。")
            self.assertIn("一环法术表",say(s,"一环法术先选火球术。")["fixed_reply"])
            self.assertEqual(s[growth_pending.KEY]["hero"]["options"],{})
            say(s,"一环法术先选魔法飞弹。")
            self.assertIn("同一职业法术表",say(s,"戏法选魔能爆。")["fixed_reply"])
            self.assertEqual(s[growth_pending.KEY]["hero"]["options"],{"feat_choices":{"spell":"魔法飞弹"}})
            s=json.loads(json.dumps(s))
            self.assertIn("牧师的一环法术表",say(s,"施法职业选牧师。")["fixed_reply"])
            self.assertEqual(s[growth_pending.KEY]["hero"]["options"],{"feat_choices":{"spell":"魔法飞弹"}})
            say(s,"施法职业选法师。")
            say(s,"戏法选火焰箭和光亮术。")
        self.assertEqual(s["party"]["hero"]["choices"]["专长·魔法学徒"],
                         {"spell_class":"法师","spells":["火焰箭","光亮术","魔法飞弹"]})

    def test_knight_must_have_all_chosen_spells_and_never_defaults_to_champion(self):
        s=game();advance(s);ready(s)
        say(s,"我升战士三级，子职业选奥法骑士。")
        p=s[growth_pending.KEY]["hero"];self.assertEqual(p["choice"],"奥法骑士")
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"level","class":"战士","subclass":"勇士"}])
        spells=["光亮术","火焰箭","护盾术","魔法飞弹","隐形仆役"]
        text="两个戏法我选光亮术和火焰箭，三个一环法术我选护盾术、魔法飞弹和隐形仆役。"
        receipt=learn(s,text,{"spells":spells})
        self.assertEqual(s["party"]["hero"]["subclasses"]["战士"],"奥法骑士",receipt["fixed_reply"])
        self.assertEqual(set(s["party"]["hero"]["spellbooks"]["战士"]["spells"]),set(spells))
        self.assertEqual(s["minutes"],0)

    def test_multiclass_holds_destination_and_refers_side_actions_without_spending(self):
        s=game();ready(s);s["party"]["hero"]["abilities"].update(int=16,str=16)
        start=say(s,"我这次要兼职法师，升它的第一级。")
        p=s[growth_pending.KEY]["hero"];self.assertEqual((p["kind"],p["choice"],p["class_level"]),("multiclass","法师",0))
        before=copy.deepcopy(s)
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"level","class":"战士"}])
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"level","class":"法师"}])
        self.assertIsNone(say(s,"我先沿街去找一位图书商。"));self.assertEqual(s,before)
        self.assertIn("法师",say(s,"继续上次的法师升级。")["fixed_reply"])
        self.assertIn("法师",start["fixed_reply"]);say(s,"取消这次升级。")
        self.assertNotIn(growth_pending.KEY,s)

    def test_wrong_actor_feasible_but_different_target_and_missing_experience(self):
        s=game();advance(s);ready(s);say(s,"我升战士三级，子职业选奥法骑士。")
        before=copy.deepcopy(s)
        self.assertIn("仍在等待",say(s,"我升战士三级，子职业选勇士。")["fixed_reply"])
        self.assertEqual(s,before)
        s["party"]["hero"]["xp"]=0
        with patch("dm.deepseek.ask",side_effect=AssertionError):
            self.assertIn("不满足",say(s,"我的戏法选择光亮术。")["fixed_reply"])
            self.assertIsNone(say(s,"我想问光亮术可以做什么？"))


if __name__=="__main__":unittest.main()
