"""Paired same-starting-draft semantic-feedback ablation, local models only.
Both arms select targets with an independent judge and use the same patch gate;
only the critique text is withheld in the control. A fresh second judge selects
an advisory candidate. Neither judge output is an independent legal score.
"""
import argparse
import hashlib
import random
import tempfile
import time
from pathlib import Path
from evaluation.runtime_paths import CORPUS
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model, configuration
from lex_harness.semantic_repair import execute
from lex_harness.revision import fingerprint
from evaluation.compare_reasoning import dump
from evaluation.experiment_v2 import usage_fields, sum_usage
from evaluation.proof_experiment import CASES, case_options

ARMS=('target_only','critique_guided')


def measured(call):
    types=[];requests=[];g=Model._generate;r=Model._request;start=time.monotonic()
    def generate(self,instructions,context,schema,name,*,share):
        types.append(name);return g(self,instructions,context,schema,name,share=share)
    def request(self,route,payload,*,share=False):
        if route!='/chat/completions':return r(self,route,payload,share=share)
        i=len(requests);requests.append(None);out=r(self,route,payload,share=share);requests[i]=usage_fields(out);return out
    with patch.object(Model,'_generate',generate),patch.object(Model,'_request',request):
        result=call()
    return result,dict(call_types=types,model_calls_started=len(types),http_requests_started=len(requests),
                       reported_usage=sum_usage(requests),per_request_usage=requests,seconds=round(time.monotonic()-start,3))


def trial(case, settings, arms):
    with tempfile.TemporaryDirectory(prefix='lex-semantic-experiment-') as folder:
        app=Application(folder);app.load_public_starter();app.configure({'model':settings})
        options=case_options(app,case);key=app.tasks.create(options)
        base,base_cost=measured(lambda:app.tasks.run(key))
        base_report={'draft':base['draft'],'audit':base['audit'],'state':base['state'],'error':base['error'],'measurement':base_cost}
        source_snapshot=[{k:r[k] for k in ('locator','text','identifier','version','passage_hash')} for r in (base.get('context') or {}).get('evidence',[])]
        reports={}
        for arm in arms:
            if base['stage']!=3 or base['state']!='awaiting_review':
                reports[arm]={'status':'base_not_verified','draft':None,'measurement':None};continue
            row=dict(base,options=dict(base['options'],semantic_repair=True))
            winner={'draft':base['draft'],'evidence':base['context']['evidence'],'strategy':'shared_base'};state={}
            out,cost=measured(lambda:execute(row,winner,state,Model(settings),lambda db=None:app.tasks._source_scope(row,db),lambda state:None,app.knowledge,feedback_guided=arm=='critique_guided'))
            reports[arm]=dict(status=state['semantic_repair']['status'],draft=out['draft'],trace=state['semantic_repair'],measurement=cost,base_draft_hash=fingerprint(base['draft']))
        return base_report,reports,{'question':options['question'],'date':options['on_date'],'source_excerpts':source_snapshot,
                                    'formal_contract':options['formal_contract']}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--endpoint',required=True);p.add_argument('--model',required=True);p.add_argument('--report-dir',type=Path,required=True)
    p.add_argument('--case',action='append');p.add_argument('--repeats',type=int,default=1);p.add_argument('--seed',type=int,default=20261211);p.add_argument('--timeout',type=int,default=185);a=p.parse_args()
    if not 1<=a.repeats<=10:p.error('repeats must be 1..10')
    settings=configuration(dict(endpoint=a.endpoint,name=a.model,timeout_seconds=a.timeout,json_schema=True))
    if not settings['local'] or settings['transport']=='dsh_account':p.error('local HTTP only')
    chosen=set(a.case or [c[0] for c in CASES]);cases=[c for c in CASES if c[0] in chosen]
    if len(cases)!=len(chosen) or not cases:p.error('unknown or empty case set')
    root=a.report_dir;root.mkdir(parents=True,exist_ok=False);rng=random.Random(a.seed)
    jobs=[(c,i) for c in cases for i in range(1,a.repeats+1)];rng.shuffle(jobs)
    corpus=CORPUS
    dump(root/'manifest.json',dict(protocol='semantic-feedback-ablation-v1',settings=settings,seed=a.seed,
        corpus_sha256=hashlib.sha256(corpus.read_bytes()).hexdigest(),cases=cases,planned_trials=[(c[0],i) for c,i in jobs],
        shared_base_call_ceiling=6,extra_call_ceiling_per_arm=3,
        limitation='同一基线草稿；两组独立首次语义评审，目标可能不同。控制组也获知目标ID，只有疑点文字与理由被移除。实际 token 不必相同。独立人工盲评才可判断法律质量。失败和无修正均保留。'))
    for case,rep in jobs:
        folder=root/f'{case[0]}-{rep:02d}';folder.mkdir();arms=list(ARMS);rng.shuffle(arms);dump(folder/'order.json',arms)
        base,reports,review=trial(case,settings,arms);dump(folder/'shared-base.json',base)
        for arm,r in reports.items():dump(folder/f'{arm}.json',r)
        all_drafts={'base':base['draft']}|{arm:r['draft'] for arm,r in reports.items()};labels=list(all_drafts);rng.shuffle(labels)
        mapping={f'P{i+1}':name for i,name in enumerate(labels)}
        # Reviewer gets neither the model verdicts nor the arm mapping nor the case oracle.
        review.update(candidates=[{'label':label,'draft':all_drafts[name]} for label,name in mapping.items()],
            rubric={'legal_correctness':40,'issue_coverage':25,'subsumption':25,'uncertainty_calibration':10},
            instruction='独立核对法律依据与编码限制，判断是否准确涵摄并保留必要论证；给出具体错误及理由。无草稿记失败。')
        dump(folder/'blind-review.json',review);dump(folder/'unblind-private.json',mapping);print(folder.name,flush=True)

if __name__=='__main__':main()
