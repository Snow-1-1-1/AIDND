from copy import deepcopy
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from engine import knowledge_domain
from books import library
from dm import mobility_chat
from engine import rules as r
from engine.rules_mobility import JUMP, STRIDE
from tests.test_rules import make


PLACE="营地"


def party(job="法师"):
    s=r.initial()
    kw={"spells":[JUMP,STRIDE],"prepared":[JUMP,STRIDE]} if job=="法师" else {}
    make(s,job,**kw)
    make(s,"战士","companion")
    s["scene_location"]=PLACE
    s["scene_positions"]={PLACE:{"hero":0,"companion":5}}
    return s


def cast(s,name,**kw):
    return r.apply(s,[{"op":"cast","spell":name,**kw}])


def jump(s,feet,*,context=None,**kw):
    return r.apply(s,[{"op":"jump","kind":"long","feet":feet,**kw}],travel_context=context)


def combat(s):
    r.apply(s,[{"op":"spawn","id":"goblin","monster":"地精"}])
    with patch("engine.checks.dice",side_effect=[20,1]):
        r.apply(s,[{"op":"start_combat","actors":["hero","goblin"]}])


class MobilityTests(unittest.TestCase):
    def test_stunning_strike_spend_save_and_caster_end(self):
        from tests.test_build import raise_level
        for hit,save,immune in ((1,1,False),(18,20,False),(18,1,True),(18,1,False)):
            with self.subTest(hit=hit,save=save,immune=immune):
                s=party("武僧")
                for _ in range(4):raise_level(s)
                combat(s)
                s["combat"]["positions"].update(hero=0,goblin=5)
                s["enemies"]["goblin"].update(hp=50,max_hp=50,immunities=["震慑"] if immune else [])
                with patch("engine.checks.dice",side_effect=[hit,3,save] if hit!=1 else [hit]):
                    r.apply(s,[{"op":"attack","weapon":"徒手","target":"goblin","stunning_strike":True}])
                self.assertEqual(s["party"]["hero"]["resources"]["气"]["remaining"],5-int(hit!=1))
                stunned=hit!=1 and save==1 and not immune
                self.assertEqual("震慑" in r.conditions.all_names(s["enemies"]["goblin"]),stunned)
                with self.assertRaises(ValueError):
                    r.apply(s,[{"op":"feature","name":"震慑拳","target":"goblin"}])
                if stunned:
                    from dm import player_catalog
                    def duration():
                        row=next(fx for fx in s["enemies"]["goblin"]["effects"] if fx["name"]=="震慑")
                        return player_catalog.effect_turn_limit(row,s["combat"])
                    self.assertEqual(duration(),"至武僧下一回合结束")
                    effect=next(e for e in s["enemies"]["goblin"]["effects"] if e["name"]=="震慑")
                    self.assertEqual((effect["source"],effect["caster_id"]),("震慑拳","hero"))
                    with patch("engine.checks.dice",side_effect=AssertionError("自动失败无需掷骰")):
                        for ability in ("str","dex"):
                            r.apply(s,[{"op":"check","actor":"goblin","ability":ability,"save":True,"dc":12}])
                            self.assertTrue(s["rolls"][-1]["automatic"])
                            self.assertEqual(s["rolls"][-1]["faces"],[])
                    with patch("engine.checks.dice",side_effect=[2,17,3]):
                        r.apply(s,[{"op":"attack","weapon":"徒手","target":"goblin"}])
                    attack,damage=s["rolls"][-2:]
                    self.assertEqual(attack["faces"],[2,17])
                    self.assertEqual(damage["faces"],[3])
                    r.apply(s,[{"op":"turn"},{"op":"turn"}])
                    self.assertIn("震慑",r.conditions.all_names(s["enemies"]["goblin"]))
                    self.assertEqual(duration(),"至武僧本回合结束")
                    r.apply(s,[{"op":"turn"}])
                    self.assertNotIn("震慑",r.conditions.all_names(s["enemies"]["goblin"]))

    def test_ki_rest_requires_half_hour_of_meditation_in_that_rest(self):
        from tests.test_build import raise_level
        for kind in ("short","long"):
            for minutes in (None,29,30):
                with self.subTest(kind=kind,minutes=minutes):
                    s=party("武僧")
                    raise_level(s)
                    s["party"]["hero"]["resources"]["气"]["remaining"]=0
                    op={"op":"rest","kind":kind}
                    if minutes is not None:op["meditation_minutes"]={"hero":minutes}
                    start=s["minutes"]
                    r.apply(s,[op])
                    self.assertEqual(s["party"]["hero"]["resources"]["气"]["remaining"],2 if minutes==30 else 0)
                    self.assertEqual(s["minutes"]-start,60 if kind=="short" else 480)

    def test_monk_weapon_attack_ability_and_damage_die_choice(self):
        from tests.test_build import raise_level
        for level,weapon,two,choice,expected in (
            (1,"长棍",True,None,8),(1,"长棍",True,True,4),(1,"长棍",False,None,6),
            (5,"匕首",False,None,6),(5,"匕首",False,False,4)):
            with self.subTest(level=level,weapon=weapon,two=two,choice=choice):
                s=party("武僧")
                for _ in range(level-1):raise_level(s)
                card=s["party"]["hero"]
                card["inventory"][weapon]=1
                r.build.equip_hands(card,{"main":weapon,"off":""})
                combat(s)
                s["combat"]["positions"].update(hero=0,goblin=5)
                op={"op":"attack","weapon":weapon,"target":"goblin","two_handed":two,"attack_ability":"dex"}
                if choice is not None:op["martial_die"]=choice
                with patch("engine.checks.dice",side_effect=lambda sides:18 if sides==20 else sides):
                    r.apply(s,[op])
                hit,damage=s["rolls"][-2:]
                self.assertEqual(hit["modifier"],r.mod(card,"dex")+r.proficiency(card))
                self.assertEqual(damage["faces"],[expected])

    def test_flurry_hit_and_miss_share_cost_and_require_attack_action(self):
        from tests.test_build import raise_level
        s=party("武僧")
        raise_level(s)
        combat(s)
        s["combat"]["positions"].update(hero=0,goblin=5)
        s["enemies"]["goblin"]["hp"]=50
        strike={"op":"attack","target":"goblin","weapon":"徒手"}
        flurry={**strike,"action":"flurry"}
        with self.assertRaisesRegex(ValueError,"攻击动作"):r.apply(s,[flurry])
        with patch("engine.checks.dice",return_value=1):r.apply(s,[strike])
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"攻击动作"):
            r.apply(s,[{"op":"move","feet":1},flurry])
        self.assertEqual(s,before)
        with patch("engine.checks.dice",side_effect=[18,3]):r.apply(s,[flurry])
        hp=s["enemies"]["goblin"]["hp"]
        self.assertLess(hp,50)
        with patch("engine.checks.dice",return_value=1):r.apply(s,[flurry])
        self.assertEqual(s["enemies"]["goblin"]["hp"],hp)
        self.assertEqual(s["party"]["hero"]["resources"]["气"]["remaining"],1)
        self.assertEqual(s["combat"]["budgets"]["hero"]["bonus"],0)
        with self.assertRaises(ValueError):r.apply(s,[flurry])

    def test_ki_empowered_strikes_and_martial_arts_equipment(self):
        from tests.test_build import raise_level
        for level,weapon in ((5,""),(6,""),(6,"巨剑")):
            with self.subTest(level=level,weapon=weapon):
                s=party("武僧")
                for _ in range(level-1):raise_level(s)
                card=s["party"]["hero"]
                if weapon:card["inventory"][weapon]=1
                r.build.equip_hands(card,{"main":weapon,"off":""})
                r.apply(s,[{"op":"spawn","id":"wolf","monster":"狼人"}])
                with patch("engine.checks.dice",side_effect=[20,1]):
                    r.apply(s,[{"op":"start_combat","actors":["hero","wolf"],"positions":{"hero":0,"wolf":5}}])
                hp=s["enemies"]["wolf"]["hp"]
                card=s["party"]["hero"]
                expected=(1+r.mod(card,"str") if weapon else 4+max(r.mod(card,"str"),r.mod(card,"dex"))) if level>=6 else 0
                with patch("engine.checks.dice",side_effect=lambda sides:18 if sides==20 else min(4,sides)):
                    r.apply(s,[{"op":"attack","target":"wolf","weapon":"徒手"}])
                self.assertEqual(hp-s["enemies"]["wolf"]["hp"],max(0,expected))
                if weapon:
                    with self.assertRaisesRegex(ValueError,"附赠攻击"):
                        r.apply(s,[{"op":"attack","action":"bonus","bonus_source":"武艺","target":"wolf","weapon":"徒手"}])

    def test_basic_ki_answers_follow_monk_level_and_current_pool(self):
        from dm import feature_rules
        from tests.test_build import raise_level
        s=party("武僧")
        query="我会哪些基础气招式？"
        self.assertIn("武僧 2 级",feature_rules.sheet_answer(query,s)[0])
        raise_level(s)
        card=s["party"]["hero"]
        card["resources"]["气"]["remaining"]=0
        answer,refs=feature_rules.sheet_answer(query,s)
        self.assertIn("剩余 0 点气",answer)
        from dm import player_catalog
        panel=player_catalog.view(card)["ki_view"]
        self.assertEqual((panel["remaining"],panel["max"]),(0,2))
        self.assertIn(panel["recovery"],feature_rules.sheet_answer("我的气怎么恢复？",s)[0])
        self.assertIn(f"DC 为 {panel['dc']}",feature_rules.sheet_answer("我的气豁免DC是多少？",s)[0])
        self.assertIn(f"DC 为 {panel['dc']}",feature_rules.sheet_answer("我的气豁免 DC 是多少？",s)[0])
        self.assertEqual(panel["dc"],8+r.proficiency(card)+r.mod(card,"wis"))
        self.assertEqual(len(refs),4)
        for name in feature_rules.KI_TECHNIQUES:
            ref=feature_rules.sources(card,name)[0]
            self.assertIn(name,answer)
            self.assertTrue(any(r["id"]==ref["id"] and r["quote"] in ref["text"] for r in refs))
        self.assertIn("武僧 2 级",feature_rules.sheet_answer("同伴还剩多少点气？",s)[0])
        self.assertIsNone(feature_rules.sheet_answer("我还剩多少气，然后用坚强防御",s))

    def test_patient_defense_uses_one_ki_and_bonus_action(self):
        from tests.test_build import raise_level
        op={"op":"feature","name":"坚强防御"}
        for level in (1,2):
            s=party("武僧")
            if level==2:raise_level(s)
            combat(s)
            for action in ("bonus","reaction"):
                with self.assertRaises(ValueError):
                    r.apply(s,[{"op":"use","name":"回避","action":action}])
            before=deepcopy(s)
            if level==1:
                with self.assertRaises(ValueError):r.apply(s,[op])
                self.assertEqual(s,before)
                continue
            r.apply(s,[op])
            card=s["party"]["hero"]
            self.assertTrue(card["dodging"])
            self.assertEqual(card["resources"]["气"]["remaining"],1)
            budget=s["combat"]["budgets"]["hero"]
            self.assertEqual((budget["action"],budget["bonus"]),(1,0))
            before=deepcopy(s)
            with self.assertRaises(ValueError):r.apply(s,[op])
            self.assertEqual(s,before)
            r.apply(s,[{"op":"turn"},{"op":"turn"}])
            self.assertFalse(s["party"]["hero"].get("dodging"))
            r.apply(s,[op,{"op":"turn"},{"op":"turn"}])
            before=deepcopy(s)
            with self.assertRaisesRegex(ValueError,"1点气"):r.apply(s,[op])
            self.assertEqual(s,before)

    def test_slow_fall_quote_uses_monk_levels_and_current_reaction(self):
        s=party("武僧")
        card=s["party"]["hero"]
        card.update(level=7,class_levels={"武僧":4,"战士":3})
        combat(s)
        for available in (1,0):
            s["combat"]["budgets"]["hero"]["reaction"]=available
            before=deepcopy(s)
            reply=mobility_chat.checkpoint("如果我坠落35尺会受到多少伤害？",s,{},[])
            self.assertIn("减少 20 点",reply["fixed_reply"])
            self.assertEqual("无法使用这次反应" in reply["fixed_reply"],not available)
            self.assertIn("phb:r78-1676",[ref["id"] for ref in reply["evidence"]])
            self.assertEqual(s,before)
        s["party"]["hero"]["class_levels"]["武僧"]=3
        self.assertNotIn("轻身坠",mobility_chat.checkpoint("我坠落35尺会受到多少伤害？",s,{},[])["fixed_reply"])

    def test_breath_limits_use_selected_characters_constitution(self):
        state=party()
        world={"location":PLACE}
        for who,question,score,duration,rounds in (
            ("hero","我能憋气多久？",14,"3 分钟",2),
            ("hero","我最多可以屏息几分钟？",10,"1 分钟",1),
            ("companion","同伴能闭气多久？",6,"30 秒",1)):
            state["party"][who]["abilities"]["con"]=score
            before=deepcopy(state)
            result=mobility_chat.checkpoint(question,state,world,[])
            self.assertIn(f"闭气 {duration}",result["fixed_reply"])
            self.assertIn(f"坚持 {rounds} 轮",result["fixed_reply"])
            self.assertEqual(result["evidence"][0]["id"],"phb:r183-817")
            self.assertEqual(before,state)
        self.assertIsNone(mobility_chat.checkpoint("我闭气潜入水里",state,world,[]))

    def test_campaign_boots_require_wear_and_attunement_and_still_spend_movement(self):
        state=party("战士")
        card=state["party"]["hero"]
        card["abilities"]["str"]=10
        name="跑跳之靴"
        card["inventory"][name]=1
        hit=library.read(r.mobility.STRIDING_BOOTS)
        op={"op":"wear_magic","item":name,"source":hit["id"]}
        r.apply(state,[op],[hit])
        self.assertEqual(r.mobility.limits(state,"hero","long",True),10)
        r.apply(state,[{**op,"op":"attune"}],[hit])
        self.assertEqual(r.effects.speed(state["party"]["hero"]),30)
        from dm.player_catalog import view
        def armor_speed():
            sheet=view(state["party"]["hero"])
            gear=sheet["equipment_view"]
            armor=next(row for row in gear["items"] if row["name"]=="链甲")
            return sheet["effective_speed"],gear["speed"],armor["properties"]
        sheet_speed,gear_speed,note=armor_speed()
        self.assertEqual((sheet_speed,gear_speed),(30,30))
        self.assertIn("速度不受重甲影响",note)
        self.assertEqual(r.mobility.limits(state,"hero","long",True),30)
        self.assertIn(hit["id"],r.mobility.references(state,"hero"))
        self.assertIn("跳跑之靴",r.mobility.description(state,"hero"))
        with self.assertRaisesRegex(ValueError,"移动"):jump(state,21,runup=10)
        jump(state,20,runup=10)
        r.apply(state,[{**op,"worn":False}],[hit])
        self.assertEqual(r.mobility.limits(state,"hero","long",True),10)
        sheet_speed,gear_speed,note=armor_speed()
        self.assertEqual((sheet_speed,gear_speed),(20,20))
        self.assertIn("降低 10 尺",note)

    def test_supreme_sneak_counts_distance_even_when_reversing_direction(self):
        from tests.test_progressions import career
        for level,steps,expected in ((8,[15],0),(9,[10,-5],1),(9,[10,-6],0)):
            state=career("游荡者","盗贼",level)
            combat(state)
            ops=[{"op":"move","feet":feet} for feet in steps]
            ops.append({"op":"check","ability":"dex","skill":"隐匿","dc":15})
            r.apply(state,ops)
            self.assertEqual(state["rolls"][-1]["advantage"],expected)
            if expected:
                with self.assertRaisesRegex(ValueError,"极效潜行"):
                    r.apply(state,[{"op":"move","feet":1}])

    def test_second_story_work_changes_climbing_and_running_long_jump(self):
        from tests.test_progressions import career
        for path,level,eligible in (("盗贼",2,False),("盗贼",3,True),("刺客",3,False)):
            state=career("游荡者",path,level)
            card=state["party"]["hero"]
            strength=card["abilities"]["str"]
            self.assertEqual(r.mobility.limits(state,"hero","long",True),strength+(r.mod(card,"dex") if eligible else 0))
            self.assertEqual(r.mobility.limits(state,"hero","long",False),strength//2)
            self.assertEqual(r.mobility.limits(state,"hero","high",True),3+r.mod(card,"str"))
            self.assertEqual("phb:r97-513" in r.mobility.references(state,"hero"),eligible)
            self.assertEqual("梁上君子" in r.mobility.description(state,"hero"),eligible)
            combat(state)
            for difficult in (False,True):
                before=r.turn_budget(state,"hero")["feet"]
                r.apply(state,[{"op":"move","mode":"climb","feet":5,"difficult":difficult}])
                self.assertEqual(before-r.turn_budget(state,"hero")["feet"],5*(1+int(not eligible)+int(difficult)))

    def test_spell_changes_distance_and_speed_then_expires_at_separate_times(self):
        s=party();c=s["party"]["hero"];c.update(concentration="侦测魔法",concentration_until=100)
        a=r.mobility.limits(s,"hero","long",True)
        cast(s,JUMP);cast(s,STRIDE)
        self.assertEqual(r.mobility.limits(s,"hero","long",True),a*3)
        self.assertEqual(r.effects.speed(s["party"]["hero"]),40)
        self.assertEqual(s["party"]["hero"]["slots"],[0])
        r.clock(s,.9)
        self.assertEqual(r.mobility.limits(s,"hero","long",True),a)
        self.assertEqual(r.effects.speed(s["party"]["hero"]),40)
        r.clock(s,59.1)
        self.assertEqual(r.effects.speed(s["party"]["hero"]),30)
        self.assertEqual(s["party"]["hero"]["concentration"],"侦测魔法")

    def test_upcast_distinct_touch_targets_and_atomic_failures(self):
        s=party()
        for level in (2,3):
            s["party"]["hero"]["xp"]=library.xp_thresholds()[level-1]
            r.apply(s,[{"op":"level"}])
        r.apply(s,[{"op":"rest","kind":"long"}])
        before=s["party"]["hero"]["slots"][1]
        for name,opts in [(JUMP,{"targets":["hero","companion"]}),(STRIDE,{"targets":["hero","hero"]}),
                          (STRIDE,{"targets":[]}),(STRIDE,{"targets":["companion"],"cover":"total"}),
                          (STRIDE,{"target":"hero","targets":["hero","companion"]}),(JUMP,{"ritual":True})]:
            original=deepcopy(s)
            with self.subTest(name=name,opts=opts),self.assertRaises(ValueError):cast(s,name,rank=2,**opts)
            self.assertEqual(s,original)
        cast(s,STRIDE,rank=2,targets=["hero","companion"])
        self.assertEqual([r.effects.speed(c) for c in s["party"].values()],[40,40])
        self.assertEqual(s["party"]["hero"]["slots"][1],before-1)

    def test_touch_needs_known_positions_and_present_creature(self):
        for change in ("far","separated","unknown","barrier","dead"):
            s=party();target=s["party"]["companion"]
            if change=="far":s["scene_positions"][PLACE]["companion"]=6
            elif change=="separated":target.update(travel_separated=True,travel_location="村庄")
            elif change=="unknown":del s["scene_positions"][PLACE]["hero"]
            elif change=="dead":target["status"]="dead"
            else:s["arcane_paths"]={PLACE+"/hero":{"companion":{"origin":0,"point":5,"path":{"barriers":[{"inches":1}]}}}}
            before=deepcopy(s)
            with self.subTest(change=change),self.assertRaises(ValueError):cast(s,JUMP,target="companion")
            self.assertEqual(s,before)

    def test_same_spell_refreshes_without_stacking_and_haste_doubles_added_speed(self):
        s=party();cast(s,STRIDE);r.clock(s,20);cast(s,STRIDE)
        card=s["party"]["hero"]
        self.assertEqual(r.effects.speed(card),40)
        card["effects"].append({"name":"加速术","source":"加速术","until":100})
        self.assertEqual(r.effects.speed(card),80)
        r.clock(s,40);self.assertEqual(r.effects.speed(card),80)
        r.clock(s,20);self.assertEqual(r.effects.speed(card),60)

    def test_running_standing_reach_and_zero_minimum(self):
        s=party();c=s["party"]["hero"];c["abilities"]["str"]=9
        c["physique"]={"height_in":64}
        self.assertEqual([r.mobility.limits(s,"hero",k,b) for k in ("long","high") for b in (True,False)],[9,4,2,1])
        self.assertIn("10 尺处",r.mobility.description(s,"hero"))
        cast(s,JUMP)
        self.assertEqual([r.mobility.limits(s,"hero",k,False) for k in ("long","high")],[12,3])
        s["party"]["hero"]["abilities"]["str"]=2
        self.assertEqual(r.mobility.limits(s,"hero","high",True),0)
        with self.assertRaises(ValueError):jump(s,1,kind="high",runup=10)

    def test_real_movement_spends_runup_and_landing_distance(self):
        s=party();cast(s,JUMP)
        with self.assertRaisesRegex(ValueError,"移动"):jump(s,25,runup=10)
        jump(s,18,runup=10)
        self.assertEqual(s["scene_positions"][PLACE]["hero"],28)
        jump(s,1,kind="high");self.assertEqual(s["scene_positions"][PLACE]["hero"],28)
        jump(s,3,direction=-1);self.assertEqual(s["scene_positions"][PLACE]["hero"],25)
        self.assertEqual(s["minutes"],.4)

    def test_actual_approach_reused_once_and_only_in_same_direction(self):
        s=party();combat(s)
        r.apply(s,[{"op":"move","feet":10}]);b=s["combat"]["budgets"]["hero"]
        self.assertEqual(b["feet"],20)
        before=deepcopy(s)
        reply=mobility_chat.checkpoint("我现在能跳多远？",s,{"location":PLACE},[])["fixed_reply"]
        self.assertIn("本回合剩余移动力 20 尺",reply)
        self.assertIn("沿刚才的助跑方向直接起跳",reply)
        self.assertEqual(s,before)
        with self.assertRaises(ValueError):jump(s,8,prior_run=True,direction=-1)
        jump(s,8,prior_run=True)
        self.assertEqual(s["combat"]["budgets"]["hero"]["feet"],12)
        self.assertNotIn("沿刚才的助跑方向直接起跳",r.mobility.description(s,"hero"))
        self.assertIn("重新助跑，按剩余移动力最多跳远 2 尺",r.mobility.description(s,"hero"))
        with self.assertRaises(ValueError):jump(s,8,prior_run=True)
        self.assertEqual(s["party"]["hero"]["last_jump"]["runup"],10)

    def test_chat_reuses_actual_backward_approach_once(self):
        state=party()
        combat(state)
        r.apply(state,[{"op":"move","feet":-10}])
        text="我沿刚才的方向直接起跳，跳远八尺。"
        result=mobility_chat.checkpoint(text,state,{"location":PLACE},[])
        self.assertEqual(result["plan"]["ops"][0]["direction"],-1)
        self.assertEqual(r.turn_budget(state,"hero")["feet"],12)
        before=deepcopy(state)
        retry=mobility_chat.checkpoint(text,state,{"location":PLACE},[])
        self.assertIn("没有紧接",retry["fixed_reply"])
        self.assertEqual(state,before)

    def test_dash_and_end_of_speed_effect_adjust_remaining_movement(self):
        s=party();cast(s,STRIDE);combat(s)
        r.apply(s,[{"op":"use","name":"疾走"},{"op":"move","feet":12}])
        self.assertEqual(s["combat"]["budgets"]["hero"]["feet"],68)
        r.effects.remove(s,"hero",lambda e:e["name"]==STRIDE)
        self.assertEqual(s["combat"]["budgets"]["hero"]["feet"],48)
        jump(s,4,kind="long");self.assertEqual(s["combat"]["budgets"]["hero"]["feet"],44)

    def test_athlete_and_champion_have_distinct_requirements(self):
        s=party();card=s["party"]["hero"]
        card["abilities"]["str"]=16;card["feats"].append("运动员")
        card.update(level=7,subclasses={"战士":"勇士"},class_levels={"战士":6,"法师":1})
        self.assertEqual(r.mobility.limits(s,"hero","long",True),16)
        card["class_levels"]["战士"]=7
        self.assertEqual(r.mobility.limits(s,"hero","long",True),19)
        self.assertEqual(r.mobility.limits(s,"hero","long",False),8)
        self.assertEqual(knowledge_domain.check_bonus(card,"con",None,None,False),2)
        self.assertEqual(knowledge_domain.check_bonus(card,"wis",None,None,False),0)
        jump(s,18,runup=5)
        self.assertEqual(s["scene_positions"][PLACE]["hero"],23)

    def test_athlete_climbs_without_surcharge_but_still_pays_for_terrain(self):
        for athlete in (False,True):
            state=party("战士")
            if athlete:state["party"]["hero"]["feats"].append("运动员")
            combat(state)
            for difficult in (False,True):
                budget=r.turn_budget(state,"hero")["feet"]
                r.apply(state,[{"op":"move","mode":"climb","feet":5,"difficult":difficult}])
                self.assertEqual(budget-r.turn_budget(state,"hero")["feet"],5*(1+int(not athlete)+int(difficult)))

    def test_obstacle_fails_at_its_witnessed_position(self):
        s=party();line="起跳处前方三尺有道一尺高的树篱。"
        row={"at":3,"height":1,"check":True,"witness":line}
        with self.assertRaisesRegex(ValueError,"见闻"):jump(s,8,runup=10,obstacle=row)
        with patch("engine.checks.dice",return_value=1):
            out=jump(s,8,runup=10,obstacle=row,context={"jump_observations":[{"text":line}]})
        self.assertEqual(s["scene_positions"][PLACE]["hero"],13)
        self.assertFalse(s["party"]["hero"]["last_jump"]["success"])
        self.assertIn("撞上","".join(out))

    def test_difficult_landing_and_exceptional_high_jump_use_distinct_checks(self):
        s=party();land="前方的碎石坡是困难地形。";rim="面前的木台上沿足够结实，高四尺。"
        ctx={"jump_observations":[{"text":land},{"text":rim}]}
        with patch("engine.checks.dice",return_value=1):
            jump(s,3,landing={"difficult":True,"witness":land},context=ctx)
        self.assertIn("倒地",r.conditions.all_names(s["party"]["hero"]))
        s=party()
        with patch("engine.checks.dice",return_value=1):
            jump(s,4,kind="high",runup=10,exceptional={"dc":12,"reason":"瞄准木台上沿","witness":rim},context=ctx)
        self.assertEqual(s["party"]["hero"]["last_jump"]["feet"],2)
        self.assertEqual(s["scene_positions"][PLACE]["hero"],10)
        self.assertFalse(s["party"]["hero"]["last_jump"]["success"])
        with patch("engine.checks.dice",return_value=20):
            jump(s,4,kind="high",runup=10,exceptional={"dc":12,"reason":"瞄准木台上沿","witness":rim},context=ctx)
        self.assertTrue(s["party"]["hero"]["last_jump"]["success"])

    def test_step_of_wind_spends_real_ki_in_combat_and_on_quiet_road(self):
        for battle in (True,False):
            s=party("武僧")
            s["party"]["hero"]["xp"]=library.xp_thresholds()[1]
            r.apply(s,[{"op":"level"}])
            if battle:combat(s)
            before=s["party"]["hero"]["resources"]["气"]["remaining"]
            base=r.mobility.limits(s,"hero","long",True)
            op=mobility_chat.parse(f"我使用飞檐走壁疾走，先助跑十尺，再跳远{base+1}尺",s)
            self.assertEqual(op["wind"],"dash")
            r.apply(s,[op])
            self.assertEqual(s["party"]["hero"]["resources"]["气"]["remaining"],before-1)
            if battle:
                self.assertEqual(s["combat"]["budgets"]["hero"]["bonus"],0)
                with self.assertRaises(ValueError):r.apply(s,[{"op":"step_wind","mode":"disengage"}])
            else:self.assertEqual(r.mobility.limits(s,"hero","long",True),base)

    def test_saved_chat_evidence_time_and_idempotent_retry(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{"AIDM_SAVE":folder+"/game.sqlite3","AIDM_RULE_CACHE":folder+"/cache.sqlite3"}):
            campaign.init();s=party()
            with campaign.connection() as db:
                _,world=campaign.game(db);world["location"]=PLACE
                db.execute("update game set state=?,world=?",(campaign.dump(s),campaign.dump(world)))
            for prompt,ref in [("我能跳多高？",r.mobility.JUMPING),("我给自己施放跳跃术。",r.mobility.REF[JUMP]),
                               ("我先助跑十尺，再跳远十八尺。",r.mobility.JUMPING)]:
                ident=str(uuid4());msg=campaign.run(ident,prompt)["messages"][-1]
                self.assertEqual(msg["stats"]["calls"],0)
                evidence={v["id"]:v["quote"] for v in msg["evidence"]}
                self.assertIn(ref,evidence)
                if "多高" in prompt:self.assertIn("High Jump",evidence[ref])
                self.assertEqual(campaign.run(ident,prompt)["messages"][-1]["text"],msg["text"])
            with campaign.connection() as db:s,_=campaign.game(db)
            self.assertEqual(s["scene_positions"][PLACE]["hero"],28)
            self.assertEqual(s["party"]["hero"]["slots"],[1])
            self.assertEqual(s["minutes"],.2)

    def test_companion_can_answer_without_an_invented_measured_second_jump(self):
        s=party();s["party"]["companion"]["name"]="云雀"
        ops=[{"op":"jump","actor":"hero","feet":3}]
        draft={"observations":"你落地后，云雀抱着手臂看完全程。她后退几步，助跑、起跳——只跳了不到十尺。"}
        with self.assertRaisesRegex(ValueError,"跳跃回执|跳跃的人物"):r.mobility.verify_scene(draft,s,ops)
        with self.assertRaises(ValueError):r.mobility.verify_scene({"observations":"云雀抱着胳膊看了两秒，嘴角一挑，也退开几步助跑，跳过来落在他旁边。"},s,ops)
        r.mobility.verify_scene(draft,s,ops+[{"op":"jump","actor":"companion","feet":4}])
        r.mobility.verify_scene({"observations":"云雀笑着对你说：“我要是也能跳远十尺就好了！”随后她向你招了招手。"},s,ops)

    def test_safe_gesture_preserves_the_open_scene_after_local_movement(self):
        s=party();s["party"]["companion"]["name"]="云雀"
        world={"location":PLACE}
        ck=mobility_chat.checkpoint("我想和云雀玩个默契游戏。我先助跑十尺，再跳远八尺，落地后回头向云雀招手，看看她如何回应。",s,world,[])
        self.assertTrue(ck["plan"]["intrinsic_time_only"]);self.assertNotIn("road_scene",ck["plan"])
        self.assertEqual(s["scene_positions"][PLACE]["hero"],18)
        ctx={"当前地点":PLACE,"输入":"我跳远三尺，向云雀点头。","权威角色与战局":{"minutes":0}}
        with patch("dm.deepseek.ask",return_value={"gesture":"挑眉","line":"好，轮到我出题了。"}):
            reply=mobility_chat.gesture_scene(ctx,ck["plan"],ck["outcomes"],s)
            self.assertIn("云雀挑了挑眉",reply["observations"]);self.assertIn("轮到我出题",reply["memories"][0]["text"])
            self.assertEqual(reply["minutes"],.1);self.assertEqual(s["scene_positions"][PLACE]["companion"],5)
            s["party"]["hero"]["languages"]=[]
            silent=mobility_chat.gesture_scene(ctx,ck["plan"],ck["outcomes"],s)
            self.assertNotIn("轮到我出题",silent["observations"])
        self.assertIsNone(mobility_chat.jump_and_gesture("我跳远三尺，然后把同伴推下水。",s))
        self.assertIsNone(mobility_chat.jump_and_gesture("如果他拔剑，我跳远三尺，向同伴点头。",s))
