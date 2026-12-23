"""Dashboard template library loader for AWS, Azure, GCP, Prometheus/K8s, and Zabbix."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from backend.core.config import ROOT_DIR

TEMPLATES_DIR = ROOT_DIR / "templates" / "dashboards"


@lru_cache(maxsize=1)
def _load_all_templates() -> tuple[dict[str, Any], ...]:
    items: list[dict[str, Any]] = []
    if not TEMPLATES_DIR.is_dir():
        return ()
    for path in sorted(TEMPLATES_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        provider = str(raw.get("provider") or path.stem).strip().lower()
        ds_type = str(raw.get("datasource_type") or "prometheus").strip()
        default_ds = str(raw.get("default_datasource") or "prometheus-prod").strip()
        for tpl in raw.get("templates") or []:
            if not tpl.get("id"):
                continue
            entry = dict(tpl)
            entry["provider"] = provider
            entry["datasource_type"] = str(tpl.get("datasource_type") or ds_type)
            entry["default_datasource"] = str(tpl.get("default_datasource") or default_ds)
            items.append(entry)
    return tuple(items)


def list_dashboard_templates(provider: str = "", category: str = "") -> list[dict[str, Any]]:
    """Return dashboard templates, optionally filtered by provider and/or category."""
    prov_filter = provider.strip().lower()
    cat_filter = category.strip().lower()
    result: list[dict[str, Any]] = []
    for tpl in _load_all_templates():
        if prov_filter and tpl["provider"] != prov_filter:
            continue
        if cat_filter and str(tpl.get("category", "")).lower() != cat_filter:
            continue
        result.append(dict(tpl))
    return result


def get_dashboard_template(template_id: str) -> dict[str, Any] | None:
    key = template_id.strip().lower()
    for tpl in _load_all_templates():
        if tpl["id"].lower() == key:
            return dict(tpl)
    return None


def materialize_template_panels(
    template: dict[str, Any],
    service: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Expand a declarative dashboard template into 4 KPI stat panels + 4 timeseries panels + default alerts."""
    panels_spec: list[dict[str, Any]] = []

    # Row 1: 4 KPI stat panels (w:6, h:4 -> 24 columns)
    for idx, kpi in enumerate(list(template.get("kpis") or [])[:4]):
        spec_item: dict[str, Any] = {
            "title": f"{service} — {kpi['title']}",
            "type": "stat",
            "unit": str(kpi.get("unit", "short")),
            "expr": str(kpi["expr"]).replace("{{service}}", service),
            "gridPos": {"h": 4, "w": 6, "x": idx * 6, "y": 0},
        }
        if kpi.get("thresholds"):
            spec_item["thresholds"] = list(kpi["thresholds"])
        panels_spec.append(spec_item)

    # Row 2 & 3: 4 Timeseries panels (2x2 of w:12, h:8 -> 24 columns)
    chart_positions = [
        {"h": 8, "w": 12, "x": 0, "y": 4},
        {"h": 8, "w": 12, "x": 12, "y": 4},
        {"h": 8, "w": 12, "x": 0, "y": 12},
        {"h": 8, "w": 12, "x": 12, "y": 12},
    ]
    for idx, chart in enumerate(list(template.get("charts") or [])[:4]):
        panels_spec.append(
            {
                "title": f"{service} — {chart['title']}",
                "type": "timeseries",
                "unit": str(chart.get("unit", "short")),
                "expr": str(chart["expr"]).replace("{{service}}", service),
                "gridPos": chart_positions[idx],
            }
        )

    alerts_spec: list[dict[str, Any]] = []
    for alr in template.get("default_alerts") or []:
        panel_id = int(alr.get("panel_id", 5))
        expr = panels_spec[panel_id - 1]["expr"] if 1 <= panel_id <= len(panels_spec) else "up == 0"
        alerts_spec.append(
            {
                "name": str(alr["name"]).replace("{{service}}", service),
                "panel_id": panel_id,
                "expr": expr,
                "threshold": float(alr.get("threshold", 80)),
                "for": str(alr.get("for", "5m")),
                "severity": str(alr.get("severity", "warning")),
                "summary": str(alr.get("summary", alr["name"])).replace("{{service}}", service),
            }
        )

    return panels_spec, alerts_spec
