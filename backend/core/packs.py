"""Alert Pack loader for open source PaaS & Infrastructure YAML packs."""

from __future__ import annotations

from typing import Any

import yaml

from backend.core.config import ROOT_DIR

PACKS_DIR = ROOT_DIR / "packs"


def list_alert_packs() -> list[dict[str, Any]]:
    """Load all YAML alert packs from the packs/ directory."""
    packs: list[dict[str, Any]] = []
    if not PACKS_DIR.is_dir():
        return packs
    for path in sorted(PACKS_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not raw.get("id"):
            continue
        raw["_file"] = path.name
        packs.append(raw)
    return packs


def get_alert_pack(pack_id: str) -> dict[str, Any] | None:
    for pack in list_alert_packs():
        if pack["id"] == pack_id:
            return pack
    return None
