import unittest
from lex_harness.dsh_planning import build_execution_plan


class NativeExecutionPlanTests(unittest.TestCase):
    def task(self, **updates):
        value = {
            "state": "unverified", "stage": 3,
            "sections": {"issues": "争点", "analysis": "分析"},
            "context": {"evidence": [{"text": "PRIVATE_EVIDENCE"}]},
            "draft": {"claims": [{"id": "PRIVATE_CLAIM", "text": "PRIVATE_TEXT"}]},
            "audit": {"issues": []},
        }
        value.update(updates)
        return value

    def test_pipeline_is_bounded_and_has_dependency_edges(self):
        plan = build_execution_plan(self.task(stage=1, draft=None, audit=None))
        self.assertEqual(plan["status"], "in_progress")
        self.assertEqual(plan["next_actions"], ["decompose_and_reason"])
        self.assertIn(["scope", "retrieval"], plan["edges"])
        self.assertIn(["retrieval", "reasoning"], plan["edges"])
        self.assertTrue(plan["human_review_required"])
        self.assertLessEqual(len(plan["nodes"]), 32)
        self.assertLessEqual(len(plan["edges"]), 64)

    def test_actionable_audit_issues_create_repair_dag(self):
        plan = build_execution_plan(self.task(audit={"issues": [
            {"code": "broken_premise", "detail": "PRIVATE_DETAIL"},
            {"code": "missing_counterargument"},
            {"code": "section_empty"},
        ]}))
        self.assertEqual(plan["status"], "needs_revision")
        self.assertEqual(plan["auto_actions"], ["complete_draft", "repair_counterargument", "repair_premise_graph"])
        self.assertIn(["audit", "repair_premise_graph"], plan["edges"])
        self.assertIn(["repair_premise_graph", "revise"], plan["edges"])
        self.assertIn(["revise", "reaudit"], plan["edges"])
        self.assertIn(["reaudit", "human_review"], plan["edges"])
        self.assertTrue(plan["human_review_required"])

    def test_manual_and_unknown_issues_block_automatic_continuation(self):
        plan = build_execution_plan(self.task(audit={"issues": [
            {"code": "open_questions"}, {"code": "unrecognized_private_issue"}
        ]}))
        self.assertEqual(plan["status"], "needs_human_review")
        self.assertEqual(plan["auto_actions"], [])
        self.assertEqual(plan["manual_actions"], ["resolve_fact_gaps", "human_review_unknown_issue"])
        self.assertEqual(plan["unknown_issue_count"], 1)
        self.assertIn("human_review_unknown_issue", [node["id"] for node in plan["nodes"]])
        self.assertIn(["human_review_unknown_issue", "human_review"], plan["edges"])

    def test_formal_proof_dependencies_are_projected_without_user_labels(self):
        audit = {"issues": [], "formal_proof": {
            "expected": {"effect-a": "supported_under_inputs", "effect-b": "undetermined"},
            "dependencies": {"effect-a": [], "effect-b": ["effect-a"]},
            "bindings": [{"effect": "effect-a", "claim_id": "PRIVATE", "status": "supported_under_inputs"}],
        }}
        plan = build_execution_plan(self.task(audit=audit))
        self.assertEqual(plan["proof_nodes"], [
            {"id": "p1", "status": "supported_under_inputs", "bound": True, "dependency_count": 0},
            {"id": "p2", "status": "undetermined", "bound": False, "dependency_count": 1},
        ])
        self.assertEqual(plan["proof_edges"], [["p1", "p2"]])
        self.assertEqual(plan["proof_unbound"], 1)


    def test_manual_blockers_hold_automatic_actions_until_resolved(self):
        plan = build_execution_plan(self.task(audit={"issues": [
            {"code": "empty_draft"}, {"code": "open_questions"}
        ]}))
        self.assertEqual(plan["status"], "needs_human_review")
        self.assertEqual(plan["auto_actions"], ["complete_draft"])
        self.assertEqual(plan["manual_actions"], ["resolve_fact_gaps"])
        revise = next(node for node in plan["nodes"] if node["id"] == "revise")
        self.assertEqual(revise["state"], "blocked")
        self.assertIn(["resolve_fact_gaps", "revise"], plan["edges"])
        self.assertIn(["resolve_fact_gaps", "human_review"], plan["edges"])
        self.assertEqual(plan["next_actions"], ["resolve_fact_gaps", "complete_draft", "human_review"])

    def test_completed_task_has_no_pending_human_review(self):
        plan = build_execution_plan(self.task(state="complete"))
        self.assertEqual(plan["status"], "complete")
        self.assertEqual(plan["next_actions"], [])
        self.assertFalse(plan["human_review_required"])

    def test_unknown_and_oversized_audit_are_bounded(self):
        plan = build_execution_plan(self.task(audit={"issues": [{"code": "unknown"}] * 50}))
        self.assertEqual(plan["issue_count"], 40)
        self.assertTrue(plan["issue_truncated"])
        self.assertEqual(plan["unknown_issue_count"], 40)
        self.assertEqual(plan["next_actions"], ["human_review_unknown_issue", "human_review"])


if __name__ == "__main__":
    unittest.main()
