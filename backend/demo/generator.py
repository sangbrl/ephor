"""Synthetic data generator for DEMO_MODE=true — Acme Cloud (42 dashboards, 144 alerts, 25 policy nodes)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.core.audit_log import AuditLogService
from backend.core.auditor import evaluate_governance, save_audit_snapshot
from backend.core.config import GrafanaInstance
from backend.core.db import Database, dumps_json
from backend.core.incidents import IncidentService
from backend.core.rbac import RBACService

DEMO_TEAMS = [
    ("platform-sre", "Platform SRE", "grp-acme-platform-sre", "101"),
    ("checkout", "Checkout & Cart", "grp-acme-checkout", "102"),
    ("payments", "Payments Core", "grp-acme-payments", "103"),
    ("billing", "Billing & Ledger", "grp-acme-billing", "104"),
    ("data-platform", "Data Platform", "grp-acme-data", "105"),
    ("netops", "Network Operations", "grp-acme-netops", "106"),
]

SERVICES_BY_TEAM = {
    "platform-sre": ["ingress-gw", "auth-oidc", "k8s-nodes", "vault-cluster"],
    "checkout": ["cart-api", "checkout-bff", "promo-engine", "shipping-calc"],
    "payments": ["payment-gateway", "card-processor", "fraud-scoring", "webhook-dispatcher"],
    "billing": ["invoice-worker", "ledger-writer", "tax-calculator", "subscription-sync"],
    "data-platform": ["kafka-brokers", "clickhouse-olap", "airflow-scheduler", "dbt-runner"],
    "netops": ["edge-firewall", "vpn-concentrator", "dns-authoritative", "load-balancers"],
}


def generate_demo_grafana_state(instance_id: str = "production") -> dict[str, Any]:
    """Generate deterministic mid-size company Grafana inventory (42 dashboards, 144 alerts, 25 policy nodes)."""
    dashboards: list[dict[str, Any]] = []
    git_dashboards: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    git_alerts: list[dict[str, Any]] = []
    env_label = "staging" if "staging" in instance_id else "production"

    dash_idx = 0
    for team_slug, team_name, _, _ in DEMO_TEAMS:
        services = SERVICES_BY_TEAM[team_slug]
        for svc in services:
            dash_idx += 1
            parent_uid = f"acme-{instance_id[:4]}-{dash_idx:03d}"
            provisioned = (dash_idx % 3) != 0
            has_tags = (dash_idx % 4) != 0
            tags = [f"team:{team_slug}", f"env:{env_label}", "managed-by:ephor"] if has_tags else []
            folder = "General" if (dash_idx % 6 == 0) else f"{team_name}"

            has_sub = (dash_idx % 2) == 0
            sub_uid = f"acme-{instance_id[:4]}-{dash_idx:03d}-sub"
            primary = {
                "uid": parent_uid,
                "title": f"{svc} — Golden Signals",
                "folderTitle": folder,
                "tags": tags,
                "provisioned": provisioned,
                "provenance": "file" if provisioned else "",
                "version": 4 if provisioned else 9,
                "links": [{"title": "Detailed View", "targetUid": sub_uid, "url": f"/d/{sub_uid}"}] if has_sub else [],
            }
            dashboards.append(primary)
            if provisioned:
                git_copy = dict(primary)
                if dash_idx % 5 == 0:
                    git_copy["tags"] = tags + ["tier:critical"]
                git_dashboards.append(git_copy)

            if has_sub:
                sub_tags = list(tags) if (dash_idx % 4 == 0) else []
                sub_dash = {
                    "uid": sub_uid,
                    "title": f"{svc} — Detailed View (Drill-down)",
                    "folderTitle": folder,
                    "tags": sub_tags,
                    "parentUid": parent_uid,
                    "provisioned": provisioned,
                    "provenance": "file" if provisioned else "",
                    "version": 2,
                }
                dashboards.append(sub_dash)
                if provisioned:
                    git_dashboards.append(dict(sub_dash))

    # 6 legacy / orphan dashboards -> 42 dashboards total
    legacy_titles = [
        "Checkout Latency Old",
        "Payments Copy v2",
        "Kubernetes CPU Test",
        "RDS Connections Backup",
        "Kafka Lag Scratchpad Temp",
        "Firewall Throughput Old",
    ]
    for i, title in enumerate(legacy_titles, start=1):
        dashboards.append(
            {
                "uid": f"legacy-{instance_id[:4]}-{i:02d}",
                "title": title,
                "folderTitle": "General",
                "tags": [],
                "provisioned": False,
                "provenance": "",
                "version": 1,
            }
        )

    git_dashboards.append(
        {
            "uid": f"git-only-{instance_id[:4]}-01",
            "title": "Disaster Recovery — Runbook Overview",
            "folderTitle": "Platform SRE",
            "tags": ["team:platform-sre", f"env:{env_label}", "managed-by:ephor"],
            "provisioned": True,
            "provenance": "file",
            "version": 1,
        }
    )

    alert_templates = [
        ("High 5xx Error Rate", "critical"),
        ("Latency P95 Degraded", "warning"),
        ("CPU Saturation > 85%", "warning"),
        ("Memory Pressure > 90%", "critical"),
    ]
    alert_idx = 0
    for d in dashboards:
        if d["uid"].startswith("legacy-"):
            continue
        for tpl_idx, (tpl_name, sev) in enumerate(alert_templates):
            alert_idx += 1
            prov = (alert_idx % 5) != 0
            linked = (alert_idx % 4) != 0
            paused = (alert_idx % 17) == 0 or (env_label == "staging" and alert_idx % 2 == 0)
            rule = {
                "uid": f"alr-{instance_id[:4]}-{alert_idx:04d}",
                "title": f"{d['title'].split(' — ')[0]} — {tpl_name}",
                "provenance": "file" if prov else "",
                "isPaused": paused,
                "annotations": (
                    {"__dashboardUid__": d["uid"], "__panelId__": str((tpl_idx % 4) + 1)}
                    if linked
                    else {}
                ),
                "labels": {
                    "severity": sev,
                    "team": next((t.split(":")[1] for t in d.get("tags", []) if t.startswith("team:")), "platform-sre"),
                },
            }
            alerts.append(rule)
            if prov:
                git_rule = dict(rule)
                if alert_idx % 31 == 0:
                    git_rule["isPaused"] = not paused
                git_alerts.append(git_rule)

    # 25 Notification Policy nodes: 1 root + 6 teams * (1 + 3 severities)
    policy_routes: list[dict[str, Any]] = []
    for team_slug, _team_name, _, _ in DEMO_TEAMS:
        sev_routes = [
            {
                "receiver": f"ephor-{team_slug}-{sev}",
                "object_matchers": [["team", "=", team_slug], ["severity", "=", sev]],
            }
            for sev in ("critical", "warning", "slo")
        ]
        policy_routes.append(
            {
                "receiver": f"ephor-{team_slug}",
                "object_matchers": [["team", "=", team_slug]],
                "routes": sev_routes,
            }
        )

    notification_policies = {
        "receiver": "ephor-default-webhook",
        "group_by": ["grafana_folder", "alertname", "team"],
        "routes": policy_routes,
    }

    return {
        "instance_id": instance_id,
        "dashboards": dashboards,
        "git_dashboards": git_dashboards,
        "alerts": alerts,
        "git_alerts": git_alerts,
        "notification_policies": notification_policies,
    }


def seed_demo_database(
    db: Database,
    rbac: RBACService,
    incidents: IncidentService,
    audit_log: AuditLogService,
    instances: list[GrafanaInstance],
) -> None:
    """Populate realistic Acme Cloud data in DEMO_MODE=true (idempotent)."""
    if rbac.list_teams():
        return

    for slug, name, idp_group, gf_id in DEMO_TEAMS:
        rbac.ensure_team(slug=slug, name=name, idp_group=idp_group, grafana_team_id=gf_id)

    editor = rbac.resolve_user(
        email="sre.editor@acme.example.com",
        display_name="Alex Rivera (SRE Editor)",
        forwarded_groups="grp-acme-platform-sre,grp-acme-checkout",
    )
    rbac.set_user_role(editor.id, "Editor")

    viewer = rbac.resolve_user(
        email="oncall.viewer@acme.example.com",
        display_name="Jordan Lee (On-Call Viewer)",
        forwarded_groups="grp-acme-netops",
    )
    rbac.set_user_role(viewer.id, "Viewer")

    primary_instance = instances[0].id if instances else "production"
    route_seeds = [
        (
            "platform-sre",
            "Platform SRE",
            "https://hooks.slack.com/services/T00000000/B00000001/ephorDemoPlatform",
            "https://acme.webhook.office.com/webhookb2/platform-sre",
            "-10019990001",
            "",
            "SRE",
            300,
        ),
        (
            "checkout",
            "Checkout & Cart",
            "https://hooks.slack.com/services/T00000000/B00000002/ephorDemoCheckout",
            "",
            "",
            "",
            "CHK",
            180,
        ),
        (
            "payments",
            "Payments Core",
            "https://hooks.slack.com/services/T00000000/B00000003/ephorDemoPayments",
            "",
            "",
            "",
            "",
            300,
        ),
        (
            "billing",
            "Billing & Ledger",
            "",
            "https://acme.webhook.office.com/webhookb2/billing",
            "",
            "",
            "",
            300,
        ),
        ("data-platform", "Data Platform", "", "", "", "", "", 300),
        ("netops", "Network Operations", "", "", "", "", "", 600),
    ]
    for slug, name, slack, teams, tg, discord, proj, cd in route_seeds:
        incidents.upsert_route(
            instance_id=primary_instance,
            team_slug=slug,
            team_name=name,
            slack_webhook=slack,
            teams_webhook=teams,
            telegram_chat_id=tg,
            discord_webhook=discord,
            ticketing_project=proj,
            cooldown_seconds=cd,
            updated_by="admin@acme.example.com",
        )

    now = datetime.now(timezone.utc)
    demo_events = [
        (
            "fp-pay-5xx-001",
            primary_instance,
            "payments",
            "payment-gateway — High 5xx Error Rate",
            "critical",
            "firing",
            "5xx error rate reached 8.4% (> 5.0%) on payment-gateway in us-east-1.",
            "acme-prod-009",
            2,
            ["slack"],
            4,
            "",
            "",
            (now - timedelta(minutes=18)).isoformat(),
            (now - timedelta(minutes=2)).isoformat(),
            None,
        ),
        (
            "fp-cart-lat-002",
            primary_instance,
            "checkout",
            "cart-api — Latency P95 Degraded",
            "warning",
            "firing",
            "P95 latency reached 1.42s (> 0.8s) during peak traffic.",
            "acme-prod-005",
            3,
            ["slack"],
            1,
            "GH-4102",
            "https://github.com/acme-cloud/incidents/issues/4102",
            (now - timedelta(minutes=45)).isoformat(),
            (now - timedelta(minutes=10)).isoformat(),
            None,
        ),
        (
            "fp-k8s-cpu-003",
            primary_instance,
            "platform-sre",
            "k8s-nodes — CPU Saturation > 85%",
            "warning",
            "resolved",
            "Worker node pool CPU utilization normalized after HPA scale-out.",
            "acme-prod-003",
            1,
            ["slack", "teams", "telegram"],
            0,
            "GH-4098",
            "https://github.com/acme-cloud/incidents/issues/4098",
            (now - timedelta(hours=3)).isoformat(),
            (now - timedelta(hours=1, minutes=20)).isoformat(),
            (now - timedelta(hours=1, minutes=20)).isoformat(),
        ),
        (
            "fp-kafka-lag-004",
            primary_instance,
            "data-platform",
            "kafka-brokers — Consumer Lag High",
            "critical",
            "firing",
            "Consumer group 'analytics-sink' lag exceeded 120,000 messages.",
            "acme-prod-017",
            2,
            [],
            7,
            "",
            "",
            (now - timedelta(minutes=27)).isoformat(),
            (now - timedelta(minutes=4)).isoformat(),
            None,
        ),
    ]
    for ev in demo_events:
        db.execute(
            """
            INSERT INTO ephor_alert_events
                (id, fingerprint, instance_id, team_slug, alert_name, severity, status, summary,
                 dashboard_uid, panel_id, labels_json, annotations_json, notified_channels_json,
                 suppressed_count, ticket_id, ticket_url, first_seen_at, last_seen_at, resolved_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(uuid.uuid4()),
                ev[0],
                ev[1],
                ev[2],
                ev[3],
                ev[4],
                ev[5],
                ev[6],
                ev[7],
                ev[8],
                dumps_json({"team": ev[2], "severity": ev[4], "alertname": ev[3]}),
                dumps_json({"summary": ev[6], "__dashboardUid__": ev[7], "__panelId__": str(ev[8])}),
                dumps_json(ev[9]),
                ev[10],
                ev[11],
                ev[12],
                ev[13],
                ev[14],
                ev[15],
            ),
        )

    state = generate_demo_grafana_state(primary_instance)
    report = evaluate_governance(
        primary_instance,
        state["dashboards"],
        state["alerts"],
        state["notification_policies"],
    )
    historical_scores = [46, 51, 55, 58, 62, 65, 69, report["score"]]
    for idx, sc in enumerate(historical_scores):
        days_ago = (len(historical_scores) - 1 - idx) * 7
        snap_report = dict(report)
        snap_report["score"] = sc
        save_audit_snapshot(db, snap_report, created_at=(now - timedelta(days=days_ago)).isoformat())

    audit_log.record(
        actor_email="admin@acme.example.com",
        actor_role="Admin",
        action="bootstrap.demo_seed",
        resource_type="system",
        resource_id="acme-cloud",
        instance_id=primary_instance,
        details={"dashboards": len(state["dashboards"]), "alerts": len(state["alerts"])},
    )
    audit_log.record(
        actor_email="sre.editor@acme.example.com",
        actor_role="Editor",
        action="service.pr_opened",
        resource_type="pull_request",
        resource_id="PR#214",
        instance_id=primary_instance,
        details={"service": "checkout-bff", "team": "checkout"},
    )
