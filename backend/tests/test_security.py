"""Security unit tests: Anti-SSRF, HMAC fail-closed, safe ZIP upload, sanitization."""

from __future__ import annotations

import hashlib
import hmac
import io
import zipfile

import pytest

from backend.core.security import (
    SecurityError,
    escape_html,
    sanitize_identifier,
    sanitize_kql_value,
    validate_uuid,
    validate_webhook_url,
    validate_zip_upload,
    verify_webhook_signature,
)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://hooks.slack.com/services/a/b/c",
        "https://localhost/webhook",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/internal",
        "https://172.16.10.2/internal",
        "https://192.168.1.50/internal",
        "https://169.254.169.254/latest/meta-data/",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://service.corp.local/hook",
        "https://user:pass@hooks.slack.com/services/a/b/c",
        "file:///etc/passwd",
    ],
)
def test_anti_ssrf_blocks_forbidden_urls(bad_url: str) -> None:
    with pytest.raises(SecurityError):
        validate_webhook_url(bad_url, resolve_dns=False)


def test_anti_ssrf_allows_valid_https_webhook() -> None:
    url = "https://hooks.slack.com/services/T000/B000/secretToken"
    assert validate_webhook_url(url, resolve_dns=False) == url


def test_hmac_fail_closed() -> None:
    secret = "super-secret-key"
    payload = b'{"status":"firing"}'
    sig = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()

    assert verify_webhook_signature("", payload, sig) is False
    assert verify_webhook_signature(secret, payload, None, None) is False
    assert verify_webhook_signature(secret, payload, "sha256=deadbeef") is False
    assert verify_webhook_signature(secret, payload, sig) is True
    assert verify_webhook_signature(secret, payload, None, f"Bearer {secret}") is True


def test_safe_zip_upload_valid_and_blocked_cases() -> None:
    # Valid ZIP
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("solutions/api.yaml", "service: api\nsquad: sre\n")
    extracted = validate_zip_upload(buf.getvalue())
    assert len(extracted) == 1
    assert extracted[0]["filename"] == "solutions/api.yaml"

    # Path traversal blocked
    bad_buf = io.BytesIO()
    with zipfile.ZipFile(bad_buf, "w") as zf:
        zf.writestr("../escape.yaml", "evil: true")
    with pytest.raises(SecurityError, match="Path traversal"):
        validate_zip_upload(bad_buf.getvalue())

    # Disallowed extension blocked
    ext_buf = io.BytesIO()
    with zipfile.ZipFile(ext_buf, "w") as zf:
        zf.writestr("run.sh", "rm -rf /")
    with pytest.raises(SecurityError, match="Disallowed file extension"):
        validate_zip_upload(ext_buf.getvalue())

    # > 10 MB limit blocked
    with pytest.raises(SecurityError, match="maximum allowed size"):
        validate_zip_upload(b"0" * (10 * 1024 * 1024 + 1))


def test_sanitization_and_uuid_validation() -> None:
    assert sanitize_identifier("platform-sre") == "platform-sre"
    with pytest.raises(SecurityError):
        sanitize_identifier("sre; DROP TABLE ephor_users")
    with pytest.raises(SecurityError):
        sanitize_kql_value("foo | union bar")
    with pytest.raises(SecurityError):
        validate_uuid("not-a-uuid")
    assert "&lt;script&gt;" in escape_html("<script>alert(1)</script>")


def test_failsafe_defaults_disable_demo_mode_and_swagger(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from backend.app import create_app
    from backend.core.config import Settings

    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("EPHOR_ENABLE_DOCS", raising=False)
    cfg = Settings.from_env()
    assert cfg.demo_mode is False
    assert cfg.enable_docs is False

    client = TestClient(create_app(Settings(demo_mode=False, database_url="sqlite:///:memory:")))
    # Unauthenticated request must fail closed with 401
    assert client.get("/api/me").status_code == 401
    # Swagger docs must be disabled by default
    assert client.get("/api/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_security_headers_and_in_app_rate_limiting() -> None:
    from fastapi.testclient import TestClient

    from backend.app import create_app
    from backend.core.config import Settings

    cfg = Settings(
        demo_mode=True,
        database_url="sqlite:///:memory:",
        bootstrap_admins=["admin@acme.example.com"],
        webhook_secret="rate-limit-secret",
        rate_limit_api_per_min=3,
        rate_limit_webhook_per_min=2,
    )
    client = TestClient(create_app(cfg))

    r1 = client.get("/api/me")
    assert r1.status_code == 200
    assert r1.headers["x-content-type-options"] == "nosniff"
    assert r1.headers["x-frame-options"] == "DENY"
    assert "script-src 'self'" in r1.headers["content-security-policy"]
    assert r1.headers["referrer-policy"] == "strict-origin-when-cross-origin"

    assert client.get("/api/me").status_code == 200
    assert client.get("/api/me").status_code == 200
    r4 = client.get("/api/me")
    assert r4.status_code == 429
    assert "retry-after" in r4.headers

    # Security metrics must expose rate-limited counter
    metrics_text = client.get("/metrics").text
    assert "ephor_rate_limited_total 1" in metrics_text


def test_idor_rbac_secret_masking_and_input_bounds() -> None:
    from fastapi.testclient import TestClient

    from backend.app import create_app
    from backend.core.config import Settings
    from backend.core.security import MASKED_SECRET_SENTINEL

    cfg = Settings(
        demo_mode=True,
        database_url="sqlite:///:memory:",
        bootstrap_admins=["admin@acme.example.com"],
        webhook_secret="sec-test-secret",
    )
    app = create_app(cfg)
    client = TestClient(app)

    # 1. Viewer & Editor cannot access Admin-only user directory or audit log
    viewer_hdr = {"X-Forwarded-Email": "viewer@acme.example.com"}
    editor_hdr = {"X-Forwarded-Email": "sre.editor@acme.example.com"}
    admin_hdr = {"X-Forwarded-Email": "admin@acme.example.com"}

    assert client.get("/api/access/users", headers=viewer_hdr).status_code == 403
    assert client.get("/api/access/audit-log", headers=viewer_hdr).status_code == 403
    assert client.get("/api/access/users", headers=editor_hdr).status_code == 403
    assert client.get("/api/access/users", headers=admin_hdr).status_code == 200
    assert client.get("/api/access/audit-log", headers=admin_hdr).status_code == 200

    # 2. Webhook URLs are masked in GET /api/routes and preserved when echoed back on PUT
    secret_url = "https://hooks.slack.com/services/T123/B456/SuperSecretTokenXYZ"
    put_res = client.put(
        "/api/routes/production/checkout",
        headers=editor_hdr,
        json={"team_name": "Checkout", "slack_webhook": secret_url, "cooldown_seconds": 300},
    )
    assert put_res.status_code == 200
    assert "SuperSecretTokenXYZ" not in put_res.text
    assert MASKED_SECRET_SENTINEL in put_res.json()["route"]["slack_webhook"]

    routes_res = client.get("/api/routes?instance_id=production", headers=viewer_hdr)
    assert routes_res.status_code == 200
    assert "SuperSecretTokenXYZ" not in routes_res.text
    checkout_route = next(r for r in routes_res.json()["routes"] if r["team_slug"] == "checkout")
    assert MASKED_SECRET_SENTINEL in checkout_route["slack_webhook"]

    # Echoing masked value back preserves original secret in DB
    preserve_res = client.put(
        "/api/routes/production/checkout",
        headers=editor_hdr,
        json={
            "team_name": "Checkout Updated",
            "slack_webhook": checkout_route["slack_webhook"],
            "cooldown_seconds": 600,
        },
    )
    assert preserve_res.status_code == 200
    raw_row = app.state.db.fetchone(
        "SELECT slack_webhook FROM ephor_alert_routes WHERE instance_id = %s AND team_slug = %s",
        ("production", "checkout"),
    )
    assert raw_row is not None and raw_row["slack_webhook"] == secret_url

    # 3. IDOR check: Editor of 'checkout' cannot open ticket for another team's incident
    events = client.get("/api/incidents?instance_id=production&status=firing", headers=admin_hdr).json()["incidents"]
    other_team_event = next(e for e in events if e["team_slug"] != "checkout")
    idor_resp = client.post(f"/api/incidents/{other_team_event['id']}/ticket", headers=editor_hdr)
    assert idor_resp.status_code == 403

    # 4. IDOR check: Editor of 'checkout' cannot open remediation PR for another team's finding
    rem_idor = client.post(
        "/api/audit/production/remediation-pr",
        headers=editor_hdr,
        json={"items": [{"id": "f1", "title": "Billing DB", "team": "billing", "category": "governance"}]},
    )
    assert rem_idor.status_code == 403

    # 5. Business logic / input bounds checks
    assert client.put(
        "/api/routes/production/checkout",
        headers=editor_hdr,
        json={"cooldown_seconds": 9999999},
    ).status_code == 422
    assert client.put(
        "/api/routes/production/checkout",
        headers=editor_hdr,
        json={"cooldown_seconds": 5},
    ).status_code == 422
    assert client.post(
        "/api/audit/production/remediation-pr",
        headers=admin_hdr,
        json={"items": [{"id": str(i)} for i in range(101)]},
    ).status_code == 422

    # 6. Security counters are recorded in /metrics
    metrics_text = client.get("/metrics").text
    assert "ephor_rbac_denials_total" in metrics_text
    assert "ephor_auth_failures_total" in metrics_text
    assert "ephor_security_blocks_total" in metrics_text


def test_ephor_conf_loading_and_env_precedence(tmp_path, monkeypatch) -> None:
    from backend.core.config import Settings

    conf_file = tmp_path / "ephor.conf"
    conf_file.write_text(
        "[core]\n"
        "DEMO_MODE=false\n"
        "EPHOR_BOOTSTRAP_ADMINS=lead@company.com,sre@company.com\n"
        "EPHOR_WEBHOOK_SECRET=from-conf-secret\n"
        "EPHOR_COOLDOWN_SECONDS=420\n"
        "[git]\n"
        "EPHOR_GIT_PROVIDER=gitlab\n"
        "[ai]\n"
        "EPHOR_AI_PROVIDER=ollama\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("EPHOR_CONFIG_FILE", str(conf_file))
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("EPHOR_BOOTSTRAP_ADMINS", raising=False)
    monkeypatch.delenv("EPHOR_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("EPHOR_GIT_PROVIDER", raising=False)
    # Explicit OS env var must override ephor.conf
    monkeypatch.setenv("EPHOR_AI_PROVIDER", "gemini")

    cfg = Settings.from_env()
    assert cfg.demo_mode is False
    assert cfg.bootstrap_admins == ["lead@company.com", "sre@company.com"]
    assert cfg.webhook_secret == "from-conf-secret"
    assert cfg.cooldown_seconds == 420
    assert cfg.git_provider == "gitlab"
    assert cfg.ai_provider == "gemini"


