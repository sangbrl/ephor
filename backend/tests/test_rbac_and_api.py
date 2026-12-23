"""Integration tests for RBAC, OIDC Team Sync, Solutions OaC, PaaS Batches, /health, /metrics."""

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

    # New OIDC user defaults to Viewer and syncs squad from X-Forwarded-Groups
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
    assert "checkout-sre" in user["teams"]

    # Viewer receives 403 on write operations
    sol_yaml = "instance_id: prod-core\nenvironment: PRD\nservice: orders-api\nsquad: checkout-sre\n"
    pr_resp = client.post(
        "/api/solutions/pr",
        headers={"X-Forwarded-Email": "new.dev@acme.example.com"},
        json={"instance_id": "prod-core", "yaml_content": sol_yaml},
    )
    assert pr_resp.status_code == 403

    # Editor cannot overwrite another squad's Git manifest (Layer 3 isolation)
    cross_squad_yaml = "instance_id: prod-core\nenvironment: PRD\nservice: ledger-api\nsquad: billing-core\n"
    editor_cross = client.post(
        "/api/solutions/pr",
        headers={"X-Forwarded-Email": "sre.editor@acme.example.com"},
        json={"instance_id": "prod-core", "yaml_content": cross_squad_yaml},
    )
    assert editor_cross.status_code == 403

    # Editor succeeds on their own squad (checkout-sre)
    editor_own = client.post(
        "/api/solutions/pr",
        headers={"X-Forwarded-Email": "sre.editor@acme.example.com"},
        json={"instance_id": "prod-core", "yaml_content": sol_yaml},
    )
    assert editor_own.status_code == 200
    assert editor_own.json()["pull_request"]["files_changed"] == 3


def test_solutions_schema42_hmg_pause_and_blocking_linter() -> None:
    client = _make_client()

    # Blocking linter catches wrong instance & legacy title
    bad_yaml = (
        "instance_id: prod-core\n"
        "environment: PRD\n"
        "service: cart-api\n"
        "squad: checkout-sre\n"
        "title: 'Cart API Old Copy'\n"
    )
    lint_resp = client.post(
        "/api/solutions/lint",
        json={"instance_id": "hmg-core", "yaml_content": bad_yaml},
    )
    assert lint_resp.status_code == 200
    lint = lint_resp.json()
    assert lint["valid"] is False
    codes = {i["code"] for i in lint["issues"]}
    assert "EPH001" in codes
    assert "EPH002" in codes
    assert "EPH005" in codes

    # HMG instance automatically sets isPaused: true on rendered alerts & schemaVersion 42 on dashboard
    hmg_yaml = "instance_id: hmg-core\nenvironment: HMG\nservice: cart-api\nsquad: checkout-sre\n"
    render_resp = client.post(
        "/api/solutions/render",
        json={"instance_id": "hmg-core", "yaml_content": hmg_yaml},
    )
    assert render_resp.status_code == 200
    rendered = render_resp.json()["rendered"]
    assert rendered["dashboard"]["schemaVersion"] == 42
    assert rendered["dashboard"]["editable"] is True
    assert rendered["is_hmg_paused"] is True
    rule = rendered["alerting"]["groups"][0]["rules"][0]
    assert rule["isPaused"] is True
    assert rule["annotations"]["__dashboardUid__"] == rendered["dashboard_uid"]
    assert rule["annotations"]["__panelId__"]


def test_paas_packs_and_batch_generation() -> None:
    client = _make_client()
    packs_resp = client.get("/api/packs")
    assert packs_resp.status_code == 200
    pack_ids = {p["id"] for p in packs_resp.json()["packs"]}
    assert {"prometheus-node-exporter", "kubernetes-cadvisor", "postgresql-mysql", "aws-cloudwatch", "azure-monitor-kql", "gcp-monitoring", "zabbix-infra"}.issubset(pack_ids)

    inv_yaml = (
        "squad: platform-sre\n"
        "environment: PRD\n"
        "targets:\n"
        "  - name: node-01:9100\n"
        "  - name: node-02:9100\n"
        "  - name: node-03:9100\n"
    )
    batch_resp = client.post(
        "/api/paas/render",
        json={
            "instance_id": "prod-core",
            "pack_id": "prometheus-node-exporter",
            "inventory_yaml": inv_yaml,
            "threshold_overrides": {"cpu_saturation": 92},
        },
    )
    assert batch_resp.status_code == 200
    batch = batch_resp.json()
    assert batch["targets_count"] == 3
    assert batch["rules_count"] == 12  # 3 targets * 4 rules
    first_file_content = next(iter(batch["files"].values()))
    assert "92.0" in first_file_content
