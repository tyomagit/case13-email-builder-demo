'use strict';

/*
 * Case 13 local prototype UI.
 * No framework, no build step, no external requests. All state comes from the
 * existing P2 HTTP API; this file never writes HTML directly into the page.
 */

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

// GitHub Pages demo: the site is served from a project sub-path
// (https://<user>.github.io/<repo>/), so resolve bundled assets relative to
// app.js instead of the domain root. The original app.py UI is unchanged.
const SITE_BASE = (() => {
  try {
    const script = [...document.scripts].find(item => /(^|\/)app\.js(\?|$)/.test(item.src || ''));
    if (script) return new URL('./', script.src).href;
  } catch (error) { /* fall back to the page URL */ }
  return new URL('./', location.href).href;
})();

const BLOCK_NAMES = { heading: 'Заголовок', text: 'Текст', image: 'Изображение', button: 'Кнопка' };
const BLOCK_DEFAULTS = {
  heading: 'Заголовок письма',
  text: 'Напишите здесь ваш текст.',
  image: 'Иллюстрация письма',
  button: 'Узнать больше'
};
const PAGE_TITLES = {
  editor: 'Конструктор',
  clients: 'Клиенты',
  campaigns: 'Кампании',
  analytics: 'Аналитика',
  journal: 'Журнал'
};
const ROLE_TITLES = { marketer: 'Маркетолог', analyst: 'Аналитик', admin: 'Администратор' };

let actor = null;
let data = null;
let blocks = [];
let currentTemplate = null;
let currentTab = 'editor';
let busy = false;
let logFilter = 'all';
let previewTimer = null;
let runInFlight = false;
let runCampaignId = null;
let campaignTemplateTouched = false;
let campaignSegmentTouched = false;

class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function isReadOnly() {
  return actor?.role === 'analyst';
}

function currentTemplateRecord() {
  return data?.templates.find(template => template.tpl_id === currentTemplate) || null;
}

function templateName(tplId) {
  return data?.templates.find(template => template.tpl_id === tplId)?.name || tplId?.slice(0, 8) || '—';
}

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function text(tag, value, className = '') {
  const element = document.createElement(tag);
  element.textContent = value;
  if (className) element.className = className;
  return element;
}

function option(value, label) {
  const element = text('option', label);
  element.value = value;
  return element;
}

function blocksLabel(count) {
  const lastTwo = count % 100;
  const last = count % 10;
  if (last === 1 && lastTwo !== 11) return `${count} блок`;
  if (last >= 2 && last <= 4 && !(lastTwo >= 12 && lastTwo <= 14)) return `${count} блока`;
  return `${count} блоков`;
}

function formatRate(rate) {
  return rate === null || rate === undefined ? 'Нет данных' : `${(100 * rate).toFixed(1)}%`;
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('ru-RU');
}

function badge(status) {
  return text('span', status, `badge ${status}`);
}

function toast(message, error = false) {
  const element = $('#toast');
  if (!element) return;
  element.textContent = message;
  element.className = error ? 'error' : '';
  element.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { element.hidden = true; }, error ? 6500 : 4500);
}

async function api(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: body ? 'POST' : 'GET',
      headers: body ? { 'Content-Type': 'application/json', 'X-CSRF-Token': actor?.csrf || '' } : {},
      body: body ? JSON.stringify(body) : undefined
    });
  } catch (error) {
    throw new ApiError('Нет связи с локальным сервером. Проверьте, что app.py запущен, и повторите действие.', 0);
  }

  const type = response.headers.get('content-type') || '';
  let payload = null;
  try {
    payload = type.includes('application/json') ? await response.json() : { error: (await response.text()).trim() || null };
  } catch (error) {
    payload = null;
  }

  if (!response.ok) {
    const message = payload?.error || `Ошибка запроса (HTTP ${response.status})`;
    if (response.status === 401 && path !== '/api/login' && path !== '/api/me') {
      showLogin('Сессия истекла. Войдите снова.');
    }
    throw new ApiError(message, response.status);
  }
  return payload;
}

async function action(callback) {
  if (busy) return;
  busy = true;
  try {
    await callback();
  } catch (error) {
    toast(error?.message || 'Не удалось выполнить действие', true);
  } finally {
    busy = false;
  }
}

async function downloadFile(url, filename) {
  let response;
  try {
    response = await fetch(url, { method: 'GET' });
  } catch (error) {
    throw new ApiError('Нет связи с локальным сервером. Файл не скачан.', 0);
  }
  if (!response.ok) {
    let message = `Не удалось скачать файл (HTTP ${response.status})`;
    try {
      const payload = await response.json();
      if (payload?.error) message = payload.error;
    } catch (error) { /* non-JSON error body */ }
    if (response.status === 401) showLogin('Сессия истекла. Войдите снова.');
    throw new ApiError(message, response.status);
  }
  const blob = await response.blob();
  const href = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = href;
  link.download = filename;
  link.rel = 'noopener';
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(href), 2000);
}

function showLogin(message = '') {
  actor = null;
  data = null;
  blocks = [];
  currentTemplate = null;
  currentTab = 'editor';
  logFilter = 'all';
  campaignTemplateTouched = false;
  campaignSegmentTouched = false;
  runInFlight = false;
  runCampaignId = null;
  const dialog = $('#run-dialog');
  if (dialog?.open) dialog.close();
  $('#workspace').hidden = true;
  $('#workspace').classList.remove('readonly');
  $('#login-screen').hidden = false;
  $('#login-error').textContent = message;
  const toastElement = $('#toast');
  if (toastElement) toastElement.hidden = true;
  const picker = $('#template-picker');
  if (picker) picker.replaceChildren();
}

/* ---------------------------------------------------------------------------
 * Preview. The 600 px container, colours and block paddings mirror
 * app.render_html(); the difference is intentional only where it protects the
 * demo: links are not clickable inside the sandboxed preview.
 * ------------------------------------------------------------------------ */

function safeHttpUrl(value) {
  try {
    const parsed = new URL(String(value || ''));
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') return parsed.href;
  } catch (error) { /* invalid URL */ }
  return '';
}

function buildPreviewHtml() {
  const doc = document.implementation.createHTMLDocument('Письмо');
  doc.documentElement.lang = 'ru';
  doc.body.style.cssText = 'font-family:Arial;background:#f3f5f7;margin:8px';
  const main = doc.createElement('main');
  main.style.cssText = 'max-width:600px;margin:auto;background:white;padding:20px 0';
  const appendContent = (element, content) => {
    String(content || '').split('\n').forEach((line, index) => {
      if (index) element.append(doc.createElement('br'));
      element.append(doc.createTextNode(line));
    });
  };

  blocks.forEach(block => {
    const color = /^#[0-9a-f]{6}$/i.test(block.color || '') ? block.color : '#18364b';
    const align = ['left', 'center', 'right'].includes(block.align) ? block.align : 'left';
    const size = Number.isInteger(block.size) && block.size >= 12 && block.size <= 48 ? block.size : 18;
    const wrapper = doc.createElement('div');
    wrapper.style.cssText = `color:${color};text-align:${align};font-size:${size}px;padding:12px 24px`;

    if (block.type === 'image') {
      const image = doc.createElement('img');
      image.alt = block.content || '';
      image.referrerPolicy = 'no-referrer';
      image.style.maxWidth = '100%';
      const src = safeHttpUrl(block.url);
      if (src) image.src = src;
      wrapper.append(image);
    } else if (block.type === 'button') {
      const link = doc.createElement('a');
      link.href = safeHttpUrl(block.url) || '#';
      appendContent(link, block.content);
      link.style.cssText = 'background:#187b69;color:white;padding:12px 24px;text-decoration:none;border-radius:6px';
      wrapper.append(link);
    } else {
      const element = doc.createElement(block.type === 'heading' ? 'h2' : 'p');
      appendContent(element, block.content);
      element.style.cssText = 'margin:0';
      wrapper.append(element);
    }
    main.append(wrapper);
  });

  doc.body.append(main);
  return `<!doctype html>${doc.documentElement.outerHTML}`;
}

function sizePreview() {
  const frame = $('#preview');
  if (!frame) return;
  let contentHeight = 520;
  try {
    const doc = frame.contentDocument;
    if (doc?.documentElement) contentHeight = Math.ceil(doc.documentElement.scrollHeight);
  } catch (error) { /* iframe not accessible: keep the default height */ }
  const maxHeight = Math.min(700, Math.max(340, window.innerHeight - 200));
  frame.style.height = `${Math.min(Math.max(contentHeight, 340), maxHeight)}px`;
}

function renderPreviewNow() {
  const frame = $('#preview');
  if (!frame) return;
  frame.srcdoc = buildPreviewHtml();
  setTimeout(sizePreview, 120);
}

function preview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(renderPreviewNow, 50);
}

function onPreviewLoad() {
  const frame = $('#preview');
  if (!frame) return;
  sizePreview();
  try {
    const doc = frame.contentDocument;
    if (!doc) return;
    doc.addEventListener('click', event => {
      const link = event.target?.closest?.('a');
      if (link) {
        event.preventDefault();
        toast('Переход по ссылке отключён в предпросмотре. Ссылка сохранится в письме.');
      }
    });
  } catch (error) { /* preview stays sandboxed even if the parent cannot inspect it */ }
}

/* ---------------------------------------------------------------------------
 * Editor
 * ------------------------------------------------------------------------ */

function syncEditorControls() {
  const readOnly = isReadOnly();
  const storedReady = Boolean(currentTemplateRecord()?.ready_at);
  $('#template-name').disabled = readOnly;
  $('#template-picker').disabled = false;

  const readyBox = $('#template-ready');
  readyBox.disabled = readOnly || storedReady;
  if (storedReady) readyBox.checked = true;

  const readyStatus = $('#ready-status');
  if (storedReady) {
    readyStatus.hidden = false;
    readyStatus.textContent = 'Готовность зафиксирована';
  } else if (readOnly) {
    readyStatus.hidden = false;
    readyStatus.textContent = 'Черновик';
  } else {
    readyStatus.hidden = true;
    readyStatus.textContent = '';
  }

  $$('#blocks input, #blocks textarea, #blocks select').forEach(control => { control.disabled = readOnly; });
  const full = blocks.length >= 100;
  $$('.block-buttons button').forEach(button => { button.disabled = readOnly || full; });
}

function moveBlock(index, offset) {
  const target = index + offset;
  if (target < 0 || target >= blocks.length) return;
  [blocks[index], blocks[target]] = [blocks[target], blocks[index]];
  renderEditor();
}

function removeBlock(index) {
  if (blocks.length <= 1) return;
  blocks.splice(index, 1);
  renderEditor();
}

function makeTextareaField(labelText, value, onInput) {
  const label = document.createElement('label');
  label.append(text('span', labelText));
  const input = document.createElement('textarea');
  input.value = value || '';
  input.rows = 2;
  input.maxLength = 10000;
  input.addEventListener('input', () => onInput(input.value));
  label.append(input);
  return label;
}

function makeColorField(block) {
  const label = document.createElement('label');
  const head = text('span', 'Цвет', 'label-row');
  const value = text('output', block.color || '#18364b', 'color-value');
  head.append(value);
  label.append(head);
  const input = document.createElement('input');
  input.type = 'color';
  input.value = block.color || '#18364b';
  input.addEventListener('input', () => {
    block.color = input.value;
    value.textContent = input.value;
    preview();
  });
  label.append(input);
  return label;
}

function makeSizeField(block) {
  const label = document.createElement('label');
  label.append(text('span', 'Размер, px'));
  const input = document.createElement('input');
  input.type = 'number';
  input.min = '12';
  input.max = '48';
  input.step = '1';
  input.value = String(block.size ?? 18);
  input.addEventListener('input', () => {
    const value = Number(input.value);
    if (Number.isInteger(value) && value >= 12 && value <= 48) {
      block.size = value;
      preview();
    }
  });
  input.addEventListener('change', () => {
    const value = Number(input.value);
    if (!(Number.isInteger(value) && value >= 12 && value <= 48)) {
      input.value = String(block.size ?? 18);
      toast('Размер текста: от 12 до 48 px', true);
    }
  });
  label.append(input);
  return label;
}

function makeAlignField(block) {
  const label = document.createElement('label');
  label.append(text('span', 'Выравнивание'));
  const select = document.createElement('select');
  [['left', 'Слева'], ['center', 'Центр'], ['right', 'Справа']].forEach(([value, title]) => select.append(option(value, title)));
  select.value = ['left', 'center', 'right'].includes(block.align) ? block.align : 'left';
  select.addEventListener('change', () => {
    block.align = select.value;
    preview();
  });
  label.append(select);
  return label;
}

function renderEditor() {
  const root = $('#blocks');
  const readOnly = isReadOnly();
  root.replaceChildren();

  blocks.forEach((block, index) => {
    const card = document.createElement('div');
    card.className = 'block-editor';

    const top = document.createElement('div');
    top.className = 'block-top';
    top.append(text('span', `${index + 1}. ${BLOCK_NAMES[block.type] || block.type}`));

    if (!readOnly) {
      const controls = document.createElement('div');
      controls.className = 'block-actions';
      const actions = [
        { symbol: '↑', label: `Переместить блок ${index + 1} вверх`, disabled: index === 0, run: () => moveBlock(index, -1) },
        { symbol: '↓', label: `Переместить блок ${index + 1} вниз`, disabled: index === blocks.length - 1, run: () => moveBlock(index, 1) },
        { symbol: '×', label: `Удалить блок ${index + 1}`, disabled: blocks.length <= 1, run: () => removeBlock(index) }
      ];
      actions.forEach(({ symbol, label, disabled, run }) => {
        const button = text('button', symbol);
        button.type = 'button';
        button.disabled = disabled;
        button.setAttribute('aria-label', label);
        button.title = label;
        button.addEventListener('click', run);
        controls.append(button);
      });
      top.append(controls);
    }
    card.append(top);

    const contentLabel = {
      heading: 'Текст заголовка',
      text: 'Текст блока',
      image: 'Описание изображения (alt)',
      button: 'Текст кнопки'
    }[block.type] || 'Содержание';
    card.append(makeTextareaField(contentLabel, block.content, value => {
      block.content = value;
      preview();
    }));

    if (block.type === 'image' || block.type === 'button') {
      const urlLabel = document.createElement('label');
      urlLabel.append(text('span', block.type === 'image' ? 'Ссылка на изображение' : 'Ссылка кнопки'));
      const urlInput = document.createElement('input');
      urlInput.type = 'url';
      urlInput.value = block.url || '';
      urlInput.maxLength = 2000;
      urlInput.placeholder = 'https://…';
      urlInput.addEventListener('input', () => {
        block.url = urlInput.value;
        preview();
      });
      urlLabel.append(urlInput);
      card.append(urlLabel);

      if (block.type === 'image') {
        const row = document.createElement('div');
        row.className = 'local-image-row';
        row.append(text('span', 'Локальный файл: illustration.svg · для офлайн-демо', 'field-hint'));
        if (!readOnly) {
          const localButton = text('button', 'Подставить локальную', 'local-image');
          localButton.type = 'button';
          localButton.addEventListener('click', () => {
            block.url = SITE_BASE + 'illustration.svg';
            urlInput.value = block.url;
            preview();
          });
          row.append(localButton);
        }
        card.append(row);
      }
    }

    const style = document.createElement('div');
    style.className = 'block-style';
    if (block.type !== 'image' && block.type !== 'button') style.append(makeColorField(block));
    if (block.type !== 'image') style.append(makeSizeField(block));
    style.append(makeAlignField(block));
    if (style.childElementCount) card.append(style);

    root.append(card);
  });

  if (!blocks.length) {
    root.append(text('p', 'В письме пока нет блоков. Добавьте заголовок, текст, изображение или кнопку.', 'empty'));
  }
  $('#block-count').textContent = blocksLabel(blocks.length);
  preview();
  syncEditorControls();
}

function selectTemplate(id) {
  const template = data?.templates.find(item => item.tpl_id === id) || null;
  currentTemplate = template?.tpl_id || null;
  blocks = template ? clone(template.blocks || []) : [];
  $('#template-name').value = template?.name || 'Новое письмо';
  $('#template-ready').checked = Boolean(template?.ready_at);
  $('#template-picker').value = currentTemplate || '';
  renderEditor();
}

async function newTemplate() {
  try {
    const result = await api('/api/templates', {
      name: 'Новое письмо',
      blocks: [{ type: 'heading', content: 'Заголовок письма', size: 28 }]
    });
    currentTemplate = result.tpl_id;
    await refresh();
    selectTemplate(currentTemplate);
    toast('Черновик создан. Время подготовки отсчитывается с этого момента.');
  } catch (error) {
    $('#template-picker').value = currentTemplate || '';
    throw error;
  }
}

/* ---------------------------------------------------------------------------
 * Data tables and dashboard
 * ------------------------------------------------------------------------ */

function table(target, headers, rows, emptyMessage = 'Пока нет записей') {
  const root = $(target);
  if (!root) return;
  const wrap = document.createElement('div');
  wrap.className = 'table-wrap';
  const tableElement = document.createElement('table');
  const thead = document.createElement('thead');
  const headRow = document.createElement('tr');
  headers.forEach(header => headRow.append(text('th', header)));
  thead.append(headRow);
  tableElement.append(thead);
  const tbody = document.createElement('tbody');
  rows.forEach(row => {
    const tr = document.createElement('tr');
    row.forEach(value => {
      const td = document.createElement('td');
      if (value instanceof Node) td.append(value);
      else td.textContent = value ?? '—';
      tr.append(td);
    });
    tbody.append(tr);
  });
  tableElement.append(tbody);
  wrap.append(tableElement);
  if (!rows.length) wrap.append(text('div', emptyMessage, 'empty'));
  root.replaceChildren(wrap);
}

function rebuildTemplatePicker() {
  const picker = $('#template-picker');
  const choices = [];
  if (!isReadOnly()) choices.push(option('', 'Новый шаблон'));
  (data?.templates || []).forEach(template => choices.push(option(template.tpl_id, template.name)));
  picker.replaceChildren(...choices);
  if (currentTemplate && data?.templates.some(template => template.tpl_id === currentTemplate)) {
    picker.value = currentTemplate;
  } else if (isReadOnly() && data?.templates[0]) {
    picker.value = data.templates[0].tpl_id;
  } else {
    picker.value = '';
  }
}

function rebuildCampaignSelects(previousTemplate, previousSegment) {
  const templateSelect = $('#campaign-template');
  const segmentSelect = $('#campaign-segment');
  const templates = [...(data?.templates || [])].sort((a, b) => Number(Boolean(b.ready_at)) - Number(Boolean(a.ready_at)));
  templateSelect.replaceChildren(...templates.map(template => option(
    template.tpl_id,
    `${template.name}${template.ready_at ? '' : ' · черновик'}`
  )));

  const segments = [...new Set((data?.clients || []).map(client => client.segment))].sort((a, b) => a.localeCompare(b, 'ru'));
  segmentSelect.replaceChildren(...segments.map(segment => option(segment, segment)));

  let templateId = '';
  if (campaignTemplateTouched && templates.some(template => template.tpl_id === previousTemplate)) {
    templateId = previousTemplate;
  } else if (templates.some(template => template.ready_at)) {
    templateId = templates.find(template => template.ready_at).tpl_id;
  } else {
    templateId = templates[0]?.tpl_id || '';
  }
  templateSelect.value = templateId;

  let segment = '';
  if (campaignSegmentTouched && segments.includes(previousSegment)) segment = previousSegment;
  else segment = segments[0] || '';
  segmentSelect.value = segment;

  const createButton = $('#create-campaign');
  if (createButton) createButton.disabled = !templateId || !segment;
}

function updateSegmentHint() {
  const hint = $('#campaign-segment-hint');
  if (!hint) return;
  const segment = $('#campaign-segment').value;
  const templateId = $('#campaign-template').value;
  const template = data?.templates.find(item => item.tpl_id === templateId);
  const segmentClients = (data?.clients || []).filter(client => client.segment === segment);
  const eligible = segmentClients.filter(client => client.consent_flag === 1);
  const withoutConsent = segmentClients.length - eligible.length;
  const parts = [];
  if (!segment) parts.push('Нет доступного сегмента.');
  else if (!segmentClients.length) parts.push('В выбранном сегменте нет клиентов.');
  else parts.push(`В сегменте «${segment}»: ${eligible.length} с согласием, ${withoutConsent} без согласия.`);
  if (template && !template.ready_at) parts.push('Шаблон ещё не отмечен как готовый.');
  hint.textContent = parts.join(' ');

  const createButton = $('#create-campaign');
  if (createButton) createButton.disabled = !templateId || !segment;
}

function rebuildClientsTable() {
  const readOnly = isReadOnly();
  const headers = ['ID', 'E-mail', 'Сегмент', 'Согласие'];
  if (!readOnly) headers.push('Действие');

  const rows = (data?.clients || []).map(client => {
    const row = [client.client_id, client.email, client.segment, client.consent_flag ? 'Да' : 'Нет'];
    if (!readOnly) {
      const button = text('button', client.consent_flag ? 'Отозвать' : 'Разрешить');
      button.type = 'button';
      button.addEventListener('click', () => action(async () => {
        button.disabled = true;
        try {
          await api('/api/consent', { client_id: client.client_id, consent_flag: !client.consent_flag });
          await refresh();
          toast(`Согласие ${client.client_id}: ${client.consent_flag ? 'отозвано' : 'разрешено'}.`);
        } finally {
          if (button.isConnected) button.disabled = false;
        }
      }));
      row.push(button);
    }
    return row;
  });
  table('#clients-table', headers, rows, 'Клиенты ещё не импортированы');
}

function rebuildCampaignsTable() {
  const readOnly = isReadOnly();
  const headers = ['Кампания', 'Шаблон / сегмент', 'Статус', 'Sent / failed / queued', 'Доля успеха'];
  if (!readOnly) headers.push('Действие');

  const rows = (data?.campaigns || []).map(campaign => {
    const row = [
      campaign.camp_id.slice(0, 8),
      `${templateName(campaign.tpl_id)} / ${campaign.segment}`,
      badge(campaign.status),
      `${campaign.sent} / ${campaign.failed} / ${campaign.queued}`,
      formatRate(campaign.success_rate)
    ];
    if (!readOnly) {
      let actionCell;
      if (campaign.status === 'draft') {
        const button = text('button', 'Запустить мок');
        button.type = 'button';
        button.setAttribute('aria-label', `Запустить кампанию ${campaign.camp_id.slice(0, 8)}`);
        button.addEventListener('click', () => openRunDialog(campaign.camp_id));
        actionCell = button;
      } else if (campaign.status === 'finished') {
        actionCell = text('span', 'Запуск выполнен', 'muted');
      } else if (campaign.status === 'processing') {
        actionCell = text('span', 'Идёт обработка…', 'muted');
      } else {
        actionCell = text('span', 'Недоступно', 'muted');
      }
      row.push(actionCell);
    }
    return row;
  });
  table('#campaigns-table', headers, rows, 'Кампаний пока нет');
}

function renderLogs() {
  const logs = data?.delivery_log || [];
  const counts = { all: logs.length, sent: 0, failed: 0 };
  logs.forEach(log => {
    if (log.status === 'sent' || log.status === 'failed') counts[log.status] += 1;
  });
  ['all', 'sent', 'failed'].forEach(key => {
    const counter = $(`#log-count-${key}`);
    if (counter) counter.textContent = String(counts[key]);
  });
  $$('#log-filters [data-log-filter]').forEach(button => {
    const active = button.dataset.logFilter === logFilter;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  });
  const filtered = logFilter === 'all' ? logs : logs.filter(log => log.status === logFilter);
  const emptyMessage = logs.length ? 'В этой выборке записей нет' : 'Пока нет записей';
  table('#logs-table', ['Кампания', 'Клиент', 'Статус', 'Время', 'Причина', 'Ключ'], filtered.map(log => [
    log.camp_id.slice(0, 8),
    log.client_id,
    badge(log.status),
    formatDate(log.ts),
    log.error,
    log.request_id
  ]), emptyMessage);
}

function rebuildAuditTable() {
  table('#audit-table', ['Пользователь', 'Действие', 'Объект', 'Время'], (data?.audit_log || []).slice().reverse().map(log => [
    log.login,
    log.action,
    log.entity_id.slice(0, 12),
    formatDate(log.ts)
  ]), 'Пока нет записей');
}

function rebuildAnalytics() {
  const campaigns = data?.campaigns || [];
  const sent = campaigns.reduce((total, campaign) => total + campaign.sent, 0);
  const failed = campaigns.reduce((total, campaign) => total + campaign.failed, 0);
  const metrics = [
    ['Кампании', campaigns.length],
    ['Успешные исходы', sent],
    ['Учебные отказы', failed],
    ['Доля успеха', sent + failed ? `${(100 * sent / (sent + failed)).toFixed(1)}%` : 'Нет данных']
  ];
  $('#metrics').replaceChildren(...metrics.map(([label, value]) => {
    const element = document.createElement('div');
    element.className = 'metric';
    element.append(text('small', label), text('strong', String(value)));
    return element;
  }));

  const chart = $('#chart');
  chart.replaceChildren();
  campaigns.filter(campaign => campaign.sent + campaign.failed).forEach(campaign => {
    const row = document.createElement('div');
    row.className = 'chart-row';
    const label = text('span', `${campaign.segment} · ${campaign.camp_id.slice(0, 8)}`);
    label.title = campaign.camp_id;
    const bar = document.createElement('div');
    bar.className = 'bar';
    ['sent', 'failed'].forEach(status => {
      const part = document.createElement('span');
      part.className = status;
      part.style.width = `${100 * campaign[status] / (campaign.sent + campaign.failed)}%`;
      bar.append(part);
    });
    row.append(label, bar, text('span', `${campaign.sent} / ${campaign.failed}`));
    chart.append(row);
  });
  if (!chart.childElementCount) chart.append(text('p', 'Запустите первую кампанию, чтобы увидеть исходы.', 'muted'));

  table('#template-metrics', ['Шаблон', 'Готовность', 'Время подготовки'], (data?.analytics_templates || []).map(template => [
    template.name,
    template.ready_at ? 'Готов' : 'В работе',
    template.minutes === null ? 'Ещё не измерено' : `${Math.max(0, template.minutes).toFixed(2)} мин`
  ]), 'Шаблонов пока нет');
}

async function refresh() {
  const previousCampaignTemplate = $('#campaign-template').value;
  const previousCampaignSegment = $('#campaign-segment').value;
  data = await api('/api/state');
  rebuildTemplatePicker();
  rebuildCampaignSelects(previousCampaignTemplate, previousCampaignSegment);
  rebuildClientsTable();
  rebuildCampaignsTable();
  renderLogs();
  rebuildAuditTable();
  rebuildAnalytics();
  updateSegmentHint();
  syncEditorControls();
}

/* ---------------------------------------------------------------------------
 * Campaign run confirmation and idempotent request key
 * ------------------------------------------------------------------------ */

function newRunRequestId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return `p3-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

function openRunDialog(campaignId) {
  if (isReadOnly()) return;
  const campaign = data?.campaigns.find(item => item.camp_id === campaignId);
  if (!campaign) {
    toast('Кампания не найдена. Обновите данные.', true);
    return;
  }
  if (campaign.status !== 'draft') {
    action(async () => {
      await refresh();
      toast('Кампания уже обработана — повторный запуск не выполнялся.');
    });
    return;
  }

  const template = data.templates.find(item => item.tpl_id === campaign.tpl_id);
  const eligible = data.clients
    .filter(client => client.segment === campaign.segment && client.consent_flag === 1)
    .sort((a, b) => (a.client_id < b.client_id ? -1 : a.client_id > b.client_id ? 1 : 0));

  runCampaignId = campaignId;
  $('#run-dialog-lead').textContent = eligible.length
    ? `Будет обработано адресатов: ${eligible.length}. Реальные письма не отправляются.`
    : 'В выбранном сегменте нет адресатов с согласием — запуск невозможен.';

  const meta = $('#run-dialog-meta');
  meta.replaceChildren();
  [
    ['Шаблон', template?.name || campaign.tpl_id],
    ['Сегмент', campaign.segment],
    ['Адресатов с согласием', String(eligible.length)],
    ['Кампания', campaign.camp_id.slice(0, 8)]
  ].forEach(([label, value]) => {
    const item = document.createElement('div');
    item.append(text('dt', label), text('dd', value));
    meta.append(item);
  });

  const hasFixtureFailure = eligible.some(client => client.client_id === 'C100');
  const notes = [];
  if (!eligible.length) notes.push('Запуск заблокирован: в сегменте нет клиентов с согласием. Измените согласие или выберите другой сегмент.');
  else if (hasFixtureFailure) notes.push('Учебная фикстура: C100 завершится отказом, остальные адресаты — sent. Реальные письма не отправляются.');
  else notes.push('Учебная имитация: все адресаты получат статус sent. Реальные письма не отправляются.');
  if (template && !template.ready_at) notes.push('Шаблон ещё не отмечен как готовый.');
  $('#run-dialog-note').textContent = notes.join(' ');

  $('#run-recipients-summary').textContent = `Адресаты с согласием: ${eligible.length}`;
  const list = $('#run-recipients-list');
  list.replaceChildren();
  if (eligible.length) {
    eligible.forEach(client => {
      const row = document.createElement('div');
      row.className = 'recipient-row';
      row.append(text('span', `${client.client_id} · ${client.email}`));
      if (client.client_id === 'C100') row.append(text('span', 'учебный отказ', 'fail-note'));
      list.append(row);
    });
  } else {
    list.append(text('span', 'Нет адресатов с согласием.', 'muted'));
  }

  const errorBox = $('#run-dialog-error');
  errorBox.hidden = true;
  errorBox.textContent = '';
  const confirm = $('#run-confirm');
  confirm.disabled = !eligible.length;
  confirm.textContent = 'Запустить имитацию';
  $('#run-cancel').disabled = false;
  $('#run-recipients').open = eligible.length > 0;

  const dialog = $('#run-dialog');
  if (dialog.open) dialog.close();
  dialog.showModal();
  $('#run-cancel').focus();
}

function closeRunDialog() {
  const dialog = $('#run-dialog');
  if (dialog?.open) dialog.close();
  runCampaignId = null;
}

async function submitRun(event) {
  event.preventDefault();
  if (runInFlight || !runCampaignId) return;
  const campaignId = runCampaignId;
  const dialog = $('#run-dialog');
  const current = data?.campaigns.find(item => item.camp_id === campaignId);
  if (!current || current.status !== 'draft') {
    dialog.close();
    await refresh().catch(() => {});
    toast('Кампания уже обработана — повторный запуск не выполнялся.');
    return;
  }

  const confirm = $('#run-confirm');
  const cancel = $('#run-cancel');
  const errorBox = $('#run-dialog-error');
  runInFlight = true;
  confirm.disabled = true;
  cancel.disabled = true;
  confirm.textContent = 'Запускаем…';
  dialog.setAttribute('aria-busy', 'true');
  errorBox.hidden = true;
  errorBox.textContent = '';

  const storageKey = `case13:run:${campaignId}`;
  let requestId = sessionStorage.getItem(storageKey);
  if (!requestId) {
    requestId = newRunRequestId();
    sessionStorage.setItem(storageKey, requestId);
  }

  try {
    const result = await api('/api/run', { camp_id: campaignId, request_id: requestId });
    sessionStorage.removeItem(storageKey);
    await refresh();
    dialog.close();
    const updated = data?.campaigns.find(item => item.camp_id === campaignId);
    if (updated && updated.status === 'finished') {
      toast(result.replayed
        ? 'Кампания уже была обработана — повторный запуск не выполнялся.'
        : `Кампания завершена: ${updated.sent} sent, ${updated.failed} failed, ${updated.queued} queued, доля успеха ${formatRate(updated.success_rate)}.`);
    } else {
      toast('Запуск обработан. Данные кампании обновлены.');
    }
  } catch (error) {
    let refreshed = true;
    try {
      await refresh();
    } catch (refreshError) {
      refreshed = false;
    }
    const updated = data?.campaigns.find(item => item.camp_id === campaignId);

    if (refreshed && updated && updated.status === 'finished') {
      sessionStorage.removeItem(storageKey);
      dialog.close();
      toast('Кампания уже завершена — повторный запуск не выполнялся. Данные обновлены.');
    } else if (error.status === 409 && updated && updated.status !== 'draft') {
      sessionStorage.removeItem(storageKey);
      dialog.close();
      toast(error.message || 'Кампания уже обработана — повторный запуск не выполнялся.');
    } else {
      if (error.status === 409) sessionStorage.removeItem(storageKey);
      const reason = String(error.message || 'Не удалось запустить кампанию').replace(/\.+$/, '');
      errorBox.hidden = false;
      errorBox.textContent = `${reason}. Повторное нажатие не создаст вторую кампанию: ${error.status === 0 ? 'ключ запроса сохранён для безопасного повтора.' : 'данные будут перепроверены.'}`;
    }
  } finally {
    runInFlight = false;
    dialog.removeAttribute('aria-busy');
    confirm.textContent = 'Запустить имитацию';
    if (dialog.open) {
      const latest = data?.campaigns.find(item => item.camp_id === campaignId);
      const latestEligible = latest
        ? data.clients.filter(client => client.segment === latest.segment && client.consent_flag === 1).length
        : 0;
      confirm.disabled = !latest || latest.status !== 'draft' || latestEligible === 0;
      cancel.disabled = false;
    }
    if (!dialog.open) runCampaignId = null;
  }
}

/* ---------------------------------------------------------------------------
 * Tabs, login and event wiring
 * ------------------------------------------------------------------------ */

function tab(id) {
  currentTab = id;
  $$('.page').forEach(page => { page.hidden = page.id !== id; });
  $$('[data-tab]').forEach(button => button.classList.toggle('active', button.dataset.tab === id));
  $('#breadcrumb').textContent = PAGE_TITLES[id] || '';
  window.scrollTo(0, 0);
  if (id === 'editor') setTimeout(sizePreview, 60);
}

async function enter() {
  const readOnly = isReadOnly();
  $('#identity').textContent = ROLE_TITLES[actor.role] || actor.role;
  $('#workspace').classList.toggle('readonly', readOnly);
  $('#mode-banner').textContent = readOnly
    ? 'Демо-режим: отправки имитируются. Роль «Аналитик»: только просмотр, изменение данных недоступно.'
    : 'Демо-режим: все отправки имитируются. Данные сохраняются в локальной базе.';
  $('#mode-banner').classList.toggle('readonly', readOnly);
  $('#editor-eyebrow').textContent = readOnly ? 'ТОЛЬКО ПРОСМОТР' : 'СНАЧАЛА — ХОРОШЕЕ ПИСЬМО';
  $('#editor-title').textContent = readOnly ? 'Просмотр шаблона' : 'Конструктор письма';
  $('#editor-sub').textContent = readOnly
    ? 'Режим аналитика: блоки и предпросмотр доступны без изменения.'
    : 'Добавьте блоки, настройте содержание и проверьте результат.';
  $('#login-error').textContent = '';
  $('#import-result').textContent = '';
  $('#import-result').className = 'import-result';
  logFilter = 'all';
  campaignTemplateTouched = false;
  campaignSegmentTouched = false;
  $('#login-screen').hidden = true;
  $('#workspace').hidden = false;

  await refresh();
  const preferred = data.templates.find(template => template.ready_at) || data.templates[0];
  selectTemplate(preferred?.tpl_id || null);
  tab(readOnly ? 'analytics' : 'editor');
  setTimeout(sizePreview, 100);
}

function bindEvents() {
  $('#login-form').addEventListener('submit', event => {
    event.preventDefault();
    action(async () => {
      $('#login-error').textContent = '';
      try {
        const me = await api('/api/login', { login: $('#login-role').value, password: $('#password').value });
        actor = me;
        await enter();
      } catch (error) {
        actor = null;
        $('#workspace').hidden = true;
        $('#login-screen').hidden = false;
        $('#login-error').textContent = error?.message || 'Не удалось войти';
      }
    });
  });

  $('#logout').addEventListener('click', () => action(async () => {
    await api('/api/logout', {});
    showLogin('');
  }));

  $('#brand-link').addEventListener('click', event => {
    event.preventDefault();
    tab('editor');
  });

  $$('[data-tab]').forEach(button => button.addEventListener('click', () => tab(button.dataset.tab)));

  $('#new-template').addEventListener('click', () => {
    if (!isReadOnly()) action(newTemplate);
  });

  $('#template-picker').addEventListener('change', event => {
    if (isReadOnly()) {
      event.target.value = currentTemplate || '';
      return;
    }
    const selected = event.target.value;
    if (selected) selectTemplate(selected);
    else action(newTemplate);
  });

  $('#save-template').addEventListener('click', () => {
    if (isReadOnly()) return;
    action(async () => {
      const name = $('#template-name').value.trim();
      if (!name) {
        toast('Введите название письма', true);
        $('#template-name').focus();
        return;
      }
      if (name.length > 150) {
        toast('Название: от 1 до 150 символов', true);
        $('#template-name').focus();
        return;
      }
      if (!blocks.length) {
        toast('Добавьте хотя бы один блок', true);
        return;
      }
      const button = $('#save-template');
      button.disabled = true;
      try {
        const payload = { name, blocks, ready: $('#template-ready').checked };
        if (currentTemplate) payload.tpl_id = currentTemplate;
        const result = await api('/api/templates', payload);
        currentTemplate = result.tpl_id;
        await refresh();
        selectTemplate(currentTemplate);
        toast('Шаблон сохранён');
      } finally {
        if (button.isConnected) button.disabled = false;
      }
    });
  });

  $$('[data-add]').forEach(button => button.addEventListener('click', () => {
    if (isReadOnly() || blocks.length >= 100) return;
    const type = button.dataset.add;
    const block = {
      type,
      content: BLOCK_DEFAULTS[type] || '',
      color: '#18364b',
      align: 'left',
      size: type === 'heading' ? 28 : 18
    };
    if (type === 'image') block.url = SITE_BASE + 'illustration.svg';
    if (type === 'button') block.url = SITE_BASE;
    blocks.push(block);
    renderEditor();
  }));

  $('#campaign-template').addEventListener('change', () => {
    campaignTemplateTouched = true;
    updateSegmentHint();
  });
  $('#campaign-segment').addEventListener('change', () => {
    campaignSegmentTouched = true;
    updateSegmentHint();
  });

  $('#create-campaign').addEventListener('click', () => {
    if (isReadOnly()) return;
    action(async () => {
      const templateId = $('#campaign-template').value;
      const segment = $('#campaign-segment').value;
      if (!templateId) {
        toast('Выберите шаблон', true);
        return;
      }
      if (!segment) {
        toast('Выберите сегмент', true);
        return;
      }
      const button = $('#create-campaign');
      button.disabled = true;
      try {
        await api('/api/campaigns', { tpl_id: templateId, segment });
        await refresh();
        toast('Кампания создана. Проверьте адресатов и запустите имитацию.');
      } finally {
        if (button.isConnected) button.disabled = !$('#campaign-template').value || !$('#campaign-segment').value;
      }
    });
  });

  $('#import-clients').addEventListener('click', () => {
    if (isReadOnly()) return;
    action(async () => {
      const file = $('#import-file').files[0];
      const resultElement = $('#import-result');
      if (!file) {
        resultElement.className = 'import-result error';
        resultElement.textContent = 'Файл не выбран. Выберите CSV или JSON и повторите импорт.';
        toast('Выберите файл CSV или JSON', true);
        return;
      }
      if (file.size > 900000) {
        resultElement.className = 'import-result error';
        resultElement.textContent = 'Файл больше 900 КБ. Уменьшите набор и повторите импорт.';
        toast('Выберите файл до 900 КБ', true);
        return;
      }
      resultElement.className = 'import-result loading';
      resultElement.textContent = 'Обработка файла…';
      try {
        let content;
        try {
          content = await file.text();
        } catch (error) {
          throw new ApiError('Не удалось прочитать выбранный файл.', 0);
        }
        const result = await api('/api/import', {
          format: file.name.toLowerCase().endsWith('.json') ? 'json' : 'csv',
          content
        });
        const lines = [`Принято: ${result.accepted}`, `Ошибок: ${result.errors.length}`];
        result.errors.forEach(error => lines.push(`Строка ${error.row}: ${error.error}`));
        resultElement.className = `import-result ${result.errors.length ? 'has-errors' : 'ok'}`;
        resultElement.textContent = lines.join('\n');
        await refresh();
        toast(result.errors.length
          ? `Импорт обработан: принято ${result.accepted}, ошибок ${result.errors.length}.`
          : `Импорт обработан: принято ${result.accepted}, ошибок нет.`);
      } catch (error) {
        resultElement.className = 'import-result error';
        resultElement.textContent = `Файл не обработан: ${error.message}`;
        throw error;
      }
    });
  });

  $$('#log-filters [data-log-filter]').forEach(button => button.addEventListener('click', () => {
    logFilter = button.dataset.logFilter;
    renderLogs();
  }));

  $$('[data-download]').forEach(link => link.addEventListener('click', event => {
    const filename = link.dataset.download;
    if (!filename) return;
    event.preventDefault();
    action(async () => {
      await downloadFile(link.getAttribute('href'), filename);
      toast(`Файл скачан: ${filename}`);
    });
  }));

  $('#run-form').addEventListener('submit', submitRun);
  $('#run-cancel').addEventListener('click', () => {
    if (!runInFlight) closeRunDialog();
  });
  $('#run-dialog').addEventListener('cancel', event => {
    if (runInFlight) {
      event.preventDefault();
      return;
    }
    runCampaignId = null;
  });
  $('#run-dialog').addEventListener('close', () => {
    if (!runInFlight) runCampaignId = null;
  });

  $('#preview').addEventListener('load', onPreviewLoad);
  window.addEventListener('resize', () => sizePreview());
}

async function init() {
  bindEvents();
  try {
    const me = await api('/api/me');
    actor = me;
    await enter();
  } catch (error) {
    actor = null;
    $('#workspace').hidden = true;
    $('#login-screen').hidden = false;
    if (error?.status !== 401) $('#login-error').textContent = error?.message || 'Не удалось открыть демо';
  }
}

init();
