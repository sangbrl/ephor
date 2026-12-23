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
