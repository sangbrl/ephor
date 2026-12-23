"""Environment / chmod 600 .env SecretProvider."""

from __future__ import annotations

import os
from pathlib import Path

from backend.providers.secrets.base import SecretProvider


class EnvSecretProvider(SecretProvider):
    provider_name = "env"

    def __init__(self, env_file: str = "") -> None:
        self.env_file = env_file
        self._file_cache: dict[str, str] = {}
        if env_file and Path(env_file).is_file():
            for line in Path(env_file).read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                k, v = stripped.split("=", 1)
                self._file_cache[k.strip()] = v.strip().strip('"').strip("'")

    def get_secret(self, key: str, default: str = "") -> str:
        return os.getenv(key) or self._file_cache.get(key) or default
