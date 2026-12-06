import copy
import json
import unittest
from dm import worldbook
from dm import npc_identity as identity


SHOP="无冬城 · 工匠区 · 风灯铺"
OLD="风灯铺老匠人"
NAME="玛尔塔"
FIRST="铺子里，一个头发花白、围裙上沾着铜屑的老妇人正拿细锉修一盏灯座的边。她抬头看你一眼，手上没停：“买灯还是修灯？”"
INTRO="老妇人把细锉搁在灯座旁，抬手在围裙上蹭了蹭：“叫我玛尔塔就行。看可以，别伸手。”她朝柜台后偏了偏头，“那孩子叫佩克，替我拓灯罩上的印记。”"


def fact(name,subject,text,aliases=()):
    return dict(name=name,field="身份",subject=subject,fact=text,cause="本人在场见闻",source="现场",aliases=list(aliases))


def memo(name,text,turn,place=SHOP):
    return dict(kind="npc",visible=True,action=turn,topic=name,text=text,source="本次亲历 · "+place)


def base(name=OLD,description="无冬城工匠区风灯铺的老匠人，修灯座、卖风灯，对生客先问来意。"):
    w={"people":{},"memories":[memo("风灯铺的老匠人",FIRST,"a")],"location":SHOP,"elapsed":10}
    worldbook.record(w,{"npc_updates":[fact(name,"制灯匠",description)]},"a")
    return w


def answer(w,scene=INTRO,place=SHOP,name=NAME):
    w["location"]=place;w["elapsed"]+=5
    rows=[fact(name,"店内的工作",name+"替客人修灯，学徒给灯罩拓纹。",["老妇人"]),fact("佩克","工作","佩克是铺里的学徒。",["学徒"])]
    w["memories"].append(memo(name,scene.split("她朝")[0],"b",place))
    worldbook.record(w,{"observations":scene,"npc_updates":rows},"b")


class NpcIntroductions(unittest.TestCase):
    def test_single_speaker_renamed_retains_history_and_apprentice_remains_another_person(self):
        w=base();answer(w)
        self.assertEqual(set(w["people"]),{NAME,"佩克"})
        self.assertIn(OLD,w["people"][NAME]["aliases"])
        self.assertEqual([h["turn"] for h in w["people"][NAME]["history"]],["a","b"])
        self.assertEqual(w["people"]["佩克"]["aliases"],["学徒"])
        for q in (NAME,OLD):
            details=worldbook.recall(json.loads(json.dumps(w)),q)["相关人物档案"]
            self.assertEqual(len(details[NAME]["当前事实"]),2);self.assertNotIn(OLD,details)

    def test_actual_second_scene_pronoun_chain_and_indirect_name_of_someone_else(self):
        old="风灯铺主";w=base(old,"风灯铺主是个矮壮的中年人，正在工作台前制作灯罩。")
        scene="铺主没有立刻回头，先把手里那根铜丝按进铁框的凹槽，才慢慢转过身来。他矮壮，鬓角有些灰，围裙上沾着铜屑和油渍。他打量你一眼，语气不冷不热：“叫我老柯就行。铺子是我的，灯也是我做的。”"
        answer(w,scene,name="老柯")
        self.assertEqual(len(w["people"]["老柯"]["history"]),2)
        self.assertFalse(identity.introduced(INTRO,"佩克"))
        first="矮壮的中年人把手里那根铜丝按进铁框，才侧过身来。他的手指关节粗大，指腹上沾着铜屑。“叫我老柯就行，这条巷子里做灯的，就我这一家。”"
        self.assertIn("中年人",identity.introduced(first,"老柯"))

    def test_legacy_duplicate_restored_for_recall_and_only_persisted_on_accepted_visit(self):
        w=base();w["elapsed"]=15
        worldbook.record(w,{"npc_updates":[fact(NAME,"亲口报姓名","玛尔塔是这家店主。",["老妇人"])]},"b")
        w["memories"].append(memo(NAME,INTRO.split("她朝")[0],"b"))
        before=copy.deepcopy(w);w2=copy.deepcopy(w);w2["location"]="货车旁"
        for query in (NAME,OLD):
            self.assertEqual(set(worldbook.recall(w,query)["相关人物档案"]),{NAME})
            self.assertEqual(set(worldbook.recall(w2,query)["相关人物档案"]),{NAME})
        self.assertEqual(w,before)
        for i in range(2):worldbook.record(w,{"observations":"玛尔塔抬头向你致意。"},"c")
        self.assertEqual([h["turn"] for h in w["people"][NAME]["history"]],["a","b"])

    def test_distinct_hire_offstage_name_question_and_private_information(self):
        for intro in ("新来的老妇人走进铺内：“我也叫玛尔塔。”","老妇人递过名册：“那位安保队长叫玛尔塔。”",
                      "老妇人读道：“我叫玛尔塔。”", "你开玩笑地说：“叫我玛尔塔就行。”","有人问：“你叫玛尔塔吗？”"):
            w=base();answer(w,intro)
            self.assertIn(OLD,w["people"],intro)
        w=base();w["elapsed"]=15
        worldbook.record(w,{"npc_updates":[fact(NAME,"来历","借住隔壁。")]},"b")
        m=memo(NAME,INTRO,"b");m.update(kind="secret",visible=False);w["memories"].append(m)
        self.assertIn(OLD,worldbook.recall(w,NAME)["相关人物档案"])

    def test_two_matching_unnamed_people_and_a_different_shop_are_not_united(self):
        w=base();worldbook.record(w,{"npc_updates":[fact("隔柜老匠人","制灯","隔柜老匠人是个老妇人，配玻璃。")]},"x")
        answer(w);self.assertIn(OLD,w["people"]);self.assertIn("隔柜老匠人",w["people"])
        w=base();answer(w,place="城南 · 另一间铺子")
        self.assertIn(OLD,w["people"]);self.assertEqual(len(w["people"][NAME]["history"]),1)

    def test_old_named_npc_and_explicitly_distinct_homonym_keep_separate_dossiers(self):
        w=base();answer(w)
        w["location"]="码头 · 雇工行";w["elapsed"]+=20
        scene="另一名雇工从长凳起身：“我也叫玛尔塔。”"
        rows=[fact(NAME,"应聘搬运工","这名雇工应聘搬运工。",["码头搬运工"])]
        pre=worldbook.canonical_people(w["people"],rows,place=w["location"],scene=scene)
        worldbook.record(w,{"observations":scene,"npc_updates":pre},"c")
        other=next(n for n in w["people"] if "码头" in n)
        self.assertEqual([h["turn"] for h in w["people"][NAME]["history"]],["a","b"])
        self.assertEqual(w["people"][other]["history"][0]["turn"],"c")
        self.assertIn(NAME,w["people"][other]["aliases"])
        self.assertEqual(worldbook.canonical_people(w["people"],rows,place=w["location"])[0]["name"],other)
        self.assertEqual(worldbook.canonical_people(w["people"],[fact(NAME,"重访","她在柜台工作。")],place=SHOP)[0]["name"],NAME)

    def test_unrelated_legacy_names_are_not_united_by_role_or_claim(self):
        w=base();w["elapsed"]=15;worldbook.record(w,{"npc_updates":[fact(NAME,"知道新雇员","尚未报出本人姓名。",[OLD])]},"b")
        self.assertEqual(len(worldbook.recall(w,NAME)["相关人物档案"]),2)
        w["memories"].append(memo(NAME,"另一名新来的老妇人说：“我也叫玛尔塔。”","b"))
        self.assertEqual(len(worldbook.recall(w,NAME)["相关人物档案"]),2)

    def test_later_second_unnamed_speaker_introduces_same_name_without_declaring_homonym(self):
        w=base();answer(w);w["location"]="王城 · 钟楼";w["elapsed"]+=500
        worldbook.record(w,{"npc_updates":[fact("钟楼守卫","钟楼值班人","钟楼守卫是个年轻人，打开过城门。")]},"x")
        scene="钟楼守卫放下长矛：“我叫玛尔塔。”"
        worldbook.record(w,{"observations":scene,"npc_updates":[fact(NAME,"报名","钟楼守卫亲口报了本名。")]},"y")
        self.assertEqual([r["turn"] for r in w["people"][NAME]["history"]],["a","b"])
        other=next(n for n in w["people"] if "钟楼守卫" in n)
        self.assertEqual([r["turn"] for r in w["people"][other]["history"]],["x","y"])
