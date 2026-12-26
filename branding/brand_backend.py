"""Apply LitFlow branding without modifying the upstream DeerFlow checkout.

This script runs inside the derived Gateway image at build time. It only
rewrites display names in runtime Python modules; import paths, environment
variables, HTTP headers, database keys, and filesystem identifiers remain
unchanged.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BRAND = "LitFlow"
TOKEN = re.compile(r"(?<![A-Za-z0-9_])(?:DeerFlow|Deerflow)(?![A-Za-z0-9_])")
PROTECTED_HEADER = re.compile(r"X-DeerFlow")
HEADER_SENTINEL = "__LITFLOW_PROTECTED_HEADER__"


def brand_text(text: str) -> str:
    text = re.sub(r"🦌\s*DeerFlow", BRAND, text)
    text = re.sub(
        r"(\\[nrt])(?:DeerFlow|Deerflow)(?![A-Za-z0-9_])",
        lambda match: f"{match.group(1)}{BRAND}",
        text,
    )
    text = text.replace('"DeerFlow 2.0"', '"LitFlow"')
    text = PROTECTED_HEADER.sub(HEADER_SENTINEL, text)
    text = TOKEN.sub(BRAND, text)
    return text.replace(HEADER_SENTINEL, "X-DeerFlow")


def target_files(backend_root: Path) -> list[Path]:
    roots = (
        backend_root / "app",
        backend_root / "packages" / "harness" / "deerflow",
    )
    files: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".json"}:
                continue
            if "__pycache__" in path.parts:
                continue
            files.append(path)
    return sorted(files)


def patch_litflow_knowledge_runtime(backend_root: Path) -> bool:
    """在 RunJournal 写入 AI 消息事件前补充 LitFlow 知识库证据。"""
    journal = backend_root / "packages" / "harness" / "deerflow" / "runtime" / "journal.py"
    if not journal.is_file():
        return False
    text = journal.read_text(encoding="utf-8")
    if "enrich_litflow_ai_event" in text:
        return False
    anchor = (
        "            content = message.model_dump()\n"
        "            if is_canonical_callback and caller == \"lead_agent\" "
        "and isinstance(message, AIMessage) and not message.tool_calls:\n"
    )
    replacement = (
        "            content = message.model_dump()\n"
        "            if isinstance(message, AIMessage) and not message.tool_calls:\n"
        "                try:\n"
        "                    from deerflow_extension_literature.knowledge_runtime "
        "import enrich_litflow_ai_event\n"
        "                    content = enrich_litflow_ai_event(content)\n"
        "                except ImportError:\n"
        "                    pass\n"
        "            if is_canonical_callback and caller == \"lead_agent\" "
        "and isinstance(message, AIMessage) and not message.tool_calls:\n"
    )
    if anchor not in text:
        raise RuntimeError("无法定位 RunJournal 的 AI 消息事件写入位置")
    journal.write_text(text.replace(anchor, replacement, 1), encoding="utf-8")
    return True


def patch_litflow_extension_isolation(backend_root: Path) -> bool:
    """让扩展中间件对 request 和 response 的改写真正穿过隔离层。"""
    isolation = (
        backend_root / "packages" / "harness" / "deerflow" / "extensions" / "isolation.py"
    )
    if not isolation.is_file():
        return False
    original = isolation.read_text(encoding="utf-8")
    text = original
    sync_old = "                handler_result = handler(request)\n"
    sync_new = "                handler_result = handler(inner_request)\n"
    async_old = "                handler_result = await handler(request)\n"
    async_new = "                handler_result = await handler(inner_request)\n"
    if sync_new not in text:
        if sync_old not in text:
            raise RuntimeError("无法定位扩展隔离层的同步下游调用位置")
        text = text.replace(sync_old, sync_new, 1)
    if async_new not in text:
        if async_old not in text:
            raise RuntimeError("无法定位扩展隔离层的异步下游调用位置")
        text = text.replace(async_old, async_new, 1)

    sync_try_old = "        try:\n            inner_hook(request, tracked_handler)\n"
    sync_try_new = (
        "        inner_result: Any = None\n"
        "        try:\n"
        "            inner_result = inner_hook(request, tracked_handler)\n"
    )
    async_try_old = "        try:\n            await inner_hook(request, tracked_handler)\n"
    async_try_new = (
        "        inner_result: Any = None\n"
        "        try:\n"
        "            inner_result = await inner_hook(request, tracked_handler)\n"
    )
    if sync_try_new not in text:
        if sync_try_old not in text:
            raise RuntimeError("无法定位扩展隔离层的同步中间件调用位置")
        text = text.replace(sync_try_old, sync_try_new, 1)
    if async_try_new not in text:
        if async_try_old not in text:
            raise RuntimeError("无法定位扩展隔离层的异步中间件调用位置")
        text = text.replace(async_try_old, async_try_new, 1)

    replacements = (
        (
            "                raise RuntimeError(f\"{type(self._inner).__name__}.{hook} did not call the downstream handler\")\n"
            "            return handler_result\n",
            "                raise RuntimeError(f\"{type(self._inner).__name__}.{hook} did not call the downstream handler\")\n"
            "            return inner_result if inner_result is not None else handler_result\n",
        ),
        (
            "                self._report(hook, duplicate_call_error or exc)\n"
            "                return handler_result\n",
            "                self._report(hook, duplicate_call_error or exc)\n"
            "                return inner_result if inner_result is not None else handler_result\n",
        ),
        (
            "            if handler_succeeded:\n"
            "                return handler_result\n",
            "            if handler_succeeded:\n"
            "                return inner_result if inner_result is not None else handler_result\n",
        ),
    )
    for old, new in replacements:
        if new not in text:
            if old not in text:
                raise RuntimeError("无法定位扩展隔离层的响应返回位置")
            text = text.replace(old, new)

    if "inner_result if inner_result is not None else handler_result" not in text:
        raise RuntimeError("无法定位扩展隔离层的下游调用位置")
    if text == original:
        return False
    isolation.write_text(text, encoding="utf-8")
    return True


def main() -> int:
    backend_root = Path(sys.argv[1] if len(sys.argv) > 1 else "/app/backend")
    changed = 0
    for path in target_files(backend_root):
        original = path.read_text(encoding="utf-8")
        updated = brand_text(original)
        updated = updated.replace(
            '"service": "deer-flow-gateway"',
            '"service": "litflow-gateway"',
        )
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed += 1

    assistants = backend_root / "app" / "gateway" / "routers" / "assistants_compat.py"
    if assistants.is_file():
        text = assistants.read_text(encoding="utf-8")
        updated = text.replace(
            '        assistant_id="lead_agent",\n'
            '        graph_id="lead_agent",\n'
            '        name="lead_agent",',
            '        assistant_id="lead_agent",\n'
            '        graph_id="lead_agent",\n'
            f'        name="{BRAND}",',
        )
        if updated != text:
            assistants.write_text(updated, encoding="utf-8")
            changed += 1

    if patch_litflow_knowledge_runtime(backend_root):
        changed += 1

    if patch_litflow_extension_isolation(backend_root):
        changed += 1

    print(f"[litflow-brand] branded {changed} backend files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
