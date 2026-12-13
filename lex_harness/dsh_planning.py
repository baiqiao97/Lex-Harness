"""Deterministic, bounded execution DAGs for the native DSH Harness.

Plans are scheduling metadata derived from the local task state and program audit.
They are not legal conclusions, proof of semantic correctness, or user authorization.
No raw user facts, evidence text, claim text, or task identifiers are exported.
"""

from collections import Counter

VERSION = 1
MAX_ISSUES = 40
MAX_PROOF_NODES = 8

# One issue code routes to one bounded action. Unknown codes are always manual.
ISSUE_ACTIONS = {
    "empty_draft": ("complete_draft", True),
    "section_empty": ("complete_draft", True),
    "source_missing": ("repair_source_reference", True),
    "metadata_mismatch": ("repair_source_reference", True),
    "quote_mismatch": ("repair_source_reference", True),
    "wrong_source_type": ("repair_source_reference", True),
    "ineffective_version": ("repair_source_reference", True),
    "article_unverified": ("repair_source_reference", True),
    "named_article_unverified": ("repair_source_reference", True),
    "case_identifier_unverified": ("repair_source_reference", True),
    "counter_article_unverified": ("repair_source_reference", True),
    "counter_named_article_unverified": ("repair_source_reference", True),
    "counter_case_identifier_unverified": ("repair_source_reference", True),
    "broken_premise": ("repair_premise_graph", True),
    "missing_premises": ("repair_premise_graph", True),
    "cyclic_evidence": ("repair_premise_graph", True),
    "unsupported_claim": ("repair_premise_graph", True),
    "missing_counterargument": ("repair_counterargument", True),
    "broken_counterargument": ("repair_counterargument", True),
    "counterargument_repetition": ("repair_counterargument", True),
    "missing_legal_basis": ("retrieve_legal_basis", True),
    "missing_literature": ("retrieve_literature", True),
    "open_questions": ("resolve_fact_gaps", False),
    "source_corrected": ("refresh_source_review", False),
    "integrity_failed": ("refresh_source_review", False),
    "publication_unresolved": ("refresh_source_review", False),
    "source_unattested": ("refresh_source_review", False),
    "invalid_comparison_date": ("review_temporal_scope", False),
    "prior_law_condition_mismatch": ("review_temporal_scope", False),
    "proof_duplicate_obligation": ("review_proof_graph", False),
    "proof_invalid_binding": ("review_proof_graph", False),
    "proof_missing_dependency": ("review_proof_graph", False),
    "proof_missing_obligation": ("review_proof_graph", False),
    "proof_missing_rule_basis": ("review_proof_graph", False),
    "proof_reused_claim": ("review_proof_graph", False),
    "proof_source_invalid": ("review_proof_graph", False),
    "proof_status_mismatch": ("review_proof_graph", False),
    "proof_unknown_obligation": ("review_proof_graph", False),
}

PIPELINE = (
    ("scope", "confirm_authorized_scope"),
    ("retrieval", "retrieve_sources"),
    ("reasoning", "decompose_and_reason"),
    ("draft", "compose_draft"),
    ("audit", "run_program_audit"),
)


def _proof_graph(audit):
    proof = audit.get("formal_proof") if isinstance(audit, dict) else None
    if not isinstance(proof, dict):
        return {"nodes": [], "edges": [], "unbound": 0}
    expected = proof.get("expected")
    dependencies = proof.get("dependencies")
    bindings = proof.get("bindings")
    if not isinstance(expected, dict) or not isinstance(dependencies, dict) or not isinstance(bindings, list):
        return {"nodes": [], "edges": [], "unbound": 0}
    effects = sorted(k for k in expected if isinstance(k, str))[:MAX_PROOF_NODES]
    ids = {effect: f"p{i + 1}" for i, effect in enumerate(effects)}
    bound = {item.get("effect") for item in bindings if isinstance(item, dict) and isinstance(item.get("effect"), str)}
    nodes, edges = [], []
    statuses = {"supported_under_inputs", "opposed_under_inputs", "undetermined", "disputed"}
    for effect in effects:
        status = expected.get(effect)
        if status not in statuses:
            return {"nodes": [], "edges": [], "unbound": 0}
        upstream = dependencies.get(effect, [])
        if not isinstance(upstream, list) or any(dep not in ids for dep in upstream):
            return {"nodes": [], "edges": [], "unbound": 0}
        nodes.append({"id": ids[effect], "status": status, "bound": effect in bound,
                      "dependency_count": len(upstream)})
        edges.extend([[ids[dep], ids[effect]] for dep in sorted(upstream)])
    return {"nodes": nodes, "edges": edges, "unbound": sum(not n["bound"] for n in nodes)}


def build_execution_plan(task):
    """Build a compact DAG using only trusted enums and bounded program state."""
    if not isinstance(task, dict):
        raise ValueError("task must be an object")
    stage = task.get("stage", 0)
    if type(stage) is not int or not 0 <= stage <= 3:
        stage = 0
    state = task.get("state") if task.get("state") in {
        "queued", "running", "error", "interrupted", "unverified", "awaiting_review", "complete"
    } else "queued"
    context = task.get("context") if isinstance(task.get("context"), dict) else {}
    audit = task.get("audit") if isinstance(task.get("audit"), dict) else {}
    draft = task.get("draft")
    evidence = context.get("evidence") if isinstance(context.get("evidence"), list) else []
    raw_issues = audit.get("issues") if isinstance(audit.get("issues"), list) else []
    issue_truncated = len(raw_issues) > MAX_ISSUES
    raw_issues = raw_issues[:MAX_ISSUES]

    counts = Counter()
    unknown = 0
    for issue in raw_issues:
        code = issue.get("code") if isinstance(issue, dict) else issue
        route = ISSUE_ACTIONS.get(code) if isinstance(code, str) else None
        if route is None:
            unknown += 1
        else:
            counts[route[0]] += 1

    action_auto = {action for action, auto in ISSUE_ACTIONS.values() if auto}
    auto_actions = sorted(action for action, count in counts.items() if count and action in action_auto)
    manual_actions = sorted(action for action, count in counts.items() if count and action not in action_auto)
    if unknown:
        manual_actions.append("human_review_unknown_issue")

    nodes = []
    edges = []
    done_by_stage = {"scope": True, "retrieval": stage >= 1,
                     "reasoning": stage >= 2, "draft": isinstance(draft, dict),
                     "audit": stage >= 3 and isinstance(audit.get("issues"), list)}
    previous = None
    for node_id, action in PIPELINE:
        done = done_by_stage[node_id]
        status_node = "done" if done else ("ready" if previous is None or done_by_stage.get(previous, False) else "blocked")
        nodes.append({"id": node_id, "action": action, "state": status_node, "issue_count": 0})
        if previous is not None:
            edges.append([previous, node_id])
        previous = node_id

    for action in sorted(counts):
        if counts[action] <= 0:
            continue
        nodes.append({"id": action, "action": action,
                      "state": "auto_action" if action in auto_actions else "manual_action",
                      "issue_count": counts[action]})
        edges.append(["audit", action])
    existing_node_ids = {node["id"] for node in nodes}
    for action in manual_actions:
        if action not in existing_node_ids:
            nodes.append({"id": action, "action": action, "state": "manual_action",
                          "issue_count": unknown if action == "human_review_unknown_issue" else 0})
            edges.append(["audit", action])
            existing_node_ids.add(action)

    if auto_actions:
        nodes.append({"id": "revise", "action": "revise_draft",
                      "state": "blocked" if manual_actions else "ready", "issue_count": 0})
        for action in auto_actions + manual_actions:
            edges.append([action, "revise"])
        nodes.append({"id": "reaudit", "action": "rerun_program_audit", "state": "pending", "issue_count": 0})
        edges.append(["revise", "reaudit"])
        review_parent = "reaudit"
    else:
        review_parent = "audit"
    nodes.append({"id": "human_review", "action": "human_review",
                  "state": "done" if state == "complete" else "required", "issue_count": 0})
    edges.append([review_parent, "human_review"])
    for action in manual_actions:
        edges.append([action, "human_review"])

    if state == "complete":
        status = "complete"
        next_actions = []
    elif state in {"error", "interrupted"}:
        status = "blocked"
        next_actions = ["resume_task"]
    elif stage < 1:
        status = "in_progress"
        next_actions = ["retrieve_sources"]
    elif stage < 2:
        status = "in_progress"
        next_actions = ["decompose_and_reason"]
    elif stage < 3:
        status = "in_progress"
        next_actions = ["compose_or_audit"]
    elif manual_actions:
        status = "needs_human_review"
        next_actions = manual_actions + auto_actions + ["human_review"]
    elif auto_actions:
        status = "needs_revision"
        next_actions = auto_actions + ["revise_draft", "rerun_program_audit"]
    else:
        status = "awaiting_human_review"
        next_actions = ["human_review"]

    proof = _proof_graph(audit)
    return {
        "version": VERSION,
        "status": status,
        "stage": stage,
        "nodes": nodes[:32],
        "edges": edges[:64],
        "next_actions": next_actions[:12],
        "auto_actions": auto_actions[:8],
        "manual_actions": manual_actions[:8],
        "issue_count": len(raw_issues),
        "issue_truncated": issue_truncated,
        "unknown_issue_count": unknown,
        "evidence_count": min(len(evidence), 999),
        "section_count": min(len(task.get("sections", {})) if isinstance(task.get("sections"), dict) else 0, 32),
        "proof_nodes": proof["nodes"],
        "proof_edges": proof["edges"],
        "proof_unbound": proof["unbound"],
        "human_review_required": state != "complete",
    }
