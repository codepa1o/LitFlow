# -*- coding: utf-8 -*-
import csv
from collections import Counter
from pathlib import Path

p = Path(__file__).resolve().parent.parent / "ai_hardware_papers_dataset_refetched_test.csv"
lines = p.read_text(encoding="utf-8-sig").splitlines()
print("physical lines:", len(lines))

starts = Counter()
for ln in lines[1:]:
    s = ln.lstrip()
    if not s:
        starts["empty"] += 1
    elif s.startswith(","):
        starts["comma"] += 1
    elif s.startswith('""'):
        starts["dq2"] += 1
    elif s.startswith('"'):
        starts["dq1"] += 1
    else:
        starts["other"] += 1
print("line starts:", dict(starts))

with open(p, "r", encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f))
print("csv rows:", len(rows) - 1)

for i, ln in enumerate(lines[1:], 2):
    if ln.lstrip().startswith(","):
        print("first comma line:", i)
        break

for i, ln in enumerate(lines[1:], 2):
    s = ln.lstrip()
    if s.startswith('""') and not s.startswith('"""'):
        print("first dq2 line:", i, s[:100])
        break

# sample problematic rows from csv
for idx, row in enumerate(rows[1:], 2):
    if row[0].strip() == "" and row[1].strip():
        print("empty abstract sample csv line", idx, row[1][:50], row[3])
        break

for idx, row in enumerate(rows[1:], 2):
    if "CrossRef" in row[3] and idx > 900:
        print("crossref sample", idx, "cols", len(row), row[4][:60])
        break
