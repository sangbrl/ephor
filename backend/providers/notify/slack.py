"""Slack NotificationProvider."""

from __future__ import annotations

from typing import Any

import httpx

from backend.providers.notify.base import NotificationProvider


class SlackNotificationProvider(NotificationProvider):
    provider_name = "slack"

    def send(self, *, title: str, message: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.target:
            self.validate_target_url(resolve_dns=not self.demo_mode)
        if self.demo_mode or not self.target:
            return {"provider": self.provider_name, "delivered": True, "simulated": True, "title": title}
        payload = {"text": f"*{title}*\n{message}"}
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(self.target, json=payload)
            resp.raise_for_status()
        return {"provider": self.provider_name, "delivered": True, "simulated": False, "title": title}
