"""Local, explicit revisions of reviewed formal cases; never overwrite an old task.
This is snapshot comparison, not automatic legal priority or factual adjudication.
"""
from .fact_proposal import compile_case
from .proof import evaluate
from .store import encode
from .validation import digest, text
from .workflows import sections_for

LIMITATION = '仅比较经外部复核的规则、假设事实与法源快照；不自动裁决规范冲突、证据证明力或自然语言语义。旧任务为历史记录。'


def fingerprint(value):
    return digest(encode(value))


def _statuses(report):
    return {key: row['status'] for key, row in report['effects'].items()}


def snapshot(tasks, row, db=None):
    """Compare stored formal audit against current corpus/scope; no model calls."""
    if row['options'].get('reasoning_mode') != 'formal':
        raise ValueError('仅支持形式化推理任务。')
    if db is None:
        with tasks.store.session() as connection:
            connection.execute('BEGIN')
            return snapshot(tasks, row, connection)
    contract = row['options']['formal_contract']
    report = evaluate(contract, tasks.knowledge, row['on_date'], tasks._source_scope(row, db), db)
    proof = (row.get('audit') or {}).get('formal_proof')
    current = _statuses(report)
    sources = {r['id']: r['source_status'] for r in report['rules']}
    invalid = sorted(k for k,v in sources.items() if v != 'matched')
    previous = proof['expected'] if proof else None
    changed = {k:{'before':previous.get(k),'after':current.get(k)} for k in sorted(set(previous or {}) | set(current))
               if previous is not None and previous.get(k) != current.get(k)}
    state = 'source_invalid' if invalid else 'not_audited' if proof is None else 'changed' if (
        changed or proof.get('contract_hash') != fingerprint(contract) or proof.get('source_statuses') != sources) else 'matches_recorded_proof'
    return {'state':state,'recorded':previous,'current':current,'changed_effects':changed,'invalid_rules':invalid,
            'source_statuses':sources,'contract_hash':fingerprint(contract),'limitation':LIMITATION}


def prepare(tasks, parent, request):
    """Compile current independently reviewed case; return fresh task input + local lineage.
    Caller must explicitly authorize sharing again. No prior draft or evidence text is reused.
    """
    if not isinstance(request,dict) or set(request)!={'parent_id','case','question','reason','share_remote'}:
        raise ValueError('须提供上游任务、完整联合审核案件、当前问题、修订原因和远程授权。')
    if request['parent_id'] != parent['id'] or parent['options'].get('reasoning_mode') != 'formal':
        raise ValueError('上游任务必须为指定的形式化任务。')
    if parent['stage'] != 3 or not (parent.get('audit') or {}).get('formal_proof'):
        raise ValueError('上游任务须已完成程序审查；未完成的任务不能作为修订基线。')
    reason=text(request['reason'],'修订原因',1500)
    question=text(request['question'],'当前问题',12000)
    if type(request['share_remote']) is not bool:
        raise ValueError('须重新指定远程共享授权。')
    if not isinstance(request['case'],dict) or request['case'].get('sections') != sections_for(parent['kind'],parent['options']):
        raise ValueError('修订须复核与上游一致的完整任务章节。')
    compiled=compile_case(tasks.knowledge,request['case'])
    old=parent['options']['formal_contract']; new=compiled['formal_contract']
    # Compare against the historical audit, not a recomputation masquerading as the old conclusion.
    previous=parent['audit']['formal_proof']['expected']
    ids=compiled['source_ids']
    with tasks.store.session() as db:
        db.execute('BEGIN')
        scope=tasks.research.source_scope(parent['project_id'],ids,db) if parent['project_id'] else ids
        report=evaluate(new,tasks.knowledge,compiled['on_date'],scope,db)
        if any(r['source_status']!='matched' for r in report['rules']):
            raise ValueError('修订法源未获当前项目授权或已失效。')
        parent_now=snapshot(tasks,parent,db)
    current=_statuses(report)
    def delta(a,b):
        return {k:{'before':a.get(k),'after':b.get(k)} for k in sorted(set(a)|set(b)) if a.get(k)!=b.get(k)}
    # Rule id equality alone is not semantic equivalence; expose full encoding fingerprints.
    old_rules={r['id']:fingerprint(r) for r in old['rules']}; new_rules={r['id']:fingerprint(r) for r in new['rules']}
    lineage={'parent_id':parent['id'],'parent_draft_hash':parent['audit']['draft_hash'],
             'parent_contract_hash':fingerprint(old),'parent_audit_hash':fingerprint(parent['audit']),
             'case_review_hash':compiled['case_review_hash'],'new_contract_hash':fingerprint(new),
             'reason':reason,'dates':{'before':parent['on_date'],'after':compiled['on_date']},
             'fact_changes':delta(old['facts'],new['facts']),'rule_changes':delta(old_rules,new_rules),
             'priority_changes':delta({encode([p['higher'],p['lower']]):fingerprint(p) for p in old.get('priorities',[])},
                                      {encode([p['higher'],p['lower']]):fingerprint(p) for p in new.get('priorities',[])}),
             'effect_changes':delta(previous,current),'parent_current_status':parent_now['state'],
             'obligation_changes':delta(old['obligations'],new['obligations']),
             'comparison_basis':'同名命题/规则标识的结构比较，不认定语义等价','limitation':LIMITATION}
    values={'question':question,'kind':'reason','method':parent['options']['method'],'backend':'model',
            'reasoning_mode':'formal','retrieval':'fulltext','share_remote':request['share_remote'],
            'source_ids':ids,'on_date':compiled['on_date'],'formal_contract':new,'project_id':parent['project_id']}
    return values,lineage


def create_revision(tasks, request):
    if not isinstance(request,dict): raise ValueError('修订请求须为对象。')
    parent=tasks.get(text(request.get('parent_id'),'上游任务ID',80))
    values,lineage=prepare(tasks,parent,request)
    key=tasks.create(values,_revision=lineage)
    return {'id':key,'revision':lineage,'state':'queued'}
