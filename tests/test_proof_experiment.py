"""Offline checks of the ablation protocol, not live model results."""
import tempfile
import unittest
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model, configuration
from lex_harness.proof import evaluate
from evaluation.proof_experiment import CASES, EFFECT, case_options, measure


class ProofExperimentTests(unittest.TestCase):
    def test_all_eight_independent_case_expectations_match_snapshot_rule(self):
        with tempfile.TemporaryDirectory() as folder:
            app=Application(folder);app.load_public_starter()
            for case in CASES:
                with self.subTest(case=case[0]):
                    options=case_options(app,case)
                    report=evaluate(options['formal_contract'],app.knowledge,options['on_date'],options['source_ids'])
                    self.assertEqual(report['effects'][EFFECT]['status'],case[2]);self.assertTrue(all(r['source_status']=='matched' for r in report['rules']))

    def test_ablation_same_initial_context_schema_and_final_gate(self):
        settings=configuration({'endpoint':'http://127.0.0.1:7654/v1','name':'fixture','json_schema':True})
        case=next(c for c in CASES if c[0]=='unknown_application')
        initial={};current={'guided':False,'compose':0}; calls=[]
        def generate(self,instructions,context,schema,name,*,share):
            calls.append(name)
            if name=='lex_opposition':
                return {cid:{'position':'其他条件或证据可能改变该规则的适用。','response':'应按给定假设逐项审查。','citations':[]} for cid in context['claims']}
            current['compose']+=1
            if current['compose']==1:initial[current['guided']]=(instructions,context,schema)
            # This fixture intentionally confuses unknown with support until it sees a repair directive.
            repaired='proof_feedback' in context['reasoning_directive']
            chapters={}
            for i,section in enumerate(context['sections'],1):
                key=section['key'];chapters[key]=[{'id':f'C{i}','kind':'inference' if key=='result' else 'legal',
                    'text':'假设不足时不能确定该规则的法律效果。' if key=='result' else '根据提供的规范核对适用条件。',
                    'citations':[{'excerpt_ref':'E1-1','relation':'support','as_of':None}], 'premises':['C1'] if key=='result' else []}]
            return dict(chapters=chapters,assumptions=[],open_questions=[],proof_assertions=[dict(effect=EFFECT,claim_id=chapters['result'][0]['id'],status='undetermined' if repaired else 'supported_under_inputs')])
        # `measure` wraps _generate, so this fixture still exercises the real compose adapter,
        # candidate search, and final persisted audit, without actual HTTP calls.
        with patch.object(Model,'_generate',generate):
            unguided=measure(case,settings,False)
            current.update(guided=True,compose=0)
            guided=measure(case,settings,True)
        self.assertEqual(initial[False],initial[True]);self.assertFalse(unguided['proof_gate_pass']);self.assertEqual(unguided['state'],'unverified')
        self.assertTrue(guided['conditional_status_match'],guided);self.assertTrue(guided['proof_gate_pass'],guided);self.assertEqual(guided['state'],'awaiting_review',guided)
        self.assertEqual((unguided['calls_started'],guided['calls_started']),(4,6))
        self.assertIsNone(guided['reported_usage'])

if __name__=='__main__':unittest.main()
