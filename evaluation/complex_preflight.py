"""Audit actual initial model-visible context; never pass reference keys to task creation."""
import argparse
import tempfile
from pathlib import Path
from evaluation.experiment_v3 import validate_cases, read, CORPUS, sha
from evaluation.case_scope import case_options, source_names, case_date
from evaluation.retrieval_quality import coverage
from evaluation.compare_reasoning import dump
from lex_harness.application import Application
from lex_harness.model import _excerpts, configuration


def audit(cases, key):
    validate_cases(cases)
    items=key['cases']; index={r['id']:r for r in items}
    if len(index)!=len(items) or set(index)!={c['id'] for c in cases}: raise ValueError('reference key mismatch')
    corpus={s['metadata']['identifier']: {p['locator']:p['text'] for p in s['passages']} for s in read(CORPUS)}
    rows=[]
    with tempfile.TemporaryDirectory() as folder:
        app=Application(folder); app.load_public_starter(); app.configure({'model':configuration(dict(endpoint='http://127.0.0.1:1/v1',name='no-model'))})
        for c in cases:
            k=index[c['id']]; required=k['required']
            if not required or any(not isinstance(x,list) or len(x)!=2 or x[0] not in source_names(c) or x[1] not in corpus[x[0]] for x in required): raise ValueError('invalid required passage')
            req={tuple(x) for x in required}
            if len(req)!=len(required): raise ValueError('duplicate required passage')
            options,_=case_options(app,c); options['reasoning_mode']='linear'
            task=app.tasks.run(app.tasks.create(options),steps=1)
            if task['stage']!=1: raise ValueError('initial checkpoint failed')
            refs,_=_excerpts(task['context']); visible={}
            for item,quote in refs.values(): visible.setdefault((item['identifier'],item['locator']),[]).append(quote)
            cov=[dict(source=s,locator=l,**coverage(corpus[s][l],visible.get((s,l),[]))) for s,l in sorted(req)]
            rows.append(dict(id=c['id'],domain=c['domain'],date=case_date(c),all_visible=req<=visible.keys(),all_complete=all(x['fraction']==1 for x in cov),missing=[list(x) for x in sorted(req-visible.keys())],coverage=cov,visible=[list(x) for x in sorted(visible)],visible_chars=sum(len(q) for quotes in visible.values() for q in quotes)))
    return dict(scope='合成开发题实际初始上下文预检，不是模型准确率、独立留出或现行法完整性审查',corpus_sha256=sha(CORPUS),cases=len(rows),all_visible=sum(r['all_visible'] for r in rows),all_complete=sum(r['all_complete'] for r in rows),rows=rows)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cases',type=Path,required=True);p.add_argument('--key',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=audit(read(a.cases),read(a.key));dump(a.output,r);print(r['all_visible'],r['all_complete'],r['cases'])
if __name__=='__main__': main()
