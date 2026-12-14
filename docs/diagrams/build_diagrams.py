#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P4 diagram generator for case 13 (editable source -> SVG -> PNG).

Usage: python3 docs/diagrams/build_diagrams.py [--only name1,name2]
SVG files are the editable sources (text + vector, Arial/Helvetica);
PNG exports are rendered by headless Google Chrome at 2x.
Facts match case13-repo HEAD 698db36 (app.py, web/, tests/) and P1/P3 handoffs.
"""
import argparse, html, math, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PNG_DIR = HERE / 'png'
IMG_DIR = ROOT / 'docs' / 'images'
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
FONT = 'Arial, Helvetica, sans-serif'

INK = '#18364b'; BODY = '#334155'; MUTED = '#64748b'; LINE = '#94a3b8'
BORDER = '#cbd5e1'; BG = '#f3f5f7'; WHITE = '#ffffff'
TEAL = '#187b69'; TEAL_BG = '#e9f5f2'; TEAL_LINE = '#7fc3b6'
AMBER = '#b45309'; AMBER_BG = '#fff7e8'; AMBER_LINE = '#e0a458'
BLUE = '#2563eb'; BLUE_BG = '#eef4ff'; BLUE_LINE = '#93b4f5'
RED = '#b91c1c'; RED_BG = '#fdeeee'; RED_LINE = '#e59a9a'
GRAY_BG = '#f1f5f9'; PURPLE = '#6d28d9'; PURPLE_BG = '#f3efff'; PURPLE_LINE = '#b9a4f0'

def esc(s):
    return html.escape(str(s), quote=True)

def wrap(text, max_chars):
    lines = []
    for para in str(text).split('\n'):
        words = para.split()
        cur = ''
        for w in words:
            t = (cur + ' ' + w).strip()
            if len(t) <= max_chars:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines or ['']

class Canvas:
    def __init__(self, title, subtitle, w=1600, h=900, tag='', footer=None):
        self.w, self.h = w, h
        self.p = []
        self.defs = []
        self.p.append('<rect width="%d" height="%d" fill="%s"/>' % (w, h, BG))
        T = 54
        self.p.append('<text x="48" y="%d" font-family="%s" font-size="30" font-weight="700" fill="%s">%s</text>' % (T, FONT, INK, esc(title)))
        self.p.append('<text x="48" y="%d" font-family="%s" font-size="14.5" fill="%s">%s</text>' % (T + 27, FONT, MUTED, esc(subtitle)))
        if tag:
            tw = len(tag) * 7.3 + 28
            self.rect(w - 48 - tw, 30, tw, 30, fill=WHITE, stroke=BORDER, rx=15)
            self.p.append('<text x="%d" y="50" font-family="%s" font-size="12" fill="%s" text-anchor="middle">%s</text>' % (w - 48 - tw / 2, FONT, MUTED, esc(tag)))
        if footer:
            self.p.append('<line x1="48" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (h - 50, w - 48, h - 50, '#dbe3ea'))
            self.p.append('<text x="48" y="%d" font-family="%s" font-size="12" fill="%s">%s</text>' % (h - 24, FONT, MUTED, esc(footer)))
        self.p.append('<text x="%d" y="%d" font-family="%s" font-size="11.5" fill="%s" text-anchor="end">Кейс 13 · P4 · 14.12.2026</text>' % (w - 48, h - 24, FONT, '#94a3b8'))

    def add(self, s):
        self.p.append(s)

    def text(self, x, y, s, size=13, weight=400, fill=INK, anchor='start', italic=False, ls=None, opacity=None):
        extra = ''
        if italic: extra += ' font-style="italic"'
        if ls is not None: extra += ' letter-spacing="%s"' % ls
        if opacity is not None: extra += ' opacity="%s"' % opacity
        self.p.append('<text x="%s" y="%s" font-family="%s" font-size="%s" font-weight="%s" fill="%s" text-anchor="%s"%s>%s</text>' % (x, y, FONT, size, weight, fill, anchor, extra, esc(s)))

    def rect(self, x, y, w, h, fill=WHITE, stroke=BORDER, sw=1.5, rx=12, dash=None, opacity=None):
        d = ' stroke-dasharray="%s"' % dash if dash else ''
        o = ' opacity="%s"' % opacity if opacity is not None else ''
        self.p.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" stroke="%s" stroke-width="%s"%s%s/>' % (x, y, w, h, rx, fill, stroke, sw, d, o))

    def lines(self, x, y, s, width, fs=13, fill=BODY, weight=400, lh=1.38, anchor='start', max_chars=None):
        mc = max_chars or max(8, int(width / (fs * 0.555)))
        ls = wrap(s, mc)
        cy = y
        for ln in ls:
            self.text(x, cy, ln, size=fs, weight=weight, fill=fill, anchor=anchor)
            cy += fs * lh
        return cy

    def card(self, x, y, w, h, title, desc='', *, kind='', accent=INK, fill=WHITE, stroke=BORDER, dashed=False,
             title_fs=16.5, desc_fs=12.6, title_color=INK, badge=None, badge_fill=TEAL_BG, badge_fg=TEAL, icon=None, title_lines=2):
        self.rect(x, y, w, h, fill=fill, stroke=stroke, rx=12, dash=('6 5' if dashed else None))
        if accent:
            self.p.append('<rect x="%s" y="%s" width="4.5" height="%s" rx="2.2" fill="%s"/>' % (x + 1, y + 12, h - 24, accent))
        tx = x + 20
        cy = y + 18
        if icon == 'person':
            cxp, cyp = x + 34, y + 34
            self.p.append('<circle cx="%s" cy="%s" r="9" fill="%s"/>' % (cxp, cyp, accent))
            self.p.append('<path d="M %s %s C %s %s %s %s %s %s Z" fill="%s"/>' % (cxp - 16, cyp + 26, cxp - 16, cyp + 8, cxp + 16, cyp + 8, cxp + 16, cyp + 26, accent))
            tx = x + 62
        if kind:
            self.text(tx, cy, kind.upper(), size=10, weight=700, fill=accent if accent else MUTED, ls='0.9')
            cy += 18
        tl = wrap(title, max(10, int((w - (tx - x) - 24) / (title_fs * 0.56))))[:title_lines]
        for ln in tl:
            self.text(tx, cy + title_fs * 0.82, ln, size=title_fs, weight=700, fill=title_color)
            cy += title_fs * 1.22
        if desc:
            cy += 3
            self.lines(tx, cy + desc_fs * 0.85, desc, w - (tx - x) - 22, fs=desc_fs, fill=BODY)
        if badge:
            bw = len(badge) * 6.6 + 20
            bx = x + w - bw - 12
            by = y + 12
            self.rect(bx, by, bw, 22, fill=badge_fill, stroke='none', rx=11)
            self.text(bx + bw / 2, by + 15, badge, size=10.5, weight=700, fill=badge_fg, anchor='middle')

    def pill(self, x, y, text, fill=TEAL_BG, fg=TEAL, fs=11.5, weight=700, pad=10, h=24):
        w = len(text) * fs * 0.55 + pad * 2
        self.rect(x, y, w, h, fill=fill, stroke='none', rx=h / 2)
        self.text(x + w / 2, y + h * 0.7, text, size=fs, weight=weight, fill=fg, anchor='middle')
        return w

    def add_markers(self, colors):
        for c in colors:
            cid = c.replace('#', '')
            self.defs.append('<marker id="arr-%s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="%s"/></marker>' % (cid, c))

    def arrow(self, x1, y1, x2, y2, *, color=LINE, lw=1.8, dash=None, both=False, label=None, lx=None, ly=None, anchor='middle',
              fs=11.5, label_fill=None, label_fg=None, bg=BG):
        cid = color.replace('#', '')
        d = ' stroke-dasharray="%s"' % dash if dash else ''
        m1 = ' marker-start="url(#arr-%s)"' % cid if both else ''
        self.p.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"%s marker-end="url(#arr-%s)"%s/>' % (x1, y1, x2, y2, color, lw, d, cid, m1))
        if label:
            self.arrow_label(lx if lx is not None else (x1 + x2) / 2, ly if ly is not None else (y1 + y2) / 2, label, fill=label_fill or label_fg or color, bg=bg, anchor=anchor, fs=fs)

    def arrow_label(self, x, y, label, *, fill=LINE, bg=BG, fs=11.5, anchor='middle', weight=600):
        ls = wrap(label, 46)
        w = max(len(l) for l in ls) * fs * 0.56 + 12
        h = len(ls) * fs * 1.3 + 6
        if anchor == 'start':
            rx = x - 4
        elif anchor == 'end':
            rx = x - w + 4
        else:
            rx = x - w / 2
        self.rect(rx, y - h / 2, w, h, fill=bg, stroke='none', rx=4, opacity=0.92)
        cy = y - h / 2 + fs * 0.95 + 3
        for l in ls:
            self.text(x, cy, l, size=fs, weight=weight, fill=fill, anchor=anchor)
            cy += fs * 1.3

    def path_arrow(self, pts, *, color=LINE, lw=1.8, dash=None, label=None, lx=None, ly=None, anchor='middle', fs=11.5, bg=BG):
        cid = color.replace('#', '')
        d = 'M ' + ' L '.join('%s %s' % (p[0], p[1]) for p in pts)
        ds = ' stroke-dasharray="%s"' % dash if dash else ''
        self.p.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s"%s marker-end="url(#arr-%s)"/>' % (d, color, lw, ds, cid))
        if label:
            mx, my = (lx, ly) if lx is not None else pts[len(pts) // 2]
            self.arrow_label(mx, my, label, fill=color, bg=bg, anchor=anchor, fs=fs)

    def diamond(self, cx, cy, w=56, h=46, fill=WHITE, stroke=AMBER, sw=1.8, label=''):
        pts = '%s,%s %s,%s %s,%s %s,%s' % (cx, cy - h / 2, cx + w / 2, cy, cx, cy + h / 2, cx - w / 2, cy)
        self.p.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width="%s"/>' % (pts, fill, stroke, sw))
        if label:
            self.text(cx, cy + 4, label, size=11.5, weight=700, fill=INK, anchor='middle')

    def circle_event(self, cx, cy, r=15, kind='start', label='', lx=None, ly=None, anchor='start', color=TEAL):
        self.p.append('<circle cx="%s" cy="%s" r="%s" fill="%s" stroke="%s" stroke-width="2.2"/>' % (cx, cy, r, WHITE, color))
        if kind == 'end':
            self.p.append('<circle cx="%s" cy="%s" r="%s" fill="%s" stroke="%s" stroke-width="2.2"/>' % (cx, cy, r, color, color))
            self.p.append('<circle cx="%s" cy="%s" r="%s" fill="%s"/>' % (cx, cy, r * 0.72, WHITE))
            self.p.append('<circle cx="%s" cy="%s" r="%s" fill="%s"/>' % (cx, cy, r * 0.45, color))
        elif kind == 'error':
            self.p.append('<circle cx="%s" cy="%s" r="%s" fill="%s" stroke="%s" stroke-width="2.2"/>' % (cx, cy, r, color, color))
            self.p.append('<path d="M %s %s L %s %s M %s %s L %s %s" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>' % (cx - 5, cy - 5, cx + 5, cy + 5, cx + 5, cy - 5, cx - 5, cy + 5))
        if label:
            self.text(lx if lx is not None else cx, ly if ly is not None else cy + r + 17, label, size=11.2, weight=600, fill=BODY, anchor=anchor)

    def cylinder(self, x, y, w, h, title, lines=None, *, fill=WHITE, stroke=TEAL, accent=TEAL, title_fs=16.5, fs=12.5, badge=None):
        ry = 16
        self.p.append('<path d="M %s %s L %s %s A %s %s 0 0 0 %s %s L %s %s A %s %s 0 0 0 %s %s Z" fill="%s" stroke="%s" stroke-width="1.8"/>' % (x, y + ry, x, y + h - ry, w / 2, ry, x + w, y + h - ry, x + w, y + ry, w / 2, ry, x, y + ry, fill, stroke))
        self.p.append('<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s" stroke="%s" stroke-width="1.8"/>' % (x + w / 2, y + ry, w / 2, ry, fill, stroke))
        self.text(x + w / 2, y + ry + 5, title, size=title_fs, weight=700, fill=accent, anchor='middle')
        cy = y + ry + 28
        if lines:
            for ln in lines:
                for part in wrap(ln, int((w - 36) / (fs * 0.555))):
                    self.text(x + w / 2, cy, part, size=fs, fill=BODY, anchor='middle')
                    cy += fs * 1.35
        if badge:
            self.pill(x + w / 2 - (len(badge) * 6.6 + 20) / 2, y + h - 34, badge, fill=TEAL_BG, fg=TEAL, fs=10.5, h=22)

    def save(self, name, title=''):
        for c in (INK, LINE, TEAL, AMBER, BLUE, RED, PURPLE, MUTED):
            self.add_markers([c])
        svg = '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">\n<defs>\n%s\n</defs>\n%s\n</svg>\n' % (self.w, self.h, self.w, self.h, '\n'.join(self.defs), '\n'.join(self.p))
        out = HERE / (name + '.svg')
        out.write_text(svg, encoding='utf-8')
        return out

def render_png(svg_path, png_path, w, h, scale=2):
    svg = svg_path.read_text(encoding='utf-8')
    with tempfile.TemporaryDirectory() as td:
        hp = Path(td) / 'd.html'
        hp.write_text('<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;padding:0;background:%s}svg{display:block}</style></head><body>%s</body></html>' % (BG, svg), encoding='utf-8')
        cmd = [CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=%s' % scale,
               '--window-size=%d,%d' % (w, h), '--screenshot=%s' % png_path, 'file://' + str(hp)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if not png_path.exists() or png_path.stat().st_size < 1000:
            raise RuntimeError('render failed: ' + r.stderr[-500:])


# ============================================================ C4 Context
def build_c4_context():
    c = Canvas('C4 Context — Конструктор рассылок, кейс 13',
               'Фактическая граница системы и внешние участники. Локальный прототип: Python stdlib + JavaScript + SQLite; 1С — только аналитика и не подключена к сборке.',
               tag='Фактическое состояние · 14.12.2026')
    # actors
    c.card(55, 148, 300, 150, 'Маркетолог', 'Собирает письмо, импортирует клиентов, управляет согласиями, создаёт и запускает кампанию, смотрит журнал и KPI.', kind='Человек · пользователь', accent=BLUE, icon='person')
    c.card(55, 318, 300, 145, 'Аналитик', 'Смотрит веб-сводку и журнал, скачивает CSV. Изменять данные не может: read-only проверяется сервером (403).', kind='Человек · пользователь', accent=BLUE, icon='person')
    c.card(55, 485, 300, 140, 'Администратор', 'В демо имеет права маркетолога. Полное администрирование и очистка данных не реализованы.', kind='Человек · пользователь', accent=BLUE, icon='person')
    # system in scope
    c.card(470, 230, 540, 340, 'Конструктор рассылок — учебный прототип',
           'Локальное веб-приложение (localhost): Python stdlib + JavaScript + SQLite. Сборка писем из 4 блоков, импорт CSV/JSON, согласия, имитация кампании, журнал, KPI, CSV.',
           kind='Программная система · в границе проекта', accent=TEAL, stroke=TEAL, title_fs=20, desc_fs=13.4, badge='реализовано и проверено', badge_fill=TEAL_BG, badge_fg=TEAL)
    c.text(492, 405, 'Вне объёма: реальная отправка, CRM, трекинг открытий, персональные данные.', size=12.4, fill=BODY)
    c.text(492, 428, 'Сессии и CSRF — в SQLite; права проверяются на сервере: аналитик получает 403 на запись.', size=12.4, fill=BODY)
    x = 492
    for t in ['4 типа блоков', 'CSV/JSON импорт', 'имитация 99/1', 'SQLite', 'CSV-экспорт']:
        x += c.pill(x, 516, t, fill='#eef7f5', fg=TEAL, fs=11) + 8
    # external 1C
    c.card(1110, 220, 430, 210, '1С:Предприятие — «Аналитика рассылок»',
           'Обработка P1 (EPF): загрузка kpi.csv / templates.csv, графики исходов и времени подготовки. Прямое подключение к БД не выполнено. В сборке не интегрирована; проверена только по видео P1 (более ранний прогон).',
           kind='Внешняя система · аналитика', accent=AMBER, stroke=AMBER_LINE, fill=AMBER_BG, dashed=True, badge='не подключена', badge_fill='#fde9c8', badge_fg=AMBER, title_fs=16.5, desc_fs=12.6)
    # files
    c.card(1110, 470, 430, 150, 'CSV / JSON файлы (синтетика)',
           'Вход: clients.csv / clients.json, bad_email.csv, duplicate_id.csv. Выход: log.csv, kpi.csv, templates.csv (UTF-8 BOM, формулы экранируются).',
           kind='Данные · файлы', accent=BLUE, stroke=BLUE_LINE, fill=BLUE_BG, title_fs=16.5, desc_fs=12.6)
    # arrows
    c.arrow(355, 210, 470, 285, color=INK, label='браузер: сессия, CSRF', lx=412, ly=228, fs=10.8)
    c.arrow(355, 385, 470, 385, color=INK, label='только чтение', lx=412, ly=365, fs=10.8)
    c.arrow(355, 548, 470, 490, color=INK, label='права маркетолога (демо)', lx=412, ly=535, fs=10.8)
    c.arrow(1010, 320, 1110, 320, color=AMBER, dash='6 5', label='CSV\nkpi/templates', lx=1060, ly=286, fs=10.2)
    c.arrow(1110, 505, 1010, 480, color=BLUE, label='импорт', lx=1060, ly=482, fs=10.2)
    c.arrow(1010, 560, 1110, 580, color=BLUE, label='экспорт CSV', lx=1060, ly=585, fs=10.2)
    # legend
    ly = 812
    c.arrow(64, ly, 120, ly, color=INK); c.text(130, ly + 4, 'сплошная стрелка — реализованный обмен', size=12, fill=BODY)
    c.arrow(500, ly, 556, ly, color=AMBER, dash='6 5'); c.text(566, ly + 4, 'пунктир amber — внешняя система / не подтверждено в сборке', size=12, fill=BODY)
    c.text(64, ly + 30, 'Граница проекта: WEB + API + SQLite в одном локальном процессе. 1С и файлы — вне системы. P2 в сборке (77 тестов, контракт v1.1). Реальные письма не отправляются.', size=12, fill=MUTED)
    c.save('c4_context')
    return c.w, c.h

# ============================================================ C4 Container
def build_c4_container():
    c = Canvas('C4 Container — фактический контейнерный ландшафт прототипа',
               'WEB + API + SQLite в одном локальном запуске; P2 в сборке (77 тестов, контракт v1.1); 1С вынесена за границу и не подключена. Целевые React/FastAPI/PostgreSQL — только ADR-0001/0004.',
               tag='Фактическое состояние · 14.12.2026')
    # actors
    c.card(90, 118, 170, 72, 'Маркетолог', '', kind='пользователь', accent=BLUE, icon='person', title_fs=14.5)
    c.card(280, 118, 170, 72, 'Аналитик', '', kind='только чтение', accent=BLUE, icon='person', title_fs=14.5)
    c.card(470, 118, 170, 72, 'Администратор', '', kind='= маркетолог в демо', accent=BLUE, icon='person', title_fs=14.5)
    c.text(668, 150, 'Браузер: cookie-сессия (HttpOnly, SameSite=Strict),', size=11.8, fill=MUTED)
    c.text(668, 168, 'X-CSRF-Token; аналитику запись запрещена сервером (403).', size=11.8, fill=MUTED)
    # WEB
    c.card(90, 270, 360, 210, 'Веб-интерфейс (SPA без сборки)',
           'HTML + CSS + vanilla JavaScript: web/index.html, app.js, style.css. 5 разделов: Конструктор, Клиенты, Кампании, Аналитика, Журнал. Предпросмотр в sandbox-iframe, read-only UI аналитика, CSV через fetch + Blob.',
           kind='Контейнер · WEB', accent=BLUE, stroke=BLUE_LINE, title_fs=17, desc_fs=12.5, badge='реализовано', badge_fill=BLUE_BG, badge_fg=BLUE)
    xp = 112
    for t in ['5 разделов', 'sandbox iframe', 'read-only UI']:
        xp += c.pill(xp, 430, t, fill='#eef4ff', fg=BLUE, fs=10.5) + 7
    # API
    c.card(560, 250, 470, 240, 'HTTP-сервер приложения',
           'app.py, Python 3.11+ stdlib (http.server, sqlite3, csv, json, hashlib, hmac). Маршруты /api/* и /mail/send; сессии и CSRF; валидация; импорт; шаблоны; кампании и имитация; журнал, KPI; экспорт CSV; аудит.',
           kind='Контейнер · API', accent=TEAL, stroke=TEAL, title_fs=17, desc_fs=12.5, badge='реализовано', badge_fill=TEAL_BG, badge_fg=TEAL)
    c.text(582, 438, 'Без внешних зависимостей и сети; только 127.0.0.1; порт — --port.', size=11.8, fill=MUTED)
    # DB
    c.cylinder(1130, 250, 380, 232, 'DB — SQLite: var/*.sqlite',
               ['7 таблиц: users, sessions, clients, templates, campaigns, delivery_log, audit_log', '2 представления: analytics_outcomes, analytics_templates', 'FK ON · UNIQUE request_id · BEGIN IMMEDIATE'],
               badge='реализовано')
    # Files
    c.card(560, 580, 470, 140, 'CSV / JSON файлы (синтетика)',
           'data/sample/*: клиенты, ошибочные файлы; выгрузки log.csv, kpi.csv, templates.csv (UTF-8 BOM, формулы экранируются).',
           kind='Хранилище · файлы', accent=BLUE, stroke=BLUE_LINE, fill=BLUE_BG, title_fs=15.5, desc_fs=12.2)
    # 1C
    c.card(1130, 550, 380, 165, '1С:Предприятие — «Аналитика рассылок»',
           'Загрузка CSV вручную (обработка P1, EPF), графики исходов и времени подготовки. Не подключена к сборке; клип снят на более раннем прогоне P1.',
           kind='Внешняя система · аналитика', accent=AMBER, stroke=AMBER_LINE, fill=AMBER_BG, dashed=True, badge='не подключена', badge_fill='#fde9c8', badge_fg=AMBER, title_fs=14.5, desc_fs=11.8)
    # arrows actors -> WEB
    c.arrow(175, 190, 175, 270, color=INK)
    c.arrow(365, 190, 320, 270, color=INK)
    c.arrow(555, 190, 430, 270, color=INK)
    # WEB -> API
    c.arrow(450, 340, 560, 340, color=INK, label='HTTP / JSON\ncookie + CSRF', lx=505, ly=316, fs=10.2)
    # API -> DB
    c.arrow(1030, 360, 1130, 360, color=INK, label='SQL (sqlite3)', lx=1080, ly=338, fs=10.5)
    # API <-> Files
    c.arrow(820, 580, 820, 490, color=BLUE, label='импорт', lx=862, ly=535, fs=10.5)
    c.arrow(770, 490, 770, 580, color=BLUE, label='экспорт', lx=728, ly=535, fs=10.5)
    # API -> 1C dashed
    c.path_arrow([(1030, 455), (1080, 455), (1080, 610), (1130, 610)], color=AMBER, dash='6 5', label='CSV вручную; не подключено', lx=1090, ly=525, anchor='start', fs=10.2)
    # legend
    ly = 812
    c.arrow(64, ly, 120, ly, color=INK); c.text(130, ly + 4, 'реализованный поток', size=12, fill=BODY)
    c.arrow(300, ly, 356, ly, color=AMBER, dash='6 5'); c.text(366, ly + 4, 'внешняя система / не подключено', size=12, fill=BODY)
    c.text(64, ly + 30, 'Фактически: один Python-процесс + файл SQLite + статика web/; внешних сервисов и сети нет. Реальные письма не отправляются.', size=12, fill=MUTED)
    c.save('c4_container')
    return c.w, c.h

# ============================================================ C4 Component
def build_c4_component():
    c = Canvas('C4 Component — контейнер API (app.py, Python stdlib)',
               'Модульный монолит: 8 модулей в одном процессе; единая точка доступа к SQLite — Store.connect(). P2 в сборке (77 тестов, контракт v1.1); 1С — вне границы, только CSV вручную.',
               tag='Фактическое состояние · 14.12.2026')
    # boundary
    c.rect(40, 110, 1180, 690, fill='#f8fafc', stroke=TEAL_LINE, sw=2, rx=16)
    c.rect(40, 110, 1180, 42, fill=TEAL, stroke='none', rx=16)
    c.rect(40, 136, 1180, 16, fill=TEAL, stroke='none', rx=0)
    c.text(62, 137, 'API — Python HTTP-сервер (app.py, Python 3.11+ stdlib) · модульный монолит', size=14, weight=700, fill=WHITE)
    # row1
    r1y, r1h = 170, 112
    c.card(65, r1y, 250, r1h, 'HTTP Handler / Router',
           'Маршруты /api/*, /mail/send, /health, статика web/. Host / Origin / CSRF; cookie-сессия; JSON-ответы и коды ошибок.',
           kind='Компонент', accent=BLUE, title_fs=14.2, desc_fs=11.4)
    c.card(350, r1y, 250, r1h, 'Auth & Sessions',
           'PBKDF2-пароли, сессии 8 ч, роли marketer / analyst / admin. allow(): запись только marketer и admin.',
           kind='Компонент', accent=TEAL, title_fs=14.2, desc_fs=11.4)
    c.card(635, r1y, 250, r1h, 'Import & Clients',
           'CSV/JSON, проверка строк и consent, upsert по client_id, протокол ошибок, аудит импорта.',
           kind='Компонент', accent=TEAL, title_fs=14.2, desc_fs=11.4)
    c.card(920, r1y, 250, r1h, 'Templates & Renderer',
           '4 типа блоков, clean_blocks, render_html (HTML-escape), ready_at и updated_at, аудит.',
           kind='Компонент', accent=TEAL, title_fs=14.2, desc_fs=11.4)
    # row2
    r2y, r2h = 345, 125
    c.card(65, r2y, 260, r2h, 'Campaigns & Run',
           'draft → processing → finished; отбор segment + consent; BEGIN IMMEDIATE; run_id / request_id; повтор → replayed.',
           kind='Компонент', accent=TEAL, title_fs=14.2, desc_fs=11.4)
    c.card(355, r2y, 255, r2h, 'Mock Sender (/mail/send)',
           'C100 → failed «Учебный отказ C100»; остальные → sent. Без сети и SMTP; идемпотентность по request_id.',
           kind='Компонент', accent=TEAL, title_fs=14.2, desc_fs=11.4)
    c.card(640, r2y, 255, r2h, 'Journal, KPI & Analytics',
           'Последний статус на адресата; success_rate; views analytics_outcomes и analytics_templates; веб-сводка.',
           kind='Компонент', accent=TEAL, title_fs=14.2, desc_fs=11.4)
    c.card(925, r2y, 270, r2h, 'CSV Export & Audit',
           'log.csv, kpi.csv, templates.csv (UTF-8 BOM, formula quarantine); запись audit_log.',
           kind='Компонент', accent=TEAL, title_fs=14.2, desc_fs=11.4)
    # Store + DB
    c.rect(65, 552, 1130, 42, fill='#eef7f5', stroke=TEAL_LINE, rx=10)
    c.text(82, 578, 'Store.connect() — единая точка доступа к SQLite: PRAGMA foreign_keys=ON, контекстный менеджер, транзакции BEGIN IMMEDIATE', size=12.6, weight=700, fill=TEAL)
    c.rect(65, 625, 1130, 125, fill=WHITE, stroke=TEAL, sw=1.8, rx=12)
    c.text(82, 652, 'SQLite DB: var/*.sqlite', size=15, weight=700, fill=TEAL)
    c.text(82, 677, 'Таблицы: users · sessions · clients · templates · campaigns · delivery_log · audit_log', size=12, fill=BODY)
    c.text(82, 698, 'VIEW: analytics_outcomes (последний log_id на пару camp_id+client_id) · analytics_templates (minutes = (ready_at − created_at) × 1440)', size=11.4, fill=BODY)
    c.text(82, 719, 'Ограничения: FK ON · UNIQUE(request_id) · status и role — TEXT без enum · audit_log.login — TEXT без FK', size=11.4, fill=BODY)
    c.text(82, 740, 'Файл БД отделён от кода; сессии и CSRF хранятся в sessions; изменения переживают перезапуск.', size=11.4, fill=BODY)
    # arrows: handler -> auth
    c.arrow(315, 226, 350, 226, color=INK)
    c.text(332, 214, 'сессия', size=9.5, fill=MUTED, anchor='middle')
    # bus from handler
    bus_y = 312
    c.arrow(190, 282, 190, bus_y, color=INK, lw=1.6)
    c.arrow(190, bus_y, 1050, bus_y, color=INK, lw=1.6, dash=None)
    c.arrow(190, bus_y, 190, r2y, color=INK, lw=1.6)
    c.arrow(482, bus_y, 482, r2y, color=INK, lw=1.6)
    c.arrow(767, bus_y, 767, r2y, color=INK, lw=1.6)
    c.arrow(1050, bus_y, 1050, r2y, color=INK, lw=1.6)
    c.arrow(760, bus_y, 760, 282, color=INK, lw=1.6)
    c.arrow(1045, bus_y, 1045, 282, color=INK, lw=1.6)
    # row2 -> Store
    for x in (195, 482, 767, 1060):
        c.arrow(x, r2y + r2h, x, 552, color=TEAL, lw=1.5)
    # row1 -> Store via gaps/margins
    c.path_arrow([(65, 226), (50, 226), (50, 573), (65, 573)], color=TEAL, lw=1.5)
    c.path_arrow([(475, 282), (475, 300), (625, 300), (625, 552)], color=TEAL, lw=1.5)
    c.path_arrow([(760, 282), (760, 300), (910, 300), (910, 552)], color=TEAL, lw=1.5)
    c.path_arrow([(1170, 226), (1208, 226), (1208, 577), (1195, 577)], color=TEAL, lw=1.5)
    # store -> db
    c.arrow(630, 594, 630, 625, color=TEAL, lw=2)
    c.text(642, 614, 'SQL', size=10.5, weight=700, fill=TEAL)
    # 1C external
    c.card(1265, 320, 295, 190, '1С:Предприятие — аналитика',
           'Загрузка kpi.csv / templates.csv (обработка P1, EPF), графики исходов и времени подготовки. В сборке не подключена; проверена по видео P1.',
           kind='Внешняя система', accent=AMBER, stroke=AMBER_LINE, fill=AMBER_BG, dashed=True, badge='не подключена', badge_fill='#fde9c8', badge_fg=AMBER, title_fs=14.5, desc_fs=11.6)
    c.arrow(1195, 405, 1265, 405, color=AMBER, dash='6 5', label='CSV', lx=1230, ly=390, fs=10.5)
    # legend
    ly = 818
    c.arrow(64, ly, 120, ly, color=TEAL); c.text(130, ly + 4, 'доступ к БД / вызов модуля', size=12, fill=BODY)
    c.arrow(400, ly, 456, ly, color=AMBER, dash='6 5'); c.text(466, ly + 4, 'внешняя система / не подключено', size=12, fill=BODY)
    c.text(64, ly + 24, 'Шина от Handler — маршрутизация запроса после проверки сессии и CSRF; зелёные линии — доступ к Store.', size=11.6, fill=MUTED)
    c.text(64, ly + 44, 'Все модули работают с SQLite через Store.connect(); на схеме показаны основные потоки. Целевой вариант React + FastAPI + PostgreSQL (ADR-0004) не реализован.', size=11.6, fill=MUTED)
    c.save('c4_component')
    return c.w, c.h

# ============================================================ ERD
def erd_table(c, x, y, w, title, rows, accent=INK, fill=WHITE, badge=None):
    head = 36
    rh = 21
    h = head + len(rows) * rh + 10
    c.rect(x, y, w, h, fill=fill, stroke='#94a3b8', sw=1.6, rx=10)
    c.rect(x, y, w, head, fill=accent, stroke='none', rx=10)
    c.rect(x, y + head - 10, w, 10, fill=accent, stroke='none', rx=0)
    c.text(x + 14, y + 24, title, size=14.5, weight=700, fill=WHITE)
    if badge:
        c.text(x + w - 12, y + 23, badge, size=10, weight=700, fill='#e2e8f0', anchor='end')
    cy = y + head + 16
    has_flag = any(r[2] for r in rows)
    for i, (name, typ, flag) in enumerate(rows):
        if i % 2 == 1:
            c.p.append('<rect x="%s" y="%s" width="%s" height="%s" fill="#f8fafc"/>' % (x + 2, cy - 14, w - 4, rh))
        tx = x + 14
        if has_flag:
            if flag:
                fg = {'PK': AMBER, 'FK': BLUE, 'UQ': PURPLE}.get(flag.split(' ')[0], MUTED)
                c.text(tx, cy, flag, size=9.2, weight=700, fill=fg)
            tx = x + 56
            c.text(tx, cy, name, size=11.2, weight=700 if flag.startswith('PK') else 500, fill=INK)
            c.text(x + w - 12, cy, typ, size=10.2, fill=MUTED, anchor='end')
        else:
            c.text(tx, cy, name, size=11.2, weight=500, fill=INK)
            c.text(x + w - 12, cy, typ, size=10.2, fill=MUTED, anchor='end')
        cy += rh
    return h

def build_erd():
    c = Canvas('ERD — фактические сущности SQLite (прототип)',
               '7 таблиц и 2 представления из app.py (Store.__init__); сессии и CSRF — в sessions; 1С читает CSV, не БД. Схема не менялась P2 (77 тестов, контракт v1.1). Отличия от целевой PostgreSQL-схемы — в примечании.',
               w=1600, h=1000, tag='Фактическое состояние · 14.12.2026')
    # tables
    h1 = erd_table(c, 40, 130, 295, 'users', [
        ('login', 'TEXT', 'PK'), ('salt', 'TEXT', ''), ('password_hash', 'TEXT', ''), ('role', 'TEXT', '')], accent=INK)
    c.text(56, 130 + h1 + 16, 'role: marketer / analyst / admin; пароль — PBKDF2', size=10, fill=MUTED)
    erd_table(c, 40, 300, 295, 'sessions', [
        ('token', 'TEXT', 'PK'), ('login', 'TEXT', 'FK'), ('csrf', 'TEXT', ''), ('expires', 'REAL', '')], accent=INK)
    c.text(56, 300 + 130 + 16, 'expires = now + 8 ч; cookie HttpOnly, SameSite=Strict', size=10, fill=MUTED)
    erd_table(c, 40, 470, 295, 'audit_log', [
        ('event_id', 'TEXT', 'PK'), ('login', 'TEXT', ''), ('action', 'TEXT', ''), ('entity_id', 'TEXT', ''),
        ('ts', 'TEXT', ''), ('details', 'TEXT', '')], accent=INK)
    c.text(56, 470 + 172 + 16, 'login — текст без FK; action: import, save, run, send, consent', size=10, fill=MUTED)
    erd_table(c, 395, 130, 330, 'clients', [
        ('client_id', 'TEXT', 'PK'), ('email', 'TEXT', ''), ('segment', 'TEXT', ''),
        ('consent_flag', 'INTEGER', ''), ('updated_at', 'TEXT', '')], accent=TEAL)
    c.text(411, 130 + 151 + 16, 'consent_flag CHECK IN (0,1); upsert по client_id', size=10, fill=MUTED)
    erd_table(c, 395, 380, 330, 'templates', [
        ('tpl_id', 'TEXT', 'PK'), ('name', 'TEXT', ''), ('blocks_json', 'TEXT', ''), ('html_body', 'TEXT', ''),
        ('created_at', 'TEXT', ''), ('updated_at', 'TEXT', ''), ('ready_at', 'TEXT', '')], accent=TEAL)
    c.text(411, 380 + 193 + 16, 'blocks_json — JSON-массив; ready_at NULL до готовности', size=10, fill=MUTED)
    erd_table(c, 805, 130, 355, 'delivery_log', [
        ('log_id', 'INTEGER', 'PK'), ('camp_id', 'TEXT', 'FK'), ('client_id', 'TEXT', 'FK'),
        ('request_id', 'TEXT', 'UQ'), ('status', 'TEXT', ''), ('ts', 'TEXT', ''), ('error', 'TEXT', '')], accent=AMBER)
    c.text(821, 130 + 193 + 16, 'log_id AUTOINCREMENT; UNIQUE request_id; status: sent / failed', size=10, fill=MUTED)
    erd_table(c, 805, 430, 355, 'campaigns', [
        ('camp_id', 'TEXT', 'PK'), ('tpl_id', 'TEXT', 'FK'), ('segment', 'TEXT', ''),
        ('scheduled_at', 'TEXT', ''), ('status', 'TEXT', ''), ('run_id', 'TEXT', 'UQ')], accent=AMBER)
    c.text(821, 430 + 172 + 16, 'status: draft / processing / finished (scheduled и failed — нет)', size=10, fill=MUTED)
    # views
    erd_table(c, 1205, 130, 355, 'VIEW analytics_outcomes', [
        ('camp_id', 'TEXT', ''), ('segment', 'TEXT', ''), ('status', 'TEXT', ''), ('total', 'INTEGER', '')], accent=PURPLE, fill=PURPLE_BG, badge='SQL VIEW')
    c.text(1221, 130 + 132 + 16, 'последний log_id на пару camp_id + client_id; основа KPI', size=10, fill=MUTED)
    erd_table(c, 1205, 330, 355, 'VIEW analytics_templates', [
        ('tpl_id', 'TEXT', ''), ('name', 'TEXT', ''), ('created_at', 'TEXT', ''), ('ready_at', 'TEXT', ''), ('minutes', 'REAL', '')], accent=PURPLE, fill=PURPLE_BG, badge='SQL VIEW')
    c.text(1221, 330 + 151 + 16, 'minutes = (julianday(ready_at) − julianday(created_at)) × 1440', size=10, fill=MUTED)
    # 1C box
    c.card(1205, 560, 355, 150, '1С:Предприятие — аналитика',
           'Читает CSV kpi.csv / templates.csv, выгруженные из VIEW; прямое чтение БД не выполнено. В сборке не подключена.',
           kind='Внешняя система', accent=AMBER, stroke=AMBER_LINE, fill=AMBER_BG, dashed=True, badge='не подключена', badge_fill='#fde9c8', badge_fg=AMBER, title_fs=14.5, desc_fs=11.4)
    # relationships
    c.path_arrow([(40, 330), (24, 330), (24, 182), (40, 182)], color=INK, lw=1.6)
    c.arrow(805, 218, 725, 218, color=INK, lw=1.6)
    c.text(770, 208, 'client_id  N:1', size=9.6, fill=MUTED, anchor='middle')
    c.path_arrow([(805, 450), (780, 450), (780, 426), (725, 426)], color=INK, lw=1.6)
    c.text(770, 416, 'tpl_id  N:1', size=9.6, fill=MUTED, anchor='middle')
    c.arrow(1120, 323, 1120, 430, color=INK, lw=1.6, label='camp_id  N:1', lx=1120, ly=385, fs=9.8)
    # views deps
    c.arrow(1160, 230, 1205, 200, color=PURPLE, lw=1.5, dash='6 5')
    c.text(1182, 182, 'VIEW', size=9.2, weight=700, fill=PURPLE, anchor='middle')
    c.path_arrow([(725, 450), (750, 450), (750, 634), (1180, 634), (1180, 505), (1205, 505)], color=PURPLE, lw=1.5, dash='6 5')
    c.arrow_label(980, 634, 'VIEW minutes', fill=PURPLE, fs=9.8, bg=BG)
    # views -> 1C CSV
    c.path_arrow([(1400, 281), (1400, 330)], color=PURPLE, lw=1.2, dash='4 4')
    c.path_arrow([(1340, 481), (1340, 560)], color=AMBER, lw=1.6, dash='6 5', label='CSV в 1С (вручную; не подключено)', lx=1352, ly=525, anchor='start', fs=10.2)
    # notes box
    c.rect(395, 660, 765, 276, fill=WHITE, stroke=BORDER, rx=12)
    c.text(415, 690, 'Легенда и фактическое состояние', size=15, weight=700, fill=INK)
    notes = [
        ('PK / FK / UQ', ' — ограничения SQLite; FK включены PRAGMA foreign_keys=ON; UNIQUE(request_id) — ключ идемпотентности.'),
        ('Сессии', ' — таблица sessions (token, login, csrf, expires): cookie HttpOnly + SameSite=Strict, заголовок X-CSRF-Token.'),
        ('delivery_log', ' — только sent / failed (queued в прототипе не пишется); итог кампании — последний log_id на адресата.'),
        ('Представления', ' — SQL VIEW, основа веб-сводки и CSV-экспорта; 1С читает CSV, а не БД.'),
        ('Отличия от целевой схемы docs/03', ' (PostgreSQL): users.user_id uuid, audit_log.user_id FK, enum-статусы, timestamptz, read-only роль BI — не реализованы.'),
    ]
    cy = 718
    for b, t in notes:
        c.p.append('<circle cx="422" cy="%s" r="3" fill="%s"/>' % (cy - 4, TEAL))
        c.text(434, cy, b, size=11.6, weight=700, fill=INK)
        # wrap the rest, first line continues after bold part
        rest = wrap(t, 96)
        c.text(434, cy + 16, rest[0], size=11.2, fill=BODY)
        yy = cy + 16 + 15
        for ln in rest[1:]:
            c.text(434, yy, ln, size=11.2, fill=BODY)
            yy += 15
        cy = yy + 7
    c.save('erd')
    return c.w, c.h

BUILDERS = {
    'c4_context': build_c4_context,
    'c4_container': build_c4_container,
    'c4_component': build_c4_component,
    'erd': build_erd,
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--no-png', action='store_true')
    args = ap.parse_args()
    names = [n.strip() for n in args.only.split(',') if n.strip()] or list(BUILDERS)
    PNG_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    for n in names:
        if n not in BUILDERS:
            print('unknown', n); continue
        w, h = BUILDERS[n]()
        svg = HERE / (n + '.svg')
        png = PNG_DIR / (n + '.png')
        if not args.no_png:
            render_png(svg, png, w, h)
            shutil.copyfile(png, IMG_DIR / (n + '.png'))
        print('built', n, w, h, '->', png.name)




# ============================================================ BPMN main process
def build_bpmn():
    c = Canvas('BPMN — основной процесс: от импорта до аналитики',
               'Импорт → шаблон → кампания → имитация → журнал → аналитика. Дорожки: Маркетолог · Система (WEB + API + SQLite) · Аналитик / 1С; 1С пунктиром — не подключена.',
               tag='Фактический поток · 14.12.2026')
    # pool
    c.rect(40, 140, 1540, 550, fill=WHITE, stroke='#64748b', sw=1.8, rx=6)
    c.rect(40, 140, 1540, 32, fill='#e8eef4', stroke='#64748b', sw=1.4, rx=0)
    c.text(56, 161, 'Конструктор рассылок — процесс «импорт → шаблон → кампания → имитация → журнал → аналитика»', size=13, weight=700, fill=INK)
    # lanes
    lanes = [(172, 290, 'Маркетолог'), (290, 505, 'Система (WEB + API + SQLite)'), (505, 690, 'Аналитик / 1С')]
    for (y1, y2, name) in lanes:
        c.rect(40, y1, 86, y2 - y1, fill='#eef2f6', stroke='#94a3b8', sw=1.2, rx=0)
        c.p.append('<line x1="126" y1="%s" x2="1580" y2="%s" stroke="#94a3b8" stroke-width="1.2"/>' % (y1, y1))
        cy = (y1 + y2) / 2
        c.p.append('<text x="83" y="%s" transform="rotate(-90 83 %s)" font-family="%s" font-size="13" font-weight="700" fill="%s" text-anchor="middle">%s</text>' % (cy, cy, FONT, INK, esc(name)))

    def task(x, y, w, h, title, sub='', accent=TEAL, fill=WHITE, dash=None, stroke='#64748b', tfs=12.6, sfs=10.2):
        c.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.6, rx=12, dash=dash)
        c.p.append('<rect x="%s" y="%s" width="5" height="%s" rx="2.5" fill="%s"/>' % (x + 1, y + 9, h - 18, accent))
        if sub:
            c.text(x + w / 2, y + h / 2 - 3, title, size=tfs, weight=700, fill=INK, anchor='middle')
            c.text(x + w / 2, y + h / 2 + 15, sub, size=sfs, fill=BODY, anchor='middle')
        else:
            c.text(x + w / 2, y + h / 2 + 5, title, size=tfs, weight=700, fill=INK, anchor='middle')

    # start
    c.circle_event(152, 230, r=15, kind='start')
    c.text(152, 268, 'старт', size=10.5, fill=MUTED, anchor='middle')
    # stage 1
    task(182, 200, 205, 60, 'Импортировать клиентов', 'CSV / JSON', accent=BLUE)
    task(170, 318, 220, 64, 'Валидация, upsert, аудит', 'ошибки — по строкам', accent=TEAL)
    c.arrow(165, 230, 182, 230, color=INK)
    c.arrow(280, 260, 280, 318, color=INK)
    c.arrow(390, 350, 405, 350, color=INK)
    c.diamond(438, 350, w=68, h=50, stroke=AMBER)
    c.text(438, 354, 'Разобран?', size=9.3, weight=700, fill=INK, anchor='middle')
    c.arrow(438, 375, 438, 447, color=RED, label='нет', lx=452, ly=410, fs=10)
    c.circle_event(438, 460, r=13, kind='error', label='', color=RED)
    c.text(458, 465, 'Ошибка файла: данные не записаны, показана ошибка', size=10.6, fill=BODY)
    c.path_arrow([(472, 350), (490, 350), (490, 230), (505, 230)], color=INK, label='да', lx=490, ly=285, fs=10)
    # stage 2
    task(505, 200, 220, 60, 'Собрать письмо: 4 блока', 'предпросмотр, сохранить готовым', accent=BLUE)
    task(515, 318, 200, 64, 'HTML + ready_at, аудит', 'created_at / updated_at', accent=TEAL)
    c.arrow(615, 260, 615, 318, color=INK)
    c.path_arrow([(715, 350), (735, 350), (735, 230), (760, 230)], color=INK)
    # stage 3
    task(760, 200, 230, 60, 'Создать кампанию', 'шаблон + сегмент', accent=BLUE)
    task(770, 318, 220, 64, 'Отбор адресатов', 'segment + consent', accent=TEAL)
    c.arrow(875, 260, 875, 318, color=INK)
    c.arrow(990, 350, 992, 350, color=INK)
    c.diamond(1030, 350, w=90, h=56, stroke=AMBER)
    c.text(1030, 354, 'Есть адресаты?', size=9.1, weight=700, fill=INK, anchor='middle')
    c.arrow(1030, 378, 1030, 447, color=RED, label='нет', lx=1044, ly=412, fs=10)
    c.circle_event(1030, 460, r=13, kind='error', label='', color=RED)
    c.text(1012, 465, 'Пустой сегмент: запуск не выполнен', size=10.6, fill=BODY, anchor='end')
    c.path_arrow([(1075, 350), (1090, 350), (1090, 230), (1105, 230)], color=INK, label='да', lx=1090, ly=285, fs=10)
    # stage 4
    task(1105, 200, 180, 60, 'Подтвердить запуск', '', accent=BLUE)
    task(1105, 318, 200, 64, 'Имитация: C100 — failed', 'остальные 99 — sent', accent=TEAL)
    task(1105, 410, 200, 62, 'Журнал: request_id UNIQUE', 'повтор не дублирует', accent=TEAL)
    c.arrow(1195, 260, 1195, 318, color=INK)
    c.arrow(1205, 382, 1205, 410, color=INK)
    # stage 5
    task(1370, 318, 195, 64, 'KPI: последний статус', 'success_rate', accent=TEAL)
    task(1370, 410, 195, 62, 'CSV: журнал, KPI, шаблоны', 'UTF-8 BOM', accent=TEAL, tfs=11.8)
    c.path_arrow([(1305, 441), (1335, 441), (1335, 350), (1370, 350)], color=INK, label='после завершения', lx=1335, ly=398, fs=9.6)
    c.arrow(1467, 382, 1467, 410, color=INK)
    # analyst lane
    task(1230, 575, 170, 62, 'Веб-сводка и журнал', 'read-only аналитик', accent=PURPLE)
    task(1405, 575, 170, 62, '1С: загрузка CSV', 'графики; не подключена', accent=AMBER, fill=AMBER_BG, dash='6 5', stroke=AMBER_LINE, tfs=12.2)
    c.path_arrow([(1385, 472), (1385, 505), (1310, 505), (1310, 575)], color=INK)
    c.arrow(1470, 472, 1470, 575, color=AMBER, dash='6 5', label='CSV в 1С (вручную; не подключено)', lx=1447, ly=532, anchor='end', fs=9.8)
    c.arrow(1315, 637, 1315, 665, color=INK)
    c.arrow(1315, 665, 1337, 665, color=INK)
    c.circle_event(1352, 665, r=13, kind='end', color=TEAL)
    c.text(1374, 670, 'итоги доступны', size=10.6, weight=600, fill=BODY)
    # legend
    ly = 742
    c.circle_event(58, ly, r=11, kind='start'); c.text(78, ly + 4, 'событие', size=11.5, fill=BODY)
    c.rect(160, ly - 13, 38, 26, fill=WHITE, stroke='#64748b', sw=1.4, rx=8); c.text(208, ly + 4, 'задача', size=11.5, fill=BODY)
    c.diamond(285, ly, w=36, h=30, stroke=AMBER); c.text(312, ly + 4, 'шлюз', size=11.5, fill=BODY)
    c.arrow(378, ly, 424, ly, color=INK); c.text(434, ly + 4, 'поток управления', size=11.5, fill=BODY)
    c.arrow(590, ly, 636, ly, color=AMBER, dash='6 5'); c.text(646, ly + 4, 'внешняя система / не подключено', size=11.5, fill=BODY)
    c.circle_event(880, ly, r=11, kind='error', color=RED); c.text(898, ly + 4, 'ошибка / пустой сегмент', size=11.5, fill=BODY)
    c.text(48, 782, 'C100 — фиксированный учебный отказ; реальные письма не отправляются. 1С в сборке не подключена: показан CSV-путь по видео P1 (более ранний прогон).', size=11.6, fill=MUTED)
    c.text(48, 804, 'Ограничения: F-11 — таблица переходов есть (draft→scheduled/processing…), но HTTP/UI выставляют только draft→processing→finished; автоповторы F-15 и расписание F-25 не реализованы.', size=11.6, fill=MUTED)
    c.text(48, 826, 'P2 в сборке (77 тестов OK, контракт v1.1): новые попытки /mail/send — только в processing; сохранённый request_id возвращается и после finished; отказ адресата — исход внутри finished.', size=11.6, fill=MUTED)
    c.save('bpmn_main_process')
    return c.w, c.h

# ============================================================ Use Cases
def build_use_cases():
    c = Canvas('Use Cases — акторы и варианты использования (фактический объём)',
               'Акторы: маркетолог, аналитик (read-only), администратор (= маркетолог в демо); 1С — внешняя система, только CSV вручную. P2 в сборке (77 тестов, контракт v1.1); пунктир — не реализовано / не подключено.',
               tag='Фактическое состояние · 14.12.2026')
    c.rect(320, 115, 960, 690, fill=WHITE, stroke=TEAL_LINE, sw=2, rx=16)
    c.text(340, 148, 'Конструктор рассылок — учебный прототип (Python stdlib + JavaScript + SQLite)', size=14.5, weight=700, fill=TEAL)
    c.text(340, 170, 'Границы: реальная отправка, CRM, трекинг открытий и персональные данные — вне системы', size=11.2, fill=MUTED)

    def actor(x, top, label, sub, color=BLUE, dashed=False):
        c.p.append('<circle cx="%s" cy="%s" r="17" fill="%s" stroke="%s" stroke-width="1.8"/>' % (x, top, WHITE, color))
        c.p.append('<path d="M %s %s L %s %s M %s %s L %s %s M %s %s L %s %s M %s %s L %s %s" stroke="%s" stroke-width="2.4" stroke-linecap="round" fill="none"/>' % (
            x, top + 17, x, top + 62, x - 27, top + 32, x + 27, top + 32, x, top + 62, x - 22, top + 98, x, top + 62, x + 22, top + 98, color))
        c.text(x, top + 126, label, size=14.5, weight=700, fill=INK, anchor='middle')
        c.text(x, top + 145, sub, size=10.8, fill=MUTED, anchor='middle')

    actor(150, 280, 'Маркетолог', 'основной пользователь')
    actor(150, 565, 'Администратор', 'в демо = маркетолог')
    actor(1455, 260, 'Аналитик', 'только чтение')
    # 1C external box
    c.card(1345, 560, 215, 105, '1С:Предприятие', 'аналитика; не подключена; загрузка CSV вручную', kind='внешняя система', accent=AMBER, stroke=AMBER_LINE, fill=AMBER_BG, dashed=True, title_fs=13.5, desc_fs=10.6)

    def uc(cx, cy, rx, ry, title, sub='', dashed=False, accent=TEAL, fill=WHITE, tfs=13.2, sfs=10.4):
        c.p.append('<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s" stroke="%s" stroke-width="1.8"%s/>' % (cx, cy, rx, ry, fill, accent, ' stroke-dasharray="6 5"' if dashed else ''))
        if sub:
            c.text(cx, cy - 3, title, size=tfs, weight=700, fill=INK if not dashed else MUTED, anchor='middle')
            c.text(cx, cy + 15, sub, size=sfs, fill=MUTED if not dashed else '#94a3b8', anchor='middle')
        else:
            c.text(cx, cy + 5, title, size=tfs, weight=700, fill=INK, anchor='middle')

    def edge(cx, cy, rx, ry, px, py, gap=4):
        dx, dy = px - cx, py - cy
        t = 1 / math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
        return cx + dx * t, cy + dy * t

    def assoc(ax, ay, cx, cy, rx, ry, color=INK, dash=None, both=False):
        ex, ey = edge(cx, cy, rx, ry, ax, ay, 4)
        d = ' stroke-dasharray="%s"' % dash if dash else ''
        c.p.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.5"%s/>' % (ax, ay, ex, ey, color, d))

    # use cases
    uc(590, 215, 160, 38, 'Собрать и сохранить письмо', '4 типа блоков, предпросмотр, HTML')
    uc(590, 310, 150, 36, 'Импортировать клиентов', 'CSV / JSON, протокол ошибок')
    uc(590, 410, 172, 40, 'Запустить кампанию', 'имитация 100 адресатов; C100 — отказ')
    uc(590, 515, 178, 40, 'Просмотреть журнал и CSV', 'фильтр ошибок, причины, выгрузка')
    uc(590, 620, 152, 36, 'Управлять согласиями', 'отозвать / вернуть; история не меняется')
    uc(1035, 250, 160, 38, 'Просмотреть веб-сводку KPI', 'и журнал; время подготовки шаблонов')
    uc(1035, 400, 152, 36, 'Выгрузить CSV для 1С', 'kpi / templates / log; UTF-8 BOM')
    uc(1035, 640, 168, 40, 'Администрирование', 'не реализовано: admin = маркетолог', dashed=True, accent='#94a3b8', fill='#f8fafc')
    # associations marketer
    for (cx, cy, rx, ry) in [(590, 215, 160, 38), (590, 310, 150, 36), (590, 410, 172, 40), (590, 515, 178, 40), (590, 620, 152, 36)]:
        assoc(195, 320, cx, cy, rx, ry)
    # analyst
    assoc(1400, 305, 1035, 250, 160, 38)
    assoc(1400, 315, 1035, 400, 152, 36)
    # generalization admin -> marketer
    c.p.append('<line x1="150" y1="567" x2="150" y2="470" stroke="%s" stroke-width="1.8"/>' % INK)
    c.p.append('<polygon points="150,455 163,476 137,476" fill="%s" stroke="%s" stroke-width="1.8"/>' % (WHITE, INK))
    c.text(168, 500, 'обобщение', size=10.8, weight=700, fill=BODY)
    c.text(168, 516, 'admin в демо = маркетолог;', size=10.2, fill=MUTED)
    c.text(168, 530, 'полное администрирование не реализовано', size=10.2, fill=MUTED)
    # admin -> UC8 dashed
    c.path_arrow([(228, 705), (840, 705), (868, 668)], color='#94a3b8', dash='6 5', label='UC-8 не реализовано (F-22: admin = маркетолог)', lx=520, ly=692, fs=9.8)
    # UC6 -> 1C dashed
    c.path_arrow([(1187, 400), (1245, 400), (1245, 612), (1345, 612)], color=AMBER, dash='6 5', label='CSV вручную;\nне подключено', lx=1257, ly=505, anchor='start', fs=9.8)
    # notes
    c.rect(345, 728, 560, 62, fill='#f8fafc', stroke=BORDER, rx=10)
    c.text(360, 750, 'UC-3: отбор segment + consent; C100 — фиксированный отказ;', size=10.8, fill=BODY)
    c.text(360, 766, 'повтор request_id / run_id не создаёт дубль. F-11: только draft → processing → finished.', size=10.8, fill=BODY)
    c.text(360, 782, 'UC-4/UC-5: read-only аналитик; сервер возвращает 403 на любую запись.', size=10.8, fill=BODY)
    # legend
    ly = 835
    c.p.append('<line x1="48" y1="%s" x2="86" y2="%s" stroke="%s" stroke-width="1.6"/>' % (ly, ly, INK)); c.text(94, ly + 4, 'ассоциация', size=11.5, fill=BODY)
    c.p.append('<polygon points="228,828 240,842 216,842" fill="%s" stroke="%s" stroke-width="1.5"/>' % (WHITE, INK)); c.text(250, ly + 4, 'обобщение (наследование)', size=11.5, fill=BODY)
    c.p.append('<line x1="500" y1="%s" x2="550" y2="%s" stroke="%s" stroke-width="1.6" stroke-dasharray="6 5"/>' % (ly, ly, AMBER)); c.text(560, ly + 4, 'не реализовано / внешняя система', size=11.5, fill=BODY)
    c.save('use_cases')
    return c.w, c.h

# ============================================================ User Story Map
def build_user_story_map():
    c = Canvas('User Story Map — что уже работает, что частично и что в плане',
               'Карта историй по шагам пользователя. Зелёное — реализовано и проверено приёмкой 14.12.2026; amber — частично; серое — план/не проверено. P2 в сборке (77 тестов OK, контракт v1.1).',
               tag='Фактическое состояние · 14.12.2026')
    cols = [
        ('Подготовить письмо', 'конструктор, предпросмотр, шаблон', BLUE, '#eef4ff'),
        ('Загрузить аудиторию', 'CSV/JSON, согласия, upsert', TEAL, TEAL_BG),
        ('Запустить кампанию', 'шаблон + сегмент, имитация', TEAL, TEAL_BG),
        ('Увидеть результат', 'журнал, KPI, CSV, аудит', TEAL, TEAL_BG),
        ('Проанализировать', 'веб-сводка, read-only, 1С', PURPLE, PURPLE_BG),
    ]
    xs = [48, 354, 660, 966, 1272]
    w = 286
    for i, (title, sub, accent, fill) in enumerate(cols):
        x = xs[i]
        c.rect(x, 126, w, 82, fill=fill, stroke=accent, sw=1.6, rx=12)
        c.p.append('<rect x="%s" y="%s" width="5" height="%s" rx="2.5" fill="%s"/>' % (x + 1, 138, 58, accent))
        c.text(x + 18, 162, title, size=16, weight=700, fill=INK)
        c.text(x + 18, 186, sub, size=11.4, fill=MUTED)
    # row label 1
    c.text(48, 246, 'MVP / Must — реализовано и проверено', size=13.5, weight=700, fill=TEAL)
    c.p.append('<line x1="330" y1="241" x2="1552" y2="241" stroke="%s" stroke-width="1.2"/>' % TEAL_LINE)

    def story(x, y, text, status='done', h=46):
        if status == 'done':
            bar, ch, fg = TEAL, '✓', TEAL
        elif status == 'partial':
            bar, ch, fg = AMBER, '◐', AMBER
        else:
            bar, ch, fg = '#94a3b8', '○', '#64748b'
        c.rect(x, y, w, h, fill=WHITE if status != 'plan' else '#fafbfc', stroke='#cbd5e1' if status != 'plan' else '#cbd5e1', sw=1.2, rx=9, dash=('5 4' if status == 'plan' else None))
        c.p.append('<rect x="%s" y="%s" width="4.5" height="%s" rx="2.2" fill="%s"/>' % (x + 1, y + 8, h - 16, bar))
        c.text(x + 18, y + 20, ch, size=13, weight=700, fill=fg)
        ls = wrap(text, 39)[:2]
        cy = y + 20 if len(ls) == 1 else y + 17
        for ln in ls:
            c.text(x + 38, cy, ln, size=11.6, weight=500, fill=INK if status != 'plan' else BODY)
            cy += 15

    mvp = [
        [('Собрать письмо из 4 блоков: заголовок, текст, изображение, кнопка', 'done'),
         ('Настроить цвет, размер и выравнивание блока', 'done'),
         ('Увидеть предпросмотр 600 px, совпадающий с HTML', 'done'),
         ('Сохранить и переоткрыть шаблон: 4 блока и ready_at', 'done'),
         ('Видеть ошибки валидации: ссылки, пустой блок', 'done')],
        [('Импортировать клиентов из CSV и JSON', 'done'),
         ('Получить протокол ошибок по строкам файла', 'done'),
         ('Повторный импорт: created/updated/unchanged, без дублей', 'done'),
         ('Управлять согласием: отозвать и вернуть', 'done'),
         ('Видеть 101 клиента и 100 согласий после сида', 'done')],
        [('Создать кампанию: шаблон + сегмент', 'done'),
         ('Отобрать только segment + consent; C100 — отказ', 'done'),
         ('Подтвердить запуск в диалоге и увидеть адресатов', 'done'),
         ('Получить 99 sent / 1 failed / 0 queued / 99.0%', 'done'),
         ('F-11: переходы есть, но scheduled/failed не выставляются', 'partial')],
        [('Журнал с фильтром «Ошибки» и причиной отказа', 'done'),
         ('KPI по последнему статусу; повторы не удваивают', 'done'),
         ('Скачать log.csv / kpi.csv / templates.csv', 'done'),
         ('До запуска — «Нет данных», а не 0%', 'done'),
         ('Аудит: пользователь, действие, время', 'done')],
        [('Веб-сводка KPI и времени подготовки шаблонов', 'done'),
         ('Read-only аналитик: без кнопок и 403 на сервере', 'done'),
         ('CSV с UTF-8 BOM и экранированием формул', 'done'),
         ('Аналитик смотрит журнал и скачивает CSV', 'done'),
         ('1С: загрузка CSV и графики (EPF P1) — по видео, не в сборке', 'partial')],
    ]
    for i, stories in enumerate(mvp):
        for j, (txt, st) in enumerate(stories):
            story(xs[i], 260 + j * 52, txt, st)
    # row label 2
    c.text(48, 548, 'Should / Could — не реализовано или не проверено (план / ограничение)', size=13.5, weight=700, fill=AMBER)
    c.p.append('<line x1="560" y1="543" x2="1552" y2="543" stroke="%s" stroke-width="1.2"/>' % AMBER_LINE)
    plan = [
        ['Дублировать шаблон для нового письма (F-24)', 'Перетаскивать блоки и менять ширину (F-26/F-27)'],
        ['Набор данных ×10 для расширенных проверок (DR-03)', ''],
        ['Автоповторы (F-15) и запуск по расписанию (F-25)', ''],
        ['Администрирование и очистка данных (F-22, admin)', ''],
        ['Фильтры графиков в 1С (F-23)', ''],
    ]
    for i, items in enumerate(plan):
        for j, txt in enumerate(items):
            if txt:
                story(xs[i], 562 + j * 50, txt, 'plan', h=44)
    # legend
    ly = 690
    c.rect(48, ly - 6, 22, 22, fill=WHITE, stroke='#cbd5e1', rx=5); c.p.append('<rect x="50" y="%s" width="4.5" height="10" rx="2" fill="%s"/>' % (ly + 0, TEAL)); c.text(80, ly + 10, 'реализовано и проверено приёмкой (API 65/65, браузер 16/16, 77 тестов)', size=11.8, fill=BODY)
    c.rect(560, ly - 6, 22, 22, fill=WHITE, stroke='#cbd5e1', rx=5); c.p.append('<rect x="562" y="%s" width="4.5" height="10" rx="2" fill="%s"/>' % (ly + 0, AMBER)); c.text(592, ly + 10, 'частично: F-11/F-13 (нет scheduled/failed, queued) или 1С по видео', size=11.8, fill=BODY)
    c.rect(1000, ly - 6, 22, 22, fill='#fafbfc', stroke='#cbd5e1', rx=5, dash='4 3'); c.text(1032, ly + 10, 'план / не проверено', size=11.8, fill=BODY)
    c.text(48, 738, 'Источник: docs/02-requirements.md, docs/verification/acceptance/*, app.py, web/app.js. P2 в сборке: work/p2-backend 9d78205 (реконструкция из P2.zip), 77 тестов OK, контракт v1.1;', size=11.2, fill=MUTED)
    c.text(48, 756, 'приёмка P4: API 65/65, браузер 16/16. 5 пользовательских замеров F-18 не выполнены (только автозамеры, не пользовательские); независимое человеческое ревью/approval не подтверждены.', size=11.2, fill=MUTED)
    c.save('user_story_map')
    return c.w, c.h

BUILDERS['bpmn_main_process'] = build_bpmn
BUILDERS['use_cases'] = build_use_cases
BUILDERS['user_story_map'] = build_user_story_map


if __name__ == "__main__":
    main()
