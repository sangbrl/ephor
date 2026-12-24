"""Azure CloudAuditProvider: Azure Resource Manager & Azure Monitor Metric Alerts via REST API (httpx)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.cloud.base import CloudAuditFinding, CloudAuditProvider
from backend.providers.secrets.azure_kv import _acquire_azure_token


class AzureAuditProvider(CloudAuditProvider):
    provider_name = "azure"
    auth_mechanism = "Workload Identity / Managed Identity (FIC)"

    def audit(self, scope: str = "default") -> dict[str, Any]:
        if self.demo_mode:
            findings = [
                CloudAuditFinding(
                    provider="azure",
                    resource_id="/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-acme-prod/providers/Microsoft.DBforPostgreSQL/flexibleServers/pg-payments",
                    resource_type="Azure Database for PostgreSQL",
                    region="eastus",
                    severity="high",
                    category="azure-monitor-gap",
                    title="PostgreSQL Flexible Server without KQL Diagnostic Alert Rule",
                    recommendation="Deploy Ephor Azure Monitor KQL Alert Pack for PostgreSQL.",
                    auth_mode="Workload Identity (FIC)",
                    tags={"env": "production", "team": "payments"},
                ),
                CloudAuditFinding(
                    provider="azure",
                    resource_id="/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-acme-prod/providers/Microsoft.ContainerService/managedClusters/aks-edge",
                    resource_type="AKS Cluster",
                    region="eastus",
                    severity="medium",
                    category="azure-advisor-reliability",
                    title="Azure Advisor recommends enabling Container Insights alert pack",
                    recommendation="Enable Prometheus/Azure Monitor scraping and bind alerts to AKS dashboard.",
                    auth_mode="Workload Identity (FIC)",
                    tags={"env": "production", "team": "platform-sre"},
                ),
            ]
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 42,
                "compliant_pct": 86.5,
                "findings": [f.to_dict() for f in findings],
            }

        sub_id = os.getenv("AZURE_SUBSCRIPTION_ID", "").strip()
        token = _acquire_azure_token("https://management.azure.com/")
        if not sub_id or not token:
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 0,
                "compliant_pct": 100.0,
                "findings": [],
                "note": "Configure AZURE_SUBSCRIPTION_ID and AZURE_ACCESS_TOKEN (or AZURE_USE_IMDS=true) with Reader role.",
            }

        live_findings: list[CloudAuditFinding] = []
        scanned = 0
        non_compliant = 0
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        base = f"https://management.azure.com/subscriptions/{sub_id}"

        try:
            with httpx.Client(timeout=15.0, headers=headers) as client:
                res_resp = client.get(f"{base}/resources", params={"api-version": "2021-04-01", "$top": "100"})
                res_resp.raise_for_status()
                for res in res_resp.json().get("value", []):
                    scanned += 1
                    tags = {k.lower(): str(v) for k, v in (res.get("tags") or {}).items()}
                    missing = [k for k in ("team", "env") if k not in tags]
                    if missing:
                        non_compliant += 1
                        live_findings.append(
                            CloudAuditFinding(
                                provider="azure",
                                resource_id=str(res.get("id", "")),
                                resource_type=str(res.get("type", "Azure Resource")),
                                region=str(res.get("location", "global")),
                                severity="medium",
                                category="missing-governance-tags",
                                title=f"{res.get('name', 'resource')} missing tags: {', '.join(missing)}",
                                recommendation="Apply 'team' and 'env' tags via Azure Policy / Terraform.",
                                auth_mode="Workload Identity / Managed Identity",
                                tags=tags,
                            )
                        )

                alerts_resp = client.get(
                    f"{base}/providers/Microsoft.Insights/metricAlerts",
                    params={"api-version": "2018-03-01"},
                )
                if alerts_resp.status_code == 200:
                    for alert in alerts_resp.json().get("value", []):
                        scanned += 1
                        props = alert.get("properties") or {}
                        if not props.get("enabled", True) or not props.get("actions"):
                            non_compliant += 1
                            live_findings.append(
                                CloudAuditFinding(
                                    provider="azure",
                                    resource_id=str(alert.get("id", "")),
                                    resource_type="Azure Metric Alert",
                                    region=str(alert.get("location", "global")),
                                    severity="high",
                                    category="azure-monitor-gap",
                                    title=f"Metric alert '{alert.get('name')}' is disabled or has no action group",
                                    recommendation="Enable alert rule and attach an Action Group / Ephor webhook.",
                                    auth_mode="Workload Identity / Managed Identity",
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
                "note": f"Azure live audit partial/unavailable: {type(exc).__name__}",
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
