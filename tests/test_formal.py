import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from lex_harness.application import Application
from lex_harness.formal import evaluate_graph, check_source

class FormalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.app=Application(self.tmp.name)
        self.source=self.app.knowledge.import_source(dict(title='合成规则（非真实法律）',category='law',version='test',start='2020-01-01',publisher='合成测试',url='https://example.org/fixture'),[('测试条款','条件甲成立且没有例外时，允许请求履行。')]);self.app.knowledge.attest(self.source,'合成测试')
        p=self.app.knowledge.source_passages(self.source)[0]
        self.citation={k:p[k] for k in ('passage_hash','identifier','version','locator')};self.citation.update(passage_id=p['id'],quote=p['text'])
        self.rule=dict(id='R1',effect='effect',polarity=True,all=['a'],any=[],exceptions=['x'],source=self.citation,encoding_note='人工编码的测试规则')
    def run_rules(self,facts,rules=None,date='2024-01-01',limit=16):
        return evaluate_graph(rules or [self.rule],facts,on_date=date,source_check=lambda s,d:check_source(self.app.knowledge,s,d),sensitivity_limit=limit)
    def status(self,facts,**kwargs):return self.run_rules(facts,**kwargs)['effects']['effect']['status']
    def test_applies_only_with_explicit_false_exception(self):
        self.assertEqual(self.status({'a':'true','x':'false'}),'supported_under_inputs')
        self.assertEqual(self.status({'a':'true'}),'undetermined')
    def test_exception_does_not_prove_opposite(self):
        self.assertEqual(self.status({'a':'true','x':'true'}),'undetermined')
    def test_disputed_fact_preserved(self):
        self.assertEqual(self.status({'a':'disputed','x':'false'}),'disputed')
    def test_conflicting_effects_not_arbitrarily_resolved(self):
        other=dict(self.rule,id='R2',polarity=False)
        self.assertEqual(self.status({'a':'true','x':'false'},rules=[self.rule,other]),'disputed')
    def test_unknown_opposition_is_not_ignored(self):
        other=dict(self.rule,id='R2',polarity=False,all=['b'],exceptions=[])
        self.assertEqual(self.status({'a':'true','x':'false'},rules=[self.rule,other]),'undetermined')
    def test_future_version(self):
        self.assertEqual(self.status({'a':'true','x':'false'},date='2019-01-01'),'undetermined')
    def test_hash_and_quote_validation(self):
        for field,bad in [('passage_hash','bad'),('quote','根本不存在的伪造引文')]:
            rule=deepcopy(self.rule);rule['source'][field]=bad
            self.assertEqual(self.status({'a':'true','x':'false'},rules=[rule]),'undetermined')
    def test_scope(self):
        self.assertEqual(check_source(self.app.knowledge,self.citation,'2024-01-01',scope=[]),'source_missing')
    def test_chain_and_counterfactual(self):
        next_rule=dict(self.rule,id='R2',effect='second',all=['effect'],exceptions=[])
        report=self.run_rules({'a':'true'},[next_rule,self.rule])
        self.assertEqual(report['dependency_order'],['effect','second'])
        self.assertEqual(report['effects']['second']['status'],'undetermined')
        changed=next(x for x in report['counterfactuals'] if x['hypothesis']=={'x':'false'})
        self.assertEqual(changed['changed_effects']['second'],'supported_under_inputs')
    def test_cycles_and_fact_overrides_rejected(self):
        with self.assertRaises(ValueError):self.run_rules({},[dict(self.rule,all=['effect'])])
        with self.assertRaises(ValueError):self.run_rules({'effect':'true'})
    def test_budget(self):
        report=self.run_rules({},limit=2)
        self.assertEqual(len(report['counterfactuals']),2);self.assertTrue(report['counterfactual_truncated'])
    def test_or_rule(self):
        rule=dict(self.rule,all=[],any=['a','b'],exceptions=[])
        self.assertEqual(self.status({'a':'false','b':'true'},rules=[rule]),'supported_under_inputs')
    def test_invalid_rule_not_silently_accepted(self):
        with self.assertRaises(ValueError):self.run_rules({},[dict(self.rule,all=['x'])])
        with self.assertRaises(ValueError):self.run_rules({'a':True})
