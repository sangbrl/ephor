"""Integration tests for Incidents/Webhooks, Governance Audit, PDF, Drift, Providers & CLI."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.cli import main as cli_main
from backend.core.config import Settings
from backend.providers.registry import (
    get_ai_provider,
    get_cloud_providers,
    get_git_provider,
    get_notify_provider,
    get_secret_provider,
    get_ticketing_provider,
)


def _make_client() -> TestClient:
    settings = Settings(
        demo_mode=True,
        database_url="sqlite:///:memory:",
        bootstrap_admins=["admin@acme.example.com"],
        webhook_secret="webhook-secret-123",
    )
    return TestClient(create_app(settings))


def test_webhook_hmac_dedup_cooldown_and_ticketing_locks() -> None:
    client = _make_client()

    payload = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "fingerprint": "fp-test-storm-01",
                "labels": {"alertname": "API 5xx Storm", "team": "platform-sre", "severity": "critical"},
                "annotations": {"summary": "High 5xx", "__dashboardUid__": "dash-1", "__panelId__": "2"},
            }
        ],
    }
    raw = json.dumps(payload).encode("utf-8")

    # 1. Fail-closed without signature -> 401
    unauth = client.post("/api/webhooks/grafana/production", content=raw)
    assert unauth.status_code == 401

    # 2. Valid HMAC -> HTTP 202 Accepted
    sig = "sha256=" + hmac.new(b"webhook-secret-123", raw, hashlib.sha256).hexdigest()
    ok1 = client.post(
        "/api/webhooks/grafana/production",
        content=raw,
        headers={"X-Ephor-Signature": sig, "Content-Type": "application/json"},
    )
    assert ok1.status_code == 202

    # 3. Second identical firing within cooldown -> suppressed_count incremented
    ok2 = client.post(
        "/api/webhooks/grafana/production",
        content=raw,
        headers={"X-Ephor-Signature": sig, "Content-Type": "application/json"},
    )
    assert ok2.status_code == 202

    events = client.get("/api/incidents?instance_id=production").json()["incidents"]
    target = next(e for e in events if e["fingerprint"] == "fp-test-storm-01")
    assert target["status"] == "firing"
    assert target["suppressed_count"] == 1

    # 4. Open ticket in 1 click -> succeeds, second click -> 409 anti-duplicate lock
    t1 = client.post(f"/api/incidents/{target['id']}/ticket")
    assert t1.status_code == 200
    assert t1.json()["ticket_id"]

    t2 = client.post(f"/api/incidents/{target['id']}/ticket")
    assert t2.status_code == 409

    # 5. Send resolved webhook -> deduplicates firing -> resolved
    resolved_payload = json.dumps(
        {
            "status": "resolved",
            "alerts": [
                {
                    "status": "resolved",
                    "fingerprint": "fp-test-storm-01",
                    "labels": {"alertname": "API 5xx Storm", "team": "platform-sre"},
                }
            ],
        }
    ).encode("utf-8")
    sig_res = "sha256=" + hmac.new(b"webhook-secret-123", resolved_payload, hashlib.sha256).hexdigest()
    assert client.post(
        "/api/webhooks/grafana/production",
        content=resolved_payload,
        headers={"X-Ephor-Signature": sig_res, "Content-Type": "application/json"},
    ).status_code == 202

    # 6. Resolved event recorded
    resolved_events = client.get("/api/incidents?instance_id=production&status=resolved").json()["incidents"]
    assert any(e["fingerprint"] == "fp-test-storm-01" for e in resolved_events)

    # 7. Anti-SSRF blocks internal URL in team route update
    ssrf_resp = client.put(
        "/api/routes/production/platform-sre",
        json={"slack_webhook": "https://169.254.169.254/latest/meta-data/"},
    )
    assert ssrf_resp.status_code == 400


def test_audit_score_subdashboards_pdf_multicloud_drift_and_remediation_pr() -> None:
    client = _make_client()

    audit_resp = client.get("/api/audit/production")
    assert audit_resp.status_code == 200
    data = audit_resp.json()
    report = data["report"]
    assert 0 <= report["score"] <= 100
    assert report["metrics"]["dashboards_total"] == 42
    assert report["metrics"]["alerts_total"] == 144
    assert report["metrics"]["subdashboards_total"] == 12
    assert report["metrics"]["notification_policy_nodes"] == 25
    assert len(report["action_plan"]) >= 2
    assert len(data["snapshots"]) >= 1

    # PDF A4 export
    pdf_resp = client.get("/api/audit/production/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    # Multi-Cloud Read-Only Audit
    mc_resp = client.get("/api/audit/production/multicloud")
    assert mc_resp.status_code == 200
    clouds = mc_resp.json()["clouds"]
    assert set(clouds.keys()) == {"aws", "azure", "gcp", "prometheus"}

    # Drift Detection
    drift_resp = client.get("/api/audit/production/drift")
    assert drift_resp.status_code == 200
    assert drift_resp.json()["summary"]["total_drifts"] > 0

    # AI Provider Standby & Ollama
    ai_standby = client.get("/api/audit/production/ai-insights?provider=disabled").json()
    assert ai_standby["status"] == "standby"
    ai_ollama = client.get("/api/audit/production/ai-insights?provider=ollama").json()
    assert ai_ollama["enabled"] is True

    # Batch Remediation PR
    sample_findings = report["findings"][:3]
    rem_resp = client.post(
        "/api/audit/production/remediation-pr",
        json={"items": sample_findings},
    )
    assert rem_resp.status_code == 200
    rem_files = rem_resp.json()["remediation"]["files"]
    assert all(path.startswith("remediation/production/") for path in rem_files)


def test_all_six_provider_contracts() -> None:
    assert len(get_cloud_providers(demo_mode=True)) == 4
    for git_name in ("github", "gitlab", "azdo", "bitbucket"):
        pr = get_git_provider(git_name, demo_mode=True).create_pull_request(
            repo="org/repo",
            base_branch="main",
            branch_name="ephor/test",
            title="test",
            description="desc",
            files={"a.yaml": "ok: true"},
        )
        assert pr.provider == git_name
    for n_name in ("slack", "teams", "telegram", "discord"):
        res = get_notify_provider(n_name, demo_mode=True).send(title="t", message="m")
        assert res["delivered"] is True
    for t_name in ("jira", "github_issues", "azdo_boards", "servicenow"):
        tk = get_ticketing_provider(t_name, demo_mode=True).create_ticket(
            project="SRE", title="t", description="d"
        )
        assert tk["ticket_id"]
    for s_name in ("env", "vault", "aws_sm", "azure_kv", "gcp_sm"):
        assert get_secret_provider(s_name).get_secret("NON_EXISTENT_KEY_XYZ", "fallback") == "fallback"
    for ai_name in ("disabled", "ollama", "openai", "gemini", "anthropic"):
        out = get_ai_provider(ai_name, demo_mode=True).generate_executive_insights({"score": 70, "metrics": {}})
        assert "summary" in out


def test_cli_commands(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")
    pdf_out = tmp_path / "audit.pdf"
    assert cli_main(["audit", "--instance", "production", "--pdf", str(pdf_out)]) == 0
    assert pdf_out.is_file() and pdf_out.read_bytes().startswith(b"%PDF-")

    manifest = tmp_path / "service.yaml"
    manifest.write_text(
        "instance_id: production\nenvironment: production\nservice: billing-api\nteam: billing\n",
        encoding="utf-8",
    )
    assert cli_main(["lint", str(manifest), "--instance", "production"]) == 0

    out_dir = tmp_path / "rendered"
    assert cli_main(["apply", str(manifest), "--instance", "production", "--out", str(out_dir)]) == 0
    assert (out_dir / "dashboards/billing/billing-api.json").is_file()
    assert (out_dir / "alerting/billing/billing-api.yaml").is_file()
    assert (out_dir / "terraform/billing/billing-api.tf").is_file()
