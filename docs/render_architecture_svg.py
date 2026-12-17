"""Generate architecture diagram as SVG (stdlib only)."""
from pathlib import Path

OUT = Path(__file__).resolve().parent / "architecture.svg"

W, H = 920, 980
M = 28
ROW_H = 168
BOX_PAD = 14
TITLE_H = 36

# Colors
BG = "#f7f9fc"
STROKE = "#3d6ea8"
STROKE_LIGHT = "#8eb4e0"
FILL_LAYER = "#ffffff"
FILL_ACCENT = "#e8f2fc"
TEXT_MAIN = "#1a2332"
TEXT_SUB = "#4a5568"
ARROW = "#5b7fb8"


def esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def layer_rect(y: float, h: float, title: str) -> str:
    return (
        f'<rect x="{M}" y="{y}" width="{W - 2 * M}" height="{h}" '
        f'rx="10" ry="10" fill="{FILL_LAYER}" stroke="{STROKE}" stroke-width="2"/>'
        f'<text x="{W / 2}" y="{y + 26}" text-anchor="middle" '
        f'font-family="Microsoft YaHei, SimHei, sans-serif" font-size="15" font-weight="bold" fill="{TEXT_MAIN}">'
        f"{esc(title)}</text>"
    )


def box(x: float, y: float, w: float, h: float, lines: list[str], sublines: list[str] | None = None) -> str:
    sublines = sublines or []
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" ry="6" '
        f'fill="{FILL_ACCENT}" stroke="{STROKE_LIGHT}" stroke-width="1.2"/>'
    ]
    cy = y + 22
    parts.append(
        f'<text x="{x + w / 2}" y="{cy}" text-anchor="middle" '
        f'font-family="Microsoft YaHei, SimHei, sans-serif" font-size="12.5" font-weight="600" fill="{TEXT_MAIN}">'
        f"{esc(lines[0])}</text>"
    )
    for i, line in enumerate(lines[1:], 1):
        cy += 16
        parts.append(
            f'<text x="{x + w / 2}" y="{cy}" text-anchor="middle" '
            f'font-family="Microsoft YaHei, SimHei, sans-serif" font-size="11" fill="{TEXT_SUB}">'
            f"{esc(line)}</text>"
        )
    for sl in sublines:
        cy += 15
        parts.append(
            f'<text x="{x + w / 2}" y="{cy}" text-anchor="middle" '
            f'font-family="Microsoft YaHei, SimHei, sans-serif" font-size="10" fill="{TEXT_SUB}">'
            f"{esc(sl)}</text>"
        )
    return "".join(parts)


def arrow_down(x1: float, y1: float, x2: float, y2: float) -> str:
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{ARROW}" stroke-width="2" marker-end="url(#arrowhead)"/>'
    )


svg_parts = [
    f'<?xml version="1.0" encoding="UTF-8"?>',
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
    "<defs>",
    '<marker id="arrowhead" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">',
    '<polygon points="0 0, 10 3.5, 0 7" fill="' + ARROW + '" />',
    "</marker>",
    "</defs>",
    f'<rect width="100%" height="100%" fill="{BG}"/>',
]

# Layer positions (y after title line)
y0 = M
# Row 1: 前端
h1 = ROW_H
svg_parts.append(layer_rect(y0, h1, "前端交互层（Web 界面）"))
iw = (W - 2 * M - 4 * BOX_PAD) / 3
bx = M + BOX_PAD
by = y0 + TITLE_H
svg_parts.append(box(bx, by, iw, 100, ["主题检索入口"]))
svg_parts.append(box(bx + iw + BOX_PAD, by, iw, 100, ["图谱可视化展示"]))
svg_parts.append(box(bx + 2 * (iw + BOX_PAD), by, iw, 100, ["自动综述生成与导出"]))

cx = W / 2
y_arrow1 = y0 + h1
y2 = y_arrow1 + 18
svg_parts.append(arrow_down(cx, y0 + h1 - 4, cx, y2 - 4))

# Row 2: 后端
h2 = ROW_H
svg_parts.append(layer_rect(y2, h2, "后端服务层（API 接口）"))
by2 = y2 + TITLE_H
svg_parts.append(box(bx, by2, iw, 100, ["文献检索服务"]))
svg_parts.append(box(bx + iw + BOX_PAD, by2, iw, 100, ["主题图谱服务"]))
svg_parts.append(box(bx + 2 * (iw + BOX_PAD), by2, iw, 100, ["综述生成调度服务"]))

y_arrow2 = y2 + h2
y3 = y_arrow2 + 18
svg_parts.append(arrow_down(cx, y_arrow2 - 4, cx, y3 - 4))

# Row 3: 核心算法 — 三列 + 底部通栏
h3 = 248
svg_parts.append(layer_rect(y3, h3, "核心算法层"))
by3 = y3 + TITLE_H
ch = 88
svg_parts.append(box(bx, by3, iw, ch, ["文本预处理模块"], ["清洗 / 分词 / 向量化"]))
svg_parts.append(box(bx + iw + BOX_PAD, by3, iw, ch, ["主题建模模块"], ["BERTopic / LDA"]))
svg_parts.append(box(bx + 2 * (iw + BOX_PAD), by3, iw, ch, ["语义向量与检索模块"], ["Sentence-BERT"]))
full_w = W - 2 * M - 2 * BOX_PAD
svg_parts.append(box(bx, by3 + ch + 12, full_w, 52, ["自动综述生成模块（LLM）"]))

y_arrow3 = y3 + h3
y4 = y_arrow3 + 18
svg_parts.append(arrow_down(cx, y_arrow3 - 4, cx, y4 - 4))

# Row 4: 数据存储
h4 = ROW_H
svg_parts.append(layer_rect(y4, h4, "数据与存储层"))
by4 = y4 + TITLE_H
svg_parts.append(box(bx, by4, iw, 100, ["文献数据集"], ["CSV / JSON"]))
svg_parts.append(box(bx + iw + BOX_PAD, by4, iw, 100, ["知识图谱库"], ["Neo4j"]))
svg_parts.append(box(bx + 2 * (iw + BOX_PAD), by4, iw, 100, ["向量索引库"], ["FAISS"]))

y_arrow4 = y4 + h4
y5 = y_arrow4 + 18
svg_parts.append(arrow_down(cx, y_arrow4 - 4, cx, y5 - 4))

# Row 5: 数据源
h5 = 88
svg_parts.append(layer_rect(y5, h5, "数据源层"))
by5 = y5 + TITLE_H
svg_parts.append(
    box(bx, by5, full_w, 44, ["arXiv / Semantic Scholar / DBLP / ACL Anthology"])
)

svg_parts.append("</svg>")
OUT.write_text("\n".join(svg_parts), encoding="utf-8")
print(f"Wrote {OUT}")
