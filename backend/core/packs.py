"""Alert Pack loader for open source provider Alert Packs (AWS, Azure, GCP, Prometheus/K8s, Zabbix)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from backend.core.config import ROOT_DIR

PACKS_DIR = ROOT_DIR / "packs"


@lru_cache(maxsize=1)
def _load_all_packs() -> tuple[dict[str, Any], ...]:
    packs: list[dict[str, Any]] = []
    if not PACKS_DIR.is_dir():
        return ()
    for path in sorted(PACKS_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(raw.get("packs"), list):
            provider = str(raw.get("provider") or path.stem).strip().lower()
            ds_type = str(raw.get("datasource_type") or "prometheus").strip()
            default_ds = str(raw.get("default_datasource") or "prometheus-prod").strip()
            for item in raw["packs"]:
                if not item.get("id"):
                    continue
                entry = dict(item)
                entry["provider"] = provider
                entry["datasource_type"] = str(item.get("datasource_type") or ds_type)
                entry["default_datasource"] = str(item.get("default_datasource") or default_ds)
                entry["_file"] = path.name
                packs.append(entry)
        elif raw.get("id"):
            entry = dict(raw)
            entry.setdefault("provider", "custom")
            entry["_file"] = path.name
            packs.append(entry)
    return tuple(packs)


def list_alert_packs(provider: str = "", category: str = "") -> list[dict[str, Any]]:
    """Return Alert Packs, optionally filtered by provider and/or category."""
    prov_filter = provider.strip().lower()
    cat_filter = category.strip().lower()
    result: list[dict[str, Any]] = []
    for pack in _load_all_packs():
        if prov_filter and pack.get("provider", "").lower() != prov_filter:
            continue
        if cat_filter and str(pack.get("category", "")).lower() != cat_filter:
            continue
        result.append(dict(pack))
    return result


def get_alert_pack(pack_id: str) -> dict[str, Any] | None:
    key = pack_id.strip().lower()
    for pack in _load_all_packs():
        if pack["id"].lower() == key:
            return dict(pack)
    return None
