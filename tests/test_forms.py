import copy
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from dm import campaign
from engine import rules as r
from tools import audit_spell_capabilities as audit


def wizard():
    s=audit.fresh("法师")
    for _ in range(5):audit.level(s)
    return audit.build({("法师",7):s},"法师",4,"变形术")


def morph(s,target="hero",form="狼",**kw):
    return r.apply(s,[{"op":"cast","spell":"变形术","target":target,"form":form,**kw}])


class FormsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start=wizard()

    def setUp(self):
        self.s=copy.deepcopy(self.start)

    def test_assassin_acrobatics_uses_printed_bonus_with_both_translations(self):
        from dm import check_request
        r.apply(self.s,[dict(op="spawn",id="npc",monster="刺客")])
        for skill in ("特技","体操","杂技"):
            with self.subTest(skill=skill),patch("engine.checks.dice",return_value=9):
                self.assertEqual(check_request.intent(f"请做一次敏捷（{skill}）检定"),"current")
                r.apply(self.s,[dict(op="check",actor="npc",skill=skill,ability="dex",dc=15)])
                roll=self.s["rolls"][-1]
                self.assertEqual((roll["modifier"],roll["total"],roll["success"]),(6,15,True))

    def test_animal_shapes_two_willing_creatures_and_reversion(self):
        caster=audit.fresh("德鲁伊")
        while r.actor(caster,"hero")["level"]<15:audit.level(caster)
        s=audit.build({("德鲁伊",15):caster},"德鲁伊",8,"动物形态")
        for key in ("a","b"):r.apply(s,[{"op":"spawn","monster":"地精","id":key}])
        place=s.setdefault("scene_location","营地")
        s.setdefault("scene_positions",{}).setdefault(place,{}).update(hero=0,a=10,b=30)
        op=dict(op="cast",spell="动物形态",targets=["a","b"],willing_targets=["a","b"],forms={"a":"狼","b":"大象"})
        before=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[op])
        self.assertEqual(s,before)
        op["forms"]["b"]="棕熊"
        r.apply(s,[op])
        for key in ("a","b"):
            c=r.actor(s,key)
            self.assertEqual(c["species"],op["forms"][key])
            for ability in ("int","wis","cha"):self.assertEqual(r.mod(c,ability),r.mod(r.actor(before,key),ability))
        deadline=r.actor(s,"hero")["concentration_until"]
        slots=r.actor(s,"hero")["slots"][:]
        change={"op":"switch_animal_shapes","targets":["a"],"forms":{"a":"棕熊"}}
        battle=copy.deepcopy(s)
        r.apply(battle,[{"op":"start_combat","actors":["hero","a","b"]}])
        combat=battle["combat"]
        combat["index"]=combat["order"].index("a")
        with self.assertRaisesRegex(ValueError,"还未轮到"):
            r.apply(battle,[change])
        battle["combat"]["index"]=battle["combat"]["order"].index("hero")
        both={"op":"switch_animal_shapes","targets":["a","b"],"forms":{"a":"棕熊","b":"狼"}}
        r.apply(battle,[both])
        self.assertEqual([r.forms.active(r.actor(battle,k))["name"] for k in ("a","b")],["棕熊","狼"])
        self.assertEqual(r.turn_budget(battle,"hero")["action"],0)
        with self.assertRaisesRegex(ValueError,"本回合该类行动已用"):
            r.apply(battle,[{"op":"switch_animal_shapes","targets":["b"],"forms":{"b":"棕熊"}}])
        r.apply(s,[change])
        self.assertEqual(r.actor(s,"a")["species"],"棕熊")
        self.assertEqual(len(r.actor(s,"a")["form_state"]["layers"]),1)
        self.assertEqual(r.actor(s,"hero")["slots"],slots)
        self.assertEqual(r.actor(s,"hero")["concentration_until"],deadline)
        unchanged=copy.deepcopy(s)
        with self.assertRaises(ValueError):r.apply(s,[change])
        self.assertEqual(s,unchanged)
        s=json.loads(json.dumps(s))
        bear=r.actor(s,"a")
        normal_hp=r.actor(before,"a")["hp"]
        r.harm(s,"a",bear["hp"]+2,[])
        self.assertFalse(r.forms.active(bear))
        self.assertEqual(bear["hp"],normal_hp-2)
        self.assertEqual(r.forms.active(r.actor(s,"b"))["name"],"棕熊")
        self.assertEqual(r.actor(s,"hero")["concentration_until"],deadline)
        unchanged=copy.deepcopy(s)
        with self.assertRaises(ValueError):
            r.apply(s,[{"op":"switch_animal_shapes","targets":["b","a"],"forms":{"b":"狼","a":"狼"}}])
        self.assertEqual(s,unchanged)
        r.apply(s,[{"op":"end_concentration"}])
        self.assertEqual(r.actor(s,"a")["hp"],normal_hp-2)
        for key in ("a","b"):
            self.assertEqual(r.actor(s,key)["abilities"],r.actor(before,key)["abilities"])

    def test_self_real_spell_stats_restore_gear_and_sheet(self):
        s=self.s;c=s["party"]["hero"];c.update(hp=9,alignment="中立善良",personality="怕水")
        before=copy.deepcopy(c)
        morph(s,form="巨猿")
        c=s["party"]["hero"]
        self.assertEqual((c["name"],c["alignment"],c["personality"]),(before["name"],"中立善良","怕水"))
        self.assertEqual((c["hp"],c["max_hp"],c["ac"],c["abilities"]["int"],c["abilities"]["cha"]),(157,157,12,7,7))
        self.assertFalse(c["inventory"]);self.assertFalse(c["spellbooks"]);self.assertFalse(c["feats"])
        view=campaign.public_party(s)["hero"]
        self.assertEqual(view["form"]["normal_hp"],9);self.assertNotIn("form_state",view)
        self.assertEqual(view["form"]["attacks"],["拳击","掷石"])
        for op in ({"op":"cast","spell":"火焰箭"},{"op":"equip","main":"匕首"},
                   {"op":"use","name":"使用物件"},{"op":"check","requires_speech":True,"ability":"cha","dc":10}):
            with self.subTest(op=op),self.assertRaises(ValueError):r.apply(s,[op])
        restored=json.loads(json.dumps(s,ensure_ascii=False))
        r.apply(restored,[{"op":"end_concentration"}])
        c=restored["party"]["hero"]
        for key in ("hp","ac","abilities","class","race","hands","armor","inventory","spells","traits","resources","spellbooks","max_hp"):
            self.assertEqual(c[key],before[key],key)
        self.assertFalse(r.forms.active(c));self.assertEqual(sum(c["slots"]),sum(before["slots"])-1)

    def test_phb_cr_monster_shapechanger_zero_save_visibility_and_rollback(self):
        s=self.s
        r.apply(s,[{"op":"spawn","id":"g","monster":"地精"},{"op":"spawn","id":"w","monster":"狼人"}])
        for target,form in (("g","巨猿"),("hero","地精"),("hero","虚构野兽")):
            snapshot=copy.deepcopy(s)
            with self.subTest(form=form),self.assertRaises(ValueError):morph(s,target,form)
            self.assertEqual(s,snapshot)
        s["enemies"]["g"]["conditions"]=["隐形"]
        with self.assertRaisesRegex(ValueError,"看见"):morph(s,"g")
        s["enemies"]["g"]["conditions"]=[]
        for mode in ("shapechanger","zero","save","failed"):
            with self.subTest(mode=mode):
                state=copy.deepcopy(s);target="w" if mode=="shapechanger" else "g"
                if mode=="zero":state["enemies"][target]["hp"]=0
                before=sum(state["party"]["hero"]["slots"])
                with patch("engine.checks.dice",return_value=1 if mode=="failed" else 20):morph(state,target)
                self.assertEqual(sum(state["party"]["hero"]["slots"]),before-1)
                self.assertEqual(bool(r.forms.active(state["enemies"][target])),mode=="failed")
                self.assertEqual(len(state["rolls"]),int(mode in {"failed","save"}))
        snapshot=copy.deepcopy(s)
        with self.assertRaises(ValueError):
            r.apply(s,[{"op":"cast","spell":"变形术","target":"hero","form":"狼"},{"op":"equip","main":"匕首"}])
        self.assertEqual(s,snapshot)

    def test_polymorph_requires_perceivable_target_before_spending_slot(self):
        s=self.s
        r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        hero=s["party"]["hero"]
        hero.update(blindsight=10)
        hero["traits"].append("回声定位")
        s["enemies"]["g"]["conditions"].append("隐形")
        s["scene_location"]="大厅"
        s["scene_positions"]={"大厅":{"hero":0,"g":10}}
        for distance,deaf,concealed in ((11,False,False),(10,True,False),(10,False,True)):
            branch=copy.deepcopy(s)
            branch["scene_positions"]["大厅"]["g"]=distance
            if deaf:branch["party"]["hero"]["conditions"].append("耳聋")
            branch["enemies"]["g"]["concealed"]=concealed
            before=copy.deepcopy(branch)
            with self.subTest(distance=distance,deaf=deaf,concealed=concealed),self.assertRaisesRegex(ValueError,"看见"):
                morph(branch,"g",willing=True)
            self.assertEqual(before,branch)
        morph(s,"g",willing=True)
        self.assertTrue(r.forms.active(s["enemies"]["g"]))

    def test_hp_overflow_death_no_xp_until_original_dies(self):
        for amount,expected,status in [(10,1,"alive"),(11,7,"alive"),(15,3,"alive"),(18,0,"dead")]:
            with self.subTest(amount=amount):
                s=copy.deepcopy(self.s)
                r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}]);base=s["party"]["hero"]["xp"]
                morph(s,"g",willing=True)
                r.harm(s,"g",amount,[],"hero")
                self.assertEqual((s["enemies"]["g"]["hp"],s["enemies"]["g"]["status"]),(expected,status))
                self.assertEqual(s["party"]["hero"]["xp"]-base,50 if status=="dead" else 0)
        s=self.s;s["party"]["hero"]["hp"]=5;morph(s,form="猫")
        r.harm(s,"hero",8,[])
        self.assertEqual((s["party"]["hero"]["hp"],s["party"]["hero"]["status"]),(0,"dying"))

    def test_expiration_concentration_and_natural_attack(self):
        s=self.s
        r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        morph(s,form="巨猿")
        with patch("engine.checks.dice",side_effect=lambda n: 16 if n==20 else 2):
            r.apply(s,[{"op":"attack","target":"g","weapon":"拳击"}])
        self.assertEqual(s["enemies"]["g"]["status"],"dead")
        clock=json.loads(json.dumps(s));r.apply(clock,[{"op":"advance","minutes":60}])
        self.assertFalse(r.forms.active(clock["party"]["hero"]))
        with patch("engine.checks.dice",return_value=1):r.harm(s,"hero",2,[])
        self.assertFalse(r.forms.active(s["party"]["hero"]))
        with self.assertRaisesRegex(ValueError,"怪物动作"):
            clock=copy.deepcopy(self.start)
            r.apply(clock,[{"op":"spawn","id":"g","monster":"地精"}]);morph(clock)
            r.apply(clock,[{"op":"attack","target":"g","weapon":"巨剑"}])

    def test_two_casters_previous_form_hp_and_original_reappear(self):
        s=self.s
        other=copy.deepcopy(s["party"]["hero"]);other.update(id="other",name="另一位法师")
        s["party"]["companion"]=other
        r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        morph(s,"g",willing=True);r.harm(s,"g",2,[])
        morph(s,"g",form="猫",actor="companion",willing=True)
        restored=json.loads(json.dumps(s))
        r.apply(restored,[{"op":"end_concentration","actor":"hero"}])
        self.assertEqual(restored["enemies"]["g"]["hp"],2)
        r.apply(restored,[{"op":"end_concentration","actor":"companion"}])
        self.assertEqual(restored["enemies"]["g"]["hp"],7)
        r.harm(s,"g",4,[])
        self.assertEqual((r.forms.active(s["enemies"]["g"])["name"],s["enemies"]["g"]["hp"]),("狼",7))
        r.apply(s,[{"op":"end_concentration"}]);self.assertEqual(s["enemies"]["g"]["hp"],7)

    def test_entire_book_singular_beast_blocks_include_cr_and_scores(self):
        text=next(Path(r.__file__).parents[1].glob("怪物*.md")).read_text("utf-8-sig")
        records=[]
        for chunk in re.split(r"(?m)(?=^>## )",text)[1:]:
            lines=chunk.splitlines()
            if (len(lines)<3 or not re.match(r"^>\*[^,*，]+型\s*野兽\s*[,，;；]",lines[2])
                    or "swarm" in lines[1].lower()):continue
            records.append(lines[0][4:].strip())
        self.assertGreaterEqual(len(records),90)
        for name in records:
            with self.subTest(name=name):
                p=r.forms.profile(name)
                self.assertEqual(set(p["abilities"]),set(r.ABILITIES))
                self.assertTrue(p["ref"] and p["hp"]>0 and p["ac"]>0)
        self.assertEqual(r.forms.profile("飞蛇")["attacks"][0]["damage"],"1")
        self.assertEqual(r.forms.block("耶米克")[3],"1/4")

    def test_death_exhaustion_darkness_and_worn_item(self):
        s=self.s;c=s["party"]["hero"];c["worn_magic"]={"戒指":{"save":2,"requires_attunement":False}}
        c["inventory"]["戒指"]=1;normal=c["max_hp"]
        with patch.object(r.exploration_magic,"dark_line",return_value=True),self.assertRaisesRegex(ValueError,"看见"):morph(s)
        morph(s);c=s["party"]["hero"]
        self.assertEqual(r.book_actions.magic_bonus(c,"save"),0)
        src={"id":"phb:p291:1","kind":"phb","title":"玩家手册 第291页"}
        condition={"op":"ruling","kind":"condition","name":"力竭","source":src["id"],"reason":"积劳成疾","levels":4}
        r.apply(s,[condition],[src])
        self.assertEqual(s["party"]["hero"]["max_hp"],5)
        r.apply(s,[{"op":"end_concentration"}])
        self.assertEqual(s["party"]["hero"]["max_hp"],normal//2)
        c=s["party"]["hero"]
        self.assertEqual(r.book_actions.magic_bonus(c,"save"),2)
        s=copy.deepcopy(self.start);morph(s)
        r.apply(s,[{**condition,"levels":6}],[src])
        c=s["party"]["hero"];self.assertEqual((c["status"],c["hp"]),("dead",0));self.assertFalse(r.forms.active(c))

    def test_beast_speeds_and_prone_attack_work_in_combat(self):
        s=self.s;r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}]);s["enemies"]["g"].update(hp=45,max_hp=45)
        morph(s,form="蝙蝠")
        with patch("engine.checks.dice",side_effect=[20,1]):
            r.apply(s,[{"op":"start_combat","actors":["hero","g"]}])
        r.apply(s,[{"op":"move","mode":"fly","feet":25}])
        self.assertEqual(s["combat"]["budgets"]["hero"]["feet"],5)
        r.apply(s,[{"op":"end_concentration"}])
        self.assertEqual(s["combat"]["budgets"]["hero"]["feet"],5)
        s=copy.deepcopy(self.start);r.apply(s,[{"op":"spawn","id":"g","monster":"地精"}])
        s["enemies"]["g"].update(hp=45,max_hp=45);morph(s)
        with patch("engine.checks.dice",side_effect=[17,2,3,1]):r.apply(s,[{"op":"attack","weapon":"啃咬","target":"g"}])
        self.assertIn("倒地",r.effects.effect_names(s["enemies"]["g"]))


if __name__=="__main__":unittest.main()
