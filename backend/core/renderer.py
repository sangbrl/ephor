"""Grafana native artifact renderer: schemaVersion 42 dashboards, deterministic alert rules, remediation YAML, Terraform."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import yaml

from backend.core.config import GrafanaInstance
from backend.core.templates import get_dashboard_template, materialize_template_panels

NON_PROD_ENVIRONMENTS = {"staging", "dev", "development", "qa", "sandbox", "non-prod", "test"}


def deterministic_uid(prefix: str, *parts: str, max_len: int = 40) -> str:
    """Generate a stable, Grafana-compliant UID (<= 40 chars, [a-zA-Z0-9_-])."""
    joined = "::".join(p.strip().lower() for p in parts if p is not None)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
    safe_prefix = "".join(c if c.isalnum() or c in "-_" else "-" for c in prefix.lower()).strip("-")
    uid = f"{safe_prefix}-{digest}" if safe_prefix else digest
    return uid[:max_len]


def render_service(spec: dict[str, Any], instance: GrafanaInstance) -> dict[str, Any]:
    """Render a Service YAML spec into native Grafana schemaVersion 42 dashboard, alerting YAML, and Terraform."""
    service = str(spec.get("service", "unnamed-service")).strip()
    team = str(spec.get("team", "platform-sre")).strip().lower()
    folder = str(spec.get("folder") or instance.default_folder).strip()
    template_id = str(spec.get("template") or "k8s-workload").strip().lower()
    template = get_dashboard_template(template_id)

    datasource = str(
        spec.get("datasource")
        or (template["default_datasource"] if template else "")
        or (instance.allowed_datasources[0] if instance.allowed_datasources else "prometheus-prod")
    ).strip()
    datasource_type = str(
        spec.get("datasource_type")
        or (template["datasource_type"] if template else "prometheus")
    ).strip()
    env = str(spec.get("environment") or instance.environment).strip().lower()
    is_non_prod = env in NON_PROD_ENVIRONMENTS

    dash_uid = deterministic_uid(f"eph-{team}", instance.id, service)

    raw_tags = list(spec.get("tags") or [])
    required_tags = [
        f"team:{team}",
        f"env:{env}",
        "managed-by:ephor",
    ]
    if template:
        required_tags.append(f"template:{template['id']}")
    tags = list(dict.fromkeys(required_tags + [str(t) for t in raw_tags if t]))

    panels_spec = list(spec.get("panels") or [])
    template_alerts: list[dict[str, Any]] = []
    if not panels_spec and template is not None:
        panels_spec, template_alerts = materialize_template_panels(template, service)
    if not panels_spec:
        rps_expr = f'sum(rate(http_requests_total{{service="{service}"}}[5m]))'
        err_expr = (
            f'100 * sum(rate(http_requests_total{{service="{service}",status=~"5.."}}[5m])) '
            f'/ clamp_min(sum(rate(http_requests_total{{service="{service}"}}[5m])), 1)'
        )
        avail_expr = f"100 - ({err_expr})"
        p95_expr = (
            f'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{{service="{service}"}}[5m])) by (le))'
        )
        sat_expr = (
            f'100 * sum(container_memory_working_set_bytes{{app="{service}"}}) '
            f'/ clamp_min(sum(kube_pod_container_resource_limits{{app="{service}",resource="memory"}}), 1)'
        )
        panels_spec = [
            # Top KPI Stat Row (4 x w:6 = 24 cols, h:4)
            {
                "title": f"{service} — Availability (SLO)",
                "type": "stat",
                "expr": avail_expr,
                "unit": "percent",
                "gridPos": {"h": 4, "w": 6, "x": 0, "y": 0},
                "thresholds": [
                    {"color": "red", "value": None},
                    {"color": "orange", "value": 99.0},
                    {"color": "green", "value": 99.9},
                ],
            },
            {
                "title": f"{service} — Current Throughput",
                "type": "stat",
                "expr": rps_expr,
                "unit": "reqps",
                "gridPos": {"h": 4, "w": 6, "x": 6, "y": 0},
            },
            {
                "title": f"{service} — 5xx Error Rate",
                "type": "stat",
                "expr": err_expr,
                "unit": "percent",
                "gridPos": {"h": 4, "w": 6, "x": 12, "y": 0},
                "thresholds": [
                    {"color": "green", "value": None},
                    {"color": "orange", "value": 1.0},
                    {"color": "red", "value": 5.0},
                ],
            },
            {
                "title": f"{service} — Latency P95",
                "type": "stat",
                "expr": p95_expr,
                "unit": "s",
                "gridPos": {"h": 4, "w": 6, "x": 18, "y": 0},
                "thresholds": [
                    {"color": "green", "value": None},
                    {"color": "orange", "value": 0.5},
                    {"color": "red", "value": 0.8},
                ],
            },
            # Golden Signals Timeseries Grid (2x2 x w:12 = 24 cols, h:8)
            {
                "title": f"{service} — Request Rate (RPS)",
                "type": "timeseries",
                "expr": rps_expr,
                "unit": "reqps",
                "gridPos": {"h": 8, "w": 12, "x": 0, "y": 4},
            },
            {
                "title": f"{service} — Error Rate (%)",
                "type": "timeseries",
                "expr": err_expr,
                "unit": "percent",
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": 4},
            },
            {
                "title": f"{service} — Latency P95",
                "type": "timeseries",
                "expr": p95_expr,
                "unit": "s",
                "gridPos": {"h": 8, "w": 12, "x": 0, "y": 12},
            },
            {
                "title": f"{service} — CPU & Memory Saturation (%)",
                "type": "timeseries",
                "expr": sat_expr,
                "unit": "percent",
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": 12},
            },
        ]

    panels: list[dict[str, Any]] = []
    for idx, p in enumerate(panels_spec, start=1):
        panel_ds = str(p.get("datasource") or datasource)
        panel_ds_type = str(p.get("datasource_type") or datasource_type)
        col = ((idx - 1) % 2) * 12
        row = ((idx - 1) // 2) * 8
        grid_pos = dict(p["gridPos"]) if isinstance(p.get("gridPos"), dict) else {"h": 8, "w": 12, "x": col, "y": row}
        defaults: dict[str, Any] = {
            "unit": str(p.get("unit", "short")),
            "color": {"mode": "thresholds" if p.get("thresholds") else "palette-classic"},
        }
        if p.get("thresholds"):
            defaults["thresholds"] = {"mode": "absolute", "steps": list(p["thresholds"])}
        panels.append(
            {
                "id": idx,
                "type": str(p.get("type", "timeseries")),
                "title": str(p.get("title", f"Panel {idx}")),
                "datasource": {
                    "type": panel_ds_type,
                    "uid": panel_ds,
                },
                "gridPos": grid_pos,
                "fieldConfig": {
                    "defaults": defaults,
                    "overrides": [],
                },
                "targets": [
                    {
                        "refId": "A",
                        "datasource": {"type": panel_ds_type, "uid": panel_ds},
                        "expr": str(p.get("expr", "up")),
                    }
                ],
            }
        )

    dashboard = {
        "uid": dash_uid,
        "title": str(spec.get("title") or f"{service} — Observability"),
        "schemaVersion": 42,
        "editable": True,
        "refresh": str(spec.get("refresh", "30s")),
        "tags": tags,
        "time": {"from": "now-6h", "to": "now"},
        "panels": panels,
        "annotations": {"list": []},
        "templating": {"list": []},
    }

    alerts_spec = list(spec.get("alerts") or [])
    if not alerts_spec and template_alerts:
        alerts_spec = template_alerts
    if not alerts_spec:
        err_panel = next(
            (p for p in panels if p["type"] == "timeseries" and "Error Rate" in p["title"]),
            panels[0],
        )
        alerts_spec = [
            {
                "name": f"{service} High 5xx Error Rate",
                "panel_id": err_panel["id"],
                "expr": err_panel["targets"][0]["expr"],
                "threshold": 5.0,
                "for": "5m",
                "severity": "critical",
                "summary": f"High 5xx error rate detected on {service} ({env}).",
            }
        ]

    rules: list[dict[str, Any]] = []
    for idx, a in enumerate(alerts_spec, start=1):
        alert_name = str(a.get("name", f"{service} Alert {idx}"))
        panel_id = int(a.get("panel_id", min(idx, len(panels))))
        rule_uid = deterministic_uid(f"alr-{team}", instance.id, service, alert_name)
        threshold = float(a.get("threshold", 80.0))
        severity = str(a.get("severity", "warning")).lower()
        rules.append(
            {
                "uid": rule_uid,
                "title": alert_name,
                "condition": "C",
                "for": str(a.get("for", "5m")),
                "noDataState": "NoData",
                "execErrState": "Alerting",
                "isPaused": is_non_prod,
                "annotations": {
                    "__dashboardUid__": dash_uid,
                    "__panelId__": str(panel_id),
                    "summary": str(a.get("summary", f"Alert {alert_name} triggered.")),
                    "runbook_url": str(a.get("runbook_url", f"https://runbooks.example.com/{team}/{service}")),
                },
                "labels": {
                    "team": team,
                    "service": service,
                    "env": env,
                    "severity": severity,
                    "managed_by": "ephor",
                },
                "data": [
                    {
                        "refId": "A",
                        "datasourceUid": str(a.get("datasource") or datasource),
                        "model": {"expr": str(a.get("expr", "up == 0"))},
                    },
                    {
                        "refId": "C",
                        "datasourceUid": "__expr__",
                        "model": {
                            "type": "threshold",
                            "expression": "A",
                            "conditions": [
                                {"evaluator": {"type": "gt", "params": [threshold]}}
                            ],
                        },
                    },
                ],
            }
        )

    alerting_provisioning = {
        "apiVersion": 1,
        "groups": [
            {
                "orgId": 1,
                "name": f"{team}-{service}",
                "folder": folder,
                "interval": "1m",
                "rules": rules,
            }
        ],
    }

    tf_snippet = (
        f'resource "grafana_dashboard" "{dash_uid.replace("-", "_")}" {{\n'
        f'  folder      = "{folder}"\n'
        f'  config_json = file("${{path.module}}/dashboards/{team}/{service}.json")\n'
        f'  overwrite   = true\n'
        f'}}\n'
    )

    files = {
        f"dashboards/{team}/{service}.json": json.dumps(dashboard, indent=2, ensure_ascii=False),
        f"alerting/{team}/{service}.yaml": yaml.safe_dump(alerting_provisioning, sort_keys=False, allow_unicode=True),
        f"terraform/{team}/{service}.tf": tf_snippet,
    }

    return {
        "instance_id": instance.id,
        "environment": env,
        "alerts_paused_by_env": is_non_prod,
        "dashboard_uid": dash_uid,
        "dashboard": dashboard,
        "alerting": alerting_provisioning,
        "rules_count": len(rules),
        "terraform": tf_snippet,
        "files": files,
    }


def render_alert_pack_batch(
    inventory: dict[str, Any],
    pack: dict[str, Any],
    instance: GrafanaInstance,
    threshold_overrides: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Render standardized alert rules in bulk from 1 YAML inventory + 1 Alert Pack."""
    team = str(inventory.get("team", "platform-sre")).strip().lower()
    folder = str(inventory.get("folder") or instance.default_folder).strip()
    env = str(inventory.get("environment") or instance.environment).strip().lower()
    is_non_prod = env in NON_PROD_ENVIRONMENTS
    datasource = str(
        inventory.get("datasource")
        or (instance.allowed_datasources[0] if instance.allowed_datasources else "prometheus-prod")
    )
    overrides = threshold_overrides or {}

    targets = list(inventory.get("targets") or [])
    pack_rules = list(pack.get("rules") or [])
    generated_rules: list[dict[str, Any]] = []

    for target in targets:
        target_name = str(target.get("name", "resource")).strip()
        target_labels = dict(target.get("labels") or {})
        dash_uid = str(target.get("dashboard_uid") or deterministic_uid("pack", instance.id, target_name))
        panel_id = str(target.get("panel_id", 1))

        for rule_tpl in pack_rules:
            rule_id = str(rule_tpl["id"])
            threshold = float(
                target.get("thresholds", {}).get(
                    rule_id,
                    overrides.get(rule_id, rule_tpl.get("default_threshold", 80)),
                )
            )
            expr = (
                str(rule_tpl["expr"])
                .replace("{{target}}", target_name)
                .replace("{{threshold}}", str(threshold))
            )
            rule_title = f"[{pack['id'].upper()}] {target_name} — {rule_tpl['title']}"
            rule_uid = deterministic_uid(f"pack-{team}", instance.id, pack["id"], target_name, rule_id)
            generated_rules.append(
                {
                    "uid": rule_uid,
                    "title": rule_title,
                    "for": str(rule_tpl.get("for", "5m")),
                    "isPaused": is_non_prod,
                    "annotations": {
                        "__dashboardUid__": dash_uid,
                        "__panelId__": panel_id,
                        "summary": str(rule_tpl.get("summary", rule_title))
                        .replace("{{target}}", target_name)
                        .replace("{{threshold}}", str(threshold)),
                    },
                    "labels": {
                        "team": team,
                        "env": env,
                        "pack": pack["id"],
                        "target": target_name,
                        "severity": str(rule_tpl.get("severity", "warning")),
                        "managed_by": "ephor",
                        **{str(k): str(v) for k, v in target_labels.items()},
                    },
                    "data": [
                        {
                            "refId": "A",
                            "datasourceUid": datasource,
                            "model": {"expr": expr},
                        }
                    ],
                }
            )

    provisioning = {
        "apiVersion": 1,
        "groups": [
            {
                "orgId": 1,
                "name": f"pack-{team}-{pack['id']}",
                "folder": folder,
                "interval": "1m",
                "rules": generated_rules,
            }
        ],
    }

    file_path = f"alerting/packs/{team}/{pack['id']}-batch.yaml"
    yaml_content = yaml.safe_dump(provisioning, sort_keys=False, allow_unicode=True)

    return {
        "instance_id": instance.id,
        "pack_id": pack["id"],
        "team": team,
        "targets_count": len(targets),
        "rules_count": len(generated_rules),
        "alerts_paused_by_env": is_non_prod,
        "files": {file_path: yaml_content},
        "provisioning": provisioning,
    }


def render_remediation_manifest(
    instance_id: str,
    items: list[dict[str, Any]],
    actor_email: str,
) -> dict[str, Any]:
    """Generate declarative remediation/<instance>/*.yaml files for batch PR remediation."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        category = str(item.get("category", "governance")).lower().replace(" ", "-")
        grouped.setdefault(category, []).append(item)

    files: dict[str, str] = {}
    for category, cat_items in grouped.items():
        manifest = {
            "apiVersion": "ephor.io/v1alpha1",
            "kind": "RemediationBatch",
            "metadata": {
                "instance": instance_id,
                "category": category,
                "requestedBy": actor_email,
                "itemCount": len(cat_items),
            },
            "actions": [
                {
                    "resourceType": it.get("resource_type", "dashboard"),
                    "uid": it.get("uid", ""),
                    "title": it.get("title", ""),
                    "action": it.get("recommended_action", "apply-governance-tags"),
                    "patch": it.get("patch", {"add_tags": ["managed-by:ephor"]}),
                }
                for it in cat_items
            ],
        }
        path = f"remediation/{instance_id}/{category}.yaml"
        files[path] = yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True)

    return {
        "instance_id": instance_id,
        "file_count": len(files),
        "item_count": len(items),
        "files": files,
    }
