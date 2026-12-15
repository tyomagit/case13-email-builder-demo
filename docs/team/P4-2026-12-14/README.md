# Материалы P4 — Протасова Анастасия (архив 14.12.2026)

Исходный архив: `P4-docs-qa-2026-12-14.zip` (передан Настей 14.12.2026, распакован в `original/`).

## Что внутри

- `original/docs/01-06`, `TEAM.md`, `docs/handoff/P4.md` — документация и handoff P4.
- `original/docs/diagrams/` и `original/docs/images/` — C4 (Context, Container, Component, target Container), ERD SQLite, BPMN, DFD, UML Use Cases и Sequence, QR GitVerse.
- `original/docs/defense/acceptance.md`, `slides-content.md` — сверка и 8-слайдовый план защиты.
- `original/docs/verification/acceptance/2026-12-14-agent-run/` — прогон P4 на базе `abbd933` (50 сценариев, 49 OK, 1 FAIL — A-08), 42 теста, скриншоты, CSV, лог.
- `original/docs/verification/acceptance/f18-template-timing.md` — протокол пяти замеров F-18 (замеры не выполнялись).
- `original/docs/verification/acceptance/p2-review-checklist.md` — чек-лист ревью P2.

## Соотношение с финальной сборкой

Архив Насти собран на базе `abbd933` **до** интеграции P2/P3/P1. В нём: 42 теста, 49/50 сценариев, 21/8 Must, замечание A-08 (цвет кнопки в предпросмотре отличается от сохранённого HTML).

В финальной сборке `integration/hackathon-2026-12-15` (P3 + P2 + P1) это уже учтено:
- P3 выровнял предпросмотр с сохранённым HTML (кнопка `#187b69`, радиус 6 px) и добавил favicon — A-08/З-7 закрыты;
- P2 добавил счётчики импорта `created/updated/unchanged` (З-3) и контракт v1.1;
- итоговые проверки: **77 тестов OK**, приёмка P4 **API 65/65**, **браузер 16/16**, дополнительный UI-прогон **56/56**; Must **20 реализовано / 8 частично / 1 не проверено**;
- 1С-клип остаётся ранним прогоном P1; 1С не подключена; пять человеческих замеров F-18 не выполнены; независимое человеческое ревью/approval не подтверждены.

Актуальные документы — `docs/06-verification.md`, `docs/defense/acceptance.md`, `docs/defense/final/`. Этот архив — вклад Насти и дополнительные схемы/протоколы; старые числа из него в финальных слайдах не используются.