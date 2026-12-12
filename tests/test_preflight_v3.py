import unittest
from unittest.mock import patch
from pathlib import Path
from evaluation.preflight_v3 import audit
from evaluation.experiment_v3 import read
from lex_harness.model import Model

HERE=Path(__file__).resolve().parents[1]/'evaluation'
class PreflightTests(unittest.TestCase):
    def test_development_preflight_without_model(self):
        with patch.object(Model,'_request',side_effect=AssertionError('no model calls allowed')) as request:
            r=audit(read(HERE/'development-cases-v3.json'),read(HERE/'development-review-key-v3.json'))
        self.assertEqual(request.call_count,0);self.assertEqual(r['cases'],15);self.assertEqual(r['passages'],61)
        self.assertEqual(r['all_required_visible'],13)
        self.assertEqual({x['id'] for x in r['rows'] if not x['all_visible']},{'dev-criminal-age','dev-research-contract'})
    def test_reference_missing(self):
        cases=read(HERE/'development-cases-v3.json');keys=read(HERE/'development-review-key-v3.json');keys['cases'][0]['required_locators']=['not in corpus']
        with self.assertRaises(ValueError):audit(cases,keys)
