"""Среднее время подготовки шаблонов F18-1…F18-5 по выгрузке templates.csv (F-18).

Запуск: python3 docs/verification/acceptance/f18_average.py templates.csv [--prefix F18-]
Берёт created_at/ready_at из выгрузки приложения и сам ничего не измеряет.
"""
import argparse
import csv
from datetime import datetime

ap = argparse.ArgumentParser()
ap.add_argument('csv_path')
ap.add_argument('--prefix', default='F18-')
args = ap.parse_args()

with open(args.csv_path, encoding='utf-8-sig', newline='') as f:
    rows = [r for r in csv.DictReader(f) if r['name'].startswith(args.prefix)]

print('| № | Шаблон | created_at (UTC) | ready_at (UTC) | Минуты |')
print('| --- | --- | --- | --- | --- |')
values = []
for i, r in enumerate(sorted(rows, key=lambda r: r['name']), 1):
    if not r['ready_at']:
        print(f"| {i} | {r['name']} | {r['created_at']} | — | не готов |")
        continue
    minutes = (datetime.fromisoformat(r['ready_at']) - datetime.fromisoformat(r['created_at'])).total_seconds() / 60
    values.append(minutes)
    print(f"| {i} | {r['name']} | {r['created_at']} | {r['ready_at']} | {minutes:.2f} |")
if values:
    avg = sum(values) / len(values)
    print(f'\nЗамеров: {len(values)}; среднее: {avg:.2f} мин; критерий ≤ 10 мин: {"выполнен" if avg <= 10 else "не выполнен"}')
    if len(values) != 5:
        print('Внимание: для T-F-18 нужно ровно пять готовых замеров.')
else:
    print('\nНет готовых шаблонов с префиксом', args.prefix)
