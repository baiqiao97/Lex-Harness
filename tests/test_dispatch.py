"""Synthetic scheduler tests, not a measure of legal performance."""
import unittest
from unittest.mock import patch
from copy import deepcopy
from lex_harness.dispatch import plan, merge
from lex_harness.model import Model, ModelError
from lex_harness.tasks import Tasks
from test_reasoning import ReasoningSearchTest
from test_proof import ProofTests
# Reuse fixtures without inheriting their tests into discovery.

class DispatchTest(unittest.TestCase):
    setUp=ReasoningSearchTest.setUp
    create=ReasoningSearchTest.create
    draft=ReasoningSearchTest.draft
    oppose=staticmethod(ReasoningSearchTest.oppose)

    def run_case(self,k,drafts):
        with patch.object(Model,'compose',side_effect=drafts) as gen,patch.object(Model,'challenge',side_effect=self.oppose):
            result=self.app.tasks.run(k)
        return result,gen

    def test_second_attempt_uses_specific_gap(self):
        k=self.create(adaptive_search=True,search_call_budget=4)
        r,g=self.run_case(k,[self.draft(k,bad=True),self.draft(k)])
        self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        t=r['context']['reasoning_search'];a=t['attempts'][1]
        self.assertEqual(a['dispatch']['action'],'gap_repair')
        self.assertIn('authority',a['dispatch']['groups'])
        self.assertIn('quote_mismatch',g.call_args_list[1].args[0]['reasoning_directive']['audit_codes'])
        self.assertIn('原文',a['retrieval_runs'][0]['query']);self.assertEqual(a['retrieval_runs'][0]['status'],'completed')
        self.assertEqual(sum(a['calls_reserved'] for a in t['attempts']),4)

    def test_clean_candidate_still_gets_independent_challenge(self):
        k=self.create(adaptive_search=True)
        r,g=self.run_case(k,[self.draft(k),self.draft(k)])
        self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        self.assertEqual(g.call_count,2)
        self.assertEqual(r['context']['reasoning_search']['attempts'][1]['dispatch']['action'],'independent')

    def test_two_call_budget_stops_without_false_approval(self):
        k=self.create(adaptive_search=True,search_call_budget=2)
        r,g=self.run_case(k,[self.draft(k,bad=True)])
        self.assertEqual(g.call_count,1);self.assertEqual(r['state'],'unverified',r.get('error'))
        self.assertEqual(r['context']['reasoning_search']['dispatch_budget']['extra_local_query_ceiling'],0)

    def test_repeated_queries_not_reissued(self):
        k=self.create(adaptive_search=True)
        r,g=self.run_case(k,[self.draft(k,bad=True)]*3)
        self.assertEqual(g.call_count,3);self.assertEqual(r['state'],'unverified')
        t=r['context']['reasoning_search'];q=[x['query'] for a in t['attempts'] for x in a['retrieval_runs']]
        self.assertEqual(len(q),len(set(q)));self.assertLessEqual(len(q),4)

    def test_source_change_during_compose_blocks_challenge(self):
        k=self.create(adaptive_search=True,search_call_budget=2)
        def mutate(*args,**kw):
            with self.app.store.session(write=True) as db:
                db.execute('UPDATE passages SET text=? WHERE id=?',('变化的片段',self.passage['id']))
            return self.draft(k)
        with patch.object(Model,'compose',side_effect=mutate),patch.object(Model,'challenge',side_effect=self.oppose) as judge:
            r=self.app.tasks.run(k)
        self.assertEqual(judge.call_count,0);self.assertEqual(r['state'],'error')

    def test_resume_does_not_repeat_reserved_attempt(self):
        k=self.create(adaptive_search=True,search_call_budget=4);self.app.tasks.run(k,1)
        from lex_harness.store import encode
        with self.app.store.session(write=True) as db:
            row=self.app.tasks._row(db,k)
            row['context']['reasoning_search']={'attempts':[{'strategy':0,'status':'reserved','calls_reserved':2,'dispatch':{'queries':[]},'retrieval_runs':[]}], 'selected':None}
            db.execute('UPDATE tasks SET context=? WHERE id=?',(encode(row['context']),k))
        r,g=self.run_case(k,[self.draft(k)])
        self.assertEqual(g.call_count,1);self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        self.assertEqual(sum(a['calls_reserved'] for a in r['context']['reasoning_search']['attempts']),4)

    def test_budget_and_mode_validation(self):
        for b in (1,3,8,True,'4',None):
            with self.subTest(b=b),self.assertRaises(ValueError): self.create(adaptive_search=True,search_call_budget=b)
        with self.assertRaises(ValueError):self.create(search_call_budget=4)
        with self.assertRaises(ValueError):self.create(mode='linear',adaptive_search=True)
        with self.assertRaises(ValueError):self.create(adaptive_search='true')

    def test_dynamic_queries_find_new_passage_within_scope(self):
        # Controlled retrieval fixture to isolate dispatch from FTS scoring.
        extra=self.app.knowledge.import_source({'title':'第二测试规范','category':'law','version':'fixture','publisher':'测试','url':'https://example.org/extra','start':'2020-01-01'},[('原文','第二份测试法律规范的条件与例外。')])
        self.app.knowledge.attest(extra,'测试')
        k=self.create(adaptive_search=True,search_call_budget=4,source_ids=[self.source,extra])
        original=Tasks._retrieve
        def retrieve(task,row):
            result=original(task,row)
            if row['options']['query']=='测试条件':result['evidence']=[e for e in result['evidence'] if e['source_id']==self.source]
            else:result['evidence']=original(task,dict(row,options=dict(row['options'],query='第二份测试法律规范')))['evidence']
            return result
        with patch.object(Tasks,'_retrieve',retrieve):
            r,g=self.run_case(k,[self.draft(k,bad=True),self.draft(k)])
        self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        self.assertIn(extra,{p['source_id'] for p in g.call_args_list[1].args[0]['evidence']})
        self.assertGreater(r['context']['reasoning_search']['attempts'][1]['dispatch']['novel_evidence_count'],0)

    def test_real_fts_adds_new_source(self):
        extra=self.app.knowledge.import_source({'title':'法律依据补充','category':'law','version':'fixture','publisher':'合成机构','url':'https://example.org/extra-real','start':'2020-01-01'},[('条文','法律依据原文规定抗辩权与请求权。')])
        self.app.knowledge.attest(extra,'测试')
        k=self.create(adaptive_search=True,search_call_budget=4,source_ids=[self.source,extra],query='测试')
        initial=self.app.tasks.run(k,1)['context']['evidence']
        self.assertNotIn(extra,{p['source_id'] for p in initial})
        r,g=self.run_case(k,[self.draft(k,bad=True),self.draft(k)])
        self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        self.assertIn(extra,{p['source_id'] for p in g.call_args_list[1].args[0]['evidence']})

    def test_query_planner_bounded_no_model_claim_text(self):
        prev={'draft':{'claims':[{'id':'c','section':'result','text':'UNTRUSTED_PAYLOAD'}]}}
        issues=[{'code':c,'claim_id':'c'} for c in ('quote_mismatch','ineffective_version','missing_counterargument')]
        p=plan(1,'甲'*500,{'result':'法律结论'},prev,issues,set(),'法条')
        self.assertEqual(len(p['queries']),2);self.assertTrue(all(len(q)<=500 and 'UNTRUSTED' not in q for q in p['queries']))
        self.assertEqual(p['groups'],['authority','time'])

    def test_logic_only_gap_needs_no_retrieval(self):
        p=plan(1,'事实',{}, {'draft':{'claims':[]}},[{'code':'proof_status_mismatch','claim_id':None}],set(),'法条')
        self.assertEqual(p,{'action':'gap_repair','groups':[],'queries':[]})

    def test_merge_preserves_binding_interleaves_and_filters(self):
        def hit(i,source='ok'):return {'id':str(i),'source_id':source}
        r=merge([hit(i) for i in range(12)],[],[[hit(i) for i in range(12,24)], [hit(30,'bad'),hit(31),hit(32)]],allowed={'ok'},bound_ids=['11'],current=lambda p:p['id']!='0')
        ids=[p['id'] for p in r];self.assertEqual(len(ids),12);self.assertEqual(ids[0],'11');self.assertIn('31',ids);self.assertNotIn('30',ids);self.assertNotIn('0',ids)

class FormalDispatchTest(unittest.TestCase):
    setUp=ProofTests.setUp
    create=ProofTests.create
    draft=ProofTests.draft
    challenge=staticmethod(ProofTests.challenge)
    run_drafts=ProofTests.run_drafts
    def test_proof_feedback_without_extra_retrieval(self):
        k=self.create(adaptive_search=True,search_call_budget=4)
        r,g=self.run_drafts(k,[self.draft(k,'supported_under_inputs'),self.draft(k)])
        self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        t=r['context']['reasoning_search'];self.assertEqual(t['attempts'][1]['retrieval_runs'],[])
        self.assertEqual(g.call_args_list[1].args[0]['reasoning_directive']['proof_feedback']['expected_under_inputs'],{'effect':'undetermined'})
        self.assertIn(self.cite['passage_id'],{p['id'] for p in g.call_args_list[1].args[0]['evidence']})
        self.assertIsNone(r['review'])

class IntegrationTests(unittest.TestCase):
    def test_semantic_repair_with_adaptive_budget(self):
        from test_semantic_repair import RepairTests
        f=RepairTests();f.setUp();self.addCleanup(f.doCleanups)
        key=f.f.create(semantic_repair=True,adaptive_search=True,search_call_budget=2)
        r,g,j=f.run_case([f.before,f.patch,f.after],key=key)
        self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        self.assertEqual(f.record(r)['status'],'patch_selected')
        self.assertEqual(g.call_count,1);self.assertEqual(j.call_count,3)
        t=r['context']['reasoning_search'];self.assertEqual(t['dispatch_budget']['semantic_call_ceiling'],3)
        self.assertEqual(sum(a['calls_reserved'] for a in t['attempts'])+f.record(r)['calls_reserved'],5)

    def test_reviewed_learning_strategy_with_adaptive_search(self):
        from test_learning import LearningTests
        f=LearningTests();f.setUp();self.addCleanup(f.doCleanups)
        p=f.approval(f.proposal());k=f.create(learning_policy_id=p['id'],adaptive_search=True,search_call_budget=4)
        with patch.object(Model,'compose',side_effect=[f.draft(k,bad=True),f.draft(k)] ) as g,patch.object(Model,'challenge',side_effect=f.oppose):
            r=f.app.tasks.run(k)
        self.assertEqual(r['state'],'awaiting_review',r.get('error'))
        self.assertEqual(g.call_count,2)
        self.assertIn('reviewed_prevention_hints',g.call_args_list[1].args[0]['reasoning_directive'])
        self.assertIn('authority',g.call_args_list[1].args[0]['reasoning_directive']['retrieval_focus'])

    def test_adaptive_evaluation_wires_mode_and_records_queries(self):
        from evaluation.experiment_v2 import measure, ADAPTIVE_ARMS
        self.assertEqual(ADAPTIVE_ARMS['adaptive_graph'],('adaptive_graph',))
        with patch('evaluation.experiment_v2.run_case',return_value={'search_trace':{'attempts':[{'retrieval_runs':[{}]}]}}) as run:
            r=measure({}, {}, 'adaptive_graph')
        run.assert_called_once_with({}, {}, reasoning_mode='graph',adaptive_search=True)
        self.assertEqual(r['measurement']['extra_local_query_reservations'],1)

    def test_blind_aggregate_adaptive_arm(self):
        from evaluation.experiment_v2 import ADAPTIVE_ARMS
        from evaluation.analyze_blind import aggregate,RUBRIC
        import tempfile,json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);folder=root/'a-01';folder.mkdir();put=lambda p,x:p.write_text(json.dumps(x),encoding='utf8')
            mapping={f'P{i}':a for i,a in enumerate(ADAPTIVE_ARMS)}
            put(root/'manifest.json',{'protocol':'v2','arm_call_ceilings':{a:2 if a=='linear' else 6 for a in ADAPTIVE_ARMS},'planned_trials':[{'case':'a','repeat':1}]})
            put(folder/'blind-review.json',{'rubric':RUBRIC,'candidates':[{'label':k,'draft':{'claims':[1]}} for k in mapping]})
            put(folder/'review.json',{'reviewer':'fixture','independence_statement':'synthetic','scores':{k:{'points':RUBRIC,'critical_error':False,'rationale':'fixture'} for k in mapping}})
            put(folder/'unblind-private.json',{'mapping':mapping,'metrics':{a:{'reported_usage':None,'model_calls_started':2} for a in ADAPTIVE_ARMS}})
            result=aggregate(root);self.assertTrue(result['complete']);self.assertEqual(result['paired_comparisons']['adaptive_graph_vs_graph']['case_balanced_mean_paired_difference'],0)

# unittest discovery must not count imported TestCase classes a second time.
del ReasoningSearchTest, ProofTests
