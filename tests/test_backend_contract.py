import csv
import http.client
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path

import app

BOM = b'\xef\xbb\xbf'
KPI_HEADER = ['camp_id', 'segment', 'sent', 'failed', 'queued', 'success_rate']
TEMPLATES_HEADER = ['tpl_id', 'name', 'created_at', 'ready_at', 'minutes']
LOG_HEADER = ['camp_id', 'client_id', 'status', 'ts', 'error', 'request_id']


class ExportContractTests(unittest.TestCase):
    def setUp(self):
        # Свежая БД и сервер на каждый тест: имена запусков и импорт не должны
        # протекать между проверками.
        self.tmp = tempfile.TemporaryDirectory()
        self.store = app.Store(Path(self.tmp.name) / 'http.sqlite')
        self.store.seed()
        self.httpd = app.server(self.store, 0)
        self.port = self.httpd.server_port
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def request(self, path, payload=None, cookie=None, csrf=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port)
        headers = {}
        if payload is not None:
            headers['Content-Type'] = 'application/json'
        if cookie:
            headers['Cookie'] = cookie
        if csrf:
            headers['X-CSRF-Token'] = csrf
        conn.request('POST' if payload is not None else 'GET', path,
                     json.dumps(payload) if payload is not None else None, headers)
        response = conn.getresponse()
        data = response.read()
        result = (response.status, dict(response.getheaders()), data)
        conn.close()
        return result

    def login(self, role='marketer'):
        status, headers, body = self.request('/api/login', dict(login=role, password='demo-case13'))
        self.assertEqual(status, 200)
        return headers['Set-Cookie'].split(';')[0], json.loads(body)['csrf']

    def new_campaign(self, cookie, csrf, segment='demo'):
        status, _, body = self.request('/api/campaigns', dict(tpl_id='T1', segment=segment), cookie, csrf)
        self.assertEqual(status, 200)
        return json.loads(body)['camp_id']

    def run_campaign(self, cookie, csrf, camp_id, request_id):
        status, _, _ = self.request('/api/run', dict(camp_id=camp_id, request_id=request_id), cookie, csrf)
        self.assertEqual(status, 200)

    def exported(self, path, cookie):
        status, headers, body = self.request(path, cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn('text/csv', headers['Content-Type'])
        self.assertTrue(body.startswith(BOM), 'CSV обязан начинаться с UTF-8 BOM')
        return list(csv.reader(io.StringIO(body.decode('utf-8-sig'))))

    def test_export_requires_session(self):
        for path in ('/api/export/kpi.csv', '/api/export/templates.csv', '/api/export/log.csv'):
            self.assertEqual(self.request(path)[0], 401)

    def test_analyst_can_read_exports_without_csrf(self):
        cookie = self.login('analyst')[0]
        for path in ('/api/export/kpi.csv', '/api/export/templates.csv', '/api/export/log.csv'):
            self.assertEqual(self.request(path, cookie=cookie)[0], 200)

    def test_kpi_csv_header_and_control_values(self):
        cookie, csrf = self.login()
        camp_id = self.new_campaign(cookie, csrf)
        self.run_campaign(cookie, csrf, camp_id, 'kpi-run')
        rows = self.exported('/api/export/kpi.csv', cookie)
        self.assertEqual(rows[0], KPI_HEADER)
        row = next(r for r in rows if r[0] == camp_id)
        self.assertEqual(row[1:], ['demo', '99', '1', '0', '0.99'])

    def test_kpi_csv_without_outcomes_has_empty_rate(self):
        cookie, csrf = self.login()
        camp_id = self.new_campaign(cookie, csrf)
        rows = self.exported('/api/export/kpi.csv', cookie)
        row = next(r for r in rows if r[0] == camp_id)
        self.assertEqual(row[1:], ['demo', '0', '0', '0', ''])

    def test_templates_csv_empty_and_filled_readiness(self):
        cookie, csrf = self.login()
        status, _, body = self.request('/api/templates', dict(name='Черновик CSV', blocks=[dict(type='text', content='x')]), cookie, csrf)
        self.assertEqual(status, 200)
        draft = json.loads(body)['tpl_id']
        rows = self.exported('/api/export/templates.csv', cookie)
        self.assertEqual(rows[0], TEMPLATES_HEADER)
        row = next(r for r in rows if r[0] == draft)
        self.assertEqual((row[3], row[4]), ('', ''))
        self.request('/api/templates', dict(tpl_id=draft, name='Готовый CSV', blocks=[dict(type='text', content='x')], ready=True), cookie, csrf)
        rows = self.exported('/api/export/templates.csv', cookie)
        row = next(r for r in rows if r[0] == draft)
        self.assertTrue(row[3])
        self.assertGreaterEqual(float(row[4]), 0)

    def test_log_csv_columns_and_row_count(self):
        cookie, csrf = self.login()
        camp_id = self.new_campaign(cookie, csrf)
        self.run_campaign(cookie, csrf, camp_id, 'log-run')
        rows = self.exported('/api/export/log.csv', cookie)
        self.assertEqual(rows[0], LOG_HEADER)
        mine = [r for r in rows[1:] if r[0] == camp_id]
        self.assertEqual(len(mine), 100)
        self.assertEqual(sum(1 for r in mine if r[2] == 'failed'), 1)
        self.assertTrue(all(r[5] for r in mine))

    def test_export_quarantines_spreadsheet_formulas(self):
        cookie, csrf = self.login()
        self.request('/api/templates', dict(name='=SUM(A1)', blocks=[dict(type='text', content='x')]), cookie, csrf)
        rows = self.exported('/api/export/templates.csv', cookie)
        names = [r[1] for r in rows[1:]]
        self.assertIn("'=SUM(A1)", names)

    def test_new_attempt_via_http_on_draft_is_rejected(self):
        cookie, csrf = self.login()
        camp_id = self.new_campaign(cookie, csrf)
        status, _, body = self.request('/mail/send', dict(camp_id=camp_id, client_id='C001', request_id='http-draft'), cookie, csrf)
        self.assertEqual(status, 409)
        self.assertIn('обработк', json.loads(body)['error'])

    def test_new_attempt_via_http_after_finished_is_rejected(self):
        cookie, csrf = self.login()
        camp_id = self.new_campaign(cookie, csrf)
        self.run_campaign(cookie, csrf, camp_id, 'http-run')
        status, _, _ = self.request('/mail/send', dict(camp_id=camp_id, client_id='C001', request_id='http-late'), cookie, csrf)
        self.assertEqual(status, 409)

    def test_replay_via_http_after_finished_returns_saved_result(self):
        cookie, csrf = self.login()
        camp_id = self.new_campaign(cookie, csrf)
        self.run_campaign(cookie, csrf, camp_id, 'http-run')
        status, _, body = self.request('/mail/send', dict(camp_id=camp_id, client_id='C001', request_id='http-run:C001'), cookie, csrf)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['status'], 'sent')

    def test_import_counters_over_http(self):
        cookie, csrf = self.login()
        content = 'client_id,email,segment,consent_flag\nH1,h1@example.test,demo,true\n'
        status, _, body = self.request('/api/import', dict(format='csv', content=content), cookie, csrf)
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual((result['created'], result['updated'], result['unchanged']), (1, 0, 0))
        status, _, body = self.request('/api/import', dict(format='csv', content=content), cookie, csrf)
        self.assertEqual(json.loads(body)['unchanged'], 1)

    def test_import_without_headers_over_http_returns_400(self):
        cookie, csrf = self.login()
        status, _, body = self.request('/api/import', dict(format='csv', content='client_id,email\nX,x@example.test\n'), cookie, csrf)
        self.assertEqual(status, 400)
        self.assertIn('колонок', json.loads(body)['error'])


if __name__ == '__main__':
    unittest.main()
