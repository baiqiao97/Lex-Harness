"""Local-only randomized independent-arm experiment; no claim of legal superiority without blind review."""
import argparse
import json
import random
import time
import hashlib
from pathlib import Path
from evaluation.runtime_paths import CORPUS
from unittest.mock import patch
from lex_harness.model import Model, configuration
from evaluation.compare_reasoning import pilot_cases, score, dump
from evaluation.model_run import run_case

ARMS={'linear':('linear',), 'best_of_3_linear':('linear',)*3, 'search':('search',), 'graph':('graph',)}
ADAPTIVE_ARMS=dict(ARMS,adaptive_graph=('adaptive_graph',))


def usage_fields(response):
    u=response.get('usage') if isinstance(response,dict) else None
    if not isinstance(u,dict): return None
    keys=('prompt_tokens','completion_tokens','total_tokens')
    if any(type(u.get(k)) is not int or u[k]<0 for k in keys): return None
    if u['total_tokens'] != u['prompt_tokens']+u['completion_tokens']:return None
    return {k:u[k] for k in keys}


def sum_usage(entries):
    if not entries or any(e is None for e in entries):return None
    return {k:sum(e[k] for e in entries) for k in ('prompt_tokens','completion_tokens','total_tokens')}


def measure(case,settings,mode):
    calls=[]; requests=[]
    generate=Model._generate; request=Model._request
    def generation(self,instructions,context,schema,name,*,share):
        calls.append(name)
        return generate(self,instructions,context,schema,name,share=share)
    def traced(self,route,payload,*,share=False):
        if route!='/chat/completions':return request(self,route,payload,share=share)
        i=len(requests);requests.append(None)
        response=request(self,route,payload,share=share)
        requests[i]=usage_fields(response)
        return response
    start=time.monotonic()
    with patch.object(Model,'_generate',generation),patch.object(Model,'_request',traced):
        report=(run_case(case,settings,reasoning_mode='graph',adaptive_search=True) if mode=='adaptive_graph'
                else run_case(case,settings,reasoning_mode=mode))
    report['measurement']={'model_calls_started':len(calls),'http_requests_started':len(requests),'reported_usage':sum_usage(requests),
                           'per_request_usage':requests,'seconds':round(time.monotonic()-start,3),
                           'extra_local_query_reservations':sum(len(a.get('retrieval_runs',[])) for a in (report.get('search_trace') or {}).get('attempts',[])) if mode=='adaptive_graph' else None}
    return report


def arm_metrics(reports):
    m=[r['measurement'] for r in reports]
    selected=min(range(len(reports)),key=lambda i:score(reports[i]))
    return selected,dict(model_calls_started=sum(x['model_calls_started'] for x in m),http_requests_started=sum(x['http_requests_started'] for x in m),
                         reported_usage=sum_usage([x['reported_usage'] for x in m]),seconds=sum(x['seconds'] for x in m),
                         structural_rank=list(score(reports[selected])),status=reports[selected]['status'])


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--endpoint',required=True);p.add_argument('--model',required=True)
    p.add_argument('--report-dir',type=Path,required=True);p.add_argument('--case',action='append');p.add_argument('--repeats',type=int,default=1)
    p.add_argument('--include-adaptive',action='store_true');p.add_argument('--seed',type=int,default=20261210);p.add_argument('--timeout',type=int,default=185);args=p.parse_args()
    if not 1<=args.repeats<=10:p.error('repeats must be 1..10')
    settings=configuration(dict(endpoint=args.endpoint,name=args.model,timeout_seconds=args.timeout,json_schema=True))
    if not settings['local'] or settings['transport']=='dsh_account':p.error('only explicit local HTTP endpoint is allowed')
    cases=pilot_cases(); chosen=set(args.case or [c['id'] for c in cases]);cases=[c for c in cases if c['id'] in chosen]
    if len(cases)!=len(chosen) or not cases:p.error('unknown or empty case set')
    arm_definitions=ADAPTIVE_ARMS if args.include_adaptive else ARMS
    root=args.report_dir;root.mkdir(parents=True,exist_ok=False)
    corpus=CORPUS
    jobs=[(c,rep) for c in cases for rep in range(1,args.repeats+1)]
    rng=random.Random(args.seed);rng.shuffle(jobs)
    dump(root/'manifest.json',dict(protocol='v2',settings=settings,seed=args.seed,repeats=args.repeats,cases=cases,corpus_sha256=hashlib.sha256(corpus.read_bytes()).hexdigest(),
         arm_call_ceilings={arm:2 if arm=='linear' else 6 for arm in arm_definitions},planned_trials=[{'case':c['id'],'repeat':r} for c,r in jobs],
         limitation='独立组；随机顺序不是模型随机种子。调用次数上限相同不等于 token 等量。缺失 usage 不估算为零。法学实质质量必须独立盲评。'))
    for case,rep in jobs:
        folder=root/f"{case['id']}-{rep:02d}";folder.mkdir();arms=list(arm_definitions);rng.shuffle(arms);results={};private={}
        dump(folder/'order.json',arms)
        for arm in arms:
            reports=[]
            for i,mode in enumerate(arm_definitions[arm],1):
                report=measure(case,settings,mode);reports.append(report);dump(folder/f'{arm}-{i}.json',report)
            idx,metrics=arm_metrics(reports);results[arm]=reports[idx];private[arm]=dict(metrics,selected_run=idx+1)
        rng.shuffle(arms);mapping={};pack=[]
        for i,arm in enumerate(arms,1):
            label=f'P{i}';mapping[label]=arm;pack.append({'label':label,'draft':results[arm]['draft']})
        dump(folder/'blind-review.json',dict(question=case['question'],date='2026-12-10',source=case['source'],candidates=pack,
              rubric={'legal_correctness':40,'issue_coverage':25,'subsumption':25,'uncertainty_calibration':10},
              instruction='独立核对法源。逐项列理由及错误。对无草稿候选仍记录零分和失败。不根据答案篇幅或引文数量评分。'))
        dump(folder/'unblind-private.json',dict(mapping=mapping,metrics=private));print(folder.name,flush=True)

if __name__=='__main__':main()
