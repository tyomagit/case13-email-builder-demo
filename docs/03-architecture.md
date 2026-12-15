> **Фактическое состояние 14.12.2026.** HEAD `698db36` + **P2 в рабочем дереве** (`app.py`/`tests/` — ветка `work/p2-backend`, коммит `9d78205`, реконструкция из P2.zip; `web/**` — P3 из `698db36`). **77 тестов OK**; контракт API/CSV v1.1 (`docs/integration/api-contract.md`); приёмка P4 — **API 65/65, браузер 16/16**; финальный SHA — в коммите lead. Локальный прототип: Python stdlib + JavaScript (без сборки) + SQLite. React 18 / FastAPI / PostgreSQL — **целевое предложение** (ADR-0001, ADR-0004), не реализованы. 1С — только аналитика: обработка P1 (EPF + исходники `work/p1-1c`/`37b085f`) и видео более раннего прогона; к сборке 1С **не подключена**, прямое чтение БД не выполнено, CSV — резервный путь. Фактические диаграммы — `docs/diagrams/` (SVG) и `docs/images/` (PNG); приёмка — `docs/defense/acceptance.md`. Текст ниже сохраняет целевое проектирование и дополнен фактическими разделами.

# Архитектура системы
## Заинтересованные стороны и представления
Маркетолог: скорость и понятность — сценарии и WEB. Аналитик: правильные KPI — веб-сводка и CSV (в целевом проекте — витрина и BI/1С). Администратор: доступы и повторяемость — DB, API и инструкция (в демо = маркетолог). Тимлид: сроки и границы — пакеты, задачи, ADR. Куратор: проверяемость — трассируемость и тесты.
## C4 и согласованность уровней

Диаграммы фактической сборки (обновлены 14.12.2026 по коду с P2; исходники — `docs/diagrams/*.svg`, экспорт — `docs/diagrams/png/` и `docs/images/`):

- **Context**: [c4_context.png](images/c4_context.png) — три роли, система в границе проекта, 1С пунктиром («не подключена»), CSV/JSON.
- **Container**: [c4_container.png](images/c4_container.png) — WEB (vanilla JS) → HTTP-сервер (`app.py`, Python stdlib) → SQLite; 1С и файлы вне границы.
- **Component API**: [c4_component.png](images/c4_component.png) — 8 модулей одного процесса и `Store.connect()`; 1С вне границы.
- **BPMN основного процесса**: [bpmn_main_process.png](images/bpmn_main_process.png) — импорт → шаблон → кампания → имитация → журнал → аналитика.
- **Use Cases**: [use_cases.png](images/use_cases.png); **User Story Map**: [user_story_map.png](images/user_story_map.png); **ERD**: [erd.png](images/erd.png).

| Уровень C4 | Фактические элементы | Связь со следующим уровнем |
| --- | --- | --- |
| Context | Маркетолог, Аналитик (read-only), Администратор (= маркетолог в демо); система «Конструктор рассылок — учебный прототип»; внешние: 1С (аналитика, не подключена), CSV/JSON-файлы | Система раскрывается в контейнеры WEB, API, DB; 1С и файлы остаются внешними |
| Container | WEB: SPA без сборки (HTML/CSS/vanilla JS); API: один Python-процесс (`app.py`, stdlib); DB: файл SQLite `var/*.sqlite`; BI/1С: только CSV вручную, не подключена | API раскрывается в 8 модулей; WEB и DB не входят в API; 1С — вне границы |
| Component API | HTTP Handler; Auth & Sessions; Import & Clients; Templates & Renderer; Campaigns & Run; Mock Sender; Journal/KPI/Analytics; CSV Export & Audit | Все модули обращаются к SQLite через `Store.connect()`; `/mail/send` — внутренняя заглушка, не внешняя интеграция |

Реальный ESP, SMTP и CRM отсутствуют. Заглушка не является внешней интеграцией. DB — единственный источник фактов; BI/1С не записывает данные. Целевой вариант (отдельные контейнеры React/FastAPI/PostgreSQL и BI с read-only витриной) описан ниже и в ADR-0001/0004, но **не реализован**.

## Таблицы элементов C4 (фактически)

| Context: элемент | Тип | Ответственность / связь |
| --- | --- | --- |
| Маркетолог | Person | Работает в WEB: импортирует клиентов, управляет согласиями, собирает письмо, создаёт и запускает кампанию, смотрит журнал и KPI |
| Аналитик | Person | Смотрит веб-сводку и журнал, скачивает CSV; запись запрещена сервером (403) |
| Администратор | Person | В демо имеет права маркетолога; полное администрирование и очистка не реализованы |
| Конструктор рассылок | System | Локальное веб-приложение; WEB + API + SQLite в одном процессе |
| 1С:Предприятие — «Аналитика рассылок» | Внешняя система | Обработка P1 (EPF + исходники `integrations/1c/src/**`, `work/p1-1c`/`37b085f`): загрузка `kpi.csv`/`templates.csv`, графики; не подключена к сборке, проверена по видео более раннего прогона (99/1 и 98/1; Success rate = 1 — формат 0 знаков, в CSV 0.99) |
| CSV/JSON-файлы | Входные/выходные данные | Вход: `clients.csv/json`, `invalid/*.csv`; выход: `log.csv`, `kpi.csv`, `templates.csv` (UTF-8 BOM) |

| Container: элемент | Фактическая ответственность | Интерфейсы |
| --- | --- | --- |
| WEB | 5 разделов (Конструктор, Клиенты, Кампании, Аналитика, Журнал), предпросмотр в sandbox-iframe, read-only UI аналитика, CSV через `fetch`+`Blob` | Браузер; HTTP/JSON к API; cookie-сессия, `X-CSRF-Token` |
| API | Права и сессии, импорт, шаблоны и HTML, кампании, имитация, журнал, KPI, CSV, аудит; статика `web/` | HTTP на `127.0.0.1` (localhost), JSON; SQL к SQLite |
| DB | SQLite-файл: 7 таблиц + 2 представления; FK, UNIQUE(`request_id`), транзакции `BEGIN IMMEDIATE` | SQL через `sqlite3`; отдельной учётной записи BI нет |
| BI / 1С (целевое) | Графики исходов и времени подготовки; фактически — только CSV вручную и видео EPF; **не подключена** | CSV-файлы; SQL-чтение витрины — целевое, не проверено |

| Component API: элемент | Ответственность (фактически) | Зависимости |
| --- | --- | --- |
| HTTP Handler / Router | Маршруты `/api/*`, `/mail/send`, `/health`, статика; Host/Origin/CSRF; cookie; JSON-ответы и коды ошибок | Auth & Sessions; модули; статика `web/` |
| Auth & Sessions | PBKDF2-пароли, сессии 8 ч, роли `marketer/analyst/admin`, `allow()` | DB: `users`, `sessions` |
| Import & Clients | CSV/JSON; проверка обязательных заголовков CSV (`csv_rows`), валидация строк и consent, upsert по `client_id`, счётчики `created/updated/unchanged` (`accepted = сумма`), неизменившаяся строка не обновляет `updated_at`, протокол ошибок, аудит | DB: `clients`, `audit_log` |
| Templates & Renderer | 4 типа блоков, `clean_blocks`, `render_html` (HTML-escape), `ready_at`/`updated_at`, аудит | DB: `templates`, `audit_log` |
| Campaigns & Run | Таблица переходов `TRANSITIONS`: `draft→{scheduled,processing}`, `scheduled→processing`, `processing→{finished,failed}`; `Store.transition`; ручной запуск `draft→processing→finished`; отбор `segment + consent`; `BEGIN IMMEDIATE`; `run_id`/`request_id`; повтор `run_id` → `replayed` | DB: `campaigns`, `clients`, `delivery_log`; Mock Sender |
| Mock Sender (`/mail/send`) | Новые попытки — **только в `processing`** (иначе 409); повтор сохранённого `request_id` возвращает прежний результат и после `finished`; конфликт payload → 409; C100 → `failed` «Учебный отказ C100»; остальные → `sent`; без сети и SMTP | DB: `delivery_log`, `clients`, `campaigns` |
| Journal, KPI & Analytics | Последний статус на адресата; `success_rate`; VIEW `analytics_outcomes`, `analytics_templates`; веб-сводка | DB: `delivery_log`, `campaigns`, `templates` |
| CSV Export & Audit | `log.csv`, `kpi.csv`, `templates.csv` (UTF-8 BOM, formula quarantine); запись `audit_log` | DB: VIEW и таблицы |

## Технологии: факт и цель

| Контейнер | Фактически в сборке 14.12.2026 | Целевое предложение (ADR-0001/0004) | Статус цели |
| --- | --- | --- | --- |
| WEB | HTML + CSS + vanilla JavaScript без сборки (`web/index.html`, `app.js`, `style.css`) | React 18.3.1, TypeScript 5.6.x | не реализовано |
| API | Python 3.11+ stdlib (`http.server`, `sqlite3`, `csv`, `json`, `hashlib`, `hmac`); один файл `app.py`; проверено на Python 3.14.6 | Python 3.12.x, FastAPI 0.115.x | не реализовано |
| DB | SQLite 3.x, файл `var/*.sqlite`; проверено на SQLite 3.53.2 | PostgreSQL 16.x, JSONB, read-only роль BI | не реализовано |
| BI | 1С:Предприятие (учебная версия; точный релиз на экране не виден): EPF P1, загрузка CSV вручную; **не подключена** | 1С:Предприятие 8.3.x + чтение витрины | стенд не подтверждён |
| Среда | macOS 26.7 arm64 (приёмка); Python 3.14.6; headless Chrome 158 для браузерной приёмки; Docker не используется | Docker Engine 27.x, Compose 2.x | не реализовано |

Это фактический стек сборки и отдельно — целевые ветки версий; целевые версии не являются утверждением о реально установленном ПО. Альтернативы и чувствительность — ADR-0001; причины отступления — ADR-0004. Внешних зависимостей и сети у приложения нет; сервер слушает только `127.0.0.1`.

## Качество данных (фактически)

ID уникальны (PK); FK включены (`PRAGMA foreign_keys=ON`): `campaigns.tpl_id → templates`, `delivery_log.camp_id → campaigns`, `delivery_log.client_id → clients`, `sessions.login → users`; схема P2 не менялась. Время хранится в UTC ISO-8601 (текст) и отображается в локальном поясе браузера. Неверный e-mail отклоняется при импорте; `consent_flag=false` сохраняется, но исключает получателя из очереди. Импорт (P2): CSV без обязательных заголовков отклоняется целиком; повтор `client_id` обновляет запись (upsert); неизменившаяся строка не трогает `updated_at`; ответ содержит `accepted/created/updated/unchanged/errors`, `accepted = created + updated + unchanged`. `request_id` идентифицирует попытку (UNIQUE); повтор с тем же payload возвращает прежний результат (в т.ч. после `finished`), с другим payload — 409; новая попытка вне `processing` — 409. `run_id` кампании UNIQUE: повтор запуска с тем же ключом → `replayed=true`; новый ключ на завершённой кампании → 409. Отказ адресата (C100) — исход внутри `finished`, а не сбой кампании. Итог кампании — последний `log_id` на пару `camp_id+client_id` (VIEW `analytics_outcomes`). В прототипе `queued` не пишется: статусы журнала — только `sent`/`failed`, поэтому после завершения `queued=0`. Доля успеха `sent/(sent+failed)`; пустой знаменатель → `null` («Нет данных»). CSV-экспорт: UTF-8 BOM, формулы в текстовых полях экранируются апострофом.

## Динамический сценарий импорта (фактически)

Браузер (раздел «Клиенты») → `POST /api/import` с `format` и `content` → HTTP Handler проверяет Host/Origin/CSRF/сессию → Import & Clients: `allow()` (маркетолог/админ), разбор CSV/JSON, проверка строк (обязательные поля, e-mail, дубли `client_id` внутри файла, `consent_flag`), `upsert` допустимых строк одной транзакцией, запись `audit_log` → ответ `{accepted, errors:[{row,error}]}` → UI показывает протокол. Битый JSON/CSV → 400 без записи; ошибочные строки отклоняются, остальные принимаются. `GET /api/state` отдаёт клиентов, шаблоны, кампании, журнал, аудит и VIEW; веб-сводка строится из состояния; CSV-экспорт — из VIEW. 1С в этом потоке не участвует; CSV можно загрузить в 1С вручную (путь P1).

## Словарь данных

### Фактическая схема SQLite (`app.py: Store.__init__`)

| Таблица | Поля и ограничения |
| --- | --- |
| `users` | `login TEXT PK`, `salt TEXT`, `password_hash TEXT`, `role TEXT` (marketer / analyst / admin) |
| `sessions` | `token TEXT PK`, `login TEXT REFERENCES users(login)`, `csrf TEXT`, `expires REAL` (unix time; 8 ч) |
| `clients` | `client_id TEXT PK`, `email TEXT`, `segment TEXT`, `consent_flag INTEGER CHECK IN (0,1)`, `updated_at TEXT` |
| `templates` | `tpl_id TEXT PK`, `name TEXT`, `blocks_json TEXT` (JSON), `html_body TEXT`, `created_at TEXT`, `updated_at TEXT`, `ready_at TEXT NULL` |
| `campaigns` | `camp_id TEXT PK`, `tpl_id TEXT REFERENCES templates(tpl_id)`, `segment TEXT`, `scheduled_at TEXT`, `status TEXT` (draft / processing / finished), `run_id TEXT UNIQUE NULL` |
| `delivery_log` | `log_id INTEGER PK AUTOINCREMENT`, `camp_id TEXT REFERENCES campaigns(camp_id)`, `client_id TEXT REFERENCES clients(client_id)`, `request_id TEXT UNIQUE`, `status TEXT` (sent / failed), `ts TEXT`, `error TEXT NULL` |
| `audit_log` | `event_id TEXT PK`, `login TEXT`, `action TEXT`, `entity_id TEXT`, `ts TEXT`, `details TEXT` |

VIEW: `analytics_outcomes(camp_id, segment, status, total)` — `delivery_log JOIN campaigns`, только последний `log_id` на пару `camp_id+client_id`; `analytics_templates(tpl_id, name, created_at, ready_at, minutes)`, где `minutes = (julianday(ready_at) − julianday(created_at)) × 1440`.

ERD: [erd.png](images/erd.png). Целевая схема (PostgreSQL) отличается: `users.user_id uuid`, `audit_log.user_id uuid FK`, `audit_log.entity_type`, enum-статусы (`queued/sent/failed`, `scheduled/failed`), `timestamptz`, `jsonb`, отдельная read-only роль BI — **не реализовано**.

### Целевая схема (PostgreSQL, проект)

| Сущность | Целевые поля (проект) |
| --- | --- |
| users | `user_id uuid PK`, `login UNIQUE`, `password_hash`, `role` (marketer/admin; analyst — read-only БД) |
| clients | `client_id PK`, `email`, `segment`, `consent_flag boolean`, `updated_at timestamptz` |
| templates | `tpl_id PK`, `name`, `blocks_json jsonb`, `html_body`, `created_at/updated_at/ready_at timestamptz` |
| campaigns | `camp_id PK`, `tpl_id FK`, `segment`, `scheduled_at`, `status` (draft/scheduled/processing/finished/failed) |
| delivery_log | `log_id PK`, `camp_id FK`, `client_id FK`, `request_id UNIQUE`, `status` (queued/sent/failed), `ts`, `error` |
| audit_log | `event_id uuid PK`, `user_id uuid FK NULL`, `entity_id/entity_type`, `action`, `ts`, `details jsonb` |

## API фактической сборки

- `GET /health` → `{status, mode:"local-demo", real_email:false}`; статика `/`, `/app.js`, `/style.css`, `/illustration.svg`.
- `POST /api/login`, `POST /api/logout` (cookie `session` HttpOnly, SameSite=Strict, 8 ч; CSRF-токен в ответе логина).
- `GET /api/me`, `GET /api/state`, `GET /api/export/{log,kpi,templates}.csv`.
- `POST /api/import` (v1.1: `accepted/created/updated/unchanged/errors`; CSV — обязательные заголовки), `POST /api/templates`, `POST /api/campaigns`, `POST /api/run` (`draft`/`scheduled` → `processing` → `finished`), `POST /mail/send` (новые попытки только в `processing`; повтор сохранённого `request_id` — всегда), `POST /api/consent`.
- Защита: проверка `Host` (только `127.0.0.1`/`localhost`), `Origin` на POST, `X-CSRF-Token`, серверные роли (`allow()`), лимит тела 1 МБ, CSP/заголовки безопасности, экранирование HTML и запрет `javascript:`-ссылок.
- Ошибки: JSON `{error}` с кодами 400/401/403/404/409/413/415/500; понятные сообщения для пустого сегмента, битого файла, неверной ссылки, отсутствия данных.

## Требование → архитектурное решение (со статусом 14.12)

| Требования | Решение | Контейнер | Статус 14.12 / проверка |
| --- | --- | --- | --- |
| F-01…F-06 | A-02: хранить структуру блоков и HTML, не только HTML | WEB / API / DB | реализовано; E1–E5, `test_all_four_blocks_survive_reopening` |
| F-14, NFR-02 | A-03: `request_id` и upsert по `client_id` | API / DB | реализовано; F6–F10, C5/C6/C9/C10; P2: `test_backend_import.py`, `test_backend_runs.py`, `test_backend_contract.py` (77 OK) |
| F-21, NFR-04 | A-01: read-only витрина для 1С | DB / BI | **частично/не проверено**: VIEW + CSV и веб-сводка есть; PostgreSQL-роль BI и 1С не подключены; проверка только по видео P1 |
| NFR-01 | A-04: подготовка очереди отдельно от имитации | API | реализовано в прототипе синхронно; автозамер **0.002 с** (не пользовательский); выделенной очереди нет |
| NFR-03 | A-05: серверные права и запрет исполняемого HTML | API / WEB | реализовано; E3/E7, H3–H8, I1–I3, U3/U12–U13 |
| NFR-05 / NFR-06 | A-06: фиксированное окружение, явные ошибки и журнал | API / DB / среда | частично: README/данные/сценарий есть; ошибки пустого сегмента/файла/нет данных проверены; недоступность БД не моделировалась |
| F-11, F-15, F-25 | переходы статусов, повторы, расписание | API / DB | **частично/план**: P2 добавил таблицу `TRANSITIONS` и `Store.transition`; HTTP/UI выставляют только `draft → processing → finished`; `scheduled/failed`, автоповторы, расписание не задействованы |

## Сравнение подходов
| Подход | Выигрыш | Цена / ограничение | Решение |
| --- | --- | --- | --- |
| Модульный монолит | Общие транзакции, единый выпуск | Связанный цикл развёртывания модулей | Предлагается для MVP; в прототипе фактически один процесс `app.py` |
| Микросервисы | Независимый выпуск и масштабирование | Сеть, согласование данных, сложный стенд | Пересмотреть только после измерения нагрузки |
| Обработка в браузере | Минимальная серверная часть | Нет надёжного контроля согласий и повторов | Не подходит к Must |

## Компромиссы и архитектурные риски
Модульный монолит проще проверить учебной командой, чем микросервисы; горизонтальное масштабирование уступает простоте выпуска. Синхронный мок воспроизводим, но не моделирует промышленную почтовую очередь. Витрина read-only ограничивает ущерб, но зависит от стенда и совместимого драйвера; в прототипе её нет — SQLite-файл локальный, отдельной роли BI нет. РК-01 (расхождение предпросмотра и HTML) снижен: генератор один, предпросмотр повторяет `render_html`. РК-02 (дубли при повторе) проверен: UNIQUE + `BEGIN IMMEDIATE` + P2-переходы + тесты (77 OK) и приёмка (повтор `run_id`, сохранённый `request_id` после `finished`, 409 на новый ключ). РК-03/РК-04 (доступ 1С к БД) не сняты: 1С не подключена. РК-05 (негативные данные и согласия) проверен приёмкой. РК-09/риск процесса: P2-ветка получена (реконструкция `9d78205` из P2.zip), но независимое человеческое ревью и approval не подтверждены. Меры и владельцы — в `docs/risks-and-changes.md`; подход — ADR-0002; отступление по стеку — ADR-0004.
