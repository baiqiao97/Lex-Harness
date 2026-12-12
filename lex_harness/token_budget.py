"""Persistent opt-in HTTP chat request accounting. No tokenizer guarantee.

Reserve a deliberately conservative wire-byte proxy plus output allowance before
sending. Provider-reported usage is authoritative for reconciliation, not the
proxy. Ambiguous billing and provider overruns permanently fence further sends
for this task. Never save prompt contents, response contents or credentials here.
"""
import json
import time
from uuid import uuid4

from .store import encode, now

MIN_OUTPUT = 128
INPUT_MARGIN = 512
MAX_BUDGET = 10_000_000
RESERVED = 'token_request_reserved'
SETTLED = 'token_request_settled'


def validate_limit(value):
    if type(value) is not int or not 1 <= value <= MAX_BUDGET:
        raise ValueError('Token 预算须为 1 至 10000000 的整数。')
    return value


def usage_fields(response):
    u = response.get('usage') if isinstance(response, dict) else None
    keys = ('prompt_tokens', 'completion_tokens', 'total_tokens')
    if not isinstance(u, dict) or any(type(u.get(k)) is not int or u[k] < 0 for k in keys):
        return None
    if u['total_tokens'] != u['prompt_tokens'] + u['completion_tokens'] or u['prompt_tokens'] == 0:
        return None
    return {k: u[k] for k in keys}


def summarize(db, task_id, limit):
    requests = {}
    for row in db.execute('SELECT event,details FROM task_log WHERE task_id=? AND event IN (?,?) ORDER BY id',
                          (task_id, RESERVED, SETTLED)):
        entry = json.loads(row['details'])
        if row['event'] == RESERVED:
            requests[entry['id']] = dict(entry, status='pending', usage=None)
        else:
            requests[entry['id']].update(entry)
    recorded = sum(r['usage']['total_tokens'] for r in requests.values() if r['usage'] is not None)
    unresolved = sum(r['reserved_tokens'] for r in requests.values() if r['usage'] is None)
    stopped = any(r['status'] != 'settled' for r in requests.values())
    return dict(limit=limit, reported_total=recorded if not unresolved else None,
                known_reported_tokens=recorded, unresolved_reservation=unresolved,
                remaining_estimated=max(0, limit-recorded-unresolved), blocked=stopped,
                requests=list(requests.values()),
                accounting='provider usage; input reservation is wire UTF-8 bytes + 512, not a certified tokenizer bound')


class TaskBudget:
    def __init__(self, store, task_id, lease, limit):
        self.store, self.task_id, self.lease, self.limit = store, task_id, lease, validate_limit(limit)

    def _log(self, db, event, data):
        db.execute('INSERT INTO task_log(task_id,event,details,created) VALUES (?,?,?,?)',
                   (self.task_id, event, encode(data), now()))

    def reserve(self, payload):
        if payload.get('stream') is not False or type(payload.get('max_tokens')) is not int or payload['max_tokens'] < MIN_OUTPUT or payload.get('n', 1) != 1:
            raise ValueError('预算模式仅支持有输出上限的单候选非流式请求。')
        proxy = len(encode(payload).encode('utf-8')) + INPUT_MARGIN
        with self.store.session(write=True) as db:
            row = db.execute('SELECT lease,lease_until,options FROM tasks WHERE id=?', (self.task_id,)).fetchone()
            if not row or row['lease'] != self.lease or (row['lease_until'] or 0) <= time.time() or json.loads(row['options']).get('token_budget') != self.limit:
                raise ValueError('Token 预算任务租约或配置已变化。')
            s = summarize(db, self.task_id, self.limit)
            if s['blocked']:
                raise ValueError('存在未结算或异常用量，请核查账单后新建任务；不自动重试。')
            output = min(payload['max_tokens'], s['remaining_estimated']-proxy)
            if output < MIN_OUTPUT:
                raise ValueError('剩余 Token 预算不足以预留输入及最小输出。')
            key = uuid4().hex
            self._log(db, RESERVED, dict(id=key, input_proxy=proxy, max_output=output, reserved_tokens=proxy+output))
        return key, dict(payload, max_tokens=output)

    def finish(self, key, response=None):
        u = usage_fields(response)
        with self.store.session(write=True) as db:
            s = summarize(db, self.task_id, self.limit)
            r = next((r for r in s['requests'] if r['id']==key), None)
            if not r or r['status'] != 'pending':
                raise ValueError('Token 请求结算记录缺失或重复。')
            status = ('unknown' if u is None else 'overrun' if
                      u['prompt_tokens'] > r['input_proxy'] or u['completion_tokens'] > r['max_output'] or
                      s['known_reported_tokens'] + u['total_tokens'] > self.limit else 'settled')
            self._log(db, SETTLED, dict(id=key, status=status, usage=u))
        return status
