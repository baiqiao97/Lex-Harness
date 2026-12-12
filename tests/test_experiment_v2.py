import unittest
from evaluation.experiment_v2 import usage_fields, sum_usage, arm_metrics, ARMS
class ExperimentTests(unittest.TestCase):
    def test_missing_usage_not_zero(self):
        self.assertIsNone(usage_fields({}));self.assertIsNone(sum_usage([None,{'total_tokens':1}]))
    def test_validation(self):
        self.assertIsNone(usage_fields({'usage':{'prompt_tokens':1,'completion_tokens':True,'total_tokens':2}}))
        self.assertIsNone(usage_fields({'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':3}}))
    def test_independent_arms_and_costs(self):
        self.assertEqual(ARMS['best_of_3_linear'],('linear',)*3)
        self.assertEqual(ARMS['graph'],('graph',))
        def report(n):return {'draft':None,'audit':None,'step':1,'status':'error','measurement':{'model_calls_started':2,'http_requests_started':2,'reported_usage':{'prompt_tokens':n,'completion_tokens':n,'total_tokens':2*n},'seconds':1}}
        idx,m=arm_metrics([report(2),report(3),report(4)])
        self.assertEqual(idx,0);self.assertEqual(m['reported_usage']['total_tokens'],18);self.assertEqual(m['model_calls_started'],6)
