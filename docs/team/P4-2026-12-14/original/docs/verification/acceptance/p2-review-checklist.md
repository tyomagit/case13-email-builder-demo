# Чек-лист ревью PR P2 (сервер и API) — для P4

Состояние на 14.12.2026, 22:3x МСК: в `gitverse.ru/tyomakod/local-prototype` **0 запросов на слияние**, открытых и закрытых, и только 2 ветки (`main`, `feat/local-prototype`). Ревьюить пока нечего. Этот файл — заготовка: ревью пишет и публикует P4 со своего аккаунта, когда P2 откроет PR. Агент от имени P2 или P4 в GitVerse не пишет.

## Перед ревью

1. Записать номер PR, ветку, базу (ожидается `feat/local-prototype` @ `abbd933` или SHA, который назовёт тимлид) и head SHA.
2. Убедиться, что PR меняет только файлы P2: `app.py`, `tests/`, при необходимости `data/sample/`. Изменения в `docs/01–06`, `TEAM.md`, `docs/images/`, `docs/diagrams/`, `docs/defense/slides-content.md`, `docs/defense/acceptance.md` и `docs/verification/acceptance/` относятся к P4 и требуют отдельного согласования.
3. Чистый прогон на head SHA:
   ```bash
   git fetch && git switch --detach <head SHA>
   python3 -m unittest discover -s tests -v
   python3 docs/verification/acceptance/run_acceptance.py --repo . --out /tmp/p2-review
   ```
   Сравнить с базой: 42 теста OK; 49 из 50 сценариев OK, A-08 — известное замечание З-1.

## Что проверить по коду (риски из сверки P4)

| Область | Вопрос ревью | Где в базе |
| --- | --- | --- |
| Идемпотентность | Сохранены ли `UNIQUE(request_id)`, `BEGIN IMMEDIATE`, проверка «тот же ключ — тот же payload» (409)? Проходят ли A-23 … A-26 и `test_concurrent_duplicate_requests_create_one_attempt`? | `Store._send`, `Store.run` |
| Согласие | Проверяется ли согласие перед **каждой** новой попыткой, остаётся ли история журнала неизменной (A-27 … A-29)? | `Store._send`, `Store.consent` |
| KPI | Считается ли итог по последней попытке на пару (camp_id, client_id), `success_rate = sent/(sent+failed)`, при пустом знаменателе — `None` / «Нет данных»? | VIEW `analytics_outcomes`, `Store.state` |
| Статусы F-11 | Если PR добавляет `scheduled`/`failed`: какие переходы допустимы, есть ли тест на недопустимый переход? (В базе используются только draft → processing → finished, замечание З-2) | `Store.run` |
| Импорт UC-2 | Если PR добавляет счётчики «создано / обновлено / без изменений»: совпадают ли они с фактом при повторном импорте `clients.csv` (101 / 0 / 101)? (Замечание З-3) | `Store.import_clients` |
| Права | Доступна ли запись по-прежнему только `marketer`/`admin`; проверяются ли CSRF, Origin и Host на каждом новом маршруте? Не попадают ли `password_hash` и `sessions` в `/api/state` и CSV? | `Store.allow`, `Handler.do_POST`, `Store.state` |
| Ошибки NFR-06 | Понятно ли сообщение при недоступной БД, нет ли 15-секундного ожидания без ответа (A-48, замечание З-5)? | `Store.connect(timeout=15)`, `Handler` |
| CSV | Сохранены ли UTF-8 BOM, порядок колонок, экранирование `= + - @` (A-46)? Заголовок журнала `camp_id,client_id,status,ts,error,request_id` нужен 1С (P1) — не меняйте его без согласования | `Handler.do_GET`, `exports` |
| Безопасность HTML | Экранирование текста, только `http(s)`-ссылки, цвет `#RRGGBB`, размер 12–48 (A-41, A-42) | `clean_blocks`, `render_html` |
| Тесты | Есть ли новый тест на каждое новое поведение, без искусственных timestamps для F-18? | `tests/test_app.py` |
| Документация | Обновлены ли README и контракт API, если менялись маршруты? Изменения в чужих документах — отдельным запросом | — |

## Шаблон комментария (P4 заполняет своими словами)

```
Ревью P4 (Протасова А.), <дата>, head <SHA>, база <SHA>.
Прогон: unittest — <N> OK / <M> FAIL; run_acceptance — <x>/50 OK (A-08 — известное З-1).
Проверено: <список областей из таблицы>.
Замечания: 1) <файл:строка — что и почему>; 2) …
Решение: approve / request changes. Merge выполняет тимлид.
```
