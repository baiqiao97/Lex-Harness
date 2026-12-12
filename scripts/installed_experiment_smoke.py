"""Run from the extracted portable directory with its own Python.
Real loopback HTTP, synthetic responses only. No legal-quality inference.
"""
import argparse
import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from importlib import metadata
from evaluation.experiment_v3 import ARMS, CORPUS, code_digest, freeze, run, read
from evaluation.compare_reasoning import pilot_cases
from evaluation.token_budget_experiment import run as budget_run
from evaluation.complex_preflight import audit
from lex_harness.model import configuration


def smoke(expected_digest):
    assert code_digest() == expected_digest, 'installed runtime fingerprint mismatch'
    assert 'site-packages' in str(CORPUS) and CORPUS.is_file(), 'must test installed wheel, not checkout'
    payloads=[]
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == '/v1/chat/completions'
            p=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            payloads.append(p)
            schema=p.get('response_format', {}).get('json_schema', {})
            if schema.get('name') == 'lex_draft':
                chapters={k:[] for k in schema['schema']['properties']['chapters']['properties']}
                key=next(iter(chapters))
                chapters[key]=[dict(id='C1',kind='interpretation',text='合成通信测试，不能作为真实法律判断。',citations=[],premises=[])]
                content=json.dumps(dict(chapters=chapters,assumptions=[],open_questions=['合成测试']),ensure_ascii=False)
            elif schema.get('name') == 'lex_opposition':
                content=json.dumps({k:None for k in schema['schema']['properties']})
            elif not schema:
                content='合成通信测试，不是法律判断。'
            else:
                raise AssertionError('unexpected request schema: '+str(schema.get('name')))
            b=json.dumps(dict(choices=[dict(message=dict(content=content),finish_reason='stop')],usage=dict(prompt_tokens=30,completion_tokens=20,total_tokens=50))).encode()
            self.send_response(200); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        cfg=configuration(dict(endpoint=f'http://127.0.0.1:{server.server_port}/v1',name='SYNTHETIC_FIXTURE',json_schema=True))
        with tempfile.TemporaryDirectory(prefix='lex-installed-experiment-') as tmp:
            root=Path(tmp)/'seven';case=pilot_cases()[0]
            freeze(root,cfg,[case],model_description='synthetic fixture; not real model')
            assert not payloads
            assert run(root,max_arms=2)==2
            assert run(root)==5
            count=len(payloads);assert run(root)==0 and len(payloads)==count
            folder=root/f"{case['id']}-01"
            blind=read(folder/'blind-review.json');private=read(folder/'unblind-private.json')
            assert len(blind['candidates'])==7 and set(private['metrics'])==set(ARMS)
            for arm in ARMS:
                result=read(folder/f'{arm}.json');assert result['answer'], (arm,result)
                assert result['metrics']['reported_usage']['total_tokens']>0
            assert budget_run(Path(tmp)/'budget',cfg,[case],100000)==1
            budget_folder=Path(tmp)/'budget'/case['id']
            budget={a:read(budget_folder/f'{a}.json')['token_accounting'] for a in ('graph','adaptive_graph')}
            assert all(a['limit']==100000 and a['known_reported_tokens']>0 and not a['blocked'] for a in budget.values())
        n=len(payloads)
        preflight=audit(read(Path('evaluation/complex-cases-v4.json')),read(Path('evaluation/complex-review-key-v4.json')))
        assert len(payloads)==n
        return dict(scope='installed wheel, synthetic loopback HTTP only; no real model or legal accuracy',code_sha256=expected_digest,
                    dependency_versions={n:metadata.version(n) for n in ('lex-harness','pypdf','defusedxml')},seven_arms=len(ARMS),seven_arm_http_requests=count,
                    resumed_without_replay=True,budget_pair_http_requests=n-count,budget_pair_reported_fixture_tokens={a:r['known_reported_tokens'] for a,r in budget.items()},
                    preflight_cases=preflight['cases'],preflight_complete=preflight['all_complete'])
    finally:
        server.shutdown();server.server_close();worker.join()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--expected-digest',required=True);a=p.parse_args()
    print(json.dumps(smoke(a.expected_digest),ensure_ascii=False,indent=2))
