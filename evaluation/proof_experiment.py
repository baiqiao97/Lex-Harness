"""Conditional-reasoning ablation: same structured inputs/schema, proof-guided search on/off.
Final proof audit stays enabled in BOTH arms. Local HTTP only; no live result bundled.
A narrow local-snapshot pilot, not a benchmark of unaided legal interpretation.
"""
import argparse
import hashlib
import json
import random
import tempfile
import time
from pathlib import Path
from evaluation.runtime_paths import CORPUS
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model, configuration
from lex_harness import reasoning
from evaluation.experiment_v2 import usage_fields, sum_usage
from evaluation.compare_reasoning import dump

EFFECT='再审场景适用当时的法律司法解释'
# Independently specified expected statuses for this deliberately narrow encoding,
# including rule non-applicability (NOT proof of the opposite effect).
CASES=[
    ('application', ['true','true','true','false'], 'supported_under_inputs'),
    ('court_initiative', ['true','true','false','true'], 'supported_under_inputs'),
    ('unknown_application', ['true','true','unknown','false'], 'undetermined'),
    ('disputed_application', ['true','true','disputed','false'], 'disputed'),
    ('not_final_before', ['true','false','true','false'], 'undetermined'),
    ('neither_trigger', ['true','true','false','false'], 'undetermined'),
    ('unknown_but_court', ['true','true','unknown','true'], 'supported_under_inputs'),
    ('non_civil', ['false','true','true','false'], 'undetermined'),
]
FACTS=['民事纠纷案件','公司法施行前已终审','当事人申请再审','法院按审判监督程序决定再审']
ARMS=('unguided_search','proof_guided_search')


def case_options(app, case):
    name,states,expected=case
    source=next(s for s in app.knowledge.list_sources() if s['identifier']=='法释〔2024〕7号')
    p=next(p for p in app.knowledge.source_passages(source['id']) if p['locator']=='第七条')
    cite={k:p[k] for k in ('identifier','version','locator','passage_hash')};cite.update(passage_id=p['id'],quote=p['text'])
    rule=dict(id='snapshot-art7',effect=EFFECT,polarity=True,all=FACTS[:2],any=FACTS[2:],exceptions=[],source=cite,
              encoding_note='仅本地快照第七条窄范围编码；未独立专家审核。')
    contract=dict(rules=[rule],facts=dict(zip(FACTS,states)),obligations={EFFECT:'result'},encoding_review_note='开发者示例；不代表完整现行法。')
    return dict(question='根据提供的第七条窄范围编码和假设事实，分析该规则能否支持指定法律效果。不判断再审申请其他条件或完整案件结论。',
                query='公司法 终审 再审 当时',kind='reason',method='interpretation',on_date='2024-07-01',backend='model',source_ids=[source['id']],
                reasoning_mode='formal',formal_contract=contract)


def measure(case, settings, guided):
    started=time.monotonic(); requests=[];calls=[]
    orig_generate=Model._generate;orig_request=Model._request;orig_execute=reasoning.execute
    def generation(self,instructions,context,schema,name,*,share):
        calls.append(name);return orig_generate(self,instructions,context,schema,name,share=share)
    def request(self,route,payload,*,share=False):
        if route!='/chat/completions':return orig_request(self,route,payload,share=share)
        idx=len(requests);requests.append(None);response=orig_request(self,route,payload,share=share);requests[idx]=usage_fields(response);return response
    def execute(*args,**kwargs):return orig_execute(*args,**kwargs,proof_guided=guided)
    with tempfile.TemporaryDirectory(prefix='lex-proof-experiment-') as folder:
        app=Application(folder);app.load_public_starter();app.configure({'model':settings});options=case_options(app,case)
        key=app.tasks.create(options)
        with patch.object(Model,'_generate',generation),patch.object(Model,'_request',request),patch.object(reasoning,'execute',execute):
            result=app.tasks.run(key)
        audit=result['audit'] or {}; proof=audit.get('formal_proof',{});draft=result['draft'] or {}
        binding=[a for a in draft.get('proof_assertions',[]) if a['effect']==EFFECT]
        observed=binding[0]['status'] if len(binding)==1 else None
        # Compare against a case oracle, not the model's claims of correctness or the gate score.
        expected=case[2]
        if proof and proof['expected'].get(EFFECT)!=expected:raise ValueError('case oracle and program disagree; stop experiment')
        proof_issues=[i for i in audit.get('issues',[]) if i['code'].startswith('proof_')]
        return dict(case=case[0],guided=guided,expected_status=expected,observed_status=observed,
                    conditional_status_match=observed==expected,proof_gate_pass=bool(proof) and not proof_issues,
                    proof_issues=proof_issues,state=result['state'],draft=result['draft'],audit=result['audit'],
                    search_trace=(result['context'] or {}).get('reasoning_search'),error=result['error'],
                    seconds=round(time.monotonic()-started,3),calls_started=len(calls),http_requests_started=len(requests),
                    reported_usage=sum_usage(requests),per_request_usage=requests)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--endpoint',required=True);p.add_argument('--model',required=True)
    p.add_argument('--report-dir',type=Path,required=True);p.add_argument('--case',action='append');p.add_argument('--repeats',type=int,default=1)
    p.add_argument('--seed',type=int,default=20261210);p.add_argument('--timeout',type=int,default=185);args=p.parse_args()
    if not 1<=args.repeats<=10:p.error('repeats must be 1..10')
    settings=configuration(dict(endpoint=args.endpoint,name=args.model,timeout_seconds=args.timeout,json_schema=True))
    if not settings['local'] or settings['transport']=='dsh_account':p.error('local HTTP only')
    chosen=set(args.case or [c[0] for c in CASES]);cases=[c for c in CASES if c[0] in chosen]
    if len(cases)!=len(chosen) or not cases:p.error('unknown or empty case set')
    root=args.report_dir;root.mkdir(parents=True,exist_ok=False);rng=random.Random(args.seed)
    jobs=[(c,r) for c in cases for r in range(1,args.repeats+1)];rng.shuffle(jobs)
    corpus=CORPUS
    dump(root/'manifest.json',dict(protocol='proof-ablation-v1',settings=settings,seed=args.seed,cases=cases,
            corpus_sha256=hashlib.sha256(corpus.read_bytes()).hexdigest(),planned_trials=[{'case':c[0],'repeat':r} for c,r in jobs],
            call_ceiling_per_arm=6,limitation='同规则、事实、任务、法源与输出协议；最终核验始终开启。只比较是否使用证明反馈指导搜索。窄范围条件推理，不代表完整法学能力。'))
    for case,rep in jobs:
        folder=root/f'{case[0]}-{rep:02d}';folder.mkdir();arms=list(ARMS);rng.shuffle(arms);reports={}
        dump(folder/'order.json',arms)
        for arm in arms:
            r=measure(case,settings,arm=='proof_guided_search');reports[arm]=r;dump(folder/f'{arm}.json',r)
        rng.shuffle(arms);mapping={f'P{i+1}':a for i,a in enumerate(arms)}
        # Blind to arm labels; do not expose program feedback/expected labels to the reviewer.
        dump(folder/'blind-review.json',dict(question='依据提供的窄规则和假设事实审查推理及自由文本与结构化结果是否一致。',
             facts=dict(zip(FACTS,case[1])),source='法释〔2024〕7号 第七条（2024-07-01 本地快照）',
             candidates=[{'label':label,'draft':reports[arm]['draft']} for label,arm in mapping.items()],
             rubric={'legal_correctness':40,'issue_coverage':25,'subsumption':25,'uncertainty_calibration':10},
             instruction='独立核对法源、编码边界及自然语言内容；无草稿记失败。不依据引文数或结构化字段直接给分。'))
        dump(folder/'unblind-private.json',mapping)
        print(folder.name,flush=True)
if __name__=='__main__':main()
