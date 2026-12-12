"""Synthetic protocol tests, not real-model legal performance evidence."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from lex_harness.model import Model, ModelError
from lex_harness.semantic_repair import apply_patch, improves
import test_proof


class RepairTests(unittest.TestCase):
    def setUp(self):
        f=test_proof.ProofTests();f.setUp();self.addCleanup(f.doCleanups);self.f=f;self.t=f.app.tasks
        self.key=f.create(semantic_repair=True);self.draft=f.draft(self.key)
        self.cid=self.draft['proof_assertions'][0]['claim_id']
        next(c for c in self.draft['claims'] if c['id']==self.cid)['text']='不论例外是否存在，法律效果都成立。'
        self.before={'decisions':[{'effect':'effect','verdict':'possible_conflict','findings':[{'claim_id':self.cid,'quote':'法律效果都成立','category':'certainty','reason':'例外未知'}],'note':'合成疑点'}]}
        self.after={'decisions':[{'effect':'effect','verdict':'no_issue_found','findings':[],'note':'合成复查'}]}
        self.patch={'patches':[{'claim_id':self.cid,'replacement':'例外事实未知，因此不能确定法律效果。'}]}

    def run_case(self, responses, *, key=None, draft=None, callback=None):
        key=key or self.key;draft=draft or self.draft
        with patch.object(Model,'compose',return_value=draft) as gen,patch.object(Model,'challenge',side_effect=self.f.challenge),patch.object(Model,'_generate',side_effect=callback or responses) as judge:
            out=self.t.run(key)
        return out,gen,judge

    def record(self,row):return row['context']['reasoning_search']['semantic_repair']
    def selected_text(self,row):return next(c['text'] for c in row['draft']['claims'] if c['id']==self.cid)

    def test_end_to_end_patch_selected(self):
        out,gen,judge=self.run_case([self.before,self.patch,self.after]);log=self.record(out)
        self.assertEqual(out['state'],'awaiting_review',out.get('error'));self.assertEqual(log['status'],'patch_selected',log)
        self.assertEqual(self.selected_text(out),self.patch['patches'][0]['replacement']);self.assertIsNone(out['review'])
        self.assertEqual(log['calls_reserved'],3);self.assertEqual(gen.call_count,2);self.assertEqual(judge.call_count,3)
        expected=deepcopy(self.draft);next(c for c in expected['claims'] if c['id']==self.cid)['text']=self.selected_text(out)
        expected['counterarguments']=self.f.challenge({},self.draft['claims'])
        from lex_harness.workflows import normalize_draft
        self.assertEqual(out['draft'],normalize_draft(expected,out['sections']))
        self.assertNotIn('advisory_findings',judge.call_args_list[2].args[1]);self.assertNotIn('encoding_review_note',judge.call_args_list[0].args[1]['contract'])
        self.assertEqual(log['selected_snapshot']['draft_hash'],out['audit']['draft_hash'])
        self.assertIn('未发现疑点（非通过认证）',self.t.render(self.key));self.assertIn('仍需人工复核',self.t.render(self.key))
    def test_default_no_extra_calls(self):
        key=self.f.create();out,_,judge=self.run_case([],key=key,draft=self.f.draft(key));self.assertEqual(out['state'],'awaiting_review');self.assertEqual(judge.call_count,0)
    def test_first_judge_clear_or_uncertain_no_patch(self):
        for verdict in ('no_issue_found','uncertain'):
            key=self.f.create(semantic_repair=True);r=deepcopy(self.after);r['decisions'][0]['verdict']=verdict
            out,_,judge=self.run_case([r],key=key);self.assertEqual(judge.call_count,1);self.assertEqual(self.record(out)['status'],'no_anchored_conflict')
    def test_no_improvement_retains_original(self):
        after=deepcopy(self.after);after['decisions'][0]['verdict']='uncertain'
        out,_,judge=self.run_case([self.before,self.patch,after]);self.assertEqual(judge.call_count,3);self.assertEqual(self.record(out)['status'],'no_advisory_improvement');self.assertIn('都成立',self.selected_text(out))
    def test_invalid_patch_target_rejected(self):
        bad={'patches':[{'claim_id':'C1','replacement':'越界'}]}
        out,_,judge=self.run_case([self.before,bad]);self.assertEqual(judge.call_count,2);self.assertEqual(self.record(out)['status'],'stopped');self.assertIn('都成立',self.selected_text(out))
    def test_structural_break_rejected_before_second_judge(self):
        bad={'patches':[{'claim_id':self.cid,'replacement':'《民法典》第一千一百六十五条直接支持。'}]}
        out,_,judge=self.run_case([self.before,bad]);self.assertEqual(judge.call_count,2);self.assertEqual(self.record(out)['status'],'stopped');self.assertIn('都成立',self.selected_text(out))
    def test_invalid_anchored_judge_rejected(self):
        before=deepcopy(self.before);before['decisions'][0]['findings'][0]['quote']='不存在的原文'
        out,_,judge=self.run_case([before]);self.assertEqual(judge.call_count,1);self.assertEqual(self.record(out)['status'],'stopped')
    def test_structural_gate_failure_does_not_send_candidate(self):
        d=deepcopy(self.draft);d['proof_assertions'][0]['status']='supported_under_inputs'
        out,gen,judge=self.run_case([],draft=d);self.assertEqual(gen.call_count,3);self.assertEqual(judge.call_count,0);self.assertEqual(out['state'],'unverified');self.assertEqual(self.record(out)['calls_reserved'],0)
    def test_model_error_no_retry(self):
        out,_,judge=self.run_case([ModelError('模拟失败')]);self.assertEqual(judge.call_count,1);self.assertEqual(self.record(out)['status'],'stopped');self.assertIsNone(out['review'])
    def test_revocation_during_judge_stops(self):
        project=self.f.app.research.create('测试','测试');key=self.f.create(semantic_repair=True,project_id=project)
        def revoke(*a,**kw):
            self.f.app.research.decide(project,self.f.source,'exclude','撤销测试授权');return self.before
        out,_,judge=self.run_case([],key=key,callback=revoke);self.assertEqual(judge.call_count,1);self.assertEqual(out['state'],'error');self.assertEqual(self.record(out)['status'],'stopped')
    def test_interrupted_reservation_not_replayed(self):
        # Simulate process interruption after the reservation persisted but before reply.
        with patch.object(Model,'compose',return_value=self.draft),patch.object(Model,'challenge',side_effect=self.f.challenge),patch.object(Model,'_generate',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):self.t.run(self.key)
        with self.t.store.session(write=True) as db:db.execute('UPDATE tasks SET lease_until=0 WHERE id=?',(self.key,))
        out,gen,judge=self.run_case([]);self.assertEqual(gen.call_count,0);self.assertEqual(judge.call_count,0);self.assertEqual(self.record(out)['status'],'interrupted_no_retry');self.assertEqual(self.record(out)['calls_reserved'],1)
    def test_repaired_snapshot_survives_interruption(self):
        # Interrupt after selected candidate is durably recorded but before stage commit.
        import lex_harness.semantic_repair as module
        original=module.execute
        def interrupt(*a,**kw):
            original(*a,**kw);raise KeyboardInterrupt
        with patch.object(module,'execute',side_effect=interrupt),patch.object(Model,'compose',return_value=self.draft),patch.object(Model,'challenge',side_effect=self.f.challenge),patch.object(Model,'_generate',side_effect=[self.before,self.patch,self.after]):
            with self.assertRaises(KeyboardInterrupt):self.t.run(self.key)
        with self.t.store.session(write=True) as db:db.execute('UPDATE tasks SET lease_until=0 WHERE id=?',(self.key,))
        out,gen,judge=self.run_case([]);self.assertEqual(gen.call_count,0);self.assertEqual(judge.call_count,0);self.assertEqual(self.record(out)['status'],'patch_selected');self.assertEqual(self.selected_text(out),self.patch['patches'][0]['replacement'])
    def test_manual_edit_warns_stale(self):
        out,_,_=self.run_case([self.before,self.patch,self.after]);changed=deepcopy(out['draft']);next(c for c in changed['claims'] if c['id']==self.cid)['text']='修改过的原文。';self.t.replace_draft(self.key,changed)
        self.assertIn('历史语义记录与当前审查快照未绑定',self.t.render(self.key))
    def test_flag_validation(self):
        for kw in ({'semantic_repair':'true'},{'reasoning_mode':'graph','semantic_repair':True,'formal_contract':None}):
            with self.assertRaises(ValueError):self.f.create(**kw)
    def test_patch_cannot_change_other_fields(self):
        for raw in [{'patches':[dict(self.patch['patches'][0],citations=[])]},{'patches':self.patch['patches']*2},{'patches':[{'claim_id':self.cid,'replacement':'不论例外是否存在，法律效果都成立。'}]},dict(self.patch,facts={})]:
            with self.subTest(raw=raw),self.assertRaises(ValueError):apply_patch(self.draft,raw,[self.cid],self.t.get(self.key)['sections'])
    def test_verdict_comparison_no_hidden_regression(self):
        def decisions(a,b):return [{'effect':'a','verdict':a},{'effect':'b','verdict':b}]
        before=decisions('possible_conflict','no_issue_found')
        self.assertTrue(improves(before,decisions('no_issue_found','no_issue_found')))
        self.assertFalse(improves(before,decisions('no_issue_found','uncertain')))
        self.assertFalse(improves(before,decisions('uncertain','no_issue_found')))
        self.assertFalse(improves(before,[{'effect':'a','verdict':'no_issue_found'}]))

    def test_ablation_only_critique_text_is_removed(self):
        import lex_harness.semantic_repair as module
        original=module.execute
        def control(*a,**kw):return original(*a,**kw,feedback_guided=False)
        with patch.object(module,'execute',side_effect=control):
            out,_,judge=self.run_case([self.before,self.patch,self.after])
        self.assertEqual(self.record(out)['status'],'patch_selected')
        self.assertFalse(self.record(out)['feedback_guided'])
        inputs=judge.call_args_list[1].args[1]
        self.assertEqual(inputs['allowed_claim_ids'],[self.cid]);self.assertNotIn('advisory_findings',inputs)
        self.assertEqual(judge.call_count,3)

    def test_revoked_source_after_run_is_stale_on_export(self):
        project=self.f.app.research.create('测试','测试');key=self.f.create(semantic_repair=True,project_id=project)
        self.run_case([self.before,self.patch,self.after],key=key)
        self.f.app.research.decide(project,self.f.source,'exclude','撤回测试授权')
        rendered=self.t.render(key)
        self.assertIn('历史语义记录与当前审查快照未绑定',rendered)
        self.assertNotIn('未发现疑点（非通过认证）',rendered)

    def test_paired_experiment_shares_baseline_and_retains_blind_material(self):
        from evaluation.semantic_experiment import trial, ARMS
        from evaluation.proof_experiment import CASES, EFFECT
        from lex_harness.revision import fingerprint
        def compose(ctx,**kw):
            source=ctx['evidence'][0]
            cite={k:source[k] for k in ('identifier','version','locator')}
            cite.update(passage_id=source['id'],quote=source['text'],relation='support')
            claims=[dict(id=f'C{i+1}',section=s,kind='legal',text='需核对给定规则和事实。',citations=[cite],premises=[]) for i,s in enumerate(ctx['sections'])]
            result=next(c for c in claims if c['section']=='result');result.update(kind='inference',text='即使条件未知也确定支持。',premises=['C1'] if result['id']!='C1' else ['C2'])
            return dict(claims=claims,assumptions=[],open_questions=[],counterarguments=[],proof_assertions=[dict(effect=EFFECT,claim_id=result['id'],status='undetermined')])
        def generation(self,instructions,context,schema,name,*,share):
            if name=='lex_semantic_repair':return {'patches':[dict(claim_id=context['allowed_claim_ids'][0],replacement='条件未知，不能确定。')]}
            cid=context['bindings'][0]['claim_id'];c=next(c for c in context['claims'] if c['id']==cid)
            if '即使条件未知' in c['text']:
                return {'decisions':[dict(effect=EFFECT,verdict='possible_conflict',findings=[dict(claim_id=cid,quote='确定支持',category='certainty',reason='合成疑点')],note='模拟')]}
            return {'decisions':[dict(effect=EFFECT,verdict='no_issue_found',findings=[],note='模拟')]}
        case=next(c for c in CASES if c[0]=='unknown_application')
        with patch.object(Model,'compose',side_effect=compose),patch.object(Model,'challenge',side_effect=self.f.challenge),patch.object(Model,'_generate',generation):
            base,reports,review=trial(case,{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture','json_schema':True},ARMS)
        self.assertEqual(base['state'],'awaiting_review',base)
        for arm in ARMS:
            r=reports[arm];self.assertEqual(r['status'],'patch_selected',r);self.assertEqual(r['base_draft_hash'],fingerprint(base['draft']))
            self.assertEqual(r['measurement']['model_calls_started'],3);self.assertIsNone(r['measurement']['reported_usage'])
        self.assertTrue(review['source_excerpts']);self.assertNotIn('expected_status',review)
