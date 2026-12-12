import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.experiment_v3 import ARMS, RUBRIC, freeze, run, plain, retrieve, load_frozen, validate_cases, presentation
from evaluation.compare_reasoning import pilot_cases
from evaluation.analyze_v3 import analyze, interval
from lex_harness.model import configuration, Model

SETTINGS=configuration(dict(endpoint='http://127.0.0.1:3097/v1',name='fixture',json_schema=True))
CASE=pilot_cases()[0]

def fake_arm(case,settings,arm):
    return dict(answer='synthetic only '+arm,metrics=dict(model_calls_started=1,http_requests_started=1,reported_usage=None,seconds=1,status='completed'),runs=[])

class V3Tests(unittest.TestCase):
    def test_native_has_no_evidence_and_rag_uses_same_excerpts(self):
        payloads=[]
        def req(self,route,payload,*,share):
            payloads.append(payload);return {'choices':[{'message':{'content':'fixture'}}],'usage':{'prompt_tokens':8,'completion_tokens':2,'total_tokens':10}}
        with patch.object(Model,'_request',req):
            a=plain(CASE,SETTINGS,'native');b=plain(CASE,SETTINGS,'rag')
        self.assertEqual(a['answer'],'fixture');self.assertNotIn('evidence',a['input']);self.assertTrue(b['input']['evidence']);self.assertEqual(b['input']['evidence'],retrieve(CASE,SETTINGS));self.assertEqual(payloads[0]['messages'][0],payloads[1]['messages'][0]);self.assertEqual(b['measurement']['reported_usage']['total_tokens'],10)
    def test_remote_rejected(self):
        cfg=configuration(dict(endpoint='https://example.org/v1',name='fixture'))
        with TemporaryDirectory() as t:
            with self.assertRaises(ValueError):freeze(Path(t)/'x',cfg,[CASE])
        with self.assertRaises(ValueError):plain(CASE,cfg,'native')
    def test_case_validation(self):
        for cases in [[CASE,CASE],[dict(CASE,id='../evil')],[dict(CASE,answer='leak')],[dict(CASE,source='absent')]]:
            with self.assertRaises(ValueError):validate_cases(cases)
    def test_freeze_detects_tampering(self):
        with TemporaryDirectory() as t:
            root=Path(t)/'x';freeze(root,SETTINGS,[CASE]);self.assertEqual(len(load_frozen(root)['planned_trials'][0]['mapping']),7)
            with (root/'manifest.json').open('a') as f:f.write(' ')
            with self.assertRaises(ValueError):load_frozen(root)
    def test_resume_and_analysis(self):
        with TemporaryDirectory() as t,patch('evaluation.experiment_v3.run_arm',side_effect=fake_arm) as mock:
            root=Path(t)/'x';m=freeze(root,SETTINGS,[CASE]);self.assertEqual(run(root,max_arms=2),2);self.assertEqual(run(root),5);self.assertEqual(run(root),0);self.assertEqual(mock.call_count,7)
            folder=root/f"{CASE['id']}-01";self.assertFalse(analyze(root)['complete'])
            mapping=m['planned_trials'][0]['mapping'];review=dict(reviewer='synthetic',independence_statement='fixture only',scores={label:dict(points=dict(RUBRIC,legal_correctness=40 if arm=='adaptive_graph' else 20),critical_error=False,rationale='fixture') for label,arm in mapping.items()});(folder/'review.json').write_text(json.dumps(review),encoding='utf8')
            result=analyze(root);self.assertTrue(result['complete']);self.assertEqual(result['comparisons']['adaptive_graph_vs_graph']['primary_paired_mean'],20);self.assertIsNone(result['summary']['graph']['tokens']);self.assertIsNone(result['comparisons']['adaptive_graph_vs_graph']['bootstrap_95_case_cluster'])
    def test_interrupted_not_replayed(self):
        with TemporaryDirectory() as t,patch('evaluation.experiment_v3.run_arm',side_effect=RuntimeError('fixture interrupted')) as mock:
            root=Path(t)/'x';freeze(root,SETTINGS,[CASE]);
            with self.assertRaises(RuntimeError):run(root)
            with self.assertRaisesRegex(RuntimeError,'interrupted call'):run(root)
            self.assertEqual(mock.call_count,1)
    def test_bootstrap_case_cluster(self):
        self.assertEqual(interval([3,3]),[3,3]);self.assertIsNone(interval([3]))
    def test_presentation(self):
        r={'draft':{'claims':[{'section':'a','text':'论点','citations':[{'identifier':'法源','locator':'条文','quote':'引文'}]}],'assumptions':['假设一']},'sections':{'a':'标题'},'audit':{'private':'hidden'}}
        p=presentation(r);self.assertIn('法源 条文 引文',p);self.assertNotIn('hidden',p)
