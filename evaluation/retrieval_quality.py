"""Offline retrieval diagnostics; candidate ranker is not enabled in production."""
import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from lex_harness.application import Application
from lex_harness.model import _excerpts
from evaluation.experiment_v3 import CORPUS, DATE, read, validate_cases, sha
from evaluation.compare_reasoning import dump


def fuse(primary, secondary):
    """RRF of caller's explicit query and bounded question, no answer-key input."""
    scores, items, order = {}, {}, {}
    for ranking in (primary, secondary):
        seen=set()
        for rank, row in enumerate(ranking, 1):
            key=row['id']
            if key in seen: continue
            seen.add(key)
            order.setdefault(key,len(order));items.setdefault(key,row)
            scores[key]=scores.get(key,0)+1/(60+rank)
    return [items[k] for k in sorted(scores,key=lambda k:(-scores[k],order[k]))]


def visible(hits, *, legacy=True):
    """Replicate task clipping and actual model excerpt serialization."""
    evidence=[dict(h,text=h['text'][:3500],source_reviewed=bool(h.get('attestation'))) for h in hits[:12]]
    _, rows=_excerpts({'evidence':evidence}, legacy=legacy)
    return rows


def coverage(text, excerpts):
    """Conservative non-whitespace character coverage, first occurrence per quote."""
    normalize=lambda s: ''.join(s.split())
    content=normalize(text)
    marked=set()
    for quote in excerpts:
        q=normalize(quote)
        if q and (i:=content.find(q))>=0: marked.update(range(i,i+len(q)))
    return dict(covered=len(marked),total=len(content),fraction=round(len(marked)/len(content),4) if content else None)


def evaluate(cases, keys):
    validate_cases(cases)
    idx={x['id']:x for x in keys['cases']}
    if len(idx)!=len(keys['cases']) or set(idx)!={c['id'] for c in cases}: raise ValueError('reference key mismatch')
    rows=[]
    with tempfile.TemporaryDirectory(prefix='lex-retrieval-quality-') as folder:
        app=Application(folder);app.load_public_starter()
        sources={s['identifier']:s for s in app.knowledge.list_sources()}
        for case in cases:
            key=idx[case['id']];src=sources[case['source']]
            if key['source']!=case['source']:raise ValueError('source mismatch')
            passages={p['locator']:p for p in app.knowledge.source_passages(src['id'])}
            required=set(key['required_locators'])
            if not required or not required<=passages.keys():raise ValueError('missing locator in corpus')
            filters=dict(on_date=DATE,source_ids=[src['id']],limit=12)
            a=app.knowledge.search(case['query'],**filters)
            b=app.knowledge.search(case['question'][:500],**filters)
            variants={}
            for name,hits in [('baseline',a),('question',b),('rrf_candidate',fuse(a,b))]:
                actual={r['locator']:r for r in visible(hits)}
                ranks={h['locator']:i for i,h in enumerate(hits,1)}
                variants[name]=dict(all_visible=required<=actual.keys(),missing=sorted(required-actual.keys()),
                    required_ranks={k:ranks.get(k) for k in sorted(required)},
                    required_text_coverage={k:coverage(passages[k]['text'],actual[k]['excerpts'].values() if k in actual else []) for k in sorted(required)},
                    visible_locators=list(actual),visible_chars=sum(len(q) for r in actual.values() for q in r['excerpts'].values()))
            rows.append(dict(id=case['id'],source=case['source'],variants=variants))
    return dict(scope='开发集离线检索诊断；候选策略未接入正式执行器；字符覆盖不等于语义覆盖；未调用模型。',
        corpus_sha256=sha(CORPUS),cases=len(rows),summary={v:sum(r['variants'][v]['all_visible'] for r in rows) for v in ('baseline','question','rrf_candidate')},rows=rows)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cases',type=Path,required=True);p.add_argument('--review-key',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    result=evaluate(read(a.cases),read(a.review_key));dump(a.output,result);print(json.dumps(result['summary'],ensure_ascii=False))

if __name__=='__main__':main()
