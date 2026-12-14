# Диаграммы (P4) — исходники и экспорт

Все диаграммы построены по фактическому коду сборки `integration/hackathon-2026-12-15`
(HEAD `698db36`, app.py / web/ / tests/) и данным приёмки 14.12.2026.
1С показана отдельно: **не подключена к сборке**, проверена только по видео P1
(более ранний прогон). Целевой стек React + FastAPI + PostgreSQL (ADR-0001/0004)
на схемах не выдаётся за реализованный.

## Состав

| Диаграмма | SVG-исходник | PNG (3200×1800, ERD 3200×2000) | Копия для документов |
| --- | --- | --- | --- |
| C4 Context | `c4_context.svg` | `png/c4_context.png` | `docs/images/c4_context.png` |
| C4 Container | `c4_container.svg` | `png/c4_container.png` | `docs/images/c4_container.png` |
| C4 Component | `c4_component.svg` | `png/c4_component.png` | `docs/images/c4_component.png` |
| ERD (SQLite) | `erd.svg` | `png/erd.png` | `docs/images/erd.png` |
| BPMN основного процесса | `bpmn_main_process.svg` | `png/bpmn_main_process.png` | `docs/images/bpmn_main_process.png` |
| Use Cases | `use_cases.svg` | `png/use_cases.png` | `docs/images/use_cases.png` |
| User Story Map | `user_story_map.svg` | `png/user_story_map.png` | `docs/images/user_story_map.png` |

## Как редактировать и пересобирать

- **SVG — полноценный редактируемый исходник**: текст (кириллица, Arial/Helvetica),
  прямоугольники, стрелки и подписи — обычные элементы SVG; можно править в
  редакторе или в `build_diagrams.py`.
- `build_diagrams.py` — генератор: хранит layout, тексты и статусы; из него
  получаются SVG и PNG. Команды:
  ```bash
  python3 docs/diagrams/build_diagrams.py                 # все 7
  python3 docs/diagrams/build_diagrams.py --only erd      # одна
  python3 docs/diagrams/build_diagrams.py --only erd --no-png  # только SVG
  ```
- PNG рендерятся headless Google Chrome (`--force-device-scale-factor=2`,
  macOS: `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`);
  при другом пути к Chrome поправьте `CHROME` в начале `build_diagrams.py`.
  Экспорт копируется в `docs/images/`.

## Что важно в содержании

- **C4 Context**: границы — WEB + API + SQLite в одном локальном процессе;
  1С и CSV/JSON — вне системы; сплошные стрелки = реализованный обмен,
  пунктир amber = внешняя система / не подтверждено в сборке.
- **C4 Container**: фактически один Python-процесс (`app.py`, stdlib) + файл
  SQLite + статика `web/`; сессии и CSRF — в SQLite; целевой ландшафт
  (React/FastAPI/PostgreSQL) только упомянут в подписи.
- **C4 Component**: 8 модулей в одном процессе: HTTP Handler, Auth & Sessions,
  Import & Clients, Templates & Renderer, Campaigns & Run, Mock Sender,
  Journal/KPI/Analytics, CSV Export & Audit; единая точка доступа — `Store.connect()`.
- **ERD**: 7 таблиц и 2 SQL VIEW из `Store.__init__`; PK/FK/UNIQUE, `sessions`
  (token, login, csrf, expires), `delivery_log.log_id` AUTOINCREMENT,
  `request_id` UNIQUE, `status` только sent/failed, `analytics_outcomes` /
  `analytics_templates`. Отличия от целевой PostgreSQL-схемы — в примечании.
- **BPMN**: пул и 3 дорожки (Маркетолог / Система / Аналитик-1С); ветки ошибок
  «Файл не разобран» и «Пустой сегмент»; 1С — пунктирная задача «загрузка CSV».
  В легенде зафиксировано: F-11 — только `draft → processing → finished`;
  автоповторы F-15 и расписание F-25 не реализованы.
- **Use Cases**: акторы Маркетолог, Аналитик (read-only), Администратор
  (обобщение; в демо = маркетолог), 1С (внешняя система); UC-8
  «Администрирование» — пунктиром, не реализовано.
- **User Story Map**: 5 активностей; зелёные истории — проверены приёмкой
  14.12.2026 (API 59/59, браузер 16/16); amber — частично (F-11; 1С по видео);
  серые — план/не проверено (F-24, F-15/F-25, F-23, DR-03, администрирование,
  drag&drop/ширина предпросмотра F-26/F-27).

## Согласование с кодом

Названия модулей и сущностей совпадают с `app.py` (`Store.import_clients`,
`Store.template`, `Store.campaign`, `Store.run`, `Store._send`,
`Store.consent`), маршрутами `/api/*`, `/mail/send` и таблицами SQLite.
Числа 99 sent / 1 failed / 0 queued / 99.0% — фактические результаты приёмки
веб-прототипа; они **не** являются значениями из 1С (в 1С-клипе P1 —
2 кампании 99/1 и 98/1, Queued пуст, Success rate = 1).
