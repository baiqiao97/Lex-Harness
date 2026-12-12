import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from evaluation.retrieval_quality import coverage
from evaluation.source_quality_v2 import evaluate
from lex_harness.application import Application
from lex_harness.model import _excerpts, _ground_citations, Model
from lex_harness.validation import digest

BASE=Path(__file__).resolve().parents[1]
E=BASE/'docs/evidence/source-quality-v2'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def row(text,category='law'):
    return dict(text=text,category=category,title='合成规范',locator='第一条',date_state='effective',identifier='合成',version='测试',id='p')

class SourceQualityV2Tests(unittest.TestCase):
    def test_legal_many_clauses_full_and_exact(self):
        s='。'.join(f'第{i}项条件具备时应另行核对例外规定' for i in range(22))+'。'
        refs, out=_excerpts({'evidence':[row(s)]})
        self.assertEqual(coverage(s,out[0]['excerpts'].values())['fraction'],1)
        self.assertFalse(out[0]['excerpt_truncated'])
        self.assertLessEqual(len(refs),8)
        self.assertTrue(all(q in s and len(q)<=135 for _,q in refs.values()))
        self.assertLess(coverage(s,_excerpts({'evidence':[row(s)]},legacy=True)[1][0]['excerpts'].values())['fraction'],1)
        claims=[dict(citations=[dict(excerpt_ref=next(iter(refs)),relation='support')])]
        _ground_citations(claims,refs);self.assertIn(claims[0]['citations'][0]['quote'],s)
    def test_long_legal_excerpt_discloses_truncation(self):
        s=''.join(f'{i:04}条款条件及例外规定。' for i in range(180))
        refs,out=_excerpts({'evidence':[row(s)]*8})
        self.assertEqual(len(out),6);self.assertEqual(len(refs),48)
        self.assertTrue(all(x['excerpt_truncated'] for x in out))
        self.assertTrue(all(len(q)<=135 and q in s for _,q in refs.values()))
    def test_nonlegal_unchanged(self):
        x={'evidence':[row('这是用于测试非法律文献摘录边界的原文。','paper')]}
        self.assertEqual(_excerpts(x),_excerpts(x,legacy=True))
    def test_new_copyright_period_and_old_version_upgrade(self):
        with tempfile.TemporaryDirectory() as d:
            app=Application(d);old=app.knowledge.import_bundle(read(E/'copyright-before.json'))
            old_passage=app.knowledge.source_passages(old)[0]
            app=Application(d);app.load_public_starter()
            new=app.knowledge.source(old)['id'] # old retained, direct lookup not overwritten
            self.assertEqual(new,old)
            corrected=app.knowledge.passage(old_passage['id'])['replacement_id'];self.assertIsNotNone(corrected)
            self.assertEqual(app.knowledge.source(corrected)['start'],'2021-06-01')
            self.assertIsNone(app.knowledge.source(corrected)['attestation'])
            self.assertFalse(app.knowledge.search('摄影作品',on_date='2021-05-31',source_ids=[old,corrected]))
            self.assertTrue(app.knowledge.search('摄影作品',on_date='2021-06-01',source_ids=[corrected]))
            self.assertEqual(app.load_public_starter(),app.load_public_starter())
    def test_review_manifest_fingerprints(self):
        current=read(BASE/'lex_harness/resources/public-sources.json')
        audit=read(E/'source-review.json')
        self.assertEqual(sum(len(s['passages']) for s in audit['sources']),61)
        for s,r in zip(current,audit['sources']):
            self.assertEqual(s['metadata']['identifier'],r['source'])
            self.assertEqual([digest(p['text']) for p in s['passages']],[p['sha256'] for p in r['passages']])
    def test_cross_source_probes_no_model(self):
        with patch.object(Model,'_request',side_effect=AssertionError('no model')) as m:
            r=evaluate(read(BASE/'evaluation/retrieval-probes-v2.json'),read(BASE/'evaluation/retrieval-probes-key-v2.json'))
        self.assertEqual(m.call_count,0);self.assertEqual(r['summary']['old']['complete'],4)
        self.assertEqual(r['summary']['new_excerpt']['complete'],8)
    def test_cross_source_reference_must_exist(self):
        cases=read(BASE/'evaluation/retrieval-probes-v2.json');keys=read(BASE/'evaluation/retrieval-probes-key-v2.json')
        keys[0]['required']=[['不存在的法源','第一条']]
        with self.assertRaises(ValueError):evaluate(cases,keys)
