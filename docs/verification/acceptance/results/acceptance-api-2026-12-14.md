# P4 — независимая приёмка (API/HTTP), 2026-12-14T22:33:53+03:00

Сборка: HEAD 698db36c461273680592791f4e00b41d4dc02043 (integration/hackathon-2026-12-15) + P2 в рабочем дереве (app.py/tests — work/p2-backend, коммит 9d78205, реконструкция из P2.zip; web/** — P3 из 698db36). Финальный SHA — в коммите lead. Полный git status на момент прогона — в acceptance-api-2026-12-14.json (env.git_status_short).
Среда: macOS
26.7 / arm64, Python 3.14.6, SQLite 3.53.2.
Сервер: http://127.0.0.1:8853, чистая БД var/p4-accept-20261214.sqlite.

Итог: **65/65 PASS**, FAIL: нет.

| ID | Область | Ожидание | Факт | Вердикт |
| --- | --- | --- | --- | --- |
| A1 | health | status ok, mode local-demo, real_email=false | HTTP 200, {'status': 'ok', 'mode': 'local-demo', 'real_email': False} | PASS |
| A2 | auth | state without session -> 401 | HTTP 401: {'error': 'Войдите в демо'} | PASS |
| A3 | auth | wrong password -> 401 | HTTP 401: {'error': 'Неверный логин или пароль'} | PASS |
| A4 | auth | cross-origin POST -> 403 | HTTP 403: {'error': 'Запрос с другого сайта запрещён'} | PASS |
| A5 | auth | marketer login; role=marketer, csrf issued | role=marketer, csrf=yes | PASS |
| A6 | auth | /api/me returns marketer | HTTP 200: {'login': 'marketer', 'role': 'marketer', 'csrf': 'w-ijvn6dpi4idt_PC8P1Kbe7CIPW5S4VeZV0kK60ToQ'} | PASS |
| B1 | seed/DB | clean DB: 101 clients, 100 consents, 3 templates, 0 campaigns | clients=101, consent_true=100, templates=3, campaigns=0, delivery_log=0 | PASS |
| B2 | seed/DB | state exposes clients/templates/campaigns/delivery_log/audit_log/analytics_outcomes/analytics_templates | analytics_outcomes, analytics_templates, audit_log, campaigns, clients, delivery_log, templates | PASS |
| C1 | F-07/F-08 import error | bad_email.csv: accepted=0, counters 0, 1 error row 1 "Неверный e-mail", DB unchanged | HTTP 200: {'accepted': 0, 'created': 0, 'updated': 0, 'unchanged': 0, 'errors': [{'row': 1, 'error': 'Неверный e-mail'}]} | PASS |
| C2 | F-08 import error | rejected row is not stored | clients still 101 | PASS |
| C3 | F-08 import error | duplicate client_id inside one file: both rows rejected | HTTP 200: {'accepted': 0, 'created': 0, 'updated': 0, 'unchanged': 0, 'errors': [{'row': 1, 'error': 'Повтор client_id внутри файла'}, {'row': 2, 'error': 'Повтор client_id внутри файла'}]} | PASS |
| C3b | F-08/P2 contract headers | CSV without required columns rejected as whole file (400), nothing written | HTTP 400: {'error': 'CSV: нет обязательных колонок: client_id, email, segment, consent_flag'}; clients=101 | PASS |
| C4 | F-07/P2 import counters | clients.csv on seeded DB: accepted=101, created=0, updated=0, unchanged=101, errors=0 | HTTP 200: {'accepted': 101, 'created': 0, 'updated': 0, 'unchanged': 101, 'errors': []} | PASS |
| C5 | F-07 | storage still 101 clients after import | clients=101, consent_true=100 | PASS |
| C6 | NFR-02/P2 idempotent import | repeat import: accepted=101, unchanged=101, created=0, updated=0; no duplicates; C001.updated_at NOT changed | accepted=101, created=0, updated=0, unchanged=101, clients=101, updated_at_same=True, elapsed=0.001s | PASS |
| C7 | F-07 JSON/P2 counters | JSON import: accepted=1, created=1, updated=0, unchanged=0; consent_flag=false stored and not an error | HTTP 200: {'accepted': 1, 'created': 1, 'updated': 0, 'unchanged': 0, 'errors': []}; stored consent=0 | PASS |
| C8 | F-08/NFR-06 broken file | malformed JSON rejected as whole file | HTTP 400: {'error': 'Не удалось разобрать файл'} | PASS |
| C9 | P2 upsert counters | changed row (C001 new email): accepted=1, created=0, updated=1, unchanged=0; updated_at changes, email updated | HTTP 200: {'accepted': 1, 'created': 0, 'updated': 1, 'unchanged': 0, 'errors': []}; email=c001-new@example.test, updated_at_changed=True | PASS |
| C10 | P2 mixed counters | restore clients.csv: accepted=101 = updated=1 (C001) + unchanged=100; C001 email restored | HTTP 200: {'accepted': 101, 'created': 0, 'updated': 1, 'unchanged': 100, 'errors': []}; C001 email=demo1@example.test | PASS |
| D1 | F-16 consent | revoke C001 -> consent_flag=false, consent_true=99 | HTTP 200: {'updated': True}; C001 consent=0 | PASS |
| D2 | F-16 consent | restore C001 -> consent_true=100 | HTTP 200; consent_true=100 | PASS |
| E1 | F-01/F-05 template | template with 4 block types saved; ready=false initially | HTTP 200: {'tpl_id': '72d34cc7e00242e6915a74e666154709'} | PASS |
| E2 | F-02/F-05 template | blocks order/types/settings preserved in storage | types=['heading', 'text', 'image', 'button'], heading color=#227563, size=32, align=center, ready_at=None | PASS |
| E3 | NFR-03 escaping | stored html_body escapes <script> (no raw script tag) | script_tag_in_html=False; escaped=True | PASS |
| E4 | F-18/F-06 template | ready save sets ready_at; updated_at >= created_at; audit recorded | ready_at=2026-12-14T19:33:54.139392+00:00, updated_at=2026-12-14T19:33:54.139392+00:00, audit_actions=['save_template', 'save_template'] | PASS |
| E5 | F-18 ready_at kept | ready_at and created_at preserved after later edits; updated_at >= ready_at | ready_at same=True, created_at=2026-12-14T19:33:54.137236+00:00, updated_at=2026-12-14T19:33:54.141346+00:00 | PASS |
| E7 | NFR-03 link validation | javascript: URL rejected | HTTP 400: {'error': 'Ссылка должна начинаться с http:// или https://'} | PASS |
| E8 | F-01 validation | unknown block type rejected | HTTP 400: {'error': 'Неизвестный тип блока'} | PASS |
| F1 | F-10/F-11 campaign | campaign created in draft; no results yet -> success_rate null | HTTP 200: {'camp_id': '0db8e6273b0b418d824e1f3dfd7bab29'}; status=draft, sent/failed/queued=0/0/0, success_rate=None | PASS |
| F2 | F-10 campaign | missing template rejected | HTTP 400: {'error': 'Шаблон не найден'} | PASS |
| F2b | P2 contract: new attempts only in processing | /mail/send on draft campaign -> 409, no attempt written | HTTP 409: {'error': 'Новые попытки допускаются только во время обработки кампании'}; log rows=0 | PASS |
| F3 | F-11/F-12/F-17/F-19 run | run finishes: finished, 99 sent, 1 failed, 0 queued, success_rate=0.99; 100 attempts | HTTP 200: {'camp_id': '0db8e6273b0b418d824e1f3dfd7bab29', 'replayed': False}; status=finished, sent/failed/queued=99/1/0, rate=0.99, attempts=100, run_elapsed=0.002s | PASS |
| F4 | NFR-01 timing (automated) | queue + mock run for 100 recipients < 3 s (automated wall clock) | elapsed=0.002s (<3s -> True); automated, not a human benchmark | PASS |
| F5 | F-12/F-13/F-09 outcomes | C100 recorded failed with error; opt-out C101 not in log; log has request_id/ts | C100 status=failed, error=Учебный отказ C100; C101 in log=False; fields=['camp_id', 'client_id', 'error', 'log_id', 'request_id', 'status', 'ts'] | PASS |
| F6 | F-14 idempotency | repeat run with same request_id -> replayed=true, no new attempts | HTTP 200: {'camp_id': '0db8e6273b0b418d824e1f3dfd7bab29', 'replayed': True}; attempts=100 (was 100) | PASS |
| F7 | F-11/F-14 idempotency | second run with new key on finished campaign rejected (409), no new attempts | HTTP 409: {'error': 'Кампания уже обработана'}; attempts=100 | PASS |
| F8 | P2/F-14 replay saved request_id after finished | repeat saved request_id after finished -> 200, same log_id, no new attempt | HTTP 200: {'log_id': 1, 'camp_id': '0db8e6273b0b418d824e1f3dfd7bab29', 'client_id': 'C001', 'request_id': 'p4-run-20261214:C001', 'status': 'sent', 'ts': '2026-12-14T19:33:54.148060+00:00', 'error': None}; saved log_id=1; attempts=100 | PASS |
| F9 | F-14 payload conflict | saved request_id with different client -> 409 | HTTP 409: {'error': 'Ключ уже использован для другого запроса'} | PASS |
| F10 | P2 contract: attempts only in processing | new request_id on finished campaign -> 409 "только во время обработки", no new attempt | HTTP 409: {'error': 'Новые попытки допускаются только во время обработки кампании'} | PASS |
| F11 | F-16 consent + P2 guard | after finished and consent revoke: new key -> 409 (processing guard); old saved key -> 200 sent; C001 history unchanged (1 row) | new key HTTP 409: {'error': 'Новые попытки допускаются только во время обработки кампании'}; old key HTTP 200 status=sent log_id=1; C001 log rows=1 | PASS |
| F12 | F-10/NFR-06 empty segment | run on empty segment rejected with clear error; campaign stays draft | HTTP 400: {'error': 'В сегменте нет клиентов с согласием'}; status=draft | PASS |
| F13 | P2 contract: draft attempts rejected | /mail/send on empty draft campaign -> 409; no attempt written | HTTP 409: {'error': 'Новые попытки допускаются только во время обработки кампании'}; log rows=100 | PASS |
| F14 | audit | audit_log records import_clients, save_template, create_campaign, run_campaign, mock_send, update_consent | actions=['create_campaign', 'import_clients', 'mock_send', 'run_campaign', 'save_template', 'update_consent'] | PASS |
| G1 | F-19/F-20 KPI CSV | kpi.csv (UTF-8 BOM): row for campaign has 99,1,0,0.99 | bytes=150, bom=True, row={'camp_id': '0db8e6273b0b418d824e1f3dfd7bab29', 'segment': 'demo', 'sent': '99', 'failed': '1', 'queued': '0', 'success_rate': '0.99'} | PASS |
| G2 | F-20 journal CSV | log.csv (UTF-8 BOM): 100 run attempts, 100 distinct recipients (no new attempts after finished); C100 failed; fields per F-20 | bom=True, rows=100, campaign_rows=100, distinct_recipients=100, columns=['camp_id', 'client_id', 'status', 'ts', 'error', 'request_id'], c100={'status': 'failed', 'error': 'Учебный отказ C100'} | PASS |
| G3 | F-18/F-20 templates CSV | templates.csv: ready_at and minutes present for ready template | rows=4, row={'tpl_id': '72d34cc7e00242e6915a74e666154709', 'name': "'=P4 приёмка", 'created_at': '2026-12-14T19:33:54.137236+00:00', 'ready_at': '2026-12-14T19:33:54.139392+00:00', 'minutes': '3.285706043243408e-05'} | PASS |
| G4 | NFR-03 CSV formula quarantine | template name starting with "=" is exported neutralized (leading apostrophe) | found neutralized row=True; raw_unquoted_=P4 in csv=False | PASS |
| H1 | F-22 analyst | analyst login role=analyst | role=analyst | PASS |
| H2 | F-22 analyst | analyst can read state | HTTP 200, campaigns=2 | PASS |
| H3 | F-22 analyst read-only | POST /api/campaigns -> 403 "только чтение" | HTTP 403: {'error': 'Для этой роли доступно только чтение'} | PASS |
| H4 | F-22 analyst read-only | POST /api/import -> 403 "только чтение" | HTTP 403: {'error': 'Для этой роли доступно только чтение'} | PASS |
| H5 | F-22 analyst read-only | POST /api/templates -> 403 "только чтение" | HTTP 403: {'error': 'Для этой роли доступно только чтение'} | PASS |
| H6 | F-22 analyst read-only | POST /api/consent -> 403 "только чтение" | HTTP 403: {'error': 'Для этой роли доступно только чтение'} | PASS |
| H7 | F-22 analyst read-only | POST /api/run -> 403 "только чтение" | HTTP 403: {'error': 'Для этой роли доступно только чтение'} | PASS |
| H8 | F-22 analyst read-only | POST /mail/send -> 403 "только чтение" | HTTP 403: {'error': 'Для этой роли доступно только чтение'} | PASS |
| H9 | F-22 analyst read | analyst can download /api/export/kpi.csv | HTTP 200, bytes=150 | PASS |
| H10 | F-22 analyst read | analyst can download /api/export/log.csv | HTTP 200, bytes=9981 | PASS |
| H11 | F-22 analyst read | analyst can download /api/export/templates.csv | HTTP 200, bytes=375 | PASS |
| H12 | F-22 analyst read-only | analyst write attempts produced no state changes | campaigns=2, clients=102, templates=4, log=100 | PASS |
| I1 | NFR-03 CSRF | POST without X-CSRF-Token -> 403 | HTTP 403: {'error': 'Обновите страницу и повторите запрос'} | PASS |
| I2 | NFR-03 Origin | POST with foreign Origin -> 403 | HTTP 403: {'error': 'Запрос с другого сайта запрещён'} | PASS |
| I3 | NFR-03 Host | foreign Host header -> 403 | HTTP 403: {'error': 'Используйте локальный адрес приложения'} | PASS |
| I4 | auth | logout invalidates session | logout HTTP 200; /api/me after HTTP 401: {'error': 'Войдите в демо'} | PASS |
| J1 | DR-01 schema | tables users, sessions, clients, templates, campaigns, delivery_log, audit_log; views analytics_outcomes, analytics_templates | tables=['audit_log', 'campaigns', 'clients', 'delivery_log', 'sessions', 'templates', 'users']; views=['analytics_outcomes', 'analytics_templates'] | PASS |
| J2 | DR-01 constraints | FK campaigns.tpl_id->templates; delivery_log.camp_id->campaigns, client_id->clients; UNIQUE request_id | fks={'campaigns': [('tpl_id', 'templates', 'tpl_id')], 'delivery_log': [('client_id', 'clients', 'client_id'), ('camp_id', 'campaigns', 'camp_id')]}; unique_columns=['request_id'] | PASS |

## Наблюдения и оговорки

- **N1 (F-18 automated timestamp delta):** created_at→ready_at delta = 0.0000 min, measured between two HTTP calls by the acceptance script. This is an automated measurement, NOT a human user benchmark; 5 human measurements (target <=10 min) remain unconfirmed.
- **N2 (F-11 partial (P2)):** app.py has TRANSITIONS: draft→{scheduled,processing}, scheduled→processing, processing→{finished,failed}; HTTP/UI scenario exercises only draft→processing→finished. scheduled/failed are never set by API/UI; retries (F-15) and scheduler (F-25) are absent. F-11 remains PARTIAL.
- **N3 (F-13 partial):** delivery_log statuses are sent/failed only; queued is never written (synchronous mock); KPI queued=0. F-13 remains PARTIAL.
- **N4 (F-16 nuance (HTTP vs unit)):** In HTTP, new attempts are only possible while processing, and /api/run is synchronous, so a revoked-consent new attempt cannot be triggered over HTTP after finish (it returns 409 processing guard). The consent rule itself is covered by unit test test_revoked_consent_blocks_retry_but_not_history (77 tests OK) and the processing-state tests; HTTP acceptance verifies that saved request_id still returns the old result after finished and C001 history stays 1 row.
