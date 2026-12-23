"""Blocking governance linter for Ephor OaC service manifests and Grafana artifacts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from backend.core.config import GrafanaInstance

LEGACY_NAME_RE = re.compile(r"\b(old|copy|test|backup|tmp|temp|draft|deprecated)\b", re.IGNORECASE)
SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")


@dataclass
class LintIssue:
    code: str
    severity: str  # "error" (blocking) | "warning"
    field: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "severity": self.severity,
            "field": self.field,
            "message": self.message,
        }


def lint_service_spec(spec: dict[str, Any], instance: GrafanaInstance) -> dict[str, Any]:
    """Run blocking governance checks on a Service YAML manifest before rendering or opening a PR."""
    issues: list[LintIssue] = []

    # 1. Target instance mismatch guard
    declared_instance = str(spec.get("instance_id", "")).strip()
    if declared_instance and declared_instance != instance.id:
        issues.append(
            LintIssue(
                code="EPH001",
                severity="error",
                field="instance_id",
                message=(
                    f"Manifest targets instance '{declared_instance}', but selected instance is '{instance.id}'. "
                    "Cross-instance publication is blocked."
                ),
            )
        )

    declared_env = str(spec.get("environment", "")).strip().lower()
    if declared_env and declared_env != instance.environment.lower():
        issues.append(
            LintIssue(
                code="EPH002",
                severity="error",
                field="environment",
                message=(
                    f"Environment mismatch: manifest declares '{declared_env}' while instance '{instance.id}' "
                    f"is '{instance.environment}'."
                ),
            )
        )

    # 2. Service & Team naming
    service = str(spec.get("service", "")).strip()
    if not service or not SAFE_SLUG_RE.match(service):
        issues.append(
            LintIssue(
                code="EPH003",
                severity="error",
                field="service",
                message="Field 'service' is required and must be kebab-case (e.g. 'payments-api').",
            )
        )

    team = str(spec.get("team", "")).strip()
    if not team or not SAFE_SLUG_RE.match(team):
        issues.append(
            LintIssue(
                code="EPH004",
                severity="error",
                field="team",
                message="Field 'team' is required and must be kebab-case (e.g. 'checkout-sre').",
            )
        )

    title = str(spec.get("title", service))
    if LEGACY_NAME_RE.search(title):
        issues.append(
            LintIssue(
                code="EPH005",
                severity="error",
                field="title",
                message=f"Dashboard title '{title}' contains forbidden legacy keywords (Old/Copy/Test/Backup/Draft).",
            )
        )

    # 3. Datasource guardrail
    datasource = str(spec.get("datasource", "")).strip()
    if datasource and instance.allowed_datasources and datasource not in instance.allowed_datasources:
        issues.append(
            LintIssue(
                code="EPH006",
                severity="error",
                field="datasource",
                message=(
                    f"Datasource '{datasource}' is not allowed on instance '{instance.id}'. "
                    f"Allowed: {', '.join(instance.allowed_datasources)}."
                ),
            )
        )

    # 4. Alerts validation (__panelId__, severity, runbook)
    panels = list(spec.get("panels") or [])
    panel_count = len(panels) if panels else 8
    for idx, alert in enumerate(list(spec.get("alerts") or []), start=1):
        name = str(alert.get("name", "")).strip()
        if not name:
            issues.append(
                LintIssue(
                    code="EPH007",
                    severity="error",
                    field=f"alerts[{idx}].name",
                    message="Every alert rule must define a descriptive 'name'.",
                )
            )
        panel_id = alert.get("panel_id")
        if panel_id is None or int(panel_id) < 1 or int(panel_id) > panel_count:
            issues.append(
                LintIssue(
                    code="EPH008",
                    severity="error",
                    field=f"alerts[{idx}].panel_id",
                    message=(
                        f"Alert '{name or idx}' must link to a valid panel_id (1..{panel_count}) "
                        "to populate __dashboardUid__/__panelId__."
                    ),
                )
            )
        if not alert.get("summary"):
            issues.append(
                LintIssue(
                    code="EPH009",
                    severity="warning",
                    field=f"alerts[{idx}].summary",
                    message=f"Alert '{name or idx}' is missing a human-readable 'summary' annotation.",
                )
            )

    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]

    return {
        "valid": len(errors) == 0,
        "blocking_errors": len(errors),
        "warnings": len(warnings),
        "issues": [i.to_dict() for i in issues],
    }
