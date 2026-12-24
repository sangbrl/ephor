"""AWS CloudAuditProvider: Resource Groups Tagging API & CloudWatch Alarms via IAM Role/OIDC/IRSA."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.cloud.base import CloudAuditFinding, CloudAuditProvider


class AWSAuditProvider(CloudAuditProvider):
    provider_name = "aws"
    auth_mechanism = "IAM Role / OIDC / IRSA (Zero Static Secret)"

    def audit(self, scope: str = "default") -> dict[str, Any]:
        if self.demo_mode:
            findings = [
                CloudAuditFinding(
                    provider="aws",
                    resource_id="arn:aws:rds:us-east-1:123456789012:db:acme-orders-prod",
                    resource_type="RDS PostgreSQL",
                    region="us-east-1",
                    severity="high",
                    category="missing-cloudwatch-alarm",
                    title="RDS instance lacks CPUUtilization & FreeStorageSpace CloudWatch alarms",
                    recommendation="Apply Ephor AWS CloudWatch RDS Alert Pack via GitOps PR.",
                    auth_mode="IRSA (OIDC)",
                    tags={"env": "production", "team": "checkout"},
                ),
                CloudAuditFinding(
                    provider="aws",
                    resource_id="arn:aws:eks:us-east-1:123456789012:cluster/acme-core-prod",
                    resource_type="EKS Cluster",
                    region="us-east-1",
                    severity="medium",
                    category="missing-governance-tags",
                    title="EKS nodegroup missing mandatory 'team' and 'cost-center' tags",
                    recommendation="Enforce Resource Groups Tagging policy in Terraform module.",
                    auth_mode="IRSA (OIDC)",
                    tags={"env": "production"},
                ),
                CloudAuditFinding(
                    provider="aws",
                    resource_id="arn:aws:lambda:us-east-1:123456789012:function:invoice-worker",
                    resource_type="Lambda Function",
                    region="us-east-1",
                    severity="medium",
                    category="trusted-advisor-reliability",
                    title="Lambda Errors/Throttles not linked to Grafana dashboard",
                    recommendation="Link CloudWatch Lambda metric to team dashboard with __dashboardUid__.",
                    auth_mode="IRSA (OIDC)",
                    tags={"env": "production", "team": "billing"},
                ),
            ]
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 64,
                "compliant_pct": 81.2,
                "findings": [f.to_dict() for f in findings],
            }

        region = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "us-east-1")).strip()
        if not (os.getenv("AWS_ROLE_ARN") or os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_PROFILE")):
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 0,
                "compliant_pct": 100.0,
                "findings": [],
                "note": "Configure AWS_ROLE_ARN (IRSA/OIDC) or AWS credentials to enable live AWS governance audit.",
            }

        try:
            import boto3  # type: ignore[import-not-found]
        except ImportError:
            return {
                "provider": self.provider_name,
                "auth_mechanism": self.auth_mechanism,
                "scope": scope,
                "resources_scanned": 0,
                "compliant_pct": 100.0,
                "findings": [],
                "note": "Install optional dependency 'boto3' to execute live AWS Resource Groups Tagging & CloudWatch audits.",
            }

        live_findings: list[CloudAuditFinding] = []
        scanned = 0
        non_compliant = 0

        try:
            tagging = boto3.client("resourcegroupstaggingapi", region_name=region)
            resp = tagging.get_resources(ResourcesPerPage=100)
            for res in resp.get("ResourceTagMappingList", []):
                scanned += 1
                arn = str(res.get("ResourceARN", ""))
                tags = {t["Key"].lower(): t["Value"] for t in res.get("Tags", []) if "Key" in t}
                missing = [k for k in ("team", "env") if k not in tags]
                if missing:
                    non_compliant += 1
                    svc = arn.split(":")[2].upper() if len(arn.split(":")) > 2 else "AWS"
                    live_findings.append(
                        CloudAuditFinding(
                            provider="aws",
                            resource_id=arn,
                            resource_type=svc,
                            region=region,
                            severity="medium",
                            category="missing-governance-tags",
                            title=f"{svc} resource missing mandatory tags: {', '.join(missing)}",
                            recommendation="Add 'team' and 'env' tags via Terraform/IaC.",
                            auth_mode="IRSA / IAM Role",
                            tags=tags,
                        )
                    )

            cw = boto3.client("cloudwatch", region_name=region)
            alarms = cw.describe_alarms(MaxRecords=100).get("MetricAlarms", [])
            for alarm in alarms:
                scanned += 1
                if not alarm.get("AlarmActions"):
                    non_compliant += 1
                    live_findings.append(
                        CloudAuditFinding(
                            provider="aws",
                            resource_id=str(alarm.get("AlarmArn") or alarm.get("AlarmName")),
                            resource_type="CloudWatch Alarm",
                            region=region,
                            severity="high",
                            category="actionless-cloudwatch-alarm",
                            title=f"CloudWatch alarm '{alarm.get('AlarmName')}' has no notification actions",
                            recommendation="Attach an SNS/Ephor webhook action or migrate to Grafana Unified Alerting.",
                            auth_mode="IRSA / IAM Role",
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
                "note": f"AWS live audit partial/unavailable: {type(exc).__name__}",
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
