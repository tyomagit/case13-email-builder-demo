#!/usr/bin/env node
/*
 * Case 13 P3 UI verification (independent integration run, 14.12.2026).
 *
 * Runs the marketer scenario and the read-only analyst scenario in a real
 * Chromium (Google Chrome via Playwright) against a clean local app.py DB:
 *   template from 4 blocks -> save -> reload;
 *   import clients.csv / bad_email.csv;
 *   campaign demo -> run -> 99 sent / 1 failed / 0 queued / 99.0%;
 *   journal + failed filter + delivery-log.csv;
 *   analytics + kpi.csv + templates.csv;
 *   analyst: read-only UI and server-side 403 for writes.
 *
 * Also checks P2 contract v1.1 (app.py from work/p2-backend): import counters
 * created/updated/unchanged, CSV header rejection, status transitions, replay
 * of saved request_id, and /mail/send allowed only while processing.
 *
 * Requirements:
 *   cd docs/defense/video/tools && npm ci --ignore-scripts
 *   Google Chrome installed (channel "chrome"; override with --browser)
 *   clean DB server running, e.g.
 *     python3 app.py --port 8863 --db var/integration-test.sqlite
 *
 * Usage:
 *   node scripts/verify-frontend.mjs --base http://127.0.0.1:8863
 *
 * The script does NOT modify app.py/web/tests; screenshots/artifacts are
 * written under docs/verification/frontend/.
 */
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..');
const require = createRequire(path.join(REPO, 'docs/defense/video/tools/package.json'));
const { chromium } = require('playwright');

function arg(name, fallback) {
  const index = process.argv.indexOf('--' + name);
  return index >= 0 && process.argv[index + 1] ? process.argv[index + 1] : fallback;
}

const BASE = arg('base', 'http://127.0.0.1:8863');
const OUT = path.resolve(REPO, arg('out', 'docs/verification/frontend'));
const SCREENS = path.join(OUT, 'screenshots');
const ARTIFACTS = path.join(OUT, 'artifacts');
const BROWSER = arg('browser', process.env.CASE13_BROWSER || 'chrome');
const VIEWPORT = { width: 1920, height: 1080 };
const CSV_DIR = path.join(REPO, 'docs/defense/video/input');
const clientsCsv = fs.readFileSync(path.join(CSV_DIR, 'clients.csv'), 'utf8');


fs.mkdirSync(SCREENS, { recursive: true });
fs.mkdirSync(ARTIFACTS, { recursive: true });

const results = {
  startedAt: new Date().toISOString(),
  base: BASE,
  browser: BROWSER,
  viewport: VIEWPORT,
  node: process.version,
  playwright: require('playwright/package.json').version,
  checks: [],
  screenshots: [],
  downloads: {},
  states: {},
  analystWriteProbe: null,
  consoleErrors: [],
  pageErrors: [],
};
let failures = 0;
function check(name, ok, detail = null) {
  results.checks.push({ name, ok: Boolean(ok), detail });
  if (ok) console.log('ok  ', name, detail === null ? '' : JSON.stringify(detail));
  else { failures += 1; console.log('FAIL', name, detail === null ? '' : JSON.stringify(detail)); }
}

const browser = await chromium.launch({ headless: true, channel: BROWSER });
const context = await browser.newContext({ viewport: VIEWPORT, acceptDownloads: true, locale: 'ru-RU' });
const page = await context.newPage();
page.on('console', message => { if (message.type() === 'error') results.consoleErrors.push(message.text()); });
page.on('pageerror', error => results.pageErrors.push(String(error)));

async function shot(name, fullPage = false) {
  const file = path.join(SCREENS, name);
  await page.screenshot({ path: file, fullPage });
  results.screenshots.push(path.relative(REPO, file));
}
const settle = (ms = 250) => page.waitForTimeout(ms);
async function state() {
  return await page.evaluate(async () => await api('/api/state'));
}
async function waitText(selector, text, timeout = 15000) {
  await page.waitForFunction(([sel, needle]) => {
    const el = document.querySelector(sel);
    return Boolean(el && (el.textContent || '').includes(needle));
  }, [selector, text], { timeout });
}
async function waitCount(selector, count, timeout = 15000) {
  await page.waitForFunction(([sel, n]) => document.querySelectorAll(sel).length === n, [selector, count], { timeout });
}
async function download(selector, filename) {
  const target = path.join(ARTIFACTS, filename);
  const [dl] = await Promise.all([
    page.waitForEvent('download', { timeout: 10000 }),
    page.click(selector),
  ]);
  await dl.saveAs(target);
  const suggested = dl.suggestedFilename();
  results.downloads[filename] = { path: path.relative(REPO, target), suggested, bytes: fs.statSync(target).size };
  return { target, suggested };
}
function readCsv(file) {
  const raw = fs.readFileSync(file, 'utf8');
  const hasBom = raw.charCodeAt(0) === 0xfeff;
  const lines = raw.replace(/^\uFEFF/, '').trim().split(/\r?\n/);
  return { raw, hasBom, lines, header: lines[0], rows: lines.slice(1) };
}
function sha256(file) {
  return require('node:crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}

try {
  /* ---------- 0. Login screen and clean DB ---------- */
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#login-form');
  const loginUserName = await page.textContent('h1');
  await page.selectOption('#login-role', 'marketer');
  await page.fill('#password', 'demo-case13');
  await settle();
  await shot('01-login.png');
  check('login screen shown', loginUserName.includes('Письма, собранные'), loginUserName.replace(/\s+/g, ' ').trim());

  await page.click('#login-submit');
  await page.waitForSelector('#workspace:not([hidden])');
  await page.waitForFunction(() => document.querySelectorAll('#template-picker option').length >= 4);
  const identity = (await page.textContent('#identity')).trim();
  const banner = (await page.textContent('#mode-banner')).trim();
  check('marketer logged in', identity === 'Маркетолог', identity);
  check('mode banner explains imitation', banner.includes('все отправки имитируются'), banner);

  const initial = await state();
  results.states.initial = {
    clients: initial.clients.length,
    templates: initial.templates.length,
    campaigns: initial.campaigns.length,
    delivery_log: initial.delivery_log.length,
  };
  check('clean DB: 101 clients', initial.clients.length === 101, initial.clients.length);
  check('clean DB: 3 seed templates', initial.templates.length === 3, initial.templates.length);
  check('clean DB: no campaigns / no journal', initial.campaigns.length === 0 && initial.delivery_log.length === 0,
    { campaigns: initial.campaigns.length, delivery_log: initial.delivery_log.length });

  /* ---------- A. Template from 4 blocks ---------- */
  await page.click('#new-template');
  await waitText('#block-count', '1 блок');
  await page.fill('#template-name', 'Письмо для защиты');
  await page.click('[data-add="text"]');
  await waitText('#block-count', '2 блока');
  await page.click('[data-add="image"]');
  await waitText('#block-count', '3 блока');
  await page.click('[data-add="button"]');
  await waitText('#block-count', '4 блока');
  check('4 blocks added', (await page.textContent('#block-count')).trim() === '4 блока');

  const areas = page.locator('#blocks .block-editor textarea');
  await areas.nth(0).fill('Письмо, собранное по правилам');
  await areas.nth(1).fill('Учебная рассылка команды кейса 13. Четыре блока, предпросмотр и сохранение.');
  await areas.nth(3).fill('Открыть демо');
  // Heading style: color, size, alignment (same controls the marketer uses).
  await page.evaluate(() => {
    const card = document.querySelectorAll('#blocks .block-editor')[0];
    const color = card.querySelector('input[type="color"]');
    color.value = '#227563';
    color.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await page.locator('#blocks .block-editor').nth(0).locator('input[type="number"]').fill('32');
  await page.locator('#blocks .block-editor').nth(0).locator('select').selectOption('center');
  await settle(500);

  const previewOk = await page.waitForFunction(() => {
    try {
      const doc = document.querySelector('#preview').contentDocument;
      if (!doc || !doc.body) return false;
      const text = doc.body.textContent || '';
      const img = doc.querySelector('img');
      const link = doc.querySelector('a');
      return text.includes('Письмо, собранное по правилам')
        && text.includes('Открыть демо')
        && Boolean(img && img.getAttribute('src') && img.getAttribute('src').endsWith('/illustration.svg'))
        && Boolean(link && link.getAttribute('href'));
    } catch (error) { return false; }
  }, { timeout: 8000 }).then(() => true).catch(() => false);
  check('preview renders heading, text, local image, button', previewOk);
  await shot('02-editor-four-blocks.png');

  await page.check('#template-ready');
  await page.click('#save-template');
  await page.waitForFunction(() => {
    const status = document.querySelector('#ready-status');
    const picker = document.querySelector('#template-picker');
    return Boolean(status && !status.hidden && status.textContent.includes('Готовность зафиксирована')
      && picker && picker.selectedOptions[0] && picker.selectedOptions[0].textContent === 'Письмо для защиты');
  }, { timeout: 12000 });
  await settle();
  await shot('03-template-saved.png');
  const afterSave = await state();
  const savedTpl = afterSave.templates.find(t => t.name === 'Письмо для защиты');
  results.states.afterTemplateSave = savedTpl ? {
    tpl_id: savedTpl.tpl_id,
    blocks: savedTpl.blocks.map(b => b.type),
    ready_at: savedTpl.ready_at,
    heading: savedTpl.blocks[0].content,
    headingColor: savedTpl.blocks[0].color,
    headingSize: savedTpl.blocks[0].size,
    headingAlign: savedTpl.blocks[0].align,
    buttonText: savedTpl.blocks[3].content,
    imageUrl: savedTpl.blocks[2].url,
    buttonUrl: savedTpl.blocks[3].url,
  } : null;
  check('template saved with 4 blocks and ready_at',
    Boolean(savedTpl && savedTpl.ready_at && savedTpl.blocks.length === 4
      && JSON.stringify(savedTpl.blocks.map(b => b.type)) === JSON.stringify(['heading', 'text', 'image', 'button'])),
    savedTpl ? { types: savedTpl.blocks.map(b => b.type), ready_at: Boolean(savedTpl.ready_at) } : null);
  check('heading style persisted (color #227563, size 32, center)',
    Boolean(savedTpl && savedTpl.blocks[0].color === '#227563' && savedTpl.blocks[0].size === 32 && savedTpl.blocks[0].align === 'center'),
    savedTpl ? { color: savedTpl.blocks[0].color, size: savedTpl.blocks[0].size, align: savedTpl.blocks[0].align } : null);
  check('image and button use local URLs',
    Boolean(savedTpl && savedTpl.blocks[2].url === BASE + '/illustration.svg' && savedTpl.blocks[3].url === BASE + '/'),
    savedTpl ? { image: savedTpl.blocks[2].url, button: savedTpl.blocks[3].url } : null);

  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#workspace:not([hidden])');
  await page.waitForFunction(() => document.querySelector('#template-name') && document.querySelector('#template-name').value === 'Письмо для защиты');
  await waitText('#block-count', '4 блока');
  const reloaded = await page.evaluate(() => ({
    name: document.querySelector('#template-name').value,
    count: document.querySelector('#block-count').textContent,
    readyChecked: document.querySelector('#template-ready').checked,
    readyDisabled: document.querySelector('#template-ready').disabled,
    readyStatus: document.querySelector('#ready-status').textContent,
    blocks: [...document.querySelectorAll('#blocks .block-editor textarea')].map(a => a.value),
  }));
  check('after reload template is restored and locked as ready',
    reloaded.name === 'Письмо для защиты' && reloaded.count === '4 блока' && reloaded.readyChecked && reloaded.readyDisabled
      && reloaded.readyStatus.includes('Готовность зафиксирована') && reloaded.blocks[0] === 'Письмо, собранное по правилам',
    { name: reloaded.name, count: reloaded.count, readyChecked: reloaded.readyChecked, readyDisabled: reloaded.readyDisabled });
  await settle();
  await shot('04-template-reopened.png');

  /* ---------- B. Clients import ---------- */
  await page.click('[data-tab="clients"]');
  await page.waitForSelector('#clients-table table');
  const seedRows = await page.locator('#clients-table tbody tr').count();
  check('clients table shows 101 seeded clients', seedRows === 101, seedRows);

  await page.setInputFiles('#import-file', path.join(CSV_DIR, 'clients.csv'));
  await page.click('#import-clients');
  await waitText('#import-result', 'Принято: 101');
  await page.waitForFunction(() => /Ошибок: 0/.test(document.querySelector('#import-result').textContent));
  const importOk = (await page.textContent('#import-result')).trim();
  const toastImport = (await page.textContent('#toast')).trim();
  check('clients.csv imported: 101 accepted, 0 errors', importOk === 'Принято: 101\nОшибок: 0', importOk);
  check('import toast reports 101 / no errors', toastImport.includes('принято 101, ошибок нет'), toastImport);
  await settle();
  await shot('05-clients-import-ok.png');

  await page.setInputFiles('#import-file', path.join(CSV_DIR, 'bad_email.csv'));
  await page.click('#import-clients');
  await waitText('#import-result', 'Принято: 0');
  await page.waitForFunction(() => /Ошибок: 1/.test(document.querySelector('#import-result').textContent));
  await settle(350);
  const importBad = (await page.textContent('#import-result')).trim();
  check('bad_email.csv rejected: 0 accepted, 1 error, row 1 invalid e-mail',
    importBad.includes('Принято: 0') && importBad.includes('Ошибок: 1') && importBad.includes('Строка 1: Неверный e-mail'), importBad);
  // P2 v1.1: /api/import returns created/updated/unchanged; accepted = sum; bad headers reject whole file.
  const p2Import = await page.evaluate(async ({ clientsCsv }) => {
    const out = {};
    out.repeat = await api('/api/import', { format: 'csv', content: clientsCsv });
    out.newClient = await api('/api/import', { format: 'csv', content: 'client_id,email,segment,consent_flag\nZ900,z900@example.test,test,true\n' });
    out.sameAgain = await api('/api/import', { format: 'csv', content: 'client_id,email,segment,consent_flag\nZ900,z900@example.test,test,true\n' });
    out.changed = await api('/api/import', { format: 'csv', content: 'client_id,email,segment,consent_flag\nZ900,z900-new@example.test,test,true\n' });
    try { await api('/api/import', { format: 'csv', content: 'email,segment\nx@example.test,demo\n' }); out.badHeader = { ok: true }; }
    catch (error) { out.badHeader = { ok: false, status: error.status, message: error.message }; }
    return out;
  }, { clientsCsv });
  results.p2Import = p2Import;
  check('P2: repeated clients.csv import is idempotent (accepted 101, created 0, updated 0, unchanged 101)',
    p2Import.repeat.accepted === 101 && p2Import.repeat.created === 0 && p2Import.repeat.updated === 0
      && p2Import.repeat.unchanged === 101 && p2Import.repeat.errors.length === 0,
    { accepted: p2Import.repeat.accepted, created: p2Import.repeat.created, updated: p2Import.repeat.updated, unchanged: p2Import.repeat.unchanged });
  check('P2: import counters created / unchanged / updated and accepted=sum',
    p2Import.newClient.created === 1 && p2Import.newClient.accepted === 1
      && p2Import.sameAgain.unchanged === 1 && p2Import.sameAgain.created === 0
      && p2Import.changed.updated === 1 && p2Import.changed.accepted === 1,
    { newClient: p2Import.newClient, sameAgain: p2Import.sameAgain, changed: p2Import.changed });
  check('P2: CSV without required headers is rejected with 400 and not imported',
    p2Import.badHeader.ok === false && p2Import.badHeader.status === 400 && /колонок/.test(p2Import.badHeader.message || ''),
    p2Import.badHeader);

  const afterImport = await state();
  const c101 = afterImport.clients.find(c => c.client_id === 'C101');
  check('bad_email.csv did not add a client; 102 clients = 101 seed + 1 test client Z900 (segment test)',
    afterImport.clients.length === 102 && afterImport.clients.some(c => c.client_id === 'Z900' && c.segment === 'test'),
    afterImport.clients.length);
  check('C101 has no consent; C100 has consent',
    Boolean(c101 && c101.consent_flag === 0 && afterImport.clients.find(c => c.client_id === 'C100').consent_flag === 1),
    c101 ? { C101: c101.consent_flag } : null);
  await shot('06-clients-import-error.png');

  /* ---------- C. Campaign demo -> 99/1/0/99.0% ---------- */
  await page.click('[data-tab="campaigns"]');
  await page.waitForFunction(() => document.querySelectorAll('#campaign-template option').length >= 4);
  const tplId = savedTpl.tpl_id;
  await page.selectOption('#campaign-template', tplId);
  await page.selectOption('#campaign-segment', 'demo');
  await settle(300);
  const hint = (await page.textContent('#campaign-segment-hint')).trim();
  check('segment hint: 100 with consent, 1 without', hint.includes('100 с согласием') && hint.includes('1 без согласия'), hint);
  await page.click('#create-campaign');
  await page.waitForFunction(() => {
    const text = document.querySelector('#campaigns-table')?.textContent || '';
    return text.includes('draft') && text.includes('0 / 0 / 0') && text.includes('Нет данных');
  }, { timeout: 12000 });
  await settle();
  const draftRow = (await page.textContent('#campaigns-table')).replace(/\s+/g, ' ').trim();
  check('draft campaign shows 0 / 0 / 0 and no data', draftRow.includes('draft') && draftRow.includes('0 / 0 / 0') && draftRow.includes('Нет данных'), draftRow);
  await shot('07-campaign-draft.png');

  const draftState = await state();
  const camp = draftState.campaigns[0];
  results.states.campaignDraft = { camp_id: camp.camp_id, tpl_id: camp.tpl_id, segment: camp.segment, status: camp.status };
  check('campaign created for the saved template and demo segment',
    camp.tpl_id === tplId && camp.segment === 'demo' && camp.status === 'draft',
    { camp_id: camp.camp_id, tpl_id: camp.tpl_id, segment: camp.segment, status: camp.status });

  // P2: a NEW manual attempt is allowed only while processing; on draft it is 409.
  const draftSend = await page.evaluate(async ({ campId }) => {
    try { const r = await api('/mail/send', { camp_id: campId, client_id: 'C001', request_id: 'draft-new-key' }); return { ok: true, r }; }
    catch (error) { return { ok: false, status: error.status, message: error.message }; }
  }, { campId: camp.camp_id });
  results.p2DraftSend = draftSend;
  check('P2: new /mail/send attempt on draft campaign is rejected (409, only processing allowed)',
    draftSend.ok === false && draftSend.status === 409 && /обработк/.test(draftSend.message || ''), draftSend);

  await page.click('#campaigns-table button:has-text("Запустить мок")');
  await page.waitForSelector('#run-dialog[open]');
  await settle(350);
  const dialogLead = (await page.textContent('#run-dialog-lead')).trim();
  const dialogNote = (await page.textContent('#run-dialog-note')).trim();
  const recipientRows = await page.locator('#run-recipients-list .recipient-row').count();
  const recipientText = await page.textContent('#run-recipients-list');
  check('run dialog: 100 recipients', dialogLead.includes('100') && recipientRows === 100, { lead: dialogLead, rows: recipientRows });
  check('run dialog warns about fixture failure C100', dialogNote.includes('C100') && dialogNote.includes('отказ'), dialogNote);
  check('run dialog marks C100 as training failure and lists e-mail',
    recipientRows === 100 && recipientText.includes('C100') && recipientText.includes('учебный отказ'), { c100Marked: recipientText.includes('учебный отказ') });
  await shot('08-run-confirmation.png');

  await page.click('#run-confirm');
  await page.waitForFunction(() => {
    const text = document.querySelector('#campaigns-table')?.textContent || '';
    return text.includes('finished') && text.includes('99 / 1 / 0') && text.includes('99.0%') && text.includes('Запуск выполнен');
  }, { timeout: 20000 });
  await settle(400);
  const finishedText = (await page.textContent('#campaigns-table')).replace(/\s+/g, ' ').trim();
  const toastRun = (await page.textContent('#toast')).trim();
  const finalState = await state();
  const finished = finalState.campaigns.find(c => c.camp_id === camp.camp_id);
  results.states.campaignFinished = {
    camp_id: finished.camp_id,
    status: finished.status,
    sent: finished.sent,
    failed: finished.failed,
    queued: finished.queued,
    success_rate: finished.success_rate,
    delivery_log: finalState.delivery_log.length,
  };
  check('campaign finished: 99 sent / 1 failed / 0 queued / 99.0%',
    finished.status === 'finished' && finished.sent === 99 && finished.failed === 1 && finished.queued === 0
      && Math.abs(finished.success_rate - 0.99) < 1e-9,
    { status: finished.status, sent: finished.sent, failed: finished.failed, queued: finished.queued, success_rate: finished.success_rate });
  check('campaign row shows finished / 99 / 1 / 0 / 99.0%', finishedText.includes('finished') && finishedText.includes('99 / 1 / 0') && finishedText.includes('99.0%'), finishedText);
  check('run toast reports 99 sent / 1 failed / 0 queued / 99.0%',
    toastRun.includes('99 sent') && toastRun.includes('1 failed') && toastRun.includes('0 queued') && toastRun.includes('99.0%'), toastRun);
  check('journal has 100 delivery records', finalState.delivery_log.length === 100, finalState.delivery_log.length);
  check('P2: campaign has run_id and attempt keys are "<run_id>:<client_id>"',
    Boolean(finished.run_id) && finalState.delivery_log.every(row => row.request_id === finished.run_id + ':' + row.client_id),
    { run_id: finished.run_id, sample: finalState.delivery_log[0] ? finalState.delivery_log[0].request_id : null });

  // P2: saved run_id replays; a new key on finished campaign is 409; new /mail/send after finished is 409;
  // a saved attempt key replays after finished without adding journal rows.
  const firstLog = finalState.delivery_log.find(row => row.client_id === 'C001');
  const p2Run = await page.evaluate(async ({ campId, runId, attemptKey }) => {
    const out = {};
    try { out.runReplay = await api('/api/run', { camp_id: campId, request_id: runId }); }
    catch (error) { out.runReplay = { error: true, status: error.status, message: error.message }; }
    try { out.runNewKey = await api('/api/run', { camp_id: campId, request_id: 'new-run-key-after-finished' }); }
    catch (error) { out.runNewKey = { error: true, status: error.status, message: error.message }; }
    try { out.sendNewKey = await api('/mail/send', { camp_id: campId, client_id: 'C099', request_id: 'late-new-send-key' }); }
    catch (error) { out.sendNewKey = { error: true, status: error.status, message: error.message }; }
    try { out.sendReplay = await api('/mail/send', { camp_id: campId, client_id: 'C001', request_id: attemptKey }); }
    catch (error) { out.sendReplay = { error: true, status: error.status, message: error.message }; }
    return out;
  }, { campId: camp.camp_id, runId: finished.run_id, attemptKey: firstLog.request_id });
  results.p2Run = p2Run;
  check('P2: repeated /api/run with saved run_id returns replayed=true',
    p2Run.runReplay && p2Run.runReplay.replayed === true && p2Run.runReplay.camp_id === camp.camp_id, p2Run.runReplay);
  check('P2: new run key and new /mail/send after finished are rejected (409)',
    p2Run.runNewKey.error === true && p2Run.runNewKey.status === 409
      && p2Run.sendNewKey.error === true && p2Run.sendNewKey.status === 409,
    { runNewKey: p2Run.runNewKey, sendNewKey: p2Run.sendNewKey });
  check('P2: saved request_id replays via /mail/send after finished and returns the saved attempt',
    p2Run.sendReplay && p2Run.sendReplay.request_id === firstLog.request_id && p2Run.sendReplay.status === 'sent',
    p2Run.sendReplay);
  const afterReplay = await state();
  check('P2: replays did not add journal rows or new attempts (still 100)',
    afterReplay.delivery_log.length === 100 && afterReplay.campaigns.length === 1, afterReplay.delivery_log.length);
  await shot('09-campaign-finished.png');

  /* ---------- Journal, filter, CSV ---------- */
  await page.click('[data-tab="journal"]');
  await page.waitForFunction(() => document.querySelector('#log-count-all')?.textContent === '100');
  await page.waitForFunction(() => document.querySelectorAll('#logs-table tbody tr').length === 100);
  const counts = await page.evaluate(() => ({
    all: document.querySelector('#log-count-all').textContent,
    sent: document.querySelector('#log-count-sent').textContent,
    failed: document.querySelector('#log-count-failed').textContent,
    rows: document.querySelectorAll('#logs-table tbody tr').length,
  }));
  check('journal counters: all 100, sent 99, failed 1', counts.all === '100' && counts.sent === '99' && counts.failed === '1' && counts.rows === 100, counts);
  await settle();
  await shot('10-journal-all.png');

  await page.click('#log-filters [data-log-filter="failed"]');
  await page.waitForFunction(() => document.querySelectorAll('#logs-table tbody tr').length === 1);
  await settle(250);
  const failedRow = (await page.textContent('#logs-table tbody')).replace(/\s+/g, ' ').trim();
  check('failed filter: one row C100 with training refusal', failedRow.includes('C100') && failedRow.includes('failed') && failedRow.includes('Учебный отказ C100'), failedRow);
  await shot('11-journal-failed.png');
  await page.click('#log-filters [data-log-filter="all"]');
  await page.waitForFunction(() => document.querySelectorAll('#logs-table tbody tr').length === 100);

  const dlLog = await download('[data-download="delivery-log.csv"]', 'delivery-log.csv');
  const logCsv = readCsv(dlLog.target);
  const logStatuses = logCsv.rows.map(line => line.split(',')[2]);
  check('delivery-log.csv downloaded via UI', dlLog.suggested === 'delivery-log.csv' && logCsv.lines.length === 101,
    { suggested: dlLog.suggested, lines: logCsv.lines.length, header: logCsv.header, bom: logCsv.hasBom });
  check('delivery-log.csv: header + 100 rows, 99 sent / 1 failed, UTF-8 BOM',
    logCsv.header === 'camp_id,client_id,status,ts,error,request_id' && logCsv.hasBom
      && logStatuses.filter(s => s === 'sent').length === 99 && logStatuses.filter(s => s === 'failed').length === 1,
    { sent: logStatuses.filter(s => s === 'sent').length, failed: logStatuses.filter(s => s === 'failed').length });
  results.downloads['delivery-log.csv'].sha256 = sha256(dlLog.target);

  /* ---------- Analytics, KPI, templates CSV ---------- */
  await page.click('[data-tab="analytics"]');
  await page.waitForFunction(() => (document.querySelector('#metrics')?.textContent || '').includes('99.0%'));
  await settle(500);
  const metrics = (await page.textContent('#metrics')).replace(/\s+/g, ' ').trim();
  const analyticsText = (await page.textContent('#analytics')).replace(/\s+/g, ' ').trim();
  check('analytics KPI: 99.0%, 99 successes, 1 training refusal',
    metrics.includes('99.0%') && metrics.includes('99') && analyticsText.includes('Письмо для защиты'), metrics);
  await shot('12-analytics-kpi.png');

  const dlKpi = await download('[data-download="kpi.csv"]', 'kpi.csv');
  const kpiCsv = readCsv(dlKpi.target);
  const kpiRow = kpiCsv.rows[0].split(',');
  check('kpi.csv downloaded via UI: 1 campaign row, 99 / 1 / 0 / 0.99',
    dlKpi.suggested === 'kpi.csv' && kpiCsv.header === 'camp_id,segment,sent,failed,queued,success_rate'
      && kpiCsv.rows.length === 1 && kpiRow[1] === 'demo' && kpiRow[2] === '99' && kpiRow[3] === '1' && kpiRow[4] === '0' && kpiRow[5] === '0.99',
    { header: kpiCsv.header, row: kpiCsv.rows[0], bom: kpiCsv.hasBom });
  results.downloads['kpi.csv'].sha256 = sha256(dlKpi.target);
  results.kpiCsvRow = kpiCsv.rows[0];

  const dlTpl = await download('[data-download="templates.csv"]', 'templates.csv');
  const tplCsv = readCsv(dlTpl.target);
  const tplRows = tplCsv.rows.map(line => line.split(','));
  const defenseTpl = tplRows.find(row => row[1] === 'Письмо для защиты');
  check('templates.csv downloaded via UI: header + template rows incl. "Письмо для защиты" with minutes',
    dlTpl.suggested === 'templates.csv' && tplCsv.header === 'tpl_id,name,created_at,ready_at,minutes'
      && tplRows.length === 4 && Boolean(defenseTpl && defenseTpl[3] && Number(defenseTpl[4]) > 0),
    { header: tplCsv.header, rows: tplCsv.rows.length, defenseRow: defenseTpl || null });
  results.downloads['templates.csv'].sha256 = sha256(dlTpl.target);
  results.templatesCsvDefenseRow = defenseTpl || null;
  check('templates.csv minutes equals ready_at - created_at for the defense template',
    Boolean(defenseTpl && defenseTpl[3] && Math.abs((new Date(defenseTpl[3]) - new Date(defenseTpl[2])) / 60000 - Number(defenseTpl[4])) < 0.011),
    defenseTpl ? { created: defenseTpl[2], ready: defenseTpl[3], minutes: defenseTpl[4] } : null);

  /* ---------- Analyst: read-only ---------- */
  await page.click('#logout');
  await page.waitForSelector('#login-screen:not([hidden])');
  await page.selectOption('#login-role', 'analyst');
  await page.fill('#password', 'demo-case13');
  await page.click('#login-submit');
  await page.waitForSelector('#workspace:not([hidden])');
  await page.waitForFunction(() => document.querySelector('#identity')?.textContent === 'Аналитик');
  await page.waitForFunction(() => !document.querySelector('#analytics').hidden);
  await settle(500);
  const anIdentity = (await page.textContent('#identity')).trim();
  const anBanner = (await page.textContent('#mode-banner')).trim();
  const anTitle = (await page.textContent('#editor-title')).trim();
  const anMetrics = (await page.textContent('#metrics')).replace(/\s+/g, ' ').trim();
  check('analyst lands on analytics; banner says read-only',
    anIdentity === 'Аналитик' && anBanner.includes('только просмотр') && anTitle === 'Просмотр шаблона', { identity: anIdentity, banner: anBanner, editorTitle: anTitle });
  check('analyst sees campaign KPI 99.0%', anMetrics.includes('99.0%'), anMetrics);
  await shot('13-analyst-analytics.png');

  await page.click('[data-tab="editor"]');
  await page.waitForFunction(() => !document.querySelector('#editor').hidden);
  await settle(400);
  const anEditor = await page.evaluate(() => ({
    newTemplateVisible: Boolean(document.querySelector('#new-template')?.offsetParent),
    saveVisible: Boolean(document.querySelector('#save-template')?.offsetParent),
    addButtons: [...document.querySelectorAll('[data-add]')].filter(b => b.offsetParent).length,
    nameDisabled: document.querySelector('#template-name').disabled,
    blockControlsDisabled: [...document.querySelectorAll('#blocks input, #blocks textarea, #blocks select')].every(c => c.disabled),
    blockCount: document.querySelector('#block-count').textContent,
    blocks: [...document.querySelectorAll('#blocks .block-editor textarea')].map(a => a.value),
  }));
  check('analyst editor: no new/save/add controls, fields disabled, template visible',
    !anEditor.newTemplateVisible && !anEditor.saveVisible && anEditor.addButtons === 0 && anEditor.nameDisabled
      && anEditor.blockControlsDisabled && anEditor.blockCount === '4 блока' && anEditor.blocks[0] === 'Письмо, собранное по правилам',
    anEditor);
  await shot('14-analyst-editor-readonly.png');

  await page.click('[data-tab="clients"]');
  await page.waitForFunction(() => !document.querySelector('#clients').hidden);
  await settle(300);
  const anClients = await page.evaluate(() => ({
    importVisible: Boolean(document.querySelector('.import-box')?.offsetParent),
    actionHeader: [...document.querySelectorAll('#clients-table th')].some(th => th.textContent === 'Действие'),
    consentButtons: [...document.querySelectorAll('#clients-table button')].filter(b => b.offsetParent).length,
    rows: document.querySelectorAll('#clients-table tbody tr').length,
  }));
  check('analyst clients: no import, no action column/buttons, 102 rows (101 seed + Z900)',
    !anClients.importVisible && !anClients.actionHeader && anClients.consentButtons === 0 && anClients.rows === 102, anClients);
  await shot('15-analyst-clients-readonly.png');

  await page.click('[data-tab="campaigns"]');
  await page.waitForFunction(() => !document.querySelector('#campaigns').hidden);
  await settle(300);
  const anCampaigns = await page.evaluate(() => ({
    createVisible: Boolean(document.querySelector('#campaign-create')?.offsetParent),
    actionHeader: [...document.querySelectorAll('#campaigns-table th')].some(th => th.textContent === 'Действие'),
    runButtons: [...document.querySelectorAll('#campaigns-table button')].filter(b => b.offsetParent).length,
    rowText: (document.querySelector('#campaigns-table')?.textContent || '').replace(/\s+/g, ' ').trim(),
  }));
  check('analyst campaigns: no create form/action column/run buttons; finished 99/1/0',
    !anCampaigns.createVisible && !anCampaigns.actionHeader && anCampaigns.runButtons === 0
      && anCampaigns.rowText.includes('finished') && anCampaigns.rowText.includes('99 / 1 / 0'), anCampaigns);
  await shot('16-analyst-campaigns-readonly.png');

  await page.click('[data-tab="journal"]');
  await page.waitForFunction(() => !document.querySelector('#journal').hidden);
  await page.waitForFunction(() => document.querySelectorAll('#logs-table tbody tr').length === 100);
  await settle(300);
  const anJournal = await page.evaluate(() => ({
    rows: document.querySelectorAll('#logs-table tbody tr').length,
    filters: document.querySelectorAll('#log-filters [data-log-filter]').length,
    downloadVisible: Boolean(document.querySelector('[data-download="delivery-log.csv"]')?.offsetParent),
    counters: ['all', 'sent', 'failed'].map(k => document.querySelector('#log-count-' + k)?.textContent),
  }));
  check('analyst journal: 100 rows, filters and CSV available, no write controls',
    anJournal.rows === 100 && anJournal.filters === 3 && anJournal.downloadVisible
      && JSON.stringify(anJournal.counters) === JSON.stringify(['100', '99', '1']), anJournal);
  await shot('17-analyst-journal.png');

  // Server-side check, independent of CSS hiding: analyst writes must be 403.
  const probe = await page.evaluate(async () => {
    const out = {};
    try { await api('/api/campaigns', { tpl_id: 'x', segment: 'demo' }); out.campaigns = { ok: true }; }
    catch (error) { out.campaigns = { ok: false, status: error.status, message: error.message }; }
    try { await api('/api/import', { format: 'csv', content: 'client_id,email,segment,consent_flag\nX9,x9@example.test,demo,1\n' }); out.import = { ok: true }; }
    catch (error) { out.import = { ok: false, status: error.status, message: error.message }; }
    try { await api('/api/templates', { name: 'Analyst attempt', blocks: [{ type: 'heading', content: 'x' }] }); out.templates = { ok: true }; }
    catch (error) { out.templates = { ok: false, status: error.status, message: error.message }; }
    try { await api('/api/consent', { client_id: 'C101', consent_flag: 1 }); out.consent = { ok: true }; }
    catch (error) { out.consent = { ok: false, status: error.status, message: error.message }; }
    try { const r = await fetch('/api/export/kpi.csv'); out.exportKpi = { ok: r.ok, status: r.status }; }
    catch (error) { out.exportKpi = { ok: false, error: String(error) }; }
    return out;
  });
  results.analystWriteProbe = probe;
  const readOnlyMsg = 'Для этой роли доступно только чтение';
  check('server rejects analyst writes (403) for campaigns/import/templates/consent',
    ['campaigns', 'import', 'templates', 'consent'].every(key => probe[key] && probe[key].ok === false && probe[key].status === 403 && probe[key].message === readOnlyMsg),
    probe);
  check('analyst can read CSV export (kpi.csv HTTP 200)', probe.exportKpi && probe.exportKpi.ok === true && probe.exportKpi.status === 200, probe.exportKpi);

  const afterAll = await state();
  check('analyst write attempts changed nothing (still 1 campaign, 102 clients, 4 templates, 100 log rows)',
    afterAll.campaigns.length === 1 && afterAll.clients.length === 102 && afterAll.templates.length === 4
      && afterAll.delivery_log.length === 100,
    { campaigns: afterAll.campaigns.length, clients: afterAll.clients.length, templates: afterAll.templates.length, delivery_log: afterAll.delivery_log.length });

  results.states.afterAll = {
    clients: afterAll.clients.length,
    templates: afterAll.templates.length,
    campaigns: afterAll.campaigns.length,
    delivery_log: afterAll.delivery_log.length,
  };
  // Expected console noise: one 401 from GET /api/me before login, and four 403
  // responses from the deliberate analyst write attempts above. Anything else is a failure.
  // Expected console noise: 401 (pre-login /api/me), 400 (bad-CSV header probe), 409 (draft send,
  // new run key, new send key on finished) and 4x403 (analyst write probes). Anything else is a failure.
  const consoleStatus = results.consoleErrors.map(text => (text.match(/status of (\d+)/) || [])[1] || text);
  const expectedConsole = consoleStatus.every(code => ['401', '403', '400', '409'].includes(code));
  check('no uncaught JS errors; console shows only expected 401/400/409/403 from deliberate contract probes',
    results.pageErrors.length === 0 && expectedConsole && results.consoleErrors.length === 9,
    { pageErrors: results.pageErrors, consoleErrors: results.consoleErrors });

  check('screenshots captured', results.screenshots.length === 17, results.screenshots.length);
} catch (error) {
  results.fatalError = String(error && error.stack ? error.stack : error);
  console.error('FATAL:', error);
  failures += 1;
  try { await shot('99-failure.png'); } catch (ignored) { /* ignore */ }
} finally {
  results.finishedAt = new Date().toISOString();
  results.failures = failures;
  results.passed = results.checks.filter(c => c.ok).length;
  results.total = results.checks.length;
  fs.writeFileSync(path.join(OUT, 'ui-run.json'), JSON.stringify(results, null, 2) + '\n', 'utf8');
  await browser.close();
  console.log('\nRESULT:', JSON.stringify({ passed: results.passed, total: results.total, failures, screenshots: results.screenshots.length }));
  console.log('report:', path.relative(REPO, path.join(OUT, 'ui-run.json')));
  process.exitCode = failures ? 1 : 0;
}
