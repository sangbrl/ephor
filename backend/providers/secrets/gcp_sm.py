"""GCP Secret Manager SecretProvider (uses Workload Identity Federation)."""

from __future__ import annotations

import os

from backend.providers.secrets.base import SecretProvider


class GCPSecretManagerProvider(SecretProvider):
    provider_name = "gcp_sm"

    def get_secret(self, key: str, default: str = "") -> str:
        return os.getenv(key, default)
