import concurrent.futures
import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
import app

MARKETER={'login':'marketer','role':'marketer'}
ANALYST={'login':'analyst','role':'analyst'}
BLOCKS=[{'type':'heading','content':'Привет'}, {'type':'text','content':'Текст'}, {'type':'image','content':'Фото','url':'https://example.test/a.png'}, {'type':'button','content':'Открыть','url':'https://example.test'}]


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=app.Store(Path(self.tmp.name)/'test.sqlite');self.store.seed()

    def tearDown(self):self.tmp.cleanup()

    def campaign(self,segment='demo'):return self.store.campaign(MARKETER,'T1',segment)['camp_id']

    def processing(self,camp_id):
        """Переводит кампанию в processing: новые попытки разрешены только там."""
        with self.store.connect() as db:db.execute("UPDATE campaigns SET status='processing' WHERE camp_id=?",(camp_id,))
        return camp_id

    def client_import(self,rows):return self.store.import_clients(MARKETER,'json',json.dumps(rows))

    def test_seed_has_100_consents_and_one_opt_out(self):
        rows=self.store.state()['clients'];self.assertEqual(len(rows),101);self.assertEqual(sum(r['consent_flag'] for r in rows),100)

    def test_login_has_role_and_session(self):
        actor,token=self.store.login('marketer','demo-case13');self.assertEqual(self.store.actor(token)['role'],'marketer');self.assertTrue(actor['csrf'])

    def test_wrong_password_is_rejected(self):
        with self.assertRaises(app.Problem):self.store.login('marketer','wrong')

    def test_unknown_user_is_rejected(self):
        with self.assertRaises(app.Problem):self.store.login('missing','wrong')

    def test_analyst_cannot_save(self):
        with self.assertRaises(app.Problem):self.store.template(ANALYST,dict(name='X',blocks=BLOCKS))

    def test_all_four_blocks_survive_reopening(self):
        tid=self.store.template(MARKETER,dict(name='Тест',blocks=BLOCKS))['tpl_id']
        t=next(t for t in self.store.state()['templates'] if t['tpl_id']==tid);self.assertEqual([b['type'] for b in t['blocks']],['heading','text','image','button'])

    def test_html_script_is_escaped(self):
        result=app.render_html([dict(type='text',content='<script>alert(1)</script>')]);self.assertNotIn('<script>',result);self.assertIn('&lt;script&gt;',result)

    def test_javascript_url_is_rejected(self):
        with self.assertRaises(app.Problem):app.render_html([dict(type='button',content='X',url='javascript:alert(1)')])

    def test_invalid_style_is_rejected(self):
        with self.assertRaises(app.Problem):app.clean_blocks([dict(type='text',content='X',color='red;position:fixed')])

    def test_unknown_block_is_rejected(self):
        with self.assertRaises(app.Problem):app.clean_blocks([dict(type='script',content='X')])

    def test_empty_template_is_rejected(self):
        with self.assertRaises(app.Problem):self.store.template(MARKETER,dict(name='X',blocks=[]))

    def test_ready_timestamp_preserved_after_edit(self):
        tid=self.store.template(MARKETER,dict(name='X',blocks=BLOCKS,ready=True))['tpl_id'];first=next(t for t in self.store.state()['templates'] if t['tpl_id']==tid)
        self.store.template(MARKETER,dict(tpl_id=tid,name='Y',blocks=BLOCKS,ready=True));second=next(t for t in self.store.state()['templates'] if t['tpl_id']==tid)
        self.assertEqual(first['ready_at'],second['ready_at']);self.assertEqual(first['created_at'],second['created_at']);self.assertGreaterEqual(second['updated_at'],first['updated_at'])

    def test_import_upsert_without_duplicate(self):
        row=dict(client_id='C001',email='updated@example.test',segment='demo',consent_flag=True)
        self.client_import([row]);self.client_import([row]);state=self.store.state();self.assertEqual(len(state['clients']),101);self.assertEqual(next(c for c in state['clients'] if c['client_id']=='C001')['email'],row['email'])

    def test_import_valid_rows_and_reports_bad_email(self):
        rows=[dict(client_id='new',email='ok@example.test',segment='demo',consent_flag=True),dict(client_id='bad',email='invalid',segment='demo',consent_flag=True)]
        result=self.client_import(rows);self.assertEqual(result['accepted'],1);self.assertEqual(result['errors'][0]['row'],2)

    def test_duplicate_ids_in_same_file_both_rejected(self):
        row=dict(client_id='DUP',email='ok@example.test',segment='demo',consent_flag=True)
        result=self.client_import([row,row]);self.assertEqual(result['accepted'],0);self.assertEqual(len(result['errors']),2)

    def test_string_false_does_not_turn_into_consent(self):
        self.client_import([dict(client_id='X',email='ok@example.test',segment='demo',consent_flag='false')]);self.assertFalse(next(c for c in self.store.state()['clients'] if c['client_id']=='X')['consent_flag'])

    def test_invalid_consent_rejected(self):
        r=self.client_import([dict(client_id='X',email='ok@example.test',segment='demo',consent_flag='maybe')]);self.assertEqual(r['accepted'],0)

    def test_csv_and_json_equivalent(self):
        self.store.import_clients(MARKETER,'csv','client_id,email,segment,consent_flag\nX,x@example.test,demo,true\n');a=next(c for c in self.store.state()['clients'] if c['client_id']=='X')
        self.client_import([dict(client_id='X',email='x@example.test',segment='demo',consent_flag=True)]);b=next(c for c in self.store.state()['clients'] if c['client_id']=='X');a.pop('updated_at');b.pop('updated_at');self.assertEqual(a,b)

    def test_invalid_json_rejected(self):
        with self.assertRaises(app.Problem):self.store.import_clients(MARKETER,'json','{bad')

    def test_missing_template_rejected(self):
        with self.assertRaises(app.Problem):self.store.campaign(MARKETER,'T999','demo')

    def test_empty_segment_does_not_start(self):
        cid=self.campaign('empty')
        with self.assertRaises(app.Problem):self.store.run(MARKETER,cid,'empty')
        self.assertEqual(self.store.state()['campaigns'][0]['status'],'draft')

    def test_campaign_99_successes_one_failure(self):
        cid=self.campaign();self.store.run(MARKETER,cid,'run1');s=self.store.state();c=s['campaigns'][0]
        self.assertEqual((c['sent'],c['failed'],c['queued'],c['success_rate']),(99,1,0,0.99));self.assertEqual(len(s['delivery_log']),100);self.assertEqual(c['status'],'finished')

    def test_run_replay_does_not_duplicate(self):
        cid=self.campaign();self.store.run(MARKETER,cid,'run1');r=self.store.run(MARKETER,cid,'run1');self.assertTrue(r['replayed']);self.assertEqual(len(self.store.state()['delivery_log']),100)

    def test_second_run_with_new_key_rejected(self):
        cid=self.campaign();self.store.run(MARKETER,cid,'run1')
        with self.assertRaises(app.Problem):self.store.run(MARKETER,cid,'run2')

    def test_send_idempotent(self):
        cid=self.processing(self.campaign());first=self.store.send(MARKETER,cid,'C001','key');second=self.store.send(MARKETER,cid,'C001','key');self.assertEqual(first['log_id'],second['log_id'])

    def test_request_key_cannot_change_payload(self):
        cid=self.processing(self.campaign());self.store.send(MARKETER,cid,'C001','key')
        with self.assertRaises(app.Problem):self.store.send(MARKETER,cid,'C002','key')

    def test_revoked_consent_blocks_retry_but_not_history(self):
        cid=self.processing(self.campaign());self.store.send(MARKETER,cid,'C001','key');self.store.consent(MARKETER,'C001',False)
        with self.assertRaises(app.Problem):self.store.send(MARKETER,cid,'C001','key-new')
        self.assertEqual(self.store.send(MARKETER,cid,'C001','key')['status'],'sent');self.assertEqual(len(self.store.state()['delivery_log']),1)

    def test_segment_blocks_individual_send(self):
        cid=self.processing(self.campaign('different'))
        with self.assertRaises(app.Problem):self.store.send(MARKETER,cid,'C001','key')

    def test_last_attempt_does_not_double_kpi(self):
        cid=self.processing(self.campaign());self.store.send(MARKETER,cid,'C001','first');self.store.send(MARKETER,cid,'C001','second');self.assertEqual(self.store.state()['campaigns'][0]['sent'],1)

    def test_no_outcomes_returns_null_rate(self):
        cid=self.campaign();camp=next(c for c in self.store.state()['campaigns'] if c['camp_id']==cid);self.assertIsNone(camp['success_rate'])

    def test_concurrent_duplicate_requests_create_one_attempt(self):
        cid=self.processing(self.campaign())
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:results=list(pool.map(lambda _:self.store.send(MARKETER,cid,'C001','concurrent'),range(5)))
        self.assertEqual(len({r['log_id'] for r in results}),1);self.assertEqual(len(self.store.state()['delivery_log']),1)

    def test_100_recipient_run_below_three_seconds(self):
        cid=self.campaign();start=time.perf_counter();self.store.run(MARKETER,cid,'timed');elapsed=time.perf_counter()-start;self.assertLess(elapsed,3)

    def test_data_survives_reopen(self):
        self.store.consent(MARKETER,'C001',False);other=app.Store(self.store.path);self.assertFalse(next(c for c in other.state()['clients'] if c['client_id']=='C001')['consent_flag'])


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.store=app.Store(Path(cls.tmp.name)/'http.sqlite');cls.store.seed();cls.httpd=app.server(cls.store,0);cls.port=cls.httpd.server_port;cls.thread=threading.Thread(target=cls.httpd.serve_forever,daemon=True);cls.thread.start()

    @classmethod
    def tearDownClass(cls):cls.httpd.shutdown();cls.httpd.server_close();cls.thread.join();cls.tmp.cleanup()

    def request(self,path,payload=None,cookie=None,csrf=None,origin=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.port);headers={}
        if payload is not None:headers['Content-Type']='application/json'
        if cookie:headers['Cookie']=cookie
        if csrf:headers['X-CSRF-Token']=csrf
        if origin:headers['Origin']=origin
        conn.request('POST' if payload is not None else 'GET',path,json.dumps(payload) if payload is not None else None,headers);r=conn.getresponse();data=r.read();result=(r.status,dict(r.getheaders()),data);conn.close();return result

    def login(self,role='marketer'):
        status,h,b=self.request('/api/login',dict(login=role,password='demo-case13'));self.assertEqual(status,200);return h['Set-Cookie'].split(';')[0],json.loads(b)['csrf']

    def test_health(self):self.assertEqual(json.loads(self.request('/health')[2])['real_email'],False)
    def test_state_requires_session(self):self.assertEqual(self.request('/api/state')[0],401)
    def test_state_does_not_leak_password_hashes(self):
        cookie,_=self.login();s,h,b=self.request('/api/state',cookie=cookie);self.assertEqual(s,200);self.assertNotIn(b'password_hash',b)
    def test_post_requires_csrf(self):
        cookie,_=self.login();self.assertEqual(self.request('/api/campaigns',dict(tpl_id='T1',segment='demo'),cookie)[0],403)
    def test_cross_origin_rejected(self):self.assertEqual(self.request('/api/login',dict(login='admin',password='demo-case13'),origin='https://unrelated.test')[0],403)
    def test_analyst_write_denied(self):
        cookie,csrf=self.login('analyst');self.assertEqual(self.request('/api/campaigns',dict(tpl_id='T1',segment='demo'),cookie,csrf)[0],403)
    def test_end_to_end_and_csv(self):
        cookie,csrf=self.login();s,h,b=self.request('/api/campaigns',dict(tpl_id='T1',segment='demo'),cookie,csrf);cid=json.loads(b)['camp_id'];self.assertEqual(s,200)
        self.assertEqual(self.request('/api/run',dict(camp_id=cid,request_id=app.uid()),cookie,csrf)[0],200)
        s,h,b=self.request('/api/export/log.csv',cookie=cookie);self.assertEqual(s,200);self.assertEqual(len(b.decode('utf-8-sig').splitlines()),101)
    def test_no_path_traversal(self):self.assertEqual(self.request('/../app.py')[0],404)
    def test_logout_invalidates_session(self):
        cookie,csrf=self.login();self.assertEqual(self.request('/api/logout',{},cookie,csrf)[0],200);self.assertEqual(self.request('/api/me',cookie=cookie)[0],401)


if __name__=='__main__':unittest.main()
