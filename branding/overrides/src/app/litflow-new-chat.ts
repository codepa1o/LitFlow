"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import "./litflow-new-chat.css";

// 只标记欢迎说明，沿用原有标题、侧栏、输入组件、快捷栏和全部交互。
const introductions = new Set([
  "欢迎使用 LitFlow，查找文献、分析数据，探索你的研究问题。",
  "Welcome to LitFlow. Find papers, analyze data, and explore your research questions.",
]);

function findIntroduction() {
  const candidates = document.querySelectorAll<HTMLElement>("p, div, span");
  return Array.from(candidates).reverse().find(element =>
    introductions.has(element.textContent?.trim() || "") &&
    !element.closest("aside, nav, [role=dialog], form, [contenteditable]") &&
    !element.querySelector("button, a, input, textarea, select, [contenteditable]") &&
    element.getClientRects().length > 0,
  );
}

export default function LitFlowNewChat() {
  const pathname = usePathname();
  useEffect(() => {
    if (!pathname?.match(/\/workspace\/chats\/new\/?$/)) return;
    let current: HTMLElement | undefined;
    const sync = () => {
      if (current?.isConnected && introductions.has(current.textContent?.trim() || "")) return;
      current?.classList.remove("lf-chat-intro");
      current = findIntroduction();
      current?.classList.add("lf-chat-intro");
    };
    // 欢迎区可能在模型配置加载完成后才出现，或因切换语言重新渲染。
    const observer = new MutationObserver(sync);
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    sync();
    return () => {
      observer.disconnect();
      current?.classList.remove("lf-chat-intro");
    };
  }, [pathname]);
  return null;
}
