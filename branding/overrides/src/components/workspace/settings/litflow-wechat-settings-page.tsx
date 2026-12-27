"use client";

import {
  CheckCircle2Icon,
  LoaderCircleIcon,
  MessageCircleIcon,
  RefreshCwIcon,
  ShieldCheckIcon,
  SmartphoneIcon,
  UnplugIcon,
} from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fetch } from "@/core/api/fetcher";
import { getBackendBaseURL } from "@/core/config";
import { useI18n } from "@/core/i18n/hooks";

type Binding = {
  id: string;
  status: "connected" | "expired" | "failed";
  ilink_bot_id: string;
  last_error: string;
  last_message_at: string | null;
};

type WechatStatus = {
  enabled: boolean;
  configured: boolean;
  binding: Binding | null;
  worker_connected?: boolean;
  service_error?: string;
};

type QrSession = {
  id: string;
  status:
    | "pending"
    | "scanned"
    | "verification_required"
    | "confirmed"
    | "expired"
    | "failed";
  qrcode_content: string;
  expires_in: number;
  error:
    | "network"
    | "invalid_response"
    | "verification_rejected"
    | "verification_blocked"
    | "already_bound"
    | null;
};

const ACTIVE_STATUSES = new Set([
  "pending",
  "scanned",
  "verification_required",
]);

async function wechatRequest<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(
    `${getBackendBaseURL()}/api/litflow/wechat${path}`,
    init,
  );
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      detail?: unknown;
    } | null;
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : `微信服务请求失败（${response.status}）`;
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function LitFlowWechatSettingsPage() {
  const { locale } = useI18n();
  const zh = locale.startsWith("zh");
  const [status, setStatus] = useState<WechatStatus | null>(null);
  const [session, setSession] = useState<QrSession | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [verifyCode, setVerifyCode] = useState("");
  const [error, setError] = useState("");
  const activeSession = useRef<QrSession | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      const next = await wechatRequest<WechatStatus>("/status");
      setStatus(next);
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  useEffect(() => {
    activeSession.current = session;
  }, [session]);

  useEffect(() => {
    return () => {
      const current = activeSession.current;
      if (current && ACTIVE_STATUSES.has(current.status)) {
        void wechatRequest(`/qr/${encodeURIComponent(current.id)}`, {
          method: "DELETE",
        }).catch(() => undefined);
      }
    };
  }, []);

  useEffect(() => {
    if (
      !session ||
      !ACTIVE_STATUSES.has(session.status) ||
      session.status === "verification_required"
    ) {
      return;
    }
    let stopped = false;
    const timer = window.setTimeout(async () => {
      try {
        const next = await wechatRequest<QrSession>(
          `/qr/${encodeURIComponent(session.id)}/poll`,
          { method: "POST" },
        );
        if (stopped) return;
        setSession(next);
        if (next.status === "confirmed") {
          toast.success(zh ? "微信个人机器人绑定成功" : "WeChat bot connected");
          setSession(null);
          setVerifyCode("");
          await loadStatus();
        }
      } catch (cause) {
        if (!stopped) {
          setError(cause instanceof Error ? cause.message : String(cause));
        }
      }
    }, 1500);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [loadStatus, session, zh]);

  const startBinding = async () => {
    setBusy(true);
    setError("");
    try {
      const next = await wechatRequest<QrSession>("/qr", {
        method: "POST",
      });
      setSession(next);
      setVerifyCode("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  };

  const submitVerifyCode = async () => {
    if (!session || !/^[0-9]{1,16}$/.test(verifyCode)) return;
    setBusy(true);
    setError("");
    try {
      const next = await wechatRequest<QrSession>(
        `/qr/${encodeURIComponent(session.id)}/poll`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ verify_code: verifyCode }),
        },
      );
      setSession(next);
      setVerifyCode("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  };

  const cancelBinding = async () => {
    const current = session;
    setSession(null);
    setVerifyCode("");
    if (current) {
      await wechatRequest(`/qr/${encodeURIComponent(current.id)}`, {
        method: "DELETE",
      }).catch(() => undefined);
    }
  };

  const disconnect = async () => {
    const confirmed = window.confirm(
      zh
        ? "解除绑定后，微信 ClawBot 将停止访问此 LitFlow 账号。是否继续？"
        : "Disconnect this WeChat ClawBot from your LitFlow account?",
    );
    if (!confirmed) return;
    setBusy(true);
    try {
      await wechatRequest("/connection", { method: "DELETE" });
      toast.success(zh ? "已解除微信绑定" : "WeChat disconnected");
      await loadStatus();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="text-muted-foreground flex items-center gap-2 py-12 text-sm">
        <LoaderCircleIcon className="size-4 animate-spin" />
        {zh ? "正在检查微信绑定状态…" : "Checking WeChat connection…"}
      </div>
    );
  }

  const unavailable = status && (!status.enabled || !status.configured);
  const unavailableMessage = status?.service_error
    ? status.service_error
    : zh
      ? "管理员需要先配置 WECHAT_CREDENTIALS_KEY 并重新构建、启动服务。"
      : "An administrator must configure WECHAT_CREDENTIALS_KEY and rebuild the services.";
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="flex items-center gap-2">
          <MessageCircleIcon className="size-5" />
          <h2 className="text-lg font-semibold">
            {zh ? "个人微信 ClawBot" : "Personal WeChat ClawBot"}
          </h2>
        </div>
        <p className="text-muted-foreground text-sm leading-6">
          {zh
            ? "扫码绑定后，微信会话列表会出现你的个人 ClawBot。聊天继续使用 LitFlow 当前模型、工具、记忆和文献库，历史记录按 LitFlow 用户隔离。"
            : "Scan to add your personal ClawBot to WeChat. Replies use LitFlow's current model, tools, memory, and literature library with per-user isolation."}
        </p>
      </div>

      {unavailable ? (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-4 text-sm">
          {unavailableMessage}
        </div>
      ) : null}

      {error ? (
        <div className="border-destructive/30 bg-destructive/5 text-destructive rounded-lg border p-3 text-sm">
          {error}
        </div>
      ) : null}

      {session && ACTIVE_STATUSES.has(session.status) ? (
        <div className="rounded-xl border p-5">
          <div className="flex flex-col gap-6 sm:flex-row">
            <div className="flex size-56 shrink-0 items-center justify-center rounded-lg border bg-white p-3">
              {session.qrcode_content ? (
                <QRCodeSVG value={session.qrcode_content} className="size-full" />
              ) : (
                <LoaderCircleIcon className="size-8 animate-spin" />
              )}
            </div>
            <div className="min-w-0 flex-1 space-y-3">
              <div className="flex items-center gap-2 font-medium">
                <SmartphoneIcon className="size-4" />
                {session.status === "verification_required"
                  ? zh
                    ? "输入手机上的数字验证码"
                    : "Enter the code shown in WeChat"
                  : session.status === "scanned"
                    ? zh
                      ? "已扫码，请在手机上确认"
                      : "Scanned. Confirm on your phone."
                  : zh
                    ? "使用微信扫描二维码"
                    : "Scan with WeChat"}
              </div>
              <p className="text-muted-foreground text-sm">
                {zh
                  ? "二维码约 3 分钟内有效。授权完成后，在微信中搜索“微信ClawBot”即可找到机器人。"
                  : "The QR code expires in about 3 minutes. After approval, search for WeChat ClawBot in WeChat."}
              </p>
              {session.status === "verification_required" ? (
                <div className="flex max-w-sm gap-2">
                  <Input
                    value={verifyCode}
                    onChange={(event) =>
                      setVerifyCode(event.target.value.replace(/\D/g, ""))
                    }
                    inputMode="numeric"
                    placeholder={zh ? "数字验证码" : "Numeric code"}
                  />
                  <Button
                    type="button"
                    disabled={busy || !verifyCode}
                    onClick={() => void submitVerifyCode()}
                  >
                    {busy ? (
                      <LoaderCircleIcon className="size-4 animate-spin" />
                    ) : null}
                    {zh ? "确认" : "Confirm"}
                  </Button>
                </div>
              ) : null}
              {session.error === "verification_rejected" ? (
                <p className="text-destructive text-sm">
                  {zh ? "验证码不正确，请重新输入。" : "Incorrect code."}
                </p>
              ) : null}
              {session.error === "already_bound" ? (
                <p className="text-destructive text-sm">
                  {zh
                    ? "该 ClawBot 已绑定到其他服务，请先在原服务中解绑。"
                    : "This ClawBot is already bound elsewhere."}
                </p>
              ) : null}
              <Button
                type="button"
                variant="outline"
                onClick={() => void cancelBinding()}
              >
                {zh ? "取消绑定" : "Cancel"}
              </Button>
            </div>
          </div>
        </div>
      ) : status?.binding ? (
        <div className="rounded-xl border p-5">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div className="space-y-2">
              <div className="flex items-center gap-2 font-medium">
                {status.binding.status === "connected" &&
                status.worker_connected ? (
                  <CheckCircle2Icon className="size-5 text-emerald-600" />
                ) : (
                  <RefreshCwIcon className="text-muted-foreground size-5" />
                )}
                {status.binding.status === "connected" &&
                status.worker_connected
                  ? zh
                    ? "个人 ClawBot 已连接"
                    : "Personal ClawBot connected"
                  : status.binding.status === "expired"
                    ? zh
                      ? "微信会话已失效"
                      : "WeChat session expired"
                    : zh
                      ? "连接正在恢复"
                      : "Connection is recovering"}
              </div>
              <div className="text-muted-foreground text-sm">
                {status.binding.ilink_bot_id
                  ? `Bot ID: ${status.binding.ilink_bot_id}`
                  : zh
                    ? "已保存个人 ClawBot 凭证"
                    : "Personal ClawBot credentials saved"}
              </div>
              {status.binding.last_error ? (
                <div className="text-destructive text-sm">
                  {status.binding.last_error}
                </div>
              ) : null}
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => void startBinding()}
              >
                <RefreshCwIcon className="size-4" />
                {zh ? "重新绑定" : "Reconnect"}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => void disconnect()}
              >
                <UnplugIcon className="size-4" />
                {zh ? "解除绑定" : "Disconnect"}
              </Button>
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-xl border p-5">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div className="flex items-start gap-3">
              <ShieldCheckIcon className="mt-0.5 size-5 text-emerald-600" />
              <div>
                <div className="font-medium">
                  {zh ? "尚未绑定个人微信" : "No personal WeChat connected"}
                </div>
                <p className="text-muted-foreground mt-1 text-sm">
                  {zh
                    ? "每个 LitFlow 用户绑定自己的 ClawBot，凭证加密保存，可随时解除。"
                    : "Each LitFlow user connects a personal ClawBot with encrypted credentials and can disconnect at any time."}
                </p>
              </div>
            </div>
            <Button
              type="button"
              disabled={busy || Boolean(unavailable)}
              onClick={() => void startBinding()}
            >
              {busy ? (
                <LoaderCircleIcon className="size-4 animate-spin" />
              ) : (
                <SmartphoneIcon className="size-4" />
              )}
              {zh ? "扫码绑定微信" : "Connect WeChat"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
