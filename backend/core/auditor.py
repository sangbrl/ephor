"""Grafana Governance Auditor: impartial 0-100 score, sub-dashboard detection, action plan, snapshots & PDF A4."""

from __future__ import annotations

import re
import uuid
from typing import Any

from fpdf import FPDF

from backend.core.db import Database, dumps_json, loads_json, utcnow_iso

LEGACY_TITLE_RE = re.compile(r"\b(old|copy|test|backup|tmp|temp|draft|deprecated)\b", re.IGNORECASE)
SUBDASH_TITLE_RE = re.compile(r"(drill[- ]?down|detailed view|detail|sub[- ]?dash|breakdown)", re.IGNORECASE)


def _detect_subdashboards(dashboards: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separate primary dashboards from linked drill-down / detailed view sub-dashboards."""
    by_uid = {d["uid"]: d for d in dashboards if d.get("uid")}
    child_to_parent: dict[str, dict[str, Any]] = {}

    for dash in dashboards:
        links = dash.get("links") or []
        for link in links:
            target_uid = link.get("targetUid") or ""
            if not target_uid and isinstance(link.get("url"), str) and "/d/" in link["url"]:
                parts = link["url"].split("/d/", 1)[1].split("/")
                if parts:
                    target_uid = parts[0]
            if target_uid and target_uid in by_uid and target_uid != dash["uid"]:
                child_to_parent[target_uid] = dash

    primary: list[dict[str, Any]] = []
    subdashboards: list[dict[str, Any]] = []

    for dash in dashboards:
        uid = dash.get("uid", "")
        parent = child_to_parent.get(uid)
        is_sub = bool(parent or dash.get("parentUid") or SUBDASH_TITLE_RE.search(str(dash.get("title", ""))))
        enriched = dict(dash)
        enriched["is_subdashboard"] = is_sub
        if parent:
            enriched["parent_uid"] = parent["uid"]
            enriched["parent_title"] = parent.get("title", "")
            enriched["parent_tags"] = list(parent.get("tags") or [])
        elif dash.get("parentUid") and dash["parentUid"] in by_uid:
            p = by_uid[dash["parentUid"]]
            enriched["parent_uid"] = p["uid"]
            enriched["parent_title"] = p.get("title", "")
            enriched["parent_tags"] = list(p.get("tags") or [])
        if is_sub:
            subdashboards.append(enriched)
        else:
            primary.append(enriched)

    return primary, subdashboards


def evaluate_governance(
    instance_id: str,
    dashboards: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    notification_policies: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute impartial 0-100 governance score exclusively from native Grafana API fields."""
    primary_dashes, sub_dashes = _detect_subdashboards(dashboards)
    all_dashes = primary_dashes + sub_dashes
    total_dashes = len(all_dashes)
    total_alerts = len(alerts)

    provisioned_dashes = [
        d for d in all_dashes if d.get("provisioned") or bool(d.get("provenance"))
    ]
    tagged_primary = [d for d in primary_dashes if len(d.get("tags") or []) >= 2]
    foldered_dashes = [
        d for d in all_dashes if (d.get("folderTitle") or "General").strip().lower() != "general"
    ]
    legacy_dashes = [d for d in all_dashes if LEGACY_TITLE_RE.search(str(d.get("title", "")))]

    provisioned_alerts = [a for a in alerts if bool(a.get("provenance"))]
    linked_alerts = [
        a for a in alerts if (a.get("annotations") or {}).get("__dashboardUid__")
    ]
    paused_alerts = [a for a in alerts if bool(a.get("isPaused"))]

    # Impartial weighted score (0-100) using only native Grafana fields
    dash_prov_ratio = len(provisioned_dashes) / max(total_dashes, 1)
    alert_prov_ratio = len(provisioned_alerts) / max(total_alerts, 1)
    tag_ratio = len(tagged_primary) / max(len(primary_dashes), 1)
    folder_ratio = len(foldered_dashes) / max(total_dashes, 1)
    alert_link_ratio = len(linked_alerts) / max(total_alerts, 1)
    clean_name_ratio = 1.0 - (len(legacy_dashes) / max(total_dashes, 1))
    active_alert_ratio = 1.0 - min(0.5, len(paused_alerts) / max(total_alerts, 1))

    score_raw = (
        dash_prov_ratio * 25.0
        + alert_prov_ratio * 20.0
        + tag_ratio * 15.0
        + folder_ratio * 10.0
        + alert_link_ratio * 15.0
        + clean_name_ratio * 10.0
        + active_alert_ratio * 5.0
    )
    score = max(0, min(100, round(score_raw)))

    findings: list[dict[str, Any]] = []

    for d in all_dashes:
        uid = d.get("uid", "")
        title = d.get("title", "Untitled")
        tags = list(d.get("tags") or [])
        folder = d.get("folderTitle") or "General"
        is_sub = bool(d.get("is_subdashboard"))

        if is_sub and not tags and d.get("parent_tags"):
            findings.append(
                {
                    "id": f"subtag-{uid}",
                    "resource_type": "sub-dashboard",
                    "uid": uid,
                    "title": title,
                    "category": "sub-dashboard-tags",
                    "severity": "medium",
                    "issue": f"Sub-dashboard without tags (linked to parent '{d.get('parent_title', '')}').",
                    "recommended_action": "inherit-parent-tags",
                    "patch": {"add_tags": d["parent_tags"]},
                }
            )
        elif not is_sub and len(tags) < 2:
            findings.append(
                {
                    "id": f"tags-{uid}",
                    "resource_type": "dashboard",
                    "uid": uid,
                    "title": title,
                    "category": "missing-tags",
                    "severity": "medium",
                    "issue": f"Dashboard in '{folder}' has fewer than 2 governance tags.",
                    "recommended_action": "add-governance-tags",
                    "patch": {"add_tags": ["managed-by:ephor", "team:platform-sre"]},
                }
            )

        if LEGACY_TITLE_RE.search(str(title)):
            findings.append(
                {
                    "id": f"legacy-{uid}",
                    "resource_type": "dashboard",
                    "uid": uid,
                    "title": title,
                    "category": "legacy-cleanup",
                    "severity": "high",
                    "issue": "Dashboard title matches legacy/orphan pattern (Old/Copy/Test/Backup/Draft).",
                    "recommended_action": "archive-or-remove-legacy",
                    "patch": {"archive": True},
                }
            )

        if not (d.get("provisioned") or d.get("provenance")):
            findings.append(
                {
                    "id": f"prov-{uid}",
                    "resource_type": "sub-dashboard" if is_sub else "dashboard",
                    "uid": uid,
                    "title": title,
                    "category": "unprovisioned-gitops",
                    "severity": "high" if not is_sub else "low",
                    "issue": "Dashboard was created manually in UI (no GitOps provenance).",
                    "recommended_action": "export-to-gitops",
                    "patch": {"provenance": "file"},
                }
            )

    for a in alerts[:250]:  # cap per-rule findings list for UI responsiveness while preserving full totals
        uid = a.get("uid", "")
        title = a.get("title", "Unnamed Alert")
        ann = a.get("annotations") or {}
        if not ann.get("__dashboardUid__"):
            findings.append(
                {
                    "id": f"alink-{uid}",
                    "resource_type": "alert_rule",
                    "uid": uid,
                    "title": title,
                    "category": "unlinked-alerts",
                    "severity": "high",
                    "issue": "Alert rule is missing __dashboardUid__/__panelId__ link.",
                    "recommended_action": "bind-alert-to-dashboard-panel",
                    "patch": {"annotations": {"__dashboardUid__": "assign-uid", "__panelId__": "1"}},
                }
            )

    # Prioritized Action Plan (Impact, Step-by-Step, Expected Outcome)
    action_plan: list[dict[str, Any]] = []
    unprov_dash_count = total_dashes - len(provisioned_dashes)
    if unprov_dash_count > 0:
        action_plan.append(
            {
                "priority": "P1",
                "title": f"Migrate {unprov_dash_count} manually created dashboards to Observability as Code (GitOps)",
                "impact": f"High (+{min(25, round((1 - dash_prov_ratio) * 25))} Governance Score points)",
                "steps": [
                    "Select unprovisioned dashboards in the audit findings table (+ Include in PR).",
                    "Review the generated manifest under remediation/<instance>/unprovisioned-gitops.yaml.",
                    "Merge the Pull Request to enable declarative provisioning (schemaVersion 42).",
                ],
                "expected_result": "100% of dashboards version-controlled in Git, eliminating untracked UI edits.",
            }
        )

    unlinked_count = total_alerts - len(linked_alerts)
    if unlinked_count > 0:
        action_plan.append(
            {
                "priority": "P1",
                "title": f"Bind {unlinked_count} alert rules to dashboards and panels (__dashboardUid__)",
                "impact": f"High (+{min(15, round((1 - alert_link_ratio) * 15))} points; reduces incident MTTR)",
                "steps": [
                    "Filter alert rules missing __dashboardUid__ in the audit findings.",
                    "Link each rule to its diagnostic panel via Alert Packs or batch remediation.",
                    "Validate manifests with `ephor lint` in CI before merge.",
                ],
                "expected_result": "Every firing alert links directly to the exact diagnostic chart in Grafana.",
            }
        )

    if legacy_dashes:
        action_plan.append(
            {
                "priority": "P2",
                "title": f"Archive or remove {len(legacy_dashes)} legacy dashboards (Old/Copy/Test/Backup)",
                "impact": f"Medium (+{min(10, round((len(legacy_dashes) / max(total_dashes, 1)) * 10))} points; reduces operational noise)",
                "steps": [
                    "Review dashboards flagged under legacy-cleanup.",
                    "Confirm zero active views over the past 30 days.",
                    "Open a batch archive Pull Request from Ephor.",
                ],
                "expected_result": "Clean, trustworthy dashboard catalog for SRE and on-call engineers.",
            }
        )

    sub_without_tags = [d for d in sub_dashes if not (d.get("tags") or [])]
    if sub_without_tags:
        action_plan.append(
            {
                "priority": "P3",
                "title": f"Inherit parent tags on {len(sub_without_tags)} linked sub-dashboards (Drill-down)",
                "impact": "Medium (improves team ownership traceability without penalizing drill-down views)",
                "steps": [
                    "Review the automatically detected parent -> sub-dashboard hierarchy.",
                    "Apply the 'inherit-parent-tags' remediation via Pull Request.",
                ],
                "expected_result": "Sub-dashboards automatically inherit team and environment tags from their parent.",
            }
        )

    policies_nodes = 0
    if notification_policies:
        policies_nodes = _count_policy_nodes(notification_policies)

    return {
        "instance_id": instance_id,
        "score": score,
        "metrics": {
            "dashboards_total": total_dashes,
            "primary_dashboards": len(primary_dashes),
            "subdashboards_total": len(sub_dashes),
            "dashboards_provisioned": len(provisioned_dashes),
            "dashboards_provisioned_pct": round(dash_prov_ratio * 100, 1),
            "dashboards_legacy": len(legacy_dashes),
            "dashboards_in_general": total_dashes - len(foldered_dashes),
            "alerts_total": total_alerts,
            "alerts_provisioned": len(provisioned_alerts),
            "alerts_provisioned_pct": round(alert_prov_ratio * 100, 1),
            "alerts_linked": len(linked_alerts),
            "alerts_linked_pct": round(alert_link_ratio * 100, 1),
            "alerts_paused": len(paused_alerts),
            "notification_policy_nodes": policies_nodes,
        },
        "score_breakdown": [
            {"dimension": "Dashboards Provisioned (GitOps)", "weight": 25, "earned": round(dash_prov_ratio * 25, 1)},
            {"dimension": "Alert Rules Provisioned", "weight": 20, "earned": round(alert_prov_ratio * 20, 1)},
            {"dimension": "Primary Dashboard Tagging", "weight": 15, "earned": round(tag_ratio * 15, 1)},
            {"dimension": "Alert -> Panel Binding", "weight": 15, "earned": round(alert_link_ratio * 15, 1)},
            {"dimension": "Folder Organization", "weight": 10, "earned": round(folder_ratio * 10, 1)},
            {"dimension": "Legacy/Orphan Hygiene", "weight": 10, "earned": round(clean_name_ratio * 10, 1)},
            {"dimension": "Active Alert Health", "weight": 5, "earned": round(active_alert_ratio * 5, 1)},
        ],
        "subdashboards": [
            {
                "uid": d["uid"],
                "title": d["title"],
                "parent_uid": d.get("parent_uid", ""),
                "parent_title": d.get("parent_title", ""),
                "tags": d.get("tags") or [],
                "parent_tags": d.get("parent_tags") or [],
            }
            for d in sub_dashes
        ],
        "action_plan": action_plan,
        "findings": findings,
        "findings_count": len(findings),
    }


def _count_policy_nodes(node: dict[str, Any]) -> int:
    total = 1
    for child in node.get("routes") or []:
        total += _count_policy_nodes(child)
    return total


def save_audit_snapshot(db: Database, report: dict[str, Any], created_at: str | None = None) -> dict[str, Any]:
    snap_id = str(uuid.uuid4())
    ts = created_at or utcnow_iso()
    metrics = report["metrics"]
    db.execute(
        """
        INSERT INTO ephor_audit_snapshots
            (id, instance_id, score, dashboards_total, subdashboards_total, alerts_total,
             provisioned_pct, findings_count, summary_json, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            snap_id,
            report["instance_id"],
            int(report["score"]),
            int(metrics["dashboards_total"]),
            int(metrics["subdashboards_total"]),
            int(metrics["alerts_total"]),
            float(metrics["dashboards_provisioned_pct"]),
            int(report["findings_count"]),
            dumps_json(metrics),
            ts,
        ),
    )
    return {
        "id": snap_id,
        "instance_id": report["instance_id"],
        "score": int(report["score"]),
        "dashboards_total": int(metrics["dashboards_total"]),
        "subdashboards_total": int(metrics["subdashboards_total"]),
        "alerts_total": int(metrics["alerts_total"]),
        "provisioned_pct": float(metrics["dashboards_provisioned_pct"]),
        "findings_count": int(report["findings_count"]),
        "created_at": ts,
    }


def list_audit_snapshots(db: Database, instance_id: str, limit: int = 30) -> list[dict[str, Any]]:
    rows = db.fetchall(
        """
        SELECT id, instance_id, score, dashboards_total, subdashboards_total,
               alerts_total, provisioned_pct, findings_count, summary_json, created_at
        FROM ephor_audit_snapshots
        WHERE instance_id = %s
        ORDER BY created_at ASC
        LIMIT %s
        """,
        (instance_id, max(1, min(limit, 120))),
    )
    for row in rows:
        row["summary"] = loads_json(row.pop("summary_json", "{}"), {})
        row["created_at"] = str(row["created_at"])
    return rows


def _latin1_safe(text: str) -> str:
    return str(text or "").encode("latin-1", errors="replace").decode("latin-1")


def generate_audit_pdf(report: dict[str, Any], instance_name: str = "") -> bytes:
    """Generate an executive A4 PDF report for the governance audit."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header banner
    pdf.set_fill_color(15, 23, 42)
    pdf.rect(0, 0, 210, 32, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_xy(14, 8)
    pdf.cell(0, 8, _latin1_safe("EPHOR - Grafana Governance Executive Report"))
    pdf.set_font("Helvetica", "", 10)
    pdf.set_xy(14, 18)
    label = instance_name or report.get("instance_id", "default")
    pdf.cell(0, 6, _latin1_safe(f"Instance: {label}   |   Generated: {utcnow_iso()[:19]} UTC"))

    # Score summary box
    pdf.set_text_color(15, 23, 42)
    pdf.set_xy(14, 40)
    score = report.get("score", 0)
    metrics = report.get("metrics", {})
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, _latin1_safe(f"Governance Score: {score} / 100"), ln=1)

    pdf.set_font("Helvetica", "", 10)
    summary_lines = [
        f"Total Dashboards: {metrics.get('dashboards_total', 0)} (Primary: {metrics.get('primary_dashboards', 0)}, Sub-dashboards: {metrics.get('subdashboards_total', 0)})",
        f"GitOps Provisioned Dashboards: {metrics.get('dashboards_provisioned', 0)} ({metrics.get('dashboards_provisioned_pct', 0)}%)",
        f"Alert Rules: {metrics.get('alerts_total', 0)} (Panel-linked: {metrics.get('alerts_linked_pct', 0)}%, Paused: {metrics.get('alerts_paused', 0)})",
        f"Notification Policy Nodes: {metrics.get('notification_policy_nodes', 0)}   |   Total Findings: {report.get('findings_count', 0)}",
    ]
    for line in summary_lines:
        pdf.set_x(14)
        pdf.cell(0, 6, _latin1_safe(line), ln=1)

    # Score breakdown table
    pdf.ln(4)
    pdf.set_x(14)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, _latin1_safe("Score Breakdown (Native Grafana API Fields)"), ln=1)
    pdf.set_font("Helvetica", "", 9.5)
    for item in report.get("score_breakdown", []):
        pdf.set_x(14)
        pdf.cell(120, 6, _latin1_safe(item["dimension"]), border=1)
        pdf.cell(30, 6, _latin1_safe(f"{item['earned']} / {item['weight']}"), border=1, align="R", ln=1)

    # Action Plan
    pdf.ln(5)
    pdf.set_x(14)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, _latin1_safe("Prioritized Action Plan"), ln=1)
    for action in report.get("action_plan", []):
        pdf.set_x(14)
        pdf.set_font("Helvetica", "B", 10)
        pdf.multi_cell(182, 5.5, _latin1_safe(f"[{action['priority']}] {action['title']}"))
        pdf.set_x(16)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(180, 5, _latin1_safe(f"Impact: {action['impact']}"))
        for idx, step in enumerate(action.get("steps", []), start=1):
            pdf.set_x(18)
            pdf.multi_cell(178, 4.8, _latin1_safe(f"{idx}. {step}"))
        pdf.set_x(16)
        pdf.multi_cell(180, 5, _latin1_safe(f"Expected Result: {action['expected_result']}"))
        pdf.ln(2)

    return bytes(pdf.output())
