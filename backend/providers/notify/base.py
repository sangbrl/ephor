"""Abstract contract for NotificationProviders (Slack, Teams, Telegram, Discord) with Anti-SSRF guard."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from backend.core.security import validate_webhook_url


class NotificationProvider(ABC):
    provider_name: str = "base"

    def __init__(self, target: str = "", demo_mode: bool = True) -> None:
        self.target = target.strip()
        self.demo_mode = demo_mode

    def validate_target_url(self, resolve_dns: bool = False) -> str:
        return validate_webhook_url(self.target, resolve_dns=resolve_dns)

    @abstractmethod
    def send(self, *, title: str, message: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        """Deliver an incident notification."""
