"""On-Prem / K8s CloudAuditProvider: Prometheus / Thanos / Mimir + Zabbix API."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.cloud.base import CloudAuditFinding, CloudAuditProvider


class PrometheusZabbixAuditProvider(CloudAuditProvider):
    provider_name = "prometheus"
    auth_mechanism = "Read-Only API Token / mTLS"

    def audit(self, scope: str = "default") -> dict[str, Any]:
        prom_url = os.getenv("PROMETHEUS_URL", "").rstrip("/")
        if self.demo_mode or not prom_url:
            findings = [
                CloudAuditFinding(
                    provider="prometheus",
                    resource_id="k8s://cluster-onprem-01/ns/payments/node-exporter",
                    resource_type="Kubernetes / Prometheus Target",
                    region="on-prem-dc1",
                    severity="high",
                    category="scrape-coverage",
                    title="4 Kubernetes worker nodes missing cAdvisor saturation alert rules",
                    recommendation="Generate cAdvisor/K8s rules in bulk via Ephor Alert Packs.",
                    auth_mode="Read-Only Bearer Token",
                    tags={"env": "production", "team": "platform-sre"},
                ),
                CloudAuditFinding(
                    provider="prometheus",
                    resource_id="zabbix://host/core-fw-02.dc1",
                    resource_type="Zabbix Host",
                    region="on-prem-dc1",
                    severity="medium",
                    category="zabbix-trigger-hygiene",
                    title="Zabbix trigger 'High Interface Utilization' has no Grafana webhook route",
                    recommendation="Sync team route in Ephor Incident Center.",
                    auth_mode="Zabbix Read-Only API",
                    tags={"env": "production", "team": "netops"},
                ),
            ]
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 84,
                "compliant_pct": 84.0,
                "findings": [f.to_dict() for f in findings],
            }

        headers: dict[str, str] = {"Accept": "application/json"}
        token = os.getenv("PROMETHEUS_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        findings_live: list[CloudAuditFinding] = []
        active_targets: list[dict[str, Any]] = []
        with httpx.Client(timeout=15.0, headers=headers) as client:
            resp = client.get(f"{prom_url}/api/v1/targets")
            resp.raise_for_status()
            active_targets = resp.json().get("data", {}).get("activeTargets", [])

        down_targets = [t for t in active_targets if t.get("health") != "up"]
        for t in down_targets[:50]:
            labels = t.get("labels") or {}
            findings_live.append(
                CloudAuditFinding(
                    provider="prometheus",
                    resource_id=str(t.get("scrapeUrl") or labels.get("instance") or "unknown"),
                    resource_type=f"Prometheus Job ({labels.get('job', 'unknown')})",
                    region="on-prem",
                    severity="high",
                    category="scrape-target-down",
                    title=f"Scrape target '{labels.get('instance', 'unknown')}' is {t.get('health', 'down')}",
                    recommendation="Inspect exporter health and network reachability.",
                    auth_mode="Read-Only API",
                    tags={str(k): str(v) for k, v in labels.items()},
                )
            )

        total = len(active_targets)
        compliant_pct = round(((total - len(down_targets)) / max(total, 1)) * 100, 1)
        return {
            "provider": self.provider_name,
            "auth_mechanism": self.auth_mechanism,
            "scope": scope,
            "resources_scanned": total,
            "compliant_pct": compliant_pct,
            "findings": [f.to_dict() for f in findings_live],
        }
