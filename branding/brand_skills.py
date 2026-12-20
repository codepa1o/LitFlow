"""Rewrite product names in LitFlow's vendored skill prompts and scripts."""

from __future__ import annotations

import re
import sys
from pathlib import Path

BRAND = "LitFlow"
TOKEN = re.compile(r"(?<![A-Za-z0-9_])(?:DeerFlow|Deerflow)(?![A-Za-z0-9_])")


def brand_text(text: str) -> str:
    text = re.sub(r"🦌\s*(?:DeerFlow|Deerflow|LitFlow)", BRAND, text)
    text = re.sub(
        r"(\\[nrt])(?:DeerFlow|Deerflow)(?![A-Za-z0-9_])",
        lambda match: f"{match.group(1)}{BRAND}",
        text,
    )
    text = text.replace(
        "https://deerflow.tech",
        "https://github.com/codepa1o/LitFlow",
    )
    text = text.replace(
        "http://deerflow.tech",
        "https://github.com/codepa1o/LitFlow",
    )
    return TOKEN.sub(BRAND, text)


def main() -> int:
    skills_root = Path(sys.argv[1] if len(sys.argv) > 1 else "/app/skills")
    changed = 0
    for path in sorted(skills_root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        try:
            original = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        updated = brand_text(original)
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    print(f"[litflow-brand] branded {changed} skill files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
