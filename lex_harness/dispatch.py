"""Opt-in bounded gap-directed retrieval and candidate scheduling.
No new model calls, no autonomous law discovery or correctness certification.
Only fixed query vocabulary, user query and caller-defined section titles enter local search.
"""
from collections import Counter

MAX_QUERY = 500
MAX_EXTRA_PER_ATTEMPT = 2
MAX_EVIDENCE = 12

# Distinguish errors that retrieval may help from logical errors needing reasoning.
GROUPS = (
    ('authority', frozenset({'missing_legal_basis','unsupported_claim','wrong_source_type','source_missing','source_corrected','source_unattested','integrity_failed','metadata_mismatch','quote_mismatch','proof_missing_rule_basis','article_unverified','named_article_unverified','case_identifier_unverified','opposition_article_unverified','opposition_named_article_unverified','opposition_case_identifier_unverified'}), '法律依据 原文 条文 构成要件'),
    ('time', frozenset({'ineffective_version','invalid_comparison_date','prior_law_condition_mismatch'}), '施行 生效 废止 过渡规定 时间效力'),
    ('opposition', frozenset({'missing_counterargument'}), '抗辩 例外 阻却 反例'),
    ('coverage', frozenset({'section_empty','empty_draft','open_questions'}), '适用条件 法律效果 争点 证据'),
)


def query_for(base, hint):
    hint = ' '.join(hint.split())[:240]
    return base[:MAX_QUERY-len(hint)-1].strip() + ' ' + hint


def plan(index, base_query, sections, previous, issues, used_queries, method_hint):
    """Use current independently observed issues, not model-reported confidence."""
    if index == 0:
        return {'action':'initial','groups':[], 'queries':[]}
    if previous is None or not issues:
        query=query_for(base_query, method_hint + ' 竞争解释 反例')
        return {'action':'independent','groups':['diversity'], 'queries':[] if query in used_queries else [query]}
    codes=Counter(i['code'] for i in issues)
    claims={c['id']:c for c in previous['draft']['claims']}
    # Prioritise frequently failing groups, use fixed order to break ties.
    ranked=sorted(GROUPS,key=lambda g:-sum(codes[c] for c in g[1]))
    groups=[]; queries=[]
    for group, group_codes, hint in ranked:
        if not group_codes.intersection(codes): continue
        groups.append(group)
        affected=Counter(claims[i['claim_id']]['section'] for i in issues
                         if i['code'] in group_codes and i.get('claim_id') in claims)
        section=next(iter(sorted(affected,key=lambda s:(-affected[s],s))),None)
        q=query_for(base_query, hint+' '+sections.get(section,''))
        if q not in used_queries and q not in queries:
            queries.append(q)
        if len(queries)>=MAX_EXTRA_PER_ATTEMPT: break
    return {'action':'gap_repair','groups':groups,'queries':queries}


def merge(base, previous, batches, *, allowed, bound_ids=(), current=None):
    """Deduplicate, preserve bound sources, interleave new retrieval, retain prior context.
    current(hit) may reject stale cached evidence; it does not certify authenticity.
    """
    old=list(previous)+list(base)
    candidates={}
    for h in old+[p for batch in batches for p in batch]:
        if (allowed is None or h['source_id'] in allowed) and (current is None or current(h)):
            candidates.setdefault(h['id'],h)
    result={}
    def add(h):
        if len(result)<MAX_EVIDENCE and h['id'] in candidates:
            result.setdefault(h['id'],candidates[h['id']])
    for key in bound_ids:
        if key in candidates: add(candidates[key])
    # The model actually receives excerpts from only the first six passages.
    # Reserve one visible slot per novel query (at most two), after the
    # mandatory rule passages (at most four). Skip revoked/duplicate hits.
    old_ids={h['id'] for h in old}
    novel=[[h for h in batch if h['id'] not in old_ids and h['id'] in candidates] for batch in batches]
    for batch in novel:
        first=next((h for h in batch if h['id'] not in result),None)
        if first is not None and len(result)<6:
            add(first)
    # Preserve at most four prior non-mandatory passages, without displacing
    # the exploration slots already allocated above.
    retained=0
    for h in old:
        if retained>=4: break
        count=len(result);add(h)
        retained+=len(result)-count
    for i in range(max((len(b) for b in novel),default=0)):
        for batch in novel:
            if i<len(batch): add(batch[i])
    for h in old+[p for batch in batches for p in batch]: add(h)
    return list(result.values())
