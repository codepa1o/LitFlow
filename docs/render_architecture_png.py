"""Render system architecture diagram to PNG via matplotlib."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = Path(__file__).resolve().parent / "architecture.png"

# inches, high DPI for crisp export
FIG_W, FIG_H = 11.5, 12.2
DPI = 200

BG = "#f7f9fc"
STROKE = "#3d6ea8"
STROKE_LIGHT = "#8eb4e0"
FILL_BOX = "#e8f2fc"
TEXT = "#1a2332"
SUB = "#4a5568"
ARROW = "#5b7fb8"


def add_layer(ax, x, y, w, h, title, zorder=1):
    p = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.02,rounding_size=0.015",
        linewidth=2,
        edgecolor=STROKE,
        facecolor="white",
        zorder=zorder,
    )
    ax.add_patch(p)
    ax.text(
        x + w / 2,
        y + h - 0.09,
        title,
        ha="center",
        va="top",
        fontsize=11.5,
        fontweight="bold",
        color=TEXT,
        fontfamily="Microsoft YaHei",
        zorder=zorder + 1,
    )


def add_box(ax, x, y, w, h, lines, sublines=None):
    sublines = sublines or []
    p = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.015,rounding_size=0.012",
        linewidth=1.2,
        edgecolor=STROKE_LIGHT,
        facecolor=FILL_BOX,
        zorder=2,
    )
    ax.add_patch(p)
    if not sublines and len(lines) == 1:
        ax.text(
            x + w / 2,
            y + h / 2,
            lines[0],
            ha="center",
            va="center",
            fontsize=10,
            fontweight="600",
            color=TEXT,
            fontfamily="Microsoft YaHei",
            zorder=3,
        )
        return
    top = y + h - 0.025
    for i, t in enumerate(lines):
        ax.text(
            x + w / 2,
            top - i * 0.042,
            t,
            ha="center",
            va="top",
            fontsize=10 if i == 0 else 9,
            fontweight="600" if i == 0 else "normal",
            color=TEXT if i == 0 else SUB,
            fontfamily="Microsoft YaHei",
            zorder=3,
        )
    for j, t in enumerate(sublines):
        ax.text(
            x + w / 2,
            y + 0.028 + j * 0.038,
            t,
            ha="center",
            va="bottom",
            fontsize=8.5,
            color=SUB,
            fontfamily="Microsoft YaHei",
            zorder=3,
        )


def arrow_v(ax, x, y_bottom, y_top, zorder=10):
    ax.add_patch(
        FancyArrowPatch(
            (x, y_bottom),
            (x, y_top),
            arrowstyle="-|>",
            mutation_scale=12,
            linewidth=1.8,
            color=ARROW,
            zorder=zorder,
        )
    )


def main():
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H), dpi=DPI)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)

    m = 0.045
    cw = (1 - 2 * m - 0.06) / 3
    gap = 0.03
    cx = 0.5

    # --- Layer 1
    y1 = 0.82
    h1 = 0.14
    add_layer(ax, m, y1, 1 - 2 * m, h1, "交互层（DeerFlow Workspace）")
    bx = m + 0.02
    by = y1 + 0.03
    bh = 0.085
    add_box(ax, bx, by, cw, bh, ["DeerFlow Workspace"], ["左侧 LitFlow 入口"])
    add_box(ax, bx + cw + gap, by, cw, bh, ["工作台"], ["检索 / 演化 / 图谱 / 综述"])
    add_box(ax, bx + 2 * (cw + gap), by, cw, bh, ["Agent 工具"], ["四个文献领域工具"])

    y2 = 0.645
    h2 = 0.14

    add_layer(ax, m, y2, 1 - 2 * m, h2, "FastAPI 服务层（litflow-api :8090）")
    by2 = y2 + 0.03
    add_box(ax, bx, by2, cw, bh, ["检索与主题"], ["关键词 / 语义 / 演化"])
    add_box(ax, bx + cw + gap, by2, cw, bh, ["图谱与热刷新"], ["Neo4j 同步 / revision"])
    add_box(ax, bx + 2 * (cw + gap), by2, cw, bh, ["综述与管理"], ["LLM / 历史 / 导出"])

    y3 = 0.36
    h3 = 0.255

    add_layer(ax, m, y3, 1 - 2 * m, h3, "后台与领域处理层（worker + processing）")
    # y 为矩形底边：数值越大越靠上。先画下方 LLM，再画上方三模块（与用户示意图一致）
    full_w = 1 - 2 * m - 0.04
    ch = 0.09
    y_llm = y3 + 0.04
    h_llm = 0.065
    add_box(ax, bx, y_llm, full_w, h_llm, ["LLM 综述与证据整理  |  作者网络与数据导出"])
    y_three = y_llm + h_llm + 0.02
    add_box(ax, bx, y_three, cw, ch, ["多源采集与清洗"], ["7 个开放学术 API"])
    add_box(ax, bx + cw + gap, y_three, cw, ch, ["主题与调度"], ["关键词分类 / APScheduler"])
    add_box(ax, bx + 2 * (cw + gap), y_three, cw, ch, ["语义检索索引"], ["TF-IDF + GloVe"])

    y4 = 0.195
    h4 = 0.14

    add_layer(ax, m, y4, 1 - 2 * m, h4, "数据与存储层")
    by4 = y4 + 0.03
    add_box(ax, bx, by4, cw, bh, ["PostgreSQL"], ["论文 / 主题 / 任务 / 综述历史"])
    add_box(ax, bx + cw + gap, by4, cw, bh, ["Neo4j"], ["Paper / Topic / Author / Venue"])
    add_box(ax, bx + 2 * (cw + gap), by4, cw, bh, ["文件与产物"], ["data/ 种子与 GloVe；output/ 导出"])

    y5 = 0.055
    h5 = 0.115

    add_layer(ax, m, y5, 1 - 2 * m, h5, "外部数据源与大模型")
    add_box(ax, bx, y5 + 0.03, full_w, 0.055, ["arXiv / OpenAlex / CrossRef / Semantic Scholar / Zenodo / Figshare / PubMed / LLM API"])

    # 层间箭头置于最上层，避免被大矩形遮挡
    arrow_v(ax, cx, y1 - 0.008, y2 + h2 + 0.008)
    arrow_v(ax, cx, y2 - 0.008, y3 + h3 + 0.008)
    arrow_v(ax, cx, y3 - 0.008, y4 + h4 + 0.008)
    arrow_v(ax, cx, y4 - 0.008, y5 + h5 + 0.008)

    plt.tight_layout(pad=0.1)
    fig.savefig(OUT, dpi=DPI, facecolor=BG, edgecolor="none", bbox_inches="tight")
    plt.close()
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
