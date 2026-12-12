"""Local review-only trace from reviewed case inputs to each legal condition.
No model call or automatic certification of semantics or evidentiary weight.
"""
from .fact_proposal import compile_case
from .proof import evaluate
from .revision import fingerprint

LIMITATION = ('仅展开独立复核后的条件化涵摄链；原文匹配及审核记录不证明证据真实性、证明力、规则完备或法律解释正确。'
              '不得将未知要件或未适用规范推断为相反法律效果。')


def report(knowledge, request):
    compiled = compile_case(knowledge, request)
    p = request['fact_request']['rule_proposal']
    fp = request['fact_request']['fact_proposal']
    f = compiled['fact_review']
    contract = compiled['formal_contract']
    docs = {m['id']:m for m in fp['materials']}
    mappings = {m['id']:m for m in fp['mappings']}
    traces = evaluate(contract, knowledge, compiled['on_date'], compiled['source_ids'])
    if any(r['source_status'] != 'matched' for r in traces['rules']):
        raise ValueError('涵摄报告法源已变化。')
    rules = []
    for t in traces['rules']:
        rule = next(r for r in contract['rules'] if r['id']==t['id'])
        groups = {}
        for group in ('all','any','exceptions'):
            rows = []
            for a in p['anchors'][t['id']][group]:
                atom = a['atom']
                item = {'atom':atom,'rule_anchor':a,'state':t[group][atom]}
                if atom in traces['effects']:
                    item.update(origin='derived_effect', upstream_rules=[r['id'] for r in traces['rules'] if r['effect']==atom])
                else:
                    d = f['review']['decisions'][atom]
                    accepted = []
                    for mid in d['accepted']:
                        m = mappings[mid]
                        accepted.append({'mapping_id':mid,'material_id':m['material'],'role':docs[m['material']]['role'],
                                         'direction':m['direction'],'anchor':m['anchor']})
                    item.update(origin='reviewed_hypothesis', accepted=accepted, rejected=d['rejected'],
                                review_note=d['note'], unresolved_reason=fp['unresolved'].get(atom),
                                needs_review=t[group][atom] in ('unknown','disputed'))
                rows.append(item)
            groups[group]=rows
        rules.append({'rule_id':t['id'],'effect':t['effect'],'polarity':t['polarity'],'source':rule['source'],
                      'effect_anchor':p['anchors'][t['id']]['effect'],'conditions':groups,'state':t['state'],
                      'priority_resolution':t.get('priority_resolution')})
    # Rebuild once more to catch source/attestation changes during report generation.
    if compile_case(knowledge, request) != compiled:
        raise ValueError('涵摄报告期间联合审核快照变化。')
    body={'status':'conditional_review_trace','on_date':compiled['on_date'],'case_review_hash':compiled['case_review_hash'],
          'contract_hash':fingerprint(contract),'rules':rules,'effects':traces['effects'],
          'unresolved_facts':traces['unresolved_facts'],'counterfactuals':traces['counterfactuals'],
          'counterfactual_truncated':traces['counterfactual_truncated'],'unresolved_rule_material':p['unresolved'],
          'limitation':LIMITATION}
    return dict(body,report_hash=fingerprint(body))


def review(knowledge, request):
    """Third review may challenge the condition/anchor mapping, not change the contract.
    Reviewer labels and fingerprints are not authentication. All conditions, including
    alternative conditions and exceptions, must be reviewed individually.
    """
    from .rule_proposal import exact_keys, string
    exact_keys(request, ('case','review'), '涵摄复核请求')
    case=request['case'];r=request['review'];snapshot=report(knowledge,case)
    exact_keys(r, ('report_hash','reviewer','conditions'), '涵摄复核')
    if r['report_hash']!=snapshot['report_hash']:
        raise ValueError('涵摄复核未绑定当前报告。')
    reviewer=string(r['reviewer'],'涵摄评审者',100)
    if reviewer in (case['fact_request']['review']['reviewer'],case['rule_review']['review']['reviewer']):
        raise ValueError('须提供不同于事实与规则审核者的评审标识（不能据此认证真实身份）。')
    decisions=r['conditions']
    if not isinstance(decisions,dict) or set(decisions)!={v['rule_id'] for v in snapshot['rules']}:
        raise ValueError('须复核所有规则。')
    findings=[];counts={'aligned':0,'challenged':0,'uncertain':0}
    for rule in snapshot['rules']:
        rid=rule['rule_id'];groups=decisions[rid]
        exact_keys(groups, ('all','any','exceptions'), '涵摄复核条件组')
        for group, rows in rule['conditions'].items():
            ds=groups[group]
            if not isinstance(ds,dict) or set(ds)!={a['atom'] for a in rows}:
                raise ValueError('须逐一复核必要条件、备选条件及例外。')
            for a in rows:
                atom=a['atom'];d=ds[atom]
                exact_keys(d, ('verdict','note'), '涵摄决定')
                verdict=d['verdict']
                if verdict not in counts: raise ValueError('未知涵摄复核决定。')
                note=string(d['note'],'涵摄复核说明',1000)
                counts[verdict]+=1
                if verdict!='aligned':findings.append({'rule_id':rid,'group':group,'atom':atom,'verdict':verdict,'note':note})
    body={'status':'review_findings_present' if findings else 'no_mapping_issue_reported',
          'report_hash':snapshot['report_hash'],'reviewer':reviewer,'decisions':decisions,'counts':counts,
          'findings':findings,'unresolved_facts':snapshot['unresolved_facts'],
          'limitation':LIMITATION+' 评审者标识不认证身份；无疑点不等于法律结论正确，不改变原任务或审核状态。'}
    return dict(body,review_hash=fingerprint(body))
