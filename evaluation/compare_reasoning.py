"""Pilot: same model/corpus, linear vs best-of-3 linear vs bounded legal search.
No legal correctness score without independent blind reviewers. Local endpoint only.
"""
import argparse
import hashlib
import json
import random
from pathlib import Path
from evaluation.runtime_paths import CORPUS
from unittest.mock import patch
from lex_harness.model import Model, configuration
from lex_harness.reasoning import rank
from evaluation.model_run import run_case


def pilot_cases():
    cases=json.loads(Path(__file__).with_name('model-cases.json').read_text(encoding='utf-8'))
    out=[]
    for case in cases:
        if case['kind']=='reason': out.append(case)
        elif case['id']=='procedure-evidence':
            out.append(dict(case, kind='reason', method='procedure', question=case['question'].replace('撰写简短法律意见书。','分析法律问题。')))
        elif case['id']=='research-transition':
            out.append(dict(case, kind='reason', method='interpretation'))
    return out


def score(report):
    if not report['draft'] or not report['audit'] or report['step'] != 3:
        return (999, 999, 999, 999, 999, 999)
    return rank(report['draft'], report['audit'], report['sections'])


def measured(case, settings, mode):
    calls=[]
    original=Model._generate
    def track(self, instructions, context, schema, name, *, share):
        calls.append(name)
        return original(self, instructions, context, schema, name, share=share)
    with patch.object(Model, '_generate', track):
        report=run_case(case,settings,reasoning_mode=mode)
    report['model_calls_started']=len(calls)
    report['call_types']=calls
    report['output_token_cap_per_http_call']=2500
    return report


def dump(path, data):
    with path.open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--endpoint',required=True);p.add_argument('--model',required=True)
    p.add_argument('--report-dir',type=Path,required=True);p.add_argument('--case',action='append')
    p.add_argument('--timeout',type=int,default=185);p.add_argument('--seed',type=int,default=20261210)
    args=p.parse_args()
    settings=configuration(dict(endpoint=args.endpoint,name=args.model,timeout_seconds=args.timeout,json_schema=True))
    if not settings['local']: p.error('只允许本机模型服务，不向远程发送资料。')
    cases=pilot_cases();known={x['id'] for x in cases}; chosen=set(args.case or known)
    if chosen-known: p.error('包含未知用例')
    root=args.report_dir;root.mkdir(parents=True,exist_ok=False)
    corpus=CORPUS
    dump(root/'manifest.json',dict(settings=settings, seed=args.seed, cases=[c for c in cases if c['id'] in chosen],
        corpus_sha256=hashlib.sha256(corpus.read_bytes()).hexdigest(), max_calls={'linear':2,'best_of_3_linear':6,'search':6},
        limitations='调用次数上限相同不等于实际 token 相同；没有真实用量数据。先做结构评测，法律质量需要独立盲审。'))
    rng=random.Random(args.seed)
    for c in cases:
        if c['id'] not in chosen: continue
        folder=root/c['id'];folder.mkdir()
        jobs=['linear1','linear2','linear3','search'];rng.shuffle(jobs);reports={}
        for job in jobs:
            reports[job]=measured(c,settings,'search' if job=='search' else 'linear')
            dump(folder/(job+'.json'),reports[job])
        best=min(('linear1','linear2','linear3'),key=lambda k:score(reports[k]))
        arms={'linear':reports['linear1'],'best_of_3_linear':reports[best],'search':reports['search']}
        # Baseline and best-of-3 share one run; note possible duplicate draft in blind packet.
        labels=list(arms);rng.shuffle(labels)
        packet=[];mapping={}
        for i,key in enumerate(labels):
            r=arms[key];label=f'P{i+1}';mapping[label]=key
            packet.append(dict(label=label,draft=r['draft']))
        dump(folder/'blind-review.json',dict(question=c['question'], date='2026-12-10',source=c['source'],
            candidates=packet, rubric={'legal_correctness':40,'issue_coverage':25,'subsumption':25,'uncertainty_calibration':10},
            instruction='独立核对法源；逐项给分并列出错误、遗漏及可接受的争议解释。不根据引文数量评分。'))
        dump(folder/'unblind-private.json',dict(mapping=mapping,best_linear=best,
            metrics={k:dict(rank=list(score(r)),status=r['status'],model_calls_started=(sum(reports[x]['model_calls_started'] for x in ('linear1','linear2','linear3')) if k=='best_of_3_linear' else r['model_calls_started']),
                            seconds=(sum(reports[x]['seconds'] for x in ('linear1','linear2','linear3')) if k=='best_of_3_linear' else r['seconds'])) for k,r in arms.items()}))
        print(c['id'], {k:r['status'] for k,r in arms.items()},flush=True)

if __name__=='__main__':main()
