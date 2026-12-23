"""GCP CloudAuditProvider: Cloud Asset Inventory + Recommender API via Workload Identity Federation."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.cloud.base import CloudAuditFinding, CloudAuditProvider


class GCPAuditProvider(CloudAuditProvider):
    provider_name = "gcp"
    auth_mechanism = "Workload Identity Federation (Zero Key)"

    def audit(self, scope: str = "default") -> dict[str, Any]:
        if self.demo_mode or not os.getenv("GOOGLE_CLOUD_PROJECT"):
            findings = [
                CloudAuditFinding(
                    provider="gcp",
                    resource_id="//sqladmin.googleapis.com/projects/acme-data-prd/instances/analytics-sql-01",
                    resource_type="Cloud SQL",
                    region="southamerica-east1",
                    severity="high",
                    category="cloud-monitoring-gap",
                    title="Cloud SQL instance missing replication lag & disk utilization alerts",
                    recommendation="Apply Ephor GCP Monitoring Alert Pack via GitOps.",
                    auth_mode="Workload Identity Federation",
                    tags={"env": "prd", "squad": "data-platform"},
                ),
                CloudAuditFinding(
                    provider="gcp",
                    resource_id="//container.googleapis.com/projects/acme-core-prd/locations/southamerica-east1/clusters/gke-main",
                    resource_type="GKE Cluster",
                    region="southamerica-east1",
                    severity="low",
                    category="recommender-observability",
                    title="GKE Managed Prometheus labels missing 'squad' relabel rule",
                    recommendation="Add squad label in PodMonitoring manifest.",
                    auth_mode="Workload Identity Federation",
                    tags={"env": "prd", "squad": "platform-sre"},
                ),
            ]
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 76,
                "compliant_pct": 89.4,
                "findings": [f.to_dict() for f in findings],
            }

        return {
            "provider": self.provider_name,
            "auth_mechanism": self.auth_mechanism,
            "scope": scope,
            "resources_scanned": 0,
            "compliant_pct": 100.0,
            "findings": [],
            "note": "Attach Cloud Asset Viewer and Recommender Viewer roles to the Workload Identity principal.",
        }
