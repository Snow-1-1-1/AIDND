import unittest
from unittest.mock import patch
from engine import rules
from engine import rules_effects as effects
from dm import player_catalog


class OngoingSpells(unittest.TestCase):
    def setUp(self):
        self.state=rules.initial()
        rules.apply(self.state,[{"op":"create","name":"宁","race":"人类","class":"法师","background":"智者"},
                                {"op":"create","actor":"companion","name":"骊","race":"人类","class":"牧师","background":"侍僧"},
                                {"op":"spawn","id":"g","monster":"地精"}])
        self.state["scene_location"]="营地"
        self.state["scene_positions"]={"营地":{"hero":0,"companion":5,"g":15}}
        for who,spells in (("hero",["护盾术","魔法飞弹","加速术","隐形术","高等隐形术","人类定身术","法师护甲"]),
                           ("companion",["祝福术","灾祸术","神导术","虔诚护盾"])):
            c=self.state["party"][who]
            c["level"]=7;c["class_levels"][c["class"]]=7
            c["slots"]=[4,3,3,1]
            c["spells"]=c["prepared"]=spells
            c["spellbooks"][c["class"]]={"spells":spells,"prepared":spells,"domain_spells":{}}
            # The cleric has a free hand for S spells.
            c["hands"]={"main":"","off":""};c.update(armor="",shield=False);rules.recalc_ac(c)

    def cast(self,name,target,who="hero"):
        return rules.apply(self.state,[{"op":"cast","actor":who,"target":target,"spell":name}])

    def combat(self):
        ids=["hero","companion","g"]
        self.state["combat"]={"active":True,"round":1,"actors":ids,"order":ids[:],"index":0,
                              "positions":dict.fromkeys(ids,0),"budgets":{k:rules.budget_for(rules.actor(self.state,k)) for k in ids}}

    def test_hold_monster_has_no_effect_on_undead(self):
        rules.apply(self.state,[{"op":"spawn","monster":"骷髅","id":"s"}])
        self.state["scene_positions"]["营地"]["s"]=30
        with self.assertRaisesRegex(ValueError,"类人生物"):self.cast("人类定身术","s")
        hero=rules.actor(self.state,"hero")
        rules.build.innate(hero,"怪物定身术",5,"int","测试授予")
        with patch("engine.checks.dice",side_effect=AssertionError("无效目标无需豁免")):
            out=self.cast("怪物定身术","s")
        self.assertIn("无效","".join(out))
        self.assertNotIn("麻痹",effects.effect_names(rules.actor(self.state,"s")))

    def test_hold_monster_uses_the_targets_current_creature_type(self):
        unit=rules.actor(self.state,"g")
        unit["creature_type"]="不死生物"
        rules.build.innate(rules.actor(self.state,"hero"),"怪物定身术",5,"int","测试授予")
        with patch("engine.checks.dice",side_effect=AssertionError("无效目标无需豁免")):
            out=self.cast("怪物定身术","g")
        self.assertIn("无效","".join(out))
        self.assertNotIn("麻痹",effects.effect_names(rules.actor(self.state,"g")))
        with patch.object(rules.forms,"active",return_value={"type":"元素生物"}):
            self.assertEqual(rules.spell_hits.current_creature_type(unit),"元素生物")

    def test_humanoid_only_spells_respect_explicit_party_and_monster_types(self):
        import copy
        rules.build.innate(rules.actor(self.state,"hero"),"魅惑人类",1,"int","测试授予")
        for target in ("companion","g"):
            rules.actor(self.state,target)["creature_type"]="精类生物"
            for spell in ("人类定身术","魅惑人类"):
                with self.subTest(target=target,spell=spell):
                    before=copy.deepcopy(self.state)
                    with self.assertRaisesRegex(ValueError,"类人生物"):self.cast(spell,target)
                    self.assertEqual(before,self.state)

    def test_magic_missile_range_from_implicit_origin(self):
        points=self.state["scene_positions"]["营地"]
        points.pop("hero")
        points["g"]=[0,0,121]
        self.assertEqual(rules.distance(self.state,"g","hero"),121)
        slots=rules.actor(self.state,"hero")["slots"][:]
        with self.assertRaisesRegex(ValueError,"距离|射程"):self.cast("魔法飞弹","g")
        self.assertEqual(rules.actor(self.state,"hero")["slots"],slots)
        points["g"]=[0,0,120]
        with patch("engine.checks.dice",return_value=1):self.cast("魔法飞弹","g")
        self.assertLess(rules.actor(self.state,"g")["hp"],rules.actor(self.state,"g")["max_hp"])

    def test_magic_missile_checks_every_recipient_before_rolling(self):
        import copy
        op={"op":"cast","spell":"魔法飞弹","targets":["g","g","companion"]}
        for obstacle in ("隐形","全身掩护"):
            with self.subTest(obstacle=obstacle):
                state=copy.deepcopy(self.state)
                if obstacle=="隐形":rules.actor(state,"companion")["conditions"].append(obstacle)
                cast={**op,"cover":{"companion":"total" if obstacle=="全身掩护" else "none"}}
                before=copy.deepcopy(state)
                with patch("engine.checks.dice",side_effect=AssertionError("非法目标不掷骰")):
                    with self.assertRaisesRegex(ValueError,"看见|掩护"):rules.apply(state,[cast])
                self.assertEqual(state,before)
        before=[rules.actor(self.state,t)["hp"] for t in ("g","companion")]
        with patch("engine.checks.dice",return_value=1):rules.apply(self.state,[op])
        self.assertEqual([hp-rules.actor(self.state,t)["hp"] for hp,t in zip(before,("g","companion"))],[4,2])

    def test_bless_and_bane_check_each_target_from_caster_in_3d(self):
        import copy
        for spell in ("祝福术","灾祸术"):
            with self.subTest(spell=spell):
                state=copy.deepcopy(self.state)
                positions=state["scene_positions"]["营地"]
                positions.update(companion=0,hero=[0,0,-30],g=[0,0,31])
                op={"op":"cast","actor":"companion","spell":spell,"targets":["hero","g"]}
                before=copy.deepcopy(state)
                with self.assertRaises(ValueError):rules.apply(state,[op])
                self.assertEqual(state,before)
                positions["g"]=[0,0,30]
                caster=rules.actor(state,"companion")
                caster["conditions"].append("目盲")
                if spell=="灾祸术":
                    before=copy.deepcopy(state)
                    with self.assertRaisesRegex(ValueError,"看见"):rules.apply(state,[op])
                    self.assertEqual(state,before)
                    caster["conditions"].remove("目盲")
                with patch("engine.checks.dice",return_value=1):rules.apply(state,[op])
                for target in ("hero","g"):
                    self.assertIn(spell,effects.effect_names(rules.actor(state,target)))

    def test_bless_save_modifier_and_immediate_replacement(self):
        self.cast("祝福术","hero","companion")
        with patch("engine.checks.dice",side_effect=[4,10]):
            p,_=rules.d20(self.state,[],"保持平衡",0,13,actor_key="hero",save_ability="dex")
        self.assertTrue(p)
        self.assertEqual([("祝福术",4)],self.state["rolls"][-1]["extra"])
        self.cast("虔诚护盾","hero","companion")
        self.assertNotIn("祝福术",effects.effect_names(rules.actor(self.state,"hero")))
        self.assertIn("虔诚护盾",dict(rules.ac_components(rules.actor(self.state,"hero"))))
        rules.apply(self.state,[{"op":"end_concentration","actor":"companion"}])
        self.assertNotIn("虔诚护盾",effects.effect_names(rules.actor(self.state,"hero")))

    def test_haste_restricted_extra_attack_and_lethargy(self):
        self.combat();self.cast("加速术","companion")
        self.assertEqual(player_catalog.view(rules.actor(self.state,"companion"))["effective_speed"],60)
        self.assertEqual(rules.actor(self.state,"companion")["ac"],10+rules.mod(rules.actor(self.state,"companion"),"dex")+2)
        rules.apply(self.state,[{"op":"turn"}])
        b=self.state["combat"]["budgets"]["companion"]
        self.assertEqual((b["feet"],b["haste"]),(60,1))
        with self.assertRaises(ValueError):
            rules.apply(self.state,[{"op":"use","actor":"companion","action":"haste","name":"施法"}])
        rules.apply(self.state,[{"op":"use","actor":"companion","action":"haste","name":"疾行"}])
        self.assertEqual(self.state["combat"]["budgets"]["companion"]["feet"],120)
        with patch("engine.checks.dice",return_value=1):rules.harm(self.state,"hero",2,[],"g")
        self.assertFalse(rules.actor(self.state,"hero")["concentration"])
        self.assertEqual(effects.speed(rules.actor(self.state,"companion")),0)
        for _ in range(4):rules.next_turn(self.state,[])
        self.assertEqual(effects.speed(rules.actor(self.state,"companion")),30)

    def test_invisibility_breaks_after_attack_and_not_on_passive_check(self):
        self.cast("隐形术","companion")
        with patch("engine.checks.dice",return_value=6):
            rules.apply(self.state,[{"op":"check","actor":"companion","ability":"dex","dc":12}])
            self.assertIn("隐形术",effects.effect_names(rules.actor(self.state,"companion")))
            rules.d20(self.state,[],"试射",0,19,attack=True,actor_key="companion",target_key="g")
        self.assertEqual([6,6],self.state["rolls"][-1]["faces"])
        self.assertNotIn("隐形术",effects.effect_names(rules.actor(self.state,"companion")))
        self.assertFalse(rules.actor(self.state,"hero")["concentration"])
        self.cast("高等隐形术","companion")
        rules.d20(self.state,[],"试射",0,19,attack=True,actor_key="companion",target_key="g")
        self.assertIn("高等隐形术",effects.effect_names(rules.actor(self.state,"companion")))

    def test_shield_reacts_to_original_roll_and_stops_missiles(self):
        self.combat()
        self.cast("护盾术","hero")
        c=rules.actor(self.state,"hero");old=c["ac"]; slots=c["slots"][0]
        self.assertEqual(slots,4)
        with patch("engine.checks.dice",return_value=old):
            success,_=rules.d20(self.state,[],"命中测试",0,old,attack=True,actor_key="g",target_key="hero")
        self.assertFalse(success);self.assertEqual(c["ac"],old+5)
        self.assertEqual(c["slots"][0],slots-1)
        hp=c["hp"]
        self.cast("魔法飞弹","hero")
        self.assertEqual(rules.actor(self.state,"hero")["hp"],hp)
        for _ in range(3):rules.next_turn(self.state,[])
        self.assertEqual(rules.actor(self.state,"hero")["ac"],old)

    def test_evoker_adds_intelligence_to_one_shared_missile_roll(self):
        hero=rules.actor(self.state,"hero")
        hero["subclass_features"]["法师"]=["强效塑能"]
        hero["abilities"]["int"]=18
        for enabled,expected in ((True,18),(False,6)):
            target=rules.actor(self.state,"g")
            target.update(hp=40,max_hp=40)
            with patch("engine.checks.dice",return_value=1):
                out=rules.apply(self.state,[{"op":"cast","spell":"魔法飞弹","target":"g","empowered_evocation":enabled}])
            self.assertEqual(rules.actor(self.state,"g")["hp"],40-expected)
            self.assertEqual(sum("强效塑能" in line for line in out),int(enabled))

    def test_damage_save_for_illusion_does_not_gain_spell_save_advantage(self):
        for feature in ("法术抗性","咒法专注"):
            with self.subTest(feature=feature):
                self.cast("隐形术","companion")
                hero=rules.actor(self.state,"hero")
                hero["subclass_features"]["法师"]=[feature]
                with patch("engine.checks.dice",side_effect=[1]):
                    rules.harm(self.state,"hero",2,[],"g",damage_type="力场",spell=True)
                self.assertFalse(hero["concentration"])
                self.assertEqual(self.state["rolls"][-1]["faces"],[1])

    def test_abjurer_spell_resistance_against_missiles_and_hold(self):
        target=rules.actor(self.state,"companion")
        target.setdefault("subclass_features",{})["法师"]=["法术抗性"]
        target["resistances"].append("力场")
        hp=target["hp"]
        with patch("engine.checks.dice",return_value=2):
            out=self.cast("魔法飞弹","companion")
        self.assertIn("法术抗性","".join(out))
        self.assertEqual(rules.actor(self.state,"companion")["hp"],hp-4)
        with patch("engine.checks.dice",side_effect=[1,20]):
            self.cast("人类定身术","companion")
        self.assertEqual(self.state["rolls"][-1]["faces"],[1,20])
        self.assertNotIn("麻痹",effects.effect_names(rules.actor(self.state,"companion")))

    def test_split_missiles_trigger_one_shield_for_its_recipient_only(self):
        self.combat()
        self.cast("护盾术","hero")
        hero=rules.actor(self.state,"hero")
        hp,slots=hero["hp"],hero["slots"][0]
        goblin_hp=rules.actor(self.state,"g")["hp"]
        op={"op":"cast","spell":"魔法飞弹","targets":["hero","g","hero"]}
        with patch("engine.checks.dice",return_value=1):
            out=rules.apply(self.state,[op])
        hero=rules.actor(self.state,"hero")
        self.assertEqual((hero["hp"],hero["slots"][0]),(hp,slots-2))
        self.assertIn("护盾术",effects.effect_names(hero))
        self.assertEqual(rules.actor(self.state,"g")["hp"],goblin_hp-2)
        self.assertIn("挡下了 2 枚魔法飞弹","".join(out))
        self.assertIn("1 枚魔法飞弹命中","".join(out))

    def test_dragon_uses_printed_saves_for_hold_recovery_and_concentration(self):
        rules.apply(self.state,[{"op":"spawn","id":"dragon","monster":"成年红龙"}])
        dragon=rules.actor(self.state,"dragon")
        dragon["effects"].append(dict(name="麻痹",source="怪物定身术",caster_id="hero",repeat_dc=15,repeat_ability="wis"))
        with patch("engine.checks.dice",return_value=8):
            effects.before_turn_end(self.state,"dragon",[])
        self.assertNotIn("麻痹",effects.effect_names(dragon))
        self.assertEqual(self.state["rolls"][-1]["total"],15)
        dragon["concentration"]="祝福术"
        with patch("engine.checks.dice",return_value=1):
            rules.harm(self.state,"dragon",20,[])
        self.assertEqual(dragon["concentration"],"祝福术")
        self.assertEqual(self.state["rolls"][-1]["total"],14)

    def test_bane_save_and_repeat_hold_save(self):
        with patch("engine.checks.dice",return_value=1):self.cast("灾祸术","g","companion")
        self.assertIn("灾祸术",effects.effect_names(rules.actor(self.state,"g")))
        with patch("engine.checks.dice",side_effect=[3,14]):
            ok,_=rules.d20(self.state,[],"目标豁免",0,12,actor_key="g",save_ability="wis")
        self.assertFalse(ok)
        with patch("engine.checks.dice",return_value=1):self.cast("人类定身术","g")
        self.assertIn("麻痹",effects.effect_names(rules.actor(self.state,"g")))
        with patch("engine.checks.dice",side_effect=[1,20]):effects.before_turn_end(self.state,"g",[])
        self.assertNotIn("麻痹",effects.effect_names(rules.actor(self.state,"g")))

    def test_upcast_hold_targets_recover_independently(self):
        rules.apply(self.state,[{"op":"spawn","id":"h","monster":"地精","name":"灰耳"}])
        points=self.state["scene_positions"]["营地"]
        points["h"]=[15,0,31]
        cast={"op":"cast","spell":"人类定身术","targets":["g","h"],"rank":3}
        slots=rules.actor(self.state,"hero")["slots"][:]
        with self.assertRaisesRegex(ValueError,"30尺"):rules.apply(self.state,[cast])
        self.assertEqual(rules.actor(self.state,"hero")["slots"],slots)
        points["h"]=[15,0,30]
        with patch("engine.checks.dice",return_value=1):rules.apply(self.state,[cast])
        hero=rules.actor(self.state,"hero")
        self.assertEqual(hero["slots"][2],slots[2]-1)
        for target in ("g","h"):self.assertIn("麻痹",effects.effect_names(rules.actor(self.state,target)))
        with patch("engine.checks.dice",return_value=20):effects.before_turn_end(self.state,"h",[])
        self.assertNotIn("麻痹",effects.effect_names(rules.actor(self.state,"h")))
        self.assertIn("麻痹",effects.effect_names(rules.actor(self.state,"g")))
        self.assertEqual(hero["concentration"],"人类定身术")
        effects.stop_concentration(self.state,"hero",[])
        self.assertNotIn("麻痹",effects.effect_names(rules.actor(self.state,"g")))

    def test_hold_requires_distinct_targets_in_range_from_scene_origin(self):
        self.state["scene_positions"]["营地"].pop("hero")
        hero=rules.actor(self.state,"hero")
        rules.build.innate(hero,"怪物定身术",5,"int","测试授予")
        for spell,limit in (("人类定身术",60),("怪物定身术",90)):
            with self.subTest(spell=spell):
                points=self.state["scene_positions"]["营地"]
                points["g"]=[0,0,limit+1]
                with self.assertRaisesRegex(ValueError,"距离"):self.cast(spell,"g")
                with self.assertRaisesRegex(ValueError,"不同"):
                    rules.apply(self.state,[{"op":"cast","spell":spell,"targets":["g","g"]}])
                points["g"]=[0,0,limit]
                with patch("engine.checks.dice",return_value=1):self.cast(spell,"g")
                self.assertIn("麻痹",effects.effect_names(rules.actor(self.state,"g")))

    def test_hold_person_and_monster_on_a_polymorphed_humanoid(self):
        from tests.test_forms import wizard, morph
        from tests.test_rules import make
        state=wizard()
        make(state,"法师",role="companion",name="明灯")
        rules.apply(state,[{"op":"spawn","id":"g","monster":"地精"}])
        state["scene_location"]="营地"
        state["scene_positions"]={"营地":{"hero":0,"companion":5,"g":15}}
        morph(state,target="g",form="猫",willing=True)
        caster=rules.actor(state,"companion")
        for spell,rank in (("人类定身术",2),("怪物定身术",5)):
            rules.build.innate(caster,spell,rank,"int","测试授予")
        with self.assertRaisesRegex(ValueError,"类人生物"):
            rules.apply(state,[{"op":"cast","actor":"companion","spell":"人类定身术","target":"g"}])
        with patch("engine.checks.dice",return_value=1):
            rules.apply(state,[{"op":"cast","actor":"companion","spell":"怪物定身术","target":"g"}])
        self.assertTrue(rules.forms.active(rules.actor(state,"g")))
        self.assertIn("麻痹",effects.effect_names(rules.actor(state,"g")))

    def test_magic_bonus_requires_ownership_wear_and_attunement(self):
        card=rules.actor(self.state,"hero")
        base=card["ac"]
        card["inventory"]["防御戒指"]=1
        card["worn_magic"]={"防御戒指":{"AC":1,"save":1,"requires_attunement":True}}
        from dm.player_catalog import view
        def ring_row():
            return next(row for row in view(card)["equipment_view"]["items"] if row["name"]=="防御戒指")
        self.assertEqual(ring_row()["attunement"],"尚未同调")
        self.assertIn("同调后生效",ring_row()["wear_bonus"])
        rules.recalc_ac(card);self.assertEqual(card["ac"],base)
        card["attuned"]=["防御戒指"]
        rules.recalc_ac(card);self.assertEqual(card["ac"],base+1)
        with patch("engine.checks.dice",return_value=10):
            self.assertTrue(rules.d20(self.state,[],"检验",0,11,actor_key="hero",save_ability="dex")[0])
        ring=ring_row()
        self.assertEqual((ring["attunement"],ring["wear_bonus"]),("已同调","AC +1、豁免 +1（已生效）"))
        self.assertEqual(ring["equipped"],["已佩戴"])
        rules.apply(self.state,[{"op":"item","item":"防御戒指","quantity":-1,"reason":"将戒指交给同伴"}])
        card=rules.actor(self.state,"hero")
        self.assertNotIn("防御戒指",card["worn_magic"])
        self.assertEqual(card["ac"],base)
        rules.apply(self.state,[{"op":"item","item":"防御戒指","quantity":1,"reason":"同伴将戒指还到我的背包"}])
        self.assertEqual(rules.actor(self.state,"hero")["ac"],base)
        with patch("engine.checks.dice",return_value=10):
            self.assertFalse(rules.d20(self.state,[],"检验",0,11,actor_key="hero",save_ability="dex")[0])
