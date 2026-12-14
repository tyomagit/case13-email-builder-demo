"""Case 13: local-only demonstrator, Python standard library, no real mail."""
import argparse
import csv
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
MAX_BODY = 1_000_000


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


def url(value):
    if not isinstance(value, str) or len(value) > 2000:
        raise Problem('Слишком длинная ссылка')
    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise Problem('Ссылка должна начинаться с http:// или https://')
    return value


def clean_blocks(blocks):
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 100:
        raise Problem('Добавьте от 1 до 100 блоков')
    result = []
    for b in blocks:
        if not isinstance(b, dict) or b.get('type') not in ('heading', 'text', 'image', 'button'):
            raise Problem('Неизвестный тип блока')
        content = b.get('content', '')
        if not isinstance(content, str) or len(content) > 10000:
            raise Problem('Содержимое блока должно быть текстом до 10 000 символов')
        color, align, size = b.get('color', '#18364b'), b.get('align', 'left'), b.get('size', 18)
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', str(color)) or align not in ('left', 'center', 'right'):
            raise Problem('Неверные настройки оформления')
        if not isinstance(size, int) or not 12 <= size <= 48:
            raise Problem('Размер текста: от 12 до 48')
        item = dict(type=b['type'], content=content, color=color, align=align, size=size)
        if b['type'] in ('image', 'button'):
            item['url'] = url(b.get('url', 'https://example.test'))
        result.append(item)
    return result


CLIENT_FIELDS = ('client_id', 'email', 'segment', 'consent_flag')

# Разрешённые переходы статуса кампании. scheduled/failed зарезервированы схемой,
# но в ручном демо не выставляются: см. docs/integration/api-contract.md.
TRANSITIONS = {
    'draft': ('scheduled', 'processing'),
    'scheduled': ('processing',),
    'processing': ('finished', 'failed'),
    'finished': (),
    'failed': (),
}


def csv_rows(content):
    """Разбирает CSV клиентов, проверяя заголовки до разбора строк."""
    try:
        table = list(csv.reader(io.StringIO(content.lstrip('\ufeff'))))
    except csv.Error:
        raise Problem('Не удалось разобрать CSV')
    if not table:
        raise Problem('CSV: файл пуст')
    headers = [str(h).strip() for h in table[0]]
    missing = [f for f in CLIENT_FIELDS if f not in headers]
    if missing:
        raise Problem('CSV: нет обязательных колонок: ' + ', '.join(missing))
    if len(set(headers)) != len(headers):
        raise Problem('CSV: повторяющиеся заголовки колонок')
    rows = []
    for n, values in enumerate(table[1:], 1):
        if not any(str(v).strip() for v in values):
            continue
        if len(values) > len(headers):
            raise Problem(f'CSV, строка {n}: колонок больше, чем в заголовке')
        rows.append({h: (str(values[i]) if i < len(values) else '') for i, h in enumerate(headers)})
    return rows


def render_html(blocks):
    body = []
    for b in clean_blocks(blocks):
        text = html.escape(b['content']).replace('\n', '<br>')
        style = f"color:{b['color']};text-align:{b['align']};font-size:{b['size']}px;padding:12px 24px"
        if b['type'] == 'image':
            inner = f'<img src="{html.escape(b["url"], quote=True)}" alt="{html.escape(b["content"], quote=True)}" style="max-width:100%" referrerpolicy="no-referrer">'
        elif b['type'] == 'button':
            inner = f'<a href="{html.escape(b["url"], quote=True)}" style="background:#187b69;color:white;padding:12px 24px;text-decoration:none;border-radius:6px">{text}</a>'
        else:
            tag = 'h2' if b['type'] == 'heading' else 'p'
            inner = f'<{tag} style="margin:0">{text}</{tag}>'
        body.append(f'<div style="{style}">{inner}</div>')
    return '<!doctype html><html lang="ru"><meta charset="utf-8"><body style="font-family:Arial;background:#f3f5f7"><main style="max-width:600px;margin:auto;background:white;padding:20px 0">' + ''.join(body) + '</main></body></html>'


class Store:
    def __init__(self, path):
        self.path = str(path)
        with self.connect() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS users(login TEXT PRIMARY KEY, salt TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, login TEXT REFERENCES users(login), csrf TEXT, expires REAL);
            CREATE TABLE IF NOT EXISTS clients(client_id TEXT PRIMARY KEY, email TEXT NOT NULL, segment TEXT NOT NULL, consent_flag INTEGER NOT NULL CHECK(consent_flag IN (0,1)), updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS templates(tpl_id TEXT PRIMARY KEY,name TEXT NOT NULL,blocks_json TEXT NOT NULL,html_body TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,ready_at TEXT);
            CREATE TABLE IF NOT EXISTS campaigns(camp_id TEXT PRIMARY KEY,tpl_id TEXT NOT NULL REFERENCES templates(tpl_id),segment TEXT NOT NULL,scheduled_at TEXT NOT NULL,status TEXT NOT NULL,run_id TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS delivery_log(log_id INTEGER PRIMARY KEY AUTOINCREMENT,camp_id TEXT NOT NULL REFERENCES campaigns(camp_id),client_id TEXT NOT NULL REFERENCES clients(client_id),request_id TEXT NOT NULL UNIQUE,status TEXT NOT NULL,ts TEXT NOT NULL,error TEXT);
            CREATE TABLE IF NOT EXISTS audit_log(event_id TEXT PRIMARY KEY,login TEXT,action TEXT,entity_id TEXT,ts TEXT,details TEXT);
            CREATE VIEW IF NOT EXISTS analytics_outcomes AS
              SELECT d.camp_id,c.segment,d.status,COUNT(*) AS total FROM delivery_log d JOIN campaigns c ON c.camp_id=d.camp_id
              WHERE d.log_id=(SELECT MAX(x.log_id) FROM delivery_log x WHERE x.camp_id=d.camp_id AND x.client_id=d.client_id)
              GROUP BY d.camp_id,c.segment,d.status;
            CREATE VIEW IF NOT EXISTS analytics_templates AS
              SELECT tpl_id,name,created_at,ready_at,(julianday(ready_at)-julianday(created_at))*1440 AS minutes FROM templates;
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def seed(self):
        with self.connect() as db:
            for login, role in [('marketer', 'marketer'), ('analyst', 'analyst'), ('admin', 'admin')]:
                salt = secrets.token_hex(16)
                digest = hashlib.pbkdf2_hmac('sha256', b'demo-case13', salt.encode(), 120000).hex()
                db.execute('INSERT OR IGNORE INTO users VALUES (?,?,?,?)', (login, salt, digest, role))
            if not db.execute('SELECT 1 FROM clients LIMIT 1').fetchone():
                rows = csv.DictReader(io.StringIO((ROOT / 'data/sample/clients.csv').read_text(encoding='utf-8-sig')))
                db.executemany('INSERT INTO clients VALUES(?,?,?,?,?)', [(r['client_id'],r['email'],r['segment'],int(r['consent_flag']=='true'),now()) for r in rows])
            if not db.execute('SELECT 1 FROM templates LIMIT 1').fetchone():
                blocks = [dict(type='heading',content='Письмо, которое легко собрать',size=28),dict(type='text',content='Привет! Это учебная рассылка команды кейса 13. Собирайте письмо из блоков и проверяйте результат.'),dict(type='button',content='Узнать больше',url='https://example.test')]
                blocks = clean_blocks(blocks)
                for i in range(1,4):
                    db.execute('INSERT INTO templates VALUES(?,?,?,?,?,?,?)',(f'T{i}',f'Демо-шаблон {i}',json.dumps(blocks,ensure_ascii=False),render_html(blocks),now(),now(),None))

    @staticmethod
    def audit(db, actor, action, entity='', details=''):
        db.execute('INSERT INTO audit_log VALUES(?,?,?,?,?,?)',(uid(),actor['login'],action,entity,now(),details))

    def login(self, login, password):
        with self.connect() as db:
            row = db.execute('SELECT * FROM users WHERE login=?',(login,)).fetchone()
            digest = hashlib.pbkdf2_hmac('sha256', str(password).encode(), (row['salt'] if row else '0'*32).encode(),120000).hex()
            if not row or not hmac.compare_digest(digest,row['password_hash']):
                raise Problem('Неверный логин или пароль',401)
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            db.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
            db.execute('INSERT INTO sessions VALUES(?,?,?,?)',(token,login,csrf,time.time()+8*3600))
            return dict(login=login,role=row['role'],csrf=csrf),token

    def actor(self, token):
        with self.connect() as db:
            row = db.execute('SELECT u.login,u.role,s.csrf FROM sessions s JOIN users u ON u.login=s.login WHERE s.token=? AND s.expires>?',(token,time.time())).fetchone()
        if not row:raise Problem('Войдите в демо',401)
        return dict(row)

    @staticmethod
    def allow(actor):
        if actor['role'] not in ('marketer','admin'):raise Problem('Для этой роли доступно только чтение',403)

    def state(self):
        with self.connect() as db:
            result = {name:[dict(x) for x in db.execute('SELECT * FROM '+name)] for name in ('clients','templates','campaigns','delivery_log','audit_log','analytics_outcomes','analytics_templates')}
        for t in result['templates']:t['blocks']=json.loads(t.pop('blocks_json'))
        for c in result['campaigns']:
            counts={x['status']:x['total'] for x in result['analytics_outcomes'] if x['camp_id']==c['camp_id']}
            c['sent'],c['failed'],c['queued']=[counts.get(k,0) for k in ('sent','failed','queued')]
            denominator=c['sent']+c['failed'];c['success_rate']=c['sent']/denominator if denominator else None
        return result

    def import_clients(self, actor, format, content):
        self.allow(actor)
        if not isinstance(content,str) or len(content.encode())>MAX_BODY:raise Problem('Файл слишком большой')
        if format=='json':
            try:rows=json.loads(content)
            except json.JSONDecodeError:raise Problem('Не удалось разобрать файл')
        elif format=='csv':rows=csv_rows(content)
        else:raise Problem('Выберите CSV или JSON')
        if not isinstance(rows,list) or not 1<=len(rows)<=10000:raise Problem('Ожидается список от 1 до 10 000 клиентов')
        counts={}
        for r in rows:
            if isinstance(r,dict):counts[str(r.get('client_id',''))]=counts.get(str(r.get('client_id','')),0)+1
        valid,errors=[],[]
        for n,r in enumerate(rows,1):
            try:
                if not isinstance(r,dict):raise Problem('Ожидается объект клиента')
                cid,email,segment=[r.get(k,'') for k in ('client_id','email','segment')]
                if not all(isinstance(v,str) and v.strip() and len(v)<=250 for v in (cid,email,segment)):raise Problem('Проверьте обязательные поля')
                if counts[cid]>1:raise Problem('Повтор client_id внутри файла')
                if not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+',email):raise Problem('Неверный e-mail')
                consent=r.get('consent_flag')
                if type(consent) is bool:flag=int(consent)
                elif isinstance(consent,str) and consent.lower() in ('true','false'):flag=int(consent.lower()=='true')
                else:raise Problem('consent_flag: только true или false')
                valid.append((cid,email,segment,flag))
            except Problem as e:errors.append(dict(row=n,error=str(e)))
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            existing={r['client_id']:r for r in db.execute('SELECT client_id,email,segment,consent_flag FROM clients')}
            stamp=now();created=updated=unchanged=0
            for cid,email,segment,flag in valid:
                old=existing.get(cid)
                if old is None:
                    db.execute('INSERT INTO clients VALUES(?,?,?,?,?)',(cid,email,segment,flag,stamp));created+=1
                elif (old['email'],old['segment'],old['consent_flag'])==(email,segment,flag):
                    # Неизменённая запись не трогает updated_at: импорт идемпотентен.
                    unchanged+=1
                else:
                    db.execute('UPDATE clients SET email=?,segment=?,consent_flag=?,updated_at=? WHERE client_id=?',(email,segment,flag,stamp,cid));updated+=1
            accepted=created+updated+unchanged
            self.audit(db,actor,'import_clients',details=json.dumps(dict(accepted=accepted,created=created,updated=updated,unchanged=unchanged,errors=len(errors))))
        return dict(accepted=accepted,created=created,updated=updated,unchanged=unchanged,errors=errors)

    def template(self, actor, payload):
        self.allow(actor); blocks=clean_blocks(payload.get('blocks')); name=payload.get('name','')
        if not isinstance(name,str) or not 1<=len(name.strip())<=150:raise Problem('Название: от 1 до 150 символов')
        template_id=payload.get('tpl_id') or uid()
        with self.connect() as db:
            old=db.execute('SELECT * FROM templates WHERE tpl_id=?',(template_id,)).fetchone();stamp=now()
            db.execute('INSERT INTO templates VALUES(?,?,?,?,?,?,?) ON CONFLICT(tpl_id) DO UPDATE SET name=excluded.name,blocks_json=excluded.blocks_json,html_body=excluded.html_body,updated_at=excluded.updated_at,ready_at=excluded.ready_at',(template_id,name,json.dumps(blocks,ensure_ascii=False),render_html(blocks),old['created_at'] if old else stamp,stamp,(old['ready_at'] if old else None) or (stamp if payload.get('ready') else None)))
            self.audit(db,actor,'save_template',template_id)
        return dict(tpl_id=template_id)

    def campaign(self, actor, tpl_id, segment):
        self.allow(actor)
        if not isinstance(segment,str) or not segment.strip():raise Problem('Выберите сегмент')
        with self.connect() as db:
            if not db.execute('SELECT 1 FROM templates WHERE tpl_id=?',(tpl_id,)).fetchone():raise Problem('Шаблон не найден')
            cid=uid();db.execute('INSERT INTO campaigns VALUES(?,?,?,?,?,NULL)',(cid,tpl_id,segment,now(),'draft'));self.audit(db,actor,'create_campaign',cid)
        return dict(camp_id=cid)

    @staticmethod
    def transition(db, camp_id, target):
        row=db.execute('SELECT status FROM campaigns WHERE camp_id=?',(camp_id,)).fetchone()
        if not row:raise Problem('Кампания не найдена',404)
        current=row['status']
        if target not in TRANSITIONS.get(current,()):raise Problem(f'Недопустимый переход статуса кампании: {current} → {target}',409)
        db.execute('UPDATE campaigns SET status=? WHERE camp_id=?',(target,camp_id))

    def _send(self, db, camp_id, client_id, request_id):
        if not isinstance(request_id,str) or not 1<=len(request_id)<=200:raise Problem('Нужен request_id длиной до 200 символов')
        old=db.execute('SELECT * FROM delivery_log WHERE request_id=?',(request_id,)).fetchone()
        if old:
            if (old['camp_id'],old['client_id'])!=(camp_id,client_id):raise Problem('Ключ уже использован для другого запроса',409)
            return dict(old)
        campaign=db.execute('SELECT * FROM campaigns WHERE camp_id=?',(camp_id,)).fetchone()
        client=db.execute('SELECT * FROM clients WHERE client_id=?',(client_id,)).fetchone()
        if not campaign or not client:raise Problem('Кампания или клиент не найдены')
        # Новая попытка возможна только пока кампания обрабатывается; повтор
        # сохранённого request_id выше разрешён и после finished.
        if campaign['status']!='processing':raise Problem('Новые попытки допускаются только во время обработки кампании',409)
        if not client['consent_flag'] or client['segment']!=campaign['segment']:raise Problem('Нет согласия или клиент вне сегмента',403)
        # Fixed fixture: C100 fails; no SMTP, network request, or randomness.
        status='failed' if client_id=='C100' else 'sent'
        db.execute('INSERT INTO delivery_log(camp_id,client_id,request_id,status,ts,error) VALUES(?,?,?,?,?,?)',(camp_id,client_id,request_id,status,now(),'Учебный отказ C100' if status=='failed' else None))
        return dict(db.execute('SELECT * FROM delivery_log WHERE request_id=?',(request_id,)).fetchone())

    def send(self, actor, camp_id, client_id, request_id):
        self.allow(actor)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');result=self._send(db,camp_id,client_id,request_id);self.audit(db,actor,'mock_send',camp_id)
        return result

    def run(self, actor, camp_id, request_id):
        self.allow(actor)
        if not isinstance(request_id,str) or not 1<=len(request_id)<=100:raise Problem('Нужен ключ запуска до 100 символов')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            c=db.execute('SELECT * FROM campaigns WHERE camp_id=?',(camp_id,)).fetchone()
            if not c:raise Problem('Кампания не найдена',404)
            if c['status']=='finished' and c['run_id']==request_id:return dict(camp_id=camp_id,replayed=True)
            if c['status']!='draft' and c['status']!='scheduled':raise Problem('Кампания уже обработана',409)
            if db.execute('SELECT 1 FROM campaigns WHERE run_id=?',(request_id,)).fetchone():raise Problem('Ключ запуска занят',409)
            clients=db.execute('SELECT client_id FROM clients WHERE segment=? AND consent_flag=1 ORDER BY client_id',(c['segment'],)).fetchall()
            if not clients:raise Problem('В сегменте нет клиентов с согласием')
            db.execute('UPDATE campaigns SET run_id=? WHERE camp_id=?',(request_id,camp_id))
            self.transition(db,camp_id,'processing')
            for client in clients:self._send(db,camp_id,client['client_id'],request_id+':'+client['client_id'])
            self.transition(db,camp_id,'finished');self.audit(db,actor,'run_campaign',camp_id)
        return dict(camp_id=camp_id,replayed=False)

    def consent(self, actor, client_id, value):
        self.allow(actor)
        if type(value) is not bool:raise Problem('Согласие должно быть true или false')
        with self.connect() as db:
            if not db.execute('SELECT 1 FROM clients WHERE client_id=?',(client_id,)).fetchone():raise Problem('Клиент не найден',404)
            db.execute('UPDATE clients SET consent_flag=?,updated_at=? WHERE client_id=?',(int(value),now(),client_id));self.audit(db,actor,'update_consent',client_id)
        return dict(updated=True)


class Handler(BaseHTTPRequestHandler):
    def check_host(self):
        port=self.server.server_port
        if self.headers.get('Host') not in (f'127.0.0.1:{port}',f'localhost:{port}'):
            raise Problem('Используйте локальный адрес приложения',403)

    def log_message(self, fmt, *args):
        # Do not log bodies, passwords, cookies or session tokens.
        print('%s %s' % (self.command,self.path.split('?')[0]),flush=True)

    def reply(self, body, status=200, kind='application/json; charset=utf-8', cookie=None):
        if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' https:; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers();self.wfile.write(body)

    def token(self):
        cookie=SimpleCookie()
        try:cookie.load(self.headers.get('Cookie',''))
        except Exception:return ''
        return cookie['session'].value if 'session' in cookie else ''

    def body(self):
        if self.headers.get('Content-Type','').split(';')[0]!='application/json':raise Problem('Ожидается application/json',415)
        try:length=int(self.headers.get('Content-Length','0'))
        except ValueError:raise Problem('Неверная длина запроса')
        if not 0<length<=MAX_BODY:raise Problem('Размер запроса должен быть до 1 МБ',413)
        try:obj=json.loads(self.rfile.read(length))
        except (UnicodeDecodeError,json.JSONDecodeError):raise Problem('Неверный JSON')
        if not isinstance(obj,dict):raise Problem('Ожидается объект JSON')
        return obj

    def do_GET(self):
        try:
            self.check_host()
            path=urlparse(self.path).path
            if path=='/health':return self.reply(dict(status='ok',mode='local-demo',real_email=False))
            if path.startswith('/api/'):
                actor=self.server.store.actor(self.token())
                if path=='/api/me':return self.reply(actor)
                state=self.server.store.state()
                if path=='/api/state':return self.reply(state)
                exports={'/api/export/log.csv':('delivery_log',('camp_id','client_id','status','ts','error','request_id')),'/api/export/kpi.csv':('campaigns',('camp_id','segment','sent','failed','queued','success_rate')),'/api/export/templates.csv':('analytics_templates',('tpl_id','name','created_at','ready_at','minutes'))}
                if path in exports:
                    key,cols=exports[path];stream=io.StringIO();writer=csv.DictWriter(stream,cols,extrasaction='ignore');writer.writeheader()
                    for row in state[key]:
                        # Quarantine spreadsheet formulas in text fields on export.
                        writer.writerow({k:("'"+str(row.get(k,'')) if isinstance(row.get(k),str) and row[k].lstrip().startswith(('=','+','-','@')) else row.get(k,'')) for k in cols})
                    return self.reply(stream.getvalue().encode('utf-8-sig'),kind='text/csv; charset=utf-8')
                raise Problem('Маршрут не найден',404)
            static={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/illustration.svg':'illustration.svg'}
            if path not in static:raise Problem('Страница не найдена',404)
            file=ROOT/'web'/static[path];kind={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml'}[file.suffix]
            self.reply(file.read_bytes(),kind=kind+'; charset=utf-8')
        except Problem as e:self.reply(dict(error=str(e)),e.status)
        except Exception:self.reply(dict(error='Не удалось прочитать данные'),500)

    def do_POST(self):
        try:
            self.check_host()
            path=urlparse(self.path).path
            origin=self.headers.get('Origin')
            if origin and origin!=f'http://{self.headers.get("Host")}':raise Problem('Запрос с другого сайта запрещён',403)
            body=self.body();store=self.server.store
            if path=='/api/login':
                actor,token=store.login(body.get('login'),body.get('password'))
                return self.reply(actor,cookie=f'session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800')
            actor=store.actor(self.token())
            if not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),actor['csrf']):raise Problem('Обновите страницу и повторите запрос',403)
            if path=='/api/logout':
                with store.connect() as db:db.execute('DELETE FROM sessions WHERE token=?',(self.token(),))
                return self.reply(dict(ok=True),cookie='session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
            if path=='/api/import':result=store.import_clients(actor,body.get('format'),body.get('content'))
            elif path=='/api/templates':result=store.template(actor,body)
            elif path=='/api/campaigns':result=store.campaign(actor,body.get('tpl_id'),body.get('segment'))
            elif path=='/api/run':result=store.run(actor,body.get('camp_id'),body.get('request_id'))
            elif path=='/mail/send':result=store.send(actor,body.get('camp_id'),body.get('client_id'),body.get('request_id'))
            elif path=='/api/consent':result=store.consent(actor,body.get('client_id'),body.get('consent_flag'))
            else:raise Problem('Маршрут не найден',404)
            self.reply(result)
        except Problem as e:self.reply(dict(error=str(e)),e.status)
        except (sqlite3.Error,TypeError,ValueError):self.reply(dict(error='Некорректный запрос или ошибка базы данных'),400)
        except Exception:self.reply(dict(error='Внутренняя ошибка сервера'),500)


def server(store, port=8765):
    httpd=ThreadingHTTPServer(('127.0.0.1',port),Handler);httpd.store=store;return httpd


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--port',type=int,default=8765);parser.add_argument('--db',default=str(ROOT/'var/demo.sqlite'));args=parser.parse_args()
    Path(args.db).parent.mkdir(parents=True,exist_ok=True);store=Store(args.db);store.seed()
    httpd=server(store,args.port)
    print(f'Case 13: http://127.0.0.1:{args.port} (local demo, no real mail)',flush=True)
    try:httpd.serve_forever()
    except KeyboardInterrupt:pass
