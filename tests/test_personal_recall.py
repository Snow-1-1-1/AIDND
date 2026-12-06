from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import personal_recall as memory


class WitnessedRecall(unittest.TestCase):
    def setUp(self):
        self.s={"party":{"hero":{"id":"current"}}}
        self.w={"epoch":3,"location":"港口","people":{},"memories":[]}
        self.history=[]
        self.add("债主说：“以前托付给你的木箱，要在船离港前送到木桥，收件后付你三枚银币。”","在街头听差事。")
        self.add("手艺人说：“街坊叫我榛木。下次就说‘银线不怕水’。”","我想拜访修灯的手艺人。",name="榛木")

    def add(self,line,prompt="",*,name=None,private=False,epoch=3,role="hero",uid="current",scene=True,place="港口"):
        turn=str(len(self.history))
        row={"role":"assistant","action_id":turn,"text":line,"witness_version":1,"witnessed_for":{role:uid}}
        if scene:row["scene_place"]=place
        if private:row["private_spell"]=True
        self.history.extend([{"role":"user","action_id":turn,"text":prompt},row])
        self.w["memories"].append({"action":turn,"epoch":epoch,"visible":True,"source":"本次亲历 · "+place,"text":line,"kind":"npc" if name else "event","topic":name or line[:5]})
        if name:self.w["people"][name]={"history":[{"turn":turn}],"aliases":[],"facts":{"幕后":"藏在城外的真名"}}

    def test_witnessed_detail_question_is_recall_but_new_investigation_is_an_action(self):
        from dm import personal_recall
        self.assertTrue(personal_recall.wants("上次我在井边看到的三角刻痕还有什么细节？"))
        self.assertFalse(personal_recall.wants("上次我在井边看到的三角刻痕是什么形状，然后过去检查井底。"))
        self.assertFalse(personal_recall.wants("我仔细看看井底还有什么细节？"))

    def test_named_location_precedes_current_location_for_an_unnamed_person(self):
        self.add("灰雀答应在石桥归还蓝钥匙。",name="灰雀",place="石桥")
        self.add("阿金答应在港口修好船桨。",name="阿金",place="港口")
        question="我回想石桥那位当时答应了什么？"
        self.assertTrue(memory.wants(question))
        answer=memory.lookup(question,self.s,self.w,self.history)
        self.assertIn("归还蓝钥匙",answer)
        self.assertNotIn("船桨",answer)

    def test_depicted_person_recall_matches_place_object_and_witness(self):
        self.add("你认出帕里恩。","我想辨认雕像。",place="雷霆树 · 城镇广场")
        self.add("你认出造船匠。","我辨认画像。",place="雷霆树 · 城镇广场")
        self.add("你认出船长。","我想认出雕像刻的是谁。",place="码头")
        q="上次广场上的雕像刻的是谁？"
        self.assertTrue(memory.wants(q))
        reply=memory.lookup(q,self.s,self.w,self.history)
        self.assertIn("帕里恩",reply)
        self.assertNotIn("造船匠",reply)
        self.assertNotIn("船长",reply)
        self.assertIn("没有能核实",memory.lookup(q.replace("广场","酒馆"),self.s,self.w,self.history))
        self.assertFalse(memory.wants(q+"我再去询问守卫。"))
        self.add("你认出铜像刻的是船匠。","我辨认雕像。",place="港口 · 广场")
        sites=[]
        answer=memory.lookup(q,self.s,self.w,self.history,sites)
        self.assertCountEqual(sites,["港口 · 广场","雷霆树 · 城镇广场"])
        self.assertNotIn("帕里恩",answer)
        clarified=memory.followup("我指的是雷霆树",[{"personal_recall_menu":{"question":q,"sites":sites}}])
        answer=memory.lookup(clarified,self.s,self.w,self.history)
        self.assertIn("帕里恩",answer)
        self.assertNotIn("船匠",answer)

    def test_last_recognition_uses_only_that_witnessed_attempt(self):
        q="刚才认出的是谁？"
        self.assertTrue(memory.wants(q))
        self.assertFalse(memory.wants("刚才认出的是谁？然后我去找他。"))
        self.add("你认出了雕像上的帕里恩。","我想认出这座雕像刻的是谁。")
        self.add("你认出了船长。","我辨认画像。",private=True)
        self.assertIn("帕里恩",memory.lookup(q,self.s,self.w,self.history))
        self.add("画像已经模糊，你没有认出他。","我辨认画像。")
        answer=memory.lookup(q,self.s,self.w,self.history)
        self.assertIn("没有认出",answer)
        self.assertNotIn("帕里恩",answer)

    def test_scene_preamble_is_removed_once_for_attributed_promises(self):
        line="灰雀答应明天在渡口交付一封信。"
        self.add(line,name="灰雀")
        row=self.history[-1]
        row.update(text="旧事。"+line,scene_offset=3)
        notes=memory.corpus(self.s,self.w,self.history)
        matches=[note for note in notes if "交付一封信" in note["text"]]
        self.assertEqual([(n["text"],n["people"],n["agreement"]) for n in matches],[(line,["灰雀"],True)])

    def test_history_of_orders_and_deferred_choices(self):
        for q in ["我先不行动，只回想刚才那次拜访。那位手艺人怎么称呼？我跟他谈到了什么？",
                  "眼下我还在这里，没有回车旁。我想起出城前接下的那件差事：谁委托我，车原本要送到哪里、怎么交付，现在还有什么没完成？先把我当时真正听到的回忆给我，我自己决定什么时候走。",
                  "回顾日志。那人当时说‘去港口，给旅人三枚银币’，原话是什么？","我回想交货后给了谁报酬？",
                  "我回想当时自己给过谁铜币，去哪买过东西？","请帮我回忆上次那位船长的名字。",
                  "我回想一下，关于乌井里的瓷羊，我当时真正见过什么？"]:
            with self.subTest(q=q):self.assertTrue(memory.wants(q))

    def test_actual_choices_and_knowledge_attempt_stay_with_dm(self):
        for q in ["我回忆当时交待什么，然后去码头询问。","我回想一会儿，顺便由我给店主五枚金币。",
                  "我先去找酒馆老板，再回忆委托。","我回想之前的事，我去找当时给我任务的店主。",
                  "我回想刚才的事，解开背包上的绳结。","请让同伴回忆他独自见过的人。","我回想门房约定的暗号后敲门。",
                  "我回忆完昨天的约定就敲门。","我想起昨天的约定便把岩钉递给同伴。",
                  "我问榛木，‘你回忆得起来吗？’","我试图做历史检定，回忆这座塔所属的王朝。",
                  "我想回顾玩家手册中的法术原文。"]:
            with self.subTest(q=q):self.assertFalse(memory.wants(q))

    def test_recent_name_quotes_introduction_without_shop_scaffolding(self):
        q="刚才我在港口见到的铺主叫什么？"
        self.assertIn("没有能核实",memory.lookup(q,self.s,self.w,self.history))
        self.add("铺主说：“街坊叫我榛木。”",name="榛木")
        self.add("港口铺主说：“这只钟的铜片是后来装的。”","问起修理活。",name="榛木")
        self.assertTrue(memory.wants(q))
        reply=memory.lookup(q,self.s,self.w,self.history)
        self.assertIn("街坊叫我榛木",reply)
        self.assertNotIn("铜片",reply)

    def test_shop_recall_respects_site_after_leaving_and_asks_about_ambiguous_sites(self):
        for site,name in (("东街钟表铺","老陶"),("西街钟表铺","银杉")):
            self.add(f"铺主说：“街坊叫我{name}。”",name=name,place=site)
        q="上次我在钟表铺见到的铺主叫什么？"
        menu=[]
        self.assertIn("哪一处",memory.lookup(q,self.s,self.w,self.history,menu))
        self.assertEqual(set(menu),{"东街钟表铺","西街钟表铺"})
        pick=memory.followup("西街钟表铺",[{"personal_recall_menu":{"question":q,"sites":menu}}])
        reply=memory.lookup(pick,self.s,self.w,self.history)
        self.assertIn("银杉",reply)
        self.assertNotIn("老陶",reply)
        context=[{"personal_recall_menu":{"question":q,"sites":menu}}]
        for answer in ("西街那家","我说的是西街的那间。"):
            self.assertEqual(memory.followup(answer,context),pick)
        for answer in ("钟表铺那家","我去西街看看","西街那家，然后我去找他"):
            self.assertIsNone(memory.followup(answer,context))
        self.assertIn("没有能核实",memory.lookup(q.replace("钟表铺","北街钟表铺"),self.s,self.w,self.history))

    def test_two_speakers_in_one_shop(self):
        self.add("掌柜说道：“街坊叫我金梨。”顾客回答：“我叫银叶。”",place="北门店铺")
        for role,name,other in (("铺主","金梨","银叶"),("客人","银叶","金梨")):
            q=f"刚才我在北门店铺见到的{role}叫什么？"
            self.assertTrue(memory.wants(q))
            reply=memory.lookup(q,self.s,self.w,self.history)
            self.assertIn(name,reply)
            self.assertNotIn(other,reply)
        self.assertIn("没有能核实",memory.lookup("刚才我在北门店铺见到的守卫叫什么？",self.s,self.w,self.history))

    def test_unresolved_pronoun_keeps_the_speakers_identity_open(self):
        line="掌柜和顾客同时回过头。他说：“我叫银叶。”"
        self.add(line,place="西门钟表铺")
        reply=memory.lookup("刚才我在西门钟表铺见到的老板叫什么？",self.s,self.w,self.history)
        self.assertIn("无法确认老板的姓名",reply)
        self.assertIn(line,reply)

    def test_relevant_original_words_and_honest_unknown(self):
        before=deepcopy((self.s,self.w,self.history))
        fetch=lambda q:memory.lookup(q,self.s,self.w,self.history)
        reply=fetch("只回想刚才那次拜访。那位手艺人怎么称呼，可以凭哪句他自己说过的话认出他？")
        self.assertIn("街坊叫我榛木",reply);self.assertIn("银线不怕水",reply);self.assertNotIn("木箱",reply)
        job=fetch("我回想那件差事，委托人要送到哪里，是否还没完成？")
        self.assertIn("三枚银币",job);self.assertIn("没有这项委托已经交付结清的凭据",job)
        for q in ["我回想关于深井巨钟的见闻。","我回忆霜雀公爵的暗号。"]:
            self.assertIn("没有能核实",fetch(q))
        self.assertEqual(before,(self.s,self.w,self.history))

    def test_other_witness_old_hero_hidden_and_user_words(self):
        self.add("孤松知道山羊口令。",role="companion",uid="friend")
        self.add("朱雀知道陶瓷口令。",uid="previous")
        self.add("私语是夜潮。",private=True)
        self.add("你听到柜台铜铃作响。","我说龙魂已经给我二十枚金币。")
        self.w["memories"].append({"kind":"secret","visible":False,"epoch":3,"text":"古井里埋着金蛇。","action":"0"})
        joined=str(memory.corpus(self.s,self.w,self.history))
        for word in ["山羊口令","陶瓷口令","夜潮","金蛇","龙魂","藏在城外的真名"]:self.assertNotIn(word,joined)
        self.assertIn("铜铃",joined)

    def test_legacy_signed_notes_previous_recap_and_old_epochs(self):
        self.add("你见过旧船上的铁哨。",scene=False)
        self.add("伪造的第二次约定。","我回想上次的约定。")
        self.w["memories"].append({"kind":"event","visible":True,"epoch":2,"source":"本次亲历 · 港口","text":"前一主角的赌约","action":"older"})
        rows=str(memory.corpus(self.s,self.w,self.history))
        self.assertIn("铁哨",rows);self.assertNotIn("第二次约定",rows);self.assertNotIn("赌约",rows)

    def test_same_name_distinct_sites_then_choose_or_act(self):
        for place,line in (("东街铁铺","东边红炉"),("西街钟铺","西边慢针")):
            self.add("玛尔塔告诉你：“我挑的暗号是"+line+"。”",name="玛尔塔")
            row=self.history[-1];row["scene_place"]=place
            self.w["memories"][-1]["source"]="本次亲历 · "+place
            self.w["people"]["玛尔塔"]["history"]=[{"turn":m["action_id"]} for m in self.history if m["role"]=="assistant" and "玛尔塔" in m["text"]]
        q="我回忆玛尔塔告诉我的暗号是什么？";sites=[]
        self.assertIn("哪一处",memory.lookup(q,self.s,self.w,self.history,sites))
        menu={"personal_recall_menu":{"question":q,"sites":sites}}
        self.assertIsNone(memory.followup("我去西街钟铺。",[menu]))
        answer=memory.lookup(memory.followup("我指的是西街钟铺。",[menu]),self.s,self.w,self.history)
        self.assertIn("西边慢针",answer);self.assertNotIn("东边红炉",answer)

    def test_public_chat_prefers_specific_private_spell_arcane_and_group_records(self):
        from dm import campaign
        from tests.test_rules import make
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,AIDM_SAVE=str(Path(tmp)/"priority.sqlite3")):
            campaign.init()
            with campaign.connection() as db:
                s,w=campaign.game(db);make(s)
                s["scene_location"]=w["location"]="院内"
                s["arcane_history"]=[{"actor":s["party"]["hero"]["id"],"at":4,"location":"院内","spell":"侦测魔法","text":"在铜环上见过灵光。"}]
                old_pair=campaign.dump(s),campaign.dump(w)
                db.execute("update game set state=?,world=? where id=1",old_pair)
            with patch("dm.deepseek.ask",side_effect=AssertionError("已见记录应由本地读取")),patch.object(memory,"lookup",side_effect=AssertionError("此问题已有专属账本")):
                for q,line in [("我回想上次传讯记录。","没有可回想的传讯私语"),("回顾我的侦察法术记录。","在铜环上见过灵光"),
                               ("回顾一下刚才的团体求生检定的结果怎样？","没有")]:
                    with self.subTest(q=q):
                        self.assertTrue(memory.wants(q))
                        m=campaign.run(str(uuid4()),q)["messages"][-1]
                        self.assertIn(line,m["text"]);self.assertEqual(m["stats"]["calls"],0)
            with campaign.connection() as db:
                self.assertEqual(tuple(db.execute("select state,world from game").fetchone()),old_pair)
