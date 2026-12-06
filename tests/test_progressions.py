import unittest
from copy import deepcopy
from unittest.mock import patch

from tools import audit_progressions as audit
from books import library
from engine import rules


def career(job,sub,to):
    s=rules.initial();admission=rules.SUBCLASS[job][0]
    for n in range(1,to+1):
        if n==1:op={"op":"create","name":"核查者","race":"人类","class":job,"background":"士兵"}
        else:
            c=s["party"]["hero"];c["xp"]=library.xp_thresholds()[n-1]
            op={"op":"level","asi":sorted(c["abilities"],key=c["abilities"].get)[:2]}
        if n==admission:op["subclass"]=sub
        rules.apply(s,[op])
    return s


class ProgressionTests(unittest.TestCase):
    def test_dragon_wings_use_bonus_action_and_current_speed(self):
        from dm import campaign
        state=career("术士","龙族血脉",14)
        hero=state["party"]["hero"]
        op={"op":"feature","name":"龙翼","mode":"extend"}
        hero["armor"]="皮甲"
        with self.assertRaisesRegex(ValueError,"护甲"):rules.apply(state,[op])
        state["party"]["hero"]["armor"]=""
        rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}])
        state["combat"].update(order=["hero","g"],index=0)
        rules.apply(state,[op])
        self.assertEqual(state["combat"]["budgets"]["hero"]["bonus"],0)
        hero=state["party"]["hero"]
        hero["effects"].append({"name":"冷冻射线","until":state["minutes"]+1})
        wings=campaign.public_party(state)["hero"]["dragon_wings"]
        self.assertEqual((wings["extended"],wings["speed"]),(True,20))
        dismiss={**op,"mode":"dismiss"}
        with self.assertRaisesRegex(ValueError,"行动已用"):rules.apply(state,[dismiss])
        rules.apply(state,[{"op":"turn"},{"op":"turn"},dismiss])
        self.assertFalse(campaign.public_party(state)["hero"]["dragon_wings"]["extended"])

    def test_evoker_sculpts_fireball_before_individual_saves(self):
        state=career("法师","塑能学派",10)
        hero=state["party"]["hero"]
        hero["abilities"]["int"]=18
        for book in (hero,hero["spellbooks"]["法师"]):
            for field in ("spells","prepared"):
                if "火球术" not in book[field]:book[field].append("火球术")
        keys=["first","second","third"]
        rules.apply(state,[{"op":"spawn","id":k,"monster":"地精"} for k in keys])
        state["scene_location"]="空地"
        state["scene_positions"]={"空地":{"hero":0,**dict.fromkeys(keys,60)}}
        for k in keys:rules.actor(state,k).update(hp=80,max_hp=80,location="空地")
        op={"op":"cast","spell":"火球术","targets":keys,"sculpt_targets":["first"]}
        rules.actor(state,"first")["conditions"].append("隐形")
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,"看见"):rules.apply(state,[op])
        self.assertEqual(state,before)
        rules.actor(state,"first")["conditions"].clear()
        for k,n in zip(keys,("灰耳","红鼻","黑牙")):rules.actor(state,k)["name"]=n
        request="我以灰耳、红鼻、黑牙为中心施放火球术。我用法术塑形只保护灰耳。"
        with patch("engine.checks.dice",side_effect=[2]*8+[20,1]):
            out=rules.apply(state,[{"op":"cast","spell":"火球术","target":"first"}],user_request=request)
        self.assertEqual([rules.actor(state,k)["hp"] for k in keys],[80,70,60])
        self.assertTrue(any("自动通过火球术" in line for line in out))
        state["scene_positions"]["空地"].update(first=[0,0,150],second=[0,0,170],third=[0,0,171])
        cast={"op":"cast","spell":"火球术","point":[0,0,151],"target":"third"}
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,"爆心"):rules.apply(state,[cast])
        self.assertEqual(state,before)
        with patch("engine.checks.dice",side_effect=[2]*8+[20,1]):
            rules.apply(state,[{**cast,"point":[0,0,150]}])
        self.assertEqual([rules.actor(state,k)["hp"] for k in keys],[70,50,60])

    def test_evoker_reserves_intelligence_for_the_requested_ray(self):
        state=career("法师","塑能学派",10)
        hero=state["party"]["hero"]
        hero["abilities"]["int"]=18
        for book in (hero,hero["spellbooks"]["法师"]):
            for field in ("spells","prepared"):
                if "灼热射线" not in book[field]:book[field].append("灼热射线")
        rules.apply(state,[{"op":"spawn","id":"guard","monster":"地精"}])
        state["enemies"]["guard"].update(hp=100,max_hp=100)
        cast={"op":"cast","spell":"灼热射线","target":"guard","evocation_ray":1}
        for second,expected in ((15,[4,8,4]),(1,[4,4])):
            scene=deepcopy(state)
            attacks=iter([15,second,15])
            with patch("engine.checks.dice",side_effect=lambda n:next(attacks) if n==20 else 2):
                rules.apply(scene,[cast],user_request="把强效塑能留给第二束灼热射线。")
            damage=[row for row in scene["rolls"] if row["faces"]==[2,2]]
            self.assertEqual([row["total"] for row in damage],expected)
            self.assertEqual(scene["enemies"]["guard"]["hp"],100-sum(expected))

    def test_elemental_affinity_rays_and_timed_resistance(self):
        state=career("术士","龙族血脉",6)
        c=state["party"]["hero"]
        c["choices"]["巨龙先祖"]=["红龙"]
        c["abilities"]["cha"]=18
        for book in (c,c["spellbooks"]["术士"]):
            book["spells"].append("灼热射线")
            book["prepared"].append("灼热射线")
        rules.apply(state,[{"op":"spawn","id":"guard","monster":"地精"}])
        state["enemies"]["guard"].update(hp=100,max_hp=100)
        cast={"op":"cast","spell":"灼热射线","target":"guard"}
        for second,expected in ((15,[4,8,4]),(1,[4,4])):
            scene=deepcopy(state)
            attacks=iter([15,second,15])
            with patch("engine.checks.dice",side_effect=lambda n:next(attacks) if n==20 else 2):
                rules.apply(scene,[cast],user_request="施放灼热射线，把元素亲和留给第二束。")
            self.assertEqual([row["total"] for row in scene["rolls"] if row["text"].startswith("灼热射线") and row["faces"]==[2,2]],expected)
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,"序号"):
            rules.apply(state,[cast],user_request="施放灼热射线，把元素亲和留给第四束。")
        self.assertEqual(state,before)
        with patch("engine.checks.dice",side_effect=lambda n:15 if n==20 else 2):
            rules.apply(state,[{"op":"cast","spell":"灼热射线","target":"guard","affinity_resistance":True}])
        self.assertEqual(state["enemies"]["guard"]["hp"],84)
        c=state["party"]["hero"]
        self.assertEqual(c["resources"]["术法点"]["remaining"],5)
        from dm import campaign
        c["resistances"]=["毒素"]
        rules.clock(state,12.5)
        sheet=campaign.public_party(state)["hero"]
        self.assertEqual(sheet["resistances"],["毒素","火焰"])
        self.assertEqual(sheet["affinity_resistance"],{"element":"火焰","remaining_minutes":47.5,"source":"phb:r103-0"})
        self.assertEqual(c["resistances"],["毒素"])
        self.assertEqual(rules.mitigated_damage(state,c,10,[],None,"火焰"),5)
        self.assertEqual(rules.mitigated_damage(state,c,10,[],None,"闪电"),10)
        rules.clock(state,47.5)
        sheet=campaign.public_party(state)["hero"]
        self.assertNotIn("affinity_resistance",sheet)
        self.assertEqual(sheet["resistances"],["毒素"])
        self.assertEqual(rules.mitigated_damage(state,c,10,[],None,"火焰"),10)

    def test_personal_dragon_ancestor_uses_the_sorcerer_choice_and_book_row(self):
        from dm import campaign
        for ancestor,damage in rules.build.DRAGONS.items():
            with self.subTest(ancestor=ancestor):
                state=rules.initial()
                rules.apply(state,[{"op":"create","name":"照影","class":"术士","subclass":"龙族血脉",
                                    "race":"龙裔","ancestry":"绿龙","background":"士兵","choices":{"巨龙先祖":[ancestor]}}])
                receipt=campaign.dragon_ancestor_reply("我的巨龙先祖是什么，对应什么伤害？",state,{})
                self.assertIn(f"是{ancestor}，对应的伤害类型是{damage}",receipt["fixed_reply"])
                proof=receipt["evidence"][0]
                self.assertEqual(proof["quote"].split()[-1],damage)
                self.assertIn(proof["quote"],library.read(proof["id"])["text"])
        self.assertIn("没有对应",campaign.dragon_ancestor_reply("队友的巨龙先祖是哪种龙？",state,{})["fixed_reply"])

    def test_dragon_ancestor_language_and_diplomacy(self):
        from tests.test_social import action
        state=career("术士","龙族血脉",1)
        card=state["party"]["hero"]
        self.assertIn("龙语",card["languages"])
        card["languages"].remove("龙语")
        for _ in range(2):rules.build.init_card(card)
        self.assertEqual(card["languages"].count("龙语"),1)
        state["scene_location"]="旧桥"
        target=deepcopy(card)
        target.update(name="守桥人",id="guard")
        state["enemies"]["guard"]=target
        for species,trained,expert,expected in (
            ("成年黑龙",True,False,4),("成年黑龙",True,True,4),
            ("成年黑龙",False,False,0),("地精",True,False,2)):
            with self.subTest(species=species,trained=trained,expert=expert):
                scene=deepcopy(state)
                scene["enemies"]["guard"]["species"]=species
                speaker=scene["party"]["hero"]
                speaker.update(skills=["游说"] if trained else [],expertise=["游说"] if expert else [])
                with patch("engine.checks.dice",return_value=10):
                    rules.apply(scene,[action(target="guard",roll=True)])
                self.assertEqual(scene["rolls"][-1]["total"],10+rules.mod(card,"cha")+expected)

    def test_draconic_resilience_counts_only_sorcerer_levels(self):
        from dm import campaign
        from tests.test_build import raise_level
        state=career("术士","龙族血脉",1)
        card=state["party"]["hero"]
        self.assertEqual(card["max_hp"],7+rules.mod(card,"con"))
        for job,gain in (("吟游诗人",5),("术士",5)):
            prior=state["party"]["hero"]["max_hp"]
            raise_level(state,job)
            card=state["party"]["hero"]
            self.assertEqual(card["max_hp"]-prior,gain+rules.mod(card,"con"))
        self.assertIn(("龙族体魄",13),rules.ac_components(card))
        self.assertEqual(card["ac"],13+rules.mod(card,"dex"))
        card["armor"]="皮甲"
        rules.recalc_ac(card)
        self.assertEqual(card["ac"],11+rules.mod(card,"dex"))
        receipt=campaign.draconic_resilience_reply("我的龙族体魄加了多少生命值？",state,{})
        self.assertIn("增加 2 点生命值上限",receipt["fixed_reply"])
        self.assertIn(receipt["evidence"][0]["quote"],library.read("phb:r102-1756")["text"])

    def test_flexible_slot_does_not_hide_a_spent_regular_slot(self):
        state=career("术士","龙族血脉",7)
        card=state["party"]["hero"]
        maximum=card["slot_max"][0]
        rules.build.spend_slot(card,1,{"rank":1})
        item="法力再生珍珠";sid="dmg:p138-s5:1"
        card["inventory"][item]=1;card["attuned"]=[item]
        rules.apply(state,[{"op":"feature","name":"灵活施法","rank":1,"mode":"create"}])
        self.assertEqual(state["party"]["hero"]["slots"][0],maximum)
        rules.apply(state,[{"op":"pearl_of_power","item":item,"source":sid,"rank":1}],[library.read(sid)])
        card=state["party"]["hero"]
        self.assertEqual(card["slots"][0],maximum+1)
        rules.build.spend_slot(card,1,{"rank":1})
        self.assertEqual(rules.build.flexible_slots(card,1),0)
        self.assertEqual(card["slots"][0],maximum)
        rules.apply(state,[{"op":"rest","kind":"long"}])
        self.assertNotIn("flexible_slots",state["party"]["hero"])

    def test_flexible_casting_slot_duration_and_high_rank_conversion(self):
        from tests.test_build import raise_level
        state=career("术士","龙族血脉",7)
        op={"op":"feature","name":"灵活施法","rank":5,"mode":"create"}
        rules.apply(state,[op])
        self.assertEqual(state["party"]["hero"]["slots"][4],1)
        raise_level(state,"术士")
        rules.apply(state,[{"op":"rest","kind":"short"}])
        self.assertEqual(state["party"]["hero"]["slots"][4],1)
        rules.apply(state,[{"op":"rest","kind":"long"}])
        self.assertEqual(state["party"]["hero"]["slots"],state["party"]["hero"]["slot_max"])
        state=career("术士","龙族血脉",11)
        state["party"]["hero"]["resources"]["术法点"]["remaining"]=0
        rules.apply(state,[{**op,"rank":6,"mode":"convert"}])
        self.assertEqual(state["party"]["hero"]["resources"]["术法点"]["remaining"],6)
        self.assertEqual(state["party"]["hero"]["slots"][5],0)
        with self.assertRaises(ValueError):rules.apply(state,[{**op,"rank":6}])

    def test_sorcerous_restoration_per_completed_short_rest(self):
        from tests.test_build import raise_level
        state=career("术士","龙族血脉",19)
        mixed=deepcopy(state)
        raise_level(mixed,"吟游诗人")
        mixed["party"]["hero"]["resources"]["术法点"]["remaining"]=0
        rules.apply(mixed,[{"op":"rest","kind":"short"}])
        self.assertEqual(mixed["party"]["hero"]["resources"]["术法点"]["remaining"],0)
        raise_level(state,"术士")
        for before,skip,after in ((0,False,4),(4,False,8),(18,False,20),(20,False,20),(5,True,5)):
            state["party"]["hero"]["resources"]["术法点"]["remaining"]=before
            minute=state["minutes"]
            rules.apply(state,[{"op":"rest","kind":"short","skip_sorcerous_restoration":["hero"] if skip else []}])
            self.assertEqual(state["party"]["hero"]["resources"]["术法点"]["remaining"],after)
            self.assertEqual(state["minutes"],minute+60)

    def test_eldritch_master_time_slots_and_long_rest(self):
        state=career("邪术师","邪魔",20)
        card=state["party"]["hero"]
        name="魔能掌控"
        card["resources"].pop(name)
        op={"op":"feature","name":name}
        with self.assertRaisesRegex(ValueError,"已满"):rules.apply(state,[op])
        card["slots"][-1]=card["pact"]["remaining"]=0
        before=state["minutes"]
        rules.apply(state,[op])
        card=state["party"]["hero"]
        self.assertEqual((state["minutes"]-before,card["slots"][-1],card["pact"]["remaining"]),(1,4,4))
        card["slots"][-1]=card["pact"]["remaining"]=1
        with self.assertRaisesRegex(ValueError,"不足"):rules.apply(state,[op])
        rules.apply(state,[{"op":"rest","kind":"short"}])
        self.assertEqual(state["party"]["hero"]["resources"][name]["remaining"],0)
        rules.apply(state,[{"op":"rest","kind":"long"}])
        self.assertEqual(state["party"]["hero"]["resources"][name]["remaining"],1)

    def test_pearl_survives_pact_rank_change_and_first_multiclass(self):
        from tests.test_build import raise_level
        for already_mixed,new_job,spent in ((False,"邪术师",False),(False,"吟游诗人",False),(True,"邪术师",False),(False,"邪术师",True),(True,"邪术师",True)):
            state=career("邪术师","邪魔",8)
            if already_mixed:raise_level(state,"吟游诗人")
            card=state["party"]["hero"]
            rules.build.spend_slot(card,1,{"pact":True})
            name="法力再生珍珠";sid="dmg:p138-s5:1"
            card["inventory"][name]=1;card["attuned"]=[name]
            rules.apply(state,[{"op":"pearl_of_power","item":name,"source":sid,"rank":4,"pact":True}],[library.read(sid)])
            if spent:rules.build.spend_slot(state["party"]["hero"],3,{"rank":3,"pact":True})
            raise_level(state,new_job)
            card=state["party"]["hero"]
            self.assertEqual(card["pact"]["remaining"],card["pact"]["max"]-1)
            if not spent:self.assertEqual(rules.build.spend_slot(card,3,{"rank":3,"pact":True}),3)
            with self.assertRaises(ValueError):rules.build.spend_slot(card,3,{"rank":3,"pact":True})
            rules.apply(state,[{"op":"rest","kind":"short"}])
            pool=state["party"]["hero"]["pact"]
            self.assertEqual(pool["remaining"],pool["max"])

    def test_multiclass_pearl_restores_and_spends_pact_slot(self):
        from tests.test_build import raise_level
        for level in (3,7):
            state=career("邪术师","邪魔",level)
            raise_level(state,"吟游诗人")
            card=state["party"]["hero"]
            pool=card["pact"]
            rank=pool["rank"]
            pool["remaining"]-=1
            before=pool["remaining"]
            slots=card["slots"][:]
            item="法力再生珍珠";sid="dmg:p138-s5:1"
            card["attuned"]=[item];card["inventory"][item]=1
            rules.apply(state,[{"op":"pearl_of_power","item":item,"rank":rank,"pact":True,"source":sid}],[library.read(sid)])
            card=state["party"]["hero"]
            restored=min(3,rank)
            self.assertEqual(rules.build.spend_slot(card,1,{"rank":restored,"pact":True}),restored)
            self.assertEqual(card["pact"]["remaining"],before)
            self.assertEqual(card["slots"],slots)
            rules.apply(state,[{"op":"rest","kind":"short"}])
            pool=state["party"]["hero"]["pact"]
            self.assertEqual(pool["remaining"],pool["max"])
            self.assertNotIn("pearl_slots",pool)

    def test_pearl_converts_one_spent_slot_and_waits_for_dawn(self):
        state=career("法师","防护学派",7)
        card=state["party"]["hero"]
        item="法力再生珍珠";sid="dmg:p138-s5:1"
        card["inventory"][item]=1
        card["attuned"]=[item]
        card["slots"][3]-=1
        from tests.test_mobility import combat
        combat(state)
        maximum=card["slot_max"][:]
        op={"op":"pearl_of_power","item":item,"source":sid,"rank":4}
        rules.apply(state,[op],[library.read(sid)])
        card=state["party"]["hero"]
        self.assertEqual(card["slots"][2:], [maximum[2]+1,0])
        self.assertEqual(rules.turn_budget(state,"hero")["action"],0)
        with self.assertRaisesRegex(ValueError,"黎明"):rules.apply(state,[op],[library.read(sid)])
        rules.apply(state,[{"op":"end_combat"}])
        card=state["party"]["hero"]
        state["minutes"]+=1440
        with self.assertRaisesRegex(ValueError,"已消耗"):rules.apply(state,[op],[library.read(sid)])
        card["slots"][0]-=1
        rules.apply(state,[{**op,"rank":1}],[library.read(sid)])
        self.assertEqual(state["party"]["hero"]["slots"][0],maximum[0])

    def test_attunement_accepts_feat_spellcasting_and_checks_alignment(self):
        from tests.test_rules import make
        state=rules.initial()
        make(state,"战士",race="变体人类",feat="魔法学徒",
             feat_choices={"spell_class":"法师","spells":["光亮术","火焰箭","魔法飞弹"]})
        card=state["party"]["hero"]
        self.assertTrue(card["gift_spells"])
        self.assertFalse(card["spells"])
        card["inventory"]["法力再生珍珠"]=1
        sid="dmg:p138-s5:1"
        rules.apply(state,[{"op":"attune","item":"法力再生珍珠","source":sid}],[library.read(sid)])
        self.assertIn("法力再生珍珠",state["party"]["hero"]["attuned"])
        thief=career("游荡者","盗贼",13)
        for item,sid,alignment in (("法力再生珍珠","dmg:p138-s5:1","中立善良"),
                ("纯善护符","dmg:p153-s3:1","绝对中立"),("至恶护符","dmg:p153-s5:1","守序善良")):
            card=thief["party"]["hero"]
            card["inventory"][item]=1
            card["alignment"]=alignment
            before=deepcopy(thief)
            with self.assertRaisesRegex(ValueError,"施法能力|阵营"):
                rules.apply(thief,[{"op":"attune","item":item,"source":sid}],[library.read(sid)])
            self.assertEqual(thief,before)

    def test_magic_device_preserves_alignment_and_bard_staff_eligibility(self):
        state=career("游荡者","盗贼",13)
        card=state["party"]["hero"]
        for name,sid in (("月刃","dmg:p159:1"),("黑刃","dmg:p158-s3:1")):
            card["inventory"][name]=1
            card["alignment"]="守序善良"
            before=deepcopy(state)
            with self.assertRaisesRegex(ValueError,"阵营"):
                rules.apply(state,[{"op":"attune","source":sid,"item":name}],[library.read(sid)])
            self.assertEqual(state,before)
        card["attuned"]=["月刃"]
        with self.assertRaisesRegex(ValueError,"死亡"):
            rules.apply(state,[{"op":"unattune","source":"dmg:p159:1","item":"月刃"}],[library.read("dmg:p159:1")])
        bard=career("吟游诗人","逸闻学院",3)
        bard["party"]["hero"]["inventory"]["魅惑法杖"]=1
        sid="dmg:p149-s1:1"
        rules.apply(bard,[{"op":"attune","source":sid,"item":"魅惑法杖"}],[library.read(sid)])
        self.assertIn("魅惑法杖",bard["party"]["hero"]["attuned"])

    def test_use_magic_device_uses_actual_subclass_and_attunement_slots(self):
        for level,path,allowed in ((12,"盗贼",False),(13,"刺客",False),(13,"盗贼",True)):
            state=career("游荡者",path,level)
            for item,sid in (("神圣复仇者","dmg:r133-0"),("矮人飞锤","dmg:r129-111")):
                state["party"]["hero"]["inventory"][item]=1
                op={"op":"attune","item":item,"source":sid}
                if allowed:
                    rules.apply(state,[op],[library.read(sid)])
                    self.assertIn(item,state["party"]["hero"]["attuned"])
                else:
                    before=deepcopy(state)
                    with self.assertRaises(ValueError):rules.apply(state,[op],[library.read(sid)])
                    self.assertEqual(state,before)
            if allowed:
                card=state["party"]["hero"]
                card["attuned"].append("测试饰品")
                card["inventory"]["矮人腰带"]=1
                with self.assertRaisesRegex(ValueError,"同调位"):
                    rules.apply(state,[{"op":"attune","item":"矮人腰带","source":"dmg:r121-361"}],[library.read("dmg:r121-361")])

    def test_elusive_requires_rogue_eighteen_and_conscious_defender(self):
        from tests.test_rules import make
        for level in (17,18):
            state=career("游荡者","盗贼",level)
            make(state,"战士","companion")
            card=state["party"]["hero"]
            for condition,penalty,expected in (
                    ("束缚",False,0),("束缚",True,-1),("震慑",False,1)):
                with self.subTest(level=level,condition=condition,penalty=penalty):
                    card["conditions"]=[condition]
                    rules.d20(state,[],"测试攻击",0,50,attack=True,actor_key="companion",
                              target_key="hero",disadvantage=penalty)
                    roll=state["rolls"][-1]
                    advantage=expected if level==18 else int(not penalty)
                    self.assertEqual(roll["advantage"],advantage)
                    self.assertEqual(len(roll["faces"]),1+int(bool(advantage)))
                    self.assertEqual("飘忽不定" in roll["text"],level==18 and condition!="震慑")

    def test_slippery_mind_class_level_and_legacy_sheet(self):
        from dm import campaign
        import json
        state=career("游荡者","盗贼",14)
        card=state["party"]["hero"]
        card["xp"]=library.xp_thresholds()[14]
        mixed=deepcopy(state)
        rules.apply(mixed,[{"op":"level","class":"战士"}])
        self.assertNotIn("wis",mixed["party"]["hero"]["saves"])
        rules.apply(state,[{"op":"level"}])
        card=state["party"]["hero"]
        self.assertIn("wis",card["saves"])
        card["saves"].remove("wis")
        card["saves"].append("con")
        reopened=json.loads(json.dumps(state))
        for _ in range(2):
            saves=campaign.public_party(reopened)["hero"]["saves"]
            self.assertEqual(saves.count("wis"),1)
            self.assertIn("con",saves)
        with patch("engine.checks.dice",return_value=7):
            rules.apply(reopened,[{"op":"check","save":True,"ability":"wis","dc":15}])
        self.assertEqual(reopened["rolls"][-1]["total"],7+rules.mod(card,"wis")+rules.proficiency(card))

    def test_reliable_talent_retains_natural_die_and_requires_proficiency(self):
        for level in (10,11):
            state=career("游荡者","盗贼",level)
            card=state["party"]["hero"]
            expert=next(s for s in card["expertise"] if s in card["skills"])
            trained=next(s for s in card["skills"] if s not in card["expertise"])
            untrained=next(s for s in rules.SKILL if s not in card["skills"])
            for skill,die,allow in ((expert,1,True),(trained,9,True),(untrained,3,True),(trained,15,True),(expert,4,False)):
                ability=rules.SKILL[skill]
                op={"op":"check","skill":skill,"ability":ability,"dc":15,"use_reliable_talent":allow}
                with patch("engine.checks.dice",return_value=die):rules.apply(state,[op])
                row=state["rolls"][-1]
                effective=max(10,die) if level>=11 and skill!=untrained and allow else die
                self.assertEqual(row["faces"],[die])
                self.assertEqual(row["total"],effective+row["modifier"])
                self.assertEqual("reliable_talent" in row,effective!=die)
            with patch("engine.checks.dice",return_value=2):
                rules.apply(state,[{"op":"check","skill":trained,"ability":rules.SKILL[trained],"dc":15}],user_request="我这次不用可靠才能，照常检定。")
            self.assertNotIn("reliable_talent",state["rolls"][-1])

    def test_evasion_applies_to_area_dex_half_spells(self):
        from engine.rules_spells import effect
        from tests.test_rules import make
        for job,path,level in (("武僧","散打宗",7),("游荡者","盗贼",7),("游侠","猎人",15)):
            state=career(job,path,level)
            make(state,"法师","companion")
            card=state["party"]["hero"]
            if job=="游侠":card["choices"]["高效猎人防术"]=["反射闪避"]
            for spell,passed,expected in (("火球术",True,0),("火球术",False,5),("炼狱叱喝",True,5),("酸液飞溅",False,11),("雷鸣波",True,5)):
                with self.subTest(job=job,spell=spell,passed=passed):
                    hp=card["hp"]=card["max_hp"]
                    with patch("engine.attacks.damage_roll",return_value=11),patch("engine.checks.d20",return_value=(passed,10)):
                        effect(state,{"target":"hero"},[],"companion",spell,1,1,5)
                    self.assertEqual(hp-card["hp"],expected)

    def test_purity_of_body_applies_only_after_monk_ten(self):
        for level in (9,10):
            state=career("武僧","散打宗",level)
            card=state["party"]["hero"]
            hp=card["hp"]
            out=[]
            rules.harm(state,"hero",5,out,damage_type="毒素",bypass_resistance=True)
            rules.conditions.apply_condition(state,"hero","中毒",{},out)
            rules.conditions.apply_condition(state,"hero","下水道瘟疫",{"ailment":"disease","source":rules.recuperation.PLAGUE},out)
            self.assertEqual(hp-card["hp"],5 if level==9 else 0)
            names=rules.conditions.all_names(card)
            for condition in ("中毒","下水道瘟疫"):
                self.assertEqual(condition in names,level==9)
            self.assertEqual(sum("百病不侵" in line for line in out),3 if level==10 else 0)
            rules.harm(state,"hero",5,out,damage_type="火焰")
            self.assertEqual(hp-card["hp"],10 if level==9 else 5)

    def test_fighter_save_replay_and_choice(self):
        import json
        state=career("战士","勇士",9)
        op={"op":"check","save":True,"ability":"wis","dc":16}
        with patch("secrets.randbelow",return_value=19):
            rules.apply(state,[op])
        self.assertNotIn("fighter_save_pending",state)
        with patch("secrets.randbelow",return_value=3):
            rules.apply(state,[op])
        self.assertIn("fighter_save_pending",state)
        for answer,face,success,cost in [("使用不屈",20,True,1),("重掷",1,False,1),("保留次数",4,False,0)]:
            resumed=json.loads(json.dumps(state))
            with patch("secrets.randbelow",return_value=face-1) as roller:
                checkpoint=rules.primal.checkpoint(answer,resumed,{})
            self.assertEqual(roller.call_count,cost)
            self.assertEqual(checkpoint["evidence"][0]["id"],"phb:r72-1203")
            row=resumed["rolls"][-1]
            self.assertEqual((row["faces"],row["success"]),([face],success))
            self.assertEqual(resumed["party"]["hero"]["resources"]["不屈"]["remaining"],1-cost)
            self.assertNotIn("fighter_save_pending",resumed)

    def test_diamond_soul_replay_and_ki(self):
        import json
        state=career("武僧","散打宗",14)
        with patch("secrets.randbelow",return_value=0):
            rules.apply(state,[{"op":"check","save":True,"ability":"wis","dc":16}])
        self.assertIn("diamond_pending",state)
        self.assertIn("d20 [1]",rules.parry.diamond_prompt(state,state["diamond_pending"]))
        secret=career("武僧","散打宗",14)
        with patch("secrets.randbelow",return_value=0):
            lines=rules.apply(secret,[{"op":"check","save":True,"ability":"wis","dc":16,"hidden":True}])
        self.assertNotIn("public_faces",secret["diamond_pending"])
        self.assertNotIn("d20",lines[0])
        before=state["party"]["hero"]["resources"]["气"]["remaining"]
        for answer,face,success,cost in [("重掷",20,True,1),("重掷",2,False,1),("保留气",1,False,0)]:
            resumed=json.loads(json.dumps(state))
            with patch("secrets.randbelow",return_value=face-1) as roller:
                receipt=rules.primal.checkpoint(answer,resumed,{})
            self.assertEqual(roller.call_count,cost)
            self.assertEqual(receipt["evidence"][0]["id"],"phb:r79-578")
            self.assertEqual(resumed["rolls"][-1]["faces"],[face])
            self.assertEqual(resumed["rolls"][-1]["success"],success)
            self.assertEqual(resumed["party"]["hero"]["resources"]["气"]["remaining"],before-cost)
            self.assertNotIn("diamond_pending",resumed)

    def test_diamond_soul_grants_all_saves_on_level_and_reopen(self):
        state=career("武僧","散打宗",13)
        card=state["party"]["hero"]
        self.assertNotIn("cha",card["saves"])
        card["xp"]=library.xp_thresholds()[13]
        rules.apply(state,[{"op":"level"}])
        card=state["party"]["hero"]
        self.assertEqual(set(card["saves"]),set(rules.ABILITIES))
        card["saves"]=["str","dex"]
        rules.build.init_card(card)
        self.assertEqual(set(card["saves"]),set(rules.ABILITIES))
        with patch("engine.checks.dice",return_value=5):
            rules.resolve_check(state,{"save":True,"ability":"cha","dc":15},[])
            self.assertEqual(state["rolls"][-1]["total"],10+rules.mod(card,"cha"))
            card.update(status="dying",hp=0)
            rules.death_roll(state,"hero",[])
            self.assertEqual(card["death_success"],1)

    def test_perfect_self_uses_monk_level_and_empty_ki(self):
        for monk_level,starting,expected in ((19,0,0),(20,0,4),(20,1,1)):
            with self.subTest(monk_level=monk_level,starting=starting):
                state=career("武僧","散打宗",monk_level)
                if monk_level==19:
                    card=state["party"]["hero"]
                    card["xp"]=library.xp_thresholds()[19]
                    rules.apply(state,[{"op":"level","class":"战士"}])
                state["party"]["hero"]["resources"]["气"]["remaining"]=starting
                rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"]}])
                self.assertEqual(state["party"]["hero"]["resources"]["气"]["remaining"],expected)
                triggers=[row for row in state["rolls"] if row.get("perfect_self_source")=="phb:r79-879"]
                self.assertEqual(len(triggers),int(expected!=starting))

    def test_rage_at_twenty_has_no_counter_and_still_uses_bonus_action(self):
        for level in (19,20):
            s=career("野蛮人","狂战士道途",level)
            card=s["party"]["hero"];counter=card["resources"]["狂暴"]
            self.assertEqual(bool(counter.get("unlimited")),level==20)
            counter.update(remaining=0)
            if level==19:
                with self.assertRaisesRegex(ValueError,"狂暴不足"):
                    rules.apply(s,[{"op":"feature","name":"狂暴"}])
                continue
            card["resources"]["狂暴"]={"max":999,"remaining":0,"rest":"long"}
            rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":5}}])
            s["combat"]["index"]=s["combat"]["order"].index("hero")
            s["combat"]["budgets"]["hero"]=rules.budget_for(s["party"]["hero"])
            rules.apply(s,[{"op":"feature","name":"狂暴"}])
            self.assertTrue(s["party"]["hero"]["resources"]["狂暴"]["unlimited"])
            self.assertTrue(any(e["name"]=="狂暴" for e in s["party"]["hero"]["effects"]))
            with self.assertRaises(ValueError):rules.apply(s,[{"op":"feature","name":"狂暴"}])

    def test_valor_proficiency_and_attack_count_only_at_six(self):
        for sub,level,attacks in [("勇气学院",5,1),("勇气学院",6,2),("逸闻学院",6,1)]:
            s=career("吟游诗人",sub,level);c=s["party"]["hero"]
            self.assertEqual("中甲" in c["armor_training"],sub=="勇气学院")
            self.assertEqual("盾牌" in c["armor_training"],sub=="勇气学院")
            self.assertEqual(rules.weapon_proficient(c,"长弓","军用远程武器"),sub=="勇气学院")
            rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":5}}])
            s["combat"]["index"]=s["combat"]["order"].index("hero")
            s["combat"]["budgets"]["hero"]=rules.budget_for(s["party"]["hero"])
            with patch("engine.checks.dice",return_value=1):
                for _ in range(attacks):rules.apply(s,[{"op":"attack","actor":"hero","target":"g"}])
                with self.assertRaises(ValueError):rules.apply(s,[{"op":"attack","actor":"hero","target":"g"}])

    def test_actual_domains_and_existing_card_migration(self):
        examples=[("生命领域",7,{"信仰守卫","防死结界"},{"生命灵光","死亡防护"}),
                  ("自然领域",9,{"擒抱藤","疫病虫群"},{"藤蔓缠绕","疫病术"}),
                  ("风暴领域",9,{"湮灭波"},{"毁灭波"})]
        for sub,n,new,old in examples:
            c=career("牧师",sub,n)["party"]["hero"]
            self.assertTrue(new<=set(c["domain_spells"]));self.assertFalse(old&set(c["domain_spells"]))
            original=deepcopy(c["domain_spells"])
            for k in new:del c["spellbooks"]["牧师"]["domain_spells"][k]
            for k in old:c["spellbooks"]["牧师"]["domain_spells"][k]=4 if k not in {"疫病术","毁灭波"} else 5
            c["spellbooks"]["牧师"]["spells"].extend(old)
            c["domain_spells"]=dict(c["spellbooks"]["牧师"]["domain_spells"]);c.pop("domain_table_corrected",None)
            rules.build.init_card(c)
            self.assertEqual(original,c["domain_spells"])
            self.assertTrue(old<=set(c["spellbooks"]["牧师"]["spells"]))
            snapshot=deepcopy(c);rules.build.init_card(c);self.assertEqual(snapshot,c)

    def test_book_table_grants_and_nested_heading(self):
        refs=audit.sources();areas=audit.printed_features(refs,"风暴领域",1)
        self.assertIn(("神圣打击","phb:r62-1462"),areas[8])
        self.assertIn(("神圣打击","phb:r62-1462"),areas[14])
        for n in (3,6,11,17):self.assertIn(("四象门徒","phb:r80-1266"),audit.printed_features(refs,"四象宗",3)[n])
        table=audit.spell_list(refs)
        self.assertEqual(table["古贤之誓","古贤圣誓法术"][1][5],["月华之光","迷踪步"])
        self.assertEqual(table["光明领域","光明领域法术"][1][7],["信仰守卫","火墙术"])
        self.assertEqual(len(table["旧日支配者","旧日支配者扩展法术"][1]),5)


if __name__=="__main__":unittest.main()
