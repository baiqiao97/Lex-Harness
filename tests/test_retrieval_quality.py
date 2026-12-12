import unittest
from pathlib import Path
from unittest.mock import patch
from evaluation.retrieval_quality import coverage, fuse, evaluate, visible
from evaluation.experiment_v3 import read
from lex_harness.model import Model

HERE=Path(__file__).resolve().parents[1]/'evaluation'

class RetrievalQualityTests(unittest.TestCase):
    def test_fusion_is_deterministic_and_deduplicated(self):
        a,b,c=({'id':v} for v in 'abc')
        self.assertEqual([x['id'] for x in fuse([a,b,b],[c,b])],['b','a','c'])
        self.assertEqual(fuse([],[]),[])
    def test_character_coverage_conservative(self):
        self.assertEqual(coverage('甲乙 丙丁', ['甲乙','丙丁'])['fraction'],1)
        self.assertEqual(coverage('甲乙甲乙',['甲乙'])['fraction'],0.5)
        self.assertEqual(coverage('甲乙丙丁',['并不存在'])['fraction'],0)
    def test_real_model_visible_limit(self):
        hits=[dict(id=str(i), title='合成来源',locator=str(i),date_state='effective',text='合成测试条文不少于八个字符。') for i in range(12)]
        self.assertEqual([r['locator'] for r in visible(hits)],list(map(str,range(6))))
    def test_real_sqlite_development_comparison(self):
        with patch.object(Model,'_request',side_effect=AssertionError('no model')) as call:
            report=evaluate(read(HERE/'development-cases-v3.json'),read(HERE/'development-review-key-v3.json'))
        self.assertEqual(call.call_count,0)
        self.assertEqual(report['summary'],{'baseline':13,'question':12,'rrf_candidate':14})
        self.assertEqual([r['id'] for r in report['rows'] if not r['variants']['rrf_candidate']['all_visible']],['dev-research-contract'])
        self.assertLess(report['rows'][0]['variants']['baseline']['required_text_coverage']['第一百八十八条']['fraction'],1)
