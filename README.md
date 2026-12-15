# Письма — кейс 13

Исполняемый локальный прототип конструктора HTML-писем: четыре типа блоков, предпросмотр, CSV/JSON-импорт клиентов, согласия, имитация кампаний, журнал, аудит, KPI и CSV. Реальные письма не отправляются. 1С используется только для аналитики и графиков и получает данные загрузкой CSV.

- **GitVerse:** https://gitverse.ru/tyomakod/local-prototype — 15.12.2026 все ветки перенесены в GitVerse, default branch — `integration/hackathon-2026-12-15`; QR: [`docs/defense/qr-gitverse.png`](docs/defense/qr-gitverse.png) / [`.svg`](docs/defense/qr-gitverse.svg). Содержимое QR проверено декодированием (PNG и растеризованный SVG); 14.12.2026 22:33 МСК корневая страница отвечала HTTP 200 без авторизации (curl). Сканирование телефоном и доступ с другой сети не проверялись.
- **GitHub:** https://github.com/tyomagit/case13-email-builder-demo — 14.12.2026 22:33 МСК корневая страница отвечала HTTP 200 без авторизации (curl); содержимое и права доступа не проверялись.
- **Онлайн-демо (GitHub Pages):** https://tyomagit.github.io/case13-email-builder-demo/ — интерактивная статическая демо-копия интерфейса; данные в браузере, Python-сервер не подключён; 135/135 проверок в Chrome (1366×768 и 390×844). Большой QR — на слайде 2 короткой версии (также на слайде 13 и в A8 полной); файл: [`docs/defense/qr-pages.png`](docs/defense/qr-pages.png) / [`.svg`](docs/defense/qr-pages.svg); исходники — ветка `gh-pages`.
- **Демо-видео:** [`docs/defense/video/demo.mp4`](docs/defense/video/demo.mp4) — 89.90 с, 1920×1080, H.264, 30 fps, без звука: 0–65 с веб-интерфейс, 65–85 с реальная 1С, 85–90 с KPI. Подробности и оговорки — [`docs/defense/video/README.md`](docs/defense/video/README.md).
- **Презентация к защите (5 минут):** [PPTX](docs/defense/final/Защита_Кейс_13_Короткая_5мин.pptx) · [PDF](docs/defense/final/Защита_Кейс_13_Короткая_5мин.pdf) · [текст по слайдам](docs/defense/final/Текст_выступления_по_слайдам.md) · [текст по ролям](docs/defense/final/Текст_выступления_5мин.md) — 13 слайдов: слайд 2 — «Онлайн-демо по QR» (большой QR на GitHub Pages); видео — слайд 11; QR на GitVerse — 12–13; на финальном слайде 13 — оба QR.
- **Полная версия (шаблон МИРЭА + приложение):** [PPTX](docs/defense/final/Защита_Кейс_13_Финальная.pptx) · [PDF](docs/defense/final/Защита_Кейс_13_Финальная.pdf) · [заметки](docs/defense/final/presentation-notes.md) — 31 слайд (23 раздела + A1–A8; A8 — большой QR онлайн-демо, а на слайде 23 — два QR: GitVerse + GitHub Pages), видео встроено в обе версии.

## Запуск

Нужен Python 3.11 или новее. Внешние библиотеки не нужны.

```bash
python3 app.py --port 8843
```

Откройте http://127.0.0.1:8843. Учебные аккаунты `marketer`, `analyst`, `admin`, пароль каждого — `demo-case13`. Аналитик имеет только чтение; admin в этой демоверсии имеет возможности маркетолога, полноценное администрирование не реализовано.

Первый запуск создаёт `var/demo.sqlite`: 101 клиент, из них 100 с согласием, три шаблона. Изменения сохраняются между запусками; БД исключена из Git. Для чистой демо-БД: `python3 app.py --port 8843 --db var/clean-demo.sqlite`.

На защите подготовлен live-сервер на `http://127.0.0.1:8843` с чистой БД `var/defense-live.sqlite` на сборке с P2; как остановить/перезапустить и как пересоздать чистую БД — в [`docs/handoff/P5.md`](docs/handoff/P5.md) (раздел 4). Сервер слушает только `127.0.0.1` и предназначен для локального показа с синтетическими данными.

## Сценарий показа

1. Создать новый шаблон, добавить четыре типа блоков, настроить оформление, отметить готовность и сохранить. Отсчёт подготовки начинается с создания черновика.
2. Импортировать `data/sample/clients.csv` или `clients.json`. Повтор обновляет существующих клиентов. Показать ошибку из `data/sample/invalid/bad_email.csv`.
3. Создать кампанию с сегментом `demo`, нажать «Запустить мок». Ожидается 99 sent, 1 failed, 0 queued, 99% успеха. Для C100 задан фиксированный учебный отказ.
4. Открыть аналитику, журнал и выгрузить CSV. Повторный ключ запроса не создаёт новую попытку. Аналитик не изменяет данные.
5. **1С (аналитика):** настоящая 1С в веб-приложение не встроена и к БД не подключена. Внешняя обработка `integrations/1c/АналитикаРассылок.epf` (P1) загружает `kpi.csv` и `templates.csv` и строит таблицы и диаграммы. В `demo.mp4` вставлена реальная запись 1С от P1 — **тестовый прогон 14.12.2026 (~19:36 МСК), не финальная сборка**: видны 2 кампании (99/1 и 98/1), Queued пуст, Success rate = 1 (в исходнике `FractionDigits = 0` у `success_rate`, поэтому 0.99 отображается как 1), «Новое письмо» 1,04 мин. Значения **99.0% и 0 queued — из веб-прототипа/CSV, а не с экрана 1С**. EPF проверен по видео P1; повтор другим участником не выполнялся. Свежие экспорты для перезаписи клипа (P2-сборка: кампания `876923b1…`, «Письмо для защиты» `0187a32b…`, 0,0128 мин) — [`docs/verification/1c/final/`](docs/verification/1c/final/README.md). Подробно: [`docs/handoff/P1.md`](docs/handoff/P1.md), [`docs/verification/1c/README.md`](docs/verification/1c/README.md), [`integrations/1c/README.md`](integrations/1c/README.md).

## Проверки

```bash
python3 -m unittest discover -s tests -v
```

- **14.12.2026, macOS 26.7 (arm64), Python 3.14.6, SQLite 3.53.2:** **77 тестов, OK** (9.378 с) на сборке с P2 (`app.py`/`tests` из `work/p2-backend`, коммит `9d78205`, контракт v1.1) — [`docs/verification/frontend/p2-build/test-run.txt`](docs/verification/frontend/p2-build/test-run.txt). До P2 было 42 теста, OK (1.864 с) — [`docs/verification/frontend/test-run.txt`](docs/verification/frontend/test-run.txt).
- **Браузерный прогон P3 UI на P2-сборке (независимый, чистая БД, порт 8863):** Playwright 1.66.0 + Google Chrome 158, viewport 1920×1080; **56/56 проверок OK**, 17 скриншотов, скачаны `delivery-log.csv`, `kpi.csv`, `templates.csv`. Проверены: шаблон из 4 блоков и сохранение, импорт `clients.csv` (101/0) и `bad_email.csv` (0/1), кампания demo → 99/1/0/99.0%, журнал 100/99/1 и фильтр ошибок (C100), аналитика, read-only аналитик (в UI и 403 на запись от сервера), а также контракт P2 v1.1: счётчики импорта `created/updated/unchanged` (повтор `clients.csv` → `unchanged=101`; новый клиент → `created=1`; изменение → `updated=1`), CSV без заголовков → 400, `/mail/send` на draft → 409, повтор `run_id` → `replayed=true`, новый ключ запуска и новая попытка после `finished` → 409, повтор сохранённого `request_id` → 200 без новых записей. Отчёт: [`docs/verification/frontend/README.md`](docs/verification/frontend/README.md), протокол: [`p2-build/ui-run.json`](docs/verification/frontend/p2-build/ui-run.json), скрипт: [`scripts/verify-frontend.mjs`](scripts/verify-frontend.mjs). До P2: 47/47 — [`ui-run.json`](docs/verification/frontend/ui-run.json).
- **1С:** проверка по видео и исходникам P1 — [`docs/verification/1c/README.md`](docs/verification/1c/README.md); EPF на macOS не запускался; EPF идентичен форку P1 (`c249b061…`).
- **Видео:** `demo.mp4` — 89.90 с, H.264 High, 1920×1080, 30 fps, без аудио; ключевые кадры 65–85 с — реальная 1С; проверка — [`docs/defense/video/README.md`](docs/defense/video/README.md). Frontend-часть записана на `698db36` до P2; `web/` после P2 не менялся, видимое поведение перепроверено на P2-сборке (56/56), видео не перезаписывалось.
- **QR:** PNG и SVG на `https://gitverse.ru/tyomakod/local-prototype`; декодирование zxing-cpp подтверждено (1312 px, 300 px, grayscale, растеризованный SVG). Генератор: [`scripts/make-qr.py`](scripts/make-qr.py).
- **Не проверялось:** CI на новой сборке (в GitHub Actions настроены Python 3.11/3.12/3.13, фактический результат проверяйте отдельно); 5 пользовательских замеров времени подготовки (0,01 мин в автопрогоне и 0,38 мин в записи P3 — не человеческие замеры); сканирование QR телефоном; вход на страницу GitVerse без авторизации с другой сети; повторный запуск EPF другим участником.

## Ограничения

- **Стек демонстрационный:** Python standard library, JavaScript и SQLite. Целевой React/FastAPI/PostgreSQL остаётся предложением ([ADR-0004](docs/adr/0004-prototype-stack.md)). 1С — только аналитика, не основной интерфейс и не БД.
- **P2 интегрирован** (ветка `work/p2-backend`, коммит `9d78205`, контракт v1.1): изменены `app.py` и `tests/`, добавлены `docs/integration/api-contract.md`, `docs/handoff/P2.md`, `docs/verification/backend/`. `web/` не менялся. Ограничения P2: статусы `scheduled`/`failed` кампании ручным сценарием не выставляются; `queued` в журнал не пишется (KPI queued всегда 0); нет автоповторов и расписания; интерфейс по-прежнему показывает только «Принято/Ошибок» без `created/updated/unchanged` (счётчики проверены через API).
- **1С:** только загрузка CSV, не прямое подключение к БД; права «только чтение» и запрет записи не проверялись; версия платформы 8.3.24 — со слов P1; EPF проверен по видео, повторно не запускался; `Success rate = 1` в 1С — известный дефект формата (`FractionDigits = 0`), не исправлен; Queued при 0 пуст — причина не установлена.
- **Клип 1С** — тестовый прогон, не финальная сборка; прямая сверка по camp_id/tpl_id не выполнена.
- **Frontend-видео `demo.mp4`** записано до применения P2; `web/` не менялся, UI перепроверен на P2-сборке; видео не перезаписывалось.
- Не реализованы: реальная отправка писем, автоматические повторы и расписание, промышленная очередь, полное администрирование; прямое подключение 1С к БД.
- HTTP-сервер слушает только 127.0.0.1 и предназначен для локального показа с синтетическими данными. Не публикуйте его в интернет.
- GitVerse/GitHub: на 14.12.2026 22:33 МСК корневые страницы отвечали HTTP 200 без авторизации, но сканирование QR телефоном и доступ с другой сети не проверялись; при закрытом доступе нужен согласованный доступ преподавателю (не выдавать за общедоступный QR).

## Команда и документы

Команда: P1 Салахов Герман (1С), P2 Харчев Александр (backend/API), P3 Епихин Ростислав (frontend/видео), P4 Протасова Анастасия (аналитик), P5 Мацейко Артём (тимлид/сборка).

- Handoff: [P1](docs/handoff/P1.md), [P2](docs/handoff/P2.md), [P3](docs/handoff/P3.md), [P4](docs/handoff/P4.md), [P5](docs/handoff/P5.md).
- [Команда и RACI](TEAM.md), [DoR/DoD](CONTRIBUTING.md), [контракт API v1.1](docs/integration/api-contract.md).
- [Карточка](docs/01-charter.md), [требования](docs/02-requirements.md), [архитектура](docs/03-architecture.md), [план](docs/04-progress.md).
- [Фактические проверки](docs/06-verification.md), [ревью](docs/review.md), [подтверждение стека](docs/stack-confirmation.md), [backend-проверки P2](docs/verification/backend/README.md).
- [Материалы P4 — Настя, архив 14.12.2026](docs/team/P4-2026-12-14/README.md): её документация/схемы/протоколы на базе `abbd933`; финальные проверки — выше, в 06 и acceptance.
- [Сценарий демонстрации](docs/defense/demo-scenario.md), [видео и монтаж](docs/defense/video/README.md), [1С-клип](docs/defense/video/1c/README.md), [оформление защиты](docs/mirea-format.md).
- Материалы для показа: [короткая презентация на 5 минут PPTX](docs/defense/final/Защита_Кейс_13_Короткая_5мин.pptx) / [PDF](docs/defense/final/Защита_Кейс_13_Короткая_5мин.pdf) + [текст выступления](docs/defense/final/Текст_выступления_5мин.md); запасная полная версия — [PPTX](docs/defense/final/Защита_Кейс_13_Финальная.pptx) / [PDF](docs/defense/final/Защита_Кейс_13_Финальная.pdf) / [заметки](docs/defense/final/presentation-notes.md); [demo.mp4](docs/defense/video/demo.mp4), [QR](docs/defense/qr-gitverse.png). [Пояснительная записка PDF](docs/defense/Пояснительная_записка_Кейс_13.pdf) — историческая версия 01.12.2026; актуальное состояние — `docs/06-verification.md` и `docs/defense/acceptance.md`.

Документы 01–05 описывают целевой проект и первоначальный план. Текущее состояние исполняемого прототипа отражено в 06 и ADR-0004. Участие членов команды в написании кода, ревью и встречах без подтверждения не приписывается.
