"""Security utilities: Anti-SSRF, HMAC fail-closed, Anti-IDOR, sanitization, safe ZIP."""

from __future__ import annotations

import hashlib
import hmac
import html
import io
import ipaddress
import re
import socket
import threading
import time
import uuid
import zipfile
from collections import deque
from typing import Any
from urllib.parse import urlparse

MAX_ZIP_BYTES = 10 * 1024 * 1024  # 10 MB upload limit
MAX_ZIP_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB anti-zip-bomb limit
ALLOWED_ZIP_EXTENSIONS = {".yaml", ".yml", ".json", ".tf"}
MASKED_SECRET_SENTINEL = "***REDACTED***"

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
    "instance-data",
    "169.254.169.254",
    "169.254.170.2",
    "fd00:ec2::254",
}

BLOCKED_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home", ".corp")

SAFE_IDENTIFIER_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}$")
KQL_DANGEROUS_RE = re.compile(r"(;|--|\bunion\b|\bdrop\b|\bdelete\b|\binsert\b|\bupdate\b|\bexec\b|\bexternaldata\b)", re.IGNORECASE)


class SecurityError(ValueError):
    """Raised when a security policy check fails."""


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or str(ip_obj) in {"169.254.169.254", "169.254.170.2", "fd00:ec2::254"}
    )


def validate_webhook_url(url: str, resolve_dns: bool = False) -> str:
    """Strict Anti-SSRF validation for outbound notification webhook URLs.

    Blocks:
    - Non-HTTPS schemes (http://, file://, ftp://, etc.)
    - localhost, .local, .internal, cloud metadata hostnames
    - Private RFC1918, loopback, link-local (169.254.169.254 IMDS), multicast, reserved IPs
    - Embedded credentials (user:pass@host)
    """
    if not url or not isinstance(url, str):
        raise SecurityError("Webhook URL is required.")

    cleaned = url.strip()
    parsed = urlparse(cleaned)

    if parsed.scheme.lower() != "https":
        raise SecurityError("Only HTTPS webhook URLs are allowed (http:// is blocked).")

    if not parsed.hostname:
        raise SecurityError("Webhook URL must contain a valid hostname.")

    if parsed.username or parsed.password:
        raise SecurityError("Webhook URL must not contain embedded credentials.")

    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTNAMES or any(host.endswith(suffix) for suffix in BLOCKED_SUFFIXES):
        raise SecurityError(f"Webhook target host '{host}' is blocked by Anti-SSRF policy.")

    # Direct IP literal check
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if _is_forbidden_ip(ip_obj):
            raise SecurityError(f"Webhook target IP '{host}' is in a private or metadata range.")
        return cleaned

    # Optional DNS resolution check (enabled for live outbound delivery)
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise SecurityError(f"Unable to resolve webhook host '{host}'.") from exc

        for _, _, _, _, sockaddr in infos:
            resolved_ip = sockaddr[0]
            try:
                ip_obj = ipaddress.ip_address(resolved_ip)
            except ValueError:
                continue
            if _is_forbidden_ip(ip_obj):
                raise SecurityError(
                    f"Webhook host '{host}' resolves to forbidden IP '{resolved_ip}'."
                )

    return cleaned


def verify_webhook_signature(
    secret: str | None,
    payload: bytes,
    provided_signature: str | None,
    provided_token: str | None = None,
) -> bool:
    """Fail-closed webhook authentication using hmac.compare_digest().

    Supports:
    - HMAC-SHA256 signature header (`X-Ephor-Signature: sha256=<hex>` or raw `<hex>`)
    - Shared bearer/header token (`X-Ephor-Webhook-Token` or `Authorization: Bearer <secret>`)
    """
    if not secret or not secret.strip():
        return False

    secret_bytes = secret.strip().encode("utf-8")

    if provided_signature:
        sig = provided_signature.strip()
        if sig.lower().startswith("sha256="):
            sig = sig[7:]
        expected = hmac.new(secret_bytes, payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected.lower(), sig.lower())

    if provided_token:
        token = provided_token.strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        return hmac.compare_digest(secret.strip(), token)

    return False


def validate_uuid(value: str) -> str:
    """Validate and normalize a UUID string."""
    try:
        return str(uuid.UUID(str(value).strip()))
    except (ValueError, AttributeError, TypeError) as exc:
        raise SecurityError(f"Invalid UUID: {escape_html(str(value))}") from exc


def sanitize_identifier(value: str, field_name: str = "identifier") -> str:
    """Validate an identifier against SQL/KQL injection and unsafe characters."""
    cleaned = str(value or "").strip()
    if not cleaned or not SAFE_IDENTIFIER_RE.match(cleaned):
        raise SecurityError(f"Invalid {field_name}: must match safe identifier pattern.")
    if KQL_DANGEROUS_RE.search(cleaned):
        raise SecurityError(f"Unsafe token detected in {field_name}.")
    return cleaned


def sanitize_kql_value(value: str) -> str:
    """Sanitize a string value before embedding into KQL filters."""
    cleaned = str(value or "").strip()
    if KQL_DANGEROUS_RE.search(cleaned):
        raise SecurityError("Unsafe KQL/SQL sequence detected in input.")
    return cleaned.replace("'", "''").replace('"', '\\"')


def escape_html(text: str) -> str:
    """Escape HTML special characters for safe error messages and reports."""
    return html.escape(str(text or ""), quote=True)


def validate_zip_upload(data: bytes, max_bytes: int = MAX_ZIP_BYTES) -> list[dict[str, Any]]:
    """Safely inspect and extract text manifests from an uploaded ZIP archive.

    Enforces:
    - <= 10 MB compressed size limit
    - Valid ZIP structure
    - No path traversal (../ or absolute paths)
    - No zip bombs (<= 50 MB total uncompressed)
    - Allowed extensions only (.yaml, .yml, .json, .tf)
    """
    if not data:
        raise SecurityError("Empty ZIP upload.")
    if len(data) > max_bytes:
        raise SecurityError(
            f"ZIP upload exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB."
        )

    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise SecurityError("Uploaded file is not a valid ZIP archive.") from exc

    extracted: list[dict[str, Any]] = []
    total_uncompressed = 0

    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue

            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                raise SecurityError(f"Path traversal detected in ZIP entry: {escape_html(name)}")

            ext = ""
            if "." in name.rsplit("/", 1)[-1]:
                ext = "." + name.rsplit(".", 1)[-1].lower()
            if ext not in ALLOWED_ZIP_EXTENSIONS:
                raise SecurityError(
                    f"Disallowed file extension '{escape_html(ext)}' in ZIP entry '{escape_html(name)}'."
                )

            total_uncompressed += info.file_size
            if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise SecurityError("ZIP archive exceeds uncompressed size limit (zip-bomb guard).")

            raw_bytes = zf.read(info)
            if len(raw_bytes) > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise SecurityError("ZIP entry exceeds uncompressed size limit.")

            try:
                content = raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise SecurityError(f"ZIP entry '{escape_html(name)}' is not valid UTF-8 text.") from exc

            extracted.append({
                "filename": name,
                "size": len(raw_bytes),
                "content": content,
            })

    if not extracted:
        raise SecurityError("ZIP archive contains no valid manifest files.")

    return extracted


def mask_secret_url(url: str) -> str:
    """Mask secret tokens inside webhook URLs while preserving scheme and host for UI display."""
    cleaned = str(url or "").strip()
    if not cleaned:
        return ""
    if MASKED_SECRET_SENTINEL in cleaned:
        return cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme and parsed.hostname:
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://{parsed.hostname}{port}/{MASKED_SECRET_SENTINEL}"
    return MASKED_SECRET_SENTINEL


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for API and webhook defense-in-depth."""

    def __init__(self, window_seconds: int = 60) -> None:
        self.window_seconds = max(1, window_seconds)
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, key: str, limit: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds). limit <= 0 disables limiting."""
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._buckets.get(key)
            if dq is None:
                dq = deque()
                self._buckets[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(self.window_seconds - (now - dq[0])) + 1)
                return False, retry_after
            dq.append(now)
            # Periodic cleanup of empty/stale keys if bucket map grows large
            if len(self._buckets) > 4096:
                stale = [k for k, v in self._buckets.items() if not v or v[-1] <= cutoff]
                for k in stale:
                    self._buckets.pop(k, None)
            return True, 0

