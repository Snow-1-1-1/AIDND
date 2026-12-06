import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from dm import director
from books import library
from dm import message_chat
from dm import party_witnesses
from engine import rules as r
from engine import rules_message as msg
from dm import spell_case


def setup():
    s=r.initial()
    s["scene_location"]="庭院"
    for key,name in (("hero","山茶"),("companion","柏叶")):
        r.apply(s,[{"op":"create","actor":key,"name":name,"race":"人类","class":"法师","background":"智者",
                    "spells":[msg.NAME,"光亮术","火焰箭"]}])
    r.apply(s,[{"op":"spawn","id":"scout","monster":"地精","name":"巡哨"}])
    s["scene_positions"]={"庭院":{"hero":0,"companion":60,"scout":15}}
    return s


def send(s,ctx=None,**kw):
    op={"op":"cast","spell":msg.NAME,"target":"companion","message":"灯芯朝西。",**kw}
    return r.apply(s,[op],travel_context=ctx)


def wall(s,kind,thickness):
    sender=s["party"]["hero"]
    s["arcane_paths"]={"庭院/"+sender["id"]:{"companion":{"origin":0,"point":60,
                  "path":{"visible":False,"barriers":[{"material":kind,"inches":thickness}]}}}}


def witnesses(*words):
    return {"message_witnesses":{"hero":[{"text":w,"current":True} for w in words]}}


def silence(s,point):
    owner=s["party"]["companion"]
    owner["concentration"]="沉默术";owner["concentration_until"]=10
    s["silence_areas"]=[{"owner":"companion","owner_id":owner["id"],"point":point,"place":"庭院","until":10}]


class MessageSpell(unittest.TestCase):
    def test_awakened_mind_range_sight_and_private_recipient(self):
        from tests.test_rules import make
        s=r.initial();make(s,"邪术师",subclass="旧日支配者")
        make(s,"战士","companion")
        s["scene_location"]="庭院"
        r.apply(s,[{"op":"spawn","id":"scout","monster":"地精"},{"op":"spawn","id":"wolf","monster":"狼"}])
        s["scene_positions"]={"庭院":{"hero":0,"scout":31,"wolf":3,"companion":2}}
        op={"op":"feature","name":msg.MIND,"target":"scout","message":"灯芯朝西。"}
        with self.assertRaisesRegex(ValueError,"30 尺"):r.apply(s,[op])
        s["scene_positions"]["庭院"]["scout"]=30
        s["enemies"]["scout"]["concealed"]=True
        with self.assertRaisesRegex(ValueError,"看见"):r.apply(s,[op])
        s["enemies"]["scout"]["concealed"]=False
        with self.assertRaisesRegex(ValueError,"语言"):r.apply(s,[{**op,"target":"wolf"}])
        self.assertFalse(s.get("message_threads"))
        r.apply(s,[op])
        self.assertIn("灯芯朝西",msg.personal_history(s,"scout")[0])
        remembered=message_chat.checkpoint("我回忆刚才的心语。",s,{},[])
        self.assertIn("灯芯朝西",remembered["fixed_reply"])
        self.assertEqual(remembered["evidence"][0]["id"],msg.MIND_REF)
        self.assertNotIn("灯芯朝西",message_chat.recall("查看传讯术记录",s,{})["fixed_reply"])
        self.assertEqual(msg.personal_history(s,"companion"),[])
        self.assertEqual(msg.pending(s),[])
        # A bystander's name inside the private quote does not make it an audible order.
        ctx={"输入":"我用唤醒心灵对地精说：“告诉同伴：灯芯朝西。”"}
        s["combat"]["order"]=["hero","scout","companion"]
        public=party_witnesses.npc_request(ctx,s,"companion","")
        self.assertNotIn("灯芯朝西",str(public))
        s["scene_positions"]["庭院"]["companion"]=5
        for i in range(13):
            r.apply(s,[{**op,"target":"companion","message":f"第二次谈话，第{i}句。"}])
        recipient=party_witnesses.npc_request({"输入":"我问地精还记得什么。"},s,"scout","")
        self.assertIn("灯芯朝西",recipient["本人传讯私语"][0])
        self.assertNotIn("第二次谈话",str(recipient))
        world=director.fresh_world();world["location"]="庭院"
        engine=director.context("我问地精还记得刚才的心语吗？",[],s,world,[],"")["权威角色与战局"]
        self.assertIn("灯芯朝西",str(engine["仅当前交谈对象亲历的双方私语"]))
        self.assertEqual(engine["这次交谈的双方"],[s["party"]["hero"]["name"],"地精"])
        self.assertNotIn("第二次谈话",str(engine))
        def addressed(text):
            return director.context(text,[],s,world,[],"")["权威角色与战局"].get("仅当前交谈对象亲历的双方私语",{})
        self.assertEqual(addressed("地精，你还记得刚才的心语吗？"),engine["仅当前交谈对象亲历的双方私语"])
        self.assertEqual(addressed("请地精向我们复述刚才的心语。"),engine["仅当前交谈对象亲历的双方私语"])
        self.assertFalse(addressed("我看了看地精，你还记得刚才的心语吗？"))

    def test_full_source_and_actual_cantrip_components(self):
        raw="".join(library.read(msg.REF)["text"].split())
        for clause in ("1动作","120尺","V、S、M（一小段铜线）","持续时间：1轮","只有该目标","必须熟悉法术目标","一片薄铅片","转过拐角或穿过孔洞"):
            self.assertIn(clause,raw)
        self.assertTrue(spell_case.has_resolver(msg.NAME))
        s=setup();hero=s["party"]["hero"]
        for item in ["奥术法器","材料包"]:hero["inventory"].pop(item,None)
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"法术材料"):send(s)
        self.assertEqual(before,s)
        hero["inventory"]["铜线"]=1
        send(s)
        self.assertEqual(s["party"]["hero"]["inventory"]["铜线"],1)
        self.assertEqual(before["party"]["hero"]["slots"],s["party"]["hero"]["slots"])
        self.assertEqual(s["minutes"],.1)

    def test_point_one_known_creature_actual_3d_range(self):
        s=setup();pts=s["scene_positions"]["庭院"]
        for key in ["wood","invented"]:
            with self.assertRaises(ValueError):send(s,target=key)
        with self.assertRaises(ValueError):send(s,targets=["companion","scout"])
        pts["companion"]=[0,73,96]
        with self.assertRaisesRegex(ValueError,"120"):send(s)
        pts["companion"]=[0,72,96];send(s)
        self.assertTrue(s["message_threads"][-1]["delivered"])
        s["party"]["companion"]["travel_separated"]=True;s["party"]["companion"]["travel_location"]="别处"
        with self.assertRaises(ValueError):send(s)

    def test_barrier_thresholds_and_same_creature_evidence(self):
        context=witnesses("柏叶是你的旧友。你亲眼看到柏叶走到石墙后。")
        for mat,thick,heard in [("石",11.99,True),("石",12,False),("普通金属",.99,True),("普通金属",1,False),
                                ("铅",.001,False),("木",35.9,True),("木",36,False)]:
            with self.subTest(mat=mat,n=thick):
                s=setup();wall(s,mat,thick);send(s,context)
                self.assertEqual(s["message_threads"][-1]["delivered"],heard)
        for c in [None,witnesses("你亲眼看到柏叶走到石墙后。"),witnesses("柏叶是你的旧友。听说柏叶在墙后。"),
                  {"message_witnesses":{"hero":[{"text":"柏叶是你的旧友。你亲眼看到柏叶走到石墙后。","current":False}]}}]:
            s=setup();wall(s,"石",1)
            with self.assertRaises(ValueError):send(s,c)
        s=setup()
        send(s,witnesses("柏叶是你的旧友。你亲眼看到柏叶走到一尺厚的石墙后。"))
        self.assertFalse(s["message_threads"][-1]["delivered"])
        # Exchanging one greeting does not turn a stranger into a familiar target.
        s=setup();send(s,actor="companion",target="hero")
        r.apply(s,[{"op":"message_reply","actor":"hero","message":"收到。"}])
        wall(s,"木",1)
        with self.assertRaisesRegex(ValueError,"熟悉"):send(s,witnesses("你亲眼看到柏叶走到木门后。"))

    def test_open_passage_and_silence_geometry(self):
        s=setup();wall(s,"木",40)
        send(s,witnesses("你亲眼看到柏叶走到木门后。敞开的门洞直通柏叶所在的一侧。"))
        self.assertTrue(s["message_threads"][-1]["delivered"])
        s=setup();silence(s,[30,0,0]);send(s)
        self.assertFalse(s["message_threads"][-1]["delivered"])
        s=setup();silence(s,[0,0,0])
        with self.assertRaisesRegex(ValueError,"沉默"):send(s)
        s=setup();silence(s,[30,0,0]);wall(s,"木",39)
        send(s,witnesses("你亲眼看到柏叶走到木门后。敞开的门洞（30，40，0）直通柏叶所在的一侧。"))
        self.assertTrue(s["message_threads"][-1]["delivered"])

    def test_public_receipts_are_personal_and_not_mind_reading(self):
        s=setup();s["party"]["companion"]["languages"]=["精灵语"]
        send(s)
        t=s["message_threads"][-1]
        self.assertTrue(t["delivered"]);self.assertFalse(t["understood"])
        self.assertNotIn("灯芯",msg.account(s,t,"companion","cast"))
        self.assertFalse(msg.account(s,t,"scout","cast"))
        draft=msg.private_scene({"权威角色与战局":{}},{"ops":[{"op":"cast","spell":msg.NAME}]},s)
        receipt=party_witnesses.settle(s,{},draft,"我传讯")
        self.assertEqual(set(receipt["witnessed_for"]),{"hero","companion"})
        self.assertFalse(draft["memories"])
        history=[{"role":"user","text":"私人灯芯","action_id":"t"},
                 {"role":"assistant","text":"私人灯芯","action_id":"t",**receipt}]
        self.assertFalse(director.compact_dialogue(history))
        with self.assertRaises(ValueError):send(s,reply="我交出了账本")
        with self.assertRaises(ValueError):send(s,path={"companion":{"visible":True}})
        with self.assertRaises(ValueError):r.apply(s,[{"op":"item","source":msg.REF,"item":"钻石","quantity":1}])
        fake={"op":"item","item":"金币","quantity":100,"reason":"对方答应交付"}
        cast={"op":"cast","spell":msg.NAME,"target":"companion","message":"我拿起金币。"}
        with self.assertRaisesRegex(ValueError,"实际交接"):
            r.apply(s,[cast,fake],user_request="我传讯告诉同伴：“我拿起金币。”")
        with self.assertRaises(ValueError):r.apply(s,[{"op":"message_reply","actor":"companion","message":"我交出了账本"}],user_request="我替他答应")

    def test_two_sides_reload_once_changed_identity_deaf_and_expiry(self):
        s=setup();send(s,actor="companion",target="hero");s=json.loads(json.dumps(s))
        t=s["message_threads"][-1]
        self.assertIn("灯芯",msg.account(s,t,"hero","cast"))
        op={"op":"message_reply","actor":"hero","message":"我在门内。"}
        impostor=deepcopy(s);impostor["party"]["hero"]["id"]="另一个人"
        with self.assertRaises(ValueError):r.apply(impostor,[op])
        late=deepcopy(s);r.clock(late,.1)
        with self.assertRaises(ValueError):r.apply(late,[op])
        r.apply(s,[op],user_request="我回复：“我在门内。”")
        t=s["message_threads"][-1]
        self.assertIn("门内",msg.account(s,t,"companion","reply"));self.assertFalse(msg.account(s,t,"scout","reply"))
        with self.assertRaises(ValueError):r.apply(s,[op])
        s=setup();s["party"]["companion"]["conditions"].append("耳聋");send(s)
        self.assertFalse(msg.pending(s))

    def test_combat_action_and_end_on_start_of_own_next_turn(self):
        s=setup()
        with patch("engine.checks.dice",side_effect=[20,11,1]):
            r.apply(s,[{"op":"start_combat","actors":["hero","companion","scout"],"positions":s["scene_positions"]["庭院"]}])
        send(s);self.assertEqual(s["combat"]["budgets"]["hero"]["action"],0)
        with self.assertRaises(ValueError):send(s)
        r.apply(s,[{"op":"turn"}]);self.assertTrue(msg.pending(s))
        r.apply(s,[{"op":"turn"},{"op":"turn"}]);self.assertFalse(msg.pending(s))

    def test_language_choice_content_and_current_evidence(self):
        s=setup();msg0="请当心。";world={"location":"庭院","memories":[]}
        with self.assertRaises(ValueError):send(s,language="深渊语")
        msg1={"role":"assistant","scene_place":"庭院","witness_version":1,"witnessed_for":{"hero":s["party"]["hero"]["id"]},"text":"你亲眼看到柏叶走到墙后。","scene_moment":[0,None,None]}
        self.assertTrue(msg.observations(s,world,[msg1])["hero"][0]["current"])
        self.assertFalse(msg.observations(s,world,[msg1])["companion"])
        r.apply(s,[{"op":"cast","spell":msg.NAME,"target":"companion","message":msg0}],user_request="传讯：“"+msg0+"”")
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"原话"):
            r.apply(s,[{"op":"cast","spell":msg.NAME,"target":"companion","message":"给黄金"}],user_request="我看向同伴")
        self.assertEqual(before,s)

if __name__=="__main__":unittest.main()
