import unittest
from unittest.mock import patch

from engine import rules
from engine import rules_build as build
from engine import rules_paths as paths
from books.catalog import CLASS,PHB_SUBCLASSES as SUBCLASS
from tests.test_rules import make

def raise_level(s,job=None,**opts):
    c=s["party"]["hero"];c["xp"]=355000
    op={"op":"level","asi":sorted(c["abilities"],key=c["abilities"].get)[:2],**opts}
    if op.get("feat"):op.pop("asi",None)
    if job:op["class"]=job
    return rules.apply(s,[op])

class BuildTests(unittest.TestCase):
    def test_thieves_tools_expertise_receipt_and_missing_tool(self):
        state=rules.initial()
        card=make(state,"游荡者",skills=["体操","隐匿","巧手","调查"],expertise=["特技","盗贼工具"])
        op=dict(op="check",tool="盗贼工具",ability="dex",dc=15,reason="打开铜锁")
        modifier=rules.mod(card,"dex")+4
        from dm import handbook_service as handbook
        with patch("engine.checks.dice",side_effect=AssertionError):
            reply,refs=handbook.sheet_answer_with_evidence("我用盗贼工具开锁，加值是多少？",state)
        self.assertIn(f"基础加值为 {modifier:+d}",reply)
        self.assertEqual([v["id"] for v in refs],["phb:p177:1","phb:p96-s1:1"])
        self.assertIsNone(handbook.sheet_answer("我用盗贼工具开锁。",state))
        from dm import campaign
        self.assertEqual(campaign.public_party(state)["hero"]["tool_training_bonuses"]["盗贼工具"],4)
        with patch("engine.checks.dice",return_value=10):rules.apply(state,[op])
        roll=state["rolls"][-1]
        self.assertEqual((roll["modifier"],roll["total"]),(modifier,10+modifier))
        self.assertIn("双倍熟练加值 +4",roll["text"])
        state["party"]["hero"]["inventory"].pop("盗贼工具")
        with self.assertRaisesRegex(ValueError,"实际可用"),patch("engine.checks.dice",side_effect=AssertionError):
            rules.apply(state,[op])

    def test_bard_expertise_normalizes_player_choices_before_leveling(self):
        import copy
        from dm import growth_options
        state=rules.initial()
        make(state,"吟游诗人",skills=["隐匿","体操","巧手"])
        raise_level(state)
        before=copy.deepcopy(state)
        for invalid in (["隐匿","潜行"],["盗贼工具","巧手"]):
            with self.assertRaises(ValueError):
                raise_level(state,subclass="逸闻学院",expertise=invalid)
            self.assertEqual(state,before)
        pending={"class":"吟游诗人","choice":"逸闻学院","kind":"subclass"}
        selected=growth_options.parse("我的专精选潜行和特技。",pending)
        raise_level(state,subclass="逸闻学院",**selected)
        self.assertEqual(state["party"]["hero"]["expertise"],["隐匿","体操"])

    def test_reckless_first_attack_and_exposure_expire_on_own_turn(self):
        state=rules.initial()
        card=make(state,"野蛮人")
        raise_level(state)
        card=state["party"]["hero"]
        card["inventory"]["短剑"]=1
        rules.apply(state,[{"op":"equip","main":"短剑","off":"","shield":False},
                           {"op":"spawn","id":"foe","monster":"食人魔"},
                           {"op":"start_combat","actors":["hero","foe"]}])
        if state["combat"]["order"][state["combat"]["index"]]!="hero":rules.apply(state,[{"op":"turn"}])
        attack={"op":"attack","weapon":"短剑","target":"foe","attack_ability":"dex","reckless":True}
        for request in ("这次不用鲁莽攻击","我不想用鲁莽攻击","我能不能发动鲁莽攻击？","如果我发动鲁莽攻击，会发生什么？"):
            with self.subTest(request=request), self.assertRaises(ValueError):
                rules.apply(state,[attack],user_request=request)
        rules.apply(state,[attack],user_request="我用鲁莽攻击，以敏捷挥短剑。")
        first=next(row for row in reversed(state["rolls"]) if "advantage" in row)
        self.assertEqual(first["advantage"],0)
        rules.turn_budget(state,"hero")["action"]=1
        rules.apply(state,[{**attack,"reckless":False,"attack_ability":"str"}])
        second=next(row for row in reversed(state["rolls"]) if "advantage" in row)
        self.assertEqual((second["advantage"],second["reckless_source"]),(1,"phb:r48-560"))
        rules.apply(state,[{"op":"turn"}])
        rules.d20(state,[],"敌方攻击",0,30,attack=True,actor_key="foe",target_key="hero")
        self.assertEqual(state["rolls"][-1]["advantage"],1)
        rules.apply(state,[{"op":"turn"}])
        self.assertFalse(rules.barbarian_attacks.sheet(state,"hero")["reckless"]["exposed"])

    def test_half_orc_critical_uses_one_actual_weapon_die(self):
        for weapon,two_handed,enabled,sides in (("巨剑",False,True,6),("长剑",True,True,10),("长剑",False,True,8),("巨剑",False,False,6)):
            with self.subTest(weapon=weapon,two_handed=two_handed,enabled=enabled):
                state=rules.initial()
                card=make(state,"战士",race="半兽人")
                card["inventory"][weapon]=1
                rules.apply(state,[{"op":"equip","main":weapon,"off":"","shield":False},
                                   {"op":"spawn","id":"foe","monster":"食人魔"}])
                with patch("engine.checks.dice",side_effect=lambda sides:sides):
                    rules.apply(state,[{"op":"attack","weapon":weapon,"target":"foe","two_handed":two_handed,"savage_attacks":enabled}])
                extra=[r for r in state["rolls"] if r.get("feature_dice")]
                self.assertEqual([r["faces"] for r in extra],[[sides]] if enabled else [])
                if enabled:self.assertEqual(extra[0]["source"],"phb:p41")

    def test_great_weapon_rerolls_low_weapon_dice_once_when_requested(self):
        from copy import deepcopy
        state=rules.initial()
        make(state,"战士",style="巨武器战斗")
        card=state["party"]["hero"]
        card["inventory"]["巨剑"]=1
        rules.apply(state,[{"op":"equip","main":"巨剑","off":"","shield":False},
                           {"op":"spawn","id":"foe","name":"敌手","monster":"食人魔"}])
        import json
        from dm import director
        from engine import rules_primal
        branch=deepcopy(state)
        with patch.object(rules.secrets,"randbelow",side_effect=[14,0,1,0]):
            first=rules.apply(branch,[{"op":"attack","weapon":"巨剑","target":"foe","great_weapon_reroll":"ask"}])
            self.assertIn("第 1 枚",first[0])
            self.assertEqual(branch["enemies"]["foe"]["hp"],state["enemies"]["foe"]["hp"])
            branch=json.loads(json.dumps(branch))
            second=rules_primal.checkpoint("保留",branch,director.fresh_world())
            self.assertIn("第 2 枚",second["fixed_reply"])
            final=rules_primal.checkpoint("重掷",branch,director.fresh_world())
            self.assertEqual(final["rolls"][-1]["faces"],[1,1])
            self.assertNotIn("weapon_die_pending",branch)
        for enabled,faces,final in ((True,[20,1,2,5,6,2,1],[2,1,5,6]),(False,[20,1,2,5,6],[1,2,5,6])):
            sample=deepcopy(state)
            with patch("engine.checks.dice",side_effect=faces):
                result=rules.apply(sample,[{"op":"attack","weapon":"巨剑","target":"foe","great_weapon_reroll":enabled}])
            self.assertEqual(sample["rolls"][-1]["faces"],final)
            self.assertEqual(any("原骰 [1, 2, 5, 6]" in row for row in result),enabled)
        rules.apply(state,[{"op":"equip","main":"长剑","off":"","shield":False}])
        with self.assertRaisesRegex(ValueError,"双手持用"):
            rules.apply(state,[{"op":"attack","weapon":"长剑","target":"foe","great_weapon_reroll":True}])
        with patch("engine.checks.dice",side_effect=[15,2,7]):
            rules.apply(state,[{"op":"attack","weapon":"长剑","target":"foe","two_handed":True,"great_weapon_reroll":True}])
        self.assertEqual(state["rolls"][-1]["faces"],[7])

    def test_champion_second_style_applies_and_is_shown_with_the_first(self):
        from copy import deepcopy
        from dm.campaign import public_party
        base=rules.initial()
        make(base,"战士",style="防御")
        for level in range(2,10):
            raise_level(base,**({"subclass":"勇士"} if level==3 else {}))
        base["party"]["hero"].pop("styles")
        for style,weapon in (("箭术","长弓"),("对决","长剑")):
            s=deepcopy(base)
            raise_level(s,choices={"额外战斗风格":[style]})
            self.assertEqual(public_party(s)["hero"]["styles"],["防御",style])
            c=s["party"]["hero"]
            c["inventory"].update({weapon:1,"箭":10})
            rules.apply(s,[{"op":"equip","main":weapon,"off":"","shield":False},
                           {"op":"spawn","id":"foe","name":"敌手","monster":"食人魔"}])
            baseline=deepcopy(s)
            baseline["party"]["hero"]["styles"]=["防御"]
            for sample in (baseline,s):
                with patch("engine.checks.dice",side_effect=lambda sides:15 if sides==20 else 1):
                    rules.apply(sample,[{"op":"attack","weapon":weapon,"target":"foe"}])
            old,new=(sample["rolls"] for sample in (baseline,s))
            self.assertEqual(new[-2]["modifier"]-old[-2]["modifier"],2 if style=="箭术" else 0)
            self.assertEqual(new[-1]["total"]-old[-1]["total"],2 if style=="对决" else 0)

    def test_survivor_heals_only_on_own_turn_below_half_with_positive_hp(self):
        from copy import deepcopy
        state=rules.initial()
        make(state,"战士")
        for level in range(2,19):
            raise_level(state,**({"subclass":"勇士"} if level==3 else {}))
        rules.apply(state,[{"op":"spawn","id":"foe","name":"敌手","monster":"食人魔"}])
        for hp,blocked,expected in ((49,False,True),(50,False,False),(51,False,False),(49,True,False)):
            sample=deepcopy(state)
            card=sample["party"]["hero"]
            card.update(hp=hp,max_hp=100)
            if blocked:card["effects"].append({"name":"冻寒之触","source":"冻寒之触"})
            with patch("engine.checks.dice",side_effect=[20,1]):
                rules.apply(sample,[{"op":"start_combat","actors":["hero","foe"]}])
            card=sample["party"]["hero"]
            amount=5+rules.mod(card,"con")
            self.assertEqual(card["hp"],hp+(amount if expected else 0))
            if blocked:continue
            card["hp"]=1
            rules.apply(sample,[{"op":"turn"}])
            self.assertEqual(sample["party"]["hero"]["hp"],1)
            rules.apply(sample,[{"op":"turn"}])
            self.assertEqual(sample["party"]["hero"]["hp"],1+amount)
        card=state["party"]["hero"]
        card.update(hp=0,status="dying")
        rules.survivor_start(card,[])
        self.assertEqual(card["hp"],0)

    def test_champion_initiative_and_checks_use_rounded_half_only_when_untrained(self):
        state=rules.initial()
        make(state,"战士")
        for level in range(2,8):
            raise_level(state,**({"subclass":"勇士"} if level==3 else {}))
        card=state["party"]["hero"]
        self.assertEqual(rules.proficiency(card),3)
        for op,training in (({"ability":"dex"},2),({"ability":"con"},2),({"ability":"int"},0),
                            ({"ability":"dex","save":True},0),({"ability":"con","save":True},3)):
            rules.apply(state,[{"op":"check","dc":10,**op}])
            self.assertEqual(state["rolls"][-1]["modifier"],rules.mod(card,op["ability"])+training)
        skill=card["skills"][0]
        rules.apply(state,[{"op":"check","dc":10,"ability":"str","skill":skill}])
        self.assertEqual(state["rolls"][-1]["modifier"],rules.mod(card,"str")+3)
        rules.apply(state,[{"op":"spawn","id":"foe","name":"敌手","monster":"食人魔"}])
        with patch("engine.checks.dice",return_value=10):
            result=rules.apply(state,[{"op":"start_combat","actors":["hero","foe"]}])
        line=next(row for row in state["rolls"] if "含运动健将" in row["text"])
        self.assertIn(line["text"],result)
        self.assertEqual(line["total"],10+rules.mod(card,"dex")+2)

    def test_champion_weapon_critical_range_and_spell_attack(self):
        import copy
        state=rules.initial()
        make(state,"战士",race="高等精灵",racial_spell="火焰箭")
        raise_level(state)
        raise_level(state,subclass="勇士")
        rules.apply(state,[{"op":"spawn","id":"foe","name":"敌手","monster":"食人魔"}])
        for level,threshold in ((3,19),(15,18)):
            while state["party"]["hero"]["level"]<level:raise_level(state)
            for face,spell in ((threshold,False),(threshold-1,False),(threshold,True)):
                sample=copy.deepcopy(state)
                sample["enemies"]["foe"]["ac"]=60
                op={"op":"cast","spell":"火焰箭","innate":True} if spell else {"op":"attack"}
                if spell:rules.apply(sample,[{"op":"equip","main":"","off":"","shield":False}])
                with patch("engine.checks.dice",side_effect=lambda sides:face if sides==20 else 1):
                    result=rules.apply(sample,[{**op,"target":"foe"}])
                critical=not spell and face==threshold
                self.assertEqual(any("勇士武器重击" in line for line in result),critical)
                self.assertEqual(any("重击加倍骰数" in line for line in result),critical)
                self.assertEqual(sample["enemies"]["foe"]["hp"]<state["enemies"]["foe"]["hp"],critical)

    def test_durable_short_rest_floor_applies_to_each_multiclass_die(self):
        for con,expected in [(8,2),(16,6)]:
            with self.subTest(con=con):
                state=rules.initial()
                c=make(state,"战士",race="变体人类",feat="耐性")
                c["abilities"].update(str=15,int=14,con=con)
                raise_level(state,"法师")
                card=state["party"]["hero"]
                card["hp"]=1
                with patch("engine.checks.dice",return_value=1):
                    receipt=rules.apply(state,[{"op":"rest","kind":"short","hit_dice":{"hero":{"6":1,"10":1}}}])
                card=state["party"]["hero"]
                self.assertEqual(card["hp"],1+2*expected)
                self.assertEqual(card["hit_dice"],0)
                self.assertEqual(sum("耐性：" in line for line in receipt),2)

    def test_rolled_level_hp_uses_the_gained_class_hit_die(self):
        s=rules.initial()
        card=make(s,"战士")
        card["abilities"]["int"]=16
        old=card["max_hp"]
        con=rules.mod(card,"con")
        with patch("engine.checks.dice",return_value=2) as roll:
            lines=raise_level(s,"法师",hp_method="rolled")
        roll.assert_called_once_with(6)
        self.assertEqual(s["party"]["hero"]["max_hp"],old+max(1,2+con))
        self.assertTrue(any("1d6 [2]" in line for line in lines))

    def test_every_path_and_unlock(self):
        for job,(first,options) in SUBCLASS.items():
            for sub in options.split():
                with self.subTest(job=job,sub=sub):
                    s=rules.initial();make(s,job,**({"subclass":sub} if first==1 else {}))
                    for n in range(2,21):raise_level(s,job,**({"subclass":sub} if n==first else {}))
                    c=s["party"]["hero"]
                    self.assertEqual(c["subclasses"][job],sub)
                    self.assertEqual(c["subclass_features"][job],paths.PATHS[sub].replace("|"," ").split())
                    self.assertEqual(c["class_levels"],{job:20})

    def test_multiclass_phb_example(self):
        s=rules.initial()
        make(s,"游侠",abilities=dict(str=10,dex=14,con=12,int=14,wis=13,cha=10))
        for _ in range(3):raise_level(s)
        for _ in range(3):raise_level(s,"法师")
        c=s["party"]["hero"]
        self.assertEqual(c["level"],7);self.assertEqual(c["class_levels"],{"游侠":4,"法师":3})
        self.assertEqual(c["slot_max"],[4,3,2])
        self.assertEqual({k:v["max"] for k,v in c["hit_pool"].items()},{"10":4,"6":3})
        for job in ["游侠","法师"]:
            v=build.book_view(c,job);self.assertLessEqual(max(rules.spells_for(v)[n] for n in v["spells"]),1 if job=="游侠" else 2)
        with self.assertRaises(ValueError):raise_level(s,"术士")
        rules.apply(s,[{"op":"rest","kind":"short","hit_dice":{"hero":{"6":2,"10":3}}}])
        self.assertEqual(s["party"]["hero"]["hit_dice"],2)

    def test_roll_allocate_and_alternate_equipment(self):
        s=rules.initial()
        with patch("engine.checks.dice",return_value=5):rules.apply(s,[{"op":"roll_abilities","actor":"hero"}])
        first=s["pending_abilities"]["hero"][:]
        rules.apply(s,[{"op":"roll_abilities","actor":"hero"}]);self.assertEqual(first,s["pending_abilities"]["hero"])
        with patch("engine.checks.dice",return_value=2):
            make(s,"战士",score_method="rolled",starting_wealth=True,shopping=[{"item":"长剑"}],custom_background={"base":"贵族","feature_from":"智者","tools":["盗贼工具"],"languages":["地精语"]})
        c=s["party"]["hero"]
        self.assertEqual(c["abilities"]["str"],16);self.assertEqual(c["inventory"]["金币"],85)
        self.assertEqual(c["inventory"]["长剑"],1);self.assertNotIn("链甲",c["inventory"])
        self.assertEqual(c["background_feature"],"研究员");self.assertIn("盗贼工具",c["tools"])

    def test_spellbook_scribe_and_daily_prepare(self):
        s=rules.initial();make(s)
        with patch("engine.checks.dice",return_value=15):
            rules.apply(s,[{"op":"item","item":"金币","quantity":50,"reason":"完成商队护卫取得报酬"},{"op":"item","item":"易容术卷轴","quantity":1,"reason":"商队酬谢"},{"op":"scribe","spell":"易容术","item":"易容术卷轴"}])
        self.assertEqual(s["minutes"],120)
        self.assertEqual(s["party"]["hero"]["inventory"]["金币"],10)
        rules.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":["易容术"]},{"op":"cast","spell":"易容术"}])
        self.assertEqual(s["party"]["hero"]["slots"],[1])
        raise_level(s)
        self.assertIn("易容术",s["party"]["hero"]["spells"])

    def test_pact_slots_separate(self):
        s=rules.initial();make(s,"邪术师",abilities=dict(str=8,dex=10,con=13,int=14,wis=10,cha=15))
        # The multiclass wizard has obtained a spellbook before preparing a first list.
        s["party"]["hero"]["inventory"]["法术书"]=1
        raise_level(s,"法师",prepared=["法师护甲"])
        rules.apply(s,[{"op":"equip","armor":""}])
        rules.apply(s,[{"op":"cast","spell":"法师护甲","pact":True,"spell_class":"法师"},{"op":"cast","spell":"法师护甲","spell_class":"法师"}])
        c=s["party"]["hero"];self.assertEqual(c["slots"],[1]);self.assertEqual(c["pact"]["remaining"],0)
        rules.apply(s,[{"op":"rest","kind":"short"}])
        c=s["party"]["hero"];self.assertEqual(c["slots"],[1]);self.assertEqual(c["pact"]["remaining"],1)

    def test_feat_prerequisites_and_source(self):
        s=rules.initial()
        with self.assertRaises(ValueError):make(s,"战士",race="变体人类",feat="战地施法者")
        c=make(s,"战士",race="变体人类",feat="重甲大师");self.assertIn("重甲大师",c["feats"])
        raise_level(s);raise_level(s)
        before=s["party"]["hero"]["max_hp"]
        raise_level(s,feat="健壮")
        c=s["party"]["hero"];self.assertGreaterEqual(c["max_hp"],before+8)
        self.assertEqual(c["feats"],["重甲大师","健壮"])
        for feat in build.PHB_FEATS:
            alt=rules.initial();unit=make(alt,"法师")
            unit["abilities"]={a:15 for a in unit["abilities"]};unit["class_levels"]["战士"]=1
            # Heavy armor prerequisite comes from actual proficiency, not a carried coat.
            if feat=="重甲大师":build.take_feat(unit,"重甲运用",{})
            build.take_feat(unit,feat,{})
            self.assertIn(feat,unit["feats"])
    def test_equipment_and_free_hand(self):
        s=rules.initial();make(s,"战士")
        rules.apply(s,[{"op":"equip","main":"轻弩","off":"盾牌"},{"op":"spawn","id":"g","monster":"地精"}])
        self.assertTrue(s["party"]["hero"]["shield"])
        with self.assertRaisesRegex(ValueError,"腾出另一只手"):
            rules.apply(s,[{"op":"attack","target":"g","weapon":"轻弩"}])
        rules.apply(s,[{"op":"equip","main":"轻弩","off":""}])
        self.assertFalse(s["party"]["hero"]["shield"]);self.assertEqual(s["party"]["hero"]["hands"]["main"],"轻弩")

    def test_enchanted_gear(self):
        s=rules.initial();make(s,"战士")
        for name in ["+1 长剑","链甲（+2）","盾牌+1"]:
            rules.apply(s,[{"op":"item","item":name,"quantity":1,"reason":"交付任务所得战利品"}])
        rules.apply(s,[{"op":"equip","armor":"链甲（+2）","main":"+1 长剑","off":"盾牌+1"},{"op":"spawn","id":"g","monster":"地精"}])
        c=s["party"]["hero"];self.assertEqual(c["ac"],22)
        with patch("engine.checks.dice",side_effect=lambda sides:min(sides,12)):rules.apply(s,[{"op":"attack","target":"g","weapon":"+1 长剑"}])
        attack=next(row for row in s["rolls"] if "以+1 长剑攻击" in row["text"])
        self.assertEqual(attack["modifier"],6)
        self.assertTrue(any("1d8+4" in row["text"] for row in s["rolls"]))

    def test_smite_and_sneak(self):
        s=rules.initial(); make(s,"圣武士");raise_level(s)
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"attack","target":"g","smite_rank":1}])
        self.assertEqual(s["party"]["hero"]["slots"],[2])
        with patch("engine.checks.dice",side_effect=lambda sides:min(sides,15)):
            out=rules.apply(s,[{"op":"attack","target":"g","smite_rank":1}])
        self.assertEqual(s["party"]["hero"]["slots"],[1]); self.assertTrue(any("至圣斩" in line for line in out))
        s=rules.initial();make(s,"游荡者")
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        with patch("engine.checks.dice",side_effect=lambda sides:min(sides,13)):out=rules.apply(s,[{"op":"attack","target":"g","advantage":1}])
        self.assertTrue(any("偷袭" in line for line in out))

    def test_dragonborn_and_recharge(self):
        s=rules.initial();make(s,"战士",race="龙裔",ancestry="白龙")
        s["scene_positions"]={"":{"hero":0,"g":5}}
        rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"},{"op":"feature","name":"吐息武器","target":"g"}])
        c=s["party"]["hero"];self.assertIn("冷冻",c["resistances"]);self.assertEqual(c["resources"]["吐息武器"]["remaining"],0)
        with self.assertRaises(ValueError):rules.apply(s,[{"op":"feature","name":"吐息武器","target":"g"}])
        rules.apply(s,[{"op":"rest","kind":"short"}])
        self.assertEqual(s["party"]["hero"]["resources"]["吐息武器"]["remaining"],1)

if __name__=="__main__":unittest.main()

