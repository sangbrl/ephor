"""Synthetic data generator for DEMO_MODE=true — Acme Cloud (~130 dashboards, ~1,200 alerts, ~150 policy nodes)."""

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

DEMO_SQUADS = [
    ("platform-sre", "Platform SRE", "grp-acme-platform-sre", "101"),
    ("checkout-sre", "Checkout & Cart", "grp-acme-checkout", "102"),
    ("payments-core", "Payments Core", "grp-acme-payments", "103"),
    ("billing-core", "Billing & Ledger", "grp-acme-billing", "104"),
    ("data-platform", "Data Platform", "grp-acme-data", "105"),
    ("netops-noc", "NetOps & NOC", "grp-acme-netops", "106"),
]

SERVICES_BY_SQUAD = {
    "platform-sre": ["ingress-gw", "auth-oidc", "service-mesh", "k8s-nodes", "coredns", "vault-cluster"],
    "checkout-sre": ["cart-api", "checkout-bff", "promo-engine", "shipping-calc", "inventory-sync"],
    "payments-core": ["pix-gateway", "card-processor", "antifraud-ml", "webhook-dispatcher", "settlement-api"],
    "billing-core": ["invoice-worker", "ledger-writer", "tax-calculator", "subscription-sync"],
    "data-platform": ["kafka-brokers", "flink-stream", "clickhouse-olap", "airflow-scheduler", "dbt-runner"],
    "netops-noc": ["edge-firewall", "bgp-routers", "vpn-concentrator", "dns-authoritative", "load-balancers"],
}


def generate_demo_grafana_state(instance_id: str = "prod-core") -> dict[str, Any]:
    """Generate deterministic Acme Cloud Grafana inventory (~130 dashboards, ~1,200 alerts, ~150 policy nodes)."""
    dashboards: list[dict[str, Any]] = []
    git_dashboards: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    git_alerts: list[dict[str, Any]] = []

    dash_idx = 0
    for squad_slug, squad_name, _, _ in DEMO_SQUADS:
        services = SERVICES_BY_SQUAD[squad_slug]
        for svc in services:
            dash_idx += 1
            parent_uid = f"acme-{instance_id[:3]}-{dash_idx:03d}"
            provisioned = (dash_idx % 3) != 0  # ~66% provisioned
            has_tags = (dash_idx % 4) != 0
            tags = [f"squad:{squad_slug}", f"env:{'hmg' if 'hmg' in instance_id else 'prd'}", "managed-by:ephor"] if has_tags else []
            folder = "General" if (dash_idx % 6 == 0) else f"{squad_name}"

            # Primary dashboard
            sub_uid = f"acme-{instance_id[:3]}-{dash_idx:03d}-sub"
            primary = {
                "uid": parent_uid,
                "title": f"{svc} — Golden Signals",
                "folderTitle": folder,
                "tags": tags,
                "provisioned": provisioned,
                "provenance": "file" if provisioned else "",
                "version": 4 if provisioned else 12,
                "links": [{"title": "Detailed View", "targetUid": sub_uid, "url": f"/d/{sub_uid}"}],
            }
            dashboards.append(primary)
            if provisioned:
                git_copy = dict(primary)
                # Introduce realistic drift on every 7th provisioned dashboard
                if dash_idx % 7 == 0:
                    git_copy["tags"] = tags + ["tier:critical"]
                git_dashboards.append(git_copy)

            # Linked sub-dashboard (Drill-down / Detailed View)
            sub_tags = list(tags) if (dash_idx % 2 == 0) else []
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

            # Additional operational dashboards to reach ~130 total
            for extra_i, suffix in enumerate(("SLO Burn Rate", "JVM & Runtime"), start=1):
                extra_uid = f"acme-{instance_id[:3]}-{dash_idx:03d}-e{extra_i}"
                extra_prov = (dash_idx + extra_i) % 2 == 0
                extra_dash = {
                    "uid": extra_uid,
                    "title": f"{svc} — {suffix}",
                    "folderTitle": folder,
                    "tags": [f"squad:{squad_slug}", "env:prd"] if extra_prov else [],
                    "provisioned": extra_prov,
                    "provenance": "file" if extra_prov else "",
                    "version": 3,
                }
                dashboards.append(extra_dash)
                if extra_prov:
                    git_dashboards.append(dict(extra_dash))

    # Add 14 legacy / orphan dashboards (Old / Copy / Teste) -> total ~134 dashboards
    legacy_titles = [
        "Checkout Latency Old",
        "Payments Copy v2",
        "Kubernetes CPU Teste",
        "RDS Connections Backup",
        "API Gateway Old Dashboard",
        "Billing Copy (Do Not Use)",
        "Kafka Lag Teste Dev",
        "Redis Memory Old",
        "Nginx Errors Copy",
        "Ingress SSL Backup",
        "Node Exporter Old",
        "PostgreSQL Locks Teste",
        "RabbitMQ Queue Copy",
        "Firewall Throughput Old",
    ]
    for i, title in enumerate(legacy_titles, start=1):
        dashboards.append(
            {
                "uid": f"legacy-{instance_id[:3]}-{i:02d}",
                "title": title,
                "folderTitle": "General",
                "tags": [],
                "provisioned": False,
                "provenance": "",
                "version": 1,
            }
        )

    # Add 2 Git dashboards missing in live Grafana for drift demonstration
    git_dashboards.append(
        {
            "uid": f"git-only-{instance_id[:3]}-01",
            "title": "Disaster Recovery — Runbook Overview",
            "folderTitle": "Platform SRE",
            "tags": ["squad:platform-sre", "env:prd", "managed-by:ephor"],
            "provisioned": True,
            "provenance": "file",
            "version": 1,
        }
    )

    # Generate ~1,200 alert rules across all squads and services
    alert_templates = [
        ("High 5xx Error Rate", "critical"),
        ("Latency P95 Degraded", "warning"),
        ("CPU Saturation > 85%", "warning"),
        ("Memory Pressure > 90%", "critical"),
        ("Pod CrashLoopBackOff", "critical"),
        ("Disk Space < 15%", "warning"),
        ("Queue Consumer Lag High", "warning"),
        ("TLS Certificate Expiring < 14d", "warning"),
        ("SLO Error Budget Fast Burn", "critical"),
        ("Connection Pool Exhaustion", "warning"),
    ]
    alert_idx = 0
    for d in dashboards:
        if d["uid"].startswith("legacy-"):
            continue
        for tpl_idx, (tpl_name, sev) in enumerate(alert_templates):
            alert_idx += 1
            if alert_idx > 1200:
                break
            prov = (alert_idx % 5) != 0  # 80% provisioned
            linked = (alert_idx % 4) != 0  # 75% linked to dashboard panel
            paused = (alert_idx % 19) == 0 or ("hmg" in instance_id and alert_idx % 2 == 0)
            rule = {
                "uid": f"alr-{instance_id[:3]}-{alert_idx:04d}",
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
                    "squad": next((t.split(":")[1] for t in d.get("tags", []) if t.startswith("squad:")), "platform-sre"),
                },
            }
            alerts.append(rule)
            if prov:
                git_rule = dict(rule)
                if alert_idx % 97 == 0:
                    git_rule["isPaused"] = not paused
                git_alerts.append(git_rule)
        if alert_idx >= 1200:
            break

    # Complex Notification Policies tree (~150 nodes: 1 root + 6 squads * (1 + 4 envs * 6 severities/services) = 151 nodes)
    policy_routes: list[dict[str, Any]] = []
    for squad_slug, _squad_name, _, _ in DEMO_SQUADS:
        env_routes: list[dict[str, Any]] = []
        for env_name in ("prd", "hmg", "dr", "shared"):
            leaf_routes = [
                {
                    "receiver": f"ephor-{squad_slug}-{env_name}-{leaf}",
                    "object_matchers": [["squad", "=", squad_slug], ["env", "=", env_name], ["tier", "=", leaf]],
                }
                for leaf in ("p1", "p2", "p3", "slo", "infra", "security")
            ]
            env_routes.append(
                {
                    "receiver": f"ephor-{squad_slug}-{env_name}",
                    "object_matchers": [["squad", "=", squad_slug], ["env", "=", env_name]],
                    "routes": leaf_routes,
                }
            )
        policy_routes.append(
            {
                "receiver": f"ephor-{squad_slug}",
                "object_matchers": [["squad", "=", squad_slug]],
                "routes": env_routes,
            }
        )

    notification_policies = {
        "receiver": "ephor-default-webhook",
        "group_by": ["grafana_folder", "alertname", "squad"],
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
    existing_teams = rbac.list_teams()
    if existing_teams:
        return

    # 1. Teams & Users
    for slug, name, idp_group, gf_id in DEMO_SQUADS:
        rbac.ensure_team(slug=slug, name=name, idp_group=idp_group, grafana_team_id=gf_id)

    editor = rbac.resolve_user(
        email="sre.editor@acme.example.com",
        display_name="Carla Mendes (SRE Editor)",
        forwarded_groups="grp-acme-platform-sre,grp-acme-checkout",
    )
    rbac.set_user_role(editor.id, "Editor")

    viewer = rbac.resolve_user(
        email="noc.viewer@acme.example.com",
        display_name="Lucas Silva (NOC Viewer)",
        forwarded_groups="grp-acme-netops",
    )
    rbac.set_user_role(viewer.id, "Viewer")

    # 2. Squad Notification Routes (Completa, Parcial, Pendente)
    primary_instance = instances[0].id if instances else "prod-core"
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
            "checkout-sre",
            "Checkout & Cart",
            "https://hooks.slack.com/services/T00000000/B00000002/ephorDemoCheckout",
            "",
            "",
            "",
            "CHK",
            180,
        ),
        (
            "payments-core",
            "Payments Core",
            "https://hooks.slack.com/services/T00000000/B00000003/ephorDemoPayments",
            "",
            "",
            "",
            "",  # Parcial: falta Ticketing
            300,
        ),
        (
            "billing-core",
            "Billing & Ledger",
            "",
            "https://acme.webhook.office.com/webhookb2/billing-core",
            "",
            "",
            "",  # Parcial: falta Ticketing
            300,
        ),
        (
            "data-platform",
            "Data Platform",
            "",
            "",
            "",
            "",
            "",  # Pendente: nenhum canal configurado
            300,
        ),
        (
            "netops-noc",
            "NetOps & NOC",
            "",
            "",
            "",
            "",
            "",  # Pendente
            600,
        ),
    ]
    for slug, name, slack, teams, tg, discord, proj, cd in route_seeds:
        incidents.upsert_route(
            instance_id=primary_instance,
            squad_slug=slug,
            squad_name=name,
            slack_webhook=slack,
            teams_webhook=teams,
            telegram_chat_id=tg,
            discord_webhook=discord,
            ticketing_project=proj,
            cooldown_seconds=cd,
            updated_by="admin@acme.example.com",
        )

    # 3. Simulated Incident Events (firing, resolved, cooldown-suppressed, ticketed)
    now = datetime.now(timezone.utc)
    demo_events = [
        (
            "fp-pix-5xx-001",
            primary_instance,
            "payments-core",
            "pix-gateway — High 5xx Error Rate",
            "critical",
            "firing",
            "5xx error rate reached 8.4% (> 5.0%) on pix-gateway in us-east-1.",
            "acme-pro-012",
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
            "checkout-sre",
            "cart-api — Latency P95 Degraded",
            "warning",
            "firing",
            "P95 latency reached 1.42s (> 0.8s) during flash sale traffic.",
            "acme-pro-007",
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
            "Worker node pool cpu utilization normalized after HPA scale-out.",
            "acme-pro-004",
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
            "kafka-brokers — Queue Consumer Lag High",
            "critical",
            "firing",
            "Consumer group 'analytics-sink' lag exceeded 120,000 messages.",
            "acme-pro-021",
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
                (id, fingerprint, instance_id, squad_slug, alert_name, severity, status, summary,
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
                dumps_json({"squad": ev[2], "severity": ev[4], "alertname": ev[3]}),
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

    # 4. Historical Audit Score Snapshots (evolution chart)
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

    # 5. Initial immutable audit log entries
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
        action="solution.pr_opened",
        resource_type="pull_request",
        resource_id="PR#214",
        instance_id=primary_instance,
        details={"service": "checkout-bff", "squad": "checkout-sre"},
    )
