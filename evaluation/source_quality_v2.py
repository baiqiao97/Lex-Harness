"""Compare old/new serialization and rankers, with caller-provided date and multi-source scopes.
No model calls. Source+locator is the key, never locator alone.
"""
import argparse
import json
import tempfile
from pathlib import Path
from lex_harness.application import Application
from lex_harness.validation import day
from evaluation.retrieval_quality import fuse, visible, coverage
from evaluation.experiment_v3 import CORPUS, sha, read
from evaluation.compare_reasoning import dump


def evaluate(cases, keys):
    idx = {r['id']:r for r in keys}
    if len(idx)!=len(keys) or len({r['id'] for r in cases})!=len(cases) or set(idx)!={r['id'] for r in cases}:
        raise ValueError('case/reference mismatch')
    rows=[]
    with tempfile.TemporaryDirectory() as folder:
        app=Application(folder);app.load_public_starter()
        sources={s['identifier']:s for s in app.knowledge.list_sources()}
        for c in cases:
            date=day(c['date']); scope=c['sources']
            if not isinstance(scope,list) or not scope or len(set(scope))!=len(scope):raise ValueError('invalid scope')
            if set(scope)-sources.keys():raise ValueError('unknown source')
            ids=[sources[s]['id'] for s in scope]
            passages={(s,p['locator']):p for s in scope for p in app.knowledge.source_passages(sources[s]['id'])}
            required={tuple(x) for x in idx[c['id']]['required']}
            if not required or not required<=passages.keys():raise ValueError('required passage absent')
            # These are snapshot retrieval tests, not a claim that a rule applies to the case.
            filters=dict(on_date=date,source_ids=ids,limit=12,historical=c.get('historical',False))
            a=app.knowledge.search(c['query'],**filters);b=app.knowledge.search(c['question'][:500],**filters)
            variants={}
            for name,hits,legacy in [('old',a,True),('new_excerpt',a,False),('rrf_old',fuse(a,b),True),('rrf_new',fuse(a,b),False)]:
                # serializer output includes title, not identifier; use original rank positions, not titles
                actual={}
                for r in visible(hits,legacy=legacy):
                    pos=int(next(iter(r['excerpts'])).split('-')[0][1:])-1
                    h=hits[pos]; actual[(h['identifier'],h['locator'])]=r
                cov={k:coverage(passages[k]['text'],actual[k]['excerpts'].values() if k in actual else [])['fraction'] for k in required}
                variants[name]=dict(all_visible=required<=actual.keys(),all_complete=all(v==1 for v in cov.values()),
                    missing=[list(k) for k in sorted(required-actual.keys())],coverage=[dict(source=k[0],locator=k[1],fraction=cov[k]) for k in sorted(required)],
                    visible_chars=sum(len(q) for r in actual.values() for q in r['excerpts'].values()))
            rows.append(dict(id=c['id'],date=date,variants=variants))
    return dict(corpus_sha256=sha(CORPUS),scope='developer-authored retrieval probes; no independent holdout or legal accuracy claim',rows=rows,
        summary={v:dict(visible=sum(r['variants'][v]['all_visible'] for r in rows),complete=sum(r['variants'][v]['all_complete'] for r in rows),chars=sum(r['variants'][v]['visible_chars'] for r in rows)) for v in ('old','new_excerpt','rrf_old','rrf_new')})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cases',type=Path,required=True);p.add_argument('--key',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    r=evaluate(read(a.cases),read(a.key));dump(a.output,r);print(json.dumps(r['summary'],ensure_ascii=False))

if __name__=='__main__':main()
