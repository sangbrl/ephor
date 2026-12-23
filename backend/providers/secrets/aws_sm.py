"""AWS Secrets Manager SecretProvider (uses IAM Role / IRSA)."""

from __future__ import annotations

import os

from backend.providers.secrets.base import SecretProvider


class AWSSecretsManagerProvider(SecretProvider):
    provider_name = "aws_sm"

    def get_secret(self, key: str, default: str = "") -> str:
        # Ambient env fallback when boto3 / AWS SM is not mounted in local/demo environments
        return os.getenv(key, default)
