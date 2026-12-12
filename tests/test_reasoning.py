"""Deterministic synthetic tests, NOT evidence of live-model legal performance."""
import tempfile
import unittest
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model, ModelError
from lex_harness.reasoning import rank


class ReasoningSearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Application(self.tmp.name)
        self.app.configure({'model': {'endpoint': 'http://127.0.0.1:7654/v1', 'name': 'fixture'}})
        self.source = self.app.knowledge.import_source({'title':'测试规范（非真实法条）', 'category':'law',
            'version':'fixture', 'publisher':'测试夹具', 'url':'https://example.org/fixture', 'start':'2020-01-01'}, [('条件规则','测试条件成立时可以请求履行，存在抗辩时另行审查。')])
        self.app.knowledge.attest(self.source, '仅用于合成测试')
        self.passage = self.app.knowledge.source_passages(self.source)[0]

    def create(self, mode='search', **extra):
        return self.app.tasks.create(dict({'question':'测试条件与抗辩如何适用？', 'kind':'reason', 'method':'civil',
            'query':'测试条件', 'backend':'model', 'source_ids':[self.source], 'reasoning_mode':mode,
            'on_date':'2024-01-01'}, **extra))

    def draft(self, key, *, bad=False, incomplete=False):
        p = self.passage
        citation = {k:p[k] for k in ('identifier','version','locator')}
        citation.update(passage_id=p['id'], quote='伪造引文根本不存在' if bad else p['text'], relation='support')
        sections = list(self.app.tasks.get(key)['sections'])
        return {'claims':[{'id':f'C{i}', 'section':s, 'kind':'legal','text':'测试规则仅在规定条件满足时适用。',
            'citations':[dict(citation)], 'premises':[]} for i,s in enumerate(sections[:1] if incomplete else sections)],
            'counterarguments':[], 'assumptions':[], 'open_questions':[]}

    @staticmethod
    def oppose(context, targets, **kwargs):
        return [{'claim_id':c['id'],'position':'存在有效抗辩时不能直接请求履行。',
                 'response':'应另行审查抗辩是否成立。','citations':[]} for c in targets]

    def test_repair_uses_audit_and_selects_repaired_candidate(self):
        key=self.create()
        drafts=[self.draft(key,bad=True), self.draft(key,bad=True), self.draft(key)]
        with patch.object(Model,'compose',side_effect=drafts) as gen, patch.object(Model,'challenge',side_effect=self.oppose) as review:
            result=self.app.tasks.run(key)
        trace=result['context']['reasoning_search']
        self.assertEqual((result['stage'],result['state'],trace['selected']), (3,'awaiting_review',2))
        self.assertEqual((gen.call_count,review.call_count), (3,3))
        self.assertIn('quote_mismatch', gen.call_args_list[2].args[0]['reasoning_directive']['audit_codes'])
        self.assertNotIn('reasoning_search',gen.call_args_list[2].args[0])
        self.assertEqual(trace['stop_reason'],'structural_gate_met')
        self.assertEqual(sum(a['calls_reserved'] for a in trace['attempts']),6)

    def test_best_candidate_not_last_and_no_automatic_approval(self):
        key=self.create()
        with patch.object(Model,'compose',side_effect=[self.draft(key),self.draft(key,bad=True)]) as gen, patch.object(Model,'challenge',side_effect=self.oppose):
            result=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,2)
        self.assertEqual(result['context']['reasoning_search']['selected'],0)
        self.assertEqual(result['state'],'awaiting_review')
        self.assertIsNone(result['review'])

    def test_exhaustion_preserves_errors(self):
        key=self.create()
        with patch.object(Model,'compose',return_value=self.draft(key,bad=True)) as gen, patch.object(Model,'challenge',side_effect=self.oppose):
            result=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,3)
        self.assertEqual(result['state'],'unverified')
        self.assertEqual(result['context']['reasoning_search']['stop_reason'],'budget_exhausted')
        self.assertIn('quote_mismatch',{i['code'] for i in result['audit']['issues']})

    def test_reserved_attempt_is_not_repeated_on_restart(self):
        key=self.create()
        self.app.tasks.run(key,1)
        from lex_harness.store import encode
        with self.app.store.session(write=True) as db:
            row=self.app.tasks._row(db,key)
            row['context']['reasoning_search']={'attempts':[{'strategy':0,'status':'reserved','calls_reserved':2}], 'selected':None}
            db.execute('UPDATE tasks SET context=? WHERE id=?',(encode(row['context']),key))
        app=Application(self.tmp.name)
        with patch.object(Model,'compose',return_value=self.draft(key)) as gen, patch.object(Model,'challenge',side_effect=self.oppose):
            result=app.tasks.run(key)
        self.assertEqual(gen.call_count,1)
        self.assertEqual(result['context']['reasoning_search']['selected'],1)

    def test_all_model_failures_are_bounded_even_on_rerun(self):
        key=self.create()
        with patch.object(Model,'compose',side_effect=ModelError('fixture timeout')) as gen:
            result=self.app.tasks.run(key)
            again=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,3)
        self.assertEqual((result['state'],again['state']),('error','error'))
        self.assertIsNone(again['draft'])

    def test_source_revocation_stops_challenge_and_final_gate(self):
        project=self.app.research.create('测试','测试')
        key=self.create(project_id=project)
        draft=self.draft(key)
        def revoke(context, **kwargs):
            self.app.research.decide(project,self.source,'exclude','撤回测试授权')
            return draft
        with patch.object(Model,'compose',side_effect=[None]) as unused:
            unused.side_effect=lambda context,**kw: revoke(context,**kw) if not unused.call_count>1 else draft
            with patch.object(Model,'challenge',side_effect=self.oppose) as challenge:
                result=self.app.tasks.run(key)
        self.assertNotEqual(result['state'],'awaiting_review')
        self.assertEqual(result['context']['reasoning_search']['attempts'][0]['status'],'failed')
        self.assertTrue(all(not call.args[0]['evidence'] for call in challenge.call_args_list))

    def test_mode_restrictions(self):
        with self.assertRaises(ValueError): self.create(backend='offline')
        with self.assertRaises(ValueError): self.create(kind='study')

if __name__=='__main__': unittest.main()
