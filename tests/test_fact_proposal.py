"""Synthetic fixtures only: tests of program gates, not legal accuracy."""
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model
from lex_harness.rule_proposal import build_proposal, review_context_hash
from lex_harness.fact_proposal import build, propose, review_facts, compile_case, fingerprint
from lex_harness.proof import evaluate


class FactProposalTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.app=Application(tmp.name);self.k=self.app.knowledge
        self.sid=self.k.import_source(dict(title='合成规则（非法律）',category='law',version='test',start='2020-01-01',publisher='测试',url='https://example.org/fixture'),[('一','条件甲成立且没有例外乙时，允许请求履行。')]);self.k.attest(self.sid,'合成测试')
        sel={'source_ids':[self.sid],'passage_ids':[self.k.source_passages(self.sid)[0]['id']]}
        self.rule=build_proposal(self.k,sel,'2024-01-01',{'rules':[{'id':'R1','passage':'P1','effect':'履行请求','effect_quote':'允许请求履行','polarity':True,'all':[{'atom':'甲','quote':'条件甲成立'}],'any':[],'exceptions':[{'atom':'乙','quote':'例外乙'}],'encoding_note':'合成编码'}],'unresolved':[]})
        self.materials=[{'id':'M1','role':'stipulated','text':'双方约定条件甲已经成立。'},{'id':'M2','role':'allegation','text':'一方声称例外乙不存在。'}]
        self.raw={'mappings':[{'atom':'甲','material':'M1','quote':'条件甲已经成立','direction':'support','note':'合成支持映射'},{'atom':'乙','material':'M2','quote':'例外乙不存在','direction':'oppose','note':'单方陈述'}],'unresolved':[]}
    def build(self,raw=None,materials=None):
        return build(self.k,self.rule,self.materials if materials is None else materials,self.raw if raw is None else raw)
    def request(self,p=None):
        p=self.build() if p is None else p
        return {'rule_proposal':self.rule,'fact_proposal':p,'review':{'proposal_hash':p['proposal_hash'],'reviewer':'外部测试评审','semantics_checked':True,'material_roles_checked':True,'decisions':{a:{'state':'true' if a=='甲' else 'unknown','accepted':[m['id'] for m in p['mappings'] if m['atom']==a],'rejected':{},'note':'合成审核，非真实案件'} for a in p['atoms']}}}
    def joint(self,req=None):
        req=self.request() if req is None else req
        f=review_facts(self.k,req); obligations={'履行请求':'result'};sections={'result':'结论'}
        return {'fact_request':req,'rule_review':{'fact_review_hash':f['fact_review_hash'],'review':{'proposal_hash':self.rule['proposal_hash'],'review_context_hash':review_context_hash(self.rule['proposal_hash'],f['facts'],obligations,sections),'reviewer':'外部规则评审','rule_notes':{'R1':'核对合成规则'},'unresolved_note':'假设仅用于合成测试','semantics_checked':True,'coverage_checked':True,'fact_assumptions_checked':True}},'obligations':obligations,'sections':sections}
    def test_exact_offsets(self):
        p=self.build();m=p['mappings'][0];a=m['anchor'];self.assertEqual(self.materials[0]['text'][a['start']:a['end']],a['quote']);self.assertEqual(p['status'],'candidate_only')
    def test_false_quote(self):
        r=deepcopy(self.raw);r['mappings'][0]['quote']='编造事实'
        with self.assertRaises(ValueError):self.build(r)
    def test_duplicate_and_ambiguous_quotes(self):
        r=deepcopy(self.raw);r['mappings'].append(dict(r['mappings'][0],direction='oppose'))
        with self.assertRaises(ValueError):self.build(r)
        materials=deepcopy(self.materials);materials[0]['text']+='条件甲已经成立'
        with self.assertRaises(ValueError):self.build(materials=materials)
    def test_unknown_effect_or_material(self):
        for k,v in [('atom','履行请求'),('material','M99')]:
            r=deepcopy(self.raw);r['mappings'][0][k]=v
            with self.assertRaises(ValueError):self.build(r)
    def test_omission_requires_unresolved(self):
        r=deepcopy(self.raw);r['mappings'].pop()
        with self.assertRaises(ValueError):self.build(r)
        r['unresolved']=[{'atom':'乙','reason':'无相关材料'}];self.assertEqual(self.build(r)['unresolved']['乙'],'无相关材料')
    def test_model_cannot_approve(self):
        for k in ('facts','review','formal_contract'):
            with self.assertRaises(ValueError):self.build(dict(self.raw,**{k:{}}))
    def test_allegation_not_determinative(self):
        req=self.request();req['review']['decisions']['乙']['state']='false'
        with self.assertRaises(ValueError):review_facts(self.k,req)
    def test_silence_not_false(self):
        r=deepcopy(self.raw);r['mappings'].pop();r['unresolved']=[{'atom':'乙','reason':'无材料'}]
        req=self.request(self.build(r));req['review']['decisions']['乙']['state']='false'
        with self.assertRaises(ValueError):review_facts(self.k,req)
    def test_wrong_direction(self):
        req=self.request();req['review']['decisions']['甲']['state']='false'
        with self.assertRaises(ValueError):review_facts(self.k,req)
    def test_conflict_not_determinative(self):
        r=deepcopy(self.raw);materials=deepcopy(self.materials);materials.append({'id':'M3','role':'evidence','text':'另一材料记载条件甲未成立。'})
        r['mappings'].append({'atom':'甲','material':'M3','quote':'条件甲未成立','direction':'oppose','note':'反向材料'})
        req=self.request(self.build(r,materials))
        with self.assertRaises(ValueError):review_facts(self.k,req)
        req['review']['decisions']['甲']['state']='disputed';self.assertEqual(review_facts(self.k,req)['facts']['甲'],'disputed')
        req['review']['decisions']['甲']['state']='true';d=req['review']['decisions']['甲'];mid=d['accepted'].pop();d['rejected'][mid]='测试：外部审核认为该材料不适用于本命题';self.assertEqual(review_facts(self.k,req)['facts']['甲'],'true')
    def test_dispute_requires_two_directions(self):
        req=self.request();req['review']['decisions']['甲']['state']='disputed'
        with self.assertRaises(ValueError):review_facts(self.k,req)
    def test_all_mapping_dispositions_required(self):
        req=self.request();req['review']['decisions']['乙']['accepted']=[]
        with self.assertRaises(ValueError):review_facts(self.k,req)
    def test_review_coverage_and_flags(self):
        for key in ('semantics_checked','material_roles_checked','proposal_hash','decisions'):
            req=self.request();req['review'][key]=False
            with self.subTest(key=key),self.assertRaises(ValueError):review_facts(self.k,req)
    def test_rehash_tampered_anchor(self):
        req=self.request();p=req['fact_proposal'];p['mappings'][0]['anchor']['start']+=1;p['proposal_hash']=fingerprint({k:v for k,v in p.items() if k!='proposal_hash'});req['review']['proposal_hash']=p['proposal_hash']
        with self.assertRaises(ValueError):review_facts(self.k,req)
    def test_remote_gate(self):
        with patch.object(Model,'_generate') as gen:
            with self.assertRaises(ValueError):propose(self.k,{'endpoint':'https://example.org/v1','name':'fixture'},{'rule_proposal':self.rule,'materials':self.materials,'share_remote':False})
            gen.assert_not_called()
    def test_model_only_receives_materials_and_atoms(self):
        with patch.object(Model,'_generate',return_value=self.raw) as gen:
            p=propose(self.k,{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'},{'rule_proposal':self.rule,'materials':self.materials,'share_remote':False})
        self.assertEqual(p,self.build());self.assertEqual(set(gen.call_args.args[1]),{'atoms','materials'})
    def test_source_invalidation(self):
        req=self.request()
        with self.k.store.session(write=True) as db:db.execute('UPDATE sources SET end=? WHERE id=?',('2023-01-01',self.sid))
        with self.assertRaises(ValueError):review_facts(self.k,req)
    def test_review_and_compile_preserve_uncertainty(self):
        c=compile_case(self.k,self.joint());self.assertEqual(c['formal_contract']['facts'],{'甲':'true','乙':'unknown'})
        self.assertEqual(evaluate(c['formal_contract'],self.k,'2024-01-01',[self.sid])['effects']['履行请求']['status'],'undetermined')
    def test_joint_hash_prevents_changed_review_even_same_facts(self):
        req=self.joint();req['fact_request']['review']['decisions']['甲']['note']='修改审核备注'
        with self.assertRaises(ValueError):compile_case(self.k,req)
    def test_compiled_contract_enters_task(self):
        c=compile_case(self.k,self.joint());self.app.configure({'model':{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'}})
        key=self.app.tasks.create(dict(question='合成案件',kind='reason',method='civil',query='合成规则',backend='model',reasoning_mode='formal',source_ids=c['source_ids'],on_date=c['on_date'],formal_contract=c['formal_contract'],model={'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'}))
        self.assertEqual(self.app.tasks.get(key)['options']['formal_contract']['facts'],{'甲':'true','乙':'unknown'})

if __name__=='__main__': unittest.main()
