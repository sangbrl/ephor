"""Azure Key Vault SecretProvider (REST API v7.4 via httpx + Managed Identity / token)."""

from __future__ import annotations

import os

import httpx

from backend.providers.secrets.base import SecretProvider


def _acquire_azure_token(resource: str = "https://vault.azure.net") -> str:
    direct = os.getenv("AZURE_KEYVAULT_TOKEN", os.getenv("AZURE_ACCESS_TOKEN", "")).strip()
    if direct:
        return direct
    if os.getenv("AZURE_USE_IMDS", "").strip().lower() in {"1", "true", "yes"}:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(
                    "http://169.254.169.254/metadata/identity/oauth2/token",
                    params={"api-version": "2018-02-01", "resource": resource},
                    headers={"Metadata": "true"},
                )
                if resp.status_code == 200:
                    return str(resp.json().get("access_token", ""))
        except Exception:
            pass
    return ""


class AzureKeyVaultProvider(SecretProvider):
    provider_name = "azure_kv"

    def get_secret(self, key: str, default: str = "") -> str:
        vault_url = os.getenv("AZURE_KEYVAULT_URL", "").strip().rstrip("/")
        token = _acquire_azure_token("https://vault.azure.net")
        if vault_url and token:
            kv_name = key.replace("_", "-")
            try:
                with httpx.Client(
                    timeout=8.0,
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                ) as client:
                    resp = client.get(
                        f"{vault_url}/secrets/{kv_name}",
                        params={"api-version": "7.4"},
                    )
                    if resp.status_code == 200:
                        val = resp.json().get("value")
                        if val is not None:
                            return str(val)
            except Exception:
                pass
        return os.getenv(key, default)
