import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from evaluation.holdout import intake, freeze_external, analyze_external, fingerprint, normalized, sha, resolve_review
from evaluation.experiment_v3 import ARMS, RUBRIC, run, read
from evaluation.compare_reasoning import dump
from lex_harness.model import configuration

CFG=configuration(dict(endpoint='http://127.0.0.1:1/v1',name='fixture',json_schema=True))
ATT=dict(submitter='fixture submitter',independence_statement='synthetic only',origin_statement='test',no_training_use_statement='test')

def fixtures():
    a=dict(id='external-fixture-a',domain='民法',kind='reason',method='civil',source='中华人民共和国民法典',query='违约责任',question='假定某剧场租赁合同存在违约事实，租客主张利润损失，损失范围在订约时可以预见。说明条件。')
    b=dict(a,id='external-fixture-b',question=a['question'].replace('可以预见','无法预见'))
    key=dict(scope='synthetic fixture not independent',cases=[dict(id=c['id'],required=[['中华人民共和国民法典','第五百八十四条']],points=['PRIVATE_KEY_MARKER'],critical_errors=['fixture critical'],pair='fixture-pair',pair_criterion=f'criterion {i}') for i,c in enumerate([a,b])])
    return [a,b],key

def fake(c,s,a):
    return dict(answer='synthetic response '+a,metrics=dict(model_calls_started=1,http_requests_started=1,reported_usage=None,seconds=1,status='completed'),runs=[])

class HoldoutTests(unittest.TestCase):
    def test_declared_near_pair(self):
        cases,key=fixtures();r=intake(cases,key,ATT);self.assertTrue(r['eligible']);self.assertTrue(any(f['source']=='external_batch' and not f['blocking'] for f in r['flags']))
    def test_duplicate_pair_rejected(self):
        c,k=fixtures();c[1]['question']=c[0]['question'];self.assertFalse(intake(c,k,ATT)['eligible'])
    def test_undeclared_near_pair_rejected(self):
        c,k=fixtures()
        for row in k['cases']:row.pop('pair');row.pop('pair_criterion')
        self.assertFalse(intake(c,k,ATT)['eligible'])
    def test_known_development_overlap(self):
        c,k=fixtures();other=read(Path(__file__).resolve().parents[1]/'evaluation'/'complex-cases-v4.json')[0];c[0]['question']=other['question'].replace('。','！');self.assertFalse(intake(c,k,ATT)['eligible'])
    def test_normalization(self):
        self.assertEqual(normalized('Ａ 甲。\n本题为冻结快照研究：说明'),normalized('a甲'))
    def test_private_point_leak(self):
        c,k=fixtures();point='这是一段不应当直接写进模型输入的私有参考答案内容';k['cases'][0]['points']=[point];c[0]['query']+=point
        record=intake(c,k,ATT);self.assertFalse(record['eligible']);self.assertTrue(any(x['source']=='private_key_verbatim_overlap' for x in record['flags']));self.assertNotIn(point,str(record))
    def test_key_validation(self):
        c,k=fixtures();k['cases'][0]['required']=[['中华人民共和国民法典','不存在']];self.assertRaises(ValueError,intake,c,k,ATT)
    def test_pair_criterion_validation(self):
        c,k=fixtures();k['cases'][1]['pair_criterion']=k['cases'][0]['pair_criterion'];self.assertRaises(ValueError,intake,c,k,ATT)
    def test_freeze_no_private_content_and_analysis(self):
        c,k=fixtures()
        with TemporaryDirectory() as t, patch('evaluation.experiment_v3.run_arm',side_effect=fake) as mocked:
            root=Path(t)/'run';m=freeze_external(root,CFG,c,k,ATT);self.assertNotIn('PRIVATE_KEY_MARKER',(root/'manifest.json').read_text());run(root);self.assertEqual(mocked.call_count,14);self.assertNotIn('PRIVATE_KEY_MARKER',str(mocked.call_args_list))
            self.assertFalse(analyze_external(root,k)['complete'])
            for trial in m['planned_trials']:
                folder=root/(trial['case']+'-01');packet=read(folder/'blind-review.json');self.assertNotIn('PRIVATE_KEY_MARKER',str(packet));keysha=fingerprint(k);scores={label:dict(points=dict(RUBRIC),critical_error=False,rationale='synthetic',pair_pass=arm!='native') for label,arm in trial['mapping'].items()}
                a=dict(reviewer='reviewer A',independence_statement='synthetic',packet_sha256=sha(folder/'blind-review.json'),private_key_sha256=keysha,scores=scores)
                b=copy.deepcopy(a);b['reviewer']='reviewer B';label=next(iter(scores));b['scores'][label]['points']['legal_correctness']=30
                dump(folder/'review-a.json',a);dump(folder/'review-b.json',b)
                self.assertIsNone(resolve_review(folder,packet,keysha,True))
                adj=dict(reviewer='reviewer C',independence_statement='synthetic',packet_sha256=a['packet_sha256'],private_key_sha256=keysha,review_sha256=[sha(folder/'review-a.json'),sha(folder/'review-b.json')],scores={label:scores[label]});dump(folder/'adjudication.json',adj)
            r=analyze_external(root,k);self.assertTrue(r['complete']);self.assertEqual(r['pair_joint_pass']['native'],0);self.assertEqual(r['pair_joint_pass']['rag'],1);self.assertEqual(r['review_summary']['disagreements'],2);self.assertEqual(len(r['comparisons']['rag_vs_native']['cluster_differences']),1);self.assertIsNone(r['comparisons']['rag_vs_native']['bootstrap_95_independent_cluster'])
            k['cases'][0]['points'].append('changed');self.assertRaises(ValueError,analyze_external,root,k)
    def test_bound_review_rejects_tampering_and_same_reviewer(self):
        c,k=fixtures()
        with TemporaryDirectory() as t,patch('evaluation.experiment_v3.run_arm',side_effect=fake):
            root=Path(t)/'run';m=freeze_external(root,CFG,c,k,ATT);run(root);folder=root/(c[0]['id']+'-01');packet=read(folder/'blind-review.json');a=dict(reviewer='Reviewer A',independence_statement='synthetic',packet_sha256=sha(folder/'blind-review.json'),private_key_sha256=fingerprint(k),scores={x['label']:dict(points=dict(RUBRIC),critical_error=False,rationale='fixture',pair_pass=True) for x in packet['candidates']})
            dump(folder/'review-a.json',a);dump(folder/'review-b.json',dict(a,reviewer='reviewer a'));self.assertRaises(ValueError,resolve_review,folder,packet,fingerprint(k),True)
            (folder/'review-b.json').unlink();dump(folder/'review-b.json',dict(a,reviewer='B',packet_sha256='0'*64));self.assertRaises(ValueError,resolve_review,folder,packet,fingerprint(k),True)
