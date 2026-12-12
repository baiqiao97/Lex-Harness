"""Explicit, human-reviewed rule encodings. Open-world logic, not automatic legal interpretation.
All facts supplied by caller are hypotheses; no model can attest them in this module.
"""
from collections import defaultdict
from .knowledge import LEGAL, date_state
from .validation import digest, day
from .quality import whitespace
from .conflict import LIMITATION as PRIORITY_LIMITATION

VALUES={'true','false','unknown','disputed'}

def negate(x):
    return {'true':'false','false':'true','unknown':'unknown','disputed':'disputed'}[x]

def conjunction(items):
    if 'false' in items: return 'false'
    if 'disputed' in items: return 'disputed'
    if 'unknown' in items: return 'unknown'
    return 'true'

def disjunction(items):
    return negate(conjunction([negate(x) for x in items]))

def require_string(x):
    if not isinstance(x,str) or not x.strip() or len(x)>3500: raise ValueError('invalid string')
    return x

def rule_eval(rules, facts, *, source_check, on_date, priorities=None):
    """Evaluate alternative rules for propositions. No automatic priority, no closed-world assumption.
    Source checker must independently validate exact legal excerpt and applicability date.
    Conflicts remain disputed unless explicit reviewed direct priority edges resolve them.
    """
    day(on_date)
    if not isinstance(rules,list) or not 1<=len(rules)<=100 or not isinstance(facts,dict) or len(facts)>200:
        raise ValueError('invalid rule/fact collection')
    for key,val in facts.items():
        require_string(key)
        if not isinstance(val,str) or val not in VALUES: raise ValueError('invalid fact state')
    ids=set(); traces=[]; by_effect=defaultdict(list)
    for r in rules:
        if not isinstance(r,dict) or set(r)!={'id','effect','polarity','all','any','exceptions','source','encoding_note'}:
            raise ValueError('rule fields must be explicit')
        rid=require_string(r['id']); effect=require_string(r['effect']); require_string(r['encoding_note'])
        if rid in ids or type(r['polarity']) is not bool: raise ValueError('duplicate id or invalid polarity')
        ids.add(rid)
        for k in ('all','any','exceptions'):
            if not isinstance(r[k],list) or len(r[k])>50: raise ValueError('invalid conditions')
            for v in r[k]: require_string(v)
            if len(set(r[k]))!=len(r[k]): raise ValueError('duplicate condition')
        if not r['all'] and not r['any']: raise ValueError('rule has no conditions')
        if (set(r['all']) | set(r['any'])) & set(r['exceptions']): raise ValueError('condition/exception overlap')
        if not isinstance(r['source'],dict): raise ValueError('invalid source')
        checked=source_check(r['source'],on_date)
        av={k:facts.get(k,'unknown') for k in r['all']}; ov={k:facts.get(k,'unknown') for k in r['any']}; ev={k:facts.get(k,'unknown') for k in r['exceptions']}
        state=conjunction([conjunction(list(av.values())), disjunction(list(ov.values())) if ov else 'true', negate(disjunction(list(ev.values())))])
        if checked!='matched': state='unknown'
        trace={'id':rid,'effect':effect,'polarity':r['polarity'],'state':state,'source_status':checked,'all':av,'any':ov,'exceptions':ev,'encoding_note':r['encoding_note']}
        traces.append(trace);by_effect[effect].append(trace)
    if priorities is not None:
        from .conflict import resolve
        outcomes=resolve(traces, priorities)
        for t in traces: t['priority_resolution']=outcomes[t['id']]
    def effective(t):
        return t.get('priority_resolution', {}).get('effective_state', t['state'])
    effects={}
    for effect, ts in by_effect.items():
        pos=disjunction([effective(t) for t in ts if t['polarity']]);neg=disjunction([effective(t) for t in ts if not t['polarity']])
        # Non-applicability of a rule does not prove the opposite legal effect.
        if pos=='true' and neg=='true' or 'disputed' in (pos,neg): result='disputed'
        elif pos=='true' and neg=='false': result='supported_under_inputs'
        elif neg=='true' and pos=='false': result='opposed_under_inputs'
        else: result='undetermined'
        effects[effect]={'status':result,'positive_paths':pos,'negative_paths':neg}
    return {'on_date':on_date,'rules':traces,'effects':effects,'limitation':'仅检验显式规则编码与假设事实；未验证规则编码正确、事实真实或规则集合完备。不得作为完整法律结论。'}


def check_source(knowledge, source, on_date, *, scope=None, db=None):
    if set(source)!={'passage_id','passage_hash','quote','identifier','version','locator'}:
        return 'invalid_source'
    if any(not isinstance(v,str) for v in source.values()): return 'invalid_source'
    p=knowledge.passage(source['passage_id'], db)
    if not p or scope is not None and p['source_id'] not in scope: return 'source_missing'
    if p['replacement_id'] or not p['attestation'] or p['category'] not in LEGAL: return 'source_unreviewed_or_replaced'
    if p['passage_hash']!=source['passage_hash'] or digest(p['text'])!=p['passage_hash']: return 'hash_mismatch'
    if any(p[k]!=source[k] for k in ('identifier','version','locator')): return 'metadata_mismatch'
    if len(whitespace(source['quote']))<8 or whitespace(source['quote']) not in whitespace(p['text']): return 'quote_mismatch'
    if date_state(p,on_date)!='effective': return 'ineffective_version'
    return 'matched'


def evaluate_graph(rules, facts, *, source_check, on_date, sensitivity_limit=0, priorities=None):
    """Acyclic rule dependency graph. Derived effects may feed later rules.
    No closed-world negation, no inferred priority, no model-driven source attestation.
    """
    if type(sensitivity_limit) is not int or not 0<=sensitivity_limit<=32:
        raise ValueError('sensitivity budget must be 0..32')
    # Preflight validation for ALL entries (including those that may never fire).
    rule_eval(rules, facts, source_check=lambda s,d:'not_checked', on_date=on_date)
    if priorities is not None:
        from .conflict import validate_priorities
        validate_priorities(rules, priorities)
    grouped=defaultdict(list)
    for rule in rules: grouped[rule['effect']].append(rule)
    if len(grouped)+len(facts)>200: raise ValueError('fact and derived proposition limit exceeded')
    if set(grouped)&set(facts): raise ValueError('derived proposition cannot be supplied as fact')
    deps={effect:{v for r in rs for k in ('all','any','exceptions') for v in r[k] if v in grouped}
          for effect,rs in grouped.items()}
    order=[]; remaining=set(grouped)
    while remaining:
        ready=sorted(e for e in remaining if deps[e]<=set(order))
        if not ready: raise ValueError('cyclic rule dependency; explicit legal conflict resolution required')
        order.extend(ready);remaining.difference_update(ready)
    # Snapshot source checks once for a run, including sensitivity; no new requests.
    checks={}
    from .store import encode
    for r in rules:
        key=encode(r['source'])
        if key not in checks: checks[key]=source_check(r['source'],on_date)
    def evaluate(values):
        values=dict(values); effects={}; traces=[]
        for effect in order:
            ids={r['id'] for r in grouped[effect]}
            edges=None if priorities is None else [p for p in priorities if p['higher'] in ids]
            result=rule_eval(grouped[effect],values,source_check=lambda s,d:checks[encode(s)],on_date=on_date,priorities=edges)
            status=result['effects'][effect]['status']
            values[effect]={'supported_under_inputs':'true','opposed_under_inputs':'false','undetermined':'unknown','disputed':'disputed'}[status]
            effects.update(result['effects']);traces.extend(result['rules'])
        return effects,traces
    effects,traces=evaluate(facts)
    variables=sorted({v for r in rules for k in ('all','any','exceptions') for v in r[k]}-set(grouped))
    unresolved=[v for v in variables if facts.get(v,'unknown') in {'unknown','disputed'}]
    scenarios=[]
    for v in unresolved:
        if len(scenarios)+2>sensitivity_limit:break
        for value in ('true','false'):
            altered,_=evaluate(dict(facts, **{v:value}))
            scenarios.append({'hypothesis':{v:value},'changed_effects':{k:t['status'] for k,t in altered.items() if t['status']!=effects[k]['status']}})
    return {'on_date':on_date,'effects':effects,'rules':traces,'dependency_order':order,'dependencies':{k:sorted(v) for k,v in deps.items()},
            'unresolved_facts':unresolved,'counterfactuals':scenarios,'counterfactual_limit':sensitivity_limit,
            'counterfactual_truncated':len(scenarios)<2*len(unresolved),
            **({'priorities':priorities,'priority_limitation':PRIORITY_LIMITATION} if priorities is not None else {}),
            'limitation':'条件化规则推导；原文匹配不代表规则编码正确，事实为调用者假设。单因素反事实不能代替完整事实调查或法律解释。'}
