"""Validate complete paired blind reviews and summarize quality/cost, without causal overclaim."""
import argparse
import json
from pathlib import Path
from statistics import mean
from collections import defaultdict
from evaluation.experiment_v2 import ARMS, ADAPTIVE_ARMS

RUBRIC={'legal_correctness':40,'issue_coverage':25,'subsumption':25,'uncertainty_calibration':10}


def read(path):return json.loads(path.read_text(encoding='utf-8'))


def score_review(packet, review, arms=ARMS):
    if not isinstance(review.get('reviewer'),str) or not review['reviewer'].strip():raise ValueError('missing reviewer')
    if not isinstance(review.get('independence_statement'),str) or not review['independence_statement'].strip():raise ValueError('missing independence statement')
    if packet.get('rubric')!=RUBRIC:raise ValueError('unexpected rubric')
    expected={c['label']:c for c in packet['candidates']}
    if len(expected)!=len(arms) or not isinstance(review.get('scores'),dict) or set(review['scores'])!=set(expected):raise ValueError('missing or extra candidates')
    scores={}
    for label,entry in review['scores'].items():
        points=entry.get('points'); rationale=entry.get('rationale')
        if not isinstance(points,dict) or set(points)!=set(RUBRIC) or any(type(points[k]) is not int or not 0<=points[k]<=v for k,v in RUBRIC.items()):raise ValueError('invalid points')
        if not isinstance(rationale,str) or not rationale.strip():raise ValueError('rationale required')
        if type(entry.get('critical_error')) is not bool:raise ValueError('critical_error boolean required')
        if not expected[label]['draft'] and (sum(points.values())!=0 or not entry['critical_error']):raise ValueError('missing draft must be scored as failure')
        scores[label]=dict(total=sum(points.values()),critical_error=entry['critical_error'])
    return scores


def aggregate(root, review_name='review.json'):
    manifest=read(root/'manifest.json')
    if manifest.get('protocol')!='v2':raise ValueError('requires v2 manifest')
    ceilings=manifest.get('arm_call_ceilings')
    arms=ARMS if ceilings is None or set(ceilings)==set(ARMS) else ADAPTIVE_ARMS if set(ceilings)==set(ADAPTIVE_ARMS) else None
    if arms is None or (ceilings is not None and ceilings!={arm:2 if arm=='linear' else 6 for arm in arms}):raise ValueError('invalid arm ceilings')
    trials=[(row['case'],row['repeat']) for row in manifest['planned_trials']]
    if len(trials)!=len(set(trials)) or not trials:raise ValueError('invalid planned trials')
    records=[]; missing=[]
    for case,rep in trials:
        folder=root/f'{case}-{rep:02d}'
        paths=[folder/x for x in ('blind-review.json','unblind-private.json',review_name)]
        if not all(p.is_file() for p in paths):missing.append(folder.name);continue
        packet,private,review=map(read,paths)
        result=score_review(packet,review,arms)
        mapping=private['mapping']
        if set(mapping)!=set(result) or set(mapping.values())!=set(arms) or len(mapping)!=len(arms):raise ValueError('invalid blind mapping')
        metrics=private['metrics']
        if set(metrics)!=set(arms):raise ValueError('invalid arm metrics')
        records.append(dict(case=case,repeat=rep,reviewer=review['reviewer'],arms={arm:dict(result[label],measurement=metrics[arm]) for label,arm in mapping.items()}))
    if not records:return {'complete':False,'missing_trials':missing,'completed_trials':0,'planned_trials':len(trials),'summary':None}
    # Average repeats WITHIN case, then average cases, so more repetitions do not overweight a case.
    groups=defaultdict(list)
    for row in records:groups[row['case']].append(row['arms'])
    summary={}
    for arm in arms:
        q=[mean(a[arm]['total'] for a in rows) for rows in groups.values()]
        e=[mean(a[arm]['critical_error'] for a in rows) for rows in groups.values()]
        all_m=[r['arms'][arm]['measurement'] for r in records]
        usages=[m.get('reported_usage') for m in all_m]
        tokens=None if any(u is None for u in usages) else mean(mean(a[arm]['measurement']['reported_usage']['total_tokens'] for a in rows) for rows in groups.values())
        summary[arm]={'case_balanced_mean_quality':mean(q),'case_balanced_critical_error_rate':mean(e),'case_balanced_mean_reported_tokens':tokens,
                      'case_balanced_mean_calls':mean(mean(a[arm]['measurement']['model_calls_started'] for a in rows) for rows in groups.values())}
    comparisons={}
    pairs=[('graph',baseline) for baseline in ('linear','best_of_3_linear','search')]
    if 'adaptive_graph' in arms:pairs.append(('adaptive_graph','graph'))
    for candidate,baseline in pairs:
        per_case={case:mean(a[candidate]['total']-a[baseline]['total'] for a in rows) for case,rows in groups.items()}
        comparisons[f'{candidate}_vs_{baseline}']={'case_balanced_mean_paired_difference':mean(per_case.values()),'per_case_difference':per_case,
                                              'cases_improved':sum(v>0 for v in per_case.values()),'cases_tied':sum(v==0 for v in per_case.values()),'cases_worsened':sum(v<0 for v in per_case.values())}
    return {'complete':not missing,'missing_trials':missing,'completed_trials':len(records),'planned_trials':len(trials),'case_count':len(groups),'summary':summary,'paired_comparisons':comparisons,
            'limitation':'描述性、按题目等权的配对结果；缺失试验时不可作为最终验收。未证明评审独立性、题集代表性、等计算预算或统计显著性。'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--output',type=Path);args=p.parse_args()
    result=aggregate(args.root);encoded=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if args.output:
        with args.output.open('x',encoding='utf-8') as stream:stream.write(encoded)
    print(encoded,end='')
    if not result['complete']:raise SystemExit(1)
if __name__=='__main__':main()
