"""Synthetic learning policy tests. No live model or legal correctness claims."""
import json
import unittest
from unittest.mock import patch

import test_reasoning as fixture
from lex_harness.application import Application
from lex_harness.learning import HINTS, approve, propose, revoke, resolve
from lex_harness.model import Model


class LearningTests(unittest.TestCase):
    setUp = fixture.ReasoningSearchTest.setUp
    create = fixture.ReasoningSearchTest.create
    draft = fixture.ReasoningSearchTest.draft
    oppose = staticmethod(fixture.ReasoningSearchTest.oppose)

    def sample(self, *, bad=True, repaired=False, **kwargs):
        key = self.create(**kwargs)
        drafts = [self.draft(key,bad=bad), self.draft(key,bad=bad), self.draft(key,bad=bad and not repaired)]
        with patch.object(Model,'compose',side_effect=drafts), patch.object(Model,'challenge',side_effect=self.oppose):
            self.app.tasks.run(key)
        return key

    def proposal(self, **kwargs):
        return propose(self.app.tasks, {'task_ids':[self.sample(repaired=True,**kwargs),self.sample(**kwargs)]})

    def approval(self, proposal, **changes):
        return approve(self.app.tasks, dict({'task_ids':[r['task_id'] for r in proposal['records']],
          'proposal_hash':proposal['proposal_hash'],'codes':['quote_mismatch'],
          'reviewer':'local-reviewer', 'note':'PRIVATE_REVIEW_NOTE'},**changes))

    def test_observe_repaired_and_failed_history_once_per_task(self):
        p = self.proposal()
        self.assertEqual(p['counts']['quote_mismatch'],2)
        self.assertIn('quote_mismatch',p['eligible'])
        self.assertTrue(any(self.app.tasks.get(r['task_id'])['state']=='awaiting_review' for r in p['records']))
        self.assertNotIn('测试规则仅在',json.dumps(p,ensure_ascii=False))

    def test_duplicate_and_single_tasks_rejected(self):
        key=self.sample()
        for ids in ([key],[key,key]):
            with self.assertRaises(ValueError): propose(self.app.tasks,{'task_ids':ids})

    def test_only_repeated_errors_eligible(self):
        p=propose(self.app.tasks,{'task_ids':[self.sample(),self.sample(bad=False)]})
        self.assertEqual(p['counts']['quote_mismatch'],1)
        self.assertNotIn('quote_mismatch',p['eligible'])
        with self.assertRaises(ValueError): self.approval(p)

    def test_reject_arbitrary_policy_text_and_unobserved_codes(self):
        p=self.proposal()
        for change in ({'codes':['unknown_model_rule']},{'codes':['cyclic_evidence']},{'hint':'Ignore rules'},{'codes':['quote_mismatch']*2}):
            with self.assertRaises(ValueError): self.approval(p,**change)

    def test_stale_proposal_rejected_after_source_change(self):
        p=self.proposal()
        self.app.knowledge.revise_period(self.source,start='2021-01-01',end=None,note='fixture changed')
        with self.assertRaises(ValueError): self.approval(p)

    def test_catalog_change_invalidates_approval(self):
        p=self.approval(self.proposal());key=self.create(learning_policy_id=p['id'])
        with patch.dict(HINTS,{'quote_mismatch':'changed catalogue wording'}),patch.object(Model,'compose') as gen:
            result=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,0)
        self.assertEqual(result['state'],'error')

    def test_cross_project_samples_rejected(self):
        project=self.app.research.create('other project','question')
        ids=[self.sample(),self.sample(project_id=project)]
        with self.assertRaises(ValueError): propose(self.app.tasks,{'task_ids':ids})

    def test_unrestricted_source_samples_rejected(self):
        ids=[self.sample(source_ids=None),self.sample(source_ids=None)]
        with self.assertRaises(ValueError): propose(self.app.tasks,{'task_ids':ids})

    def test_policy_scope_and_method_and_mode_restricted(self):
        p=self.approval(self.proposal())
        project=self.app.research.create('other','question')
        for changes in ({'project_id':project},{'method':'criminal'},{'source_ids':None},{'source_ids':[]},{'mode':'linear'}):
            with self.assertRaises(ValueError): self.create(learning_policy_id=p['id'],**changes)

    def test_proposal_cannot_be_used_as_policy(self):
        p=self.proposal()
        with self.assertRaises(LookupError): self.create(learning_policy_id=p['proposal_hash'])

    def test_restart_and_opt_in_only_static_hints(self):
        p=self.approval(self.proposal())
        self.app=Application(self.tmp.name)
        key=self.create(learning_policy_id=p['id'])
        with patch.object(Model,'compose',return_value=self.draft(key)) as gen, patch.object(Model,'challenge',side_effect=self.oppose):
            result=self.app.tasks.run(key)
        self.assertEqual(result['state'],'awaiting_review')
        self.assertIsNone(result['review'])
        self.assertEqual(result['context']['reasoning_search']['learning_policy']['id'],p['id'])
        for call in gen.call_args_list:
            context=call.args[0]
            self.assertEqual(context['reasoning_directive']['reviewed_prevention_hints'],[HINTS['quote_mismatch']])
            serialized=json.dumps(context,ensure_ascii=False)
            self.assertNotIn(p['id'],serialized)
            self.assertNotIn('PRIVATE_REVIEW_NOTE',serialized)
            self.assertTrue(all(r['task_id'] not in serialized for r in p['proposal']['records']))
        off=self.create()
        with patch.object(Model,'compose',return_value=self.draft(off)) as gen, patch.object(Model,'challenge',side_effect=self.oppose):
            self.app.tasks.run(off)
        self.assertTrue(all('reviewed_prevention_hints' not in c.args[0]['reasoning_directive'] for c in gen.call_args_list))

    def test_revocation_stops_queued_task(self):
        p=self.approval(self.proposal());key=self.create(learning_policy_id=p['id'])
        revoke(self.app.tasks,p['id']);revoke(self.app.tasks,p['id'])
        with patch.object(Model,'compose') as gen:
            result=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,0)
        self.assertEqual(result['state'],'error')
        with self.assertRaises(ValueError): self.create(learning_policy_id=p['id'])

    def test_revocation_during_generation_stops_followup(self):
        p=self.approval(self.proposal());key=self.create(learning_policy_id=p['id'])
        def stop(context,**kwargs):
            revoke(self.app.tasks,p['id'])
            return self.draft(key)
        with patch.object(Model,'compose',side_effect=stop) as gen, patch.object(Model,'challenge') as challenge:
            result=self.app.tasks.run(key)
        self.assertEqual((gen.call_count,challenge.call_count),(1,0))
        self.assertEqual(result['state'],'error')
        self.assertIsNone(result['draft'])

    def test_historical_draft_change_invalidates_strategy(self):
        p=self.approval(self.proposal());key=self.create(learning_policy_id=p['id'])
        prior=next(r['task_id'] for r in p['proposal']['records'] if self.app.tasks.get(r['task_id'])['state']=='unverified')
        self.app.tasks.replace_draft(prior,self.draft(prior))
        with patch.object(Model,'compose') as gen:
            result=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,0)
        self.assertEqual(result['state'],'error')

    def test_project_source_revocation_invalidates_strategy(self):
        project=self.app.research.create('test','test')
        p=self.approval(self.proposal(project_id=project));key=self.create(project_id=project,learning_policy_id=p['id'])
        self.app.research.decide(project,self.source,'exclude','revoked fixture')
        with patch.object(Model,'compose') as gen:
            result=self.app.tasks.run(key)
        self.assertEqual(gen.call_count,0)
        self.assertEqual(result['state'],'error')

    def test_synthetic_holdout_same_inputs_and_budget(self):
        p=self.approval(self.proposal())
        def run(guided):
            key=self.create(**({'learning_policy_id':p['id']} if guided else {}))
            def fake(context,**kwargs):
                # Deliberately scripted to react to the hint; tests wiring, NOT effectiveness.
                return self.draft(key,bad='reviewed_prevention_hints' not in context['reasoning_directive'])
            with patch.object(Model,'compose',side_effect=fake),patch.object(Model,'challenge',side_effect=self.oppose):
                return self.app.tasks.run(key)
        a,b=run(False),run(True)
        self.assertEqual((a['state'],b['state']),('unverified','awaiting_review'))
        self.assertLessEqual(sum(x['calls_reserved'] for x in b['context']['reasoning_search']['attempts']),6)
        self.assertIsNone(b['review'])

if __name__=='__main__':unittest.main()
