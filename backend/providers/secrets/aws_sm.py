"""AWS Secrets Manager SecretProvider (boto3 when available, env fallback)."""

from __future__ import annotations

import json
import os

from backend.providers.secrets.base import SecretProvider


class AWSSecretsManagerProvider(SecretProvider):
    provider_name = "aws_sm"

    def get_secret(self, key: str, default: str = "") -> str:
        region = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "")).strip()
        secret_id = os.getenv("AWS_SECRETS_PREFIX", "").strip()
        target_id = f"{secret_id.rstrip('/')}/{key}" if secret_id else key

        if region:
            try:
                import boto3  # type: ignore[import-not-found]

                client = boto3.client("secretsmanager", region_name=region)
                resp = client.get_secret_value(SecretId=target_id)
                raw = resp.get("SecretString", "")
                if raw:
                    try:
                        parsed = json.loads(raw)
                        if isinstance(parsed, dict) and key in parsed:
                            return str(parsed[key])
                    except json.JSONDecodeError:
                        pass
                    return str(raw)
            except Exception:
                pass

        return os.getenv(key, default)
