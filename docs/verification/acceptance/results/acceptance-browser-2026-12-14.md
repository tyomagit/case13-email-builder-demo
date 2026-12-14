# P4 — независимая браузерная приёмка (headless Chrome via CDP), 2026-12-14T22:33:59+03:00

Сборка: HEAD 698db36 + P2 в рабочем дереве (app.py/tests — ветка work/p2-backend, коммит 9d78205, реконструкция из P2.zip; web/** — P3 из 698db36; 77 тестов OK; финальный SHA — в коммите lead). Браузер: Chrome/158.0.8127.108.
Сервер: http://127.0.0.1:8853, БД после API-прогона run_acceptance.py (2 кампании, 102 клиента, 4 шаблона, 100 записей журнала).
Скриншоты: results/screenshots/*.png.

Итог: **16/16 PASS**, FAIL: нет.

| ID | Область | Ожидание | Факт | Вердикт |
| --- | --- | --- | --- | --- |
| U1 | UI login marketer | login as marketer opens workspace, identity "Маркетолог" | identity=Маркетолог | PASS |
| U2 | UI navigation | five sections: Конструктор, Клиенты, Кампании, Аналитика, Журнал | ['▦ \xa0 Конструктор', '◉ \xa0 Клиенты', '↗ \xa0 Кампании', '▥ \xa0 Аналитика', '≡ \xa0 Журнал'] | PASS |
| U3 | UI editor/preview | 4-block template opens; preview 600px; no <script> element; script text shown as plain text | blocks=4 блока, scripts=0, mainWidth=600, text=Письмо P4: приёмка (изм.) Текст <script>alert(1)</script> для проверки экранирования Открыть | PASS |
| U4 | UI campaigns | campaigns table shows previous API run: finished 99 / 1 / 0 and 99.0% | rows=["0db8e627 =P4 приёмка / demo finished 99 / 1 / 0 99.0% Запуск выполнен", "a5d293fe =P4 приёмка / empty draft 0 / 0 / 0 Нет данных Запустить мок"] | PASS |
| U5 | UI run dialog | dialog confirms 100 recipients, real mail not sent, C100 fixture failure note | dialog=ПОДТВЕРЖДЕНИЕ ЗАПУСКА Запустить учебную кампанию? Будет обработано адресатов: 100. Реальные письма не отправляются. ШАБЛОН =P4 приёмка СЕГМЕНТ demo АДРЕСАТОВ С СОГЛАСИЕМ 100 КАМПАНИЯ 2880bf67 Учебная фикстура: C100 завершится отказом, остальные адресаты — sent. Реальные письма не отправляются. Адрес | PASS |
| U6 | UI campaign run | new campaign from UI finished: 99 / 1 / 0, 99.0%, button replaced by "Запуск выполнен" | rows=["0db8e627 =P4 приёмка / demo finished 99 / 1 / 0 99.0% Запуск выполнен", "a5d293fe =P4 приёмка / empty draft 0 / 0 / 0 Нет данных Запустить мок", "2880bf67 =P4 приёмка / demo finished 99 / 1 / 0 99.0% Запуск выполнен"] | PASS |
| U7 | UI journal | journal counters: 200 attempts = 198 sent + 2 failed (API run + UI run; no new attempts after finished) | {'all': '200', 'sent': '198', 'failed': '2'} | PASS |
| U8 | UI journal filter | failed filter shows 2 rows, both C100 with "Учебный отказ C100" | ["0db8e627 C100 failed 14.12.2026, 22:33:54 Учебный отказ C100 p4-run-20261214:C100", "2880bf67 C100 failed 14.12.2026, 22:33:58 Учебный отказ C100 2f19490c-c559-43f1-ad81-10025c28c00f:C100"] | PASS |
| U9 | UI analytics | analytics totals: 3 campaigns, 198 sent, 2 failed, 99.0%; two chart rows 99 / 1 | metrics=Кампании 3 Успешные исходы 198 Учебные отказы 2 Доля успеха 99.0% \| chart=["demo · 0db8e627 99 / 1", "demo · 2880bf67 99 / 1"] | PASS |
| U10 | UI clients | 102 clients; C101 consent "Нет" (opt-out), C100 "Да" | {'rows': 102, 'c101': 'C101 optout@example.test demo Нет Разрешить', 'c100': 'C100 demo100@example.test demo Да Отозвать'} | PASS |
| U11 | UI analyst login | analyst login opens workspace, identity "Аналитик" | identity=Аналитик | PASS |
| U12 | UI analyst read-only | write controls not rendered for analyst (workspace readonly, save/new/create/import invisible); logout visible | {'readonlyWorkspace': True, 'logoutVisible': True, '#save-template': {'display': 'none', 'rendered': False}, '#new-template': {'display': 'none', 'rendered': False}, '#create-campaign': {'display': 'flex', 'rendered': False}, '#import-clients': {'display': 'flex', 'rendered': False}} | PASS |
| U13 | UI analyst editor | editor is read-only: title "Просмотр шаблона", name/ready disabled, readonly note visible, 4 blocks opened | {'title': 'Просмотр шаблона', 'nameDisabled': True, 'readyDisabled': True, 'noteVisible': True, 'noteText': 'Режим аналитика: доступны просмотр блоков и предпросмотр. Из', 'blocks': '4 блока'} | PASS |
| U14 | UI analyst campaigns | campaigns table has no action buttons; campaign creation block hidden | buttons=0, createBlockDisplay=none | PASS |
| U15 | UI analyst analytics | analyst sees same KPI (198/2/99.0%) and CSV download links (kpi.csv, templates.csv) | metrics=Кампании 3 Успешные исходы 198 Учебные отказы 2 Доля успеха 99.0% \| links=['kpi.csv', 'templates.csv'] | PASS |
| U16 | UI analyst journal | analyst can read journal (200 rows) and sees CSV download link | {'all': '200', 'rows': 200, 'dl': True} | PASS |
