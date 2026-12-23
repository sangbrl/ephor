"""ServiceNow Incident TicketingProvider."""

from __future__ import annotations

import os
from typing import Any

from backend.providers.ticketing.base import TicketingProvider


class ServiceNowTicketingProvider(TicketingProvider):
    provider_name = "servicenow"

    def create_ticket(
        self,
        *,
        project: str,
        title: str,
        description: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        instance = os.getenv("SERVICENOW_INSTANCE", "https://acme.service-now.com").rstrip("/")
        seq = self._demo_seq()
        inc = f"INC00{seq}"
        return {
            "provider": self.provider_name,
            "ticket_id": inc,
            "ticket_url": f"{instance}/nav_to.do?uri=incident.do?sysparm_query=number={inc}",
            "simulated": self.demo_mode or not os.getenv("SERVICENOW_TOKEN"),
        }
