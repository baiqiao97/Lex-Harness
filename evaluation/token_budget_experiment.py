"""Two-arm common estimated request-budget pilot; local HTTP only, no automatic retries.

This is NOT an equal-real-token experiment. Use fresh data and independent review.
Keep partial/failed trials. Budget reservations are not necessarily network sends.
"""
import argparse
import json
import random
from pathlib import Path
from evaluation.experiment_v3 import CORPUS, code_digest, sha, validate_cases, presentation, RUBRIC
from evaluation.compare_reasoning import dump
from evaluation.model_run import run_case
from lex_harness.model import configuration
from lex_harness.token_budget import validate_limit

ARMS = ('graph', 'adaptive_graph')


def run(root, settings, cases, cap, seed=20261212):
    validate_limit(cap);validate_cases(cases)
    if settings['transport']!='http' or not settings['local'] or not settings['endpoint'] or not settings['name']:
        raise ValueError('explicit local HTTP required')
    rng=random.Random(seed);trials=[]
    for case in cases:
        order=list(ARMS);rng.shuffle(order);labels=list(ARMS);rng.shuffle(labels)
        trials.append({'case':case['id'],'order':order,'mapping':dict(zip(('P1','P2'),labels))})
    manifest=dict(protocol='estimated-budget-pilot-v1',cap_per_task=cap,seed=seed,cases=cases,trials=trials,
                  corpus_sha256=sha(CORPUS),code_sha256=code_digest(),settings=settings,
                  limitation='同预估预算，不是相同实际Token；usage由供应商报告；非正式留出研究。')
    root.mkdir(parents=True,exist_ok=False);dump(root/'manifest.json',manifest)
    (root/'manifest.sha256').write_text(sha(root/'manifest.json')+'\n',encoding='ascii')
    indexed={c['id']:c for c in cases}
    for trial in trials:
        case=indexed[trial['case']];folder=root/case['id'];folder.mkdir();reports={}
        for arm in trial['order']:
            # No automatic resume/replay. An interrupted marker is explicit evidence.
            with (folder/f'{arm}.started').open('x') as f:f.write('reserved\n')
            report=run_case(case,settings,reasoning_mode='graph',adaptive_search=arm=='adaptive_graph',token_budget=cap)
            if report['token_accounting']['limit']!=cap:raise ValueError('budget mismatch')
            tmp=folder/f'{arm}.tmp';dump(tmp,report);tmp.replace(folder/f'{arm}.json');reports[arm]=report
        dump(folder/'blind-review.json',dict(question=case['question'],rubric=RUBRIC,candidates=[dict(label=label,draft=presentation(reports[a])) for label,a in trial['mapping'].items()]))
        dump(folder/'unblind-private.json',dict(mapping=trial['mapping'],metrics={a:r['token_accounting'] for a,r in reports.items()}))
    return len(trials)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--endpoint',required=True);p.add_argument('--model',required=True);p.add_argument('--cases',type=Path,required=True);p.add_argument('--cap',type=int,required=True);p.add_argument('--seed',type=int,default=20261212);a=p.parse_args()
    settings=configuration(dict(endpoint=a.endpoint,name=a.model,json_schema=True))
    print('Completed pairs:',run(a.root,settings,json.loads(a.cases.read_text(encoding='utf-8')),a.cap,a.seed))

if __name__=='__main__':main()
