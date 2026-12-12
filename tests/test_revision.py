"""Synthetic integration tests: explicit revisions, not legal merits."""
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.fact_proposal import build, review_facts, compile_case
from lex_harness.rule_proposal import build_proposal, review_context_hash
from lex_harness.workflows import sections_for
from lex_harness.revision import create_revision, snapshot, prepare
from lex_harness.model import Model

class RevisionTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.app=Application(tmp.name);self.k=self.app.knowledge;self.t=self.app.tasks
        self.app.configure({'model':{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'}})
        self.sid=self.k.import_source(dict(title='合成规则',category='law',version='test',start='2020-01-01',publisher='测试',url='https://example.org/fixture'),[('一','条件甲成立且没有例外乙时，允许请求履行。')]);self.k.attest(self.sid,'合成测试')
        self.selection={'source_ids':[self.sid],'passage_ids':[self.k.source_passages(self.sid)[0]['id']]}
        self.rule_raw={'rules':[{'id':'R1','passage':'P1','effect':'履行请求','effect_quote':'允许请求履行','polarity':True,'all':[{'atom':'甲','quote':'条件甲成立'}],'any':[],'exceptions':[{'atom':'乙','quote':'例外乙'}],'encoding_note':'合成编码'}],'unresolved':[]}
        self.sections=sections_for('reason',{'method':'civil'})
        self.project=self.app.research.create('合成项目','合成测试')
        compiled=compile_case(self.k,self.case('unknown'))
        self.parent=self.t.create(dict(question='旧问题',kind='reason',method='civil',backend='model',reasoning_mode='formal',source_ids=[self.sid],on_date='2024-01-01',formal_contract=compiled['formal_contract'],project_id=self.project))
        self.t.run(self.parent,1)
        p=self.k.source_passages(self.sid)[0];cite={k:p[k] for k in ('identifier','version','locator')};cite.update(passage_id=p['id'],quote=p['text'],relation='support')
        claims=[dict(id=f'C{i+1}',section=s,kind='legal',text='合成规则需核对条件。',citations=[cite],premises=[]) for i,s in enumerate(self.sections)]
        c=next(c for c in claims if c['section']=='result');c.update(kind='inference',text='结论待定。',premises=['C1'])
        self.draft={'claims':claims,'counterarguments':[dict(claim_id=item['id'],position='可能存在例外',response='保留不确定性',citations=[]) for item in claims], 'assumptions':[], 'open_questions':[], 'proof_assertions':[dict(effect='履行请求',claim_id=c['id'],status='undetermined')]}
        self.t.replace_draft(self.parent,self.draft)
    def case(self,state,date='2024-01-01'):
        p=build_proposal(self.k,self.selection,date,self.rule_raw)
        materials=[dict(id='M1',role='stipulated',text='双方约定条件甲已经成立。')]
        mappings=[dict(atom='甲',material='M1',quote='条件甲已经成立',direction='support',note='合成映射')]
        if state=='false':
            materials.append(dict(id='M2',role='stipulated',text='双方约定例外乙不存在。'))
            mappings.append(dict(atom='乙',material='M2',quote='例外乙不存在',direction='oppose',note='合成映射'))
        elif state=='true':
            materials.append(dict(id='M2',role='stipulated',text='双方约定例外乙存在。'))
            mappings.append(dict(atom='乙',material='M2',quote='例外乙存在',direction='support',note='合成映射'))
        f=build(self.k,p,materials,dict(mappings=mappings,unresolved=[dict(atom='乙',reason='缺证')] if state=='unknown' else []))
        fr=dict(rule_proposal=p,fact_proposal=f,review=dict(proposal_hash=f['proposal_hash'],reviewer='测试事实审核',semantics_checked=True,material_roles_checked=True,decisions={a:dict(state='true' if a=='甲' else state,accepted=[m['id'] for m in f['mappings'] if m['atom']==a],rejected={},note='合成审核') for a in f['atoms']}))
        reviewed=review_facts(self.k,fr); obligations={'履行请求':'result'}
        rr=dict(proposal_hash=p['proposal_hash'],review_context_hash=review_context_hash(p['proposal_hash'],reviewed['facts'],obligations,self.sections),reviewer='测试规则审核',rule_notes={'R1':'复核合成规则'},unresolved_note='合成测试',semantics_checked=True,coverage_checked=True,fact_assumptions_checked=True)
        return dict(fact_request=fr,rule_review=dict(review=rr,fact_review_hash=reviewed['fact_review_hash']),obligations=obligations,sections=self.sections)
    def request(self,state='false'):
        return dict(parent_id=self.parent,case=self.case(state),question='新问题',reason='新增合成材料',share_remote=False)
    def test_revision_creates_fresh_task_and_preserves_parent(self):
        before=self.t.get(self.parent)
        with patch.object(Model,'compose') as compose:
            out=create_revision(self.t,self.request());compose.assert_not_called()
        child=self.t.get(out['id']);self.assertEqual(child['stage'],0);self.assertIsNone(child['draft']);self.assertIsNone(child['review']);self.assertIsNone(child['context']);self.assertEqual(child['question'],'新问题');self.assertEqual(self.t.get(self.parent),before)
        self.assertEqual(out['revision']['effect_changes'],{'履行请求':{'before':'undetermined','after':'supported_under_inputs'}})
        self.assertEqual(child['options']['revision'],out['revision'])
    def test_new_exception_retracts_previously_supported_effect(self):
        child=create_revision(self.t,self.request())['id'];self.t.run(child,1)
        draft=deepcopy(self.draft);draft['proof_assertions'][0]['status']='supported_under_inputs';self.t.replace_draft(child,draft)
        request=self.request('true');request['parent_id']=child
        rev=create_revision(self.t,request)['revision']
        self.assertEqual(rev['effect_changes']['履行请求'],dict(before='supported_under_inputs',after='undetermined'))
    def test_invalidated_source_detected_without_modifying_archive(self):
        before=self.t.get(self.parent);self.app.research.decide(self.project,self.sid,'exclude','撤回授权')
        report=snapshot(self.t,self.t.get(self.parent));self.assertEqual(report['state'],'source_invalid');self.assertEqual(report['invalid_rules'],['R1']);self.assertIn('当前法源复查警告',self.t.render(self.parent));self.assertEqual(self.t.get(self.parent),before)
    def test_invalidated_source_cannot_enter_revision(self):
        req=self.request();self.app.research.decide(self.project,self.sid,'exclude','撤回授权')
        with self.assertRaises(ValueError):create_revision(self.t,req)
    def test_tampered_review_rejected(self):
        req=self.request();req['case']['fact_request']['review']['decisions']['乙']['state']='true'
        with self.assertRaises(ValueError):create_revision(self.t,req)
    def test_missing_new_share_consent_rejected(self):
        req=self.request();del req['share_remote']
        with self.assertRaises(ValueError):create_revision(self.t,req)
        req=self.request();self.app.configure({'model':{'endpoint':'https://example.org/v1','name':'fixture'}})
        with self.assertRaises(ValueError):create_revision(self.t,req)
    def test_audit_race_detected(self):
        values,lineage=prepare(self.t,self.t.get(self.parent),self.request())
        draft=deepcopy(self.draft);draft['claims'][0]['text']='修订历史草稿';self.t.replace_draft(self.parent,draft)
        with self.assertRaises(ValueError):self.t.create(values,_revision=lineage)
    def test_unfinished_parent_rejected(self):
        values,_=prepare(self.t,self.t.get(self.parent),self.request());child=self.t.create(values)
        req=self.request();req['parent_id']=child
        with self.assertRaises(ValueError):create_revision(self.t,req)
    def test_current_snapshot(self):
        self.assertEqual(snapshot(self.t,self.t.get(self.parent))['state'],'matches_recorded_proof')
    def test_normal_task_create_cannot_inject_lineage(self):
        values,_=prepare(self.t,self.t.get(self.parent),self.request());values['revision']={'parent_id':'fake'}
        child=self.t.create(values);self.assertNotIn('revision',self.t.get(child)['options'])
    def test_changed_sections_rejected(self):
        req=self.request();req['case']['sections']={'result':'结论'}
        with self.assertRaises(ValueError):create_revision(self.t,req)

if __name__=='__main__':unittest.main()
