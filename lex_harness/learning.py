"""Opt-in local error memory: reviewed, fixed strategy hints, not self-modifying law.
Only deterministic structural errors that survive re-audit are eligible. A proposal
is not an approval. No previous task content or identifiers are sent to models.
"""
from collections import Counter
import json
from uuid import uuid4

from .quality import verify
from .revision import fingerprint
from .store import encode, now
from .validation import choice, obj, sequence, text
from .workflows import sections_for

# Fixed catalogue, deliberately not editable by a model or supplied policy text.
HINTS = {
    'quote_mismatch': '逐字核对引文与当前检索原文；不使用记忆中的近似引文。',
    'metadata_mismatch': '将法源标识、版本与定位作为同一记录核对。',
    'article_unverified': '逐项核对论点中的条号与当前授权法源。',
    'named_article_unverified': '同时核对法名及条号，避免将不同法律的同号条文混用。',
    'case_identifier_unverified': '只引用当前资料中能核对案号的案例；不足则明确待查。',
    'ineffective_version': '先核对适用日期、生效及失效区间，再讨论规范适用。',
    'invalid_comparison_date': '将历史比较与当前适用法分开，不用历史比较日期替代适用日期。',
    'unsupported_claim': '逐项查找与论点类型相符的支撑资料；证据不足时保留待查，不删除争点。',
    'missing_premises': '列明推断的前提，并连接到可审查论点。',
    'broken_premise': '核对前提引用实际存在且不是自引用。',
    'cyclic_evidence': '展开前提依赖，避免循环论证。',
    'missing_counterargument': '保留每个可争论论点的独立反方与回应。',
    'counterargument_repetition': '区分反方立场、原主张与回应，不机械重复。',
    'section_empty': '逐项覆盖任务规定的章节；未知事项应明确标注。',
    'wrong_source_type': '核对法源、案例、学说与事实材料的类型，避免互相替代。',
}
LIMITATION = '历史结构错误仅用于预防提示；不是法律规则、正确率或经过验证的模型能力增益。'
PREFIX = 'learning_policy:'
MAX_TASKS = 10
MAX_HINTS = 5


def _scope(value):
    if value is None or not value:
        raise ValueError('经验策略须限定明确且非空的来源范围。')
    return sorted(set(value))


def _get(db, key):
    key = text(key, '策略 ID', 80)
    row = db.execute('SELECT value FROM preferences WHERE name=?', (PREFIX+key,)).fetchone()
    if not row:
        raise LookupError('经验策略不存在。')
    return json.loads(row[0])


def _row_fingerprint(row):
    # Only local provenance; not a model prompt or an anonymization guarantee.
    return fingerprint([row['id'], row['stage'], row['draft'], row['audit'],
        (row['context'] or {}).get('reasoning_search'), row['options'], row['on_date'], row['project_id']])


def _collect(tasks, ids, db):
    rows = [tasks._row(db, key) for key in ids]
    first = rows[0]
    scope = _scope(tasks._source_scope(first, db))
    method = first['options'].get('method')
    project = first['project_id']
    counts = Counter(); records = []
    for row in rows:
        if (row['kind'] != 'reason' or row['stage'] != 3 or row['options'].get('dsh_scope') is not None
                or row['options'].get('source_ids') is None
                or row['options'].get('method') != method or row['project_id'] != project
                or _scope(tasks._source_scope(row, db)) != scope or not row['audit'] or not row['draft']):
            raise ValueError('经验样本须为同项目、同方法、同明确来源范围且已审查的本地法律推理任务。')
        # Historical failed candidates are useful even if the final answer was repaired.
        entries = [(row['draft'], row['audit'], (row['context'] or {}).get('evidence', []))]
        entries += [(e['draft'], e['audit'], e.get('evidence', [])) for e in
            (row['context'] or {}).get('reasoning_search', {}).get('attempts', [])
            if e.get('status') == 'audited' and e.get('draft') and e.get('audit')]
        codes = set(); stale = 0
        for draft, old, evidence in entries:
            if any(e['source_id'] not in scope for e in evidence):
                stale += 1; continue
            current, _ = verify(tasks.knowledge, draft, row['on_date'], sections_for(row['kind'], row['options']),
                                db, row['kind'], scope=scope)
            # Exclude historical findings whose current deterministic audit differs.
            historical = {i['code'] for i in old['issues']} & HINTS.keys()
            actual = {i['code'] for i in current['issues']} & HINTS.keys()
            if (old.get('draft_hash') != current['draft_hash'] or historical != actual
                    or old.get('citations') != current['citations']):
                stale += 1; continue
            codes.update(actual)
        counts.update(codes)  # one vote per task, not one per repeated claim or sample
        records.append({'task_id':row['id'], 'snapshot':_row_fingerprint(row), 'codes':sorted(codes),
                        'stale_entries':stale})
    # Repeated task-level observations are not independent statistical samples.
    return {'version':1, 'project_id':project, 'method':method, 'source_ids':scope,
            'corpus_revision':tasks.knowledge.revision(db), 'records':records,
            'counts':dict(sorted(counts.items())),
            'eligible':sorted(k for k,v in counts.items() if v >= 2),
            'catalog_hash':fingerprint(HINTS),
            'eligible_hints':{k:HINTS[k] for k,v in sorted(counts.items()) if v >= 2},
            'limitation':LIMITATION}


def propose(tasks, raw, db=None):
    raw = obj(raw, '经验样本')
    if set(raw) != {'task_ids'}:
        raise ValueError('仅接受显式历史任务 ID 列表。')
    ids = [text(k, '任务 ID', 80) for k in sequence(raw['task_ids'], '任务 ID', MAX_TASKS)]
    if len(ids) < 2 or len(ids) != len(set(ids)):
        raise ValueError('须提供 2 至 10 个不同的历史任务。')
    if db is None:
        with tasks.store.session() as conn:
            conn.execute('BEGIN')
            return propose(tasks, raw, conn)
    proposal = _collect(tasks, sorted(ids), db)
    return dict(proposal, proposal_hash=fingerprint(proposal))


def approve(tasks, raw):
    raw = obj(raw, '经验策略审核')
    if set(raw) != {'task_ids','proposal_hash','codes','reviewer','note'}:
        raise ValueError('须明确样本、提案指纹、选择的错误类别及复核意见。')
    reviewer = text(raw['reviewer'], '复核人', 150)
    note = text(raw['note'], '复核说明', 1500)
    codes = [choice(k, HINTS, '错误类别') for k in sequence(raw['codes'], '错误类别', MAX_HINTS)]
    if not codes or len(set(codes)) != len(codes):
        raise ValueError('须选择不重复的错误类别。')
    with tasks.store.session(write=True) as db:
        p = propose(tasks, {'task_ids':raw['task_ids']}, db)
        if p['proposal_hash'] != raw['proposal_hash'] or set(codes)-set(p['eligible']):
            raise ValueError('提案已变化或错误类别尚无重复核验证据。')
        policy = {'id':uuid4().hex, 'proposal':p, 'codes':sorted(codes), 'reviewer':reviewer,
                  'note':note, 'approved_at':now(), 'revoked':False}
        db.execute('INSERT INTO preferences VALUES (?,?)', (PREFIX+policy['id'], encode(policy)))
    return policy


def revoke(tasks, key):
    with tasks.store.session(write=True) as db:
        p = _get(db, key)
        if not p['revoked']:
            p.update(revoked=True, revoked_at=now())
            db.execute('UPDATE preferences SET value=? WHERE name=?', (encode(p), PREFIX+p['id']))
    return p


def resolve(tasks, row, key, db=None):
    """Bind policy to exact local task scope, check freshness; return only static hints."""
    if db is None:
        with tasks.store.session() as conn:
            conn.execute('BEGIN')
            return resolve(tasks,row,key,conn)
    p = _get(db, key); proposal = p['proposal']; options = row['options']
    if (p['revoked'] or row['kind'] != 'reason' or options.get('dsh_scope') is not None
            or options.get('source_ids') is None
            or options.get('reasoning_mode') not in {'search','graph','formal'}
            or row['project_id'] != proposal['project_id'] or options.get('method') != proposal['method']
            or _scope(tasks._source_scope(row,db)) != proposal['source_ids']):
        raise ValueError('经验策略已撤回或不适用于当前任务范围。')
    # Re-evaluate historical samples to detect changes in source metadata, audit and authorization.
    current = propose(tasks, {'task_ids':[r['task_id'] for r in proposal['records']]}, db)
    if current != proposal:
        raise ValueError('历史经验或资料快照已变化，须重新提案复核。')
    if not p['codes'] or set(p['codes'])-set(proposal['eligible']):
        raise ValueError('经验策略记录无效。')
    return {'id':p['id'], 'hash':fingerprint(p), 'hints':[HINTS[k] for k in p['codes']]}
