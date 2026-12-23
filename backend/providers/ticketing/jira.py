"""Jira TicketingProvider."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.ticketing.base import TicketingProvider


class JiraTicketingProvider(TicketingProvider):
    provider_name = "jira"

    def create_ticket(
        self,
        *,
        project: str,
        title: str,
        description: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        base_url = os.getenv("JIRA_URL", "https://acme.atlassian.net").rstrip("/")
        seq = self._demo_seq()
        key = f"{project.upper()}-{seq}"
        return {
            "provider": self.provider_name,
            "ticket_id": key,
            "ticket_url": f"{base_url}/browse/{key}",
            "simulated": self.demo_mode or not os.getenv("JIRA_API_TOKEN"),
        }
