"""
按「细分领域(8大主题)」对论文做分层抽样/截断，使各主题篇数接近 TARGET_PER_TOPIC（默认每主题 60 篇）。

输入：ai_hardware_papers_dataset.csv
输出：ai_hardware_papers_dataset_balanced.csv

用于演示或训练时缓解主题分布极不均衡；随机性见源码（若需可改为固定随机种子）。
"""
import csv
from collections import defaultdict
from pathlib import Path


# 项目根目录（当前文件的上一级目录）
ROOT = Path(__file__).resolve().parent.parent

# 输入与输出文件
INPUT = ROOT / "ai_hardware_papers_dataset.csv"
OUTPUT = ROOT / "ai_hardware_papers_dataset_balanced.csv"

# 列名（来自 CSV 表头）
COL_YEAR = "年份"
COL_TOPIC = "细分领域(8大主题)"

# 8 大主题的“核心子串”到规范名称的映射
TOPIC_SUBSTR_TO_CANONICAL = {
    "深度学习与神经网络": "深度学习与神经网络",
    "自然语言处理与大模型": "自然语言处理与大模型",
    "计算机视觉与多模态": "计算机视觉与多模态",
    "强化学习与智能体": "强化学习与智能体",
    "图神经网络与知识图谱": "图神经网络与知识图谱",
    "AI安全与可信计算": "AI安全与可信计算",
    "分布式与边缘计算": "分布式与边缘计算",
    "软件工程与智能化开发": "软件工程与智能化开发",
}

# 每个主题目标论文数（可根据需要调整）
TARGET_PER_TOPIC = 60


def main() -> None:
    if not INPUT.exists():
        print(f"找不到原始文件: {INPUT}")
        return

    # 1. 读取原始数据，按主题分组
    with INPUT.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        if fieldnames is None:
            print("读取表头失败。")
            return

        rows_by_topic: dict[str, list[dict]] = defaultdict(list)

        for row in reader:
            raw_topic = (row.get(COL_TOPIC) or "").strip()
            if not raw_topic:
                continue

            # 根据子串匹配到 8 大规范主题
            canonical = None
            for sub, name in TOPIC_SUBSTR_TO_CANONICAL.items():
                if sub in raw_topic:
                    canonical = name
                    break
            if canonical is None:
                # 这一行的“细分领域”不是 8 大主题之一，跳过
                continue

            year_str = (row.get(COL_YEAR) or "").strip()
            if not year_str:
                continue
            try:
                year = int(year_str)
            except ValueError:
                # 年份异常，跳过
                continue

            row["_year_int"] = year
            row[COL_TOPIC] = canonical
            rows_by_topic[canonical].append(row)

    if not rows_by_topic:
        print("按主题分组后为空，请检查列名是否匹配，或原始 CSV 的【细分领域(8大主题)】列是否包含 8 大主题名称。")
        return

    balanced_rows: list[dict] = []

    # 2. 为每个主题做“时间上尽量均匀”的抽样
    for topic, rows in rows_by_topic.items():
        rows.sort(key=lambda r: r["_year_int"])
        n_total = len(rows)

        if n_total <= TARGET_PER_TOPIC:
            selected = rows
        else:
            step = n_total / TARGET_PER_TOPIC
            idxs = [int(i * step) for i in range(TARGET_PER_TOPIC)]
            selected = [rows[i] for i in idxs]

        print(f"主题 [{topic}] 原始 {n_total} 篇，选取 {len(selected)} 篇")
        balanced_rows.extend(selected)

    # 去掉临时字段
    for r in balanced_rows:
        r.pop("_year_int", None)

    # 3. 写出新的均衡数据集
    with OUTPUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(balanced_rows)

    print(f"\n✅ 已生成均衡数据集: {OUTPUT}")
    print("   现在可以用它作为 TopicEvolutionMain 的输入。")


if __name__ == "__main__":
    main()

