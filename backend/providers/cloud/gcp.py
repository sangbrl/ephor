"""GCP CloudAuditProvider: Cloud Monitoring Alert Policies via REST API (httpx + Workload Identity)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.cloud.base import CloudAuditFinding, CloudAuditProvider
from backend.providers.secrets.gcp_sm import _acquire_gcp_token


class GCPAuditProvider(CloudAuditProvider):
    provider_name = "gcp"
    auth_mechanism = "Workload Identity Federation (Zero Key)"

    def audit(self, scope: str = "default") -> dict[str, Any]:
        if self.demo_mode:
            findings = [
                CloudAuditFinding(
                    provider="gcp",
                    resource_id="//sqladmin.googleapis.com/projects/acme-data-prod/instances/analytics-sql-01",
                    resource_type="Cloud SQL",
                    region="us-central1",
                    severity="high",
                    category="cloud-monitoring-gap",
                    title="Cloud SQL instance missing replication lag & disk utilization alerts",
                    recommendation="Apply Ephor GCP Monitoring Alert Pack via GitOps.",
                    auth_mode="Workload Identity Federation",
                    tags={"env": "production", "team": "data-platform"},
                ),
                CloudAuditFinding(
                    provider="gcp",
                    resource_id="//container.googleapis.com/projects/acme-core-prod/locations/us-central1/clusters/gke-main",
                    resource_type="GKE Cluster",
                    region="us-central1",
                    severity="low",
                    category="recommender-observability",
                    title="GKE Managed Prometheus labels missing 'team' relabel rule",
                    recommendation="Add team label in PodMonitoring manifest.",
                    auth_mode="Workload Identity Federation",
                    tags={"env": "production", "team": "platform-sre"},
                ),
            ]
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 38,
                "compliant_pct": 89.4,
                "findings": [f.to_dict() for f in findings],
            }

        project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
        token = _acquire_gcp_token()
        if not project or not token:
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 0,
                "compliant_pct": 100.0,
                "findings": [],
                "note": "Configure GOOGLE_CLOUD_PROJECT and GCP_ACCESS_TOKEN (or GCP_USE_METADATA=true) with Monitoring Viewer role.",
            }

        live_findings: list[CloudAuditFinding] = []
        scanned = 0
        non_compliant = 0
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        try:
            with httpx.Client(timeout=15.0, headers=headers) as client:
                resp = client.get(
                    f"https://monitoring.googleapis.com/v3/projects/{project}/alertPolicies",
                    params={"pageSize": "100"},
                )
                resp.raise_for_status()
                for policy in resp.json().get("alertPolicies", []):
                    scanned += 1
                    name = str(policy.get("name", ""))
                    display = str(policy.get("displayName", name))
                    enabled = bool(policy.get("enabled", True))
                    channels = policy.get("notificationChannels") or []
                    labels = {k.lower(): str(v) for k, v in (policy.get("userLabels") or {}).items()}
                    if not enabled or not channels:
                        non_compliant += 1
                        live_findings.append(
                            CloudAuditFinding(
                                provider="gcp",
                                resource_id=name,
                                resource_type="GCP Alert Policy",
                                region="global",
                                severity="high",
                                category="cloud-monitoring-gap",
                                title=f"Alert policy '{display}' is disabled or has no notification channels",
                                recommendation="Enable policy and attach a notification channel or migrate to Grafana GitOps.",
                                auth_mode="Workload Identity Federation",
                                tags=labels,
                            )
                        )
                    elif "team" not in labels:
                        non_compliant += 1
                        live_findings.append(
                            CloudAuditFinding(
                                provider="gcp",
                                resource_id=name,
                                resource_type="GCP Alert Policy",
                                region="global",
                                severity="medium",
                                category="missing-governance-tags",
                                title=f"Alert policy '{display}' missing 'team' userLabel",
                                recommendation="Add 'team' userLabel to route incidents accurately.",
                                auth_mode="Workload Identity Federation",
                                tags=labels,
                            )
                        )
        except Exception as exc:
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": scanned,
                "compliant_pct": 100.0,
                "findings": [f.to_dict() for f in live_findings],
                "note": f"GCP live audit partial/unavailable: {type(exc).__name__}",
            }

        compliant_pct = round(((scanned - non_compliant) / scanned) * 100, 1) if scanned else 100.0
        return {
            "provider": self.provider_name,
            "auth_mechanism": self.auth_mechanism,
            "scope": scope,
            "resources_scanned": scanned,
            "compliant_pct": max(0.0, compliant_pct),
            "findings": [f.to_dict() for f in live_findings],
        }
