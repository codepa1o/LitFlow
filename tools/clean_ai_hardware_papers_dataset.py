"""
历史格式专用清洗：用正则从「整行文本」中提取 ""..."" 字段与引用数/年份，去引号与空白后写出标准 CSV。

- 输入：项目根目录下 ai_hardware_papers_dataset.csv（或同结构的旧导出）
- 输出：ai_hardware_papers_dataset_clean_utf8.csv（UTF-8 BOM，含 DOI 列共 13 列）

若当前数据已用 csv 模块正常读写，优先使用 repair_papers_csv.py 修复列错位；本脚本适用于无法被 csv.reader 正确解析的遗留文件。
"""
import csv
import os
import re


INPUT_FILE = "ai_hardware_papers_dataset.csv"
# 新版清洗结果文件，使用 UTF-8 BOM，方便 Excel 正常显示中文
OUTPUT_FILE = "ai_hardware_papers_dataset_clean_utf8.csv"


def clean_text(value: str) -> str:
    """清理字段内部的多余引号和空白。"""
    if value is None:
        return ""
    # 去掉换行
    value = value.replace("\r", " ").replace("\n", " ")
    # 合并连续的双引号为一个，再去掉所有剩余的双引号
    value = value.replace('""', '"')
    value = value.replace('"', "")
    # 多个空白合并为一个
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def parse_line(line: str):
    """
    解析原始的一行，返回 13 列：
    [摘要, 作者, 引用数, 来源, 标题, URL, 年份, 作者组织机构, 关键词, 作者关系网, 细分领域(8大主题), 期刊/会议, DOI]
    """
    # 去掉 BOM
    line = line.lstrip("\ufeff").strip()
    if not line:
        return None

    # 提取用 "" 包起来的字符串字段（原文件字符串字段基本都是这种形式）
    string_fields = re.findall(r'""(.*?)""', line)

    # 提取数字字段：引用数 & 年份（假设为整数，年份通常是 4 位）
    # 模式：逗号后跟数字，再跟逗号或引号结束
    number_matches = re.findall(r",\s*(\d+)\s*(?=,|\"|$)", line)

    citations = number_matches[0] if len(number_matches) >= 1 else ""
    year = number_matches[1] if len(number_matches) >= 2 else ""

    if not string_fields:
        # 这一行没法按预期解析，直接跳过
        return None

    # 预期的字符串字段顺序：
    # 0 摘要
    # 1 作者
    # 2 来源
    # 3 标题
    # 4 URL
    # 5 作者组织机构
    # 6 关键词
    # 7 作者关系网
    # 8 细分领域(8大主题)
    # 9 期刊/会议
    # 10 DOI（可能为空）
    #
    # 如果某些行字符串字段数量不足，补空字符串，尽量保证列数一致
    if len(string_fields) < 11:
        string_fields = list(string_fields) + [""] * (11 - len(string_fields))

    string_fields = [clean_text(s) for s in string_fields]

    abstract = string_fields[0]
    authors = string_fields[1] if len(string_fields) > 1 else ""
    source = string_fields[2] if len(string_fields) > 2 else ""
    title = string_fields[3] if len(string_fields) > 3 else ""
    url = string_fields[4] if len(string_fields) > 4 else ""
    org = string_fields[5] if len(string_fields) > 5 else ""
    keywords = string_fields[6] if len(string_fields) > 6 else ""
    author_network = string_fields[7] if len(string_fields) > 7 else ""
    subfield = string_fields[8] if len(string_fields) > 8 else ""
    venue = string_fields[9] if len(string_fields) > 9 else ""
    doi = string_fields[10] if len(string_fields) > 10 else ""

    return [
        abstract,
        authors,
        citations,
        source,
        title,
        url,
        year,
        org,
        keywords,
        author_network,
        subfield,
        venue,
        doi,
    ]


def main():
    root = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(root)

    input_path = os.path.join(project_root, INPUT_FILE)
    output_path = os.path.join(project_root, OUTPUT_FILE)

    if not os.path.exists(input_path):
        raise FileNotFoundError(f"未找到输入文件: {input_path}")

    with open(input_path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()

    if not lines:
        raise RuntimeError("输入文件为空")

    # 直接使用预期的标准表头，避免原始文件表头不规范导致缺列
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
        "DOI",
    ]

    cleaned_rows = []
    for idx, line in enumerate(lines[1:], start=2):
        parsed = parse_line(line)
        if parsed is None:
            # 无法解析的行可以选择跳过，也可以保留原始行；这里先跳过并可在需要时打印日志
            continue
        cleaned_rows.append(parsed)

    # 为了兼容 Excel，使用带 BOM 的 UTF-8 编码（utf-8-sig），
    # 这样直接双击用 Excel 打开时不会出现中文乱码。
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(cleaned_rows)

    print(f"清洗完成，输出文件: {output_path}，共 {len(cleaned_rows)} 条数据。")


if __name__ == "__main__":
    main()

