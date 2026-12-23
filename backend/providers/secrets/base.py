"""Abstract contract for SecretProviders (.env chmod 600, Vault, AWS SM, Azure KV, GCP SM)."""

from __future__ import annotations

from abc import ABC, abstractmethod


class SecretProvider(ABC):
    provider_name: str = "base"

    @abstractmethod
    def get_secret(self, key: str, default: str = "") -> str:
        """Retrieve a secret value by key without logging its plaintext."""
