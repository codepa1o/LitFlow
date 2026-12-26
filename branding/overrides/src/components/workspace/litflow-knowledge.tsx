"use client";

import {
  AlertCircleIcon,
  BookOpenTextIcon,
  ExternalLinkIcon,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { fetch } from "@/core/api/fetcher";
import { getBackendBaseURL } from "@/core/config";
import { useI18n } from "@/core/i18n/hooks";
import { cn } from "@/lib/utils";

export const LITFLOW_KNOWLEDGE_MODE_KEY = "litflow_knowledge_mode";

const STORAGE_PREFIX = "litflow.knowledge-base.v1";

type KnowledgeStatusState = "idle" | "checking" | "ready" | "empty" | "error";

export type LitFlowKnowledgeStatus = {
  state: KnowledgeStatusState;
  indexed: number;
  total: number;
};

export type LitFlowKnowledgeMode = {
  enabled: boolean;
  status: LitFlowKnowledgeStatus;
  setEnabled: (enabled: boolean) => Promise<void>;
  refreshStatus: () => Promise<void>;
};

const EMPTY_STATUS: LitFlowKnowledgeStatus = {
  state: "idle",
  indexed: 0,
  total: 0,
};

function knowledgeStorageKey(userId: string | undefined, threadId: string) {
  return `${STORAGE_PREFIX}:${userId ?? "anonymous"}:${threadId}`;
}

export function useLitFlowKnowledgeMode(
  threadId: string,
  userId?: string,
  isNewThread = false,
): LitFlowKnowledgeMode {
  const key = useMemo(
    () => knowledgeStorageKey(userId, threadId),
    [threadId, userId],
  );
  const [enabled, setEnabledState] = useState(false);
  const [status, setStatus] = useState<LitFlowKnowledgeStatus>(EMPTY_STATUS);
  const requestIdRef = useRef(0);
  const enabledRef = useRef(false);
  const previousRef = useRef<{ key: string; isNew: boolean } | null>(null);

  const refreshStatus = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    setStatus((current) => ({ ...current, state: "checking" }));
    try {
      const response = await fetch(
        `${getBackendBaseURL()}/api/plugins/research.literature/actions/rag_status`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scope: "all" }),
        },
      );
      if (!response.ok) {
        throw new Error(`Knowledge status unavailable (${response.status})`);
      }
      const data = (await response.json()) as {
        accessiblePapers?: number;
        summary?: {
          totalPapers?: number;
          counts?: { indexed?: number };
        };
      };
      if (requestId !== requestIdRef.current) return;
      const indexed = Number(data.summary?.counts?.indexed ?? 0);
      const total = Number(
        data.accessiblePapers ?? data.summary?.totalPapers ?? 0,
      );
      setStatus({
        state: indexed > 0 ? "ready" : "empty",
        indexed,
        total,
      });
    } catch {
      if (requestId !== requestIdRef.current) return;
      setStatus({ state: "error", indexed: 0, total: 0 });
    }
  }, []);

  useEffect(() => {
    requestIdRef.current += 1;
    const previous = previousRef.current;
    previousRef.current = { key, isNew: isNewThread };
    let restored = false;
    if (typeof window !== "undefined") {
      try {
        if (previous?.isNew && !isNewThread && previous.key !== key) {
          restored = enabledRef.current;
          window.localStorage.setItem(key, String(restored));
          window.localStorage.removeItem(previous.key);
        } else {
          restored = window.localStorage.getItem(key) === "true";
        }
      } catch {
        restored =
          previous?.isNew && !isNewThread ? enabledRef.current : false;
      }
    }
    enabledRef.current = restored;
    setEnabledState(restored);
    setStatus(EMPTY_STATUS);
    if (restored) void refreshStatus();
  }, [key, isNewThread, refreshStatus]);

  const setEnabled = useCallback(
    async (nextEnabled: boolean) => {
      enabledRef.current = nextEnabled;
      setEnabledState(nextEnabled);
      if (typeof window !== "undefined") {
        try {
          window.localStorage.setItem(key, String(nextEnabled));
        } catch {
          // 浏览器禁用本地存储时仍保持当前会话内可用。
        }
      }
      if (nextEnabled) {
        await refreshStatus();
      } else {
        requestIdRef.current += 1;
        setStatus(EMPTY_STATUS);
      }
    },
    [key, refreshStatus],
  );

  return { enabled, status, setEnabled, refreshStatus };
}

export function LitFlowKnowledgeControl({
  mode,
  disabled = false,
}: {
  mode: LitFlowKnowledgeMode;
  disabled?: boolean;
}) {
  const { locale } = useI18n();
  const zh = locale.toLowerCase().startsWith("zh");
  const { enabled, status } = mode;
  const checking = enabled && status.state === "checking";
  const title = enabled
    ? zh
      ? `知识库已开启${status.state === "ready" ? `，已索引 ${status.indexed}/${status.total}` : ""}`
      : `Knowledge base enabled${status.state === "ready" ? `, indexed ${status.indexed}/${status.total}` : ""}`
    : zh
      ? "使用当前文献库和公共池回答"
      : "Answer from the current library and public pool";

  return (
    <>
      <button
        aria-busy={checking}
        aria-label={zh ? "知识库" : "Knowledge base"}
        aria-pressed={enabled}
        className={cn(
          "text-muted-foreground hover:bg-accent hover:text-foreground inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-transparent outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)] disabled:pointer-events-none disabled:opacity-50",
          enabled &&
            "border-primary/25 bg-primary/10 text-primary hover:bg-primary/15 hover:text-primary",
        )}
        data-testid="litflow-knowledge-toggle"
        disabled={disabled}
        onClick={() => void mode.setEnabled(!enabled)}
        title={title}
        type="button"
      >
        <BookOpenTextIcon className="size-3.5" />
      </button>
      {enabled && status.state === "empty" && (
        <a
          className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-amber-500/30 bg-amber-500/10 px-2 text-xs font-medium text-amber-700 hover:underline dark:text-amber-300"
          href="/workspace/extensions/research.literature/workbench"
          title={
            zh
              ? "当前可访问范围没有已索引论文，前往文献知识图谱建立索引"
              : "No indexed papers are available. Open the literature workbench to build the index."
          }
        >
          <AlertCircleIcon className="size-3.5" />
          {zh ? "暂无索引 · 去建立" : "No index · Set up"}
        </a>
      )}
      {enabled && status.state === "error" && (
        <span className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-amber-500/30 bg-amber-500/10 px-2 text-xs font-medium text-amber-700 dark:text-amber-300">
          <AlertCircleIcon className="size-3.5" />
          {zh ? "索引状态不可用" : "Index status unavailable"}
        </span>
      )}
    </>
  );
}

type LitFlowRagEvidenceItem = {
  refId?: string;
  title?: string;
  authors?: string;
  year?: number | null;
  venue?: string;
  url?: string;
  pdfUrl?: string;
  doi?: string;
  pageStart?: number | null;
  pageEnd?: number | null;
  section?: string;
  subsection?: string;
  quote?: string;
};

type LitFlowRagMetadata = {
  enabled?: boolean;
  used?: boolean;
  query?: string;
  evidence?: LitFlowRagEvidenceItem[];
  evidenceCount?: number;
  degraded?: boolean;
  degradedReasons?: string[];
  citedRefIds?: string[];
  invalidCitations?: string[];
  citationStatus?: string;
  indexingRequired?: boolean;
};

function safeSourceUrl(item: LitFlowRagEvidenceItem): string | null {
  for (const candidate of [item.url, item.pdfUrl]) {
    if (typeof candidate === "string" && /^https?:\/\//i.test(candidate)) {
      return candidate;
    }
  }
  if (typeof item.doi === "string" && item.doi.trim()) {
    return `https://doi.org/${encodeURIComponent(item.doi.trim())}`;
  }
  return null;
}

function pageLabel(item: LitFlowRagEvidenceItem, zh: boolean): string {
  const start = item.pageStart;
  const end = item.pageEnd;
  if (!start) return zh ? "摘要 / 无页码" : "Abstract / no page";
  if (end && end !== start) {
    return zh ? `第 ${start}-${end} 页` : `pp. ${start}-${end}`;
  }
  return zh ? `第 ${start} 页` : `p. ${start}`;
}

export function LitFlowRagEvidence({ message }: { message: { additional_kwargs?: Record<string, unknown> } }) {
  const { locale } = useI18n();
  const zh = locale.toLowerCase().startsWith("zh");
  const raw = message.additional_kwargs?.litflow_rag;
  if (!raw || typeof raw !== "object") return null;
  const metadata = raw as LitFlowRagMetadata;
  if (metadata.enabled !== true) return null;

  const evidence = Array.isArray(metadata.evidence) ? metadata.evidence : [];
  const invalid = Array.isArray(metadata.invalidCitations)
    ? metadata.invalidCitations.filter((item): item is string => typeof item === "string")
    : [];
  const reasons = Array.isArray(metadata.degradedReasons)
    ? metadata.degradedReasons
    : [];
  const warnings: string[] = [];
  if (!evidence.length) {
    warnings.push(
      metadata.indexingRequired
        ? zh
          ? "本次没有检索到可用论文证据。如果文献尚未建立索引，请先在文献工作台建立索引。"
          : "No usable paper evidence was retrieved. If the library is not indexed yet, build an index in the literature workbench first."
        : reasons.includes("rag_service_unavailable")
          ? zh
            ? "知识库检索服务暂不可用，本次未获得论文证据。"
            : "Knowledge retrieval was unavailable, so no paper evidence was attached."
          : zh
            ? "本次没有检索到可访问的论文证据。"
            : "No accessible paper evidence matched this question.",
    );
  }
  if (invalid.length) {
    warnings.push(
      zh
        ? `后端已移除无效引用：${invalid.join("、")}`
        : `Invalid citations removed by the server: ${invalid.join(", ")}`,
    );
  }
  if (metadata.citationStatus === "missing") {
    warnings.push(
      zh
        ? "模型未保留有效的 [E#] 引用，请以证据卡片为准。"
        : "The answer did not retain a valid [E#] citation; use the evidence cards below.",
    );
  }

  return (
    <details
      className="not-prose border-border/60 bg-muted/20 mt-2 rounded-lg border text-xs"
      data-testid="litflow-rag-evidence"
    >
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 px-3 py-2 font-medium">
        <BookOpenTextIcon className="size-3.5" />
        <span>
          {zh
            ? `知识库证据 · ${evidence.length} 条`
            : `Knowledge evidence · ${evidence.length}`}
        </span>
        {metadata.degraded && (
          <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] text-amber-700 dark:text-amber-300">
            {zh ? "降级" : "Degraded"}
          </span>
        )}
      </summary>
      <div className="border-border/60 space-y-3 border-t p-3">
        {warnings.map((warning) => (
          <p
            className="border-amber-500/30 bg-amber-500/10 rounded-md border px-2.5 py-2 text-amber-800 dark:text-amber-200"
            key={warning}
          >
            {warning}
          </p>
        ))}
        {evidence.map((item, index) => {
          const sourceUrl = safeSourceUrl(item);
          const section = [item.section, item.subsection]
            .filter(Boolean)
            .join(" · ");
          const meta = [item.authors, item.year, item.venue]
            .filter(Boolean)
            .join(" · ");
          return (
            <article
              className="bg-background/70 border-border/60 space-y-2 rounded-lg border p-3"
              key={`${item.refId ?? index}-${item.doi ?? item.title ?? index}`}
            >
              <div className="flex flex-wrap items-start gap-2">
                <span className="bg-primary/10 text-primary inline-flex shrink-0 items-center rounded-full px-2 py-0.5 font-mono text-[11px] font-semibold">
                  {item.refId || `E${index + 1}`}
                </span>
                <strong className="min-w-0 flex-1 break-words">
                  {item.title || (zh ? "未命名论文" : "Untitled paper")}
                </strong>
                <span className="text-muted-foreground shrink-0">
                  {pageLabel(item, zh)}
                </span>
              </div>
              {meta && <p className="text-muted-foreground break-words">{meta}</p>}
              {section && <p className="text-muted-foreground">{section}</p>}
              <blockquote className="border-primary/30 max-h-72 overflow-auto border-l-2 pl-3 leading-relaxed break-words whitespace-pre-wrap">
                {item.quote}
              </blockquote>
              {sourceUrl && (
                <a
                  className="text-primary inline-flex items-center gap-1 hover:underline"
                  href={sourceUrl}
                  rel="noopener noreferrer"
                  target="_blank"
                >
                  <ExternalLinkIcon className="size-3" />
                  {zh ? "打开原文来源" : "Open source"}
                </a>
              )}
            </article>
          );
        })}
      </div>
    </details>
  );
}
