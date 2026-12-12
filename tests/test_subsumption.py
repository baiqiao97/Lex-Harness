"""Local evidence lead and condition trace regression tests; synthetic materials only."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from lex_harness.semantic_gaps import collect, current, plan
from lex_harness.subsumption import report, review
from lex_harness.model import Model
import test_fact_proposal
import test_semantic_repair


class SubsumptionTests(unittest.TestCase):
    def setUp(self):
        self.f=test_fact_proposal.FactProposalTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
    def test_trace_binds_norm_fact_and_exception(self):
        r=report(self.f.k,self.f.joint());rule=r['rules'][0];a=rule['conditions']['all'][0];b=rule['conditions']['exceptions'][0]
        self.assertEqual(a['rule_anchor']['quote'],'条件甲成立');self.assertEqual(a['state'],'true')
        self.assertEqual(a['accepted'][0]['anchor']['quote'],'条件甲已经成立');self.assertEqual(b['state'],'unknown')
        self.assertEqual(b['accepted'][0]['role'],'allegation');self.assertTrue(b['needs_review'])
        self.assertEqual(r['effects']['履行请求']['status'],'undetermined');self.assertEqual(r['unresolved_facts'],['乙'])
    def test_no_implicit_false_or_approval(self):
        req=self.f.joint();r=report(self.f.k,req)
        self.assertEqual(r['status'],'conditional_review_trace');self.assertNotIn('approved',r)
        self.assertIn('乙',r['unresolved_facts']);self.assertTrue(r['counterfactuals'])
        self.assertEqual(req,self.f.joint())
    def test_modified_input_rejected(self):
        req=self.f.joint();req['fact_request']['fact_proposal']['materials'][0]['text']+='改变'
        with self.assertRaises(ValueError):report(self.f.k,req)
    def test_unreviewed_hypothesis_rejected(self):
        req=self.f.joint();req['fact_request']['review']['decisions']['乙']['state']='false'
        with self.assertRaises(ValueError):report(self.f.k,req)
    def review_request(self):
        case=self.f.joint();r=report(self.f.k,case)
        return {'case':case,'review':{'report_hash':r['report_hash'],'reviewer':'第三评审','conditions':{'R1':{'all':{'甲':{'verdict':'aligned','note':'原文与命题一致'}},'any':{},'exceptions':{'乙':{'verdict':'uncertain','note':'仅单方陈述，例外待查'}}}}}}
    def test_independent_condition_review_preserves_uncertainty(self):
        req=self.review_request();r=review(self.f.k,req);self.assertEqual(r['status'],'review_findings_present');self.assertEqual(r['findings'][0]['atom'],'乙');self.assertEqual(r['unresolved_facts'],['乙'])
        req['review']['conditions']['R1']['exceptions']['乙']['verdict']='aligned';r=review(self.f.k,req);self.assertEqual(r['status'],'no_mapping_issue_reported');self.assertEqual(r['unresolved_facts'],['乙'])
    def test_review_rejects_missing_condition_reused_reviewer_and_wrong_hash(self):
        for mode in ('omit','same','hash'):
            req=self.review_request()
            if mode=='omit':req['review']['conditions']['R1']['exceptions']={}
            elif mode=='same':req['review']['reviewer']=req['case']['fact_request']['review']['reviewer']
            else:req['review']['report_hash']='invalid'
            with self.subTest(mode=mode),self.assertRaises(ValueError):review(self.f.k,req)
    def test_invalid_source_rejected(self):
        req=self.f.joint()
        with self.f.k.store.session(write=True) as db:db.execute('UPDATE sources SET end=? WHERE id=?',('2023-01-01',self.f.sid))
        with self.assertRaises(ValueError):report(self.f.k,req)


class GapTests(unittest.TestCase):
    def setUp(self):
        f=test_semantic_repair.RepairTests();f.setUp();self.addCleanup(f.doCleanups);self.f=f;self.t=f.t;self.k=f.f.app.knowledge
        self.new=self.k.import_source(dict(title='合成证据线索',category='evidence',version='test'),[('材料一','举证责任 证明标准 待证事实 例外 抗辩 阻却 构成要件 适用条件')]);self.scope=[f.f.source,self.new]
        self.key=f.f.create(semantic_repair=True,semantic_gap_search=True,source_ids=self.scope,adaptive_search=True,search_call_budget=2,query='zzzznohit')
        self.draft=f.draft
        self.row=self.t.get(self.key)
        self.decisions=[{'effect':'effect','verdict':'uncertain','findings':[],'note':'测试'}]
        self.scope_fn=lambda db=None:self.scope
    def collect(self,scope=None,prior=()):
        return collect(self.row,self.decisions,self.k,scope or self.scope_fn,prior_ids=prior)
    def test_actual_sqlite_lead_and_scope(self):
        r=self.collect();ids={p['source_id'] for run in r['runs'] for p in run['leads']};self.assertIn(self.new,ids)
        self.assertTrue(current(r,self.row,self.k,self.scope_fn));self.assertEqual(r['status'],'advisory_only')
        self.assertFalse(current(r,self.row,self.k,lambda db=None:[self.f.f.source]))
        self.assertNotIn(self.new,{p['source_id'] for run in self.collect(lambda db=None:None)['runs'] for p in run['leads']})
    def test_no_repeat_or_clear_judgment_queries(self):
        pid=self.k.source_passages(self.new)[0]['id'];r=self.collect(prior=[pid]);self.assertNotIn(pid,{p['id'] for run in r['runs'] for p in run['leads']})
        self.decisions[0]['verdict']='no_issue_found';self.assertEqual(self.collect()['runs'],[])
    def test_untrusted_feedback_never_enters_query(self):
        trace={'effects':{'effect':{}},'unresolved_facts':['x']};d=[{'effect':'effect','verdict':'possible_conflict','findings':[{'category':x,'reason':'UNTRUSTED_TEXT','quote':'PRIVATE_QUOTE'} for x in ('condition','exception','time')]}]
        q=plan(d,trace,'案件');self.assertEqual(len(q),2);self.assertTrue(all('UNTRUSTED_TEXT' not in x['query'] and 'PRIVATE_QUOTE' not in x['query'] for x in q))
    def test_stale_and_tampered_lead(self):
        r=self.collect();bad=deepcopy(r);bad['unresolved_facts']=[];self.assertFalse(current(bad,self.row,self.k,self.scope_fn))
        with self.k.store.session(write=True) as db:db.execute('UPDATE sources SET title=? WHERE id=?',('修改',self.new))
        self.assertFalse(current(r,self.row,self.k,self.scope_fn))
    def test_integrated_advisory_only_and_no_extra_model_calls(self):
        # Initial retrieval deliberately misses the new lead; local hint finds it.
        out,gen,judge=self.f.run_case([self.f.before,self.f.patch,self.f.after],key=self.key,draft=self.draft)
        self.assertEqual(out['state'],'awaiting_review',out.get('error'));log=self.f.record(out)
        self.assertEqual(log['gap_status'],'completed');self.assertEqual(log['status'],'patch_selected');self.assertEqual(judge.call_count,3)
        self.assertEqual(log['gap_report']['status'],'advisory_only');self.assertTrue(any(r['leads'] for r in log['gap_report']['runs']))
        self.assertTrue(all('gap_report' not in c.args[1] and '语义缺口的本地检索线索' not in str(c.args[1]) for c in judge.call_args_list))
        self.assertIn('语义缺口的本地检索线索',self.t.render(self.key));self.assertIn('合成证据线索',self.t.render(self.key))
        self.assertIsNone(out['review'])
    def test_paired_local_only_ablation_keeps_model_inputs_and_draft(self):
        control=self.f.f.create(semantic_repair=True,source_ids=self.scope,adaptive_search=True,search_call_budget=2,query='zzzznohit')
        answers=[self.f.before,self.f.patch,self.f.after]
        a,_,ja=self.f.run_case(answers,key=control,draft=self.draft)
        b,_,jb=self.f.run_case(answers,key=self.key,draft=self.draft)
        self.assertEqual(a['draft'],b['draft']);self.assertEqual(a['options']['formal_contract'],b['options']['formal_contract'])
        self.assertEqual(ja.call_args_list,jb.call_args_list);self.assertEqual(ja.call_count,3)
        self.assertNotIn('gap_report',self.f.record(a));self.assertTrue(self.f.record(b)['gap_report']['runs'])
    def test_stale_leads_hidden_in_export(self):
        self.f.run_case([self.f.before,self.f.patch,self.f.after],key=self.key,draft=self.draft)
        self.assertIn('合成证据线索',self.t.render(self.key))
        with self.k.store.session(write=True) as db:db.execute('UPDATE sources SET title=? WHERE id=?',('修改后的线索标题',self.new))
        output=self.t.render(self.key);self.assertNotIn('合成证据线索',output);self.assertNotIn('修改后的线索标题',output);self.assertIn('历史检索线索已失效',output)
    def test_unanchored_uncertainty_still_retrieves(self):
        before=deepcopy(self.f.after);before['decisions'][0]['verdict']='uncertain'
        out,_,judge=self.f.run_case([before],key=self.key,draft=self.draft)
        self.assertEqual(judge.call_count,1);self.assertEqual(self.f.record(out)['status'],'no_anchored_conflict');self.assertTrue(self.f.record(out)['gap_report']['runs'])
    def test_requires_opt_in(self):
        for args in ({'semantic_gap_search':True},{'semantic_gap_search':'true','semantic_repair':True}):
            with self.assertRaises(ValueError):self.f.f.create(**args)

if __name__=='__main__':unittest.main()
