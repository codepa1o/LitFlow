# -*- coding: utf-8 -*-
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from clean_refetched_test_dataset import parse_physical_line, rebuild_row, parse_standard_quoted_line

p = ROOT / "ai_hardware_papers_dataset_refetched_test.csv"
lines = p.read_text(encoding="utf-8-sig").splitlines()

for idx in [1, 424, 425, 425, 426, 956, 960, 1535, 1551]:
    if idx >= len(lines):
        continue
    line = lines[idx]
    row = parse_physical_line(line)
    print("=== line", idx + 1, "starts", line[:40])
    if row:
        print(" abs", (row[0][:60] + "...") if len(row[0]) > 60 else row[0])
        print(" author", row[1][:50])
        print(" title", row[4][:60])
        print(" url", row[5][:70])
        print(" kw", row[8][:50], "venue", row[11][:40])
    else:
        print(" FAILED")
