/*
 * Case 13 — GitHub Pages static demo: client-side mock of the P2 API (contract v1.1).
 *
 * Loaded BEFORE app.js. Intercepts fetch() calls to /api/*, /mail/send and /health
 * and answers them entirely in the browser. State is kept in localStorage; the
 * session is kept in sessionStorage. No network request leaves the page for API
 * calls, and no real e-mail is ever sent.
 *
 * Based on case13-repo/app.py (P2, commit 9d78205) + docs/integration/api-contract.md.
 * Seed (101 clients, 3 templates) is generated from the real Store.seed() by
 * tools/build-seed.py into seed.js (window.CASE13_SEED).
 */
(function () {
  'use strict';

  const STATE_KEY = 'case13-pages-demo-v1';
  const SESSION_KEY = 'case13-pages-session-v1';
  const USERS = {
    marketer: { role: 'marketer', password: 'demo-case13' },
    analyst: { role: 'analyst', password: 'demo-case13' },
    admin: { role: 'admin', password: 'demo-case13' },
  };
  const TRANSITIONS = {
    draft: ['scheduled', 'processing'],
    scheduled: ['processing'],
    processing: ['finished', 'failed'],
    finished: [],
    failed: [],
  };
  const CLIENT_FIELDS = ['client_id', 'email', 'segment', 'consent_flag'];
  const originalFetch = window.fetch.bind(window);

  /* ---------- small helpers ---------- */

  class Problem extends Error {
    constructor(message, status = 400) {
      super(message);
      this.status = status;
    }
  }

  function nowIso() {
    return new Date().toISOString().replace('Z', '+00:00');
  }

  function uid() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      return window.crypto.randomUUID().replace(/-/g, '');
    }
    let out = '';
    for (let i = 0; i < 32; i += 1) out += Math.floor(Math.random() * 16).toString(16);
    return out;
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (error) { return null; }
  }
  function storageSet(key, value) {
    try { window.localStorage.setItem(key, value); return true; } catch (error) { return false; }
  }
  function storageRemove(key) {
    try { window.localStorage.removeItem(key); } catch (error) { /* ignore */ }
  }
  function sessionGet(key) {
    try { return window.sessionStorage.getItem(key); } catch (error) { return null; }
  }
  function sessionSet(key, value) {
    try { window.sessionStorage.setItem(key, value); } catch (error) { /* ignore */ }
  }
  function sessionRemove(key) {
    try { window.sessionStorage.removeItem(key); } catch (error) { /* ignore */ }
  }

  /* ---------- persistent state (localStorage) ---------- */

  function seedState() {
    const seed = window.CASE13_SEED;
    if (!seed || !Array.isArray(seed.clients) || !Array.isArray(seed.templates)) {
      throw new Error('seed.js не загружен: обновите страницу или пересоберите seed.');
    }
    return {
      version: 1,
      clients: clone(seed.clients),
      templates: clone(seed.templates),
      campaigns: [],
      delivery_log: [],
      audit_log: [],
      next_log_id: 1,
    };
  }

  function loadState() {
    const raw = storageGet(STATE_KEY);
    if (raw) {
      try {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.version === 1 && Array.isArray(parsed.clients)
            && Array.isArray(parsed.templates) && Array.isArray(parsed.campaigns)
            && Array.isArray(parsed.delivery_log)) {
          parsed.audit_log = Array.isArray(parsed.audit_log) ? parsed.audit_log : [];
          parsed.next_log_id = Number.isFinite(parsed.next_log_id)
            ? parsed.next_log_id
            : parsed.delivery_log.reduce((max, row) => Math.max(max, Number(row.log_id) || 0), 0) + 1;
          return parsed;
        }
      } catch (error) { /* corrupted state -> reseed */ }
    }
    const fresh = seedState();
    saveState(fresh);
    return fresh;
  }

  function saveState(state) {
    storageSet(STATE_KEY, JSON.stringify(state));
  }

  /* ---------- session (sessionStorage) ---------- */

  function loadSession() {
    const raw = sessionGet(SESSION_KEY);
    if (!raw) return null;
    try {
      const session = JSON.parse(raw);
      if (!session || !USERS[session.login] || !session.csrf || !(session.expires > Date.now())) {
        sessionRemove(SESSION_KEY);
        return null;
      }
      return session;
    } catch (error) {
      sessionRemove(SESSION_KEY);
      return null;
    }
  }

  let session = loadSession();

  function saveSession(next) {
    session = next;
    if (next) sessionSet(SESSION_KEY, JSON.stringify(next));
    else sessionRemove(SESSION_KEY);
  }

  function actorFromSession() {
    if (!session || !(session.expires > Date.now())) {
      if (session) saveSession(null);
      return null;
    }
    return { login: session.login, role: USERS[session.login].role, csrf: session.csrf };
  }

  function requireActor() {
    const actor = actorFromSession();
    if (!actor) throw new Problem('Войдите в демо', 401);
    return actor;
  }

  function allow(actor) {
    if (actor.role !== 'marketer' && actor.role !== 'admin') {
      throw new Problem('Для этой роли доступно только чтение', 403);
    }
  }

  function audit(state, actor, action, entity = '', details = '') {
    state.audit_log.push({
      event_id: uid(),
      login: actor.login,
      action,
      entity_id: entity || '',
      ts: nowIso(),
      details: details || '',
    });
  }

  /* ---------- derived views (mirror app.py state()) ---------- */

  function computeState(state) {
    const campaigns = state.campaigns.map(campaign => {
      const counts = { sent: 0, failed: 0, queued: 0 };
      state.delivery_log.forEach(log => {
        if (log.camp_id === campaign.camp_id && counts[log.status] !== undefined) counts[log.status] += 1;
      });
      const sent = counts.sent;
      const failed = counts.failed;
      const denominator = sent + failed;
      return {
        camp_id: campaign.camp_id,
        tpl_id: campaign.tpl_id,
        segment: campaign.segment,
        scheduled_at: campaign.scheduled_at,
        status: campaign.status,
        run_id: campaign.run_id === undefined ? null : campaign.run_id,
        sent,
        failed,
        queued: counts.queued,
        success_rate: denominator ? sent / denominator : null,
      };
    });

    const analyticsOutcomes = [];
    const lastByCampClient = new Map();
    state.delivery_log.forEach(log => {
      const key = log.camp_id + '\u0000' + log.client_id;
      const prev = lastByCampClient.get(key);
      if (!prev || Number(log.log_id) > Number(prev.log_id)) lastByCampClient.set(key, log);
    });
    const grouped = new Map();
    lastByCampClient.forEach(log => {
      const campaign = state.campaigns.find(item => item.camp_id === log.camp_id);
      const key = log.camp_id + '\u0000' + (campaign ? campaign.segment : '') + '\u0000' + log.status;
      grouped.set(key, (grouped.get(key) || 0) + 1);
    });
    grouped.forEach((total, key) => {
      const [camp_id, segment, status] = key.split('\u0000');
      analyticsOutcomes.push({ camp_id, segment, status, total });
    });

    const analyticsTemplates = state.templates.map(template => {
      let minutes = null;
      if (template.ready_at) {
        const created = Date.parse(template.created_at);
        const ready = Date.parse(template.ready_at);
        if (Number.isFinite(created) && Number.isFinite(ready)) minutes = (ready - created) / 60000;
      }
      return {
        tpl_id: template.tpl_id,
        name: template.name,
        created_at: template.created_at,
        ready_at: template.ready_at || null,
        minutes,
      };
    });

    return {
      clients: state.clients,
      templates: state.templates,
      campaigns,
      delivery_log: state.delivery_log,
      audit_log: state.audit_log,
      analytics_outcomes: analyticsOutcomes,
      analytics_templates: analyticsTemplates,
    };
  }

  /* ---------- CSV / import (contract v1.1) ---------- */

  function parseCsv(text) {
    const s = String(text).replace(/^\uFEFF/, '');
    const rows = [];
    let row = [];
    let field = '';
    let inQuotes = false;
    for (let i = 0; i < s.length; i += 1) {
      const ch = s[i];
      if (inQuotes) {
        if (ch === '"') {
          if (s[i + 1] === '"') { field += '"'; i += 1; } else { inQuotes = false; }
        } else { field += ch; }
      } else if (ch === '"') {
        inQuotes = true;
      } else if (ch === ',') {
        row.push(field); field = '';
      } else if (ch === '\r') {
        if (s[i + 1] === '\n') i += 1;
        row.push(field); field = ''; rows.push(row); row = [];
      } else if (ch === '\n') {
        row.push(field); field = ''; rows.push(row); row = [];
      } else {
        field += ch;
      }
    }
    if (field.length || row.length) { row.push(field); rows.push(row); }
    return rows;
  }

  function csvRows(content) {
    const table = parseCsv(content);
    if (!table.length) throw new Problem('CSV: файл пуст');
    const headers = table[0].map(value => String(value).trim());
    const missing = CLIENT_FIELDS.filter(field => !headers.includes(field));
    if (missing.length) throw new Problem('CSV: нет обязательных колонок: ' + missing.join(', '));
    if (new Set(headers).size !== headers.length) throw new Problem('CSV: повторяющиеся заголовки колонок');
    const rows = [];
    for (let index = 1; index < table.length; index += 1) {
      const values = table[index];
      const n = index;
      if (!values.some(value => String(value).trim())) continue;
      if (values.length > headers.length) throw new Problem(`CSV, строка ${n}: колонок больше, чем в заголовке`);
      const item = {};
      headers.forEach((header, i) => { item[header] = i < values.length ? String(values[i]) : ''; });
      rows.push(item);
    }
    return rows;
  }

  function importClients(state, actor, format, content) {
    allow(actor);
    if (typeof content !== 'string') throw new Problem('Файл слишком большой');
    if (new TextEncoder().encode(content).length > 1000000) throw new Problem('Файл слишком большой');
    let rows;
    if (format === 'json') {
      try { rows = JSON.parse(content); } catch (error) { throw new Problem('Не удалось разобрать файл'); }
    } else if (format === 'csv') {
      rows = csvRows(content);
    } else {
      throw new Problem('Выберите CSV или JSON');
    }
    if (!Array.isArray(rows) || rows.length < 1 || rows.length > 10000) {
      throw new Problem('Ожидается список от 1 до 10 000 клиентов');
    }
    const counts = {};
    rows.forEach(row => {
      if (row && typeof row === 'object' && !Array.isArray(row)) {
        const id = String(row.client_id === undefined || row.client_id === null ? '' : row.client_id);
        counts[id] = (counts[id] || 0) + 1;
      }
    });
    const valid = [];
    const errors = [];
    rows.forEach((row, index) => {
      const n = index + 1;
      try {
        if (!row || typeof row !== 'object' || Array.isArray(row)) throw new Problem('Ожидается объект клиента');
        const cid = row.client_id === undefined || row.client_id === null ? '' : row.client_id;
        const email = row.email === undefined || row.email === null ? '' : row.email;
        const segment = row.segment === undefined || row.segment === null ? '' : row.segment;
        if (![cid, email, segment].every(value => typeof value === 'string' && value.trim() && value.length <= 250)) {
          throw new Problem('Проверьте обязательные поля');
        }
        if (counts[String(cid)] > 1) throw new Problem('Повтор client_id внутри файла');
        if (!/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(email)) throw new Problem('Неверный e-mail');
        const consent = row.consent_flag;
        let flag;
        if (typeof consent === 'boolean') flag = consent ? 1 : 0;
        else if (typeof consent === 'string' && ['true', 'false'].includes(consent.toLowerCase())) flag = consent.toLowerCase() === 'true' ? 1 : 0;
        else throw new Problem('consent_flag: только true или false');
        valid.push({ cid, email, segment, flag });
      } catch (error) {
        if (error instanceof Problem) errors.push({ row: n, error: error.message });
        else throw error;
      }
    });

    const existing = new Map(state.clients.map(client => [client.client_id, client]));
    const stamp = nowIso();
    let created = 0;
    let updated = 0;
    let unchanged = 0;
    valid.forEach(({ cid, email, segment, flag }) => {
      const old = existing.get(cid);
      if (!old) {
        const client = { client_id: cid, email, segment, consent_flag: flag, updated_at: stamp };
        state.clients.push(client);
        existing.set(cid, client);
        created += 1;
      } else if (old.email === email && old.segment === segment && Number(old.consent_flag) === flag) {
        unchanged += 1;
      } else {
        old.email = email;
        old.segment = segment;
        old.consent_flag = flag;
        old.updated_at = stamp;
        updated += 1;
      }
    });
    const accepted = created + updated + unchanged;
    audit(state, actor, 'import_clients', '', JSON.stringify({ accepted, created, updated, unchanged, errors: errors.length }));
    return { accepted, created, updated, unchanged, errors };
  }

  /* ---------- templates ---------- */

  function cleanUrl(value) {
    if (typeof value !== 'string' || value.length > 2000) throw new Problem('Слишком длинная ссылка');
    let parsed;
    try { parsed = new URL(value); } catch (error) { throw new Problem('Ссылка должна начинаться с http:// или https://'); }
    if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.host) {
      throw new Problem('Ссылка должна начинаться с http:// или https://');
    }
    return value;
  }

  function cleanBlocks(blocks) {
    if (!Array.isArray(blocks) || blocks.length < 1 || blocks.length > 100) throw new Problem('Добавьте от 1 до 100 блоков');
    return blocks.map(block => {
      if (!block || typeof block !== 'object' || !['heading', 'text', 'image', 'button'].includes(block.type)) {
        throw new Problem('Неизвестный тип блока');
      }
      const content = block.content === undefined ? '' : block.content;
      if (typeof content !== 'string' || content.length > 10000) throw new Problem('Содержимое блока должно быть текстом до 10 000 символов');
      const color = block.color === undefined ? '#18364b' : block.color;
      const align = block.align === undefined ? 'left' : block.align;
      const size = block.size === undefined ? 18 : block.size;
      if (!/^#[0-9a-fA-F]{6}$/.test(String(color)) || !['left', 'center', 'right'].includes(align)) {
        throw new Problem('Неверные настройки оформления');
      }
      if (!Number.isInteger(size) || size < 12 || size > 48) throw new Problem('Размер текста: от 12 до 48');
      const item = { type: block.type, content, color, align, size };
      if (block.type === 'image' || block.type === 'button') item.url = cleanUrl(block.url === undefined ? 'https://example.test' : block.url);
      return item;
    });
  }

  function escapeHtml(value) {
    return String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function renderHtml(blocks) {
    const body = cleanBlocks(blocks).map(block => {
      const text = escapeHtml(block.content).replace(/\n/g, '<br>');
      const style = `color:${block.color};text-align:${block.align};font-size:${block.size}px;padding:12px 24px`;
      let inner;
      if (block.type === 'image') {
        inner = `<img src="${escapeHtml(block.url)}" alt="${escapeHtml(block.content)}" style="max-width:100%" referrerpolicy="no-referrer">`;
      } else if (block.type === 'button') {
        inner = `<a href="${escapeHtml(block.url)}" style="background:#187b69;color:white;padding:12px 24px;text-decoration:none;border-radius:6px">${text}</a>`;
      } else {
        const tag = block.type === 'heading' ? 'h2' : 'p';
        inner = `<${tag} style="margin:0">${text}</${tag}>`;
      }
      return `<div style="${style}">${inner}</div>`;
    }).join('');
    return '<!doctype html><html lang="ru"><meta charset="utf-8"><body style="font-family:Arial;background:#f3f5f7"><main style="max-width:600px;margin:auto;background:white;padding:20px 0">' + body + '</main></body></html>';
  }

  function saveTemplate(state, actor, payload) {
    allow(actor);
    const blocks = cleanBlocks(payload.blocks);
    const name = payload.name === undefined ? '' : payload.name;
    if (typeof name !== 'string' || name.trim().length < 1 || name.trim().length > 150) {
      throw new Problem('Название: от 1 до 150 символов');
    }
    const templateId = payload.tpl_id || uid();
    const stamp = nowIso();
    const old = state.templates.find(template => template.tpl_id === templateId);
    const created_at = old ? old.created_at : stamp;
    const ready_at = (old && old.ready_at) || (payload.ready ? stamp : null);
    const record = {
      tpl_id: templateId,
      name,
      blocks,
      html_body: renderHtml(blocks),
      created_at,
      updated_at: stamp,
      ready_at,
    };
    if (old) {
      Object.assign(old, record);
    } else {
      state.templates.push(record);
    }
    audit(state, actor, 'save_template', templateId);
    return { tpl_id: templateId };
  }

  /* ---------- campaigns, attempts, send/run ---------- */

  function createCampaign(state, actor, tplId, segment) {
    allow(actor);
    if (typeof segment !== 'string' || !segment.trim()) throw new Problem('Выберите сегмент');
    if (!state.templates.some(template => template.tpl_id === tplId)) throw new Problem('Шаблон не найден');
    const campId = uid();
    state.campaigns.push({
      camp_id: campId,
      tpl_id: tplId,
      segment,
      scheduled_at: nowIso(),
      status: 'draft',
      run_id: null,
    });
    audit(state, actor, 'create_campaign', campId);
    return { camp_id: campId };
  }

  function transition(state, campId, target) {
    const campaign = state.campaigns.find(item => item.camp_id === campId);
    if (!campaign) throw new Problem('Кампания не найдена', 404);
    const allowed = TRANSITIONS[campaign.status] || [];
    if (!allowed.includes(target)) {
      throw new Problem(`Недопустимый переход статуса кампании: ${campaign.status} → ${target}`, 409);
    }
    campaign.status = target;
  }

  function sendAttempt(state, campId, clientId, requestId) {
    if (typeof requestId !== 'string' || requestId.length < 1 || requestId.length > 200) {
      throw new Problem('Нужен request_id длиной до 200 символов');
    }
    const old = state.delivery_log.find(row => row.request_id === requestId);
    if (old) {
      if (old.camp_id !== campId || old.client_id !== clientId) throw new Problem('Ключ уже использован для другого запроса', 409);
      return { ...old };
    }
    const campaign = state.campaigns.find(item => item.camp_id === campId);
    const client = state.clients.find(item => item.client_id === clientId);
    if (!campaign || !client) throw new Problem('Кампания или клиент не найдены');
    if (campaign.status !== 'processing') throw new Problem('Новые попытки допускаются только во время обработки кампании', 409);
    if (!Number(client.consent_flag) || client.segment !== campaign.segment) {
      throw new Problem('Нет согласия или клиент вне сегмента', 403);
    }
    // Fixed training fixture: C100 fails; no network, no randomness.
    const status = clientId === 'C100' ? 'failed' : 'sent';
    const logId = state.next_log_id;
    state.next_log_id = logId + 1;
    const row = {
      log_id: logId,
      camp_id: campId,
      client_id: clientId,
      request_id: requestId,
      status,
      ts: nowIso(),
      error: status === 'failed' ? 'Учебный отказ C100' : null,
    };
    state.delivery_log.push(row);
    return { ...row };
  }

  function runCampaign(state, actor, campId, requestId) {
    allow(actor);
    if (typeof requestId !== 'string' || requestId.length < 1 || requestId.length > 100) {
      throw new Problem('Нужен ключ запуска до 100 символов');
    }
    const campaign = state.campaigns.find(item => item.camp_id === campId);
    if (!campaign) throw new Problem('Кампания не найдена', 404);
    if (campaign.status === 'finished' && campaign.run_id === requestId) {
      return { camp_id: campId, replayed: true };
    }
    if (campaign.status !== 'draft' && campaign.status !== 'scheduled') {
      throw new Problem('Кампания уже обработана', 409);
    }
    if (state.campaigns.some(item => item.run_id === requestId)) throw new Problem('Ключ запуска занят', 409);
    const recipients = state.clients
      .filter(client => client.segment === campaign.segment && Number(client.consent_flag) === 1)
      .sort((a, b) => (a.client_id < b.client_id ? -1 : a.client_id > b.client_id ? 1 : 0));
    if (!recipients.length) throw new Problem('В сегменте нет клиентов с согласием');
    campaign.run_id = requestId;
    transition(state, campId, 'processing');
    recipients.forEach(client => {
      sendAttempt(state, campId, client.client_id, requestId + ':' + client.client_id);
    });
    transition(state, campId, 'finished');
    audit(state, actor, 'run_campaign', campId);
    return { camp_id: campId, replayed: false };
  }

  /* ---------- CSV exports (contract for P1) ---------- */

  function csvField(value) {
    if (value === null || value === undefined) return '';
    let text = String(value);
    if (typeof value === 'string' && /^[=+\-@]/.test(text.trimStart())) text = "'" + text;
    if (/[",\r\n]/.test(text)) return '"' + text.replace(/"/g, '""') + '"';
    return text;
  }

  function formatFloat(value) {
    if (!Number.isFinite(value)) return '';
    if (Number.isInteger(value)) return value.toFixed(1);
    return String(value);
  }

  function csvResponse(columns, rows) {
    const lines = [columns.map(csvField).join(',')];
    rows.forEach(row => {
      lines.push(columns.map(column => {
        const value = row[column];
        if (column === 'minutes' || column === 'success_rate') {
          return value === null || value === undefined ? '' : csvField(formatFloat(value));
        }
        return csvField(value);
      }).join(','));
    });
    const text = '\uFEFF' + lines.join('\r\n') + '\r\n';
    return new Response(text, { status: 200, headers: { 'Content-Type': 'text/csv; charset=utf-8' } });
  }

  /* ---------- HTTP-ish helpers ---------- */

  function jsonResponse(payload, status = 200) {
    return new Response(JSON.stringify(payload), {
      status,
      headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' },
    });
  }

  function readBody(init) {
    if (!init || init.body === undefined || init.body === null) return {};
    const raw = typeof init.body === 'string' ? init.body : '';
    if (!raw) return {};
    if (!(init.headers && String(init.headers['Content-Type'] || init.headers['content-type'] || '').includes('application/json'))) {
      throw new Problem('Ожидается application/json', 415);
    }
    if (raw.length > 1000000) throw new Problem('Размер запроса должен быть до 1 МБ', 413);
    let parsed;
    try { parsed = JSON.parse(raw); } catch (error) { throw new Problem('Неверный JSON'); }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Problem('Ожидается объект JSON');
    return parsed;
  }

  function headerValue(init, name) {
    const headers = (init && init.headers) || {};
    const lower = name.toLowerCase();
    if (typeof headers.get === 'function') return headers.get(name) || '';
    const key = Object.keys(headers).find(item => item.toLowerCase() === lower);
    return key ? headers[key] : '';
  }

  async function handleApi(method, path, init) {
    const state = loadState();
    try {
      if (method === 'GET') {
        if (path === '/health') {
          return jsonResponse({ status: 'ok', mode: 'github-pages-static-demo', real_email: false, storage: 'localStorage' });
        }
        const actor = requireActor();
        if (path === '/api/me') return jsonResponse(actor);
        if (path === '/api/state') return jsonResponse(computeState(state));
        if (path === '/api/export/log.csv') return csvResponse(['camp_id', 'client_id', 'status', 'ts', 'error', 'request_id'], state.delivery_log);
        if (path === '/api/export/kpi.csv') return csvResponse(['camp_id', 'segment', 'sent', 'failed', 'queued', 'success_rate'], computeState(state).campaigns);
        if (path === '/api/export/templates.csv') return csvResponse(['tpl_id', 'name', 'created_at', 'ready_at', 'minutes'], computeState(state).analytics_templates);
        throw new Problem('Маршрут не найден', 404);
      }

      if (method === 'POST') {
        const body = readBody(init);
        if (path === '/api/login') {
          const login = body.login;
          const user = USERS[login];
          if (!user || user.password !== body.password) throw new Problem('Неверный логин или пароль', 401);
          saveSession({ login, csrf: uid(), token: uid(), expires: Date.now() + 8 * 3600 * 1000 });
          return jsonResponse({ login, role: user.role, csrf: session.csrf });
        }
        const actor = requireActor();
        const csrf = headerValue(init, 'X-CSRF-Token');
        if (csrf !== actor.csrf) throw new Problem('Обновите страницу и повторите запрос', 403);
        if (path === '/api/logout') {
          saveSession(null);
          return jsonResponse({ ok: true });
        }
        let result;
        let changed = false;
        if (path === '/api/import') { result = importClients(state, actor, body.format, body.content); changed = true; }
        else if (path === '/api/templates') { result = saveTemplate(state, actor, body); changed = true; }
        else if (path === '/api/campaigns') { result = createCampaign(state, actor, body.tpl_id, body.segment); changed = true; }
        else if (path === '/api/run') { result = runCampaign(state, actor, body.camp_id, body.request_id); changed = true; }
        else if (path === '/mail/send') { allow(actor); result = sendAttempt(state, body.camp_id, body.client_id, body.request_id); audit(state, actor, 'mock_send', body.camp_id); changed = true; }
        else if (path === '/api/consent') {
          allow(actor);
          if (typeof body.consent_flag !== 'boolean') throw new Problem('Согласие должно быть true или false');
          const client = state.clients.find(item => item.client_id === body.client_id);
          if (!client) throw new Problem('Клиент не найден', 404);
          client.consent_flag = body.consent_flag ? 1 : 0;
          client.updated_at = nowIso();
          audit(state, actor, 'update_consent', client.client_id);
          result = { updated: true };
          changed = true;
        } else {
          throw new Problem('Маршрут не найден', 404);
        }
        if (changed) saveState(state);
        return jsonResponse(result);
      }

      throw new Problem('Метод не поддерживается', 405);
    } catch (error) {
      if (error instanceof Problem) return jsonResponse({ error: error.message }, error.status);
      console.error('[case13 mock] internal error', error);
      return jsonResponse({ error: 'Внутренняя ошибка демо-мока' }, 500);
    }
  }

  /* ---------- fetch interception ---------- */

  function apiPathOf(url) {
    const pathname = url.pathname;
    if (pathname.startsWith('/api/')) return pathname;
    const index = pathname.indexOf('/api/');
    if (index >= 0) return pathname.slice(index);
    if (pathname === '/mail/send' || pathname.endsWith('/mail/send')) return '/mail/send';
    if (pathname === '/health' || pathname.endsWith('/health')) return '/health';
    return null;
  }

  window.fetch = function case13MockFetch(input, init) {
    let url;
    try {
      url = new URL(typeof input === 'string' ? input : (input && input.url) || String(input), window.location.href);
    } catch (error) {
      return originalFetch(input, init);
    }
    const apiPath = apiPathOf(url);
    if (!apiPath) return originalFetch(input, init);
    const method = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    return handleApi(method, apiPath, init || {});
  };

  /* ---------- demo banner: reset button + height sync ---------- */

  function syncBannerHeight() {
    const banner = document.getElementById('pages-demo-banner');
    if (!banner) return;
    document.documentElement.style.setProperty('--pages-banner-h', banner.offsetHeight + 'px');
  }

  function bindBanner() {
    const banner = document.getElementById('pages-demo-banner');
    if (!banner) return;
    const reset = document.getElementById('pages-reset');
    if (reset) {
      reset.addEventListener('click', () => {
        storageRemove(STATE_KEY);
        saveSession(null);
        window.location.reload();
      });
    }
    syncBannerHeight();
    window.addEventListener('resize', syncBannerHeight);
    if (typeof ResizeObserver !== 'undefined') new ResizeObserver(syncBannerHeight).observe(banner);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(syncBannerHeight).catch(() => {});
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bindBanner);
  else bindBanner();

  // Small public hook for diagnostics (not used by the app itself).
  window.CASE13_PAGES = {
    stateKey: STATE_KEY,
    sessionKey: SESSION_KEY,
    reset() { storageRemove(STATE_KEY); saveSession(null); window.location.reload(); },
    state() { return computeState(loadState()); },
  };
})();
