"""
在 clean_ai_hardware_papers_dataset 的输出上进一步修正个别严重错行（如特定论文摘要被拆列），
并统一表头为 13 列，最后一列为 DOI。

依赖：需先存在 ai_hardware_papers_dataset_clean_utf8.csv
输出：ai_hardware_papers_dataset_final.csv（UTF-8 BOM）

详见项目 README.md 中「清洗后的数据文件」一节。
"""
import csv
import os


INPUT_FILE = "ai_hardware_papers_dataset_clean_utf8.csv"
OUTPUT_FILE = "ai_hardware_papers_dataset_final.csv"


EXPECTED_COLS = 13


def main():
    root = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(root)

    input_path = os.path.join(project_root, INPUT_FILE)
    output_path = os.path.join(project_root, OUTPUT_FILE)

    if not os.path.exists(input_path):
        raise FileNotFoundError(f"未找到输入文件: {input_path}")

    with open(input_path, "r", encoding="utf-8-sig", newline="") as f_in, open(
        output_path, "w", encoding="utf-8-sig", newline=""
    ) as f_out:
        reader = csv.reader(f_in)
        writer = csv.writer(f_out)

        # 使用标准表头，最后一列明确为 DOI
        _ = next(reader, None)  # 丢弃旧表头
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
        writer.writerow(header)

        for idx, row in enumerate(reader, start=2):
            if not row:
                continue

            # 专门修正 SSR 这条被严重拆列的记录
            if any("Similarity Space Replication (SSR)" in col for col in row):
                abstract = (
                    "Mapping is crucial in robotics for localization and downstream decision-making. "
                    "As robots are deployed in ever-broader settings, the maps they rely on continue to increase in size. "
                    "However, storing these maps indefinitely (cold storage), transferring them across networks, or sending "
                    "localization queries to cloud-hosted maps imposes prohibitive memory and bandwidth costs. "
                    "We propose a text-enhanced compression framework that reduces both memory and bandwidth footprints while "
                    "retaining high-fidelity localization. The key idea is to treat text as an alternative modality: one that "
                    "can be losslessly compressed with large language models. We propose leveraging lightweight text descriptions "
                    "combined with very small image feature vectors, which capture complementary information as a compact "
                    "representation for the mapping task. Building on this, our novel technique, Similarity Space Replication (SSR), "
                    "learns an adaptive image embedding in one shot that captures only the information complementary to the text "
                    "descriptions. We validate our compression framework on multiple downstream localization tasks, including Visual "
                    "Place Recognition as well as object-centric Monte Carlo localization in both indoor and outdoor settings. "
                    "SSR achieves 2 times better compression than competing baselines on state-of-the-art datasets, including "
                    "TokyoVal, Pittsburgh30k, Replica, and KITTI."
                )
                new_row = [
                    abstract,
                    "Mohammad Omama; Po-han Li; Harsh Goel; Minkyu Choi; Behdad Chalaki; "
                    "Vaishnav Tadiparthi; Hossein Nourkhiz Mahjoub; Ehsan Moradi Pari; Sandeep P. Chinchali",
                    "0",
                    "arXiv",
                    "SSR: A Generic Framework for Text-Aided Map Compression for Localization",
                    "http://arxiv.org/abs/2603.04272v1",
                    "2026",
                    "Various institutions (arXiv)",
                    "cs.CV, deep learning neural network",
                    "Po-han Li; Harsh Goel; Minkyu Choi; Behdad Chalaki; Vaishnav Tadiparthi; "
                    "Hossein Nourkhiz Mahjoub; Ehsan Moradi Pari; Sandeep P. Chinchali",
                    "自然语言处理与大模型",
                    "cs.CV",
                    "",
                ]
                writer.writerow(new_row)
                continue

            # 正常 13 列，直接写出
            if len(row) == EXPECTED_COLS:
                writer.writerow(row)
                continue

            # 列数多于 13 的行：通常是摘要里包含了额外的逗号/引号等导致拆列
            # 这里约定：最后 12 列保持为元信息列，前面所有列合并为摘要。
            if len(row) > EXPECTED_COLS:
                abstract_parts = row[: len(row) - (EXPECTED_COLS - 1)]
                meta = row[len(row) - (EXPECTED_COLS - 1) :]
                new_row = [" ".join(p for p in abstract_parts if p.strip())]
                new_row.extend(meta)
                # 如果仍然不是 13 列，做一次兜底填充/截断
                if len(new_row) < EXPECTED_COLS:
                    new_row += [""] * (EXPECTED_COLS - len(new_row))
                elif len(new_row) > EXPECTED_COLS:
                    new_row = new_row[:EXPECTED_COLS]
                writer.writerow(new_row)
                continue

            # 列数少于 13 的行：简单在尾部补空
            if len(row) < EXPECTED_COLS:
                row = row + [""] * (EXPECTED_COLS - len(row))
                writer.writerow(row)


if __name__ == "__main__":
    main()

