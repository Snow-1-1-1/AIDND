from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from dm import campaign
from dm import handbook_service as handbook
from books import handbook_titles as titles
from books import library


class NaturalBookReadingTests(unittest.TestCase):
    def test_chinese_english_quotes_and_reader_requests(self):
        for pair in ['〈〉','“”','「」','『』',"''",'""','《》']:
            for verb in ['查','查一下','帮我查','给我看看']:
                q=f'{verb}《玩家手册》的{pair[0]}援助术{pair[1]}原文。'
                with self.subTest(q=q):
                    reply,refs=handbook.named_reading(q)
                    self.assertEqual([h['id'] for h in refs],['phb:r211-1998'],reply)
        q="查一下DMG里'Keoghtom's Ointment'的原文。"
        self.assertIn("Keoghtom's Ointment",titles.quoted_subjects(q))
        self.assertIn('卡夫统灵药',handbook.named_reading(q)[1][0]['title'])

    def test_intro_real_pages_ambiguity_and_page_scope(self):
        q='查《玩家手册》的〈优势与劣势〉原文'
        reply,refs=handbook.named_reading(q)
        self.assertIn('你想读哪一处',reply)
        self.assertEqual([r['id'] for r in refs],['phb:r7-771','phb:r173-999'])
        for p,sid in [(7,'phb:r7-771'),(173,'phb:r173-999')]:
            self.assertEqual([r['id'] for r in handbook.named_reading(f'查一下《玩家手册》第{p}页〈优势与劣势〉的原文。')[1]],[sid])

    def test_qualified_abbreviations_short_names_and_cross_page(self):
        for book,title,ids in [('城主指南','NPC 资料板',['dmg:r208-0']),('城主指南','门',['dmg:r79-866','dmg:r218-0']),
                               ('玩家手册','气',['phb:r78-541']),('玩家手册','大族谱',['phb:r29-423']),('城主指南','步骤12. 豁免DC',['dmg:r206-2112'])]:
            with self.subTest(title=title):self.assertEqual([a['id'] for a in handbook.named_reading(f'查《{book}》的〈{title}〉原文')[1]],ids)
        h=handbook.named_reading('给我看看《玩家手册》第275页〈形体变化〉原文。')[1][0]
        self.assertEqual(h['id'],'phb:r274-1584');self.assertIn('274–275',h['title'])
        self.assertIn('〔PDF p275〕',library.read(h['id'])['text'])

    def test_tables_of_contents_reopen_the_full_printed_page(self):
        for book in ('phb','dmg'):
            q=f'给我看看《{library.LABELS[book]}》目录。'
            reply,refs=handbook.named_reading(q)
            self.assertEqual([h['id'] for h in refs],[f'{book}:p3'])
            self.assertIn(library.read(f'{book}:p3')['text'],reply)
        self.assertEqual(len(handbook.named_reading('帮我查目录。')[1]),2)

    def test_unqualified_printed_table_captions_and_explicit_tables(self):
        captions=[('玩家手册','服务','phb:r159-230','phb:r159-638'),('城主指南','政治形式','dmg:r15-857','dmg:r15-1052'),
                  ('城主指南','外层位面','dmg:r45-363','dmg:r45-1295'),('城主指南','受训升级','dmg:r99-0','dmg:r99-187'),
                  ('城主指南','非玩家角色特性',None,'dmg:r210-438'),('城主指南','起始区域','dmg:r217-386','dmg:r217-612')]
        for book,name,prose,table in captions:
            q=f'查《{book}》的〈{name}〉原文'
            with self.subTest(q=q):
                answer,refs=handbook.named_reading(q)
                self.assertEqual([h['id'] for h in refs],([prose] if prose else [])+[table])
                self.assertEqual(bool(prose),'你想读哪一处' in answer)
                self.assertEqual([h['id'] for h in handbook.named_reading(f'查《{book}》的〈{name}表〉原文')[1]],[table])
                self.assertEqual([h['id'] for h in handbook.named_reading(f'查《{book}》中〈{name}〉这张表的原文')[1]],[table])

    def test_unmatched_title_does_not_return_an_unrelated_original(self):
        text,refs=handbook.named_reading('查《玩家手册》的〈晨星栽培术〉原文。')
        self.assertIn('未匹配',text);self.assertEqual(refs,[])
        self.assertIsNone(handbook.named_reading('我去查看告示上〈旅人须知〉的原文，仔细检查笔迹。'))
        self.assertIsNone(handbook.named_reading('查《玩家手册》的〈援助术〉原文，然后给同伴施放。'))
        mixed='查《城主指南》的〈门〉以及《玩家手册》的〈气〉原文。'
        groups=titles.groups(mixed,handbook.requested_books(mixed))
        self.assertEqual({h.book for h in groups['门']},{'dmg'});self.assertEqual({h.book for h in groups['气']},{'phb'})

    def test_menu_reopens_last_option_after_reload_and_expires(self):
        with TemporaryDirectory() as tmp,patch.dict(os.environ,{'AIDM_SAVE':str(Path(tmp)/'test.sqlite3')}),patch('dm.deepseek.ask',side_effect=AssertionError('应由原书入口处理')):
            campaign.init()
            with campaign.connection() as db:before=campaign.game(db)
            def send(q):return campaign.run(str(uuid4()),q)['messages'][-1]
            first=send('查《玩家手册》的〈生命值〉原文');self.assertEqual(len(first['evidence']),14)
            self.assertIn('14. ',first['text']);campaign.init()
            last=send('我选第十四项。');self.assertEqual([r['id'] for r in last['evidence']],['phb:r196-644'])
            self.assertFalse(last['rolls']);self.assertEqual(last['stats']['calls'],0)
            self.assertIsNone(titles.followup('我选第2项。',[first,last]));self.assertIsNone(titles.followup('我选第2项。',[]))
            first=send('查《城主指南》的〈门〉原文');self.assertIsNone(handbook.named_reading('不看了，现在我出发。',[{'role':'user','text':'查《城主指南》的〈门〉原文'},first]))
            self.assertEqual([h['id'] for h in send('最后一项。')['evidence']],['dmg:r218-0'])
            with campaign.connection() as db:self.assertEqual(before,campaign.game(db))
