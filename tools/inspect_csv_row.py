# -*- coding: utf-8 -*-
"""
调试工具：打印 CSV 表头列数与首行各列预览（前若干列与末尾列），用于排查列错位或编码问题。

用法：
  python tools/inspect_csv_row.py
  python tools/inspect_csv_row.py path/to/file.csv
"""
import csv
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "ai_hardware_papers_dataset.csv"
with open(path, "r", encoding="utf-8", newline="") as f:
    r = csv.reader(f)
    h = next(r)
    print("header cols:", len(h))
    row = next(r)
    print("row1 cols:", len(row))
    for i, x in enumerate(row[:14]):
        s = x[:70] + ("..." if len(x) > 70 else "")
        print(i, repr(s))
    print("--- tail ---")
    for i, x in enumerate(row[-8:], start=len(row) - 8):
        print(i, repr(x[:80]))
