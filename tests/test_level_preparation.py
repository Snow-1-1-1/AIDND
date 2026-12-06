from copy import deepcopy
import unittest
import re

from books import library
from dm import player_catalog
from engine import rules
from dm import quick_build
from dm import director


class LevelPreparation(unittest.TestCase):
    def test_multiclass_slot_does_not_unlock_higher_cleric_preparations(self):
        from dm import campaign
        state=self.new("法师",prepared=["护盾术"],abilities={"str":8,"dex":12,"con":14,"int":15,"wis":13,"cha":10})
        self.level(state,**{"class":"法师"})
        card=self.level(state,**{"class":"牧师","subclass":"生命领域"})
        self.assertGreater(card["slots"][1],0)
        self.assertEqual({p["class"]:p["max_rank"] for p in player_catalog.view(card)["preparation_limits"]},{"法师":1,"牧师":1})
        before=deepcopy(state)
        answer=campaign.preparation_request("我第一次准备牧师法术，今天准备援助术。",state,{})
        self.assertIn("牧师 1 级目前只能准备至 1 环",answer["fixed_reply"])
        self.assertIn("援助术（2环）",answer["fixed_reply"])
        self.assertEqual(state,before)
        campaign.preparation_request("我第一次准备牧师法术，今天准备命令术。",state,{})
        books=state["party"]["hero"]["spellbooks"]
        self.assertEqual(books["牧师"]["prepared"],["命令术"])
        self.assertEqual(books["法师"]["prepared"],["护盾术"])

    def test_mixed_preparation_overflow_counts_only_selected_spells(self):
        from dm import campaign
        state=self.new("圣武士")
        self.level(state);self.level(state,subclass="古贤之誓")
        self.level(state,asi=["int","int"]);card=self.level(state)
        view=rules.build.book_view(card,"圣武士")
        cap=rules.build.preparation_limit(view)
        picks=[name for name,rank in rules.spells_for(view).items()
               if rank==1 and name not in view["domain_spells"]][:cap+1]
        def ask(names):
            return campaign.preparation_request("今天准备"+"、".join([*names,"迷踪步"])+"。",state,{},overflow_only=True)
        before=deepcopy(state)
        self.assertIsNone(ask(picks[:cap]))
        reply=ask(picks)["fixed_reply"]
        self.assertIn("迷踪步属于始终准备法术",reply)
        self.assertIn("删去 1 项",reply)
        self.assertIn("请从"+"、".join(picks)+"中删去",reply)
        self.assertNotIn("迷踪步",reply.split("请从")[1])
        self.assertEqual(state,before)
        recent=[{"text":"今天准备"+"、".join([*picks,"迷踪步"])+"。"},{"text":reply}]
        for invalid in ("删掉第99项","删掉迷踪步","去掉火球术"):
            rejected=campaign.finish_preparation_trim(invalid,state,{},recent)
            self.assertEqual(rejected["plan"],{})
            self.assertEqual(state,before)
            for choice in ("删掉第二项","去掉"+picks[1]):
                retry=deepcopy(state)
                answer=campaign.finish_preparation_trim(choice,retry,{},[*recent,{"text":invalid},{"text":rejected["fixed_reply"]}])
                self.assertEqual(answer["plan"]["ops"][0]["prepared"],[picks[0],*picks[2:]])
        trimmed=campaign.finish_preparation_trim("那就删掉最后一个。",state,{},recent)
        self.assertEqual(trimmed["plan"]["ops"][0]["prepared"],picks[:-1])
        self.assertEqual(state["party"]["hero"]["prepared"],picks[:-1])

    def test_preparation_list_preserves_conjunction_inside_printed_name(self):
        from dm import campaign
        state=self.new("圣武士")
        self.level(state)
        view=rules.build.book_view(state["party"]["hero"],"圣武士")
        cap=rules.build.preparation_limit(view)
        name="侦测毒性和疾病"
        others=[n for n,rank in rules.spells_for(view).items() if rank==1 and n!=name][:cap]
        for sep in ("和","以及","、"):
            text="今天准备"+sep.join([name,*others])+"。"
            overflow=campaign.preparation_request(text,state,{})
            self.assertEqual(overflow["preparation_choices"]["selected"],[name,*others])
        self.assertIsNone(campaign.preparation_request(text.replace(name,name+"和未知法术"),state,{}))

    def test_wizard_ritual_list_checks_book_and_components_without_casting(self):
        from dm import daily_magic
        s=self.new("法师",prepared=[])
        world=director.fresh_world()
        question="我的法术书里哪些法术没准备也能用仪式施放？"
        original=deepcopy(s)
        result=daily_magic.spellbook_list(question,s,world)
        self.assertIn("侦测魔法（可用仪式）",result["fixed_reply"])
        self.assertIn("获得魔宠（需要一只可烧材料的黄铜盆）",result["fixed_reply"])
        self.assertNotIn("护盾术",result["fixed_reply"])
        self.assertEqual(result["evidence"][0]["id"],"phb:r114-1908")
        self.assertEqual(s,original)
        s["party"]["hero"]["inventory"].pop("法术书")
        self.assertIn("侦测魔法（当前缺少法术书）",daily_magic.spellbook_list(question,s,world)["fixed_reply"])

    def test_daily_spell_catalog_and_aliases_resolve_to_saved_names(self):
        from dm import daily_magic
        rows=player_catalog.catalog()["groups"]["spell"]
        for row in rows:
            self.assertEqual(daily_magic.spell_names(row["name"]),[row["name"]])
        for alias,name in rules.SPELL_ALIAS.items():
            self.assertEqual(daily_magic.spell_names("《"+alias+"》"),[name])
            if alias!=name:
                self.assertIn(alias,next(row for row in rows if row["name"]==name)["aliases"])
        s=self.new("德鲁伊",prepared=["神莓术"])
        rules.apply(s,[{"op":"rest","kind":"long"}])
        ck=daily_magic.checkpoint("今天准备治疗真言和动物交谈术。",s,director.fresh_world(),[])
        self.assertEqual(ck["plan"]["ops"][0]["prepared"],["治愈真言","动物交谈"])
        self.assertEqual(s["party"]["hero"]["prepared"],["治愈真言","动物交谈"])

    def test_spell_name_containing_conjunction_in_daily_list(self):
        from dm import daily_magic
        for wording in ("侦测毒性和疾病和神莓术","《侦测毒性和疾病》以及「神莓术」"):
            s=self.new("德鲁伊",prepared=["疗伤术"])
            rules.apply(s,[{"op":"rest","kind":"long"}])
            ck=daily_magic.checkpoint("我今天只准备"+wording+"。",s,director.fresh_world(),[])
            self.assertEqual(ck["plan"]["ops"][0]["prepared"],["侦测毒性和疾病","神莓术"])
            self.assertEqual(s["party"]["hero"]["prepared"],["侦测毒性和疾病","神莓术"])
        self.assertIsNone(daily_magic.spell_names("侦测毒性和疾病和"))
        self.assertIsNone(daily_magic.spell_names("神莓术和一个不存在的法术"))

    def test_multiclass_shared_spell_waits_for_class_choice(self):
        from dm import daily_magic
        s=self.new("德鲁伊",prepared=["神莓术"],abilities={"str":8,"dex":12,"con":14,"int":13,"wis":15,"cha":10})
        self.level(s,**{"class":"牧师","subclass":"生命领域"})
        world=director.fresh_world()
        q="我今天只准备治愈真言。"
        before=deepcopy(s)
        asked=daily_magic.checkpoint(q,s,world,[])
        self.assertEqual(before,s)
        history=[{"role":"user","text":q},{"role":"assistant","text":asked["fixed_reply"]}]
        self.assertIsNone(daily_magic.checkpoint("选牧师",s,world,[]))
        result=daily_magic.checkpoint("选牧师",s,world,history)
        self.assertEqual(result["plan"]["ops"][0]["class"],"牧师")
        books=s["party"]["hero"]["spellbooks"]
        self.assertEqual(books["牧师"]["prepared"],["治愈真言"])
        self.assertEqual(books["德鲁伊"]["prepared"],["神莓术"])
        from dm import handbook_service as handbook
        reply=handbook.sheet_answer("查看已准备的法术",s)
        self.assertIn("治愈真言（牧师·已准备）",reply)
        self.assertIn("疗伤术（牧师·始终准备）",reply)
        rules.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","class":"德鲁伊","prepared":["疗伤术"]}])
        reply=handbook.sheet_answer("查看已准备的法术",s)
        self.assertIn("疗伤术（德鲁伊·已准备/牧师·始终准备）",reply)

    def test_domain_only_after_long_rest_uses_actual_unlocked_book_rows(self):
        from tools import audit_progressions as audit
        from dm import daily_magic
        printed=audit.spell_list(audit.sources())
        for (domain,title),(_,rows) in printed.items():
            if not title.endswith("领域法术"):continue
            s=self.new("牧师",subclass=domain,prepared=["治愈真言"])
            expected={}
            for level in range(1,10):
                if level>1:self.level(s,**({"asi":["wis","wis"]} if level in (4,8) else {}))
                if level in rows:expected.update(dict.fromkeys(rows[level],(level+1)//2))
                self.assertEqual(s["party"]["hero"]["domain_spells"],expected,(domain,level))
            rules.apply(s,[{"op":"rest","kind":"long"}])
            result=daily_magic.checkpoint("长休结束后，我今天只准备领域法术。",s,director.fresh_world(),[])
            self.assertEqual(s["party"]["hero"]["prepared"],[])
            self.assertEqual(s["party"]["hero"]["domain_spells"],expected)
            self.assertIn("始终准备的法术："+ "、".join(expected),result["plan"]["road_scene"]["observations"])

    def test_all_domain_grants_resolve_to_printed_spells_at_each_level(self):
        from dm import handbook_service as handbook
        library.prepare()
        index=handbook._spell_index(library._ready)
        for domain,grants in rules.DOMAIN.items():
            table=quick_build.creation_source("domain_spells",domain)["text"]
            rows=re.split(r"\n(?:1st|3rd|5th|7th|9th) ",table)[1:]
            self.assertEqual(len(rows),5)
            for rank,row in enumerate(rows):
                with self.subTest(domain=domain,rank=rank+1):
                    text=row.replace("\n","").replace("／","/")
                    for spell in grants.split()[2*rank:2*rank+2]:
                        canonical=rules.SPELL_NAMES.get(spell,spell)
                        names=[canonical]+[a for a,c in rules.SPELL_NAMES.items() if c==canonical]
                        printed=next(n for n in names if n in text)
                        self.assertEqual(index[printed],index[canonical])

    def test_oath_grants_follow_printed_levels_and_preserve_prepared_list(self):
        from dm import handbook_service as handbook
        for oath,sid in (("奉献之誓","phb:r86-339"),("古贤之誓","phb:r87-250"),("复仇之誓","phb:r88-387")):
            table=library.read(sid)["text"]
            index=handbook._spell_index(library._ready)
            grants={}
            for level,row in re.findall(r"(?ms)^(\d+)(?:rd|th) (.*?)(?=^\d+(?:rd|th) |\Z)",table):
                printed=row.replace("\n","").split("、" if "、" in row else "，")
                spells=[re.match(r"[\u3400-\u9fff]+",p)[0] for p in printed]
                self.assertEqual(len(spells),2)
                for spell in spells:self.assertIn(spell,index)
                grants[int(level)]=[rules.SPELL_NAMES.get(s,s) for s in spells]
            self.assertEqual(list(grants),[3,5,9,13,17])
            state=self.new("圣武士")
            self.level(state,prepared=["祝福术"])
            expected={}
            for level in range(3,18):
                with self.subTest(oath=oath,level=level):
                    op={"subclass":oath} if level==3 else {}
                    if level in (4,8,12,16):op["asi"]=["int","int"]
                    card=self.level(state,**op)
                    for name in grants.get(level,[]):expected[name]=list(grants).index(level)+1
                    self.assertEqual(card["domain_spells"],expected)
                    self.assertEqual(card["prepared"],["祝福术"])

    def test_land_circle_grants_follow_each_printed_terrain(self):
        from dm import handbook_service as handbook
        for ref in ("859","1038","1223","1411","1596","1769","1944","2124"):
            table=library.read("phb:r68-"+ref)["text"]
            terrain=table.splitlines()[1].split()[0]
            state=self.new("德鲁伊",prepared=["神莓术"])
            self.level(state,subclass="大地结社",choices={"大地结社":[terrain]})
            expected={}
            for level in range(3,10):
                with self.subTest(terrain=terrain,level=level):
                    card=self.level(state,**({"asi":["wis","wis"]} if level in (4,8) else {}))
                    if level%2:
                        row=re.search(rf"(?ms)^{level}(?:rd|th) (.*?)(?=^\d+th |\Z)",table)[1]
                        for part in row.replace("\n","").split("，"):
                            printed=re.match(r"[\u3400-\u9fff]+",part)[0]
                            name=rules.SPELL_NAMES.get(printed,printed)
                            index=handbook._spell_index(library._ready)
                            self.assertEqual(index[printed],index[name])
                            expected[name]=(level+1)//2
                    self.assertEqual(card["domain_spells"],expected)
                    self.assertEqual(card["prepared"],["神莓术"])

    def new(self, job, **options):
        state=rules.initial()
        rules.apply(state,[{"op":"create","name":"叶笺","class":job,"race":"人类","background":"士兵",**options}])
        return state

    def level(self,state,**op):
        c=state["party"]["hero"];c["xp"]=library.xp_thresholds()[c["level"]]
        rules.apply(state,[{"op":"level",**op}])
        return state["party"]["hero"]

    def test_wizard_keeps_intentionally_short_or_empty_list_and_learns_two(self):
        for chosen in (["获得魔宠","睡眠术"],[]):
            with self.subTest(chosen=chosen):
                s=self.new("法师",prepared=chosen)
                old=s["party"]["hero"]["spellbooks"]["法师"]["spells"][:]
                s["party"]["hero"]["slots"][0]-=1
                c=self.level(s,spells=["警报术","鉴定术"])
                book=c["spellbooks"]["法师"]
                self.assertEqual(book["prepared"],chosen)
                self.assertEqual(set(book["spells"])-set(old),{"警报术","鉴定术"})
                self.assertEqual(c["slot_max"][0]-c["slots"][0],1)
                self.assertEqual(s["minutes"],0)
                with self.assertRaisesRegex(ValueError,"准备"):
                    rules.build.spell_context(c,{},"鉴定术")

    def test_divine_preparation_preserved_and_new_domain_spell_frees_capacity(self):
        for job in ("牧师","德鲁伊"):
            with self.subTest(job=job):
                s=self.new(job,prepared=["疗伤术"])
                c=self.level(s);book=c["spellbooks"][job]
                self.assertEqual(book["prepared"],["疗伤术"])
                self.assertNotIn("妖火",book["prepared"])
                self.assertGreater(rules.build.preparation_limit(rules.build.book_view(c,job)),1)
        s=self.new("牧师",subclass="生命领域",prepared=["命令术","疗伤术","祝福术"])
        b=s["party"]["hero"]["spellbooks"]["牧师"]
        self.assertEqual(b["prepared"],["命令术"])
        self.assertEqual(set(b["domain_spells"]),{"疗伤术","祝福术"})
        for _ in range(2):c=self.level(s)
        self.assertEqual(c["prepared"],["命令术"])
        self.assertIn("灵体武器",c["domain_spells"])
        self.assertEqual(player_catalog.view(c)["preparation_limits"][0]["automatic"],4)

    def test_first_paladin_list_requires_player_selection_and_pays_time(self):
        s=self.new("圣武士");c=self.level(s)
        self.assertEqual(c["prepared"],[])
        self.assertEqual(c["last_long_rest"],-1440)
        self.assertTrue(player_catalog.view(c)["preparation_limits"][0]["first"])
        rules.apply(s,[{"op":"prepare","prepared":["祝福术","命令术"]}])
        self.assertEqual(s["minutes"],2);self.assertEqual(s["party"]["hero"]["prepared"],["祝福术","命令术"])
        self.assertNotIn("prepared_at",s["party"]["hero"])
        with self.assertRaisesRegex(ValueError,"长休"):rules.apply(s,[{"op":"prepare","prepared":["疗伤术"]}])
        self.level(s,subclass="奉献之誓")
        self.assertEqual(s["party"]["hero"]["prepared"],["祝福术","命令术"])
        self.assertTrue(s["party"]["hero"]["domain_spells"])
        s=self.new("圣武士");c=self.level(s,prepared=["祝福术"])
        self.assertEqual((c["prepared"],s["minutes"]),(["祝福术"],1))

    def test_existing_selection_only_changes_after_real_rest_and_uses_each_spell_level(self):
        s=self.new("法师",prepared=["睡眠术"]);c=self.level(s,subclass="塑能学派")
        c["xp"]=900;before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"长休"):
            rules.apply(s,[{"op":"level","spells":["蛛网术","迷踪步"],"prepared":["迷踪步","护盾术"]}])
        self.assertEqual(s,before)
        rules.apply(s,[{"op":"level","spells":["蛛网术","迷踪步"]}])
        self.assertEqual(s["party"]["hero"]["prepared"],["睡眠术"])
        rules.apply(s,[{"op":"rest","kind":"long"},{"op":"prepare","prepared":["护盾术","迷踪步"]}])
        self.assertEqual(s["minutes"],483)
        self.assertEqual(s["party"]["hero"]["prepared"],["护盾术","迷踪步"])
        self.assertEqual(s["party"]["hero"]["prepared_at"],480)

    def test_long_rest_then_level_with_explicit_divine_list_is_charged(self):
        s=self.new("德鲁伊",prepared=["神莓术"]);self.level(s,subclass="大地结社")
        s["party"]["hero"]["xp"]=900
        rules.apply(s,[{"op":"rest","kind":"long"},{"op":"level","prepared":["疗伤术","月华之光"]}])
        c=s["party"]["hero"];self.assertEqual(c["prepared"],["疗伤术","月华之光"])
        self.assertEqual(s["minutes"],483);self.assertTrue(c["domain_spells"])

    def test_equivalent_old_single_class_save_preserves_custom_list(self):
        s=self.new("法师",prepared=["获得魔宠"])
        c=s["party"]["hero"]
        for k in ("class_levels","subclasses","spellbooks"):c.pop(k)
        c=self.level(s)
        self.assertEqual(c["spellbooks"]["法师"]["prepared"],["获得魔宠"])
        self.assertNotIn("initial_preparation",c)

    def test_multiclass_has_independent_books_and_first_preparation_window(self):
        from dm import daily_magic
        s=self.new("法师",prepared=["护盾术"],abilities={"str":8,"dex":12,"con":14,"int":15,"wis":13,"cha":10})
        c=self.level(s,**{"class":"牧师","subclass":"生命领域"})
        self.assertFalse(c["spellbooks"]["牧师"]["prepared"])
        self.assertEqual(c["spellbooks"]["法师"]["prepared"],["护盾术"])
        world=director.fresh_world()
        old=deepcopy(s)
        query=daily_magic.prepared_list("我今天准备了哪些法术？",s,world)
        self.assertIn("护盾术",query["fixed_reply"])
        self.assertIn("始终准备：祝福术、疗伤术",query["fixed_reply"])
        query=daily_magic.prepared_list("我的牧师准备法术清单",s,world)
        self.assertNotIn("护盾术",query["fixed_reply"])
        book=daily_magic.spellbook_list("我的法术书里有哪些法术？",s,world)
        self.assertIn("护盾术（已准备）",book["fixed_reply"])
        self.assertIn("（未准备）",book["fixed_reply"])
        self.assertIn("6 个法术",book["fixed_reply"])
        self.assertNotIn("祝福术",book["fixed_reply"])
        missing=daily_magic.spellbook_list("我的法术书里有哪些法术今天还没准备？",s,world)
        self.assertIn("5 个法术今天尚未准备",missing["fixed_reply"])
        for name in c["spellbooks"]["法师"]["spells"]:
            self.assertEqual(name in missing["fixed_reply"],name+"（未准备）" in book["fixed_reply"])
        self.assertNotIn("祝福术",missing["fixed_reply"])
        self.assertEqual(missing["evidence"][0]["id"],rules.build.PREPARATION_SOURCES["法师"])
        self.assertIsNone(daily_magic.spellbook_list("我的法术书里有哪些法术？我想施放护盾术。",s,world))
        self.assertEqual(s,old)
        refused=daily_magic.checkpoint("我把德鲁伊的准备法术清单改成神莓术。",s,world,[])
        self.assertIn("没有德鲁伊职业等级",refused["fixed_reply"])
        self.assertEqual(s,old)
        result=daily_magic.checkpoint("我把牧师的准备法术清单改成命令术。",s,world,[])
        self.assertEqual(result["plan"]["ops"][0]["class"],"牧师")
        self.assertEqual(result["evidence"][0]["id"],rules.build.PREPARATION_SOURCES["牧师"])
        c=s["party"]["hero"];self.assertEqual(s["minutes"],1);self.assertEqual(c["spellbooks"]["法师"]["prepared"],["护盾术"])
        c=self.level(s,**{"class":"法师"})
        limits={p["class"]:p for p in player_catalog.view(c)["preparation_limits"]}
        for job,lv,attr in (("法师",2,"int"),("牧师",1,"wis")):
            p=limits[job]
            self.assertEqual((p["class_level"],p["counted_levels"]),(lv,lv))
            self.assertEqual(p["limit"],max(1,lv+rules.mod(c,attr)))
            self.assertEqual(p["source"],rules.build.PREPARATION_SOURCES[job])
        self.assertEqual(c["spellbooks"]["牧师"]["prepared"],["命令术"])
        self.assertEqual(c["spellbooks"]["法师"]["prepared"],["护盾术"])
        rules.apply(s,[{"op":"rest","kind":"long"}])
        result=daily_magic.checkpoint("我今天以牧师身份只准备领域法术。",s,world,[])
        self.assertEqual(result["plan"]["ops"][0]["prepared"],[])
        books=s["party"]["hero"]["spellbooks"]
        self.assertEqual(books["法师"]["prepared"],["护盾术"])
        self.assertEqual(set(books["牧师"]["domain_spells"]),{"祝福术","疗伤术"})

    def test_domain_unlocks_follow_cleric_level_with_shared_slots(self):
        for domain,names in rules.DOMAIN.items():
            with self.subTest(domain=domain):
                state=self.new("法师",prepared=["护盾术"],abilities={"str":8,"dex":12,"con":14,"int":15,"wis":13,"cha":10})
                self.level(state,subclass="塑能学派")
                card=self.level(state,**{"class":"牧师","subclass":domain})
                self.assertGreaterEqual(len(card["slot_max"]),2)
                spells=[rules.SPELL_NAMES.get(s,s) for s in names.split()]
                for cleric_level in range(1,10):
                    if cleric_level>1:
                        op={"class":"牧师"}
                        if cleric_level in (4,8):op["asi"]=["wis","wis"]
                        card=self.level(state,**op)
                    book=card["spellbooks"]["牧师"]
                    expected={s:i//2+1 for i,s in enumerate(spells[:2*((cleric_level+1)//2)])}
                    self.assertEqual(book["domain_spells"],expected)
                    self.assertFalse(book["prepared"])
                    self.assertEqual(card["spellbooks"]["法师"]["prepared"],["护盾术"])

    def test_new_cantrip_and_spellbook_are_independent_of_daily_list(self):
        s=self.new("德鲁伊",prepared=["神莓术"]);self.level(s);self.level(s)
        c=s["party"]["hero"];v=rules.build.book_view(c,"德鲁伊");pool=rules.spells_for(v)
        new=next(n for n,k in pool.items() if not k and n not in c["spells"])
        c=self.level(s,asi=["wis","wis"],spells=[new])
        self.assertIn(new,c["spells"]);self.assertEqual(c["prepared"],["神莓术"])
        for job,page in [("牧师",58),("德鲁伊",66),("圣武士",84),("法师",114)]:
            line="".join(library.read(f"phb:p{page}")["text"].split())
            self.assertIn("完成长休后改变你的准备法术列表",line,job)
            self.assertIn("每个法术的每个环阶",line,job)

    def test_chat_quick_build_stores_a_short_list_with_or_without_default_authorization_for_book(self):
        for job,field in [("法师","魔法飞弹"),("牧师","曳光弹"),("德鲁伊","神莓术"),("法师","无")]:
            for exact in ("保留以上自选，",""):
                q=f"请为主角「叶笺」建卡：种族为人类，职业为{job}，背景为士兵。今日准备选{field}。{exact}其余按手册快速建卡。"
                ck=quick_build.checkpoint(q,rules.initial(),director.fresh_world())
                self.assertIsNotNone(ck,q)
                card=ck["state"]["party"]["hero"]
                self.assertEqual(card["prepared"],[field] if field!="无" else [])
                if job=="法师":
                    self.assertEqual(len(card["spells"]),9)
