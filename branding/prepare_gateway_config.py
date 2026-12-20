"""Seed the LitFlow plugin entry into the runtime-deerflow config copy."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

PLUGIN_ENTRY = {
    "name": "literature",
    "package": "deerflow-extension-literature",
    "use": "deerflow_extension_literature:install",
    "enabled": True,
    "required": False,
    "config": {},
}


def matches_literature(plugin: Any) -> bool:
    if not isinstance(plugin, dict):
        return False
    return (
        plugin.get("use") == PLUGIN_ENTRY["use"]
        or plugin.get("package") == PLUGIN_ENTRY["package"]
    )


def main() -> int:
    config_path = Path(sys.argv[1] if len(sys.argv) > 1 else "/app/backend/config.yaml")
    text = config_path.read_text(encoding="utf-8")
    config = yaml.safe_load(text) or {}
    if not isinstance(config, dict):
        raise SystemExit(f"Invalid LitFlow gateway config: {config_path}")

    plugins = config.get("plugins")
    if plugins is None:
        plugins = []
    if not isinstance(plugins, list):
        raise SystemExit("Invalid plugins section in LitFlow gateway config")

    existing = next((plugin for plugin in plugins if matches_literature(plugin)), None)
    if existing is None:
        plugins.append(dict(PLUGIN_ENTRY))
        config["plugins"] = plugins
        config_path.write_text(
            yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        print("[litflow-brand] added literature plugin to runtime config")
        return 0

    if existing.get("enabled") is not True:
        existing["enabled"] = True
        config["plugins"] = plugins
        config_path.write_text(
            yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        print("[litflow-brand] enabled literature plugin in runtime config")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
