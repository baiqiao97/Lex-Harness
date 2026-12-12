"""Regressions found during final review, plus deterministic bounded stress."""
import io
import os
import random
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from lex_harness.application import Application
from lex_harness.dispatch import merge
from lex_harness.documents import extract_isolated
from lex_harness.model import Model, _excerpts
from lex_harness.tasks import BusyTask


def hit(i, source='allowed'):
    return {'id': str(i), 'source_id': source, 'title': '测试片段'+str(i),
            'locator': '测试位置', 'date_state': 'effective', 'category': 'law',
            'source_reviewed': True, 'text': '这里是合成测试规范原文，编号'+str(i)+'。'}


def word(xml):
    output=io.BytesIO()
    with ZipFile(output,'w') as z:
        z.writestr('word/document.xml',xml)
    return output.getvalue()


class FinalHandoffTests(unittest.TestCase):
    def test_fresh_retrieval_reaches_actual_compose_and_challenge_prompts(self):
        # Four rule-bound passages plus a full prior result set; both new queries
        # must reach the *actual* six-passage model serialization, not just storage.
        evidence=merge([hit(i) for i in range(12)],[],
                       [[hit(100,'revoked'),hit(101)], [hit(102)]],
                       allowed={'allowed'},bound_ids=['0','1','2','3'])
        context={'question':'合成案例','date':'2026-12-10','sections':{'a':'结果'},'evidence':evidence}
        model=Model({'endpoint':'http://127.0.0.1:1/v1','name':'fixture'})
        with patch.object(Model,'_generate',return_value={'claims':[],'assumptions':[],'open_questions':[]}) as gen:
            model.compose(context)
        actual=gen.call_args.args[1]['evidence']
        self.assertEqual({p['title'] for p in actual},{'测试片段'+str(i) for i in (0,1,2,3,101,102)})
        with patch.object(Model,'_generate',return_value={'C1':None}) as gen:
            model.challenge(context,[{'id':'C1','text':'合成论点','citations':[]}])
        self.assertEqual(gen.call_args.args[1]['evidence'],actual)

    def test_novel_slot_stress(self):
        rng=random.Random(20261211)
        for _ in range(250):
            prior=[hit(i) for i in range(12)];rng.shuffle(prior)
            count=rng.randrange(5);bound=[str(i) for i in range(count)]
            batches=[[hit(100,'revoked'),hit(101),hit(102)], [hit(101),hit(103)]]
            chosen=merge(prior,[],batches,allowed={'allowed'},bound_ids=bound)
            ids=[p['id'] for p in chosen]
            self.assertEqual(len(ids),len(set(ids)))
            self.assertLessEqual(len(ids),12)
            self.assertEqual(ids[:count],bound)
            self.assertNotIn('100',ids)
            self.assertTrue({'101','103'}<=set(ids[:6]))
            references,_=_excerpts({'evidence':chosen})
            self.assertTrue({'101','103'}<={p['id'] for p,q in references.values()})

    def test_no_ambient_pythonpath_or_site_startup(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);marker=root/'startup-ran'
            (root/'sitecustomize.py').write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n',encoding='utf8')
            raw=word('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>合成测试</w:t></w:r></w:p></w:document>')
            with patch.dict(os.environ,{'PYTHONPATH':d}):
                self.assertEqual(extract_isolated('测试.docx',raw,'note'),[['第 1 段','合成测试']])
            self.assertFalse(marker.exists())

    def test_isolated_parser_rejects_forbidden_xml(self):
        raw=word('<!DOCTYPE x [<!ENTITY x "禁止">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:document>')
        with self.assertRaises(ValueError): extract_isolated('test.docx',raw,'note')

    def test_parallel_task_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            app=Application(d)
            app.load_public_starter()
            def execute(i):
                key=app.tasks.create({'question':f'诚信原则压力测试 {i}','kind':'reason','backend':'offline','on_date':'2026-12-10'})
                result=app.tasks.run(key)
                self.assertEqual(result['stage'],3,result.get('error'))
                self.assertIn(result['state'],('unverified','awaiting_review'))
                return key
            with ThreadPoolExecutor(max_workers=6) as pool:
                keys=list(pool.map(execute,range(48)))
            self.assertEqual(len(set(keys)),48)
            reopened=Application(d)
            self.assertEqual({r['id'] for r in reopened.tasks.list()},set(keys))
            for key in keys:
                self.assertEqual(reopened.tasks.get(key)['stage'],3)
            with reopened.store.session() as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_active_lease_prevents_duplicate_worker(self):
        with tempfile.TemporaryDirectory() as d:
            app=Application(d)
            key=app.tasks.create({'question':'租约压力边界','kind':'reason','backend':'offline'})
            lease=app.tasks._acquire(key)
            with ThreadPoolExecutor(max_workers=8) as pool:
                def try_run(_):
                    try: app.tasks.run(key)
                    except BusyTask: return True
                    return False
                self.assertTrue(all(pool.map(try_run,range(32))))
            with app.store.session(write=True) as db:
                db.execute('UPDATE tasks SET lease_until=0 WHERE id=? AND lease=?',(key,lease))
            self.assertEqual(app.tasks.run(key)['stage'],3)
