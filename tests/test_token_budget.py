"""Request-level accounting tests; provider usage and outputs are synthetic."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from lex_harness.application import Application
from lex_harness.model import Model, ModelError
from lex_harness.token_budget import TaskBudget, usage_fields


def reply(p=100, c=25, **extra):
    return dict(usage=dict(prompt_tokens=p, completion_tokens=c, total_tokens=p+c),
                choices=[{'message':{'content':'{}'}}], **extra)


class TokenBudgetTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.app=Application(tmp.name)
        self.app.configure({'model':{'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'}})

    def task(self, limit=10000, **extra):
        return self.app.tasks.create(dict(question='预算测试', kind='reason', backend='model', token_budget=limit, **extra))

    def client(self, key):
        lease=self.app.tasks._acquire(key)
        with self.app.store.session() as db: row=self.app.tasks._row(db,key)
        return self.app.tasks._task_model(row,lease)

    def payload(self):
        return dict(model='fixture',stream=False,max_tokens=2500,messages=[dict(role='user',content='隐私测试')])

    def request(self, client):
        return client._request('/chat/completions',self.payload())

    def ledger(self,key):return self.app.tasks.get(key)['token_accounting']

    def test_reservation_before_send_and_usage_reconciliation(self):
        key=self.task(1500);m=self.client(key)
        def send(opener,url,payload,headers):
            a=self.ledger(key);r=a['requests'][0]
            self.assertEqual(r['status'],'pending');self.assertIsNone(a['reported_total'])
            self.assertLess(payload['max_tokens'],2500);self.assertLessEqual(r['reserved_tokens'],1500)
            self.assertEqual(r['max_output'],payload['max_tokens']);return reply()
        with patch.object(Model,'_send',side_effect=send):self.request(m)
        a=self.ledger(key);self.assertEqual(a['reported_total'],125);self.assertEqual(a['remaining_estimated'],1375)
        self.assertFalse(a['blocked']);self.assertNotIn('隐私测试',json.dumps(a,ensure_ascii=False))

    def test_insufficient_budget_never_sends(self):
        key=self.task(200);m=self.client(key)
        with patch.object(Model,'_send') as send,self.assertRaises(ValueError):self.request(m)
        send.assert_not_called();self.assertEqual(self.ledger(key)['requests'],[])

    def test_missing_usage_blocks_after_restart(self):
        key=self.task();m=self.client(key)
        with patch.object(Model,'_send',return_value={'choices':[]}):
            with self.assertRaises(ModelError):self.request(m)
        self.app=Application(self.app.store.folder)
        self.assertIsNone(self.ledger(key)['reported_total']);self.assertTrue(self.ledger(key)['blocked'])
        with self.app.store.session(write=True) as db:db.execute('UPDATE tasks SET lease_until=0 WHERE id=?',(key,))
        m=self.client(key)
        with patch.object(Model,'_send') as send,self.assertRaises(ValueError):self.request(m)
        send.assert_not_called()

    def test_transport_failure_not_retried(self):
        key=self.task();m=self.client(key)
        with patch.object(Model,'_send',side_effect=ModelError('timeout')) as send:
            with self.assertRaises(ModelError):self.request(m)
            with self.assertRaises(ValueError):self.request(m)
        self.assertEqual(send.call_count,1);self.assertEqual(self.ledger(key)['requests'][0]['status'],'unknown')

    def test_provider_overrun_retains_actual_usage(self):
        key=self.task(1500);m=self.client(key)
        with patch.object(Model,'_send',return_value=reply(2000,100)):
            with self.assertRaises(ModelError):self.request(m)
        a=self.ledger(key);self.assertEqual(a['reported_total'],2100);self.assertEqual(a['remaining_estimated'],0)
        self.assertEqual(a['requests'][0]['status'],'overrun');self.assertTrue(a['blocked'])

    def test_pending_reservation_survives_interruption(self):
        key=self.task();m=self.client(key);m.token_ledger.reserve(self.payload())
        with self.app.store.session(write=True) as db:db.execute('UPDATE tasks SET lease_until=0 WHERE id=?',(key,))
        m=self.client(key)
        with patch.object(Model,'_send') as send,self.assertRaises(ValueError):self.request(m)
        send.assert_not_called();self.assertEqual(self.ledger(key)['requests'][0]['status'],'pending')

    def test_atomic_concurrent_reservation(self):
        key=self.task();m=self.client(key)
        def reserve(_):
            try:m.token_ledger.reserve(self.payload());return True
            except ValueError:return False
        with ThreadPoolExecutor(8) as pool:result=list(pool.map(reserve,range(16)))
        self.assertEqual(sum(result),1)

    def test_lease_fence(self):
        key=self.task();m=self.client(key)
        with self.app.store.session(write=True) as db:db.execute('UPDATE tasks SET lease_until=0 WHERE id=?',(key,))
        with patch.object(Model,'_send') as send,self.assertRaises(ValueError):self.request(m)
        send.assert_not_called()

    def test_invalid_usage(self):
        for u in [None,{},dict(prompt_tokens=0,completion_tokens=0,total_tokens=0),dict(prompt_tokens=True,completion_tokens=1,total_tokens=2),dict(prompt_tokens=10,completion_tokens=1,total_tokens=10)]:
            self.assertIsNone(usage_fields({'usage':u}))

    def test_authorization_failure_no_reservation(self):
        key=self.task();m=self.client(key);m.config=dict(m.config,endpoint='https://example.org',local=False)
        with patch.object(Model,'_send') as send,self.assertRaises(ModelError):self.request(m)
        send.assert_not_called();self.assertFalse(self.ledger(key)['requests'])

    def test_task_execution_and_resume_are_budgeted(self):
        key=self.task(300000,reasoning_mode='linear')
        response=reply();response['choices'][0]['message']['content']=json.dumps(dict(claims=[],assumptions=[],open_questions=[]))
        with patch.object(Model,'_send',return_value=response) as send:
            r=self.app.tasks.run(key,2)
        self.assertEqual(r['stage'],2,r['error']);self.assertEqual(send.call_count,1)
        r=self.app.tasks.run(key);self.assertEqual(r['stage'],3);self.assertEqual(r['token_accounting']['reported_total'],125)

    def test_unsupported_transport_and_options_rejected(self):
        for bad in (True,0,-1,'1000',None):
            with self.assertRaises(ValueError):self.task(bad)
        with self.assertRaises(ValueError):self.app.tasks.create(dict(question='测试',token_budget=5000))
        self.app.configure({'model':{'transport':'dsh_account','name':'fixture'}})
        with self.assertRaises(ValueError):self.task()

    def test_real_loopback_http_obeys_cap(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading
        received=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                data=json.dumps(reply()).encode();self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def log_message(self,*args):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            self.app.configure({'model':{'endpoint':f'http://127.0.0.1:{server.server_port}/v1','name':'fixture'}})
            key=self.task(1500);m=self.client(key);self.request(m)
            self.assertEqual(len(received),1);self.assertEqual(received[0]['max_tokens'],self.ledger(key)['requests'][0]['max_output'])
            self.assertEqual(self.ledger(key)['reported_total'],125)
        finally:
            server.shutdown();server.server_close();worker.join()

    def test_equal_estimated_budget_pilot(self):
        from pathlib import Path
        from evaluation.token_budget_experiment import run
        from evaluation.compare_reasoning import pilot_cases
        from lex_harness.model import configuration
        settings=configuration({'endpoint':'http://127.0.0.1:7654/v1','name':'fixture'})
        root=Path(self.app.store.folder)/'experiment'
        response=reply();response['choices'][0]['message']['content']=json.dumps(dict(claims=[],assumptions=[],open_questions=[]))
        with patch.object(Model,'_send',return_value=response):self.assertEqual(run(root,settings,[pilot_cases()[0]],100000),1)
        case=pilot_cases()[0]['id'];manifest=json.loads((root/'manifest.json').read_text());self.assertEqual(manifest['cap_per_task'],100000)
        packet=json.loads((root/case/'blind-review.json').read_text());self.assertEqual({c['label'] for c in packet['candidates']},{'P1','P2'})
        for arm in ('graph','adaptive_graph'):
            r=json.loads((root/case/f'{arm}.json').read_text());a=r['token_accounting'];self.assertEqual(a['limit'],100000);self.assertGreater(a['known_reported_tokens'],0)
        with self.assertRaises(FileExistsError):run(root,settings,[pilot_cases()[0]],100000)
