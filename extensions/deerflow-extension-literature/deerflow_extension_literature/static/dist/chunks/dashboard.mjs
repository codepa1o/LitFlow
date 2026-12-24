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
  const margin = { left: 44, right: 16, top: 22, bottom: 34 };
  const plotW = width - margin.left - margin.right;
  const plotH = height - margin.top - margin.bottom;
  const max = Math.max(...values.map((item) => Number(item[valueKey] || 0)), 1);
  const node = svg("svg", { viewBox: "0 0 " + width + " " + height, class: "dash-svg", role: "img", "aria-label": options.title || "distribution chart" });
  const tickCount = Math.min(4, max);
  for (let tick = 0; tick <= tickCount; tick++) {
    const y = margin.top + plotH - (plotH * tick) / tickCount;
    node.append(
      svg("line", { x1: margin.left, x2: width - margin.right, y1: y, y2: y, class: "dash-gridline" }),
      svg("text", { x: margin.left - 8, y: y + 4, "text-anchor": "end", class: "dash-axis-text" }, String(Math.round((max * tick) / tickCount))),
    );
  }
  const slot = plotW / values.length;
  const barWidth = Math.max(1, Math.min(30, slot * 0.58));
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
    if (values.length <= 12 || index % Math.ceil(values.length / 12) === 0) {
      group.append(svg("text", { x: x + barWidth / 2, y: y - 6, "text-anchor": "middle", class: "dash-bar-value" }, String(value)));
    }
    const label = String(item[labelKey] || "");
    const stride = Math.ceil(values.length / 9);
    if (index === values.length - 1 || (index % stride === 0 && index + stride < values.length)) {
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
  const ring = svg("svg", { viewBox: "0 0 176 176", class: "dash-donut", role: "group", "aria-label": options.title });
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
  ring.append(svg("text", { x: 88, y: 84, "text-anchor": "middle", class: "dash-donut-number" }, String(total)), svg("text", { x: 88, y: 103, "text-anchor": "middle", class: "dash-donut-caption" }, options.unit || "PAPERS"));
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
  const cloud = make("div", { className: "dash-cloud", attrs: { role: "img", "aria-label": "research keyword word cloud" } });
  entries.forEach((entry, index) => {
    const ratio = Math.pow(Math.max(0, entry.score) / max, 1.7);
    const wordCount = String(entry.text || "").trim().split(/\s+/).filter(Boolean).length;
    const phraseFactor = Math.max(0.84, 1 - Math.max(0, wordCount - 1) * 0.055);
    const size = 12 + ratio * phraseFactor * 34;
    const color = entry.color && entry.color !== "#64748b" ? entry.color : PALETTE[index % PALETTE.length];
    const evidence = [
      "出现 " + entry.count + " 篇",
      entry.keywordCount ? "关键词 " + entry.keywordCount : "",
      entry.titleCount ? "标题 " + entry.titleCount : "",
      entry.abstractCount ? "摘要 " + entry.abstractCount : "",
      "热度 " + entry.score,
    ].filter(Boolean).join(" · ");
    const span = make("span", {
      className: "dash-cloud-word",
      text: entry.text,
      attrs: { title: entry.text + " · " + evidence },
      style: {
        fontSize: size.toFixed(1) + "px",
        color,
        fontWeight: String(460 + Math.round(ratio * 300)),
        opacity: String(0.58 + ratio * 0.38),
        animationDelay: ((index % 12) * 35) + "ms",
      },
    });
    cloud.append(span);
  });
  return cloud;
}

function clampNumber(value, minimum, maximum) {
  return Math.min(maximum, Math.max(minimum, value));
}

function layoutNetworkNodes(nodes, edges, width, height) {
  const positions = new Map();
  const count = Math.max(1, nodes.length);
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const baseRadius = Math.min(width, height) * 0.3;
  nodes.forEach((node, index) => {
    const radius = baseRadius * Math.sqrt((index + 1) / count);
    const angle = index * goldenAngle;
    positions.set(node.id, {
      x: width / 2 + Math.cos(angle) * radius,
      y: height / 2 + Math.sin(angle) * radius * 0.8,
      vx: 0,
      vy: 0,
    });
  });
  const maxEdge = Math.max(...edges.map((edge) => Number(edge.weight || 1)), 1);
  for (let iteration = 0; iteration < 180; iteration++) {
    const points = [...positions.entries()];
    for (let leftIndex = 0; leftIndex < points.length; leftIndex++) {
      const [leftId, left] = points[leftIndex];
      for (let rightIndex = leftIndex + 1; rightIndex < points.length; rightIndex++) {
        const [rightId, right] = points[rightIndex];
        const dx = right.x - left.x;
        const dy = right.y - left.y;
        const distance = Math.max(8, Math.hypot(dx, dy));
        const force = 5200 / (distance * distance);
        const fx = (dx / distance) * force;
        const fy = (dy / distance) * force;
        const leftItem = positions.get(leftId);
        const rightItem = positions.get(rightId);
        leftItem.vx -= fx;
        leftItem.vy -= fy;
        rightItem.vx += fx;
        rightItem.vy += fy;
      }
    }
    for (const edge of edges) {
      const left = positions.get(edge.source);
      const right = positions.get(edge.target);
      if (!left || !right) continue;
      const dx = right.x - left.x;
      const dy = right.y - left.y;
      const distance = Math.max(1, Math.hypot(dx, dy));
      const strength = Number(edge.weight || 1) / maxEdge;
      const desired = 104 - strength * 34;
      const force = (distance - desired) * (0.018 + strength * 0.012);
      const fx = (dx / distance) * force;
      const fy = (dy / distance) * force;
      left.vx += fx;
      left.vy += fy;
      right.vx -= fx;
      right.vy -= fy;
    }
    for (const point of positions.values()) {
      point.vx += (width / 2 - point.x) * 0.004;
      point.vy += (height / 2 - point.y) * 0.004;
      point.vx *= 0.8;
      point.vy *= 0.8;
      const speed = Math.hypot(point.vx, point.vy);
      if (speed > 11) {
        point.vx = (point.vx / speed) * 11;
        point.vy = (point.vy / speed) * 11;
      }
      point.x += point.vx;
      point.y += point.vy;
    }
  }
  const points = [...positions.values()];
  const minX = Math.min(...points.map((point) => point.x));
  const maxX = Math.max(...points.map((point) => point.x));
  const minY = Math.min(...points.map((point) => point.y));
  const maxY = Math.max(...points.map((point) => point.y));
  const marginX = 64;
  const marginTop = 68;
  const marginBottom = 40;
  const spanX = Math.max(1, maxX - minX);
  const spanY = Math.max(1, maxY - minY);
  const availableHeight = height - marginTop - marginBottom;
  const scale = Math.min((width - marginX * 2) / spanX, availableHeight / spanY, 1.55);
  const offsetX = (width - spanX * scale) / 2;
  const offsetY = marginTop + (availableHeight - spanY * scale) / 2;
  for (const point of positions.values()) {
    point.x = offsetX + (point.x - minX) * scale;
    point.y = offsetY + (point.y - minY) * scale;
  }
  return positions;
}

function networkChart(nodes, edges, options = {}) {
  if (!nodes.length) return emptyChart(options.empty || "暂无关系网络数据");
  const store = options.stateStore;
  const stateKey = options.stateKey || options.title || "network";
  let controller = store?.get(stateKey);
  if (!controller) {
    controller = createNetworkController(nodes, edges, options);
    store?.set(stateKey, controller);
  } else {
    controller.update(nodes, edges, options);
  }
  const host = make("div", { className: "dash-network-host" });
  controller.attach(host);
  return host;
}

function createNetworkController(initialNodes, initialEdges, options) {
  const width = 760;
  const height = 420;
  const minimumZoom = 0.5;
  const maximumZoom = 4;
  const labels = options.labels || {};
  const events = new AbortController();
  const state = {
    zoom: 1,
    panX: 0,
    panY: 0,
    selectedId: null,
    hoverId: null,
    expanded: false,
    topologyKey: "",
    positions: new Map(),
    pinned: new Set(),
  };
  let nodes = initialNodes;
  let edges = initialEdges;
  let nodeElements = new Map();
  let edgeElements = new Map();
  let drag = null;
  let activePointers = new Map();
  let pinch = null;
  let lastNodeDragEnd = 0;
  let lastPanEnd = 0;
  let modal = null;
  let modalEvents = null;
  let mount = null;
  let disposed = false;

  const host = make("div", { className: "dash-network-host" });
  const stage = make("div", { className: "dash-network-stage", attrs: { "data-network": options.stateKey || "" } });
  const tooltip = make("div", { className: "dash-network-tooltip", attrs: { hidden: true, role: "tooltip" } });
  const detail = make("aside", { className: "dash-network-detail", attrs: { hidden: true } });
  const toolbar = make("div", { className: "dash-network-toolbar", attrs: { role: "toolbar", "aria-label": labels.toolbar || "Graph controls" } });
  const zoomOutButton = make("button", { text: "−", attrs: { type: "button", "aria-label": labels.zoomOut || "Zoom out", title: labels.zoomOut || "Zoom out" } });
  const zoomReadout = make("button", { className: "dash-network-zoom", text: "100%", attrs: { type: "button", "aria-label": labels.fit || "Fit", title: labels.fit || "Fit", "aria-live": "polite" } });
  const zoomInButton = make("button", { text: "+", attrs: { type: "button", "aria-label": labels.zoomIn || "Zoom in", title: labels.zoomIn || "Zoom in" } });
  const fitButton = make("button", { text: labels.fit || "Fit", attrs: { type: "button", title: labels.fit || "Fit" } });
  const resetButton = make("button", { text: labels.reset || "Reset", attrs: { type: "button", title: labels.reset || "Reset layout" } });
  const expandButton = make("button", { text: labels.expand || "Expand", attrs: { type: "button", title: labels.expand || "Expand" } });
  toolbar.append(zoomOutButton, zoomReadout, zoomInButton, fitButton, resetButton, expandButton);

  const graph = svg("svg", {
    viewBox: "0 0 " + width + " " + height,
    class: "dash-svg dash-network",
    role: "img",
    "aria-label": options.title || "relationship network",
  });
  const viewport = svg("g", { class: "dash-network-viewport" });
  const edgeLayer = svg("g", { class: "dash-network-edges" });
  const nodeLayer = svg("g", { class: "dash-network-nodes" });
  viewport.append(edgeLayer, nodeLayer);
  graph.append(viewport);
  stage.append(graph, toolbar, tooltip, detail);

  function applyTransform() {
    viewport.setAttribute(
      "transform",
      "translate(" + state.panX.toFixed(2) + " " + state.panY.toFixed(2) + ") scale(" + state.zoom.toFixed(4) + ")",
    );
    zoomReadout.textContent = Math.round(state.zoom * 100) + "%";
    graph.classList.toggle("show-all-labels", state.zoom >= 1.3);
  }

  function clientToGraph(event) {
    const rect = graph.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) / Math.max(1, rect.width)) * width,
      y: ((event.clientY - rect.top) / Math.max(1, rect.height)) * height,
      rect,
    };
  }

  function zoomAt(clientX, clientY, factor) {
    const rect = graph.getBoundingClientRect();
    const focusX = ((clientX - rect.left) / Math.max(1, rect.width)) * width;
    const focusY = ((clientY - rect.top) / Math.max(1, rect.height)) * height;
    const nextZoom = clampNumber(state.zoom * factor, minimumZoom, maximumZoom);
    const ratio = nextZoom / state.zoom;
    state.panX = focusX - (focusX - state.panX) * ratio;
    state.panY = focusY - (focusY - state.panY) * ratio;
    state.zoom = nextZoom;
    applyTransform();
  }

  function zoomAtCenter(factor) {
    const rect = graph.getBoundingClientRect();
    zoomAt(rect.left + rect.width / 2, rect.top + rect.height / 2, factor);
  }

  function fitView() {
    const points = [...state.positions.values()];
    if (!points.length) return;
    const minX = Math.min(...points.map((point) => point.x));
    const maxX = Math.max(...points.map((point) => point.x));
    const minY = Math.min(...points.map((point) => point.y));
    const maxY = Math.max(...points.map((point) => point.y));
    const padding = 48;
    const spanX = Math.max(1, maxX - minX);
    const spanY = Math.max(1, maxY - minY);
    state.zoom = clampNumber(Math.min((width - padding * 2) / spanX, (height - padding * 2) / spanY, 1.6), minimumZoom, maximumZoom);
    state.panX = width / 2 - ((minX + maxX) / 2) * state.zoom;
    state.panY = height / 2 - ((minY + maxY) / 2) * state.zoom;
    applyTransform();
  }

  function updateNodePosition(nodeId) {
    const point = state.positions.get(nodeId);
    const item = nodeElements.get(nodeId);
    if (!point || !item) return;
    item.group.setAttribute("transform", "translate(" + point.x.toFixed(2) + " " + point.y.toFixed(2) + ")");
    const rightSide = point.x >= width / 2;
    item.label.setAttribute("x", rightSide ? item.radius + 7 : -(item.radius + 7));
    item.label.setAttribute("text-anchor", rightSide ? "start" : "end");
  }

  function updateEdgePosition(key) {
    const item = edgeElements.get(key);
    if (!item) return;
    const left = state.positions.get(item.edge.source);
    const right = state.positions.get(item.edge.target);
    if (!left || !right) return;
    item.line.setAttribute("x1", left.x.toFixed(2));
    item.line.setAttribute("y1", left.y.toFixed(2));
    item.line.setAttribute("x2", right.x.toFixed(2));
    item.line.setAttribute("y2", right.y.toFixed(2));
  }

  function connectedInfo(nodeId) {
    const info = new Map();
    for (const edge of edges) {
      const other = edge.source === nodeId ? edge.target : edge.target === nodeId ? edge.source : null;
      if (!other) continue;
      info.set(other, (info.get(other) || 0) + Number(edge.weight || 1));
    }
    return [...info.entries()]
      .map(([id, weight]) => ({ id, weight }))
      .sort((left, right) => right.weight - left.weight);
  }

  function refreshHighlight() {
    const focusId = state.hoverId || state.selectedId;
    const neighbors = new Set(focusId ? connectedInfo(focusId).map((item) => item.id) : []);
    for (const [nodeId, item] of nodeElements) {
      item.group.classList.toggle("selected", nodeId === state.selectedId);
      item.group.classList.toggle("highlight", Boolean(focusId && neighbors.has(nodeId)));
      item.group.classList.toggle("dim", Boolean(focusId && nodeId !== focusId && !neighbors.has(nodeId)));
    }
    for (const item of edgeElements.values()) {
      const touchesFocus = Boolean(focusId && (item.edge.source === focusId || item.edge.target === focusId));
      item.line.classList.toggle("highlight", touchesFocus);
      item.line.classList.toggle("dim", Boolean(focusId && !touchesFocus));
    }
  }

  function hideTooltip() {
    tooltip.hidden = true;
  }

  function showTooltip(text, event, target) {
    tooltip.textContent = text;
    tooltip.hidden = false;
    const stageRect = stage.getBoundingClientRect();
    const targetRect = target?.getBoundingClientRect?.();
    const hasPointer = Number.isFinite(event?.clientX) && Number.isFinite(event?.clientY) && event.clientX > 0;
    const rawX = hasPointer ? event.clientX - stageRect.left + 12 : (targetRect?.left || stageRect.left) - stageRect.left + 12;
    const rawY = hasPointer ? event.clientY - stageRect.top - tooltip.offsetHeight - 10 : (targetRect?.top || stageRect.top) - stageRect.top - tooltip.offsetHeight - 8;
    tooltip.style.left = Math.max(8, Math.min(stageRect.width - tooltip.offsetWidth - 8, rawX)) + "px";
    tooltip.style.top = Math.max(8, Math.min(stageRect.height - tooltip.offsetHeight - 8, rawY)) + "px";
  }

  function renderDetail(nodeId) {
    const node = nodes.find((item) => item.id === nodeId);
    if (!node) {
      detail.hidden = true;
      detail.replaceChildren();
      return;
    }
    const relations = connectedInfo(nodeId);
    const nodeById = new Map(nodes.map((item) => [item.id, item]));
    const rows = options.detailRows ? options.detailRows(node, relations) : [[options.detailMetric || labels.metric || "Value", node.weight]];
    const head = make("div", { className: "dash-network-detail-head" }, [
      make("div", {}, [
        make("span", { className: "dash-network-detail-type", text: options.typeLabel || "" }),
        make("strong", { text: node.label || node.id }),
      ]),
      make("button", { className: "dash-network-detail-close", text: "×", attrs: { type: "button", "aria-label": labels.close || "Close", title: labels.close || "Close" } }),
    ]);
    head.lastElementChild.addEventListener("click", () => selectNode(null), { signal: events.signal });
    detail.replaceChildren(head);
    if (rows.length) {
      const list = make("dl", { className: "dash-network-detail-list" });
      for (const [label, value] of rows) {
        if (value === null || value === undefined || value === "") continue;
        list.append(make("div", {}, [make("dt", { text: label }), make("dd", { text: String(value) })]));
      }
      detail.append(list);
    }
    if (relations.length) {
      detail.append(make("span", { className: "dash-network-detail-subtitle", text: options.relationLabel || labels.relations || "Connections" }));
      const relationList = make("div", { className: "dash-network-detail-relations" });
      for (const relation of relations.slice(0, 8)) {
        const neighbor = nodeById.get(relation.id);
        if (!neighbor) continue;
        const button = make("button", { attrs: { type: "button", title: neighbor.label || neighbor.id } }, [
          make("span", { text: neighbor.label || neighbor.id }),
          make("small", { text: options.relationValue ? options.relationValue(relation.weight) : String(relation.weight) }),
        ]);
        button.addEventListener("click", () => {
          selectNode(relation.id);
          centerOnNode(relation.id);
        }, { signal: events.signal });
        relationList.append(button);
      }
      detail.append(relationList);
    }
    detail.hidden = false;
  }

  function selectNode(nodeId) {
    state.selectedId = nodeId && nodes.some((node) => node.id === nodeId) ? nodeId : null;
    refreshHighlight();
    if (state.selectedId) renderDetail(state.selectedId);
    else {
      detail.hidden = true;
      detail.replaceChildren();
    }
  }

  function centerOnNode(nodeId, targetZoom) {
    const point = state.positions.get(nodeId);
    if (!point) return;
    state.zoom = clampNumber(targetZoom || Math.max(1.55, Math.min(state.zoom, 2.2)), minimumZoom, maximumZoom);
    state.panX = width / 2 - point.x * state.zoom;
    state.panY = height / 2 - point.y * state.zoom;
    applyTransform();
  }

  function rebuildLayers() {
    edgeLayer.replaceChildren();
    nodeLayer.replaceChildren();
    edgeElements = new Map();
    nodeElements = new Map();
    const maxWeight = Math.max(...nodes.map((node) => Number(node.weight || 1)), 1);
    const maxEdge = Math.max(...edges.map((edge) => Number(edge.weight || 1)), 1);
    const prominentIds = new Set(
      [...nodes]
        .sort((left, right) => Number(right.weight || 0) - Number(left.weight || 0))
        .slice(0, options.alwaysLabelCount ?? 8)
        .map((node) => node.id),
    );
    edges.forEach((edge, index) => {
      const key = edge.source + "::" + edge.target + "::" + index;
      const line = svg("line", {
        class: "dash-network-edge",
        stroke: options.edgeColor || "#6366f1",
        "stroke-width": 0.75 + (Number(edge.weight || 1) / maxEdge) * 2.6,
        "stroke-opacity": 0.16 + (Number(edge.weight || 1) / maxEdge) * 0.42,
      });
      const relationText = (weight) => (options.relationValue ? options.relationValue(weight) : String(weight));
      line.addEventListener("pointerenter", (event) => {
        const source = nodes.find((node) => node.id === edge.source);
        const target = nodes.find((node) => node.id === edge.target);
        showTooltip((source?.label || edge.source) + " ↔ " + (target?.label || edge.target) + " · " + relationText(edge.weight), event, line);
      }, { signal: events.signal });
      line.addEventListener("pointermove", (event) => showTooltip(tooltip.textContent, event, line), { signal: events.signal });
      line.addEventListener("pointerleave", hideTooltip, { signal: events.signal });
      edgeElements.set(key, { edge, line });
      edgeLayer.append(line);
    });
    nodes.forEach((node, index) => {
      const weight = Number(node.weight || 1);
      const radius = 5.5 + Math.sqrt(weight / maxWeight) * 12.5;
      const color = node.color || (options.colorFor ? options.colorFor(node, index) : PALETTE[index % PALETTE.length]);
      const labelText = String(node.label || node.id || "");
      const tip = options.tooltip ? options.tooltip(node) : labelText + " · " + (options.describe ? options.describe(node) : weight);
      const group = svg("g", {
        class: "dash-network-node" + (prominentIds.has(node.id) ? " label-prominent" : " label-muted"),
        tabindex: "0",
        role: "button",
        "aria-label": tip,
        "data-id": node.id,
      });
      group.append(
        svg("circle", { r: radius + 5, fill: color, opacity: 0.1, class: "dash-network-halo" }),
        svg("circle", { r: radius, fill: color, stroke: "var(--lit-card, #fff)", "stroke-width": 2, class: "dash-network-dot" }),
      );
      const label = svg("text", { y: 3.5, class: "dash-network-label" }, labelText.length > 23 ? labelText.slice(0, 22) + "…" : labelText);
      group.append(label);
      group.addEventListener("pointerenter", (event) => {
        state.hoverId = node.id;
        refreshHighlight();
        showTooltip(tip, event, group);
      }, { signal: events.signal });
      group.addEventListener("pointermove", (event) => showTooltip(tip, event, group), { signal: events.signal });
      group.addEventListener("pointerleave", () => {
        state.hoverId = null;
        hideTooltip();
        refreshHighlight();
      }, { signal: events.signal });
      group.addEventListener("pointerdown", (event) => {
        if (event.button !== 0 && event.pointerType === "mouse") return;
        event.stopPropagation();
        event.preventDefault();
        const point = state.positions.get(node.id);
        const coordinates = clientToGraph(event);
        drag = {
          type: "node",
          id: node.id,
          pointerId: event.pointerId,
          startX: coordinates.x,
          startY: coordinates.y,
          originX: point?.x || 0,
          originY: point?.y || 0,
          moved: false,
        };
        graph.setPointerCapture(event.pointerId);
        hideTooltip();
      }, { signal: events.signal });
      group.addEventListener("click", (event) => {
        event.stopPropagation();
        if (Date.now() - lastNodeDragEnd < 80) return;
        selectNode(node.id);
      }, { signal: events.signal });
      group.addEventListener("dblclick", (event) => {
        event.preventDefault();
        event.stopPropagation();
        selectNode(node.id);
        centerOnNode(node.id, Math.max(1.65, state.zoom * 1.25));
      }, { signal: events.signal });
      group.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        selectNode(node.id);
      }, { signal: events.signal });
      nodeElements.set(node.id, { node, group, label, radius, color });
      nodeLayer.append(group);
    });
    for (const nodeId of state.positions.keys()) updateNodePosition(nodeId);
    for (const key of edgeElements.keys()) updateEdgePosition(key);
    refreshHighlight();
    if (state.selectedId) renderDetail(state.selectedId);
    else detail.hidden = true;
  }

  function topologyKeyFor(nodeList, edgeList) {
    return nodeList.map((node) => node.id).sort().join("|") + "::" + edgeList.map((edge) => edge.source + ">" + edge.target).sort().join("|");
  }

  function updateData(nextNodes, nextEdges, nextOptions = {}) {
    if (disposed) return;
    nodes = nextNodes;
    edges = nextEdges;
    options = { ...options, ...nextOptions };
    const topologyKey = topologyKeyFor(nodes, edges);
    if (topologyKey !== state.topologyKey || state.positions.size !== nodes.length) {
      const layout = layoutNetworkNodes(nodes, edges, width, height);
      const nextPositions = new Map();
      for (const node of nodes) {
        const candidate = state.positions.get(node.id) || layout.get(node.id);
        nextPositions.set(node.id, { x: candidate.x, y: candidate.y });
      }
      state.positions = nextPositions;
      state.topologyKey = topologyKey;
      const validIds = new Set(nodes.map((node) => node.id));
      state.pinned = new Set([...state.pinned].filter((id) => validIds.has(id)));
      if (state.selectedId && !validIds.has(state.selectedId)) state.selectedId = null;
      if (state.hoverId && !validIds.has(state.hoverId)) state.hoverId = null;
    }
    rebuildLayers();
    applyTransform();
  }

  function resetLayout() {
    state.positions = layoutNetworkNodes(nodes, edges, width, height);
    state.pinned.clear();
    state.hoverId = null;
    state.selectedId = null;
    detail.hidden = true;
    rebuildLayers();
    fitView();
  }

  function updateExpandLabel() {
    expandButton.textContent = state.expanded ? labels.collapse || "Close" : labels.expand || "Expand";
    expandButton.title = state.expanded ? labels.collapse || "Close" : labels.expand || "Expand";
  }

  function closeModal() {
    if (!modal) return;
    modalEvents?.abort();
    modalEvents = null;
    modal.remove();
    modal = null;
    state.expanded = false;
    if (mount?.isConnected) mount.replaceChildren(stage);
    else host.append(stage);
    updateExpandLabel();
  }

  function openModal() {
    if (!options.overlayHost || state.expanded) return;
    state.expanded = true;
    modalEvents = new AbortController();
    const dialog = make("div", { className: "dash-network-dialog", attrs: { role: "dialog", "aria-modal": "true", "aria-label": options.title || "relationship network", tabindex: "-1" } });
    const header = make("header", { className: "dash-network-dialog-head" }, [
      make("div", {}, [make("strong", { text: options.displayTitle || options.title || "" }), make("span", { text: options.subtitle || labels.expandedHint || "" })]),
      make("button", { className: "dash-network-dialog-close", text: "×", attrs: { type: "button", "aria-label": labels.close || "Close", title: labels.close || "Close" } }),
    ]);
    header.lastElementChild.addEventListener("click", closeModal, { signal: modalEvents.signal });
    const body = make("div", { className: "dash-network-dialog-body" });
    modal = make("div", { className: "dash-network-modal" }, [dialog]);
    dialog.append(header, body);
    body.append(stage);
    modal.addEventListener("click", (event) => {
      if (event.target === modal) closeModal();
    }, { signal: modalEvents.signal });
    modal.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closeModal();
      }
    }, { signal: modalEvents.signal });
    options.overlayHost.append(modal);
    if (mount) mount.replaceChildren(make("div", { className: "dash-network-expanded-placeholder", text: labels.expandedPlaceholder || "" }));
    updateExpandLabel();
    dialog.focus();
  }

  zoomOutButton.addEventListener("click", () => zoomAtCenter(1 / 1.22), { signal: events.signal });
  zoomInButton.addEventListener("click", () => zoomAtCenter(1.22), { signal: events.signal });
  zoomReadout.addEventListener("click", fitView, { signal: events.signal });
  fitButton.addEventListener("click", fitView, { signal: events.signal });
  resetButton.addEventListener("click", resetLayout, { signal: events.signal });
  expandButton.addEventListener("click", () => (state.expanded ? closeModal() : openModal()), { signal: events.signal });

  graph.addEventListener("wheel", (event) => {
    event.preventDefault();
    const delta = event.deltaMode === 1 ? event.deltaY * 18 : event.deltaMode === 2 ? event.deltaY * 420 : event.deltaY;
    zoomAt(event.clientX, event.clientY, Math.exp(-delta * 0.0015));
  }, { passive: false, signal: events.signal });

  graph.addEventListener("pointerdown", (event) => {
    if (event.target.closest?.(".dash-network-node")) return;
    if (event.button !== 0 && event.pointerType === "mouse") return;
    const coordinates = clientToGraph(event);
    activePointers.set(event.pointerId, { x: coordinates.x, y: coordinates.y, clientX: event.clientX, clientY: event.clientY });
    graph.setPointerCapture(event.pointerId);
    graph.classList.add("is-panning");
    hideTooltip();
    if (activePointers.size === 2) {
      const points = [...activePointers.values()];
      pinch = {
        distance: Math.max(1, Math.hypot(points[1].clientX - points[0].clientX, points[1].clientY - points[0].clientY)),
        midX: (points[0].clientX + points[1].clientX) / 2,
        midY: (points[0].clientY + points[1].clientY) / 2,
      };
    }
  }, { signal: events.signal });

  graph.addEventListener("pointermove", (event) => {
    if (drag?.type === "node" && drag.pointerId === event.pointerId) {
      const coordinates = clientToGraph(event);
      const dx = coordinates.x - drag.startX;
      const dy = coordinates.y - drag.startY;
      if (Math.hypot(dx, dy) > 3) drag.moved = true;
      if (!drag.moved) return;
      const point = state.positions.get(drag.id);
      if (!point) return;
      point.x = clampNumber(drag.originX + dx, 8, width - 8);
      point.y = clampNumber(drag.originY + dy, 8, height - 8);
      state.pinned.add(drag.id);
      updateNodePosition(drag.id);
      for (const [key, item] of edgeElements) {
        if (item.edge.source === drag.id || item.edge.target === drag.id) updateEdgePosition(key);
      }
      return;
    }
    if (!activePointers.has(event.pointerId)) return;
    const coordinates = clientToGraph(event);
    const previous = activePointers.get(event.pointerId);
    activePointers.set(event.pointerId, { x: coordinates.x, y: coordinates.y, clientX: event.clientX, clientY: event.clientY });
    if (activePointers.size >= 2 && pinch) {
      const points = [...activePointers.values()];
      const distance = Math.max(1, Math.hypot(points[1].clientX - points[0].clientX, points[1].clientY - points[0].clientY));
      const midX = (points[0].clientX + points[1].clientX) / 2;
      const midY = (points[0].clientY + points[1].clientY) / 2;
      const rect = graph.getBoundingClientRect();
      const previousMidX = ((pinch.midX - rect.left) / Math.max(1, rect.width)) * width;
      const previousMidY = ((pinch.midY - rect.top) / Math.max(1, rect.height)) * height;
      const nextZoom = clampNumber(state.zoom * (distance / pinch.distance), minimumZoom, maximumZoom);
      const ratio = nextZoom / state.zoom;
      state.panX = previousMidX - (previousMidX - state.panX) * ratio + ((midX - pinch.midX) / Math.max(1, rect.width)) * width;
      state.panY = previousMidY - (previousMidY - state.panY) * ratio + ((midY - pinch.midY) / Math.max(1, rect.height)) * height;
      state.zoom = nextZoom;
      pinch = { distance, midX, midY };
      applyTransform();
      return;
    }
    state.panX += coordinates.x - previous.x;
    state.panY += coordinates.y - previous.y;
    applyTransform();
    lastPanEnd = Date.now();
  }, { signal: events.signal });

  function finishPointer(event) {
    if (drag?.type === "node" && drag.pointerId === event.pointerId) {
      const draggedId = drag.id;
      const moved = drag.moved;
      lastNodeDragEnd = Date.now();
      drag = null;
      if (graph.hasPointerCapture(event.pointerId)) graph.releasePointerCapture(event.pointerId);
      if (!moved) selectNode(draggedId);
      return;
    }
    if (activePointers.has(event.pointerId)) {
      activePointers.delete(event.pointerId);
      if (graph.hasPointerCapture(event.pointerId)) graph.releasePointerCapture(event.pointerId);
      if (activePointers.size < 2) pinch = null;
      if (!activePointers.size) graph.classList.remove("is-panning");
    }
  }
  graph.addEventListener("pointerup", finishPointer, { signal: events.signal });
  graph.addEventListener("pointercancel", finishPointer, { signal: events.signal });
  graph.addEventListener("click", (event) => {
    if (Date.now() - lastPanEnd < 80 || Date.now() - lastNodeDragEnd < 80) return;
    if (event.target.closest?.(".dash-network-node,.dash-network-edge")) return;
    selectNode(null);
  }, { signal: events.signal });

  stage.addEventListener("keydown", (event) => {
    if (event.target.closest?.("button")) return;
    if (event.key === "+" || event.key === "=") {
      event.preventDefault();
      zoomAtCenter(1.2);
    } else if (event.key === "-") {
      event.preventDefault();
      zoomAtCenter(1 / 1.2);
    } else if (event.key === "0") {
      event.preventDefault();
      fitView();
    } else if (event.key === "Escape") {
      selectNode(null);
    } else if (event.key.startsWith("Arrow")) {
      event.preventDefault();
      const step = event.shiftKey ? 48 : 24;
      if (event.key === "ArrowLeft") state.panX += step;
      if (event.key === "ArrowRight") state.panX -= step;
      if (event.key === "ArrowUp") state.panY += step;
      if (event.key === "ArrowDown") state.panY -= step;
      applyTransform();
    }
  }, { signal: events.signal });

  function dispose() {
    if (disposed) return;
    disposed = true;
    events.abort();
    modalEvents?.abort();
    modalEvents = null;
    modal?.remove();
    modal = null;
    stage.remove();
  }

  options.signal?.addEventListener("abort", dispose, { once: true });
  updateData(initialNodes, initialEdges, options);
  applyTransform();

  return {
    state,
    attach(nextMount) {
      mount = nextMount;
      if (state.expanded) {
        mount.replaceChildren(make("div", { className: "dash-network-expanded-placeholder", text: labels.expandedPlaceholder || "" }));
        if (!modal?.isConnected && options.overlayHost) {
          state.expanded = false;
          openModal();
        }
      } else {
        mount.replaceChildren(stage);
      }
    },
    update: updateData,
    dispose,
  };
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

function sourceBreakdown(items, otherLabel, limit = 4) {
  const rows = (items || [])
    .filter((item) => Number(item.count || 0) > 0)
    .map((item) => ({ name: item.name || otherLabel, count: Number(item.count) }))
    .sort((left, right) => right.count - left.count || left.name.localeCompare(right.name));
  if (rows.length <= limit) return rows;
  const others = rows.slice(limit).reduce((sum, item) => sum + item.count, 0);
  return [...rows.slice(0, limit), { name: otherLabel, count: others, other: true }];
}

function sourceDonutChart(items, l, formatter = Intl.NumberFormat()) {
  const rows = sourceBreakdown(items, l("其他", "Other"));
  if (!rows.length) return emptyChart(l("暂无元数据来源", "No metadata sources"));
  const total = rows.reduce((sum, item) => sum + item.count, 0);
  const radius = 48;
  const circumference = 2 * Math.PI * radius;
  const chart = svg("svg", {
    viewBox: "0 0 132 132",
    class: "dash-source-donut",
    role: "img",
    "aria-label": l("元数据来源构成", "Metadata source distribution"),
  });
  chart.append(svg("circle", {
    cx: 66,
    cy: 66,
    r: radius,
    fill: "none",
    stroke: "currentColor",
    "stroke-width": 18,
    class: "dash-source-track",
  }));
  let offset = 0;
  rows.forEach((row, index) => {
    const fraction = row.count / total;
    const color = row.other ? "#94a3b8" : PALETTE[index % PALETTE.length];
    row.color = color;
    const segment = svg("circle", {
      cx: 66,
      cy: 66,
      r: radius,
      fill: "none",
      stroke: color,
      "stroke-width": 18,
      "stroke-dasharray": Math.max(0, fraction * circumference - (rows.length > 1 ? 1.4 : 0)) + " " + circumference,
      "stroke-dashoffset": -offset,
      transform: "rotate(-90 66 66)",
      class: "dash-source-segment",
      style: "--segment-delay: " + (index * 55) + "ms",
    });
    segment.append(svg("title", {}, row.name + " · " + row.count + " 篇 · " + Math.round(fraction * 100) + "%"));
    chart.append(segment);
    offset += fraction * circumference;
  });
  chart.append(
    svg("text", { x: 66, y: 65, "text-anchor": "middle", class: "dash-source-total" }, formatter.format(total)),
    svg("text", { x: 66, y: 80, "text-anchor": "middle", class: "dash-source-caption" }, l("论文", "PAPERS")),
  );
  const legend = make("div", { className: "dash-source-legend" });
  for (const row of rows) {
    const exactShare = (row.count / total) * 100;
    const shareLabel = exactShare > 0 && exactShare < 1 ? "<1%" : Math.round(exactShare) + "%";
    legend.append(make("div", {
      className: "dash-source-row",
      attrs: { title: row.name + " · " + row.count + " 篇 · " + shareLabel },
    }, [
      make("span", { className: "dash-dot", style: { "--dot": row.color } }),
      make("span", { className: "dash-source-name", text: shortText(row.name, 20) }),
      make("strong", { text: formatter.format(row.count) }),
      make("small", { text: shareLabel }),
    ]));
  }
  return make("div", { className: "dash-source-layout" }, [chart, legend]);
}

function channelOverview(items, l, formatter = Intl.NumberFormat()) {
  const rows = (items || [])
    .filter((item) => Number(item.count || 0) > 0)
    .map((item) => ({ name: channelLabel(item.name), count: Number(item.count) }))
    .sort((left, right) => right.count - left.count);
  if (!rows.length) return make("p", { className: "dash-provenance-empty", text: l("暂无入库渠道记录", "No acquisition records") });
  if (rows.length === 1) {
    return make("div", { className: "dash-channel-primary" }, [
      make("div", {}, [
        make("span", { text: l("主要渠道", "Primary channel") }),
        make("strong", { text: rows[0].name }),
      ]),
      make("div", { className: "dash-channel-count" }, [
        make("b", { text: formatter.format(rows[0].count) }),
        make("small", { text: l("篇", "papers") }),
      ]),
    ]);
  }
  const max = Math.max(...rows.map((row) => row.count), 1);
  const list = make("div", { className: "dash-channel-list" });
  rows.slice(0, 4).forEach((row, index) => {
    list.append(make("div", { className: "dash-channel-row", attrs: { title: row.name + " · " + row.count + " 篇" } }, [
      make("span", { text: row.name }),
      make("i", {}, [make("b", { style: { width: Math.max(5, (row.count / max) * 100) + "%", "--bar": PALETTE[index % PALETTE.length] } })]),
      make("strong", { text: formatter.format(row.count) }),
    ]));
  });
  return list;
}

function queryContributionBars(items, l, formatter = Intl.NumberFormat()) {
  const rows = (items || []).filter((item) => Number(item.count || 0) > 0).slice(0, 4);
  if (!rows.length) {
    return make("p", {
      className: "dash-provenance-empty",
      text: l("当前范围暂无查询来源记录", "No query provenance recorded for this scope"),
    });
  }
  const max = Math.max(...rows.map((row) => Number(row.count || 0)), 1);
  const list = make("div", { className: "dash-query-bars" });
  rows.forEach((row, index) => {
    const count = Number(row.count || 0);
    const query = row.query || row.name || l("未记录查询", "Unrecorded query");
    list.append(make("div", { className: "dash-query-item", attrs: { title: query + " · " + count + " 篇" } }, [
      make("div", { className: "dash-query-line" }, [
        make("span", { text: shortText(query, 38) }),
        make("strong", { text: formatter.format(count) }),
      ]),
      make("div", { className: "dash-query-track" }, [
        make("i", {
          style: {
            width: Math.max(5, (count / max) * 100) + "%",
            "--bar": PALETTE[(index + 2) % PALETTE.length],
            "--query-delay": (index * 55) + "ms",
          },
        }),
      ]),
    ]));
  });
  return list;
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
  const networkControllers = new Map();
  const POLL_MS = 8000;
  const networkLabels = {
    toolbar: l("图谱操作", "Graph controls"),
    zoomIn: l("放大", "Zoom in"),
    zoomOut: l("缩小", "Zoom out"),
    fit: l("适应", "Fit"),
    reset: l("重置", "Reset"),
    expand: l("放大查看", "Expand"),
    collapse: l("返回卡片", "Back to card"),
    close: l("关闭", "Close"),
    relations: l("关联对象", "Connections"),
    expandedHint: l("滚轮缩放 · 拖动画布平移 · 拖动节点调整布局", "Scroll to zoom · drag canvas to pan · drag nodes to reposition"),
    expandedPlaceholder: l("图谱正在放大查看", "Graph is open in expanded view"),
  };

  function disposeNetworkControllers() {
    for (const controller of networkControllers.values()) controller.dispose();
    networkControllers.clear();
  }

  function networkOverlayHost() {
    const rootNode = root.getRootNode();
    return rootNode instanceof ShadowRoot ? rootNode : document.body;
  }

  const titleSubtitle = make("p");
  const titleBlock = make("div", { className: "dash-command-title" }, [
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
  const rangeField = make("label", { className: "dash-filter-field" }, [make("span", { text: l("发表时间", "Published") }), rangeFilter]);
  const filterWrap = make("div", { className: "dash-filters" }, [
    make("label", { className: "dash-filter-field" }, [make("span", { text: l("研究主题", "Topic") }), topicFilter]),
    rangeField,
  ]);
  const refreshIcon = icon("refresh", 15);
  const refreshLabel = make("span", { text: l("立即刷新", "Refresh") });
  const refreshBtn = make("button", { className: "dash-control-btn primary", attrs: { type: "button", title: l("重新分析当前文献库", "Recompute the current library") } }, [refreshIcon, refreshLabel]);
  const toggle = make("button", { className: "dash-auto-toggle is-on", attrs: { type: "button", "aria-pressed": "true" } }, [make("span", { className: "dash-toggle-dot" }), make("span", { text: l("自动刷新 8s", "Auto 8s") })]);
  const resetFilters = make("button", {
    className: "dash-control-btn", text: l("清除筛选", "Clear filters"),
    attrs: { type: "button", hidden: true },
  });
  resetFilters.addEventListener("click", () => {
    filters.topic_id = filters.from_year = null;
    topicFilter.value = "";
    rangeFilter.value = "all";
    disposeNetworkControllers();
    void load(true);
  }, { signal });
  filterWrap.append(resetFilters);
  const commandBottom = make("div", { className: "dash-command-bottom" }, [filterWrap, make("div", { className: "dash-controls" }, [refreshBtn, toggle])]);
  const usageHint = make("p", { className: "dash-usage-hint", text: l(
    "使用提示：选择主题或发表时间可筛选下方统计，展开下方分组可查看更多分析。",
    "Tip: Select a topic or publication range to filter the statistics. Expand the sections below for more analysis.",
  ) });
  const command = make("section", { className: "dash-command" }, [commandTop, commandBottom, usageHint]);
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
    const selected = topicId == null ? null : Number(topicId);
    const normalized = selected === filters.topic_id ? null : selected;
    disposeNetworkControllers();
    filters.topic_id = normalized;
    topicFilter.value = normalized === null ? "" : String(normalized);
    void load(true);
  }

  function render(dataValue) {
    const isPublic = dataValue.scope === "public";
    const scopeLabel = isPublic ? l("公共文献池", "Public pool") : l("我的文献库", "My library");
    titleSubtitle.textContent = scopeLabel + " · " + (resetFilters.hidden
      ? l("全部论文", "All papers")
      : l("仅统计符合筛选条件的论文", "Filtered papers only"));
    const k = dataValue.kpis;
    const topicRows = dataValue.topics || [];
    const totalForDonut = k.papers || 0;
    const keywordNodes = (dataValue.keywordNetwork?.nodes || []).map((node, index) => ({ ...node, id: node.text, label: node.text, weight: node.count, color: node.color || PALETTE[index % PALETTE.length] }));
    const authorNodes = (dataValue.coauthorNetwork?.nodes || []).map((node) => ({ ...node, id: node.id, label: node.label }));
    const kpiItems = [
      { label: l("论文总量", "Papers"), value: numberFormat.format(k.papers), hint: k.yearMin ? (k.yearMin + " — " + k.yearMax) : l("年份待补充", "No year data"), icon: "book", tone: "#6366f1" },
      { label: l("作者人数", "Authors"), value: numberFormat.format(k.authors), hint: l("同一作者仅计一次", "Each author counted once"), icon: "graph", tone: "#06b6d4" },
      { label: l("覆盖主题", "Topics"), value: numberFormat.format(k.topics), hint: l("有论文的主题", "Topics with papers"), icon: "sparkles", tone: "#8b5cf6" },
      { label: l("累计引用", "Citations"), value: numberFormat.format(k.citations), hint: l("篇均引用 ", "Citations per paper: ") + k.avgCitations, icon: "chart", tone: "#f59e0b" },
      { label: l("近 30 天新增", "Added · 30d"), value: numberFormat.format(k.recent30d), hint: l("按入库时间，非发表时间", "Added date, not publication date"), icon: "refresh", tone: "#10b981" },
      { label: l("数据完整度", "Completeness"), value: Math.round((k.completeness || 0) * 100) + "%", hint: l("字段完整率均值 · 缺失摘要 ", "Mean field coverage · Missing abstracts: ") + k.missingAbstracts, icon: "file", tone: "#ec4899" },
    ];
    const kpiGrid = make("div", { className: "dash-kpis" });
    const extraKpis = make("div", { className: "dash-kpis secondary" });
    kpiItems.forEach((item, index) => {
      (index < 4 ? kpiGrid : extraKpis).append(make("article", { className: "dash-kpi", style: { "--accent": item.tone, "--delay": (index * 45) + "ms" } }, [
        make("span", { className: "dash-kpi-icon" }, [icon(item.icon, 17)]),
        make("span", { className: "dash-kpi-label", text: item.label }),
        make("strong", { className: "dash-kpi-value", text: item.value }),
        make("span", { className: "dash-kpi-hint", text: item.hint }),
      ]));
    });

    const nodes = [kpiGrid];
    if (!k.papers) {
      const message = resetFilters.hidden
        ? l("当前文献库暂无论文，请切换文献范围或前往文献检索。", "This collection is empty. Switch collections or open Search.")
        : l("没有符合条件的论文，请调整主题、年份或清除筛选。", "No matching papers. Change or clear the filters.");
      clear(content, kpiGrid, card(l("暂无论文", "No papers"), "", emptyChart(message), 12, "book"));
      return;
    }
    const topicCard = card(l("研究主题分布", "Topics"),
      filters.topic_id === null
        ? l("点选主题可筛选整个总览", "Select a topic to filter the overview")
        : l("再次点选可查看全部主题", "Select again to show all topics"),
      donutChart(topicRows, totalForDonut, { selectedId: filters.topic_id, onSelect: selectTopic, unit: l("篇论文", "PAPERS"), title: l("研究主题分布", "Topics") }), 6, "sparkles");
    nodes.push(topicCard);
    nodes.push(card(l("发表年份分布", "Publication years"), l("悬停查看各年论文数量", "Hover to see paper counts"), barChart(dataValue.years || [], { labelKey: "year", valueKey: "count", color: "#6366f1", title: l("发表年份分布", "Publication years"), tooltip: (item) => item.year + " · " + item.count + l(" 篇", " papers") }), 6, "chart"));

    // 轮询会替换图表，保留用户正在阅读的分组和网络视图。
    function analysisGroup(key, title, hint) {
      const previous = content.querySelector('[data-analysis="' + key + '"]');
      const grid = make("div", { className: "dash-content" });
      nodes.push(make("details", { className: "dash-group", attrs: { "data-analysis": key, open: previous?.open } }, [
        make("summary", {}, [make("strong", { text: title }), make("span", { text: hint })]),
        grid,
      ]));
      return grid;
    }

    const trends = analysisGroup("trends", l("热点与引用", "Topics & citations"), l("关键词、年度趋势和高引论文", "Keywords, yearly trends and most cited papers"));
    trends.append(card(l("研究热点词云", "Research vocabulary"), l("关键词权重 + 标题与摘要词频", "Keyword weight with title and abstract support"), renderWordCloud(dataValue.wordCloud || []), 7, "sparkles"));
    trends.append(card(l("主题 × 年份热力图", "Topic–year heatmap"), l("颜色越深代表该年论文越多", "Darker cells hold more papers"), heatmapChart(dataValue.heatmap || {}), 5, "chart"));
    trends.append(card(l("引用与发表年份", "Citation landscape"), l("气泡越大代表引用越高", "Bubble size reflects citations"), scatterChart(dataValue.citationScatter || []), 7, "graph"));
    trends.append(card(l("高影响力论文", "Most cited papers"), l("当前筛选范围内引用排行", "Citation leaders in this view"), paperList(dataValue.topPapers || [], { empty: "暂无高引论文" }, numberFormat), 5, "book"));
    const networkStatePrefix = [dataValue.scope, filters.topic_id ?? "all", filters.from_year ?? "all"];
    const connections = analysisGroup("connections", l("合作与发表", "Collaboration & venues"), l("关键词共现、作者网络和期刊会议", "Related terms, co-authors and venues"));
    connections.append(card(l("关键词共现网络", "Keyword co-occurrence"), l("节点大小代表热度，连线代表共同出现", "Node size is frequency · links are co-occurrence"), networkChart(keywordNodes, dataValue.keywordNetwork?.edges || [], {
      title: l("关键词共现网络", "Keyword co-occurrence"),
      displayTitle: l("关键词共现网络", "Keyword co-occurrence"),
      subtitle: l("滚轮缩放，拖动画布平移，拖动节点调整布局", "Scroll to zoom, drag canvas to pan and drag nodes to reposition"),
      typeLabel: l("关键词", "Keyword"),
      describe: (node) => node.count + l(" 篇", " papers"),
      tooltip: (node) => `${node.label} · ${l(`覆盖 ${node.count} 篇 · 热度 ${node.score}`, `${node.count} papers · heat ${node.score}`)}`,
      detailRows: (node, relations) => [
        [l("覆盖论文", "Papers"), `${numberFormat.format(node.count || node.weight || 0)} ${l("篇", "papers")}`],
        [l("研究热度", "Heat"), node.score ?? "—"],
        [l("主要主题", "Primary topic"), node.topic || "—"],
        [l("直接关联", "Direct links"), `${relations.length} ${l("个", "terms")}`],
      ],
      relationLabel: l("相关关键词", "Related terms"),
      relationValue: (weight) => l(`${weight} 次共现`, `${weight} co-occurrences`),
      stateStore: networkControllers,
      stateKey: [...networkStatePrefix, "keywords"].join(":"),
      overlayHost: networkOverlayHost(),
      labels: networkLabels,
      signal,
    }), 6, "graph"));
    connections.append(card(l("作者合作网络", "Collaboration network"), l("只展示当前文献库中的头部作者", "Top contributing authors in your library"), networkChart(authorNodes, dataValue.coauthorNetwork?.edges || [], {
      title: l("作者合作网络", "Collaboration network"),
      displayTitle: l("作者合作网络", "Collaboration network"),
      subtitle: l("滚轮缩放，拖动画布平移，拖动节点调整布局", "Scroll to zoom, drag canvas to pan and drag nodes to reposition"),
      typeLabel: l("作者", "Author"),
      colorFor: (_, index) => PALETTE[index % PALETTE.length],
      describe: (node) => `${node.weight} ${l("篇合作", "papers")}`,
      tooltip: (node) => `${node.label} · ${node.weight} ${l("篇", "papers")} · ${numberFormat.format(node.citations || 0)} ${l("次引用", "citations")}`,
      detailRows: (node, relations) => [
        [l("参与论文", "Papers"), `${node.weight} ${l("篇", "papers")}`],
        [l("累计引用", "Citations"), numberFormat.format(node.citations || 0)],
        [l("合作者", "Collaborators"), `${relations.length} ${l("位", "authors")}`],
      ],
      relationLabel: l("主要合作者", "Top collaborators"),
      relationValue: (weight) => l(`${weight} 篇合作`, `${weight} co-authored`),
      stateStore: networkControllers,
      stateKey: [...networkStatePrefix, "authors"].join(":"),
      overlayHost: networkOverlayHost(),
      labels: networkLabels,
      alwaysLabelCount: 6,
      signal,
    }), 6, "graph"));
    connections.append(card(l("核心作者", "Leading authors"), l("按参与论文数和引用贡献排序", "Ranked by papers and citation contribution"), rankedBarList(dataValue.authors || [], { valueKey: "papers", label: (item) => item.name, display: (item) => item.papers + " 篇 · " + numberFormat.format(item.citations) + " 引", empty: "暂无作者信息" }), 6, "graph"));
    connections.append(card(l("主要期刊与会议", "Venues"), l("文献最集中的发表载体", "Where your papers are published"), rankedBarList(dataValue.venues || [], { valueKey: "count", label: (item) => item.name, display: (item) => item.count + " 篇", color: "#f59e0b", empty: "暂无论文载体信息" }), 6, "file"));
    const provenanceSection = (title, content, tone) => make("section", { className: "dash-provenance-panel is-" + tone }, [
      make("header", { className: "dash-provenance-title" }, [
        make("span", { className: "dash-provenance-mark" }),
        make("strong", { text: title }),
      ]),
      content,
    ]);
    const provenance = make("div", { className: "dash-provenance" }, [
      provenanceSection(
        l("元数据来源", "Metadata source"),
        sourceDonutChart(dataValue.sources || [], l, numberFormat),
        "source",
      ),
      provenanceSection(
        l("主要入库渠道", "Primary acquisition"),
        channelOverview(dataValue.channels || [], l, numberFormat),
        "channel",
      ),
      provenanceSection(
        l("查询主题贡献", "Query contribution"),
        queryContributionBars(dataValue.queryContributions || [], l, numberFormat),
        "query",
      ),
    ]);
    const library = analysisGroup("library", l("入库与质量", "Collection quality"), l("近期新增、数据来源和缺失字段", "Recent papers, sources and missing fields"));
    library.append(extraKpis);
    library.append(card(l("文献库增长", "Library growth"), l("最近 30 天新增入库", "New records acquired · 30 days"), growthChart(dataValue.growth || []), 6, "refresh"));
    library.append(card(l("数据来源与渠道", "Provenance"), l("来源构成、主要渠道与高频查询", "Source mix, acquisition channel and leading queries"), provenance, 6, "empty"));
    library.append(card(l("最近入库论文", "Recently acquired"), l("按加入文献库的时间排序", "Newest additions to your library"), paperList(dataValue.recentPapers || [], { recent: true, empty: "尚未记录入库时间" }, numberFormat), 7, "book"));
    library.append(card(l("数据质量诊断", "Data quality"), l("各字段可见比例与缺项提示", "Field availability across this library"), qualityPanel(dataValue.quality || []), 5, "file"));
    clear(content, ...nodes);
  }

  async function load(force = false) {
    if (loading && !force) return;
    loading = true;
    resetFilters.hidden = filters.topic_id === null && filters.from_year === null;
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
      updatedText.textContent = formatUpdated(result.generatedAt);
      liveText.textContent = l("已更新", "Updated");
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
    titleSubtitle.textContent = "";
    resetFilters.hidden = true;
    updatedText.textContent = l("切换文献范围…", "Switching literature scope…");
    notice.hidden = true;
    disposeNetworkControllers();
    clear(content);
    return active ? load(true) : Promise.resolve();
  }

  refreshBtn.addEventListener("click", () => void load(true), { signal });
  toggle.addEventListener("click", () => {
    autoRefresh = !autoRefresh;
    toggle.classList.toggle("is-on", autoRefresh);
    toggle.setAttribute("aria-pressed", autoRefresh ? "true" : "false");
    toggle.lastElementChild.textContent = autoRefresh ? l("自动刷新 8s", "Auto 8s") : l("自动刷新已关", "Auto off");
    startTimer();
  }, { signal });
  topicFilter.addEventListener("change", () => {
    disposeNetworkControllers();
    filters.topic_id = topicFilter.value === "" ? null : Number(topicFilter.value);
    void load(true);
  }, { signal });
  rangeFilter.addEventListener("change", () => {
    disposeNetworkControllers();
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
