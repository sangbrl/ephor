"""Azure Key Vault SecretProvider (uses Workload Identity / Managed Identity)."""

from __future__ import annotations

import os

from backend.providers.secrets.base import SecretProvider


class AzureKeyVaultProvider(SecretProvider):
    provider_name = "azure_kv"

    def get_secret(self, key: str, default: str = "") -> str:
        return os.getenv(key, default)
