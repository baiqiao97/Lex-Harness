"""Paired case-cluster analysis; primary legal correctness, descriptive bootstrap intervals."""
import argparse
import random
from collections import defaultdict
from statistics import mean
from pathlib import Path
from evaluation.experiment_v3 import ARMS, RUBRIC, load_frozen, read
from evaluation.compare_reasoning import dump
from evaluation.case_scope import case_date, public_scope
from evaluation.analyze_blind import score_review


def interval(values, seed=20261211, n=4000):
    if len(values)<2:return None
    rng=random.Random(seed); reps=sorted(mean(rng.choices(values,k=len(values))) for _ in range(n))
    return [reps[int(.025*(n-1))],reps[int(.975*(n-1))]]


def analyze(root, *, review_loader=None, clusters=None):
    m=load_frozen(root);groups=defaultdict(list);missing=[]
    for trial in m['planned_trials']:
        case,rep=trial['case'],trial['repeat'];folder=root/f'{case}-{rep:02d}'
        paths=[folder/n for n in ('blind-review.json','unblind-private.json')]
        if not all(p.is_file() for p in paths):missing.append(folder.name);continue
        packet,private=map(read,paths)
        review=review_loader(folder,packet) if review_loader else read(folder/'review.json') if (folder/'review.json').is_file() else None
        if review is None:missing.append(folder.name);continue
        scores=score_review(packet,review,ARMS)
        if private['mapping']!=trial['mapping'] or set(private['metrics'])!=set(ARMS):raise ValueError('mapping or metrics mismatch')
        expected_case=next(c for c in m['cases'] if c['id']==case)
        if packet['question']!=expected_case['question'] or packet['date']!=case_date(expected_case) or packet['source']!=public_scope(expected_case):raise ValueError('question mismatch')
        row={}
        for label,arm in private['mapping'].items():
            result=read(folder/f'{arm}.json'); metrics=private['metrics'][arm]
            if metrics!=result['metrics'] or next(c for c in packet['candidates'] if c['label']==label)['draft']!=result['answer']:raise ValueError('candidate or metrics mismatch')
            u=metrics['reported_usage']; tokens=None if u is None else u['total_tokens']
            if tokens is not None and (type(tokens) is not int or tokens<0):raise ValueError('invalid usage')
            row[arm]=dict(**review['scores'][label]['points'],**scores[label],tokens=tokens,calls=metrics['model_calls_started'],seconds=metrics['seconds'])
        groups[case].append(row)
    # Only fully paired, fully repeated cases used; partial cases reported separately.
    partial=[case for case,rows in groups.items() if len(rows)!=m['repeats']]
    groups={case:rows for case,rows in groups.items() if len(rows)==m['repeats']}
    summary={};comparisons={}
    fields=[*RUBRIC,'total','critical_error','tokens','calls','seconds']
    def avg(rows,arm,key):
        v=[r[arm][key] for r in rows];return None if any(x is None for x in v) else mean(v)
    for arm in ARMS:
        vals={k:[avg(rows,arm,k) for rows in groups.values()] for k in fields}
        summary[arm]={k:mean(v) if v and None not in v else None for k,v in vals.items()}
    for candidate,baseline in [('rag','native'),('linear','rag'),('graph','native'),('graph','rag'),('graph','best_of_3_linear'),('adaptive_graph','graph'),('adaptive_graph','rag')]:
        diffs={case:avg(rows,candidate,'legal_correctness')-avg(rows,baseline,'legal_correctness') for case,rows in groups.items()}
        comparisons[f'{candidate}_vs_{baseline}']=dict(primary_paired_mean=mean(diffs.values()) if diffs else None,
            bootstrap_95_case_cluster=interval(list(diffs.values())) if clusters is None else None,case_differences=diffs,
            critical_error_rate_difference=summary[candidate]['critical_error']-summary[baseline]['critical_error'] if diffs else None,
            mean_token_difference=summary[candidate]['tokens']-summary[baseline]['tokens'] if summary[candidate]['tokens'] is not None and summary[baseline]['tokens'] is not None else None)
        if clusters is not None:
            grouped=defaultdict(list)
            for case,d in diffs.items():grouped[clusters[case]].append(d)
            # A cluster with any missing case is not a fully paired observation.
            expected=defaultdict(int)
            for name in clusters.values():expected[name]+=1
            complete_clusters={k:mean(v) for k,v in grouped.items() if len(v)==expected[k]}
            comparisons[f'{candidate}_vs_{baseline}'].update(cluster_balanced_mean=mean(complete_clusters.values()) if complete_clusters else None,bootstrap_95_independent_cluster=interval(list(complete_clusters.values())),cluster_differences=complete_clusters)
    return dict(complete=not missing and not partial,missing_trials=missing,partial_cases=partial,complete_case_count=len(groups),planned_cases=len(m['cases']),summary=summary,comparisons=comparisons,
                limitations='按题聚类、等权描述性 bootstrap 区间；小样本不可靠；不作显著性或因果声明。缺失试验不可正式验收。原生和 RAG 各一次调用，结构化各组最多 2/6 次；未实现等 token 或等时间比较。')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--output',type=Path,required=True);args=p.parse_args();r=analyze(args.root);dump(args.output,r);print('complete:',r['complete']);raise SystemExit(0 if r['complete'] else 1)
if __name__=='__main__':main()
