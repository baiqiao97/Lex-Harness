"""No-model source coverage audit for proposed development cases."""
import argparse
from pathlib import Path
from evaluation.experiment_v3 import read, retrieve, validate_cases, CORPUS, sha
from evaluation.compare_reasoning import dump
from lex_harness.model import configuration


def audit(cases,keys):
    validate_cases(cases); entries=keys['cases']; index={x['id']:x for x in entries}
    if len(index)!=len(entries) or set(index)!={c['id'] for c in cases}:raise ValueError('reference-key mismatch')
    sources={s['metadata']['identifier']:s for s in read(CORPUS)}
    settings=configuration(dict(endpoint='http://127.0.0.1:1/v1',name='preflight-no-model'))
    rows=[]
    for c in cases:
        key=index[c['id']]; src=sources[c['source']]; available={p['locator'] for p in src['passages']}
        required=set(key['required_locators'])
        if key['source']!=c['source'] or not required or not required<=available:raise ValueError('reference locator not in frozen corpus')
        evidence=retrieve(c,settings);visible={e['locator'] for e in evidence}
        rows.append(dict(id=c['id'],source=c['source'],version=src['metadata']['version'],source_url=src['metadata']['url'],required_locators=sorted(required),visible_locators=sorted(visible),missing_locators=sorted(required-visible),all_visible=required<=visible,source_reviewed=all(e['source_reviewed'] for e in evidence) if evidence else False))
    return dict(scope='局部快照、首轮可见条文定位检查；非语义召回或现行法核验，未调用模型。',corpus_sha256=sha(CORPUS),sources=len(sources),passages=sum(len(s['passages']) for s in sources.values()),cases=len(rows),all_required_visible=sum(r['all_visible'] for r in rows),rows=rows)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cases',type=Path,required=True);p.add_argument('--review-key',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args();r=audit(read(args.cases),read(args.review_key));dump(args.output,r);print(r['all_required_visible'],'/',r['cases'])
if __name__=='__main__':main()
