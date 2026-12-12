import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.case_scope import case_date, source_names, case_options
from evaluation.experiment_v3 import validate_cases, retrieve, plain, freeze, run, load_frozen, ARMS, RUBRIC
from evaluation.analyze_v3 import analyze
from evaluation.complex_preflight import audit
from evaluation.model_run import run_case
from lex_harness.model import configuration, Model
from lex_harness.application import Application

ROOT=Path(__file__).resolve().parents[1]/'evaluation'
CASES=json.loads((ROOT/'complex-cases-v4.json').read_text())
KEY=json.loads((ROOT/'complex-review-key-v4.json').read_text())
CFG=configuration(dict(endpoint='http://127.0.0.1:1/v1',name='fixture',json_schema=True))

class ComplexEvaluationTests(unittest.TestCase):
    def test_corpus_structure(self):
        self.assertEqual(len(validate_cases(CASES)),20)
        self.assertEqual(len({c['domain'] for c in CASES}),5)
        self.assertEqual(len({k['pair'] for k in KEY['cases'] if 'pair' in k}),5)
    def test_reject_bad_scope_or_date(self):
        c=CASES[0]
        for bad in (dict(c,source=c['sources'][0]),dict(c,sources=[]),dict(c,sources=c['sources']*2),dict(c,sources=['absent']),dict(c,date='2024-02-30'),dict(c,provisional_points=['leak'])):
            with self.assertRaises(ValueError):validate_cases([bad])
    def test_effective_dates(self):
        a,b=[retrieve(c,CFG) for c in CASES[:2]]
        self.assertTrue(a and b)
        self.assertEqual({e['title'] for e in a},{'中华人民共和国合同法'})
        self.assertEqual({e['title'] for e in b},{'中华人民共和国民法典'})
    def test_multiple_sources(self):
        c=CASES[2]; self.assertEqual({e['title'] for e in retrieve(c,CFG)},set(c['sources']))
        with TemporaryDirectory() as tmp:
            app=Application(tmp);app.load_public_starter();options,sources=case_options(app,c)
            self.assertEqual(source_names(c),[s['identifier'] for s in sources]);self.assertEqual(options['on_date'],case_date(c));self.assertEqual(len(options['source_ids']),2)
    def test_plain_date_and_no_key(self):
        with patch.object(Model,'_request',return_value={'choices':[{'message':{'content':'fixture'}}]}) as mocked:
            for arm in ('native','rag'):
                r=plain(CASES[0],CFG,arm);self.assertEqual(r['input']['date'],'2020-12-31');self.assertNotIn('provisional_points',str(mocked.call_args))
    def test_model_run_receives_scoped_options(self):
        # Intercept generation after the actual initial checkpoint to avoid network calls.
        with patch.object(Model,'_request',side_effect=RuntimeError('fixture no network')) as mock:
            report=run_case(CASES[0],CFG)
        self.assertEqual(mock.call_count,1);self.assertEqual(report['status'],'error');self.assertEqual(report['step'],1)
        self.assertEqual(report['on_date'],'2020-12-31');self.assertEqual([x['identifier'] for x in report['sources']],CASES[0]['sources'])
        self.assertTrue(report['retrieved']);self.assertTrue(all(x['date_state']=='effective' for x in report['retrieved']))
    def test_preflight(self):
        with patch.object(Model,'_request',side_effect=AssertionError('network forbidden')):
            report=audit(CASES,KEY)
        self.assertEqual(report['cases'],20);self.assertTrue(report['rows'][0]['all_visible']);self.assertTrue(report['rows'][1]['all_visible'])
    def test_preflight_rejects_outside_scope(self):
        key={'cases':[dict(KEY['cases'][0],required=[['中华人民共和国刑法','第十七条']])]}
        with self.assertRaises(ValueError):audit(CASES[:1],key)
    def test_freeze_and_blind_date(self):
        def fake(c,s,a): return dict(answer='fixture',metrics=dict(model_calls_started=1,http_requests_started=1,reported_usage=None,seconds=1,status='completed'),runs=[])
        with TemporaryDirectory() as t,patch('evaluation.experiment_v3.run_arm',side_effect=fake):
            root=Path(t)/'run';m=freeze(root,CFG,CASES[:1]);self.assertEqual(load_frozen(root)['cases'][0]['date'],'2020-12-31');run(root)
            folder=root/(CASES[0]['id']+'-01');packet=json.loads((folder/'blind-review.json').read_text());self.assertEqual(packet['source'],CASES[0]['sources']);self.assertEqual(packet['date'],'2020-12-31')
            review=dict(reviewer='fixture',independence_statement='synthetic',scores={label:dict(points=RUBRIC,critical_error=False,rationale='fixture') for label in m['planned_trials'][0]['mapping']});(folder/'review.json').write_text(json.dumps(review));self.assertTrue(analyze(root)['complete'])
            packet['date']='2021-01-01';(folder/'blind-review.json').write_text(json.dumps(packet));self.assertRaises(ValueError,analyze,root)
