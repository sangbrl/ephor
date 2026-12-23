"""HashiCorp Vault KV v2 SecretProvider."""

from __future__ import annotations

import os

import httpx

from backend.providers.secrets.base import SecretProvider


class HashiCorpVaultProvider(SecretProvider):
    provider_name = "vault"

    def get_secret(self, key: str, default: str = "") -> str:
        addr = os.getenv("VAULT_ADDR", "").rstrip("/")
        token = os.getenv("VAULT_TOKEN", "").strip()
        mount = os.getenv("VAULT_KV_MOUNT", "secret").strip("/")
        path = os.getenv("VAULT_SECRET_PATH", "ephor").strip("/")
        if not addr or not token:
            return os.getenv(key, default)
        try:
            with httpx.Client(timeout=8.0, headers={"X-Vault-Token": token}) as client:
                resp = client.get(f"{addr}/v1/{mount}/data/{path}")
                resp.raise_for_status()
                data = resp.json().get("data", {}).get("data", {})
                return str(data.get(key, default))
        except Exception:
            return os.getenv(key, default)
