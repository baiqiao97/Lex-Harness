"""Synthetic conflict tests. No claim about real legal hierarchy or model accuracy."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from lex_harness.formal import evaluate_graph
from lex_harness.proof import evaluate, prompt_contract
from lex_harness.conflict import review_context_hash, attach_review
import test_proof as fixture


def rule(rid, polarity=True, atom='a', effect='effect', source=None):
    return dict(id=rid,effect=effect,polarity=polarity,all=[atom],any=[],exceptions=[],
                source=source or {'fixture':rid},encoding_note='合成测试')


def edge(high, low):
    return {'higher':high,'lower':low,'review_note':'外部审核的合成优先关系；非真实法律。'}


class ConflictTests(unittest.TestCase):
    def run_graph(self, rules, facts, priorities=None, bad=(), limit=0):
        return evaluate_graph(rules,facts,source_check=lambda s,d:'source_missing' if s.get('fixture') in bad else 'matched',
                              on_date='2024-01-01',priorities=priorities,sensitivity_limit=limit)
    def result(self, *args, **kwargs):
        return self.run_graph(*args,**kwargs)['effects']['effect']['status']
    def test_no_inferred_priority(self):
        rules=[rule('A'),rule('B',False)]
        self.assertEqual(self.result(rules,{'a':'true'}),'disputed')
        self.assertEqual(self.result(rules,{'a':'true'},[]),'disputed')
    def test_explicit_positive_priority(self):
        report=self.run_graph([rule('A'),rule('B',False)],{'a':'true'},[edge('A','B')])
        self.assertEqual(report['effects']['effect']['status'],'supported_under_inputs')
        defeated=report['rules'][1]['priority_resolution']
        self.assertEqual(defeated['raw_state'],'true');self.assertEqual(defeated['effective_state'],'false')
        self.assertEqual(defeated['defeated_by'],['A'])
    def test_explicit_negative_priority(self):
        self.assertEqual(self.result([rule('A'),rule('B',False)],{'a':'true'},[edge('B','A')]),'opposed_under_inputs')
    def test_unknown_and_disputed_higher_never_defeat(self):
        rules=[rule('A',atom='a'),rule('B',False,'b')]
        for state, expected in [('unknown','undetermined'),('disputed','disputed')]:
            with self.subTest(state=state):
                self.assertEqual(self.result(rules,{'a':state,'b':'true'},[edge('A','B')]),expected)
    def test_inapplicable_higher_does_not_defeat(self):
        self.assertEqual(self.result([rule('A'),rule('B',False,'b')],{'a':'false','b':'true'},[edge('A','B')]),'opposed_under_inputs')
    def test_reviewed_high_can_defeat_unknown_low(self):
        self.assertEqual(self.result([rule('A'),rule('B',False,'b')],{'a':'true'},[edge('A','B')]),'supported_under_inputs')
    def test_invalid_source_cannot_defeat_or_be_hidden(self):
        rules=[rule('A'),rule('B',False)]
        for bad in [('A',),('B',)]:
            self.assertEqual(self.result(rules,{'a':'true'},[edge('A','B')],bad=bad),'undetermined')
    def test_defeated_middle_cannot_defeat(self):
        rules=[rule('A'),rule('B',False),rule('C')]
        report=self.run_graph(rules,{'a':'true'},[edge('A','B'),edge('B','C')])
        states={r['id']:r['priority_resolution']['decision'] for r in report['rules']}
        self.assertEqual(states,{'A':'active','B':'defeated','C':'active'})
    def test_pending_middle_cannot_defeat(self):
        rules=[rule('A',atom='x'),rule('B',False),rule('C')]
        report=self.run_graph(rules,{'a':'true'},[edge('A','B'),edge('B','C')])
        states={r['id']:r['priority_resolution']['decision'] for r in report['rules']}
        self.assertEqual(states,{'A':'unresolved','B':'pending','C':'pending'})
        self.assertEqual(report['effects']['effect']['status'],'disputed')
        self.assertEqual(next(r for r in report['rules'] if r['id']=='C')['priority_resolution']['effective_state'],'true')
    def test_unprioritized_competitor_remains(self):
        self.assertEqual(self.result([rule('A'),rule('B',False),rule('C',False)],{'a':'true'},[edge('A','B')]),'disputed')
    def test_no_transitive_priority(self):
        # Four-edge chain: A defeats B, C remains active and defeats D only if C->D explicit.
        rules=[rule('A'),rule('B',False),rule('C'),rule('D',False)]
        self.assertEqual(self.result(rules,{'a':'true'},[edge('A','B'),edge('B','C')]),'disputed')
        self.assertEqual(self.result(rules,{'a':'true'},[edge('A','B'),edge('B','C'),edge('C','D')]),'supported_under_inputs')
    def test_cycles_even_inactive_rejected(self):
        with self.assertRaises(ValueError):self.run_graph([rule('A'),rule('B',False)],{'a':'false'},[edge('A','B'),edge('B','A')])
    def test_bad_edges(self):
        rules=[rule('A'),rule('B',False),rule('C'),rule('D',False,effect='other')]
        for es in [[edge('A','A')],[edge('A','missing')],[edge('A','C')],[edge('A','D')],[edge('A','B')]*2,[dict(edge('A','B'),review_note='')],{}]:
            with self.subTest(es=es),self.assertRaises(ValueError):self.run_graph(rules,{},es)
    def test_order_invariance(self):
        rules=[rule('A'),rule('B',False),rule('C')];es=[edge('A','B'),edge('B','C')]
        a=self.run_graph(rules,{'a':'true'},es);b=self.run_graph(rules[::-1],{'a':'true'},es[::-1])
        self.assertEqual(a['effects'],b['effects']);self.assertEqual({r['id']:r['priority_resolution'] for r in a['rules']},{r['id']:r['priority_resolution'] for r in b['rules']})
    def test_downstream_retraction_and_counterfactual(self):
        rules=[rule('A'),rule('B',False,'b'),rule('C',True,'effect','derived')]
        report=self.run_graph(rules,{'a':'true','b':'unknown'},[edge('B','A')],limit=2)
        self.assertEqual(report['effects']['derived']['status'],'undetermined')
        outcomes={x['hypothesis']['b']:x['changed_effects'] for x in report['counterfactuals']}
        self.assertEqual(outcomes['false']['derived'],'supported_under_inputs')
        self.assertEqual(outcomes['true']['effect'],'opposed_under_inputs')
        self.assertNotIn('derived',outcomes['true']) # downstream unsupported is not opposite


class ConflictTaskTests(unittest.TestCase):
    setUp=fixture.ProofTests.setUp
    create=fixture.ProofTests.create
    draft=fixture.ProofTests.draft
    run_drafts=fixture.ProofTests.run_drafts
    challenge=staticmethod(fixture.ProofTests.challenge)
    def contract_with_conflict(self):
        c=deepcopy(self.contract);c['facts']['x']='false'
        c['rules'].append(dict(c['rules'][0],id='R2',polarity=False))
        return c
    def test_proof_gate_and_search_feedback(self):
        c=self.contract_with_conflict();c['priorities']=[edge('R2','R1')]
        key=self.create(formal_contract=c)
        wrong=self.draft(key,'supported_under_inputs');right=self.draft(key,'opposed_under_inputs')
        result,gen=self.run_drafts(key,[wrong,wrong,right])
        self.assertEqual(result['state'],'awaiting_review',result['audit'])
        self.assertEqual(result['audit']['formal_proof']['expected'],{'effect':'opposed_under_inputs'})
        self.assertEqual(result['audit']['formal_proof']['priority_resolutions']['R1']['decision'],'defeated')
        self.assertEqual(gen.call_args_list[0].args[0]['formal_contract']['reviewed_priorities'],[{'higher':'R2','lower':'R1'}])
        self.assertIn('proof_status_mismatch',{i['code'] for i in gen.call_args_list[2].args[0]['reasoning_directive']['proof_feedback']['issues']})
        self.assertIn('规范优先关系',self.app.tasks.render(key))
    def test_model_cannot_add_priority(self):
        c=self.contract_with_conflict();key=self.create(formal_contract=c)
        wrong=self.draft(key,'supported_under_inputs');wrong['priorities']=[edge('R1','R2')]
        result,_=self.run_drafts(key,[wrong]*3)
        self.assertEqual(result['state'],'unverified');self.assertEqual(result['audit']['formal_proof']['expected'],{'effect':'disputed'})
    def test_direct_contract_invalid_priority(self):
        for priorities in [None,[edge('R2','R1'),edge('R1','R2')]]:
            c=self.contract_with_conflict();c['priorities']=priorities
            with self.assertRaises(ValueError):self.create(formal_contract=c)
    def test_priority_review_bound_to_case(self):
        c=self.contract_with_conflict();es=[edge('R1','R2')]
        compiled=dict(formal_contract=c,on_date='2024-01-01',source_ids=[self.source],case_review_hash='synthetic')
        key=self.create(formal_contract=c);sections=self.app.tasks.get(key)['sections']
        r=dict(priorities=es,context_hash=review_context_hash(c,es,compiled['on_date'],compiled['source_ids']),reviewer='合成评审',semantics_checked=True)
        out=attach_review(compiled,r,self.app.knowledge,sections)
        self.assertEqual(evaluate(out['formal_contract'],self.app.knowledge,'2024-01-01',[self.source])['effects']['effect']['status'],'supported_under_inputs')
        self.assertNotEqual(out['case_review_hash'],compiled['case_review_hash'])
        self.assertNotIn('priorities',c)
        self.assertNotIn('review_note',prompt_contract(out['formal_contract'])['reviewed_priorities'][0])
        for field in ('priorities','facts','date','consent'):
            modified=deepcopy(compiled);review=deepcopy(r)
            if field=='priorities':review['priorities']=[edge('R2','R1')]
            elif field=='facts':modified['formal_contract']['facts']['x']='true'
            elif field=='date':modified['on_date']='2025-01-01'
            else:review['semantics_checked']=False
            with self.subTest(field=field),self.assertRaises(ValueError):attach_review(modified,review,self.app.knowledge,sections)
    def test_scope_revocation(self):
        c=self.contract_with_conflict();c['priorities']=[edge('R1','R2')]
        project=self.app.research.create('合成','合成');key=self.create(formal_contract=c,project_id=project)
        self.app.tasks.run(key,1);self.app.research.decide(project,self.source,'exclude','测试撤销')
        from lex_harness.model import Model
        with patch.object(Model,'compose') as gen:
            result=self.app.tasks.run(key);gen.assert_not_called()
        self.assertEqual(result['state'],'error')

class JointConflictTests(unittest.TestCase):
    def setUp(self):
        from test_revision import RevisionTests
        self.f=RevisionTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        f=self.f
        sid=f.k.import_source(dict(title='合成竞争规范',category='law',version='test',start='2020-01-01',publisher='测试',url='https://example.org/opposing'),[('二','条件甲成立时，不允许请求履行。')])
        f.k.attest(sid,'合成测试');self.sid=sid
        f.selection['source_ids'].append(sid);f.selection['passage_ids'].append(f.k.source_passages(sid)[0]['id'])
        f.rule_raw['rules'].append(dict(id='R2',passage='P2',effect='履行请求',effect_quote='不允许请求履行',polarity=False,
                                      all=[dict(atom='甲',quote='条件甲成立')],any=[],exceptions=[],encoding_note='竞争合成规则'))
    def case(self,high='R1',low='R2',state='false'):
        from lex_harness.conflict import prepare_review
        case=self.f.case(state);case['rule_review']['review']['rule_notes']['R2']='合成测试竞争规则'
        es=[edge(high,low)]
        ctx=prepare_review(self.f.k,{'case':case,'priorities':es})
        case['priority_review']=dict(priorities=es,context_hash=ctx['context_hash'],reviewer='合成审核',semantics_checked=True)
        return case
    def test_joint_compilation_and_priority_revision(self):
        from lex_harness.fact_proposal import compile_case
        from lex_harness.revision import create_revision
        from lex_harness.semantic_challenge import packet
        f=self.f;case=self.case();compiled=compile_case(f.k,case)
        self.assertIn('priority_review_hash',compiled)
        key=create_revision(f.t,dict(parent_id=f.parent,case=case,question='合成新问题',reason='复核竞争规则',share_remote=False))['id']
        self.assertEqual(f.t.get(key)['options']['formal_contract']['priorities'],[edge('R1','R2')])
        f.t.run(key,1);draft=deepcopy(f.draft)
        p=f.k.source_passages(self.sid)[0];cite={k:p[k] for k in ('identifier','version','locator')};cite.update(passage_id=p['id'],quote=p['text'],relation='support')
        result=next(c for c in draft['claims'] if c['section']=='result');result['citations'].append(cite)
        draft['proof_assertions'][0]['status']='supported_under_inputs'
        child=f.t.replace_draft(key,draft)
        self.assertEqual(child['state'],'awaiting_review',child['audit'])
        self.assertEqual(packet(f.t,key)['context']['priority_resolutions']['R2']['decision'],'defeated')
        before=f.t.get(key)
        rev=create_revision(f.t,dict(parent_id=key,case=self.case('R2','R1'),question='合成新问题',reason='重新审核优先关系',share_remote=False))['revision']
        self.assertEqual(rev['effect_changes']['履行请求'],dict(before='supported_under_inputs',after='opposed_under_inputs'))
        self.assertEqual(len(rev['priority_changes']),2);self.assertEqual(f.t.get(key),before)
    def test_changed_edge_invalidates_full_joint_review(self):
        from lex_harness.fact_proposal import compile_case
        case=self.case();case['priority_review']['priorities']=[edge('R2','R1')]
        with self.assertRaises(ValueError):compile_case(self.f.k,case)

if __name__=='__main__':unittest.main()
