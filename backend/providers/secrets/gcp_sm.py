"""GCP Secret Manager SecretProvider (REST API v1 via httpx + Workload Identity / token)."""

from __future__ import annotations

import base64
import os

import httpx

from backend.providers.secrets.base import SecretProvider


def _acquire_gcp_token() -> str:
    direct = os.getenv("GCP_ACCESS_TOKEN", "").strip()
    if direct:
        return direct
    if os.getenv("GCP_USE_METADATA", "").strip().lower() in {"1", "true", "yes"}:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(
                    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                    headers={"Metadata-Flavor": "Google"},
                )
                if resp.status_code == 200:
                    return str(resp.json().get("access_token", ""))
        except Exception:
            pass
    return ""


class GCPSecretManagerProvider(SecretProvider):
    provider_name = "gcp_sm"

    def get_secret(self, key: str, default: str = "") -> str:
        project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
        token = _acquire_gcp_token()
        if project and token:
            secret_name = key.replace("_", "-")
            try:
                with httpx.Client(
                    timeout=8.0,
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                ) as client:
                    resp = client.get(
                        f"https://secretmanager.googleapis.com/v1/projects/{project}/secrets/{secret_name}/versions/latest:access"
                    )
                    if resp.status_code == 200:
                        b64_data = resp.json().get("payload", {}).get("data", "")
                        if b64_data:
                            return base64.b64decode(b64_data).decode("utf-8")
            except Exception:
                pass
        return os.getenv(key, default)
