import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from evaluation import compare_reasoning as comparison


class ComparisonTests(unittest.TestCase):
    def test_pilot_has_five_domains_and_reason_tasks(self):
        cases=comparison.pilot_cases()
        self.assertEqual(len(cases),5)
        self.assertEqual(len({c['domain'] for c in cases}),5)
        self.assertTrue(all(c['kind']=='reason' for c in cases))

    def test_blind_packet_and_equal_ceiling(self):
        def fake(case,settings,mode):
            return {'draft':{'claims':[{'section':'issues'}],'open_questions':[]},'audit':{'issues':[],'citations':[]},
                'sections':{'issues':'争点'},'step':3,'status':'awaiting_review','seconds':1,
                'model_calls_started':6 if mode=='search' else 2}
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'report'
            args=['compare','--endpoint','http://127.0.0.1:7654/v1','--model','fixture','--report-dir',str(output),'--case','civil-contract']
            with patch('sys.argv',args),patch.object(comparison,'measured',side_effect=fake) as mocked:
                comparison.main()
            self.assertEqual(mocked.call_count,4)
            manifest=json.loads((output/'manifest.json').read_text())
            self.assertEqual(manifest['max_calls']['search'],manifest['max_calls']['best_of_3_linear'])
            packet=json.loads((output/'civil-contract/blind-review.json').read_text())
            self.assertEqual(len(packet['candidates']),3)
            self.assertTrue(all(set(x)=={'label','draft'} for x in packet['candidates']))
            private=json.loads((output/'civil-contract/unblind-private.json').read_text())
            self.assertEqual(private['metrics']['best_of_3_linear']['model_calls_started'],6)

if __name__=='__main__':unittest.main()
