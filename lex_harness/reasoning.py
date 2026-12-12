"""Bounded candidate search. Structural audit is NOT semantic legal validation."""
from collections import Counter

from .model import ModelError
from .quality import CONTESTABLE, verify
from .workflows import normalize_draft

STRATEGIES = (
    '独立路径A：先识别请求或法律效果，再逆向寻找规则、适用条件、例外和待证事实。',
    '独立路径B：先寻找竞争解释、抗辩、阻却事由和反例，再逐项比较各路径；不要预设路径A正确。',
    '修正路径：针对程序审查错误重新检索和推理，保留实质争点与不确定性，不得通过删除论点规避审查。',
)
RETRIEVAL_HINTS = {
    'civil': '请求权 抗辩 例外 消灭 时效', 'criminal': '犯罪 主体 客体 主观 客观 竞合 阻却',
    'procedure': '举证责任 证明标准 管辖 期间 例外', 'economic': '构成要件 例外 抗辩 市场 法律责任',
    'administrative': '职权 程序 救济 裁量', 'interpretation': '法律解释 时间效力 特别法 过渡规定',
    'argument': '适用条件 例外 反例 争点',
}


def rank(draft, audit, sections):
    """Explicit heuristic, never a correctness score; penalize coverage loss first."""
    covered = {c['section'] for c in draft['claims']}
    codes = Counter(i['code'] for i in audit['issues'])
    bad = sum(c['status'] != 'matched' for c in audit['citations'])
    # A clean empty/partial draft must not beat a complete draft merely by silence.
    return (len(set(sections) - covered), int(bool(audit['issues'])), int(bool(codes['missing_legal_basis'])),
            bad, sum(codes.values()), len(draft['open_questions']))


def execute(row, model, retrieve, scope, checkpoint, refresh, knowledge, *, proof_guided=True, learning_policy=None):
    """Callbacks own DB fencing. One reservation per attempt, at most 3 x 2 calls.
    Interrupted reservations are never silently repeated; completed candidates survive restart.
    """
    context = row['context']
    state = context.get('reasoning_search', {'attempts': [], 'selected': None})
    options = row['options']
    sections = context['sections']
    share = options['share_remote']
    base = {k: v for k, v in context.items() if k != 'reasoning_search'}
    contract = options.get('formal_contract') if options.get('reasoning_mode') == 'formal' else None
    if contract:
        from .proof import assert_sources, extend_audit, prompt_contract
        # Evaluation-only ablation; final Tasks._audit always applies the proof gate.
        # No task option/API can disable the final audit or set this flag.
        state['proof_guided_search'] = proof_guided

    policy = learning_policy() if learning_policy else None
    if policy:
        state['learning_policy'] = {'id':policy['id'], 'hash':policy['hash'], 'hint_count':len(policy['hints'])}
        checkpoint(state)

    def check_policy():
        if learning_policy and learning_policy() != policy:
            raise ValueError('经验策略快照变化。')

    def check_contract():
        if contract:
            assert_sources(contract, knowledge, row['on_date'], scope())

    def assess(entry):
        audit, _ = verify(knowledge, entry['draft'], row['on_date'], sections, kind=row['kind'], scope=scope())
        if contract and proof_guided:
            extend_audit(audit, entry['draft'], contract, knowledge, row['on_date'], scope())
        score=rank(entry['draft'], audit, sections)
        if contract and proof_guided:
            proof_errors=sum(i['code'].startswith('proof_') for i in audit['issues'])
            score=score[:2]+(proof_errors,)+score[2:]
        return audit, score

    adaptive = options.get('adaptive_search', False)
    from .validation import digest
    from .knowledge import date_state

    def current(hit):
        p=knowledge.passage(hit['id'])
        return bool(p and not p['replacement_id'] and p['source_id']==hit['source_id']
                    and p['passage_hash']==hit['passage_hash']==digest(p['text'])
                    and p['text'][:3500]==hit['text']
                    and bool(p['attestation'])==hit['source_reviewed']
                    and date_state(p,row['on_date'])==hit['date_state']
                    and all(p[k]==hit[k] for k in ('identifier','version','locator','start','end','category','title','url')))

    def visible(evidence):
        allowed=scope()
        return all((allowed is None or p['source_id'] in allowed) and (not adaptive or current(p)) for p in evidence)

    def best():
        items = [x for x in state['attempts'] if x.get('draft') is not None and x.get('status') == 'audited'
                 and visible(x.get('evidence', []))]
        return min(items, key=lambda x: assess(x)[1]) if items else None

    def graph_search(limit=24):
        from .issue_graph import explore
        valid = [e for e in state['attempts'] if visible(e.get('evidence', []))]
        return explore(valid, sections, assess, limit=limit)

    if adaptive:
        from .dispatch import plan, merge
        ceiling = options['search_call_budget']
        state['dispatch_budget'] = {'search_call_ceiling':ceiling, 'extra_local_query_ceiling':2*(ceiling//2-1),
                                    'semantic_call_ceiling':3 if contract and options.get('semantic_repair') else 0}
        checkpoint(state)
    else:
        ceiling = 6
    for index in range(len(state['attempts']), ceiling//2):
        previous = best() if index == 2 or (adaptive and index > 0) else None
        if index == 2 and previous is not None and not assess(previous)[0]['issues']:
            break
        if index == 2 and options.get('reasoning_mode') in {'graph', 'formal'}:
            candidate, preview = graph_search(12)
            if candidate is not None and not assess(candidate)[0]['issues']:
                state['graph_preview'] = preview
                checkpoint(state)
                break
            state['graph_preview'] = preview
            checkpoint(state)
        feedback, targets = [], []
        issues = []
        if previous is not None:
            issues = assess(previous)[0]['issues']
            feedback = sorted({i['code'] for i in issues})
            allowed = scope()
            if allowed is None or all(e['source_id'] in allowed for e in previous['evidence']):
                affected = {i['claim_id'] for i in issues if i['claim_id']}
                targets = [{'section': c['section'], 'claim': c['text'][:150],
                            'codes': sorted({i['code'] for i in issues if i['claim_id'] == c['id']})}
                           for c in previous['draft']['claims'] if c['id'] in affected][:6]
        query = options['query']
        if index and not adaptive:
            hint = RETRIEVAL_HINTS.get(options.get('method'), RETRIEVAL_HINTS['argument'])
            if 'ineffective_version' in feedback or 'invalid_comparison_date' in feedback:
                hint += ' 生效 废止 时间效力'
            if 'unsupported_claim' in feedback or 'missing_premises' in feedback:
                hint += ' 构成要件 事实 证据'
            if targets:
                hint += ' ' + targets[0]['claim'][:100]
            query = query[:max(1, 499-len(hint))] + ' ' + hint
        entry = {'strategy': index, 'query': query, 'feedback_codes': feedback, 'status': 'reserved', 'calls_reserved': 2, 'calls_started': 0}
        if adaptive:
            used = {options['query']} | {q for a in state['attempts'] for q in a.get('dispatch',{}).get('queries',[])}
            entry['dispatch'] = plan(index, options['query'], sections, previous, issues, used,
                                     RETRIEVAL_HINTS.get(options.get('method'), RETRIEVAL_HINTS['argument']))
            entry['retrieval_runs'] = []
        state['attempts'].append(entry)
        checkpoint(state)  # budget is reserved before any model work
        try:
            refresh()
            check_contract()
            if adaptive:
                batches=[]
                for q in entry['dispatch']['queries']:
                    refresh();check_contract();check_policy()
                    run={'query':q,'status':'reserved'}
                    entry['retrieval_runs'].append(run);checkpoint(state)
                    hit=retrieve(q)['evidence']
                    batches.append(hit)
                    run.update(status='completed',hit_count=len(hit));checkpoint(state)
                bound=list(dict.fromkeys(r['source']['passage_id'] for r in contract['rules'])) if contract else []
                evidence=merge(base['evidence'], previous['evidence'] if previous else [], batches,
                               allowed=scope(), bound_ids=bound, current=current)
                if not set(bound)<={e['id'] for e in evidence}:
                    raise ModelError('动态检索缺少当前有效的绑定规则片段。')
                entry['dispatch']['selected_evidence_count']=len(evidence)
                entry['dispatch']['novel_evidence_count']=len({e['id'] for e in evidence}-{e['id'] for e in base['evidence']})
                checkpoint(state)
            else:
                fresh = retrieve(query) if index else base
                # Fresh evidence first, retain initial evidence as fallback. Never include excluded sources.
                allowed = scope()
                unique = {}
                for hit in fresh['evidence'] + base['evidence']:
                    if allowed is None or hit['source_id'] in allowed:
                        unique.setdefault(hit['id'], hit)
                evidence = list(unique.values())[:12]
            # Do not include previous drafts or issue targets if their source scope changed.
            allowed = scope()
            if allowed is not None:
                evidence = [e for e in evidence if e['source_id'] in allowed]
                if previous and any(e['source_id'] not in allowed for e in previous['evidence']):
                    targets = []
            if adaptive and previous and not visible(previous['evidence']):
                targets = []
            inputs = dict(base, evidence=evidence, reasoning_directive={'strategy': STRATEGIES[index],
                          'audit_codes': feedback, 'repair_targets': targets})
            if adaptive:
                action=entry['dispatch']['action']
                inputs['reasoning_directive']['strategy']=STRATEGIES[2] if action=='gap_repair' else STRATEGIES[0 if index==0 else 1]
                inputs['reasoning_directive']['retrieval_focus']=entry['dispatch']['groups']
            if contract:
                inputs['formal_contract'] = prompt_contract(contract)
                if previous is not None and proof_guided:
                    pa = assess(previous)[0]
                    inputs['reasoning_directive']['proof_feedback'] = {
                        'expected_under_inputs':pa['formal_proof']['expected'],
                        'issues':[{'code':i['code'],'claim_id':i['claim_id']} for i in pa['issues'] if i['code'].startswith('proof_')]}
                check_contract()
            if policy:
                inputs['reasoning_directive']['reviewed_prevention_hints'] = policy['hints']
            check_policy()
            if adaptive and not visible(evidence):
                raise ModelError('动态检索资料快照变化。')
            entry['calls_started'] += 1
            checkpoint(state)
            draft = normalize_draft(model.compose(inputs, share=share), sections)
            targets = [c for c in draft['claims'] if c['kind'] in CONTESTABLE][:20]
            # Recheck scope before second remote call; do not transmit a derived draft if evidence was revoked.
            allowed = scope()
            if allowed is not None and any(e['source_id'] not in allowed for e in evidence):
                raise ModelError('资料授权范围发生变化，本候选路径停止。')
            check_contract()
            check_policy()
            if adaptive and not visible(evidence):
                raise ModelError('动态检索资料快照变化。')
            if targets:
                entry['calls_started'] += 1
                checkpoint(state)
                # Independent challenge, not model's own claimed verification.
                draft = normalize_draft(dict(draft, counterarguments=model.challenge(inputs, targets, share=share)), sections)
            check_policy()
            if adaptive and not visible(evidence):
                raise ModelError('动态检索资料快照变化。')
            entry.update(draft=draft, evidence=evidence)
            audit, score = assess(entry)
            entry.update(status='audited', audit=audit, structural_rank=list(score))
        except (ModelError, ValueError) as error:
            entry.update(status='failed', error=str(error)[:300])
        checkpoint(state)
    winner = best()
    if options.get('reasoning_mode') in {'graph', 'formal'}:
        graph_winner, trace = graph_search(24)
        trace['preview_attempted'] = state.get('graph_preview', {}).get('attempted', 0)
        trace['total_combination_ceiling_per_execution'] = 36
        state['issue_graph'] = trace
        if graph_winner is not None and (winner is None or assess(graph_winner)[1] < assess(winner)[1]):
            winner = graph_winner
        checkpoint(state)
    if winner is None:
        raise ModelError('推理搜索预算已用完，无可用候选草稿；请检查模型连接并新建任务。')
    check_policy()
    if adaptive and not visible(winner['evidence']):
        raise ModelError('动态检索候选资料快照变化。')
    if contract and options.get('semantic_repair'):
        from .semantic_repair import execute as semantic_execute
        winner = semantic_execute(row,winner,state,model,scope,checkpoint,knowledge, guard=check_policy)
        check_contract()
    check_policy()
    audit, score = assess(winner)
    state.update(selected=winner['strategy'], selected_rank=list(score),
                 stop_reason=('proof_and_structural_gate_met' if contract and proof_guided else 'structural_gate_met') if not audit['issues'] else 'budget_exhausted',
                 limitation='结构核验不等于法律结论正确，仍需人工复核。')
    checkpoint(state)
    allowed = scope()
    if allowed is not None and any(e['source_id'] not in allowed for e in winner['evidence']):
        raise ModelError('候选论证的资料授权已变化，不能提交该草稿。')
    if adaptive and not visible(winner['evidence']):
        raise ModelError('动态检索候选资料快照变化。')
    return winner['draft'], winner['evidence']
