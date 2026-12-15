#!/usr/bin/env python3
"""P4 independent acceptance: real HTTP scenario against a running local demo.

Usage: python3 docs/verification/acceptance/run_acceptance.py [--base URL] [--db PATH]
Requires a server started on a CLEAN DB:
  python3 app.py --port 8853 --db var/p4-accept-20261214.sqlite
The script never starts/stops the server and never edits the DB directly
(except read-only schema inspection at the end).
"""
import argparse, csv, io, json, os, platform, sqlite3, subprocess, sys, time, urllib.error, urllib.request, http.cookiejar
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT / 'data' / 'sample'
RESULTS = Path(__file__).resolve().parent / 'results'
PASSWORD = 'demo-case13'

class Client:
    def __init__(self, base):
        self.base = base.rstrip('/')
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = ''
    def req(self, method, path, payload=None, csrf=None, headers=None):
        url = self.base + path
        data = None
        h = dict(headers or {})
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            h.setdefault('Content-Type', 'application/json')
        if csrf: h['X-CSRF-Token'] = csrf
        r = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with self.opener.open(r, timeout=20) as resp:
                raw = resp.read(); status = resp.status; hdrs = dict(resp.headers)
        except urllib.error.HTTPError as e:
            raw = e.read(); status = e.code; hdrs = dict(e.headers)
        ctype = hdrs.get('Content-Type', '')
        if 'application/json' in ctype:
            try: body = json.loads(raw.decode('utf-8'))
            except Exception: body = raw.decode('utf-8', 'replace')
        else:
            body = raw
        return status, hdrs, body
    def login(self, login):
        s, h, b = self.req('POST', '/api/login', {'login': login, 'password': PASSWORD})
        assert s == 200, (login, s, b)
        self.csrf = b['csrf']
        return b

def env_info():
    def sh(cmd):
        try: return subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL).strip()
        except Exception: return ''
    return {
        'timestamp_local': datetime.now().astimezone().isoformat(timespec='seconds'),
        'timestamp_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'os': sh('sw_vers -productName && sw_vers -productVersion') or platform.platform(),
        'arch': platform.machine(),
        'python': platform.python_version(),
        'sqlite': sqlite3.sqlite_version,
        'git_head': sh('git -C "' + str(ROOT) + '" rev-parse HEAD'),
        'git_head_time': sh('git -C "' + str(ROOT) + '" log -1 --format=%cI'),
        'git_branch': sh('git -C "' + str(ROOT) + '" branch --show-current'),
        'git_status_short': sh('git -C "' + str(ROOT) + '" status --short'),
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://127.0.0.1:8853')
    ap.add_argument('--db', default=str(ROOT / 'var' / 'p4-accept-20261214.sqlite'))
    ap.add_argument('--out', default='acceptance-api-2026-12-14')
    args = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    checks = []
    notes = []
    def add(cid, area, expected, actual, ok, evidence=''):
        checks.append({'id': cid, 'area': area, 'expected': expected, 'actual': actual,
                       'verdict': 'PASS' if ok else 'FAIL', 'evidence': evidence})
        print(('PASS' if ok else 'FAIL'), cid, area, '|', actual)

    env = env_info()
    M = Client(args.base); A = Client(args.base); X = Client(args.base)

    # --- A. Service and authentication ---
    s, h, b = X.req('GET', '/health')
    add('A1', 'health', 'status ok, mode local-demo, real_email=false',
        'HTTP %s, %s' % (s, b), s == 200 and b.get('real_email') is False and b.get('mode') == 'local-demo')
    s, h, b = X.req('GET', '/api/state')
    add('A2', 'auth', 'state without session -> 401', 'HTTP %s: %s' % (s, b), s == 401)
    s, h, b = X.req('POST', '/api/login', {'login': 'marketer', 'password': 'wrong'})
    add('A3', 'auth', 'wrong password -> 401', 'HTTP %s: %s' % (s, b), s == 401)
    s, h, b = X.req('POST', '/api/login', {'login': 'admin', 'password': PASSWORD}, headers={'Origin': 'https://unrelated.test'})
    add('A4', 'auth', 'cross-origin POST -> 403', 'HTTP %s: %s' % (s, b), s == 403)
    m = M.login('marketer')
    add('A5', 'auth', 'marketer login; role=marketer, csrf issued', 'role=%s, csrf=%s' % (m['role'], 'yes' if m['csrf'] else 'no'), m['role'] == 'marketer' and bool(m['csrf']))
    s, h, b = M.req('GET', '/api/me')
    add('A6', 'auth', '/api/me returns marketer', 'HTTP %s: %s' % (s, b), s == 200 and b.get('role') == 'marketer')

    # --- B. Clean DB state ---
    s, h, b = M.req('GET', '/api/state')
    st = b
    add('B1', 'seed/DB', 'clean DB: 101 clients, 100 consents, 3 templates, 0 campaigns',
        'clients=%s, consent_true=%s, templates=%s, campaigns=%s, delivery_log=%s' % (len(st['clients']), sum(c['consent_flag'] for c in st['clients']), len(st['templates']), len(st['campaigns']), len(st['delivery_log'])),
        len(st['clients']) == 101 and sum(c['consent_flag'] for c in st['clients']) == 100 and len(st['templates']) == 3 and len(st['campaigns']) == 0 and len(st['delivery_log']) == 0,
        'fresh DB path passed to --db; state from /api/state')
    tables = sorted(st.keys())
    add('B2', 'seed/DB', 'state exposes clients/templates/campaigns/delivery_log/audit_log/analytics_outcomes/analytics_templates',
        ', '.join(tables), all(k in tables for k in ('clients','templates','campaigns','delivery_log','audit_log','analytics_outcomes','analytics_templates')))

    # --- C. Import: bad rows, headers, counters, upsert ---
    bad = (SAMPLE / 'invalid' / 'bad_email.csv').read_text(encoding='utf-8-sig')
    s, h, b = M.req('POST', '/api/import', {'format': 'csv', 'content': bad}, csrf=M.csrf)
    add('C1', 'F-07/F-08 import error', 'bad_email.csv: accepted=0, counters 0, 1 error row 1 "Неверный e-mail", DB unchanged',
        'HTTP %s: %s' % (s, b), s == 200 and b.get('accepted') == 0 and b.get('created') == 0 and b.get('updated') == 0 and b.get('unchanged') == 0 and len(b.get('errors', [])) == 1 and b['errors'][0].get('row') == 1 and 'e-mail' in b['errors'][0].get('error', ''))
    st2 = M.req('GET', '/api/state')[2]
    add('C2', 'F-08 import error', 'rejected row is not stored', 'clients still %s' % len(st2['clients']), len(st2['clients']) == 101)
    dup = (SAMPLE / 'invalid' / 'duplicate_id.csv').read_text(encoding='utf-8-sig')
    s, h, b = M.req('POST', '/api/import', {'format': 'csv', 'content': dup}, csrf=M.csrf)
    add('C3', 'F-08 import error', 'duplicate client_id inside one file: both rows rejected',
        'HTTP %s: %s' % (s, b), s == 200 and b.get('accepted') == 0 and len(b.get('errors', [])) == 2)
    s, h, b = M.req('POST', '/api/import', {'format': 'csv', 'content': 'foo,bar\n1,2\n'}, csrf=M.csrf)
    st_h = M.req('GET', '/api/state')[2]
    add('C3b', 'F-08/P2 contract headers', 'CSV without required columns rejected as whole file (400), nothing written',
        'HTTP %s: %s; clients=%s' % (s, b, len(st_h['clients'])), s == 400 and 'колонок' in str(b.get('error', '')) and len(st_h['clients']) == 101)
    valid = (SAMPLE / 'clients.csv').read_text(encoding='utf-8-sig')
    s, h, b = M.req('POST', '/api/import', {'format': 'csv', 'content': valid}, csrf=M.csrf)
    add('C4', 'F-07/P2 import counters', 'clients.csv on seeded DB: accepted=101, created=0, updated=0, unchanged=101, errors=0',
        'HTTP %s: %s' % (s, b), s == 200 and b.get('accepted') == 101 and b.get('created') == 0 and b.get('updated') == 0 and b.get('unchanged') == 101 and b.get('errors') == [] and b.get('accepted') == b.get('created', 0) + b.get('updated', 0) + b.get('unchanged', 0))
    st3 = M.req('GET', '/api/state')[2]
    add('C5', 'F-07', 'storage still 101 clients after import',
        'clients=%s, consent_true=%s' % (len(st3['clients']), sum(c['consent_flag'] for c in st3['clients'])),
        len(st3['clients']) == 101 and sum(c['consent_flag'] for c in st3['clients']) == 100)
    c001_u0 = next(c for c in st3['clients'] if c['client_id'] == 'C001')['updated_at']
    t0 = time.perf_counter(); s, h, b = M.req('POST', '/api/import', {'format': 'csv', 'content': valid}, csrf=M.csrf); t_reimport = time.perf_counter() - t0
    st4 = M.req('GET', '/api/state')[2]
    c001_u1 = next(c for c in st4['clients'] if c['client_id'] == 'C001')['updated_at']
    add('C6', 'NFR-02/P2 idempotent import', 'repeat import: accepted=101, unchanged=101, created=0, updated=0; no duplicates; C001.updated_at NOT changed',
        'accepted=%s, created=%s, updated=%s, unchanged=%s, clients=%s, updated_at_same=%s, elapsed=%.3fs' % (b.get('accepted'), b.get('created'), b.get('updated'), b.get('unchanged'), len(st4['clients']), c001_u1 == c001_u0, t_reimport),
        b.get('accepted') == 101 and b.get('unchanged') == 101 and b.get('created') == 0 and b.get('updated') == 0 and len(st4['clients']) == 101 and c001_u1 == c001_u0)
    jrows = json.dumps([{'client_id': 'P4JSON', 'email': 'p4json@example.test', 'segment': 'p4json', 'consent_flag': False}])
    s, h, b = M.req('POST', '/api/import', {'format': 'json', 'content': jrows}, csrf=M.csrf)
    st5 = M.req('GET', '/api/state')[2]
    p4j = next((c for c in st5['clients'] if c['client_id'] == 'P4JSON'), None)
    add('C7', 'F-07 JSON/P2 counters', 'JSON import: accepted=1, created=1, updated=0, unchanged=0; consent_flag=false stored and not an error',
        'HTTP %s: %s; stored consent=%s' % (s, b, p4j['consent_flag'] if p4j else 'missing'),
        s == 200 and b.get('accepted') == 1 and b.get('created') == 1 and b.get('updated') == 0 and b.get('unchanged') == 0 and p4j is not None and p4j['consent_flag'] == 0)
    s, h, b = M.req('POST', '/api/import', {'format': 'json', 'content': '{bad'}, csrf=M.csrf)
    add('C8', 'F-08/NFR-06 broken file', 'malformed JSON rejected as whole file', 'HTTP %s: %s' % (s, b), s == 400 and 'разобрать' in str(b.get('error', '')))
    changed_csv = 'client_id,email,segment,consent_flag\nC001,c001-new@example.test,demo,true\n'
    before = next(c for c in M.req('GET', '/api/state')[2]['clients'] if c['client_id'] == 'C001')
    s, h, b = M.req('POST', '/api/import', {'format': 'csv', 'content': changed_csv}, csrf=M.csrf)
    after = next(c for c in M.req('GET', '/api/state')[2]['clients'] if c['client_id'] == 'C001')
    add('C9', 'P2 upsert counters', 'changed row (C001 new email): accepted=1, created=0, updated=1, unchanged=0; updated_at changes, email updated',
        'HTTP %s: %s; email=%s, updated_at_changed=%s' % (s, b, after['email'], after['updated_at'] != before['updated_at']),
        s == 200 and b.get('accepted') == 1 and b.get('created') == 0 and b.get('updated') == 1 and b.get('unchanged') == 0 and after['email'] == 'c001-new@example.test' and after['updated_at'] != before['updated_at'])
    s, h, b = M.req('POST', '/api/import', {'format': 'csv', 'content': valid}, csrf=M.csrf)
    after2 = next(c for c in M.req('GET', '/api/state')[2]['clients'] if c['client_id'] == 'C001')
    add('C10', 'P2 mixed counters', 'restore clients.csv: accepted=101 = updated=1 (C001) + unchanged=100; C001 email restored',
        'HTTP %s: %s; C001 email=%s' % (s, b, after2['email']),
        s == 200 and b.get('accepted') == 101 and b.get('created') == 0 and b.get('updated') == 1 and b.get('unchanged') == 100 and after2['email'] == 'demo1@example.test')

    # --- D. Consent ---
    s, h, b = M.req('POST', '/api/consent', {'client_id': 'C001', 'consent_flag': False}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    c001 = next(c for c in stc['clients'] if c['client_id'] == 'C001')
    add('D1', 'F-16 consent', 'revoke C001 -> consent_flag=false, consent_true=99',
        'HTTP %s: %s; C001 consent=%s' % (s, b, c001['consent_flag']), s == 200 and c001['consent_flag'] == 0)
    s, h, b = M.req('POST', '/api/consent', {'client_id': 'C001', 'consent_flag': True}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    add('D2', 'F-16 consent', 'restore C001 -> consent_true=100',
        'HTTP %s; consent_true=%s' % (s, sum(c['consent_flag'] for c in stc['clients'])),
        s == 200 and sum(c['consent_flag'] for c in stc['clients']) == 100)

    # --- E. Template: 4 blocks, settings, ready_at, audit, escaping ---
    blocks = [
        {'type': 'heading', 'content': 'Письмо P4: приёмка', 'color': '#227563', 'align': 'center', 'size': 32},
        {'type': 'text', 'content': 'Текст <script>alert(1)</script> для проверки экранирования', 'color': '#18364b', 'align': 'left', 'size': 18},
        {'type': 'image', 'content': 'Иллюстрация', 'url': 'http://127.0.0.1:8853/illustration.svg'},
        {'type': 'button', 'content': 'Открыть', 'url': 'https://example.test/landing'},
    ]
    s, h, b = M.req('POST', '/api/templates', {'name': '=P4 приёмка', 'blocks': blocks}, csrf=M.csrf)
    tpl_id = b.get('tpl_id')
    add('E1', 'F-01/F-05 template', 'template with 4 block types saved; ready=false initially',
        'HTTP %s: %s' % (s, b), s == 200 and bool(tpl_id))
    stt = M.req('GET', '/api/state')[2]
    tp = next(t for t in stt['templates'] if t['tpl_id'] == tpl_id)
    add('E2', 'F-02/F-05 template', 'blocks order/types/settings preserved in storage',
        'types=%s, heading color=%s, size=%s, align=%s, ready_at=%s' % ([x['type'] for x in tp['blocks']], tp['blocks'][0]['color'], tp['blocks'][0]['size'], tp['blocks'][0]['align'], tp['ready_at']),
        [x['type'] for x in tp['blocks']] == ['heading','text','image','button'] and tp['blocks'][0]['color'] == '#227563' and tp['blocks'][0]['size'] == 32 and tp['blocks'][0]['align'] == 'center' and tp['ready_at'] is None)
    add('E3', 'NFR-03 escaping', 'stored html_body escapes <script> (no raw script tag)',
        'script_tag_in_html=%s; escaped=%s' % ('<script>' in tp['html_body'], '&lt;script&gt;' in tp['html_body']),
        '<script>' not in tp['html_body'] and '&lt;script&gt;' in tp['html_body'])
    s, h, b = M.req('POST', '/api/templates', {'tpl_id': tpl_id, 'name': '=P4 приёмка', 'blocks': blocks, 'ready': True}, csrf=M.csrf)
    stt = M.req('GET', '/api/state')[2]
    tp = next(t for t in stt['templates'] if t['tpl_id'] == tpl_id)
    ready1 = tp['ready_at']
    add('E4', 'F-18/F-06 template', 'ready save sets ready_at; updated_at >= created_at; audit recorded',
        'ready_at=%s, updated_at=%s, audit_actions=%s' % (tp['ready_at'], tp['updated_at'], [a['action'] for a in stt['audit_log'] if a['entity_id'] == tpl_id]),
        s == 200 and tp['ready_at'] is not None and tp['updated_at'] >= tp['created_at'] and any(a['action'] == 'save_template' and a['entity_id'] == tpl_id for a in stt['audit_log']))
    blocks2 = [dict(blocks[0], content='Письмо P4: приёмка (изм.)')] + blocks[1:]
    s, h, b = M.req('POST', '/api/templates', {'tpl_id': tpl_id, 'name': '=P4 приёмка', 'blocks': blocks2, 'ready': True}, csrf=M.csrf)
    stt = M.req('GET', '/api/state')[2]
    tp = next(t for t in stt['templates'] if t['tpl_id'] == tpl_id)
    add('E5', 'F-18 ready_at kept', 'ready_at and created_at preserved after later edits; updated_at >= ready_at',
        'ready_at same=%s, created_at=%s, updated_at=%s' % (tp['ready_at'] == ready1, tp['created_at'], tp['updated_at']),
        tp['ready_at'] == ready1 and tp['created_at'] <= tp['ready_at'] and tp['updated_at'] >= tp['ready_at'])
    def parse(ts): return datetime.fromisoformat(ts)
    auto_min = (parse(ready1) - parse(tp['created_at'])).total_seconds() / 60
    notes.append({'id': 'N1', 'topic': 'F-18 automated timestamp delta', 'text': 'created_at→ready_at delta = %.4f min, measured between two HTTP calls by the acceptance script. This is an automated measurement, NOT a human user benchmark; 5 human measurements (target <=10 min) remain unconfirmed.' % auto_min})
    s, h, b = M.req('POST', '/api/templates', {'name': 'bad', 'blocks': [{'type': 'button', 'content': 'X', 'url': 'javascript:alert(1)'}]}, csrf=M.csrf)
    add('E7', 'NFR-03 link validation', 'javascript: URL rejected', 'HTTP %s: %s' % (s, b), s == 400 and 'http' in str(b.get('error', '')))
    s, h, b = M.req('POST', '/api/templates', {'name': 'bad', 'blocks': [{'type': 'script', 'content': 'X'}]}, csrf=M.csrf)
    add('E8', 'F-01 validation', 'unknown block type rejected', 'HTTP %s: %s' % (s, b), s == 400)

    # --- F. Campaigns, run, idempotency, statuses, KPI ---
    s, h, b = M.req('POST', '/api/campaigns', {'tpl_id': tpl_id, 'segment': 'demo'}, csrf=M.csrf)
    camp = b.get('camp_id')
    stc = M.req('GET', '/api/state')[2]
    cp = next(c for c in stc['campaigns'] if c['camp_id'] == camp)
    add('F1', 'F-10/F-11 campaign', 'campaign created in draft; no results yet -> success_rate null',
        'HTTP %s: %s; status=%s, sent/failed/queued=%s/%s/%s, success_rate=%s' % (s, b, cp['status'], cp['sent'], cp['failed'], cp['queued'], cp['success_rate']),
        s == 200 and cp['status'] == 'draft' and cp['sent'] == 0 and cp['failed'] == 0 and cp['queued'] == 0 and cp['success_rate'] is None)
    s, h, b = M.req('POST', '/api/campaigns', {'tpl_id': 'T999', 'segment': 'demo'}, csrf=M.csrf)
    add('F2', 'F-10 campaign', 'missing template rejected', 'HTTP %s: %s' % (s, b), s == 400 and 'не найден' in str(b.get('error', '')))
    s, h, b = M.req('POST', '/mail/send', {'camp_id': camp, 'client_id': 'C001', 'request_id': 'p4-draft-send'}, csrf=M.csrf)
    st_d = M.req('GET', '/api/state')[2]
    add('F2b', 'P2 contract: new attempts only in processing', '/mail/send on draft campaign -> 409, no attempt written',
        'HTTP %s: %s; log rows=%s' % (s, b, len(st_d['delivery_log'])),
        s == 409 and 'обработки' in str(b.get('error', '')) and len(st_d['delivery_log']) == 0)
    run_key = 'p4-run-20261214'
    t0 = time.perf_counter(); s, h, b = M.req('POST', '/api/run', {'camp_id': camp, 'request_id': run_key}, csrf=M.csrf); t_run = time.perf_counter() - t0
    stc = M.req('GET', '/api/state')[2]
    cp = next(c for c in stc['campaigns'] if c['camp_id'] == camp)
    log_c = [x for x in stc['delivery_log'] if x['camp_id'] == camp]
    add('F3', 'F-11/F-12/F-17/F-19 run', 'run finishes: finished, 99 sent, 1 failed, 0 queued, success_rate=0.99; 100 attempts',
        'HTTP %s: %s; status=%s, sent/failed/queued=%s/%s/%s, rate=%s, attempts=%s, run_elapsed=%.3fs' % (s, b, cp['status'], cp['sent'], cp['failed'], cp['queued'], cp['success_rate'], len(log_c), t_run),
        s == 200 and cp['status'] == 'finished' and (cp['sent'], cp['failed'], cp['queued'], cp['success_rate']) == (99, 1, 0, 0.99) and len(log_c) == 100)
    elapsed_ok = t_run < 3.0
    add('F4', 'NFR-01 timing (automated)', 'queue + mock run for 100 recipients < 3 s (automated wall clock)',
        'elapsed=%.3fs (<3s -> %s); automated, not a human benchmark' % (t_run, elapsed_ok), elapsed_ok)
    c100 = next((x for x in log_c if x['client_id'] == 'C100'), None)
    c101 = next((x for x in log_c if x['client_id'] == '101'), None)
    c101 = next((x for x in log_c if x['client_id'] == 'C101'), None)
    add('F5', 'F-12/F-13/F-09 outcomes', 'C100 recorded failed with error; opt-out C101 not in log; log has request_id/ts',
        'C100 status=%s, error=%s; C101 in log=%s; fields=%s' % (c100['status'] if c100 else 'missing', c100['error'] if c100 else '-', c101 is not None, sorted(c100.keys()) if c100 else []),
        c100 is not None and c100['status'] == 'failed' and 'C100' in (c100['error'] or '') and c101 is None and {'request_id','ts','status','client_id'} <= set(c100.keys()))
    s, h, b = M.req('POST', '/api/run', {'camp_id': camp, 'request_id': run_key}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    log_c2 = [x for x in stc['delivery_log'] if x['camp_id'] == camp]
    add('F6', 'F-14 idempotency', 'repeat run with same request_id -> replayed=true, no new attempts',
        'HTTP %s: %s; attempts=%s (was 100)' % (s, b, len(log_c2)), s == 200 and b.get('replayed') is True and len(log_c2) == 100)
    s, h, b = M.req('POST', '/api/run', {'camp_id': camp, 'request_id': 'p4-run-second-key'}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    log_c3 = [x for x in stc['delivery_log'] if x['camp_id'] == camp]
    add('F7', 'F-11/F-14 idempotency', 'second run with new key on finished campaign rejected (409), no new attempts',
        'HTTP %s: %s; attempts=%s' % (s, b, len(log_c3)), s == 409 and 'обработана' in str(b.get('error', '')) and len(log_c3) == 100)
    saved_key = run_key + ':C001'
    saved = next((x for x in log_c3 if x['request_id'] == saved_key), None)
    s, h, b = M.req('POST', '/mail/send', {'camp_id': camp, 'client_id': 'C001', 'request_id': saved_key}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    log_c4 = [x for x in stc['delivery_log'] if x['camp_id'] == camp]
    add('F8', 'P2/F-14 replay saved request_id after finished', 'repeat saved request_id after finished -> 200, same log_id, no new attempt',
        'HTTP %s: %s; saved log_id=%s; attempts=%s' % (s, b, saved['log_id'] if saved else None, len(log_c4)),
        s == 200 and saved is not None and b.get('log_id') == saved['log_id'] and b.get('status') == 'sent' and len(log_c4) == 100)
    s, h, b = M.req('POST', '/mail/send', {'camp_id': camp, 'client_id': 'C002', 'request_id': saved_key}, csrf=M.csrf)
    add('F9', 'F-14 payload conflict', 'saved request_id with different client -> 409', 'HTTP %s: %s' % (s, b), s == 409 and 'использован' in str(b.get('error', '')))
    s, h, b = M.req('POST', '/mail/send', {'camp_id': camp, 'client_id': 'C002', 'request_id': 'p4-new-after-finished'}, csrf=M.csrf)
    add('F10', 'P2 contract: attempts only in processing', 'new request_id on finished campaign -> 409 "только во время обработки", no new attempt',
        'HTTP %s: %s' % (s, b), s == 409 and 'обработки' in str(b.get('error', '')))
    M.req('POST', '/api/consent', {'client_id': 'C001', 'consent_flag': False}, csrf=M.csrf)
    s_new, _, b_new = M.req('POST', '/mail/send', {'camp_id': camp, 'client_id': 'C001', 'request_id': 'p4-new-key-after-revoke'}, csrf=M.csrf)
    s_old, _, b_old = M.req('POST', '/mail/send', {'camp_id': camp, 'client_id': 'C001', 'request_id': saved_key}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    log_c5 = [x for x in stc['delivery_log'] if x['camp_id'] == camp and x['client_id'] == 'C001']
    add('F11', 'F-16 consent + P2 guard', 'after finished and consent revoke: new key -> 409 (processing guard); old saved key -> 200 sent; C001 history unchanged (1 row)',
        'new key HTTP %s: %s; old key HTTP %s status=%s log_id=%s; C001 log rows=%s' % (s_new, b_new, s_old, b_old.get('status'), b_old.get('log_id'), len(log_c5)),
        s_new == 409 and 'обработки' in str(b_new.get('error', '')) and s_old == 200 and b_old.get('status') == 'sent' and len(log_c5) == 1)
    M.req('POST', '/api/consent', {'client_id': 'C001', 'consent_flag': True}, csrf=M.csrf)
    s, h, b = M.req('POST', '/api/campaigns', {'tpl_id': tpl_id, 'segment': 'empty'}, csrf=M.csrf)
    empty_camp = b.get('camp_id')
    s, h, b = M.req('POST', '/api/run', {'camp_id': empty_camp, 'request_id': 'p4-empty-run'}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    ec = next(c for c in stc['campaigns'] if c['camp_id'] == empty_camp)
    add('F12', 'F-10/NFR-06 empty segment', 'run on empty segment rejected with clear error; campaign stays draft',
        'HTTP %s: %s; status=%s' % (s, b, ec['status']), s == 400 and 'нет клиентов' in str(b.get('error', '')) and ec['status'] == 'draft')
    s, h, b = M.req('POST', '/mail/send', {'camp_id': empty_camp, 'client_id': 'C001', 'request_id': 'p4-empty-draft-send'}, csrf=M.csrf)
    stc = M.req('GET', '/api/state')[2]
    add('F13', 'P2 contract: draft attempts rejected', '/mail/send on empty draft campaign -> 409; no attempt written',
        'HTTP %s: %s; log rows=%s' % (s, b, len(stc['delivery_log'])), s == 409 and 'обработки' in str(b.get('error', '')) and len(stc['delivery_log']) == 100)
    stc = M.req('GET', '/api/state')[2]
    actions = sorted(set(a['action'] for a in stc['audit_log']))
    add('F14', 'audit', 'audit_log records import_clients, save_template, create_campaign, run_campaign, mock_send, update_consent',
        'actions=%s' % actions, {'import_clients','save_template','create_campaign','run_campaign','mock_send','update_consent'} <= set(actions))
    notes.append({'id': 'N2', 'topic': 'F-11 partial (P2)', 'text': 'app.py has TRANSITIONS: draft→{scheduled,processing}, scheduled→processing, processing→{finished,failed}; HTTP/UI scenario exercises only draft→processing→finished. scheduled/failed are never set by API/UI; retries (F-15) and scheduler (F-25) are absent. F-11 remains PARTIAL.'})
    notes.append({'id': 'N3', 'topic': 'F-13 partial', 'text': 'delivery_log statuses are sent/failed only; queued is never written (synchronous mock); KPI queued=0. F-13 remains PARTIAL.'})
    notes.append({'id': 'N4', 'topic': 'F-16 nuance (HTTP vs unit)', 'text': 'In HTTP, new attempts are only possible while processing, and /api/run is synchronous, so a revoked-consent new attempt cannot be triggered over HTTP after finish (it returns 409 processing guard). The consent rule itself is covered by unit test test_revoked_consent_blocks_retry_but_not_history (77 tests OK) and the processing-state tests; HTTP acceptance verifies that saved request_id still returns the old result after finished and C001 history stays 1 row.'})

    # --- G. CSV exports ---
    s, h, b = M.req('GET', '/api/export/kpi.csv')
    text = b.decode('utf-8-sig') if isinstance(b, bytes) else ''
    rows = list(csv.DictReader(io.StringIO(text)))
    row = next((r for r in rows if r['camp_id'] == camp), None)
    add('G1', 'F-19/F-20 KPI CSV', 'kpi.csv (UTF-8 BOM): row for campaign has 99,1,0,0.99',
        'bytes=%s, bom=%s, row=%s' % (len(b) if isinstance(b, bytes) else '-', b[:3] == b'\xef\xbb\xbf' if isinstance(b, bytes) else '-', row),
        isinstance(b, bytes) and b[:3] == b'\xef\xbb\xbf' and row is not None and (row['sent'], row['failed'], row['queued'], row['success_rate']) == ('99', '1', '0', '0.99'))
    s, h, b = M.req('GET', '/api/export/log.csv')
    text = b.decode('utf-8-sig')
    rows = list(csv.DictReader(io.StringIO(text)))
    camp_rows = [r for r in rows if r['camp_id'] == camp]
    distinct_clients = set(r['client_id'] for r in camp_rows)
    add('G2', 'F-20 journal CSV', 'log.csv (UTF-8 BOM): 100 run attempts, 100 distinct recipients (no new attempts after finished); C100 failed; fields per F-20',
        'bom=%s, rows=%s, campaign_rows=%s, distinct_recipients=%s, columns=%s, c100=%s' % (b[:3] == b'\xef\xbb\xbf', len(rows), len(camp_rows), len(distinct_clients), list(rows[0].keys()) if rows else [], next(({'status': r['status'], 'error': r['error']} for r in rows if r['client_id'] == 'C100'), None)),
        b[:3] == b'\xef\xbb\xbf' and len(rows) == 100 and len(camp_rows) == 100 and len(distinct_clients) == 100 and {'camp_id','client_id','status','ts','error'} <= set(rows[0].keys()) and any(r['client_id'] == 'C100' and r['status'] == 'failed' for r in rows))
    s, h, b = M.req('GET', '/api/export/templates.csv')
    text = b.decode('utf-8-sig')
    rows = list(csv.DictReader(io.StringIO(text)))
    prow = next((r for r in rows if r['tpl_id'] == tpl_id), None)
    add('G3', 'F-18/F-20 templates CSV', 'templates.csv: ready_at and minutes present for ready template',
        'rows=%s, row=%s' % (len(rows), prow), s == 200 and prow is not None and prow['ready_at'] != '' and float(prow['minutes']) >= 0)
    p4row = next((r for r in rows if r['name'] == "'=P4 приёмка"), None)
    add('G4', 'NFR-03 CSV formula quarantine', 'template name starting with "=" is exported neutralized (leading apostrophe)',
        'found neutralized row=%s; raw_unquoted_=P4 in csv=%s' % (p4row is not None, ',=P4' in text), p4row is not None)

    # --- H. Analyst read-only ---
    a = A.login('analyst')
    add('H1', 'F-22 analyst', 'analyst login role=analyst', 'role=%s' % a['role'], a['role'] == 'analyst')
    s, h, b = A.req('GET', '/api/state')
    add('H2', 'F-22 analyst', 'analyst can read state', 'HTTP %s, campaigns=%s' % (s, len(b.get('campaigns', []))), s == 200 and len(b.get('campaigns', [])) >= 2)
    writes = [
        ('H3', 'POST /api/campaigns', '/api/campaigns', {'tpl_id': tpl_id, 'segment': 'demo'}),
        ('H4', 'POST /api/import', '/api/import', {'format': 'csv', 'content': valid}),
        ('H5', 'POST /api/templates', '/api/templates', {'name': 'X', 'blocks': blocks}),
        ('H6', 'POST /api/consent', '/api/consent', {'client_id': 'C001', 'consent_flag': False}),
        ('H7', 'POST /api/run', '/api/run', {'camp_id': camp, 'request_id': 'analyst-run'}),
        ('H8', 'POST /mail/send', '/mail/send', {'camp_id': camp, 'client_id': 'C002', 'request_id': 'analyst-send'}),
    ]
    for cid, label, path, payload in writes:
        s, h, b = A.req('POST', path, payload, csrf=A.csrf)
        add(cid, 'F-22 analyst read-only', label + ' -> 403 "только чтение"', 'HTTP %s: %s' % (s, b), s == 403 and 'чтение' in str(b.get('error', '')))
    for cid, path in [('H9', '/api/export/kpi.csv'), ('H10', '/api/export/log.csv'), ('H11', '/api/export/templates.csv')]:
        s, h, b = A.req('GET', path)
        add(cid, 'F-22 analyst read', 'analyst can download ' + path, 'HTTP %s, bytes=%s' % (s, len(b) if isinstance(b, (bytes, str)) else '-'), s == 200)
    st_final = A.req('GET', '/api/state')[2]
    add('H12', 'F-22 analyst read-only', 'analyst write attempts produced no state changes',
        'campaigns=%s, clients=%s, templates=%s, log=%s' % (len(st_final['campaigns']), len(st_final['clients']), len(st_final['templates']), len(st_final['delivery_log'])),
        len(st_final['campaigns']) == 2 and len(st_final['clients']) == 102 and len(st_final['templates']) == 4 and len(st_final['delivery_log']) == 100)

    # --- I. CSRF / Origin / logout ---
    s, h, b = M.req('POST', '/api/campaigns', {'tpl_id': tpl_id, 'segment': 'demo'})
    add('I1', 'NFR-03 CSRF', 'POST without X-CSRF-Token -> 403', 'HTTP %s: %s' % (s, b), s == 403)
    s, h, b = M.req('POST', '/api/campaigns', {'tpl_id': tpl_id, 'segment': 'demo'}, csrf=M.csrf, headers={'Origin': 'https://evil.test'})
    add('I2', 'NFR-03 Origin', 'POST with foreign Origin -> 403', 'HTTP %s: %s' % (s, b), s == 403)
    s, h, b = X.req('GET', '/api/state', headers={'Host': 'evil.test'})
    add('I3', 'NFR-03 Host', 'foreign Host header -> 403', 'HTTP %s: %s' % (s, b), s == 403)
    s, h, b = M.req('POST', '/api/logout', {}, csrf=M.csrf)
    s2, h2, b2 = M.req('GET', '/api/me')
    add('I4', 'auth', 'logout invalidates session', 'logout HTTP %s; /api/me after HTTP %s: %s' % (s, s2, b2), s == 200 and s2 == 401)

    # --- J. SQLite schema (read-only) ---
    db = sqlite3.connect('file:' + args.db + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    tabs = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    views = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='view' ORDER BY name")]
    fks = {}
    for t in ('campaigns', 'delivery_log'):
        fks[t] = [(r['from'], r['table'], r['to']) for r in db.execute('PRAGMA foreign_key_list(' + t + ')')]
    uniq_indexes = [r[1] for r in db.execute('PRAGMA index_list(delivery_log)') if r[2] == 1]
    uniq = []
    for ix in uniq_indexes:
        cols = [r[2] for r in db.execute('PRAGMA index_info(' + ix + ')')]
        uniq.extend(cols)
    db.close()
    add('J1', 'DR-01 schema', 'tables users, sessions, clients, templates, campaigns, delivery_log, audit_log; views analytics_outcomes, analytics_templates',
        'tables=%s; views=%s' % (tabs, views), tabs == ['audit_log','campaigns','clients','delivery_log','sessions','templates','users'] and views == ['analytics_outcomes','analytics_templates'])
    add('J2', 'DR-01 constraints', 'FK campaigns.tpl_id->templates; delivery_log.camp_id->campaigns, client_id->clients; UNIQUE request_id',
        'fks=%s; unique_columns=%s' % (fks, uniq), fks['campaigns'] == [('tpl_id','templates','tpl_id')] and ('request_id' in uniq))

    # --- summary ---
    passed = sum(1 for c in checks if c['verdict'] == 'PASS')
    failed = [c['id'] for c in checks if c['verdict'] == 'FAIL']
    summary = {'total': len(checks), 'passed': passed, 'failed': failed, 'env': env,
               'server': {'base': args.base, 'db': args.db, 'log': '/tmp/p4-server.log'},
               'timings_automated': {'run_100_recipients_s': round(t_run, 3), 'reimport_s': round(t_reimport, 3), 'auto_template_minutes': round(auto_min, 4)},
               'notes': notes, 'checks': checks}
    out = RESULTS / (args.out + '.json')
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = ['# P4 — независимая приёмка (API/HTTP), ' + env['timestamp_local'], '',
             'Сборка: ' + env['git_head'] + ' (' + env['git_branch'] + '); рабочее дерево на момент прогона: ' + (env['git_status_short'] or 'чистое') + '; время HEAD ' + env['git_head_time'] + '.',
             'Среда: ' + env['os'] + ' / ' + env['arch'] + ', Python ' + env['python'] + ', SQLite ' + env['sqlite'] + '.',
             'Сервер: ' + args.base + ', чистая БД ' + args.db + '.',
             '', 'Итог: **' + str(passed) + '/' + str(len(checks)) + ' PASS**, FAIL: ' + (', '.join(failed) if failed else 'нет') + '.',
             '', '| ID | Область | Ожидание | Факт | Вердикт |', '| --- | --- | --- | --- | --- |']
    esc = lambda s: str(s).replace('|', chr(92) + '|').replace(chr(10), ' ')
    for c in checks:
        lines.append('| ' + c['id'] + ' | ' + esc(c['area']) + ' | ' + esc(c['expected']) + ' | ' + esc(c['actual']) + ' | ' + c['verdict'] + ' |')
    lines += ['', '## Наблюдения и оговорки', '']
    for n in notes:
        lines.append('- **' + n['id'] + ' (' + n['topic'] + '):** ' + n['text'])
    (RESULTS / (args.out + '.md')).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\nSUMMARY', passed, '/', len(checks), 'FAIL:', failed)
    print('auto_minutes', round(auto_min, 4), 'run_s', round(t_run, 3))
    print('saved', out)
    return 0 if not failed else 1

if __name__ == '__main__':
    sys.exit(main())
