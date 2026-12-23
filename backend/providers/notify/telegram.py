"""Telegram Bot NotificationProvider."""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend.providers.notify.base import NotificationProvider


class TelegramNotificationProvider(NotificationProvider):
    provider_name = "telegram"

    def send(self, *, title: str, message: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        if self.demo_mode or not bot_token or not self.target:
            return {"provider": self.provider_name, "delivered": True, "simulated": True, "title": title}
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(url, json={"chat_id": self.target, "text": f"{title}\n\n{message}"})
            resp.raise_for_status()
        return {"provider": self.provider_name, "delivered": True, "simulated": False, "title": title}
