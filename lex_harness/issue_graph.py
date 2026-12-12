"""Bounded, dependency-closed recombination. No semantic correctness claim."""
from copy import deepcopy
from itertools import combinations
from .workflows import normalize_draft
from .store import encode
from .validation import digest


def components(left, right, sections):
    """Union of section dependency edges in BOTH drafts; no crossing premises."""
    groups = {s: {s} for s in sections}
    for draft in (left, right):
        lookup = {c['id']: c['section'] for c in draft['claims']}
        for c in draft['claims']:
            for p in c['premises']:
                if p not in lookup:
                    return []  # broken graph is not safe to splice
                merged = groups[c['section']] | groups[lookup[p]]
                for s in merged:
                    groups[s] = merged
    return sorted({tuple(sorted(g)) for g in groups.values()})


def splice(left, right, selected, sections):
    # No silent loss or combination of incompatible express assumptions.
    for k in ('assumptions', 'open_questions'):
        if sorted(left[k]) != sorted(right[k]):
            return None
    out = dict(assumptions=deepcopy(left['assumptions']), open_questions=deepcopy(left['open_questions']), claims=[], counterarguments=[])
    has_proofs = 'proof_assertions' in left or 'proof_assertions' in right
    if has_proofs:
        out['proof_assertions'] = []
    for prefix, draft, choose in [('L', left, False), ('R', right, True)]:
        keep = [c for c in draft['claims'] if (c['section'] in selected) == choose]
        mapping = {c['id']: f'{prefix}{i}' for i, c in enumerate(keep)}
        for c in keep:
            if any(p not in mapping for p in c['premises']):
                return None
            out['claims'].append(dict(deepcopy(c), id=mapping[c['id']], premises=[mapping[p] for p in c['premises']]))
        if has_proofs:
            # Proof bindings follow the retained claims, never inherit assertions from
            # discarded branches. Reject orphan bindings rather than silently drop them.
            all_ids={c['id'] for c in draft['claims']}
            for a in draft.get('proof_assertions', []):
                if a['claim_id'] not in all_ids:
                    return None
                if a['claim_id'] in mapping:
                    out['proof_assertions'].append(dict(deepcopy(a),claim_id=mapping[a['claim_id']]))
        for c in draft['counterarguments']:
            if c['claim_id'] in mapping:
                out['counterarguments'].append(dict(deepcopy(c), claim_id=mapping[c['claim_id']]))
    # No replacement may remove an occupied section or shrink the number of recorded claims in it.
    for s in sections:
        if sum(c['section']==s for c in out['claims']) < max(sum(c['section']==s for c in d['claims']) for d in (left,right)):
            return None
    try:
        return normalize_draft(out, sections)
    except ValueError:
        return None


def explore(entries, sections, assess, *, limit=24):
    """Search whole candidates and closed section combinations. No model calls.
    Limit counts attempted combinations, including incompatible ones. Full-draft audit each time.
    """
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError('graph budget must be 1..64')
    usable = [e for e in entries if e.get('draft') is not None and e.get('status')=='audited']
    if not usable:
        return None, {'attempted':0,'nodes':[], 'limit':limit}
    best = min(usable, key=lambda e: assess(e)[1]); best_score = assess(best)[1]
    trace = {'attempted':0,'nodes':[], 'limit':limit, 'selected':None,
             'limitation':'依赖闭合只覆盖显式前提；隐含语义冲突仍需人工复核。'}
    for left,right in combinations(usable,2):
        groups = components(left['draft'],right['draft'],sections)
        if len(groups)<2:
            continue
        # Single-component repairs first, then combinations; deterministic ordering.
        for count in range(1,len(groups)):
            for subset in combinations(groups,count):
                if trace['attempted']>=limit:
                    return best,trace
                chosen = set().union(*map(set,subset))
                trace['attempted']+=1
                draft=splice(left['draft'],right['draft'],chosen,sections)
                node={'parents':[left['strategy'],right['strategy']], 'right_sections':sorted(chosen)}
                if draft is None:
                    trace['nodes'].append(dict(node,status='incompatible'));continue
                evidence=list({e['id']:e for e in left['evidence']+right['evidence']}.values())
                candidate={'strategy':'graph:'+str(trace['attempted']), 'draft':draft,'evidence':evidence,'status':'audited'}
                audit,score=assess(candidate)
                node.update(status='audited',rank=list(score),draft_hash=digest(encode(draft)))
                if score<best_score:
                    best,best_score=candidate,score
                    trace['selected']=candidate['strategy']
                    trace['selected_candidate']=dict(candidate,audit=audit)
                trace['nodes'].append(node)
    return best,trace
