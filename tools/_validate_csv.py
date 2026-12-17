# -*- coding: utf-8 -*-
import csv
from collections import Counter
from pathlib import Path

p = Path(__file__).resolve().parent.parent / "ai_hardware_papers_dataset_refetched_test.csv"
with open(p, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f))

print("rows", len(rows) - 1)
c = Counter(len(r) for r in rows[1:])
print("col counts", dict(c))

empty_abs = sum(1 for r in rows[1:] if not r[0].strip())
print("empty abstract", empty_abs)

bad_url = [
    r
    for r in rows[1:]
    if r[5]
    and not r[5].lower().startswith("http")
    and "no url" not in r[5].lower()
]
print("bad url", len(bad_url))
for r in bad_url[:5]:
    print(" ", r[3], r[4][:50], "| url:", r[5][:60])

cr = [r for r in rows[1:] if r[3] == "CrossRef"]
print("crossref", len(cr))
print("crossref sample", cr[0][:7])
print("crossref with abstract", sum(1 for r in cr if r[0].strip() and r[0].lower() != "no abstract available"))

# line 425 area - Hong Zhou
for r in rows[1:]:
    if "Hong Zhou" in r[1] and "multi-graph" in r[4]:
        print("Hong Zhou row", r[:7], "kw", r[8][:40])
        break
