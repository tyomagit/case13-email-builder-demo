#!/usr/bin/env node
/*
 * Records the frontend part of the case 13 demo as a real browser screencast.
 *
 * What it does:
 *   1. opens three scenes of the running local app in a 1920x1080 browser
 *      context (marketer is already authenticated; the OS cursor is replaced by
 *      an in-page pointer overlay so the recording stays readable);
 *   2. checks the business state before/after key actions (draft -> ready
 *      template; import/reject/consent; campaign 99/1/0; journal; KPI);
 *   3. encodes four H.264/1080p30 MP4 segments and concatenates them into
 *      docs/defense/video/demo-frontend-1080p-silent.mp4 (70 s, no audio).
 *
 * The 1C clip is NOT fabricated here. It must be inserted separately with
 * assemble-demo.ps1, see README.md and 1c/README.md.
 *
 * Requirements:
 *   - app.py running on http://127.0.0.1:8843
 *   - a CLEAN database, e.g.:
 *       python app.py --port 8843 --db var/demo-show.sqlite
 *     (delete var/demo-show.sqlite first for a clean run)
 *   - npm install inside docs/defense/video/tools
 *   - local Microsoft Edge, or set CASE13_BROWSER=chrome
 *
 * Usage:
 *   node record-demo.mjs
 *   CASE13_URL=http://127.0.0.1:8843 CASE13_BROWSER=msedge node record-demo.mjs
 *
 * Everything recorded is local; no external site is opened.
 */
import { chromium, request } from 'playwright';
import ffmpegStatic from 'ffmpeg-static';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const VIDEO_DIR = path.resolve(__dirname, '..');
const REPO_ROOT = path.resolve(VIDEO_DIR, '..', '..', '..');
const BASE = process.env.CASE13_URL || 'http://127.0.0.1:8843';
const BROWSER_CHANNEL = process.env.CASE13_BROWSER || 'msedge';
const FFMPEG = process.env.FFMPEG_PATH || ffmpegStatic || 'ffmpeg';
const OUT_VIDEO = path.join(VIDEO_DIR, 'demo-frontend-1080p-silent.mp4');
const OUT_REPORT = path.join(VIDEO_DIR, 'recording-report.json');
const WORK_DIR = path.join(__dirname, '.recording');
const RAW_DIR = path.join(WORK_DIR, 'raw');
const SEG_DIR = path.join(WORK_DIR, 'segments');
const TARGET = { a: 30, b: 15, c: 20, e: 5 };
const SEGMENT_NAMES = ['a', 'b', 'c', 'e'];
const TEMPLATE_NAME = 'Письмо для защиты';
const INPUT_DIR = path.join(VIDEO_DIR, 'input');

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const assert = (condition, message) => { if (!condition) throw new Error(message); };

const CURSOR_INIT = `(() => {
  if (window.top !== window) return;
  const install = () => {
    if (document.getElementById('p3-cursor')) return;
    const cursor = document.createElement('div');
    cursor.id = 'p3-cursor';
    cursor.setAttribute('aria-hidden', 'true');
    cursor.style.cssText = 'position:fixed;left:-100px;top:-100px;width:24px;height:28px;pointer-events:none;z-index:2147483647;display:none;filter:drop-shadow(0 1px 2px rgba(0,0,0,.25));';
    cursor.innerHTML = '<svg width="24" height="28" viewBox="0 0 24 28" xmlns="http://www.w3.org/2000/svg"><path d="M2.2 1.8 L2.2 22.2 L7.6 17.3 L10.9 24.8 L14.3 23.3 L10.9 15.8 L18.6 15.2 Z" fill="#ffffff" stroke="#1d3331" stroke-width="1.5" stroke-linejoin="round"/></svg>';
    const host = () => document.querySelector('dialog[open]') || document.body;
    const attach = () => { const next = host(); if (cursor.parentElement !== next) next.append(cursor); };
    document.addEventListener('mousemove', event => {
      cursor.style.display = 'block';
      cursor.style.left = (event.clientX - 3) + 'px';
      cursor.style.top = (event.clientY - 2) + 'px';
    }, true);
    document.addEventListener('mousedown', event => {
      const ring = document.createElement('div');
      ring.style.cssText = 'position:fixed;left:' + (event.clientX - 18) + 'px;top:' + (event.clientY - 18) + 'px;width:36px;height:36px;border-radius:50%;border:2px solid rgba(34,117,99,.85);background:rgba(34,117,99,.12);pointer-events:none;z-index:2147483646;';
      host().append(ring);
      ring.animate([{ transform: 'scale(.4)', opacity: 0.95 }, { transform: 'scale(1.35)', opacity: 0 }], { duration: 380, easing: 'ease-out' }).onfinish = () => ring.remove();
    }, true);
    new MutationObserver(attach).observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ['open'] });
    attach();
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install); else install();
})();`;

function parseDuration(text) {
  const match = /Duration:\s*(\d+):(\d+):([\d.]+)/.exec(text);
  if (!match) return null;
  return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]);
}

function mediaInfo(file) {
  const probe = spawnSync(FFMPEG, ['-hide_banner', '-i', file], { encoding: 'utf8' });
  const text = `${probe.stderr || ''}\n${probe.stdout || ''}`;
  const duration = parseDuration(text);
  const videoLine = /Video:\s*([^\n]+)/.exec(text)?.[1] || '';
  const audioLine = /Audio:\s*([^\n]+)/.exec(text)?.[1] || null;
  const resolution = /(\d{3,5})x(\d{3,5})/.exec(videoLine);
  const fps = /([\d.]+)\s*fps/.exec(videoLine)?.[1] || null;
  return {
    duration,
    codec: videoLine.split(' ')[0] || null,
    width: resolution ? Number(resolution[1]) : null,
    height: resolution ? Number(resolution[2]) : null,
    fps: fps ? Number(fps) : null,
    hasAudio: Boolean(audioLine)
  };
}

function runFfmpeg(args) {
  const result = spawnSync(FFMPEG, args, { encoding: 'utf8' });
  if (result.status !== 0) {
    throw new Error(`ffmpeg failed (${result.status}):\n${result.stderr || result.stdout}`);
  }
}

async function waitForServer() {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    try {
      const response = await fetch(`${BASE}/health`);
      if (response.ok) return;
    } catch (error) { /* server not ready */ }
    await sleep(500);
  }
  throw new Error(`Сервер ${BASE} не отвечает. Запустите: py -3 app.py --port 8843 --db var/demo-show.sqlite (на чистой БД).`);
}

const browser = await chromium.launch({ channel: BROWSER_CHANNEL, headless: true });
const api = await request.newContext();
const apiLogin = await api.post(`${BASE}/api/login`, { data: { login: 'marketer', password: 'demo-case13' } });
assert(apiLogin.ok(), `Не удалось войти через API: HTTP ${apiLogin.status()}`);
async function getState() {
  const response = await api.get(`${BASE}/api/state`);
  assert(response.ok(), `GET /api/state: HTTP ${response.status()}`);
  return response.json();
}

function locatorOf(page, target) {
  return typeof target === 'string' ? page.locator(target) : target;
}

async function moveTo(page, target, { steps = 14, pause = 140, dx = 0, dy = 0 } = {}) {
  const locator = locatorOf(page, target);
  await locator.scrollIntoViewIfNeeded();
  const box = await locator.boundingBox();
  if (!box) throw new Error(`Нет bounding box для ${String(target)}`);
  const x = Math.round(box.x + box.width / 2 + dx);
  const y = Math.round(box.y + box.height / 2 + dy);
  await page.mouse.move(x, y, { steps });
  await sleep(pause);
  return { x, y, box };
}

async function clickAt(page, target, { steps = 14, pause = 280, dx = 0, dy = 0 } = {}) {
  const { x, y } = await moveTo(page, target, { steps, pause: 90, dx, dy });
  await page.mouse.down();
  await sleep(75);
  await page.mouse.up();
  await sleep(pause);
  return { x, y };
}

async function smoothScrollTo(page, top, pause = 600) {
  await page.evaluate(value => window.scrollTo({ top: value, behavior: 'smooth' }), top);
  await sleep(pause);
}

async function scrollToTop(page) {
  await smoothScrollTo(page, 0, 600);
}

async function scrollToBlock(page, index, offset = 140) {
  const top = await page.locator('.block-editor').nth(index).evaluate(element => element.getBoundingClientRect().top + window.scrollY);
  await smoothScrollTo(page, Math.max(0, Math.round(top - offset)), 600);
}

async function clearAndType(page, target, value, { delay = 16, pause = 350 } = {}) {
  await clickAt(page, target, { pause: 100 });
  await page.keyboard.press('Control+A');
  await page.keyboard.press('Backspace');
  await locatorOf(page, target).pressSequentially(value, { delay });
  await sleep(pause);
}

async function choose(page, target, value) {
  await moveTo(page, target);
  await locatorOf(page, target).selectOption(value);
  await sleep(380);
}

async function setColor(page, target, value) {
  await moveTo(page, target);
  await locatorOf(page, target).evaluate((element, next) => {
    element.value = next;
    element.dispatchEvent(new Event('input', { bubbles: true }));
    element.dispatchEvent(new Event('change', { bubbles: true }));
  }, value);
  await sleep(420);
}

async function clickTab(page, name) {
  // The sidebar is fixed; clicking it by coordinates avoids a Playwright
  // scrollIntoViewIfNeeded wait on a fixed element while the preview resizes.
  const locator = page.locator(`[data-tab="${name}"]`);
  const box = await locator.boundingBox();
  if (!box) throw new Error(`Нет кнопки вкладки ${name}`);
  const x = Math.round(box.x + box.width / 2);
  const y = Math.round(box.y + box.height / 2);
  await page.mouse.move(x, y, { steps: 14 });
  await sleep(140);
  await page.mouse.down();
  await sleep(75);
  await page.mouse.up();
  await sleep(260);
  await sleep(200);
  return Date.now();
}

async function downloadByClick(page, target) {
  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 15000 }),
    clickAt(page, target, { pause: 250 })
  ]);
  const file = await download.path();
  return { name: download.suggestedFilename(), bytes: fs.statSync(file).size };
}

async function openScene(scene) {
  const sceneDir = path.join(RAW_DIR, scene);
  fs.rmSync(sceneDir, { recursive: true, force: true });
  fs.mkdirSync(sceneDir, { recursive: true });
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
    locale: 'ru-RU',
    timezoneId: 'Europe/Moscow',
    colorScheme: 'light',
    acceptDownloads: true,
    recordVideo: { dir: sceneDir, size: { width: 1920, height: 1080 } }
  });
  await context.addInitScript({ content: CURSOR_INIT });
  const login = await context.request.post(`${BASE}/api/login`, { data: { login: 'marketer', password: 'demo-case13' } });
  assert(login.status() === 200, `Логин сцены ${scene}: HTTP ${login.status()}`);
  const page = await context.newPage();
  page.setDefaultTimeout(25000);
  const createdAt = Date.now();
  const errors = [];
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  page.on('pageerror', error => errors.push(`pageerror: ${error.message}`));
  const marks = {};
  const mark = name => { marks[name] = Date.now() - createdAt; };
  await page.goto(BASE, { waitUntil: 'networkidle' });
  await page.waitForSelector('#workspace:not([hidden])');
  await sleep(500);
  mark('editorReady');
  return { scene, context, page, createdAt, marks, mark, errors, sceneDir };
}

async function finishScene(ctx, trimStartRelMs, targetSec, checks) {
  const realActionsEndMs = Date.now() - ctx.createdAt;
  const budgetMs = trimStartRelMs + targetSec * 1000;
  if (realActionsEndMs > budgetMs) {
    console.warn(`[${ctx.scene}] действия заняли ${(realActionsEndMs / 1000).toFixed(2)} с при бюджете ${(budgetMs / 1000).toFixed(2)} с — конец сцены будет обрезан`);
  }
  const holdUntil = ctx.createdAt + budgetMs + 900;
  if (Date.now() < holdUntil) await sleep(holdUntil - Date.now());
  ctx.mark('actionsEnd');
  const closedAt = Date.now();
  const video = ctx.page.video();
  await ctx.context.close();
  const source = await video.path();
  const rawVideo = path.join(ctx.sceneDir, 'raw.webm');
  fs.copyFileSync(source, rawVideo);
  const rawInfo = mediaInfo(rawVideo);
  assert(rawInfo.duration, `Не удалось определить длительность ${ctx.scene}`);
  // The video starts a little after page creation. A/C/E measured ~80–150 ms;
  // 100 ms is used as a stable calibration. (Using closedAt - rawDuration is
  // unreliable because context.close() can add >1 s to the file.)
  const VIDEO_START_OFFSET_MS = 100;
  const estimatedVideoStart = closedAt - rawInfo.duration * 1000;
  const offset = estimatedVideoStart - ctx.createdAt;
  const trimStartSec = Math.max(0, (trimStartRelMs + VIDEO_START_OFFSET_MS) / 1000);
  const segmentPath = path.join(SEG_DIR, `${ctx.scene}.mp4`);
  runFfmpeg([
    '-y', '-hide_banner', '-loglevel', 'error',
    '-i', rawVideo,
    '-ss', trimStartSec.toFixed(3), '-t', String(targetSec),
    '-vf', 'fps=30,scale=1920:1080:flags=lanczos,setsar=1,format=yuv420p',
    '-an',
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '21',
    '-profile:v', 'high', '-level', '4.1',
    '-movflags', '+faststart', '-r', '30',
    segmentPath
  ]);
  const info = mediaInfo(segmentPath);
  assert(info.duration && Math.abs(info.duration - targetSec) <= 0.2, `Сегмент ${ctx.scene}: длительность ${info.duration}, ожидалось ${targetSec}`);
  const result = {
    targetSec,
    rawDurationSec: Number(rawInfo.duration.toFixed(3)),
    rawClosedMinusCreatedSec: Number(((closedAt - ctx.createdAt) / 1000).toFixed(3)),
    estimatedVideoStartOffsetMs: Math.round(offset),
    trimStartSec: Number(trimStartSec.toFixed(3)),
    trimStartRelMs,
    realActionsEndMs,
    budgetMs,
    output: info,
    marks: ctx.marks,
    checks,
    consoleErrors: ctx.errors
  };
  console.log(`[${ctx.scene}] raw=${result.rawDurationSec}s trim=${result.trimStartSec}s -> ${info.duration.toFixed(2)}s, offset=${result.estimatedVideoStartOffsetMs}ms, errors=${ctx.errors.length}`);
  return { segmentPath, result };
}

async function main() {
fs.rmSync(WORK_DIR, { recursive: true, force: true });
fs.mkdirSync(RAW_DIR, { recursive: true });
fs.mkdirSync(SEG_DIR, { recursive: true });
await waitForServer();

const initialState = await getState();
assert(initialState.campaigns.length === 0 && initialState.delivery_log.length === 0, 'Для записи нужна чистая БД: уже есть кампании/журнал. Перезапустите app.py с новым --db.');
assert(initialState.clients.length === 101, `Ожидался 101 клиент, сейчас ${initialState.clients.length}. Нужна чистая БД.`);
assert(!initialState.templates.some(template => template.name === TEMPLATE_NAME), `Шаблон «${TEMPLATE_NAME}» уже есть. Нужна чистая БД.`);
assert(initialState.templates.length === 3, `Ожидались 3 стартовых шаблона, сейчас ${initialState.templates.length}. Нужна чистая БД.`);

const report = {
  generatedAt: new Date().toISOString(),
  baseUrl: BASE,
  browserChannel: BROWSER_CHANNEL,
  environment: {
    os: `${os.platform()} ${os.release()}`,
    node: process.version,
    playwright: '1.66.0',
    ffmpegStatic: '5.3.0',
    appDb: 'clean demo database (var/demo-show.sqlite)',
    note: 'Запись сделана браузерной автоматизацией Playwright (headless Edge) в viewport 1920x1080; поверх страницы добавлен только указатель/кольцо клика. Это не запись экрана ноутбука.'
  },
  targets: TARGET,
  scenes: {},
  state: {},
  blockers: {
    '1c-clip': 'Реальный клип 1С от P1 не предоставлен. demo.mp4 не собран; экран 1С не подменялся. Нужен файл 1c/p1-1c.mp4 (20 c, 1080p) и запуск assemble-demo.ps1.'
  }
};

// Scene A — new draft, four block types, order/delete, styling, preview, save, reopen.
{
  const ctx = await openScene('a');
  const { page, mark } = ctx;
  // Start on the initial demo template, then show creating a new draft.
  const trimStartRelMs = ctx.marks.editorReady - 450;
  const checks = {};

  await clickAt(page, '#new-template', { pause: 500 });
  mark('draftCreated');
  await clearAndType(page, '#template-name', TEMPLATE_NAME, { delay: 18, pause: 220 });
  mark('nameEdited');

  for (const type of ['text', 'image', 'button', 'text']) {
    await clickAt(page, `[data-add="${type}"]`, { pause: 180 });
  }
  await sleep(250);
  mark('blocksAdded');
  checks.afterAdd = await page.locator('#block-count').innerText();
  assert(checks.afterAdd === '5 блоков', `После добавления ожидалось 5 блоков, получено: ${checks.afterAdd}`);

  await smoothScrollTo(page, await page.evaluate(() => document.documentElement.scrollHeight), 600);
  mark('scrolledBottom');
  await clickAt(page, page.locator('.block-editor').last().locator('.block-actions button').last(), { pause: 300 });
  checks.afterDelete = await page.locator('.block-top').allInnerTexts();
  assert(checks.afterDelete.length === 4, 'Временный блок не удалился');

  await scrollToBlock(page, 3, 150);
  mark('buttonBlockVisible');
  await clearAndType(page, page.locator('.block-editor').nth(3).locator('textarea'), 'Открыть демо', { delay: 18, pause: 220 });
  mark('buttonTextEdited');
  await clickAt(page, page.locator('.block-editor').nth(3).locator('.block-actions button').first(), { pause: 350 });
  await clickAt(page, page.locator('.block-editor').nth(2).locator('.block-actions button').nth(1), { pause: 350 });
  checks.orderAfterReorder = await page.locator('.block-top').allInnerTexts();
  assert(checks.orderAfterReorder.length === 4 && checks.orderAfterReorder[2].includes('Изображение') && checks.orderAfterReorder[3].includes('Кнопка'), 'Порядок блоков после перестановки неверен');
  mark('reordered');

  await scrollToBlock(page, 2, 150);
  await moveTo(page, page.locator('.block-editor').nth(2).locator('.local-image-row .field-hint'));
  await sleep(700);
  mark('imageShown');

  await scrollToTop(page);
  await clearAndType(page, page.locator('.block-editor').nth(0).locator('textarea'), 'Письмо, собранное по правилам', { delay: 16, pause: 200 });
  await setColor(page, page.locator('.block-editor').nth(0).locator('input[type=color]'), '#227563');
  await choose(page, page.locator('.block-editor').nth(0).locator('select'), 'center');
  await clickAt(page, page.locator('.block-editor').nth(0).locator('input[type=number]'), { pause: 100 });
  await page.keyboard.press('Control+A');
  await page.keyboard.type('32', { delay: 50 });
  await sleep(300);
  checks.heading = await page.locator('.block-editor').nth(0).locator('textarea').inputValue();
  checks.headingAlign = await page.locator('.block-editor').nth(0).locator('select').inputValue();
  checks.headingColor = await page.locator('.block-editor').nth(0).locator('input[type=color]').inputValue();
  checks.headingSize = await page.locator('.block-editor').nth(0).locator('input[type=number]').inputValue();
  mark('headingStyled');

  await clearAndType(page, page.locator('.block-editor').nth(1).locator('textarea'), 'Учебная рассылка команды кейса 13. Четыре блока, предпросмотр и сохранение.', { delay: 7, pause: 350 });
  mark('textEdited');
  await scrollToTop(page);
  await moveTo(page, page.locator('.preview-heading'));
  await sleep(700);
  mark('previewShown');

  await clickAt(page, '#template-ready', { pause: 250 });
  await clickAt(page, '#save-template', { pause: 200 });
  await page.waitForFunction(() => !document.querySelector('#toast').hidden && document.querySelector('#toast').textContent.includes('Шаблон сохранён'));
  await sleep(750);
  mark('saved');
  checks.savedUi = {
    toast: await page.locator('#toast').innerText(),
    picker: await page.locator('#template-picker option:checked').innerText(),
    readyDisabled: await page.locator('#template-ready').isDisabled(),
    readyStatus: await page.locator('#ready-status').innerText()
  };
  const savedState = await getState();
  const savedTemplate = savedState.templates.find(template => template.name === TEMPLATE_NAME);
  checks.savedState = savedTemplate ? {
    blocks: savedTemplate.blocks.map(block => block.type),
    ready: Boolean(savedTemplate.ready_at),
    image: savedTemplate.blocks.find(block => block.type === 'image')?.url,
    buttonUrl: savedTemplate.blocks.find(block => block.type === 'button')?.url
  } : null;
  assert(checks.savedUi.picker === TEMPLATE_NAME, 'Сохранённый шаблон не выбран в списке');
  assert(checks.savedUi.readyDisabled && checks.savedUi.readyStatus === 'Готовность зафиксирована', 'Готовность не зафиксирована в UI');
  assert(checks.savedState && checks.savedState.ready && checks.savedState.blocks.join(',') === 'heading,text,image,button', 'Состояние сохранённого шаблона не совпадает');
  assert(checks.savedState.image.startsWith(BASE) && checks.savedState.buttonUrl.startsWith(BASE), 'Ссылки шаблона должны быть локальными');

  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('#workspace:not([hidden])');
  await sleep(550);
  await moveTo(page, page.locator('#template-name'));
  await sleep(150);
  await moveTo(page, page.locator('.preview-heading'));
  await sleep(550);
  mark('reloaded');
  checks.reopened = {
    picker: await page.locator('#template-picker option:checked').innerText(),
    name: await page.locator('#template-name').inputValue(),
    blocks: await page.locator('.block-editor').count(),
    heading: await page.locator('.block-editor').nth(0).locator('textarea').inputValue(),
    readyDisabled: await page.locator('#template-ready').isDisabled()
  };
  assert(checks.reopened.picker === TEMPLATE_NAME && checks.reopened.name === TEMPLATE_NAME, 'После перезагрузки открыт не сохранённый шаблон');
  assert(checks.reopened.blocks === 4 && checks.reopened.heading === 'Письмо, собранное по правилам', 'После перезагрузки не восстановлены блоки');
  assert(checks.reopened.readyDisabled, 'После перезагрузки готовность не заблокирована');

  // Show that the restored content is not only in the preview: scroll through
  // the saved image/button blocks, then return to the full preview.
  await scrollToBlock(page, 2, 150);
  await moveTo(page, page.locator('.block-editor').nth(2).locator('input[type=url]').first());
  await sleep(650);
  mark('reopenImage');
  await scrollToBlock(page, 3, 180);
  await moveTo(page, page.locator('.block-editor').nth(3).locator('textarea'));
  await sleep(650);
  mark('reopenButton');
  await scrollToTop(page);
  await moveTo(page, page.locator('.preview-heading'));
  await sleep(750);
  mark('reopenedBlocksShown');

  const finished = await finishScene(ctx, trimStartRelMs, TARGET.a, checks);
  report.scenes.a = finished.result;
  const stateA = await getState();
  report.state.afterA = {
    templates: stateA.templates.length,
    readyTemplates: stateA.templates.filter(template => template.ready_at).map(template => template.name),
    campaigns: stateA.campaigns.length,
    deliveryLog: stateA.delivery_log.length
  };
}

// Scene B — valid CSV import, rejected row, consent on/off, state restored.
{
  const ctx = await openScene('b');
  const { page, mark } = ctx;
  const tabReadyAt = await clickTab(page, 'clients');
  const trimStartRelMs = tabReadyAt - ctx.createdAt - 120;
  const checks = {};

  await moveTo(page, '#import-file');
  await page.locator('#import-file').setInputFiles(path.join(INPUT_DIR, 'clients.csv'));
  await sleep(300);
  await clickAt(page, '#import-clients', { pause: 200 });
  await page.waitForFunction(() => document.querySelector('#import-result').textContent.includes('Принято: 101'));
  await sleep(500);
  checks.validImport = await page.locator('#import-result').innerText();
  mark('validImport');
  await moveTo(page, '#import-result');
  await sleep(750);
  mark('validShown');

  // Show the imported table and the single opt-out client at the bottom.
  const tableWrap = page.locator('#clients-table .table-wrap');
  await moveTo(page, tableWrap);
  await page.mouse.wheel(0, 5200);
  await sleep(700);
  await moveTo(page, page.locator('#clients-table tbody tr', { hasText: 'C101' }));
  await sleep(750);
  checks.c101 = await page.locator('#clients-table tbody tr', { hasText: 'C101' }).innerText();
  mark('c101Shown');
  await moveTo(page, tableWrap);
  await page.mouse.wheel(0, -5200);
  await sleep(650);
  mark('tableBackTop');

  await moveTo(page, '#import-file');
  await page.locator('#import-file').setInputFiles(path.join(INPUT_DIR, 'bad_email.csv'));
  await sleep(300);
  await clickAt(page, '#import-clients', { pause: 200 });
  await page.waitForFunction(() => document.querySelector('#import-result').textContent.includes('Ошибок: 1'));
  await sleep(500);
  checks.badImport = await page.locator('#import-result').innerText();
  mark('badImport');
  await moveTo(page, '#import-result');
  await sleep(750);
  mark('badShown');

  const row = () => page.locator('#clients-table tbody tr', { hasText: 'C001' });
  await moveTo(page, row().locator('td button'));
  await sleep(200);
  await clickAt(page, row().locator('td button'), { pause: 180 });
  await page.waitForFunction(() => [...document.querySelectorAll('#clients-table tbody tr')].some(tr => tr.textContent.includes('C001') && tr.children[3]?.textContent.trim() === 'Нет'));
  await sleep(450);
  checks.consentOff = await row().locator('td').nth(3).innerText();
  mark('consentOff');
  await moveTo(page, row().locator('td').nth(3));
  await sleep(500);
  await clickAt(page, row().locator('td button'), { pause: 180 });
  await page.waitForFunction(() => [...document.querySelectorAll('#clients-table tbody tr')].some(tr => tr.textContent.includes('C001') && tr.children[3]?.textContent.trim() === 'Да'));
  await sleep(550);
  checks.consentOn = await row().locator('td').nth(3).innerText();
  mark('consentOn');
  await moveTo(page, row().locator('td').nth(3));
  await sleep(600);

  const stateB = await getState();
  checks.state = {
    clients: stateB.clients.length,
    consents: stateB.clients.filter(client => client.consent_flag).length
  };
  assert(checks.validImport.includes('Принято: 101') && checks.validImport.includes('Ошибок: 0'), 'Валидный импорт: неожиданный протокол');
  assert(checks.badImport.includes('Принято: 0') && checks.badImport.includes('Ошибок: 1') && checks.badImport.includes('Неверный e-mail'), 'Ошибка строки не показана');
  assert(checks.consentOff === 'Нет' && checks.consentOn === 'Да', 'Переключатель согласия не сработал');
  assert(checks.c101.includes('C101') && checks.c101.includes('Нет'), 'Клиент C101 без согласия не найден в таблице');
  assert(checks.state.clients === 101 && checks.state.consents === 100, 'Итоговое состояние клиентов/согласий неверно');

  const finished = await finishScene(ctx, trimStartRelMs, TARGET.b, checks);
  report.scenes.b = finished.result;
  report.state.afterB = checks.state;
}

// Scene C — draft campaign, confirmation with 100 recipients, run 99/1/0, journal, KPI, CSV.
{
  const ctx = await openScene('c');
  const { page, mark } = ctx;
  const tabReadyAt = await clickTab(page, 'campaigns');
  const trimStartRelMs = tabReadyAt - ctx.createdAt - 120;
  const checks = {};

  await moveTo(page, '#campaign-segment-hint');
  await sleep(500);
  mark('hintShown');
  checks.defaults = {
    template: await page.locator('#campaign-template option:checked').innerText(),
    segment: await page.locator('#campaign-segment').inputValue(),
    hint: await page.locator('#campaign-segment-hint').innerText()
  };

  await clickAt(page, '#create-campaign', { pause: 220 });
  await page.waitForFunction(() => document.querySelectorAll('#campaigns-table tbody tr').length === 1);
  await sleep(600);
  mark('draftCreated');
  checks.draftRow = await page.locator('#campaigns-table tbody tr').first().innerText();
  await moveTo(page, page.locator('#campaigns-table tbody tr').first().locator('td').nth(2));
  await sleep(450);
  mark('draftShown');

  await clickAt(page, page.locator('#campaigns-table tbody tr').first().locator('td button'), { pause: 220 });
  await page.waitForSelector('#run-dialog[open]');
  await sleep(400);
  mark('dialogShown');
  checks.dialog = {
    lead: await page.locator('#run-dialog-lead').innerText(),
    note: await page.locator('#run-dialog-note').innerText(),
    summary: await page.locator('#run-recipients-summary').innerText(),
    recipients: await page.locator('.recipient-row').count(),
    confirmEnabled: await page.locator('#run-confirm').isEnabled()
  };
  await moveTo(page, '#run-recipients-list');
  await page.mouse.wheel(0, 2200);
  await sleep(550);
  mark('recipientsScrolled');
  checks.recipientsScrollTop = await page.locator('#run-recipients-list').evaluate(element => element.scrollTop);
  checks.c100 = await page.locator('.recipient-row', { hasText: 'C100' }).innerText();
  await moveTo(page, page.locator('.recipient-row', { hasText: 'C100' }));
  await sleep(500);
  mark('c100Shown');
  await moveTo(page, '#run-confirm');
  await sleep(300);
  await clickAt(page, '#run-confirm', { pause: 200 });
  await page.waitForFunction(() => !document.querySelector('#run-dialog').open, null, { timeout: 15000 });
  await sleep(500);
  mark('runDone');
  checks.finishedRow = await page.locator('#campaigns-table tbody tr').first().innerText();
  checks.runToast = await page.locator('#toast').innerText();
  await moveTo(page, page.locator('#campaigns-table tbody tr').first().locator('td').nth(2));
  await sleep(400);
  mark('finishedShown');

  await clickTab(page, 'journal');
  await sleep(150);
  mark('journalShown');
  checks.journalCounts = [
    await page.locator('#log-count-all').innerText(),
    await page.locator('#log-count-sent').innerText(),
    await page.locator('#log-count-failed').innerText()
  ];
  await moveTo(page, '[data-log-filter=failed]');
  await sleep(250);
  await clickAt(page, '[data-log-filter=failed]', { pause: 220 });
  await sleep(400);
  mark('filterApplied');
  checks.failedRow = await page.locator('#logs-table tbody tr').first().innerText();
  await moveTo(page, page.locator('#logs-table tbody tr').first().locator('td').nth(4));
  await sleep(450);
  mark('failedShown');
  checks.logDownload = await downloadByClick(page, '#journal [data-download]');
  await sleep(650);
  mark('csvDone');

  await clickTab(page, 'analytics');
  await sleep(200);
  mark('analyticsShown');
  checks.metrics = await page.locator('#metrics').innerText();
  checks.chart = await page.locator('#chart').innerText();
  await moveTo(page, '#metrics');
  await sleep(600);
  await moveTo(page, '#chart');
  await sleep(550);
  await moveTo(page, '#template-metrics');
  await sleep(350);
  mark('templatesShown');
  checks.kpiDownload = await downloadByClick(page, '#analytics [data-download="kpi.csv"]');
  await sleep(300);
  mark('kpiDone');
  checks.templates = await page.locator('#template-metrics').innerText();
  await sleep(250);
  mark('lastAction');

  const stateC = await getState();
  const campaign = stateC.campaigns[0];
  checks.state = {
    campaigns: stateC.campaigns.length,
    logs: stateC.delivery_log.length,
    status: campaign.status,
    sent: campaign.sent,
    failed: campaign.failed,
    queued: campaign.queued,
    rate: campaign.success_rate
  };
  assert(checks.defaults.template === TEMPLATE_NAME && checks.defaults.segment === 'demo', 'Форма кампании выбрана неверно');
  assert(checks.defaults.hint.includes('100 с согласием') && checks.defaults.hint.includes('1 без согласия'), 'Подсказка по сегменту неверна');
  assert(checks.draftRow.includes('draft') && checks.draftRow.includes('0 / 0 / 0') && checks.draftRow.includes('Нет данных'), 'Черновик кампании показан неверно');
  assert(checks.dialog.recipients === 100 && checks.dialog.summary.includes('100') && checks.dialog.note.includes('C100') && checks.dialog.confirmEnabled, 'Диалог запуска неверен');
  assert(checks.recipientsScrollTop > 0 && checks.c100.includes('C100') && checks.c100.includes('учебный отказ'), 'Список адресатов не прокручен к C100');
  assert(checks.finishedRow.includes('finished') && checks.finishedRow.includes('99 / 1 / 0') && checks.finishedRow.includes('99.0%'), 'Итог кампании в таблице неверен');
  assert(checks.runToast.includes('99 sent, 1 failed, 0 queued'), 'Итоговый toast неверен');
  assert(checks.journalCounts.join(',') === '100,99,1', 'Счётчики журнала неверны');
  assert(checks.failedRow.includes('C100') && checks.failedRow.includes('Учебный отказ C100'), 'Строка ошибки C100 не показана');
  assert(checks.logDownload.name === 'delivery-log.csv' && checks.logDownload.bytes > 0, 'CSV журнала не скачан');
  assert(checks.kpiDownload.name === 'kpi.csv' && checks.kpiDownload.bytes > 0, 'CSV KPI не скачан');
  assert(checks.state.campaigns === 1 && checks.state.logs === 100 && checks.state.status === 'finished' && checks.state.sent === 99 && checks.state.failed === 1 && checks.state.queued === 0 && checks.state.rate === 0.99, 'Состояние кампании не совпадает с эталоном 99/1/0');

  const finished = await finishScene(ctx, trimStartRelMs, TARGET.c, checks);
  report.scenes.c = finished.result;
  report.state.afterC = checks.state;
}

// Scene E — closing KPI view (5 s). It goes after the future 1C clip in the final video.
{
  const ctx = await openScene('e');
  const { page, mark } = ctx;
  const tabReadyAt = await clickTab(page, 'analytics');
  const trimStartRelMs = tabReadyAt - ctx.createdAt - 120;
  const checks = {};
  await moveTo(page, '#metrics');
  await sleep(600);
  await moveTo(page, '#chart');
  await sleep(550);
  await moveTo(page, '#analytics [data-download="kpi.csv"]');
  await sleep(450);
  await moveTo(page, '#analytics [data-download="templates.csv"]');
  await sleep(550);
  mark('lastAction');
  checks.metrics = await page.locator('#metrics').innerText();
  checks.chart = await page.locator('#chart').innerText();
  const stateE = await getState();
  checks.state = {
    campaigns: stateE.campaigns.length,
    logs: stateE.delivery_log.length,
    status: stateE.campaigns[0]?.status,
    sent: stateE.campaigns[0]?.sent,
    failed: stateE.campaigns[0]?.failed,
    queued: stateE.campaigns[0]?.queued
  };
  assert(checks.state.campaigns === 1 && checks.state.logs === 100 && checks.state.status === 'finished' && checks.state.sent === 99 && checks.state.failed === 1 && checks.state.queued === 0, 'Состояние перед финальным экраном не совпадает с эталоном');
  const finished = await finishScene(ctx, trimStartRelMs, TARGET.e, checks);
  report.scenes.e = finished.result;
  report.state.afterE = checks.state;
}

// Concatenate the four H.264 segments. Cut is clean: A+B+C ends at 65 s, E is the last 5 s.
const listPath = path.join(SEG_DIR, 'concat.txt');
fs.writeFileSync(listPath, SEGMENT_NAMES.map(name => `file '${path.join(SEG_DIR, `${name}.mp4`).replace(/\\/g, '/')}'`).join('\n') + '\n');
runFfmpeg(['-y', '-hide_banner', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', listPath, '-c', 'copy', '-movflags', '+faststart', OUT_VIDEO]);
const outputInfo = mediaInfo(OUT_VIDEO);
assert(outputInfo.duration && Math.abs(outputInfo.duration - 70) <= 0.3, `Итоговое frontend-видео: длительность ${outputInfo.duration}, ожидалось 70 с`);
assert(outputInfo.codec === 'h264' && outputInfo.width === 1920 && outputInfo.height === 1080 && outputInfo.fps === 30, 'Итоговое frontend-видео не H.264 1920x1080/30fps');
assert(!outputInfo.hasAudio, 'В frontend-видео не должно быть звука');

const finalState = await getState();
report.outcome = {
  frontendVideo: {
    path: path.relative(REPO_ROOT, OUT_VIDEO).replace(/\\/g, '/'),
    durationSec: Number(outputInfo.duration.toFixed(3)),
    codec: outputInfo.codec,
    width: outputInfo.width,
    height: outputInfo.height,
    fps: outputInfo.fps,
    hasAudio: outputInfo.hasAudio
  },
  targetFrontendDurationSec: 70,
  finalPlan: 'A(0–30) + B(30–45) + C(45–65) + [1C clip P1 20 c] + E(65–70 → 85–90); demo.mp4 = 90 c.',
  state: {
    campaigns: finalState.campaigns.length,
    deliveryLog: finalState.delivery_log.length,
    templates: finalState.templates.length,
    readyTemplates: finalState.templates.filter(template => template.ready_at).map(template => template.name),
    campaign: finalState.campaigns[0] ? {
      status: finalState.campaigns[0].status,
      sent: finalState.campaigns[0].sent,
      failed: finalState.campaigns[0].failed,
      queued: finalState.campaigns[0].queued,
      rate: finalState.campaigns[0].success_rate
    } : null
  }
};
fs.writeFileSync(OUT_REPORT, JSON.stringify(report, null, 2));
console.log(JSON.stringify({
  frontendVideo: report.outcome.frontendVideo,
  scenes: Object.fromEntries(Object.entries(report.scenes).map(([name, scene]) => [name, { raw: scene.rawDurationSec, trim: scene.trimStartSec, out: scene.output.duration }])),
  report: path.relative(REPO_ROOT, OUT_REPORT).replace(/\\/g, '/'),
  blocker: report.blockers['1c-clip']
}, null, 2));
// Re-fit the recorded real scenes to the exact 30+15+20+5 s timeline
// (the recording itself is kept intact in .recording/raw).
const build = spawnSync(process.execPath, [path.join(__dirname, 'build-video.mjs')], { stdio: 'inherit' });
if (build.status !== 0) throw new Error('build-video.mjs завершился с ошибкой');
await api.dispose();
await browser.close();
}

main().catch(async error => {
  console.error(error);
  try { await api.dispose(); } catch (disposeError) { /* ignore */ }
  try { await browser.close(); } catch (closeError) { /* ignore */ }
  process.exit(1);
});
