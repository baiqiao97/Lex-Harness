"""External candidate intake and hash-bound double blind review. No model calls here.

Hashes bind local snapshots, not reviewer identity or provenance. Near duplicates are
heuristic flags, not proof that a dataset or model is uncontaminated.
"""
import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from evaluation.experiment_v3 import BASE, CORPUS, ARMS, RUBRIC, read, sha, validate_cases, freeze, load_frozen
from evaluation.analyze_blind import score_review
from evaluation.analyze_v3 import analyze
from evaluation.case_scope import case_date, source_names
from evaluation.compare_reasoning import dump
from lex_harness.model import configuration

DEV_FILES = ('cases.json','model-cases.json','development-cases-v3.json','complex-cases-v4.json','retrieval-probes-v2.json')
THRESHOLD = .72


def text_required(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('missing '+field)
    return value.strip()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def normalize_text(value):
    return ''.join(c for c in unicodedata.normalize('NFKC',value).casefold() if c.isalnum())


def normalized(question):
    # Strip the shared experimental footer, not legal facts or numbers.
    question=question.split('\n本题为冻结快照研究：',1)[0]
    return normalize_text(question)


def shingles(s):
    return {s[i:i+3] for i in range(max(0,len(s)-2))} or {s}


def similarity(a,b):
    a,b=shingles(a),shingles(b)
    return len(a&b)/len(a|b)


def dev_cases():
    return [(name,c) for name in DEV_FILES for c in read(BASE/'evaluation'/name)]


def validate_key(cases,key):
    if set(key)!={'scope','cases'}: raise ValueError('unexpected private key fields')
    text_required(key['scope'],'key scope')
    rows=key['cases']; index={r['id']:r for r in rows}
    if len(index)!=len(rows) or set(index)!={c['id'] for c in cases}:raise ValueError('private key coverage mismatch')
    corpus={s['metadata']['identifier']:{p['locator'] for p in s['passages']} for s in read(CORPUS)}
    pairs=defaultdict(list)
    for case in cases:
        r=index[case['id']]
        if set(r)-{'id','required','points','critical_errors','pair','pair_criterion'}:raise ValueError('unexpected key fields')
        for field in ('points','critical_errors'):
            if not isinstance(r.get(field),list) or not r[field]:raise ValueError('missing '+field)
            for v in r[field]:text_required(v,field)
        required=r.get('required')
        if not isinstance(required,list) or not required or any(not isinstance(x,list) or len(x)!=2 or x[0] not in source_names(case) or x[1] not in corpus[x[0]] for x in required):raise ValueError('unknown required source or passage')
        if len(set(map(tuple,required)))!=len(required):raise ValueError('duplicate required passage')
        if 'pair' in r:
            p=text_required(r['pair'],'pair');text_required(r.get('pair_criterion'),'pair criterion');pairs[p].append(case['id'])
        elif 'pair_criterion' in r:raise ValueError('pair criterion without pair')
    if any(len(v)!=2 for v in pairs.values()):raise ValueError('pairs must contain exactly two cases')
    if any(index[v[0]]['pair_criterion']==index[v[1]]['pair_criterion'] for v in pairs.values()):raise ValueError('pair criteria must distinguish the changed condition')
    return dict(pairs)


def intake(cases,key,attestation):
    validate_cases(cases)
    if len(cases)>500:raise ValueError('intake limited to 500 cases')
    if set(attestation)!={'submitter','independence_statement','origin_statement','no_training_use_statement'}:raise ValueError('invalid attestation fields')
    for k,v in attestation.items():text_required(v,k)
    pairs=validate_key(cases,key); membership={c:p for p,ids in pairs.items() for c in ids}
    dev=dev_cases(); flags=[]; seen=[]; key_rows={r['id']:r for r in key['cases']}
    for c in cases:
        q=normalized(c['question'])
        if len(q)<10:raise ValueError('question too short for intake')
        public=normalize_text(c['question']+' '+c['query'])
        row=key_rows[c['id']]
        # Long verbatim scoring points are suspicious in the model-visible input.
        # Never copy their content into the public intake report.
        for i,point in enumerate(row['points']+row['critical_errors']+([row['pair_criterion']] if 'pair_criterion' in row else [])):
            norm=normalize_text(point)
            if len(norm)>=16 and norm in public:
                flags.append(dict(case=c['id'],source='private_key_verbatim_overlap',point_index=i,blocking=True))
        for filename,other in dev:
            oq=normalized(other['question']); sim=similarity(q,oq)
            if c['id']==other['id'] or q==oq or sim>=THRESHOLD:
                flags.append(dict(case=c['id'],other=other['id'],source=filename,similarity=round(sim,4),blocking=True))
        for other,oq in seen:
            sim=similarity(q,oq)
            if q==oq or sim>=THRESHOLD:
                declared=membership.get(c['id']) is not None and membership.get(c['id'])==membership.get(other['id'])
                flags.append(dict(case=c['id'],other=other['id'],source='external_batch',similarity=round(sim,4),blocking=q==oq or not declared))
        seen.append((c,q))
    return dict(protocol='external-intake-v1',case_sha256=fingerprint(cases),private_key_sha256=fingerprint(key),attestation=attestation,
        development_sha256={name:sha(BASE/'evaluation'/name) for name in DEV_FILES},corpus_sha256=sha(CORPUS),pairs=pairs,
        threshold=THRESHOLD,flags=flags,eligible=not any(f['blocking'] for f in flags),
        limitation='仅筛查五份已知本地题集、精确与字符三元组近似重复及长评分要点的逐字重合；不能证明独立身份、无语义改写或模型预训练泄漏。')


def freeze_external(root,settings,cases,key,attestation,**kwargs):
    record=intake(cases,key,attestation)
    if not record['eligible']:raise ValueError('external intake blocked by overlap; inspect intake report')
    # Only the public case data and private key fingerprint enter the experiment manifest.
    return freeze(root,settings,cases,case_set_kind='external_candidate',external_intake=record,**kwargs)


def bound_review(packet,review,packet_sha,key_sha,paired):
    if review.get('packet_sha256')!=packet_sha or review.get('private_key_sha256')!=key_sha:raise ValueError('review snapshot mismatch')
    candidates=packet.get('candidates')
    if not isinstance(candidates,list) or len(candidates)!=len(ARMS) or len({c['label'] for c in candidates})!=len(ARMS):raise ValueError('invalid candidate labels')
    score_review(packet,review,ARMS)
    for label,entry in review['scores'].items():
        if paired and type(entry.get('pair_pass')) is not bool:raise ValueError('missing pair criterion judgment')
        if paired and not next(x['draft'] for x in packet['candidates'] if x['label']==label) and entry['pair_pass']:raise ValueError('missing answer cannot pass pair criterion')
        if not paired and 'pair_pass' in entry:raise ValueError('unexpected pair judgment')
    return review


def judgment(entry,paired):
    return (entry['points'],entry['critical_error'],entry.get('pair_pass') if paired else None)


def resolve_review(folder,packet,key_sha,paired):
    paths=[folder/'review-a.json',folder/'review-b.json'];packet_sha=sha(folder/'blind-review.json')
    if not all(p.is_file() for p in paths):return None
    a,b=[bound_review(packet,read(p),packet_sha,key_sha,paired) for p in paths]
    if not normalize_text(a['reviewer']) or not normalize_text(b['reviewer']) or normalize_text(a['reviewer'])==normalize_text(b['reviewer']):raise ValueError('distinct reviewers required')
    disagreements={label for label in a['scores'] if judgment(a['scores'][label],paired)!=judgment(b['scores'][label],paired)}
    result=dict(a['scores']); adjudicator=None
    if disagreements:
        p=folder/'adjudication.json'
        if not p.is_file():return None
        adj=read(p)
        if adj.get('packet_sha256')!=packet_sha or adj.get('private_key_sha256')!=key_sha or adj.get('review_sha256')!=[sha(x) for x in paths]:raise ValueError('adjudication snapshot mismatch')
        adjudicator=text_required(adj.get('reviewer'),'adjudicator')
        if not normalize_text(adjudicator) or normalize_text(adjudicator) in {normalize_text(a['reviewer']),normalize_text(b['reviewer'])}:raise ValueError('distinct adjudicator required')
        text_required(adj.get('independence_statement'),'adjudicator independence')
        if set(adj.get('scores',{}))!=disagreements:raise ValueError('adjudication must cover exactly disagreements')
        result.update(adj['scores'])
        bound_review(packet,dict(a,scores=result),packet_sha,key_sha,paired)
    return dict(reviewer='resolved double review',independence_statement='review identities self-reported; see source records',scores=result,
        review_stats=dict(disagreements=len(disagreements),candidates=len(result),critical_disagreements=sum(a['scores'][x]['critical_error']!=b['scores'][x]['critical_error'] for x in result),adjudicated=adjudicator is not None))


def analyze_external(root,key):
    m=load_frozen(root);record=m.get('external_intake')
    if m['case_set_kind']!='external_candidate' or not record:raise ValueError('requires screened external candidate manifest')
    if intake(m['cases'],key,record['attestation'])!=record or not record['eligible']:raise ValueError('intake or key snapshot changed')
    pairs=record['pairs'];membership={c:p for p,ids in pairs.items() for c in ids}; rows={}; review_stats=[]
    def resolver(folder,packet):
        case,rep=folder.name.rsplit('-',1)
        review=resolve_review(folder,packet,record['private_key_sha256'],case in membership)
        if review:
            review_stats.append(review['review_stats'])
            if case in membership:rows[(case,int(rep))]=review['scores']
        return review
    result=analyze(root,review_loader=resolver,clusters={c['id']:('pair:'+membership[c['id']] if c['id'] in membership else 'case:'+c['id']) for c in m['cases']})
    pair_results={}; missing=[]
    trials={(t['case'],t['repeat']):t['mapping'] for t in m['planned_trials']}
    for name,ids in pairs.items():
        reps=[]
        for rep in range(1,m['repeats']+1):
            if any((c,rep) not in rows for c in ids):missing.append([name,rep]);continue
            def passed(c,arm):
                label=next(l for l,a in trials[(c,rep)].items() if a==arm)
                score=rows[(c,rep)][label]
                return score['pair_pass'] and not score['critical_error']
            reps.append({arm:all(passed(c,arm) for c in ids) for arm in ARMS})
        if len(reps)==m['repeats']:pair_results[name]={arm:mean(r[arm] for r in reps) for arm in ARMS}
    result.update(pair_joint_pass_by_pair=pair_results,missing_pair_repeats=missing,
        pair_joint_pass={arm:mean(r[arm] for r in pair_results.values()) if pair_results else None for arm in ARMS},
        review_summary={k:sum(r[k] for r in review_stats) for k in ('disagreements','candidates','critical_disagreements','adjudicated')},
        external_status='screened candidate only; reviewer identity, legal key and training contamination not independently verified by software')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='action',required=True)
    for name in ('intake','freeze'):
        q=s.add_parser(name);q.add_argument('--cases',type=Path,required=True);q.add_argument('--key',type=Path,required=True);q.add_argument('--attestation',type=Path,required=True)
        if name=='intake':q.add_argument('--output',type=Path,required=True)
        else:
            q.add_argument('root',type=Path);q.add_argument('--endpoint',required=True);q.add_argument('--model',required=True);q.add_argument('--model-description',required=True);q.add_argument('--repeats',type=int,default=1)
    q=s.add_parser('analyze');q.add_argument('root',type=Path);q.add_argument('--key',type=Path,required=True);q.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.action=='intake':
        r=intake(read(a.cases),read(a.key),read(a.attestation));dump(a.output,r);raise SystemExit(0 if r['eligible'] else 1)
    if a.action=='freeze':
        cfg=configuration(dict(endpoint=a.endpoint,name=a.model,json_schema=True));freeze_external(a.root,cfg,read(a.cases),read(a.key),read(a.attestation),repeats=a.repeats,model_description=a.model_description);print('Frozen; no model called.')
    else:
        r=analyze_external(a.root,read(a.key));dump(a.output,r);raise SystemExit(0 if r['complete'] else 1)
if __name__=='__main__':main()
