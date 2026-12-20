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

    print(f"[litflow-brand] branded {changed} backend files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
