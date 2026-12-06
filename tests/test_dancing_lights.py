from copy import deepcopy
import json
import unittest

from adventures.lost_mine import adventure_kennel
from dm import campaign
from dm import dancing_lights_chat
from books import library
from engine import rules as r
from engine import rules_dancing_lights as lights
from dm import spell_case


def table():
    s=r.initial();s["scene_location"]=adventure_kennel.ROOM
    for role in ("hero","companion"):
        r.apply(s,[{"op":"create","actor":role,"class":"法师","race":"人类","background":"智者","name":role,
                    "spells":[lights.NAME,"法师之手","火焰箭","护盾术","法师护甲","魔法飞弹","睡眠术","侦测魔法","获得魔宠"]}])
    return s


class DancingLights(unittest.TestCase):
    def setUp(self):self.s=table()

    def apply(self,op,**d):return r.apply(self.s,[dict(op=op,**d)])
    def cast(self,points=None,shape="光球",key="hero"):
        return self.apply("cast",spell=lights.NAME,actor=key,lights=dict(form=shape,points=points or [0,10,20,30]))
    def pts(self,key="hero"):return [v["point"] for v in lights.owned(self.s,key)]
    def cansee(self):return adventure_kennel.sees(self.s,"hero",self.s["scene_location"])

    def test_actual_source_and_legal_separate_pairs(self):
        text="".join(library.read(lights.REF)["text"].split())
        for phrase in ["施法时间：1动作","120尺","磷或光榆木","一只萤火虫","专注，至多1分钟","中型类人生物","半径10尺的微光","一个附赠动作","至多60尺","20尺内","随即熄灭"]:
            self.assertIn(phrase,text)
        self.assertTrue(spell_case.has_resolver(lights.NAME))
        oldslots=self.s["party"]["hero"]["slots"][:]
        self.cast([-120,-100,100,120]);self.assertEqual(self.pts(),[-120,-100,100,120])
        self.assertEqual(self.s["party"]["hero"]["slots"],oldslots)
        self.assertEqual(self.s["minutes"],.1)
        self.assertEqual([r.exploration_magic.illumination(self.s,n) for n in (100,90,89,0)],["微光","微光","环境光","环境光"])

    def test_illegal_placement_does_not_spend_action_or_end_previous_spell(self):
        self.cast()
        for data in [dict(points=[0,5,26]),dict(points=[0]),dict(points=[0,1,2,3,4]),dict(points=[120,121]),dict(place="远处"),dict(clear_path=False),
                     dict(form=lights.HUMANOID,points=[0,0,0,0])]:
            before=deepcopy(self.s)
            with self.subTest(data=data),self.assertRaises(ValueError):self.apply("cast",spell=lights.NAME,lights=data)
            self.assertEqual(self.s,before)
        with self.assertRaises(ValueError):self.apply("book_binding",name=lights.NAME,source=lights.REF)

    def test_move_bonus_turn_and_explicit_distance(self):
        self.apply("spawn",monster="地精",id="g")
        self.apply("start_combat",actors=["hero","g"],positions={"hero":0,"g":35})
        self.s["combat"]["index"]=self.s["combat"]["order"].index("hero")
        self.cast();self.assertEqual(r.turn_budget(self.s,"hero")["action"],0)
        for vals in ([0,10,20,91],[0,10,20,41]):
            with self.assertRaises(ValueError):self.apply("dancing_lights",points=vals)
        self.apply("dancing_lights",delta=60)
        self.assertEqual(self.pts(),[60,70,80,90]);self.assertEqual(r.turn_budget(self.s,"hero")["bonus"],0)
        with self.assertRaises(ValueError):self.apply("dancing_lights",delta=0)
        self.s["combat"]["index"]=self.s["combat"]["order"].index("g")
        with self.assertRaises(ValueError):self.apply("dancing_lights",delta=0)

    def test_caster_moves_some_wink_reload_never_regenerates(self):
        self.cast([-120,-100,0,15])
        self.s["scene_positions"]={self.s["scene_location"]:{"hero":5}}
        r.exploration_magic.service(self.s,[])
        self.assertEqual(self.pts(),[-100,0,15])
        self.s=json.loads(json.dumps(self.s));self.s["scene_positions"][self.s["scene_location"]]["hero"]=0
        r.exploration_magic.service(self.s,[]);self.assertEqual(self.pts(),[-100,0,15])
        self.s["scene_positions"][self.s["scene_location"]]["hero"]=160
        r.exploration_magic.service(self.s,[]);self.assertFalse(self.pts());self.assertFalse(self.s["party"]["hero"]["concentration"])

    def test_humanoid_is_one_dim_source_no_creature_recast_and_expiry(self):
        self.cast([25],lights.HUMANOID)
        self.assertEqual(self.s["enemies"],{});self.assertEqual(self.pts(),[25])
        self.apply("dancing_lights",delta=15);self.assertEqual(self.pts(),[40])
        self.cast([0,0],"灯笼",key="companion")
        self.apply("end_concentration",actor="hero");self.assertEqual(self.pts(),[]);self.assertEqual(self.pts("companion"),[0,0])
        self.cast();self.cast([80],lights.HUMANOID);self.assertEqual(self.pts(),[80])
        self.apply("advance",minutes=1);self.assertFalse(self.pts());self.assertFalse(self.pts("companion"))

    def test_gather_lamps_requires_all_four_to_actually_arrive(self):
        self.cast([-100,-90,0,5])
        with self.assertRaises(ValueError):self.apply("dancing_lights",form=lights.HUMANOID,points=[0]*4)
        self.apply("dancing_lights",form=lights.HUMANOID,points=[-50]*4)
        self.assertEqual(self.pts(),[-50]);self.assertEqual(lights.sheet(self.s,"hero")["dancing_lights"]["shape"],lights.HUMANOID)

    def test_darkness_touching_one_radius_dispels_whole_spell_only(self):
        self.cast([85,90,115,120])
        c=self.s["party"]["companion"];b=c["spellbooks"]["法师"]
        c["level"]=c["class_levels"]["法师"]=3;b["spells"].append("黑暗术");b["prepared"].append("黑暗术")
        c["spells"].append("黑暗术");c["prepared"].append("黑暗术");c["slots"]=[4,3]
        self.apply("cast",spell="黑暗术",actor="companion",point=59)
        self.assertEqual(len(self.pts()),4)
        self.apply("dancing_lights",delta=-1);self.assertFalse(self.pts())
        self.assertFalse(self.s["party"]["hero"]["concentration"]);self.assertEqual(campaign.public_party(self.s)["companion"]["concentration"],"黑暗术")
        self.assertEqual(r.exploration_magic.illumination(self.s,59),"魔法黑暗")

    def test_devils_sight_applies_to_darkness_and_keeps_dim_light_penalty(self):
        self.cast()
        hero=self.s["party"]["hero"]
        hero.setdefault("choices",{})["魔能祈唤"]=["魔鬼视界"]
        for point,advantage in ((5,-1),(55,0)):
            self.apply("check",ability="wis",skill="察觉",sense="sight",point=point,dc=10)
            self.assertEqual(self.s["rolls"][-1]["advantage"],advantage)
        self.assertEqual(lights._cave_light(self.s,"hero",None,120),"明亮")
        self.assertEqual(lights._cave_light(self.s,"hero",None,121),"黑暗")

    def test_faerie_fire_lights_ten_feet_without_dancing_lights(self):
        place=self.s["scene_location"]
        self.s.setdefault("scene_positions",{})[place]={"hero":0,"companion":40}
        self.s["party"]["companion"]["conditions"].append("妖火")
        for point,expected in ((29,"黑暗"),(30,"微光"),(40,"微光"),(50,"微光"),(51,"黑暗")):
            with self.subTest(point=point):
                self.assertEqual(lights._cave_light(self.s,"hero",None,point),expected)
        self.s["party"]["companion"]["feats"]=["警觉"]
        for blinded,expected in ((False,1),(True,-1)):
            if blinded:self.s["party"]["hero"]["conditions"].append("目盲")
            r.d20(self.s,[],"攻击发光目标",2,14,attack=True,actor_key="hero",target_key="companion")
            self.assertEqual(self.s["rolls"][-1]["advantage"],expected)

    def test_mundane_cave_lights_without_spells(self):
        place=self.s["scene_location"]
        self.s.setdefault("scene_positions",{})[place]={"hero":0,"companion":40}
        carrier=self.s["party"]["companion"]
        for lamp,radius in (("点燃的火把",20),("点亮的提灯",30)):
            carrier["effects"]=[{"name":lamp,"until":self.s["minutes"]+1}]
            for offset,expected in ((radius,"明亮"),(radius+1,"微光"),(radius*2,"微光"),(radius*2+1,"黑暗")):
                with self.subTest(lamp=lamp,offset=offset):
                    self.assertEqual(lights._cave_light(self.s,"hero",None,40+offset),expected)
            self.apply("check",ability="wis",skill="察觉",sense="sight",point=41+radius,dc=10)
            self.assertEqual(self.s["rolls"][-1]["advantage"],-1)
            carrier=self.s["party"]["companion"]
            carrier["effects"][0]["until"]=self.s["minutes"]
            self.assertEqual(lights._cave_light(self.s,"hero",None,40),"黑暗")

    def test_current_place_and_actual_sight_no_secret_or_remote_observer(self):
        self.assertFalse(self.cansee());self.cast();self.assertTrue(self.cansee())
        check=dict(ability="wis",skill="察觉",sense="sight",point=5,dc=10)
        self.apply("check",**check);self.assertEqual(self.s["rolls"][-1]["advantage"],-1)
        self.apply("check",**{**check,"sense":"hearing"});self.assertEqual(self.s["rolls"][-1]["advantage"],0)
        self.s["party"]["hero"]["darkvision"]=60;self.apply("check",**check);self.assertEqual(self.s["rolls"][-1]["advantage"],0)
        self.s["scene_location"]="相邻岔路"
        self.assertEqual(r.exploration_magic.illumination(self.s,0),"环境光")
        self.assertFalse(lights.sheet(self.s,"hero")["dancing_lights"]["at_scene"])
        self.assertNotIn("dancing_lights",campaign.public_party(self.s)["companion"])
        with self.assertRaisesRegex(ValueError,"原处"):self.apply("dancing_lights",delta=1)

    def test_cross_darkness_both_endpoints_outside_and_covered_blocker(self):
        self.cast([-30,-30])
        shadow={"name":"黑暗术","caster":"companion","caster_uid":self.s["party"]["companion"]["id"],
                "rank":2,"place":self.s["scene_location"],"point":0,"until":10}
        self.s["party"]["companion"].update(concentration="黑暗术",concentration_until=10)
        self.s["light_sources"].append(shadow)
        self.apply("dancing_lights",delta=60);self.assertFalse(self.pts())
        self.cast([-30,-30])
        self.s["light_objects"]={"盒":{"name":"盒","place":self.s["scene_location"],"holder":None,"point":0,"covered":True}}
        next(s for s in self.s["light_sources"] if s["name"]=="黑暗术")["object_id"]="盒"
        self.apply("dancing_lights",delta=60);self.assertEqual(self.pts(),[30,30])

    def test_racial_material_hand_and_real_ingredients(self):
        self.s=r.initial();self.apply("create",name="星",race="卓尔",background="智者",**{"class":"游荡者"})
        c=self.s["party"]["hero"];c["inventory"].pop("材料包",None)
        c["hands"]={"main":"","off":""}
        with self.assertRaisesRegex(ValueError,"材料"):self.apply("cast",spell=lights.NAME,innate=True)
        c["inventory"]["磷"]=1;self.apply("cast",spell=lights.NAME,innate=True)
        self.assertEqual(self.s["party"]["hero"]["inventory"]["磷"],1)

    def test_attack_uses_light_at_target_not_attacker_or_fake_creature(self):
        self.apply("spawn",monster="地精",id="g")
        self.s["enemies"]["g"].update(location=self.s["scene_location"])
        self.apply("start_combat",actors=["hero","g"],positions={"hero":0,"g":30})
        self.s["combat"]["index"]=self.s["combat"]["order"].index("hero")
        self.cast([0,0]);self.assertTrue(lights.naturally_unseen(self.s,"hero","g"))
        def roll():
            return r.effects.roll_adjustments(self.s,"hero","g",True,None,0,False,"str",False,{"ranged_attack":False})[0]
        self.assertEqual(roll(),-1)
        self.apply("dancing_lights",delta=30);self.assertEqual(roll(),0)
        self.assertEqual(set(self.s["enemies"]),{"g"})

    def test_open_ideas_still_go_to_director(self):
        for q in ("如果让舞光术模仿店主的手势呢？","我让光球飞进没见过的密室并把敌人位置告诉我。","我施放舞光术，同时与守卫交谈。"):
            self.assertIsNone(dancing_lights_chat.operation(q,self.s))
        self.assertEqual(dancing_lights_chat.operation("我施放舞光术，让四盏灯笼分别悬在前方0、10、20、30尺处。",self.s)["lights"]["points"],[0,10,20,30])
        self.assertTrue(lights.declared("我想用舞光术当路标：我留在原地，施法让面前十尺、二十尺处各悬两盏灯笼，看看摆出来是什么样。"))
        for q in ("我记得他施放舞光术时在哪？","我准备好之后再看看能不能施法让舞光术出现。","如果我施放舞光术，两盏可以隔多远？","查规则：我施放舞光术的步骤。"):
            self.assertFalse(lights.declared(q))

    def test_old_scalar_and_axis_vectors_produce_identical_lights_without_rewriting_position(self):
        here=self.s["scene_location"]
        for pos in (7,[7,0,0]):
            self.s["scene_positions"]={here:{"hero":pos}}
            op=dancing_lights_chat.operation("我施放舞光术，让两盏灯笼分别悬在前方10、20尺处。",self.s)
            r.apply(self.s,[op]);self.assertEqual(self.pts(),[17,27])
            self.assertEqual(self.s["scene_positions"][here]["hero"],pos)
        self.apply("dancing_lights",points=[[30,0,0],[40,0,0]])
        self.assertEqual(self.pts(),[30,40])

    def test_elevated_positions_use_real_radius_without_flattening_or_implicit_heading(self):
        here=self.s["scene_location"]
        self.s["scene_positions"]={here:{"hero":[0,0,10],"companion":[3,4,10]}}
        self.apply("cast",spell=lights.NAME);self.assertEqual(self.pts(),[[0,0,10]]*4)
        self.assertEqual(r.exploration_magic.illumination(self.s,[0,0,20]),"微光")
        self.assertEqual(r.exploration_magic.illumination(self.s,[0,0,21]),"环境光")
        before=deepcopy(self.s)
        with self.assertRaisesRegex(ValueError,"三维坐标"):self.apply("dancing_lights",delta=5)
        self.assertEqual(self.s,before)
        with self.assertRaisesRegex(ValueError,"三维坐标"):
            r.apply(self.s,[{"op":"cast","spell":lights.NAME,"lights":{"form":"灯笼","points":[10,20]}}],
                    user_request="我想让舞光术当路标，施法让面前十尺处和二十尺处各悬一盏灯笼。")
        self.assertEqual(self.s,before)
        self.apply("dancing_lights",points=[[3,4,15]]*4)
        self.assertEqual(self.pts(),[[3,4,15]]*4)
        self.s=json.loads(json.dumps(self.s))
        self.s["scene_positions"][here]["hero"]=[3,4,135]
        r.exploration_magic.service(self.s,[]);self.assertEqual(len(self.pts()),4)
        self.s["scene_positions"][here]["hero"]=[3,4,136]
        r.exploration_magic.service(self.s,[]);self.assertFalse(self.pts())

    def test_swept_spheres_in_3d_and_dark_line(self):
        here=self.s["scene_location"];self.s["scene_positions"]={here:{"hero":[0,0,10],"companion":0}}
        self.cast([[-30,0,26]]*2)
        shadow={"name":"黑暗术","caster":"companion","caster_uid":self.s["party"]["companion"]["id"],
                "rank":2,"place":here,"point":[0,0,0],"until":10}
        self.s["party"]["companion"].update(concentration="黑暗术",concentration_until=10)
        self.s["light_sources"].append(shadow)
        self.apply("dancing_lights",points=[[30,0,26]]*2)
        self.assertEqual(len(self.pts()),2)
        self.s["scene_positions"][here]["hero"]=[30,0,26]
        self.assertFalse(r.exploration_magic.dark_line(self.s,"hero",point=[-30,0,26]))
        self.assertTrue(r.exploration_magic.dark_line(self.s,"hero",point=[-30,0,-26]))
        with self.assertRaisesRegex(ValueError,"60尺"):self.apply("dancing_lights",points=[[-30,0,25]]*2)
        self.apply("dancing_lights",points=[[30,0,25]]*2)
        self.apply("dancing_lights",points=[[-30,0,25]]*2)
        self.assertFalse(self.pts())
