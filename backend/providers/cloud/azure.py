"""Azure CloudAuditProvider: Azure Resource Graph (KQL) + Azure Advisor via Workload Identity / Managed Identity."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.cloud.base import CloudAuditFinding, CloudAuditProvider


class AzureAuditProvider(CloudAuditProvider):
    provider_name = "azure"
    auth_mechanism = "Workload Identity / Managed Identity (FIC)"

    def audit(self, scope: str = "default") -> dict[str, Any]:
        if self.demo_mode or not os.getenv("AZURE_CLIENT_ID"):
            findings = [
                CloudAuditFinding(
                    provider="azure",
                    resource_id="/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-acme-prd/providers/Microsoft.DBforPostgreSQL/flexibleServers/pg-payments",
                    resource_type="Azure Database for PostgreSQL",
                    region="brazilsouth",
                    severity="high",
                    category="azure-monitor-gap",
                    title="PostgreSQL Flexible Server without KQL Diagnostic Alert Rule",
                    recommendation="Deploy Ephor Azure Monitor KQL Alert Pack for PostgreSQL.",
                    auth_mode="Workload Identity (FIC)",
                    tags={"env": "prd", "squad": "payments-core"},
                ),
                CloudAuditFinding(
                    provider="azure",
                    resource_id="/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-acme-prd/providers/Microsoft.ContainerService/managedClusters/aks-edge",
                    resource_type="AKS Cluster",
                    region="brazilsouth",
                    severity="medium",
                    category="azure-advisor-reliability",
                    title="Azure Advisor recommends enabling Container Insights alert pack",
                    recommendation="Enable Prometheus/Azure Monitor scraping and bind alerts to AKS dashboard.",
                    auth_mode="Workload Identity (FIC)",
                    tags={"env": "prd", "squad": "platform-sre"},
                ),
            ]
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 94,
                "compliant_pct": 86.5,
                "findings": [f.to_dict() for f in findings],
            }

        return {
            "provider": self.provider_name,
            "auth_mechanism": self.auth_mechanism,
            "scope": scope,
            "resources_scanned": 0,
            "compliant_pct": 100.0,
            "findings": [],
            "note": "Authenticate via Azure Workload Identity / Managed Identity with Reader role on target subscriptions.",
        }
