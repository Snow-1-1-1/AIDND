import copy
import unittest
from unittest.mock import patch

from engine import rules
from books.catalog import CLASS, RACE, BACKGROUND, tables, spell_details


def make(s, job="法师", role="hero", **kw):
    op={"op":"create","actor":role,"name":role,"race":"人类","class":job,"background":"智者",**kw}
    rules.apply(s,[op])
    return s["party"][role]


class GameRulesTests(unittest.TestCase):
    def test_high_elf_selects_a_wizard_cantrip_as_an_intelligence_gift(self):
        for race,spell in (("木精灵","火焰箭"),("森林侏儒","火焰箭"),("高等精灵","神导术"),
                           ("高等精灵","魔法飞弹"),("高等精灵",["火焰箭"])):
            state=rules.initial()
            before=copy.deepcopy(state)
            with self.subTest(race=race,spell=spell),self.assertRaises(ValueError):
                make(state,"战士",race=race,racial_spell=spell)
            self.assertEqual(state,before)
        state=rules.initial()
        card=make(state,"战士",race="高等精灵",racial_spell="火焰弹")
        self.assertEqual(card["racial_spells"],{"火焰箭":0})
        gift=card["gift_spells"]["火焰箭"]
        self.assertEqual((gift["ability"],gift["source"],gift["rank"]),("int","高等精灵",0))
        modifier=rules.mod(card,"int")+rules.proficiency(card)
        slots=card["slots"][:]
        rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"},
                           {"op":"equip","main":"","off":"","shield":False}])
        state["scene_location"]="林道"
        state["scene_positions"]={"林道":{"hero":0,"g":30}}
        state["arcane_paths"]={"林道/hero":{"g":{"origin":0,"point":30,
            "path":{"barriers":[{"material":"石","inches":12}]}}}}
        blocked=copy.deepcopy(state)
        with patch("engine.checks.dice",side_effect=AssertionError("路径已被阻挡")),self.assertRaisesRegex(ValueError,"阻隔"):
            rules.apply(state,[{"op":"cast","spell":"火焰弹","target":"g"}])
        self.assertEqual(state,blocked)
        del state["arcane_paths"]
        before=rules.actor(state,"g")["hp"]
        with patch("engine.checks.dice",side_effect=[19,3]):
            shown=rules.apply(state,[{"op":"cast","spell":"火焰弹","target":"g"}])
        attack,damage=state["rolls"][-2:]
        self.assertEqual((attack["faces"],attack["modifier"],attack["total"]),([19],modifier,19+modifier))
        self.assertEqual((damage["faces"],rules.actor(state,"g")["hp"]),([3],before-3))
        self.assertTrue(all(row["text"] in shown for row in (attack,damage)))
        self.assertEqual(rules.actor(state,"hero")["slots"],slots)

    def test_racial_skills_respect_race_count_and_record_player_choice(self):
        for race,choices in (("人类",{"racial_skill":"求生"}),("人类",{"race_skills":["求生"]}),
                             ("半精灵",{"race_skills":["求生","求生"]}),("半精灵",{"racial_skill":"求生"}),
                             ("变体人类",{"race_skills":[]}),("变体人类",{"race_skills":["求生","运动"]}),
                             ("变体人类",{"race_skills":["求生"],"racial_skill":"运动"})):
            state=rules.initial()
            before=copy.deepcopy(state)
            with self.subTest(race=race,choices=choices),self.assertRaises(ValueError):
                make(state,race=race,**choices)
            self.assertEqual(state,before)
        card=make(rules.initial(),race="变体人类",race_skills=["求生"],feat="警觉")
        self.assertEqual(card["choices"]["种族技能"],["求生"])
        self.assertIn("求生",card["skills"])

    def test_racial_ability_choices_follow_the_selected_race(self):
        for race,picks in (("半精灵",["str","str"]),("半精灵",["str","cha"]),
                           ("变体人类",["int"]),("人类",["str","dex"])):
            state=rules.initial()
            before=copy.deepcopy(state)
            with self.subTest(race=race,picks=picks),self.assertRaises(ValueError):
                make(state,race=race,race_abilities=picks)
            self.assertEqual(before,state)
        half=make(rules.initial(),race="半精灵",race_abilities=["int","wis"])
        racial=half["ability_generation"]["racial"]
        self.assertEqual({k:v for k,v in racial.items() if v},{"int":1,"wis":1,"cha":2})

    def test_chat_creation_honors_linguist_ruling_identity(self):
        s=rules.initial()
        identity={"name":"青叶","race":"变体人类","class":"战士","background":"士兵"}
        s["linguist_ruling"]={"identity":identity,"languages":["天界语"]}
        op={**identity,"op":"create","feat":"语言学家","feat_choices":{"languages":["矮人语","地精语","天界语"]}}
        before=copy.deepcopy(s)
        for change in ({"name":"白露"},{"actor":"companion"},{"background":"智者"}):
            with self.assertRaisesRegex(ValueError,"尚未获准"):rules.apply(s,[{**op,**change}])
            self.assertEqual(s,before)
        rules.apply(s,[op])
        self.assertIn("天界语",s["party"]["hero"]["languages"])
        self.assertNotIn("linguist_ruling",s)

    def test_long_rest_cooldown_is_individual(self):
        state=rules.initial()
        make(state,"战士")
        make(state,"战士","companion")
        hero=state["party"]["hero"]
        hero.update(hp=1,last_long_rest=0,healer_treated=True)
        state["party"]["companion"]["hp"]=1
        rules.apply(state,[{"op":"rest","kind":"long"}])
        hero=state["party"]["hero"]
        companion=state["party"]["companion"]
        self.assertEqual((hero["hp"],hero["last_long_rest"],hero["healer_treated"]),(1,0,True))
        self.assertEqual((companion["hp"],companion["last_long_rest"]),(companion["max_hp"],480))
        with self.assertRaisesRegex(ValueError,"24小时"):
            rules.apply(state,[{"op":"rest","kind":"long"}])
        self.assertEqual(state["minutes"],480)

    def test_half_orc_can_keep_or_spend_endurance_on_reopen(self):
        import json
        from books import library
        state=rules.initial()
        card=make(state,"战士",race="半兽人")
        card["hp"]=2
        source=library.read("phb:r41-815")
        op={"op":"ruling","source":source["id"],"reason":"落石","kind":"damage","dice":"2"}
        massive=copy.deepcopy(state)
        rules.apply(massive,[{**op,"dice":str(2+card["max_hp"])}],[source])
        self.assertEqual(massive["party"]["hero"]["status"],"dead")
        self.assertNotIn("endurance_pending",massive)
        rules.apply(state,[op],[source])
        self.assertIn("endurance_pending",state)
        for answer,hp,uses in (("使用坚韧不屈",1,0),("保留次数",0,1)):
            saved=json.loads(json.dumps(state))
            reply=rules.primal.checkpoint(answer,saved,{})
            hero=saved["party"]["hero"]
            self.assertEqual((hero["hp"],hero["resources"]["坚韧不屈"]["remaining"]),(hp,uses))
            self.assertEqual(hero["status"],"alive" if hp else "dying")
            self.assertEqual(reply["evidence"][0]["id"],source["id"])
            self.assertNotIn("endurance_pending",saved)

    def test_all_class_race_background_choices(self):
        for i,(job,race) in enumerate((j,r) for j in CLASS for r in RACE):
            with self.subTest(job=job,race=race):
                s=rules.initial()
                c=make(s,job,race=race,background=list(BACKGROUND)[i%len(BACKGROUND)])
                self.assertGreater(c["hp"],0)
                self.assertEqual(c["hp"],c["max_hp"])
                self.assertTrue(c["features"])

    def test_spells_and_resources(self):
        s=rules.initial()
        make(s,spells=["法师护甲"],prepared=["法师护甲","护盾术"])
        rules.apply(s,[{"op":"cast","spell":"法师护甲"}])
        self.assertEqual(s["party"]["hero"]["slots"],[1])
        self.assertEqual(s["party"]["hero"]["ac"],15)
        rules.apply(s,[{"op":"rest","kind":"short"}])
        self.assertEqual(s["party"]["hero"]["slots"],[1])
        rules.apply(s,[{"op":"rest","kind":"long"}])
        self.assertEqual(s["party"]["hero"]["slots"],[2])
        self.assertEqual(s["party"]["hero"]["ac"],12)
        with self.assertRaises(ValueError):
            rules.apply(s,[{"op":"cast","spell":"火球术"}])
        self.assertEqual(spell_details()["法师护甲"]["page"],256)
        self.assertEqual(tables()[0]["法师"]["火球术"],3)

    def test_retry_and_hidden_check(self):
        s=rules.initial();make(s)
        before=copy.deepcopy(s)
        with self.assertRaises(ValueError):
            rules.apply(s,[{"op":"cast","spell":"法师护甲"},{"op":"item","item":"墨水","quantity":-100,"reason":"掉落"}])
        self.assertEqual(before,s)
        with patch("engine.checks.dice",return_value=20):
            out=rules.apply(s,[{"op":"check","ability":"wis","dc":12,"reason":"观察","hidden":True},{"op":"advance","minutes":5,"when":"failure"}])
        self.assertFalse(out);self.assertTrue(s["rolls"][-1]["hidden"]); self.assertEqual(s["minutes"],0)

    def test_kill_escape_and_level(self):
        s=rules.initial();make(s);make(s,"战士","companion")
        ops=[{"op":"spawn","id":k,"monster":"地精"} for k in ("g1","g2")]
        ops+=[{"op":"start_combat","actors":["hero","companion","g1","g2"]}]
        with patch("engine.checks.dice",side_effect=[20,10,1,1]): rules.apply(s,ops)
        with patch("engine.checks.dice",return_value=3):
            rules.apply(s,[{"op":"cast","spell":"魔法飞弹","target":"g1"},{"op":"escape","actor":"g2"},{"op":"end_combat"}])
        self.assertEqual(s["enemies"]["g1"]["status"],"dead")
        self.assertEqual(s["enemies"]["g2"]["status"],"escaped")
        self.assertEqual([c["xp"] for c in s["party"].values()],[25,25])
        with self.assertRaises(ValueError): rules.apply(s,[{"op":"level"}])
        s["party"]["hero"]["xp"]=300
        rules.apply(s,[{"op":"level","subclass":"塑能学派"}])
        self.assertEqual(s["party"]["hero"]["level"],2)
        self.assertEqual(len(s["party"]["hero"]["spells"]),11)
        self.assertEqual(s["party"]["hero"]["slot_max"],[3])

    def test_resource_action_economy(self):
        s=rules.initial();make(s,"战士")
        with patch("engine.checks.dice",side_effect=[19,1]):
            rules.apply(s,[{"op":"spawn","id":"g","monster":"地精"},{"op":"start_combat","actors":["hero","g"],"positions":{"hero":0,"g":15}}])
        with self.assertRaises(ValueError): rules.apply(s,[{"op":"attack","target":"g","weapon":"长剑"}])
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"move","feet":10},{"op":"attack","target":"g","weapon":"长剑"}])
        with self.assertRaises(ValueError): rules.apply(s,[{"op":"attack","target":"g","weapon":"长剑"}])
        rules.apply(s,[{"op":"turn"}])
        self.assertEqual(s["combat"]["index"],1)

    def test_death_replacement(self):
        s=rules.initial(); c=make(s); first=c["id"]
        record={"id":"dmg:p1:1","kind":"dmg","title":"陷阱"}
        rules.apply(s,[{"op":"ruling","target":"hero","kind":"damage","source":record["id"],"dice":"10","reason":"未能避开陷阱"}],[record])
        self.assertEqual(s["party"]["hero"]["status"],"dying")
        with patch("engine.checks.dice",return_value=1):
            rules.apply(s,[{"op":"death_save"},{"op":"death_save"}])
        self.assertEqual(s["party"]["hero"]["status"],"dead")
        c2=make(s,"战士")
        self.assertNotEqual(first,c2["id"])
        self.assertEqual(s["fallen"][0]["id"],first)
        take={"op":"recover","from_id":first,"item":"法术书","quantity":1,"reason":"在同伴指引下回到坟墓所在处"}
        rules.apply(s,[take])
        self.assertEqual(s["fallen"][0]["inventory"]["法术书"],0)
        self.assertEqual(s["party"]["hero"]["inventory"]["法术书"],1)
        with self.assertRaises(ValueError): rules.apply(s,[take])

    def test_kill_outside_combat_and_private_ruling(self):
        s=rules.initial();make(s);make(s,"战士","companion")
        rules.apply(s,[{"op":"spawn","id":"g1","monster":"地精"},{"op":"start_combat","actors":["hero","companion","g1"]},{"op":"end_combat"}])
        rules.apply(s,[{"op":"spawn","id":"g2","monster":"地精"}])
        src={"id":"campaign:L1:1","kind":"campaign","title":"幕后秘密"}
        outcome=rules.apply(s,[{"op":"ruling","source":src["id"],"kind":"damage","target":"g2","actor":"hero","dice":"9","reason":"落石"}],[src])
        self.assertEqual(s["party"]["hero"]["xp"],50)
        self.assertEqual(s["party"]["companion"]["xp"],0)
        self.assertNotIn("幕后秘密"," ".join(outcome))
        out=rules.apply(s,[{"op":"effect","actor":"g1","name":"未发现的变化","source":src["id"],"reason":"藏在洞壁后","minutes":5,"hidden":True}],[src])
        self.assertEqual(out,[]);self.assertTrue(s["rolls"][-1]["hidden"])

    def test_core_class_progressions(self):
        for job in CLASS:
            s=rules.initial();make(s,job)
            for n in range(2,21):
                card=s["party"]["hero"];card["xp"]=355000
                asc=sorted(card["abilities"],key=card["abilities"].get)[:2]
                rules.apply(s,[{"op":"level","asi":asc}])
                c=s["party"]["hero"]
                self.assertEqual(c["level"],n);self.assertEqual(len(c["features"]),n)
                self.assertTrue(all(0<=x<=y for x,y in zip(c["slots"],c["slot_max"])))
        self.assertFalse(set.union(*[set(p) for p in tables()[0].values()])-set(spell_details()))


if __name__=="__main__":
    unittest.main()


