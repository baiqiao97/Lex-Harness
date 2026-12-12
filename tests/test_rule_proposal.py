"""Extraction tests use a synthetic law and a mocked model, not legal accuracy evidence."""
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model
from lex_harness.rule_proposal import build_proposal, propose, compile_review, review_context_hash
from lex_harness.proof import evaluate
from lex_harness.store import encode
from lex_harness.validation import digest


class RuleProposalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.app=Application(self.tmp.name);self.k=self.app.knowledge
        self.sid=self.k.import_source(dict(title='合成测试（非法律）',category='law',version='test',start='2020-01-01',publisher='合成测试',url='https://example.org/fixture'),[('一','条件甲成立且没有例外乙时，允许请求履行。'),('二','其他规则尚有解释争议。')]);self.k.attest(self.sid,'合成测试')
        self.pids=[p['id'] for p in self.k.source_passages(self.sid)]
        self.selection={'source_ids':[self.sid],'passage_ids':[self.pids[0]]};self.date='2024-01-01'
        self.raw={'rules':[{'id':'R1','passage':'P1','effect':'履行请求','effect_quote':'允许请求履行','polarity':True,
                           'all':[{'atom':'甲','quote':'条件甲成立'}],'any':[],
                           'exceptions':[{'atom':'乙','quote':'例外乙'}],'encoding_note':'合成编码'}],'unresolved':[]}
    def build(self,raw=None,selection=None,date=None):
        return build_proposal(self.k,selection or self.selection,date or self.date,self.raw if raw is None else raw)
    def request(self,p=None):
        p=p or self.build()
        return {'proposal':p,'review':{'proposal_hash':p['proposal_hash'],'review_context_hash':review_context_hash(p['proposal_hash'],{'甲':'true','乙':'unknown'},{'履行请求':'result'},{'result':'结论'}),'reviewer':'外部测试评审','rule_notes':{'R1':'逐项核对合成条件'},
                'unresolved_note':'仅用于合成测试；未声称覆盖真实法律','semantics_checked':True,'coverage_checked':True,'fact_assumptions_checked':True},
                'facts':{'甲':'true','乙':'unknown'},'obligations':{'履行请求':'result'},'sections':{'result':'结论'}}
    def test_anchors_and_contract(self):
        p=self.build();self.assertEqual(p['status'],'candidate_only')
        a=p['anchors']['R1']['exceptions'][0];self.assertEqual(p['sources']['P1']['source']['quote'][a['start']:a['end']],a['quote'])
        self.assertEqual(p['proposal_hash'],digest(encode({k:v for k,v in p.items() if k!='proposal_hash'})))
        c=compile_review(self.k,self.request(p));r=evaluate(c['formal_contract'],self.k,self.date,[self.sid]);self.assertEqual(r['effects']['履行请求']['status'],'undetermined')
    def test_wrong_quote(self):
        r=deepcopy(self.raw);r['rules'][0]['exceptions'][0]['quote']='伪造例外'
        with self.assertRaises(ValueError):self.build(r)
    def test_model_cannot_supply_facts_or_review(self):
        for key in ('facts','review','formal_contract'):
            with self.subTest(key=key),self.assertRaises(ValueError):self.build(dict(self.raw,**{key:{}}))
    def test_coverage(self):
        s=dict(self.selection,passage_ids=self.pids)
        with self.assertRaises(ValueError):self.build(selection=s)
        raw=dict(self.raw,unresolved=[{'passage':'P2','reason':'未能编码'}]);self.assertEqual(len(self.build(raw,s)['unresolved']),1)
    def test_unreviewed_source(self):
        with self.assertRaises(ValueError):self.build(date='2019-01-01')
        with self.assertRaises(ValueError):self.build(selection=dict(self.selection,source_ids=['missing']))
    def test_review_flags_and_each_rule_required(self):
        for key in ('semantics_checked','coverage_checked','fact_assumptions_checked','rule_notes','proposal_hash'):
            req=self.request();req['review'][key]=False
            with self.subTest(key=key),self.assertRaises(ValueError):compile_review(self.k,req)
    def test_tampered_proposal_even_if_rehashed(self):
        req=self.request();p=req['proposal'];p['rules'][0]['polarity']=False
        p['proposal_hash']=digest(encode({k:v for k,v in p.items() if k!='proposal_hash'}));req['review']['proposal_hash']=p['proposal_hash']
        with self.assertRaises(ValueError):compile_review(self.k,req)
    def test_review_not_reusable_after_edit(self):
        req=self.request();raw=deepcopy(self.raw);raw['rules'][0]['polarity']=False;req['proposal']=self.build(raw)
        with self.assertRaises(ValueError):compile_review(self.k,req)
    def test_remote_share_gate_before_generation(self):
        with patch.object(Model,'_generate') as gen:
            with self.assertRaises(ValueError):propose(self.k,{'endpoint':'https://example.org/v1','name':'fixture'},dict(selection=self.selection,on_date=self.date,share_remote=False))
            gen.assert_not_called()
    def test_model_adapter_only_selected_passages(self):
        with patch.object(Model,'_generate',return_value=self.raw) as gen:
            p=propose(self.k,{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'},dict(selection=self.selection,on_date=self.date,share_remote=False))
        self.assertEqual(p,self.build());self.assertEqual(set(gen.call_args.args[1]['passages']),{'P1'});self.assertNotIn('其他规则',encode(gen.call_args.args[1]));self.assertFalse(gen.call_args.kwargs['share'])
    def test_cyclic_rules_rejected(self):
        raw=deepcopy(self.raw);raw['rules'][0]['all'][0]['atom']='履行请求'
        with self.assertRaises(ValueError):self.build(raw)
    def test_empty_rules_are_not_compilable(self):
        raw={'rules':[],'unresolved':[{'passage':'P1','reason':'无法安全编码'}]};p=self.build(raw)
        self.assertEqual(p['rules'],[])
        with self.assertRaises(ValueError):compile_review(self.k,self.request(p))
    def test_review_facts_hash_changes_and_derived_fact_rejected(self):
        a=self.request();b=deepcopy(a);b['facts']['乙']='false'
        with self.assertRaises(ValueError):compile_review(self.k,b)
        b['review']['review_context_hash']=review_context_hash(b['proposal']['proposal_hash'],b['facts'],b['obligations'],b['sections'])
        self.assertNotEqual(compile_review(self.k,a)['review_hash'],compile_review(self.k,b)['review_hash'])
        b['facts']['履行请求']='true'
        b['review']['review_context_hash']=review_context_hash(b['proposal']['proposal_hash'],b['facts'],b['obligations'],b['sections'])
        with self.assertRaises(ValueError):compile_review(self.k,b)
    def test_invalidation_after_proposal(self):
        req=self.request()
        with self.k.store.session(write=True) as db:db.execute('UPDATE sources SET end=? WHERE id=?',('2023-01-01',self.sid))
        with self.assertRaises(ValueError):compile_review(self.k,req)
    def test_still_effective_period_change_requires_new_review(self):
        req=self.request()
        with self.k.store.session(write=True) as db:db.execute('UPDATE sources SET end=? WHERE id=?',('2025-01-01',self.sid))
        with self.assertRaises(ValueError):compile_review(self.k,req)
    def test_invalidation_during_generation(self):
        def invalid(*a,**kw):
            with self.k.store.session(write=True) as db:db.execute('UPDATE sources SET end=? WHERE id=?',('2023-01-01',self.sid))
            return self.raw
        with patch.object(Model,'_generate',side_effect=invalid):
            with self.assertRaises(ValueError):propose(self.k,{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'},dict(selection=self.selection,on_date=self.date,share_remote=False))
    def test_compiled_contract_enters_existing_task(self):
        compiled=compile_review(self.k,self.request())
        self.app.configure({"model":{"endpoint":"http://127.0.0.1:7654/v1","name":"fixture"}})
        key=self.app.tasks.create(dict(question='合成规则效果',kind='reason',method='civil',query='合成规则',backend='model',reasoning_mode='formal',source_ids=compiled['source_ids'],on_date=compiled['on_date'],formal_contract=compiled['formal_contract'],model={'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'}))
        self.assertEqual(self.app.tasks.get(key)['options']['formal_contract'],compiled['formal_contract'])

if __name__=='__main__':unittest.main()
