"""Synthetic checks of task-bound proof gate; no live-model legal performance claim."""
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model


class ProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.app=Application(self.tmp.name)
        self.app.configure({'model':{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture','json_schema':True}})
        self.source=self.app.knowledge.import_source(dict(title='合成规则（非真实法律）',category='law',version='test',start='2020-01-01',publisher='测试',url='https://example.org/fixture'),[('测试条款','条件甲成立且没有例外时，允许请求履行。')])
        self.app.knowledge.attest(self.source,'合成测试')
        p=self.app.knowledge.source_passages(self.source)[0]
        self.cite={k:p[k] for k in ('passage_hash','identifier','version','locator')};self.cite.update(passage_id=p['id'],quote=p['text'])
        self.contract={'rules':[dict(id='R1',effect='effect',polarity=True,all=['a'],any=[],exceptions=['x'],source=self.cite,encoding_note='合成规则')],
                       'facts':{'a':'true','x':'unknown'},'obligations':{'effect':'result'},'encoding_review_note':'合成编码；非真实法律'}
    def create(self, **kw):
        values=dict(question='合成测试的结论是什么？',kind='reason',method='civil',query='不相关检索词',backend='model',reasoning_mode='formal',source_ids=[self.source],on_date='2024-01-01',formal_contract=self.contract)
        return self.app.tasks.create(dict(values,**kw))
    def draft(self,key,status='undetermined'):
        cite={k:v for k,v in self.cite.items() if k!='passage_hash'};cite['relation']='support'
        claims=[{'id':f'C{i+1}','section':s,'kind':'legal','text':'合成规则需核对条件。','citations':[cite],'premises':[]} for i,s in enumerate(self.app.tasks.get(key)['sections'])]
        result=next(c for c in claims if c['section']=='result');result.update(kind='inference',text='假设事实不足时不确定该规则的法律效果。',premises=['C1'])
        return {'claims':claims,'counterarguments':[],'assumptions':[],'open_questions':[], 'proof_assertions':[{'effect':'effect','claim_id':result['id'],'status':status}]}
    @staticmethod
    def challenge(context,claims,**kw):
        return [{'claim_id':c['id'],'position':'存在例外时不能直接肯定法律效果。','response':'应按假设条件重新推导。','citations':[]} for c in claims]
    def run_drafts(self,key,drafts):
        with patch.object(Model,'compose',side_effect=drafts) as gen,patch.object(Model,'challenge',side_effect=self.challenge):
            result=self.app.tasks.run(key)
        return result,gen
    def assert_issue(self,result,code):
        self.assertEqual(result['state'],'unverified');self.assertIn(code,{i['code'] for i in result['audit']['issues']})
    def test_bound_sources_prioritized_even_if_search_misses(self):
        key=self.create(); row=self.app.tasks.run(key,1)
        self.assertEqual(row['context']['evidence'][0]['id'],self.cite['passage_id'])
    def test_model_incorrect_status_feedback_and_repair(self):
        key=self.create();wrong=self.draft(key,'supported_under_inputs');good=self.draft(key)
        result,gen=self.run_drafts(key,[wrong,wrong,good]);self.assertEqual(result['state'],'awaiting_review',result)
        self.assertEqual(gen.call_count,3);self.assertEqual(result['audit']['formal_proof']['expected'],{'effect':'undetermined'})
        feedback=gen.call_args_list[2].args[0]['reasoning_directive']['proof_feedback'];self.assertEqual(feedback['expected_under_inputs'],{'effect':'undetermined'})
        self.assertIn('proof_status_mismatch',{i['code'] for i in feedback['issues']});self.assertIsNone(result['review'])
        self.assertNotIn('encoding_review_note',gen.call_args_list[0].args[0]['formal_contract'])
    def test_proof_and_structural_graph_repairs_are_composable(self):
        key=self.create();a=self.draft(key,'supported_under_inputs');b=deepcopy(self.draft(key))
        b['claims'][1]['citations']=[dict(b['claims'][1]['citations'][0],quote='伪造且不匹配的法条引文')]
        result,gen=self.run_drafts(key,[a,b]);trace=result['context']['reasoning_search']
        self.assertEqual(result['state'],'awaiting_review',result['audit']);self.assertEqual(gen.call_count,2)
        self.assertTrue(str(trace['selected']).startswith('graph:'))
        self.assertEqual(result['draft']['proof_assertions'][0]['status'],'undetermined')
        self.assertIn(result['draft']['proof_assertions'][0]['claim_id'],{c['id'] for c in result['draft']['claims'] if c['section']=='result'})
    def test_omission_not_a_pass(self):
        key=self.create();draft=self.draft(key);draft.pop('proof_assertions')
        result,_=self.run_drafts(key,[draft]*3);self.assert_issue(result,'proof_missing_obligation')
    def test_incorrect_status_not_a_pass(self):
        key=self.create();draft=self.draft(key,'opposed_under_inputs');result,_=self.run_drafts(key,[draft]*3);self.assert_issue(result,'proof_status_mismatch')
    def test_wrong_section_not_a_pass(self):
        key=self.create();draft=self.draft(key);draft['proof_assertions'][0]['claim_id']='C1';result,_=self.run_drafts(key,[draft]*3);self.assert_issue(result,'proof_invalid_binding')
    def test_duplicate_obligation_not_a_pass(self):
        key=self.create();draft=self.draft(key);draft['proof_assertions']*=2;result,_=self.run_drafts(key,[draft]*3);self.assert_issue(result,'proof_duplicate_obligation')
    def test_unknown_obligation_not_a_pass(self):
        key=self.create();draft=self.draft(key);draft['proof_assertions'].append(dict(effect='invented',claim_id='C1',status='undetermined'));result,_=self.run_drafts(key,[draft]*3);self.assert_issue(result,'proof_unknown_obligation')
    def test_unrelated_claims_do_not_discharge_proof(self):
        key=self.create();draft=self.draft(key);draft['claims'][-1]['citations']=[];draft['claims'][0]['citations']=[]
        result,_=self.run_drafts(key,[draft]*3);self.assert_issue(result,'proof_missing_rule_basis')
    def test_derived_effect_requires_explicit_upstream_link(self):
        contract=deepcopy(self.contract)
        contract['rules'].append(dict(contract['rules'][0],id='R2',effect='second',all=['effect'],exceptions=[]))
        contract['obligations']={'effect':'elements','second':'result'}
        key=self.create(formal_contract=contract);draft=self.draft(key)
        elem=next(c for c in draft['claims'] if c['section']=='elements');elem.update(kind='inference',premises=['C1'])
        result=next(c for c in draft['claims'] if c['section']=='result')
        draft['proof_assertions']=[dict(effect='effect',claim_id=elem['id'],status='undetermined'),dict(effect='second',claim_id=result['id'],status='undetermined')]
        draft['counterarguments']=self.challenge({},draft['claims']);self.app.tasks.run(key,1)
        invalid=self.app.tasks.replace_draft(key,draft);self.assert_issue(invalid,'proof_missing_dependency')
        result['premises']=[elem['id']];valid=self.app.tasks.replace_draft(key,draft)
        self.assertEqual(valid['state'],'awaiting_review',valid['audit'])
    def test_mutation_of_input_cannot_change_snapshot(self):
        key=self.create();self.contract['facts']['x']='false';self.assertEqual(self.app.tasks.get(key)['options']['formal_contract']['facts']['x'],'unknown')
    def test_missing_contract_and_partial_contract_rejected(self):
        with self.assertRaises(ValueError):self.create(formal_contract=None)
        c=deepcopy(self.contract);c['obligations']={}
        with self.assertRaises(ValueError):self.create(formal_contract=c)
        with self.assertRaises(ValueError):self.create(reasoning_mode='graph')
    def test_invalid_scope_and_invalid_date_rejected(self):
        with self.assertRaises(ValueError):self.create(source_ids=[])
        with self.assertRaises(ValueError):self.create(on_date='2019-01-01')
    def test_replacement_cannot_bypass(self):
        key=self.create();self.app.tasks.run(key,1);draft=self.draft(key,'supported_under_inputs');draft['counterarguments']=self.challenge({},draft['claims']);result=self.app.tasks.replace_draft(key,draft);self.assert_issue(result,'proof_status_mismatch')
    def test_model_cannot_rewrite_contract(self):
        key=self.create();draft=self.draft(key,'supported_under_inputs');draft['formal_contract']={'facts':{'a':'true','x':'false'}};result,_=self.run_drafts(key,[draft]*3);self.assert_issue(result,'proof_status_mismatch')
    def test_review_requires_explicit_contract_check(self):
        key=self.create();draft=self.draft(key);result,_=self.run_drafts(key,[draft,draft]);self.assertEqual(result['state'],'awaiting_review')
        values=dict(reviewer='测试评审',note='人工核对',draft_hash=result['audit']['draft_hash'],claims={c['id']:'核对' for c in result['draft']['claims']},counterarguments_checked=True,assumptions_checked=True)
        with self.assertRaises(ValueError):self.app.tasks.approve(key,values)
        result=self.app.tasks.approve(key,dict(values,formal_contract_checked=True));self.assertEqual(result['state'],'complete');self.assertTrue(result['review']['formal_contract_checked'])
    def test_revocation_before_remote_model_call(self):
        project=self.app.research.create('测试','测试');key=self.create(project_id=project);self.app.tasks.run(key,1)
        self.app.research.decide(project,self.source,'exclude','撤回测试授权')
        with patch.object(Model,'compose') as gen:
            result=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,0);self.assertEqual(result['state'],'error')
    def test_revocation_after_audit_recheck(self):
        project=self.app.research.create('测试','测试');key=self.create(project_id=project);d=self.draft(key);result,_=self.run_drafts(key,[d,d]);self.assertEqual(result['state'],'awaiting_review')
        self.app.research.decide(project,self.source,'exclude','撤回测试授权');audit=self.app.tasks.recheck(key)
        self.assertIn('proof_source_invalid',{i['code'] for i in audit['issues']});self.assertEqual(audit['status'],'unverified')
    def test_schema_model_adapter_preserves_proof(self):
        key=self.create();ctx=self.app.tasks.run(key,1)['context'];from lex_harness.proof import prompt_contract
        ctx['formal_contract']=prompt_contract(self.contract)
        d=self.draft(key);chapters={s:[] for s in ctx['sections']}
        for c in d['claims']:
            c=deepcopy(c);s=c.pop('section');c['citations']=[{'excerpt_ref':'E1-1','relation':'support','as_of':None}];chapters[s].append(c)
        model=Model(self.app.tasks.get(key)['options']['model'])
        with patch.object(model,'_generate',return_value=dict(chapters=chapters,assumptions=[],open_questions=[],proof_assertions=d['proof_assertions'])) as gen:
            parsed=model.compose(ctx)
        self.assertEqual(parsed['proof_assertions'],d['proof_assertions']);self.assertEqual(parsed['claims'][0]['citations'][0]['passage_id'],self.cite['passage_id'])
        self.assertIn('proof_assertions',gen.call_args.args[2]['required'])

if __name__=='__main__':unittest.main()
