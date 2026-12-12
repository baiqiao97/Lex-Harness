import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from evaluation.analyze_blind import aggregate, score_review,RUBRIC
from evaluation.experiment_v2 import ARMS

class BlindTests(unittest.TestCase):
    def packet(self):return {'rubric':RUBRIC,'candidates':[{'label':f'P{i}','draft':{'claims':[1]}} for i in range(4)]}
    def review(self):return {'reviewer':'fixture','independence_statement':'synthetic test only','scores':{f'P{i}':{'points':dict(RUBRIC),'critical_error':False,'rationale':'fixture'} for i in range(4)}}
    def test_invalid_score(self):
        review=self.review();review['scores']['P0']['points']['legal_correctness']=41
        with self.assertRaises(ValueError):score_review(self.packet(),review)
    def test_failed_draft_cannot_score_full(self):
        packet=self.packet();packet['candidates'][0]['draft']=None
        with self.assertRaises(ValueError):score_review(packet,self.review())
    def test_missing_candidates(self):
        review=self.review();review['scores'].pop('P0')
        with self.assertRaises(ValueError):score_review(self.packet(),review)
    def test_aggregation_missing_trial_and_missing_usage(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);put=lambda p,d:p.write_text(json.dumps(d),encoding='utf-8')
            put(root/'manifest.json',{'protocol':'v2','planned_trials':[{'case':'a','repeat':1},{'case':'a','repeat':2}]})
            d=root/'a-01';d.mkdir();put(d/'blind-review.json',self.packet());put(d/'review.json',self.review())
            put(d/'unblind-private.json',{'mapping':{f'P{i}':k for i,k in enumerate(ARMS)},'metrics':{k:{'model_calls_started':2,'reported_usage':None} for k in ARMS}})
            result=aggregate(root);self.assertFalse(result['complete']);self.assertEqual(result['missing_trials'],['a-02']);self.assertIsNone(result['summary']['graph']['case_balanced_mean_reported_tokens']);self.assertEqual(result['paired_comparisons']['graph_vs_search']['case_balanced_mean_paired_difference'],0)
