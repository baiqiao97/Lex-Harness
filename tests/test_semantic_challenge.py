"""Mocked judge tests; test protocol, not ability of a real judge."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from lex_harness.semantic_challenge import packet, challenge, normalize
from lex_harness.model import Model

class SemanticTests(unittest.TestCase):
    def setUp(self):
        f=make_fixture();f.setUp();self.addCleanup(f.doCleanups);self.f=f;self.t=f.t;self.key=f.parent
        self.config={'endpoint':'http://127.0.0.1:7654/v1','name':'judge-fixture'}
        self.request={'task_id':self.key,'share_remote':False}
        self.context=packet(self.t,self.key)['context'];self.cid=self.context['bindings'][0]['claim_id']
        self.raw={'decisions':[{'effect':'履行请求','verdict':'possible_conflict','findings':[{'claim_id':self.cid,'quote':'结论待定','category':'certainty','reason':'合成测试疑点'}],'note':'模拟输出，非真实语义判断'}]}
    def test_anchored_advisory_only(self):
        before=self.t.get(self.key)
        with patch.object(Model,'_generate',return_value=self.raw) as gen:
            out=challenge(self.t,self.config,self.request)
        self.assertEqual(out['status'],'advisory_only');self.assertEqual(gen.call_count,1);self.assertEqual(out['decisions'][0]['findings'][0]['start'],0);self.assertEqual(self.t.get(self.key),before)
        self.assertNotIn('context',out);self.assertNotIn('revision',gen.call_args.args[1]);self.assertNotIn('encoding_review_note',gen.call_args.args[1]['contract'])
    def test_no_issue_is_not_pass(self):
        raw=deepcopy(self.raw);raw['decisions'][0].update(verdict='no_issue_found',findings=[])
        with patch.object(Model,'_generate',return_value=raw):out=challenge(self.t,self.config,self.request)
        self.assertEqual(out['status'],'advisory_only');self.assertEqual(self.t.get(self.key)['state'],'awaiting_review')
    def test_fabricated_or_unknown_anchor(self):
        for k,v in [('quote','编造的原文'),('claim_id','C999'),('category','made_up')]:
            r=deepcopy(self.raw);r['decisions'][0]['findings'][0][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):normalize(self.context,r)
    def test_missing_duplicate_or_fake_obligation(self):
        for r in [{'decisions':[]},{'decisions':self.raw['decisions']*2},{'decisions':[dict(self.raw['decisions'][0],effect='不存在')]}]:
            with self.assertRaises(ValueError):normalize(self.context,r)
    def test_invalid_verdict_and_empty_conflict(self):
        for v,findings in [('approved',[]),('possible_conflict',[]),('no_issue_found',self.raw['decisions'][0]['findings'])]:
            r={'decisions':[dict(self.raw['decisions'][0],verdict=v,findings=findings)]}
            with self.assertRaises(ValueError):normalize(self.context,r)
    def test_duplicate_and_ambiguous_anchor(self):
        r=deepcopy(self.raw);r['decisions'][0]['findings']*=2
        with self.assertRaises(ValueError):normalize(self.context,r)
        ctx=deepcopy(self.context);next(c for c in ctx['claims'] if c['id']==self.cid)['text']+='结论待定'
        with self.assertRaises(ValueError):normalize(ctx,self.raw)
    def test_remote_authorization_and_revocation(self):
        with patch.object(Model,'_generate') as gen:
            with self.assertRaises(ValueError):challenge(self.t,{'endpoint':'https://example.org/v1','name':'judge'},self.request)
            self.f.app.research.decide(self.f.project,self.f.sid,'exclude','撤权')
            with self.assertRaises(ValueError):challenge(self.t,self.config,self.request)
            gen.assert_not_called()
    def test_changed_draft_during_call_invalidates_result(self):
        def gen(*a,**kw):
            draft=deepcopy(self.f.draft);draft['claims'][0]['text']='合成论点发生变化。';self.t.replace_draft(self.key,draft);return self.raw
        with patch.object(Model,'_generate',side_effect=gen):
            with self.assertRaises(ValueError):challenge(self.t,self.config,self.request)
    def test_revoked_during_call_invalidates_result(self):
        def gen(*a,**kw):
            self.f.app.research.decide(self.f.project,self.f.sid,'exclude','撤权');return self.raw
        with patch.object(Model,'_generate',side_effect=gen):
            with self.assertRaises(ValueError):challenge(self.t,self.config,self.request)
    def test_structural_mismatch_never_sent(self):
        d=deepcopy(self.f.draft);d['proof_assertions'][0]['status']='supported_under_inputs';self.t.replace_draft(self.key,d)
        with patch.object(Model,'_generate') as gen:
            with self.assertRaises(ValueError):challenge(self.t,self.config,self.request)
            gen.assert_not_called()


def make_fixture():
    from test_revision import RevisionTests
    return RevisionTests()
