"""Task-bound proof obligations over caller-supplied rule encodings and hypotheses.
Never attest model-generated facts/rules. This is a structured-status gate, not a
semantic validator of free text, legal authority, or completeness of the rule set.
"""
from .formal import evaluate_graph, check_source
from .validation import digest, text
from .store import encode

STATUSES = ('supported_under_inputs', 'opposed_under_inputs', 'undetermined', 'disputed')
LIMITATION = '仅核查外部指定的规则与假设事实下的结构化结论；法条匹配不证明规则编码正确，不能验证自由文本与结构化结论的语义一致性或规则完备性。'


def evaluate(contract, knowledge, date, scope, db=None):
    if db is None:
        with knowledge.store.session() as connection:
            return evaluate(contract,knowledge,date,scope,connection)
    return evaluate_graph(contract['rules'], contract['facts'], on_date=date,
        source_check=lambda s,d: check_source(knowledge,s,d,scope=scope,db=db), sensitivity_limit=16, priorities=contract.get('priorities'))


def validate_contract(raw, sections, knowledge, date, scope):
    if not isinstance(raw,dict) or not {'rules','facts','obligations','encoding_review_note'} <= set(raw) <= {'rules','facts','obligations','encoding_review_note','priorities'}:
        raise ValueError('须提供外部规则、假设事实、证明义务及编码复核说明。')
    if 'priorities' in raw and not isinstance(raw['priorities'],list): raise ValueError('优先关系须为明确列表。')
    text(raw['encoding_review_note'],'编码复核说明',1500)
    if len(encode(raw))>65000: raise ValueError('证明义务包过大。')
    report=evaluate(raw,knowledge,date,scope)
    obligations=raw['obligations']
    if not isinstance(obligations,dict) or not 1<=len(obligations)<=8 or set(obligations)!=set(report['effects']):
        raise ValueError('必须为每个规则效果指定唯一的证明义务（最多八项）。')
    for effect, section in obligations.items():
        text(effect,'证明义务标识',100)
        if not isinstance(section,str) or section not in sections: raise ValueError('证明义务章节无效。')
    if len({r['source']['passage_id'] for r in raw['rules'] if isinstance(r['source'].get('passage_id'),str)})>4:
        raise ValueError('当前实验最多四份规则片段。')
    if any(r['source_status']!='matched' for r in report['rules']):
        raise ValueError('证明义务的绑定法源缺失、失效、未经核对或不在授权范围内。')
    # JSON round-trip detaches the immutable task snapshot from the caller's mutable object.
    import json
    return json.loads(encode(raw))


def assert_sources(contract, knowledge, date, scope):
    report=evaluate(contract,knowledge,date,scope)
    if any(r['source_status']!='matched' for r in report['rules']):
        raise ValueError('证明义务绑定法源已变化或撤销授权；停止模型调用。')


def prompt_contract(contract):
    # No raw original excerpts or private notes through this channel. Rule passages are
    # delivered via the existing authorized evidence mechanism.
    return {'facts_are_hypotheses':True,'facts':contract['facts'],'obligations':contract['obligations'],
            'rules':[dict({k:r[k] for k in ('id','effect','polarity','all','any','exceptions')},
                     locator=r['source']['locator'], identifier=r['source']['identifier']) for r in contract['rules']],
            **({'reviewed_priorities':[{k:p[k] for k in ('higher','lower')} for p in contract['priorities']]} if 'priorities' in contract else {})}


def extend_audit(audit, draft, contract, knowledge, date, scope, db=None):
    report=evaluate(contract,knowledge,date,scope,db)
    issues=audit['issues']; claims={c['id']:c for c in draft['claims']}
    bindings=draft.get('proof_assertions',[]); by_effect={}; seen_claims=set()
    def issue(code,detail,claim_id=None):
        issues.append(dict(code=code,detail=detail,claim_id=claim_id))
    for a in bindings:
        effect=a['effect']; cid=a['claim_id']
        if effect not in contract['obligations']:
            issue('proof_unknown_obligation','结构化结论不属于预设证明义务。',cid); continue
        if effect in by_effect:
            issue('proof_duplicate_obligation','证明义务被重复绑定。',cid); continue
        by_effect[effect]=a
        claim=claims.get(cid)
        if not claim or claim['section']!=contract['obligations'][effect] or claim['kind'] not in {'inference','interpretation'}:
            issue('proof_invalid_binding','结构化结论须绑定指定章节中的推断或解释论点。',cid); continue
        if cid in seen_claims: issue('proof_reused_claim','不同证明义务须绑定不同论点。',cid)
        seen_claims.add(cid)
        # Matched citations in the entire explicit premise closure, not just any cited passage.
        closure={cid}; pending=[cid]
        while pending:
            for parent in claims[pending.pop()]['premises']:
                if parent in claims and parent not in closure: closure.add(parent);pending.append(parent)
        cited={c['citation']['passage_id'] for c in audit['citations'] if c['claim_id'] in closure and c['status']=='matched'
               and c['citation']['relation']=='support' and c['citation'].get('as_of') is None
               and c['citation'] in claims[c['claim_id']]['citations']}
        needed={r['source']['passage_id'] for r in contract['rules'] if r['effect']==effect}
        if not needed<=cited: issue('proof_missing_rule_basis','论点及显式前提缺少绑定规则的匹配原文依据。',cid)
        expected=report['effects'][effect]['status']
        if a['status']!=expected: issue('proof_status_mismatch','结构化结论与程序推导不一致。',cid)
    for effect, binding in by_effect.items():
        # The proof graph must also exist in the draft's explicit premise graph.
        cid=binding['claim_id']
        if cid not in claims: continue
        closure=set(); pending=list(claims[cid]['premises'])
        while pending:
            parent=pending.pop()
            if parent in claims and parent not in closure:
                closure.add(parent);pending.extend(claims[parent]['premises'])
        for upstream in report['dependencies'][effect]:
            if upstream not in by_effect or by_effect[upstream]['claim_id'] not in closure:
                issue('proof_missing_dependency','缺少上游证明义务的显式前提连接：'+upstream,cid)
    for effect in contract['obligations']:
        if effect not in by_effect: issue('proof_missing_obligation','缺少预设证明义务：'+effect)
    if any(r['source_status']!='matched' for r in report['rules']):
        issue('proof_source_invalid','证明义务的法源已变化、失效或超出授权。')
    # Do not emit rule traces from out-of-scope sources. Report is local, but a later repair
    # must never transmit revoked content. Only status/labels are exposed in feedback.
    audit['formal_proof']={'contract_hash':digest(encode(contract)), 'effects':report['effects'],
        'unresolved_facts':report['unresolved_facts'],'counterfactuals':report['counterfactuals'],
        'counterfactual_truncated':report['counterfactual_truncated'],
        'expected':{e:r['status'] for e,r in report['effects'].items()},'bindings':bindings,
        'dependencies':report['dependencies'],
        **({'priority_resolutions':{r['id']:r['priority_resolution'] for r in report['rules']}, 'priority_limitation':report['priority_limitation']} if 'priorities' in contract else {}),
        'source_statuses':{r['id']:r['source_status'] for r in report['rules']},'limitation':LIMITATION}
    audit['issues'].sort(key=lambda x:(x['claim_id'] or '',x['code'],x['detail']))
    audit['status']='unverified' if audit['issues'] else 'awaiting_review'
    return audit
