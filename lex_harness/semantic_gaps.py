"""Bounded local-only retrieval of leads following advisory semantic challenges.
New leads are never passed to the model, merged into a contract or treated as evidence.
"""
from .dispatch import query_for
from .knowledge import LEGAL, date_state
from .proof import evaluate
from .revision import fingerprint
from .validation import digest

LIMITATION='本地检索仅提供待核查线索；相关性不等于证据支持。不得自动更改事实、规则、引文或证明义务；需要联合复核及后继任务。'
HINTS={'condition':'构成要件 适用条件','exception':'例外 抗辩 阻却','time':'生效 过渡规定 时间效力',
       'actor':'主体 资格 权利义务','causation':'因果关系 证据','certainty':'举证责任 证明标准 待证事实'}
MAX_QUERIES=2
MAX_HITS=4


def source_snapshot(p):
    return {k:p[k] for k in ('id','source_id','passage_hash','source_hash','category','title','identifier','version','locator','start','end','attested_at','publication_check','replacement_id')} | {'attestation_hash':digest(p['attestation'] or '')}


def plan(decisions, trace, base):
    queries=[]; covered=set(); effect_map=trace['effects']
    for d in decisions:
        if d['verdict']=='no_issue_found': continue
        effect=d['effect']
        if effect not in effect_map: raise ValueError('未知语义效果。')
        # Never use free-form critic reason/quote in a query. Use fixed vocabulary.
        for finding in d['findings']:
            category=finding['category']
            if category not in HINTS or category in covered: continue
            covered.add(category)
            queries.append({'category':category,'effect':effect,'query':query_for(base,HINTS[category])})
            if len(queries)>=MAX_QUERIES: return queries
    # Unanchored uncertainty is not ignored: route unresolved formal conditions to local review.
    if len(queries)<MAX_QUERIES and trace['unresolved_facts'] and any(d['verdict']!='no_issue_found' for d in decisions) and 'certainty' not in covered:
        d=next(d for d in decisions if d['verdict']!='no_issue_found')
        queries.append({'category':'certainty','effect':d['effect'],'query':query_for(base,HINTS['certainty'])})
    return queries


def collect(row, decisions, knowledge, scope, *, prior_ids=()):
    with knowledge.store.session() as db:
        db.execute('BEGIN')
        allowed=scope(db)
        contract=row['options']['formal_contract'];date=row['on_date']
        trace=evaluate(contract,knowledge,date,allowed,db)
        if any(r['source_status']!='matched' for r in trace['rules']):
            raise ValueError('语义缺口检索法源已失效。')
        runs=[];seen=set(prior_ids)
        for item in plan(decisions,trace,row['options']['query']):
            hits=knowledge.search(item['query'],on_date=date,historical=False,source_ids=allowed,limit=12,db=db)
            leads=[]
            for p in hits:
                if p['id'] in seen or p['replacement_id'] or digest(p['text'])!=p['passage_hash']: continue
                if allowed is not None and p['source_id'] not in allowed: continue
                # Evidence is case-sensitive: never query unscoped private evidence into leads.
                if p['category'] not in LEGAL and not (allowed is not None and p['category']=='evidence' and item['category'] in ('actor','causation','certainty','condition','exception')): continue
                if p['category'] in LEGAL and date_state(p,date)!='effective': continue
                seen.add(p['id']);leads.append(source_snapshot(p))
                if len(leads)>=MAX_HITS: break
            runs.append(dict(item,leads=leads))
        body={'status':'advisory_only','contract_hash':fingerprint(contract),'scope_hash':fingerprint(None if allowed is None else sorted(allowed)),
              'on_date':date,'runs':runs,'unresolved_facts':trace['unresolved_facts'],'limitation':LIMITATION}
        return dict(body,report_hash=fingerprint(body))


def current(report,row,knowledge,scope):
    """Recheck every exposed lead, all-or-nothing, including date and scope."""
    if report.get('report_hash')!=fingerprint({k:v for k,v in report.items() if k!='report_hash'}): return False
    with knowledge.store.session() as db:
        db.execute('BEGIN')
        allowed=scope(db);date=row['on_date'];contract=row['options']['formal_contract']
        if report['scope_hash']!=fingerprint(None if allowed is None else sorted(allowed)) or report['contract_hash']!=fingerprint(contract) or report['on_date']!=date: return False
        trace=evaluate(contract,knowledge,date,allowed,db)
        if any(r['source_status']!='matched' for r in trace['rules']): return False
        for run in report['runs']:
            for lead in run['leads']:
                p=knowledge.passage(lead['id'],db)
                if not p or p['replacement_id'] or (allowed is not None and p['source_id'] not in allowed) or digest(p['text'])!=p['passage_hash'] or source_snapshot(p)!=lead: return False
        return True
