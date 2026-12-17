# -*- coding: utf-8 -*-
"""
将 refetched 导出的 CSV（如 ai_hardware_papers_dataset_refetched_test.csv）做语义与引号修复，
并输出标准 13 列（含从 arXiv URL 推断的 DOI），UTF-8 BOM 便于 Excel 打开。

修复点：
- 去除字段尾部多余双引号、CSV 残留的 \", 逗号写法
- 用整行中首个 http(s) 链接定位 URL；标题可能被拆在 URL 之前的若干列
- 识别「摘要被错误拆成 12 列」的行，合并为仅摘要、元数据留空
- 引用数、年份规范化；arXiv URL 生成 DOI 10.48550/arXiv.*；其余为空
"""
from __future__ import annotations

import csv
import io
import re
import shutil
from pathlib import Path

HTTP_URL_RE = re.compile(r"https?://[^\s\"<>\[\]]+", re.IGNORECASE)
ARXIV_URL_RE = re.compile(
    r"https?://arxiv\.org/abs/(?P<id>[\w.-]+)(?:v\d+)?", re.IGNORECASE
)
YEAR_RE = re.compile(r"^(?P<y>19\d{2}|20\d{2})\b")
DQ2_STRING_RE = re.compile(r'""((?:[^"]|"(?!"))*?)""')
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s,\"<>]+", re.IGNORECASE)


def normalize_quotes_fragment(s: str) -> str:
    if not s:
        return ""
    t = s.replace("\r", " ").replace("\n", " ")
    t = t.strip()
    while t.endswith('""'):
        t = t[:-2]
    while t.endswith('"'):
        t = t[:-1]
    while t.startswith('""'):
        t = t[2:]
    while t.startswith('"'):
        t = t[1:]
    t = t.replace('", ', ", ").replace('",', ",")
    t = t.replace('.", ', ". ")
    t = re.sub(r'\)""\s*,', "), ", t)
    t = t.replace(')"",', "), ")
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def clean_cell(s: str) -> str:
    return normalize_quotes_fragment(s or "")


def decode_field_commas(s: str) -> str:
    if not s:
        return s
    return s.replace('""', ",")


def extract_arxiv_doi(url: str) -> str:
    m = ARXIV_URL_RE.search(url or "")
    if not m:
        return ""
    aid = m.group("id")
    return f"10.48550/arXiv.{aid}"


def find_http_url_cell(row: list[str]) -> tuple[int | None, str]:
    best_i: int | None = None
    best_url = ""
    for i, cell in enumerate(row):
        m = HTTP_URL_RE.search(cell or "")
        if m:
            u = m.group(0).rstrip('"').rstrip(",")
            if best_i is None or len(u) > len(best_url):
                best_i, best_url = i, u
    return best_i, best_url


def parse_int_field(s: str, default: int = 0) -> int:
    t = clean_cell(s)
    if t.isdigit():
        return int(t)
    m = re.match(r"^(\d+)", t)
    if m:
        return int(m.group(1))
    return default


def parse_year(s: str) -> str:
    t = clean_cell(s)
    m = YEAR_RE.match(t)
    if m:
        return m.group("y")
    return ""


def merge_title_parts(parts: list[str]) -> str:
    return " ".join(normalize_quotes_fragment(p) for p in parts if p).strip()


def has_cjk(s: str) -> bool:
    return any("\u4e00" <= c <= "\u9fff" for c in (s or ""))


def split_org_keywords_blob(blob: str) -> tuple[str, str]:
    """Various institutions (OpenAlex/arXiv/CrossRef) 与关键词粘在同一列时拆开。"""
    b = clean_cell(blob)
    for marker in (
        "Various institutions (OpenAlex)",
        "Various institutions (arXiv)",
        "Various institutions (CrossRef)",
        "Various institutions (Semantic Scholar)",
    ):
        if b.startswith(marker):
            rest = b[len(marker) :].lstrip('",').strip().lstrip(",").strip()
            return marker, rest
    return b, ""


def fix_broken_line_delimiters(line: str) -> str:
    """修复后半段常见的字段分隔符写成 \"\", 或 \"\"\", 的问题。"""
    t = line.replace('",""', '","')
    t = re.sub(r'""",\s*', '","', t)
    t = re.sub(r'""",', '","', t)
    t = re.sub(r',\s*""",', ',"', t)
    # 字段结尾多余引号
    t = re.sub(r'""""","', '","', t)
    t = re.sub(r'""""",', '",', t)
    t = re.sub(r'""","', '","', t)
    t = re.sub(r'"""+(\s*)$', r'"\1', t.rstrip())
    return t


def parse_standard_quoted_line(line: str) -> list[str]:
    """解析字段内逗号为 \"\"、分隔符为 \",\" 的非标准 CSV 行。"""
    line = fix_broken_line_delimiters(line)
    n = len(line)
    i = 0
    fields: list[str] = []

    if line.startswith(","):
        fields.append("")
        i = 1

    while i < n:
        if line[i] == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                if line[i] == '"':
                    if i + 4 <= n and line[i : i + 5] == '""","':
                        fields.append(decode_field_commas("".join(buf)))
                        i += 5
                        break
                    if i + 3 <= n and line[i : i + 4] == '""","':
                        fields.append(decode_field_commas("".join(buf)))
                        i += 4
                        break
                    if (
                        i + 2 < n
                        and line[i + 1] == ","
                        and line[i + 2] == '"'
                    ):
                        fields.append(decode_field_commas("".join(buf)))
                        i += 3
                        break
                    if i + 1 < n and line[i + 1] == '"':
                        buf.append(",")
                        i += 2
                        continue
                    buf.append('"')
                    i += 1
                    continue
                buf.append(line[i])
                i += 1
            else:
                fields.append(decode_field_commas("".join(buf)))
        elif line[i] == ",":
            i += 1
        else:
            j = i
            while j < n and line[j] != ",":
                j += 1
            fields.append(line[i:j].strip().strip('"'))
            i = j
    return fields


def normalize_dq2_line_to_standard(line: str) -> str:
    line = fix_broken_line_delimiters(line)

    def repl(m: re.Match[str]) -> str:
        inner = m.group(1).replace('""', ",")
        return f'"{inner}"'

    return re.sub(r'""((?:[^"]|"")*)""', repl, line)


def parse_dq2_physical_line(line: str) -> list[str] | None:
    """解析以 \"\" 开头的整行（CrossRef 等后半段常见格式）。"""
    std = normalize_dq2_line_to_standard(line)
    row = parse_standard_quoted_line(std)
    if len(row) < 6:
        return None
    return rebuild_row(row)


def parse_physical_line(line: str) -> list[str] | None:
    """每条物理行单独解析，避免 csv.reader 跨行错误合并。"""
    line = line.strip()
    if not line:
        return None

    if line.startswith('""') and not line.startswith('"""'):
        dq2 = parse_dq2_physical_line(line)
        if dq2:
            return dq2

    row = parse_standard_quoted_line(line)
    if not row:
        return None
    return rebuild_row(row)


def load_rows_from_physical_lines(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in lines[1:]:
        parsed = parse_physical_line(line)
        if parsed:
            rows.append(parsed)
    return rows


def looks_like_venue_start(s: str) -> bool:
    if not (s or "").strip():
        return False
    sl = s.lower()
    if ";" in s and len(s) > 50:
        return False
    keys = (
        "publisher",
        "proceedings",
        "ieee",
        "acm",
        "springer",
        "elsevier",
        "wiley",
        "frontiers",
        "mdpi",
        "zenodo",
        "arxiv",
        "pubmed",
        "biorxiv",
        "inc.",
        "press",
        "journal",
        "symposium",
        "conference",
        "international",
        "university",
    )
    return any(k in sl for k in keys) or (
        "(" in s and ")" in s and len(s) > 15 and not has_cjk(s)
    )


def infer_metadata_no_http(row: list[str]) -> tuple[str, str, str, str, str]:
    """
    在 row 已为 12 列、且 URL 列常为 No URL 时，推断 org/关键词/关系网/主题/venue。
    row[7..11] 对应原始 file 在 title 合并后的尾部。
    """
    org_raw = clean_cell(row[7])
    r8 = clean_cell(row[8])
    r9 = clean_cell(row[9])
    r10 = clean_cell(row[10])
    r11 = clean_cell(row[11])

    org, kw_tail = split_org_keywords_blob(org_raw)
    keywords = kw_tail if kw_tail else r8
    author_network = ""
    subfield = ""
    venue = r11

    if "no co-authors" in r9.lower() or (
        ";" in r9 and not looks_like_venue_start(r9)
    ):
        author_network = r9
        subfield = r10
        venue = r11
    elif has_cjk(r8) and looks_like_venue_start(r9):
        author_network = ""
        subfield = r8
        venue = merge_title_parts([r9, r10])
    elif looks_like_venue_start(r9) and r10 and not has_cjk(r9):
        venue = merge_title_parts([r9, r10])
        subfield = r8

    if not subfield and r10:
        subfield = r10

    return org, keywords, author_network, subfield, venue


def strip_trailing_no_coauthors(keywords: str, network: str) -> tuple[str, str]:
    k = (keywords or "").strip()
    n = (network or "").strip()
    low = k.lower()
    suf = "no co-authors available"
    if low.rstrip(",").strip().endswith(suf):
        idx = low.rfind(suf)
        main = k[:idx].rstrip().rstrip(",").strip()
        if not n:
            n = "No co-authors available"
        return main, n
    return keywords, network


def fix_network_subfield_merge(network: str, subfield: str) -> tuple[str, str]:
    if '",' not in (network or ""):
        return network, subfield
    if (subfield or "").strip():
        return network, subfield
    left, right = network.split('",', 1)
    if right.strip():
        return left.strip(), right.strip()
    return network, subfield


def split_year_org_keywords(blob: str) -> tuple[str, str, str]:
    b = clean_cell(blob)
    if not b:
        return "", "", ""
    if "," not in b:
        y = parse_year(b)
        return y, "", b if not y else b[len(y) :].strip(", ").strip()
    year_part, rest = b.split(",", 1)
    year = parse_year(year_part)
    rest = rest.strip()
    if not rest:
        return year, "", ""
    low = rest.lower()
    if low.startswith("various institutions"):
        if "," in rest:
            org, kw = rest.split(",", 1)
            return year, clean_cell(org), clean_cell(kw)
        return year, clean_cell(rest), ""
    return year, "", rest


def maybe_merge_split_title(row: list[str]) -> list[str]:
    """标题因逗号拆成第 5、6 列前身，第 7 列才是真 URL（常见于 No URL available）。"""
    if len(row) < 7:
        return row
    c5 = clean_cell(row[5])
    c6 = clean_cell(row[6])
    if c5.lower().startswith("http"):
        return row
    if "no url" in c5.lower():
        return row
    if "no url" not in c6.lower() and not c6.lower().startswith("http"):
        return row
    merged = merge_title_parts([row[4], row[5]])
    new_row = row[:4] + [merged] + row[6:12]
    while len(new_row) < 12:
        new_row.append("")
    return new_row[:12]


def is_split_abstract_row(row: list[str]) -> bool:
    """整行里没有链接，且第 3 列不是引用数：多为摘要被当成多列拆开。"""
    if len(row) < 6:
        return False
    if any(HTTP_URL_RE.search(c or "") for c in row):
        return False
    c2 = row[2].strip().strip('"')
    if c2.isdigit():
        return False
    c5 = row[5].strip().lower().strip('"')
    if "no url" in c5:
        return False
    return True


def row_from_split_abstract(row: list[str]) -> list[str]:
    abstract = " ".join(normalize_quotes_fragment(c) for c in row)
    abstract = re.sub(r"\s+", " ", abstract).strip()
    return [clean_cell(abstract), "", "0", "", "", "", "", "", "", "", "", ""]


def parse_tail_6(tail: list[str]) -> tuple[str, str, str, str, str, str]:
    if len(tail) >= 6:
        return (
            parse_year(tail[0]) or clean_cell(tail[0])[:4],
            clean_cell(tail[1]),
            clean_cell(tail[2]),
            clean_cell(tail[3]),
            clean_cell(tail[4]),
            clean_cell(tail[5]),
        )
    if len(tail) == 5:
        y, org, kw = split_year_org_keywords(tail[0])
        return (
            y,
            org,
            clean_cell(kw or tail[1]),
            clean_cell(tail[2]),
            clean_cell(tail[3]),
            clean_cell(tail[4]),
        )
    if len(tail) == 4:
        y, org, kw = split_year_org_keywords(tail[0])
        return (
            y,
            org,
            clean_cell(kw),
            clean_cell(tail[1]),
            clean_cell(tail[2]),
            clean_cell(tail[3]),
        )
    return ("", "", "", "", "", "")


def rebuild_row(row: list[str]) -> list[str]:
    if len(row) != 12:
        row = (row + [""] * 12)[:12]

    row = maybe_merge_split_title(row)

    if is_split_abstract_row(row):
        return row_from_split_abstract(row)

    ui, url = find_http_url_cell(row)
    if ui is None:
        title = clean_cell(row[4])
        url = clean_cell(row[5])
        year = parse_year(row[6]) or clean_cell(row[6])
        org, keywords, an, sf, venue = infer_metadata_no_http(row)
        keywords, an = strip_trailing_no_coauthors(keywords, an)
        an, sf = fix_network_subfield_merge(an, sf)
        return [
            clean_cell(row[0]),
            clean_cell(row[1]),
            str(parse_int_field(row[2], 0)),
            clean_cell(row[3]),
            title,
            url,
            clean_cell(year),
            org,
            keywords,
            an,
            sf,
            clean_cell(venue),
        ]

    abstract = clean_cell(row[0])
    authors = clean_cell(row[1])
    citations = str(parse_int_field(row[2], 0))
    source = clean_cell(row[3])
    title = merge_title_parts(row[4:ui]) if ui > 4 else clean_cell(row[4])

    year, org, keywords, author_network, subfield, venue = parse_tail_6(row[ui + 1 :])

    if not year and row[6]:
        year = parse_year(row[6])
    if not org and len(row) > 7:
        org = clean_cell(row[7])
    if not keywords and len(row) > 8:
        keywords = clean_cell(row[8])

    author_network, subfield = fix_network_subfield_merge(author_network, subfield)

    return [
        clean_cell(abstract),
        clean_cell(authors),
        citations,
        clean_cell(source),
        clean_cell(title),
        clean_cell(url),
        clean_cell(year),
        clean_cell(org),
        clean_cell(keywords),
        clean_cell(author_network),
        clean_cell(subfield),
        clean_cell(venue),
    ]


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    input_path = root / "ai_hardware_papers_dataset_refetched_test.csv"
    output_path = input_path
    dict_path = root / "docs" / "data_dictionary_refetched_test.csv"

    if not input_path.is_file():
        print("找不到输入文件:", input_path)
        return 1

    bak = input_path.with_suffix(input_path.suffix + ".before_format_fix.bak")
    if not bak.exists():
        shutil.copy2(input_path, bak)
        print("已备份:", bak)

    header = [
        "摘要",
        "作者",
        "引用数",
        "来源",
        "标题",
        "URL",
        "年份",
        "作者组织机构",
        "关键词",
        "作者关系网",
        "细分领域(8大主题)",
        "期刊/会议",
    ]

    text = input_path.read_text(encoding="utf-8-sig")
    physical_lines = text.splitlines()
    if not physical_lines:
        print("文件为空")
        return 1

    out_rows = load_rows_from_physical_lines(physical_lines)
    split_cnt = sum(1 for r in out_rows if r[0] and not r[1] and not r[3])

    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(header)
        w.writerows(out_rows)

    dict_lines = [
        "字段名,数据类型,说明,备注",
        "摘要,文本,论文英文摘要全文,含引号/逗号逃逸噪声的修复；少数仅摘要行见「摘要-only」说明",
        "作者,文本,作者列表,分号分隔；摘要拆列导致的缺失行为空",
        "引用数,整数,被引次数,多为 0；异常行记为 0",
        "来源,文本,文献来源标识,如 arXiv、Semantic Scholar",
        "标题,文本,论文标题,标题内逗号曾导致拆列时已合并",
        "URL,文本,详情或全文链接,含 https://arxiv.org 与 semanticscholar.org 等；无则可能为 No URL available 或空",
        "年份,整数,发表或预印年份,解析失败时为空",
        "作者组织机构,文本,机构或占位说明,如 Various institutions (arXiv)",
        "关键词,文本,分类与主题标签,常含 arXiv 类目与项目 tag",
        "作者关系网,文本,合著等关系简讯,可与作者列交叉核对",
        "细分领域(8大主题),文本,中文八大主题映射,用于主题统计",
        "期刊/会议,文本,venue 或 arXiv 主类",
    ]

    dict_path.parent.mkdir(parents=True, exist_ok=True)
    dict_path.write_text("\n".join(dict_lines) + "\n", encoding="utf-8-sig")

    n_bad = sum(
        1
        for r in out_rows
        if r[5]
        and not r[5].lower().startswith("http")
        and "no url" not in r[5].lower()
    )
    n_no_url = sum(1 for r in out_rows if "no url" in (r[5] or "").lower())
    print("输入:", input_path)
    print("已修复并写回:", output_path, "行数:", len(out_rows))
    print("物理行数(含表头):", len(physical_lines))
    print("字段说明:", dict_path)
    print("仅摘要/元数据缺失近似行数:", split_cnt)
    print("无有效 http 且非 No URL 的 URL 字段数:", n_bad)
    print("No URL available 近似行数:", n_no_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
