"""Explicit, caller-reviewed direct priority edges, not inferred legal hierarchy.
Conservative open-world defeat: an unresolved higher-priority attacker prevents
an otherwise applicable rule from defeating another rule. No transitive priority.
"""

LIMITATION = ('仅执行外部复核的显式直接优先关系；不自动判断上位法、特别法、新法或规范解释。'
              '规则优先依据及适用范围仍须独立审核；未列入的竞争规范不代表不存在。')


def validate_priorities(rules, priorities):
    if not isinstance(priorities, list) or len(priorities) > 200:
        raise ValueError('优先关系须为列表（最多200条）。')
    by_id = {r['id']: r for r in rules}
    parents = {r: set() for r in by_id}
    for edge in priorities:
        if not isinstance(edge, dict) or set(edge) != {'higher', 'lower', 'review_note'}:
            raise ValueError('优先关系须含higher、lower及外部审核说明。')
        high, low, note = edge['higher'], edge['lower'], edge['review_note']
        if not all(isinstance(x, str) and x.strip() for x in (high, low, note)) or len(note)>1500:
            raise ValueError('优先关系字段无效。')
        if high not in by_id or low not in by_id or high == low or high in parents[low]:
            raise ValueError('优先关系含未知、自指或重复规则。')
        a, b = by_id[high], by_id[low]
        if a['effect'] != b['effect'] or a['polarity'] == b['polarity']:
            raise ValueError('优先关系仅适用于同一效果的相反极性规则。')
        parents[low].add(high)
    # Stable topological order; explicit cycles fail closed even for inactive rules.
    remaining = set(by_id); order = []
    while remaining:
        ready = sorted(r for r in remaining if not parents[r] & remaining)
        if not ready:
            raise ValueError('规范优先关系存在循环，须重新审核。')
        order.extend(ready); remaining.difference_update(ready)
    return parents, order


def resolve(traces, priorities):
    parents, order = validate_priorities(traces, priorities)
    by_id = {r['id']: r for r in traces}
    outcomes = {}
    for rid in order:
        row = by_id[rid]
        # Invalid sources never serve as defeaters, nor may an invalid source be
        # hidden by a priority edge. Keep its unknown applicability visible.
        attackers = [p for p in sorted(parents[rid]) if outcomes[p]['decision'] == 'active']
        pending = [p for p in sorted(parents[rid]) if outcomes[p]['decision'] in ('pending','unresolved')]
        raw = row['state']
        if row['source_status'] != 'matched':
            decision = 'unresolved'
        elif raw == 'false':
            decision = 'inapplicable'
        elif attackers:
            decision = 'defeated'
        elif raw != 'true':
            decision = 'unresolved'
        elif pending:
            decision = 'pending'
        else:
            decision = 'active'
        outcomes[rid] = {'decision': decision, 'raw_state': raw,
                         'effective_state': 'false' if decision == 'defeated' else raw,
                         'defeated_by': attackers if decision == 'defeated' else [],
                         'unresolved_attackers': pending}
    return outcomes


def review_context_hash(contract, priorities, on_date, source_ids):
    from .store import encode
    from .validation import digest
    return digest(encode({'contract':contract,'priorities':priorities,'on_date':on_date,'source_ids':source_ids}))


def attach_review(compiled, review, knowledge, sections):
    """Bind explicit external priority review to the full already-reviewed case.
    The digest detects mismatches, not reviewer identity or semantic correctness.
    """
    from .rule_proposal import exact_keys, string
    from .proof import validate_contract
    from .store import encode
    from .validation import digest
    exact_keys(review, ('priorities','context_hash','reviewer','semantics_checked'), '优先关系审核')
    reviewer=string(review['reviewer'],'评审者',100)
    if review['semantics_checked'] is not True:
        raise ValueError('须独立复核规范优先关系及适用范围。')
    contract=compiled['formal_contract']; priorities=review['priorities']
    if 'priorities' in contract: raise ValueError('优先关系须从原始联合审核案件重新建立。')
    validate_priorities(contract['rules'],priorities)
    if review['context_hash'] != review_context_hash(contract,priorities,compiled['on_date'],compiled['source_ids']):
        raise ValueError('规则、事实、日期、来源或优先关系已改变；须重新审核。')
    review_hash=digest(encode(review))
    # Bound to the complete reviewed contract and carried into the proof hash.
    new=dict(contract,priorities=priorities,encoding_review_note=contract['encoding_review_note']+
             ' 外部优先关系审核 '+review_hash+'。')
    new=validate_contract(new,sections,knowledge,compiled['on_date'],compiled['source_ids'])
    case_hash=digest(encode({'previous_case_review':compiled['case_review_hash'],'priority_review':review_hash}))
    return dict(compiled,formal_contract=new,priority_review_hash=review_hash,priority_review=review,case_review_hash=case_hash)


def prepare_review(knowledge, request):
    from .rule_proposal import exact_keys
    from .fact_proposal import compile_case
    exact_keys(request, ('case','priorities'), '优先关系待审核请求')
    if not isinstance(request['case'],dict) or 'priority_review' in request['case']:
        raise ValueError('须提交未附优先审核的原始联合审核案件。')
    compiled=compile_case(knowledge,request['case'])
    edges=request['priorities']; validate_priorities(compiled['formal_contract']['rules'],edges)
    return {'context_hash':review_context_hash(compiled['formal_contract'],edges,compiled['on_date'],compiled['source_ids']),
            'case_review_hash':compiled['case_review_hash'],'priorities':edges,'limitation':LIMITATION}
