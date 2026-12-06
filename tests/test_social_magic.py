import copy
import json
import unittest
from unittest.mock import patch

from dm import charm_chat
from engine import rules as r
from engine.rules_charm import FRIENDS,PERSON
from tests.test_rules import make
from tests.test_build import raise_level


def scene(level=1,ally=True):
    s=r.initial();s["scene_location"]="驿站"
    make(s,"吟游诗人",spells=[FRIENDS,PERSON],name="绛岚")
    for _ in range(1,level):raise_level(s)
    if ally:make(s,"战士","companion",name="舟客")
    for k,n,kind in (("one","栎叶","地精"),("two","灰耳","地精"),("wolf","灰狼","狼")):
        r.apply(s,[{"op":"spawn","id":k,"name":n,"monster":kind}])
    s.setdefault("scene_positions",{})["驿站"]={"hero":0,"companion":3,"one":5,"two":15,"wolf":7}
    return s


def cast(s,name,target="one",**kw):
    op={"op":"cast","spell":name,**kw}
    if target is not None:op["friend_target" if name==FRIENDS else "target"]=target
    return r.apply(s,[op])


def ask(s,target="one",**kw):
    op={"op":"social_request","target":target,"request":"带我们过桥","attitude":"冷漠","attitude_reason":"此前在岗亭按规矩接待旅客",
        "skill":"游说","risk":"minor","approach":"以渡桥许可证说明来意",**kw}
    with patch("engine.checks.dice",return_value=11):return r.apply(s,[op])


def relation(s,a,t):return r.social_magic.current(s,a,t,"冷漠")


class SocialMagicTests(unittest.TestCase):
    def test_charm_target_type_requires_real_position_and_visibility_every_target_or_atomic_rollback(self):
        for case in ("wild","far","unknown","blind","hidden","invisible","apart","repeat","more"):
            with self.subTest(case=case):
                s=scene(3);ids=["one","two"];at=s["scene_positions"]["驿站"]
                if case=="wild":ids[1]="wolf"
                if case=="far":at["two"]=31
                if case=="unknown":at.pop("two")
                if case=="blind":s["party"]["hero"]["conditions"]=["目盲"]
                if case=="hidden":s["enemies"]["two"]["concealed"]=True
                if case=="invisible":s["enemies"]["two"]["conditions"]=["隐形"]
                if case=="apart":at.update(one=-20,two=20)
                if case=="repeat":ids[1]="one"
                if case=="more":ids.append("companion")
                before=copy.deepcopy(s)
                with self.assertRaises(ValueError):cast(s,PERSON,None,rank=2,targets=ids)
                self.assertEqual(s,before)

    def test_upcast_individual_saves_and_familiar_friend_without_forced_consent(self):
        s=scene(3)
        with patch("engine.checks.dice",side_effect=(1,19)):out=cast(s,PERSON,None,rank=2,targets=["one","two"])
        self.assertEqual([roll["advantage"] for roll in s["rolls"][-2:]],[0,0])
        self.assertTrue(all(roll["hidden"] for roll in s["rolls"][-2:]));self.assertFalse(any("豁免" in x for x in out))
        self.assertEqual((relation(s,"hero","one"),relation(s,"hero","two")),("友善","冷漠"))
        self.assertEqual(relation(s,"companion","one"),"冷漠");self.assertFalse(s["party"]["hero"]["concentration"])
        ask(s,risk="major")
        first=s["social_contacts"]["one"]["requests"][-1]
        self.assertEqual((first["attitude"],first["dc"],first["accepted"]),("友善",20,False))
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        with self.assertRaisesRegex(ValueError,"魅惑者"):r.apply(s,[{"op":"attack","actor":"one","target":"hero"}])
        s=json.loads(json.dumps(s));r.clock(s,60)
        self.assertEqual(relation(s,"hero","one"),"冷漠")
        self.assertTrue(r.social_magic.npc_memory(s,"one")["自身知道的施法经历"][-1]["knows"])
        self.assertIsNone(r.social_magic.npc_memory(s,"two"))

    def test_charm_uses_3d_caster_and_intertarget_distances(self):
        s=scene(3)
        points=s["scene_positions"]["驿站"]
        points.update(one=[0,0,30],two=-1)
        before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"彼此不能超过30尺"):
            cast(s,PERSON,None,rank=2,targets=["one","two"])
        self.assertEqual(s,before)
        points["two"]=0
        with patch("engine.checks.dice",side_effect=(1,20)):
            cast(s,PERSON,None,rank=2,targets=["one","two"])
        self.assertEqual((relation(s,"hero","one"),relation(s,"hero","two")),("友善","冷漠"))

    def test_only_caster_party_harmful_act_breaks_charm_even_if_miss(self):
        s=scene()
        with patch("engine.checks.dice",return_value=1):cast(s,PERSON)
        s["scene_positions"]["驿站"]["two"]=8
        with patch("engine.checks.dice",return_value=1):r.apply(s,[{"op":"attack","actor":"two","target":"one"}])
        self.assertEqual(relation(s,"hero","one"),"友善")
        with patch("engine.checks.dice",return_value=1):r.apply(s,[{"op":"attack","actor":"companion","target":"one"}])
        self.assertEqual(relation(s,"hero","one"),"冷漠")
        self.assertIsNotNone(r.social_magic.npc_memory(s,"one"))
        self.assertEqual(s["enemies"]["one"]["hp"],7)

    def test_enemy_in_fight_gets_advantage_and_outside_spectator_does_not(self):
        s=scene(3);pos={"hero":0,"one":5,"companion":3}
        with patch("engine.checks.dice",side_effect=(20,1,2)):r.apply(s,[{"op":"start_combat","actors":list(pos),"positions":pos}])
        with patch("engine.checks.dice",side_effect=(1,20,2)):cast(s,PERSON,None,rank=2,targets=["one","two"])
        self.assertEqual([row["advantage"] for row in s["rolls"][-2:]],[1,0])
        self.assertEqual(relation(s,"hero","one"),"冷漠");self.assertEqual(relation(s,"hero","two"),"友善")

    def test_immune_target_does_not_become_friendly_or_learn_it_was_charmed(self):
        s=scene();s["enemies"]["one"]["immunities"]=["魅惑"]
        cast(s,PERSON);self.assertEqual(relation(s,"hero","one"),"冷漠")
        r.clock(s,61);self.assertIsNone(r.social_magic.npc_memory(s,"one"))

    def test_friends_checks_only_towards_specific_known_nonhostile_creature_and_aftereffect(self):
        s=scene();ask(s);ask(s,"two");cast(s,FRIENDS)
        for target,ability,save,expected in [("one","cha",False,1),("two","cha",False,0),("one","wis",False,0),("one","cha",True,0)]:
            with patch("engine.checks.dice",return_value=8):
                r.apply(s,[{"op":"check","actor":"hero","target":target,"ability":ability,"save":save,"dc":15,"reason":"实际进行的交涉"}])
            self.assertEqual(s["rolls"][-1]["advantage"],expected)
        ask(s);self.assertTrue(s["social_contacts"]["one"]["requests"][-1]["friends"])
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        s=json.loads(json.dumps(s));r.clock(s,1)
        self.assertFalse(s["party"]["hero"]["concentration"])
        self.assertEqual((relation(s,"hero","one"),relation(s,"companion","one")),("敌对","冷漠"))
        ask(s,request="请带我见族长",risk="major")
        self.assertEqual(s["social_contacts"]["one"]["requests"][-1]["attitude"],"敌对")
        self.assertFalse(s["social_contacts"]["one"]["requests"][-1]["accepted"])
        self.assertEqual(s["rolls"][-1]["advantage"],0);self.assertFalse(s["combat"].get("active"))
        with self.assertRaisesRegex(ValueError,"非敌对"):cast(s,FRIENDS)
        self.assertIsNotNone(r.social_magic.npc_memory(s,"one"));self.assertIsNone(r.social_magic.npc_memory(s,"two"))

    def test_unknown_or_hostile_or_multiple_friends_targets_refused_and_concentration_lost(self):
        s=scene();before=copy.deepcopy(s)
        for bad in ({"friend_target":"one"},{"friend_target":"虚构路人"},{"targets":["one","two"]}):
            with self.assertRaises(ValueError):r.apply(s,[{"op":"cast","spell":FRIENDS,**bad}])
            self.assertEqual(s,before)
        ask(s);cast(s,FRIENDS)
        with patch("engine.checks.dice",return_value=1):
            r.harm(s,"hero",1,[],killer="two",damage_type="穿刺")
        self.assertEqual(s["party"]["hero"]["concentration"],"");self.assertEqual(relation(s,"hero","one"),"敌对")
        r.clock(s,2)
        self.assertEqual(len(r.social_magic.npc_memory(s,"one")["自身知道的施法经历"]),1)

    def test_noncombat_contact_without_statblock_allows_friends_but_no_invented_humanoid_or_save(self):
        s=scene()
        ask(s,target=None,npc="茶商")
        cast(s,FRIENDS,"茶商")
        ask(s,target=None,npc="茶商",request="透露通向仓库的路线")
        self.assertEqual(s["rolls"][-1]["advantage"],1)
        r.apply(s,[{"op":"end_concentration"}])
        self.assertEqual(relation(s,"hero","茶商"),"敌对")
        with self.assertRaises(ValueError):cast(s,PERSON,"茶商")

    def test_normal_chinese_cast_selects_named_targets_without_rewriting_other_activities(self):
        s=scene(3);w={"location":"驿站"}
        q="我用二环法术位对栎叶和灰耳施放魅惑人类。"
        with patch("engine.checks.dice",return_value=1):result=charm_chat.checkpoint(q,s,w)
        self.assertEqual(result["plan"]["ops"][0]["targets"],["one","two"])
        self.assertIn(r.social_magic.REF[PERSON],result["plan"]["citations"])
        self.assertIsNone(charm_chat.checkpoint("我对栎叶施放魅惑人类，然后请她交出全部家财。",s,w))
        s=scene(3);before=copy.deepcopy(s)
        with self.assertRaisesRegex(ValueError,"每一名"):
            r.apply(s,[{"op":"cast","spell":PERSON,"rank":2,"targets":["one","two"]}],user_request="我用二环法术位魅惑栎叶。")
        self.assertEqual(s,before)

    def test_only_sourced_violent_disposition_starts_initiative_and_real_attack(self):
        from dm import director
        for fact,provoked in (("遭到操弄时会立即攻击。",True),("遭到冒犯也不会攻击。",False),("这是一个地精。",False)):
            s=scene();ask(s);row={"field":"性格","subject":"冲突反应","fact":fact,"cause":"此人此前亲述冲突时的做法","source":"现场"}
            r.apply(s,[{"op":"cast","spell":FRIENDS,"friend_target":"one","_social_temper":{"mode":"violent"}}],travel_context={"thought_people":{"栎叶":{"当前事实":[row]}}})
            with patch("engine.checks.dice",side_effect=(1,20)):r.apply(s,[{"op":"end_concentration"}])
            self.assertEqual(bool(s["combat"].get("active")),provoked)
            if provoked:
                before=s["party"]["hero"]["hp"]
                orders=director.npc_actions({},s,"one","")
                self.assertEqual(orders[0]["target"],"hero")
                with patch("engine.checks.dice",side_effect=(20,3,3)):r.apply(s,orders)
                self.assertLess(s["party"]["hero"]["hp"],before)
                self.assertNotIn("one",s["combat"]["social_reprisals"])

    def test_evidenced_town_creature_must_have_an_actual_location_type_and_saving_throw(self):
        s=scene();w={"location":"驿站"}
        rows=[{"field":"身份","subject":"生物数据块","fact":"地精","source":"战役","cause":"模组资料"},
              {"field":"所在","subject":"站位","fact":"在你面前10尺","place":"驿站","time":s["minutes"],"source":"现场","cause":"亲见"}]
        w["people"]={"守灯人":{"当前事实":rows}}
        with patch("engine.checks.dice",return_value=1):
            out=charm_chat.checkpoint("我对守灯人施放魅惑人类。",s,w)
        key=next(k for k,v in s["enemies"].items() if v["name"]=="守灯人")
        self.assertEqual(r.social_magic.current(s,"hero",key,"冷漠"),"友善")
        self.assertEqual(s["scene_positions"]["驿站"][key],10)
        self.assertIn(r.social_magic.REF[PERSON],out["plan"]["citations"])

    def test_friends_hostility_can_change_after_new_experience_for_only_this_caster(self):
        s=scene();ask(s);cast(s,FRIENDS);r.apply(s,[{"op":"end_concentration"}])
        ask(s,request="准许我取回地图",attitude="敌对",shift="improve",shift_reason="我已返还失物并遵守承诺",permanent=True)
        self.assertEqual(relation(s,"hero","one"),"冷漠")
        self.assertEqual(s["social_contacts"]["one"]["baseline"],"冷漠")

    def test_explicit_drop_after_expiry_does_not_restage_discovery_or_drop_other_concentration(self):
        s=scene();ask(s);cast(s,FRIENDS);r.clock(s,1)
        s["party"]["hero"]["concentration"]="祝福术"
        before=copy.deepcopy(s)
        ck=charm_chat.checkpoint("我结束对交友术的专注。",s,{"location":"驿站"})
        self.assertIn("当前没有在维持交友术",ck["fixed_reply"])
        self.assertEqual(s,before)


class AnimalFriendshipTests(unittest.TestCase):
    def setUp(self):
        from benches.bench_goodberry import setup
        s=self.state=setup()
        caster=r.actor(s,"hero")
        for book in (caster,caster["spellbooks"]["德鲁伊"]):
            for field in ("spells","prepared"):book[field].append("化兽为友")
        r.apply(s,[{"op":"spawn","id":"w","monster":"狼"},{"op":"spawn","id":"g","monster":"地精"}])
        s["scene_positions"][s["scene_location"]]["w"]=5

    def test_messenger_rejects_wrong_size_range_or_unseen_animal(self):
        s=self.state
        for level in (2,3):
            s["party"]["hero"]["xp"]=1000
            r.apply(s,[{"op":"level"}])
        r.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","class":"德鲁伊","prepared":["动物信使"]},
                   {"op":"spawn","monster":"老鼠","id":"rat"}])
        points=s["scene_positions"][s["scene_location"]]
        points.update(rat=30,g=5)
        for species,daily in (("老鼠",25),("蝙蝠",50)):
            branch=copy.deepcopy(s)
            r.apply(branch,[dict(op="spawn",monster=species,id="courier")])
            branch["scene_positions"][branch["scene_location"]]["courier"]=20
            dispatch=dict(op="cast",spell="动物信使",target="courier",message="钟响后见。",recipient="戴尖帽的矮人")
            request="请告诉戴尖帽的矮人：「钟响后见。」"
            before=copy.deepcopy(branch)
            limit="明天出发。"*12+"集合"
            with self.assertRaisesRegex(ValueError,"26 词"):
                r.apply(branch,[{**dispatch,"message":limit+" now"}],user_request=request+limit+" now")
            self.assertEqual(branch,before)
            if species=="蝙蝠":
                dispatch={**dispatch,"message":limit}
                request+=limit
            with self.assertRaisesRegex(ValueError,"玩家原话"):
                r.apply(branch,[{**dispatch,"message":"立即出发。"}],user_request=request)
            self.assertEqual(branch,before)
            lines=r.apply(branch,[dispatch],user_request=request)
            self.assertIn(f"最多 {daily} 里","".join(lines))
            self.assertEqual(r.actor(branch,"hero")["animal_messengers"][-1]["miles_per_day"],daily)
            saved=r.actor(branch,"hero")["animal_messengers"][-1]
            self.assertEqual((saved["message"],saved["recipient"]),(dispatch["message"],"戴尖帽的矮人"))
        for ritual in (False,True):
            with self.subTest(ritual=ritual):
                branch=copy.deepcopy(s)
                start=branch["minutes"]
                slots=r.actor(branch,"hero")["slots"][1]
                r.apply(branch,[{"op":"cast","spell":"动物信使","target":"rat","ritual":ritual}])
                self.assertAlmostEqual(branch["minutes"]-start,10.1 if ritual else .1)
                self.assertEqual(r.actor(branch,"hero")["slots"][1],slots if ritual else slots-1)
                from dm import handbook_service as handbook; import json
                branch=json.loads(json.dumps(branch))
                query="我上次施放的动物信使还剩多久？"
                r.clock(branch,60)
                self.assertIn("1380 分钟",handbook.sheet_answer(query,branch))
                r.clock(branch,1380)
                self.assertIn("法术期限已过",handbook.sheet_answer(query,branch))
        branch=copy.deepcopy(s)
        r.apply(branch,[{"op":"cast","spell":"动物信使","target":"rat"}])
        caster=r.actor(branch,"hero")
        caster["last_animal_messenger"]=caster.pop("animal_messengers")[0]
        r.clock(branch,60)
        r.apply(branch,[{"op":"spawn","monster":"老鼠","name":"灰耳","id":"rat2"}])
        branch["scene_positions"][branch["scene_location"]]["rat2"]=5
        r.apply(branch,[{"op":"cast","spell":"动物信使","target":"rat2"}])
        report=handbook.sheet_answer("我的动物信使各自还剩多久？",json.loads(json.dumps(branch)))
        self.assertEqual(len(report.splitlines()),2)
        self.assertIn("1379.9 分钟",report.splitlines()[0])
        self.assertIn("灰耳。距法术到期还有 1440 分钟",report.splitlines()[1])
        old_place=branch["scene_location"]
        branch["scene_location"]="林中驿站"
        query="我上次施放的动物信使如果没能按时抵达，会回到哪里？"
        reply,refs=handbook.sheet_answer_with_evidence(query,json.loads(json.dumps(branch)))
        self.assertIn(old_place,reply)
        self.assertNotIn("林中驿站",reply)
        self.assertEqual(refs[0]["id"],"phb:r212-736")
        r.actor(branch,"hero")["animal_messengers"][-1].pop("origin")
        self.assertIn("具体地点未登记",handbook.sheet_answer(query,branch))
        for target,feet,hidden,error in (("w",5,False,"微型野兽"),("g",5,False,"微型野兽"),
                                         ("rat",31,False,"30尺"),("rat",30,True,"看见")):
            branch=copy.deepcopy(s)
            branch["scene_positions"][s["scene_location"]][target]=feet
            r.actor(branch,target)["concealed"]=hidden
            before=copy.deepcopy(branch)
            with self.assertRaisesRegex(ValueError,error):
                r.apply(branch,[{"op":"cast","spell":"动物信使","target":target}])
            self.assertEqual(before,branch)

    def test_animal_friendship_requires_witnessed_position_and_open_path(self):
        for case in ("异地","无站位","全身掩护"):
            with self.subTest(case=case):
                s=copy.deepcopy(self.state)
                op={"op":"cast","spell":"化兽为友","target":"w"}
                if case=="异地":r.actor(s,"w")["location"]="另一处营地"
                if case=="无站位":s["scene_positions"][s["scene_location"]].pop("w")
                if case=="全身掩护":op["cover"]={"w":"total"}
                before=copy.deepcopy(s)
                with self.assertRaisesRegex(ValueError,"现场|掩护"):r.apply(s,[op])
                self.assertEqual(s,before)

    def test_animal_friendship_uses_summoned_spirits_type(self):
        from tests.test_familiar import seed
        for spirit in ("精类","天界","邪魔"):
            with self.subTest(spirit=spirit):
                s=seed()
                r.apply(s,[{"op":"cast","spell":"获得魔宠","form":"猫头鹰","spirit":spirit,"ritual":True,"point":5}])
                make(s,"德鲁伊",role="companion",name="落叶",spells=["化兽为友"])
                r.apply(s,[{"op":"equip","actor":"companion","main":"","off":"","shield":False}])
                s["scene_positions"][s["scene_location"]]["companion"]=0
                before=copy.deepcopy(s)
                with self.assertRaisesRegex(ValueError,"野兽"):
                    r.apply(s,[{"op":"cast","actor":"companion","spell":"化兽为友","target":"hero_familiar"}])
                self.assertEqual(s,before)

    def test_animal_friendship_on_transformed_party_member(self):
        from tests.test_forms import morph, wizard
        from tests.test_wild_shape import game, shape

        for wild_shape in (True, False):
            with self.subTest(wild_shape=wild_shape):
                state = game() if wild_shape else wizard()
                make(state, "德鲁伊", role="companion", name="落叶", spells=["化兽为友"])
                r.apply(state, [{"op":"equip","actor":"companion","main":"","off":"","shield":False}])
                state["scene_location"] = "林地"
                state["scene_positions"] = {"林地":{"hero":0,"companion":5}}
                if wild_shape:
                    shape(state, "狼")
                else:
                    morph(state)
                with patch("engine.checks.dice", return_value=1) as roll:
                    r.apply(state, [{"op":"cast","actor":"companion","spell":"化兽为友","target":"hero"}])
                self.assertEqual(roll.call_count, 0 if wild_shape else 1)
                self.assertEqual("魅惑" in r.conditions.all_names(r.actor(state,"hero")), not wild_shape)

    def test_beast_eligibility_and_actual_companion_damage(self):
        s=self.state
        def cast(target):return r.apply(s,[{"op":"cast","spell":"化兽为友","target":target}])
        with self.assertRaisesRegex(ValueError,"野兽"):cast("g")
        wolf=r.actor(s,"w")
        wolf["conditions"].append("耳聋")
        with self.assertRaisesRegex(ValueError,"听见"):cast("w")
        wolf["conditions"].clear()
        wolf["abilities"]["int"]=4
        with patch("engine.checks.dice",side_effect=AssertionError("无需豁免")):cast("w")
        r.actor(s,"w")["abilities"]["int"]=3
        with patch("engine.checks.dice",return_value=1):cast("w")
        outcomes=[]
        r.harm(s,"w",0,outcomes,"companion")
        r.harm(s,"w",1,outcomes,"g")
        self.assertIn("魅惑",r.conditions.all_names(r.actor(s,"w")))
        self.assertFalse(any("化兽为友结束" in line for line in outcomes))
        r.actor(s,"w")["temp_hp"]=2
        hp=r.actor(s,"w")["hp"]
        r.harm(s,"w",1,outcomes,"companion")
        self.assertEqual(r.actor(s,"w")["hp"],hp)
        self.assertNotIn("魅惑",r.conditions.all_names(r.actor(s,"w")))
        r.harm(s,"w",1,outcomes,"companion")
        self.assertEqual(sum("化兽为友结束" in line for line in outcomes),1)

    def test_upcast_two_wolves_roll_independently_at_range_limit(self):
        s=self.state
        r.apply(s,[{"op":"spawn","id":"w2","monster":"狼"}])
        r.actor(s,"hero")["slots"]=[2,1]
        targets={"op":"cast","spell":"化兽为友","targets":["w","w2"]}
        positions=s["scene_positions"][s["scene_location"]]
        positions.update(w=-30,w2=31)
        for rank in (1,2):
            before=copy.deepcopy(s)
            with self.assertRaises(ValueError):r.apply(s,[{**targets,"rank":rank}])
            self.assertEqual(s,before)
        positions["w2"]=30
        with patch("engine.checks.dice",side_effect=[1,20]):
            r.apply(s,[{**targets,"rank":2}])
        self.assertEqual(r.actor(s,"hero")["slots"],[2,0])
        self.assertIn("魅惑",r.conditions.all_names(r.actor(s,"w")))
        self.assertNotIn("魅惑",r.conditions.all_names(r.actor(s,"w2")))
        r.clock(s,1440)
        self.assertNotIn("魅惑",r.conditions.all_names(r.actor(s,"w")))
