# -*- coding: utf-8 -*-
"""
补全 CSV 中「无摘要 / No abstract available」字段。
- arXiv：URL 含 arxiv.org 时批量调 export.arxiv.org API
- Semantic Scholar：从 URL 提取论文 ID，调 graph/v1/paper/{id}（优先于标题搜索）
- 其余：按标题搜索 S2（受 --max-s2 限制）
- 仍无摘要：置空
输出 UTF-8 BOM；可用 --out 写入新文件（避免 Excel 占用源文件）。

环境变量（可选）：SEMANTIC_SCHOLAR_API_KEY 或 S2_API_KEY — 写入后可显著降低 Semantic Scholar 429 限流。
"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ATOM = "{http://www.w3.org/2005/Atom}"
USER_AGENT = "LiteratureDatasetRefetch/1.0 (contact: academic; +https://arxiv.org/help/api/user-manual)"
BATCH = 100
SLEEP_SEC = 3.1
S2_SLEEP_SEC = 3.05


def semantic_scholar_headers() -> dict[str, str]:
    h = {"User-Agent": USER_AGENT}
    key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY") or os.environ.get("S2_API_KEY")
    if key:
        h["x-api-key"] = key.strip()
    return h


def is_placeholder(abstract: str) -> bool:
    if not abstract:
        return True
    s = abstract.strip().strip('"').strip()
    if len(s) < 8:
        return True
    low = s.lower()
    if low.startswith("no abstract available"):
        return True
    if low in ("n/a", "none", "tbd", "abstract not available"):
        return True
    return False


def normalize_url(url: str) -> str:
    """去掉 Excel/错误导出产生的尾部多余引号。"""
    if not url:
        return ""
    u = url.strip()
    while u.endswith('"'):
        u = u[:-1].rstrip()
    return u.strip()


def extract_arxiv_id_from_url(url: str) -> str | None:
    u = normalize_url(url)
    if not u:
        return None
    m = re.search(
        r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)",
        u,
        re.I,
    )
    if m:
        return m.group(1)
    m = re.search(r"arxiv:/?/?([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)", u, re.I)
    if m:
        return m.group(1)
    # 旧版 ID：cs/YYMMNNN、math/0309136 等
    m = re.search(
        r"arxiv\.org/(?:abs|pdf)/([a-z\-]+(?:\.[A-Za-z]+)?/\d{7}(?:v\d+)?)",
        u,
        re.I,
    )
    if m:
        return m.group(1)
    return None


def extract_semantic_scholar_paper_id(url: str) -> str | None:
    """从 S2 页面 URL 取论文 ID（多为 40 位 hex）。"""
    u = normalize_url(url)
    if not u or "semanticscholar.org" not in u.lower():
        return None
    m = re.search(r"semanticscholar\.org/paper/(?:[^/]+/)?([0-9a-f]{40})\b", u, re.I)
    if m:
        return m.group(1)
    return None


def fetch_arxiv_abstracts_batch(ids: list[str]) -> dict[str, str]:
    """返回 id（无版本/有版本）-> 摘要文本。"""
    if not ids:
        return {}
    id_list = ",".join(ids)
    url = "http://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": id_list})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    root = ET.fromstring(data)
    out: dict[str, str] = {}
    for entry in root.findall(f"{ATOM}entry"):
        id_el = entry.find(f"{ATOM}id")
        summ = entry.find(f"{ATOM}summary")
        if id_el is None or summ is None:
            continue
        id_url = (id_el.text or "").strip()
        m = re.search(r"arxiv\.org/abs/([^?#]+)", id_url, re.I)
        key = m.group(1) if m else id_url.rsplit("/", 1)[-1]
        text = " ".join((summ.text or "").split())
        if text:
            out[key] = text
            base = re.sub(r"v\d+$", "", key, flags=re.I)
            if base != key:
                out.setdefault(base, text)
    return out


def fetch_semantic_scholar_abstract_by_id(paper_id: str) -> str | None:
    pid = urllib.parse.quote(paper_id, safe="")
    url = f"https://api.semanticscholar.org/graph/v1/paper/{pid}?fields=abstract"
    for attempt in range(5):
        req = urllib.request.Request(url, headers=semantic_scholar_headers())
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                j = json.loads(resp.read().decode("utf-8"))
            ab = (j.get("abstract") or "").strip()
            return ab if len(ab) > 30 else None
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = min(120, 15 * (2**attempt))
                print(f"    S2 429，等待 {wait}s 后重试 ({attempt + 1}/5)…")
                time.sleep(wait)
                continue
            return None
        except Exception:
            return None
    return None


def try_semantic_scholar_abstract_by_title(title: str) -> str | None:
    """按标题搜索取第一条摘要。"""
    if not title or len(title.strip()) < 10:
        return None
    q = title.strip()[:280]
    url = (
        "https://api.semanticscholar.org/graph/v1/paper/search?"
        + urllib.parse.urlencode({"query": q, "limit": 1, "fields": "abstract,title"})
    )
    for attempt in range(3):
        req = urllib.request.Request(url, headers=semantic_scholar_headers())
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                j = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(min(90, 20 * (attempt + 1)))
                continue
            return None
        except Exception:
            return None
    else:
        return None
    data = j.get("data") or []
    if not data:
        return None
    ab = (data[0].get("abstract") or "").strip()
    return ab if len(ab) > 80 else None


def parse_args() -> tuple[Path, Path | None, bool, int, int | None]:
    root = Path(__file__).resolve().parent.parent
    src = root / "ai_hardware_papers_dataset.csv"
    out: Path | None = None
    skip_s2 = False
    max_s2_title = 500
    max_s2_id: int | None = None
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--skip-s2":
            skip_s2 = True
        elif a.startswith("--max-s2="):
            try:
                max_s2_title = int(a.split("=", 1)[1])
            except ValueError:
                pass
        elif a.startswith("--max-s2-id="):
            try:
                max_s2_id = int(a.split("=", 1)[1])
            except ValueError:
                pass
        elif a == "--out" and i + 1 < len(args):
            i += 1
            out = Path(args[i])
        elif a.startswith("--out="):
            out = Path(a.split("=", 1)[1])
        elif not a.startswith("-"):
            src = Path(a)
        i += 1
    return src, out, skip_s2, max_s2_title, max_s2_id


def main() -> int:
    src, out_override, skip_s2, max_s2_title, max_s2_id_cap = parse_args()
    if not src.is_file():
        print("找不到:", src)
        return 1

    dest = out_override if out_override is not None else src

    bak = src.with_suffix(src.suffix + ".before_abstract_refetch.bak")
    if not bak.exists():
        shutil.copy2(src, bak)
        print("已备份:", bak)

    with open(src, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)
    if not rows:
        print("空文件")
        return 1

    header = rows[0]
    try:
        idx_abs = header.index("摘要")
        idx_url = header.index("URL")
        idx_title = header.index("标题")
    except ValueError:
        idx_abs, idx_url, idx_title = 0, 5, 4

    pending_arxiv: dict[str, list[int]] = {}
    pending_s2_id: dict[str, list[int]] = {}
    need_title: list[int] = []

    for ri, row in enumerate(rows[1:], start=1):
        need = max(idx_abs, idx_url, idx_title)
        if len(row) <= need:
            continue
        ab = row[idx_abs] if idx_abs < len(row) else ""
        url = normalize_url(row[idx_url] if idx_url < len(row) else "")
        if not is_placeholder(ab):
            continue

        if not url or url.lower() in ("no url available", "n/a", "none"):
            need_title.append(ri)
            continue

        aid = extract_arxiv_id_from_url(url)
        if aid:
            pending_arxiv.setdefault(aid, []).append(ri)
            continue

        sid = extract_semantic_scholar_paper_id(url)
        if sid:
            pending_s2_id.setdefault(sid, []).append(ri)
            continue

        need_title.append(ri)

    n_place = sum(len(v) for v in pending_arxiv.values()) + sum(
        len(v) for v in pending_s2_id.values()
    ) + len(need_title)
    print(
        f"需补摘要（占位）: {n_place} 行 | arXiv id: {len(pending_arxiv)} 个 | "
        f"S2 URL 可解析 id: {len(pending_s2_id)} 个 | 仅标题/无 URL: {len(need_title)} 行"
    )

    if skip_s2:
        print("已跳过 Semantic Scholar（--skip-s2）")
        pending_s2_id = {}
        need_title = []

    # 限制 S2 按 id 请求数量（可选）
    if max_s2_id_cap is not None and len(pending_s2_id) > max_s2_id_cap:
        kept: dict[str, list[int]] = {}
        dropped: list[int] = []
        for n, (pid, rilist) in enumerate(pending_s2_id.items()):
            if n < max_s2_id_cap:
                kept[pid] = rilist
            else:
                dropped.extend(rilist)
        pending_s2_id = kept
        need_title.extend(dropped)
        print(f"已按 --max-s2-id 截断，{len(dropped)} 行改走标题搜索或留空")

    need_title = need_title[:max_s2_title]
    print(f"标题搜索 Semantic Scholar 最多: {len(need_title)} 条（--max-s2={max_s2_title}）")

    # 批量 arXiv
    all_ids = list(pending_arxiv.keys())
    arxiv_batches = max(1, (len(all_ids) + BATCH - 1) // BATCH) if all_ids else 0
    fetched: dict[str, str] = {}
    for i in range(0, len(all_ids), BATCH):
        chunk = all_ids[i : i + BATCH]
        print(f"arXiv API 批次 {i // BATCH + 1}/{arxiv_batches}  ids={len(chunk)}")
        part = fetch_arxiv_abstracts_batch(chunk)
        fetched.update(part)
        if i + BATCH < len(all_ids):
            time.sleep(SLEEP_SEC)

    arxiv_filled = 0
    for aid, rilist in pending_arxiv.items():
        abstract = None
        base = re.sub(r"v\d+$", "", aid, flags=re.I)
        for k in (aid, base):
            if k in fetched:
                abstract = fetched[k]
                break
        if not abstract:
            for fk, fv in fetched.items():
                if re.sub(r"v\d+$", "", fk, flags=re.I) == base:
                    abstract = fv
                    break
        if abstract:
            for ri in rilist:
                rows[ri][idx_abs] = abstract
                arxiv_filled += 1

    print(f"arXiv 已写入摘要: {arxiv_filled} 行")

    # S2 按论文 ID
    s2_id_ok = 0
    if not skip_s2 and pending_s2_id:
        total = len(pending_s2_id)
        for j, (pid, rilist) in enumerate(pending_s2_id.items()):
            ab = fetch_semantic_scholar_abstract_by_id(pid)
            if ab:
                for ri in rilist:
                    rows[ri][idx_abs] = ab
                    s2_id_ok += 1
            else:
                for ri in rilist:
                    need_title.append(ri)
            if (j + 1) % 10 == 0 or j + 1 == total:
                print(f"  S2 按 ID 进度 {j+1}/{total}")
            time.sleep(S2_SLEEP_SEC)

    print(f"Semantic Scholar（按 URL 中 ID）: {s2_id_ok} 行")

    # 标题搜索（去重、截断）
    seen = set()
    title_queue: list[int] = []
    for ri in need_title:
        if ri not in seen:
            seen.add(ri)
            title_queue.append(ri)
    title_queue = title_queue[:max_s2_title]

    s2_title_ok = 0
    if not skip_s2 and title_queue:
        for j, ri in enumerate(title_queue):
            row = rows[ri]
            ab = row[idx_abs] if idx_abs < len(row) else ""
            if not is_placeholder(ab):
                continue
            title = row[idx_title] if idx_title < len(row) else ""
            a = try_semantic_scholar_abstract_by_title(title)
            if a:
                rows[ri][idx_abs] = a
                s2_title_ok += 1
            else:
                rows[ri][idx_abs] = ""
            if (j + 1) % 20 == 0:
                print(f"  S2 标题搜索进度 {j+1}/{len(title_queue)}")
            time.sleep(1.05)

    # 仍占位的清空
    cleared = 0
    for ri in range(1, len(rows)):
        row = rows[ri]
        while len(row) < len(header):
            row.append("")
        ab = row[idx_abs] if idx_abs < len(row) else ""
        if is_placeholder(ab):
            row[idx_abs] = ""
            cleared += 1

    print(f"Semantic Scholar（标题搜索）: {s2_title_ok} 行；清空占位摘要: {cleared} 行")

    try:
        with open(dest, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
            w.writerows(rows)
    except PermissionError:
        alt = dest.parent / (dest.stem + "_refetched" + dest.suffix)
        print("无法写入（文件可能被 Excel 占用），尝试:", alt)
        with open(alt, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
            w.writerows(rows)
        print("已保存:", alt)
        return 0

    print("已保存:", dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
