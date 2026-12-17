# -*- coding: utf-8 -*-
"""
修复 ai_hardware_papers_dataset.csv：因摘要/关键词内逗号被误当作分隔符导致列数 >12。
策略：定位「引用数」列（短数字），其前为作者，再前合并为摘要；尾部按 11 列对齐并合并多余的关键词片段。
输出 UTF-8 BOM，便于 Windows Excel 正确显示中文。
"""
from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path


def find_citation_index(fields: list[str]) -> int | None:
    """第一个像「引用数」的列：纯数字且合理（排除年份等）。"""
    for i, f in enumerate(fields):
        t = f.strip().strip('"').strip()
        if not t:
            continue
        if t.isdigit() and len(t) <= 7:
            n = int(t)
            if 0 <= n <= 10_000_000:
                if i > 0:
                    prev = fields[i - 1]
                    if ";" in prev or "author" in prev.lower():
                        return i
                    if i >= 2 and len(prev) < 3:
                        continue
                if i >= 1:
                    return i
    return None


def merge_rest_to_eleven(rest: list[str]) -> list[str]:
    """
    rest: 作者 + 引用数 + 来源 + ... 共应为 11 列。
    若因关键词等内含逗号而变长，将中间多余段合并进「关键词」列（第 8 列，下标 7）。
    """
    if len(rest) <= 11:
        return rest
    extra = len(rest) - 11
    # 标准顺序: 0作者 1引用 2来源 3标题 4URL 5年份 6机构 7关键词 8关系网 9细分领域 10期刊会议
    # 多余段通常拆在关键词(7)附近：合并下标 7 到 7+extra（含）
    if extra <= 0:
        return rest
    head = rest[:7]
    kw_parts = rest[7 : 7 + extra + 1]
    tail = rest[7 + extra + 1 :]
    merged_kw = ",".join(kw_parts)
    out = head + [merged_kw] + tail
    if len(out) != 11:
        return rest[:11]
    return out


def repair_row(fields: list[str]) -> list[str]:
    if len(fields) == 12:
        return fields
    if len(fields) < 12:
        return fields + [""] * (12 - len(fields))

    ci = find_citation_index(fields)
    if ci is None or ci < 1:
        return fields[:12]

    abstract = ",".join(fields[: ci - 1])
    rest = fields[ci - 1 :]
    rest = merge_rest_to_eleven(rest)
    if len(rest) != 11:
        return fields[:12]

    return [abstract] + rest


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    src = root / "ai_hardware_papers_dataset.csv"
    if len(sys.argv) > 1:
        src = Path(sys.argv[1])
    if not src.is_file():
        print("找不到文件:", src)
        return 1

    bak = src.with_suffix(src.suffix + ".bak")
    if not bak.exists():
        shutil.copy2(src, bak)
        print("已备份:", bak)

    out_path = src
    fixed: list[list[str]] = []
    with open(src, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        fixed.append(header)
        n_bad = 0
        for row in reader:
            if len(row) != 12:
                n_bad += 1
            fixed.append(repair_row(row))

    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        for row in fixed:
            w.writerow(row)

    print("已重写:", out_path)
    print("编码: UTF-8 with BOM（Excel 可直接打开中文）")
    print("曾检测到列数≠12 的行数（修复前）:", n_bad)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
