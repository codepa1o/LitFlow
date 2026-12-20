const PALETTE = ["#6366f1", "#06b6d4", "#10b981", "#f59e0b", "#f43f5e", "#8b5cf6", "#0ea5e9", "#ec4899"];

function make(tag, options = {}, children = []) {
  const node = document.createElement(tag);
  if (options.className) node.className = options.className;
  if (options.text !== undefined && options.text !== null) node.textContent = String(options.text);
  if (options.attrs) {
    for (const [key, value] of Object.entries(options.attrs)) {
      if (value === false || value === null || value === undefined) continue;
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  if (options.style) {
    for (const [key, value] of Object.entries(options.style)) {
      if (key.startsWith("--")) node.style.setProperty(key, value);
      else node.style[key] = value;
    }
  }
  for (const child of children || []) if (child !== null && child !== undefined) node.append(child);
  return node;
}

function svg(tag, attrs = {}, text = null) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value !== null && value !== undefined) node.setAttribute(key, String(value));
  }
  if (text !== null) node.textContent = text;
  return node;
}

function clear(node, ...children) {
  node.replaceChildren(...children.filter(Boolean));
}

function shortText(value, max = 44) {
  const text = String(value || "");
  return text.length > max ? text.slice(0, max - 1) + "…" : text;
}

function emptyChart(message) {
  return make("div", { className: "dash-empty" }, [
    make("span", { className: "dash-empty-mark", text: "∿" }),
    make("span", { text: message }),
  ]);
}

function chartFrame(node) {
  const frame = make("div", { className: "dash-chart-frame" });
  const tooltip = make("div", { className: "dash-chart-tip", attrs: { hidden: true, role: "tooltip" } });
  frame.append(node, tooltip);
  const crosshair = node.querySelector(".dash-crosshair");
  let activeTarget = null;

  function hitTarget(event) {
    const target = event.target?.closest?.(".dash-chart-hit");
    return target && frame.contains(target) ? target : null;
  }

  function placeTooltip(event, target) {
    const frameRect = frame.getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    const hasPointer = Number.isFinite(event?.clientX) && Number.isFinite(event?.clientY);
    const rawX = hasPointer ? event.clientX - frameRect.left + 14 : targetRect.left - frameRect.left + targetRect.width / 2;
    const rawY = hasPointer ? event.clientY - frameRect.top - tooltip.offsetHeight - 10 : targetRect.top - frameRect.top - tooltip.offsetHeight - 8;
    const maxX = Math.max(8, frameRect.width - tooltip.offsetWidth - 8);
    const maxY = Math.max(8, frameRect.height - tooltip.offsetHeight - 8);
    tooltip.style.left = Math.max(8, Math.min(maxX, rawX)) + "px";
    tooltip.style.top = Math.max(8, Math.min(maxY, rawY)) + "px";
  }

  function showTooltip(event) {
    const target = hitTarget(event);
    if (!target) return;
    activeTarget = target;
    tooltip.textContent = target.getAttribute("data-tip") || target.getAttribute("aria-label") || "";
    tooltip.hidden = !tooltip.textContent;
    frame.classList.toggle("is-interacting", !tooltip.hidden);
    if (crosshair) {
      const guideX = target.getAttribute("data-guide-x");
      if (guideX !== null) {
        crosshair.setAttribute("x1", guideX);
        crosshair.setAttribute("x2", guideX);
        crosshair.classList.add("is-active");
      }
    }
    placeTooltip(event, target);
  }

  function hideTooltip() {
    activeTarget = null;
    tooltip.hidden = true;
    frame.classList.remove("is-interacting");
    crosshair?.classList.remove("is-active");
  }

  frame.addEventListener("pointerover", showTooltip);
  frame.addEventListener("pointermove", showTooltip);
  frame.addEventListener("pointerout", (event) => {
    const nextTarget = event.relatedTarget?.closest?.(".dash-chart-hit");
    if (!nextTarget || !frame.contains(nextTarget)) hideTooltip();
  });
  frame.addEventListener("focusin", showTooltip);
  frame.addEventListener("focusout", (event) => {
    const nextTarget = event.relatedTarget?.closest?.(".dash-chart-hit");
    if (!nextTarget || !frame.contains(nextTarget)) hideTooltip();
  });
  return frame;
}

function hexRgba(hex, alpha) {
  const normalized = String(hex || "#64748b").replace("#", "");
  const full = normalized.length === 3 ? normalized.split("").map((char) => char + char).join("") : normalized;
  const value = Number.parseInt(full, 16);
  if (!Number.isFinite(value)) return "rgba(100,116,139," + alpha + ")";
  return "rgba(" + ((value >> 16) & 255) + "," + ((value >> 8) & 255) + "," + (value & 255) + "," + alpha + ")";
}

function barChart(items, options) {
  const valueKey = options.valueKey || "count";
  const labelKey = options.labelKey || "year";
  const values = (items || []).filter((item) => Number(item[valueKey] || 0) > 0);
  if (!values.length) return emptyChart(options.empty || "当前筛选范围暂无数据");
  const width = 560;
  const height = 224;
  const margin = { left: 34, right: 12, top: 18, bottom: 34 };
  const plotW = width - margin.left - margin.right;
  const plotH = height - margin.top - margin.bottom;
  const max = Math.max(...values.map((item) => Number(item[valueKey] || 0)), 1);
  const node = svg("svg", { viewBox: "0 0 " + width + " " + height, class: "dash-svg", role: "img", "aria-label": options.title || "distribution chart" });
  for (let tick = 0; tick <= 4; tick++) {
    const y = margin.top + plotH - (plotH * tick) / 4;
    node.append(
      svg("line", { x1: margin.left, x2: width - margin.right, y1: y, y2: y, class: "dash-gridline" }),
      svg("text", { x: margin.left - 8, y: y + 4, "text-anchor": "end", class: "dash-axis-text" }, String(Math.round((max * tick) / 4))),
    );
  }
  const slot = plotW / values.length;
  const barWidth = Math.max(8, Math.min(30, slot * 0.58));
  values.forEach((item, index) => {
    const value = Number(item[valueKey] || 0);
    const barHeight = Math.max(3, (value / max) * plotH);
    const x = margin.left + index * slot + (slot - barWidth) / 2;
    const y = margin.top + plotH - barHeight;
    const tip = options.tooltip ? options.tooltip(item) : String(item[labelKey]) + ": " + value;
    const centerX = x + barWidth / 2;
    const group = svg("g", {
      class: "dash-bar-group dash-chart-hit",
      tabindex: "0",
      role: "img",
      "aria-label": tip,
      "data-tip": tip,
      "data-guide-x": centerX,
    });
    group.append(svg("rect", {
      x,
      y,
      width: barWidth,
      height: barHeight,
      rx: Math.min(6, barWidth / 2),
      fill: options.color || "#6366f1",
      class: "dash-bar",
      style: "--bar-delay: " + Math.min(index * 22, 360) + "ms",
    }));
    if (values.length <= 12 || index % 2 === 0) {
      group.append(svg("text", { x: x + barWidth / 2, y: y - 6, "text-anchor": "middle", class: "dash-bar-value" }, String(value)));
    }
    const label = String(item[labelKey] || "");
    const stride = Math.ceil(values.length / 9);
    if (index % stride === 0 || index === values.length - 1) {
      group.append(svg("text", { x: x + barWidth / 2, y: height - 10, "text-anchor": "middle", class: "dash-axis-text" }, label.length > 8 ? label.slice(-8) : label));
    }
    node.append(group);
  });
  node.append(svg("line", { x1: margin.left, x2: margin.left, y1: margin.top - 3, y2: margin.top + plotH + 2, class: "dash-crosshair" }));
  return chartFrame(node);
}

function donutChart(topics, total, options = {}) {
  if (!topics.length || total <= 0) return emptyChart("当前筛选范围暂无主题数据");
  const selectable = typeof options.onSelect === "function";
  const radius = 62;
  const circumference = 2 * Math.PI * radius;
  const ring = svg("svg", { viewBox: "0 0 176 176", class: "dash-donut", role: "img", "aria-label": "topic distribution" });
  ring.append(svg("circle", { cx: 88, cy: 88, r: radius, fill: "none", stroke: "currentColor", "stroke-width": 22, class: "dash-donut-track" }));
  let offset = 0;
  for (const topic of topics) {
    const fraction = topic.paperCount / total;
    const label = topic.name + " · " + topic.paperCount + " 篇 · " + Math.round(fraction * 100) + "%";
    const selected = options.selectedId === topic.id;
    const segment = svg("circle", {
      cx: 88,
      cy: 88,
      r: radius,
      fill: "none",
      stroke: topic.color || "#6366f1",
      "stroke-width": 22,
      "stroke-linecap": "butt",
      "stroke-dasharray": Math.max(0, fraction * circumference - 2) + " " + circumference,
      "stroke-dashoffset": -offset,
      transform: "rotate(-90 88 88)",
      class: "dash-donut-segment" + (selectable ? " is-selectable" : "") + (selected ? " is-selected" : ""),
      "aria-label": label,
    });
    if (selectable) {
      segment.setAttribute("role", "button");
      segment.setAttribute("tabindex", "0");
      segment.addEventListener("click", () => options.onSelect(topic.id));
      segment.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          options.onSelect(topic.id);
        }
      });
    }
    ring.append(segment);
    offset += fraction * circumference;
  }
  ring.append(svg("text", { x: 88, y: 84, "text-anchor": "middle", class: "dash-donut-number" }, String(total)), svg("text", { x: 88, y: 103, "text-anchor": "middle", class: "dash-donut-caption" }, "PAPERS"));
  const legend = make("div", { className: "dash-legend" });
  for (const topic of topics) {
    const selected = options.selectedId === topic.id;
    const row = make("button", {
      className: "dash-legend-row" + (selectable ? " is-selectable" : "") + (selected ? " is-selected" : ""),
      attrs: {
        type: "button",
        disabled: !selectable,
        "aria-pressed": selectable ? selected : null,
        title: selectable ? "按「" + topic.name + "」筛选总览" : null,
      },
    }, [
      make("span", { className: "dash-dot", style: { "--dot": topic.color || "#6366f1" } }),
      make("span", { className: "dash-legend-label", text: topic.name, attrs: { title: topic.name } }),
      make("strong", { text: String(topic.paperCount) }),
      make("small", { text: Math.round(topic.share * 100) + "%" }),
    ]);
    if (selectable) row.addEventListener("click", () => options.onSelect(topic.id));
    legend.append(row);
  }
  return make("div", { className: "dash-donut-wrap" }, [ring, legend]);
}

function growthActivity(growth) {
  const max = Math.max(...growth.map((item) => item.added), 1);
  const cells = growth.map((item) => {
    const level = item.added === 0 ? 0 : Math.max(1, Math.ceil((item.added / max) * 4));
    return make("span", {
      className: "dash-activity-day level-" + level,
      attrs: {
        title: item.date + " · 新增 " + item.added + " 篇 · 累计 " + item.cumulative + " 篇",
        "aria-label": item.date + " 新增 " + item.added + " 篇",
        role: "img",
      },
    });
  });
  return make("div", { className: "dash-activity" }, [
    make("div", { className: "dash-activity-head" }, [
      make("strong", { text: "30 天采集活跃度" }),
      make("span", { text: growth[0].date.slice(5) + " — " + growth[growth.length - 1].date.slice(5) }),
    ]),
    make("div", { className: "dash-activity-grid" }, cells),
  ]);
}

function growthChart(growth) {
  if (!growth.some((item) => item.added > 0)) return emptyChart("最近 30 天暂无新增记录");
  return make("div", { className: "dash-growth-wrap" }, [
    growthActivity(growth),
    barChart(growth, {
      labelKey: "date",
      valueKey: "added",
      color: "#06b6d4",
      title: "library growth",
      tooltip: (item) => item.date + " · 新增 " + item.added + " 篇 · 累计 " + item.cumulative + " 篇",
    }),
  ]);
}

function renderWordCloud(entries) {
  if (!entries.length) return emptyChart("暂无可提取的研究术语");
  const max = Math.max(...entries.map((entry) => entry.score), 1);
  const min = Math.min(...entries.map((entry) => entry.score), max);
  const cloud = make("div", { className: "dash-cloud", attrs: { role: "img", "aria-label": "research keyword word cloud" } });
  entries.forEach((entry, index) => {
    const ratio = max === min ? 0.65 : (entry.score - min) / (max - min);
    const size = 13 + ratio * 25;
    const color = entry.color && entry.color !== "#64748b" ? entry.color : PALETTE[index % PALETTE.length];
    const span = make("span", { className: "dash-cloud-word", text: entry.text, attrs: { title: entry.text + " · 出现 " + entry.count + " 篇 · 热度 " + entry.score }, style: { fontSize: size.toFixed(1) + "px", color, fontWeight: String(540 + Math.round(ratio * 260)), opacity: String(0.64 + ratio * 0.36), animationDelay: ((index % 12) * 35) + "ms" } });
    cloud.append(span);
  });
  return cloud;
}

function networkChart(nodes, edges, options = {}) {
  if (!nodes.length) return emptyChart(options.empty || "暂无关系网络数据");
  const width = 560;
  const height = 250;
  const centerX = width / 2;
  const centerY = height / 2;
  const radius = Math.min(100, Math.max(54, nodes.length * 5));
  const positions = new Map();
  nodes.forEach((node, index) => {
    const angle = (index / nodes.length) * Math.PI * 2 - Math.PI / 2;
    const wobble = index % 2 === 0 ? 1 : 0.78;
    positions.set(node.id, { x: centerX + Math.cos(angle) * radius * wobble, y: centerY + Math.sin(angle) * radius * wobble * 0.78 });
  });
  const weights = nodes.map((node) => Number(node.weight || 1));
  const maxWeight = Math.max(...weights, 1);
  const graph = svg("svg", { viewBox: "0 0 " + width + " " + height, class: "dash-svg dash-network", role: "img", "aria-label": options.title || "relationship network" });
  const maxEdge = Math.max(...edges.map((edge) => Number(edge.weight || 1)), 1);
  for (const edge of edges) {
    const from = positions.get(edge.source);
    const to = positions.get(edge.target);
    if (!from || !to) continue;
    const line = svg("line", { x1: from.x, y1: from.y, x2: to.x, y2: to.y, stroke: options.edgeColor || "#6366f1", "stroke-width": 0.7 + (edge.weight / maxEdge) * 2.4, "stroke-opacity": 0.12 + (edge.weight / maxEdge) * 0.32, class: "dash-network-edge" });
    line.append(svg("title", {}, edge.source + " ↔ " + edge.target + " · " + edge.weight + " 次"));
    graph.append(line);
  }
  nodes.forEach((node, index) => {
    const point = positions.get(node.id);
    const weight = Number(node.weight || 1);
    const r = 5 + Math.sqrt(weight / maxWeight) * 10;
    const color = node.color || (options.colorFor ? options.colorFor(node, index) : PALETTE[index % PALETTE.length]);
    const label = String(node.label || node.id || "");
    const tip = label + " · " + (options.describe ? options.describe(node) : weight);
    const group = svg("g", {
      class: "dash-network-node dash-chart-hit",
      tabindex: "0",
      role: "img",
      "aria-label": tip,
      "data-tip": tip,
    });
    group.append(svg("circle", { cx: point.x, cy: point.y, r: r + 4, fill: color, opacity: 0.1 }), svg("circle", { cx: point.x, cy: point.y, r, fill: color, stroke: "var(--lit-card, #fff)", "stroke-width": 2 }));
    const labelX = point.x + (point.x >= centerX ? 8 : -8);
    group.append(svg("text", { x: labelX, y: point.y + 3, "text-anchor": point.x >= centerX ? "start" : "end", class: "dash-network-label" }, label.length > 20 ? label.slice(0, 19) + "…" : label));
    graph.append(group);
  });
  return chartFrame(graph);
}

function heatmapChart(heatmap) {
  const years = heatmap.years || [];
  const rows = heatmap.topics || [];
  if (!years.length || !rows.length) return emptyChart("暂无主题年度矩阵数据");
  const max = Math.max(...rows.flatMap((row) => row.values), 1);
  const grid = make("div", { className: "dash-heatmap", style: { "--dash-years": String(years.length) } });
  grid.append(make("span", { className: "dash-heat-label" }));
  for (const year of years) grid.append(make("span", { className: "dash-heat-year", text: String(year) }));
  for (const row of rows) {
    const label = make("span", { className: "dash-heat-label", attrs: { title: row.name } }, [make("i", { style: { "--dot": row.color } }), make("span", { text: row.name })]);
    grid.append(label);
    row.values.forEach((count, index) => {
      const alpha = count === 0 ? 0.02 : 0.12 + (count / max) * 0.72;
      grid.append(make("span", { className: "dash-heat-cell", text: count ? String(count) : "·", attrs: { title: row.name + " · " + years[index] + " · " + count + " 篇" }, style: { background: hexRgba(row.color, Math.max(0.025, alpha)), color: count ? (count / max > 0.48 ? "#fff" : "inherit") : "var(--lit-muted)" } }));
    });
  }
  return grid;
}

function scatterChart(points) {
  if (!points.length) return emptyChart("当前筛选范围暂无带年份的论文");
  const width = 580;
  const height = 260;
  const margin = { left: 46, right: 18, top: 18, bottom: 38 };
  const plotW = width - margin.left - margin.right;
  const plotH = height - margin.top - margin.bottom;
  const years = points.map((point) => point.year);
  const minYear = Math.min(...years);
  const maxYear = Math.max(...years);
  const spanYear = Math.max(1, maxYear - minYear);
  const maxCitations = Math.max(...points.map((point) => point.citations), 1);
  const node = svg("svg", { viewBox: "0 0 " + width + " " + height, class: "dash-svg", role: "img", "aria-label": "citations by publication year" });
  for (let tick = 0; tick <= 4; tick++) {
    const y = margin.top + plotH - (plotH * tick) / 4;
    node.append(svg("line", { x1: margin.left, x2: width - margin.right, y1: y, y2: y, class: "dash-gridline" }), svg("text", { x: margin.left - 8, y: y + 4, "text-anchor": "end", class: "dash-axis-text" }, String(Math.round((maxCitations * tick) / 4))));
  }
  const yearTicks = Math.min(8, maxYear - minYear + 1);
  for (let index = 0; index <= yearTicks; index++) {
    const year = Math.round(minYear + ((maxYear - minYear) * index) / Math.max(1, yearTicks));
    const x = margin.left + ((year - minYear) / spanYear) * plotW;
    node.append(svg("text", { x, y: height - 12, "text-anchor": "middle", class: "dash-axis-text" }, String(year)));
  }
  for (const point of points) {
    const x = margin.left + ((point.year - minYear) / spanYear) * plotW;
    const y = margin.top + plotH - (Math.min(point.citations, maxCitations) / maxCitations) * plotH;
    const r = 4 + Math.min(8, Math.sqrt(Math.max(0, point.citations)) / 3.2);
    const tip = point.title + " · " + point.year + " · " + point.citations + " 次引用";
    const circle = svg("circle", {
      cx: x,
      cy: y,
      r,
      fill: point.color || "#6366f1",
      fillOpacity: 0.68,
      stroke: "var(--lit-card, #fff)",
      "stroke-width": 1.2,
      class: "dash-scatter-dot dash-chart-hit",
      tabindex: "0",
      role: "img",
      "aria-label": tip,
      "data-tip": tip,
      "data-guide-x": x,
    });
    node.append(circle);
  }
  node.append(svg("line", { x1: margin.left, x2: margin.left, y1: margin.top - 3, y2: margin.top + plotH + 2, class: "dash-crosshair" }));
  return chartFrame(node);
}

function rankedBarList(items, options) {
  if (!items.length) return emptyChart(options.empty || "当前筛选范围暂无数据");
  const max = Math.max(...items.map((item) => Number(item[options.valueKey || "count"] || 0)), 1);
  const list = make("div", { className: "dash-rank-list" });
  items.forEach((item, index) => {
    const value = Number(item[options.valueKey || "count"] || 0);
    const row = make("div", { className: "dash-rank-row" }, [
      make("span", { className: "dash-rank-index", text: String(index + 1).padStart(2, "0") }),
      make("div", { className: "dash-rank-main" }, [
        make("div", { className: "dash-rank-line" }, [make("strong", { text: options.label(item), attrs: { title: options.label(item) } }), make("span", { text: options.display ? options.display(item) : String(value) })]),
        make("div", { className: "dash-rank-track" }, [make("i", { style: { width: Math.max(4, (value / max) * 100) + "%", "--bar": item.color || options.color || PALETTE[index % PALETTE.length] } })]),
      ]),
    ]);
    list.append(row);
  });
  return list;
}

function paperList(items, options = {}, formatter = Intl.NumberFormat()) {
  if (!items.length) return emptyChart(options.empty || "当前筛选范围暂无论文");
  const list = make("div", { className: "dash-paper-list" });
  items.forEach((paper, index) => {
    const titleNode = paper.url
      ? make("a", { className: "dash-paper-title", text: paper.title, attrs: { href: paper.url, target: "_blank", rel: "noreferrer", title: paper.title } })
      : make("span", { className: "dash-paper-title", text: paper.title, attrs: { title: paper.title } });
    const meta = make("div", { className: "dash-paper-meta" }, [
      make("span", { className: "dash-dot", style: { "--dot": paper.topicColor || "#64748b" } }),
      paper.year ? make("span", { text: String(paper.year) }) : null,
      make("span", { className: "dash-paper-citations", text: "◈ " + formatter.format(paper.citations || 0) }),
      paper.venue ? make("span", { text: shortText(paper.venue, 24) }) : null,
    ]);
    const footer = options.recent
      ? make("span", { className: "dash-paper-channel", text: channelLabel(paper.addedVia) + (paper.sourceQuery ? " · " + shortText(paper.sourceQuery, 34) : "") })
      : make("span", { className: "dash-paper-channel", text: shortText((paper.authors || []).slice(0, 2).join(", ") || paper.source || "", 42) });
    list.append(make("article", { className: "dash-paper-item" }, [
      make("span", { className: "dash-paper-rank", text: String(index + 1).padStart(2, "0") }),
      make("div", { className: "dash-paper-body" }, [titleNode, meta, footer]),
    ]));
  });
  return list;
}

function qualityPanel(items) {
  if (!items.length) return emptyChart("暂无质量指标");
  const list = make("div", { className: "dash-quality-list" });
  for (const item of items) {
    const percent = Math.round(item.rate * 100);
    const tone = percent >= 80 ? "#10b981" : percent >= 50 ? "#f59e0b" : "#f43f5e";
    list.append(make("div", { className: "dash-quality-row" }, [
      make("div", { className: "dash-quality-head" }, [make("span", { text: item.label }), make("strong", { text: percent + "%" })]),
      make("div", { className: "dash-quality-track" }, [make("i", { style: { width: percent + "%", "--bar": tone } })]),
      make("small", { text: item.present + " / " + item.total + " 篇具备此字段" }),
    ]));
  }
  return list;
}

function channelLabel(value) {
  const labels = { live_search: "实时检索", ingest: "定时采集", import: "导入", migration: "迁移", seed: "种子数据", web: "网页检索", public_pool: "公共池收录" };
  return labels[value] || value || "未记录";
}

export function createAnalyticsDashboard(options) {
  const { icon, l, numberFormat, callBackend, signal } = options;
  const root = make("div", { className: "dash-root" });
  const filters = { topic_id: null, from_year: null };
  let currentScope = options.scope === "public" ? "public" : "personal";
  let data = null;
  let stamp = "";
  let active = false;
  let autoRefresh = true;
  let loading = false;
  let requestId = 0;
  let pollTimer = null;
  const POLL_MS = 8000;

  const titleSubtitle = make("p", { text: l("从个人文献库中实时汇聚主题、影响力、合作网络与研究热点。", "A live view of topics, impact, collaboration and emerging terms in your library.") });
  const titleBlock = make("div", { className: "dash-command-title" }, [
    make("span", { className: "dash-eyebrow" }, [icon("sparkles", 14), make("span", { text: l("RESEARCH PULSE", "RESEARCH PULSE") })]),
    make("h3", { text: l("研究数据总览", "Research overview") }),
    titleSubtitle,
  ]);
  const liveDot = make("span", { className: "dash-live-dot" });
  const liveText = make("span", { text: l("正在同步", "Syncing") });
  const liveBadge = make("span", { className: "dash-live", attrs: { role: "status", "aria-live": "polite" } }, [liveDot, liveText]);
  const updatedText = make("span", { className: "dash-updated", text: l("等待首次分析…", "Waiting for first analysis…") });
  const commandTop = make("div", { className: "dash-command-top" }, [
    titleBlock,
    make("div", { className: "dash-command-state" }, [make("div", { className: "dash-updated-line" }, [liveBadge, updatedText])]),
  ]);

  const topicFilter = make("select", { className: "lit-select dash-filter", attrs: { "aria-label": l("筛选研究主题", "Filter by topic") } });
  topicFilter.append(make("option", { text: l("全部研究主题", "All topics"), attrs: { value: "" } }));
  const rangeFilter = make("select", { className: "lit-select dash-filter", attrs: { "aria-label": l("筛选发表年份", "Filter by publication years") } });
  rangeFilter.append(make("option", { text: l("全部发表年份", "All publication years"), attrs: { value: "all" } }), make("option", { text: l("近三年发表", "Last 3 years"), attrs: { value: "3" } }), make("option", { text: l("近五年发表", "Last 5 years"), attrs: { value: "5" } }));
  const filterLabel = (text) => make("label", { className: "dash-filter-field" }, [make("span", { text }), topicFilter]);
  const rangeField = make("label", { className: "dash-filter-field" }, [make("span", { text: l("发表时间", "Published") }), rangeFilter]);
  topicFilter.remove();
  const filterWrap = make("div", { className: "dash-filters" }, [
    make("label", { className: "dash-filter-field" }, [make("span", { text: l("研究主题", "Topic") }), topicFilter]),
    rangeField,
  ]);
  const refreshIcon = icon("refresh", 15);
  const refreshLabel = make("span", { text: l("立即刷新", "Refresh") });
  const refreshBtn = make("button", { className: "dash-control-btn primary", attrs: { type: "button", title: l("重新分析当前文献库", "Recompute the current library") } }, [refreshIcon, refreshLabel]);
  const toggle = make("button", { className: "dash-auto-toggle is-on", attrs: { type: "button", "aria-pressed": "true" } }, [make("span", { className: "dash-toggle-dot" }), make("span", { text: l("自动刷新 8s", "Auto 8s") })]);
  const commandBottom = make("div", { className: "dash-command-bottom" }, [filterWrap, make("div", { className: "dash-controls" }, [refreshBtn, toggle])]);
  const command = make("section", { className: "dash-command" }, [make("span", { className: "dash-orb one" }), make("span", { className: "dash-orb two" }), commandTop, commandBottom]);
  const notice = make("div", { className: "dash-notice", attrs: { hidden: true, role: "alert" } });
  const content = make("div", { className: "dash-content" });
  root.append(command, notice, content);

  function card(title, subtitle, body, span = 4, iconName = "chart") {
    return make("section", { className: "dash-card span-" + span }, [
      make("div", { className: "dash-card-glow" }),
      make("header", { className: "dash-card-head" }, [
        make("span", { className: "dash-card-icon" }, [icon(iconName, 16)]),
        make("div", {}, [make("h4", { text: title }), subtitle ? make("p", { text: subtitle }) : null]),
      ]),
      make("div", { className: "dash-card-body" }, [body]),
    ]);
  }

  function formatUpdated(value) {
    try {
      return new Intl.DateTimeFormat(zhLocale, { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(new Date(value));
    } catch {
      return "";
    }
  }
  const zhLocale = String(options.locale || "zh").toLowerCase().startsWith("zh") ? "zh-CN" : "en-US";

  function updateFacets() {
    const current = topicFilter.value;
    clear(topicFilter, make("option", { text: l("全部研究主题", "All topics"), attrs: { value: "" } }));
    for (const topic of data?.facets?.topics || []) {
      if (!topic.count) continue;
      topicFilter.append(make("option", { text: topic.name + " · " + topic.count, attrs: { value: topic.id } }));
    }
    topicFilter.value = current && [...topicFilter.options].some((item) => item.value === current) ? current : "";
  }

  function selectTopic(topicId) {
    const normalized = topicId === null || topicId === undefined ? null : Number(topicId);
    if (normalized === filters.topic_id) return;
    filters.topic_id = normalized;
    topicFilter.value = normalized === null ? "" : String(normalized);
    void load(true);
  }

  function render(dataValue) {
    const isPublic = dataValue.scope === "public";
    titleSubtitle.textContent = isPublic
      ? l("汇聚公共文献池中的主题、影响力、合作网络与研究热点。", "A live view of topics, impact, collaboration and emerging terms in the public pool.")
      : l("从个人文献库中实时汇聚主题、影响力、合作网络与研究热点。", "A live view of topics, impact, collaboration and emerging terms in your library.");
    const k = dataValue.kpis;
    const topicRows = dataValue.topics || [];
    const maxAuthorPapers = Math.max(...(dataValue.authors || []).map((item) => item.papers), 1);
    const totalForDonut = k.papers || 0;
    const keywordNodes = (dataValue.keywordNetwork?.nodes || []).map((node, index) => ({ ...node, id: node.text, label: node.text, weight: node.count, color: node.color || PALETTE[index % PALETTE.length] }));
    const authorNodes = (dataValue.coauthorNetwork?.nodes || []).map((node) => ({ ...node, id: node.id, label: node.label }));
    const kpiItems = [
      { label: l("论文总量", "Papers"), value: numberFormat.format(k.papers), hint: k.yearMin ? (k.yearMin + " — " + k.yearMax) : l("年份待补充", "No year data"), icon: "book", tone: "#6366f1" },
      { label: l("作者网络", "Authors"), value: numberFormat.format(k.authors), hint: l("规范化作者实体", "Normalized author entities"), icon: "graph", tone: "#06b6d4" },
      { label: l("覆盖主题", "Topics"), value: numberFormat.format(k.topics), hint: l("当前筛选下活跃主题", "Active in this view"), icon: "sparkles", tone: "#8b5cf6" },
      { label: l("累计引用", "Citations"), value: numberFormat.format(k.citations), hint: l("篇均 ", "Avg ") + k.avgCitations, icon: "chart", tone: "#f59e0b" },
      { label: l("近 30 天新增", "Added · 30d"), value: numberFormat.format(k.recent30d), hint: l("按入库时间计算", "By acquisition time"), icon: "refresh", tone: "#10b981" },
      { label: l("数据完整度", "Completeness"), value: Math.round((k.completeness || 0) * 100) + "%", hint: l("缺失摘要 ", "Missing abstracts ") + k.missingAbstracts, icon: "file", tone: "#ec4899" },
    ];
    const kpiGrid = make("div", { className: "dash-kpis" });
    kpiItems.forEach((item, index) => {
      kpiGrid.append(make("article", { className: "dash-kpi", style: { "--accent": item.tone, "--delay": (index * 45) + "ms" } }, [
        make("span", { className: "dash-kpi-icon" }, [icon(item.icon, 17)]),
        make("span", { className: "dash-kpi-label", text: item.label }),
        make("strong", { className: "dash-kpi-value", text: item.value }),
        make("span", { className: "dash-kpi-hint", text: item.hint }),
        make("i", { className: "dash-kpi-spark" }),
      ]));
    });

    const nodes = [];
    nodes.push(kpiGrid);
    nodes.push(card(l("研究主题版图", "Topic landscape"), l("点击主题环或图例即可联动筛选", "Select a ring or legend item to filter"), donutChart(topicRows, totalForDonut, { selectedId: filters.topic_id, onSelect: selectTopic }), 4, "sparkles"));
    nodes.push(card(l("发表年份分布", "Publication years"), l("论文发表时间结构", "When the corpus was published"), barChart(dataValue.years || [], { labelKey: "year", valueKey: "count", color: "#6366f1", title: "publication years", tooltip: (item) => item.year + " · " + item.count + " 篇" }), 4, "chart"));
    nodes.push(card(l("文献库增长", "Library growth"), l("最近 30 天新增入库", "New records acquired · 30 days"), growthChart(dataValue.growth || []), 4, "refresh"));
    nodes.push(card(l("研究热点词云", "Research vocabulary"), l("关键词权重 + 标题与摘要词频", "Keyword weight with title and abstract support"), renderWordCloud(dataValue.wordCloud || []), 7, "sparkles"));
    nodes.push(card(l("主题 × 年份热力图", "Topic–year heatmap"), l("颜色越深代表该年论文越多", "Darker cells hold more papers"), heatmapChart(dataValue.heatmap || {}), 5, "chart"));
    nodes.push(card(l("引用与发表年份", "Citation landscape"), l("气泡越大代表引用越高", "Bubble size reflects citations"), scatterChart(dataValue.citationScatter || []), 7, "graph"));
    nodes.push(card(l("高影响力论文", "Most cited papers"), l("当前筛选范围内引用排行", "Citation leaders in this view"), paperList(dataValue.topPapers || [], { empty: "暂无高引论文" }, numberFormat), 5, "book"));
    nodes.push(card(l("关键词共现网络", "Keyword co-occurrence"), l("节点大小代表热度，连线代表共同出现", "Node size is frequency · links are co-occurrence"), networkChart(keywordNodes, dataValue.keywordNetwork?.edges || [], { title: "keyword co-occurrence", describe: (node) => node.count + " 篇" }), 6, "graph"));
    nodes.push(card(l("作者合作网络", "Collaboration network"), l("只展示当前文献库中的头部作者", "Top contributing authors in your library"), networkChart(authorNodes, dataValue.coauthorNetwork?.edges || [], { title: "co-author network", colorFor: (_, index) => PALETTE[index % PALETTE.length], describe: (node) => node.weight + " 篇合作" }), 6, "graph"));
    nodes.push(card(l("核心作者", "Leading authors"), l("按参与论文数和引用贡献排序", "Ranked by papers and citation contribution"), rankedBarList(dataValue.authors || [], { valueKey: "papers", label: (item) => item.name, display: (item) => item.papers + " 篇 · " + numberFormat.format(item.citations) + " 引", empty: "暂无作者信息" }), 4, "graph"));
    nodes.push(card(l("主要期刊与会议", "Venues"), l("文献最集中的发表载体", "Where your papers are published"), rankedBarList(dataValue.venues || [], { valueKey: "count", label: (item) => item.name, display: (item) => item.count + " 篇", color: "#f59e0b", empty: "暂无论文载体信息" }), 4, "file"));
    const provenance = make("div", { className: "dash-provenance" });
    const mini = (title, rows, color) => {
      const wrap = make("div", { className: "dash-mini-group" }, [make("strong", { text: title })]);
      for (const row of rows.slice(0, 4)) wrap.append(make("div", { className: "dash-mini-row" }, [make("span", { text: channelLabel(row.name), attrs: { title: row.name } }), make("i", {}, [make("b", { style: { width: Math.min(100, row.count * 12) + "%", "--bar": color } })]), make("em", { text: String(row.count) })]));
      if (!rows.length) wrap.append(make("small", { text: l("暂无记录", "No records") }));
      return wrap;
    };
    provenance.append(mini(l("元数据来源", "Metadata source"), dataValue.sources || [], "#06b6d4"), mini(l("入库渠道", "Acquisition"), dataValue.channels || [], "#10b981"), mini(l("查询主题贡献", "Query contribution"), (dataValue.queryContributions || []).map((item) => ({ name: item.query, count: item.count })), "#8b5cf6"));
    nodes.push(card(l("数据来源与渠道", "Provenance"), l("元数据、入库方式与查询贡献", "Sources, channels and queries"), provenance, 4, "empty"));
    nodes.push(card(l("最近入库论文", "Recently acquired"), l("按加入文献库的时间排序", "Newest additions to your library"), paperList(dataValue.recentPapers || [], { recent: true, empty: "尚未记录入库时间" }, numberFormat), 7, "book"));
    nodes.push(card(l("数据质量诊断", "Data quality"), l("各字段可见比例与缺项提示", "Field availability across this library"), qualityPanel(dataValue.quality || []), 5, "file"));
    clear(content, ...nodes);
  }

  async function load(force = false) {
    if (loading && !force) return;
    loading = true;
    const currentRequest = ++requestId;
    refreshBtn.disabled = true;
    refreshIcon.classList.add("dash-spinning");
    liveDot.classList.add("syncing");
    if (!data) {
      const skeleton = make("div", { className: "dash-skeleton" });
      for (let index = 0; index < 6; index++) skeleton.append(make("span"));
      clear(content, skeleton);
    }
    try {
      const result = await callBackend("analytics_overview", { ...filters, scope: currentScope });
      if (currentRequest !== requestId || (signal && signal.aborted)) return;
      notice.hidden = true;
      const nextStamp = [result.scope, result.datasetRevision, result.libraryRevision, result.appliedFilters?.topicId, result.appliedFilters?.fromYear].join(":");
      const changed = stamp && nextStamp !== stamp;
      data = result;
      stamp = nextStamp;
      updateFacets();
      if (force || changed || !content.querySelector(".dash-kpis")) render(result);
      else if (content.firstElementChild) content.firstElementChild.classList.remove("dash-refresh-flash");
      if (changed || force) {
        content.classList.remove("dash-refresh-flash");
        void content.offsetWidth;
        content.classList.add("dash-refresh-flash");
      }
      const stampText = (result.scope === "public" ? "PUBLIC · " : "MY · ") + "R" + result.libraryRevision + " · D" + result.datasetRevision;
      updatedText.textContent = (changed ? l("发现新数据 · ", "New data · ") : "") + formatUpdated(result.generatedAt) + " · " + stampText;
      liveText.textContent = l("实时分析", "Live analytics");
      notice.hidden = true;
    } catch (error) {
      if (currentRequest !== requestId || (signal && signal.aborted)) return;
      liveText.textContent = l("同步中断", "Sync interrupted");
      notice.hidden = false;
      clear(notice, icon("warning", 16), make("span", { text: l("分析数据暂时无法更新，页面保留上次结果。", "Analytics could not refresh. Showing the last successful result.") + " " + shortText(error?.message || String(error), 180) }));
      if (!data) clear(content, emptyChart(l("暂时无法连接文献分析服务", "Analytics service is unavailable")));
    } finally {
      if (currentRequest === requestId) {
        loading = false;
        refreshBtn.disabled = false;
        refreshIcon.classList.remove("dash-spinning");
        liveDot.classList.remove("syncing");
      }
    }
  }

  function stopTimer() {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
  }
  function startTimer() {
    stopTimer();
    if (!active || !autoRefresh) return;
    pollTimer = window.setInterval(() => {
      if (document.visibilityState === "visible") void load(false);
    }, POLL_MS);
  }
  function setActive(value) {
    active = Boolean(value);
    startTimer();
    if (active && data && Date.now() - lastFetchAt > POLL_MS) void load(false);
  }
  let lastFetchAt = 0;
  const originalLoad = load;
  load = async function wrappedLoad(force = false) {
    const result = await originalLoad(force);
    lastFetchAt = Date.now();
    return result;
  };

  function setScope(nextScope) {
    const normalized = nextScope === "public" ? "public" : "personal";
    if (normalized === currentScope) return Promise.resolve();
    currentScope = normalized;
    filters.topic_id = null;
    filters.from_year = null;
    topicFilter.value = "";
    rangeFilter.value = "all";
    data = null;
    stamp = "";
    requestId += 1;
    loading = false;
    lastFetchAt = 0;
    refreshBtn.disabled = false;
    refreshIcon.classList.remove("dash-spinning");
    liveDot.classList.remove("syncing");
    updatedText.textContent = l("切换文献范围…", "Switching literature scope…");
    notice.hidden = true;
    clear(content);
    return active ? load(true) : Promise.resolve();
  }

  refreshBtn.addEventListener("click", () => void load(true), { signal });
  toggle.addEventListener("click", () => {
    autoRefresh = !autoRefresh;
    toggle.classList.toggle("is-on", autoRefresh);
    toggle.setAttribute("aria-pressed", autoRefresh ? "true" : "false");
    startTimer();
  }, { signal });
  topicFilter.addEventListener("change", () => { filters.topic_id = topicFilter.value === "" ? null : Number(topicFilter.value); void load(true); }, { signal });
  rangeFilter.addEventListener("change", () => {
    const years = Number(rangeFilter.value);
    filters.from_year = Number.isFinite(years) && years > 0 ? new Date().getFullYear() - years + 1 : null;
    void load(true);
  }, { signal });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && active && autoRefresh) void load(false);
  }, { signal });
  root.addEventListener("pointermove", (event) => {
    const kpi = event.target?.closest?.(".dash-kpi");
    if (!kpi) return;
    const rect = kpi.getBoundingClientRect();
    kpi.style.setProperty("--pointer-x", ((event.clientX - rect.left) / rect.width) * 100 + "%");
    kpi.style.setProperty("--pointer-y", ((event.clientY - rect.top) / rect.height) * 100 + "%");
  }, { signal });
  signal?.addEventListener("abort", stopTimer, { once: true });

  return { element: root, load: () => load(false), setActive, setScope };
}
