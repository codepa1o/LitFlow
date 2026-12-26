import { createAnalyticsDashboard } from "./dashboard.mjs";

const ICONS = {
  book: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/></svg>',
  search:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  chart:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3v18h18"/><path d="m7 15 4-5 3 3 5-7"/></svg>',
  graph:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="5" cy="6" r="2.2"/><circle cx="18" cy="5" r="2.2"/><circle cx="12" cy="13" r="2.4"/><circle cx="19" cy="19" r="2.2"/><path d="m7 7 3.2 4M15.7 7.2 13.6 11M10.3 14.8 17.5 18.2"/></svg>',
  file:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h6"/></svg>',
  sparkles:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3-1.4 3.6L7 8l3.6 1.4L12 13l1.4-3.6L17 8l-3.6-1.4L12 3Z"/><path d="m5 14 .9 2.1L8 17l-2.1.9L5 20l-.9-2.1L2 17l2.1-.9L5 14ZM19 14l.9 2.1L22 17l-2.1.9L19 20l-.9-2.1L16 17l2.1-.9L19 14Z"/></svg>',
  refresh:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 11a8 8 0 0 0-14.7-3L3 11"/><path d="M3 4v7h7"/><path d="M4 13a8 8 0 0 0 14.7 3L21 13"/><path d="M21 20v-7h-7"/></svg>',
  copy:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  external:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>',
  warning:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.7 2.5 17a2 2 0 0 0 1.7 3h15.6a2 2 0 0 0 1.7-3L13.7 3.7a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/></svg>',
  chevronLeft:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>',
  chevronRight:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg>',
  empty:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7.5 12 3l8 4.5v9L12 21l-8-4.5v-9Z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/></svg>',
};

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
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(child);
  }
  return node;
}

function icon(name, size = 18) {
  const wrapper = make("span", { className: "lit-icon", attrs: { "aria-hidden": "true" } });
  wrapper.style.width = `${size}px`;
  wrapper.style.height = `${size}px`;
  wrapper.innerHTML = ICONS[name] || ICONS.book;
  return wrapper;
}

function svgNode(tag, attrs = {}, text = null) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined) continue;
    node.setAttribute(key, String(value));
  }
  if (text !== null) node.textContent = text;
  return node;
}

function isHttpUrl(value) {
  if (!value) return false;
  try {
    const parsed = new URL(value, window.location.origin);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

function safeText(value, fallback = "") {
  if (value === null || value === undefined) return fallback;
  return String(value);
}

function truncate(value, length) {
  const text = safeText(value);
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function renderInline(parent, value) {
  const text = safeText(value);
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\((?:https?:\/\/)[^)]+\)|\[(?:S\d+|\d+)\])/g;
  let lastIndex = 0;
  let match;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parent.append(document.createTextNode(text.slice(lastIndex, match.index)));
    }
    const token = match[0];
    if (token.startsWith("**") && token.endsWith("**")) {
      parent.append(make("strong", { text: token.slice(2, -2) }));
    } else if (token.startsWith("`") && token.endsWith("`")) {
      parent.append(make("code", { text: token.slice(1, -1) }));
    } else if (token.startsWith("[")) {
      const linkMatch = /^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/.exec(token);
      if (linkMatch) {
        const anchor = make("a", {
          text: linkMatch[1],
          attrs: { href: linkMatch[2], target: "_blank", rel: "noopener noreferrer" },
        });
        parent.append(anchor);
      } else {
        parent.append(make("span", { className: "citation-chip", text: token }));
      }
    } else {
      parent.append(document.createTextNode(token));
    }
    lastIndex = pattern.lastIndex;
  }
  if (lastIndex < text.length) {
    parent.append(document.createTextNode(text.slice(lastIndex)));
  }
}

function renderMarkdown(container, markdown) {
  container.replaceChildren();
  const lines = safeText(markdown).split(/\r?\n/);
  let paragraph = [];
  let list = null;
  let listType = null;
  let codeLines = null;

  const flushParagraph = () => {
    if (!paragraph.length) return;
    const node = make("p");
    renderInline(node, paragraph.join(" "));
    container.append(node);
    paragraph = [];
  };
  const flushList = () => {
    if (list) container.append(list);
    list = null;
    listType = null;
  };
  const flushCode = () => {
    if (codeLines === null) return;
    const pre = make("pre", { className: "markdown-code" });
    const code = make("code", { text: codeLines.join("\n") });
    pre.append(code);
    container.append(pre);
    codeLines = null;
  };

  for (const rawLine of lines) {
    const line = rawLine || "";
    if (line.trim().startsWith("```")) {
      flushParagraph();
      flushList();
      if (codeLines === null) codeLines = [];
      else flushCode();
      continue;
    }
    if (codeLines !== null) {
      codeLines.push(line);
      continue;
    }
    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }
    const heading = /^(#{1,4})\s+(.+)$/.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      const level = Math.min(4, heading[1].length + 1);
      const node = make(`h${level}`);
      renderInline(node, heading[2]);
      container.append(node);
      continue;
    }
    if (/^---+$/.test(line.trim())) {
      flushParagraph();
      flushList();
      container.append(make("hr"));
      continue;
    }
    const unordered = /^\s*[-*]\s+(.+)$/.exec(line);
    if (unordered) {
      flushParagraph();
      if (listType !== "ul") {
        flushList();
        list = make("ul");
        listType = "ul";
      }
      const item = make("li");
      renderInline(item, unordered[1]);
      list.append(item);
      continue;
    }
    const ordered = /^\s*\d+\.\s+(.+)$/.exec(line);
    if (ordered) {
      flushParagraph();
      if (listType !== "ol") {
        flushList();
        list = make("ol");
        listType = "ol";
      }
      const item = make("li");
      renderInline(item, ordered[1]);
      list.append(item);
      continue;
    }
    if (line.trim().startsWith(">")) {
      flushParagraph();
      flushList();
      const quote = make("blockquote");
      renderInline(quote, line.trim().replace(/^>\s?/, ""));
      container.append(quote);
      continue;
    }
    flushList();
    paragraph.push(line.trim());
  }
  flushParagraph();
  flushList();
  flushCode();
}

function hashString(value) {
  let hash = 2166136261;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function refreshButton(label, handler, signal) {
  const button = make("button", {
    className: "lit-button ghost",
    attrs: { type: "button" },
  });
  button.append(icon("refresh", 15), make("span", { text: label }));
  button.addEventListener("click", handler, { signal });
  return button;
}

function emptyState(title, description) {
  return make("div", { className: "empty-state" }, [
    icon("empty", 30),
    make("h3", { text: title }),
    make("p", { text: description }),
  ]);
}

function loadingCards(count = 3) {
  const wrapper = make("div", { className: "skeleton-list" });
  for (let index = 0; index < count; index += 1) {
    wrapper.append(
      make("div", { className: "skeleton-card" }, [
        make("div", { className: "skeleton-line wide" }),
        make("div", { className: "skeleton-line" }),
        make("div", { className: "skeleton-line short" }),
      ]),
    );
  }
  return wrapper;
}

export function mountLiteratureWorkbench(root, context) {
  const zh = String(context.locale || "zh").toLowerCase().startsWith("zh");
  const l = (chinese, english) => (zh ? chinese : english);
  const numberFormat = new Intl.NumberFormat(zh ? "zh-CN" : "en-US");
  const internalController = new AbortController();
  const lifecycle = internalController.signal;
  let disposed = false;
  const active = () => !disposed && !internalController.signal.aborted && !context.signal?.aborted;

  const styleLink = make("link", {
    attrs: {
      rel: "stylesheet",
      crossorigin: "use-credentials",
      href: new URL("../styles.css", import.meta.url).href,
    },
  });

  const shell = make("div", { className: "lit-shell" });
  const offlineBanner = make("div", {
    className: "banner error",
    attrs: { role: "alert", hidden: true },
  });
  const offlineText = make("div", { className: "banner-copy" });
  const offlineRetry = refreshButton(l("重新连接", "Reconnect"), () => void loadOverview(), lifecycle);
  offlineRetry.classList.add("compact");
  offlineBanner.append(icon("warning", 18), offlineText, offlineRetry);

  const tabs = make("nav", {
    className: "lit-tabs",
    attrs: { role: "tablist", "aria-label": l("文献工作台视图", "Literature workbench views") },
  });
  const tabsShell = make("div", { className: "lit-tabs-shell" });
  const tabIndicator = make("span", {
    className: "lit-tab-indicator no-transition",
    attrs: { "aria-hidden": "true" },
  });
  const tabFadeLeft = make("span", {
    className: "lit-tab-fade left",
    attrs: { "aria-hidden": "true" },
  });
  const tabFadeRight = make("span", {
    className: "lit-tab-fade right",
    attrs: { "aria-hidden": "true" },
  });
  const tabPrevButton = make("button", {
    className: "lit-tab-scroll prev",
    attrs: {
      type: "button",
      "aria-label": l("查看左侧更多页签", "Show earlier tabs"),
      disabled: true,
    },
  });
  tabPrevButton.append(icon("chevronLeft", 16));
  const tabNextButton = make("button", {
    className: "lit-tab-scroll next",
    attrs: {
      type: "button",
      "aria-label": l("查看右侧更多页签", "Show later tabs"),
      disabled: true,
    },
  });
  tabNextButton.append(icon("chevronRight", 16));
  tabs.append(tabIndicator);
  tabsShell.append(
    tabs,
    tabFadeLeft,
    tabFadeRight,
    tabPrevButton,
    tabNextButton,
  );
  const healthSummary = make("summary", { className: "lit-health neutral", attrs: { "aria-live": "polite" } });
  healthSummary.append(make("span", { className: "lit-health-dot" }), make("span", { text: l("正在检查服务", "Checking services") }));
  const healthPanel = make("div", { className: "lit-health-panel" });
  const healthDetails = make("details", { className: "lit-health-details" }, [healthSummary, healthPanel]);
  const scopeSwitch = make("div", {
    className: "segmented scope-switch",
    attrs: { role: "group", "aria-label": l("文献数据范围", "Literature data scope") },
  });
  const personalScopeButton = make("button", {
    className: "segment active",
    text: l("我的文献库", "My library"),
    attrs: { type: "button", "aria-pressed": "true" },
  });
  const publicScopeButton = make("button", {
    className: "segment",
    text: l("公共文献池", "Public pool"),
    attrs: { type: "button", "aria-pressed": "false" },
  });
  scopeSwitch.append(personalScopeButton, publicScopeButton);
  const workbenchControls = make("div", { className: "lit-workbench-controls" }, [scopeSwitch, healthDetails]);
  const navigationRow = make("div", { className: "lit-workbench-nav" });
  const scopeNotice = make("div", {
    className: "scope-notice",
    attrs: { role: "status", "aria-live": "polite", hidden: true },
  });
  scopeNotice.append(
    icon("sparkles", 15),
    make("span", {
      text: l(
        "公共文献池为只读共享范围。检索采集和综述草稿仍归属当前用户。",
        "The public pool is a read-only shared scope. Search ingestion and survey drafts remain owned by your account.",
      ),
    }),
  );
  const panels = make("div", { className: "tab-panels" });
  const tabConfig = [
    { id: "overview", icon: "sparkles", zh: "总览", en: "Overview" },
    { id: "search", icon: "search", zh: "文献检索", en: "Search" },
    { id: "citation", icon: "graph", zh: "引文雪球", en: "Citation snowball" },
    { id: "matrix", icon: "file", zh: "证据矩阵", en: "Evidence matrix" },
    { id: "evolution", icon: "chart", zh: "主题演化", en: "Topic evolution" },
    { id: "graph", icon: "graph", zh: "知识图谱", en: "Knowledge graph" },
    { id: "rag", icon: "sparkles", zh: "智能问答", en: "RAG Q&A" },
    { id: "survey", icon: "file", zh: "综述工作台", en: "Survey studio" },
  ];
  const tabButtons = new Map();
  const panelMap = new Map();
  for (const item of tabConfig) {
    const button = make("button", {
      className: "lit-tab",
      attrs: {
        type: "button",
        role: "tab",
        id: `lit-tab-${item.id}`,
        "aria-controls": `lit-panel-${item.id}`,
        "aria-selected": "false",
      },
    });
    button.append(icon(item.icon, 16), make("span", { text: l(item.zh, item.en) }));
    button.addEventListener("click", () => void selectTab(item.id), { signal: lifecycle });
    tabButtons.set(item.id, button);
    tabs.append(button);
    const panel = make("section", {
      className: "lit-panel",
      attrs: {
        id: `lit-panel-${item.id}`,
        role: "tabpanel",
        "aria-labelledby": `lit-tab-${item.id}`,
        hidden: true,
      },
    });
    panelMap.set(item.id, panel);
    panels.append(panel);
  }

  const tabMotionQuery = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : { matches: false };
  let tabIndicatorReady = false;
  let tabLayoutFrame = null;
  let tabMagnifyFrame = null;
  let tabMagnifyPointerX = null;
  let tabScrollFrame = null;
  let tabDrag = null;
  let suppressNextTabClick = false;

  function updateTabIndicator(animate = true) {
    const activeButton = [...tabButtons.values()].find((button) =>
      button.classList.contains("active"),
    );
    if (!activeButton) return;
    const shouldAnimate = animate && tabIndicatorReady;
    tabIndicator.classList.toggle("no-transition", !shouldAnimate);
    tabIndicator.style.width = `${activeButton.offsetWidth}px`;
    tabIndicator.style.height = `${activeButton.offsetHeight}px`;
    tabIndicator.style.transform = `translate3d(${activeButton.offsetLeft}px, ${activeButton.offsetTop}px, 0)`;
    if (!shouldAnimate) {
      window.requestAnimationFrame(() => tabIndicator.classList.remove("no-transition"));
    }
    tabIndicatorReady = true;
  }

  function updateTabOverflowState() {
    const maxScroll = Math.max(0, tabs.scrollWidth - tabs.clientWidth);
    const hasOverflow = maxScroll > 2;
    const canScrollLeft = hasOverflow && tabs.scrollLeft > 2;
    const canScrollRight = hasOverflow && tabs.scrollLeft < maxScroll - 2;
    tabsShell.classList.toggle("has-overflow", hasOverflow);
    tabsShell.classList.toggle("can-scroll-left", canScrollLeft);
    tabsShell.classList.toggle("can-scroll-right", canScrollRight);
    tabPrevButton.disabled = !canScrollLeft;
    tabNextButton.disabled = !canScrollRight;
  }

  function refreshTabLayout(animateIndicator = false) {
    if (!active()) return;
    updateTabIndicator(animateIndicator);
    updateTabOverflowState();
  }

  function scheduleTabLayoutRefresh(animateIndicator = false) {
    if (tabLayoutFrame !== null) window.cancelAnimationFrame(tabLayoutFrame);
    tabLayoutFrame = window.requestAnimationFrame(() => {
      tabLayoutFrame = null;
      refreshTabLayout(animateIndicator);
    });
  }

  function ensureActiveTabVisible(behavior = "smooth") {
    const activeButton = [...tabButtons.values()].find((button) =>
      button.classList.contains("active"),
    );
    if (!activeButton || tabs.scrollWidth <= tabs.clientWidth + 2) return;
    const inset = tabsShell.classList.contains("has-overflow") ? 42 : 10;
    const buttonLeft = activeButton.offsetLeft;
    const buttonRight = buttonLeft + activeButton.offsetWidth;
    const viewLeft = tabs.scrollLeft;
    const viewRight = viewLeft + tabs.clientWidth;
    let target = null;
    if (buttonLeft < viewLeft + inset) {
      target = Math.max(0, buttonLeft - inset);
    } else if (buttonRight > viewRight - inset) {
      target = Math.min(
        tabs.scrollWidth - tabs.clientWidth,
        buttonRight - tabs.clientWidth + inset,
      );
    }
    if (target !== null && Math.abs(target - tabs.scrollLeft) > 1) {
      tabs.scrollTo({
        left: target,
        behavior: tabMotionQuery.matches ? "auto" : behavior,
      });
    }
  }

  function scrollTabsBy(direction) {
    if (tabs.scrollWidth <= tabs.clientWidth + 2) return;
    const distance = Math.max(170, Math.round(tabs.clientWidth * 0.58));
    tabs.scrollBy({
      left: direction * distance,
      behavior: tabMotionQuery.matches ? "auto" : "smooth",
    });
  }

  function resetTabMagnification() {
    tabMagnifyPointerX = null;
    for (const button of tabButtons.values()) {
      button.style.removeProperty("--tab-magnify");
    }
  }

  function applyTabMagnification(clientX) {
    if (tabMotionQuery.matches) {
      resetTabMagnification();
      return;
    }
    const radius = 105;
    for (const button of tabButtons.values()) {
      const rect = button.getBoundingClientRect();
      const center = rect.left + rect.width / 2;
      const proximity = Math.max(0, 1 - Math.abs(clientX - center) / radius);
      const scale = 1 + 0.045 * proximity * proximity;
      button.style.setProperty("--tab-magnify", scale.toFixed(4));
    }
  }

  tabPrevButton.addEventListener(
    "click",
    () => scrollTabsBy(-1),
    { signal: lifecycle },
  );
  tabNextButton.addEventListener(
    "click",
    () => scrollTabsBy(1),
    { signal: lifecycle },
  );
  tabs.addEventListener(
    "scroll",
    () => {
      if (tabScrollFrame !== null) return;
      tabScrollFrame = window.requestAnimationFrame(() => {
        tabScrollFrame = null;
        updateTabOverflowState();
      });
    },
    { passive: true, signal: lifecycle },
  );
  tabs.addEventListener(
    "wheel",
    (event) => {
      if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
      const maxScroll = Math.max(0, tabs.scrollWidth - tabs.clientWidth);
      if (maxScroll <= 2 || event.deltaY === 0) return;
      const canMove = event.deltaY > 0
        ? tabs.scrollLeft < maxScroll - 1
        : tabs.scrollLeft > 1;
      if (!canMove) return;
      event.preventDefault();
      tabs.scrollLeft += event.deltaY;
    },
    { passive: false, signal: lifecycle },
  );
  tabs.addEventListener(
    "pointermove",
    (event) => {
      if (tabDrag && event.pointerId === tabDrag.pointerId) {
        const delta = event.clientX - tabDrag.startX;
        if (!tabDrag.moved && Math.abs(delta) >= 6) {
          tabDrag.moved = true;
          tabs.classList.add("is-dragging");
          tabs.setPointerCapture?.(event.pointerId);
        }
        if (tabDrag.moved) {
          event.preventDefault();
          tabs.scrollLeft = tabDrag.scrollLeft - delta;
        }
        return;
      }
      if (event.pointerType !== "mouse") return;
      tabMagnifyPointerX = event.clientX;
      if (tabMagnifyFrame !== null) return;
      tabMagnifyFrame = window.requestAnimationFrame(() => {
        tabMagnifyFrame = null;
        if (tabMagnifyPointerX !== null) applyTabMagnification(tabMagnifyPointerX);
      });
    },
    { signal: lifecycle },
  );
  tabs.addEventListener(
    "pointerdown",
    (event) => {
      if (
        event.pointerType !== "mouse"
        || event.button !== 0
        || tabs.scrollWidth <= tabs.clientWidth + 2
      ) {
        return;
      }
      tabDrag = {
        pointerId: event.pointerId,
        startX: event.clientX,
        scrollLeft: tabs.scrollLeft,
        moved: false,
      };
    },
    { signal: lifecycle },
  );
  const finishTabDrag = (event) => {
    if (!tabDrag || (event && event.pointerId !== tabDrag.pointerId)) return;
    const moved = tabDrag.moved;
    tabDrag = null;
    tabs.classList.remove("is-dragging");
    if (moved) {
      suppressNextTabClick = true;
      window.setTimeout(() => {
        suppressNextTabClick = false;
      }, 0);
    }
  };
  tabs.addEventListener("pointerup", finishTabDrag, { signal: lifecycle });
  tabs.addEventListener("pointercancel", finishTabDrag, { signal: lifecycle });
  tabs.addEventListener("pointerleave", resetTabMagnification, { signal: lifecycle });
  tabs.addEventListener(
    "click",
    (event) => {
      if (!suppressNextTabClick) return;
      suppressNextTabClick = false;
      event.preventDefault();
      event.stopPropagation();
    },
    { capture: true, signal: lifecycle },
  );
  tabs.addEventListener(
    "keydown",
    (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      const order = tabConfig.map((item) => item.id);
      const current = order.findIndex((id) => tabButtons.get(id).classList.contains("active"));
      const next = event.key === "Home"
        ? 0
        : event.key === "End"
          ? order.length - 1
          : (current + (event.key === "ArrowRight" ? 1 : -1) + order.length) % order.length;
      event.preventDefault();
      void selectTab(order[next]);
      tabButtons.get(order[next]).focus();
    },
    { signal: lifecycle },
  );

  if (typeof ResizeObserver === "function") {
    const tabResizeObserver = new ResizeObserver(() => scheduleTabLayoutRefresh(false));
    tabResizeObserver.observe(tabsShell);
    lifecycle.addEventListener("abort", () => tabResizeObserver.disconnect(), { once: true });
  }
  window.addEventListener("resize", () => scheduleTabLayoutRefresh(false), {
    passive: true,
    signal: lifecycle,
  });
  if (document.fonts?.ready) {
    void document.fonts.ready.then(() => scheduleTabLayoutRefresh(false));
  }

  navigationRow.append(tabsShell, workbenchControls);
  shell.append(offlineBanner, navigationRow, scopeNotice, panels);
  root.append(styleLink, shell);

  let activeScope = "personal";
  const analyticsView = createAnalyticsDashboard({
    icon,
    l,
    locale: context.locale,
    numberFormat,
    scope: activeScope,
    callBackend: (name, payload) => context.callBackend(name, payload),
    signal: lifecycle,
  });
  panelMap.get("overview").append(analyticsView.element);

  let overview = null;
  let evolution = null;
  let evolutionError = "";
  let activeTab = "";
  let searchMode = "keyword";
  let scopeGeneration = 0;
  let searchGeneration = 0;
  let graphData = null;
  let graphLoading = false;
  let graphGeneration = 0;
  let surveyLoading = false;
  let surveyGeneration = 0;
  let currentSurvey = null;
  let historyData = null;
  let historyLoading = false;
  let ragLoading = false;
  let ragGeneration = 0;
  let ragStatusData = null;
  let ragStatusLoading = false;
  let ragStatusRefreshPending = false;
  let ragPollTimer = null;
  let ragTaskTracker = false;
  let ragTaskProgressKey = "";
  let disabledSeries = new Set();
  let researchPapers = [];
  let researchPapersLoaded = false;
  let researchPapersLoading = false;
  let citationCurrent = null;
  let citationList = [];
  let citationPollTimer = null;
  let citationGeneration = 0;
  let citationVisibleCount = 50;
  let matrixCurrent = null;
  let matrixList = [];
  let matrixPollTimer = null;
  let matrixGeneration = 0;

  const offline = (error) => {
    offlineBanner.hidden = false;
    offlineText.replaceChildren(
      make("strong", { text: l("文献服务暂不可用", "Literature service is unavailable") }),
      make("span", {
        text: l(
          "请确认 Docker 中的 litflow-api、litflow-neo4j 与 litflow-postgres 正在运行。",
          "Check that litflow-api, litflow-neo4j and litflow-postgres are running in Docker.",
        ),
      }),
      make("code", { text: truncate(error?.message || String(error || ""), 180) }),
    );
  };
  const clearOffline = () => {
    offlineBanner.hidden = true;
    offlineText.replaceChildren();
  };

  const callScopedBackend = (action, payload = {}) =>
    context.callBackend(action, { ...payload, scope: activeScope });

  function updateScopeControls() {
    const personal = activeScope === "personal";
    personalScopeButton.classList.toggle("active", personal);
    publicScopeButton.classList.toggle("active", !personal);
    personalScopeButton.setAttribute("aria-pressed", personal ? "true" : "false");
    publicScopeButton.setAttribute("aria-pressed", personal ? "false" : "true");
    scopeNotice.hidden = personal;
    shell.classList.toggle("is-public-scope", !personal);
  }

  async function switchScope(nextScope) {
    const normalized = nextScope === "public" ? "public" : "personal";
    if (normalized === activeScope) return;
    const generation = ++scopeGeneration;
    activeScope = normalized;
    updateScopeControls();
    healthDetails.open = false;
    overview = null;
    evolution = null;
    evolutionError = "";
    graphData = null;
    graphQueryInput.value = "";
    graphTopicSelect.value = "";
    graphSubmit.disabled = graphReset.disabled = false;
    graphLegend.replaceChildren();
    graphDetail.replaceChildren();
    graphLoading = false;
    graphGeneration += 1;
    searchGeneration += 1;
    surveyGeneration += 1;
    surveyLoading = false;
    currentSurvey = null;
    surveyResult.hidden = true;
    surveyResult.replaceChildren();
    surveySubmit.disabled = false;
    surveySubmit.lastElementChild.textContent = l("生成综述草稿", "Generate survey draft");
    surveySubmit.firstElementChild.classList.remove("spin");
    clearRagPolling();
    ragGeneration += 1;
    ragLoading = false;
    ragStatusData = null;
    ragStatusRefreshPending = false;
    ragTaskTracker = false;
    ragTaskProgressKey = "";
    ragTaskProgress.hidden = true;
    ragTaskProgress.replaceChildren();
    ragResult.hidden = true;
    ragResult.replaceChildren();
    ragSubmit.disabled = false;
    ragSubmit.lastElementChild.textContent = l("检索并回答", "Answer question");
    ragSubmit.firstElementChild.classList.remove("spin");
    clearResearchPolling();
    researchPapers = [];
    researchPapersLoaded = false;
    citationCurrent = null;
    citationVisibleCount = 50;
    citationList = [];
    matrixCurrent = null;
    matrixList = [];
    resetResearchPickers();
    citationGeneration += 1;
    matrixGeneration += 1;
    renderCitationCurrent();
    renderCitationHistory();
    renderMatrixCurrent();
    renderMatrixHistory();
    searchMeta.textContent = "";
    searchResults.replaceChildren();
    graphCanvas.replaceChildren();
    evolutionContent.replaceChildren();
    setHealthSummary("neutral", l("正在检查服务", "Checking services"));
    const tasks = [loadOverview()];
    if (activeTab === "overview") tasks.push(analyticsView.setScope(normalized));
    else void analyticsView.setScope(normalized);
    if (activeTab === "search" && searchInput.value.trim()) tasks.push(runSearch());
    if (activeTab === "evolution") tasks.push(loadEvolution());
    if (activeTab === "graph") tasks.push(runGraph());
    if (activeTab === "rag") tasks.push(loadRagStatus(true));
    await Promise.allSettled(tasks);
    if (!active() || generation !== scopeGeneration) return;
  }

  personalScopeButton.addEventListener("click", () => void switchScope("personal"), { signal: lifecycle });
  publicScopeButton.addEventListener("click", () => void switchScope("public"), { signal: lifecycle });

  function setHealthSummary(tone, label, detail = "") {
    healthSummary.className = `lit-health ${tone}`;
    healthSummary.replaceChildren(
      make("span", { className: "lit-health-dot" }),
      make("span", { text: label }),
    );
    healthSummary.title = detail;
    healthSummary.setAttribute("aria-label", detail ? `${label}. ${detail}` : label);
  }

  function healthItem(tone, label, value, detail = "") {
    return make(
      "div",
      {
        className: "lit-health-item",
        attrs: detail ? { title: detail } : undefined,
      },
      [
        make("span", { className: `lit-health-dot ${tone}` }),
        make("span", { className: "lit-health-item-label", text: label }),
        make("strong", { text: value }),
      ],
    );
  }

  function renderServiceHealth(data) {
    const graphReady = Boolean(data.graph?.ready);
    const historyReady = Boolean(data.history?.available);
    const llmReady = Boolean(data.llm?.configured);
    const gloveLoaded = Boolean(data.search?.gloveLoaded);
    const issues = [];
    if (!graphReady) issues.push(l("图谱引擎未连接，当前使用本地检索", "Graph engine unavailable; using local search"));
    if (!llmReady) issues.push(l("LLM 未配置，当前使用证据草稿模式", "LLM is not configured; using evidence drafts"));
    if (!historyReady) issues.push(l("PostgreSQL 历史记录未连接", "PostgreSQL history is unavailable"));

    healthPanel.replaceChildren(
      healthItem(graphReady ? "good" : "warn", l("图谱引擎", "Graph engine"), graphReady ? l("已就绪", "Ready") : l("本地检索回退", "Local fallback"), data.graph?.error || ""),
      healthItem(gloveLoaded ? "good" : "info", l("检索索引", "Search index"), gloveLoaded ? l("GloVe 已加载", "GloVe loaded") : l("TF-IDF 混合索引", "TF-IDF hybrid")),
      healthItem(llmReady ? "good" : "warn", l("综述模型", "Survey model"), llmReady ? `${data.llm.model} ${l("已连接", "ready")}` : l("证据草稿模式", "Evidence drafts only")),
      healthItem(historyReady ? "good" : "warn", l("历史记录", "History"), historyReady ? l("PostgreSQL 已启用", "PostgreSQL enabled") : l("未连接", "Unavailable")),
    );
    if (!issues.length) {
      setHealthSummary(
        "good",
        l("服务正常", "Services ready"),
        l(
          `图谱引擎、${llmReady ? data.llm.model : "检索"}与 PostgreSQL 历史记录均已连接`,
          `Graph engine, ${llmReady ? data.llm.model : "search"} and PostgreSQL history are connected`,
        ),
      );
      return;
    }
    setHealthSummary(
      "warn",
      issues.length === 1 ? issues[0] : l(`${issues.length} 项服务需关注`, `${issues.length} services need attention`),
      issues.join(l("；", "; ")),
    );
  }

  function renderOverview() {
    if (!overview) return;
    renderServiceHealth(overview);
    fillTopicSelect();
    renderSurveyStatus();
    if (activeTab === "survey") void loadHistory();
  }

  async function loadOverview() {
    const requestScope = activeScope;
    clearOffline();
    if (!overview) {
      setHealthSummary("neutral", l("正在检查服务", "Checking services"));
    }
    try {
      const data = await callScopedBackend("overview");
      if (!active() || requestScope !== activeScope) return;
      overview = data;
      renderOverview();
    } catch (error) {
      if (!active() || requestScope !== activeScope) return;
      offline(error);
      setHealthSummary(
        "warn",
        l("服务暂不可用", "Service unavailable"),
        truncate(error?.message || String(error || ""), 180),
      );
      healthPanel.replaceChildren();
    }
  }

  async function selectTab(id) {
    activeTab = id;
    if (id !== "rag") clearRagPolling();
    healthDetails.open = false;
    for (const [tabId, button] of tabButtons) {
      const selected = tabId === id;
      button.classList.toggle("active", selected);
      button.setAttribute("aria-selected", selected ? "true" : "false");
      panelMap.get(tabId).hidden = !selected;
    }
    updateTabIndicator(true);
    ensureActiveTabVisible();
    updateTabOverflowState();
    analyticsView.setActive(id === "overview");
    if (id === "overview") await analyticsView.load();
    if (id === "evolution" && !evolution) await loadEvolution();
    if (id === "graph" && !graphData && !graphLoading) await runGraph();
    if (id === "rag") await loadRagStatus(true, true);
    if (id === "survey") await loadHistory();
    if (id === "citation") {
      await Promise.allSettled([loadResearchPapers(), loadCitationHistory()]);
    }
    if (id === "matrix") {
      await Promise.allSettled([loadResearchPapers(), loadMatrixHistory()]);
    }
  }

  // ---------------------------------------------------------------------------
  // Search
  // ---------------------------------------------------------------------------
  const searchPanel = panelMap.get("search");
  const searchHead = make("div", { className: "section-head" }, [
    make("div", {}, [
      make("h3", { text: l("文献检索", "Literature search") }),
      make("p", {
        text: l(
          "按主题、标题、作者或摘要进行关键词匹配，或使用混合语义向量寻找相关论文。",
          "Match topics, titles, authors or abstracts in Neo4j, or use hybrid semantic retrieval for research questions.",
        ),
      }),
    ]),
  ]);
  const searchForm = make("form", { className: "search-form" });
  const modeSwitch = make("div", {
    className: "segmented",
    attrs: { role: "group", "aria-label": l("检索方式", "Search mode") },
  });
  const keywordModeButton = make("button", {
    className: "segment active",
    text: l("关键词图谱", "Keyword graph"),
    attrs: { type: "button", "aria-pressed": "true" },
  });
  const semanticModeButton = make("button", {
    className: "segment",
    text: l("语义向量", "Semantic vector"),
    attrs: { type: "button", "aria-pressed": "false" },
  });
  modeSwitch.append(keywordModeButton, semanticModeButton);
  const searchInput = make("input", {
    className: "lit-input",
    attrs: {
      type: "search",
      maxlength: "500",
      placeholder: l("输入研究主题、方法或论文关键词…", "Enter a topic, method or paper keyword…"),
      "aria-label": l("检索词", "Search query"),
    },
  });
  const searchLimit = make("select", {
    className: "lit-select",
    attrs: { "aria-label": l("结果数量", "Result count") },
  });
  for (const value of [5, 10, 20]) {
    searchLimit.append(make("option", { text: l(`${value} 篇`, `${value} papers`), attrs: { value } }));
  }
  searchLimit.value = "10";
  const searchSubmit = make("button", {
    className: "lit-button primary",
    attrs: { type: "submit" },
  });
  searchSubmit.append(icon("search", 16), make("span", { text: l("检索", "Search") }));
  searchForm.append(modeSwitch, searchInput, searchLimit, searchSubmit);
  const quickQueries = make("div", { className: "quick-row" });
  const quickItems = zh
    ? ["图神经网络 链接预测", "大语言模型", "多模态", "强化学习", "知识图谱"]
    : ["graph neural network", "large language model", "multimodal", "reinforcement learning", "knowledge graph"];
  for (const query of quickItems) {
    const chip = make("button", { className: "query-chip", text: query, attrs: { type: "button" } });
    chip.addEventListener(
      "click",
      () => {
        searchInput.value = query;
        void runSearch();
      },
      { signal: lifecycle },
    );
    quickQueries.append(chip);
  }
  const searchMeta = make("p", { className: "result-meta", attrs: { role: "status", "aria-live": "polite" } });
  const searchResults = make("div", { className: "search-results" });
  searchPanel.append(searchHead, searchForm, quickQueries, searchMeta, searchResults);

  const setSearchMode = (mode) => {
    searchMode = mode;
    const keyword = mode === "keyword";
    keywordModeButton.classList.toggle("active", keyword);
    semanticModeButton.classList.toggle("active", !keyword);
    keywordModeButton.setAttribute("aria-pressed", keyword ? "true" : "false");
    semanticModeButton.setAttribute("aria-pressed", keyword ? "false" : "true");
    searchInput.placeholder = keyword
      ? l("输入主题、标题、作者或关键词…", "Enter a topic, title, author or keyword…")
      : l("用自然语言描述你关心的研究问题…", "Describe your research question in natural language…");
  };
  keywordModeButton.addEventListener("click", () => setSearchMode("keyword"), { signal: lifecycle });
  semanticModeButton.addEventListener("click", () => setSearchMode("semantic"), { signal: lifecycle });
  searchForm.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();
      void runSearch();
    },
    { signal: lifecycle },
  );

  function paperTitleNode(paper, className = "paper-title") {
    if (isHttpUrl(paper.url)) {
      const anchor = make("a", {
        className,
        text: paper.title || l("未命名论文", "Untitled paper"),
        attrs: { href: paper.url, target: "_blank", rel: "noopener noreferrer" },
      });
      anchor.append(icon("external", 12));
      return anchor;
    }
    return make("span", { className, text: paper.title || l("未命名论文", "Untitled paper") });
  }

  function renderKeywordResults(data) {
    const topics = data.topics || [];
    if (!topics.length) {
      searchResults.replaceChildren(
        emptyState(
          l("没有匹配的论文", "No matching papers"),
          l("尝试缩短关键词，或切换到语义向量检索。", "Try a shorter keyword or switch to semantic search."),
        ),
      );
      return;
    }
    searchResults.replaceChildren();
    for (const topic of topics) {
      const group = make("article", { className: "result-card topic-group" });
      const groupHead = make("header", { className: "topic-group-head" });
      const titleWrap = make("div", { className: "topic-title-wrap" });
      titleWrap.append(
        make("span", {
          className: "topic-dot",
          style: { background: topic.topicColor || "#888888" },
        }),
        make("h4", { text: topic.topicName || l(`主题 ${topic.topicId}`, `Topic ${topic.topicId}`) }),
      );
      const badges = make("div", { className: "mini-badges" }, [
        make("span", {
          className: "mini-badge",
          text: l(`共 ${topic.total ?? topic.papers?.length ?? 0} 篇`, `${topic.total ?? topic.papers?.length ?? 0} papers`),
        }),
        make("span", {
          className: "mini-badge",
          text: l(`热度 ${Number(topic.topicHotness || 0).toFixed(1)}`, `Heat ${Number(topic.topicHotness || 0).toFixed(1)}`),
        }),
      ]);
      groupHead.append(titleWrap, badges);
      const list = make("div", { className: "paper-list" });
      for (const paper of topic.papers || []) {
        const row = make("div", { className: "paper-row" });
        const main = make("div", { className: "paper-main" });
        main.append(paperTitleNode(paper));
        const metaParts = [];
        if (paper.year) metaParts.push(String(paper.year));
        if (paper.venue) metaParts.push(truncate(paper.venue, 42));
        if (paper.citations !== undefined && paper.citations !== null) {
          metaParts.push(l(`引用 ${paper.citations}`, `${paper.citations} citations`));
        }
        main.append(make("div", { className: "paper-meta", text: metaParts.join(" · ") }));
        const strength = Math.max(0, Math.min(1, Number(paper.membershipStrength || 0)));
        const meter = make("div", { className: "membership", attrs: { title: l(`主题归属强度 ${(strength * 100).toFixed(0)}%`, `Topic membership ${(strength * 100).toFixed(0)}%`) } }, [
          make("div", { className: "membership-track" }, [
            make("div", { className: "membership-fill", style: { width: `${strength * 100}%`, background: topic.topicColor || "#888888" } }),
          ]),
        ]);
        row.append(main, meter);
        list.append(row);
      }
      group.append(groupHead, list);
      searchResults.append(group);
    }
  }

  function renderSemanticResults(data) {
    const papers = data.papers || [];
    if (!papers.length) {
      searchResults.replaceChildren(
        emptyState(
          l("没有语义上接近的论文", "No semantically close papers"),
          l("尝试使用更具体的英文方法名或研究问题。", "Try a more specific method name or research question."),
        ),
      );
      return;
    }
    searchResults.replaceChildren();
    for (const paper of papers) {
      const card = make("article", { className: "result-card semantic-card" });
      const score = Math.max(0, Math.min(1, Number(paper.similarity || 0)));
      const scoreWrap = make("div", { className: "semantic-score" });
      scoreWrap.append(
        make("strong", { text: `${Math.round(score * 100)}%` }),
        make("span", { text: l("相关度", "match") }),
        make("div", { className: "membership-track" }, [
          make("div", { className: "membership-fill", style: { width: `${score * 100}%`, background: paper.topicColor || "var(--primary)" } }),
        ]),
      );
      const body = make("div", { className: "semantic-body" });
      const topLine = make("div", { className: "semantic-topline" });
      const title = paperTitleNode(paper);
      topLine.append(title);
      if (paper.topicName) {
        topLine.append(make("span", { className: "topic-chip", text: paper.topicName }));
      }
      body.append(topLine);
      const metaParts = [];
      if (paper.year) metaParts.push(String(paper.year));
      if (paper.authors) metaParts.push(truncate(paper.authors, 90));
      if (paper.source) metaParts.push(paper.source);
      if (paper.citations !== undefined && paper.citations !== null) {
        metaParts.push(l(`引用 ${paper.citations}`, `${paper.citations} citations`));
      }
      body.append(make("div", { className: "paper-meta", text: metaParts.join(" · ") }));
      if (paper.abstract) {
        body.append(make("p", { className: "paper-abstract", text: paper.abstract }));
      }
      if (paper.keywords) {
        const keywordRow = make("div", { className: "keyword-row" });
        for (const keyword of String(paper.keywords).split(/[,;，；]/).map((item) => item.trim()).filter(Boolean).slice(0, 6)) {
          keywordRow.append(make("span", { className: "keyword-chip", text: keyword }));
        }
        body.append(keywordRow);
      }
      card.append(scoreWrap, body);
      searchResults.append(card);
    }
  }

  async function runSearch() {
    const query = searchInput.value.trim();
    if (!query) {
      searchMeta.textContent = l("请输入检索词。", "Enter a search query.");
      searchInput.focus();
      return;
    }
    const generation = ++searchGeneration;
    const requestScope = activeScope;
    searchMeta.textContent = l("正在检索文献…", "Searching literature…");
    searchResults.replaceChildren(loadingCards(3));
    searchSubmit.disabled = true;
    try {
      const action = searchMode === "keyword" ? "keyword_search" : "semantic_search";
      const data = await callScopedBackend(action, { query, limit: Number(searchLimit.value) });
      if (!active() || generation !== searchGeneration || requestScope !== activeScope) return;
      const scopeLabel = requestScope === "public" ? l("公共文献池", "Public pool") : l("我的文献库", "My library");
      if (searchMode === "keyword") {
        const topicCount = (data.topics || []).length;
        const paperCount = (data.topics || []).reduce((sum, item) => sum + (item.papers?.length || 0), 0);
        searchMeta.textContent =
          topicCount > 0
            ? l(
                `${scopeLabel} · 匹配 ${topicCount} 个主题，展示 ${paperCount} 篇代表论文 · 来源：${data.source === "neo4j" ? "Neo4j" : "本地回退"}`,
                `${scopeLabel} · ${topicCount} topics, ${paperCount} representative papers · source: ${data.source === "neo4j" ? "Neo4j" : "local fallback"}`,
              )
            : l("没有检索结果。", "No results.");
        renderKeywordResults(data);
      } else {
        searchMeta.textContent = l(
          `${scopeLabel} · 返回 ${(data.papers || []).length} 篇论文 · 引擎：${data.engine || "hybrid"}`,
          `${scopeLabel} · ${(data.papers || []).length} papers returned · engine: ${data.engine || "hybrid"}`,
        );
        renderSemanticResults(data);
      }
    } catch (error) {
      if (!active() || generation !== searchGeneration || requestScope !== activeScope) return;
      searchMeta.textContent = "";
      searchResults.replaceChildren(
        make("div", { className: "banner error", attrs: { role: "alert" } }, [
          icon("warning", 18),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("检索失败", "Search failed") }),
            make("span", { text: truncate(error?.message || String(error), 220) }),
          ]),
        ]),
      );
    } finally {
      if (active()) searchSubmit.disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Topic evolution
  // ---------------------------------------------------------------------------
  const evolutionPanel = panelMap.get("evolution");
  const evolutionHead = make("div", { className: "section-head" }, [
    make("div", {}, [
      make("h3", { text: l("主题强度演化", "Topic evolution") }),
      make("p", {
        text: l(
          "观察 8 个研究主题在年度文献结构中的相对占比变化。点击图例可突出或隐藏单个主题。",
          "Inspect how eight research topics shift in the annual literature mix. Toggle the legend to focus on individual series.",
        ),
      }),
    ]),
  ]);
  const evolutionContent = make("div", { className: "evolution-content" });
  evolutionPanel.append(evolutionHead, evolutionContent);

  async function loadEvolution() {
    const requestScope = activeScope;
    evolutionError = "";
    evolutionContent.replaceChildren(loadingCards(1));
    try {
      const data = await callScopedBackend("topic_evolution");
      if (!active() || requestScope !== activeScope) return;
      evolution = data;
      renderEvolution();
    } catch (error) {
      if (!active() || requestScope !== activeScope) return;
      evolutionError = error?.message || String(error);
      evolution = null;
      renderEvolution();
    }
  }

  function renderEvolution() {
    if (evolutionError) {
      evolutionContent.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 18),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("主题演化数据加载失败", "Could not load topic evolution") }),
            make("span", { text: truncate(evolutionError, 220) }),
          ]),
          refreshButton(l("重试", "Retry"), () => void loadEvolution(), lifecycle),
        ]),
      );
      return;
    }
    const years = evolution?.years || [];
    const series = (evolution?.series || []).filter((item) => Array.isArray(item.values) && item.values.length);
    if (!years.length || !series.length) {
      evolutionContent.replaceChildren(
        emptyState(
          l("暂无主题演化数据", "No topic evolution data"),
          l("请确认 data/evolution/topic_evolution.csv 已生成。", "Check that topic_evolution.csv is available."),
        ),
      );
      return;
    }

    evolutionContent.replaceChildren();
    const chartCard = make("div", { className: "chart-card" });
    const chartTop = make("div", { className: "chart-top" }, [
      make("div", {}, [
        make("h4", { text: l("年度主题结构占比", "Annual topic share") }),
        make("p", { text: l("基于主题模型的年度主题强度", "Topic strength derived from the topic model") }),
      ]),
      make("span", { className: "chart-unit", text: "%" }),
    ]);
    const chartHost = make("div", { className: "chart-host" });
    const legend = make("div", { className: "chart-legend" });
    chartCard.append(chartTop, chartHost, legend);
    const insightRow = make("div", { className: "insight-grid" });
    const tableDetails = make("details", { className: "data-details" });
    tableDetails.append(make("summary", { text: l("查看年度数据表", "View annual data table") }));
    const tableWrap = make("div", { className: "table-wrap" });
    tableDetails.append(tableWrap);
    evolutionContent.append(chartCard, insightRow, tableDetails);

    const drawChart = () => {
      chartHost.replaceChildren();
      legend.replaceChildren();
      const width = 920;
      const height = 380;
      const pad = { left: 56, right: 22, top: 24, bottom: 42 };
      const plotWidth = width - pad.left - pad.right;
      const plotHeight = height - pad.top - pad.bottom;
      const maxValue = Math.max(0.01, ...series.flatMap((item) => item.values.map((value) => Number(value) || 0)));
      const step = maxValue > 0.2 ? 0.05 : 0.025;
      const yMax = Math.ceil((maxValue * 1.1) / step) * step;
      const xFor = (index) => (years.length === 1 ? pad.left + plotWidth / 2 : pad.left + (index / (years.length - 1)) * plotWidth);
      const yFor = (value) => pad.top + plotHeight - (Math.max(0, Math.min(yMax, value)) / yMax) * plotHeight;

      const svg = svgNode("svg", {
        viewBox: `0 0 ${width} ${height}`,
        class: "evolution-svg",
        role: "img",
        "aria-label": l("年度主题结构占比折线图", "Annual topic share line chart"),
        preserveAspectRatio: "xMidYMid meet",
      });
      for (let tick = 0; tick <= 5; tick += 1) {
        const value = (yMax * tick) / 5;
        const y = yFor(value);
        svg.append(
          svgNode("line", { x1: pad.left, x2: width - pad.right, y1: y, y2: y, class: "chart-grid" }),
          svgNode(
            "text",
            { x: pad.left - 10, y: y + 4, "text-anchor": "end", class: "chart-axis-label" },
            `${Math.round(value * 100)}%`,
          ),
        );
      }
      years.forEach((year, index) => {
        const x = xFor(index);
        svg.append(
          svgNode("line", { x1: x, x2: x, y1: pad.top, y2: height - pad.bottom, class: "chart-grid vertical" }),
          svgNode(
            "text",
            { x, y: height - 16, "text-anchor": "middle", class: "chart-axis-label" },
            String(year),
          ),
        );
      });
      for (const item of series) {
        if (disabledSeries.has(item.topicId)) continue;
        const points = item.values.map((value, index) => [xFor(index), yFor(Number(value) || 0)]);
        if (!points.length) continue;
        const path = points.map(([x, y], index) => `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`).join(" ");
        svg.append(
          svgNode("path", {
            d: path,
            fill: "none",
            stroke: item.color,
            "stroke-width": 2.4,
            "stroke-linejoin": "round",
            "stroke-linecap": "round",
            class: "chart-line",
          }),
        );
        points.forEach(([x, y], index) => {
          const circle = svgNode("circle", {
            cx: x,
            cy: y,
            r: 3.5,
            fill: item.color,
            stroke: "var(--card, #fff)",
            "stroke-width": 1.5,
            class: "chart-point",
          });
          circle.append(
            svgNode(
              "title",
              {},
              `${item.name} · ${years[index]} · ${((Number(item.values[index]) || 0) * 100).toFixed(1)}%`,
            ),
          );
          svg.append(circle);
        });
      }
      chartHost.append(svg);

      for (const item of series) {
        const button = make("button", {
          className: `legend-item${disabledSeries.has(item.topicId) ? " disabled" : ""}`,
          attrs: { type: "button", "aria-pressed": disabledSeries.has(item.topicId) ? "false" : "true" },
        });
        button.append(
          make("span", { className: "legend-dot", style: { background: item.color } }),
          make("span", { text: item.name }),
        );
        button.addEventListener(
          "click",
          () => {
            if (disabledSeries.has(item.topicId)) disabledSeries.delete(item.topicId);
            else if (disabledSeries.size < series.length - 1) disabledSeries.add(item.topicId);
            drawChart();
          },
          { signal: lifecycle },
        );
        legend.append(button);
      }
    };
    drawChart();

    const changes = series.map((item) => {
      const first = Number(item.values[0]) || 0;
      const last = Number(item.values[item.values.length - 1]) || 0;
      return { name: item.name, color: item.color, delta: last - first, last, first };
    });
    changes.sort((a, b) => b.delta - a.delta);
    const strongest = [...changes].sort((a, b) => b.last - a.last)[0];
    const rise = changes[0];
    const fall = changes[changes.length - 1];
    const insightCards = [
      {
        label: l("上升最快", "Fastest rising"),
        value: rise?.name || "—",
        detail: rise ? `${rise.delta >= 0 ? "+" : ""}${(rise.delta * 100).toFixed(1)}%` : "",
        color: rise?.color,
      },
      {
        label: l("回落最明显", "Sharpest decline"),
        value: fall?.name || "—",
        detail: fall ? `${(fall.delta * 100).toFixed(1)}%` : "",
        color: fall?.color,
      },
      {
        label: l("最新年度占比最高", "Largest latest share"),
        value: strongest?.name || "—",
        detail: strongest ? `${(strongest.last * 100).toFixed(1)}%` : "",
        color: strongest?.color,
      },
    ];
    for (const card of insightCards) {
      insightRow.append(
        make("article", { className: "insight-card" }, [
          make("span", { className: "insight-label", text: card.label }),
          make("div", { className: "insight-value-row" }, [
            make("span", { className: "legend-dot", style: { background: card.color || "#888" } }),
            make("strong", { text: card.value }),
          ]),
          make("span", { className: "insight-detail", text: card.detail }),
        ]),
      );
    }

    const table = make("table", { className: "data-table" });
    const thead = make("thead");
    const headRow = make("tr", {}, [make("th", { text: l("年份", "Year") })]);
    for (const item of series) headRow.append(make("th", { text: item.name }));
    thead.append(headRow);
    const tbody = make("tbody");
    years.forEach((year, rowIndex) => {
      const row = make("tr", {}, [make("td", { text: String(year) })]);
      for (const item of series) {
        row.append(make("td", { text: `${((Number(item.values[rowIndex]) || 0) * 100).toFixed(1)}%` }));
      }
      tbody.append(row);
    });
    table.append(thead, tbody);
    tableWrap.append(table);
  }

  // ---------------------------------------------------------------------------
  // Knowledge graph
  // ---------------------------------------------------------------------------
  const graphPanel = panelMap.get("graph");
  const graphHead = make("div", { className: "section-head" }, [
    make("div", {}, [
      make("h3", { text: l("知识图谱探索", "Knowledge graph explorer") }),
      make("p", {
        text: l(
          "选择主题或输入关键词，点击节点查看关联论文和作者。",
          "Inspect representative papers, authors and topic relationships. Select a node for details.",
        ),
      }),
    ]),
  ]);
  const graphForm = make("form", { className: "graph-form" });
  const graphTopicSelect = make("select", {
    className: "lit-select",
    attrs: { "aria-label": l("选择主题", "Select topic") },
  });
  graphTopicSelect.append(make("option", { text: l("全部主题", "All topics"), attrs: { value: "" } }));
  const graphQueryInput = make("input", {
    className: "lit-input",
    attrs: {
      type: "search",
      maxlength: "300",
      placeholder: l("输入主题或论文关键词…", "Enter a topic or paper keyword…"),
      "aria-label": l("图谱筛选", "Graph filter"),
    },
  });
  const graphSubmit = make("button", { className: "lit-button primary", attrs: { type: "submit" } });
  graphSubmit.append(icon("graph", 16), make("span", { text: l("探索图谱", "Explore") }));
  const graphReset = make("button", { className: "lit-button", text: l("重置", "Reset"), attrs: { type: "button" } });
  graphReset.addEventListener("click", () => {
    graphTopicSelect.value = "";
    graphQueryInput.value = "";
    void runGraph();
  }, { signal: lifecycle });
  graphForm.append(graphTopicSelect, graphQueryInput, graphSubmit, graphReset);
  const graphBody = make("div", { className: "graph-layout" });
  const graphCard = make("div", { className: "graph-card" });
  const graphLegend = make("div", { className: "graph-legend" });
  const graphCanvas = make("div", { className: "graph-canvas" });
  graphCard.append(graphLegend, graphCanvas);
  const graphDetail = make("aside", { className: "graph-detail" });
  graphBody.append(graphCard, graphDetail);
  graphPanel.append(graphHead, graphForm, graphBody);

  function fillTopicSelect() {
    const current = graphTopicSelect.value;
    graphTopicSelect.replaceChildren(make("option", { text: l("全部主题", "All topics"), attrs: { value: "" } }));
    for (const topic of overview?.topics || []) {
      graphTopicSelect.append(
        make("option", {
          text: `${topic.name} (${topic.paperCount})`,
          attrs: { value: String(topic.id) },
        }),
      );
    }
    if (current && [...graphTopicSelect.options].some((option) => option.value === current)) {
      graphTopicSelect.value = current;
    }
  }
  graphForm.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();
      void runGraph();
    },
    { signal: lifecycle },
  );

  const graphTypes = {
    topic: { color: "#6366f1", label: l("主题", "Topic") },
    paper: { color: "#0d9488", label: l("论文", "Paper") },
    author: { color: "#d97706", label: l("作者", "Author") },
  };
  let compactGraph = true;

  function graphLink(node, relation) {
    const button = make("button", { className: "graph-link", attrs: { type: "button" } }, [
      make("span", { className: "legend-dot", style: { background: graphTypes[node.type]?.color } }),
      make("span", { text: node.label || node.id }),
      make("small", { text: relation }),
    ]);
    button.addEventListener("click", () => {
      // 关联列表覆盖本次查询的所有节点，选择未显示的节点时自动切到完整视图。
      if (![...graphCanvas.querySelectorAll(".graph-node")].some((el) => el.dataset.id === node.id)) {
        compactGraph = false;
        renderGraph();
      }
      selectGraphNode(node.id);
      graphDetail.querySelector("h4")?.focus({ preventScroll: true });
    });
    return button;
  }

  function renderGraphPlaceholder() {
    const topics = graphData.nodes.filter((node) => node.type === "topic");
    graphDetail.replaceChildren(
      make("h4", { text: l("从主题开始", "Start with a topic") }),
      make("p", { className: "graph-hint", text: l("选择下方主题或图中节点，查看直接关联。篇数为主题下的论文总量。", "Choose a topic or node to see its connections. Counts include all papers in each topic.") }),
      ...topics.map((node) => graphLink(node, node.meta?.paperCount == null ? "" : numberFormat.format(node.meta.paperCount) + l(" 篇", " papers"))),
    );
  }

  function layoutGraph(nodes, edges, width = 860, height = 520) {
    const positions = new Map();
    const topics = nodes.filter((node) => node.type === "topic");
    const others = nodes.filter((node) => node.type !== "topic");
    topics.forEach((node, index) => {
      const angle = (topics.length === 2 ? 0 : -Math.PI / 2) + (index * Math.PI * 2) / topics.length;
      positions.set(node.id, {
        x: width / 2 + Math.cos(angle) * width * 0.32,
        y: height / 2 + Math.sin(angle) * height * 0.31,
        vx: 0,
        vy: 0,
        fixed: true,
      });
    });
    others.forEach((node, index) => {
      const incident = edges.filter((edge) => edge.source === node.id || edge.target === node.id);
      const neighbours = incident
        .map((edge) => positions.get(edge.source === node.id ? edge.target : edge.source))
        .filter(Boolean);
      let base = { x: width / 2, y: height / 2 };
      if (neighbours.length) {
        base = {
          x: neighbours.reduce((sum, point) => sum + point.x, 0) / neighbours.length,
          y: neighbours.reduce((sum, point) => sum + point.y, 0) / neighbours.length,
        };
      }
      const hash = hashString(node.id);
      const angle = ((hash % 360) / 180) * Math.PI + index * 0.7;
      const radius = 34 + (hash % 64);
      positions.set(node.id, {
        x: base.x + Math.cos(angle) * radius,
        y: base.y + Math.sin(angle) * radius,
        vx: 0,
        vy: 0,
        fixed: false,
      });
    });
    const nodeList = nodes.map((node) => positions.get(node.id));
    const charge = (node) => (node.type === "topic" ? 1250 : node.type === "paper" ? 360 : 180);
    for (let iteration = 0; iteration < 95; iteration += 1) {
      for (let index = 0; index < nodes.length; index += 1) {
        const a = positions.get(nodes[index].id);
        for (let otherIndex = index + 1; otherIndex < nodes.length; otherIndex += 1) {
          const b = positions.get(nodes[otherIndex].id);
          let dx = b.x - a.x;
          let dy = b.y - a.y;
          let distanceSquared = dx * dx + dy * dy;
          if (distanceSquared < 1) {
            dx = (hashString(nodes[index].id + nodes[otherIndex].id) % 9) - 4;
            dy = 2.5;
            distanceSquared = dx * dx + dy * dy || 1;
          }
          const distance = Math.sqrt(distanceSquared);
          const force = (charge(nodes[index]) + charge(nodes[otherIndex]) * 0.5) / Math.max(distanceSquared, 650);
          const fx = (dx / distance) * force;
          const fy = (dy / distance) * force;
          if (!a.fixed) {
            a.vx -= fx;
            a.vy -= fy;
          }
          if (!b.fixed) {
            b.vx += fx;
            b.vy += fy;
          }
        }
      }
      for (const edge of edges) {
        const a = positions.get(edge.source);
        const b = positions.get(edge.target);
        if (!a || !b) continue;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const distance = Math.max(1, Math.hypot(dx, dy));
        const desired = edge.type === "topic-paper" ? 88 : edge.type === "paper-author" ? 44 : 155;
        const force = (distance - desired) * (edge.type === "paper-author" ? 0.012 : 0.016);
        const fx = (dx / distance) * force;
        const fy = (dy / distance) * force;
        if (!a.fixed) {
          a.vx += fx;
          a.vy += fy;
        }
        if (!b.fixed) {
          b.vx -= fx;
          b.vy -= fy;
        }
      }
      for (let index = 0; index < nodes.length; index += 1) {
        const point = positions.get(nodes[index].id);
        if (point.fixed) continue;
        point.vx += (width / 2 - point.x) * 0.0022;
        point.vy += (height / 2 - point.y) * 0.0022;
        point.vx *= 0.78;
        point.vy *= 0.78;
        const speed = Math.hypot(point.vx, point.vy);
        if (speed > 14) {
          point.vx = (point.vx / speed) * 14;
          point.vy = (point.vy / speed) * 14;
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
    const marginX = 100;
    const marginY = 46;
    const scaleX = (width - marginX * 2) / Math.max(1, maxX - minX);
    const scaleY = (height - marginY * 2) / Math.max(1, maxY - minY);
    const scale = Math.min(scaleX, scaleY, 1.35);
    for (const point of positions.values()) {
      point.x = marginX + (point.x - minX) * scale + (width - marginX * 2 - (maxX - minX) * scale) / 2;
      point.y = marginY + (point.y - minY) * scale + (height - marginY * 2 - (maxY - minY) * scale) / 2;
    }
    return positions;
  }

  function selectGraphNode(nodeId) {
    const node = graphData?.nodes.find((item) => item.id === nodeId);
    if (!node) return;
    const connected = new Set([nodeId]);
    for (const edge of graphData.edges || []) {
      if (edge.source === nodeId) connected.add(edge.target);
      if (edge.target === nodeId) connected.add(edge.source);
    }
    const svg = graphCanvas.querySelector("svg");
    if (svg) {
      svg.querySelectorAll(".graph-node").forEach((element) => {
        const id = element.getAttribute("data-id");
        element.setAttribute("aria-pressed", String(id === nodeId));
        element.classList.toggle("selected", id === nodeId);
        element.classList.toggle("dim", !connected.has(id));
        element.classList.toggle("highlight", connected.has(id) && id !== nodeId);
      });
      svg.querySelectorAll(".graph-edge").forEach((element) => {
        const highlight = element.getAttribute("data-source") === nodeId || element.getAttribute("data-target") === nodeId;
        element.classList.toggle("highlight", highlight);
        element.classList.toggle("dim", !highlight);
      });
    }
    renderGraphDetail(node);
  }

  function renderGraphDetail(node) {
    graphDetail.replaceChildren();
    const type = graphTypes[node.type];
    const back = make("button", { className: "graph-back", text: l("← 返回主题列表", "← Back to topics"), attrs: { type: "button" } });
    back.addEventListener("click", () => {
      renderGraph();
      graphDetail.querySelector("button")?.focus({ preventScroll: true });
    });
    const badge = make("div", { className: "detail-type" }, [
      make("span", { className: "legend-dot", style: { background: type?.color } }),
      make("span", { text: type?.label || node.type }),
    ]);
    graphDetail.append(back, badge, make("h4", { text: node.label || node.id, attrs: { tabindex: "-1" } }));
    const meta = node.meta || {};
    const list = make("dl", { className: "detail-list" });
    const addRow = (label, value) => {
      if (value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length)) return;
      list.append(
        make("div", { className: "detail-row" }, [
          make("dt", { text: label }),
          make("dd", { text: Array.isArray(value) ? value.join(" · ") : String(value) }),
        ]),
      );
    };
    if (node.type === "topic") {
      addRow(l("论文数量", "Papers"), meta.paperCount);
      addRow(l("主题热度", "Heat"), meta.hotness);
      addRow(l("主题影响", "Influence"), meta.influence);
      addRow(l("关键词", "Keywords"), meta.keywords);
    } else if (node.type === "paper") {
      addRow(l("主题", "Topic"), meta.topicName);
      addRow(l("年份", "Year"), meta.year);
      addRow(l("引用", "Citations"), meta.citations);
      addRow(l("期刊/会议", "Venue"), meta.venue);
    } else {
      addRow(l("入选论文", "Selected papers"), meta.papers);
      addRow(l("累计引用", "Citations"), meta.citations);
    }
    graphDetail.append(list);
    if (node.type === "paper" && isHttpUrl(meta.url)) {
      const link = make("a", {
        className: "lit-button primary full",
        attrs: { href: meta.url, target: "_blank", rel: "noopener noreferrer" },
      });
      link.append(icon("external", 15), make("span", { text: l("打开论文来源", "Open paper source") }));
      graphDetail.append(link);
    }
    const links = make("div", { className: "graph-links" });
    for (const edge of graphData.edges || []) {
      if (edge.source !== node.id && edge.target !== node.id) continue;
      const other = graphData.nodes.find((item) => item.id === (edge.source === node.id ? edge.target : edge.source));
      if (!other) continue;
      const relation = edge.type === "topic-topic"
        ? l("相似度 ", "Similarity ") + Number(edge.weight).toFixed(2)
        : graphTypes[other.type]?.label || edge.label;
      links.append(graphLink(other, relation));
    }
    graphDetail.append(make("strong", { text: l("本次图谱中的关联", "Connections in this result") + " · " + links.childElementCount }), links);
  }

  // 保留服务端的代表论文排序，精简视图只画每个主题的前两篇，完整数据仍供详情导航使用。
  function compactResult(nodes, edges) {
    const ids = new Set(nodes.filter((node) => node.type === "topic").map((node) => node.id));
    if (!ids.size) return { nodes, edges };
    const counts = new Map();
    for (const edge of edges) {
      if (edge.type !== "topic-paper") continue;
      const count = counts.get(edge.source) || 0;
      if (count >= 2) continue;
      counts.set(edge.source, count + 1);
      ids.add(edge.target);
    }
    return {
      nodes: nodes.filter((node) => ids.has(node.id)),
      edges: edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target)),
    };
  }

  function renderGraph() {
    graphCanvas.replaceChildren();
    graphLegend.replaceChildren();
    graphDetail.replaceChildren();
    const allNodes = graphData?.nodes || [];
    const allEdges = graphData?.edges || [];
    if (!allNodes.length) {
      graphCanvas.append(emptyState(l("没有匹配的图谱节点", "No matching graph nodes"), l("尝试换一个关键词或选择其他主题。", "Try another keyword or topic.")));
      return;
    }
    const reduced = compactResult(allNodes, allEdges);
    const { nodes, edges } = compactGraph ? reduced : { nodes: allNodes, edges: allEdges };
    const width = 860;
    const height = 520;
    const positions = layoutGraph(nodes, edges, width, height);
    const svg = svgNode("svg", {
      viewBox: `0 0 ${width} ${height}`,
      class: "graph-svg",
      role: "group",
      "aria-label": l("主题、论文和作者关系图", "Topic, paper and author relation graph"),
    });
    const edgeLayer = svgNode("g", { class: "graph-edges" });
    for (const edge of edges) {
      const source = positions.get(edge.source);
      const target = positions.get(edge.target);
      if (!source || !target) continue;
      const line = svgNode("line", {
        x1: source.x,
        y1: source.y,
        x2: target.x,
        y2: target.y,
        class: `graph-edge edge-${edge.type || "default"}`,
        "data-source": edge.source,
        "data-target": edge.target,
      });
      line.append(svgNode("title", {}, edge.label || ""));
      edgeLayer.append(line);
    }
    svg.append(edgeLayer);
    const nodeLayer = svgNode("g", { class: "graph-nodes" });
    const typeOrder = { author: 0, paper: 1, topic: 2 };
    const ordered = [...nodes].sort((a, b) => (typeOrder[a.type] ?? 0) - (typeOrder[b.type] ?? 0));
    for (const node of ordered) {
      const point = positions.get(node.id);
      if (!point) continue;
      const radius = node.type === "topic" ? 13 : node.type === "paper" ? 7.5 : 5;
      const group = svgNode("g", {
        class: `graph-node node-${node.type}`,
        "data-id": node.id,
        transform: `translate(${point.x.toFixed(2)} ${point.y.toFixed(2)})`,
        tabindex: "0",
        role: "button",
        "aria-label": `${graphTypes[node.type]?.label || node.type}: ${node.label}`,
        "aria-pressed": "false",
      });
      group.append(
        svgNode("circle", {
          r: radius,
          fill: graphTypes[node.type]?.color || "#94a3b8",
          stroke: "var(--card, #ffffff)",
          "stroke-width": node.type === "topic" ? 2.5 : 1.8,
        }),
      );
      const labelText = node.type === "topic" ? node.label : node.shortLabel || node.label;
      const label = svgNode(
        "text",
        {
          x: node.type === "topic" ? 0 : (point.x > width / 2 ? -1 : 1) * (radius + 5),
          y: node.type === "topic" ? radius + 17 : 3.5,
          "text-anchor": node.type === "topic" ? "middle" : point.x > width / 2 ? "end" : "start",
          class: `graph-label label-${node.type}`,
        },
        truncate(labelText, node.type === "topic" ? 16 : 30),
      );
      group.append(label);
      const title = svgNode("title", {}, node.label || node.id);
      group.append(title);
      group.addEventListener("click", () => selectGraphNode(node.id));
      group.addEventListener(
        "keydown",
        (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            selectGraphNode(node.id);
          }
        },
      );
      nodeLayer.append(group);
    }
    svg.append(nodeLayer);
    graphCanvas.append(svg);
    for (const [key, type] of Object.entries(graphTypes)) {
      const count = nodes.filter((node) => node.type === key).length;
      if (count) graphLegend.append(make("span", { className: "legend-inline" }, [
        make("span", { className: "legend-dot", style: { background: type.color } }),
        make("span", { text: type.label + " " + count }),
      ]));
    }
    if (reduced.nodes.length < allNodes.length) {
      const toggle = make("button", {
        className: "graph-toggle",
        text: compactGraph ? l("展开全部节点", "Show all nodes") : l("精简视图", "Simplify"),
        attrs: { type: "button", "aria-expanded": String(!compactGraph) },
      });
      toggle.addEventListener("click", () => {
        compactGraph = !compactGraph;
        renderGraph();
        graphLegend.querySelector("button")?.focus({ preventScroll: true });
      });
      graphLegend.append(toggle);
    }
    const hint = compactGraph && reduced.nodes.length < allNodes.length
      ? l("每个主题最多显示 2 篇代表论文。展开可查看本次查询的全部节点。", "Up to two papers per topic. Expand for all returned nodes.")
      : l("仅显示本次查询的代表性节点。", "Showing representative nodes for this query.");
    graphCanvas.append(make("p", { className: "graph-hint", text: hint + (edges.some((edge) => edge.type === "topic-topic") ? l(" 虚线表示主题演化相似度。", " Dashed lines indicate topic trend similarity.") : "") }));
    renderGraphPlaceholder();
  }

  async function runGraph() {
    if (graphLoading) return;
    const generation = ++graphGeneration;
    const requestScope = activeScope;
    graphLoading = true;
    graphSubmit.disabled = graphReset.disabled = true;
    graphLegend.replaceChildren();
    graphDetail.replaceChildren();
    graphData = null;
    compactGraph = true;
    graphCanvas.replaceChildren(loadingCards(1));
    const topicRaw = graphTopicSelect.value;
    const payload = {
      query: graphQueryInput.value.trim(),
      topic_id: topicRaw === "" ? null : Number(topicRaw),
      limit: 36,
    };
    try {
      const data = await callScopedBackend("graph_explore", payload);
      if (!active() || generation !== graphGeneration || requestScope !== activeScope) return;
      graphData = data;
      renderGraph();
    } catch (error) {
      if (!active() || generation !== graphGeneration || requestScope !== activeScope) return;
      graphCanvas.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 18),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("图谱加载失败", "Could not load graph") }),
            make("span", { text: truncate(error?.message || String(error), 220) }),
          ]),
          refreshButton(l("重试", "Retry"), () => void runGraph(), lifecycle),
        ]),
      );
    } finally {
      if (active() && generation === graphGeneration) {
        graphLoading = false;
        graphSubmit.disabled = graphReset.disabled = false;
      }
    }
  }

  // ---------------------------------------------------------------------------
  // RAG Q&A
  // ---------------------------------------------------------------------------
  const ragPanel = panelMap.get("rag");
  const ragHead = make("div", { className: "section-head" }, [
    make("div", {}, [
      make("h3", { text: l("智能问答（全文证据）", "Evidence-grounded RAG Q&A") }),
      make("p", {
        text: l(
          "从当前文献库的全文与摘要切片中检索证据，再调用大模型回答；每个结论都附带论文、页码、章节和原文片段。",
          "Retrieve passage evidence from full texts and abstracts in the current library, then answer with traceable paper, page, section and quote citations.",
        ),
      }),
    ]),
  ]);
  const ragStatusRow = make("div", { className: "rag-status" });
  const ragTaskProgress = make("div", {
    className: "banner rag-task-progress",
    attrs: { role: "status", "aria-live": "polite", hidden: true },
  });
  const ragFormCard = make("div", { className: "surface-card" });
  const ragForm = make("form", { className: "rag-form" });
  const ragQueryField = make("label", { className: "field span-2" }, [
    make("span", { text: l("研究问题", "Research question") }),
    make("textarea", {
      className: "lit-textarea",
      attrs: {
        name: "query",
        rows: "4",
        maxlength: "1000",
        required: true,
        placeholder: l(
          "例如：这些论文在方法、数据集和局限性上有哪些主要差异？",
          "e.g. What are the main differences in methods, datasets and limitations?",
        ),
      },
    }),
  ]);
  const ragLimitField = make("label", { className: "field" }, [
    make("span", { text: l("证据片段数", "Evidence passages") }),
    make("select", { className: "lit-select", attrs: { name: "limit" } }, [
      make("option", { text: "4", attrs: { value: "4" } }),
      make("option", { text: "6", attrs: { value: "6" } }),
      make("option", { text: "8", attrs: { value: "8" } }),
      make("option", { text: "12", attrs: { value: "12" } }),
    ]),
  ]);
  ragLimitField.querySelector("select").value = "6";
  const ragRerankInput = make("input", {
    attrs: { type: "checkbox", name: "rerank" },
  });
  ragRerankInput.checked = true;
  const ragRerankField = make("label", { className: "rag-checkbox" }, [
    ragRerankInput,
    make("span", { text: l("启用 reranker 重排", "Use reranker") }),
  ]);
  const ragActions = make("div", { className: "form-actions span-2" });
  const ragSubmit = make("button", {
    className: "lit-button primary",
    attrs: { type: "submit" },
  });
  ragSubmit.append(icon("sparkles", 16), make("span", { text: l("检索并回答", "Answer question") }));
  const ragIndexButton = make("button", {
    className: "lit-button",
    attrs: { type: "button" },
  });
  ragIndexButton.append(icon("refresh", 15), make("span", { text: l("索引当前文献库", "Index this library") }));
  const ragUploadButton = make("button", {
    className: "lit-button",
    attrs: { type: "button" },
  });
  ragUploadButton.append(icon("file", 15), make("span", { text: l("上传 PDF 并索引", "Upload PDF") }));
  const ragFileInput = make("input", {
    attrs: { type: "file", accept: ".pdf,.txt,.md", hidden: true },
  });
  ragActions.append(ragSubmit, ragIndexButton, ragUploadButton, ragFileInput);
  ragForm.append(ragStatusRow, ragTaskProgress, ragQueryField, ragLimitField, ragRerankField, ragActions);
  ragFormCard.append(ragForm);
  const ragResult = make("div", {
    className: "rag-result survey-result",
    attrs: { hidden: true },
  });
  ragPanel.append(ragHead, ragFormCard, ragResult);

  function renderRagStatus(data) {
    ragStatusData = data;
    ragStatusRow.replaceChildren();
    const ready = Boolean(data.enabled && data.available);
    const counts = data.summary?.counts || {};
    const jobs = data.jobs?.counts || {};
    const progress = data.jobs?.progress || {};
    const total = Number(data.accessiblePapers ?? data.summary?.totalPapers ?? 0);
    const taskTotal = Number(progress.total || 0);
    const taskCompleted = Number(progress.completed || 0);
    const taskSucceeded = Number(progress.succeeded || 0);
    const taskFailed = Number(progress.failed || 0);
    const taskRunning = Number(progress.running || 0);
    const taskQueued = Number(progress.queued || 0);
    const taskRetryWait = Number(progress.retryWait || 0);
    const taskNotStarted = Number(progress.notStarted || 0);
    const taskActive = Number(progress.active || 0);
    ragStatusRow.append(
      make("span", {
        className: `status-chip ${ready ? "good" : "muted"}`,
        text: ready
          ? l("全文 RAG 已就绪", "Full-text RAG ready")
          : data.enabled
            ? l("RAG 存储暂不可用", "RAG storage unavailable")
            : l("RAG 尚未启用", "RAG disabled"),
      }),
      make("span", {
        className: "mini-badge",
        text: l(`已索引 ${counts.indexed || 0}/${total}`, `Indexed ${counts.indexed || 0}/${total}`),
      }),
    );
    if (taskTotal > 0) {
      ragStatusRow.append(
        make("span", {
          className: "mini-badge",
          text: l(`已完成 ${taskCompleted}/${taskTotal}`, `Completed ${taskCompleted}/${taskTotal}`),
        }),
      );
      if (taskSucceeded > 0) {
        ragStatusRow.append(make("span", { className: "mini-badge", text: l(`成功 ${taskSucceeded}`, `Succeeded ${taskSucceeded}`) }));
      }
      if (taskFailed > 0) {
        ragStatusRow.append(make("span", { className: "pill warn", text: l(`失败 ${taskFailed}`, `Failed ${taskFailed}`) }));
      }
      if (taskRunning > 0) {
        ragStatusRow.append(make("span", { className: "mini-badge", text: l(`处理中 ${taskRunning}`, `Running ${taskRunning}`) }));
      }
      if (taskQueued > 0) {
        ragStatusRow.append(make("span", { className: "mini-badge", text: l(`排队 ${taskQueued}`, `Queued ${taskQueued}`) }));
      }
      if (taskRetryWait > 0) {
        ragStatusRow.append(make("span", { className: "pill warn", text: l(`等待重试 ${taskRetryWait}`, `Retrying ${taskRetryWait}`) }));
      }
      if (taskNotStarted > 0) {
        ragStatusRow.append(make("span", { className: "mini-badge", text: l(`未开始 ${taskNotStarted}`, `Not started ${taskNotStarted}`) }));
      }
    } else {
      const pendingCount = Number(counts.pending || 0) + Number(counts.downloading || 0) + Number(counts.parsing || 0) + Number(counts.indexing || 0);
      if (pendingCount > 0) {
        ragStatusRow.append(make("span", { className: "mini-badge", text: l(`处理中 ${pendingCount}`, `Processing ${pendingCount}`) }));
      }
      const activeJobs = Number(jobs.running || 0) + Number(jobs.queued || 0) + Number(jobs.retry_wait || 0);
      if (activeJobs > 0) {
        ragStatusRow.append(make("span", { className: "mini-badge", text: l(`任务队列 ${activeJobs}`, `Queued jobs ${activeJobs}`) }));
      }
    }
    if (Number(counts.notIndexed || 0) > 0) {
      ragStatusRow.append(make("span", { className: "mini-badge", text: l(`未索引 ${counts.notIndexed}`, `Not indexed ${counts.notIndexed}`) }));
    }
    if (taskTotal === 0 && Number(counts.failed || 0) > 0) {
      ragStatusRow.append(make("span", { className: "pill warn", text: l(`失败 ${counts.failed}`, `Failed ${counts.failed}`) }));
    }
    const engineLabel = [
      data.parser || "docling",
      data.embeddingModel || "",
      data.rerankEnabled ? "rerank" : "no-rerank",
    ].filter(Boolean).join(" · ");
    ragStatusRow.append(make("span", { className: "mini-badge", text: engineLabel }));
    if (!ready && data.reason) {
      ragStatusRow.append(make("span", { className: "history-meta", text: truncate(data.reason, 180) }));
    }
    if (ready && taskActive > 0) {
      ragStatusRow.append(make("span", { className: "mini-badge", text: l("每 2 秒自动同步", "Auto-refreshing every 2s") }));
    }
    renderRagTaskProgress(progress);
    scheduleRagPolling(progress);
  }

  function clearRagPolling() {
    if (ragPollTimer !== null) {
      window.clearTimeout(ragPollTimer);
      ragPollTimer = null;
    }
  }

  function scheduleRagPolling(progress, delay = 2000) {
    clearRagPolling();
    if (!active() || activeTab !== "rag" || Number(progress?.active || 0) <= 0) return;
    ragPollTimer = window.setTimeout(() => {
      ragPollTimer = null;
      if (active() && activeTab === "rag") void loadRagStatus(true, true);
    }, delay);
  }

  function renderRagTaskProgress(progress) {
    const total = Number(progress?.total || 0);
    const completed = Number(progress?.completed || 0);
    const succeeded = Number(progress?.succeeded || 0);
    const failed = Number(progress?.failed || 0);
    const running = Number(progress?.running || 0);
    const queued = Number(progress?.queued || 0);
    const retryWait = Number(progress?.retryWait || 0);
    const activeCount = Number(progress?.active || 0);
    const notStarted = Number(progress?.notStarted || 0);
    const shouldShow = total > 0 && (ragTaskTracker || activeCount > 0);
    if (!shouldShow) {
      if (ragTaskProgressKey) {
        ragTaskProgressKey = "";
        ragTaskProgress.hidden = true;
        ragTaskProgress.replaceChildren();
      }
      return;
    }
    const key = [total, completed, succeeded, failed, running, queued, retryWait, activeCount, notStarted, ragTaskTracker].join(":");
    if (key === ragTaskProgressKey) return;
    ragTaskProgressKey = key;
    const done = activeCount === 0;
    const percent = total > 0 ? Math.max(0, Math.min(100, Math.round((completed / total) * 100))) : 0;
    const parts = [l(`成功 ${succeeded}`, `Succeeded ${succeeded}`)];
    if (failed > 0) parts.push(l(`失败 ${failed}`, `Failed ${failed}`));
    if (running > 0) parts.push(l(`处理中 ${running}`, `Running ${running}`));
    if (queued > 0) parts.push(l(`排队 ${queued}`, `Queued ${queued}`));
    if (retryWait > 0) parts.push(l(`等待重试 ${retryWait}`, `Retry wait ${retryWait}`));
    if (notStarted > 0) parts.push(l(`未开始 ${notStarted}`, `Not started ${notStarted}`));
    const fill = make("span");
    fill.style.width = `${percent}%`;
    const copy = make("div", { className: "banner-copy" }, [
      make("strong", {
        text: done
          ? l(`索引任务已完成 ${completed}/${total}`, `Indexing completed ${completed}/${total}`)
          : l(`索引任务进行中：已完成 ${completed}/${total}`, `Indexing in progress: ${completed}/${total} completed`),
      }),
      make("span", { text: parts.join(" · ") }),
      make("div", { className: "rag-progress-track" }, [fill]),
    ]);
    const progressIcon = icon(done ? "sparkles" : "refresh", 17);
    if (!done) progressIcon.classList.add("spin");
    ragTaskProgress.className = `banner rag-task-progress${failed > 0 ? " warn" : ""}`;
    ragTaskProgress.hidden = false;
    ragTaskProgress.replaceChildren(progressIcon, copy);
    if (done) ragTaskTracker = false;
  }

  async function loadRagStatus(force = false, silent = false) {
    if (ragStatusLoading) {
      if (force) ragStatusRefreshPending = true;
      return;
    }
    if (ragStatusData && !force) {
      renderRagStatus(ragStatusData);
      return;
    }
    const requestScope = activeScope;
    ragStatusLoading = true;
    clearRagPolling();
    if (!silent) {
      ragStatusRow.replaceChildren(
        make("span", { className: "status-chip muted", text: l("正在读取索引状态…", "Loading index status…") }),
      );
    }
    try {
      const data = await callScopedBackend("rag_status");
      if (!active() || requestScope !== activeScope) return;
      renderRagStatus(data);
    } catch (error) {
      if (!active() || requestScope !== activeScope) return;
      if (!silent) {
        ragStatusRow.replaceChildren(
          make("span", { className: "pill warn", text: truncate(error?.message || String(error), 180) }),
        );
      } else {
        scheduleRagPolling(ragStatusData?.jobs?.progress, 5000);
      }
    } finally {
      ragStatusLoading = false;
      if (ragStatusRefreshPending && active()) {
        ragStatusRefreshPending = false;
        void loadRagStatus(true, true);
      }
    }
  }

  lifecycle.addEventListener("abort", clearRagPolling, { once: true });

  function showRagMessage(message, tone = "") {
    ragResult.hidden = false;
    ragResult.replaceChildren(
      make("div", { className: `banner ${tone}`.trim() }, [
        icon(tone === "error" ? "warning" : "sparkles", 17),
        make("div", { className: "banner-copy" }, [make("span", { text: message })]),
      ]),
    );
  }

  ragIndexButton.addEventListener(
    "click",
    async () => {
      ragIndexButton.disabled = true;
      ragIndexButton.lastElementChild.textContent = l("正在入队…", "Queueing…");
      try {
        const data = await callScopedBackend("rag_index", { reindex: false });
        const queued = Number(data.queued || 0);
        const existing = Number(data.existing || 0);
        if (queued > 0 || existing > 0) {
          ragTaskTracker = true;
          ragTaskProgress.hidden = false;
        } else {
          showRagMessage(l("当前范围没有可索引的论文。", "No indexable papers in the current scope."));
        }
        await loadRagStatus(true, true);
      } catch (error) {
        showRagMessage(truncate(error?.message || String(error), 260), "error");
      } finally {
        if (active()) {
          ragIndexButton.disabled = false;
          ragIndexButton.lastElementChild.textContent = l("索引当前文献库", "Index this library");
        }
      }
    },
    { signal: lifecycle },
  );

  ragUploadButton.addEventListener("click", () => ragFileInput.click(), { signal: lifecycle });
  ragFileInput.addEventListener(
    "change",
    async () => {
      const file = ragFileInput.files?.[0];
      ragFileInput.value = "";
      if (!file) return;
      ragUploadButton.disabled = true;
      ragUploadButton.lastElementChild.textContent = l("正在上传…", "Uploading…");
      showRagMessage(l("正在上传并创建索引任务…", "Uploading and queueing indexing…"));
      try {
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ""));
          reader.onerror = () => reject(reader.error || new Error("File read failed"));
          reader.readAsDataURL(file);
        });
        const contentBase64 = dataUrl.includes(",") ? dataUrl.slice(dataUrl.indexOf(",") + 1) : dataUrl;
        const title = file.name.replace(/\.[^.]+$/, "").trim() || file.name;
        const data = await callScopedBackend("rag_upload", {
          title,
          filename: file.name,
          content_base64: contentBase64,
        });
        showRagMessage(
          l(
            `已上传《${title}》并创建索引任务（${data.paperId}）。`,
            `Uploaded “${title}” and queued indexing (${data.paperId}).`,
          ),
        );
        ragTaskTracker = true;
        await loadRagStatus(true, true);
      } catch (error) {
        showRagMessage(truncate(error?.message || String(error), 260), "error");
      } finally {
        if (active()) {
          ragUploadButton.disabled = false;
          ragUploadButton.lastElementChild.textContent = l("上传 PDF 并索引", "Upload PDF");
        }
      }
    },
    { signal: lifecycle },
  );

  function renderRagResult(data) {
    ragResult.hidden = false;
    ragResult.replaceChildren();
    const header = make("div", { className: "result-head" });
    const titleWrap = make("div", {}, [
      make("span", { className: "eyebrow", text: l("全文证据问答", "Evidence-grounded answer") }),
      make("h3", { text: data.query || l("研究问题", "Research question") }),
    ]);
    const badges = make("div", { className: "mini-badges" }, [
      make("span", {
        className: `pill ${data.degraded ? "warn" : "good"}`,
        text: data.degraded ? l("降级结果", "Degraded") : l("证据增强", "Grounded"),
      }),
      data.engine ? make("span", { className: "mini-badge", text: data.engine }) : null,
      data.model ? make("span", { className: "mini-badge", text: data.model }) : null,
      make("span", {
        className: "mini-badge",
        text: (data.evidence || []).length ? l(`${(data.evidence || []).length} 条证据`, `${(data.evidence || []).length} passages`) : l("无证据", "No evidence"),
      }),
    ]);
    header.append(titleWrap, badges);
    ragResult.append(header);
    if (data.degraded) {
      const reasons = data.degradedReasons || (data.degradedReason ? [data.degradedReason] : []);
      ragResult.append(
        make("div", { className: "banner warn" }, [
          icon("warning", 17),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("检索或生成已降级", "Retrieval or generation degraded") }),
            make("span", { text: truncate(reasons.join("；") || l("模型或向量服务暂不可用", "Model or vector service unavailable"), 260) }),
          ]),
        ]),
      );
    }
    const answerCard = make("article", { className: "markdown-card" });
    const answerBody = make("div", { className: "markdown-body" });
    renderMarkdown(answerBody, data.answer || l("没有生成回答。", "No answer was generated."));
    answerCard.append(answerBody);
    ragResult.append(answerCard);
    const evidence = data.evidence || [];
    if (evidence.length) {
      const evidenceSection = make("section", { className: "evidence-section" });
      evidenceSection.append(
        make("div", { className: "evidence-head" }, [
          make("h4", { text: l("可追溯证据", "Traceable evidence") }),
          make("span", { className: "mini-badge", text: l(`${evidence.length} 条`, `${evidence.length} passages`) }),
        ]),
      );
      const grid = make("div", { className: "evidence-grid rag-evidence-grid" });
      const cited = new Set(data.citedRefIds || []);
      for (const item of evidence) {
        const card = make("article", { className: "evidence-card rag-evidence-card" });
        const pageLabel = item.pageStart
          ? `p.${item.pageStart}${item.pageEnd && item.pageEnd !== item.pageStart ? `-${item.pageEnd}` : ""}`
          : l("摘要/无页码", "Abstract/no page");
        const sectionLabel = [item.section, item.subsection].filter(Boolean).join(" · ");
        const top = make("div", { className: "evidence-top" }, [
          make("span", { className: "ref-badge", text: item.refId || "E" }),
          make("span", { className: "evidence-year", text: pageLabel }),
        ]);
        if (cited.has(item.refId)) {
          top.append(make("span", { className: "pill good", text: l("已引用", "Cited") }));
        }
        card.append(top);
        const target = isHttpUrl(item.pdfUrl) ? item.pdfUrl : isHttpUrl(item.url) ? item.url : "";
        const title = target
          ? make("a", {
              className: "evidence-title",
              text: item.title || l("未命名论文", "Untitled paper"),
              attrs: { href: target, target: "_blank", rel: "noopener noreferrer" },
            })
          : make("span", { className: "evidence-title", text: item.title || l("未命名论文", "Untitled paper") });
        card.append(title);
        const metaParts = [];
        if (item.year) metaParts.push(String(item.year));
        if (item.authors) metaParts.push(truncate(item.authors, 70));
        if (item.venue) metaParts.push(truncate(item.venue, 40));
        if (metaParts.length) card.append(make("div", { className: "paper-meta", text: metaParts.join(" · ") }));
        if (sectionLabel) card.append(make("div", { className: "rag-section-label", text: sectionLabel }));
        card.append(make("p", { className: "rag-quote", text: item.quote || "" }));
        const footerParts = [];
        if (item.score !== null && item.score !== undefined) footerParts.push(l(`相关度 ${Math.round(Number(item.score) * 100)}%`, `score ${Math.round(Number(item.score) * 100)}%`));
        if (item.sourceType) footerParts.push(item.sourceType === "abstract_fallback" ? l("摘要回退", "abstract fallback") : item.sourceType);
        if (item.chunkId) footerParts.push(String(item.chunkId).slice(0, 18));
        if (footerParts.length) card.append(make("div", { className: "paper-meta rag-evidence-footer", text: footerParts.join(" · ") }));
        grid.append(card);
      }
      evidenceSection.append(grid);
      ragResult.append(evidenceSection);
    }
  }

  async function runRag() {
    if (ragLoading) return;
    const formData = new FormData(ragForm);
    const query = String(formData.get("query") || "").trim();
    if (!query) {
      ragForm.querySelector('[name="query"]').focus();
      return;
    }
    const generation = ++ragGeneration;
    const requestScope = activeScope;
    ragLoading = true;
    ragSubmit.disabled = true;
    ragSubmit.lastElementChild.textContent = l("正在检索证据…", "Retrieving evidence…");
    ragSubmit.firstElementChild.classList.add("spin");
    ragResult.hidden = false;
    ragResult.replaceChildren(
      make("div", { className: "survey-loading", attrs: { role: "status" } }, [
        make("span", { className: "loading-dot" }),
        make("div", {}, [
          make("strong", { text: l("正在检索全文证据并生成回答", "Retrieving evidence and drafting the answer") }),
          make("p", { text: l("向量召回、rerank 与大模型调用可能需要十几秒。", "Vector retrieval, reranking and the LLM call may take a few seconds.") }),
        ]),
      ]),
    );
    try {
      const data = await callScopedBackend("rag_answer", {
        query,
        limit: Number(formData.get("limit") || 6),
        rerank: Boolean(formData.get("rerank")),
        answer: true,
      });
      if (!active() || generation !== ragGeneration || requestScope !== activeScope) return;
      renderRagResult(data);
    } catch (error) {
      if (!active() || generation !== ragGeneration || requestScope !== activeScope) return;
      showRagMessage(truncate(error?.message || String(error), 280), "error");
    } finally {
      if (active() && generation === ragGeneration) {
        ragLoading = false;
        ragSubmit.disabled = false;
        ragSubmit.lastElementChild.textContent = l("检索并回答", "Answer question");
        ragSubmit.firstElementChild.classList.remove("spin");
      }
    }
  }

  ragForm.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();
      void runRag();
    },
    { signal: lifecycle },
  );

  // ---------------------------------------------------------------------------
  // Survey studio
  // ---------------------------------------------------------------------------
  const surveyPanel = panelMap.get("survey");
  const surveyHead = make("div", { className: "section-head" }, [
    make("div", {}, [
      make("h3", { text: l("综述工作台", "Survey studio") }),
      make("p", {
        text: l(
          "检索代表论文作为证据，再调用大模型生成结构化综述。未配置 LLM 时会返回可复制的证据草稿。",
          "Retrieve representative papers as evidence, then call the LLM to draft a structured survey. Without an LLM key, an evidence draft is returned.",
        ),
      }),
    ]),
  ]);
  const surveyLayout = make("div", { className: "survey-layout" });
  const surveyFormCard = make("div", { className: "surface-card" });
  const surveyForm = make("form", { className: "survey-form" });
  const surveyStatus = make("div", { className: "survey-status" });
  const topicField = make("label", { className: "field" }, [
    make("span", { text: l("研究主题", "Research topic") }),
    make("input", {
      className: "lit-input",
      attrs: {
        name: "topic",
        type: "text",
        maxlength: "300",
        required: true,
        placeholder: l("例如：图神经网络在推荐系统中的应用", "e.g. Graph neural networks for recommendation"),
      },
    }),
  ]);
  const styleField = make("label", { className: "field" }, [
    make("span", { text: l("综述风格", "Survey style") }),
    make("select", { className: "lit-select", attrs: { name: "style" } }, [
      make("option", { text: l("综合综述", "Comprehensive"), attrs: { value: "comprehensive" } }),
      make("option", { text: l("研究进展", "Research progress"), attrs: { value: "progress" } }),
      make("option", { text: l("方法对比", "Method comparison"), attrs: { value: "comparison" } }),
      make("option", { text: l("未来趋势", "Future trends"), attrs: { value: "trends" } }),
    ]),
  ]);
  const countField = make("label", { className: "field" }, [
    make("span", { text: l("证据篇数", "Evidence papers") }),
    make("select", { className: "lit-select", attrs: { name: "k" } }, [
      make("option", { text: "5", attrs: { value: "5" } }),
      make("option", { text: "8", attrs: { value: "8" } }),
      make("option", { text: "12", attrs: { value: "12" } }),
      make("option", { text: "15", attrs: { value: "15" } }),
    ]),
  ]);
  countField.querySelector("select").value = "8";
  const surveyFulltextInput = make("input", {
    attrs: { type: "checkbox", name: "fulltext" },
  });
  surveyFulltextInput.checked = true;
  const surveyFulltextField = make("label", { className: "rag-checkbox span-2" }, [
    surveyFulltextInput,
    make("span", {
      text: l(
        "优先使用全文 RAG 证据（无全文时自动回退到摘要）",
        "Prefer full-text RAG evidence (falls back to abstracts automatically)",
      ),
    }),
  ]);
  const focusField = make("label", { className: "field span-2" }, [
    make("span", { text: l("重点关注（可选）", "Focus (optional)") }),
    make("textarea", {
      className: "lit-textarea",
      attrs: {
        name: "focus",
        rows: "3",
        maxlength: "1000",
        placeholder: l("例如：重点比较 2023 年后的方法、数据集与局限性", "e.g. Compare recent methods, datasets and limitations"),
      },
    }),
  ]);
  const formActions = make("div", { className: "form-actions span-2" });
  const surveySubmit = make("button", {
    className: "lit-button primary",
    attrs: { type: "submit" },
  });
  surveySubmit.append(icon("sparkles", 16), make("span", { text: l("生成综述草稿", "Generate survey draft") }));
  formActions.append(surveySubmit);
  surveyForm.append(topicField, styleField, countField, surveyFulltextField, focusField, formActions);
  surveyFormCard.append(surveyForm);
  const historyCard = make("aside", { className: "surface-card history-card" });
  const historyHead = make("div", { className: "history-head" }, [
    make("div", {}, [
      make("h4", { text: l("综述记录", "Survey history") }),
      make("p", { text: l("保存在 PostgreSQL 中", "Stored in PostgreSQL") }),
    ]),
  ]);
  const historyRefresh = refreshButton(l("刷新", "Refresh"), () => void loadHistory(true), lifecycle);
  historyRefresh.classList.add("compact");
  historyHead.append(historyRefresh);
  const historyList = make("div", { className: "history-list" });
  historyCard.append(historyHead, historyList);
  surveyLayout.append(surveyFormCard, historyCard);
  const surveyResult = make("div", { className: "survey-result", attrs: { hidden: true } });
  surveyPanel.append(surveyHead, surveyLayout, surveyResult);

  function renderSurveyStatus() {
    surveyStatus.replaceChildren();
    if (!overview) return;
    const llmReady = Boolean(overview.llm?.configured);
    surveyStatus.append(
      make("span", {
        className: `status-chip ${llmReady ? "good" : "muted"}`,
        text: llmReady
          ? l(`模型：${overview.llm.model}`, `Model: ${overview.llm.model}`)
          : l("未配置 LLM，生成证据草稿", "No LLM configured; evidence drafts only"),
      }),
      make("span", {
        className: `status-chip ${activeScope === "public" ? "info" : ""}`.trim(),
        text: activeScope === "public"
          ? l("证据范围：公共文献池", "Evidence: public pool")
          : l("证据范围：我的文献库", "Evidence: my library"),
      }),
    );
  }
  surveyForm.prepend(surveyStatus);
  surveyForm.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();
      void runSurvey();
    },
    { signal: lifecycle },
  );

  async function runSurvey() {
    if (surveyLoading) return;
    const generation = ++surveyGeneration;
    const requestScope = activeScope;
    const formData = new FormData(surveyForm);
    const topic = String(formData.get("topic") || "").trim();
    if (!topic) {
      surveyForm.querySelector('[name="topic"]').focus();
      return;
    }
    surveyLoading = true;
    surveySubmit.disabled = true;
    surveySubmit.lastElementChild.textContent = l("正在生成…", "Generating…");
    surveySubmit.firstElementChild.classList.add("spin");
    surveyResult.hidden = false;
    surveyResult.replaceChildren(
      make("div", { className: "survey-loading", attrs: { role: "status" } }, [
        make("span", { className: "loading-dot" }),
        make("div", {}, [
          make("strong", { text: l("正在检索证据并生成综述", "Retrieving evidence and drafting the survey") }),
          make("p", {
            text: l(
              "大模型调用可能需要十几秒，请保持页面打开。",
              "The LLM call may take a few seconds; keep this page open.",
            ),
          }),
        ]),
      ]),
    );
    try {
      const data = await callScopedBackend("generate_survey", {
        topic,
        k: Number(formData.get("k") || 8),
        style: String(formData.get("style") || "comprehensive"),
        focus: String(formData.get("focus") || ""),
        fulltext: Boolean(formData.get("fulltext")),
      });
      if (!active() || generation !== surveyGeneration || requestScope !== activeScope) return;
      currentSurvey = data;
      renderSurveyResult(data);
      void loadHistory(true);
    } catch (error) {
      if (!active() || generation !== surveyGeneration || requestScope !== activeScope) return;
      surveyResult.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 18),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("综述生成失败", "Survey generation failed") }),
            make("span", { text: truncate(error?.message || String(error), 240) }),
          ]),
        ]),
      );
    } finally {
      if (active() && generation === surveyGeneration) {
        surveyLoading = false;
        surveySubmit.disabled = false;
        surveySubmit.lastElementChild.textContent = l("生成综述草稿", "Generate survey draft");
        surveySubmit.firstElementChild.classList.remove("spin");
      }
    }
  }

  function renderSurveyResult(data) {
    surveyResult.hidden = false;
    surveyResult.replaceChildren();
    const header = make("div", { className: "result-head" });
    const titleWrap = make("div", {}, [
      make("span", { className: "eyebrow", text: l("综述草稿", "Survey draft") }),
      make("h3", { text: data.topic || l("未命名主题", "Untitled topic") }),
    ]);
    const badges = make("div", { className: "mini-badges" }, [
      make("span", {
        className: `pill ${data.dryRun ? "warn" : "good"}`,
        text: data.dryRun ? l("证据草稿", "Evidence draft") : l("LLM 生成", "LLM generated"),
      }),
      data.model ? make("span", { className: "mini-badge", text: data.model }) : null,
      make("span", {
        className: "mini-badge",
        text: data.scope === "public"
          ? l("公共池证据", "Public pool evidence")
          : l("个人库证据", "Personal library evidence"),
      }),
      data.ragAugmented
        ? make("span", { className: "mini-badge", text: l("全文证据", "Full-text evidence") })
        : data.rag?.requested && data.rag?.used === false
          ? make("span", { className: "mini-badge", text: l("摘要回退", "Abstract fallback") })
          : null,
      data.saved ? make("span", { className: "mini-badge", text: l("已保存", "Saved") }) : null,
    ]);
    header.append(titleWrap, badges);
    surveyResult.append(header);
    if (data.error) {
      surveyResult.append(
        make("div", { className: "banner warn" }, [
          icon("warning", 17),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("已降级为证据草稿", "Fell back to an evidence draft") }),
            make("span", { text: truncate(data.error, 240) }),
          ]),
        ]),
      );
    }
    const actionRow = make("div", { className: "result-actions" });
    const copyMarkdown = make("button", { className: "lit-button", attrs: { type: "button" } });
    copyMarkdown.append(icon("copy", 15), make("span", { text: l("复制 Markdown", "Copy Markdown") }));
    copyMarkdown.addEventListener(
      "click",
      async () => {
        try {
          await navigator.clipboard.writeText(data.draftMarkdown || "");
          copyMarkdown.lastElementChild.textContent = l("已复制", "Copied");
          window.setTimeout(() => {
            if (active()) copyMarkdown.lastElementChild.textContent = l("复制 Markdown", "Copy Markdown");
          }, 1600);
        } catch {
          copyMarkdown.lastElementChild.textContent = l("复制失败", "Copy failed");
        }
      },
      { signal: lifecycle },
    );
    actionRow.append(copyMarkdown);
    surveyResult.append(actionRow);

    const documentCard = make("article", { className: "markdown-card" });
    const markdownBody = make("div", { className: "markdown-body" });
    renderMarkdown(markdownBody, data.draftMarkdown || "");
    documentCard.append(markdownBody);
    surveyResult.append(documentCard);

    const papers = data.papers || [];
    if (papers.length) {
      const evidenceSection = make("section", { className: "evidence-section" });
      evidenceSection.append(
        make("div", { className: "evidence-head" }, [
          make("h4", { text: l("代表文献证据", "Representative paper evidence") }),
          make("span", { className: "mini-badge", text: l(`${papers.length} 篇`, `${papers.length} papers`) }),
        ]),
      );
      const grid = make("div", { className: "evidence-grid" });
      for (const row of papers) {
        const card = make("article", { className: "evidence-card" });
        const top = make("div", { className: "evidence-top" }, [
          make("span", { className: "ref-badge", text: row.refId || "S" }),
          make("span", { className: "evidence-year", text: row.year || "—" }),
        ]);
        const title = isHttpUrl(row.url)
          ? make("a", {
              className: "evidence-title",
              text: row.title || l("未命名论文", "Untitled paper"),
              attrs: { href: row.url, target: "_blank", rel: "noopener noreferrer" },
            })
          : make("span", { className: "evidence-title", text: row.title || l("未命名论文", "Untitled paper") });
        card.append(top, title);
        const metaParts = [];
        if (row.authors) metaParts.push(truncate(row.authors, 58));
        if (row.venue) metaParts.push(row.venue);
        if (metaParts.length) card.append(make("div", { className: "paper-meta", text: metaParts.join(" · ") }));
        if (row.abstractSnippet) {
          card.append(make("p", { className: "evidence-abstract", text: truncate(row.abstractSnippet, 240) }));
        }
        grid.append(card);
      }
      evidenceSection.append(grid);
      surveyResult.append(evidenceSection);
    }
    const fulltextEvidence = data.fulltextEvidence || [];
    if (fulltextEvidence.length) {
      const fulltextSection = make("section", { className: "evidence-section" });
      fulltextSection.append(
        make("div", { className: "evidence-head" }, [
          make("h4", { text: l("全文证据片段", "Full-text evidence passages") }),
          make("span", { className: "mini-badge", text: l(`${fulltextEvidence.length} 条`, `${fulltextEvidence.length} passages`) }),
        ]),
      );
      const fulltextGrid = make("div", { className: "evidence-grid rag-evidence-grid" });
      for (const item of fulltextEvidence) {
        const card = make("article", { className: "evidence-card rag-evidence-card" });
        const pageLabel = item.pageStart
          ? `p.${item.pageStart}${item.pageEnd && item.pageEnd !== item.pageStart ? `-${item.pageEnd}` : ""}`
          : l("摘要/无页码", "Abstract/no page");
        card.append(
          make("div", { className: "evidence-top" }, [
            make("span", { className: "ref-badge", text: item.refId || "S" }),
            make("span", { className: "evidence-year", text: pageLabel }),
          ]),
          make("span", { className: "evidence-title", text: item.title || l("未命名论文", "Untitled paper") }),
        );
        const sectionLabel = [item.section, item.subsection].filter(Boolean).join(" · ");
        if (sectionLabel) card.append(make("div", { className: "rag-section-label", text: sectionLabel }));
        card.append(make("p", { className: "rag-quote", text: item.quote || "" }));
        fulltextGrid.append(card);
      }
      fulltextSection.append(fulltextGrid);
      surveyResult.append(fulltextSection);
    }
    if (data.promptForCopy) {
      const promptDetails = make("details", { className: "data-details" });
      promptDetails.append(make("summary", { text: l("查看可复用提示词", "View reusable prompt") }));
      promptDetails.append(make("pre", { className: "prompt-preview", text: data.promptForCopy }));
      surveyResult.append(promptDetails);
    }
  }

  async function loadHistory(force = false) {
    if (historyLoading) return;
    if (historyData && !force) {
      renderHistory();
      return;
    }
    historyLoading = true;
    historyList.replaceChildren(loadingCards(2));
    try {
      const data = await context.callBackend("list_surveys", { limit: 12 });
      if (!active()) return;
      historyData = data;
    } catch (error) {
      if (!active()) return;
      historyData = { available: false, items: [], reason: error?.message || String(error) };
    } finally {
      if (active()) {
        historyLoading = false;
        renderHistory();
      }
    }
  }

  function renderHistory() {
    historyList.replaceChildren();
    if (!historyData) return;
    if (!historyData.available) {
      historyList.append(
        make("p", {
          className: "history-empty",
          text: l(
            "PostgreSQL 历史记录暂不可用，综述仍可正常生成。",
            "PostgreSQL history is unavailable; survey generation still works.",
          ),
        }),
      );
      return;
    }
    const items = historyData.items || [];
    if (!items.length) {
      historyList.append(
        make("p", {
          className: "history-empty",
          text: l("还没有保存的综述，生成后会出现在这里。", "No saved surveys yet. Generated drafts will appear here."),
        }),
      );
      return;
    }
    for (const item of items) {
      const button = make("button", { className: "history-item", attrs: { type: "button" } });
      const first = make("div", { className: "history-item-top" }, [
        make("strong", { text: item.topic }),
        make("span", {
          className: `pill ${item.dryRun ? "warn" : "good"}`,
          text: item.dryRun ? l("证据", "Draft") : l("LLM", "LLM"),
        }),
      ]);
      const when = item.createdAt ? new Date(item.createdAt).toLocaleString(zh ? "zh-CN" : "en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
      button.append(
        first,
        make("span", { className: "history-preview", text: truncate(item.preview, 88) }),
        make("span", {
          className: "history-meta",
          text: `${when} · ${item.model || "—"} · ${item.scope === "public" ? l("公共池证据", "Public pool evidence") : l("个人库证据", "Personal library evidence")}`,
        }),
      );
      button.addEventListener(
        "click",
        async () => {
          button.disabled = true;
          try {
            const data = await context.callBackend("get_survey", { id: item.id });
            if (!active()) return;
            currentSurvey = data;
            renderSurveyResult(data);
            surveyResult.scrollIntoView({ behavior: "smooth", block: "start" });
          } catch (error) {
            if (!active()) return;
            historyList.prepend(
              make("div", { className: "banner error" }, [
                icon("warning", 16),
                make("div", { className: "banner-copy" }, [make("span", { text: truncate(error?.message || String(error), 180) })]),
              ]),
            );
          } finally {
            if (active()) button.disabled = false;
          }
        },
        { signal: lifecycle },
      );
      historyList.append(button);
    }
  }

  // ---------------------------------------------------------------------------
  // Citation snowball & evidence matrix
  // ---------------------------------------------------------------------------
  function clearCitationPolling() {
    if (citationPollTimer !== null) {
      window.clearTimeout(citationPollTimer);
      citationPollTimer = null;
    }
  }

  function clearMatrixPolling() {
    if (matrixPollTimer !== null) {
      window.clearTimeout(matrixPollTimer);
      matrixPollTimer = null;
    }
  }

  function clearResearchPolling() {
    clearCitationPolling();
    clearMatrixPolling();
  }

  function researchStatusLabel(status) {
    const labels = {
      queued: l("排队中", "Queued"),
      running: l("处理中", "Running"),
      succeeded: l("已完成", "Completed"),
      completed: l("已完成", "Completed"),
      partial: l("部分完成", "Partially completed"),
      failed: l("失败", "Failed"),
      no_evidence: l("缺少全文证据", "No full-text evidence"),
    };
    return labels[status] || status || "—";
  }

  function researchStatusTone(status) {
    if (["succeeded", "completed"].includes(status)) return "good";
    if (["failed"].includes(status)) return "bad";
    if (["queued", "running"].includes(status)) return "info";
    return "warn";
  }

  function createResearchPaperPicker(maxSelected) {
    const selected = new Set();
    const search = make("input", {
      className: "lit-input",
      attrs: {
        type: "search",
        placeholder: l("筛选当前文献库中的论文…", "Filter papers in the current library…"),
        "aria-label": l("筛选候选论文", "Filter candidate papers"),
      },
    });
    const list = make("div", {
      className: "research-paper-list",
      attrs: { role: "group", "aria-label": l("选择论文", "Select papers") },
    });
    const meta = make("span", {
      className: "research-picker-meta",
      text: l(`最多选择 ${maxSelected} 篇`, `Select up to ${maxSelected}`),
    });
    const element = make("div", { className: "research-picker" }, [search, meta, list]);
    let papers = [];

    function render() {
      const query = search.value.trim().toLowerCase();
      list.replaceChildren();
      const visible = papers.filter((paper) => {
        if (!query) return true;
        return [paper.title, paper.authors, paper.venue, paper.doi]
          .filter(Boolean)
          .some((value) => String(value).toLowerCase().includes(query));
      });
      if (!visible.length) {
        list.append(
          make("p", {
            className: "history-empty",
            text: papers.length
              ? l("没有匹配的论文", "No matching papers")
              : l("当前范围还没有论文", "No papers in the current scope"),
          }),
        );
      }
      for (const paper of visible) {
        const checkbox = make("input", {
          attrs: { type: "checkbox", value: paper.id },
        });
        checkbox.checked = selected.has(paper.id);
        checkbox.addEventListener(
          "change",
          () => {
            if (checkbox.checked && selected.size >= maxSelected) {
              checkbox.checked = false;
              meta.textContent = l(
                `最多选择 ${maxSelected} 篇，请先取消一篇`,
                `Select up to ${maxSelected}; remove one first`,
              );
              meta.classList.add("warn");
              return;
            }
            if (checkbox.checked) selected.add(paper.id);
            else selected.delete(paper.id);
            meta.classList.remove("warn");
            meta.textContent = l(
              `已选择 ${selected.size} / ${maxSelected} 篇`,
              `${selected.size} / ${maxSelected} selected`,
            );
          },
          { signal: lifecycle },
        );
        const title = make("strong", { text: paper.title || l("未命名论文", "Untitled paper") });
        const detail = [paper.year, paper.venue, paper.doi ? `DOI ${paper.doi}` : ""]
          .filter(Boolean)
          .join(" · ");
        list.append(
          make("label", { className: "research-paper-option" }, [
            checkbox,
            make("span", {}, [
              title,
              make("small", { text: detail || l("暂无出版信息", "No publication metadata") }),
            ]),
          ]),
        );
      }
    }

    search.addEventListener("input", render, { signal: lifecycle });
    return {
      element,
      setPapers(nextPapers) {
        papers = Array.isArray(nextPapers) ? nextPapers : [];
        const visibleIds = new Set(papers.map((paper) => paper.id));
        for (const id of [...selected]) {
          if (!visibleIds.has(id)) selected.delete(id);
        }
        meta.classList.remove("warn");
        meta.textContent = l(
          `已选择 ${selected.size} / ${maxSelected} 篇`,
          `${selected.size} / ${maxSelected} selected`,
        );
        render();
      },
      selectedIds() {
        return [...selected];
      },
      clear() {
        selected.clear();
        search.value = "";
        meta.classList.remove("warn");
        meta.textContent = l(`最多选择 ${maxSelected} 篇`, `Select up to ${maxSelected}`);
        render();
      },
    };
  }

  const citationPicker = createResearchPaperPicker(8);
  const matrixPicker = createResearchPaperPicker(20);

  function resetResearchPickers() {
    citationPicker.clear();
    matrixPicker.clear();
  }

  async function loadResearchPapers(force = false) {
    if (researchPapersLoading) return;
    if (researchPapersLoaded && !force) {
      citationPicker.setPapers(researchPapers);
      matrixPicker.setPapers(researchPapers);
      return;
    }
    researchPapersLoading = true;
    const requestScope = activeScope;
    try {
      const data = await callScopedBackend("research_library", { limit: 300 });
      if (!active() || requestScope !== activeScope) return;
      researchPapers = data.items || [];
      researchPapersLoaded = true;
      citationPicker.setPapers(researchPapers);
      matrixPicker.setPapers(researchPapers);
    } catch (error) {
      if (!active() || requestScope !== activeScope) return;
      citationPicker.setPapers([]);
      matrixPicker.setPapers([]);
      citationMessage.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("span", { text: truncate(error?.message || String(error), 220) }),
          ]),
        ]),
      );
    } finally {
      if (active() && requestScope === activeScope) researchPapersLoading = false;
    }
  }

  // ----------------------------- 引文雪球 -----------------------------
  const citationPanel = panelMap.get("citation");
  const citationHead = make("div", { className: "section-head" }, [
    make("div", {}, [
      make("h3", { text: l("引文雪球探索器", "Citation snowball explorer") }),
      make("p", {
        text: l(
          "以种子论文向前追踪施引文献、向后追踪参考文献。候选论文先进入暂存区，确认后才写入个人文献库。",
          "Trace citing and cited papers from seed papers. Candidates stay in a staging area until you import them into your library.",
        ),
      }),
    ]),
  ]);
  const citationFormCard = make("div", { className: "surface-card" });
  const citationForm = make("form", { className: "research-form" });
  const citationSeedField = make("div", { className: "field span-2" }, [
    make("span", { text: l("种子论文", "Seed papers") }),
    citationPicker.element,
  ]);
  const citationDirection = make("select", { className: "lit-select", attrs: { name: "direction" } }, [
    make("option", { text: l("双向扩展", "Both directions"), attrs: { value: "both" } }),
    make("option", { text: l("向后：参考文献", "Backward: references"), attrs: { value: "backward" } }),
    make("option", { text: l("向前：施引文献", "Forward: citing papers"), attrs: { value: "forward" } }),
  ]);
  const citationSource = make("select", { className: "lit-select", attrs: { name: "source" } }, [
    make("option", { text: l("自动选择并回退", "Automatic with fallback"), attrs: { value: "auto" } }),
    make("option", { text: "OpenAlex", attrs: { value: "openalex" } }),
    make("option", { text: "Semantic Scholar", attrs: { value: "semantic_scholar" } }),
    make("option", { text: "OpenCitations（仅参考文献）", attrs: { value: "opencitations" } }),
  ]);
  const citationLimit = make("select", { className: "lit-select", attrs: { name: "limit" } }, [
    make("option", { text: "10", attrs: { value: "10" } }),
    make("option", { text: "15", attrs: { value: "15" } }),
    make("option", { text: "25", attrs: { value: "25" } }),
    make("option", { text: "40", attrs: { value: "40" } }),
    make("option", { text: l("所有", "All"), attrs: { value: "all" } }),
    make("option", { text: l("自定义", "Custom"), attrs: { value: "custom" } }),
  ]);
  citationLimit.value = "15";
  const citationCustomLimit = make("input", {
    className: "lit-input",
    attrs: {
      type: "number",
      min: "1",
      max: "1000000000",
      step: "1",
      inputmode: "numeric",
      placeholder: l("输入正整数", "Enter a positive integer"),
    },
  });
  const citationCustomLimitField = make("label", {
    className: "field",
    attrs: { hidden: true },
  }, [
    make("span", { text: l("自定义上限", "Custom limit") }),
    citationCustomLimit,
  ]);
  const citationLimitHint = make("p", {
    className: "research-limit-hint span-2",
    attrs: { "aria-live": "polite" },
  });

  function updateCitationLimitControls() {
    const custom = citationLimit.value === "custom";
    citationCustomLimitField.hidden = !custom;
    citationCustomLimit.required = custom;
    if (citationLimit.value === "all") {
      citationLimitHint.textContent = l(
        "返回所选数据源能够提供的全部结果，不设置 LitFlow 数量上限；数据量较大时可能需要较长时间。",
        "Return every result available from the selected source without a LitFlow cap. Large citation lists may take longer.",
      );
      citationLimitHint.classList.add("warn");
    } else if (custom) {
      citationLimitHint.textContent = l(
        "请输入正整数。若输入值大于实际参考文献或施引文献数量，将返回全部可用结果。",
        "Enter a positive integer. If it exceeds the available references or citations, all available results are returned.",
      );
      citationLimitHint.classList.remove("warn");
    } else {
      citationLimitHint.textContent = l(
        "每篇种子在每个方向最多保留该数量；实际不足该数量时返回全部。",
        "Keep at most this many results per seed and direction; if fewer exist, all are returned.",
      );
      citationLimitHint.classList.remove("warn");
    }
  }

  citationLimit.addEventListener("change", updateCitationLimitControls, { signal: lifecycle });
  updateCitationLimitControls();
  const citationYearFrom = make("input", {
    className: "lit-input",
    attrs: { type: "number", min: "1900", max: "2100", placeholder: l("起始年份", "From year") },
  });
  const citationYearTo = make("input", {
    className: "lit-input",
    attrs: { type: "number", min: "1900", max: "2100", placeholder: l("结束年份", "To year") },
  });
  const citationSubmit = make("button", {
    className: "lit-button primary",
    attrs: { type: "submit" },
  });
  citationSubmit.append(icon("graph", 16), make("span", { text: l("开始扩展", "Explore citations") }));
  citationForm.append(
    citationSeedField,
    make("label", { className: "field" }, [make("span", { text: l("扩展方向", "Direction") }), citationDirection]),
    make("label", { className: "field" }, [make("span", { text: l("引文数据源", "Citation source") }), citationSource]),
    make("label", { className: "field" }, [make("span", { text: l("每篇每方向上限", "Limit per direction") }), citationLimit]),
    citationCustomLimitField,
    citationLimitHint,
    make("label", { className: "field" }, [make("span", { text: l("起始年份（可选）", "From year (optional)") }), citationYearFrom]),
    make("label", { className: "field" }, [make("span", { text: l("结束年份（可选）", "To year (optional)") }), citationYearTo]),
    make("div", { className: "form-actions span-2" }, [citationSubmit]),
  );
  citationFormCard.append(citationForm);
  const citationMessage = make("div", { className: "research-message", attrs: { "aria-live": "polite" } });
  const citationResult = make("div", { className: "research-result", attrs: { hidden: true } });
  const citationHistory = make("div", { className: "research-history" });
  citationPanel.append(
    citationHead,
    citationFormCard,
    citationMessage,
    citationResult,
    make("div", { className: "research-history-wrap" }, [
      make("h4", { text: l("最近探索", "Recent explorations") }),
      citationHistory,
    ]),
  );

  async function runCitationSnowball() {
    const seeds = citationPicker.selectedIds();
    if (!seeds.length) {
      citationMessage.replaceChildren(
        make("div", { className: "banner warn" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("span", { text: l("请至少选择一篇种子论文。", "Select at least one seed paper.") }),
          ]),
        ]),
      );
      return;
    }
    const fromYear = citationYearFrom.value ? Number(citationYearFrom.value) : null;
    const toYear = citationYearTo.value ? Number(citationYearTo.value) : null;
    if (fromYear !== null && toYear !== null && fromYear > toYear) {
      citationMessage.replaceChildren(
        make("div", { className: "banner warn" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("span", { text: l("起始年份不能晚于结束年份。", "The from year cannot exceed the to year.") }),
          ]),
        ]),
      );
      return;
    }
    let limitMode = "limited";
    let limitPerSeed = null;
    if (citationLimit.value === "all") {
      limitMode = "all";
    } else if (citationLimit.value === "custom") {
      const parsed = Number(citationCustomLimit.value);
      if (
        !citationCustomLimit.value.trim() ||
        !Number.isInteger(parsed) ||
        parsed < 1 ||
        parsed > 1_000_000_000
      ) {
        citationMessage.replaceChildren(
          make("div", { className: "banner warn" }, [
            icon("warning", 16),
            make("div", { className: "banner-copy" }, [
              make("span", {
                text: l(
                  "自定义上限必须是 1～1,000,000,000 之间的整数。",
                  "The custom limit must be an integer between 1 and 1,000,000,000.",
                ),
              }),
            ]),
          ]),
        );
        citationCustomLimit.focus();
        return;
      }
      limitPerSeed = parsed;
    } else {
      limitPerSeed = Number(citationLimit.value);
    }
    citationGeneration += 1;
    const generation = citationGeneration;
    citationSubmit.disabled = true;
    citationSubmit.lastElementChild.textContent = l("正在创建…", "Creating…");
    citationMessage.replaceChildren();
    try {
      const payload = {
        paper_ids: seeds,
        direction: citationDirection.value,
        source: citationSource.value,
        limit_mode: limitMode,
        limit_per_seed: limitPerSeed,
      };
      if (fromYear !== null) payload.year_from = fromYear;
      if (toYear !== null) payload.year_to = toYear;
      const data = await callScopedBackend("citation_expand", payload);
      if (!active() || generation !== citationGeneration) return;
      citationCurrent = data;
      citationVisibleCount = 50;
      renderCitationCurrent();
      scheduleCitationPoll();
      void loadCitationHistory(true);
    } catch (error) {
      if (!active() || generation !== citationGeneration) return;
      citationMessage.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("创建引文探索失败", "Failed to create citation exploration") }),
            make("span", { text: truncate(error?.message || String(error), 240) }),
          ]),
        ]),
      );
    } finally {
      if (active() && generation === citationGeneration) {
        citationSubmit.disabled = false;
        citationSubmit.lastElementChild.textContent = l("开始扩展", "Explore citations");
      }
    }
  }

  citationForm.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();
      void runCitationSnowball();
    },
    { signal: lifecycle },
  );

  function scheduleCitationPoll() {
    clearCitationPolling();
    if (!citationCurrent || !["queued", "running"].includes(citationCurrent.status)) return;
    const generation = citationGeneration;
    citationPollTimer = window.setTimeout(async () => {
      citationPollTimer = null;
      if (!active() || generation !== citationGeneration || activeTab !== "citation") return;
      try {
        const data = await context.callBackend("citation_get", { id: citationCurrent.id });
        if (!active() || generation !== citationGeneration) return;
        citationCurrent = data;
        renderCitationCurrent();
        if (["queued", "running"].includes(data.status)) scheduleCitationPoll();
        else void loadCitationHistory(true);
      } catch (error) {
        if (!active() || generation !== citationGeneration) return;
        citationMessage.replaceChildren(
          make("div", { className: "banner error" }, [
            icon("warning", 16),
            make("div", { className: "banner-copy" }, [
              make("span", { text: truncate(error?.message || String(error), 220) }),
            ]),
          ]),
        );
      }
    }, 1800);
  }

  async function loadCitation(id) {
    citationGeneration += 1;
    const generation = citationGeneration;
    clearCitationPolling();
    citationMessage.replaceChildren();
    try {
      const data = await context.callBackend("citation_get", { id });
      if (!active() || generation !== citationGeneration) return;
      citationCurrent = data;
      citationVisibleCount = 50;
      renderCitationCurrent();
      scheduleCitationPoll();
      citationResult.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      if (!active() || generation !== citationGeneration) return;
      citationMessage.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("span", { text: truncate(error?.message || String(error), 220) }),
          ]),
        ]),
      );
    }
  }

  async function loadCitationHistory(force = false) {
    if (citationList.length && !force) {
      renderCitationHistory();
      return;
    }
    try {
      const data = await context.callBackend("citation_list", { limit: 12 });
      if (!active()) return;
      citationList = data.items || [];
      renderCitationHistory();
    } catch {
      citationList = [];
      renderCitationHistory();
    }
  }

  function renderCitationHistory() {
    citationHistory.replaceChildren();
    if (!citationList.length) {
      citationHistory.append(
        make("p", {
          className: "history-empty",
          text: l("还没有引文探索记录。", "No citation explorations yet."),
        }),
      );
      return;
    }
    for (const item of citationList) {
      const seeds = (item.seeds || []).map((seed) => seed.title).filter(Boolean);
      const button = make("button", { className: "research-history-item", attrs: { type: "button" } });
      button.append(
        make("span", { className: "research-history-top" }, [
          make("strong", { text: truncate(seeds[0] || l("未命名种子", "Untitled seed"), 72) }),
          make("span", {
            className: `pill ${researchStatusTone(item.status)}`,
            text: researchStatusLabel(item.status),
          }),
        ]),
        make("span", {
          className: "history-meta",
          text: l(
            `${seeds.length} 篇种子 · ${item.candidateCount || 0} 篇候选 · ${item.direction} · 每篇每方向 ${item.limitMode === "all" ? "所有" : (item.limitPerSeed ?? "—")}`,
            `${seeds.length} seeds · ${item.candidateCount || 0} candidates · ${item.direction} · per direction ${item.limitMode === "all" ? "all" : (item.limitPerSeed ?? "—")}`,
          ),
        }),
      );
      button.addEventListener("click", () => void loadCitation(item.id), { signal: lifecycle });
      citationHistory.append(button);
    }
  }

  function citationRelationLabel(type) {
    if (type === "reference") return l("种子论文引用了它", "Cited by a seed paper");
    if (type === "citing") return l("它引用了种子论文", "Cites a seed paper");
    return type;
  }

  function renderCitationCurrent() {
    citationResult.replaceChildren();
    if (!citationCurrent) {
      citationResult.hidden = true;
      return;
    }
    citationResult.hidden = false;
    const data = citationCurrent;
    const candidates = data.candidates || [];
    const header = make("div", { className: "result-head" }, [
      make("div", {}, [
        make("span", { className: "eyebrow", text: l("引文探索", "Citation exploration") }),
        make("h3", { text: (data.seeds || []).map((seed) => seed.title).filter(Boolean).slice(0, 2).join(" · ") || data.id }),
      ]),
      make("div", { className: "mini-badges" }, [
        make("span", {
          className: `pill ${researchStatusTone(data.status)}`,
          text: researchStatusLabel(data.status),
        }),
        make("span", { className: "mini-badge", text: `${candidates.length} ${l("篇候选", "candidates")}` }),
        make("span", {
          className: "mini-badge",
          text: data.limitMode === "all"
            ? l("每篇每方向：所有", "Per seed/direction: all")
            : l(`每篇每方向：${data.limitPerSeed ?? "—"}`, `Per seed/direction: ${data.limitPerSeed ?? "—"}`),
        }),
        make("span", { className: "mini-badge", text: data.source || "auto" }),
      ]),
    ]);
    citationResult.append(header);
    if (data.error) {
      citationResult.append(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("本次探索发生错误", "The exploration reported an error") }),
            make("span", { text: data.error }),
          ]),
        ]),
      );
    }
    if ((data.warnings || []).length) {
      const details = make("details", { className: "data-details research-warnings" });
      details.append(
        make("summary", { text: l(`数据源提示 · ${data.warnings.length} 条`, `Source notices · ${data.warnings.length}`) }),
        make("ul", {}, data.warnings.map((item) => make("li", { text: item }))),
      );
      citationResult.append(details);
    }
    if (["queued", "running"].includes(data.status)) {
      const progress = data.progress || {};
      const stageLabels = {
        resolving: l("正在解析种子论文", "Resolving the seed paper"),
        fetching_references: l("正在获取参考文献", "Fetching references"),
        fetching_citations: l("正在获取施引文献", "Fetching citing papers"),
        fetching_reference_metadata: l("正在补充参考文献元数据", "Fetching reference metadata"),
        completed_direction: l("已完成一个扩展方向", "Finished one direction"),
        failed_direction: l("当前方向的数据源不可用", "Sources unavailable for this direction"),
      };
      const progressParts = [];
      if (progress.seedTitle) {
        progressParts.push(l(`种子：${truncate(progress.seedTitle, 58)}`, `Seed: ${truncate(progress.seedTitle, 58)}`));
      }
      if (progress.directionLabel) progressParts.push(progress.directionLabel);
      if (progress.totalDirections) {
        progressParts.push(
          l(
            `方向 ${Math.min((progress.completedDirections || 0) + 1, progress.totalDirections)}/${progress.totalDirections}`,
            `Direction ${Math.min((progress.completedDirections || 0) + 1, progress.totalDirections)}/${progress.totalDirections}`,
          ),
        );
      }
      if (progress.fetched !== undefined) {
        progressParts.push(
          progress.total
            ? l(`已获取 ${progress.fetched}/${progress.total}`, `${progress.fetched}/${progress.total} fetched`)
            : l(`已获取 ${progress.fetched} 条`, `${progress.fetched} fetched`),
        );
      }
      if (progress.pages) {
        progressParts.push(l(`第 ${progress.pages} 页`, `page ${progress.pages}`));
      }
      citationResult.append(
        make("div", { className: "banner research-progress" }, [
          icon("refresh", 17),
          make("div", { className: "banner-copy" }, [
            make("strong", {
              text: stageLabels[progress.stage] || l("正在查询引文关系与论文元数据", "Fetching citation links and paper metadata"),
            }),
            make("span", {
              text: progressParts.length
                ? progressParts.join(" · ")
                : l("页面会自动刷新进度。", "This view refreshes automatically."),
            }),
          ]),
        ]),
      );
      return;
    }
    if (!candidates.length) {
      citationResult.append(
        emptyState(
          l("没有获得候选论文", "No candidate papers"),
          l(
            "可以查看数据源提示、改选其他方向或稍后重试。上游限流不会被标记为“没有引用”。",
            "Review source notices, try another direction, or retry later. Upstream rate limits are not treated as proof of no citations.",
          ),
        ),
      );
      return;
    }
    const list = make("div", { className: "citation-candidate-list" });
    const visibleCandidates = candidates.slice(0, citationVisibleCount);
    for (const candidate of visibleCandidates) {
      const card = make("article", {
        className: `citation-candidate ${candidate.decision === "ignored" ? "ignored" : ""}`,
      });
      const title = isHttpUrl(candidate.url)
        ? make("a", {
            className: "citation-candidate-title",
            text: candidate.title || l("未命名论文", "Untitled paper"),
            attrs: { href: candidate.url, target: "_blank", rel: "noopener noreferrer" },
          })
        : make("strong", { className: "citation-candidate-title", text: candidate.title || l("未命名论文", "Untitled paper") });
      const badges = make("div", { className: "mini-badges" });
      for (const relation of candidate.relationTypes || []) {
        badges.append(make("span", { className: "mini-badge accent", text: citationRelationLabel(relation) }));
      }
      if (candidate.decision === "imported") {
        badges.append(make("span", { className: "pill good", text: l("已导入文献库", "Imported") }));
      } else if (candidate.decision === "ignored") {
        badges.append(make("span", { className: "pill warn", text: l("已忽略", "Ignored") }));
      }
      const meta = [candidate.year, candidate.venue, `${candidate.citations || 0} ${l("次引用", "citations")}`]
        .filter(Boolean)
        .join(" · ");
      const sourceLine = (candidate.sources || []).join(" · ");
      const seedLine = (candidate.seedTitles || []).join("；");
      const actions = make("div", { className: "citation-candidate-actions" });
      if (candidate.decision !== "imported") {
        const importButton = make("button", {
          className: "lit-button primary compact",
          attrs: { type: "button" },
        });
        importButton.append(icon("book", 14), make("span", { text: l("导入文献库", "Import to library") }));
        importButton.addEventListener(
          "click",
          async () => {
            importButton.disabled = true;
            try {
              await context.callBackend("citation_import", {
                id: data.id,
                candidate_ids: [candidate.id],
                index: false,
              });
              if (!active()) return;
              await loadCitation(data.id);
              await loadResearchPapers(true);
              citationMessage.replaceChildren();
            } catch (error) {
              citationMessage.replaceChildren(
                make("div", { className: "banner error" }, [
                  icon("warning", 16),
                  make("div", { className: "banner-copy" }, [
                    make("span", { text: truncate(error?.message || String(error), 240) }),
                  ]),
                ]),
              );
            } finally {
              if (active()) importButton.disabled = false;
            }
          },
          { signal: lifecycle },
        );
        actions.append(importButton);
      }
      if (candidate.decision !== "ignored") {
        const ignoreButton = make("button", {
          className: "lit-button ghost compact",
          attrs: { type: "button" },
          text: l("忽略", "Ignore"),
        });
        ignoreButton.addEventListener(
          "click",
          async () => {
            ignoreButton.disabled = true;
            try {
              await context.callBackend("citation_decide", {
                id: data.id,
                candidate_ids: [candidate.id],
                decision: "ignored",
              });
              if (active()) await loadCitation(data.id);
            } finally {
              if (active()) ignoreButton.disabled = false;
            }
          },
          { signal: lifecycle },
        );
        actions.append(ignoreButton);
      }
      card.append(
        make("div", { className: "citation-candidate-head" }, [title, badges]),
        make("div", { className: "paper-meta", text: meta }),
        make("div", { className: "citation-route", text: sourceLine ? `${l("来源", "Source")}：${sourceLine}` : "" }),
        seedLine ? make("div", { className: "citation-route", text: `${l("关联种子", "Seed link")}：${seedLine}` }) : null,
        candidate.abstract ? make("p", { className: "citation-abstract", text: truncate(candidate.abstract, 360) }) : null,
        actions,
      );
      list.append(card);
    }
    citationResult.append(list);
    if (visibleCandidates.length < candidates.length) {
      const remaining = candidates.length - visibleCandidates.length;
      const loadMore = make("button", {
        className: "lit-button research-load-more",
        attrs: { type: "button" },
      });
      loadMore.append(
        icon("refresh", 15),
        make("span", {
          text: l(
            `再加载 50 篇（剩余 ${remaining} 篇）`,
            `Load 50 more (${remaining} remaining)`,
          ),
        }),
      );
      loadMore.addEventListener(
        "click",
        () => {
          citationVisibleCount += 50;
          renderCitationCurrent();
        },
        { signal: lifecycle },
      );
      citationResult.append(loadMore);
    }
  }

  // ----------------------------- 证据矩阵 -----------------------------
  const matrixPanel = panelMap.get("matrix");
  const matrixHead = make("div", { className: "section-head" }, [
    make("div", {}, [
      make("h3", { text: l("证据矩阵／文献对比板", "Evidence matrix / comparison board") }),
      make("p", {
        text: l(
          "把多篇论文的方法、数据集、结果、局限和复现资源整理成可编辑表格。每个 AI 单元格都附原文证据，确认后才适合用于正式综述。",
          "Extract methods, datasets, results, limitations and reproducibility into an editable table. Every AI cell carries source evidence and remains a draft until confirmed.",
        ),
      }),
    ]),
  ]);
  const matrixFormCard = make("div", { className: "surface-card" });
  const matrixForm = make("form", { className: "research-form" });
  const matrixTitle = make("input", {
    className: "lit-input",
    attrs: {
      type: "text",
      required: true,
      maxlength: "200",
      placeholder: l("例如：GraphRAG 方法对比", "e.g. GraphRAG method comparison"),
    },
  });
  matrixTitle.value = l("证据矩阵", "Evidence matrix");
  const matrixQuestion = make("textarea", {
    className: "lit-textarea",
    attrs: {
      rows: "3",
      maxlength: "2000",
      placeholder: l(
        "这些论文在方法、数据集、结果和局限上有哪些可比较差异？",
        "How do these papers compare on methods, datasets, results and limitations?",
      ),
    },
  });
  const matrixCustomFields = make("input", {
    className: "lit-input",
    attrs: {
      type: "text",
      maxlength: "500",
      placeholder: l("可选：理论依据, 计算成本（用逗号分隔）", "Optional: theory, compute cost (comma separated)"),
    },
  });
  const matrixSubmit = make("button", {
    className: "lit-button primary",
    attrs: { type: "submit" },
  });
  matrixSubmit.append(icon("sparkles", 16), make("span", { text: l("创建并抽取证据", "Create and extract") }));
  matrixForm.append(
    make("label", { className: "field" }, [make("span", { text: l("矩阵标题", "Matrix title") }), matrixTitle]),
    make("label", { className: "field" }, [make("span", { text: l("补充字段（可选）", "Additional fields (optional)") }), matrixCustomFields]),
    make("label", { className: "field span-2" }, [make("span", { text: l("研究问题", "Research question") }), matrixQuestion]),
    make("div", { className: "field span-2" }, [
      make("span", { text: l("对比论文", "Papers to compare") }),
      matrixPicker.element,
    ]),
    make("div", { className: "form-actions span-2" }, [matrixSubmit]),
  );
  matrixFormCard.append(matrixForm);
  const matrixMessage = make("div", { className: "research-message", attrs: { "aria-live": "polite" } });
  const matrixResult = make("div", { className: "research-result", attrs: { hidden: true } });
  const matrixSurveyOutput = make("div", { className: "matrix-survey-output", attrs: { hidden: true } });
  const matrixHistory = make("div", { className: "research-history" });
  matrixPanel.append(
    matrixHead,
    matrixFormCard,
    matrixMessage,
    matrixResult,
    make("div", { className: "research-history-wrap" }, [
      make("h4", { text: l("最近矩阵", "Recent matrices") }),
      matrixHistory,
    ]),
  );
  matrixResult.after(matrixSurveyOutput);

  async function createEvidenceMatrix() {
    const papers = matrixPicker.selectedIds();
    if (!papers.length) {
      matrixMessage.replaceChildren(
        make("div", { className: "banner warn" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("span", { text: l("请至少选择一篇论文。", "Select at least one paper.") }),
          ]),
        ]),
      );
      return;
    }
    matrixGeneration += 1;
    const generation = matrixGeneration;
    matrixSubmit.disabled = true;
    matrixSubmit.lastElementChild.textContent = l("正在创建…", "Creating…");
    matrixMessage.replaceChildren();
    try {
      const customFields = matrixCustomFields.value
        .split(/[,，]/)
        .map((item) => item.trim())
        .filter(Boolean);
      const data = await callScopedBackend("matrix_create", {
        title: matrixTitle.value.trim() || l("证据矩阵", "Evidence matrix"),
        research_question: matrixQuestion.value.trim(),
        paper_ids: papers,
        custom_fields: customFields,
        template: "cs-ai",
      });
      if (!active() || generation !== matrixGeneration) return;
      matrixCurrent = data;
      renderMatrixCurrent();
      scheduleMatrixPoll();
      void loadMatrixHistory(true);
    } catch (error) {
      if (!active() || generation !== matrixGeneration) return;
      matrixMessage.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("创建证据矩阵失败", "Failed to create evidence matrix") }),
            make("span", { text: truncate(error?.message || String(error), 240) }),
          ]),
        ]),
      );
    } finally {
      if (active() && generation === matrixGeneration) {
        matrixSubmit.disabled = false;
        matrixSubmit.lastElementChild.textContent = l("创建并抽取证据", "Create and extract");
      }
    }
  }

  matrixForm.addEventListener(
    "submit",
    (event) => {
      event.preventDefault();
      void createEvidenceMatrix();
    },
    { signal: lifecycle },
  );

  function scheduleMatrixPoll() {
    clearMatrixPolling();
    if (!matrixCurrent || !["queued", "running"].includes(matrixCurrent.status)) return;
    const generation = matrixGeneration;
    matrixPollTimer = window.setTimeout(async () => {
      matrixPollTimer = null;
      if (!active() || generation !== matrixGeneration || activeTab !== "matrix") return;
      try {
        const data = await context.callBackend("matrix_get", { id: matrixCurrent.id });
        if (!active() || generation !== matrixGeneration) return;
        matrixCurrent = data;
        renderMatrixCurrent();
        if (["queued", "running"].includes(data.status)) scheduleMatrixPoll();
        else void loadMatrixHistory(true);
      } catch (error) {
        if (!active() || generation !== matrixGeneration) return;
        matrixMessage.replaceChildren(
          make("div", { className: "banner error" }, [
            icon("warning", 16),
            make("div", { className: "banner-copy" }, [
              make("span", { text: truncate(error?.message || String(error), 220) }),
            ]),
          ]),
        );
      }
    }, 1800);
  }

  async function loadMatrix(id) {
    matrixGeneration += 1;
    const generation = matrixGeneration;
    clearMatrixPolling();
    matrixMessage.replaceChildren();
    try {
      const data = await context.callBackend("matrix_get", { id });
      if (!active() || generation !== matrixGeneration) return;
      matrixCurrent = data;
      renderMatrixCurrent();
      scheduleMatrixPoll();
      matrixResult.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      if (!active() || generation !== matrixGeneration) return;
      matrixMessage.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("span", { text: truncate(error?.message || String(error), 220) }),
          ]),
        ]),
      );
    }
  }

  async function loadMatrixHistory(force = false) {
    if (matrixList.length && !force) {
      renderMatrixHistory();
      return;
    }
    try {
      const data = await context.callBackend("matrix_list", { limit: 20 });
      if (!active()) return;
      matrixList = data.items || [];
      renderMatrixHistory();
    } catch {
      matrixList = [];
      renderMatrixHistory();
    }
  }

  function renderMatrixHistory() {
    matrixHistory.replaceChildren();
    if (!matrixList.length) {
      matrixHistory.append(
        make("p", {
          className: "history-empty",
          text: l("还没有证据矩阵。", "No evidence matrices yet."),
        }),
      );
      return;
    }
    for (const item of matrixList) {
      const button = make("button", { className: "research-history-item", attrs: { type: "button" } });
      button.append(
        make("span", { className: "research-history-top" }, [
          make("strong", { text: truncate(item.title, 72) }),
          make("span", {
            className: `pill ${researchStatusTone(item.status)}`,
            text: researchStatusLabel(item.status),
          }),
        ]),
        make("span", {
          className: "history-meta",
          text: l(
            `${item.rowCount || 0} 篇论文 · ${item.verifiedCount || 0} 项已确认`,
            `${item.rowCount || 0} papers · ${item.verifiedCount || 0} confirmed`,
          ),
        }),
      );
      button.addEventListener("click", () => void loadMatrix(item.id), { signal: lifecycle });
      matrixHistory.append(button);
    }
  }

  function matrixCellTone(status) {
    if (status === "verified") return "good";
    if (status === "unverified") return "warn";
    return "muted";
  }

  function matrixCellLabel(status) {
    const labels = {
      verified: l("人工已确认", "Confirmed"),
      unverified: l("AI 草稿 · 待确认", "AI draft · review"),
      insufficient: l("资料不足", "Insufficient evidence"),
      not_applicable: l("不适用", "Not applicable"),
      queued: l("等待抽取", "Waiting"),
    };
    return labels[status] || status || "—";
  }

  async function saveMatrixCell(row, column, textarea, status, button) {
    if (!matrixCurrent) return;
    button.disabled = true;
    try {
      const result = await context.callBackend("matrix_update_cell", {
        id: matrixCurrent.id,
        row_id: row.id,
        column_key: column.key,
        value: textarea.value,
        status,
        note: row.cells[column.key]?.note || "",
      });
      if (!active()) return;
      row.cells[column.key] = result;
      renderMatrixCurrent();
    } catch (error) {
      if (!active()) return;
      matrixMessage.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("span", { text: truncate(error?.message || String(error), 220) }),
          ]),
        ]),
      );
    } finally {
      if (active()) button.disabled = false;
    }
  }

  function downloadResearchFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const anchor = make("a", { attrs: { href: url, download: filename, hidden: true } });
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function exportMatrixCsv(data) {
    const escapeCell = (value) => `"${String(value || "").replaceAll('"', '""')}"`;
    const columns = data.columns || [];
    const lines = [
      ["论文", "年份", ...columns.map((column) => column.name)].map(escapeCell).join(","),
    ];
    for (const row of data.rows || []) {
      lines.push(
        [
          row.title,
          row.year || "",
          ...columns.map((column) => {
            const cell = row.cells?.[column.key] || {};
            return `${cell.value || ""} [${matrixCellLabel(cell.status)}]`;
          }),
        ]
          .map(escapeCell)
          .join(","),
      );
    }
    downloadResearchFile(`${data.id}-evidence-matrix.csv`, `\ufeff${lines.join("\n")}`, "text/csv;charset=utf-8");
  }

  function exportMatrixMarkdown(data) {
    const columns = data.columns || [];
    const clean = (value) => String(value || "").replaceAll("|", "\\|").replace(/\s+/g, " ").trim();
    const lines = [
      `# ${data.title}`,
      "",
      data.researchQuestion || "",
      "",
      `| ${l("论文", "Paper")} | ${columns.map((column) => clean(column.name)).join(" | ")} |`,
      `| ${Array.from({ length: columns.length + 1 }, () => "---").join(" | ")} |`,
    ];
    for (const row of data.rows || []) {
      lines.push(
        `| ${clean(row.title)} | ${columns
          .map((column) => {
            const cell = row.cells?.[column.key] || {};
            return `${clean(cell.value)}（${matrixCellLabel(cell.status)}）`;
          })
          .join(" | ")} |`,
      );
    }
    downloadResearchFile(`${data.id}-evidence-matrix.md`, lines.join("\n"), "text/markdown;charset=utf-8");
  }

  async function generateMatrixSurvey(data, button) {
    button.disabled = true;
    matrixSurveyOutput.hidden = false;
    matrixSurveyOutput.replaceChildren(
      make("div", { className: "banner research-progress" }, [
        icon("refresh", 17),
        make("div", { className: "banner-copy" }, [
          make("strong", { text: l("正在基于人工确认的矩阵单元格生成综述", "Generating a survey from confirmed matrix cells") }),
          make("span", { text: l("只使用状态为“人工已确认”的内容。", "Only cells marked as confirmed are used.") }),
        ]),
      ]),
    );
    try {
      const result = await context.callBackend("matrix_survey", {
        id: data.id,
        topic: data.title,
        focus: data.researchQuestion || "",
        k: 12,
      });
      if (!active()) return;
      const card = make("article", { className: "markdown-card matrix-survey-card" });
      const head = make("div", { className: "result-head" }, [
        make("div", {}, [
          make("span", { className: "eyebrow", text: l("矩阵驱动的综述草稿", "Matrix-grounded survey draft") }),
          make("h3", { text: result.topic || data.title }),
        ]),
        make("div", { className: "mini-badges" }, [
          make("span", {
            className: `pill ${result.dryRun ? "warn" : "good"}`,
            text: result.dryRun ? l("证据草稿", "Evidence draft") : l("LLM 生成", "LLM generated"),
          }),
          make("span", {
            className: "mini-badge",
            text: l(
              `${result.rag?.matrixEvidenceCount || 0} 项已确认证据`,
              `${result.rag?.matrixEvidenceCount || 0} confirmed items`,
            ),
          }),
          result.saved ? make("span", { className: "mini-badge", text: l("已保存", "Saved") }) : null,
        ]),
      ]);
      const copy = make("button", { className: "lit-button compact", attrs: { type: "button" } });
      copy.append(icon("copy", 14), make("span", { text: l("复制 Markdown", "Copy Markdown") }));
      copy.addEventListener(
        "click",
        async () => {
          try {
            await navigator.clipboard.writeText(result.draftMarkdown || "");
            copy.lastElementChild.textContent = l("已复制", "Copied");
          } catch {
            copy.lastElementChild.textContent = l("复制失败", "Copy failed");
          }
        },
        { signal: lifecycle },
      );
      const body = make("div", { className: "markdown-body" });
      renderMarkdown(body, result.draftMarkdown || "");
      matrixSurveyOutput.replaceChildren(card);
      card.append(head, make("div", { className: "result-actions" }, [copy]), body);
      matrixSurveyOutput.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      if (!active()) return;
      matrixSurveyOutput.replaceChildren(
        make("div", { className: "banner error" }, [
          icon("warning", 16),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("无法从证据矩阵生成综述", "Unable to generate a survey from the matrix") }),
            make("span", { text: truncate(error?.message || String(error), 260) }),
          ]),
        ]),
      );
    } finally {
      if (active()) button.disabled = false;
    }
  }

  function renderMatrixCurrent() {
    matrixResult.replaceChildren();
    if (!matrixCurrent) {
      matrixResult.hidden = true;
      return;
    }
    matrixResult.hidden = false;
    const data = matrixCurrent;
    const columns = data.columns || [];
    const rows = data.rows || [];
    const header = make("div", { className: "result-head" }, [
      make("div", {}, [
        make("span", { className: "eyebrow", text: l("证据矩阵", "Evidence matrix") }),
        make("h3", { text: data.title || l("未命名矩阵", "Untitled matrix") }),
      ]),
      make("div", { className: "mini-badges" }, [
        make("span", {
          className: `pill ${researchStatusTone(data.status)}`,
          text: researchStatusLabel(data.status),
        }),
        make("span", { className: "mini-badge", text: `${rows.length} ${l("篇论文", "papers")}` }),
        make("span", { className: "mini-badge", text: `${data.verifiedCount || 0} ${l("项已确认", "confirmed")}` }),
        data.extractorModel ? make("span", { className: "mini-badge", text: data.extractorModel }) : null,
      ]),
    ]);
    const actions = make("div", { className: "result-actions" });
    const exportCsv = make("button", { className: "lit-button", attrs: { type: "button" } });
    exportCsv.append(icon("file", 15), make("span", { text: l("导出 CSV", "Export CSV") }));
    exportCsv.addEventListener("click", () => exportMatrixCsv(data), { signal: lifecycle });
    const exportMd = make("button", { className: "lit-button", attrs: { type: "button" } });
    exportMd.append(icon("copy", 15), make("span", { text: l("导出 Markdown", "Export Markdown") }));
    exportMd.addEventListener("click", () => exportMatrixMarkdown(data), { signal: lifecycle });
    const refresh = refreshButton(l("刷新", "Refresh"), () => void loadMatrix(data.id), lifecycle);
    actions.append(exportCsv, exportMd, refresh);
    if ((data.verifiedCount || 0) > 0) {
      const surveyButton = make("button", { className: "lit-button primary", attrs: { type: "button" } });
      surveyButton.append(icon("sparkles", 15), make("span", { text: l("基于已确认证据生成综述", "Generate from confirmed evidence") }));
      surveyButton.addEventListener(
        "click",
        () => void generateMatrixSurvey(data, surveyButton),
        { signal: lifecycle },
      );
      actions.append(surveyButton);
    }
    if (["partial", "failed", "completed"].includes(data.status) && rows.some((row) => row.status === "no_evidence" || row.status === "failed")) {
      const retry = make("button", { className: "lit-button", attrs: { type: "button" } });
      retry.append(icon("refresh", 15), make("span", { text: l("重试未完成论文", "Retry unfinished papers") }));
      retry.addEventListener(
        "click",
        async () => {
          retry.disabled = true;
          try {
            await context.callBackend("matrix_retry", { id: data.id });
            if (active()) await loadMatrix(data.id);
          } finally {
            if (active()) retry.disabled = false;
          }
        },
        { signal: lifecycle },
      );
      actions.append(retry);
    }
    matrixResult.append(header, actions);
    if (data.researchQuestion) {
      matrixResult.append(make("p", { className: "matrix-question", text: data.researchQuestion }));
    }
    if (["queued", "running"].includes(data.status)) {
      matrixResult.append(
        make("div", { className: "banner research-progress" }, [
          icon("refresh", 17),
          make("div", { className: "banner-copy" }, [
            make("strong", { text: l("正在逐篇抽取证据", "Extracting evidence paper by paper") }),
            make("span", { text: l("只有配置了 LLM 的论文才会生成结构化结论；无索引论文会明确标记。", "Structured extraction runs when the LLM is configured; papers without an index are marked explicitly.") }),
          ]),
        ]),
      );
    }
    if (!rows.length) {
      matrixResult.append(emptyState(l("矩阵尚未生成", "Matrix not ready"), l("请稍后刷新。", "Refresh in a moment.")));
    } else {
      const tableWrap = make("div", { className: "matrix-table-wrap" });
      const table = make("table", { className: "evidence-matrix-table" });
      const thead = make("thead");
      const headerRow = make("tr", {}, [
        make("th", { text: l("论文", "Paper") }),
        ...columns.map((column) =>
          make("th", {}, [
            make("strong", { text: column.name }),
            column.description ? make("small", { text: column.description }) : null,
          ]),
        ),
      ]);
      thead.append(headerRow);
      const tbody = make("tbody");
      for (const row of rows) {
        const tr = make("tr");
        const paperCell = make("td", { className: "matrix-paper-cell" }, [
          make("strong", { text: row.title || l("未命名论文", "Untitled paper") }),
          make("span", { text: row.year || "—" }),
          make("span", {
            className: `pill ${researchStatusTone(row.status)}`,
            text: researchStatusLabel(row.status),
          }),
          row.error ? make("small", { className: "matrix-row-error", text: row.error }) : null,
        ]);
        tr.append(paperCell);
        for (const column of columns) {
          const cell = row.cells?.[column.key] || { value: "", status: "queued", evidence: [] };
          const textarea = make("textarea", {
            className: "matrix-cell-input",
            attrs: {
              rows: "5",
              "aria-label": `${row.title} · ${column.name}`,
              placeholder: l("资料不足，可人工补充", "Insufficient evidence; add a manual note"),
            },
          });
          textarea.value = cell.value || "";
          const cellHead = make("div", { className: "matrix-cell-head" }, [
            make("span", {
              className: `pill ${matrixCellTone(cell.status)}`,
              text: matrixCellLabel(cell.status),
            }),
            cell.confidence ? make("span", { className: "mini-badge", text: l(`置信度 ${cell.confidence}`, `confidence ${cell.confidence}`) }) : null,
            cell.updatedBy === "user" ? make("span", { className: "mini-badge", text: l("人工", "human") }) : null,
          ]);
          const controls = make("div", { className: "matrix-cell-actions" });
          const save = make("button", {
            className: "lit-button ghost compact",
            attrs: { type: "button" },
            text: l("保存草稿", "Save draft"),
          });
          save.addEventListener("click", () => void saveMatrixCell(row, column, textarea, "unverified", save), { signal: lifecycle });
          const confirm = make("button", {
            className: "lit-button primary compact",
            attrs: { type: "button" },
            text: l("确认", "Confirm"),
          });
          confirm.addEventListener("click", () => void saveMatrixCell(row, column, textarea, "verified", confirm), { signal: lifecycle });
          const notApplicable = make("button", {
            className: "lit-button ghost compact",
            attrs: { type: "button" },
            text: l("不适用", "N/A"),
          });
          notApplicable.addEventListener("click", () => void saveMatrixCell(row, column, textarea, "not_applicable", notApplicable), { signal: lifecycle });
          controls.append(save, confirm, notApplicable);
          const evidence = cell.evidence || [];
          const evidenceNodes = [];
          if (cell.note) evidenceNodes.push(make("p", { className: "matrix-cell-note", text: cell.note }));
          if (evidence.length) {
            const details = make("details", { className: "matrix-evidence" });
            details.append(make("summary", { text: l(`${evidence.length} 条原文证据`, `${evidence.length} source passages`) }));
            for (const item of evidence) {
              const page = item.pageStart
                ? `p.${item.pageStart}${item.pageEnd && item.pageEnd !== item.pageStart ? `-${item.pageEnd}` : ""}`
                : l("无页码", "no page");
              details.append(
                make("div", { className: "matrix-evidence-item" }, [
                  make("strong", { text: [page, item.section, item.subsection].filter(Boolean).join(" · ") }),
                  make("blockquote", { text: truncate(item.quote || "", 900) }),
                ]),
              );
            }
            evidenceNodes.push(details);
          }
          const td = make("td", { className: "matrix-cell" }, [
            cellHead,
            textarea,
            controls,
            ...evidenceNodes,
          ]);
          tr.append(td);
        }
        tbody.append(tr);
      }
      table.append(thead, tbody);
      tableWrap.append(table);
      matrixResult.append(tableWrap);
    }
  }

  const onHostAbort = () => internalController.abort();
  if (context.signal) {
    if (context.signal.aborted) internalController.abort();
    else context.signal.addEventListener("abort", onHostAbort, { once: true });
  }

  void selectTab("overview");
  void loadOverview();

  return {
    dispose() {
      disposed = true;
      internalController.abort();
      context.signal?.removeEventListener("abort", onHostAbort);
      root.replaceChildren();
    },
  };
}
