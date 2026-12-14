"""Приёмочный прогон P4 по чистой БД: интерфейс (headless Chrome) + HTTP API.

Запуск из корня репозитория:
    python3 docs/verification/acceptance/run_acceptance.py --repo . --out docs/verification/acceptance/2026-12-14

Требуется: Python 3.11+, пакет playwright (pip install playwright) и Google Chrome
(или `playwright install chromium` и --browser chromium). Рабочая БД var/demo.sqlite
не используется: сервер запускается с новой временной БД.

Ограничения. Скрипт проверяет поведение, а не удобство: он не измеряет время
подготовки письма человеком (F-18). Шаблон, собранный скриптом, не является замером.
"""
import argparse
import csv
import http.client
import io
import json
import platform
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

MSK = timezone(timedelta(hours=3))
PASSWORD = 'demo-case13'


class Api:
    def __init__(self, port):
        self.port, self.cookie, self.csrf = port, None, None

    def req(self, method, path, body=None, csrf=True, origin=None, host=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=90)
        conn.putrequest(method, path, skip_host=True)
        conn.putheader('Host', host or f'127.0.0.1:{self.port}')
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            conn.putheader('Content-Type', 'application/json')
            conn.putheader('Content-Length', str(len(data)))
        if self.cookie:
            conn.putheader('Cookie', self.cookie)
        if csrf and self.csrf and body is not None:
            conn.putheader('X-CSRF-Token', self.csrf)
        if origin:
            conn.putheader('Origin', origin)
        conn.endheaders(data)
        r = conn.getresponse()
        raw = r.read()
        headers = dict(r.getheaders())
        conn.close()
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = raw
        return r.status, parsed, headers

    def login(self, role):
        self.cookie = self.csrf = None
        status, data, headers = self.req('POST', '/api/login', {'login': role, 'password': PASSWORD})
        assert status == 200, (status, data)
        self.cookie = headers['Set-Cookie'].split(';')[0]
        self.csrf = data['csrf']
        return self

    def state(self):
        status, data, _ = self.req('GET', '/api/state')
        assert status == 200, (status, data)
        return data


class Run:
    def __init__(self, out):
        self.out = out
        self.checks = []
        (out / 'screens').mkdir(parents=True, exist_ok=True)
        (out / 'csv').mkdir(parents=True, exist_ok=True)

    def check(self, cid, req, scenario, expected, actual, ok, evidence=''):
        self.checks.append(dict(id=cid, req=req, scenario=scenario, expected=expected,
                                actual=str(actual), status='OK' if ok else 'FAIL', evidence=evidence))
        print(('OK  ' if ok else 'FAIL'), cid, req, scenario, '->', actual, flush=True)


def free(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) != 0


def start_server(repo, port, db, log):
    proc = subprocess.Popen([sys.executable, str(repo / 'app.py'), '--port', str(port), '--db', str(db)],
                            stdout=log, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            if Api(port).req('GET', '/health')[0] == 200:
                return proc
        except OSError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError('server did not start')


def csv_rows(data):
    text = data.decode('utf-8-sig')
    return list(csv.DictReader(io.StringIO(text)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default='.')
    ap.add_argument('--out', required=True)
    ap.add_argument('--port', type=int, default=8843)
    ap.add_argument('--browser', default='chrome', help='chrome (system Google Chrome) or chromium')
    args = ap.parse_args()
    repo, out = Path(args.repo).resolve(), Path(args.out).resolve()
    run = Run(out)
    port = args.port
    if not free(port):
        raise SystemExit(f'Порт {port} занят — укажите другой --port')
    tmp = tempfile.TemporaryDirectory()
    db = Path(tmp.name) / 'clean-acceptance.sqlite'
    sample = repo / 'data' / 'sample'
    server_log = open(out / 'server.log', 'w', encoding='utf-8')

    from playwright.sync_api import sync_playwright

    env = dict(
        started_msk=datetime.now(MSK).isoformat(timespec='seconds'),
        sha=subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip(),
        branch=subprocess.run(['git', '-C', str(repo), 'rev-parse', '--abbrev-ref', 'HEAD'], capture_output=True, text=True).stdout.strip(),
        python=platform.python_version(), sqlite=sqlite3.sqlite_version,
        os=platform.platform(), db='новая временная БД (--db во временном каталоге)', port=port)

    proc = start_server(repo, port, db, server_log)
    base = f'http://127.0.0.1:{port}'
    api = Api(port).login('marketer')
    console = []
    try:
        s, d, _ = api.req('GET', '/health')
        run.check('A-00', 'F-28/NFR-03', 'Режим сервера', 'real_email=false', d, s == 200 and d.get('real_email') is False)
        st = api.state()
        run.check('A-01', 'DR-02', 'Начальная БД', '101 клиент, 100 согласий, 3 шаблона, 0 кампаний',
                  f"{len(st['clients'])} клиентов, {sum(c['consent_flag'] for c in st['clients'])} согласий, "
                  f"{len(st['templates'])} шаблона, {len(st['campaigns'])} кампаний",
                  len(st['clients']) == 101 and sum(c['consent_flag'] for c in st['clients']) == 100
                  and len(st['templates']) == 3 and not st['campaigns'])

        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome' if args.browser == 'chrome' else None, headless=True)
            env['browser'] = f'{args.browser} {browser.version} (headless)'
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, locale='ru-RU',
                                      timezone_id='Europe/Moscow', accept_downloads=True)
            page = ctx.new_page()
            page.on('console', lambda m: console.append(f'{m.type}: {m.text}') if m.type in ('error', 'warning') else None)
            page.on('pageerror', lambda e: console.append(f'pageerror: {e}'))

            def shot(name):
                page.wait_for_timeout(250)
                page.screenshot(path=str(out / 'screens' / name))
                return f'screens/{name}'

            def toast(fragment, timeout=20000):
                page.wait_for_function(
                    "f => { const t = document.querySelector('#toast'); return t && !t.hidden && t.textContent.includes(f); }",
                    arg=fragment, timeout=timeout)
                return page.text_content('#toast')

            def login(role):
                page.goto(base + '/')
                page.wait_for_selector('#login-form')
                page.select_option('#login-role', role)
                page.fill('#password', PASSWORD)
                page.click('#login-form button.primary')
                page.wait_for_selector('#workspace', state='visible')
                page.wait_for_timeout(400)

            def tab(name):
                page.click(f'nav [data-tab="{name}"]')
                page.wait_for_selector(f'#{name}', state='visible')

            def do_import(path, wait_ok=True):
                page.evaluate("() => { document.querySelector('#import-result').textContent = ''; }")
                page.set_input_files('#import-file', str(path))
                page.click('#import-clients')
                if wait_ok:
                    page.wait_for_function("() => document.querySelector('#import-result').textContent.includes('Принято')")
                    toast('Импорт обработан')
                    return page.text_content('#import-result')

            # --- Вход и пустая аналитика ---
            page.goto(base + '/')
            page.wait_for_selector('#login-form')
            ev = shot('01-login.png')
            login('marketer')
            run.check('A-02', 'F-22', 'Вход маркетологом', 'Рабочее место, роль «Маркетолог»',
                      page.text_content('#identity'), page.text_content('#identity') == 'Маркетолог', ev)
            tab('analytics')
            empty_chart = page.text_content('#chart')
            empty_rate = page.locator('#metrics .metric').nth(3).text_content()
            ev = shot('02-analytics-empty.png')
            run.check('A-03', 'F-19/NFR-06', 'Аналитика без кампаний', '«Нет данных» и подсказка вместо графика',
                      f'{empty_rate} | {empty_chart}', 'Нет данных' in empty_rate and 'Запустите первую кампанию' in empty_chart, ev)

            # --- Конструктор: четыре блока, оформление, предпросмотр, сохранение ---
            tab('editor')
            page.click('#new-template')
            msg = toast('Черновик создан')
            st = api.state()
            draft = st['templates'][-1]
            tpl_id = draft['tpl_id']
            run.check('A-04', 'F-18', 'Новый шаблон создаёт черновик', 'Запись с created_at, ready_at пуст',
                      f"{tpl_id[:8]}, created_at={draft['created_at']}, ready_at={draft['ready_at']}",
                      draft['created_at'] and draft['ready_at'] is None and 'Черновик создан' in msg)
            for kind in ('text', 'image', 'button'):
                page.click(f'[data-add="{kind}"]')
            page.fill('#template-name', 'Приёмка P4 — четыре блока')
            first = page.locator('#blocks .block-editor').nth(0)
            first.locator('select').select_option('center')
            first.locator('input[type=color]').fill('#a5363c')
            first.locator('input[type=number]').fill('32')
            page.locator('#blocks .block-editor').nth(1).locator('textarea').fill('Текст письма для проверки P4.')
            page.wait_for_timeout(300)
            frame = page.frame_locator('#preview')
            h2 = frame.locator('h2')
            pv = dict(h2=h2.text_content(), h2_style=h2.evaluate('e => e.parentElement.style.cssText'),
                      p=frame.locator('p').text_content(), img=frame.locator('img').count(),
                      button=frame.locator('span').text_content())
            ev = shot('03-editor-four-blocks.png')
            run.check('A-05', 'F-01/F-03/F-04', 'Предпросмотр до сохранения', 'Заголовок по центру, цвет #a5363c, 32px; текст; изображение; кнопка',
                      pv, pv['img'] == 1 and 'center' in pv['h2_style'] and '32px' in pv['h2_style']
                      and ('165, 54, 60' in pv['h2_style'] or 'a5363c' in pv['h2_style']) and pv['button'] == 'Узнать больше', ev)
            page.check('#template-ready')
            page.click('#save-template')
            toast('Шаблон сохранён')
            st = api.state()
            t = next(x for x in st['templates'] if x['tpl_id'] == tpl_id)
            types = [b['type'] for b in t['blocks']]
            run.check('A-06', 'F-01/F-05', 'Сохранение готового письма', 'Типы heading,text,image,button; ready_at задан',
                      f"{types}; ready_at={t['ready_at']}", types == ['heading', 'text', 'image', 'button'] and t['ready_at'])
            html_ok = all(x in t['html_body'] for x in ('text-align:center', 'font-size:32px', '#a5363c', '<img', '<a href'))
            run.check('A-07', 'F-03/F-05', 'Сохранённый HTML содержит оформление', 'text-align:center, 32px, #a5363c, <img>, <a href>',
                      'совпадает' if html_ok else t['html_body'][:300], html_ok)
            prev_color = page.frame_locator('#preview').locator('span').evaluate('e => getComputedStyle(e).backgroundColor')
            saved_button = '#187b69' in t['html_body']
            run.check('A-08', 'F-04/РК-01', 'Цвет кнопки: предпросмотр vs сохранённый HTML',
                      'Один цвет в предпросмотре и в HTML (РК-01: один генератор)', f'предпросмотр {prev_color} (#227563), в сохранённом HTML #187b69={saved_button}',
                      prev_color == 'rgb(24, 123, 105)', 'screens/03-editor-four-blocks.png')
            ready1, upd1 = t['ready_at'], t['updated_at']
            # перестановка и удаление
            page.click('#blocks .block-editor >> nth=0 >> button[aria-label^="Переместить ↓"]')
            page.click('[data-add="text"]')
            n5 = page.locator('#blocks .block-editor').count()
            page.click('#blocks .block-editor >> nth=4 >> button[aria-label^="Удалить"]')
            n4 = page.locator('#blocks .block-editor').count()
            page.click('#save-template')
            toast('Шаблон сохранён')
            t2 = next(x for x in api.state()['templates'] if x['tpl_id'] == tpl_id)
            types2 = [b['type'] for b in t2['blocks']]
            run.check('A-09', 'F-02', 'Переставить ↓, добавить и удалить блок, сохранить', 'Порядок text,heading,image,button; 5→4 блока',
                      f'{types2}; блоков {n5}→{n4}', types2 == ['text', 'heading', 'image', 'button'] and (n5, n4) == (5, 4))
            run.check('A-10', 'F-06/F-18', 'Повторное сохранение', 'ready_at не меняется, updated_at растёт',
                      f"ready_at {ready1}→{t2['ready_at']}; updated_at {upd1}→{t2['updated_at']}",
                      t2['ready_at'] == ready1 and t2['updated_at'] > upd1)
            page.click('#blocks .block-editor >> nth=1 >> button[aria-label^="Переместить ↑"]')
            page.click('#save-template')
            toast('Шаблон сохранён')
            audit = [a for a in api.state()['audit_log'] if a['action'] == 'save_template' and a['entity_id'] == tpl_id]
            run.check('A-11', 'F-06', 'Аудит сохранений шаблона', '≥3 записи save_template от marketer',
                      f"{len(audit)} записей, логины {sorted({a['login'] for a in audit})}",
                      len(audit) >= 3 and {a['login'] for a in audit} == {'marketer'})
            page.reload()
            page.wait_for_selector('#workspace', state='visible')
            page.select_option('#template-picker', tpl_id)
            page.wait_for_timeout(300)
            reopened = dict(blocks=page.locator('#blocks .block-editor').count(), name=page.input_value('#template-name'),
                            align=page.locator('#blocks .block-editor').nth(0).locator('select').input_value(),
                            size=page.locator('#blocks .block-editor').nth(0).locator('input[type=number]').input_value(),
                            ready=page.is_checked('#template-ready'))
            ev = shot('04-editor-reopened.png')
            run.check('A-12', 'F-05', 'Повторное открытие после перезагрузки страницы', '4 блока, center, 32, «Готов»',
                      reopened, reopened['blocks'] == 4 and reopened['align'] == 'center' and reopened['size'] == '32' and reopened['ready'], ev)

            # --- Клиенты: импорт, повтор, ошибки ---
            tab('clients')
            res = do_import(sample / 'clients.csv')
            n_csv = len(api.state()['clients'])
            ev = shot('05-import-csv.png')
            run.check('A-13', 'F-07/F-08', 'Импорт clients.csv', 'Принято 101, ошибок 0', res.replace('\n', ' '),
                      'Принято: 101' in res and 'Ошибки: 0' in res and n_csv == 101, ev)
            after_csv = {c['client_id']: (c['email'], c['segment'], c['consent_flag']) for c in api.state()['clients']}
            res = do_import(sample / 'clients.csv')
            n_rep = len(api.state()['clients'])
            run.check('A-14', 'NFR-02', 'Повторный импорт clients.csv', 'Клиентов по-прежнему 101', f'{res.splitlines()[0]}; клиентов {n_rep}', n_rep == 101)
            res = do_import(sample / 'clients.json')
            after_json = {c['client_id']: (c['email'], c['segment'], c['consent_flag']) for c in api.state()['clients']}
            run.check('A-15', 'F-07', 'Импорт clients.json после CSV', 'Те же 101 запись (кроме updated_at)',
                      f'{res.splitlines()[0]}; совпадение {after_json == after_csv}', after_json == after_csv and len(after_json) == 101)
            res = do_import(sample / 'invalid' / 'bad_email.csv')
            ev = shot('06-import-bad-email.png')
            ids = {c['client_id'] for c in api.state()['clients']}
            run.check('A-16', 'F-08/NFR-06', 'Ошибочный импорт bad_email.csv', 'Принято 0; «Строка 1: Неверный e-mail»; BAD не записан',
                      res.replace('\n', ' | '), 'Принято: 0' in res and 'Строка 1: Неверный e-mail' in res and 'BAD' not in ids, ev)
            res = do_import(sample / 'invalid' / 'duplicate_id.csv')
            ids = {c['client_id'] for c in api.state()['clients']}
            run.check('A-17', 'F-08', 'Дубли client_id в одном файле', 'Обе строки DUP отклонены', res.replace('\n', ' | '),
                      'Принято: 0' in res and res.count('Повтор client_id') == 2 and 'DUP' not in ids)
            tmpdir = Path(tmp.name)
            (tmpdir / 'broken.json').write_text('{bad', encoding='utf-8')
            do_import(tmpdir / 'broken.json', wait_ok=False)
            msg = toast('Не удалось разобрать файл')
            ev = shot('07-import-broken-json.png')
            run.check('A-18', 'F-08/NFR-06', 'Повреждённый JSON', 'Сообщение об ошибке, данные не меняются',
                      f'{msg}; клиентов {len(api.state()["clients"])}', len(api.state()['clients']) == 101, ev)
            (tmpdir / 'mixed.csv').write_text('client_id,email,segment,consent_flag\nP4A,p4a@example.test,demo,yes\nP4B,p4b@example.test,demo,false\n', encoding='utf-8')
            res = do_import(tmpdir / 'mixed.csv')
            cl = {c['client_id']: c for c in api.state()['clients']}
            run.check('A-19', 'F-08/F-09', 'Смешанный файл: consent=yes и consent=false', 'yes отклонено; false сохранён без согласия',
                      res.replace('\n', ' | '), 'P4A' not in cl and cl.get('P4B', {}).get('consent_flag') == 0 and 'consent_flag: только true или false' in res)

            # --- Кампания и имитация ---
            tab('campaigns')
            page.select_option('#campaign-template', tpl_id)
            page.select_option('#campaign-segment', 'demo')
            page.click('#create-campaign')
            toast('Кампания создана')
            st = api.state()
            camp1 = st['campaigns'][-1]['camp_id']
            row = page.locator('#campaigns-table tbody tr').filter(has_text=camp1[:8])
            row.get_by_role('button', name='Запустить мок').click()
            toast('Учебная кампания завершена')
            row_text = ' '.join(row.locator('td').all_text_contents())
            ev = shot('08-campaign-99-1.png')
            st = api.state()
            c1 = next(c for c in st['campaigns'] if c['camp_id'] == camp1)
            log1 = [l for l in st['delivery_log'] if l['camp_id'] == camp1]
            run.check('A-20', 'F-19/T-F-19', 'Запуск мока по сегменту demo', '99 sent, 1 failed, 0 queued, 99%, finished',
                      f"{c1['status']}, {c1['sent']}/{c1['failed']}/{c1['queued']}, rate={c1['success_rate']}; строка UI: {row_text}",
                      (c1['status'], c1['sent'], c1['failed'], c1['queued'], c1['success_rate']) == ('finished', 99, 1, 0, 0.99) and '99.0%' in row_text, ev)
            in_log = {l['client_id'] for l in log1}
            run.check('A-21', 'F-09', 'Отбор адресатов', 'C101 (нет согласия) и P4B (consent=false) не попали в журнал; 100 попыток',
                      f'попыток {len(log1)}; C101 в журнале={"C101" in in_log}; P4B={"P4B" in in_log}',
                      len(log1) == 100 and 'C101' not in in_log and 'P4B' not in in_log)
            expected = {r['client_id']: r['status'] for r in csv.DictReader(open(sample / 'mock_expected.csv', encoding='utf-8-sig'))}
            actual = {l['client_id']: l['status'] for l in log1}
            c100 = next(l for l in log1 if l['client_id'] == 'C100')
            run.check('A-22', 'F-12/F-13/DR-02', 'Сверка исходов с эталоном mock_expected.csv', '100 совпадений; C100 failed с причиной',
                      f"совпало {sum(actual.get(k) == v for k, v in expected.items())}/100; C100: {c100['status']}, {c100['error']}",
                      actual == expected and c100['error'] == 'Учебный отказ C100')

            # --- Повтор запуска и повтор ключа (API) ---
            run_id = c1['run_id']
            s, d, _ = api.req('POST', '/api/run', {'camp_id': camp1, 'request_id': run_id})
            n_after = len([l for l in api.state()['delivery_log'] if l['camp_id'] == camp1])
            run.check('A-23', 'F-14/T-F-14', 'Повтор запуска с тем же ключом', 'replayed=true, попыток по-прежнему 100',
                      f'{s} {d}; попыток {n_after}', s == 200 and d.get('replayed') is True and n_after == 100)
            s, d, _ = api.req('POST', '/api/run', {'camp_id': camp1, 'request_id': 'p4-new-key'})
            run.check('A-24', 'F-11', 'Повторный запуск завершённой кампании с новым ключом', '409, «Кампания уже обработана»',
                      f'{s} {d}', s == 409 and 'уже обработана' in d.get('error', ''))
            s1, d1, _ = api.req('POST', '/mail/send', {'camp_id': camp1, 'client_id': 'C001', 'request_id': f'{run_id}:C001'})
            first_log = next(l for l in log1 if l['client_id'] == 'C001')
            run.check('A-25', 'F-12/F-14', 'POST /mail/send с прежним request_id', 'Тот же log_id, новой попытки нет',
                      f"{s1} log_id={d1.get('log_id')} (было {first_log['log_id']})", s1 == 200 and d1.get('log_id') == first_log['log_id'])
            s, d, _ = api.req('POST', '/mail/send', {'camp_id': camp1, 'client_id': 'C002', 'request_id': f'{run_id}:C001'})
            run.check('A-26', 'F-14', 'Тот же request_id с другим client_id', '409 конфликт', f'{s} {d}', s == 409)

            # --- Отзыв согласия ---
            tab('clients')
            crow = page.locator('#clients-table tbody tr').filter(has=page.get_by_role('cell', name='C001', exact=True))
            crow.get_by_role('button', name='Отозвать').click()
            toast('Согласие обновлено')
            ev = shot('09-consent-revoked.png')
            st = api.state()
            c001 = next(c for c in st['clients'] if c['client_id'] == 'C001')
            hist = [l for l in st['delivery_log'] if l['camp_id'] == camp1 and l['client_id'] == 'C001']
            run.check('A-27', 'F-16', 'Отзыв согласия C001 в интерфейсе', 'consent=0; прежняя запись журнала sent сохранена',
                      f"consent={c001['consent_flag']}; история {[(h['log_id'], h['status']) for h in hist]}",
                      c001['consent_flag'] == 0 and len(hist) == 1 and hist[0]['status'] == 'sent', ev)
            s, d, _ = api.req('POST', '/mail/send', {'camp_id': camp1, 'client_id': 'C001', 'request_id': 'p4-after-revoke'})
            run.check('A-28', 'F-16', 'Новая попытка после отзыва', '403, новой записи нет', f'{s} {d}',
                      s == 403 and len([l for l in api.state()['delivery_log'] if l['client_id'] == 'C001']) == 1)
            tab('campaigns')
            page.select_option('#campaign-template', tpl_id)
            page.click('#create-campaign')
            toast('Кампания создана')
            camp2 = api.state()['campaigns'][-1]['camp_id']
            row2 = page.locator('#campaigns-table tbody tr').filter(has_text=camp2[:8])
            row2.get_by_role('button', name='Запустить мок').click()
            toast('Учебная кампания завершена')
            ev = shot('10-campaign-after-revoke.png')
            st = api.state()
            c2 = next(c for c in st['campaigns'] if c['camp_id'] == camp2)
            in2 = {l['client_id'] for l in st['delivery_log'] if l['camp_id'] == camp2}
            run.check('A-29', 'F-16/F-19', 'Новая кампания после отзыва', '98 sent, 1 failed; C001 не включён',
                      f"{c2['sent']}/{c2['failed']}, rate={round(c2['success_rate'], 4)}; C001 в журнале={'C001' in in2}",
                      (c2['sent'], c2['failed']) == (98, 1) and 'C001' not in in2, ev)

            # --- Аналитика, журнал, CSV ---
            tab('analytics')
            metrics = page.locator('#metrics .metric').all_text_contents()
            tpl_rows = page.locator('#template-metrics tbody tr').all_text_contents()
            ev = shot('11-analytics.png')
            run.check('A-30', 'F-17/F-19', 'Веб-сводка KPI', 'Кампании 2, sent 197, failed 2, 99.0%', metrics,
                      metrics == ['Кампании2', 'Успешные исходы197', 'Учебные отказы2', 'Доля успеха99.0%'], ev)
            with page.expect_download() as dl:
                page.click('a[href="/api/export/kpi.csv"]')
            dl.value.save_as(str(out / 'csv' / 'kpi-ui-download.csv'))
            kpi_raw = (out / 'csv' / 'kpi-ui-download.csv').read_bytes()
            kpi = csv_rows(kpi_raw)
            run.check('A-31', 'F-20', 'Скачать KPI ↓ из интерфейса', 'UTF-8 BOM, 2 строки, 99/1 и 98/1',
                      [(r['sent'], r['failed'], r['queued'], r['success_rate']) for r in kpi],
                      kpi_raw.startswith(b'\xef\xbb\xbf') and [(r['sent'], r['failed']) for r in kpi] == [('99', '1'), ('98', '1')],
                      'csv/kpi-ui-download.csv')
            for name in ('log', 'templates'):
                resp = page.request.get(f'{base}/api/export/{name}.csv')
                (out / 'csv' / f'{name}.csv').write_bytes(resp.body())
            log_rows = csv_rows((out / 'csv' / 'log.csv').read_bytes())
            header = (out / 'csv' / 'log.csv').read_bytes().decode('utf-8-sig').splitlines()[0]
            run.check('A-32', 'F-20', 'Выгрузка журнала log.csv', 'Заголовок camp_id,client_id,status,ts,error,request_id; 199 строк',
                      f'{header}; строк {len(log_rows)}', header == 'camp_id,client_id,status,ts,error,request_id' and len(log_rows) == 199, 'csv/log.csv')
            tcsv = {r['tpl_id']: r for r in csv_rows((out / 'csv' / 'templates.csv').read_bytes())}
            run.check('A-33', 'F-18/F-21', 'templates.csv для 1С', 'Строка шаблона с created_at, ready_at, minutes',
                      {k: tcsv[tpl_id][k] for k in ('created_at', 'ready_at', 'minutes')},
                      bool(tcsv[tpl_id]['minutes']), 'csv/templates.csv')
            tab('journal')
            journal_text = page.text_content('#logs-table')
            actions = set(page.locator('#audit-table tbody td:nth-child(2)').all_text_contents())
            ev = shot('12-journal.png')
            run.check('A-34', 'F-13/F-17', 'Журнал и аудит', 'Причина отказа C100; аудит import/save/create/run/consent',
                      f"причина видна={'Учебный отказ C100' in journal_text}; {sorted(actions)}",
                      'Учебный отказ C100' in journal_text and {'import_clients', 'save_template', 'create_campaign', 'run_campaign', 'update_consent'} <= actions, ev)

            # --- Аналитик ---
            page.click('#logout')
            page.wait_for_selector('#login-screen', state='visible')
            login('analyst')
            landed = page.is_visible('#analytics')
            ev = shot('13-analyst-analytics.png')
            tab('clients')
            disabled = page.locator('#clients button').evaluate_all('els => els.map(e => e.disabled)')
            ev2 = shot('14-analyst-readonly.png')
            tab('editor')
            ed_disabled = page.locator('#editor button, #editor input, #editor select').evaluate_all('els => els.every(e => e.disabled)')
            run.check('A-35', 'F-22', 'Аналитик в интерфейсе', 'Открывается аналитика; кнопки изменения недоступны',
                      f'аналитика={landed}; кнопок клиентов отключено {sum(disabled)}/{len(disabled)}; конструктор отключён={ed_disabled}',
                      landed and all(disabled) and ed_disabled, f'{ev}, {ev2}')
            an = Api(port).login('analyst')
            denied = {path: an.req('POST', path, body)[0] for path, body in [
                ('/api/campaigns', {'tpl_id': tpl_id, 'segment': 'demo'}), ('/api/consent', {'client_id': 'C002', 'consent_flag': False}),
                ('/api/import', {'format': 'csv', 'content': 'client_id,email,segment,consent_flag\nX,x@example.test,demo,true\n'}),
                ('/api/templates', {'name': 'x', 'blocks': [{'type': 'text', 'content': 'x'}]}),
                ('/api/run', {'camp_id': camp1, 'request_id': 'analyst'})]}
            s_kpi = an.req('GET', '/api/export/kpi.csv')[0]
            run.check('A-36', 'F-22', 'Аналитик через API', 'Все POST изменения → 403; чтение CSV → 200',
                      f'{denied}; kpi.csv {s_kpi}', set(denied.values()) == {403} and s_kpi == 200)
            ctx.close()
            browser.close()

        # --- Защита и ошибки (API) ---
        anon = Api(port)
        run.check('A-37', 'NFR-03', 'Без входа', '/api/state → 401', anon.req('GET', '/api/state')[0], anon.req('GET', '/api/state')[0] == 401)
        s = api.req('POST', '/api/consent', {'client_id': 'C002', 'consent_flag': False}, csrf=False)[0]
        run.check('A-38', 'NFR-03', 'POST без CSRF-токена', '403', s, s == 403)
        s = api.req('POST', '/api/consent', {'client_id': 'C002', 'consent_flag': False}, origin='https://evil.test')[0]
        run.check('A-39', 'NFR-03', 'POST с чужим Origin', '403', s, s == 403)
        s = api.req('GET', '/api/state', host='evil.test')[0]
        run.check('A-40', 'NFR-03', 'Чужой заголовок Host', '403', s, s == 403)
        s, d, _ = api.req('POST', '/api/templates', {'name': 'XSS', 'blocks': [{'type': 'text', 'content': '<script>alert(1)</script>'}]})
        xss = next(t for t in api.state()['templates'] if t['tpl_id'] == d['tpl_id'])['html_body']
        run.check('A-41', 'NFR-03', 'Скрипт в тексте блока', 'Сохраняется экранированным', '&lt;script&gt;' in xss and '<script>' not in xss,
                  '&lt;script&gt;' in xss and '<script>' not in xss)
        s, d, _ = api.req('POST', '/api/templates', {'name': 'JS', 'blocks': [{'type': 'button', 'content': 'x', 'url': 'javascript:alert(1)'}]})
        run.check('A-42', 'NFR-03', 'Ссылка javascript:', '400', f'{s} {d}', s == 400)
        s, d, _ = api.req('POST', '/api/templates', {'name': 'Пусто', 'blocks': []})
        run.check('A-43', 'F-02', 'Шаблон без блоков', '400', f'{s} {d}', s == 400)
        s, d, _ = api.req('POST', '/api/campaigns', {'tpl_id': 'T999', 'segment': 'demo'})
        run.check('A-44', 'F-10', 'Кампания на отсутствующий шаблон T999 (как в missing_template.csv)', '400 «Шаблон не найден»', f'{s} {d}', s == 400)
        s, d, _ = api.req('POST', '/api/campaigns', {'tpl_id': tpl_id, 'segment': 'nobody'})
        cnb = d['camp_id']
        s, d, _ = api.req('POST', '/api/run', {'camp_id': cnb, 'request_id': 'p4-empty'})
        stat = next(c for c in api.state()['campaigns'] if c['camp_id'] == cnb)['status']
        run.check('A-45', 'F-10/NFR-06', 'Пустой сегмент', '400, кампания остаётся draft', f'{s} {d}; статус {stat}', s == 400 and stat == 'draft')
        # формулы в CSV
        api.req('POST', '/api/import', {'format': 'json', 'content': json.dumps([{'client_id': 'F1', 'email': 'f1@example.test', 'segment': '=1+1', 'consent_flag': True}])})
        s, d, _ = api.req('POST', '/api/campaigns', {'tpl_id': tpl_id, 'segment': '=1+1'})
        api.req('POST', '/api/run', {'camp_id': d['camp_id'], 'request_id': 'p4-formula'})
        s, raw, _ = api.req('GET', '/api/export/kpi.csv')
        seg = next(r for r in csv_rows(raw) if r['camp_id'] == d['camp_id'])['segment']
        run.check('A-46', 'NFR-03', 'Формула в текстовом поле CSV', "Экспорт с префиксом ' (=1+1 → '=1+1)", seg, seg == "'=1+1")
        # NFR-01: 100 адресатов (вернуть согласие C001)
        api.req('POST', '/api/consent', {'client_id': 'C001', 'consent_flag': True})
        timings = []
        for i in range(5):
            s, d, _ = api.req('POST', '/api/campaigns', {'tpl_id': tpl_id, 'segment': 'demo'})
            t0 = time.perf_counter()
            s, r, _ = api.req('POST', '/api/run', {'camp_id': d['camp_id'], 'request_id': f'p4-nfr01-{i}'})
            timings.append(round(time.perf_counter() - t0, 3))
            assert s == 200, r
        sent = [c for c in api.state()['campaigns'] if c['run_id'] and c['run_id'].startswith('p4-nfr01')]
        run.check('A-47', 'NFR-01', '5 запусков по 100 адресатов: время ответа /api/run', '≤ 3 с каждый',
                  f'{timings} с; адресатов {[c["sent"] + c["failed"] for c in sent]}', max(timings) <= 3 and all(c['sent'] + c['failed'] == 100 for c in sent))
        # NFR-06: БД заблокирована
        locker = sqlite3.connect(str(db), timeout=1, isolation_level=None)
        locker.execute('BEGIN EXCLUSIVE')
        t0 = time.perf_counter()
        s_w, d_w, _ = api.req('POST', '/api/consent', {'client_id': 'C002', 'consent_flag': False})
        s_r, d_r, _ = api.req('GET', '/api/state')
        waited = round(time.perf_counter() - t0, 1)
        locker.execute('ROLLBACK')
        locker.close()
        c002 = next(c for c in api.state()['clients'] if c['client_id'] == 'C002')['consent_flag']
        run.check('A-48', 'NFR-06', 'БД недоступна (эксклюзивная блокировка)', 'Понятная ошибка, данные не изменены',
                  f'запись: {s_w} {d_w}; чтение: {s_r} {d_r}; ожидание {waited} с; C002 consent={c002}',
                  s_w in (400, 500) and s_r == 500 and c002 == 1)
        # Перезапуск сервера с той же БД
        proc.terminate(); proc.wait(10)
        proc = start_server(repo, port, db, server_log)
        st = Api(port).login('marketer').state()
        run.check('A-49', 'F-05', 'Перезапуск сервера с той же БД', 'Шаблон и кампании сохранились',
                  f"шаблон есть={any(t['tpl_id'] == tpl_id for t in st['templates'])}; кампаний {len(st['campaigns'])}",
                  any(t['tpl_id'] == tpl_id for t in st['templates']) and len(st['campaigns']) >= 8)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:
            proc.kill()
        server_log.close()
        env['finished_msk'] = datetime.now(MSK).isoformat(timespec='seconds')
        env['console_errors'] = console
        (out / 'results.json').write_text(json.dumps(dict(env=env, checks=run.checks), ensure_ascii=False, indent=1), encoding='utf-8')
        lines = ['| ID | Требование | Сценарий | Ожидание | Факт | Итог | Доказательство |', '| --- | --- | --- | --- | --- | --- | --- |']
        for c in run.checks:
            fact = c['actual'].replace('|', '/').replace('\n', ' ')
            lines.append(f"| {c['id']} | {c['req']} | {c['scenario']} | {c['expected']} | {fact} | {c['status']} | {c['evidence']} |")
        (out / 'results-table.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        tmp.cleanup()
    fails = [c['id'] for c in run.checks if c['status'] != 'OK']
    print('TOTAL', len(run.checks), 'FAIL', fails)


if __name__ == '__main__':
    main()
