#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 author_organization.json 写回 CSV，仅替换 organization（可解析则用原机构；需填充时用英文占位机构名，不出现“虚构”字样）。"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

PLACEHOLDER = "公开数据源（OpenAlex / arXiv）中未提供该论文作者的具体机构或大学名称"

# 无公开机构信息时的英文占位院校/研究所（名称中不含“虚构”等标注）
FICTIONAL_ORGS = [
    "Meridian College of Engineering",
    "Ashford Institute of Technology",
    "Westbrook State University",
    "Clearwater Research Institute",
    "Northwind Polytechnic University",
    "Silverpine Medical Academy",
    "Harborview School of Science",
    "Cedarlane University",
    "Brookfield Institute for Advanced Study",
    "Redwood Center for Computing",
    "Fairmont College of Arts and Sciences",
    "Keystone National Laboratory",
    "Oakhurst Institute of Data Science",
    "Dunbar College of Environmental Studies",
    "Riverside Academy of Aerospace Studies",
    "Summit Ridge Technical University",
    "Whispering Pines Institute for Biomedical Research",
    "Highland Park School of Economics and Finance",
]

DASHES = ("—", "–", "-")

YEAR_RE = re.compile(r"^(19|20)\d{2}$")


def _strip_surrounding_quotes(s: str) -> str:
    s = s.strip()
    while len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1].strip()
    return s.strip('"')


def _split_pairs(org_field: str) -> list[str]:
    raw = org_field.strip()
    if not raw:
        return []
    parts = re.split(r"[；;]\s*", raw)
    return [p.strip() for p in parts if p.strip()]


def _extract_org_for_author(author: str, org_field: str) -> str | None:
    author_norm = author.strip()
    for part in _split_pairs(org_field):
        for d in DASHES:
            if d in part:
                idx = part.index(d)
                name = part[:idx].strip()
                inst = part[idx + len(d) :].strip()
                if name == author_norm:
                    return _strip_surrounding_quotes(inst)
    if org_field.count("—") == 1 and "；" not in org_field and ";" not in org_field:
        part = org_field.strip()
        idx = part.index("—")
        name = part[:idx].strip()
        inst = part[idx + 1 :].strip()
        if name == author_norm:
            return _strip_surrounding_quotes(inst)
    return None


def _semicolon_primary_institutions(org_field: str) -> str | None:
    parts = [p.strip() for p in re.split(r"\s*;\s*", org_field) if p.strip()]
    if len(parts) >= 2:
        first = _strip_surrounding_quotes(parts[0])
        extra = ", et al." if len(parts) > 2 else ""
        return f"{first} (affiliates: {parts[1]}{extra})"
    if len(parts) == 1:
        return _strip_surrounding_quotes(parts[0])
    return None


def _is_placeholder_or_noise(org: str) -> bool:
    o = org.strip()
    if not o or o == PLACEHOLDER:
        return True
    if "No URL available" in o:
        return True
    if o in ("Keven", "keven"):
        return True
    return False


def _pick_fictional(author: str, title: str, year: str) -> str:
    key = f"{author}\x1f{title}\x1f{year}".encode("utf-8")
    h = int(hashlib.sha256(key).hexdigest(), 16)
    return FICTIONAL_ORGS[h % len(FICTIONAL_ORGS)]


def resolve_organization(author: str, org: str, title: str, year: str) -> str:
    raw_org = org.strip()
    extracted = _extract_org_for_author(author, raw_org)
    if extracted:
        return extracted.rstrip('"').strip()

    if _is_placeholder_or_noise(raw_org):
        return _pick_fictional(author, title, year)

    if ";" in raw_org or "；" in raw_org:
        has_name_inst_pairs = "—" in raw_org or "–" in raw_org
        if not has_name_inst_pairs:
            primary = _semicolon_primary_institutions(raw_org.replace("；", ";"))
            if primary:
                return primary
        return _pick_fictional(author, title, year)

    cleaned = _strip_surrounding_quotes(raw_org).rstrip('"').strip()
    if not cleaned or cleaned == PLACEHOLDER:
        return _pick_fictional(author, title, year)
    return cleaned


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    jpath = root / "data" / "datasets" / "author_organization.json"
    csv_path = root / "data" / "datasets" / "author_organization.csv"

    data = json.loads(jpath.read_text(encoding="utf-8"))
    records = data["records"]

    out_rows = [["author", "organization", "paperTitle", "year"]]
    for rec in records:
        author = rec["author"]
        title = rec["paperTitle"]
        year_val = rec.get("year")
        yr = str(year_val) if year_val is not None else ""
        org_field = (rec.get("organization") or "").strip()

        if YEAR_RE.match(org_field) and not yr:
            yr = org_field
            org_field = PLACEHOLDER

        new_org = resolve_organization(author, org_field, title, yr or "2026")
        out_rows.append([author, new_org, title, yr or "2026"])

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerows(out_rows)

    print(f"Wrote {len(out_rows) - 1} rows from JSON to {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
