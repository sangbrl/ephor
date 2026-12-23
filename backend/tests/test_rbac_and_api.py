"""Integration tests for RBAC, OIDC Team Sync, Service Onboarding, Alert Packs, /health, /metrics."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.core.config import Settings


def _make_client() -> TestClient:
    settings = Settings(
        demo_mode=True,
        database_url="sqlite:///:memory:",
        bootstrap_admins=["admin@acme.example.com"],
        webhook_secret="test-webhook-secret",
    )
    return TestClient(create_app(settings))


def test_health_and_prometheus_metrics() -> None:
    client = _make_client()
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"]["ok"] is True

    m = client.get("/metrics")
    assert m.status_code == 200
    assert "ephor_http_requests_total" in m.text
    assert "ephor_incidents_firing" in m.text


def test_rbac_three_layers_and_oidc_team_sync() -> None:
    client = _make_client()

    # New OIDC user defaults to Viewer and syncs team from X-Forwarded-Groups
    me_resp = client.get(
        "/api/me",
        headers={
            "X-Forwarded-Email": "new.dev@acme.example.com",
            "X-Forwarded-User": "New Dev",
            "X-Forwarded-Groups": "grp-acme-checkout",
        },
    )
    assert me_resp.status_code == 200
    user = me_resp.json()["user"]
    assert user["role"] == "Viewer"
    assert "checkout" in user["teams"]

    # Viewer receives 403 on write operations
    svc_yaml = "instance_id: production\nenvironment: production\nservice: orders-api\nteam: checkout\n"
    pr_resp = client.post(
        "/api/services/pr",
        headers={"X-Forwarded-Email": "new.dev@acme.example.com"},
        json={"instance_id": "production", "yaml_content": svc_yaml},
    )
    assert pr_resp.status_code == 403

    # Editor cannot overwrite another team's Git manifest (Layer 3 isolation)
    cross_team_yaml = "instance_id: production\nenvironment: production\nservice: ledger-api\nteam: billing\n"
    editor_cross = client.post(
        "/api/services/pr",
        headers={"X-Forwarded-Email": "sre.editor@acme.example.com"},
        json={"instance_id": "production", "yaml_content": cross_team_yaml},
    )
    assert editor_cross.status_code == 403

    # Editor succeeds on their own team (checkout)
    editor_own = client.post(
        "/api/services/pr",
        headers={"X-Forwarded-Email": "sre.editor@acme.example.com"},
        json={"instance_id": "production", "yaml_content": svc_yaml},
    )
    assert editor_own.status_code == 200
    assert editor_own.json()["pull_request"]["files_changed"] == 3


def test_services_schema42_staging_pause_and_blocking_linter() -> None:
    client = _make_client()

    # Blocking linter catches wrong instance, environment mismatch & legacy title
    bad_yaml = (
        "instance_id: production\n"
        "environment: production\n"
        "service: cart-api\n"
        "team: checkout\n"
        "title: 'Cart API Old Copy'\n"
    )
    lint_resp = client.post(
        "/api/services/lint",
        json={"instance_id": "staging", "yaml_content": bad_yaml},
    )
    assert lint_resp.status_code == 200
    lint = lint_resp.json()
    assert lint["valid"] is False
    codes = {i["code"] for i in lint["issues"]}
    assert "EPH001" in codes
    assert "EPH002" in codes
    assert "EPH005" in codes

    # Staging instance automatically sets isPaused: true on rendered alerts & schemaVersion 42 on dashboard
    staging_yaml = "instance_id: staging\nenvironment: staging\nservice: cart-api\nteam: checkout\n"
    render_resp = client.post(
        "/api/services/render",
        json={"instance_id": "staging", "yaml_content": staging_yaml},
    )
    assert render_resp.status_code == 200
    rendered = render_resp.json()["rendered"]
    assert rendered["dashboard"]["schemaVersion"] == 42
    assert rendered["dashboard"]["editable"] is True
    panels = rendered["dashboard"]["panels"]
    assert len(panels) == 8
    assert sum(1 for p in panels if p["type"] == "stat") == 4
    assert sum(1 for p in panels if p["type"] == "timeseries") == 4
    assert rendered["alerts_paused_by_env"] is True
    rule = rendered["alerting"]["groups"][0]["rules"][0]
    assert rule["isPaused"] is True
    assert rule["annotations"]["__dashboardUid__"] == rendered["dashboard_uid"]
    assert rule["annotations"]["__panelId__"] == "6"


def test_alert_packs_and_bulk_generation() -> None:
    client = _make_client()
    packs_resp = client.get("/api/packs")
    assert packs_resp.status_code == 200
    pack_ids = {p["id"] for p in packs_resp.json()["packs"]}
    assert {
        "prometheus-node-exporter",
        "kubernetes-cadvisor",
        "postgresql-mysql",
        "aws-cloudwatch",
        "azure-monitor-kql",
        "gcp-monitoring",
        "zabbix-infra",
    }.issubset(pack_ids)

    inv_yaml = (
        "team: platform-sre\n"
        "environment: production\n"
        "targets:\n"
        "  - name: node-01:9100\n"
        "  - name: node-02:9100\n"
        "  - name: node-03:9100\n"
    )
    batch_resp = client.post(
        "/api/packs/render",
        json={
            "instance_id": "production",
            "pack_id": "prometheus-node-exporter",
            "inventory_yaml": inv_yaml,
            "threshold_overrides": {"cpu_saturation": 92},
        },
    )
    assert batch_resp.status_code == 200
    batch = batch_resp.json()
    assert batch["targets_count"] == 3
    assert batch["rules_count"] == 12
    first_file_content = next(iter(batch["files"].values()))
    assert "92.0" in first_file_content
