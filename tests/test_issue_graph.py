import unittest
from unittest.mock import patch
from copy import deepcopy
from lex_harness.issue_graph import components, splice, explore
from lex_harness.model import Model
import test_reasoning

class GraphTests(unittest.TestCase):
    def setUp(self):
        self.sections={'a':'甲','b':'乙'}
        self.draft={'claims':[dict(id='A',section='a',kind='legal',text='甲规则',citations=[],premises=[]),dict(id='B',section='b',kind='legal',text='乙规则',citations=[],premises=[])], 'counterarguments':[],'assumptions':[],'open_questions':[]}

    def test_union_dependencies_prevent_splice(self):
        other=deepcopy(self.draft);other['claims'][0]['premises']=['B']
        self.assertEqual(components(self.draft,other,self.sections),[('a','b')])
        self.assertIsNone(splice(self.draft,other,{'a'},self.sections))

    def test_assumptions_cannot_be_discarded(self):
        other=deepcopy(self.draft);other['assumptions']=['争议事实']
        self.assertIsNone(splice(self.draft,other,{'b'},self.sections))

    def test_broken_dependency(self):
        other=deepcopy(self.draft);other['claims'][0]['premises']=['missing']
        self.assertEqual(components(self.draft,other,self.sections),[])

    def test_splice_preserves_remapped_objections(self):
        other=deepcopy(self.draft);other['counterarguments']=[dict(claim_id='B',position='异议',response='回应',citations=[])]
        output=splice(self.draft,other,{'b'},self.sections)
        self.assertEqual(output['counterarguments'][0]['claim_id'],'R0')
        self.assertEqual({c['id'] for c in output['claims']},{'L0','R0'})

    def test_no_silent_coverage_loss(self):
        other=deepcopy(self.draft);other['claims'].pop()
        self.assertIsNone(splice(self.draft,other,{'b'},self.sections))

    def test_budget_includes_incompatible_nodes(self):
        other=deepcopy(self.draft);other['assumptions']=['不同前提']
        entries=[dict(strategy=i,draft=d,status='audited',evidence=[]) for i,d in enumerate((self.draft,other))]
        winner,trace=explore(entries,self.sections,lambda e: ({},(1,)),limit=1)
        self.assertEqual(trace['attempted'],1);self.assertEqual(trace['nodes'][0]['status'],'incompatible')
        self.assertEqual(winner['strategy'],0)

class GraphIntegration(unittest.TestCase):
    def test_graph_repairs_complementary_errors_and_saves_call_budget(self):
        fixture=test_reasoning.ReasoningSearchTest();fixture.setUp();self.addCleanup(fixture.doCleanups)
        key=fixture.create(mode='graph');a=fixture.draft(key);b=fixture.draft(key)
        a['claims'][0]['citations'][0]['quote']='第一处不存在的引文';b['claims'][1]['citations'][0]['quote']='第二处不存在的引文'
        with patch.object(Model,'compose',side_effect=[a,b]) as compose, patch.object(Model,'challenge',side_effect=fixture.oppose):
            task=fixture.app.tasks.run(key)
        self.assertEqual(task['state'],'awaiting_review', task['error'])
        self.assertEqual(compose.call_count,2)
        self.assertTrue(task['context']['reasoning_search']['selected'].startswith('graph:'))
        self.assertFalse(task['audit']['issues']);self.assertIsNone(task['review'])
        trace=task['context']['reasoning_search']['issue_graph']
        self.assertLessEqual(trace['attempted'],24)
