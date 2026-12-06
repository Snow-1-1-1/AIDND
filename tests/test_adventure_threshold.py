import copy
import unittest

from adventures.lost_mine import adventure_threshold as threshold
from dm import director
from books import library
from engine import rules


class ThresholdTests(unittest.TestCase):
    bend="兔莓镇外，无冬森林古径的最后一个弯道"

    def setUp(self):
        self.state=rules.initial()
        self.world={**director.fresh_world(),"location":self.bend,"story":[
            {"id":"campaign:L1254:1","location":self.bend,"cause":"在林间古径的拐角已看见低门。","time":0,"turn":"前史"}]}
        self.world["memories"]=[{"visible":True,"epoch":0,"time":0,"kind":"event","topic":"修女的情报","text":"修女提到兔莓镇外林中的阿加莎。","source":"campaign:L722"}]
        self.site=library.read(threshold.SITE)
        self.sources=[self.site,library.read("campaign:L1273"),library.read("phb:r178-813")]

    def ctx(self,request):
        return director.context(request,[],self.state,self.world,self.sources,"")

    def settle(self,ctx,scene,place=None):
        draft={"observations":scene,"location":place or self.world["location"],"memories":[]}
        director._validate_scene(draft,ctx,self.state)
        return draft["location"]

    def test_exterior_source_and_old_draft(self):
        ctx=self.ctx("我走到枝条穹顶的门外，用手掌试一试气流，不进入屋里。")
        self.assertTrue(ctx[threshold.FIELD]["限门外视野"])
        outer=next(h for h in ctx["资料摘录"] if h["kind"]=="campaign")
        self.assertEqual((outer["start"],outer["end"]),(1258,1258))
        self.assertIn(outer["text"],self.site["text"])
        self.assertNotIn("沙发",outer["text"])
        self.assertFalse(any(h["id"]=="campaign:L1273" for h in ctx["资料摘录"]))
        self.assertTrue(any(h["kind"]=="phb" for h in ctx["资料摘录"]))
        with self.assertRaisesRegex(ValueError,"屏风"):
            self.settle(ctx,"你从弯道走近枝条穹顶，在门旁停住。里面隐约能辨出几件旧家具的轮廓。")
        self.assertEqual(self.settle(ctx,"你从弯道走近枝条穹顶，在门旁停住。迎面的空气微凉。"),threshold.DOOR)
        self.assertIn("斜躺沙发",self.site["text"])

    def test_inside_and_departure(self):
        self.world["location"]=threshold.DOOR
        entering=self.ctx("我放低重心，侧身穿过低门，站在屋里向主人致意。")
        self.assertFalse(entering[threshold.FIELD]["限门外视野"])
        self.assertIn("斜躺沙发",entering["资料摘录"][0]["text"])
        self.assertEqual(self.settle(entering,"你侧身穿过低门，屋里摆着一张桌子。"),threshold.ROOM)
        self.world["location"]=threshold.ROOM
        back=self.ctx("原路走回先前的弯道，就在那里停下。")
        self.assertEqual(self.settle(back,"你向屋内道别，走回之前的弯道。"),self.bend)

    def test_no_arrival_from_look_alone_or_failed_motion(self):
        self.assertEqual(self.settle(self.ctx("我留在原处，从古径看那扇门。"),"你在弯道看向低门。"),self.bend)
        ctx=self.ctx("我走到那扇门外。")
        self.assertEqual(self.settle(ctx,"你走向门外，半路却被折断的树挡住去路。"),self.bend)
        self.assertEqual(self.settle(ctx,"你伸手指向门口，要走过去还得等落石停下。"),self.bend)

    def test_own_items_and_unconfirmed_interior(self):
        ctx=self.ctx("我站在门口，看看从这里能看到什么。")
        self.world["location"]=threshold.DOOR
        self.settle(ctx,"你站在门口，透过枝条看不清屋里的家具。")
        self.settle(ctx,"你站在门口，从包里取出自己的小木箱。")

    def test_unusual_vantage_and_genuine_world_change(self):
        for words in ("我尝试把一面镜子探入低门。","我想扒开枝条，让魔宠飞进去侦察。",
                      "如果主人同意，我就进屋。"):
            with self.subTest(words=words):
                self.assertFalse(self.ctx(words)[threshold.FIELD]["限门外视野"])
        self.world["memories"].append({"visible":True,"kind":"event","topic":"阿加莎巢穴的屏风变化",
            "source":"现场","text":"风暴剪开了屏风的枝条，留下可直视屋内的缺口。","epoch":0,"time":0})
        self.assertFalse(self.ctx("我站在门外，透过这个缺口观察。")[threshold.FIELD]["限门外视野"])
        self.world["memories"].append({"visible":True,"kind":"event","topic":"阿加莎巢穴的屏风变化",
            "source":"现场","text":"主人修好了屏风的枝条。","epoch":0,"time":1})
        self.assertTrue(self.ctx("我站在门外看看。")[threshold.FIELD]["限门外视野"])

    def test_no_remote_or_unconfirmed_site(self):
        self.world["location"]="凡达林的酒馆门外"
        self.assertNotIn(threshold.FIELD,self.ctx("我走到门口看看。"))
        self.world["location"]=self.bend
        self.world["story"]=[]
        self.assertNotIn(threshold.FIELD,self.ctx("我在门外看一看。"))

    def test_unknown_owner_not_in_player_location(self):
        self.world["memories"]=[]
        ctx=self.ctx("我走到入口处，看看林间的建筑。")
        place=self.settle(ctx,"你走到入口处。这里枝条密密地交织在一起。")
        self.assertEqual(place,"兔莓镇外 · 枝条穹顶门外")
        self.world["location"]=place
        self.assertEqual(self.ctx("我不进去，留在门口观察。")[threshold.FIELD]["起点"],"门外")

    def test_preserve_other_destinations_and_actor(self):
        ctx=self.ctx("我走到门外，接着绕到山坡上看落日。")
        self.assertEqual(self.settle(ctx,"你先走到门外，再走到侧面山坡。","山坡窄台"),"山坡窄台")
        ctx=self.ctx("我在弯道看着，请同伴走到门外听听。")
        self.assertEqual(self.settle(ctx,"你仍停在原处，同伴走到门外，与你挥手。"),self.bend)
        with self.subTest("独立保存过的另一个地点"):
            state=copy.deepcopy(self.state)
            self.world["location"]="无冬城"
            self.assertNotIn(threshold.FIELD,director.context("我从这里出发前往兔莓。",[],state,self.world,self.sources,""))
