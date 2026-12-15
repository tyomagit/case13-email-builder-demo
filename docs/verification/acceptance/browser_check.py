#!/usr/bin/env python3
"""P4 independent browser acceptance via Chrome DevTools Protocol (headless Chrome).

Runs against the already-running server on 8853 with the DB left by run_acceptance.py
(2 campaigns: one finished 99/1, one empty draft; 102 clients; 4 templates; 100 log rows).
It performs the marketer UI scenario (open template -> preview -> create campaign -> run ->
journal -> analytics) and the analyst read-only UI check, saving screenshots.
"""
import base64, json, shutil, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path
import requests
import websocket

BASE = 'http://127.0.0.1:8853'
CDP_PORT = 9223
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
HERE = Path(__file__).resolve().parent
RESULTS = HERE / 'results'
SHOTS = RESULTS / 'screenshots'
PROFILE = '/tmp/p4-chrome-profile'

class CDP:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=40, suppress_origin=True)
        self.n = 0
    def cmd(self, method, params=None):
        self.n += 1
        self.ws.send(json.dumps({'id': self.n, 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get('id') == self.n:
                if 'error' in msg: raise RuntimeError(msg['error'])
                return msg.get('result', {})
    def js(self, expr):
        r = self.cmd('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': True})
        if 'exceptionDetails' in r:
            raise RuntimeError('JS exception: ' + json.dumps(r['exceptionDetails'], ensure_ascii=False)[:600])
        return r.get('result', {}).get('value')
    def wait(self, expr, timeout=20, label=''):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.js(expr): return True
            except Exception:
                pass
            time.sleep(0.25)
        raise TimeoutError('wait failed: ' + (label or expr))
    def shot(self, name):
        r = self.cmd('Page.captureScreenshot', {'format': 'png'})
        (SHOTS / name).write_bytes(base64.b64decode(r['data']))

def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(PROFILE, ignore_errors=True)
    proc = subprocess.Popen([CHROME, '--headless=new', '--remote-debugging-port=' + str(CDP_PORT),
        '--user-data-dir=' + PROFILE, '--window-size=1440,900', '--hide-scrollbars',
        '--no-first-run', '--no-default-browser-check', '--disable-gpu', 'about:blank'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    checks, shots = [], []
    def add(cid, area, expected, actual, ok, evidence=''):
        checks.append({'id': cid, 'area': area, 'expected': expected, 'actual': actual, 'verdict': 'PASS' if ok else 'FAIL', 'evidence': evidence})
        print(('PASS' if ok else 'FAIL'), cid, area, '|', actual)
    try:
        for _ in range(60):
            try:
                ver = requests.get('http://127.0.0.1:%d/json/version' % CDP_PORT, timeout=1).json()
                if ver.get('Browser'): break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError('Chrome CDP did not start')
        targets = requests.get('http://127.0.0.1:%d/json/list' % CDP_PORT, timeout=5).json()
        page = next(t for t in targets if t['type'] == 'page')
        c = CDP(page['webSocketDebuggerUrl'])
        c.cmd('Page.enable'); c.cmd('Runtime.enable')
        c.cmd('Page.navigate', {'url': BASE + '/'})
        c.wait("document.readyState==='complete' && !!document.querySelector('#login-form')", 20, 'login page')

        # ---- Marketer login ----
        c.js("document.querySelector('#login-role').value='marketer'; document.querySelector('#password').value='demo-case13'; document.querySelector('#login-form').requestSubmit(); true")
        c.wait("!document.querySelector('#workspace').hidden && document.querySelector('#identity').textContent.includes('Маркетолог')", 20, 'marketer workspace')
        add('U1', 'UI login marketer', 'login as marketer opens workspace, identity "Маркетолог"',
            'identity=' + str(c.js("document.querySelector('#identity').textContent")), True)
        tabs = c.js("[...document.querySelectorAll('[data-tab]')].map(b=>b.textContent.trim())")
        add('U2', 'UI navigation', 'five sections: Конструктор, Клиенты, Кампании, Аналитика, Журнал', str(tabs), len(tabs) == 5)

        # ---- Editor: open the 4-block template with escaped script text, check preview ----
        c.js("(()=>{const s=document.querySelector('#template-picker'); const o=[...s.options].find(o=>o.textContent.includes('P4')); s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true})); return true;})()")
        c.wait("document.querySelector('#block-count').textContent.includes('4')", 15, 'template blocks loaded')
        c.wait("(()=>{const f=document.querySelector('#preview'); const d=f&&f.contentDocument; return !!(d&&d.querySelector('main'));})()", 20, 'preview rendered')
        prev = c.js("(()=>{const d=document.querySelector('#preview').contentDocument; return {scripts:d.querySelectorAll('script').length, mainWidth:Math.round(d.querySelector('main').getBoundingClientRect().width), text:d.body.innerText.replace(/\\s+/g,' ').slice(0,160)};})()")
        add('U3', 'UI editor/preview', '4-block template opens; preview 600px; no <script> element; script text shown as plain text',
            'blocks=%s, scripts=%s, mainWidth=%s, text=%s' % (c.js("document.querySelector('#block-count').textContent"), prev['scripts'], prev['mainWidth'], prev['text']),
            c.js("document.querySelector('#block-count').textContent").startswith('4') and prev['scripts'] == 0 and abs(prev['mainWidth'] - 600) <= 2 and 'script' in prev['text'])
        c.shot('01-editor-marketer.png'); shots.append('01-editor-marketer.png')

        # ---- Campaigns: existing results + create + run through dialog ----
        c.js("document.querySelector('[data-tab=\"campaigns\"]').click(); true")
        c.wait("!document.querySelector('#campaigns').hidden", 10, 'campaigns tab')
        rows0 = c.js("[...document.querySelectorAll('#campaigns-table tbody tr')].map(r=>r.innerText.replace(/\\s+/g,' '))")
        add('U4', 'UI campaigns', 'campaigns table shows previous API run: finished 99 / 1 / 0 and 99.0%',
            'rows=' + json.dumps(rows0, ensure_ascii=False), any(('99 / 1 / 0' in r and '99.0%' in r and 'demo' in r) for r in rows0))
        c.js("(()=>{const t=document.querySelector('#campaign-template'); const o=[...t.options].find(o=>o.textContent.includes('P4')); t.value=o.value; t.dispatchEvent(new Event('change',{bubbles:true})); const s=document.querySelector('#campaign-segment'); s.value='demo'; s.dispatchEvent(new Event('change',{bubbles:true})); return true;})()")
        c.wait("document.querySelector('#campaign-segment-hint').textContent.includes('100 с согласием')", 10, 'segment hint 100')
        n0 = len(rows0)
        c.js("document.querySelector('#create-campaign').click(); true")
        c.wait("[...document.querySelectorAll('#campaigns-table tbody tr')].length===" + str(n0 + 1), 15, 'campaign created')
        c.js("(()=>{const rows=[...document.querySelectorAll('#campaigns-table tbody tr')]; const row=rows.find(r=>r.innerText.includes('demo')&&r.innerText.includes('Запустить мок')); if(!row) return false; row.querySelector('button').click(); return true;})()")
        c.wait("document.querySelector('#run-dialog').open===true", 10, 'run dialog')
        dlg = c.js("document.querySelector('#run-dialog').innerText.replace(/\\s+/g,' ')")
        add('U5', 'UI run dialog', 'dialog confirms 100 recipients, real mail not sent, C100 fixture failure note',
            'dialog=' + dlg[:300], '100' in dlg and 'Реальные письма не отправляются' in dlg and 'C100' in dlg and 'учебн' in dlg.lower())
        c.shot('02-run-dialog.png'); shots.append('02-run-dialog.png')
        c.js("document.querySelector('#run-confirm').click(); true")
        c.wait("document.querySelector('#run-dialog').open===false", 20, 'run dialog closed')
        c.wait("[...document.querySelectorAll('#campaigns-table tbody tr')].some(r=>r.innerText.includes('demo')&&r.innerText.includes('99 / 1 / 0')&&r.innerText.includes('99.0%')&&r.innerText.includes('Запуск выполнен'))", 20, 'campaign finished in table')
        rows1 = c.js("[...document.querySelectorAll('#campaigns-table tbody tr')].map(r=>r.innerText.replace(/\\s+/g,' '))")
        add('U6', 'UI campaign run', 'new campaign from UI finished: 99 / 1 / 0, 99.0%, button replaced by "Запуск выполнен"',
            'rows=' + json.dumps(rows1, ensure_ascii=False), any(('99 / 1 / 0' in r and '99.0%' in r and 'demo' in r) for r in rows1))
        c.shot('03-campaign-finished.png'); shots.append('03-campaign-finished.png')

        # ---- Journal: counts and failed filter ----
        c.js("document.querySelector('[data-tab=\"journal\"]').click(); true")
        c.wait("!document.querySelector('#journal').hidden", 10, 'journal tab')
        counts = c.js("({all:document.querySelector('#log-count-all').textContent, sent:document.querySelector('#log-count-sent').textContent, failed:document.querySelector('#log-count-failed').textContent})")
        add('U7', 'UI journal', 'journal counters: 200 attempts = 198 sent + 2 failed (API run + UI run; no new attempts after finished)',
            str(counts), counts == {'all': '200', 'sent': '198', 'failed': '2'})
        c.js("document.querySelector('[data-log-filter=\"failed\"]').click(); true")
        c.wait("[...document.querySelectorAll('#logs-table tbody tr')].length===2", 10, 'failed filter rows')
        fails = c.js("[...document.querySelectorAll('#logs-table tbody tr')].map(r=>r.innerText.replace(/\\s+/g,' '))")
        add('U8', 'UI journal filter', 'failed filter shows 2 rows, both C100 with "Учебный отказ C100"',
            json.dumps(fails, ensure_ascii=False), len(fails) == 2 and all('C100' in r and 'failed' in r and 'Учебный отказ C100' in r for r in fails))
        c.shot('04-journal-failed.png'); shots.append('04-journal-failed.png')
        c.js("document.querySelector('[data-log-filter=\"all\"]').click(); true")

        # ---- Analytics ----
        c.js("document.querySelector('[data-tab=\"analytics\"]').click(); true")
        c.wait("!document.querySelector('#analytics').hidden", 10, 'analytics tab')
        c.wait("document.querySelector('#metrics').innerText.includes('99.0%')", 10, 'analytics metrics')
        metrics = c.js("document.querySelector('#metrics').innerText.replace(/\\s+/g,' ')")
        chart = c.js("[...document.querySelectorAll('#chart .chart-row')].map(r=>r.innerText.replace(/\\s+/g,' '))")
        add('U9', 'UI analytics', 'analytics totals: 3 campaigns, 198 sent, 2 failed, 99.0%; two chart rows 99 / 1',
            'metrics=' + metrics + ' | chart=' + json.dumps(chart, ensure_ascii=False),
            'Кампании 3' in metrics and '198' in metrics and '2' in metrics and '99.0%' in metrics and len(chart) == 2 and all('99 / 1' in x for x in chart))
        c.shot('05-analytics-marketer.png'); shots.append('05-analytics-marketer.png')

        # ---- Clients ----
        c.js("document.querySelector('[data-tab=\"clients\"]').click(); true")
        c.wait("!document.querySelector('#clients').hidden", 10, 'clients tab')
        clients = c.js("(()=>{const rows=[...document.querySelectorAll('#clients-table tbody tr')]; const c101=rows.find(r=>r.innerText.includes('C101')); const c100=rows.find(r=>r.innerText.includes('C100')); return {rows:rows.length, c101:c101?c101.innerText.replace(/\\s+/g,' '):null, c100:c100?c100.innerText.replace(/\\s+/g,' '):null};})()")
        add('U10', 'UI clients', '102 clients; C101 consent "Нет" (opt-out), C100 "Да"',
            str(clients), clients['rows'] == 102 and clients['c101'] is not None and 'Нет' in clients['c101'] and clients['c100'] is not None and 'Да' in clients['c100'])
        c.shot('06-clients-marketer.png'); shots.append('06-clients-marketer.png')

        # ---- Logout, analyst read-only ----
        c.js("document.querySelector('#logout').click(); true")
        c.wait("!document.querySelector('#login-screen').hidden", 15, 'login screen after logout')
        c.js("document.querySelector('#login-role').value='analyst'; document.querySelector('#password').value='demo-case13'; document.querySelector('#login-form').requestSubmit(); true")
        c.wait("!document.querySelector('#workspace').hidden && document.querySelector('#identity').textContent.includes('Аналитик')", 20, 'analyst workspace')
        add('U11', 'UI analyst login', 'analyst login opens workspace, identity "Аналитик"', 'identity=' + str(c.js("document.querySelector('#identity').textContent")), True)
        write_state = c.js("(()=>{const ids=['#save-template','#new-template','#create-campaign','#import-clients']; const o={readonlyWorkspace:document.querySelector('#workspace').classList.contains('readonly'), logoutVisible:document.querySelector('#logout').offsetParent!==null}; ids.forEach(i=>{const el=document.querySelector(i); o[i]={display:getComputedStyle(el).display, rendered:el.getClientRects().length>0};}); return o;})()")
        add('U12', 'UI analyst read-only', 'write controls not rendered for analyst (workspace readonly, save/new/create/import invisible); logout visible',
            str(write_state), write_state['readonlyWorkspace'] and write_state['logoutVisible'] and all(not write_state[k]['rendered'] for k in ('#save-template', '#new-template', '#create-campaign', '#import-clients')) and write_state['#save-template']['display'] == 'none')
        c.js("document.querySelector('[data-tab=\"editor\"]').click(); true")
        c.wait("!document.querySelector('#editor').hidden", 10, 'analyst editor tab')
        c.wait("document.querySelector('#editor-title').textContent.includes('Просмотр')", 10, 'readonly editor title')
        ed = c.js("({title:document.querySelector('#editor-title').textContent, nameDisabled:document.querySelector('#template-name').disabled, readyDisabled:document.querySelector('#template-ready').disabled, noteVisible:document.querySelector('#editor .readonly-note').getClientRects().length>0, noteText:document.querySelector('#editor .readonly-note').textContent.trim().slice(0,60), blocks:document.querySelector('#block-count').textContent})")
        add('U13', 'UI analyst editor', 'editor is read-only: title "Просмотр шаблона", name/ready disabled, readonly note visible, 4 blocks opened',
            str(ed), 'Просмотр' in ed['title'] and ed['nameDisabled'] and ed['readyDisabled'] and ed['noteVisible'] and 'аналитик' in ed['noteText'].lower() and ed['blocks'].startswith('4'))
        c.wait("(()=>{const f=document.querySelector('#preview'); const d=f&&f.contentDocument; return !!(d&&d.querySelector('main'));})()", 15, 'analyst preview')
        c.shot('07-analyst-editor.png'); shots.append('07-analyst-editor.png')
        c.js("document.querySelector('[data-tab=\"campaigns\"]').click(); true")
        c.wait("!document.querySelector('#campaigns').hidden", 10, 'analyst campaigns')
        camp_btn = c.js("document.querySelectorAll('#campaigns-table button').length")
        cr_disp = c.js("getComputedStyle(document.querySelector('#campaign-create')).display")
        add('U14', 'UI analyst campaigns', 'campaigns table has no action buttons; campaign creation block hidden',
            'buttons=%s, createBlockDisplay=%s' % (camp_btn, cr_disp), camp_btn == 0 and cr_disp == 'none')
        c.shot('08-analyst-campaigns.png'); shots.append('08-analyst-campaigns.png')
        c.js("document.querySelector('[data-tab=\"analytics\"]').click(); true")
        c.wait("!document.querySelector('#analytics').hidden", 10, 'analyst analytics')
        c.wait("document.querySelector('#metrics').innerText.includes('99.0%')", 10, 'analyst metrics')
        am = c.js("document.querySelector('#metrics').innerText.replace(/\\s+/g,' ')")
        links = c.js("[...document.querySelectorAll('#analytics a[data-download]')].map(a=>a.getAttribute('data-download'))")
        add('U15', 'UI analyst analytics', 'analyst sees same KPI (198/2/99.0%) and CSV download links (kpi.csv, templates.csv)',
            'metrics=' + am + ' | links=' + str(links), '198' in am and '99.0%' in am and 'kpi.csv' in links and 'templates.csv' in links)
        c.shot('09-analyst-analytics.png'); shots.append('09-analyst-analytics.png')
        c.js("document.querySelector('[data-tab=\"journal\"]').click(); true")
        c.wait("!document.querySelector('#journal').hidden", 10, 'analyst journal')
        c.wait("document.querySelector('#log-count-all').textContent==='200'", 10, 'analyst log count')
        jl = c.js("({all:document.querySelector('#log-count-all').textContent, rows:document.querySelectorAll('#logs-table tbody tr').length, dl:!!document.querySelector('#journal a[data-download]')})")
        add('U16', 'UI analyst journal', 'analyst can read journal (200 rows) and sees CSV download link',
            str(jl), jl['all'] == '200' and jl['rows'] == 200 and jl['dl'])

        passed = sum(1 for x in checks if x['verdict'] == 'PASS')
        failed = [x['id'] for x in checks if x['verdict'] == 'FAIL']
        summary = {'timestamp_local': datetime.now().astimezone().isoformat(timespec='seconds'),
                   'browser': ver.get('Browser'), 'base': BASE, 'screenshots': shots,
                   'total': len(checks), 'passed': passed, 'failed': failed, 'checks': checks}
        (RESULTS / 'acceptance-browser-2026-12-14.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        lines = ['# P4 — независимая браузерная приёмка (headless Chrome via CDP), ' + summary['timestamp_local'], '',
                 'Сборка: HEAD 698db36 (app.py/web/tests без изменений; см. acceptance.md). Браузер: ' + str(ver.get('Browser')) + '.',
                 'Сервер: ' + BASE + ', БД после API-прогона run_acceptance.py (2 кампании, 102 клиента, 4 шаблона, 101 запись журнала).',
                 'Скриншоты: results/screenshots/*.png.', '',
                 'Итог: **' + str(passed) + '/' + str(len(checks)) + ' PASS**, FAIL: ' + (', '.join(failed) if failed else 'нет') + '.',
                 '', '| ID | Область | Ожидание | Факт | Вердикт |', '| --- | --- | --- | --- | --- |']
        esc = lambda s: str(s).replace('|', chr(92) + '|').replace(chr(10), ' ')
        for x in checks:
            lines.append('| ' + x['id'] + ' | ' + esc(x['area']) + ' | ' + esc(x['expected']) + ' | ' + esc(x['actual']) + ' | ' + x['verdict'] + ' |')
        (RESULTS / 'acceptance-browser-2026-12-14.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        print('\nSUMMARY', passed, '/', len(checks), 'FAIL:', failed)
        return 0 if not failed else 1
    finally:
        try: proc.terminate(); proc.wait(timeout=8)
        except Exception: proc.kill()

if __name__ == '__main__':
    sys.exit(main())
